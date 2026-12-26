import re
from decimal import Decimal

REF = {
    "invoice": r"\bINVOICE\s+([A-Z]{1,5}-[0-9]{1,10})\b",
    "purchase_order": r"\bPURCHASE ORDER\s+([A-Z]{1,5}-[0-9]{1,10})\b",
    "receipt": r"\bGOODS RECEIPT\s+([A-Z]{1,5}-[0-9]{1,10})\b",
}
AMOUNT = re.compile(
    r"\b(USD|CAD|EUR|GBP)\s+([0-9]{1,9}|[0-9]{1,3}(?:,[0-9]{3}){1,2})(\.[0-9]{2})\b", re.I
)
COUNT = re.compile(r"\b(?:Ship|Received) ([0-9]{1,8})\b", re.I)


def document_fields(label, body):
    references = {
        (kind, ref.upper())
        for kind, pattern in REF.items()
        for ref in re.findall(pattern, body, re.I)
    }
    reference = (
        next(iter(references))[1]
        if len(references) == 1 and next(iter(references))[0] == label
        else None
    )
    result = {"reference": reference}
    if label == "invoice":
        values = {
            (currency.upper(), int(Decimal(amount.replace(",", "") + cents) * 100))
            for currency, amount, cents in AMOUNT.findall(body)
        }
        match = next(iter(values)) if len(values) == 1 else (None, None)
        result.update(currency=match[0], amount_minor=match[1], review_required=len(values) != 1)
    else:
        counts = {int(qty) for qty in COUNT.findall(body)}
        result.update(
            quantity=next(iter(counts)) if len(counts) == 1 else None,
            review_required=len(counts) != 1,
        )
    result["review_required"] |= reference is None
    return result


# Conservative scope check. These patterns can veto a route, never select one.
TICKET_SIGNALS = {
    "access": r"\b(?:password|login|sign[ -]?in|log in|access|locked out|invitation|account recovery|authentication|verification code)\b",
    "billing": r"\b(?:refunds?|invoices?|billing|billed|payments?|charges?|charged|credit|debited|paid|card statement)\b",
    "fulfillment": r"\b(?:deliver(?:y|ed|ies)|shipping|shipments?|shipped|parcels?|packages?|carriers?|tracking|courier|freight|dispatch)\b",
}


def checked_prediction(workflow, label, record):
    from .contracts import investigation_label, telemetry

    result = {"model_label": label, "label": label, "abstained": False}
    if workflow == "document":
        result["fields"] = document_fields(label, record["body"])
        if result["fields"]["review_required"]:
            result.update(
                label=None, abstained=True, check="Missing or conflicting document fields"
            )
    elif workflow == "investigation":
        facts = telemetry(record["facts"])
        result["fields"] = facts
        result["label"] = investigation_label(label, facts)
        result["check"] = "Checked stock counts and supplier lateness"
    else:
        source = record["title"] + "\n" + record["body"]
        signals = {kind for kind, pat in TICKET_SIGNALS.items() if re.search(pat, source, re.I)}
        if signals != {label}:
            result.update(
                label=None, abstained=True, check="Route lacks unambiguous support in the ticket"
            )
    return result
