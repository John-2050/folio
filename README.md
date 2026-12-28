# Folio

Folio is a self-hosted e-paper layout editor and TRMNL BYOS server. It generates exact-size PNGs with bundled fonts. The default canvas is 800 × 480. The [architecture](ARCHITECTURE.md), [extension SDK](SDK.md) and [operations guide](OPERATIONS.md) describe the implementation and its limits.

## Screenshots

The screenshots below use example data.

**Home** — see the current screen, playlist and display status.

![Folio home showing an example calendar and display status](docs/screenshots/home.png)

**Designer** — arrange modules and preview the result at display resolution.

![Folio designer with an example token usage module](docs/screenshots/designer.png)

**Modules** — browse and configure modules for your screens.

![Folio module library with preview images](docs/screenshots/modules.png)

## Install with Docker Compose

Download the [Compose file](compose.quickstart.yaml) to a new directory, then run:

```sh
docker compose -f compose.quickstart.yaml up -d --build
docker compose -f compose.quickstart.yaml exec folio python -m folio.bootstrap --show-password
```

The file can also be copied into a Compose editor:

```yaml
services:
  folio:
    build: https://github.com/John-2050/folio.git#main
    image: folio:quickstart
    restart: unless-stopped
    ports:
      - "2310:8080"
    environment:
      FOLIO_URL: http://127.0.0.1:2310
    volumes:
      - folio_data:/data
    read_only: true
    tmpfs:
      - /tmp:size=32m
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]

volumes:
  folio_data:
```

Open `http://localhost:2310` and sign in as `admin` with the password shown by the second command. Docker builds Folio from this repository; no Python installation is needed on the host.

To use a physical display, edit `FOLIO_URL` in the Compose file to the address the display can reach, such as `http://your-server-ip:2310`, then run the first command again. The initial password and encryption key are generated on your server and stored in the `folio_data` Docker volume alongside the database. Back up that volume and keep it private; removing it deletes your configuration and data. If you change the admin password later, the command above still shows the original password. Use the reset instructions below if you forget the new one.

Folio listens on the host's network interfaces. Use it on a trusted network and use HTTPS for sensitive traffic. For a setup with explicit credentials or a loopback-only binding, use the repository's [advanced Compose file](compose.yaml) and `python3 setup.py` as described in the [operations guide](OPERATIONS.md).

## Other ways to run Folio

### Docker without Compose

Clone this repository, then run the following from its directory:

```sh
docker build -t folio:local .
docker run -d --name folio --restart unless-stopped -p 2310:8080 -e FOLIO_URL=http://127.0.0.1:2310 -v folio_data:/data folio:local
docker exec folio python -m folio.bootstrap --show-password
```

Set `FOLIO_URL` to your server's reachable address before creating the container if you are connecting a physical display. Open `http://localhost:2310` and sign in as `admin`.

### Python

With Python 3.12 or 3.13 installed, clone the repository and run:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m folio.bootstrap
```

Open `http://127.0.0.1:8080`. In a second terminal with the same virtual environment activated, run `python -m folio.bootstrap --show-password` to obtain the initial admin password. On Windows, activate the environment with `.venv\Scripts\Activate.ps1` instead. Local credentials and the database are stored in `data/` by default. To connect a physical display, set `FOLIO_BIND` and `FOLIO_URL` to suitable values for your network before starting Folio.

## Home and access

The Folio logo opens Home. Select a display to see the last downloaded image, battery and playlist. Find saved screens and drafts in Change screen → My designs or in the Designer sidebar. In Designer, click an existing module to select its layer. Use Add or drag a module to insert another copy. The active design and one previous draft stay in this browser per account. Save a draft to work on it from another device. Tap the preview on mobile to zoom and swipe to pan.

Sign in with Manual credentials as admin. Use Admin → Add user to create additional accounts. All signed-in accounts can manage displays, designs, modules, accounts and settings. The original admin account can read the private feedback inbox. Removing an account or resetting its password revokes its active sessions.

