import base64
from datetime import UTC, date, datetime
from io import BytesIO
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import pytest
from conftest import HEADERS
from cryptography.fernet import Fernet, InvalidToken
from PIL import Image

from folio import packages, render, sources
from folio.models import Layout, Problem
from folio.storage import Store


def post(client, path, data, code=200):
    response = client.post("/admin/" + path, headers=HEADERS, json=data)
    assert response.status_code == code, response.json
    return response.json


def install(client, kind="json"):
    manifest = packages.GALLERY[1].model_dump()
    ticket = post(client, "review", {"manifest": manifest})["ticket"]
    source = post(
        client, "sources/new", {"name": "Meter", "kind": kind, "data": '{"used":25,"limit":100}'}
    )
    key = source["id"]
    extension = post(client, "install", {"name": "Meter", "ticket": ticket, "source": key})["id"]
    if kind != "webhook":
        post(client, "refresh/" + key, {})
    return extension, source


def layout(ext):
    return {"name": "Day", "modules": [{"extension": ext, "x": 0, "y": 0, "w": 800, "h": 480}]}


def test_secrets(client, app, feed):
    key = post(
        client,
        "sources/new",
        {"name": "Calendar", "kind": "ics", "url": feed, "token": "bearer-value"},
    )["id"]
    post(client, "refresh/" + key, {})
    state = client.get("/admin/state", headers=HEADERS).data
    assert b"private-calendar" not in state and b"bearer-value" not in state
    store = app.extensions["store"]
    assert b"private-calendar" not in store.path.read_bytes()
    with pytest.raises(InvalidToken):
        Store(store.path, Fernet.generate_key())
    assert app.test_client().get("/admin/state", headers=HEADERS).status_code == 401
    assert client.get("/admin/state").status_code == 403


def test_review():
    for data in (b'{"requires":"plugin_merge"}', b'{"oauth":true}', b'{"renderer":"html"}'):
        with pytest.raises(Problem):
            packages.review(data)
    raw = BytesIO()
    with ZipFile(raw, "w") as package:
        package.writestr("../manifest.json", "{}")
    with pytest.raises(Problem):
        packages.review(raw.getvalue())
    with pytest.raises(Problem, match="Private"):
        packages.fetch("https://127.0.0.1/manifest.json")
    assert packages.repo_url("https://github.com/owner/repo.git").endswith(
        "/owner/repo/HEAD/manifest.json"
    )


def test_stale_preview(client):
    ext, source = install(client)
    design = layout(ext)
    preview = post(client, "preview", design)
    post(client, "refresh/" + source["id"], {})
    assert "changed" in post(client, "publish", {"ticket": preview["ticket"]}, 422)["error"]
    preview = post(client, "preview", design)
    result = post(client, "publish", {"ticket": preview["ticket"]})
    post(client, "publish", {"ticket": preview["ticket"]}, 422)
    preview = post(client, "preview", design)
    post(
        client,
        "publish",
        {"ticket": preview["ticket"], "screen": result["screen"], "base": "f" * 32},
        422,
    )
    post(
        client,
        "publish",
        {"ticket": preview["ticket"], "screen": result["screen"], "base": result["revision"]},
    )


def test_webhook(client):
    ext, source = install(client, "webhook")
    path = "/hook/" + source["id"]
    assert client.post(path, json={}).status_code == 401
    headers = {"Authorization": "Bearer " + source["hook"]}
    assert client.post(path, headers=headers, json={"used": 3}).status_code == 422
    assert client.post(path, headers=headers, json={"used": 3, "limit": 20}).status_code == 204
    assert not post(client, "preview", layout(ext))["invalid"]


