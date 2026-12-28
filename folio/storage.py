import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet

SCHEMA = """
CREATE TABLE sources(id TEXT PRIMARY KEY, info TEXT NOT NULL, secret BLOB NOT NULL,
 payload BLOB, updated INTEGER, checked INTEGER, error TEXT, version INTEGER NOT NULL DEFAULT 0,
 hook_hash TEXT UNIQUE);
CREATE TABLE extensions(id TEXT PRIMARY KEY, name TEXT NOT NULL, manifest TEXT NOT NULL,
 settings TEXT NOT NULL, source TEXT REFERENCES sources(id));
CREATE TABLE designs(id TEXT PRIMARY KEY, name TEXT NOT NULL, layout TEXT NOT NULL, template INTEGER);
CREATE TABLE screens(id TEXT PRIMARY KEY, name TEXT NOT NULL, current TEXT);
CREATE TABLE revisions(id TEXT PRIMARY KEY, screen TEXT REFERENCES screens(id), layout TEXT,
 image BLOB, warnings TEXT, created INTEGER, duration INTEGER, snapshots BLOB);
CREATE TABLE playlists(id TEXT PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE entries(playlist TEXT REFERENCES playlists(id), position INTEGER, revision TEXT REFERENCES revisions(id),
 PRIMARY KEY(playlist,position));
CREATE TABLE devices(id TEXT PRIMARY KEY, config TEXT, mac TEXT UNIQUE, token_hash TEXT, pairing INTEGER,
 playlist TEXT REFERENCES playlists(id), revision TEXT REFERENCES revisions(id), cursor INTEGER DEFAULT 0,
 seen INTEGER, telemetry TEXT, pending TEXT, last_frame TEXT, result TEXT);
CREATE TABLE history(id TEXT PRIMARY KEY, device TEXT REFERENCES devices(id), revision TEXT REFERENCES revisions(id),
 created INTEGER, status TEXT, detail TEXT, duration INTEGER, image BLOB, fetched INTEGER);
CREATE INDEX recent ON history(device,created DESC);
CREATE TABLE tickets(id TEXT PRIMARY KEY, kind TEXT, created INTEGER, data TEXT, image BLOB, snapshots BLOB);
"""
MIGRATIONS = [
    SCHEMA,
    "CREATE INDEX revisions_by_screen ON revisions(screen,created DESC);",
    "CREATE TABLE users(id TEXT PRIMARY KEY, username TEXT UNIQUE COLLATE NOCASE, password TEXT NOT NULL, created INTEGER NOT NULL);",
    "CREATE TABLE agents(id TEXT PRIMARY KEY, name TEXT, token_hash TEXT UNIQUE, created INTEGER, used INTEGER);",
    "CREATE TABLE favorites(account TEXT, preset TEXT, PRIMARY KEY(account,preset));",
    """CREATE TABLE auth_settings(key TEXT PRIMARY KEY, value BLOB NOT NULL);
    CREATE TABLE recovery(account TEXT PRIMARY KEY, code TEXT UNIQUE, expires INTEGER);
    CREATE TABLE identities(account TEXT PRIMARY KEY, issuer TEXT, subject TEXT, UNIQUE(issuer,subject));
    CREATE TABLE login_flows(state TEXT PRIMARY KEY, info BLOB, expires INTEGER);""",
    """ALTER TABLE users ADD COLUMN restricted INTEGER DEFAULT 0;
    CREATE TABLE grants(account TEXT REFERENCES users(id) ON DELETE CASCADE, device TEXT REFERENCES devices(id), PRIMARY KEY(account, device));
    ALTER TABLE screens ADD COLUMN owner TEXT;
    ALTER TABLE playlists ADD COLUMN owner TEXT;
    ALTER TABLE designs ADD COLUMN owner TEXT;
    ALTER TABLE designs ADD COLUMN agent TEXT;""",
    """CREATE TABLE agent_modules(id TEXT PRIMARY KEY,agent TEXT,name TEXT,created INTEGER,spec TEXT);""",
    """CREATE TABLE prompt_workers(id TEXT PRIMARY KEY, token_hash TEXT UNIQUE, seen INTEGER);
    CREATE TABLE prompts(id TEXT PRIMARY KEY, kind TEXT, prompt TEXT, created INTEGER, status TEXT, worker TEXT, draft TEXT, message TEXT);""",
    """CREATE TABLE home_events(source TEXT PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE, stamp TEXT, detected INTEGER, frame TEXT, photo INTEGER);""",
    """CREATE TABLE feedback(id TEXT PRIMARY KEY, account TEXT, message TEXT NOT NULL, created INTEGER NOT NULL);""",
]


def uid():
    return uuid4().hex


def now():
    return int(time.time())


def dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Store:
    def __init__(self, path, key):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.cipher = Fernet(key)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise RuntimeError("Database requires a newer release.")
            for number, sql in enumerate(MIGRATIONS[version:], version + 1):
                for statement in sql.split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute(f"PRAGMA user_version={number}")
            row = db.execute("SELECT secret FROM sources LIMIT 1").fetchone()
            if row:
                self.open(row[0])

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.path, timeout=8)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def seal(self, value):
        return self.cipher.encrypt(dump(value).encode())

    def open(self, value):
        return json.loads(self.cipher.decrypt(value)) if value else None

    def ticket(self, kind, data, image=None, snapshots=None):
        key = uid()
        with self.db(True) as db:
            db.execute("DELETE FROM tickets WHERE created<?", (now() - 1800,))
            db.execute(
                "INSERT INTO tickets VALUES(?,?,?,?,?,?)",
                (key, kind, now(), dump(data), image, snapshots),
            )
        return key
