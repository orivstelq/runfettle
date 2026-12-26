"""Investigation development cases, isolated from both qualification sets."""

import json
import sys
from pathlib import Path
from time import perf_counter

from runfettle.inference import LocalModel
from scripts.real_model import config

model = LocalModel(*sys.argv[1:])
spec = config("investigation")
results = []
for title, body, book, count, late, expected in json.loads(
    Path("verification/development.json").read_text()
):
    evidence = dict(
        title=title,
        body=body,
        facts=dict(book_units=book, counted_units=count, supplier_late_hours=late),
    )
    start = perf_counter()
    pred = model.predict(spec, evidence, "", maximum=64, timeout=12)
    results.append(
        dict(
            title=title,
            raw=pred.label,
            expected=expected,
            tokens=pred.tokens,
            ms=round(1000 * (perf_counter() - start), 2),
        )
    )
print(
    json.dumps(
        dict(
            fingerprint=model.fingerprint,
            matches=sum(x["raw"] == x["expected"] for x in results),
            results=results,
        ),
        indent=2,
    )
)