def test_refresh_prepares_current_screen_before_device_wakes(client):
    key, source = install(client)
    device = post(client, "device", {"name": "Desk", "mac": "00:11:22:33:44:55"})["id"]
    token = client.get("/api/setup", headers={"ID": "00:11:22:33:44:55"}).json["api_key"]
    access = {"Access-Token": token}

    def publish(name):
        ticket = post(client, "preview", {**layout(key), "name": name})["ticket"]
        return post(
            client, "publish", {"ticket": ticket, "playlist": "Morning", "devices": [device]}
        )["revision"]

    first = publish("A")
    second = publish("B")

    def fetch():
        frame = client.get("/api/display", headers=access).json
        return client.get(frame["image_url"]).data

    def state():
        return client.get("/admin/state", headers=HEADERS).json["devices"][0]

    original = fetch()
    assert state()["next_revision"] == first
    post(
        client,
        "sources/" + source["id"],
        {"name": "Meter", "kind": "json", "data": '{"used":75,"limit":100}'},
    )
    post(client, "refresh/" + source["id"], {})
    queued = post(client, "device/" + device, {"action": "refresh"})["frame"]
    current = state()
    assert current["queued_frame"] == queued and current["next_revision"] == second
    assert current["last_frame"] != queued and current["history"][0]["fetched"] is None
    image = client.get("/admin/image/" + queued).data
    assert image != original
    assert fetch() == image
    assert state()["next_revision"] == first
    fetch()
    assert state()["history"][0]["revision"] == first


def test_new_native_modules(client, monkeypatch):
    def fetch(url, *args, **kwargs):
        if "bank-holidays" in url:
            return b'{"scotland":{"events":[{"date":"2099-01-01","title":"New Year"}]}}'
        return b'{"data":[{"intensity":{"actual":null,"forecast":85,"index":"low"}}]}'

    monkeypatch.setattr(packages, "fetch", fetch)
    for key, body in [
        ("clock", {"timezone": "Europe/London", "format": "12"}),
        ("countdown", {"target": "2030-01-01"}),
        ("holidays", {"region": "scotland"}),
        ("carbon", {}),
    ]:
        module = post(client, "native/" + key, body)["id"]
        assert not post(client, "preview", layout(module))["invalid"]
    post(client, "native/countdown", {"target": "bad"}, 422)


def test_pairing_and_rollback(client):
    ext, _ = install(client)
    device = post(client, "device", {"name": "Desk", "mac": "00:11:22:33:44:55"})["id"]
    headers = {"ID": "00:11:22:33:44:55"}
    setup = client.get("/api/setup", headers=headers).json
    assert client.get("/api/setup", headers=headers).json["status"] == 404
    token = {"Access-Token": setup["api_key"]}
    assert client.get("/api/display").status_code == 401
    assert client.get("/api/display", headers={**token, "FW-Version": "1.8.22"}).json["status"] == 0
    first = post(client, "preview", layout(ext))
    post(client, "publish", {"ticket": first["ticket"], "devices": [device]})

    def read():
        result = client.get("/api/display", headers=token).json
        return client.get(result["image_url"]).data

    assert read() == base64.b64decode(first["image"])
    frame = client.get("/admin/state", headers=HEADERS).json["devices"][0]["last_frame"]
    post(client, "device/" + device, {"action": "test"})
    assert read() != base64.b64decode(first["image"])
    post(client, "device/" + device, {"action": "rollback", "frame": frame})
    assert read() == base64.b64decode(first["image"])
    assert (
        client.post(
            "/api/log", headers=token, json=[{"level": "error", "message": "private-token"}]
        ).status_code
        == 204
    )
    assert b"private-token" not in client.get("/admin/state", headers=HEADERS).data
    post(client, "device/" + device, {"action": "pair"})
    client.get("/api/setup", headers=headers)
    assert client.get("/api/display", headers=token).status_code == 401


def test_calendar():
    zone = ZoneInfo("Europe/London")
    day = date(2026, 7, 20)
    payload = {
        "events": [
            {"title": "Trip", "start": "2026-07-19", "end": "2026-07-21"},
            {"title": "Dinner", "start": "2026-07-20T18:00:00Z", "end": "2026-07-20T20:00:00Z"},
        ]
    }
    assert render.events(payload, zone, day) == (["Trip"], [(1140, 1260, "Dinner")])
    assert render.events(payload, zone, date(2026, 7, 21)) == ([], [])
    key = "a" * 32
    data = {
        key: {
            "manifest": packages.GALLERY[0].model_dump(),
            "name": "Calendar",
            "settings": {},
            "timezone": "Europe/London",
            "width": 800,
            "height": 480,
            "data": payload,
        }
    }
    stamp = datetime(2026, 7, 20, tzinfo=UTC).timestamp()
    for view in ("day", "week", "agenda"):
        screen = layout(key)
        screen["modules"][0]["view"] = view
        model = Layout.model_validate(screen)
        result, warnings = render.render(model, data, stamp)
        assert result == render.render(model, data, stamp)[0]
        assert not warnings
        image = Image.open(BytesIO(result))
        assert image.size == (800, 480) and image.mode == "1"
        if view == "day":
            assert image.getpixel((84, 385)) == 0


