# Runfettle release assessment

Baseline commit `de9663f` includes the v0.1.0 implementation, the replay
binding change in PR 1 and the console refresh in PR 2. The published
[v0.1.0 assets](https://github.com/orivstelq/runfettle/releases/tag/v0.1.0)
include a wheel, source archive, runtime manifest, checksums and commit
record. The annotated tag resolves to `72a486f`. The existing
[model report](real-model-darwin-arm64.json) is historical evidence.

## Interface review

Reviewed the vendors' published screenshots and documentation alongside
the local evaluation, approval and mobile execution views. These observations
concern interaction design. They do not establish performance equivalence.

| Evidence | Observed interaction | Baseline gap and decision |
| --- | --- | --- |
| [LangSmith comparison](https://docs.langchain.com/langsmith/compare-experiment-results) and [deployment guide](https://docs.langchain.com/langsmith/deployments) | Select experiments, choose a reference and inspect traces side by side. | The version page shows a single result set. Compare revisions by dataset and case, with checked and original predictions separated. |
| [LangGraph Studio screenshot](https://www.langchain.com/blog/langgraph-studio-the-first-agent-ide), [local startup](https://docs.langchain.com/langsmith/quick-start-studio) and [interrupt semantics](https://docs.langchain.com/oss/python/langgraph/interrupts) | The published Studio example separates the graph from thread state. An interrupt persists a point at which human input is needed. | The console buries waiting work in individual runs. Surface the durable decision with its expiry and evidence. A short stage list fits the three fixed workflows. |
| [Temporal Web UI](https://docs.temporal.io/web-ui) and [execution screenshots](https://learn.temporal.io/tutorials/ai/durable-ai-agent/) | A filterable execution list leads to summary, input, result and event details. | Runfettle offers a status filter and individual event disclosures. Preserve list context and distinguish retry, lease recovery and receipt confirmation in the timeline. |
| [Langfuse comparison](https://langfuse.com/docs/evaluation/experiments/compare-experiments) | A case opens beside the experiment table. Score filters and a baseline expose regressions. | Local results lack a cross-version comparison. Pair cases, retain their inputs and display eligibility next to the evidence. |
| [Dify run history](https://docs.dify.ai/en/self-host/use-dify/debug/history-and-logs), [version control](https://docs.dify.ai/en/cloud/use-dify/build/version-control) and [quick start](https://docs.dify.ai/en/quick-start) | Separate result, detail and tracing views accompany a version list and a worked example. | Replace mandatory JSON entry with typed fields. Separate version creation, release review and execution. Start the demo with a trace that can be inspected immediately. |

## Release priorities

1. **Correctness and authority.** The control store uses immediate transactions
   for claims, leases and review. A run stores the version and model fingerprint.
   A later evaluation blocks new starts. The deployment form does not name the
   evaluation that the reviewer saw. The model fingerprint omits alias and
   endpoint. A worker checks the deadline before dispatch but can accept a
   late inference. Replay accepts a receipt with the approved ID even when
   other fields differ. Close these gaps before trusting new evidence.
2. **Effect recovery.** The local connector matches the payload on duplicate
   delivery and commits revision and receipt together. The existing test
   terminates a worker after commit. Add pre-commit termination, simultaneous
   delivery and reviewer contention. A receipt lookup is currently read-only.
   Keep uncertain outcomes distinct from failures and no-ops.
3. **Evidence quality.** A six-case evaluation per workflow checks labels
   and presence of document fields. It does not score exact extracted values.
   The schema forces a label even for unsupported tickets. Separate regression
   from fresh tests. Measure abstention, exact fields and inference time.
4. **Operation and installation.** The browser currently has three navigation
   entries. It lacks a dedicated queue, heartbeat, multi-filter history and
   guided configuration. Two services and an external local model are needed
   to try the console. Preserve separate services while adding diagnostics,
   a supervised launcher and an isolated recording viewer.
5. **Distribution.** Verify package installation and migration independently
   of the checkout. Gate publication on local model results, security and
   recovery checks, accessible browser workflows, approved design and CI.
   The SQLite owner can alter both stores. No distributed durability or
   independent audit integrity follows from the trace digest.

## Delivered comparison

The release now keeps selected execution events beside filtered results,
compares aligned cases across revisions, exposes approvals separately and
provides an immediate recorded example. These address the interaction gaps
observed in Temporal, LangSmith, Langfuse, Studio and Dify. The scope remains
three fixed workflows. There is no general graph authoring, hosted tracing,
fleet deployment or distributed persistence. Runfettle concentrates on
reviewing a specific revision and recovering evidence from a connector it
controls. The comparison is qualitative. No competitor benchmarks were run.