### Login and recovery

Set a browser-local welcome photo under **Account**. For a lost local password, run `docker compose -f compose.quickstart.yaml exec folio python -m folio.recovery admin` from the Compose directory. With the advanced Compose file, use `docker compose exec folio python -m folio.recovery admin` instead. With Docker alone, use `docker exec folio python -m folio.recovery admin`; with Python, run `python -m folio.recovery admin` using the same environment as the server. Substitute another username to recover that account. Enter the one-time code under **Reset login** within 15 minutes. Resetting the administrator password stores an encrypted password hash in the database and overrides the initial password.

### Authentik

Serve Folio at a trusted HTTPS address behind a reverse proxy that preserves the Host header. Keep the local device URL unchanged. In Authentik create a confidential OAuth2/OpenID Connect provider and application with a per-provider issuer, RSA signing key, openid scope and a strict redirect URI such as `https://folio.example.com/auth/callback`. Use an issuer like `https://auth.example.com/application/o/folio/` with discovery, authorization, token and signing-key endpoints on that same HTTPS host.

In Folio open **Admin → Configure Authentik** and enter the Folio HTTPS address, issuer URL, client ID and client secret. The secret is encrypted in the local database. Open Folio on the HTTPS address and sign in manually. Each user selects **Account → Link Authentik** once to associate their provider identity with their existing account.

## Gallery and local modules

The gallery uses published TRMNL screenshots for discovery. A **Folio version** has its own local renderer. Choose **Install** to set up the module and **Use on display** to review a preset before changing the playlist. A listing without a supported implementation is marked **Unavailable**.

**Simple Calendar** draws a monthly calendar from the local date and timezone. It needs no calendar account. **Weather Glance** uses Open-Meteo geocoding and forecasts for the selected location. Other local modules fetch from BBC News, Hacker News via Algolia, XKCD, Merriam-Webster, Jolpica F1, icanhazdadjoke and Useless Facts. The Pi fetches these public feeds independently of the private calendar. Digital Clock and Countdown run locally. UK Bank Holidays uses GOV.UK and Grid Carbon Intensity uses the National Energy System Operator API.

## Direct prompts and Home Assistant

Choose **AI Assistant → Modules** or **Screens** to send an idea to your signed-in Codex CLI. The local connector runs on your computer, checks Folio for pending prompts and returns structured drafts. It uses your existing Codex allowance. If the connector stops, select **Connect Codex**, download the connector and run `python codex-assistant.py` with the supplied URL and key. Disconnect revokes the connector key. Installation and publishing require separate approval.

Use **Modules → Home Assistant** to enter the local server URL and a long-lived access token. The token stays on the Folio server. Load entities, select up to nine dashboard readings, and optionally choose a doorbell event, snapshot and display. The server checks for events every five seconds and queues an alert for the next device wake. If a snapshot is unavailable, the display shows the alert and retries when it wakes again, for up to ten minutes. The display resumes its previous playlist afterwards.

To see Folio displays in Home Assistant, copy `custom_components/folio` into Home Assistant's `config/custom_components/folio` directory and restart Home Assistant. Generate a connection key in **AI Assistant → Connect an assistant**, then add the Folio integration under **Settings → Devices & services**, entering your Folio URL and key. It exposes online status, battery, refresh interval, automatic refresh and a refresh button. The refresh button prepares the next image; the display receives it at its next check-in. For network discovery on Linux hosts running Avahi, copy `deploy/folio-avahi.service` to `/etc/avahi/services/` and set its port to your Folio port; otherwise add Folio manually.

Feedback submitted through the Folio footer is kept in the local database, not in the source repository. The original admin account can read it from the Admin page.

Folio does not upload your local database, account details, calendar or feedback to GitHub. Optional modules and gallery features contact their respective providers, and direct AI prompts are sent through your configured assistant. Review a module's provider before connecting it.

## First screen

