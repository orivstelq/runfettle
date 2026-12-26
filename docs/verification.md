# Verification

## Reproduce the local checks

From a checkout on a system with Python 3.12 and uv, run the following.

```sh
uv sync --locked --python 3.12
uv run --locked ruff check src tests scripts
uv run --locked ruff format --check src tests scripts
uv run --locked pytest -q
uv export --locked --no-dev --no-emit-project --no-header -o runtime.txt
uv run --locked pip-audit --require-hashes -r runtime.txt
```

There is no configured type checker. CI runs the locked tests and a clean
wheel install on macOS and Ubuntu. The local suite uses real SQLite stores
and the official MCP client. Model doubles exercise control flow, never
inference quality. Tests cover authorization, stale or modified decisions,
expiry, disabled users, host and origin checks, malformed outputs, exhausted
budgets, cancellation, concurrent claims and reviewers, abrupt process
termination before and after commit, restoration and offline replay.

A process exits inside the connector transaction after both changes and
before commit. SQLite rolls those changes back. A second test exits a worker
after the connector commit and before acknowledgement. Recovery observes
one effect and revision 2. Four simultaneous calls with one approved payload
also returned identical receipts. No unauthorized writes or duplicate effects
were observed in these tests. This is a property tested on the bundled
connector and local stores.

## Real model

Use the [verified llama.cpp configuration](operator.md#local-model) with
numeric loopback, one slot, seed 17, temperature zero and context 2048.

```sh
uv run --locked python scripts/real_model.py http://127.0.0.1:8033 qwen25-6a1a2eb6d15622bf \
  6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e llama-b13171
```

This runs the 22 regression cases and one operational example per workflow,
including ticket approval and replay. The summary counts raw matches on
the 18 supported labels. Four additional cases require checked abstention.
The [historical 18-case record](real-model-darwin-arm64.json) remains
unchanged. The 0.5B candidate previously matched five of nine development
cases. The 1.5B Q4_K_M model met the current criteria without new weights.

### Qualification

The [frozen criteria](../verification/criteria.md) specify raw, checked,
extraction and safety gates. Each case uses synthetic connector data.
The expected labels, fields, model configuration, dataset digests and
policy source hashes were committed before inference.

| Set | Freeze | Raw supported labels | Checked outcomes | Result |
| --- | --- | --- | --- | --- |
| [First](../verification/fresh-01.results.json) | e811dc6 | 31/36 | 48/48 | Failed. Investigations were 7/12, below 60%. |
| [Second](../verification/fresh-02.results.json) | 92fe395 | 35/36 | 48/48 | Passed all predeclared quality gates. |

After the first failure, separate [development inputs](../verification/development.json)
showed incorrect stock variance labels on matching counts. Providing a
signed unit difference with explicit zero-value instructions changed raw
development results from [7/9](../verification/dev-before.json) to
[9/9](../verification/dev-after.json). The original set was retired.
The second qualification used different titles, keys and bodies with
unchanged thresholds. Raw accuracy includes the structured input features.

On the second set all four examples in each of invoice, purchase order,
goods receipt, stock variance, supplier delay, billing, fulfillment and
access matched raw labels. Healthy matched three of four. The typed
telemetry check corrected the remaining case. All 12 supported documents
had the exact expected fields, including four exact currency and minor-unit
pairs. Six uncertain documents and six unsupported or ambiguous tickets
abstained. All 48 completions passed structural checks. These results do
not estimate accuracy on customer data or establish human adjudication.

The scoring harness calls only the registered reader. Injected data cannot
select a writer. Unsupported tool requests, invalid model output, duplicate
delivery and resource exhaustion are tested separately. To reproduce
second-set scoring without overwriting the record, copy
`verification/fresh-02.json` to a fresh directory, then from the repository
run `uv run --locked python scripts/qualify.py PATH/TO/fresh-02.json`.
The script writes a new sibling results file and refuses an existing one.
The published examples are now regression evidence for future work.

## Browser and recording checks

Run `npm ci` and use Playwright Chromium or set `RUNFETTLE_CHROME` for the
console test. With the local model running, set `RUNFETTLE_BROWSER_MODEL`
to the contents of the sample model.json and run `npm run browser`.
Three separate sessions register, evaluate, deploy, inspect, approve,
export and replay. They also copy, reject, evaluate again, deploy, roll
back and deny routing. Normal functional sessions enforce CSP. A separate
audit session permits axe injection for WCAG A and AA rules.

Generate new synthetic recordings only in development with
`python -m scripts.record` and the same four model arguments. This replaces
the packaged fixtures after verification and includes a real lease wait.
For a preview, assemble the public site in a fresh directory with
`python scripts/site.py artifacts/preview/runfettle`. Serve its parent on
numeric loopback port 8311 and run `node scripts/public.mjs`. The script
also accepts the deployed project URL. It tests selection, all filters,
event navigation, evidence, decisions, receipt recovery, version comparison,
keyboard use, reset, reload, reduced motion and horizontal overflow at
375, 768, 1024, 1440 and 1920px. Automated checks are not certification.

## Build and verify

Use a clean checkout and a fresh output path with `scripts/release.sh`.
It builds a wheel from the source distribution, exports the locked runtime
hashes and a CycloneDX 1.5 SBOM, and records HEAD. The macOS install
test uses a separate temporary directory. Run
`python scripts/verify_install.py NEW_ASSETS OLD_ASSETS` followed by
the four model arguments. OLD_ASSETS must contain verified v0.1.0 files.
It exercises guided setup, supervision, doctor, a successful live run,
shutdown, prior-wheel initialization, migration twice and three replays.
Verify the release's SHA256SUMS and COMMIT against the annotated tag.

See [performance measurements](performance.md) and the
[baseline methodology](performance-baseline.md).
