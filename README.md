# Runfettle

Runfettle is a local control plane for deploying, evaluating and supervising
task-specific agents. A version fixes its workflow, instructions, tools and
budgets. Deployment requires an evaluated version and a separate reviewer.
Changing a ticket requires another decision on the exact proposal and source
revision.

[Try the recorded demo](https://orivstelq.github.io/runfettle/demo/) ·
[Installation](https://orivstelq.github.io/runfettle/install/) ·
[Release assets](https://github.com/orivstelq/runfettle/releases/tag/v1.0.0)

![Ticket routing review in the local console](docs/images/approval.png)

## Start with a recording

Use Python 3.12 and uv. In an empty directory, download the release with the
GitHub CLI or use the release assets link. Compare the manifest digest with
GitHub before installing. The commands below use a macOS shell.

```sh
gh release download v1.0.0 -R orivstelq/runfettle
shasum -a 256 SHA256SUMS
shasum -a 256 -c SHA256SUMS
uv venv --python 3.12
uv pip sync --require-hashes runfettle-runtime.txt
uv pip install --no-deps runfettle-1.0.0-py3-none-any.whl
source .venv/bin/activate
runfettle demo
```

Open [the local viewer](http://127.0.0.1:8034/). Inspect the source, select
a prediction, simulate a decision or replay the interrupted delivery.
The viewer uses synthetic recordings. It creates no accounts, writes no
tickets and loads no model. Ctrl-C stops it.

## Run a live agent

Follow the [operator guide](docs/operator.md) to verify and start llama.cpp,
set up a separate workspace, configure the model and run `runfettle up`.
Choose document extraction, stock and shipment investigation, or ticket
routing. All inference stays on numeric loopback. No weights are bundled.

The release qualification used local Qwen 2.5 1.5B Instruct. It matched 35
of 36 supported labels without correction. The checked workflows passed
48 of 48 synthetic cases, including 12 required abstentions. The [evaluation
record](docs/verification.md) includes an earlier failed qualification.

## Scope and evidence

- [Agent development and MCP](docs/development.md)
- [Architecture and recovery semantics](docs/architecture.md)
- [Security assumptions](SECURITY.md)
- [Verification and performance](docs/verification.md)
- [Design decisions](DESIGN.md) and [comparison](docs/gap-assessment.md)
- [Changelog](CHANGELOG.md) and [simulated engagement](docs/engagement.md)

The supported boundary is a single trusted host with local SQLite storage.
Only the bundled ticket connector implements the documented receipt behavior.
No hosted control service, tenant isolation, SSO or distributed scheduler
is included.
