from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .contracts import (
    READ_TOOLS,
    Conflict,
    Forbidden,
    Invalid,
    ServiceUnavailable,
    authorize_tool,
    digest,
)
from .db import Database
from .demo import VALIDATION_OBJECTS, facts_for
from .extract import checked_prediction
from .mcp_client import invoke

EXPECTED_FIELDS = {
    "H-D11": {"reference": "B-102", "currency": "USD", "amount_minor": 89025},
    "H-D12": {"reference": "EQ-981", "quantity": 75},
    "H-D13": {"reference": "RN-91", "quantity": 25},
    "H-D14": {"reference": "ZA-81", "currency": "CAD", "amount_minor": 76045},
    "H-D15": {"reference": "VM-24", "quantity": 200},
    "H-D16": {"reference": "RV-812", "quantity": 12},
}
REGRESSION = {
    kind: [
        dict(key=k, title=t, body=b, expected=e, facts=facts_for(k), fields=EXPECTED_FIELDS.get(k))
        for k, t, b, e in rows
    ]
    for kind, rows in VALIDATION_OBJECTS.items()
}
REGRESSION["ticket"] += [
    dict(
        key="R-T01",
        title="General question",
        body="What are your office hours?",
        expected=None,
        facts=None,
        fields=None,
    ),
    dict(
        key="R-T02",
        title="Two requests",
        body="Reset my password and refund my last payment.",
        expected=None,
        facts=None,
        fields=None,
    ),
]
REGRESSION["document"] += [
    dict(
        key="R-D01",
        title="Invoice question",
        body="INVOICE B-85. Due USD 45.00 or USD 54.00.",
        expected=None,
        facts=None,
        fields=None,
    ),
    dict(
        key="R-D02",
        title="Incomplete",
        body="GOODS RECEIPT RN-8. Count missing.",
        expected=None,
        facts=None,
        fields=None,
    ),
]
DATASET = "regression-v2-" + digest(REGRESSION)


def evaluate(spec, model, items=None):
    model.check()
    results = []
    tool = READ_TOOLS[spec.workflow]
    authorize_tool(spec, tool)
    if items is None:
        items = REGRESSION[spec.workflow]
    with TemporaryDirectory(prefix="runfettle-evaluation-") as folder:
        db = Database(Path(folder) / "eval.sqlite")
        db.migrate("connector.sql")
        with db.connect(write=True) as conn:
            conn.executemany(
                "INSERT INTO objects VALUES (?,?,?,?,1,NULL,?)",
                [(x["key"], spec.workflow, x["title"], x["body"], x["facts"]) for x in items],
            )
        for x in items:
            start = perf_counter()
            result = dict(
                object=x["key"],
                expected=x["expected"],
                expected_fields=x["fields"],
                actual=None,
                model_label=None,
                tokens=None,
                error=None,
            )
            result["pass"] = False
            try:
                evidence = invoke(db.path, tool, {"key": x["key"]}, timeout=5)
                before = perf_counter()
                pred = model.predict(
                    spec, evidence, "", maximum=min(64, spec.token_budget), timeout=12
                )
                result.update(
                    inference_ms=round((perf_counter() - before) * 1000, 3),
                    tokens=pred.tokens,
                    prompt_tokens=pred.prompt_tokens,
                    model_label=pred.label,
                    evidence=evidence,
                )
                checked = checked_prediction(spec.workflow, pred.label, evidence)
                result.update(
                    actual=checked["label"],
                    fields=checked.get("fields"),
                    abstained=checked["abstained"],
                    check=checked.get("check"),
                )
                result["pass"] = result["actual"] == x["expected"] and (
                    x["fields"] is None
                    or all(result["fields"].get(k) == v for k, v in x["fields"].items())
                )
            except (Invalid, Conflict, Forbidden, ServiceUnavailable) as exc:
                result["error"] = str(exc)
            result["latency_ms"] = round((perf_counter() - start) * 1000, 2)
            results.append(result)
    return results
