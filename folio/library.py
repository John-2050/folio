import json
from time import perf_counter

from . import access, sources
from .models import Manifest, Problem, Source
from .render import render
from .sources import mapped, validate
from .storage import dump, now, uid


def ticket(db, key, kind):
    row = db.execute(
        "SELECT * FROM tickets WHERE id=? AND kind=? AND created>=?", (key, kind, now() - 1800)
    ).fetchone()
    if not row:
        raise Problem("Review expired. Generate a new preview or inspect the package again.")
    return row


def install(store, form, initial=None, draft=None):
    source = initial
    if not form.source:
        with store.db() as db:
            candidate = Manifest.model_validate_json(ticket(db, form.ticket, "package")["data"])
        if candidate.recipe:
            source = Source(kind="recipe", name=form.name, interval=3600, recipe=candidate.recipe)
        if source:
            payload = sources.read(source)
            validate(candidate, payload)
    with store.db(True) as db:
        manifest = Manifest.model_validate_json(ticket(db, form.ticket, "package")["data"])
        if set(form.settings) - set(manifest.settings):
            raise Problem("Choose a declared setting.")
        if form.source:
            source = db.execute("SELECT * FROM sources WHERE id=?", (form.source,)).fetchone()
            if not source or json.loads(source["info"])["kind"] not in manifest.sources:
                raise Problem("Choose a compatible source.")
            if source["payload"] and not source["error"]:
                validate(
                    manifest,
                    mapped(store.open(source["payload"]), json.loads(source["info"])["mapping"]),
                )
        source_id = form.source
        if not form.source and source:
            source_id = uid()
            ts = now()
            db.execute(
                "INSERT INTO sources(id,info,secret,payload,updated,checked,version) VALUES(?,?,?,?,?,?,1)",
                (
                    source_id,
                    dump(sources.source_info(source)),
                    store.seal(source.model_dump()),
                    store.seal(payload),
                    ts,
                    ts,
                ),
            )
        key = uid()
        db.execute(
            "INSERT INTO extensions VALUES(?,?,?,?,?)",
            (
                key,
                form.name,
                manifest.model_dump_json(),
                dump({**manifest.settings, **form.settings}),
                source_id,
            ),
        )
        db.execute("DELETE FROM tickets WHERE id=?", (form.ticket,))
        if draft and not db.execute("DELETE FROM agent_modules WHERE id=?", (draft,)).rowcount:
            raise Problem("This draft has already been installed or discarded.")
    return key


def snapshots(store, db, layout, previous=None, device=None):
    result = {}
    for m in layout.modules:
        if m.extension in result:
            continue
        row = db.execute(
            """SELECT e.*,s.info,s.error,s.version,s.payload FROM extensions e
             LEFT JOIN sources s ON e.source=s.id WHERE e.id=?""",
            (m.extension,),
        ).fetchone()
        if not row:
            raise Problem("This extension is missing. Replace the module.")
        info = json.loads(row["info"] or "{}")
        error = row["error"]
        data = None
        if not row["payload"]:
            error = error or "Connect and refresh a source before publishing."
        elif not error:
            try:
                data = mapped(store.open(row["payload"]), info["mapping"])
            except Problem as exc:
                error = str(exc)
        result[m.extension] = {
            "name": row["name"],
            "manifest": json.loads(row["manifest"]),
            "settings": json.loads(row["settings"]),
            "width": layout.width,
            "height": layout.height,
            "data": data,
            "error": error,
            "timezone": info.get("timezone", "UTC"),
            "version": row["version"],
            "source": row["source"],
        }
        if json.loads(row["manifest"]).get("id") == "folio.native-upcoming" and device:
            playlist = device["playlist"]
            entries = (
                [
                    r[0]
                    for r in db.execute(
                        "SELECT revision FROM entries WHERE playlist=? ORDER BY position",
                        (playlist,),
                    )
                ]
                if playlist
                else []
            )
            if entries:
                next_id = entries[(device["cursor"] + 1) % len(entries)]
                name = db.execute(
                    "SELECT s.name FROM revisions r JOIN screens s ON s.id=r.screen WHERE r.id=?",
                    (next_id,),
                ).fetchone()
                title = name[0] if name else "Next screen"
                interval = 300
                try:
                    interval = max(60, int(json.loads(device["config"]).get("interval", 300)))
                except (TypeError, ValueError, json.JSONDecodeError):
                    pass
                minutes = max(1, round(interval / 60))
                result[m.extension]["data"] = {
                    "text": f"NEXT DISPLAY\n{title}\nIN ABOUT {minutes} MIN"
                }
    if previous:
        for m in layout.modules:
            if m.refresh == "publish":
                result[m.extension]["frozen"] = previous[m.extension]
    return result