def test_warnings(client):
    ext, _ = install(client)
    screen = layout(ext)
    screen["modules"].append(
        {"extension": ext, "x": 700, "y": 0, "w": 180, "h": 120, "foreground": 200}
    )
    result = post(client, "preview", screen)
    warnings = str(result["warnings"])
    assert "overlap" in warnings and "outside" in warnings and "contrast" in warnings
    post(client, "publish", {"ticket": result["ticket"]}, 422)
    post(client, "publish", {"ticket": result["ticket"], "acknowledge": True})
    for mode in ("gray", "dither"):
        screen["modules"][0]["mode"] = mode
        result = post(client, "preview", screen)
        img = Image.open(BytesIO(base64.b64decode(result["image"])))
        assert img.mode == ("L" if mode == "gray" else "1")


def test_feed(monkeypatch):
    from folio.models import Source

    monkeypatch.setattr(
        sources,
        "fetch",
        lambda *args: b"<rss><channel><item><title>Update</title></item></channel></rss>",
    )
    assert sources.read(Source(name="Feed", kind="feed")) == {"items": [{"title": "Update"}]}


def test_display_scope_and_playlist_updates(client, app):
    desk = post(client, "device", {"name": "Desk", "mac": "00:11:22:33:44:55"})["id"]
    other = post(client, "device", {"name": "Other", "mac": "00:11:22:33:44:56"})["id"]
    ext, _ = install(client)

    def publish(user, **fields):
        ticket = post(user, "preview", layout(ext))["ticket"]
        return post(user, "publish", {"ticket": ticket, **fields})

    hidden = publish(client, devices=[other], playlist="Private")
    first = publish(client, devices=[desk], playlist="Daily")
    post(client, "users", {"username": "Dad", "password": "editor-password-123", "devices": [desk]})
    editor = app.test_client()
    post(editor, "login", {"username": "Dad", "password": "editor-password-123"})

    def state():
        return editor.get("/admin/state", headers=HEADERS).json

    visible = state()
    assert {d["id"] for d in visible["devices"]} == {desk, other}
    assert {p["name"] for p in visible["playlists"]} == {"Daily", "Private"}
    assert {s["id"] for s in visible["screens"]} == {first["screen"], hidden["screen"]}
    assert editor.get("/admin/image/" + hidden["revision"]).status_code == 200
    ticket = post(editor, "preview", layout(ext))["ticket"]
    target = {
        "device": desk,
        "revision": None,
        "playlist": next(p["id"] for p in visible["playlists"] if p["name"] == "Daily"),
        "entries": [first["revision"]],
        "displays": [desk],
    }
    second = post(
        editor,
        "publish",
        {"ticket": ticket, "devices": [desk], "playlist": "Daily", "target": target},
    )
    assert state()["devices"][0]["next_revision"] == second["revision"]
    ticket = post(editor, "preview", layout(ext))["ticket"]
    post(
        editor,
        "publish",
        {"ticket": ticket, "devices": [desk], "playlist": "Daily", "target": target},
        422,
    )
    target["entries"].append(second["revision"])
    replacement = post(
        editor,
        "publish",
        {
            "ticket": ticket,
            "devices": [desk],
            "playlist": "Daily",
            "target": target,
            "replace": first["revision"],
        },
    )
    assert next(p for p in state()["playlists"] if p["name"] == "Daily")["revisions"] == [replacement["revision"], second["revision"]]
    post(client, "users/" + visible["user"], {"devices": []})
    assert {d["id"] for d in state()["devices"]} == {desk, other}


