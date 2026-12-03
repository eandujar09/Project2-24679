# Dataset card · Mechanical setup conversations

[Dataset card and browsable splits on Hugging Face](https://huggingface.co/datasets/cmuchancel/simulation-studio-mechanical-setup)

**[Example labeled turn](example-turn.json)** · **[Training JSONL](train.jsonl)** · **[Validation JSONL](validation.jsonl)** · **[Held-out tasks and both models’ conversations](evaluation/)**

The data capture how a simulation assistant should translate a user’s physical intent into a tool call, ask for missing information, or revise a prior setup. One JSONL row is one supervised assistant turn. The same conversation can contribute several rows. Clone the repository or choose **Download raw file** on GitHub for the full splits.

| Split | Conversations or tasks | CAD files | Data points |
| --- | ---: | ---: | ---: |
| Training | 341 conversations | 41 | 1,683 assistant turns |
| Validation | 54 conversations | 12 | 306 assistant turns |
| Evaluation | 32 distinct tasks | 4 | 32 conversations per model, 64 rollouts total |

## Where examples came from

We generated parametric filleted L, perforated L, gusseted L and U brackets. All **57 STEP files** are available by split and SHA-256 in the [geometry inventory](geometry-inventory.json). Earlier reviewed pilot interactions supplied 1,589 replay targets. A correction-focused round used 80 additional Sol conversations, retaining 400 new targets. Synthetic participants varied the wording, specificity and sequence of requests.

Typical tasks included picking the correct CAD face, proposing a support, asking which direction means “down,” converting force units, revising an existing load, honoring a rejected proposal, and building a setup step by step. In the [example turn](example-turn.json), the user has specified 242 N downward. The accepted response asks which coordinate direction “downward” means before proposing the load.

![The four generated CAD bracket families](bracket-families.png)

## Preparation and inspection

The training pipeline projected recorded state and tool observations into the student prompt format. It kept reviewed teacher targets and excluded rejected targets. Each row includes provenance identifiers, a geometry hash, conversation and turn identifiers, the split, a system instruction, the input state and the target reply/action. The causal language model trained on the final assistant completion. The original tokenizer audit records zero truncated samples. The split audit checks that training and validation share neither a conversation nor a geometry hash, and that evaluation geometries are held out. The four test geometries cover familiar shape families and use a separately prepared face order. [Split audit](split-audit.json) · [Tokenization audit](tokenization-audit.json) · [Generator and preparation scripts](../../experiments/)

For public release we replaced machine-specific worker-directory prefixes in recorded tracebacks (eight occurrences in training and four in validation). The original audits retain the historical training input hashes. The [public file manifest](public-files.json) gives hashes for the files supplied here.

## Use and limits

The project team supplies these synthetic examples and generated CAD for course review and reproduction. The corpus contains generated conversations rather than interviews or customer CAD. No general commercial redistribution license is asserted for the generated conversations. Ansys software, solver licenses and model-provider accounts are separate dependencies. The data emphasize bracket setup, corrections and approvals. They do not establish performance on arbitrary CAD, other physics, solver correctness or interactions with real users.
