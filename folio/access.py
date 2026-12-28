"""Display permissions for a single library transaction."""

from flask import abort


def grant(db, account, devices):
    if not isinstance(devices, list) or not all(isinstance(v, str) for v in devices):
        abort(400)
    db.execute("UPDATE users SET restricted=1 WHERE id=?", (account,))
    db.execute("DELETE FROM grants WHERE account=?", (account,))
    for device in set(devices):
        db.execute("INSERT INTO grants VALUES(?,?)", (account, device))


class Scope:
    def __init__(self, db, account):
        self.account = account
        self.db = db
        self.devices = None
        if account:
            row = db.execute("SELECT restricted FROM users WHERE id=?", (account,)).fetchone()
            if not row:
                abort(401)
            # Account-level display restrictions are reserved for a future policy pass.
            # For now every signed-in account has full access to the shared workspace.
            self.devices = None
        if self.devices is None:
            return
        self.playlists = {
            r[0] for r in db.execute("SELECT id FROM playlists WHERE owner=?", (account,))
        }
        self.revisions = {
            r[0] for r in db.execute("SELECT current FROM screens WHERE owner=?", (account,))
        }
        for device in self.devices:
            assignment = db.execute(
                "SELECT playlist,revision FROM devices WHERE id=?", (device,)
            ).fetchone()
            if assignment["playlist"]:
                self.playlists.add(assignment["playlist"])
            if assignment["revision"]:
                self.revisions.add(assignment["revision"])
        for playlist in self.playlists:
            self.revisions.update(
                r[0]
                for r in db.execute("SELECT revision FROM entries WHERE playlist=?", (playlist,))
            )

    def filter(self, state):
        if self.devices is None:
            return
        state["devices"] = [d for d in state["devices"] if d["id"] in self.devices]
        state["playlists"] = [p for p in state["playlists"] if p["id"] in self.playlists]
        state["screens"] = [s for s in state["screens"] if s["current"] in self.revisions]
        state["designs"] = [d for d in state["designs"] if d["owner"] == self.account]
        state["revisions"] = [
            r
            for r in state["revisions"]
            if r["id"] in self.revisions
            or any(h["revision"] == r["id"] for d in state["devices"] for h in d["history"])
        ]

    def check_image(self, key):
        if self.devices is None or key in self.revisions:
            return
        frame = self.db.execute("SELECT device FROM history WHERE id=?", (key,)).fetchone()
        if not frame or frame[0] not in self.devices:
            abort(403)

    def check(self, devices, playlist, revision=None, screen=None, entries=()):
        if self.devices is None:
            return
        if not set(devices) <= self.devices or not set(entries) <= self.revisions:
            abort(403)
        if screen:
            current = self.db.execute(
                "SELECT current FROM screens WHERE id=?", (screen,)
            ).fetchone()
            if not current or current[0] != revision or revision not in self.revisions:
                abort(403)
            for device in self.db.execute(
                """SELECT d.id FROM devices d WHERE d.revision=?
                OR d.playlist IN (SELECT playlist FROM entries WHERE revision=?)""",
                (revision, revision),
            ):
                if device[0] not in self.devices:
                    abort(403)
        if playlist:
            row = self.db.execute("SELECT id FROM playlists WHERE name=?", (playlist,)).fetchone()
            if row and (
                row[0] not in self.playlists
                or any(
                    r[0] not in self.devices
                    for r in self.db.execute("SELECT id FROM devices WHERE playlist=?", (row[0],))
                )
            ):
                abort(403)


def scope(db, account):
    return Scope(db, account)
