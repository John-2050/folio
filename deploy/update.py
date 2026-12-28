"""Host worker. The application has no Docker socket or access to the host script."""

import json
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

ROOT = Path("/srv/folio")
CONTROL = ROOT / "control"
COMPOSE = ["docker", "compose", "-p", "folio"]
IMAGE = "folio:local"


def run(*args):
    return subprocess.run(
        args, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=600
    ).stdout.strip()


def message(text):
    temp = ROOT / "status.tmp"
    temp.write_text(text)
    temp.chmod(0o644)
    temp.replace(CONTROL / "status.txt")


def read_request():
    request = ROOT / "update-request.json"
    (CONTROL / "request.json").replace(request)
    try:
        if not stat.S_ISREG(request.lstat().st_mode) or request.stat().st_size > 512:
            raise ValueError
        data = json.loads(request.read_text())
        url, branch = data["repo"], data["branch"]
        if not re.fullmatch(
            r"https://github\.com/[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}", url
        ) or url.endswith(("/.", "/..")):
            raise ValueError
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,100}", branch) or ".." in branch:
            raise ValueError
        return url, branch
    finally:
        request.unlink(missing_ok=True)


def update():
    message("Updating")
    try:
        url, branch = read_request()
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            stage = Path(folder)
            os.chown(stage, 65534, 65534)
            checkout = stage / "source"
            git = [
                "setpriv",
                "--reuid=65534",
                "--regid=65534",
                "--clear-groups",
                "env",
                "HOME=" + folder,
                "GIT_TERMINAL_PROMPT=0",
                "git",
            ]
            run(
                *git,
                "clone",
                "--depth",
                "1",
                "--single-branch",
                "--branch",
                branch,
                "--",
                url,
                str(checkout),
            )
            commit = run(*git, "-C", str(checkout), "rev-parse", "HEAD")
            candidate = "folio:" + commit
            run("docker", "build", "--tag", candidate, str(checkout))
            previous = run("docker", "image", "inspect", IMAGE, "--format", "{{.Id}}")
            run("docker", "tag", previous, "folio:previous")
            run("docker", "tag", candidate, IMAGE)
            try:
                run(
                    *COMPOSE,
                    "up",
                    "-d",
                    "--no-build",
                    "--force-recreate",
                    "--wait",
                    "--wait-timeout",
                    "90",
                )
            except (OSError, subprocess.SubprocessError):
                run("docker", "tag", previous, IMAGE)
                run(
                    *COMPOSE,
                    "up",
                    "-d",
                    "--no-build",
                    "--force-recreate",
                    "--wait",
                    "--wait-timeout",
                    "90",
                )
                message("Health check failed. Restored the previous image.")
                return
            message("Updated to " + commit[:12])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        message("Update failed. Check the GitHub repository, branch and Docker host.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    update()
