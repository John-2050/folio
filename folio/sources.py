import hashlib
import json
import os
import secrets
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import recurring_ical_events
from defusedxml import ElementTree
from icalendar import Calendar

from .models import Problem, Source
from .packages import fetch
from .storage import dump, now, uid


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def sample(zone):
    today = datetime.now(zone).date()
    events = [
        {"title": "Project review", "start": f"{today}T09:00", "end": f"{today}T10:15"},
        {"title": "Design sync", "start": f"{today}T11:30", "end": f"{today}T12:30"},
        {"title": "Focus time", "start": f"{today}T14:00", "end": f"{today}T16:00"},
        {"title": "Dinner", "start": f"{today}T18:30", "end": f"{today}T20:00"},
    ]
    return {"events": events, "used": 68400, "limit": 100000, "input": 52400, "output": 16000}


def calendar(raw, zone):
    cal = Calendar.from_ical(raw)
    today = datetime.now(zone).date()
    events = []
    for item in recurring_ical_events.of(cal).between(
        today - timedelta(days=7), today + timedelta(days=15)
    ):
        if len(events) >= 500:
            raise Problem("More than 500 events in the calendar window. Reduce the feed.")
        if item.get("STATUS") == "CANCELLED":
            continue
        start = item.decoded("DTSTART")
        end = item.decoded("DTEND")
        events.append(
            {
                "title": str(item.get("SUMMARY", "Busy")),
                "start": start.isoformat(),
                "end": end.isoformat(),
            }
        )
    return {"events": events}


