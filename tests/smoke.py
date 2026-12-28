"""Run against a disposable, loopback-only Compose instance."""

import base64
import json
import time
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import HTTPCookieProcessor, Request, build_opener


def main():
    env = dict(
        line.split("=", 1)
        for line in Path(".env").read_text().splitlines()
        if line.startswith("FOLIO_")
    )
    base = env["FOLIO_URL"]
    assert base == "http://127.0.0.1:2310"
    opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def call(path, data=None, headers=None):
        req = Request(
            base + path,
            headers={"Content-Type": "application/json", "X-Folio": "1", **(headers or {})},
            data=json.dumps(data).encode() if data is not None else None,
        )
        with opener.open(req, timeout=10) as res:
            return res.read() if path.endswith(".png") else json.load(res)

    for _ in range(20):
        try:
            if call("/health")["status"] == "ok":
                break
        except OSError:
            time.sleep(1)
    assert call("/admin/login", {"password": env["FOLIO_PASSWORD"]})["ok"]
    state = call("/admin/state")
    assert not state["devices"]
    device = call("/admin/device", {"name": "Test", "mac": "02:00:00:00:00:01"})["id"]
    token = call("/api/setup", headers={"ID": "02:00:00:00:00:01", "Model": "og"})["api_key"]
    source = call("/admin/sources/new", {"kind": "sample", "name": "Demo"})["id"]
    call("/admin/refresh/" + source, {})
    modules = []
    for i in range(2):
        manifest = state["gallery"][i]
        ticket = call("/admin/review", {"manifest": manifest})["ticket"]
        ext = call(
            "/admin/install", {"ticket": ticket, "name": manifest["name"], "source": source}
        )["id"]
        modules.append(
            {"extension": ext, "x": i * 496, "y": 0, "w": 496 if not i else 304, "h": 480}
        )
    preview = call("/admin/preview", {"name": "Smoke", "modules": modules})
    assert not preview["warnings"], preview["warnings"]
    call(
        "/admin/publish", {"ticket": preview["ticket"], "devices": [device], "playlist": "Morning"}
    )
    result = call("/api/display", headers={"Access-Token": token})
    image = call(result["image_url"].removeprefix(base))
    assert image == base64.b64decode(preview["image"])
    assert call("/admin/state")["devices"][0]["online"]
    print("HTTP smoke passed: pairing, two modules, playlist, byte-identical PNG and telemetry.")


if __name__ == "__main__":
    main()
