import base64
import json
import os
import re
import time
from functools import lru_cache
from io import BytesIO
from urllib.parse import urlsplit

from PIL import Image, ImageOps
from pydantic import TypeAdapter

from . import native, packages, recipes, sources
from .models import Manifest, Name, Problem, Source
from .storage import dump, now, uid


def album(files):
    if not 1 <= len(files) <= 12:
        raise Problem("Choose one to twelve photos.")
    result = []
    for file in files:
        try:
            raw = base64.b64decode(file, validate=True)
            with Image.open(BytesIO(raw)) as im:
                if im.width * im.height > 20_000_000:
                    raise ValueError
                photo = ImageOps.exif_transpose(im).convert("L")
                photo.thumbnail((960, 960))
                buf = BytesIO()
                photo.save(buf, "JPEG", quality=75)
                result.append(base64.b64encode(buf.getvalue()).decode())
        except (ValueError, OSError, TypeError, Image.DecompressionBombError) as exc:
            raise Problem("Choose JPEG or PNG photos up to 20 megapixels.") from exc
    return dump({"photos": result})


def configure(store, id, form):
    with store.db() as db:
        ext = db.execute("SELECT * FROM extensions WHERE id=?", (id,)).fetchone()
        if not ext:
            raise Problem("Module not found.")
        old = db.execute("SELECT * FROM sources WHERE id=?", (ext["source"],)).fetchone()
    manifest = Manifest.model_validate_json(ext["manifest"])
    renderer = manifest.renderer
    name = TypeAdapter(Name).validate_python(form.get("name", ext["name"]))
    previous = store.open(old["secret"]) if old else {}
    tz = form.get("timezone", previous.get("timezone", "UTC"))
    data = ""
    url = ""
    if manifest.recipe:
        kind, interval = "recipe", 3600
    elif renderer == "calendar":
        url = form.get("url") or previous.get("url") or os.getenv("FOLIO_CALENDAR_URL", "")
        if not url:
            raise Problem("Enter the local n8n calendar webhook address.")
        parts = urlsplit(url)
        if parts.hostname not in os.getenv("FOLIO_ALLOW_HOSTS", "").split(
            ","
        ) or not parts.path.startswith("/webhook/"):
            raise Problem("Use the local n8n production webhook on your approved server.")
        kind, interval = "http", 1200
    elif renderer == "feed":
        kind, interval = "news", 900
        data = TypeAdapter(Name).validate_python(form.get("topic"))
    elif renderer == "photos":
        kind, interval = "photos", 300
        data = album(form["photos"]) if form.get("photos") else previous.get("data", "")
        if not data:
            raise Problem("Choose photos from your iCloud Photos folder.")
    elif renderer == "usage":
        if form.get("api_key") or previous.get("kind") == "openai" and form.get("use_api"):
            kind, interval = "openai", 300
            data = TypeAdapter(Name).validate_python(form.get("project") or "All projects")
        else:
            kind, interval = "webhook", 60
    elif renderer == "text":
        kind, interval = "json", 3600
        data = dump({"text": form.get("text", "")})
    else:
        kind, interval = "json", 3600
        data = dump(form.get("values", {}))
    if kind not in manifest.sources:
        raise Problem(
            "This module needs a different connector. Use a native module from the gallery."
        )
    source = Source(
        kind=kind,
        name=name,
        interval=interval,
        url=url,
        data=data,
        timezone=tz,
        recipe=manifest.recipe,
        token=(form.get("api_key") or previous.get("token", "")) if kind == "openai" else "",
    )
    payload = None
    if kind != "webhook":
        payload = sources.read(source)
        sources.validate(manifest, payload)
    key, hook = sources.save(store, source)
    with store.db(True) as db:
        if payload is not None:
            db.execute(
                "UPDATE sources SET payload=?,updated=?,checked=?,version=1 WHERE id=?",
                (store.seal(payload), now(), now(), key),
            )
        settings = json.loads(ext["settings"])
        if renderer == "usage":
            if kind == "openai":
                settings.update(title="API usage today", unit="tokens")
            else:
                settings.update(title="Codex usage", unit="of allowance")
        db.execute(
            "UPDATE extensions SET source=?,name=?,settings=? WHERE id=?",
            (key, name, dump(settings), id),
        )
        if old:
            db.execute(
                "DELETE FROM sources WHERE id=? AND NOT EXISTS(SELECT 1 FROM extensions WHERE source=?)",
                (old["id"], old["id"]),
            )
    return {"id": key, "hook": hook}


