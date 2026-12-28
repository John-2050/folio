from urllib.parse import parse_qs, urlsplit

from conftest import HEADERS, PASSWORD
from joserfc import jwt
from joserfc.jwk import RSAKey

from folio import identity, recovery
from folio.storage import now


def test_upgrade_existing_library(tmp_path):
    import sqlite3

    from cryptography.fernet import Fernet

    from folio.storage import MIGRATIONS, Store

    path = tmp_path / "previous.db"
    with sqlite3.connect(path) as db:
        db.executescript("".join(MIGRATIONS[:5]))
        db.execute("PRAGMA user_version=5")
        db.execute("INSERT INTO favorites VALUES('admin','favorite')")
        db.execute("INSERT INTO users VALUES('user','test','hash',0)")
    store = Store(path, Fernet.generate_key())
    with store.db() as db:
        assert db.execute("SELECT preset FROM favorites").fetchone()[0] == "favorite"
        assert db.execute("SELECT restricted FROM users").fetchone()[0] == 0
        assert db.execute("SELECT * FROM auth_settings").fetchone() is None


def test_recovery(app, client):
    store = app.extensions["store"]
    code = recovery.issue(store, "admin")
    visitor = app.test_client()
    body = {"code": code, "password": "new-local-credentials"}
    assert visitor.post("/admin/recover", headers=HEADERS, json=body).status_code == 200
    assert visitor.post("/admin/recover", headers=HEADERS, json=body).status_code == 422
    assert client.get("/admin/state", headers=HEADERS).status_code == 401
    assert (
        visitor.post("/admin/login", headers=HEADERS, json={"password": PASSWORD}).status_code
        == 401
    )
    assert visitor.post("/admin/login", headers=HEADERS, json=body).status_code == 200


def test_oidc(app, monkeypatch):
    site = "https://folio.example.org"
    issuer = "https://auth.example.org/application/o/folio/"
    secret = "private-local-test-secret"
    key = RSAKey.generate_key(auto_kid=True)

    def fetch(url):
        if url.endswith("jwks/"):
            return {"keys": [key.as_dict()]}
        return {
            "issuer": issuer,
            "authorization_endpoint": "https://auth.example.org/authorize/",
            "token_endpoint": "https://auth.example.org/token/",
            "jwks_uri": issuer + "jwks/",
        }

    monkeypatch.setattr(identity, "fetch", fetch)
    claims = {
        "iss": issuer,
        "aud": "folio",
        "sub": "test-identity",
        "exp": now() + 300,
        "iat": now(),
    }

    def exchange(self, url, **params):
        assert params["code_verifier"]
        return {"id_token": jwt.encode({"alg": "RS256", "kid": key.kid}, claims, key)}

    monkeypatch.setattr(identity.OAuth2Session, "fetch_token", exchange)
    client = app.test_client()

    def post(path, body):
        return client.post(
            "/admin/" + path, headers={**HEADERS, "Origin": site}, base_url=site, json=body
        )

    def state():
        return client.get("/admin/state", headers=HEADERS, base_url=site)

    def authorize(link=False, wrong_nonce=False):
        result = post("oidc/start", {"link": link})
        assert result.status_code == 200
        assert "Secure" in result.headers["Set-Cookie"]
        query = parse_qs(urlsplit(result.json["url"]).query)
        assert query["code_challenge_method"] == ["S256"]
        claims["nonce"] = "invalid" if wrong_nonce else query["nonce"][0]
        return client.get("/auth/callback?code=demo&state=" + query["state"][0], base_url=site)

    assert post("login", {"password": PASSWORD}).status_code == 200
    assert (
        post(
            "oidc", {"site": site, "issuer": issuer, "client_id": "folio", "secret": secret}
        ).status_code
        == 200
    )
    assert secret.encode() not in state().data
    assert authorize(True).location == "/?auth=linked#Home"
    assert state().json["oidc"]["linked"]
    post("logout", {})
    assert authorize(wrong_nonce=True).location == "/?auth=failed"
    assert state().status_code == 401
    claims["aud"] = "different-app"
    assert authorize().location == "/?auth=failed"
    claims["aud"] = "folio"
    claims["sub"] = "unknown"
    assert authorize().location == "/?auth=unlinked"
    claims["sub"] = "test-identity"
    result = authorize()
    assert result.location == "/"
    assert state().json["admin"]
    assert client.get(result.request.url).location == "/?auth=failed"