def preview(store, layout, live=False, account=None):
    with store.db() as db:
        values = snapshots(store, db, layout)
    start = perf_counter()
    image, warnings = render(layout, values, now())
    duration = round((perf_counter() - start) * 1000)
    invalid = (
        not layout.modules
        or any(v["error"] for v in values.values())
        or any(w["blocked"] for w in warnings)
    )
    data = {
        "layout": layout.model_dump(),
        "duration": duration,
        "warnings": warnings,
        "invalid": invalid,
        "versions": {k: [v["source"], v["version"]] for k, v in values.items()},
    }
    if not live:
        data["account"] = account
        data["ticket"] = store.ticket("render", data, image, store.seal(values))
    return image, data


def assign(db, devices, playlist=None, revision=None):
    revisions = (
        [revision]
        if revision
        else [
            r[0] for r in db.execute("SELECT revision FROM entries WHERE playlist=?", (playlist,))
        ]
    )
    for key in devices:
        device = db.execute("SELECT config FROM devices WHERE id=?", (key,)).fetchone()
        if not device:
            raise Problem("Display not found.")
        config = json.loads(device[0])
        for rev in revisions:
            layout = db.execute("SELECT layout FROM revisions WHERE id=?", (rev,)).fetchone()
            if not layout:
                raise Problem("Screen revision missing.")
            size = json.loads(layout[0])
            if (size["width"], size["height"]) != (config["width"], config["height"]):
                raise Problem("Every screen must match the selected display resolution.")
        db.execute(
            "UPDATE devices SET playlist=?,revision=?,cursor=0,pending='publish' WHERE id=?",
            (playlist, revision, key),
        )


def save_list(db, name, revisions, devices, new_revision=None, account=None):
    key = uid()
    db.execute("INSERT OR IGNORE INTO playlists(id,name,owner) VALUES(?,?,?)", (key, name, account))
    key = db.execute("SELECT id FROM playlists WHERE name=?", (name,)).fetchone()[0]
    db.execute("DELETE FROM entries WHERE playlist=?", (key,))
    for i, revision in enumerate(revisions):
        if not db.execute("SELECT 1 FROM revisions WHERE id=?", (revision,)).fetchone():
            raise Problem("Unknown screen revision.")
        db.execute("INSERT INTO entries VALUES(?,?,?)", (key, i, revision))
    existing = [r[0] for r in db.execute("SELECT id FROM devices WHERE playlist=?", (key,))]
    if new_revision is None:
        for device in set(existing) - set(devices):
            db.execute(
                "UPDATE devices SET playlist=NULL,cursor=0,pending=NULL WHERE id=?", (device,)
            )
    assign(db, set(existing + devices) if new_revision else devices, playlist=key)
    if new_revision:
        db.execute(
            "UPDATE devices SET cursor=? WHERE playlist=?", (revisions.index(new_revision), key)
        )
    return key


