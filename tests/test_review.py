import os
import runpy
from pathlib import Path
from urllib.parse import urlsplit

from conftest import HEADERS, PASSWORD
from playwright.sync_api import expect, sync_playwright

from folio import packages
from folio.devices import estimated_charge


def test_battery():
    assert estimated_charge(3.83) == 69
    assert estimated_charge(4.2) == 100
    assert estimated_charge(3.0) == 0
    assert estimated_charge(0) is None


def test_connector_reset(client, live):
    script = runpy.run_path("folio/static/codex-link.py")
    module = client.post("/admin/module", json={"renderer": "usage"}, headers=HEADERS).json["id"]

    def configure():
        return client.post("/admin/module/" + module, headers=HEADERS, json={"name": "Usage"}).json

    first = configure()
    url = live + "/hook/" + first["id"]
    script["connect"](url, first["hook"], {"used": 22, "limit": 100})
    assert client.get("/admin/presets/" + module, headers=HEADERS).json["presets"][1]["image"]
    assert (
        client.post("/admin/module/" + module + "/reset", headers=HEADERS, json={}).status_code
        == 200
    )
    assert (
        client.post(
            urlsplit(url).path,
            headers={"Authorization": "Bearer " + first["hook"]},
            json={"used": 22, "limit": 100},
        ).status_code
        == 401
    )
    second = configure()
    assert first["hook"] != second["hook"]
    script["connect"](live + "/hook/" + second["id"], second["hook"], {"used": 32, "limit": 100})


