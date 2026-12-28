# Operations

## Network and secrets

Use a dedicated Compose project and a separate directory from Terminus. The SQLite database is inside the named volume data. The service runs as UID 10001. The default bind address is loopback. For LAN use, set FOLIO_HOST to the intended interface and FOLIO_URL to the absolute address the device can reach. To serve HTTPS behind a reverse proxy, bind to loopback, forward the full URL space and set FOLIO_URL to the HTTPS origin. Use a trusted certificate supported by the device. Secure cookies require HTTPS when that URL is configured.

Keep .env private. Never commit it. The encryption key protects connection data, cached payloads and revision snapshots. SQLite also contains unencrypted display images, layout names, source metadata and device telemetry. Treat backups as private. Pairing requires a registered MAC and a ten-minute setup window. Re-pairing replaces the access token. Device image URLs are unguessable bearer links valid while retained in history. Use a trusted LAN or TLS. Admin logins use a signed session and same-site cookies. There is one administrator. Limit access to the service at the network boundary.

Configured sources can reach public HTTPS endpoints. To allow an internal JSON service, add its exact hostname or IP to FOLIO_ALLOW_HOSTS and recreate the container. The allowlist also permits HTTP and nonstandard ports for those hosts. Avoid sending secrets over plain HTTP. For a trusted connector, add this mount to the service volumes in compose.yaml and rebuild.

```yaml
- ./connectors:/connectors:ro
```

Place an executable named meter in that directory. It runs as UID 10001 with a minimal environment, no arguments and an eight-second timeout. Return one JSON object on stdout. Scripts can access local files and the network. Only mount code you trust. Packages cannot install connectors.

## Health and troubleshooting

```sh
docker compose ps
docker compose logs --tail 100 folio
curl -fsS http://127.0.0.1:2310/health
```

The health check verifies the application and database. The worker checks for due polls every ten seconds. HTTP and format errors appear in Sources. Fix the configuration, test it and refresh. Each display check-in records a result and a frame if rendering succeeded. A failed render retains the previous available frame. Offline means the last check-in is older than twice the refresh interval plus one minute. The display page shows the most recent 50 history records. The service retains approximately 100 per device plus active recovery frames. Raw log text is discarded to prevent token leaks.

Refresh, retry and force update are requests for the next device wake. Each new render gets a fresh filename. Test image queues a calibration pattern. Rollback restores a prior image and assigns its revision directly, leaving the playlist. Later automatic modules can receive fresh data. A module with On publish only retains its published payload. If the preview expires after 30 minutes or a data version changes, preview again.

## Backup and restore

Run these commands on the Docker host in the project directory. Maintain a separate secure copy of .env. Back up with SQLite's online backup API to include committed WAL changes. Use a fresh filename for each backup.

```sh
umask 077
docker compose exec -T folio python -c 'import sqlite3; src=sqlite3.connect("/data/folio.db"); dst=sqlite3.connect("/tmp/backup.db"); src.backup(dst); dst.close()'
docker compose exec -T folio cat /tmp/backup.db > backup.db
```

Restore into a **new** project with a fresh data volume, using the matching .env and a free port and URL. Copy the backup into the project directory and run the following before starting the service.

```sh
docker compose -p folio-restore build
docker compose -p folio-restore run --rm --no-deps -T folio python -c 'import sqlite3,sys; from pathlib import Path; p=Path("/data/folio.db"); assert not p.exists(); p.write_bytes(sys.stdin.buffer.read()); db=sqlite3.connect(p); assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"' < backup.db
docker compose -p folio-restore up -d --wait
```

Verify the library and test the sources before directing displays to the restored address. Retain the original deployment until verified.

## Upgrade

Back up first. Preserve .env and the Compose project name. Replace the application files, then run `docker compose up -d --build --wait`. The server applies numbered migrations transactionally on startup. A newer schema blocks older code. For a downgrade, restore a compatible backup into a new volume. Avoid deleting volumes during upgrades.

## GitHub updates on the Pi

The host updater is optional. On a Linux system with systemd, use /srv/folio as the root-owned project folder. Install the watcher with sudo sh deploy/install.sh before starting Compose. Keep the project name folio. This creates a control directory writable by UID 10001. The app only writes a validated GitHub URL and branch to the request file. The host builds a candidate in an isolated checkout, retains the previous image, restarts the Compose service and checks health. It attempts to restore the previous image if the new one fails. The host uses its existing Compose configuration and persistent data volume.

In Admin, configure a public repository you control. The branch must contain Folio and its Dockerfile at the root. Press Update, confirm the target, then check status after the restart. Changes to deployment files or the host worker require a separate administrator upgrade. Use a trusted repository and back up before upgrading. The recovery image does not reverse database migrations.

Check systemctl status folio-update.path and journalctl -u folio-update.service if an update fails. The web container does not need a Docker socket.
