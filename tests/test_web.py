import json
import re

from runfettle.web import app_for


def token(client, path="/"):
    return re.search(r'name="csrf" value="([A-Za-z0-9_-]+)"', client.get(path).text)[1]


def login(client, actor, password):
    reply = client.post(
        "/signin", data={"name": actor, "password": password, "csrf": token(client, "/signin")}
    )
    assert reply.status_code == 303 and reply.location == "/"
    assert "HttpOnly" in reply.headers["Set-Cookie"]


def test_browser_authorization_and_registered_tools(scene):
    settings, actors, model = scene
    app = app_for(settings.control, model, hosts=("localhost",))
    operator, author, reviewer = (app.test_client() for _ in range(3))
    assert operator.get("/runs/123/trace.json").status_code == 401
    assert operator.get("/", base_url="http://other.invalid").status_code == 400
    for client, key in ((operator, "pilot"), (author, "author"), (reviewer, "review")):
        login(client, key, actors["password"])
    spec = {
        "workflow": "ticket",
        "instruction": "Classify case.",
        "tools": ["ticket_read", "ticket_route"],
        "tool_budget": 5,
        "token_budget": 130,
        "attempts": 2,
        "deadline_seconds": 180,
    }
    payload = {"agent": "Router", "spec": json.dumps(spec)}
    assert author.post("/agents", data=payload).status_code == 403
    assert operator.post("/agents", data=payload | {"csrf": token(operator)}).status_code == 403
    registration = author.post("/agents", data=payload | {"csrf": token(author)})
    assert registration.status_code == 303
    path = registration.location
    assert (
        reviewer.post(
            path + "/deploy",
            data={"action": "deploy", "note": "Early release", "csrf": token(reviewer)},
        ).status_code
        == 409
    )
    assessed = author.post(path + "/evaluate", data={"csrf": token(author)})
    assert assessed.status_code == 303
    assert (
        reviewer.post(
            path + "/deploy",
            data={
                "action": "deploy",
                "evaluation": 1,
                "note": "Regression accepted",
                "csrf": token(reviewer),
            },
        ).status_code
        == 303
    )
    assert operator.get("/tools").status_code == 200
    assert "Approval required" in operator.get("/tools").text
