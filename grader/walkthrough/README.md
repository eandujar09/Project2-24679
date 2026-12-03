# Try the L-bracket demo

[Download the STEP bracket](https://github.com/eandujar09/Project2-24679/raw/refs/heads/submission/functional-prototype/grader/walkthrough/sharp-asymmetric-corner-bracket.step?download=1). Open Simulation Studio, choose **Import CAD**, and select the file. If Studio asks for the analysis type, choose **Mechanical**. [Launch instructions](../)

**1. Tell Studio how the bracket is held.**

```text
Fix the broad outside face of the long leg.
```

Check the highlighted surface, then click **Confirm**.

**2. Tell Studio where to push.**

```text
Push the free end of the short leg in the negative X direction.
```

**3. When Studio asks how hard, reply with the force.**

```text
50 N.
```

Check the force arrow and click **Confirm**. Open **Simulation setup** to see the saved support and the 50 N load.

**Optional: ask for a solve.**

```text
Use structural steel, ignore gravity, and tell me how far the tip deflects.
```

The local grader edition explains that the Ansys solver runs on the private lab machine. Your setup stays saved.

[Recorded Codex conversation and saved setup](session.json) · [View the confirmed support and load](conditions.svg)
