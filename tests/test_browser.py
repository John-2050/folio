import base64
import os
from pathlib import Path
from urllib.parse import urlsplit

from conftest import PASSWORD
from playwright.sync_api import expect, sync_playwright


def test_workflow(app, live, feed):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("FOLIO_CHROME") or None)
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(4500)
        page.goto(live)

        def click(label):
            page.get_by_role("button", name=label, exact=True).click()

        def fill(name, value):
            page.locator(f'dialog [name="{name}"]').fill(value)

        click("Manual credentials")
        page.locator('[name="password"]').fill(PASSWORD)
        click("Sign in")
        page.get_by_role("button", name="Displays", exact=True).click()
        click("Add display")
        fill("name", "Kitchen")
        fill("mac", "AA:BB:CC:DD:EE:FF")
        click("Register display")
        expect(page.get_by_role("heading", name="Kitchen")).to_be_visible()
        client = app.test_client()
        setup = client.get("/api/setup", headers={"ID": "AA:BB:CC:DD:EE:FF", "Model": "og"}).json
        headers = {
            "Access-Token": setup["api_key"],
            "Percent-Charged": "81",
            "RSSI": "-59",
            "FW-Version": "1.5.2",
            "Width": "800",
            "Height": "480",
        }
        page.locator("nav").get_by_text("Modules", exact=True).click()
        click("Import")
        page.locator("input[type=file]").set_input_files("examples/hosted.json")
        click("Inspect package")
        expect(page.locator(".error")).to_contain_text("Hosted OAuth")
        assert not page.get_by_text("Install module").count()
        page.locator("input[type=file]").set_input_files("examples/calendar.zip")
        click("Inspect package")
        click("Install module")
        page.locator('[name="url"]').fill(feed + "&json=1")
        page.locator('[name="timezone"]').fill("UTC")
        click("Save changes")
        expect(page.locator(".preset img")).to_have_count(4)
        if os.getenv("FOLIO_SHOTS"):
            page.screenshot(path=Path(os.environ["FOLIO_SHOTS"]) / "presets.png")
        page.locator(".preset").filter(has_text="Original Terminus").click()
        expect(page.locator("#screenName")).to_have_value("Original Terminus")
        expect(page.get_by_text("Drag and drop modules")).to_be_visible()
        page.locator("nav").get_by_text("Modules", exact=True).click()
        expect(page.get_by_text("Ready", exact=True)).to_be_visible()
        assert "private-calendar" not in page.content()
        page.locator(".gallery-item").filter(has_text="Token usage").get_by_text("Install").click()
        click("Link Codex account")
        key = page.locator('[name="key"]').input_value()
        endpoint = page.locator('[name="address"]').input_value()
        assert (
            client.post(
                urlsplit(endpoint).path,
                headers={"Authorization": "Bearer " + key},
                json={"used": 68.4, "limit": 100},
            ).status_code
            == 204
        )
        click("Done")
        expect(page.get_by_text("Ready", exact=True)).to_have_count(2)
        page.locator("nav").get_by_text("Designer", exact=True).click()
        click("Full screen")
        click("Preview render")
        expect(page.locator("dialog img")).to_be_visible()
        click("Back to editor")
        click("Calendar + stats")
        page.locator(".library .module").last.click()
        expect(page.locator(".box")).to_have_count(2)
        page.locator(".library .module").first.click()
        page.reload()
        expect(page.locator(".box")).to_have_count(2)
        click("Add")
        expect(page.locator("dialog .module")).to_have_count(2)
        click("Close")

        def drag(dx):
            box = page.locator(".handle").bounding_box()
            page.mouse.move(box["x"] + 7, box["y"] + 7)
            page.mouse.down()
            page.mouse.move(box["x"] + 7 + dx, box["y"] + 7, steps=4)
            page.mouse.up()

        drag(-24)
        assert int(page.locator('[name="w"]').input_value()) < 496
        page.locator(".box").nth(1).click()
        drag(-24)
        assert int(page.locator('[name="w"]').input_value()) < 304
        click("Undo")
        click("Undo")
        expect(page.locator("#message")).to_contain_text("Live preview")
        if os.getenv("FOLIO_SHOTS"):
            page.screenshot(path=Path(os.environ["FOLIO_SHOTS"]) / "designer.png")
        click("Preview render")
        preview = base64.b64decode(page.locator("dialog img").get_attribute("src").split(",")[1])
        click("Publish to display / playlist")
        fill("playlist", "Morning")
        page.get_by_label("Kitchen").check()
        click("Publish screen")
        expect(page.locator("dialog")).not_to_be_visible()
        result = client.get("/api/display", headers=headers).json
        assert client.get(urlsplit(result["image_url"]).path).data == preview
        page.get_by_role("link", name="Home", exact=True).click()
        expect(page.locator(".home-image img")).to_be_visible()
        click("Edit playlist")
        page.locator(".screen-card").drag_to(page.locator("#queue"))
        expect(page.locator("#queue .record")).to_have_count(2)
        page.locator("#queue .record").last.get_by_text("Remove").click()
        click("Save playlist")
        expect(page.get_by_role("heading", name="Playlists", exact=True)).to_be_visible()
        result = client.get("/api/display", headers=headers).json
        page.locator("nav").get_by_text("Home").click()
        click("Configure")
        page.get_by_role("button", name="View", exact=True).first.click()
        expect(page.locator("dialog img")).to_be_visible()
        assert (
            page.locator("dialog img").evaluate("el => el.decode().then(() => el.naturalWidth)")
            == 800
        )
        click("Close")
        expect(page.get_by_text("Online")).to_be_visible()
        expect(page.get_by_text("81%", exact=True)).to_be_visible()
        expect(page.get_by_text("Morning", exact=True)).to_be_visible()
        expect(page.get_by_text("Published preview").first).to_be_visible()
        page.locator("nav").get_by_text("Modules", exact=True).click()
        page.locator(".installed-module").first.get_by_text("Configure").click()
        page.locator('[name="url"]').fill(feed.split("?")[0])
        click("Save changes")
        expect(page.locator(".error")).to_contain_text("Endpoint returned HTTP 403")
        assert "private-calendar" not in page.content()
        client.post("/admin/login", headers={"X-Folio": "1"}, json={"password": PASSWORD})
        source = client.get("/admin/state", headers={"X-Folio": "1"}).json["sources"][0]["id"]
        client.post(
            "/admin/sources/" + source,
            headers={"X-Folio": "1"},
            json={"name": "Bad feed", "kind": "http", "url": feed.split("?")[0]},
        )
        client.post("/admin/refresh/" + source, headers={"X-Folio": "1"}, json={})
        failed = client.get("/api/display", headers=headers).json
        assert failed["image_url"] == result["image_url"]
        page.get_by_role("link", name="Home", exact=True).click()
        click("Configure")
        expect(page.get_by_text("Endpoint returned HTTP 403", exact=False).first).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        page.locator("nav").get_by_text("Designer", exact=True).click()
        expect(page.locator("#render")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        assert not errors
        browser.close()
