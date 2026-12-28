"""Read-only Home Assistant dashboard and short-lived doorbell alerts."""

import json
import logging
import os
import re
import threading
from datetime import datetime
from io import BytesIO
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from flask import request
from PIL import Image, ImageDraw, ImageOps

from . import packages
from .models import Problem, Source
from .render import font, png
from .storage import now, uid

ENTITY = r"[a-z0-9_]+\.[a-z0-9_]+"
RING = "event.front_door_doorbell"
SNAPSHOT = "image.front_door_last_snapshot"


def origin(url):
    parts = urlsplit(url)
    if (
        parts.scheme not in ("https", "http")
        or parts.hostname not in os.getenv("FOLIO_ALLOW_HOSTS", "").split(",")
        or parts.path
        or parts.query
        or parts.fragment
        or parts.username
        or not parts.hostname
    ):
        raise Problem("Use a local Home Assistant address on an approved host.")
    return url


def configuration(form):
    entities = form.get("entities", [])
    ring = form.get("ring", "")
    snapshot = form.get("snapshot", "")
    if (
        not isinstance(entities, list)
        or not 1 <= len(entities) <= 9
        or not all(isinstance(v, str) and re.fullmatch(ENTITY, v) for v in entities)
    ):
        raise Problem("Select one to nine dashboard entities.")
    if ring and not re.fullmatch(r"event\.[a-z0-9_]+", ring):
        raise Problem("Choose a doorbell event.")
    if snapshot and not re.fullmatch(r"(?:image|camera)\.[a-z0-9_]+", snapshot):
        raise Problem("Choose an image or camera entity.")
    if not form.get("token"):
        raise Problem("Enter a Home Assistant access token.")
    origin(form["url"])
    return {
        "entities": entities,
        "ring": ring,
        "snapshot": snapshot,
        "device": form.get("device", ""),
    }


def read(source, path):
    return packages.fetch(origin(source.url) + "/api/" + path, source.token, source=True)


def states(source):
    raw = json.loads(read(source, "states"))
    return {x["entity_id"]: x for x in raw}


def example():
    return {
        "items": [
            {"title": label, "label": label, "value": value}
            for label, value in (
                ("Front door", "Connected"),
                ("Doorbell battery", "38%"),
                ("Living room", "21 °C"),
                ("Hall light", "On"),
            )
        ]
    }


def dashboard(source):
    available = states(source)
    items = []
    for key in json.loads(source.data)["entities"]:
        row = available.get(key, {})
        attr = row.get("attributes", {})
        label = attr.get("friendly_name", key)
        value = row.get("state", "unavailable")
        if key.startswith("event.") and value not in ("unknown", "unavailable"):
            value = (
                datetime.fromisoformat(value)
                .astimezone(ZoneInfo(source.timezone))
                .strftime("%d %b %H:%M")
            )
        reading = f"{value} {attr.get('unit_of_measurement', '')}".strip()
        items.append({"title": f"{label}   {reading}", "label": str(label), "value": reading})
    return {"items": items}


def existing(store):
    with store.db() as db:
        row = db.execute(
            "SELECT e.id,s.secret FROM extensions e JOIN sources s ON e.source=s.id WHERE json_extract(e.manifest,'$.id')='folio.native-home'"
        ).fetchone()
    return (row[0], Source.model_validate(store.open(row[1]))) if row else (None, None)


def register(app, store, base):
    def connection(body):
        key, old = existing(store)
        url = body.get("url", "").strip().rstrip("/")
        token = body.get("token", "")
        if not token and old and old.url == url:
            token = old.token
        if not token:
            raise Problem("Enter a Home Assistant access token.")
        return key, Source(kind="native", name="Home Assistant", url=origin(url), token=token)

    @app.get("/admin/home")
    def home_settings():
        key, source = existing(store)
        config = json.loads(source.data) if source else {}
        return {
            "id": key,
            "url": source.url if source else "http://" + urlsplit(base).hostname + ":8123",
            "entities": config.get(
                "entities", ["sensor.front_door_battery", "binary_sensor.front_door_online"]
            ),
            "ring": config.get("ring", RING),
            "snapshot": config.get("snapshot", SNAPSHOT),
            "device": config.get("device", ""),
        }

    @app.post("/admin/home/entities")
    def home_entities():
        _, source = connection(request.json)
        result = []
        for key, entity in states(source).items():
            if re.fullmatch(ENTITY, key) and key.split(".")[0] in (
                "sensor",
                "binary_sensor",
                "light",
                "lock",
                "switch",
                "climate",
                "event",
                "image",
                "camera",
                "weather",
                "cover",
                "person",
            ):
                result.append(
                    {
                        "id": key,
                        "name": str(entity.get("attributes", {}).get("friendly_name") or key)[:100],
                    }
                )
        return {"items": sorted(result, key=lambda i: i["name"].lower())}

    @app.post("/admin/home")
    def save_home():
        from .integrations import install_native

        key, source = connection(request.json)
        form = {**request.json, "id": key, "url": source.url, "token": source.token}
        with store.db() as db:
            if (
                form.get("ring")
                and not db.execute(
                    "SELECT 1 FROM devices WHERE id=?", (form.get("device"),)
                ).fetchone()
            ):
                raise Problem("Select a display for doorbell alerts.")
        return {"id": install_native(store, "home", form)}


def capture(source, key, detected):
    if not key:
        return None
    domain = key.split(".")[0]
    if domain == "image":
        item = json.loads(read(source, "states/" + key))
        if item.get("state") in ("unavailable", "unknown"):
            return None
        updated = datetime.fromisoformat(item["last_updated"]).timestamp()
        if updated < detected - 10:
            return None
    with Image.open(BytesIO(read(source, domain + "_proxy/" + key))) as im:
        if im.width * im.height > 12000000:
            return None
        return ImageOps.exif_transpose(im).convert("L")


