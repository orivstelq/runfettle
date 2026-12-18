# Install and operate Runfettle

## Install

Use Python 3.12, uv and a local filesystem supporting SQLite WAL. From a source checkout, run `uv sync --locked` and prefix commands with `uv run --locked`. From a release, verify the wheel and requirements against `SHA256SUMS`, then install into a fresh environment.

```sh
uv venv --python 3.12
uv pip sync --require-hashes ./runfettle-runtime.txt
uv pip install --no-deps ./runfettle-0.1.0-py3-none-any.whl
source .venv/bin/activate
```

## Local model

A verified configuration on Apple Silicon uses llama.cpp build b13171 with Qwen 2.5 1.5B Instruct Q4_K_M. Download the native runtime and model from their upstream releases and verify the SHA-256 digests. The model is 1.12 GB and is distributed separately. [Runtime archive](https://github.com/ggml-org/llama.cpp/releases/tag/b13171) · [Model revision](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/tree/91cad51170dc346986eccefdc2dd33a9da36ead9)

| Asset | SHA-256 |
| --- | --- |
| Native macOS arm64 runtime archive | `2aabc6be47f7287c30c734c6af2118a765b8e1db17bde84af3a34c134561d84b` |
| Qwen model GGUF | `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` |

Start one model slot bound to numeric loopback. Configure the local policy runtime after the model's health endpoint is ready.

```sh
llama-server -m qwen2.5-1.5b-instruct-q4_k_m.gguf -a qwen25-6a1a2eb6d15622bf \
  --host 127.0.0.1 --port 8033 --no-webui --no-webui-mcp-proxy \
  --parallel 1 --ctx-size 2048 --threads 2 --batch-size 256 --ubatch-size 128
```

In another terminal:

```sh
runfettle init --sample
runfettle model-config http://127.0.0.1:8033 qwen25-6a1a2eb6d15622bf \
  6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e llama-b13171
runfettle user-add author developer
runfettle user-add operator operator
runfettle user-add reviewer reviewer
runfettle serve
```

Run `runfettle worker` in a third terminal. Sign in to [the console](http://127.0.0.1:8034). Use **Agent versions** as the author, register a version and run its evaluation. As the reviewer, record a deployment decision. As the operator, queue a run using the active version and a connector object key. Refresh the execution view to check durable worker progress.

The built-in training objects and corresponding version tools are:

| Workflow | Example object | Tools |
| --- | --- | --- |
| `document` | `DOC-216` | `document_read` |
| `investigation` | `SIG-533` | `signal_read` |
| `ticket` | `TCK-304` | `ticket_read`, optionally `ticket_route` |

The default configuration form is a document version. Use the corresponding workflow and tool names for other agents. Start with a tool budget of 5, output token budget of 128, two attempts per stage and a 300-second deadline. A version that includes `ticket_route` asks for a separate reviewer before writing. Versions without the write permission record a recommendation only. Refresh the run after approving to see its connector receipt.

## Connector and recovery

Use `runfettle import-objects FILE.json` as the operating-system owner. Each object has `key`, `type`, `title`, `body` and `facts`. Document input is extracted text. Set `facts` to null for documents and tickets. Investigation facts contain integer `book_units`, `counted_units` and `supplier_late_hours`. Updates increase the connector revision when data changes. Use `runfettle mcp-stdio` to connect a standard local MCP client to the read tools.

The worker reclaims interrupted stages after their lease expires. A transient error consumes an attempt and schedules a retry. When a dispatched write reaches an uncertain terminal state, inspect the connector receipt with `runfettle effect-status RUN_ID` and reconcile with the connector owner before requesting another operation. CLI receipt lookup leaves the recorded workflow state intact.

Use **Replay** to reconstruct a recorded execution. An off-host reviewer can use `runfettle replay TRACE.json` on an exported JSON trace. It reconstructs recorded activity and never sends tool calls. Each approval request must match the predicted label and the exact record key and revision cited by that prediction. A matching digest alone cannot establish that the recorded events agree or authenticate their source.

To contain a damaged release, approve rollback to a previously deployed and currently passing version. This changes new runs only. Previously proposed and applied effects remain auditable. For a rollback of an operational change, use a separately approved compensating action through the service's governing system.

For backup, stop the web and worker processes, then use the SQLite backup API to back up both databases to protected storage along with `model.json`. Verify the connector journal, archive digests, current version and trace replay in an isolated restore. Restart the worker with the configured runtime. Sessions and operational evidence are sensitive. Bind services to loopback and use a managed TLS proxy with secure cookies and the exact permitted host if the organization authorizes a private deployment.
