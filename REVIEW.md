# Folio · Tester review for approval

I walked through the main screens in Chrome at 1360 × 900 and 390 × 844, using a disposable library with a simulated display. I checked the live deployment separately. The findings below are proposals for the next round. The fixes already requested are in the current build.

## A · Protect the household display

| Area | What I found | Proposed change |
| --- | --- | --- |
| Home and device details | The preview can show an older downloaded frame while a new screen is queued. I could see the last download, but had to visit details to learn what was next. | Show the current frame and the queued screen together, with the expected wake time. Say “Downloaded” when the device fetches the image. |
| Presets and publishing | The quick action replaces a single screen. Shared or multi-screen playlists require Designer. It’s easy to lose track of the difference between changing a screen and adding another one. | Show the display, playlist and exact change by the confirmation button. Offer “Replace this screen” and “Add to playlist” with a clear effect on other displays. |
| Designer | Returning to the editor can revive an earlier browser-tab draft. There is no visible distinction between the draft and the last published version. | Add a saved/edited indicator and a recoverable draft. Ask before replacing unsaved work and identify the published revision being edited. |
| Accounts | Editors share the entire library and can publish to all registered displays. | Let the administrator grant a user specific displays. Enforce the boundary on the server for screens, previews, playlists and publishing. |

## B · Make setup and recovery easier

| Area | What I found | Proposed change |
| --- | --- | --- |
| Sign-in | The form assumes the admin username. An unavailable server and a logged-out session both lead to the sign-in page. | Show a connection error with Retry when the server cannot be reached. Remember the last username on this device. |
| Modules and Codex | A module waiting for its first update can look like a module that needs setup. Re-linking creates a new URL and key. | Distinguish setup, awaiting first update, active, stale and failed. Keep a working link until a replacement has successfully sent data. |
| Gallery and import | Searching brings back recipes whose public source may be missing. You can start an import before knowing whether the recipe has usable markup. | Show compatibility and source availability on each tile. Provide one in-app review with the endpoint, converted fields and a preview before installation. |
| AI Designer | Generating a key works, but the page gives only generic connection instructions. The saved draft is filed under Playlists. | Add client-specific setup instructions, a connection test and a direct link to recent agent drafts. Show whether each key has ever been used. |
| Admin | The summary gives counts and update status. It takes several clicks to identify which module or device needs attention. | Make counts open filtered lists. Surface recent failures and the last backup and deployment time. |

## C · Reduce everyday friction

| Area | What I found | Proposed change |
| --- | --- | --- |
| Playlists | Dragging works on desktop. The phone layout wraps the row controls, and moving a screen is harder when the source list and queue are far apart. | Use one full-width row per screen with a separate reorder strip. Add a short preview of the sequence and total cycle time. |
| Mobile Designer | The canvas fits at 390 pixels, but the smallest text in the reduced image becomes hard to read. The controls occupy several rows. | Add a tap-to-zoom preview with pan, a compact toolbar and collapsible module and property panels. |
| Devices | A voltage estimate is useful for a single reading, but it’s hard to tell whether the charge is declining unusually fast. | Add a short history of voltage, estimated charge, check-ins and Wi-Fi. Flag stale telemetry and distinguish measured readings from estimates. |

## Suggested approval

Start with **A**, then **B**. Group **C** covers optional polish. You can approve a group or name individual rows. No additional changes from this review have been applied.
