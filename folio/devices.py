import json
import re
import secrets
from time import perf_counter

from flask import Blueprint, Response, abort, request

from . import sources
from .library import snapshots
from .models import Layout, Problem
from .render import render, test_image
from .sources import digest
from .storage import dump, now, uid


def register(store, config):
    key = uid()
    with store.db(True) as db:
        if db.execute("SELECT 1 FROM devices WHERE mac=?", (config.mac.upper(),)).fetchone():
            raise Problem("That MAC is already registered. Use Pair again on its detail page.")
        db.execute(
            "INSERT INTO devices(id,config,mac,pairing) VALUES(?,?,?,?)",
            (key, config.model_dump_json(), config.mac.upper(), now() + 600),
        )
    return key


def queue(store, key, action, frame):
    if action == "refresh":
        return refresh_screen(store, key)
    with store.db(True) as db:
        device = db.execute("SELECT * FROM devices WHERE id=?", (key,)).fetchone()
        if not device:
            raise Problem("Display not found.")
        if action == "pair":
            db.execute("UPDATE devices SET pairing=? WHERE id=?", (now() + 600, key))
            return
        if action == "rollback":
            old = db.execute(
                "SELECT revision FROM history WHERE id=? AND device=? AND image IS NOT NULL",
                (frame, key),
            ).fetchone()
            if not old or not old[0]:
                raise Problem("Select a previous screen render.")
            db.execute(
                "UPDATE devices SET playlist=NULL,revision=?,pending=? WHERE id=?",
                (old[0], frame, key),
            )
        elif action in ("test", "force", "retry"):
            if action != "test" and not (device["playlist"] or device["revision"]):
                raise Problem("Assign a screen or playlist first.")
            db.execute("UPDATE devices SET pending=? WHERE id=?", (action, key))
        else:
            raise Problem("Unsupported device action.")


def refresh_screen(store, key):
    """Prepare a fresh image now and deliver it on the next device request."""
    with store.db() as db:
        device = db.execute("SELECT * FROM devices WHERE id=?", (key,)).fetchone()
        if not device or not (device["playlist"] or device["revision"]):
            raise Problem("Assign a screen or playlist first.")
        pending = device["pending"]
        if pending and pending != "publish":
            raise Problem("A device action is already queued. Wait for the next check-in.")
        revision = device["revision"]
        if device["playlist"]:
            entries = [
                r[0]
                for r in db.execute(
                    "SELECT revision FROM entries WHERE playlist=? ORDER BY position",
                    (device["playlist"],),
                )
            ]
            if not entries:
                raise Problem("Add a screen to this playlist first.")
            active = db.execute(
                "SELECT revision FROM history WHERE id=?", (device["last_frame"],)
            ).fetchone()
            revision = entries[device["cursor"] % len(entries)]
            if not pending and active and active[0] in entries:
                revision = active[0]
        row = db.execute(
            "SELECT layout,snapshots FROM revisions WHERE id=?", (revision,)
        ).fetchone()
        layout = Layout.model_validate_json(row["layout"])
        values = snapshots(store, db, layout, store.open(row["snapshots"]))
        updates = set()
        for part in layout.modules:
            source = values[part.extension]["source"]
            if source and part.refresh == "automatic":
                info = db.execute("SELECT info FROM sources WHERE id=?", (source,)).fetchone()
                if json.loads(info[0])["kind"] not in ("webhook", "json", "sample", "photos"):
                    updates.add(source)
    for source in updates:
        sources.update(store, source)
    with store.db() as db:
        values = snapshots(store, db, layout, store.open(row["snapshots"]))
    start = perf_counter()
    image, warnings = render(layout, values, now())
    if any(w["blocked"] for w in warnings):
        raise Problem("Check the module settings before refreshing this screen.")
    duration = round((perf_counter() - start) * 1000)
    frame = uid()
    with store.db(True) as db:
        check_assignment(db, device)
        db.execute(
            "INSERT INTO history VALUES(?,?,?,?,?,?,?,?,NULL)",
            (frame, key, revision, now(), "queued", "Refreshed on request", duration, image),
        )
        advance = pending == "publish" and device["playlist"]
        cursor = (device["cursor"] + 1) % len(entries) if advance else device["cursor"]
        db.execute("UPDATE devices SET pending=?,cursor=? WHERE id=?", (frame, cursor, key))
    return frame


def check_assignment(db, device):
    current = db.execute("SELECT * FROM devices WHERE id=?", (device["id"],)).fetchone()
    if not current or any(
        current[k] != device[k]
        for k in ("revision", "playlist", "cursor", "pending", "last_frame", "token_hash", "config")
    ):
        raise Problem("The display changed during rendering. Refresh again.")


