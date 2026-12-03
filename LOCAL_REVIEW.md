# Try Simulation Studio on your computer

Import the sample bracket, click a face, describe a load or support, and confirm the assistant's proposed change. Studio saves the CAD and confirmed face conditions on your computer. Chat uses your own signed-in Codex account and sends the conversation and relevant CAD face data to its model. Turning on Visual also sends a viewport image.

## Start the reviewer edition

1. Extract the reviewer ZIP and open a terminal in the folder containing this file. The ZIP includes the built interface. For a **source checkout**, build it once with `npm ci` followed by `npm run build:studio` (Node 20.19+ or 22.12+).
2. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the [OpenAI Codex CLI](https://developers.openai.com/codex/cli/). Chat requires internet and uses your account's allowance.
3. On macOS, double-click **Start Local Reviewer.command**, or use the following command from the extracted folder on any supported platform. This command installs the local dependencies, including the STEP geometry library, into a uv-managed Python 3.12 environment.

   ```sh
   uv run --no-project --python 3.12 --with-requirements requirements-reviewer.txt -m gradio_app.reviewer
   ```

4. When the terminal says the server is running, open **[Simulation Studio on this computer](http://127.0.0.1:7861/)**. **In the chat panel, choose Sign in with Codex.** Copy the one-time code, choose **Open OpenAI sign-in**, and enter the code on OpenAI’s page. Return to Studio after approving. If your account requires it, enable device-code sign-in in ChatGPT security settings or contact your workspace admin. Studio asks even if the desktop Codex app is already signed in. Refreshing the same tab keeps your approved session. Stopping the local server clears its temporary sign-in.

   Leave the terminal open while reviewing. Ctrl+C stops the app. If the port is occupied, append `--port 7862` and open that port instead.

## A bracket setup to try

1. Choose **Import CAD** and open [simple-bracket.step](examples/simple-bracket/simple-bracket.step). Studio shows nine faces. Choose **Mechanical** and **Continue**.
2. Click the outer back face of the bracket. In chat, enter **“Fully fix the selected face.”** Inspect the highlighted face and proposed support. Click **Confirm**. The support now appears in **Setup**.
3. Select the free end. Enter **“Apply a total force of 100 N to this face in global negative Z.”** Inspect the arrow and confirm it. You can also ask for a different magnitude before confirming.
4. Enter **“Run the simulation in Ansys.”** Studio explains that Ansys runs on a private VM accessible only to the project team for security and licensing reasons. No job is sent. Reopen **Setup** to inspect the conditions you confirmed.

The local server listens on loopback. You need neither Tailscale nor an Ansys installation for this walkthrough. CAD and confirmed face conditions are stored under `Simulation Studio Reviewer/workspace` in your home directory. After a restart use **Saved models** to reopen the annotated part. Chat history and pending approvals are session-specific. Native Ansys exports require the solver.

![Local run showing the confirmed support and a proposed 100 N force](docs/evidence/local-reviewer-preview.png)

In the December 3 browser check, Codex proposed the fixed support and 100 N load. Both were confirmed. The solve request displayed the private-VM explanation with two saved conditions and zero submitted jobs.

## Inspect actual solver behavior

Open **Results** for recorded team runs, also included below. These belong to specific studies performed on the licensed host. They are independent of the setup you just made.

| Recorded study | Inspect |
| --- | --- |
| Ansys Mechanical | [Bracket setup and CAD](examples/simple-bracket/README.md) and [verified solve values](examples/simple-bracket/verified-demo.json). The reference 5 mm mesh gave 0.05025 mm maximum deformation and 23.50 MPa maximum equivalent stress. |
| Ansys Fluent | [Converged worker run](docs/evidence/fluent-verified-run.json) and [native pressure plot](docs/evidence/native-pressure.png). This demonstrates solver execution for that case. End-to-end Fluent chat reliability is a separate limitation. |

The reviewer edition uses Codex for chat. The hosted prototype uses Sol or the team's experimental fine-tuned Qwen. See [verification](docs/VERIFICATION.md) for the scope of the solver evidence and [team environment setup](docs/SETUP.md) for the licensed stack.