def test_page_review(client, live, monkeypatch):
    from folio import integrations

    monkeypatch.setattr(integrations, "CACHE", {})

    def gallery_feed(url, *args, **kwargs):
        if "api.github.com" in url:
            return b'[{"type":"dir","name":"hacker_news"}]'
        if "trmnl.com/recipes.json" in url:
            return b'{"data":[{"id":11023,"name":"Simple Calendar"},{"id":181200,"name":"Weather Glance"},{"id":1,"name":"Demo","screenshot_url":"https://trmnl-public.s3.us-east-2.amazonaws.com/previewabc"}]}'
        if "geocoding-api.open-meteo.com" in url:
            return b'{"results":[{"name":"York","country":"United Kingdom","latitude":53.96,"longitude":-1.08}]}'
        if "api.open-meteo.com" in url:
            return b'{"current":{"time":"2026-12-15T09:00","temperature_2m":7},"daily":{"time":["2026-12-15"],"temperature_2m_min":[6],"temperature_2m_max":[9],"weather_code":[0]}}'
        if "hn.algolia.com" in url:
            return b'{"hits":[{"title":"A new project"}]}'
        return b'{"data":[]}'

    monkeypatch.setattr(packages, "fetch", gallery_feed)
    import base64

    monkeypatch.setattr(
        integrations,
        "gallery_image",
        lambda key: base64.b64decode(
            client.get("/admin/gallery-images", headers=HEADERS).json["usage"]
        ),
    )

    def post(path, body):
        res = client.post("/admin/" + path, headers=HEADERS, json=body)
        assert res.status_code == 200, res.json
        return res.json

    calendar = post("module", {"renderer": "calendar"})["id"]
    usage = post("module", {"renderer": "usage"})["id"]
    sample = post("sources/new", {"name": "Example", "kind": "sample"})["id"]
    post("refresh/" + sample, {})
    for module in (calendar, usage):
        post("connect", {"source": sample, "extension": module})
    device = post("device", {"name": "Desk", "mac": "AA:BB:CC:DD:EE:FF", "automatic": True})["id"]
    token = client.get("/api/setup", headers={"ID": "AA:BB:CC:DD:EE:FF"}).json["api_key"]
    layout = {
        "name": "Desk calendar",
        "modules": [
            {"x": 0, "y": 0, "w": 800, "h": 480, "extension": calendar, "view": "upcoming"}
        ],
    }
    ticket = post("preview", layout)["ticket"]
    post("publish", {"ticket": ticket, "playlist": "Morning", "devices": [device]})
    frame = client.get(
        "/api/display",
        headers={"Access-Token": token, "Battery-Voltage": "3.83", "FW-Version": "1.8.22"},
    ).json
    client.get(urlsplit(frame["image_url"]).path)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("FOLIO_CHROME") or None)
        page = browser.new_page(viewport={"width": 1360, "height": 900})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_default_timeout(5000)
        page.goto(live)
        expect(page.get_by_text("Welcome back")).to_be_visible()
        if os.getenv("FOLIO_SHOTS"):
            page.screenshot(path=Path(os.environ["FOLIO_SHOTS"]) / "review-login.png")
        for size in ({"width": 390, "height": 844}, {"width": 1360, "height": 900}):
            page.set_viewport_size(size)
            for selector in (".login-card", "#recover"):
                box = page.locator(selector).bounding_box()
                assert abs(box["x"] + box["width"] / 2 - size["width"] / 2) < 1
                if selector == ".login-card":
                    assert abs(box["y"] + box["height"] / 2 - size["height"] / 2) < 1
        page.get_by_text("Manual credentials").click()
        page.locator('[name="password"]').fill(PASSWORD)

        def click(label):
            page.get_by_role("button", name=label, exact=True).click()

        def tab(label):
            page.locator("nav").get_by_text(label, exact=True).click()

        def check(name):
            page.locator("main").wait_for()
            if os.getenv("FOLIO_SHOTS"):
                page.screenshot(path=Path(os.environ["FOLIO_SHOTS"]) / ("review-" + name + ".png"))
            assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), name

        click("Sign in")
        expect(page.locator(".device-link")).to_contain_text("~69%")
        page.locator(".upcoming img").evaluate("el=>el.decode()")
        expect(page.locator(".home-preset")).to_have_count(4)
        expect(page.locator("#displaySettings")).to_have_count(0)
        page.locator("#refreshTime select").select_option("5")
        click("Change time")
        expect(page.locator(".refresh-panel")).to_contain_text("5 min")
        click("Refresh now")
        expect(page.locator(".next-frame img")).to_be_visible()
        expect(page.locator(".refresh-panel")).to_contain_text("Fresh image ready")
        expect(page.locator(".home-side .refresh-panel")).to_be_visible()
        expect(page.locator(".queued-preview img")).to_be_visible()
        check("home")
        click("View queued image")
        expect(page.locator("dialog img")).to_be_visible()
        click("Close")
        page.locator(".home-preset").first.click()
        expect(page.get_by_text("Replace this screen")).to_be_visible()
        tab("Home")
        click("Change screen")
        expect(page.locator(".choice")).to_have_count(6)
        page.locator(".choice").last.get_by_text("☆ Favorite").click()
        expect(page.locator(".choice").first).to_contain_text("★ Saved")
        page.reload()
        expect(page.locator(".choice").first).to_contain_text("★ Saved")
        check("choices")
        click("Split screen")
        expect(page.locator(".quick-form select")).to_have_count(2)
        click("Preview screen")
        expect(page.get_by_text("Add to playlist")).to_be_visible()
        click("All presets")
        page.locator(".choice-image").first.click()
        expect(page.get_by_text("Replace this screen")).to_be_visible()
        click("Open Designer")
        expect(page.locator("#render[src]")).to_be_visible()
        check("designer")
        page.locator("#screenName").fill("My draft")
        page.locator("#screenName").press("Tab")
        expect(page.locator("#draftState")).to_contain_text("Edited")
        page.reload()
        expect(page.locator("#screenName")).to_have_value("My draft")
        page.locator("[data-action=myDesigns]").click()
        page.once("dialog", lambda dialog: dialog.accept())
        click("Edit")
        click("Restore draft")
        expect(page.locator("#screenName")).to_have_value("My draft")
        click("AI Designer")
        expect(page.get_by_role("heading", name="AI Designer")).to_be_visible()
        check("agent")
        click("Generate key")
        expect(page.get_by_text("2. Connect via MCP")).to_be_visible()
        click("Show")
        expect(page.locator("[name=token]")).to_have_attribute("type", "text")
        click("Hide")
        click("Test connection")
        expect(page.locator("#agentResult")).to_contain_text("3 tools")
        click("Check activity")
        expect(page.locator("[name=token]")).to_be_visible()
        click("Done")
        tab("Admin")
        expect(page.get_by_text("Connect agent")).to_have_count(0)
        check("admin")
        page.locator("header [data-action=account]").click()
        expect(page.locator(".photo-picker")).to_be_visible()
        check("account")
        tab("Modules")
        expect(page.locator(".module-preview img")).to_have_count(2)
        check("modules")
        click("Develop a new module using your AI assistant?")
        expect(page.get_by_text("Send prompt", exact=True)).to_be_visible()
        expect(page.locator("nav").get_by_text("AI Assistant")).to_be_visible()
        expect(page.get_by_text("Develop a module", exact=True)).to_be_visible()
        page.locator("[name=idea]").fill("A greenhouse monitor")
        click("Prepare request")
        expect(page.locator("#requestText textarea")).to_have_value(
            __import__("re").compile("save_module")
        )
        click("Paste module JSON")
        click("Load example")
        click("Preview module")
        expect(page.locator("#modulePreview img")).to_be_visible()
        click("Install module")
        expect(page.locator("#configure")).to_be_visible()
        expect(page.locator("[name=Temperature]")).to_have_value("18 °C")
        expect(page.locator(".preset img")).to_be_visible()
        tab("Modules")
        expect(page.locator(".gallery-preview img").first).to_be_visible()
        expect(page.get_by_role("heading", name="Hacker News", exact=True)).to_be_visible()
        expect(page.locator("img[src*=previewabc]")).to_have_count(1)
        expect(
            page.locator(".gallery-item").filter(has_text="Digital Clock").locator("img")
        ).to_have_count(1)
        check("gallery")
        tab("Playlists")
        expect(page.get_by_text("Published screens")).to_have_count(0)
        expect(page.locator(".playlist-current")).to_be_visible()
        check("overview")
        click("Edit playlist")
        expect(page.locator("#queue .record")).to_have_count(1)
        check("playlist")
        page.set_viewport_size({"width": 390, "height": 844})
        tab("Home")
        expect(page.locator(".home-image img")).to_be_visible()
        check("mobile-home")
        expect(page.locator(".refresh-panel")).to_be_visible()
        click("Change screen")
        expect(page.locator(".choice")).to_have_count(7)
        check("mobile-choices")
        tab("Designer")
        click("Modules")
        expect(page.locator(".library")).to_be_visible()
        click("Properties")
        expect(page.locator("#inspector")).to_be_visible()
        expect(page.locator("#render[src]")).to_be_visible()
        click("Zoom")
        expect(page.locator(".zoom-paper img")).to_be_visible()
        click("Close")
        expect(page.locator("#render[src]")).to_be_visible()
        check("mobile-designer")
        tab("Modules")
        page.locator(".installed-module").filter(has_text="Token usage").get_by_text(
            "Configure"
        ).click()
        expect(page.locator(".preset img")).to_have_count(2)
        check("mobile-usage")
        click("Reset connection")
        page.locator("dialog").get_by_role("button", name="Reset connection").click()
        expect(page.get_by_text("Reset connection")).to_have_count(0)
        page.locator("main [data-action=extensions]").click()
        expect(page.locator(".gallery-preview img").first).to_be_visible()
        check("mobile-gallery")
        tab("Playlists")
        expect(page.get_by_text("Published screens")).to_have_count(0)
        expect(page.locator(".playlist-current")).to_be_visible()
        check("overview")
        click("Edit playlist")
        expect(page.locator("#queue .record")).to_have_count(1)
        check("mobile-playlist")
        tab("Admin")
        expect(page.locator(".admin-grid")).to_be_visible()
        check("mobile-admin")
        page.locator("header [data-action=account]").click()
        expect(page.locator(".photo-picker")).to_be_visible()
        check("mobile-account")
        tab("Home")
        click("Configure")
        expect(page.get_by_role("heading", name="Connection", exact=False)).to_be_visible()
        expect(page.locator("#displaySettings")).to_be_visible()
        check("mobile-details")
        tab("Home")
        click("Displays")
        expect(page.get_by_role("heading", name="Displays", exact=True)).to_be_visible()
        check("mobile-displays")
        tab("Modules")
        click("Import")
        check("mobile-import")
        tab("Designer")
        click("AI Designer")
        expect(page.get_by_role("heading", name="AI Designer", exact=True)).to_be_visible()
        check("mobile-agent")
        tab("Home")
        click("Change screen")
        click("Split screen")
        click("Preview screen")
        click("Add to playlist")
        expect(page.locator(".upcoming button")).to_have_count(2)
        expect(page.locator(".upcoming button").first).to_contain_text("Queued")
        tab("Modules")
        page.locator(".gallery-item").filter(has_text="Simple Calendar").get_by_text(
            "Install"
        ).click()
        expect(page.locator(".preset img").first).to_be_visible()
        click("Use on display")
        expect(page.get_by_text("Add to playlist")).to_be_visible()
        tab("Modules")
        page.locator(".gallery-item").filter(has_text="Weather Glance").get_by_text(
            "Install"
        ).click()
        page.locator("[name=query]").fill("York")
        click("Find location")
        click("York, United Kingdom")
        click("Install module")
        expect(page.locator(".preset img").first).to_be_visible()
        tab("Modules")
        page.locator(".gallery-item").filter(has_text="Hacker News").get_by_text("Install").click()
        expect(page.locator(".preset img").first).to_be_visible()
        page.locator("header [data-action=account]").click()
        page.locator("#avatar").set_input_files(
            {"name": "profile.png", "mimeType": "image/png", "buffer": page.screenshot()}
        )
        click("Save photo")
        expect(page.locator(".portrait img")).to_be_visible()
        assert not errors
        browser.close()