def alert(config, photo, detected, zone, event_type="doorbell"):
    w, h = config["width"], config["height"]
    image = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(image)
    size = max(12, min(w // 21, h // 10))
    stamp = datetime.fromtimestamp(detected, ZoneInfo(zone)).strftime("%H:%M")
    draw.text(
        (w / 2, h * 0.10),
        "Front door · " + stamp,
        font=font("Sans-Bold", size),
        fill=0,
        anchor="mm",
    )
    if photo:
        photo = ImageOps.contain(photo, (w - 20, int(h * 0.77)))
        image.paste(photo, ((w - photo.width) // 2, int(h * 0.2)))
    else:
        draw.text(
            (w / 2, h / 2),
            "Motion detected" if "motion" in event_type.lower() else "Doorbell rang",
            font=font("Sans-Bold", size * 2),
            fill=0,
            anchor="mm",
        )
        draw.text(
            (w / 2, h * 0.75),
            "Press refresh to check for a snapshot",
            font=font("Sans", size),
            fill=0,
            anchor="mm",
        )
    return png(image.convert("1"))


def poll_ring(store, sid, source):
    config = json.loads(source.data)
    if not config.get("ring"):
        return
    event = json.loads(read(source, "states/" + config["ring"]))
    stamp = event.get("state")
    if not stamp or stamp in ("unknown", "unavailable"):
        return
    occurred = int(datetime.fromisoformat(stamp).timestamp())
    with store.db(True) as db:
        seen = db.execute("SELECT * FROM home_events WHERE source=?", (sid,)).fetchone()
        if not seen or seen["stamp"] != stamp:
            db.execute(
                "INSERT OR REPLACE INTO home_events VALUES(?,?,?,NULL,0)", (sid, stamp, occurred)
            )
            seen = None
        if now() - occurred > 150 or occurred > now() + 15 or (seen and seen["photo"]):
            return
        device = db.execute("SELECT * FROM devices WHERE id=?", (config["device"],)).fetchone()
        if not device:
            return
        if (
            seen
            and seen["frame"]
            and device["pending"] != seen["frame"]
            and device["last_frame"] != seen["frame"]
        ):
            return
    try:
        photo = capture(source, config["snapshot"], occurred)
    except (ValueError, OSError, KeyError, Problem, Image.DecompressionBombError):
        photo = None
    if not photo and seen and seen["frame"]:
        return
    event_type = str(event.get("attributes", {}).get("event_type", "doorbell"))
    image = alert(json.loads(device["config"]), photo, occurred, source.timezone, event_type)
    with store.db(True) as db:
        current = db.execute("SELECT * FROM home_events WHERE source=?", (sid,)).fetchone()
        if not current or current["stamp"] != stamp:
            return
        pending = db.execute(
            "SELECT pending FROM devices WHERE id=?", (config["device"],)
        ).fetchone()[0]
        if current["frame"] and pending == current["frame"]:
            frame = current["frame"]
            db.execute("UPDATE history SET image=? WHERE id=?", (image, frame))
        else:
            if current["frame"] and (device["last_frame"] != current["frame"] or not photo):
                return
            frame = uid()
            db.execute(
                "INSERT INTO history VALUES(?,?,NULL,?,'queued','Front door · Doorbell',0,?,NULL)",
                (frame, config["device"], now(), image),
            )
            db.execute("UPDATE devices SET pending=? WHERE id=?", (frame, config["device"]))
        db.execute(
            "UPDATE home_events SET frame=?,photo=? WHERE source=?", (frame, int(bool(photo)), sid)
        )


def retry_snapshot(store, device):
    """On a display wake, retry a recent alert whose snapshot was unavailable."""
    if device["pending"] or not device["last_frame"]:
        return None
    with store.db() as db:
        row = db.execute(
            """SELECT h.source,h.detected,s.secret FROM home_events h
            JOIN sources s ON s.id=h.source WHERE h.frame=? AND h.photo=0 AND h.detected>?""",
            (device["last_frame"], now() - 600),
        ).fetchone()
    if not row:
        return None
    source = Source.model_validate(store.open(row["secret"]))
    config = json.loads(source.data)
    try:
        photo = capture(source, config.get("snapshot", ""), row["detected"])
    except (ValueError, OSError, KeyError, Problem, Image.DecompressionBombError):
        photo = None
    if photo is None:
        return device["last_frame"]
    image = alert(json.loads(device["config"]), photo, row["detected"], source.timezone)
    frame = uid()
    with store.db(True) as db:
        current = db.execute(
            "SELECT pending,last_frame FROM devices WHERE id=?", (device["id"],)
        ).fetchone()
        if not current or current["pending"] or current["last_frame"] != device["last_frame"]:
            return None
        db.execute(
            "INSERT INTO history VALUES(?,?,NULL,?,'ready','Front door · Snapshot',0,?,NULL)",
            (frame, device["id"], now(), image),
        )
        db.execute(
            "UPDATE devices SET last_frame=?,result=? WHERE id=?",
            (frame, "Front door · Snapshot", device["id"]),
        )
        db.execute("UPDATE home_events SET frame=?,photo=1 WHERE source=?", (frame, row["source"]))
    return frame


def watch(store):
    while True:
        try:
            with store.db() as db:
                rows = db.execute(
                    "SELECT id,secret FROM sources WHERE json_extract(info,'$.native.key')='home'"
                ).fetchall()
            for row in rows:
                poll_ring(store, row["id"], Source.model_validate(store.open(row["secret"])))
        except (Problem, ValueError, KeyError, OSError, TypeError):
            logging.getLogger(__name__).warning("Home Assistant event check unavailable.")
        threading.Event().wait(5)