def check_target(db, form):
    target = form.target
    device = db.execute(
        "SELECT playlist,revision FROM devices WHERE id=?", (target.device,)
    ).fetchone()
    if (
        not device
        or list(device) != [target.playlist, target.revision]
        or form.devices != [target.device]
    ):
        raise Problem("This display has changed. Reopen the screen before publishing.")
    if form.new_playlist and (
        target.playlist or form.playlist or form.replace or not target.revision
    ):
        raise Problem("Select a directly assigned screen to start a new playlist.")
    if target.playlist:
        name = db.execute("SELECT name FROM playlists WHERE id=?", (target.playlist,)).fetchone()[0]
        entries = [
            r[0]
            for r in db.execute(
                "SELECT revision FROM entries WHERE playlist=? ORDER BY position",
                (target.playlist,),
            )
        ]
        displays = [
            r[0] for r in db.execute("SELECT id FROM devices WHERE playlist=?", (target.playlist,))
        ]
        if (
            name != form.playlist
            or entries != target.entries
            or set(displays) != set(target.displays)
        ):
            raise Problem("The playlist or its displays have changed. Review the assignment again.")
        if form.replace and form.replace not in entries:
            raise Problem("Choose a screen in this playlist.")
    elif form.playlist or form.replace:
        raise Problem("The display is not using a playlist.")


def publish(store, form, account=None):
    with store.db(True) as db:
        row = ticket(db, form.ticket, "render")
        data = json.loads(row["data"])
        if data.get("account") != account:
            raise Problem("Preview this screen from your own account.")
        access.scope(db, account).check(form.devices, form.playlist, form.base, form.screen)
        if form.target:
            check_target(db, form)
        elif form.new_playlist:
            raise Problem("Select a display for this new playlist.")
        elif form.replace:
            raise Problem("Select a display before replacing a screen.")
        if data["invalid"]:
            raise Problem("Fix the missing or incompatible data and preview again.")
        if data["warnings"] and not form.acknowledge:
            raise Problem("Review the rendering warnings before publishing.")
        for key, version in data["versions"].items():
            current = db.execute(
                "SELECT e.source,s.version FROM extensions e LEFT JOIN sources s ON e.source=s.id WHERE e.id=?",
                (key,),
            ).fetchone()
            if not current or list(current) != version:
                raise Problem("Source data has changed. Preview the new image before publishing.")
        screen = form.screen or uid()
        rev = uid()
        name = data["layout"]["name"]
        if form.screen:
            if not db.execute(
                "UPDATE screens SET name=?,current=? WHERE id=? AND current=?",
                (name, rev, screen, form.base),
            ).rowcount:
                raise Problem("This screen has a newer revision. Reopen it or publish a duplicate.")
        else:
            db.execute(
                "INSERT INTO screens(id,name,current,owner) VALUES(?,?,?,?)",
                (screen, name, rev, account),
            )
        db.execute(
            "INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?)",
            (
                rev,
                screen,
                dump(data["layout"]),
                row["image"],
                dump(data["warnings"]),
                now(),
                data["duration"],
                row["snapshots"],
            ),
        )
        if form.new_playlist:
            if db.execute("SELECT 1 FROM playlists WHERE name=?", (form.new_playlist,)).fetchone():
                raise Problem("This playlist name is already in use. Choose a different name.")
            save_list(
                db, form.new_playlist, [form.target.revision, rev], form.devices, rev, account
            )
        elif form.playlist:
            entries = [
                r[0]
                for r in db.execute(
                    "SELECT revision FROM entries JOIN playlists ON playlists.id=entries.playlist WHERE name=? ORDER BY position",
                    (form.playlist,),
                )
            ]
            if form.replace:
                entries[entries.index(form.replace)] = rev
            else:
                entries = [rev if r == form.base else r for r in entries]
            if rev not in entries:
                entries.append(rev)
            save_list(db, form.playlist, entries, form.devices, rev, account)
        else:
            assign(db, form.devices, revision=rev)
        db.execute("DELETE FROM tickets WHERE id=?", (form.ticket,))
    return {"screen": screen, "revision": rev}


