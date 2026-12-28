"""Generate a short-lived, single-use local login code on the server console."""

import argparse
import hashlib
import os
import secrets
from pathlib import Path

from werkzeug.security import generate_password_hash

from .models import Problem
from .storage import Store, now


def digest(code):
    return hashlib.sha256(code.strip().encode()).hexdigest()


def issue(store, username):
    token = secrets.token_urlsafe(32)
    with store.db(True) as db:
        if username.lower() == "admin":
            account = "admin"
        else:
            row = db.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
            if not row:
                raise Problem("Unknown local user.")
            account = row[0]
        db.execute(
            "INSERT OR REPLACE INTO recovery VALUES(?,?,?)", (account, digest(token), now() + 900)
        )
    return token


def redeem(store, code, password):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise Problem("Use 12 to 128 characters for your new password.")
    with store.db(True) as db:
        row = db.execute(
            "DELETE FROM recovery WHERE code=? AND expires>? RETURNING account",
            (digest(code), now()),
        ).fetchone()
        if not row:
            raise Problem("Invalid or expired recovery code. Generate a new code on the server.")
        hashed = generate_password_hash(password)
        if row[0] == "admin":
            db.execute(
                "INSERT OR REPLACE INTO auth_settings VALUES('admin',?)", (store.seal(hashed),)
            )
        elif not db.execute("UPDATE users SET password=? WHERE id=?", (hashed, row[0])).rowcount:
            raise Problem("This account is unavailable.")


if __name__ == "__main__":
    from .bootstrap import credentials

    parser = argparse.ArgumentParser()
    parser.add_argument("username")
    args = parser.parse_args()
    directory = os.getenv("FOLIO_DATA", "data")
    key = os.getenv("FOLIO_KEY") or credentials(directory)["key"]
    store = Store(Path(directory) / "folio.db", key)
    print("Single-use recovery code (15 minutes):", issue(store, args.username))