def install_native(store, key, form):
    manifest = native.manifest(key)
    source = native.make_source(key, form)
    payload = sources.read(source)
    sources.validate(manifest, payload)
    ts = now()
    with store.db(True) as db:
        current = db.execute(
            "SELECT id,source FROM extensions WHERE json_extract(manifest,'$.id')=?", (manifest.id,)
        ).fetchone()
        if current and form.get("id") != current["id"]:
            return current["id"]
        if not current and form.get("id"):
            raise Problem("This module has changed. Reload the library.")
        sid = uid()
        db.execute(
            "INSERT INTO sources(id,info,secret,payload,updated,checked,version) VALUES(?,?,?,?,?,?,1)",
            (
                sid,
                dump(sources.source_info(source)),
                store.seal(source.model_dump()),
                store.seal(payload),
                ts,
                ts,
            ),
        )
        if current:
            db.execute(
                "UPDATE extensions SET name=?,source=? WHERE id=?",
                (source.name, sid, current["id"]),
            )
            db.execute(
                "DELETE FROM sources WHERE id=? AND NOT EXISTS(SELECT 1 FROM extensions WHERE source=?)",
                (current["source"], current["source"]),
            )
            return current["id"]
        module = uid()
        db.execute(
            "INSERT INTO extensions VALUES(?,?,?,?,?)",
            (module, source.name, manifest.model_dump_json(), dump(manifest.settings), sid),
        )
        return module


def install(store, renderer):
    manifest = next((m for m in packages.GALLERY if m.renderer == renderer), None)
    if not manifest:
        raise Problem("Module unavailable.")
    key = uid()
    with store.db(True) as db:
        db.execute(
            "INSERT INTO extensions VALUES(?,?,?,?,NULL)",
            (key, manifest.name, manifest.model_dump_json(), dump(manifest.settings)),
        )
    return key


CACHE = {}


def catalog(query):
    from urllib.parse import urlencode

    query = query.strip()[:64]
    if query in CACHE and time.monotonic() - CACHE[query][0] < 900:
        return CACHE[query][1]
    try:
        url = "https://trmnl.com/recipes.json?" + urlencode(
            {"search": query, "per_page": 24, "sort-by": "install"}
        )
        payload = json.loads(packages.fetch(url))
        rows = []
        for item in payload["data"]:
            key = int(item["id"])
            rows.append(
                {
                    "id": key,
                    "name": str(item["name"])[:90],
                    "description": str(item.get("description") or "")[:350],
                    "repository": recipes.repository(item),
                    "adapter": native.ADAPTERS.get(key),
                    "image": gallery_image_key(item.get("screenshot_url")),
                }
            )
        if len(CACHE) > 20:
            CACHE.clear()
        CACHE[query] = (time.monotonic(), rows)
        return rows
    except (KeyError, ValueError, TypeError, Problem) as exc:
        raise Problem(
            "TRMNL catalogue unavailable. Try again later or import a GitHub module."
        ) from exc


def official_modules():
    key = "official-github"
    if key in CACHE and time.monotonic() - CACHE[key][0] < 3600:
        return CACHE[key][1]
    try:
        items = json.loads(
            packages.fetch("https://api.github.com/repos/usetrmnl/plugins/contents/lib")
        )
        result = []
        for item in items:
            if item["type"] != "dir":
                continue
            name = item["name"]
            if not name.replace("_", "").isalnum():
                continue
            native = {"google_calendar": "calendar", "rss_feed": "feed"}.get(name)
            adapter = name if name in ("weather", "hacker_news") else None
            result.append(
                {
                    "name": name.replace("_", " ").title(),
                    "url": "https://github.com/usetrmnl/plugins/tree/main/lib/" + name,
                    "native": native,
                    "adapter": adapter,
                }
            )
        CACHE[key] = (time.monotonic(), result)
        return result
    except (KeyError, ValueError, TypeError, Problem) as exc:
        raise Problem("The official GitHub catalogue is temporarily unavailable.") from exc


def gallery_image_key(url):
    if not isinstance(url, str):
        return None
    match = re.fullmatch(
        r"https://trmnl-public\.s3\.us-east-2\.amazonaws\.com/([a-zA-Z0-9_-]{8,128})", url
    )
    return match[1] if match else None


@lru_cache(maxsize=96)
def gallery_image(key):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{8,128}", key):
        raise Problem("Invalid preview.")
    raw = packages.fetch("https://trmnl-public.s3.us-east-2.amazonaws.com/" + key)
    try:
        with Image.open(BytesIO(raw)) as source:
            if source.width * source.height > 5000000 or source.format not in {
                "PNG",
                "JPEG",
                "WEBP",
            }:
                raise ValueError
            image = source.convert("L")
            image.thumbnail((480, 288))
            out = BytesIO()
            image.save(out, "PNG")
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise Problem("Preview unavailable.") from exc


def reset_usage(store, key):
    with store.db(True) as db:
        row = db.execute("SELECT source,manifest FROM extensions WHERE id=?", (key,)).fetchone()
        if not row or Manifest.model_validate_json(row["manifest"]).renderer != "usage":
            raise Problem("Select a token usage module.")
        db.execute("UPDATE extensions SET source=NULL WHERE id=?", (key,))
        db.execute(
            "DELETE FROM sources WHERE id=? AND NOT EXISTS(SELECT 1 FROM extensions WHERE source=?)",
            (row["source"], row["source"]),
        )
