"""Folio prompt connector, using the local ChatGPT sign-in of Codex CLI."""

import getpass
import json
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["draft"],
    "properties": {"draft": {"type": "string", "description": "The JSON-encoded Folio draft."}},
}
MODULE = """Return a single JSON object defining a Folio e-paper module. Use a descriptive name and exactly one of these structures.
{"name":"Welcome","renderer":"text","message":"Hello"}
{"name":"Status","renderer":"values","values":{"Temperature":"20 C","Humidity":"65%"}}
{"name":"Headlines","renderer":"feed","recipe":{"endpoint":"https://example.org/data.json","path":"items","columns":["title"]},"examples":["Example title"]}
Use simple keys for figures. A feed must use a real, public, HTTPS JSON endpoint with no query or credentials. No private network access. For a home assistant request use {"name":"Home Assistant","renderer":"home"}.
"""
SCREEN = """Return a JSON layout with name, width, height and modules. Modules are objects with extension (one of the installed IDs), x, y, w and h in pixels. Fit inside a supported screen size, avoid overlap, and select from the supplied module list. Do not invent IDs."""


def generate(job):
    prompt = (
        (MODULE if job["kind"] == "module" else SCREEN)
        + "\nUse only the supplied text. Do not use tools, execute commands, access files or fetch data. Return the draft as a JSON string in the draft field.\n"
        + json.dumps(job)
    )
    with tempfile.TemporaryDirectory() as temp:
        schema = Path(temp) / "schema.json"
        schema.write_text(json.dumps(SCHEMA))
        command = [
            shutil.which("codex") or "codex",
            "exec",
            "--ignore-user-config",
            "--no-subagents",
            "--no-read-memories",
            "--web-search",
            "disabled",
            "--ephemeral",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--output-schema",
            str(schema),
            "-",
        ]
        result = subprocess.run(
            command, cwd=temp, input=prompt.encode(), capture_output=True, timeout=175, check=True
        )
        return json.loads(json.loads(result.stdout)["draft"])


def run(address, token):
    parts = urlsplit(address)
    if (
        parts.scheme not in ("http", "https")
        or parts.path != "/assistant"
        or parts.username
        or parts.query
        or parts.fragment
    ):
        raise ValueError("Use the Folio assistant URL.")
    reply = {}
    while True:
        req = urllib.request.Request(
            address,
            data=json.dumps(reply).encode(),
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                job = json.load(response)["job"]
        except HTTPError as error:
            if error.code in (401, 403):
                return
            if error.code == 409:
                reply = {}
            time.sleep(5)
            continue
        except (URLError, OSError):
            time.sleep(10)
            continue
        reply = {}
        if not job:
            time.sleep(5)
            continue
        reply["id"] = job["id"]
        try:
            reply["result"] = generate(job)
        except (subprocess.SubprocessError, ValueError, KeyError, TypeError, OSError):
            reply["failed"] = True


if __name__ == "__main__":
    run(input("Folio assistant URL: ").strip(), getpass.getpass("Connector key: ").strip())
