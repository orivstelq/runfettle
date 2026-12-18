import pytest

from runfettle.contracts import Invalid, digest
from runfettle.replay import replay


def trace_for(action):
    evidence = {"key": "example", "revision": 1}
    events = [
        ("enqueued", {}),
        ("evidence", {"record": evidence}),
        ("prediction", {"evidence": evidence, "label": "support"}),
        ("approval_requested", action | {"effect_id": digest(["demo", action])}),
    ]
    body = {
        "run": "demo",
        "version": "v1",
        "model": "fixture",
        "events": [
            {"seq": seq, "kind": kind, "data": data}
            for seq, (kind, data) in enumerate(events, start=1)
        ],
    }
    return body | {"digest": digest(body)}


@pytest.mark.parametrize("change", [{"key": "different"}, {"revision": 2}, {"revision": True}])
def test_replay_requires_the_exact_proposed_record(change):
    action = {"key": "example", "revision": 1, "label": "support"}
    assert replay(trace_for(action))["terminal"] is None
    with pytest.raises(Invalid, match="recorded proposal"):
        replay(trace_for(action | change))