def test_editor_accounts(client, app):
    post(client, "users", {"username": "Dad", "password": "editor-password-123"})
    editor = app.test_client()
    post(editor, "login", {"username": "dad", "password": "editor-password-123"})
    state = editor.get("/admin/state", headers=HEADERS).json
    assert state["admin"] and "users" in state and "update" in state
    ext, _ = install(client)
    preview = post(editor, "preview", layout(ext))
    post(editor, "publish", {"ticket": preview["ticket"], "playlist": "Morning"})
    post(client, "users/" + state["user"], {"password": "changed-password-123"})
    assert editor.get("/admin/state", headers=HEADERS).status_code == 401
    post(editor, "login", {"username": "Dad", "password": "changed-password-123"})
    post(client, "users/" + state["user"], {"remove": True})
    assert editor.get("/admin/state", headers=HEADERS).status_code == 401


def test_updates(client, monkeypatch, tmp_path):
    monkeypatch.setenv("FOLIO_UPDATE_DIR", str(tmp_path))
    post(client, "update", {}, 422)
    post(client, "update/config", {"repo": "https://evil.example/repo", "branch": "main"}, 422)
    repo = "https://github.com/owner/folio"
    post(client, "update/config", {"repo": repo, "branch": "--help"}, 422)
    post(client, "update/config", {"repo": repo, "branch": "main"})
    post(client, "update", {})
    assert (tmp_path / "request.json").is_file()
    post(client, "update", {}, 422)


def test_repository_without_license(client, monkeypatch):
    manifest = packages.GALLERY[0].model_dump(exclude={"license"})

    def fetch(url):
        assert (
            url
            == "https://raw.githubusercontent.com/test/folio/main/modules/calendar/manifest.json"
        )
        return __import__("json").dumps(manifest).encode()

    monkeypatch.setattr(packages, "fetch", fetch)
    result = post(
        client,
        "review",
        {"repo": True, "url": "https://github.com/test/folio/tree/main/modules/calendar"},
    )
    assert result["manifest"]["renderer"] == "calendar"
    post(client, "install", {"ticket": result["ticket"], "name": "Calendar"})


def test_agent_drafts_and_revocation(client):
    ext, _ = install(client)
    token = post(client, "agents", {"name": "Local agent"})["token"]

    def mcp(name, params=None):
        request = {"jsonrpc": "2.0", "method": name, "id": 1, "params": params or {}}
        return client.post("/mcp", headers={"Authorization": "Bearer " + token}, json=request)

    assert mcp("initialize").json["result"]["serverInfo"]["name"] == "Folio"
    assert len(mcp("tools/list").json["result"]["tools"]) == 3
    assert "save_module" in post(client, "agents/check", {"token": token})["tools"]
    spec = {"name": "Status", "renderer": "text", "message": "All systems running"}
    assert "draft" in str(mcp("tools/call", {"name": "save_module", "arguments": spec}).json)
    assert (
        "error"
        in mcp(
            "tools/call", {"name": "save_module", "arguments": {**spec, "code": "untrusted"}}
        ).json
    )
    before = client.get("/admin/state", headers=HEADERS).json
    assert len(before["extensions"]) == 1
    draft = before["module_drafts"][0]["id"]
    assert client.get("/admin/agents/modules/" + draft, headers=HEADERS).json == spec
    preview = post(client, "agents/modules/preview", {"draft": draft, "spec": spec})
    assert preview["image"]
    result = post(client, "agents/modules/install", {"ticket": preview["ticket"]})
    assert not post(client, "preview", layout(result["id"]))["invalid"]
    post(client, "agents/modules/install", {"ticket": preview["ticket"]}, 422)
    assert not client.get("/admin/state", headers=HEADERS).json["module_drafts"]
    info = mcp("tools/call", {"name": "list_modules"}).json
    assert ext in str(info) and "used" not in str(info)
    result = mcp("tools/call", {"name": "save_design", "arguments": layout(ext)})
    assert "draft" in str(result.json)
    assert "error" in mcp("tools/call", {"name": "publish", "arguments": {}}).json
    state = client.get("/admin/state", headers=HEADERS).json
    assert len(state["designs"]) == 1 and not state["screens"]
    post(client, "agents/" + state["agents"][0]["id"] + "/revoke", {})
    assert mcp("tools/list").status_code == 401


