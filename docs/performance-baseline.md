# Local performance before v1

Measured on `de9663f` with the added [SQLite workload](../scripts/benchmark.py).
Apple M2, 8 GB unified memory, macOS 27.3 arm64, Python 3.12.16, SQLite
3.54.1, local WAL and synchronous FULL. These are single-machine observations.
Other desktop activity and operating system caches were uncontrolled.

## Model and installation

The [original configuration](operator.md#local-model) ran on numeric loopback.
Verified the documented SHA-256 values for Qwen 2.5 1.5B Instruct Q4_K_M
and the macOS llama.cpp archive. The local server binary matched the member
in the archive (`4f93ed7028b726f0df2db407d81621d939c7afff92625abd48ae1bba8f74bed6`).
It reported build 13171, commit `88405c1af`. Seed 17, temperature zero, one
slot, context 2048 and up to 64 completion tokens per inference.

Ran [real_model.py](../scripts/real_model.py) three times against the same
health-ready server with no discarded warm-up. Each invocation evaluates
18 synthetic cases on `holdout-v1-6f594b4b0e20`, then runs one additional
sample per workflow including a reviewed ticket. Percentiles below use
the original script's rounded index into sorted case times. Each case
includes MCP launch, read, inference and checks. The timed process includes
setup and all three sample workflows. RSS from macOS time -l is for the
Python driver and excludes the separate model server.

| Trial | Raw | Checked | Completion tokens on 18 cases | Case p50 / p95 ms | Process s | Driver peak bytes |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 16/18 | 18/18 | 224 | 307.89 / 388.96 | 6.29 | 46874624 |
| 2 | 16/18 | 18/18 | 224 | 309.53 / 347.53 | 6.45 | 46694400 |
| 3 | 16/18 | 18/18 | 224 | 317.43 / 339.15 | 6.25 | 46661632 |

Each trial had six raw document matches, four investigation matches and
six ticket matches. Both healthy investigations (H-I13 and H-I16) were
classified as stock variance and corrected from telemetry. The historical
benchmark checks field availability and omits exact-value scoring. Repetition measures
variability on the same 18 examples. It does not add held-out examples.

Separately checked the v0.1.0 GitHub release manifest against its published
digest, verified all four listed files and matched COMMIT to the peeled tag.
Outside the checkout, one timed trial took 7.28 s from creating an empty
uv environment through hashed dependency installation, wheel installation,
sample initialization and completion of the same benchmark using the installed
package. This excludes downloads, model startup and interactive setup.
It uses cached packages and an already running server. The benchmark creates
its own isolated state. This timing is not a new user's onboarding time.

## Scheduling and reads

Run `uv run --locked python -m scripts.benchmark`. Each trial creates a new
pair of databases and 10,000 cancelled runs with two events each. Model and
deployment evidence are synthetic for this scheduling test only. Each read
column reports the median after one untimed warm-up, with 50 repetitions
for the initial 31-row status-filtered history query, one export plus
replay, and one direct read. MCP uses 10 repetitions of the same document
read with a fresh subprocess per call. Times include database connection.

| Trial | Claim threads | History ms | Trace ms | Direct ms | MCP ms | Enqueues/s | Claims/s | Control bytes before enqueue |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 1 | 1.6794 | 0.4752 | 0.4010 | 32.2390 | 1074.8 | 978.8 | 5287936 |
| 1 | 4 | 1.8406 | 0.5417 | 0.4908 | 32.9419 | 1054.5 | 1486.5 | 5287936 |
| 2 | 1 | 1.7304 | 0.5252 | 0.4688 | 33.1447 | 1019.0 | 939.7 | 5275648 |
| 2 | 4 | 1.7909 | 0.5266 | 0.4498 | 33.3118 | 1022.6 | 1716.0 | 5287936 |
| 3 | 1 | 1.6734 | 0.5206 | 0.4572 | 32.2793 | 1032.5 | 979.4 | 5275648 |
| 3 | 4 | 1.7810 | 0.5320 | 0.4583 | 32.8886 | 1058.2 | 1441.0 | 5279744 |

Each throughput figure is one batch of 120 operations without warm-up.
Enqueue uses one sequential writer with a transaction per run. Claims
use one or four threads with independent connections and a fixed logical
clock to exclude lease expiry. All 720 claims matched unique enqueued IDs.
The workload ends at reservation, before inference or connector dispatch.
The process boundary accounts for a measurable read cost. Keeping the MCP
isolation boundary is appropriate at this scale.
