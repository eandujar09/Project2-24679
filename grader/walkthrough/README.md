# Try the steel L-bracket in chat

**How far does the steel bracket’s short tip move when you push it with 50 N?** The long leg is secured to a rigid base. You’ll load the short upright, approve the setup, and request a static structural solve.

[Launch Studio](../#start-the-gui) · [Download the STEP bracket](https://github.com/eandujar09/Project2-24679/raw/refs/heads/submission/functional-prototype/grader/walkthrough/sharp-asymmetric-corner-bracket.step?download=1)

Click **Import CAD** at the upper right. Select `grader/walkthrough/sharp-asymmetric-corner-bracket.step` from the clone (or the same file in Downloads), then click **Open**. Look for a long base and a short upright, with square edges and no holes. In the chat, keep **Guided simulation** selected and choose **Mechanical** if asked.

![The eight-face bracket immediately after import in Simulation Studio.](imported-bracket.png)

### 1. Fix the long leg

```text
The broad underside of the long leg is fixed to a rigid base. Fully fix that face and show it to me.
```

**Studio** previews a fixed support. Check that the broad underside of the long leg is highlighted and click **Confirm**.

### 2. Load the short leg

```text
Push on the small flat end of the short upright leg in the global negative X direction.
```

**Studio** asks how hard to push. Reply with the total force.

```text
50 N total, spread over that end face.
```

**Studio** previews an arrow on the narrow top end of the short leg. Check **X = −50 N, Y = 0 N, Z = 0 N**, then click **Confirm**. If the surface is wrong, choose **Change something** and click the intended face.

### 3. Set the analysis assumptions

```text
Use Structural Steel and a linear static analysis with small deformations. Leave gravity off. Start with a 5 mm mesh.
```

Confirm the settings if asked. In **Simulation setup** you should see one fixed support and one force.

### 4. Ask for the solve

```text
Run this setup in Ansys Mechanical using the support and force I confirmed. Report the maximum total displacement on the loaded tip face in millimeters and show the total deformation plot.
```

- **Local grader edition.** Studio displays **“Ansys is not connected”** and keeps the confirmed conditions. The local edition submits zero solver jobs. Open **Project files** to reopen your bracket, or **Results → Mechanical bracket results** to inspect a separate run from the lab machine.
- **Team-hosted Studio.** With a licensed worker connected, review the proposed Mechanical run in chat. Click **Confirm** to authorize execution. After meshing and solving finish successfully, look for a tip displacement in **mm** in the reply and the deformation plot in **Results**. If the attempt fails, expand **More context** for its diagnostics.

[Recorded chat and saved setup for this bracket](session.json) · [Picture of the confirmed conditions](conditions.svg) · [Completed Ansys run on the separate reference bracket](../../examples/simple-bracket/verified-demo.json)
