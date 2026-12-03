# What the grader can verify

| Claim | How to inspect it |
| --- | --- |
| A user can prepare a bracket with CAD and chat | [December 3 local session](walkthrough/). The transcript records a clarified force magnitude and two approved conditions. Import the same STEP file to repeat the task. |
| A private Ansys worker handled real jobs | The [Mechanical study](../examples/simple-bracket/verified-demo.json) records maximum deformation of 0.05025 mm and maximum equivalent stress of 23.50 MPa at the 5 mm mesh setting. The [Fluent worker case](../docs/evidence/fluent-verified-run.json) records a converged solve over 25,685 cells, with residual and mass-balance checks. [Native pressure image](../docs/evidence/native-pressure.png). These are separate historical studies. |
| The trained model was used inside Studio | [Recorded hosted turns](../model-synthesis/model/studio-integration.json) show the Qwen provider, its replies and the saved boundary conditions. The [model card](../model-synthesis/model/) identifies the released adapter and limitations. |
| Fine-tuning improved setup completion on this benchmark | [32 paired cases](../model-synthesis/data/evaluation/) include the tasks, both models’ conversations, state checks and review decisions. Original Qwen passed 5 and fine-tuned Qwen passed 17. |
| The supplied artifacts match the records | From the repository root, run `python3 grader/verify_package.py` (or `py -3 grader/verify_package.py` on Windows). This uses only the standard library. It reads both splits, checks the CAD disjointness and counts, recomputes both model scores, and verifies the CAD, training-source and adapter hashes. |

## Software verification

A clean clone launched with the documented uv command and the tracked browser bundle, without Node, Tailscale or a solver license. A browser check saw the sign-in prompt, imported the eight-face demo part with zero preattached conditions, selected Face 5, verified the offline-worker message, and retrieved the recorded Mechanical JSON, Fluent JSON and native pressure image.

The December 3 packaging check passed 199 Python tests and 17 JavaScript tests and rebuilt the grader UI. The reviewer tests cover the private-worker boundary and confirmed setup, session-isolated sign-in, rejection of chat before approval, and access to the recorded evidence. Device-code issuance was also observed with the real Codex CLI. The recorded walkthrough used an actual approved account. The public corpus was re-tokenized with the pinned Qwen tokenizer and Transformers 4.57.3. All 1,989 examples were retained, with zero truncated samples. The model benchmark and hosted solver records retain their original dates.

To rerun the application tests, install the development dependencies in [the setup guide](../docs/SETUP.md). Run `python -m unittest discover -s tests/python` and `npm ci && npm test` from the repository root. The minimal grader environment is sufficient for the walkthrough and deliberately smaller than the full development environment.

Solver convergence is one piece of evidence. It does not establish that a boundary condition or model represents the physical situation. The Fluent evidence covers worker execution for the recorded case. Reliability of a full conversational Fluent setup remains limited.
