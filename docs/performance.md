# Single-host measurements

Apple M2, 8 GB unified memory, macOS 27.3 arm64, Python 3.12.16 and SQLite
3.54.1. See the [workload and warm-up policy](performance-baseline.md).
The [baseline](../verification/sqlite-baseline.json) and
[candidate](../verification/sqlite-v1.json) contain all six trials per
revision, three with each claim thread count. Values below are medians
of trial results, including both thread configurations for sequential work.

| Operation | Baseline | 1.0 candidate |
| --- | ---: | ---: |
| Enqueue per second | 1043.5 | 905.7 |
| Claims per second, one thread | 978.8 | 983.5 |
| Claims per second, four threads | 1486.5 | 1445.4 |
| History query on 10,000 runs, ms | 1.756 | 0.609 |
| Two-event trace export and replay, ms | 0.526 | 0.540 |
| Direct connector read, ms | 0.458 | 0.450 |
| Fresh MCP process and read, ms | 32.915 | 32.448 |
| Control store after 10,000 cancellations, bytes | 5283840 | 11659264 |

The new version indexes recent runs and records a configuration snapshot,
dataset and evaluation for every enqueue. History reads were faster.
The extra stored data and indexes coincide with higher disk use and slower
enqueue. These measurements do not isolate the cost of each change. The
history benchmark keeps the original SELECT constant across versions. It
does not time page rendering. All 720 reservations on each revision were
unique. Claims per second do not measure model or workflow throughput.

## Inference and startup

The same three-run model procedure used the same weights and server
settings. The 18 shared regression examples had candidate case p50 times
of 295.90, 290.77 and 292.46 ms, and p95 times of 324.93, 344.20 and
345.03 ms. The historical p50 values were 307.89, 309.53 and 317.43 ms.
The new prompt and four additional abstention tests change the workload.
Full candidate driver runs took 6.82, 6.95 and 6.90 s including the three
live workflows. Peak driver RSS ranged from 47.0 to 48.4 MB.

On the [second frozen set](../verification/fresh-02.results.json), 48
cases took 13.34 s. Median / p95 model requests were 264.87 / 294.60 ms,
and complete evaluation cases were 301.44 / 348.23 ms, including MCP
startup, read and validation. The model reported 6077 prompt and 600
completion tokens. The evaluation driver's peak RSS was 29,835,264 bytes.
The separate model server and GPU allocations are excluded. No claim is
made about whole-system peak memory or production throughput.

Two cached, automated wheel trials took 0.642 and 0.574 seconds from uv
environment creation to verifying a successful recorded trace. First live
document completion took 4.571 and 4.495 seconds from the same start,
including guided account creation through a pseudo-terminal, a ready local
model, evaluation and deployment through Python, and the supervised worker.
Downloads, model startup, human reading and decision time are excluded.
The [prior install measurement](performance-baseline.md) used a different
endpoint and should not be treated as a speedup comparison.

A local Chromium preview exercised the five target widths in ascending
order. One recovery selection at each width took 34, 34, 35, 34 and 33 ms
from the Playwright click request to visible receipt text, after loading
and interacting with the page. These times include automation overhead.