def estimated_charge(voltage):
    """Match Terminus's voltage estimate for the OG, which lacks a fuel gauge."""
    if not isinstance(voltage, (int, float)) or not 2.5 <= voltage <= 4.5:
        return None
    raw = round((voltage - 3) / 0.012, 2)
    if raw >= 88:
        return 100
    if raw >= 85:
        return 95
    if raw >= 83:
        return 90
    if raw >= 10:
        return round(raw)
    return 1 if raw > 0 else 0


def telemetry(headers):
    result = {}
    for field, header in (
        ("battery", "Percent-Charged"),
        ("voltage", "Battery-Voltage"),
        ("rssi", "RSSI"),
    ):
        try:
            number = float(headers.get(header))
            if -150 <= number <= 150 and (field != "battery" or 0 <= number <= 100):
                result[field] = number
        except (TypeError, ValueError):
            pass
    fw = headers.get("FW-Version", "")
    if re.fullmatch(r"[a-zA-Z0-9_.-]{1,32}", fw):
        result["firmware"] = fw
    charging = headers.get("Battery-Charging", headers.get("USB-Connected", "")).lower()
    if charging in ("true", "false", "0", "1"):
        result["charging"] = charging in ("true", "1")
    return result


def interval(db, config, rev):
    if not config.get("automatic") or not rev:
        return config["interval"]
    layout = Layout.model_validate_json(
        db.execute("SELECT layout FROM revisions WHERE id=?", (rev,)).fetchone()[0]
    )
    times = {"calendar": 1200, "usage": 60, "photos": 300, "feed": 900}
    rates = []
    for m in layout.modules:
        info = db.execute("SELECT manifest FROM extensions WHERE id=?", (m.extension,)).fetchone()
        if info:
            manifest = json.loads(info[0])
            rates.append(
                60
                if manifest["id"] == "folio.native-clock"
                else times.get(manifest["renderer"], 1200)
            )
    return min(rates, default=1200)


def next_frame(store, device):
    config = json.loads(device["config"])
    pending = device["pending"]
    key = device["id"]
    rev = device["revision"]
    cursor = device["cursor"]
    image = None
    error = None
    duration = 0
    detail = "Rendered from latest data"
    queued = False
    start = perf_counter()
    with store.db() as db:
        if (
            pending
            and len(pending) == 32
            and db.execute(
                "SELECT 1 FROM history WHERE id=? AND revision IS NULL AND status='queued' AND created<?",
                (pending, now() - 150),
            ).fetchone()
        ):
            pending = None
        if device["playlist"] and pending != "test" and not (pending and len(pending) == 32):
            entries = db.execute(
                "SELECT revision FROM entries WHERE playlist=? ORDER BY position",
                (device["playlist"],),
            ).fetchall()
            rev = entries[cursor % len(entries)][0]
            cursor = (cursor + 1) % len(entries)
        if pending and len(pending) == 32:
            previous = db.execute(
                "SELECT image,revision,status,detail,duration FROM history WHERE id=? AND device=?",
                (pending, key),
            ).fetchone()
            if not previous:
                raise Problem("This queued image is unavailable.")
            image, rev = previous["image"], previous["revision"]
            queued = previous["status"] == "queued"
            if queued:
                detail, duration = previous["detail"], previous["duration"]
            else:
                detail = "Restored previous render"
        elif pending == "test" or not rev:
            image = test_image(config["width"], config["height"])
            rev = None
            detail = "Test pattern" if pending == "test" else "No screen assigned · test pattern"
        else:
            row = db.execute("SELECT * FROM revisions WHERE id=?", (rev,)).fetchone()
            if pending == "publish":
                image = row["image"]
                duration = row["duration"]
                detail = "Published preview"
            else:
                layout = Layout.model_validate_json(row["layout"])
                values = snapshots(store, db, layout, store.open(row["snapshots"]), device)
                for ext in values.values():
                    ext["photo_index"] = db.execute(
                        "SELECT count(*) FROM history WHERE device=? AND revision=? AND image IS NOT NULL",
                        (key, rev),
                    ).fetchone()[0]
                image, warnings = render(layout, values, now())
                if any(w.get("blocked") for w in warnings):
                    error = "; ".join(w["message"] for w in warnings)[:500]
                elif any(
                    values[m.extension]["error"] for m in layout.modules if m.refresh == "automatic"
                ):
                    error = "Source unavailable. Check Sources."
                if error:
                    image = None
                    detail = error
    duration = duration or round((perf_counter() - start) * 1000)
    frame = pending if queued else uid()
    with store.db(True) as db:
        check_assignment(db, device)
        if queued:
            db.execute("UPDATE history SET status='ready' WHERE id=?", (frame,))
        else:
            db.execute(
                "INSERT INTO history VALUES(?,?,?,?,?,?,?,?,NULL)",
                (frame, key, rev, now(), "error" if error else "ready", detail, duration, image),
            )
        db.execute(
            "UPDATE devices SET pending=NULL,cursor=?,last_frame=?,result=? WHERE id=?",
            (
                cursor if not error else device["cursor"],
                frame if image else device["last_frame"],
                detail,
                key,
            ),
        )
        db.execute(
            """DELETE FROM history WHERE device=? AND id NOT IN
            (SELECT id FROM history WHERE device=? ORDER BY rowid DESC LIMIT 100)
            AND id NOT IN (SELECT last_frame FROM devices WHERE last_frame IS NOT NULL)
            AND id NOT IN (SELECT pending FROM devices WHERE pending IS NOT NULL)""",
            (key, key),
        )
        if error:
            frame = device["last_frame"]
    return frame


