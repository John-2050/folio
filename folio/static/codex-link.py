"""Run on the computer signed in to Codex. Only usage percentages leave this computer."""

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit


class LinkError(Exception):
    pass


def executable():
    command = shutil.which("codex")
    if command:
        return command
    if sys.platform == "win32":
        root = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WindowsApps"
        try:
            clients = sorted(root.glob("OpenAI.Codex_*/app/resources/codex.exe"), reverse=True)
            if clients:
                return str(clients[0])
        except OSError:
            pass
    raise LinkError("Codex CLI not found. Open a terminal where codex --version works.")


def usage():
    with subprocess.Popen(
        [executable(), "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf8",
    ) as process:

        def send(method, ident=None, params=None):
            req = {"method": method, "params": params or {}}
            if ident is not None:
                req["id"] = ident
            process.stdin.write(json.dumps(req) + "\n")
            process.stdin.flush()
            if ident is not None:
                for line in process.stdout:
                    msg = json.loads(line)
                    if msg.get("id") == ident:
                        if "error" in msg:
                            raise LinkError(
                                "Codex rejected "
                                + method
                                + ". Check the CLI version and sign in with ChatGPT."
                            )
                        return msg["result"]
                raise RuntimeError("Codex disconnected")

        try:
            send("initialize", 1, {"clientInfo": {"name": "folio", "version": "1.0"}})
            send("initialized")
            result = send("account/rateLimits/read", 2)
            limits = (
                result.get("rateLimits")
                or (result.get("rateLimitsByLimitId") or {}).get("codex")
                or {}
            )
            primary = limits.get("primary") or limits.get("secondary")
            if not primary or "usedPercent" not in primary:
                raise LinkError(
                    "No allowance window available. Check that Codex is signed in with ChatGPT, not an API key."
                )
            return {
                "used": primary["usedPercent"],
                "limit": 100,
                "window": primary.get("windowDurationMins"),
            }
        finally:
            process.terminate()


def clean(value):
    return value.strip().strip('"').strip("'").strip()


def connect(address, key, values):
    parts = urlsplit(address)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or not parts.path.startswith("/hook/")
        or parts.query
        or parts.fragment
        or parts.username
    ):
        raise LinkError(
            "Paste the complete Connection URL from Folio, including /hook/ and its ID."
        )
    if not key:
        raise LinkError("The connection key is empty. Reset the connection to issue a new one.")
    req = urllib.request.Request(
        address,
        data=json.dumps(values).encode(),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            if res.status != 204:
                raise LinkError(
                    "The URL did not return a Folio webhook response. Check the port and path."
                )
    except HTTPError as exc:
        messages = {
            401: "The connection key was rejected. Reset the connection and use its new key and URL together.",
            404: "Webhook not found. Copy the new connection URL from Folio.",
            422: "Folio rejected the usage data. Check the module configuration.",
        }
        raise LinkError(
            messages.get(exc.code, f"Folio returned HTTP {exc.code}. Check the server and URL.")
        ) from None
    except (URLError, TimeoutError, OSError) as exc:
        raise LinkError(
            "Cannot reach Folio. Check the server address, port and local network."
        ) from exc


def main():
    parser = argparse.ArgumentParser(description="Send Codex allowance percentages to Folio.")
    parser.add_argument(
        "--check", action="store_true", help="Check local Codex without sending anything to Folio."
    )
    parser.add_argument("--once", action="store_true", help="Send one update and exit.")
    args = parser.parse_args()
    if not args.check:
        address = clean(input("Folio connection URL: "))
        key = clean(getpass.getpass("Connection key (hidden while typing): "))
    while True:
        try:
            try:
                values = usage()
            except (RuntimeError, OSError, KeyError, TypeError, ValueError) as exc:
                raise LinkError(
                    "Codex CLI did not return account usage. Check codex login status and update the CLI."
                ) from exc
            print("Codex usage read successfully.", flush=True)
            if args.check:
                return 0
            connect(address, key, values)
            print("Folio received the update.", time.strftime("%H:%M:%S"), flush=True)
            if args.once:
                return 0
        except LinkError as exc:
            print(str(exc), file=sys.stderr, flush=True)
            return 1
        time.sleep(60)


if __name__ == "__main__":
    raise SystemExit(main())
