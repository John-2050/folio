"""OIDC authorization code flow for pre-linked Folio accounts."""

import hashlib
import hmac
import secrets
from urllib.parse import urlsplit

import requests
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.requests_client import OAuth2Session
from flask import abort, redirect, request, session
from flask.sessions import SecureCookieSessionInterface
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from werkzeug.security import check_password_hash

from .models import Problem
from .recovery import redeem
from .storage import now

CALLBACK = "/auth/callback"


def settings(store):
    with store.db() as db:
        row = db.execute("SELECT value FROM auth_settings WHERE key='oidc'").fetchone()
        return store.open(row[0]) if row else None


def password_for(store, password, account):
    with store.db() as db:
        if account == "admin":
            row = db.execute("SELECT value FROM auth_settings WHERE key='admin'").fetchone()
            return store.open(row[0]) if row else password
        row = db.execute("SELECT password FROM users WHERE id=?", (account,)).fetchone()
        return row[0] if row else None


def stamp(value):
    return hashlib.sha256(value.encode()).hexdigest()


def sign_in(account, value):
    session.clear()
    if account == "admin":
        session["admin"] = True
    else:
        session["user"] = account
    session["stamp"] = stamp(value)


def valid(store, password):
    account = "admin" if session.get("admin") else session.get("user")
    if not account:
        return False
    value = password_for(store, password, account)
    return bool(value and session.get("stamp") == stamp(value))


def origin(url):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.query
        or parts.fragment
        or any(c.isspace() or c in "\\#?" for c in url)
    ):
        raise Problem("Use an HTTPS address without credentials, query or fragment.")
    return "https://" + parts.netloc