def routes(store, base):
    api = Blueprint("device", __name__)

    def auth():
        token = request.headers.get("Access-Token", "")
        with store.db() as db:
            row = db.execute(
                "SELECT * FROM devices WHERE token_hash=?", (digest(token),)
            ).fetchone()
            if not row:
                abort(401)
            return row

    @api.get("/api/setup")
    def setup():
        mac = request.headers.get("ID", "").upper()
        with store.db(True) as db:
            device = db.execute(
                "SELECT * FROM devices WHERE mac=? AND pairing>=?", (mac, now())
            ).fetchone()
            if not device:
                return {
                    "status": 404,
                    "is_paired": False,
                    "message": "Register the MAC in Displays and open pairing.",
                }
            token = secrets.token_hex(24)
            db.execute(
                "UPDATE devices SET token_hash=?,pairing=NULL WHERE id=?",
                (digest(token), device["id"]),
            )
        return {
            "status": 200,
            "api_key": token,
            "friendly_id": device["id"][:8],
            "is_paired": True,
            "message": "Paired",
            "image_url": None,
        }

    @api.get("/api/display")
    @api.get("/api/display/current")
    def display():
        device = auth()
        config = json.loads(device["config"])
        frame = device["last_frame"]
        if not request.path.endswith("/current"):
            details = telemetry(request.headers)
            with store.db(True) as db:
                db.execute(
                    "UPDATE devices SET seen=?,telemetry=? WHERE id=?",
                    (now(), dump(details), device["id"]),
                )
            if any(
                request.headers.get(k, str(config[k])) != str(config[k])
                for k in ("width", "height")
            ):
                with store.db(True) as db:
                    db.execute(
                        "UPDATE devices SET result=? WHERE id=?",
                        ("Resolution mismatch. Check the registered display size.", device["id"]),
                    )
                return {"status": 422, "message": "Resolution mismatch"}
            from .home import retry_snapshot

            frame = retry_snapshot(store, device) or next_frame(store, device)
        if not frame:
            return {
                "status": 500,
                "message": "No usable frame. Check Sources.",
                "refresh_rate": config["interval"],
            }
        with store.db() as db:
            rev = db.execute("SELECT revision FROM history WHERE id=?", (frame,)).fetchone()[0]
            rate = interval(db, config, rev)
        if not request.path.endswith("/current"):
            details["served_interval"] = rate
            with store.db(True) as db:
                db.execute(
                    "UPDATE devices SET telemetry=? WHERE id=? AND last_frame=?",
                    (dump(details), device["id"], frame),
                )
        firmware = request.headers.get("FW-Version") or json.loads(device["telemetry"] or "{}").get(
            "firmware", ""
        )
        # TRMNL firmware 1.x switches on a zero success code in the response body.
        return {
            "status": 0 if firmware.startswith("1.") else 200,
            "firmware_version": firmware,
            "image_url_timeout": 0,
            "maximum_compatibility": False,
            "temperature_profile": "default",
            "touchbar_mode": "tap",
            "verbose_logging": "info",
            "playlist_image_names": None,
            "image_url": f"{base}/frame/{frame}.png",
            "filename": f"{frame}.png",
            "refresh_rate": rate,
            "reset_firmware": False,
            "update_firmware": False,
            "firmware_url": None,
            "special_function": "refresh",
            "action": None,
        }

    @api.get("/frame/<key>.png")
    def frame(key):
        with store.db(True) as db:
            row = db.execute("SELECT image FROM history WHERE id=?", (key,)).fetchone()
            if not row or not row[0]:
                abort(404)
            db.execute("UPDATE history SET fetched=? WHERE id=?", (now(), key))
            return Response(row[0], mimetype="image/png")

    @api.post("/api/log")
    def log():
        device = auth()
        body = request.get_json(silent=True)
        if not isinstance(body, (list, dict)):
            abort(400)
        entries = body if isinstance(body, list) else body.get("logs", [body])
        if not isinstance(entries, list):
            abort(400)
        levels = [str(i.get("level", "")).lower() for i in entries if isinstance(i, dict)]
        errors = sum(v in ("error", "fatal", "critical") for v in levels)
        detail = f"{len(entries)} device log entries · {errors} errors"
        with store.db(True) as db:
            db.execute(
                "INSERT INTO history(id,device,created,status,detail) VALUES(?,?,?,?,?)",
                (uid(), device["id"], now(), "log", detail),
            )
        return "", 204

    return api