def openai_usage(source, zone):
    from urllib.parse import urlencode

    current = datetime.now(zone)
    start = int(current.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    params = {"start_time": start, "bucket_width": "1h", "limit": 25}
    if source.data != "All projects":
        params["project_ids[]"] = source.data
    response = json.loads(
        fetch(
            "https://api.openai.com/v1/organization/usage/completions?" + urlencode(params),
            source.token,
        )
    )
    if response.get("has_more"):
        raise Problem("Usage results span several pages. Try again later.")
    rows = [row for bucket in response["data"] for row in bucket["results"]]
    inputs = sum(r["input_tokens"] for r in rows)
    outputs = sum(r["output_tokens"] for r in rows)
    return {
        "input": inputs,
        "output": outputs,
        "used": inputs + outputs,
        "api_usage": True,
        "requests": sum(r["num_model_requests"] for r in rows),
    }


def read(source: Source):
    zone = ZoneInfo(source.timezone)
    try:
        if source.kind == "native":
            from .native import read as native_read

            return native_read(source)
        if source.kind == "recipe":
            from .recipes import read as recipe_read

            return recipe_read(source.recipe)
        if source.kind == "openai":
            return openai_usage(source, zone)
        if source.kind == "sample":
            return sample(zone)
        if source.kind == "webhook":
            raise Problem(
                "Waiting for the first webhook. POST a JSON object to the generated endpoint."
            )
        if source.kind in ("json", "photos"):
            raw = source.data.encode()
        elif source.kind == "news":
            from urllib.parse import urlencode

            raw = fetch(
                "https://news.google.com/rss/search?"
                + urlencode({"q": source.data, "hl": "en-GB", "gl": "GB", "ceid": "GB:en"})
            )
        elif source.kind == "connector":
            if not source.connector or "." in source.connector:
                raise Problem("Choose a mounted connector by filename.")
            path = Path(os.getenv("FOLIO_CONNECTORS", "/connectors")) / source.connector
            raw = subprocess.run(
                [str(path)],
                capture_output=True,
                check=True,
                timeout=8,
                env={"PATH": "/usr/bin:/bin"},
            ).stdout
        else:
            raw = fetch(source.url, source.token, True)
        if len(raw) > 1000000:
            raise Problem("Response exceeds 1 MB.")
        if source.kind == "ics":
            return calendar(raw, zone)
        if source.kind in ("feed", "news"):
            tree = ElementTree.fromstring(raw)
            items = tree.findall(".//{*}item") + tree.findall(".//{*}entry")
            if not items and tree.tag.split("}")[-1] not in ("rss", "feed", "RDF"):
                raise TypeError
            return {
                "items": [{"title": item.findtext("{*}title", "Untitled")} for item in items[:100]]
            }
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise TypeError
        dump(value)
        return value
    except Problem:
        raise
    except Exception as exc:
        label = {
            "ics": "an iCalendar file with valid event dates",
            "feed": "RSS or Atom XML",
            "connector": "a working executable that returns JSON",
        }.get(source.kind, "a JSON object")
        raise Problem(
            f"Invalid {source.name} response. Check the source and supply {label}."
        ) from exc


def structure(data, prefix="", depth=0):
    fields = {}
    if depth > 4:
        return fields
    for key, value in list(data.items())[:40]:
        if not key.replace("_", "").replace("-", "").isalnum() or len(key) > 48:
            continue
        path = prefix + key
        if isinstance(value, dict):
            fields.update(structure(value, path + ".", depth + 1))
        else:
            fields[path] = (
                f"array ({len(value)})" if isinstance(value, list) else type(value).__name__
            )
        if len(fields) >= 60:
            break
    return fields


def mapped(data, mapping):
    result = dict(data)
    for field, path in mapping.items():
        value = data
        for key in path.split("."):
            if not isinstance(value, dict) or key not in value:
                raise Problem(f"Missing field {path}. Test the connection and update the mapping.")
            value = value[key]
        result[field] = value
    return result


def validate(manifest, data):
    if manifest.renderer == "usage" and data.get("api_usage") is True:
        if not all(
            type(data.get(k)) is int and data[k] >= 0
            for k in ("input", "output", "used", "requests")
        ):
            raise Problem("Invalid API usage totals.")
        return
    for field, kind in manifest.fields.items():
        value = data.get(field)
        if kind == "photos":
            valid = (
                isinstance(value, list)
                and 0 < len(value) <= 12
                and all(isinstance(photo, str) for photo in value)
            )
        elif kind == "number":
            valid = type(value) in (int, float) and abs(value) < 1e18
        elif kind == "string":
            valid = isinstance(value, str) and bool(value.strip())
        else:
            valid = (
                isinstance(value, list)
                and len(value) <= 500
                and all(isinstance(i, dict) and isinstance(i.get("title"), str) for i in value)
            )
        if not valid:
            raise Problem(
                f"{manifest.name} needs {field} ({kind}). Check the field mapping in Sources."
            )
    if manifest.renderer == "calendar":
        from .render import events

        events(data, ZoneInfo("UTC"), datetime.now().date())
    if manifest.renderer == "usage" and (data["limit"] <= 0 or data["used"] < 0):
        raise Problem("Usage needs a positive limit and non-negative usage.")


def source_info(source):
    info = source.model_dump(exclude={"url", "token", "data", "recipe"})
    if source.kind == "native":
        info["native"] = json.loads(source.data)
    if source.kind == "news":
        info["topic"] = source.data
    if source.kind == "openai":
        info["project"] = source.data
    return info


def save(store, source, key=None):
    key = key or uid()
    hook = None
    if source.kind == "webhook":
        hook = secrets.token_urlsafe(32)
    with store.db(True) as db:
        old = db.execute("SELECT * FROM sources WHERE id=?", (key,)).fetchone()
        if old:
            if json.loads(old["info"])["kind"] != source.kind:
                raise Problem("Create a new source to change the connector type.")
            prior = store.open(old["secret"])
            for field in ("url", "token", "data"):
                if not getattr(source, field):
                    setattr(source, field, prior[field])
            db.execute(
                "UPDATE sources SET info=?,secret=?,checked=NULL,error=?,version=version+1 WHERE id=?",
                (
                    dump(source_info(source)),
                    store.seal(source.model_dump()),
                    "Settings changed. Refresh to use the new configuration.",
                    key,
                ),
            )
            hook = None
        else:
            db.execute(
                "INSERT INTO sources(id,info,secret,hook_hash) VALUES(?,?,?,?)",
                (
                    key,
                    dump(source_info(source)),
                    store.seal(source.model_dump()),
                    digest(hook) if hook else None,
                ),
            )
    return key, hook


def update(store, key, webhook=None):
    with store.db() as db:
        row = db.execute("SELECT * FROM sources WHERE id=?", (key,)).fetchone()
        if not row:
            raise Problem("Source not found.")
        source = Source.model_validate(store.open(row["secret"]))
        manifests = db.execute("SELECT manifest FROM extensions WHERE source=?", (key,)).fetchall()
    error = None
    try:
        data = (
            webhook
            if webhook is not None
            else store.open(row["payload"])
            if source.kind == "webhook" and row["payload"]
            else read(source)
        )
        result = mapped(data, source.mapping)
        from .models import Manifest

        for item in manifests:
            validate(Manifest.model_validate_json(item[0]), result)
        payload = store.seal(data)
    except Problem as exc:
        error = str(exc)
    except (ValueError, RecursionError):
        error = "Invalid payload. Send a JSON object with finite values."
    with store.db(True) as db:
        if error:
            changed = db.execute(
                "UPDATE sources SET checked=?,error=?,version=version+1 WHERE id=? AND version=?",
                (now(), error, key, row["version"]),
            )
        else:
            changed = db.execute(
                "UPDATE sources SET payload=?,updated=?,checked=?,error=NULL,version=version+1 WHERE id=? AND version=?",
                (payload, now(), now(), key, row["version"]),
            )
        if not changed.rowcount:
            raise Problem("Source changed during refresh. Retry with the latest settings.")
    if error:
        raise Problem(error)
    return structure(data)