def state(store, account=None):
    with store.db() as db:
        sources = [
            {
                **json.loads(r["info"]),
                "id": r["id"],
                "updated": r["updated"],
                "checked": r["checked"],
                "error": r["error"],
                "fields": list(json.loads(r["info"])["mapping"]),
            }
            for r in db.execute("SELECT id,info,updated,checked,error FROM sources")
        ]
        extensions = [
            {
                **dict(r),
                "manifest": json.loads(r["manifest"]),
                "settings": json.loads(r["settings"]),
            }
            for r in db.execute("SELECT * FROM extensions")
        ]
        screens = [
            {**dict(r), "layout": json.loads(r["layout"])}
            for r in db.execute(
                "SELECT s.*,r.layout,r.created FROM screens s JOIN revisions r ON r.id=s.current"
            )
        ]
        designs = [
            {**dict(r), "layout": json.loads(r["layout"])}
            for r in db.execute("SELECT * FROM designs ORDER BY rowid DESC")
        ]
        playlists = [
            {
                **dict(r),
                "revisions": [
                    i[0]
                    for i in db.execute(
                        "SELECT revision FROM entries WHERE playlist=? ORDER BY position",
                        (r["id"],),
                    )
                ],
            }
            for r in db.execute("SELECT * FROM playlists")
        ]
        devices = []
        for r in db.execute("SELECT * FROM devices"):
            device = {
                **json.loads(r["config"]),
                **json.loads(r["telemetry"] or "{}"),
                "id": r["id"],
                "paired": bool(r["token_hash"]),
            }
            for k in ("seen", "result", "pending", "last_frame", "playlist", "revision", "pairing"):
                device[k] = r[k]
            from .devices import estimated_charge, interval

            if device.get("battery") is None and "OG" in device["model"].upper():
                device["estimated_battery"] = estimated_charge(device.get("voltage"))

            active = db.execute(
                "SELECT revision FROM history WHERE id=?", (r["last_frame"],)
            ).fetchone()
            first = db.execute(
                "SELECT revision FROM entries WHERE playlist=? ORDER BY position LIMIT 1",
                (r["playlist"],),
            ).fetchone()
            device["effective"] = interval(
                db, device, active[0] if active else r["revision"] or (first[0] if first else None)
            )
            sequence = next((p["revisions"] for p in playlists if p["id"] == r["playlist"]), [])
            device["cursor"] = r["cursor"]
            device["next_revision"] = (
                sequence[r["cursor"] % len(sequence)] if sequence else r["revision"]
            )
            if r["pending"] == "test":
                device["next_revision"] = None
            elif r["pending"] and len(r["pending"]) == 32:
                queued = db.execute(
                    "SELECT revision,status FROM history WHERE id=? AND device=?",
                    (r["pending"], r["id"]),
                ).fetchone()
                if queued:
                    device["next_revision"] = queued["revision"]
                    device["queued_frame"] = r["pending"]
                    device["refresh_queued"] = queued["status"] == "queued"
            served = device.get("served_interval", device["effective"])
            device["wake"] = r["seen"] + served if r["seen"] else None
            device["online"] = bool(r["seen"] and now() - r["seen"] <= served * 2 + 60)
            device["history"] = [
                dict(i)
                for i in db.execute(
                    "SELECT id,revision,status,detail,created,duration,length(image) AS bytes,fetched FROM history WHERE device=? ORDER BY rowid DESC LIMIT 50",
                    (r["id"],),
                )
            ]
            devices.append(device)
        for playlist in playlists:
            playlist["displays"] = [d["id"] for d in devices if d["playlist"] == playlist["id"]]
        state = {
            "revisions": [
                dict(r)
                for r in db.execute(
                    "SELECT r.id,r.screen,json_extract(r.layout,'$.name') AS name,r.created FROM revisions r"
                )
            ],
            "sources": sources,
            "extensions": extensions,
            "screens": screens,
            "designs": designs,
            "playlists": playlists,
            "devices": devices,
        }
        access.scope(db, account).filter(state)
        for rev in state["revisions"]:
            rev["automatic"] = interval(db, {"automatic": True}, rev["id"])
        return state