def fetch(url):
    response = requests.get(url, timeout=6, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError("Unexpected response")
    return response.json()


def discover(issuer):
    metadata = fetch(issuer + ".well-known/openid-configuration")
    if metadata["issuer"] != issuer:
        raise Problem("The issuer must match the provider’s discovery document.")
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if origin(metadata[key]) != origin(issuer):
            raise Problem("Use a provider with endpoints on the issuer’s HTTPS host.")
    return metadata


def oauth(config, state):
    return OAuth2Session(
        config["client_id"],
        config["secret"],
        scope="openid",
        redirect_uri=config["site"] + CALLBACK,
        state=state,
        code_challenge_method="S256",
        token_endpoint_auth_method="client_secret_basic",
        timeout=8,
    )


def subject(config, flow, code):
    meta = config["metadata"]
    with oauth(config, flow["state"]) as client:
        token = client.fetch_token(
            meta["token_endpoint"], code=code, code_verifier=flow["verifier"], allow_redirects=False
        )
    keys = KeySet.import_key_set(fetch(meta["jwks_uri"]))
    claims = jwt.decode(token["id_token"], keys, algorithms=["RS256"]).claims
    client_id = config["client_id"]
    jwt.JWTClaimsRegistry(
        leeway=30,
        iss={"essential": True, "value": config["issuer"]},
        sub={"essential": True},
        aud={"essential": True, "value": client_id},
        exp={"essential": True},
        iat={"essential": True},
        nonce={"essential": True, "value": flow["nonce"]},
    ).validate(claims)
    aud = claims["aud"]
    if (isinstance(aud, list) and len(aud) > 1 and not claims.get("azp")) or claims.get(
        "azp", client_id
    ) != client_id:
        raise ValueError("Wrong client")
    if not isinstance(claims["sub"], str) or not claims["sub"]:
        raise ValueError("Invalid subject")
    return claims["sub"]


class LoginCookies(SecureCookieSessionInterface):
    def get_cookie_secure(self, app):
        if super().get_cookie_secure(app):
            return True
        config = settings(app.extensions["store"])
        return bool(config and config["site"] == "https://" + request.host)


def register(app, store, password):
    app.session_interface = LoginCookies()

    @app.get("/admin/signin")
    def signin():
        config = settings(store)
        return {"site": config["site"] if config else None}

    @app.post("/admin/login")
    def login():
        username = str(request.json.get("username", "admin")).strip()
        secret = str(request.json.get("password", ""))
        session.clear()
        account = "admin"
        if username.lower() != "admin":
            with store.db() as db:
                row = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
            if not row:
                abort(401)
            account = row[0]
        value = password_for(store, password, account)
        if not value or not (
            hmac.compare_digest(secret.encode(), value.encode())
            if account == "admin" and value == password
            else check_password_hash(value, secret)
        ):
            abort(401)
        sign_in(account, value)
        return {"ok": True}

    @app.post("/admin/recover")
    def recover():
        redeem(store, request.json.get("code", ""), request.json.get("password"))
        session.clear()
        return {"ok": True}

    @app.post("/admin/oidc")
    def configure_oidc():
        body = request.json
        site = body["site"].strip().rstrip("/")
        issuer = body["issuer"].strip().rstrip("/") + "/"
        if origin(site) != site:
            raise Problem("Enter the Folio HTTPS address without a path.")
        origin(issuer)
        config = {
            "site": site,
            "issuer": issuer,
            "client_id": body["client_id"].strip(),
            "secret": body["secret"],
        }
        if not config["client_id"] or not config["secret"]:
            raise Problem("Enter the client ID and secret.")
        try:
            config["metadata"] = discover(issuer)
        except Problem:
            raise
        except (
            requests.RequestException,
            AuthlibBaseError,
            JoseError,
            ValueError,
            TypeError,
            KeyError,
        ):
            raise Problem(
                "Could not read OpenID discovery. Check the issuer and TLS certificate."
            ) from None
        with store.db(True) as db:
            db.execute("DELETE FROM login_flows")
            db.execute(
                "INSERT OR REPLACE INTO auth_settings VALUES('oidc',?)", (store.seal(config),)
            )
        return {"ok": True}

    @app.post("/admin/oidc/start")
    def start_oidc():
        config = settings(store)
        if (
            not config
            or config["site"] != request.headers.get("Origin")
            or config["site"] != "https://" + request.host
        ):
            raise Problem("Open Folio at its configured HTTPS address to use Authentik.")
        flow = {
            "state": secrets.token_urlsafe(32),
            "nonce": secrets.token_urlsafe(32),
            "verifier": secrets.token_urlsafe(48),
        }
        if request.json.get("link"):
            if not valid(store, password):
                abort(401)
            flow.update(account=session.get("user", "admin"), stamp=session["stamp"])
        with oauth(config, flow["state"]) as client:
            url, state = client.create_authorization_url(
                config["metadata"]["authorization_endpoint"],
                nonce=flow["nonce"],
                code_verifier=flow["verifier"],
            )
        with store.db(True) as db:
            db.execute("DELETE FROM login_flows WHERE expires<=?", (now(),))
            db.execute(
                "INSERT INTO login_flows VALUES(?,?,?)", (state, store.seal(flow), now() + 300)
            )
        session["oidc"] = state
        return {"url": url}

    @app.get(CALLBACK)
    def callback():
        config = settings(store)
        state = session.pop("oidc", None)
        failed = "/?auth=failed"
        if (
            not config
            or config["site"] != "https://" + request.host
            or not state
            or request.args.get("state") != state
        ):
            return redirect(failed)
        with store.db(True) as db:
            row = db.execute(
                "DELETE FROM login_flows WHERE state=? AND expires>? RETURNING info", (state, now())
            ).fetchone()
        if not row or not request.args.get("code"):
            return redirect(failed)
        flow = store.open(row[0])
        try:
            sub = subject(config, flow, request.args["code"])
        except (
            requests.RequestException,
            AuthlibBaseError,
            JoseError,
            ValueError,
            TypeError,
            KeyError,
        ):
            return redirect(failed)
        issuer = config["issuer"]
        with store.db(True) as db:
            link = db.execute(
                "SELECT account FROM identities WHERE issuer=? AND subject=?", (issuer, sub)
            ).fetchone()
            if "account" in flow:
                if (
                    not valid(store, password)
                    or session.get("stamp") != flow["stamp"]
                    or session.get("user", "admin") != flow["account"]
                ):
                    return redirect(failed)
                if link and link[0] != flow["account"]:
                    return redirect("/?auth=linked-elsewhere")
                db.execute("DELETE FROM identities WHERE account=?", (flow["account"],))
                db.execute("INSERT INTO identities VALUES(?,?,?)", (flow["account"], issuer, sub))
                return redirect("/?auth=linked#Home")
            if not link:
                return redirect("/?auth=unlinked")
            account = link[0]
        value = password_for(store, password, account)
        if not value:
            return redirect(failed)
        sign_in(account, value)
        return redirect("/")

    @app.post("/admin/oidc/unlink")
    def unlink_oidc():
        with store.db(True) as db:
            db.execute("DELETE FROM identities WHERE account=?", (session.get("user", "admin"),))
        return {"ok": True}
