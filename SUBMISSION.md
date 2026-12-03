# Simulation Studio · Functional Prototype Package

CMU 24-679 · Project 2 · December 3, 2026

## Interface

**GUI:** [Local grader edition and launch instructions](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/grader). Import the included STEP bracket, ask how to fix or load a face, review the preview, and confirm the conditions. The [recorded walkthrough](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/grader/walkthrough) preserves a real 15-message session, its original CAD, and the saved setup.

In the private cloud deployment, a user opens Studio in a browser over Tailscale. The web app and licensed Ansys Mechanical and Fluent workers run on the team’s Windows lab machine. The local grader deployment runs on the grader’s computer, uses their own Codex sign-in for chat, and explains the access restriction when asked to solve. The team provides a [Mechanical mesh study](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/examples/simple-bracket/verified-demo.json) and [Fluent solver evidence](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/docs/evidence/fluent-verified-run.json) for inspection independently of that private environment.

## Models

**Model:** [Mechanical Qwen model card, LoRA weights and recorded integration](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/model-synthesis/model). We fine-tuned Qwen3-4B-Instruct-2507 on reviewed Sol replies and tool calls. It completed 17 of 32 held-out setup tasks, compared with 5 for original Qwen. The hosted prototype offers it for guided Mechanical setup. Clarification and multi-step corrections remain inconsistent.

## Data

**Dataset:** [Dataset card, training and validation data, CAD and test records](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype/model-synthesis/data). The synthetic corpus includes 1,683 training turns, 306 validation turns and 32 paired evaluation tasks using separate CAD files. The card documents generation, filtering, split boundaries, release constraints and coverage.

## Code Repositories

**Main repo:** [Submission branch](https://github.com/eandujar09/Project2-24679/tree/submission/functional-prototype). Contains the browser interface, chat and tool code, both solver adapters, grader launcher, dependency lists, training code and [reproducible checks](https://github.com/eandujar09/Project2-24679/blob/submission/functional-prototype/grader/VERIFICATION.md). All grading materials are in this repository. Optional inference uses the separately linked public Qwen base model.
