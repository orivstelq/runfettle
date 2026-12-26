"""Score frozen, synthetic cases once against a local candidate."""

import hashlib
import json
import resource
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

from runfettle.contracts import digest, spec_from
from runfettle.evaluation import REGRESSION, evaluate
from runfettle.inference import LocalModel


def fraction(items, test):
    return sum(test(c) for c in items) / len(items) if items else 0


def score(rows):
    supported = [c for c in rows if c["expected"]]
    return {
        "n": len(rows),
        "raw_n": len(supported),
        "raw_matches": sum(c["model_label"] == c["expected"] for c in supported),
        "raw": fraction(supported, lambda c: c["model_label"] == c["expected"]),
        "checked_matches": sum(c["pass"] for c in rows),
        "checked": fraction(rows, lambda c: c["pass"]),
    }


def main(path):
    frozen = json.loads(path.read_text())
    model = LocalModel(**frozen["configuration"])
    assert model.fingerprint == frozen["fingerprint"]
    assert (
        digest(frozen["dataset"]) == frozen["digest"]
        and digest(REGRESSION) == frozen["regression_digest"]
    )
    for name, expected in frozen["source"].items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == expected
    start = perf_counter()
    rows = []
    for kind, cases in frozen["dataset"].items():
        rows.extend(
            r | {"workflow": kind} for r in evaluate(spec_from(frozen["specs"][kind]), model, cases)
        )
    report = score(rows)
    report.update(
        dataset=frozen["digest"],
        model=model.fingerprint,
        elapsed_s=round(perf_counter() - start, 3),
        driver_maxrss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        platform=sys.platform,
        workflows={k: score([c for c in rows if c["workflow"] == k]) for k in frozen["dataset"]},
        classes={
            k or "abstain": score([c for c in rows if c["expected"] == k])
            for k in sorted({c["expected"] for c in rows}, key=str)
        },
        abstention=fraction(
            [c for c in rows if not c["expected"]], lambda c: c.get("abstained") is True
        ),
        exact_accepted_extractions=fraction(
            [
                c
                for c in rows
                if c.get("fields") is not None and c["workflow"] == "document" and c["actual"]
            ],
            lambda c: c["pass"],
        ),
        structured=fraction(rows, lambda c: c["error"] is None),
        completion_tokens=sum(c["tokens"] or 0 for c in rows),
        prompt_tokens=sum(c.get("prompt_tokens") or 0 for c in rows),
    )
    for name in ("latency_ms", "inference_ms"):
        times = sorted(c[name] for c in rows if c.get(name) is not None)
        report[name] = (
            {"median": median(times), "p95": times[int(0.95 * len(times))]} if times else None
        )
    gates = frozen["thresholds"]
    report["quality_passed"] = all(
        report[k] >= gates[k]
        for k in ("raw", "checked", "structured", "abstention", "exact_accepted_extractions")
    ) and all(
        v[k] >= gates[k + "_per_workflow"]
        for v in report["workflows"].values()
        for k in ("raw", "checked")
    )
    with path.with_suffix(".results.json").open("x") as out:
        json.dump(report | {"cases": rows}, out, indent=2)
        out.write("\n")
    print(json.dumps(report, indent=2))
    return int(not report["quality_passed"])


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
