# Folio | implementation proposal

One container runs a Python HTTP service with a small browser editor, an isolated polling worker and a deterministic Pillow rasterizer. SQLite WAL holds the library, revisions and device state. A single writer transaction checks revisions at publish. The browser edits integer pixel rectangles and displays the server's PNG. Publishing pins those exact bytes. Later refreshes re-render the immutable layout with fresh data. Failed refreshes retain the last good frame. Displays pull on wake, so queueing a refresh never promises an immediate physical update.

## Storage and contracts

- Extension instances store a validated portable manifest and a source reference. The source owns its polling policy, field mapping, encrypted connection details and encrypted last good payload. Health, timestamps and safe diagnostics are separate.
- Screen drafts and reusable templates contain ordered module instances. Each references an extension and controls geometry, text, palette, overflow and update policy. Templates are reusable within the same library.
- Preview tickets bind an image, source versions and a layout to a short-lived ID. Screen revisions are immutable. Playlists reference ordered revisions and can target multiple equal-resolution devices.
- Devices have unique MAC addresses, hashed access tokens, scheduling and telemetry. History records delivery, errors, tests, previous images and rollback targets. Schema versioning uses transactional numbered migrations.

## Extension contract v1

The JSON manifest declares format, id, version, name, author, license, repository, screenshot links, supported sizes, renderer, source kinds, field schema, settings, credentials and capabilities. Native renderers are calendar, usage, feed, values and static text. ZIP and repository packages carry a root manifest.json. No package scripts, HTML, remote assets or Liquid evaluation. Review validates metadata and declared dependencies, checks for hosted features, and binds installation to reviewed content. The SDK describes the field mapping and sample payloads.

## Trust boundaries

Administrator authentication protects the UI and library. Pair by pre-registered MAC with a short setup window, then use individual access tokens. Restrict inbound traffic to trusted networks. Imports use bounded HTTPS reads from public addresses with DNS pinning, no redirects and no ambient credentials. Data fetches use separate administrator-approved endpoints. Only operator-mounted connectors can run locally. Encrypt sensitive source records using a key outside the database. Never log payloads or raw errors.

## Navigation

Designer → select display size → choose layout → add and adjust modules → inspect warnings → preview → publish to screen or playlist → assign displays.
Extensions → gallery, import or create → review → install → connect source.
Sources → test, inspect redacted structure, map fields, save and refresh.
Screens → reopen, duplicate, manage playlists and templates.
Displays → register and pair → inspect check-ins, delivery, errors and history → queue refresh, test or rollback.

## Phases and acceptance gates

1. Build schema, typed contracts, package review and data adapters. Verify compatible ZIP import, hosted-only rejection, encrypted calendar configuration and actionable failure handling.
2. Build calendar, usage and other rasterizers. Check 800×480 output, time ranges, all-day events, clipping, deterministic dithering and identical preview/publish bytes.
3. Build visual editor and management screens. Exercise single-day and split layouts, resize both panels, undo/redo, publish and assign a playlist in a browser.
4. Integrate device protocol and refresh cycle. Exercise pairing, polling, telemetry, logs, failure recovery, test image and rollback against a protocol client. Verify physical delivery separately when hardware access is available.
5. Package Compose, document operations and SDK, verify migrations, backups, lint, automated tests and isolated deployment.
