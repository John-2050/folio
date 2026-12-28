import base64
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import threading
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, Response, abort, request, session
from pydantic import ValidationError
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from . import (
    access,
    agents,
    devices,
    home,
    identity,
    integrations,
    library,
    native,
    packages,
    presets,
    prompts,
    recipes,
    sources,
    updates,
)
from .models import (
    Account,
    Device,
    DisplaySettings,
    Installation,
    Layout,
    Playlist,
    Problem,
    Publish,
    Source,
)
from .storage import Store, now, uid


def create_app(path, key, password, base):
    if len(password) < 16:
        raise RuntimeError("Set a unique administrator password of at least 16 characters.")
    parsed = urlsplit(base)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.username
    ):
        raise RuntimeError("Use a public base URL without a path or credentials.")
    app = Flask(__name__, static_folder="static")
    app.config.update(
        SECRET_KEY=hashlib.sha256(key.encode() + password.encode()).digest(),
        MAX_CONTENT_LENGTH=1100000,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=parsed.scheme == "https",
    )
    store = Store(path, key)
    app.extensions["store"] = store
    app.register_blueprint(devices.routes(store, base))
    app.register_blueprint(agents.routes(store))
    identity.register(app, store, password)
    prompts.register(app, store)
    home.register(app, store, base)

    def ha_auth():
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer ") or request.headers.get("Origin"):
            abort(401)
        with store.db() as db:
            if not db.execute(
                "SELECT 1 FROM agents WHERE token_hash=?", (sources.digest(auth[7:]),)
            ).fetchone():
                abort(401)

    @app.get("/api/home-assistant/displays")
    def ha_displays():
        ha_auth()
        state = library.state(store)
        return {
            "displays": [
                {
                    k: d.get(k)
                    for k in (
                        "id",
                        "name",
                        "online",
                        "battery",
                        "estimated_battery",
                        "seen",
                        "interval",
                        "automatic",
                    )
                }
                for d in state["devices"]
            ]
        }

    @app.post("/api/home-assistant/displays/<key>/refresh")
    def ha_refresh(key):
        ha_auth()
        devices.queue(store, key, "refresh", None)
        return {"ok": True}

    @app.post("/api/home-assistant/displays/<key>/settings")
    def ha_settings(key):
        ha_auth()
        payload = request.get_json(silent=True) or {}
        with store.db(True) as db:
            row = db.execute("SELECT config FROM devices WHERE id=?", (key,)).fetchone()
            if not row:
                abort(404)
            config = json.loads(row[0])
            form = DisplaySettings.model_validate(
                {
                    "name": config["name"],
                    "interval": payload.get("interval", config["interval"]),
                    "automatic": payload.get("automatic", config.get("automatic", False)),
                }
            )
            db.execute(
                "UPDATE devices SET config=? WHERE id=?",
                (json.dumps({**config, **form.model_dump()}), key),
            )
        return {"ok": True}

    @app.before_request
    def protect():
        if request.path.startswith("/admin/"):
            if (
                request.endpoint not in {"image", "export", "thumbnail"}
                and request.headers.get("X-Folio") != "1"
            ):
                abort(403)
            if request.endpoint in {"login", "signin", "recover", "start_oidc"}:
                return
            if not identity.valid(store, password):
                abort(401)

    @app.after_request
    def privacy(response):
        response.headers["Cache-Control"] = (
            "private, max-age=3600" if request.endpoint == "thumbnail" else "no-store"
        )
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.method == "POST" or response.status_code >= 400:
            app.logger.info(json.dumps({"event": request.endpoint, "status": response.status_code}))
        return response

    @app.errorhandler(Exception)
    def error(exc):
        if isinstance(exc, Problem):
            return {"error": str(exc)}, 422
        if isinstance(exc, ValidationError):
            field = exc.errors()[0]["loc"]
            label = (
                field[0]
                if field
                and field[0]
                in {
                    "name",
                    "mac",
                    "interval",
                    "width",
                    "height",
                    "timezone",
                    "mapping",
                    "modules",
                    "kind",
                    "data",
                    "url",
                    "username",
                    "password",
                }
                else "settings"
            )
            return {"error": f"Invalid {label}. Check the required fields, sizes and ranges."}, 422
        if isinstance(exc, HTTPException):
            return {"error": exc.name}, exc.code
        if isinstance(exc, sqlite3.IntegrityError):
            return {"error": "Conflicting record. Reload and check the selection."}, 409
        app.logger.error(json.dumps({"event": "failure", "type": type(exc).__name__}))
        return {"error": "Operation failed. Check server health and try again."}, 500

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/health")
    def health():
        with store.db() as db:
            db.execute("SELECT COUNT(*) FROM sources").fetchone()
        return {"status": "ok"}

    @app.post("/admin/logout")
    def logout():
        session.clear()
        return {"ok": True}

    @app.get("/admin/state")
    def state():
        admin = True
        state = library.state(store, session.get("user"))
        if admin:
            with store.db() as db:
                for module in state["extensions"]:
                    if module["manifest"]["id"].startswith("agent.") and module["manifest"][
                        "renderer"
                    ] in ("text", "values"):
                        source = next(
                            (s for s in state["sources"] if s["id"] == module["source"]), None
                        )
                        if source and source["kind"] == "json":
                            row = db.execute(
                                "SELECT payload FROM sources WHERE id=?", (source["id"],)
                            ).fetchone()
                            if row and row[0]:
                                source["initial"] = store.open(row[0])
                connections = [
                    dict(r) for r in db.execute("SELECT id,name,created,used FROM agents")
                ]
                module_drafts = [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,name,created FROM agent_modules ORDER BY rowid DESC"
                    )
                ]
                users = [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,username,restricted FROM users ORDER BY username"
                    )
                ]
                for user in users:
                    user["restricted"] = 0
                    user["devices"] = [
                        r[0]
                        for r in db.execute(
                            "SELECT device FROM grants WHERE account=?", (user["id"],)
                        )
                    ]
            state.update(
                users=users,
                agents=connections,
                module_drafts=module_drafts,
                assistant=prompts.state(store),
                update=updates.status(),
                gallery=[m.model_dump() for m in packages.GALLERY],
                extras=[
                    {
                        "adapter": key,
                        "name": native.MODULES[key][0],
                        "description": description,
                        "id": "extra-" + key,
                    }
                    for key, description in native.EXTRAS.items()
                ],
            )
        else:
            state["sources"] = [
                {k: s[k] for k in ("id", "name", "updated", "error", "kind")}
                for s in state["sources"]
            ]
        account = session.get("user", "admin")
        config = identity.settings(store)
        with store.db() as db:
            state["username"] = (
                "admin"
                if account == "admin"
                else db.execute("SELECT username FROM users WHERE id=?", (account,)).fetchone()[0]
            )
            state["oidc"] = (
                {
                    "site": config["site"],
                    "issuer": config["issuer"],
                    "client_id": config["client_id"],
                    "linked": bool(
                        db.execute(
                            "SELECT 1 FROM identities WHERE account=? AND issuer=?",
                            (account, config["issuer"]),
                        ).fetchone()
                    ),
                }
                if config
                else None
            )
            state["favorites"] = [
                row[0]
                for row in db.execute("SELECT preset FROM favorites WHERE account=?", (account,))
            ]
        return {**state, "admin": admin, "user": account, "base": base}

    @app.post("/admin/feedback")
    def submit_feedback():
        message = str((request.get_json(silent=True) or {}).get("message", "")).strip()
        if not 1 <= len(message) <= 4000:
            raise Problem("Enter a message of up to 4,000 characters.")
        with store.db(True) as db:
            db.execute(
                "INSERT INTO feedback VALUES(?,?,?,?)",
                (uid(), session.get("user", "admin"), message, now()),
            )
        return {"ok": True}

    @app.get("/admin/feedback")
    def read_feedback():
        if not session.get("admin"):
            abort(403)
        with store.db() as db:
            return {
                "items": [
                    dict(row)
                    for row in db.execute(
                        "SELECT message,created FROM feedback ORDER BY created DESC LIMIT 200"
                    )
                ]
            }

    @app.get("/admin/gallery-images")
    def gallery_images():
        return presets.gallery_images()

    @app.post("/admin/favorites")
    def favorites():
        key = request.json.get("preset")
        if not isinstance(key, str) or not 1 <= len(key) <= 128:
            raise Problem("Invalid preset.")
        account = session.get("user", "admin")
        with store.db(True) as db:
            if request.json.get("favorite") is True:
                db.execute("INSERT OR IGNORE INTO favorites VALUES(?,?)", (account, key))
            else:
                db.execute("DELETE FROM favorites WHERE account=? AND preset=?", (account, key))
        return {"ok": True}

    @app.get("/admin/presets/<key>")
    def module_presets(key):
        with store.db() as db:
            row = db.execute("SELECT manifest FROM extensions WHERE id=?", (key,)).fetchone()
            if not row:
                abort(404)
            manifest = json.loads(row[0])
            renderer = manifest["renderer"]
            scope = access.scope(db, session.get("user"))
            if (
                request.args.get("device")
                and scope.devices is not None
                and request.args["device"] not in scope.devices
            ):
                abort(403)
            device = db.execute(
                "SELECT config FROM devices WHERE id=?", (request.args.get("device"),)
            ).fetchone()
        config = json.loads(device[0]) if device else {}
        result = []
        for layout in presets.layouts(
            key, renderer, config.get("width", 800), config.get("height", 480), manifest["id"]
        ):
            try:
                image, info = library.preview(store, layout, live=True)
            except OSError:
                result.append(
                    {
                        "layout": layout.model_dump(),
                        "image": None,
                        "error": "This preset could not load its font.",
                    }
                )
                continue
            result.append(
                {
                    "layout": layout.model_dump(),
                    "image": base64.b64encode(image).decode() if not info["invalid"] else None,
                }
            )
        return {"presets": result}

    @app.post("/admin/translate")
    def translate():
        manifest = recipes.translate(request.json["url"]).model_dump()
        return {"manifest": manifest, "ticket": store.ticket("package", manifest)}

    @app.get("/admin/thumbnail/<key>")
    def thumbnail(key):
        response = Response(integrations.gallery_image(key), mimetype="image/png")
        return response

    @app.get("/admin/locations")
    def locations():
        return {"items": native.locations(request.args.get("query", ""))}

    @app.post("/admin/native/<key>")
    def native_module(key):
        return {"id": integrations.install_native(store, key, request.json)}

    @app.post("/admin/adapter")
    def adapter():
        manifest = recipes.adapted(request.json["key"]).model_dump()
        return {"manifest": manifest, "ticket": store.ticket("package", manifest)}

    @app.get("/admin/official")
    def official():
        return {"items": integrations.official_modules()}

    @app.get("/admin/catalog")
    def catalog():
        return {"items": integrations.catalog(request.args.get("search", ""))}

    @app.post("/admin/module/<key>/reset")
    def reset_module(key):
        integrations.reset_usage(store, key)
        return {"ok": True}

    @app.post("/admin/module/<key>")
    def configure_module(key):
        return integrations.configure(store, key, request.json)

    @app.post("/admin/module")
    def install_module():
        return {"id": integrations.install(store, request.json["renderer"])}

    @app.post("/admin/users")
    def create_user():
        account = Account.model_validate({k: request.json[k] for k in ("username", "password")})
        if account.username.lower() == "admin":
            raise Problem("Choose a different username.")
        hashed = generate_password_hash(account.password)
        with store.db(True) as db:
            key = uid()
            db.execute(
                "INSERT INTO users(id,username,password,created,restricted) VALUES(?,?,?,?,1)",
                (key, account.username, hashed, now()),
            )
            access.grant(db, key, request.json.get("devices", []))
        return {"ok": True}

    @app.post("/admin/users/<key>")
    def change_user(key):
        with store.db(True) as db:
            user = db.execute("SELECT username FROM users WHERE id=?", (key,)).fetchone()
            if not user:
                abort(404)
            if request.json.get("remove") is True:
                db.execute("DELETE FROM users WHERE id=?", (key,))
                db.execute("DELETE FROM recovery WHERE account=?", (key,))
                db.execute("DELETE FROM identities WHERE account=?", (key,))
            elif "devices" in request.json:
                access.grant(db, key, request.json["devices"])
            else:
                db.execute("DELETE FROM recovery WHERE account=?", (key,))
                account = Account(username=user["username"], password=request.json["password"])
                db.execute(
                    "UPDATE users SET password=? WHERE id=?",
                    (generate_password_hash(account.password), key),
                )
        return {"ok": True}

    @app.post("/admin/update/config")
    def configure_update():
        updates.configure(request.json)
        return {"ok": True}

    @app.post("/admin/update")
    def update():
        updates.request_update()
        return {"ok": True}

    @app.post("/admin/review")
    def review():
        if request.files:
            raw = request.files["file"].read()
        elif request.json.get("url"):
            url = request.json["url"]
            if urlsplit(url).query:
                raise Problem("Use a public manifest URL without credentials or query parameters.")
            try:
                raw = (
                    packages.from_repository(url)
                    if request.json.get("repo")
                    else packages.fetch(url)
                )
            except Problem as exc:
                if (
                    not request.json.get("repo")
                    or not url.startswith("https://github.com/")
                    or "No Folio" not in str(exc)
                ):
                    raise
                manifest = recipes.translate(url).model_dump()
                return {"manifest": manifest, "ticket": store.ticket("package", manifest)}
        else:
            raw = json.dumps(request.json["manifest"]).encode()
        manifest = packages.review(raw).model_dump()
        return {"manifest": manifest, "ticket": store.ticket("package", manifest)}

    @app.get("/admin/export/<key>")
    def export(key):
        with store.db() as db:
            row = db.execute("SELECT manifest FROM extensions WHERE id=?", (key,)).fetchone()
            if not row:
                abort(404)
            return Response(
                row[0],
                mimetype="application/json",
                headers={"Content-Disposition": "attachment; filename=manifest.json"},
            )

    @app.post("/admin/install")
    def install():
        return {"id": library.install(store, Installation.model_validate(request.json))}

    @app.post("/admin/sources/<key>")
    def save(key):
        source = Source.model_validate(request.json)
        if key != "new":
            with store.db() as db:
                if not db.execute("SELECT 1 FROM sources WHERE id=?", (key,)).fetchone():
                    abort(404)
        key, hook = sources.save(store, source, None if key == "new" else key)
        return {"id": key, "hook": hook}

    @app.post("/admin/test")
    def test():
        body = request.json.copy()
        key = body.pop("id", None)
        payload = None
        if key:
            with store.db() as db:
                old = db.execute("SELECT secret,payload FROM sources WHERE id=?", (key,)).fetchone()
                if not old:
                    abort(404)
                previous = store.open(old[0])
                payload = store.open(old[1])
                for field in ("url", "token", "data"):
                    if not body.get(field):
                        body[field] = previous[field]
        source = Source.model_validate(body)
        data = payload if source.kind == "webhook" and payload else sources.read(source)
        sources.mapped(data, source.mapping)
        return {"fields": sources.structure(data)}

    @app.post("/admin/refresh/<key>")
    def refresh(key):
        return {"fields": sources.update(store, key)}

    @app.post("/admin/connect")
    def connect():
        with store.db(True) as db:
            row = db.execute(
                "SELECT manifest FROM extensions WHERE id=?", (request.json["extension"],)
            ).fetchone()
            source = db.execute(
                "SELECT * FROM sources WHERE id=?", (request.json["source"],)
            ).fetchone()
            if not row or not source:
                abort(404)
            manifest = packages.Manifest.model_validate_json(row[0])
            info = json.loads(source["info"])
            if info["kind"] not in manifest.sources:
                raise Problem("Choose a compatible data source.")
            if source["payload"] and not source["error"]:
                sources.validate(
                    manifest, sources.mapped(store.open(source["payload"]), info["mapping"])
                )
            db.execute(
                "UPDATE extensions SET source=? WHERE id=?",
                (source["id"], request.json["extension"]),
            )
        return {"ok": True}

    @app.post("/hook/<key>")
    def webhook(key):
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        with store.db() as db:
            row = db.execute("SELECT hook_hash FROM sources WHERE id=?", (key,)).fetchone()
            if not row or not hmac.compare_digest(row[0] or "", sources.digest(token)):
                abort(401)
        if not isinstance(request.json, dict):
            abort(400)
        sources.update(store, key, request.json)
        return "", 204

    @app.post("/admin/preview")
    def preview():
        image, data = library.preview(
            store,
            Layout.model_validate(request.json),
            request.args.get("live") == "1",
            session.get("user"),
        )
        return {**data, "image": base64.b64encode(image).decode()}

    @app.post("/admin/publish")
    def publish():
        return library.publish(store, Publish.model_validate(request.json), session.get("user"))

    @app.post("/admin/design")
    def design():
        body = request.json.copy()
        template = body.pop("template", False)
        layout = Layout.model_validate(body)
        key = uid()
        with store.db(True) as db:
            db.execute(
                "INSERT INTO designs(id,name,layout,template,owner) VALUES(?,?,?,?,?)",
                (key, layout.name, layout.model_dump_json(), int(template), session.get("user")),
            )
        return {"id": key}

    @app.post("/admin/playlist")
    def playlist():
        form = Playlist.model_validate(request.json)
        with store.db(True) as db:
            account = session.get("user")
            access.scope(db, account).check(form.devices, form.name, entries=form.revisions)
            key = library.save_list(db, form.name, form.revisions, form.devices, account=account)
        return {"id": key}

    @app.post("/admin/device")
    def device():
        return {"id": devices.register(store, Device.model_validate(request.json))}

    @app.post("/admin/device/<key>/settings")
    def display_settings(key):
        form = DisplaySettings.model_validate(request.json)
        with store.db(True) as db:
            row = db.execute("SELECT config FROM devices WHERE id=?", (key,)).fetchone()
            if not row:
                abort(404)
            config = json.loads(row[0])
            db.execute(
                "UPDATE devices SET config=? WHERE id=?",
                (json.dumps({**config, **form.model_dump()}), key),
            )
        return {"ok": True}

    @app.post("/admin/device/<key>")
    def command(key):
        frame = devices.queue(store, key, request.json["action"], request.json.get("frame"))
        return {"ok": True, "frame": frame}

    @app.get("/admin/image/<key>")
    def image(key):
        with store.db() as db:
            access.scope(db, session.get("user")).check_image(key)
            row = db.execute(
                "SELECT image FROM revisions WHERE id=? UNION ALL SELECT image FROM history WHERE id=?",
                (key, key),
            ).fetchone()
            if not row or not row[0]:
                abort(404)
            return Response(row[0], mimetype="image/png")

    return app


def poll(store):
    while True:
        try:
            with store.db() as db:
                due = [
                    row["id"]
                    for row in db.execute("SELECT id,info,checked FROM sources")
                    if (info := json.loads(row["info"]))["kind"] != "webhook"
                    and now() - (row["checked"] or 0) >= info["interval"]
                ]
            for key in due:
                try:
                    sources.update(store, key)
                except Problem:
                    pass
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).error(
                json.dumps({"event": "poll", "type": type(exc).__name__})
            )
        threading.Event().wait(10)


def main():
    from waitress import serve

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app = create_app(
        Path(os.getenv("FOLIO_DATA", "data")) / "folio.db",
        os.environ["FOLIO_KEY"],
        os.environ["FOLIO_PASSWORD"],
        os.environ["FOLIO_URL"],
    )
    threading.Thread(target=poll, args=(app.extensions["store"],), daemon=True).start()
    threading.Thread(target=home.watch, args=(app.extensions["store"],), daemon=True).start()
    serve(
        app,
        host=os.getenv("FOLIO_BIND", "127.0.0.1"),
        port=8080,
        threads=8,
        expose_tracebacks=False,
    )


if __name__ == "__main__":
    main()
