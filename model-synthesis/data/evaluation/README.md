# Evaluation · 32 paired setup tasks

Each model received the same four evaluation geometries and eight interaction patterns per geometry. A simulated participant responded during the conversation. The harness checked the saved setup at each required phase. Codex then reviewed the recorded turns, actions and checks. The test involved no native solver execution. Training and validation used other CAD files.

| Result | Original Qwen | Fine-tuned Qwen |
| --- | ---: | ---: |
| Completed setups | 5 / 32 (15.6%) | 17 / 32 (53.1%) |

The difference is **12 additional completed setups**. In two original-model runs the participant harness had mishandled confirmation. Those two cases were rerun with the repaired harness. Both remained failures. The comparison uses the repaired originals and the 32 existing trained results. [Paired summary](comparison.json) · [Repair audit](harness-change.json) · [Review rubric](review-rubric.json)

Inspect the [task definitions and expected states](manifest.json), [four evaluation STEP files](cad/), [original model records](original/), and [trained model records](trained/). Each case contains its conversation, phase checks and review decision. For a paired example, compare the [original load-replacement case](original/C32-13-replace_load/) with the [fine-tuned response to the same case](trained/C32-13-replace_load/). GUI question nonces were omitted from the public transcripts.
