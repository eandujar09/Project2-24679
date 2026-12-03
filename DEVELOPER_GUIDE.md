# Simulation Studio

Simulation Studio helps an occasional simulation user describe how a part is held and loaded, inspect the proposed faces and force directions on the CAD model, and approve the setup before running an analysis.

**[Functional prototype submission](SUBMISSION.md)** · **[Run the grader edition](grader/)** · **[Follow the recorded bracket demo](grader/walkthrough/)**

## Where Studio runs

| | Private cloud deployment on the lab machine | Locally deployed grader edition |
| --- | --- | --- |
| Where it runs | A browser connects over Tailscale to Studio on the team's lab machine. The private Windows environment runs the licensed Ansys workers. | The grader launches Studio on their own computer and opens the loopback address in a browser. |
| AI assistant | Sol via OpenCode, or the experimental trained Qwen for guided Mechanical setup. | Codex with the grader's own device-code login. |
| What you can do | Import CAD, inspect and approve conditions, submit a solver job, and inspect returned outputs. Mechanical and Fluent have recorded examples. | Import real STEP geometry, select faces, clarify a request, preview and confirm loads and supports, and inspect saved state. |
| Solver and access | The worker uses PyMechanical or PyFluent. The team restricts network access and licenses. | A solve request explains the private worker boundary. Recorded Mechanical and Fluent evidence is bundled for inspection without VM access. |

## Inspect the submission

| Component | Start here |
| --- | --- |
| Interface | [Grader launcher and dependencies](grader/) · [User's 50 N bracket walkthrough](grader/walkthrough/) |
| Model | [Hugging Face model card and trained LoRA weights](https://huggingface.co/cmuchancel/simulation-studio-qwen3-4b-mechanical-lora) · [actual hosted Qwen interaction](model-synthesis/model/studio-integration.json) |
| Data | [Hugging Face dataset, training and validation splits](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup) · [32 paired evaluation tasks](model-synthesis/data/evaluation/) |
| Licensed outputs | [Mechanical mesh study](examples/simple-bracket/verified-demo.json) · [Fluent convergence record](docs/evidence/fluent-verified-run.json) · [native pressure plot](docs/evidence/native-pressure.png) |
| Implementation | [Architecture](docs/ARCHITECTURE.md) · [agent and shared state](gradio_app/) · [browser UI](src/studio/) · [Mechanical](mechanical/) · [Fluent](fluent/) |
| Reproduction | [Submission checks](grader/VERIFICATION.md) · [model experiment](experiments/) · [team environment and safe configuration](docs/SETUP.md) · [supported scope](docs/LIMITATIONS.md) |

## What it does

- Preserves identities for complete original CAD faces and maps viewport clicks to those faces.
- Shares selection, highlights, proposals, confirmed setup and results between viewer and agent.
- Previews support glyphs, force vectors and thermal/fluid conditions before Guided-mode approval.
- Lets the model choose tools, ask questions, generate analysis Python and respond to real errors/results.
- Runs PyMechanical or PyFluent in fresh, bounded jobs on the Windows Ansys host.
- Offers optional viewport screenshots and pixel-to-face picking independently of assistant mode.
- Constructs confirmed box/cylinder fluid domains with OpenCascade, including obstacle subtraction.
- Exports Mechanical setup/result files, Fluent case/data, and source/log/result archives.

Fluent is implemented in this version. Its checked execution handles steady flow in one fluid zone. Automatic fluid–structure coupling, multi-region conjugate heat transfer, transient Fluent stepping and general custom-domain extraction remain outside the verified scope.

## Run the team-hosted configuration

1. With team access, open the hosted app or follow [host setup](docs/SETUP.md). For grading, use the [local application](grader/).
2. Import [simple-bracket.step](examples/simple-bracket/simple-bracket.step).
3. Choose **Mechanical** and keep **Guided simulation** selected.
4. Follow the [demo walkthrough](docs/DEMO.md), reviewing faces, conditions and code before confirming.
5. Inspect measured outputs, plots, generated Python and exports.

For a configured Mac checkout with Python 3.12 and Node.js installed:

```sh
./scripts/setup-mac.sh
.venv-gradio/bin/python scripts/run_mac.py
```

Open `http://127.0.0.1:7860/` on that Mac. The OpenCode/model connection and licensed Ansys environments are separate prerequisites. `npm run dev` starts the older annotation-only viewer, not the chatbot application.

## Documentation

| Document | Purpose |
| --- | --- |
| [Submission index](SUBMISSION.md) | Canvas-ready links to the GUI, model, data and source |
| [Hosted prototype record](PROTOTYPE_PACKAGE.md) | Historical measurements and solver evidence |
| [Demo guide](docs/DEMO.md) | CAD, prompts, expected behavior, exports and recovery |
| [Setup](docs/SETUP.md) | Reproduce environments and configure private connections |
| [Architecture and tools](docs/ARCHITECTURE.md) | Agent loop, state, tool branches and solver boundaries |
| [Verification](docs/VERIFICATION.md) | Fresh tests versus historical live-solver evidence |
| [Deployment audit](docs/DEPLOYMENT.md) | Reconciliation with the running host |
| [Limits and next work](docs/LIMITATIONS.md) | Supported scope and failure behavior |
| [Chat/MCP reference](gradio_app/README.md) | Resources, state and Mechanical execution |
| [Fluent runtime](fluent/README.md) | Authored-code contract, mapping and convergence |
| [Thermal and fluid domains](HEAT_TRANSFER_AND_DOMAINS.md) | Units, geometry preparation and choice cards |
| [Fluent API discovery](FLUENT_MCP.md) | Official MCP inspection, separate from execution |
| [Optional native renderer](integrations/fluent_post/README.md) | Isolated postprocessing adapter and dependency |
| [Windows hosting](VM_HOSTING.md) / [Mac transport](MAC_REMOTE_SETUP.md) | Operational details |
| [Legacy viewer](docs/LEGACY_VIEWER.md) / [preset solver](mechanical/README.md) | Earlier entry points |

## Source map

```text
src/studio/           React application and chat/viewport layout
src/viewer/           Three.js picking, highlights and condition graphics
gradio_app/           CAD processing, workspace, chat, HTTP and MCP
mechanical/          PyMechanical runtime, mapping, transport and recovery
fluent/              PyFluent runtime, mapping, inspections and results
integrations/        Optional native Fluent graphics adapter
scripts/             Setup, launch, deployment and worker entry points
examples/            Original bracket CAD and analysis examples
tests/               Python, JavaScript, browser and licensed tests
docs/                Review documentation and recorded evidence
```

## Attribution and AI assistance

The frontend adapts MIT-licensed components, tokens and icons from [Zoo Design Studio](https://github.com/KittyCAD/modeling-app), pinned to `d01b321d5540cbcc59d8d7941cfb6056bbe1c91b`. [Provenance](src/studio/vendor/zoo/PROVENANCE.json), the [MIT notice](src/studio/vendor/zoo/LICENSE) and [Inter license](src/studio/vendor/zoo/fonts/LICENSE.txt) are retained. Zoo's CAD engine and editing state machines are not integrated.

Codex assisted with implementation, tests, deployment reconciliation and technical documentation. The in-app model generates analysis code; exact executed source is retained in job artifacts. This package documents the technical artifact; it does not replace independently written coursework.
