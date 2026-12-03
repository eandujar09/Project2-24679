# Simulation Studio

CMU 24-679 · Project 2 functional prototype

Simulation Studio lets a user describe how a CAD part is held and loaded, check the proposed conditions on the model, and confirm the setup for Ansys.

## Interface

1. **[Launch the local grader edition](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/grader).** Follow the clone command for `submission/functional-prototype`, open Studio in your browser, and sign in with your own Codex account.
2. **[Download the L-bracket STEP file](https://github.com/eandujar09/Project2-24679/raw/refs/heads/submission/functional-prototype/grader/walkthrough/sharp-asymmetric-corner-bracket.step?download=1)**. Click **Import CAD** and open `sharp-asymmetric-corner-bracket.step`. **[Follow the illustrated chat walkthrough](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/grader/walkthrough)** to fix the long leg, push the short tip with 50 N, and ask Ansys Mechanical how far the tip moves. [Recorded chat and saved setup](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/grader/walkthrough/session.json)

The licensed Ansys solvers run on the team’s private lab machine. A local solve request explains that restriction and keeps your setup. These two records show runs completed on the lab machine. [Mechanical mesh study](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/examples/simple-bracket/verified-demo.json) · [Fluent convergence report](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/docs/evidence/fluent-verified-run.json)

## Models

The team hosts the fine-tuned Qwen model on the same private Windows lab computer that runs Ansys. The **local grader edition** uses your own Codex account for chat and cannot access the lab’s Qwen service. The recorded session below shows Qwen working in the hosted version of Studio.

We fine-tuned Qwen3-4B-Instruct-2507 with LoRA on reviewed Sol replies and tool calls. It completed 17 of 32 held-out setups, compared with 5 for original Qwen. In the hosted Studio session, it saved a fixed support but guessed what “downward” meant.

[Hugging Face model card, weights and loading example](https://huggingface.co/cmuchancel/simulation-studio-qwen3-4b-mechanical-lora) · [Qwen working inside Studio](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/model-synthesis/model/studio-integration.json) · [Paired tests and error reviews](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/model-synthesis/data/evaluation)

## Data

We generated bracket CAD and synthetic setup conversations. Training used 1,683 assistant turns. We reserved 306 turns for validation and used 64 of them to select the checkpoint. Both models ran the same 32 test tasks on four unseen brackets. The dataset card explains generation, review, coverage and terms for course use.

[Hugging Face dataset and browsable splits](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup) · [Example input and target response](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup/blob/main/example-turn.json) · [Split and overlap checks](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup/blob/main/split-audit.json)

## Supporting infrastructure and documentation

[Prototype source code](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype) · [Grader dependencies](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/requirements-reviewer.txt) · [Host setup and configuration](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/docs/SETUP.md) · [Reproduce the fine-tuning experiment](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/experiments) · [Run the package checks](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/grader/VERIFICATION.md)
