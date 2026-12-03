# Model card · Simulation Studio Mechanical assistant

[Model card and downloadable LoRA adapter on Hugging Face](https://huggingface.co/cmuchancel/simulation-studio-qwen3-4b-mechanical-lora)

**Artifact:** [Fine-tuned LoRA adapter](adapter/adapter_model.safetensors) · [PEFT configuration](adapter/adapter_config.json) · [training record](training-record.json) · [hosted integration record](studio-integration.json)

The student model proposes one structured reply or tool call at a time for guided static structural setup. Its input combines the user’s message, CAD face descriptors, selected faces, confirmed conditions, pending proposals, and prior tool observations. Studio validates the proposed action and asks for approval before changing a condition. The user decides whether the physical assumptions are appropriate.

| Model | Role in the project |
| --- | --- |
| Sol | Teacher for synthetic setup conversations and primary assistant in the hosted prototype. |
| Qwen3-4B-Instruct-2507 plus our adapter | Experimental guided Mechanical assistant trained to reproduce reviewed replies and tool calls. |
| Codex | Personal-account chat in the local grader edition. The December bracket walkthrough used this provider. |

## Training and artifact identity

We performed supervised fine-tuning with a fresh LoRA adapter and a quantized base. We trained on **1,683 assistant turns over two epochs**, using completion-only loss. The adapter has rank 16, alpha 32 and 7,340,032 trainable parameters in the last eight transformer layers. The learning rate was 0.00005. The selection metric was loss on 64 sampled turns from a separate 306-turn validation split. The lowest recorded selection loss was 0.4413 at update 3,366. See the [dataset card](../data/) and [training code and reproduction instructions](../../experiments/).

The base is [Qwen/Qwen3-4B-Instruct-2507 at cdbee75](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/tree/cdbee75f17c01a7cc42f958dc650907174af0554). The included adapter is the full trained weight artifact. Download the base separately to load it. The adapter weight SHA-256 is `fc8b47529ad5c81f3b95cf2cfd42e8862413d37e82af61bb6cdd2d4d18079945`. The PEFT configuration names the public pinned base in place of the lab filesystem path. The [base license](adapter/BASE-LICENSE.txt) is Apache 2.0. The team supplies its adapter for course inspection and reproduction.

## Evaluation and errors

On the same 32 held-out multi-turn tasks, original Qwen completed **5/32** and fine-tuned Qwen completed **17/32**. Each task had a simulated participant and expected saved setup states. A passing conversation could contain a corrected mistake. In a post-hoc review, seven of the trained passes were clean. Trained Qwen completed all four force-reversal/unit-conversion cases, but only one of four ambiguous-down cases and one of four remove-and-restore cases. [Paired reviews and transcripts](../data/evaluation/)

These scores compare original and fine-tuned Qwen using the training runtime. They measure setup completion on four unseen bracket geometries. They do not measure stress accuracy, physical correctness, or relative performance against Sol.

## How it worked in Studio

The team merged the adapter into the base and quantized it to Q4_K_M for the lab machine. Studio identifies the expected model and tokenizer, sends the current state to a loopback Ollama service, and routes the returned decision through the shared approval and tool code. In the saved hosted session Qwen proposed and saved a fixed support on Face 7. It later guessed what “downward” meant and failed to complete the intended force sequence. The integration record shows the user prompt, response and saved conditions after each turn. The quantized deployment has this integration evidence and no separate 32-task benchmark. [Implementation](../../gradio_app/qwen_model.py) · [Deployment identity](deployment.json) · [Host configuration](../../docs/TRAINED_QWEN.md)

Use this model for supervised trials of guided Mechanical setup. Vision, Fluent and thermal setup are outside its trained scope. A qualified user should review geometry, loads, constraints and interpretation before relying on an analysis.