def test_photo_rotation(client):
    import json

    def picture(color):
        out = BytesIO()
        Image.new("L", (100, 100), color).save(out, "PNG")
        return base64.b64encode(out.getvalue()).decode()

    key = post(client, "module", {"renderer": "photos"})["id"]
    post(client, "module/" + key, {"photos": [picture(0), picture(255)]})
    device = post(
        client, "device", {"name": "Frame", "mac": "AB:CD:EF:00:11:22", "automatic": True}
    )["id"]
    token = client.get("/api/setup", headers={"ID": "AB:CD:EF:00:11:22"}).json["api_key"]
    ticket = post(client, "preview", layout(key))["ticket"]
    post(client, "publish", {"ticket": ticket, "devices": [device]})

    def next_image():
        result = client.get("/api/display", headers={"Access-Token": token}).json
        assert result["refresh_rate"] == 300
        return client.get(result["image_url"]).data

    assert next_image() != next_image()
    assert "photos" in json.dumps(client.get("/admin/state", headers=HEADERS).json)


def test_auto_interval(client):
    ext, _ = install(client)
    device = post(
        client, "device", {"name": "Desk", "mac": "AB:CD:EF:00:11:22", "automatic": True}
    )["id"]
    token = client.get("/api/setup", headers={"ID": "AB:CD:EF:00:11:22"}).json["api_key"]
    ticket = post(client, "preview", layout(ext))["ticket"]
    post(client, "publish", {"ticket": ticket, "devices": [device]})

    def interval():
        return client.get("/api/display", headers={"Access-Token": token}).json["refresh_rate"]

    assert interval() == 60
    post(
        client,
        "device/" + device + "/settings",
        {"name": "Study", "interval": 600, "automatic": False},
    )
    assert interval() == 600


def test_recipe_translation(client, monkeypatch):
    import json

    def fetch(url, *args):
        if url.endswith("settings.yml"):
            return b"name: Recent headlines\nstrategy: polling\npolling_url: https://example.org/items.json"
        if url.endswith("full.liquid"):
            return b"{% for article in records %}<div>{{ article.date }} {{ article.summary | escape }}</div>{% endfor %}"
        if url.endswith("items.json"):
            return json.dumps({"records": [{"date": "Monday", "summary": "New releases"}]}).encode()
        raise Problem("Endpoint returned HTTP 404")

    monkeypatch.setattr(packages, "fetch", fetch)
    result = post(client, "translate", {"url": "https://github.com/example/recipes/tree/main/news"})
    assert result["manifest"]["recipe"]["columns"] == ["date", "summary"]
    key = post(client, "install", {"name": "Headlines", "ticket": result["ticket"]})["id"]
    assert not post(client, "preview", layout(key))["invalid"]
    assert not post(client, "preview", layout(key))["invalid"]
    monkeypatch.setattr(packages, "fetch", lambda url: b"<script>alert(1)</script>")
    post(client, "translate", {"url": "https://github.com/example/recipes"}, 422)


def test_usage_api(client, monkeypatch):
    import json

    def fetch(url, token):
        assert url.startswith("https://api.openai.com/v1/organization/usage/completions?")
        assert token == "private-admin-credential"
        assert "proj_sample" in url
        return json.dumps(
            {
                "data": [
                    {
                        "results": [
                            {"input_tokens": 120, "output_tokens": 80, "num_model_requests": 2}
                        ]
                    }
                ]
            }
        ).encode()

    monkeypatch.setattr(sources, "fetch", fetch)
    key = post(client, "module", {"renderer": "usage"})["id"]
    post(
        client,
        "module/" + key,
        {"api_key": "private-admin-credential", "project": "proj_sample", "use_api": True},
    )
    assert b"private-admin-credential" not in client.get("/admin/state", headers=HEADERS).data
    preview = post(client, "preview", layout(key))
    assert not preview["invalid"] and not preview["warnings"]


def test_calendar_presets(client, feed):
    key = post(client, "module", {"renderer": "calendar"})["id"]
    post(client, "module/" + key, {"url": feed + "&json=1"})
    result = client.get("/admin/presets/" + key, headers=HEADERS).json["presets"]
    assert [x["layout"]["name"] for x in result[:2]] == ["Upcoming week", "Original Terminus"]
    for preset in result:
        preview = post(client, "preview", preset["layout"])
        assert preset["image"] == preview["image"]
        assert not preview["invalid"]
    assert result[1]["image"] != result[0]["image"]
    assert not client.get("/admin/state", headers=HEADERS).json["screens"]
