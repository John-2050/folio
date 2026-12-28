from conftest import HEADERS


def test_feedback_private_to_owner_and_full_account_access(client, app):
    assert (
        client.post(
            "/admin/users",
            headers=HEADERS,
            json={"username": "editor", "password": "editor-password-123"},
        ).status_code
        == 200
    )
    editor = app.test_client()
    assert (
        editor.post(
            "/admin/login",
            headers=HEADERS,
            json={"username": "editor", "password": "editor-password-123"},
        ).status_code
        == 200
    )
    assert editor.get("/admin/state", headers=HEADERS).json["admin"] is True
    assert (
        editor.post(
            "/admin/feedback", headers=HEADERS, json={"message": "Please add a clock"}
        ).status_code
        == 200
    )
    assert editor.get("/admin/feedback", headers=HEADERS).status_code == 403
    assert (
        client.get("/admin/feedback", headers=HEADERS).json["items"][0]["message"]
        == "Please add a clock"
    )


def test_home_assistant_api_requires_key(client):
    assert client.get("/api/home-assistant/displays").status_code == 401
    key = client.post("/admin/agents", headers=HEADERS, json={"name": "Home Assistant"}).json[
        "token"
    ]
    assert client.get(
        "/api/home-assistant/displays", headers={"Authorization": "Bearer " + key}
    ).json == {"displays": []}
