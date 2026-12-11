"""The end-to-end slice, exercised through HTTP.

What these prove, and what you say when a judge asks "did you test it?":
the happy path works, the lifecycle refuses what it should refuse, and the
audit trail records who did what.
"""


def test_health_reports_stub_mode(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert body["llm"] == "stub"


def test_the_whole_lifecycle(client):
    created = client.post("/api/items", json={"body": "Water damage, urgent."})
    assert created.status_code == 201
    item = created.json()
    assert item["status"] == "NEW"
    assert item["allowedActions"] == ["triage"]

    item_id = item["id"]

    triaged = client.post(f"/api/items/{item_id}/triage").json()
    assert triaged["status"] == "DRAFTED"
    assert triaged["category"] == "URGENT"
    assert triaged["draft"]
    assert "decide" in triaged["allowedActions"]

    decided = client.post(
        f"/api/items/{item_id}/decide", json={"approve": True}
    ).json()
    assert decided["status"] == "APPROVED"
    assert decided["final_text"] == triaged["draft"]
    assert decided["allowedActions"] == []


def test_approving_with_an_edit_keeps_the_edit_and_the_original(client):
    """The reviewer's edit becomes what goes out; the model's draft stays on
    the record. Losing the original would make the pilot unauditable - you
    could never measure how often the model was right."""
    item_id = client.post("/api/items", json={"body": "Query."}).json()["id"]
    original = client.post(f"/api/items/{item_id}/triage").json()["draft"]

    decided = client.post(
        f"/api/items/{item_id}/decide",
        json={"approve": True, "final_text": "Rewritten by the team lead."},
    ).json()

    assert decided["final_text"] == "Rewritten by the team lead."
    assert decided["draft"] == original


def test_rejecting_leaves_no_outgoing_text(client):
    item_id = client.post("/api/items", json={"body": "Spam."}).json()["id"]
    client.post(f"/api/items/{item_id}/triage")

    decided = client.post(
        f"/api/items/{item_id}/decide", json={"approve": False}
    ).json()
    assert decided["status"] == "REJECTED"
    assert decided["final_text"] is None


def test_cannot_decide_an_untriaged_item(client):
    item_id = client.post("/api/items", json={"body": "x"}).json()["id"]
    res = client.post(f"/api/items/{item_id}/decide", json={"approve": True})
    assert res.status_code == 409
    # The refusal says what WOULD have been legal, so a client that raced can
    # recover without guessing.
    assert res.json()["detail"]["allowedActions"] == ["triage"]


def test_cannot_decide_twice(client):
    item_id = client.post("/api/items", json={"body": "x"}).json()["id"]
    client.post(f"/api/items/{item_id}/triage")
    client.post(f"/api/items/{item_id}/decide", json={"approve": True})

    res = client.post(f"/api/items/{item_id}/decide", json={"approve": True})
    assert res.status_code == 409


def test_cannot_retriage_a_closed_item(client):
    item_id = client.post("/api/items", json={"body": "x"}).json()["id"]
    client.post(f"/api/items/{item_id}/triage")
    client.post(f"/api/items/{item_id}/decide", json={"approve": False})

    assert client.post(f"/api/items/{item_id}/triage").status_code == 409


def test_a_bad_draft_can_be_retriaged_before_a_decision(client):
    item_id = client.post("/api/items", json={"body": "x"}).json()["id"]
    client.post(f"/api/items/{item_id}/triage")
    again = client.post(f"/api/items/{item_id}/triage")
    assert again.status_code == 200
    assert again.json()["status"] == "DRAFTED"


def test_missing_item_is_404(client):
    assert client.get("/api/items/9999").status_code == 404
    assert client.post("/api/items/9999/triage").status_code == 404


def test_empty_body_is_rejected(client):
    assert client.post("/api/items", json={"body": ""}).status_code == 422


def test_queue_counts_and_filter(client):
    for text in ["one", "two", "three"]:
        client.post("/api/items", json={"body": text})

    first = client.get("/api/items").json()["items"][-1]["id"]
    client.post(f"/api/items/{first}/triage")

    listing = client.get("/api/items").json()
    assert listing["counts"] == {"NEW": 2, "DRAFTED": 1}
    assert listing["asOf"]

    assert len(client.get("/api/items?status=NEW").json()["items"]) == 2
    assert len(client.get("/api/items?status=drafted").json()["items"]) == 1


def test_the_audit_trail_records_every_step(client):
    item_id = client.post("/api/items", json={"body": "x"}).json()["id"]
    client.post(f"/api/items/{item_id}/triage")
    client.post(f"/api/items/{item_id}/decide",
                json={"approve": True, "actor": "nora"})

    events = client.get(f"/api/items/{item_id}").json()["events"]
    assert [e["kind"] for e in events] == ["RECEIVED", "TRIAGED", "APPROVED"]
    assert events[-1]["actor"] == "nora"
    assert events[1]["actor"].startswith("model:")


def test_the_page_is_served(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "Triage pilot" in res.text
