"""Generate one Mechanical setup response using the released PEFT checkpoint."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    parser.add_argument('--example', type=Path, default=here.parent / 'data' / 'example-turn.json')
    parser.add_argument('--max-new-tokens', type=int, default=768)
    args = parser.parse_args()
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    adapter = here / 'adapter'
    config = json.loads((adapter / 'adapter_config.json').read_text())
    base, revision = config['base_model_name_or_path'], config['revision']
    messages = json.loads(args.example.read_text())['messages']
    tokenizer = AutoTokenizer.from_pretrained(base, revision=revision)
    model = AutoModelForCausalLM.from_pretrained(base, revision=revision, device_map='auto', dtype='auto')
    model = PeftModel.from_pretrained(model, str(adapter)).eval()
    prompt = tokenizer.apply_chat_template(messages[:-1], tokenize=True, add_generation_prompt=True,
                                            enable_thinking=False, return_tensors='pt')
    prompt = prompt.to(model.get_input_embeddings().weight.device)
    with torch.inference_mode():
        output = model.generate(input_ids=prompt, attention_mask=torch.ones_like(prompt),
                                max_new_tokens=args.max_new_tokens, do_sample=False)
    print(tokenizer.decode(output[0, prompt.shape[1]:], skip_special_tokens=True))


if __name__ == '__main__':
    main()