1. Sign in. Open **Modules** to search the combined library. Install a native module or check an external module for compatibility. Public recipes require a supported source or a native adapter. Use **Import** for a Folio manifest or module package.
2. Choose Calendar. Set FOLIO_ALLOW_HOSTS to the n8n host and enter the local production webhook address. The GET endpoint must return a JSON object with an events array. Google OAuth stays in n8n. The webhook address is encrypted, and the editor never returns the saved URL. Select **Upcoming** for a rolling seven-day agenda.
3. Open **Token usage → Link Codex account**. Download and run the Python connector on the computer where the Codex CLI is signed in. Supply its connection URL and one-time key. Keep it running for periodic updates. The Codex app-server exposes a rate-limit percentage, not an account-wide token total. Only the usage figures go to Folio.
4. Register the TRMNL OG MAC under **Home → Displays**. Set the server URL in the device setup portal while the ten-minute pairing window is open. Use **Pair again** to reopen it. This step changes the device's server. To return to your existing server, restore its URL and complete its setup flow.
5. In **Designer**, select **Calendar + stats**, or drag modules from the library. Click a panel to resize it with the lower-right handle. Use the inspector for exact coordinates and the visible time range. Dragging snaps to eight pixels. Arrow keys nudge one pixel, Shift moves eight, Delete removes and Ctrl/Cmd+Z undoes. Add Shift for redo.
6. Use **Preview render** and inspect the PNG at true size. Publish to a screen or name a playlist and select displays of the same resolution. Use **Change screen → My designs** to duplicate a published layout, save a new version and **Playlists** to reorder a playlist. A playlist advances each time the device checks in.
7. Inspect **Home → Device details**. Check the image request timestamp as evidence that the client downloaded the frame. A sleeping device polls at its configured interval. Use its physical refresh control to wake it sooner.

## Display and agent controls

Automatic refresh chooses the shortest interval on the active screen. Calendar defaults to 20 minutes, Codex to one minute, photos to five and news to fifteen. Change the interval in Home or edit the display name and interval under Device details. Firmware applies the new interval after its next check-in. Refresh now fetches live module data, renders a fresh image and queues it for the next check-in. The OG rear button wakes the display early. The last downloaded image stays visible in Home until the device fetches the new one.

Open **Designer → AI Designer** or **Modules → Develop a new module using your AI assistant?** to create an MCP key. Use the Streamable HTTP URL and bearer key in your agent. Keys can be revoked in AI Designer. The tools list installed module identifiers and display sizes and save layout or module drafts. Use **Prepare request** to copy instructions for your assistant. Review the preview before installing. The agent has no access to source payloads or publishing. Follow the on-screen connection instructions for Codex and other assistants.

## Verification

Run `python -m pip install -r requirements-dev.txt`, then `python -m playwright install chromium` and `python -m pytest -q`. Set FOLIO_CHROME to a local Chrome executable to use that browser instead. Run `ruff check folio tests setup.py` and `ruff format --check folio tests setup.py`. Browser tests use a temporary SQLite database, a local iCalendar HTTP fixture and the device API. The optional tests/smoke.py creates test records on an empty loopback-only Compose instance. Use a disposable deployment.

The browser workflow exercises ZIP review, private feed configuration, token mapping, a single day, drag resize of both panels, preview, publishing, delivery, health, a broken feed and hosted-feature rejection. The protocol test checks PNG bytes. Actual panel refresh and firmware compatibility require a hardware check.

## Scope

Native modules include local n8n calendars, Codex account allowance, topic news, photo rotation, text and key figures. The news topic is sent to Google News. The photo module takes up to twelve JPEG or PNG files from a local iCloud Photos folder. It rotates private copies and does not access the Apple account. Hosted services, executable packages, Liquid templates, automatic Terminus migration and firmware updates are unavailable. Device log events retain counts and severity summaries. The renderer supports one-bit monochrome and dither, plus four-level grayscale for suitable displays. Use monochrome for the OG.

The bundled DejaVu fonts and Lucide icons retain their respective licenses in folio/fonts and folio/static.
