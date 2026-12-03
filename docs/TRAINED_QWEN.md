# Trained Qwen in Simulation Studio

Use **Assistant model** above the message box to switch between **Sol** and
**Qwen — trained for Mechanical**. Qwen runs through Ollama on the same computer
as Studio. Sol continues to use the configured OpenCode provider.

The Qwen choice uses our fine-tuned model, not the unmodified public model:

| Item | Deployment |
|---|---|
| Base | `Qwen/Qwen3-4B-Instruct-2507` |
| Base revision | `cdbee75f17c01a7cc42f958dc650907174af0554` |
| Adapter | Correction-training checkpoint `step-03366` (two epochs) |
| Adapter SHA-256 | `fc8b47529ad5c81f3b95cf2cfd42e8862413d37e82af61bb6cdd2d4d18079945` |
| Local format | Adapter merged into the base, converted to GGUF, Q4_K_M |
| GGUF SHA-256 | `174a96202aa3049041e737e4bb4d225dac30de088382decd43584dee3b9156eb` |
| GGUF size | 2,497,278,912 bytes |
| Ollama name | `studio-qwen-mechanical:20261123-step3366-q4km` |
| Input format | `mechanical-student-v6-explicit-proposals`, matching training |

## Behavior and limits

- Qwen uses Guided mode. It reads geometry descriptors, selected faces, saved
  conditions, conversation history, and tool observations. It does not see
  screenshots. Select Sol for vision, autonomous operation, Fluent, or thermal work.
- Both providers use the same authoritative workspace, previews, confirmation
  gate, revision checks, condition handles, and Mechanical worker. Qwen emits
  one JSON decision; the host validates and executes the corresponding action.
- Switching keeps confirmed setup and chat history. An unconfirmed proposal is
  cleared so it cannot be approved under a different model. Other browser
  sessions keep their own provider choice. Sol remains the default.
- Requests beyond 12,288 input tokens stop with an explanation instead of
  silently truncating setup. Generation is limited to 3,072 tokens; incomplete
  output cannot apply an action. One local Qwen response runs at a time.
- The adapter and runtime model are pinned. Missing or mismatched models cause
  an explicit error; Studio never silently substitutes base Qwen or Sol.
- This is an experimental model. The earlier conversation evaluation used the
  training runtime; its scores are not a separate evaluation of this GGUF
  quantization. A working UI integration does not establish engineering accuracy
  or reliable completion of arbitrary Mechanical analyses.
- The live Windows check produced and confirmed a support correctly, but Qwen
  guessed that “downward” meant negative Z, then re-proposed an old support
  during a force clarification. These are recorded model failures, not passing
  behavioral tests. Sol stays the default; inspect every Qwen proposal.

## Installation on another host

Keep model weights outside Git. Copy the verified GGUF, its tokenizer, and the
export provenance from the controlled training export. Install Ollama and
`requirements-qwen.txt` in the Studio environment; Torch is not required.

Import the GGUF using Ollama's local blob and create APIs, then record the model
digest returned by `/api/tags`. Streaming into `/api/blobs/sha256:<hash>` avoids
keeping a second local copy of the weights on a host with limited disk space.
These are **local import endpoints**, not a public model upload.

Set `CAD_QWEN_CONFIG` in Studio's private `.env.local.json` to a manifest file:

```json
{
  "model": "studio-qwen-mechanical:20261123-step3366-q4km",
  "digest": "<exact model digest returned by this host's /api/tags>",
  "url": "http://127.0.0.1:11434",
  "base_revision": "cdbee75f17c01a7cc42f958dc650907174af0554",
  "adapter_sha256": "fc8b47529ad5c81f3b95cf2cfd42e8862413d37e82af61bb6cdd2d4d18079945",
  "projection": "mechanical-student-v6-explicit-proposals",
  "tokenizer": "tokenizer.json",
  "tokenizer_sha256": "<SHA-256 of the original tokenizer.json>"
}
```

The tokenizer path is relative to the manifest. Do not expose Ollama's port or
put credentials in the browser. Restart Studio after configuring the model.
Without a valid configuration, the Qwen option is visible but disabled.

## Verification

`tests/python/test_qwen_model.py` checks frozen training-input parity, model
identity, context/output limits, provider switching, and confirmation behavior.
`tests/python/test_chat_scope.py` checks stale selections and condition handles.
The Qwen selector and existing Sol visual tools have browser coverage in
`tests/studio/workspace.spec.js`. Browser fixtures are synthetic; live runtime
checks must be recorded separately.

Implementation: `gradio_app/chat_models.py` chooses the provider;
`qwen_prompt.py` builds the frozen visible input; `qwen_model.py` calls Ollama;
`chat_agent.py` retains ownership of tool execution and approvals.
