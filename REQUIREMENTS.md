# Folio production requirements

## Everyday use

- Show the selected display and reported battery in the persistent header. Use the actual registered name. Home opens with the last downloaded image, playlist, large navigation shortcuts and refresh controls. Move screen management to Playlists.
- Use a full-page playlist editor with a screen library, drag-to-add and reorder, keyboard controls, assignment and saved order. Keep the Designer canvas and put Remove beside Undo and Redo.
- Keep module configuration on a dedicated page. Show only the controls relevant to the selected module. Handle connections internally. No source picker or setup popups in the normal path.
- Research TRMNL's plugin catalogue and comparable e-paper apps. Use a browsable gallery with featured modules, search, a clear origin and compatibility before install. Support public GitHub packages without requiring licenses. Avoid executing third-party code.
- Provide a local n8n calendar using the existing workflow. Keep calendar contents, private URLs, tokens and Google credentials on the home server. Preserve the existing workflow. Replace sample content with real events after verifying the contract.
- Support token usage with a real account or local connector, news by topic, and a photo rotation module for iCloud photos. Explain connection requirements before setup. Never label an unconnected integration as live.
- Add an agent connection wizard with authenticated, revocable access to create screen designs. Scope access to the intended screens and avoid transmitting calendar contents or secrets to agents.
- Show useful operational information in Admin, alongside accounts, integrations and updates. Use compact, accessible layouts on desktop and mobile.

## Refresh and cutover

- Default to automatic refresh based on the active screen. Target 20 minutes for calendar-only and 1 minute for live usage, with a manual override. Show the effective interval. Respect device polling and source limits.
- Inspect the existing device, authentication, port mappings and n8n contract. Back up both services. Stage the real layout on port 2310, check dimensions and delivery before switching. Preserve device authentication where possible.
- Support migration from an existing server without losing its configuration or existing data.
- Test layout editing, module configuration, privacy boundaries, scheduling, playlist persistence and agent authorization. Report any physical or account verification still needed.
