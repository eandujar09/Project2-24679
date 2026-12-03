# Reproduce the model experiment

For a short review, start with the [checkpoint and model card](../model-synthesis/model/), the [example input and expected answer](../model-synthesis/data/example-turn.json), and [the paired conversation tests](../model-synthesis/data/evaluation/). Inspecting these files requires no Ansys installation, GPU or account.

## Generate a response with the released adapter

From the repository root, with uv installed, run the following on a machine with sufficient memory for the four-billion-parameter base model. The first run downloads the pinned public base and tokenizer. This is an optional model check, independent of the lightweight local GUI.

```sh
uv run --no-project --python 3.11 --with 'torch==2.7.1' --with 'transformers==4.57.3' --with 'peft==0.18.0' --with accelerate --with jinja2 python model-synthesis/model/try_adapter.py
```

The script takes the included example's system and user messages, excludes its expected answer, loads the team's LoRA weights, and prints one greedy completion. Look for a clarification of the global load direction. The [recorded evaluation](../model-synthesis/data/evaluation/) used multi-turn interactions and state checks.

## Original training recipe

The [data preparation code](mechanical_pilot/correction_data.py) tokenizes each complete conversation turn with the pinned Qwen chat template. The [training script](mechanical_pilot/correction_training.py) used a fresh quantized base and optimized only the LoRA adapter with completion-only loss. The [run record](../model-synthesis/model/training-record.json) includes package versions, seed, hyperparameters, selected checkpoint, source hashes and historical tokenized-input hashes. The public corpus preserves the task and target labels and anonymizes worker paths in tracebacks.

For a training rerun, use a separate Linux CUDA environment. The team used PyTorch 2.7.1+cu118, Transformers 4.57.3, PEFT 0.18.0 and bitsandbytes 0.48.2. Install the matching CUDA build of PyTorch, those Python packages, Accelerate and Jinja2. For example, in a dedicated Python 3.11 environment, run the following install commands.

```sh
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu118
python -m pip install transformers==4.57.3 peft==0.18.0 bitsandbytes==0.48.2 accelerate jinja2
```

Download the complete pinned base snapshot to a local folder named `qwen-base`. Run these commands from the repository root on a compatible idle NVIDIA GPU with at least 10 GiB free. The smoke run is the original trainer's capacity check.

```sh
python -m experiments.mechanical_pilot.correction_data tokenize --source model-synthesis/data --output tokenized --model qwen-base
python -m experiments.mechanical_pilot.correction_training --model qwen-base --data tokenized --output smoke --gpu 0 --smoke
python -m experiments.mechanical_pilot.correction_training --model qwen-base --data tokenized --output training --gpu 0 --smoke-result smoke/training-result.json
```

The matrix generator, tool-state checks and participant harness are in [mechanical_pilot](mechanical_pilot/). For evaluation, each case links to conversation text, checks and final judgment. New teacher or participant runs require a model provider. Fresh native solves additionally require the licensed team environment.
