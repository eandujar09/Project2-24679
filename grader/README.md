# Run the bracket demo in Simulation Studio

**How far does the steel bracket’s short tip move when you push it with 50 N?** You’ll import the part, tell Studio how it is held and loaded, check its proposals on the model, and ask Ansys Mechanical for the tip displacement. The grader edition lets you complete and save the setup locally. The team’s hosted edition can send it to the licensed solver.

![Studio after import. The bracket’s long base extends to the right, the short leg stands upright, and Import CAD is at the upper right.](walkthrough/imported-bracket.png)

**The part** is `sharp-asymmetric-corner-bracket.step`, a single solid with a sharp 90° bend, flat faces and no holes. The base is 203.2 mm long and the upright is 101.6 mm high. The full underside of the base is the mounting surface. The narrow **top end** of the upright is where you’ll push. [Download the exact STEP file](https://github.com/eandujar09/Project2-24679/raw/refs/heads/submission/functional-prototype/grader/walkthrough/sharp-asymmetric-corner-bracket.step?download=1)

## Start the GUI

1. Install [Git](https://git-scm.com/downloads), [uv](https://docs.astral.sh/uv/getting-started/installation/) and the [OpenAI Codex CLI](https://developers.openai.com/codex/cli/). Local chat requires internet access and a Codex-enabled account. The first launch downloads Python 3.12 and the [grader dependencies](../requirements-reviewer.txt).
2. In Terminal or PowerShell, clone the submission branch and start Studio from the repository root. Keep the terminal open while you use the app.

   ```sh
   git clone --branch submission/functional-prototype --single-branch https://github.com/eandujar09/Project2-24679.git
   cd Project2-24679
   uv run --no-project --python 3.12 --with-requirements requirements-reviewer.txt -m grader
   ```

   On macOS you can also open [Start Local Reviewer.command](Start%20Local%20Reviewer.command) after cloning.
3. Open [Studio in your browser](http://127.0.0.1:7861/). Click **Sign in with Codex** over the chat, enter the displayed one-time code on OpenAI’s sign-in page, and return to Studio after approving it.

## Import the included bracket

1. Click **Import CAD** at the **upper right** of Studio. In the file picker, open **Project2-24679 → grader → walkthrough**, select **sharp-asymmetric-corner-bracket.step**, then click **Open**. If you downloaded it separately, select that file from **Downloads**.
2. The filename appears in the top bar. You should see the L-shaped part pictured above. Click **Fit view** if needed. A fresh import shows **8 faces** in **Model** and **0 saved conditions** in **Simulation setup**.
3. Keep **Guided simulation** selected in the chat panel. If the panel is closed, click the sparkle icon at the far right to open it.

## Walk through the conversation

Send one message at a time. Studio’s wording can vary. The force and support follow the [recorded conversation](walkthrough/session.json). The 5 mm starting mesh and the tip-specific output below are settings for this walkthrough. [Open the copy-paste prompts](walkthrough/)

| Who | What to say or look for |
| --- | --- |
| **Studio** | “Is this a mechanical, heat transfer, or fluid dynamics simulation?” Choose **Mechanical** and click **Continue** if the choice card appears. |
| **You** | The broad underside of the long leg is fixed to a rigid base. Fully fix that face and show it to me. |
| **Studio** | Proposes a fixed support and highlights the large outside surface under the long leg. Rotate the part to inspect the underside. Click **Confirm** in chat. |
| **You** | Push on the small flat end of the short upright leg in the global negative X direction. |
| **Studio** | Asks how much force to apply. |
| **You** | 50 N total, spread over that end face. |
| **Studio** | Previews the force arrow on the narrow top of the upright. Check that its global components are **X = −50 N, Y = 0 N, Z = 0 N**, then click **Confirm**. |
| **You** | Use Structural Steel and a linear static analysis with small deformations. Leave gravity off. Start with a 5 mm mesh. |
| **Studio** | Reviews the analysis settings. Confirm the proposal if prompted. Open **Simulation setup** and check for one fixed support and one force before proceeding. |
| **You** | Run this setup in Ansys Mechanical using the support and force I confirmed. Report the maximum total displacement on the loaded tip face in millimeters and show the total deformation plot. |

![Two views showing the fixed underside of the long leg and the force arrow on the top end of the short leg.](walkthrough/conditions.svg)

If a preview highlights the wrong face, click **Change something**, select the intended face on the model, and ask Studio to use that face. Confirm once the preview matches the picture.

## What to expect after asking for the solve

- **Local grader edition.** Studio displays **“Ansys is not connected”** and keeps the confirmed conditions. The local edition submits zero solver jobs. Open **Project files** to reopen your bracket, or **Results → Mechanical bracket results** to inspect a separate run from the lab machine.
- **Team-hosted Studio.** With a licensed worker connected, review the proposed Mechanical run in chat. Click **Confirm** to authorize execution. After meshing and solving finish successfully, look for a tip displacement in **mm** in the reply and the deformation plot in **Results**. If the attempt fails, expand **More context** for its diagnostics.

The recorded session for this exact eight-face bracket ends at the local solver notice. For an example that went all the way through a licensed solve, see the [tested Mechanical conversation](../examples/simple-bracket/AUTONOMOUS_DEMO.md) and [measured results](../examples/simple-bracket/verified-demo.json) for the separate nine-face reference bracket.

## Local workspace and troubleshooting

- **Sign-in.** An existing desktop Codex login is separate. If device codes are disabled, check ChatGPT security settings or contact your workspace administrator.
- **Restarting.** Ctrl+C stops the server and clears its temporary sign-in. The CAD and confirmed conditions persist under `Simulation Studio Reviewer/workspace` in your home folder. To use a different port, add `--port 7862` to the launch command and open `http://127.0.0.1:7862/`.
- **Data and access.** Chat sends messages and relevant CAD face information to your provider. Enabling visual assistance also sends viewport images. The team restricts access to the Windows lab machine over Tailscale for security and licensing. [Recorded Mechanical and Fluent evidence](VERIFICATION.md) · [Trained Qwen assistant](../model-synthesis/model/)

## Rebuild the browser interface after editing source

From the repository root, use Node.js 20.19+ or 22.12+, run `npm ci` and then `npm run build:studio -- --outDir ../../grader/ui`. The launcher serves the bundled interface in `grader/ui`. The [hosted setup guide](../docs/SETUP.md) covers the team's model provider, worker configuration, package versions and Ansys 2026 R1 installation.
