"""Turing-efficient MLX-weight warm start on an idle EAGL GPU, with resumable saves.

The Mac optimizer state is unavailable. NF4/CUDA differs from MLX affine 4-bit;
this is a separately recorded continuation, not a bit-identical runtime resume.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import random
import shutil
import time

from .qwen_eagle_training import idle_gpu, read_rows
from .qwen_torch_loss import completion_loss


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2)+'\n')


def continuation_order(rows, manifest):
    order = random.Random(manifest['seed']).sample(range(len(rows)), len(rows))
    completed = manifest['completed_sample_ids']
    if len(completed) != manifest['checkpoint_step']:
        raise ValueError('Checkpoint sample count differs from its step')
    if [rows[i]['sample_id'] for i in order[:len(completed)]] != completed:
        raise ValueError('Checkpoint does not match the original training order')
    return [rows[i] for i in order[len(completed):]]


def learning_rate(step, *, total=1743, warmup=87, peak=1e-4):
    index = step-1  # MLX's first optimizer update uses schedule index zero.
    if index < warmup:
        return peak*index/warmup
    return peak*(.2+.4*(1+math.cos(math.pi*(index-warmup)/(total-warmup))))


def checkpoint(model, optimizer, scaler, destination, state):
    import torch
    from peft import get_peft_model_state_dict
    from safetensors.torch import load_file
    if destination.exists():
        raise FileExistsError(destination)
    temporary = destination.with_name('.'+destination.name+'-writing')
    temporary.mkdir(parents=True, exist_ok=False)
    model.save_pretrained(temporary)
    torch.save(dict(optimizer=optimizer.state_dict(), scaler=scaler.state_dict(),
                    torch_rng=torch.get_rng_state(),
                    cuda_rng=torch.cuda.get_rng_state_all() if torch.cuda.is_available() else [],
                    python_rng=random.getstate()), temporary/'training-state.pt')
    save(temporary/'continuation-state.json', state)
    # Verify the persisted tensors and optimizer moments before declaring ready.
    saved = load_file(str(temporary/'adapter_model.safetensors'))
    actual = get_peft_model_state_dict(model)
    if saved.keys() != actual.keys() or not all(
            torch.equal(saved[k], actual[k].detach().cpu()) for k in saved):
        raise ValueError('Saved adapter differs from the live trained weights')
    loaded = torch.load(temporary/'training-state.pt', map_location='cpu', weights_only=True)
    original = optimizer.state_dict()
    if loaded['optimizer']['param_groups'] != original['param_groups']:
        raise ValueError('Saved optimizer configuration differs')
    for key, values in original['state'].items():
        for name, value in values.items():
            restored = loaded['optimizer']['state'][key][name]
            if isinstance(value, torch.Tensor):
                if not torch.equal(value.detach().cpu(), restored):
                    raise ValueError('Saved optimizer tensor differs')
            elif value != restored:
                raise ValueError('Saved optimizer scalar differs')
    if loaded['scaler'] != scaler.state_dict():
        raise ValueError('Saved gradient scaler differs')
    files = [dict(name=p.name, bytes=p.stat().st_size, sha256=sha(p))
             for p in sorted(temporary.iterdir()) if p.is_file()]
    save(temporary/'checkpoint-verification.json', dict(verified_at=now(),
         adapter_reload_exact=True, optimizer_reload_exact=True,
         scaler_reload_exact=True, checkpoint_step=state['global_step'], files=files,
         source_mac_optimizer_available=False, quality_claim=False))
    os.rename(temporary, destination)


def update_group(model, optimizer, rows, device, *, scaler):
    """Retry an AMP overflow on the same example without counting an update."""
    import torch
    parameters = [p for p in model.parameters() if p.requires_grad]
    for attempt in range(9):
        optimizer.zero_grad(set_to_none=True)
        losses = []
        for row in rows:
            tokens = torch.tensor([row['tokens']], dtype=torch.long, device=device)
            with torch.autocast('cuda', dtype=torch.float16):
                value = completion_loss(model, tokens, row['prompt_tokens'])
            if not torch.isfinite(value):
                raise FloatingPointError('Nonfinite forward loss')
            losses.append(value.detach().float().item())
            scaler.scale(value/len(rows)).backward()
        scaler.unscale_(optimizer)
        finite = all(torch.isfinite(p.grad).all().item() for p in parameters if p.grad is not None)
        if finite:
            norm = torch.nn.utils.clip_grad_norm_(parameters, 1., error_if_nonfinite=True)
            before = scaler.get_scale()
            scaler.step(optimizer); scaler.update()
            if scaler.get_scale() < before:
                raise FloatingPointError('Unexpected skipped optimizer update')
            optimizer.zero_grad(set_to_none=True)
            return losses, float(norm)
        before = scaler.get_scale()
        scaler.step(optimizer)  # GradScaler skips this step because it found nonfinite gradients.
        scaler.update()
        after = scaler.get_scale()
        if after >= before:
            raise FloatingPointError('AMP did not back off after nonfinite gradients')
        print(json.dumps(dict(time=now(), event='amp_overflow_retry', attempt=attempt+1,
            prior_scale=before, new_scale=after, optimizer_update_counted=False,
            sample_ids=[r['sample_id'] for r in rows])), flush=True)
    raise FloatingPointError('Same example overflowed after eight AMP retries')


def run(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    if shutil.disk_usage(args.output.parent).free < 12*1024**3:
        raise RuntimeError('EAGL disk reserve reached')
    source = json.loads((args.adapter/'continuation.json').read_text())
    conversion = json.loads((args.adapter/'conversion.json').read_text())
    config = json.loads((args.adapter/'source-adapter-config.json').read_text())
    if sha(args.data/'train.jsonl') != source['training_data_sha256']:
        raise ValueError('Different training data')
    if source['adapter_sha256'] != conversion['source_adapter_sha256']:
        raise ValueError('Converted adapter has a different Mac checkpoint')
    if sha(args.adapter/'adapter_model.safetensors') != conversion['output_adapter_sha256']:
        raise ValueError('Converted weights changed')
    if config['num_layers'] != 2 or config['lora_parameters']['rank'] != 16:
        raise ValueError('Unexpected adapter configuration for this continuation')
    if not args.smoke:
        memory = json.loads(args.smoke_result.read_text())
        if not (memory['completed'] and memory['smoke_only'] and
                memory['trainer_source_sha256'] == sha(__file__) and
                memory['model_config_sha256'] == sha(args.model/'config.json') and
                memory['training_data_sha256'] == source['training_data_sha256'] and
                memory['peak_gib'] <= args.memory_gib and
                memory['attention_source_sha256'] == sha(Path(__file__).with_name('turing_attention_v1.py')) and
                memory['loss_source_sha256'] == sha(Path(__file__).with_name('qwen_torch_loss.py'))):
            raise ValueError('Memory check does not authorize this continuation')
    rows = read_rows(args.data/'train.jsonl', 'train')
    remaining = continuation_order(rows, source)
    if len(rows) != config['iterations'] or len(rows) != 1743:
        raise ValueError('Different planned epoch')
    validation = read_rows(args.data/'validation.jsonl', 'validation')
    by_id = {r['sample_id']:r for r in validation}
    valid = [by_id[i] for i in config['validation_sample_ids']]
    if args.smoke:
        total = sorted(rows, key=lambda r:len(r['tokens']), reverse=True)[:2]
        completion = sorted(rows, key=lambda r:len(r['tokens'])-r['prompt_tokens'], reverse=True)[:2]
        work = total+completion
    else:
        work = remaining
    # Bind by GPU UUID so CUDA enumeration cannot select another user's GPU.
    gpu = idle_gpu(args.gpu)
    os.environ['CUDA_VISIBLE_DEVICES'] = gpu['uuid']
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    import torch
    from peft import PeftModel, prepare_model_for_kbit_training, get_peft_model_state_dict
    from safetensors.torch import load_file
    from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
    torch.set_num_threads(2)
    torch.manual_seed(source['seed'])
    torch.cuda.set_per_process_memory_fraction(args.memory_gib*1024**3/
        torch.cuda.get_device_properties(0).total_memory, 0)
    args.output.mkdir(parents=True, exist_ok=False)
    metadata = dict(started_at=now(), gpu=gpu, model=str(args.model.resolve()),
         model_config_sha256=sha(args.model/'config.json'),
         source_adapter_sha256=source['adapter_sha256'],
         converted_adapter_sha256=conversion['output_adapter_sha256'],
         source_mac_step=source['checkpoint_step'], training_data_sha256=source['training_data_sha256'],
         trainer_source_sha256=sha(__file__), loss_source_sha256=sha(Path(__file__).with_name('qwen_torch_loss.py')),
         attention_backend='explicit_KV_expansion_efficient_SDPA', attention_source_sha256=sha(Path(__file__).with_name('turing_attention_v1.py')),
         optimizer_reset=True, base_quantization_changed='MLX affine4 to CUDA NF4 double-quantized',
         bit_identical_resume=False, smoke_only=args.smoke, memory_budget_gib=args.memory_gib,
         planned_local_updates=len(work), batch_size=1, gradient_accumulation=1,
         validation_sample_ids=config['validation_sample_ids'], final_test_used=False,
         native_execution=False, quality_claim=False)
    save(args.output/'run-config.json', metadata)
    tokenizer = AutoTokenizer.from_pretrained(str(args.model), local_files_only=True)
    for row in work+valid:
        full = tokenizer.apply_chat_template(row['messages'], add_generation_prompt=False,
                    enable_thinking=False, return_dict=False)
        prompt = tokenizer.apply_chat_template(row['messages'][:-1], add_generation_prompt=True,
                    enable_thinking=False, return_dict=False)
        if full != row['tokens'] or len(prompt) != row['prompt_tokens'] or full[:len(prompt)] != prompt:
            raise ValueError('Tokenizer/template mismatch')
    from .turing_attention_v1 import install
    install()
    model = AutoModelForCausalLM.from_pretrained(str(args.model), local_files_only=True,
        device_map={'':0}, torch_dtype=torch.float16, attn_implementation='sdpa',
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16))
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True,
                    gradient_checkpointing_kwargs={'use_reentrant':False})
    model = PeftModel.from_pretrained(model, str(args.adapter), is_trainable=True, local_files_only=True)
    model.config.use_cache = False
    actual = get_peft_model_state_dict(model)
    saved = load_file(str(args.adapter/'adapter_model.safetensors'))
    if actual.keys() != saved.keys() or not all(
            torch.equal(actual[k].detach().cpu(), saved[k]) for k in saved):
        raise ValueError('Warm-start adapter weights did not load exactly')
    parameters = [p for p in model.parameters() if p.requires_grad]
    count = sum(p.numel() for p in parameters)
    if count != config['trainable_parameters'] or count != 1835008:
        raise ValueError('Unexpected trainable parameters')
    save(args.output/'adapter-loaded.json', dict(verified_at=now(), tensors=len(saved),
         exact_tensor_match=True, trainable_parameters=count,
         source_mac_step=source['checkpoint_step'], quality_claim=False))
    optimizer = torch.optim.AdamW(parameters, lr=1e-4, weight_decay=.01)
    scaler = torch.amp.GradScaler('cuda', init_scale=65536.)
    model.train();started=time.monotonic();completed=[]
    with (args.output/'metrics.jsonl').open('x', buffering=1) as log:
        for local_step, row in enumerate(work, 1):
            global_step = source['checkpoint_step']+local_step
            lr = learning_rate(global_step)
            for group in optimizer.param_groups:
                group['lr'] = lr
            tick = time.monotonic()
            losses, norm = update_group(model, optimizer, [row], 'cuda:0', scaler=scaler)
            torch.cuda.synchronize()
            peak = torch.cuda.max_memory_allocated()/1024**3
            if peak > args.memory_gib or not math.isfinite(norm) or norm <= 0:
                raise ValueError('Update failed memory/finite-gradient/nonzero-gradient checks')
            completed.append(row['sample_id'])
            metric = dict(time=now(), global_step=global_step, local_step=local_step,
                 sample_id=row['sample_id'], tokens=len(row['tokens']), loss=losses[0],
                 gradient_norm=norm, learning_rate=lr, seconds=time.monotonic()-tick,
                 peak_gib=peak, gradient_scale=scaler.get_scale(), smoke_only=args.smoke)
            log.write(json.dumps(metric)+'\n');print(json.dumps(metric), flush=True)
            current = get_peft_model_state_dict(model)
            changed = any(not torch.equal(current[k].detach().cpu(), saved[k]) for k in saved)
            if not changed:
                raise ValueError('Optimizer did not change the loaded adapter')
            if local_step == 5 or global_step % 25 == 0 or local_step == len(work):
                state = dict(global_step=global_step, local_updates=local_step,
                     source_mac_step=source['checkpoint_step'],
                     completed_sample_ids=source['completed_sample_ids']+completed,
                     training_data_sha256=source['training_data_sha256'],
                     source_adapter_sha256=source['adapter_sha256'],
                     planned_global_updates=1743, smoke_only=args.smoke,
                     model_config_sha256=metadata['model_config_sha256'],
                     optimizer_state_saved=True, scaler_state_saved=True, rng_state_saved=True,
                     mac_to_eagle_optimizer_reset=True, quality_claim=False)
                dest = args.output/'checkpoints'/f'step-{global_step:05d}'
                checkpoint(model, optimizer, scaler, dest, state)
                if local_step >= 5 and not args.smoke and not (args.output/'ready-for-handoff.json').exists():
                    save(args.output/'ready-for-handoff.json', dict(verified_at=now(),
                         completed_local_updates=local_step, global_step=global_step,
                         checkpoint=str(dest.resolve()), adapter_loaded_exactly=True,
                         checkpoint_reloaded_exactly=True, peak_gib=peak,
                         mac_training_may_be_stopped=True, quality_claim=False))
            if (not args.smoke and (global_step % 200 == 0 or global_step == 1743)) or (args.smoke and local_step == len(work)):
                model.eval();values=[]
                selected = [max(validation, key=lambda r:len(r['tokens']))] if args.smoke else valid
                with torch.no_grad(), torch.autocast('cuda', dtype=torch.float16):
                    for item in selected:
                        value = completion_loss(model, torch.tensor([item['tokens']], dtype=torch.long,
                            device='cuda:0'), item['prompt_tokens'])
                        values.append(value.float().item())
                if not all(math.isfinite(x) for x in values):
                    raise ValueError('Nonfinite validation loss')
                if torch.cuda.max_memory_allocated()/1024**3 > args.memory_gib:
                    raise MemoryError('Validation exceeded the memory budget')
                result = dict(time=now(), global_step=global_step,
                     validation_loss=sum(values)/len(values), validation_samples=len(values),
                     maximum_tokens=max(len(r['tokens']) for r in selected), smoke_only=args.smoke)
                log.write(json.dumps(result)+'\n');print(json.dumps(result), flush=True)
                if not args.smoke:
                    save(dest/'validation.json', result)
                model.train()
            torch.cuda.empty_cache()
    if not args.smoke:
        if source['completed_sample_ids']+completed != [r['sample_id'] for r in
                [rows[i] for i in random.Random(source['seed']).sample(range(len(rows)), len(rows))]]:
            raise ValueError('Completed history does not cover the original epoch exactly once')
    save(args.output/'training-result.json', dict(metadata, completed=True,
         completed_at=now(), local_updates=len(work), final_global_step=global_step,
         seconds=time.monotonic()-started, peak_gib=torch.cuda.max_memory_allocated()/1024**3,
         adapter_changed=True, checkpoint_roundtrip_verified=True,
         quality_claim=False, manual_behavioral_evaluation_required=True))


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['model','data','adapter','output']:
        p.add_argument('--'+name, type=Path, required=True)
    p.add_argument('--gpu', type=int, required=True)
    p.add_argument('--smoke', action='store_true')
    p.add_argument('--smoke-result', type=Path)
    p.add_argument('--memory-gib', type=float, default=9.5)
    a=p.parse_args()
    if not 0<a.memory_gib<=9.5 or (not a.smoke and not a.smoke_result):
        raise ValueError('Require a bounded memory budget and completed smoke before continuation')
    run(a)
