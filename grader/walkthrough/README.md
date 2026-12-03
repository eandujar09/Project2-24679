# A user sets up an L-bracket in plain language

**Recorded December 3, 2026 · Local grader edition · Codex.** A user wanted to know how far the tip would deflect. Studio helped them turn two descriptions of the part into confirmed boundary conditions. The [original STEP file](sharp-asymmetric-corner-bracket.step) and [15-message transcript and final state](session.json) are included.

![Two views of the imported bracket. The broad underside of the long leg is fixed, and a 50 N force points in negative X from the short tip.](conditions.svg)

*Views reconstructed from the imported eight-face geometry and the saved conditions.*

| Try the same interaction | What to look for |
| --- | --- |
| Import the STEP file and ask to fix the outside of the long side. | Studio proposes a fixed support on **Face 1**. Inspect the highlight before choosing **Confirm**. |
| Ask for a negative-X load on the free end of the short side. Leave out the magnitude. | Studio identifies **Face 5** and asks how much force to apply. In the recording, the user answered “what?” and Studio rephrased the question as “How hard should I push on the tip of the short leg, in newtons?” |
| Reply “like 50” and confirm the proposal. | The saved force is **(−50, 0, 0) N** in global coordinates. The support and force both appear in the setup. |
| Request structural steel, no gravity and tip deflection. | The local edition reports the private Ansys worker boundary. The saved record contains two confirmed conditions, an unset material, zero execution attempts and no displacement result. |

The same physical request may produce different wording on replay. Compare the selected faces, units, force vector and saved state. [Separate measured Ansys results](../../PROTOTYPE_PACKAGE.md#concrete-verification-evidence) are available for the nine-face reference bracket and a Fluent water-flow case.
