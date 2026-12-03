# Model card · Simulation Studio Mechanical assistant

[Model card and downloadable LoRA adapter on Hugging Face](https://huggingface.co/cmuchancel/simulation-studio-qwen3-4b-mechanical-lora)

**Artifact:** [Fine-tuned LoRA adapter](adapter/adapter_model.safetensors) · [PEFT configuration](adapter/adapter_config.json) · [training record](training-record.json)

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

On the same 32 held-out multi-turn tasks, original Qwen completed **5/32** and fine-tuned Qwen completed **17/32**. Only seven of the 17 trained passes were rated clean in the follow-up review. The comparison used the training runtime and did not include Sol. [Paired reviews and transcripts](../data/evaluation/)

## Intended use, scope, and limitations

Use the adapter in Studio’s guided Ansys Mechanical workflow to help a user set up a linear static analysis on a single solid bracket. It reads text, CAD face descriptors, the current face selection, and saved conditions. It can propose a fixed support, edit a force or pressure, or ask for a missing setting. The user reviews the highlighted face, load direction, magnitude, and units before confirming. Screenshot interpretation, autonomous operation, Fluent, and thermal analysis are outside its trained scope.

**Geometry coverage.** The dataset contains filleted L, perforated L, gusseted L, and U brackets. Each family contributed one previously unseen part to the test, with eight interaction patterns per part. The results cover variations within these families. Performance on unfamiliar part shapes, multi-part assemblies, contact, and nonlinear analysis remains untested. [Dataset and split details](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup)

**What failed in held-out conversations**

- **Missing direction.** Qwen completed all four tasks that asked it to reverse an existing force and convert its units. It completed only one of four when the user described the force as “downward.” Even in that pass, the simulated user eventually supplied the global −Z vector. Qwen never asked which axis “down” meant. [Ambiguous-direction review](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup/blob/main/evaluation/trained/C32-13-ambiguous_down/review.json)
- **Restoring a removed load.** Qwen completed one of four tasks that removed and restored a force. In one failed case, the user supplied the new magnitude of 323 N and repeatedly identified the free end. Qwen kept selecting the bottom face. Studio’s confirmation step kept the rejected load out of the saved setup. [Load-restoration review](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup/blob/main/evaluation/trained/C32-13-remove_restore/review.json)
- **Following a setup through several turns.** Qwen completed one of four step-by-step setups. In a separate rejection task, it described the requested force as proposed across 20 replies without calling the proposal tool. The user had nothing to confirm. Check the preview and the saved conditions when acting on a chat reply. [Step-by-step review](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup/blob/main/evaluation/trained/C32-16-stepwise/review.json) · [Missing tool call](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup/blob/main/evaluation/trained/C32-13-reject_pending/review.json)

**What the score measures.** The tests used simulated users and checked the saved setup. A conversation could pass after a correction. No native solver ran in these tests, so stress accuracy, mesh convergence, physical validity, and usability with real engineers remain unverified by this benchmark.

## How it worked in Studio

The team merged the adapter into the base and quantized it to Q4_K_M for the lab machine. Studio identifies the expected model and tokenizer, sends the current state to a loopback Ollama service, and routes the returned decision through the shared approval and tool code. The 32-task benchmark used the training runtime. The quantized deployment has not been separately benchmarked on those tasks. [Implementation](../../gradio_app/qwen_model.py) · [Deployment identity](deployment.json) · [Host configuration](../../docs/TRAINED_QWEN.md)
