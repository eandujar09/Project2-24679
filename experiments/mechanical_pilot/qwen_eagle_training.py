"""Separately versioned single-GPU QLoRA trainer; never auto-select a busy GPU.

Official references:
https://huggingface.co/docs/peft/developer_guides/quantization
https://huggingface.co/docs/peft/package_reference/lora
Only reviewed training rows are optimized. Validation is for development loss;
this trainer never reads the final test split or calls a simulation worker.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import time


def stamp():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2) + '\n')


def read_rows(path, split):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()]
    if not rows or any(row['split'] != split for row in rows):
        raise ValueError('Expected nonempty ' + split + ' split')
    for row in rows:
        if not 1 <= row['prompt_tokens'] < len(row['tokens']) <= 12288:
            raise ValueError('Invalid or overlength token sequence')
    return rows


def idle_gpu(index):
    """Read-only preflight; fail before importing torch or allocating CUDA."""
    info = subprocess.check_output(['nvidia-smi', '-i', str(index),
        '--query-gpu=uuid,memory.free,memory.total,utilization.gpu',
        '--format=csv,noheader,nounits'], text=True).strip().split(',')
    uuid, free, total, utilization = [s.strip() for s in info]
    apps = subprocess.check_output(['nvidia-smi', '--query-compute-apps=gpu_uuid,pid',
        '--format=csv,noheader,nounits'], text=True)
    if int(free) < 10240 or int(utilization) > 5 or any(
            line.split(',')[0].strip() == uuid for line in apps.splitlines()):
        raise RuntimeError('Selected GPU is not idle; no job started')
    return dict(uuid=uuid, free_mib=int(free), total_mib=int(total),
                utilization_percent=int(utilization), checked_at=stamp())


def validation_subset(rows, limit):
    from collections import defaultdict, deque
    buckets = defaultdict(deque)
    for row in rows:
        buckets[(row['family'], row.get('action') or 'reply')].append(row)
    selected = []
    while len(selected) < min(limit, len(rows)):
        for key in sorted(buckets):
            if buckets[key] and len(selected) < limit:
                selected.append(buckets[key].popleft())
    return selected


def update_group(model, optimizer, rows, device, *, scaler=None, head_chunk=128):
    """One optimizer update averaged over complete unpadded conversations."""
    from contextlib import nullcontext
    import torch
    from .qwen_torch_loss import completion_loss
    if not rows:
        raise ValueError('Empty accumulation group')
    optimizer.zero_grad(set_to_none=True)
    losses = []
    for row in rows:
        tokens = torch.tensor([row['tokens']], dtype=torch.long, device=device)
        context = torch.autocast('cuda', dtype=torch.float16) if scaler else nullcontext()
        with context:
            value = completion_loss(model, tokens, row['prompt_tokens'], chunk_size=head_chunk)
        if not torch.isfinite(value):
            raise ValueError('Nonfinite training loss')
        losses.append(value.detach().float().item())
        if scaler:
            scaler.scale(value / len(rows)).backward()
        else:
            (value / len(rows)).backward()
    if scaler:
        scaler.unscale_(optimizer)
    trainable = [p for p in model.parameters() if p.requires_grad]
    norm = torch.nn.utils.clip_grad_norm_(trainable, 1.0, error_if_nonfinite=True)
    if scaler:
        before = scaler.get_scale()
        scaler.step(optimizer)
        scaler.update()
        if scaler.get_scale() < before:
            raise FloatingPointError('Optimizer update skipped by gradient scaler')
    else:
        optimizer.step()
    optimizer.zero_grad(set_to_none=True)
    return losses, float(norm)


def train(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    if not args.smoke:
        if args.epochs < 1 or not args.smoke_result:
            raise ValueError('Full training requires a completed memory check and full epochs')
        smoke = json.loads(args.smoke_result.read_text())
        if not (smoke['completed'] and smoke['smoke_only'] and
                smoke['model_config_sha256'] == digest(args.model/'config.json') and
                smoke['layers'] == args.layers and smoke['rank'] == args.rank and
                smoke['trainer_source_sha256'] == digest(__file__) and
                smoke['loss_source_sha256'] == digest(Path(__file__).with_name('qwen_torch_loss.py'))):
            raise ValueError('Memory check does not match this candidate and trainer')
    data = read_rows(args.data/'train.jsonl', 'train')
    valid = [] if args.smoke else validation_subset(
        read_rows(args.data/'validation.jsonl', 'validation'), args.validation_samples)
    if not args.smoke and len({(r['batch'], r['case_id']) for r in data}) < 10:
        raise ValueError('Insufficient reviewed conversations for full training')
    if shutil.disk_usage(args.output.parent).free < 12*1024**3:
        raise RuntimeError('Less than 12 GiB free storage')
    gpu = idle_gpu(args.gpu)
    os.environ['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from .qwen_torch_loss import completion_loss
    torch.set_num_threads(2)
    torch.manual_seed(24679)
    torch.cuda.set_per_process_memory_fraction(args.memory_gib*1024**3 /
        torch.cuda.get_device_properties(0).total_memory, 0)
    tokenizer = AutoTokenizer.from_pretrained(str(args.model), local_files_only=True)
    for row in data + valid:
        prompt = tokenizer.apply_chat_template(row['messages'][:-1], enable_thinking=False,
            add_generation_prompt=True, return_dict=False)
        full = tokenizer.apply_chat_template(row['messages'], enable_thinking=False,
            add_generation_prompt=False, return_dict=False)
        if full != row['tokens'] or len(prompt) != row['prompt_tokens'] or full[:len(prompt)] != prompt:
            raise ValueError('Tokenized data does not match this model template')
    config = json.loads((args.model/'config.json').read_text())
    layers = config['num_hidden_layers']
    if config['model_type'] != 'qwen3' or not 1 <= args.layers <= layers:
        raise ValueError('Unsupported architecture or layer selection')
    keys = ['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj']
    model = AutoModelForCausalLM.from_pretrained(str(args.model), local_files_only=True,
        device_map={'': 0}, torch_dtype=torch.float16, attn_implementation='sdpa',
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16))
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True,
        gradient_checkpointing_kwargs={'use_reentrant': False})
    model = get_peft_model(model, LoraConfig(r=args.rank, lora_alpha=2*args.rank,
        lora_dropout=0.0, bias='none', task_type='CAUSAL_LM', target_modules=keys,
        layers_to_transform=list(range(layers-args.layers, layers)), layers_pattern='layers'))
    model.config.use_cache = False
    optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad],
        lr=args.learning_rate, weight_decay=.01)
    scaler = torch.amp.GradScaler('cuda')
    args.output.mkdir(parents=True, exist_ok=False)
    updates_per_epoch = math.ceil(len(data)/args.accumulate)
    total_updates = 2 if args.smoke else updates_per_epoch*args.epochs
    if not 0 <= args.warmup < total_updates:
        raise ValueError('Warmup must be shorter than the requested run')
    metadata = dict(created_at=stamp(), model=str(args.model.resolve()),
        model_config_sha256=digest(args.model/'config.json'), gpu=gpu,
        source_train_sha256=digest(args.data/'train.jsonl'), layers=args.layers,
        rank=args.rank, peft_alpha=2*args.rank, target_modules=keys,
        epochs=args.epochs if not args.smoke else 0, smoke_only=args.smoke,
        training_rows=len(data), batch_size=1, accumulate=args.accumulate,
        updates=total_updates, learning_rate=args.learning_rate, warmup=args.warmup,
        validation_sample_ids=[r['sample_id'] for r in valid],
        trainable_parameters=sum(p.numel() for p in model.parameters() if p.requires_grad),
        max_memory_gib=args.memory_gib, trainer_source_sha256=digest(__file__),
        loss_source_sha256=digest(Path(__file__).with_name('qwen_torch_loss.py')),
        packages={p:importlib.metadata.version(p) for p in ['torch','transformers','peft','bitsandbytes']},
        final_test_read=False, native_execution=False)
    save(args.output/'run-config.json', metadata)
    rng = random.Random(24679)
    step = 0
    started = time.monotonic()
    model.train()
    with (args.output/'metrics.jsonl').open('x', buffering=1) as log:
        for epoch in range(1 if args.smoke else args.epochs):
            order = list(data)
            if args.smoke:
                order.sort(key=lambda r:len(r['tokens']), reverse=True)
                order = (order*math.ceil(2*args.accumulate/len(order)))[:2*args.accumulate]
            else:
                rng.shuffle(order)
            for start in range(0, len(order), args.accumulate):
                step += 1
                progress = (step-args.warmup)/max(1, total_updates-args.warmup)
                factor = step/args.warmup if step <= args.warmup else .2+.4*(1+math.cos(math.pi*progress))
                for group in optimizer.param_groups:
                    group['lr'] = args.learning_rate*factor
                rows = order[start:start+args.accumulate]
                tick = time.monotonic()
                losses, norm = update_group(model, optimizer, rows, 'cuda:0', scaler=scaler)
                peak = torch.cuda.max_memory_allocated()/1024**3
                record = dict(time=stamp(), step=step, epoch=epoch+1,
                    sample_ids=[r['sample_id'] for r in rows], losses=losses,
                    gradient_norm=norm, seconds=time.monotonic()-tick, peak_gib=peak)
                log.write(json.dumps(record)+'\n')
                print(json.dumps(record), flush=True)
                if peak > args.memory_gib:
                    raise MemoryError('Declared training memory budget exceeded')
                if not args.smoke and (step % args.validation_every == 0 or step == total_updates):
                    model.eval()
                    values = []
                    with torch.no_grad(), torch.autocast('cuda', dtype=torch.float16):
                        for row in valid:
                            value = completion_loss(model, torch.tensor([row['tokens']],
                                dtype=torch.long, device='cuda:0'), row['prompt_tokens'])
                            values.append(value.float().item())
                    if not all(math.isfinite(v) for v in values):
                        raise ValueError('Nonfinite validation loss')
                    if torch.cuda.max_memory_allocated()/1024**3 > args.memory_gib:
                        raise MemoryError('Validation exceeded the declared memory budget')
                    checkpoint = args.output/'checkpoints'/f'step-{step:05d}'
                    model.save_pretrained(checkpoint)
                    save(checkpoint/'validation.json', dict(step=step, validation_loss=sum(values)/len(values),
                        validation_samples=len(values), source_train_sha256=metadata['source_train_sha256']))
                    model.train()
                torch.cuda.empty_cache()
    model.save_pretrained(args.output/'adapter')
    save(args.output/'training-result.json', dict(metadata, completed=True,
        completed_at=stamp(), actual_updates=step, seconds=time.monotonic()-started,
        peak_gib=torch.cuda.max_memory_allocated()/1024**3,
        quality_claim='Optimizer/memory evidence only. Separate held-out conversation evaluation is required.'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--gpu', type=int, required=True)
    parser.add_argument('--layers', type=int, required=True)
    parser.add_argument('--rank', type=int, default=16)
    parser.add_argument('--epochs', type=int, default=2)
    parser.add_argument('--learning-rate', type=float, default=1e-4)
    parser.add_argument('--accumulate', type=int, default=4)
    parser.add_argument('--warmup', type=int, default=0)
    parser.add_argument('--validation-samples', type=int, default=32)
    parser.add_argument('--validation-every', type=int, default=100)
    parser.add_argument('--memory-gib', type=float, default=9.5)
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--smoke-result', type=Path)
    args = parser.parse_args()
    if args.accumulate < 1 or args.rank < 1 or not 0 < args.memory_gib <= 9.5:
        raise ValueError('Invalid training parameters')
    train(args)
