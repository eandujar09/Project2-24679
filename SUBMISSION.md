# Simulation Studio · Functional Prototype Package

CMU 24-679 · Project 2 · December 3, 2026

## Interface

**GUI:** [Local grader edition and launch instructions](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/grader). Import the included STEP bracket. Ask Studio to fix the outside of the long leg and push the free end of the short leg with 50 N in the negative X direction. Inspect each preview, confirm it, and reopen the saved setup to see both conditions. The [recorded walkthrough](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/grader/walkthrough) preserves a real 15-message session, its original CAD, and the saved setup.

In the private cloud deployment, a user opens Studio in a browser over Tailscale. The web app and licensed Ansys Mechanical and Fluent workers run on the team’s Windows lab machine. The local grader deployment runs on the grader’s computer, uses their own Codex sign-in for chat, and explains the access restriction when asked to solve. The team provides a [Mechanical mesh study](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/examples/simple-bracket/verified-demo.json) and [Fluent solver evidence](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/docs/evidence/fluent-verified-run.json) for inspection independently of that private environment.

## Models

**Model:** [Hugging Face model card and trained LoRA weights](https://huggingface.co/cmuchancel/simulation-studio-qwen3-4b-mechanical-lora) · [recorded Studio integration](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/model-synthesis/model/studio-integration.json). We fine-tuned Qwen3-4B-Instruct-2507 on reviewed Sol replies and tool calls. The original Qwen weights stayed fixed while training updated 7,340,032 adapter parameters. Loading the adapter with the pinned base reproduces the fine-tuned model. It completed 17 of 32 held-out setup tasks, compared with 5 for original Qwen. The hosted prototype offers it for guided Mechanical setup. Clarification and multi-step corrections remain inconsistent.

## Data

**Dataset:** [Hugging Face dataset card, browsable splits, CAD and held-out tests](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup) · [release files in GitHub](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/model-synthesis/data). We generated bracket CAD and synthetic setup conversations and retained reviewed replies and tool calls as training targets. Training used 1,683 turns, validation contains 306 turns (64 used to choose the checkpoint), and testing used the same 32 held-out tasks for each model. The team provides the data for course review and reproduction. The dataset card documents use constraints and coverage.

## Code Repositories

**Main repo:** [Submission branch](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype). Contains the browser interface, chat and tool code, both solver adapters, grader launcher, dependency lists, training code and [reproducible checks](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/grader/VERIFICATION.md). All grading materials are in this repository. Optional inference uses the separately linked public Qwen base model.
