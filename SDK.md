# Folio extension SDK

An extension is a declarative manifest. A source supplies a payload. An instance links the two, and modules place that instance on a screen. A portable package contains only the manifest. License metadata is optional and ignored by the importer. Never include a feed address, bearer token, webhook secret or sample containing private data.

## Manifest v1

Start with examples/calendar/manifest.json. Use UTF-8 JSON. Required fields are format (1), id (lowercase identifier), name, version (three integer components), renderer, sources and fields. Optional metadata includes author, repository and screenshots (HTTPS links), sizes (width and height in pixels), compatibility (self-hosted), settings, credentials and capabilities. Empty sizes allow any resolution. Links are shown for review and are never loaded automatically.

```json
{
  "format": 1,
  "id": "local.agent-usage",
  "name": "Agent tokens",
  "author": "Local",
  "version": "1.0.0",
  "license": "MIT",
  "renderer": "usage",
  "sources": ["http", "json", "webhook"],
  "fields": {"used": "number", "limit": "number"},
  "settings": {"title": "Agent tokens", "unit": "tokens"}
}
```

The manifest can declare required credentials as bearer or private_url for HTTP, feed or ICS and webhook_key for a webhook. Configure actual credentials in the individual module. Only the title setting is supported for non-calendar headings. Usage additionally supports unit. Capabilities must be empty. Unknown keys are rejected. Editing a package requires a new review and installation. Instances retain their own manifest version.

## Native renderers

| Renderer | Required fields | Example |
| --- | --- | --- |
| calendar | events of type events | {"events":[{"title":"Dinner","start":"2026-10-01T18:00","end":"2026-10-01T19:00"}]} |
| usage | used and limit of type number | {"used":4200,"limit":10000} |
| feed | items of type items | {"items":[{"title":"New release"}]} |
| photos | photos of type photos | Uploaded JPEG or PNG album |
| text | text of type string | {"text":"First line"} |
| values | 1–12 named number or string fields | {"count":12} |

All renderers support http, json, webhook and connector. The Calendar editor uses a local n8n JSON endpoint. The API also supports ics and sample. Usage supports sample. Feed supports feed. Time values use ISO 8601 with offsets or local time in the configured zone. All-day events use dates with exclusive ends. The ICS adapter expands recurrences from seven days ago to fifteen days ahead and accepts up to 500 events. Day view places events by start and end. Week starts Monday. Agenda shows event times in a list.

Use a dotted field path such as metrics.total in the mapping for used. The connection test shows paths and types, hiding payload values. Fields must match their declared type after mapping. Webhooks accept a JSON object sent with POST and the Authorization Bearer header. The key is shown once when creating the source.

## Package and review

Run `python -m folio.sdk examples/calendar/manifest.json calendar.zip` to validate and build. The SDK writes one root manifest.json. Import a ZIP, a JSON file, a public HTTPS manifest or the root manifest.json or folio.json of a GitHub or GitLab repository. GitHub folder and JSON file links also work. ZIPs and downloaded files are limited to 1 MB. Public downloads require HTTPS port 443 and reject redirects and private network addresses. No code or HTML is executed.

Check the review details before connecting data. The server stores the reviewed manifest for 30 minutes and consumes the ticket on installation. A source-free instance appears as Set up and cannot publish. For an incompatible third-party recipe, use the closest native renderer and map its underlying data manually. Hosted OAuth, Core-only APIs and plugin_merge are unavailable.
