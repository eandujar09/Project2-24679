"""Fresh-base, eight-layer correction QLoRA on an explicitly idle EAGL GPU."""
import argparse
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import random
import time
from .qwen_eagle_training import read_rows,idle_gpu,validation_subset
from .eagle_continuation_v3 import checkpoint,update_group,now,save,sha
from .qwen_torch_loss import completion_loss


def run(a):
    if a.output.exists():raise FileExistsError(a.output)
    rows=read_rows(a.data/'train.jsonl','train');validation=read_rows(a.data/'validation.jsonl','validation')
    groups=[[r for r in validation if r['source_type']==kind] for kind in ('new_correction','replay')]
    valid=[r for group in groups if group for r in validation_subset(group,32)]
    sources={name:sha(Path(__file__).with_name(name)) for name in
             ('correction_training.py','eagle_continuation_v3.py','qwen_torch_loss.py','turing_attention_v1.py')}
    training_sha=sha(a.data/'train.jsonl');validation_sha=sha(a.data/'validation.jsonl')
    if not a.smoke:
        smoke=json.loads(a.smoke_result.read_text())
        if not (smoke['completed'] and smoke['smoke_only'] and smoke['sources']==sources
                and smoke['train_sha256']==training_sha and smoke['validation_sha256']==validation_sha
                and smoke['layers']==a.layers and smoke['rank']==a.rank and smoke['peak_gib']<=9.5):
            raise ValueError('Require matching successful final-dataset capacity test')
    gpu=idle_gpu(a.gpu);os.environ['CUDA_VISIBLE_DEVICES']=gpu['uuid'];os.environ['TOKENIZERS_PARALLELISM']='false'
    import torch
    from peft import prepare_model_for_kbit_training,get_peft_model,LoraConfig
    from transformers import AutoModelForCausalLM,AutoTokenizer,BitsAndBytesConfig
    from .turing_attention_v1 import install
    torch.set_num_threads(2);torch.manual_seed(24679);random.seed(24679)
    torch.cuda.set_per_process_memory_fraction(9.5*1024**3/torch.cuda.get_device_properties(0).total_memory,0)
    tokenizer=AutoTokenizer.from_pretrained(a.model,local_files_only=True)
    for row in rows+validation:
        tokens=tokenizer.apply_chat_template(row['messages'],enable_thinking=False,add_generation_prompt=False,return_dict=False)
        prompt=tokenizer.apply_chat_template(row['messages'][:-1],enable_thinking=False,add_generation_prompt=True,return_dict=False)
        if tokens!=row['tokens'] or len(prompt)!=row['prompt_tokens'] or tokens[:len(prompt)]!=prompt:
            raise ValueError('Pinned tokenizer mismatch')
    install()
    model=AutoModelForCausalLM.from_pretrained(a.model,local_files_only=True,device_map={'':0},dtype=torch.float16,
        attn_implementation='sdpa',quantization_config=BitsAndBytesConfig(load_in_4bit=True,
        bnb_4bit_quant_type='nf4',bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.float16))
    model=prepare_model_for_kbit_training(model,use_gradient_checkpointing=True,gradient_checkpointing_kwargs={'use_reentrant':False})
    count=model.config.num_hidden_layers
    model=get_peft_model(model,LoraConfig(r=a.rank,lora_alpha=2*a.rank,lora_dropout=0.,bias='none',
        task_type='CAUSAL_LM',target_modules=['q_proj','k_proj','v_proj','o_proj','gate_proj','up_proj','down_proj'],
        layers_to_transform=list(range(count-a.layers,count)),layers_pattern='layers'))
    model.config.use_cache=False
    parameters=[p for p in model.parameters() if p.requires_grad]
    optimizer=torch.optim.AdamW(parameters,lr=5e-5,weight_decay=.01)
    scaler=torch.amp.GradScaler('cuda',init_scale=65536.)
    rng=random.Random(24679);order=[]
    if a.smoke:
        order=sorted(rows,key=lambda r:len(r['tokens']),reverse=True)[:2]+sorted(rows,key=lambda r:len(r['tokens'])-r['prompt_tokens'],reverse=True)[:2]
    else:
        for epoch in range(2):
            shuffled=list(rows);rng.shuffle(shuffled);order+=shuffled
    a.output.mkdir(parents=True,exist_ok=False)
    config=dict(started_at=now(),gpu=gpu,base=str(a.model.resolve()),model_config_sha256=sha(a.model/'config.json'),
        train_sha256=training_sha,validation_sha256=validation_sha,sources=sources,layers=a.layers,rank=a.rank,
        trainable_parameters=sum(p.numel() for p in parameters),initialization='fresh_base_new_adapter',
        epochs=0 if a.smoke else 2,smoke_only=a.smoke,updates=len(order),training_rows=len(rows),seed=24679,
        validation_sample_ids=[r['sample_id'] for r in valid],learning_rate=5e-5,final_test_read=False,native_execution=False,
        packages={p:importlib.metadata.version(p) for p in ('torch','transformers','peft','bitsandbytes')})
    save(a.output/'run-config.json',config)
    completed=[];best=None;started=time.monotonic();model.train()
    with (a.output/'metrics.jsonl').open('x',buffering=1) as log:
        for step,row in enumerate(order,1):
            warmup=max(1,round(len(order)*.05))
            progress=max(0,(step-warmup)/max(1,len(order)-warmup))
            factor=step/warmup if step<=warmup else .2+.4*(1+math.cos(math.pi*progress))
            for group in optimizer.param_groups:group['lr']=5e-5*factor
            tick=time.monotonic();losses,norm=update_group(model,optimizer,[row],'cuda:0',scaler=scaler)
            torch.cuda.synchronize();peak=torch.cuda.max_memory_allocated()/1024**3
            if peak>9.5 or not math.isfinite(norm) or norm<=0:raise ValueError('Memory/gradient check failed')
            completed.append(row['sample_id'])
            metric=dict(time=now(),step=step,sample_id=row['sample_id'],loss=losses[0],tokens=len(row['tokens']),
                        gradient_norm=norm,seconds=time.monotonic()-tick,peak_gib=peak,learning_rate=5e-5*factor)
            log.write(json.dumps(metric)+'\n');print(json.dumps(metric),flush=True)
            should_validate=(step==len(order) or (not a.smoke and step%400==0))
            if step%100==0 or should_validate:
                destination=a.output/'checkpoints'/f'step-{step:05d}'
                checkpoint(model,optimizer,scaler,destination,dict(global_step=step,completed_sample_ids=completed,
                    planned_global_updates=len(order),train_sha256=training_sha,initialization='fresh_base_new_adapter',
                    smoke_only=a.smoke,optimizer_state_saved=True,scaler_state_saved=True,rng_state_saved=True))
            if should_validate:
                selected=[max(validation,key=lambda r:len(r['tokens']))] if a.smoke else valid
                model.eval();values=[]
                with torch.no_grad(),torch.autocast('cuda',dtype=torch.float16):
                    for item in selected:
                        value=completion_loss(model,torch.tensor([item['tokens']],dtype=torch.long,device='cuda:0'),item['prompt_tokens'])
                        values.append(value.float().item())
                if not all(math.isfinite(v) for v in values):raise ValueError('Nonfinite validation loss')
                peak=torch.cuda.max_memory_allocated()/1024**3
                if peak>9.5:raise MemoryError('Validation exceeds budget')
                record=dict(time=now(),step=step,validation_loss=sum(values)/len(values),samples=len(values),
                            checkpoint=str(destination.resolve()),adapter_sha256=sha(destination/'adapter_model.safetensors'),peak_gib=peak)
                save(destination/'validation.json',record);log.write(json.dumps(record)+'\n');print(json.dumps(record),flush=True)
                if best is None or record['validation_loss']<best['validation_loss']:
                    best=record;save(a.output/'selected-checkpoint.json',dict(best,selection='lowest_validation_loss',evaluation_used=False))
                model.train()
            torch.cuda.empty_cache()
    save(a.output/'training-result.json',dict(config,completed=True,completed_at=now(),seconds=time.monotonic()-started,
        peak_gib=torch.cuda.max_memory_allocated()/1024**3,selected_checkpoint=best,quality_claim=False,
        checkpoint_roundtrip_verified=True,behavioral_comparison_pending=True))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('model','data','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--gpu',type=int,required=True);p.add_argument('--layers',type=int,default=8);p.add_argument('--rank',type=int,default=16)
    p.add_argument('--smoke',action='store_true');p.add_argument('--smoke-result',type=Path)
    a=p.parse_args()
    if not a.smoke and not a.smoke_result:raise ValueError('Capacity test required')
    run(a)
