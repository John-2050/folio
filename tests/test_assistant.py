import json
from datetime import UTC, datetime
from io import BytesIO
from urllib.parse import urlsplit

from conftest import HEADERS
from PIL import Image

from folio import home, packages
from folio.models import Source


def test_prompt_flow(client):
    def post(path, body):
        response = client.post("/admin/prompts" + path, headers=HEADERS, json=body)
        assert response.status_code == 200
        return response.json

    auth = {"Authorization": "Bearer " + post("/connect", {})["token"]}

    def worker(body):
        return client.post("/assistant", headers=auth, json=body)

    assert worker({}).json["job"] is None
    sent = post("", {"kind": "module", "prompt": "Show Home Assistant doorbell events"})
    job = worker({}).json["job"]
    assert job["id"] == sent["id"]
    assert (
        worker(
            {"id": job["id"], "result": {"name": "Home Assistant", "renderer": "home"}}
        ).status_code
        == 200
    )
    result = client.get("/admin/state", headers=HEADERS).json
    assert result["assistant"]["job"]["status"] == "ready"
    assert not result["extensions"]
    spec = client.get(
        "/admin/agents/modules/" + result["module_drafts"][0]["id"], headers=HEADERS
    ).json
    assert spec["renderer"] == "home"
    post("/disconnect", {})
    assert worker({}).status_code == 401


def test_doorbell(client, app, monkeypatch):
    monkeypatch.setenv("FOLIO_ALLOW_HOSTS", "192.0.2.10")
    stamp = datetime.now(UTC).isoformat()
    ready = False

    def fetch(url, token, source=False):
        assert token == "test-only"
        if url.endswith("/states"):
            return json.dumps(
                [
                    {
                        "entity_id": "sensor.front_door_battery",
                        "state": "38",
                        "attributes": {"unit_of_measurement": "%"},
                    }
                ]
            ).encode()
        if url.endswith(home.RING):
            return json.dumps({"state": stamp}).encode()
        if url.endswith("/states/" + home.SNAPSHOT):
            return json.dumps(
                {"state": "ready" if ready else "unavailable", "last_updated": stamp}
            ).encode()
        out = BytesIO()
        Image.new("L", (100, 100), 0).save(out, "PNG")
        return out.getvalue()

    monkeypatch.setattr(packages, "fetch", fetch)
    device = client.post(
        "/admin/device", headers=HEADERS, json={"name": "Desk", "mac": "00:11:22:33:44:55"}
    ).json["id"]
    token = client.get("/api/setup", headers={"ID": "00:11:22:33:44:55"}).json["api_key"]
    result = client.post(
        "/admin/home",
        headers=HEADERS,
        json={
            "url": "http://192.0.2.10:8123",
            "token": "test-only",
            "entities": ["sensor.front_door_battery"],
            "ring": home.RING,
            "snapshot": home.SNAPSHOT,
            "device": device,
        },
    )
    assert result.status_code == 200
    state = client.get("/admin/state", headers=HEADERS)
    assert b"test-only" not in state.data
    sid = state.json["extensions"][0]["source"]
    store = app.extensions["store"]
    with store.db() as db:
        src = Source.model_validate(
            store.open(db.execute("SELECT secret FROM sources WHERE id=?", (sid,)).fetchone()[0])
        )
    home.poll_ring(store, sid, src)
    frame = client.get("/admin/state", headers=HEADERS).json["devices"][0]["queued_frame"]
    first = client.get("/admin/image/" + frame).data
    url = client.get("/api/display", headers={"Access-Token": token}).json["image_url"]
    assert client.get(urlsplit(url).path).data == first
    ready = True
    url = client.get("/api/display", headers={"Access-Token": token}).json["image_url"]
    assert client.get(urlsplit(url).path).data != first
    home.poll_ring(store, sid, src)
    assert not client.get("/admin/state", headers=HEADERS).json["devices"][0]["pending"]
