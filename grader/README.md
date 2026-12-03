# Run Simulation Studio on your computer

The local grader edition lets you import a STEP part, ask for a load or support in everyday language, inspect the highlighted face, and approve the change in chat. In the team’s private cloud deployment, users connect through a browser over Tailscale and licensed Ansys solvers run on the Windows lab machine. The local edition uses the same CAD and setup workflow with your own Codex account. You can inspect all demonstration and solver evidence directly on GitHub without signing in to Studio.

## Start the GUI

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the [OpenAI Codex CLI](https://developers.openai.com/codex/cli/). Chat requires an internet connection and a Codex-enabled account. The first launch downloads Python 3.12 and the dependencies in [requirements-reviewer.txt](../requirements-reviewer.txt). The repository includes the compiled [interface](ui/). macOS was used for the recorded walkthrough and packaging checks.
2. Clone the submission branch and run the following commands in Terminal or PowerShell.

   ```sh
   git clone --branch submission/functional-prototype --single-branch https://github.com/eandujar09/Project2-24679.git
   cd Project2-24679
   uv run --no-project --python 3.12 --with-requirements requirements-reviewer.txt -m grader
   ```

   On macOS you can also open [Start Local Reviewer.command](Start%20Local%20Reviewer.command) after cloning.
3. Open [Studio on your computer](http://127.0.0.1:7861/). Choose **Sign in with Codex** over the chat, copy the one-time code and enter it on OpenAI’s sign-in page. Return to Studio after approving. An existing desktop Codex login is separate. If device codes are disabled in your account, check ChatGPT security settings or contact your workspace administrator.
4. Choose **Import CAD** and open [sharp-asymmetric-corner-bracket.step](walkthrough/sharp-asymmetric-corner-bracket.step) from the clone. Follow the [recorded bracket walkthrough](walkthrough/). Open **Setup** to inspect the saved conditions. Open **Results** for the team's recorded Mechanical and Fluent examples.

Stopping the server with Ctrl+C clears its temporary Codex sign-in. The CAD and confirmed conditions persist in `Simulation Studio Reviewer/workspace` under your home folder. Use **Saved models** to reopen a part. To use a different port, add `--port 7862` to the command and open `http://127.0.0.1:7862/`. Chat sends your messages and relevant CAD face information to your provider. Turning on visual assistance also sends viewport images.

## What happens when you ask for a solve?

The local edition explains that Ansys runs on a private lab machine restricted to the team for security and licensing. It keeps confirmed conditions and submits zero solver jobs. The [recorded Mechanical study](../examples/simple-bracket/verified-demo.json) and [Fluent pressure plot](../docs/evidence/native-pressure.png) show outputs from separate, licensed runs. To inspect the trained assistant, open the [Qwen model card, checkpoint and hosted integration evidence](../model-synthesis/model/).

## Rebuild the browser interface after editing source

From the repository root, use Node.js 20.19+ or 22.12+, run `npm ci` and then `npm run build:studio -- --outDir ../../grader/ui`. The launcher serves the bundle in `grader/ui`. The [hosted setup guide](../docs/SETUP.md) covers the team's authenticated model provider, worker configuration, package versions and Ansys 2026 R1 installation.
