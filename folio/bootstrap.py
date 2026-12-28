"""Create local first-run credentials when none were supplied."""

import json
import os
import secrets
import sys
from pathlib import Path

from cryptography.fernet import Fernet


def credentials(data_dir):
    """Persist a key and initial password without replacing an existing installation."""
    supplied_key = os.getenv("FOLIO_KEY", "")
    supplied_password = os.getenv("FOLIO_PASSWORD", "")
    if supplied_key or supplied_password:
        if not supplied_key or not supplied_password:
            raise RuntimeError("Set both FOLIO_KEY and FOLIO_PASSWORD, or neither.")
        return {"key": supplied_key, "password": supplied_password}

    directory = Path(data_dir)
    path = directory / "credentials.json"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        if (directory / "folio.db").exists():
            raise RuntimeError(
                "Existing database found. Supply its original FOLIO_KEY and FOLIO_PASSWORD."
            )
        result = {"key": Fernet.generate_key().decode(), "password": secrets.token_urlsafe(32)}
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                json.dump(result, file)
            return result
    result = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(result, dict) or not result.get("key") or not result.get("password"):
        raise RuntimeError("Local Folio credentials are invalid. Restore them from a backup.")
    return result


def main():
    directory = os.getenv("FOLIO_DATA", "data")
    if sys.argv[1:] == ["--show-password"]:
        path = Path(directory) / "credentials.json"
        if path.is_file():
            print(json.loads(path.read_text(encoding="utf-8"))["password"])
        elif os.getenv("FOLIO_PASSWORD"):
            print(os.environ["FOLIO_PASSWORD"])
        else:
            raise SystemExit("No initial password found. Start Folio first.")
        return
    if sys.argv[1:]:
        raise SystemExit("Usage: python -m folio.bootstrap [--show-password]")
    result = credentials(directory)
    os.environ["FOLIO_KEY"] = result["key"]
    os.environ["FOLIO_PASSWORD"] = result["password"]
    os.environ.setdefault("FOLIO_URL", "http://127.0.0.1:8080")
    from .app import main as serve

    serve()


if __name__ == "__main__":
    main()
