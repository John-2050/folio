import base64
import os
import secrets
from pathlib import Path

if __name__ == "__main__":
    env = Path(".env.example").read_text()
    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    env = env.replace("FOLIO_KEY=", "FOLIO_KEY=" + key).replace(
        "FOLIO_PASSWORD=", "FOLIO_PASSWORD=" + secrets.token_urlsafe(32)
    )
    with open(".env", "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
        file.write(env)
    print("Created .env. Read the password locally and set your LAN address before pairing.")
