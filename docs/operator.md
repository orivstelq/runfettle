# Install and operate Runfettle

## Installation

Follow the [wheel instructions](../README.md#start-with-a-recording) in a
new directory. To develop from source use `uv sync --locked --python 3.12`
and prefix commands with `uv run --locked`. Stop the recorded demo before
using the default operational port.

The live reference platform is macOS 27.3 arm64, Apple M2 with 8 GB RAM,
CPython 3.12.16. CI exercises the locked Python suite on macOS 15 and
Ubuntu. Compatibility tests do not establish live inference performance
on those runners. Windows and network filesystems are outside this release.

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

Downloads are optional. Reserve at least 2 GB of local disk for the 1.12 GB
GGUF, 17.3 MB macOS arm64 archive, extraction and Python environment.
Keep additional room for traces and backups. Check files with
`shasum -a 256 FILE` and confirm `llama-server --version` reports build
13171, commit 88405c1af. The alias includes the digest prefix. A matching
alias alone cannot establish provenance.

## Initialize and supervise

In a second activated terminal use a new directory. The default workspace
is `runfettle-state` relative to the current directory. To choose another
location put `--state PATH` before each subcommand. Keep the directory on a
local filesystem with SQLite WAL and restrict it to its owner.

```sh
runfettle setup
runfettle model-config http://127.0.0.1:8033 qwen25-6a1a2eb6d15622bf \
  6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e llama-b13171
runfettle up
```

Setup prompts for separate developer, operator and reviewer names and
passwords in the terminal. It seeds synthetic examples and refuses to
replace an existing directory. Use individual accounts for real operation.
The sample exercise demonstrates roles, not independent human oversight.

Open [the console](http://127.0.0.1:8034/). Run `runfettle doctor` from a
second activated terminal with the same workspace. A zero exit requires
healthy schemas and file modes, the configured model and a matching worker
heartbeat within 30 seconds. Ctrl-C stops the launcher and joins the worker.
Stop the independently managed model server separately.

For an empty workspace use `runfettle init` instead of setup. The owner
can run `runfettle user-add NAME ROLE` and `runfettle user-disable NAME`.
Options for ROLE are developer, operator, reviewer and admin. Configure
the model before running `runfettle serve` and `runfettle worker` separately.
Use `worker --once` to process at most one stage. Do not expose the
management socket through a public proxy or tunnel.

## First execution

1. As the developer open Agents. Register a document version with the
   default limits, open its version and run the regression evaluation.
2. As the reviewer, inspect the cases and record a deployment decision
   with a reason. A rejection requires a new evaluation before deployment.
3. As the operator, open Runs, choose the agent and queue `DOC-216`.
   Open the result and check reference IV-4217 and USD 126050 minor units.
4. For investigation use `SIG-533`. For ticket routing use `TCK-304`
   with routing enabled. In Approvals compare the unassigned record at
   revision 1 with the proposed route. Review the source before deciding.
5. Check the receipt on the run after dispatch. Export only to a protected
   location. `runfettle replay TRACE.json` checks the recorded events offline.

For version comparison, permissions and import examples see the
[developer guide](development.md).

## Upgrade and recovery

Before upgrading from 0.1.0, drain the queue and reconcile dispatched
writes under the old runtime. Stop all services and MCP clients, then
back up both stores and model.json together. Use separate environments
for the old and new wheels. With the new wheel run `runfettle init` on the
existing state. It upgrades control schema 1 to 2, preserving connector
schema 1 and prior evidence. Do not add sample data to operational state.
The policy fingerprint and regression set changed. Re-evaluate and approve
versions before new runs. Never point the old binary at the migrated database.

For a quiesced backup, use a new, access-restricted destination. From the
directory containing the default workspace run the following with Python 3.12.

```python
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

source = Path("runfettle-state")
target = Path("runfettle-backup")
target.mkdir(mode=0o700)
for name in ("control.sqlite", "connector.sqlite"):
    out = target / name
    out.touch(mode=0o600)
    with closing(sqlite3.connect((source / name).resolve().as_uri() + "?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(out)) as dst:
            src.backup(dst)
            assert dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not dst.execute("PRAGMA foreign_key_check").fetchall()
shutil.copy2(source / "model.json", target / "model.json")
```

Restore by copying the full backup to a new protected directory. Keep
dispatch stopped until the receipt journal, revisions, approved version
and representative replay match the expected point in time. Check for
post-backup writes before putting restored state in service. A stale backup
cannot establish that intervening effects never happened. Protect sessions
and passwords in backups. To reverse an upgrade, use the original wheel
with a copy of the original snapshot after reconciling later changes.

| Symptom | Action |
| --- | --- |
| Model unavailable | Verify numeric loopback, port, alias, weights and build. Restart the services after changing model configuration. |
| Worker unavailable | Check that both processes use the same workspace and fingerprint. Start the missing service and retry doctor. |
| Deployment unavailable | Check the latest evaluation, dataset, independent reviewer and configured model. Re-evaluation suspends new starts until approved. |
| Revision changed | Re-read the object through a new run. The old approval cannot transfer. |
| Uncertain effect | Stop changes to the record. Run `runfettle effect-status RUN_ID`, compare the receipt, payload and connector revision, and reconcile with the owner. A missing receipt alone does not authorize a new write. |
| Queue full | Inspect pending reviews, deadlines and worker health. At most 160 active runs are admitted. |
| Review required | Inspect the original source. Resolve missing or contradictory data before a new run. No routing proposal is issued on abstention. |

A deployment rollback selects an eligible prior version for new work.
It does not undo ticket mutations. A business correction requires a
separate authorized action.
