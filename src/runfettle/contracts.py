import hashlib
import json
import re
from dataclasses import dataclass

ROLES = frozenset({"developer", "operator", "reviewer", "admin"})
READ_TOOLS = {"document": "document_read", "investigation": "signal_read", "ticket": "ticket_read"}
ROUTES = {
    "document": {
        "invoice": "supplier invoice",
        "purchase_order": "purchase order",
        "receipt": "goods receipt",
    },
    "investigation": {
        "supplier_delay": "late vendor shipment",
        "stock_variance": "book and count differ",
        "healthy": "checks within expected range",
    },
    "ticket": {
        "billing": "invoice, refund, or payment",
        "fulfillment": "shipping or delivery",
        "access": "account sign-in or access",
    },
}
WRITE_TOOL = "ticket_route"
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}")
DIGEST = re.compile(r"[a-f0-9]{64}")
PROMPT_REVISION = "workflow-classification-v3"


class Invalid(ValueError):
    pass


class Forbidden(ValueError):
    pass


class Conflict(ValueError):
    pass


class ServiceUnavailable(ValueError):
    pass


def dump(value):
    return json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def digest(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Invalid("duplicate JSON field")
        result[key] = value
    return result


def invalid_constant(_value):
    raise Invalid("nonfinite JSON number")


def read_json(raw):
    try:
        return json.loads(raw, object_pairs_hook=strict_object, parse_constant=invalid_constant)
    except (TypeError, ValueError, RecursionError, UnicodeError) as exc:
        raise Invalid("invalid JSON") from exc


def fields(obj, *keys):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise Invalid("unexpected or missing object fields")
    return obj


def identifier(value):
    if not isinstance(value, str) or not IDENT.fullmatch(value):
        raise Invalid("invalid identifier")
    return value


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise Invalid("integer is outside the supported range")
    return value


def text(value, maximum, *, optional=False):
    if not isinstance(value, str) or len(value) > maximum:
        raise Invalid("text limit exceeded")
    if not optional and not value.strip():
        raise Invalid("text is required")
    if any(
        (ord(char) < 32 and char not in "\n\t") or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF
        for char in value
    ):
        raise Invalid("invalid character in text")
    return value.strip()


@dataclass(frozen=True)
class Spec:
    workflow: str
    instruction: str
    tools: tuple[str, ...]
    tool_budget: int
    token_budget: int
    attempts: int
    deadline_seconds: int

    def asdict(self):
        return {
            "workflow": self.workflow,
            "instruction": self.instruction,
            "tools": list(self.tools),
            "tool_budget": self.tool_budget,
            "token_budget": self.token_budget,
            "attempts": self.attempts,
            "deadline_seconds": self.deadline_seconds,
        }


def spec_from(obj):
    fields(
        obj,
        "workflow",
        "instruction",
        "tools",
        "tool_budget",
        "token_budget",
        "attempts",
        "deadline_seconds",
    )
    workflow = identifier(obj["workflow"])
    if workflow not in READ_TOOLS:
        raise Invalid("unknown workflow type")
    allowed = {READ_TOOLS[workflow]}
    if workflow == "ticket":
        allowed.add(WRITE_TOOL)
    tools = obj["tools"]
    if (
        not isinstance(tools, list)
        or not all(isinstance(item, str) for item in tools)
        or len(tools) != len(set(tools))
        or READ_TOOLS[workflow] not in tools
        or set(tools) - allowed
    ):
        raise Invalid("tool permissions must include the workflow reader and only registered tools")
    return Spec(
        workflow,
        text(obj["instruction"], 550),
        tuple(sorted(tools)),
        integer(obj["tool_budget"], 2 if WRITE_TOOL in tools else 1, 12),
        integer(obj["token_budget"], 32, 512),
        integer(obj["attempts"], 1, 4),
        integer(obj["deadline_seconds"], 20, 3600),
    )


def authorize_tool(spec, tool, *, approved=False):
    if tool not in spec.tools or tool not in {READ_TOOLS[spec.workflow], WRITE_TOOL}:
        raise Forbidden("tool is outside this agent version's permissions")
    if tool == WRITE_TOOL and (spec.workflow != "ticket" or not approved):
        raise Forbidden("ticket routing needs a recorded approval")


def prediction_schema(workflow):
    return {
        "type": "object",
        "properties": {"label": {"type": "string", "enum": list(ROUTES[workflow])}},
        "required": ["label"],
        "additionalProperties": False,
    }


def telemetry(obj):
    fields(obj, "book_units", "counted_units", "supplier_late_hours")
    return {
        "book_units": integer(obj["book_units"], 0, 1_000_000),
        "counted_units": integer(obj["counted_units"], 0, 1_000_000),
        "supplier_late_hours": integer(obj["supplier_late_hours"], 0, 24 * 365),
    }


def investigation_label(label, facts):
    data = telemetry(facts)
    supported = set()
    if data["book_units"] != data["counted_units"]:
        supported.add("stock_variance")
    if data["supplier_late_hours"]:
        supported.add("supplier_delay")
    if not supported:
        return "healthy"
    if label in supported:
        return label
    return sorted(supported)[0]
