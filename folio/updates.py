"""The host-side updater only receives a validated GitHub target, never commands."""

import json
import os
import re
from pathlib import Path

from .models import Problem
from .storage import uid


def target(data):
    repo = data.get("repo", "").strip().rstrip("/")
    branch = data.get("branch", "main").strip()
    if not re.fullmatch(
        r"https://github\.com/[a-zA-Z0-9-]{1,39}/[a-zA-Z0-9_.-]{1,100}", repo
    ) or repo.endswith(("/.", "/..")):
        raise Problem(
            "Use a public GitHub repository URL, including the owner and repository name."
        )
    if (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,100}", branch)
        or ".." in branch
        or "//" in branch
        or branch.endswith(("/", ".", ".lock"))
    ):
        raise Problem("Check the Git branch name.")
    return {"repo": repo, "branch": branch}


def directory():
    root = os.getenv("FOLIO_UPDATE_DIR")
    return Path(root) if root else None


def status():
    root = directory()
    if not root:
        return {
            "repo": "",
            "branch": "main",
            "status": "The updater is available on the Docker host.",
        }
    config = root / "target.json"
    result = root / "status.txt"
    data = json.loads(config.read_text()) if config.is_file() else {"repo": "", "branch": "main"}
    data["status"] = (
        "Queued"
        if (root / "request.json").exists()
        else result.read_text().strip()
        if result.is_file()
        else "Ready"
        if config.is_file()
        else "Set a GitHub repository to enable updates."
    )
    return data


def write(name, data):
    root = directory()
    if not root or not root.is_dir():
        raise Problem("Install the host updater to enable Docker updates.")
    temp = root / uid()
    temp.write_text(json.dumps(data))
    temp.replace(root / name)


def configure(data):
    write("target.json", target(data))


def request_update():
    info = status()
    if not info["repo"]:
        raise Problem("Configure your GitHub repository first.")
    if info["status"] in ("Queued", "Updating"):
        raise Problem("An update is already running.")
    write("request.json", target(info))
