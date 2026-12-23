# Playing offline with a large library

The review used two disposable databases. The first began at the local first-run screen. The second contained 12 authored games, 1,000 extra fictional titles, synthetic devices, play preferences and prices, plus an empty second profile. The browser ran against the guarded loopback application with providers disabled.

## Selected comparisons

Each row shows the same task at the same viewport before and after the changes.

| Task | Before at `a804936` | After | What changed |
| --- | --- | --- | --- |
| Create a first profile on mobile | [Before](journeys/before-profiles-mobile.png) | [After](journeys/after-profiles-mobile.png) | A disabled switcher and access summary pushed the submit button below the first screen. The form now fits in the first screen, including the explicit consent checkbox. |
| Organize 1,012 entries on a handheld | [Before](journeys/before-backlog-handheld.png) | [After](journeys/after-backlog-handheld.png) | Condensing repeated statistics brings the filters, page count and bulk actions into view together. |
| Review a recommendation on a handheld | [Before](journeys/before-reasons-handheld.png) | [After](journeys/after-reasons-handheld.png) | Backlog and device actions stay visible when the explanation is closed. The score breakdown highlights the contribution of each preference. |
| Adjust a wishlist target on desktop | [Before](journeys/before-wish-desktop.png) | [After](journeys/after-wish-desktop.png) | The target and its dependent rules now appear side by side above the offer history. Price evidence remains one jump away. |
| Return to older records on mobile | [Before](journeys/before-overview-mobile.png) | [After](journeys/after-overview-mobile.png) | The stale warning and update path appear above recent activity. Each card gives its own observation date. |

## Journey checks

- **First opening and consent · UI-01, LIB-01.** Created a local administrator with a disposable bootstrap token, signed in, read the privacy notice, skipped optional setup, then created a consenting profile. The active profile offers direct access to library preview. The server tests also cover adding another profile, revoked consent and standard-user visibility. The [browser suite](../../tools/check_browser.py) covers the file import and update path separately.
- **Organization · BACK-01.** Filtered to 1,000 fictional titles. Selected and cleared one 100-entry page, then changed just one entry to in progress and verified its status. The page toggle is a script enhancement. Individual checkboxes remain ordinary form controls. The existing [keyboard checks](../../tools/check_phase2b_browser.py) now also cover the toggle and empty-selection state.
- **Choice and follow-through · REC-01, COMP-02.** With retained records explicitly included, selected an invented Linux desktop and a 30-minute window. Seven candidates passed the initial filters. Six lacked favorable device evidence. Signal Frontier showed an uncertain ownership warning, a typical 25-minute session and an 80-hour total estimate. The 69 points came from device experience (40), priority (15), in-progress status (8) and session fit (6). Opened the matching profile’s backlog preferences from the card. Ranking policy and eligibility rules were unchanged.
- **Wishlist · WISH-01, ALERT-01.** Changed Starfall Caravan’s target. The enabled rule reported that it needed a reset. Resetting it returned the configured state. Local preferences alone cannot produce live prices or send notifications.
- **Return and recovery · UI-01, OPS-02.** Checked stale and empty overviews and followed the administrator’s Settings link to recovery guidance. It explains how to preserve a good backup, who handles a restore and why consent and deletions require review. See the [separate recovery tests](recovery.md) for persistence and restore evidence.

## Scope

Playwright used Chromium 159.0.8154.113 with reduced motion at 1440×900, 1280×800 and 390×844. The before and after passes each captured 15 states per size, with no document-width overflow, external browser requests or uncaught page errors observed. The interactive organization, discovery, wishlist and recovery sequence passed at all three sizes. [Server regressions](../../tests/test_offline_journeys.py) complement these checks.

The exercise covers responsive layouts on one browser engine. Physical hardware, assistive technology, a host install, production recovery, live compatibility and price feeds, and external delivery remain outside this evidence. No operational or security gate changes.
