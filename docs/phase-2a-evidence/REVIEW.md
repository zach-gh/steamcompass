# Phase 2A approved design and final synthetic UI evidence

The maintainer explicitly approved the intermediate eight screenshots and authenticated working demo, then authorized Phase 2A.3 from published checkpoint a06fdd6. This final implementation preserves the compass emblem, palette, typography, gaming presentation, authentication layouts and desktop/mobile navigation. Modest spacing reductions bring record cards higher; metadata/health copy is now 12px at handheld landscape. Backlog and Alerts remain forthcoming, not links. The short mobile navigation strip is sticky; collapsed links have functional accessible names. No physical Steam Deck OLED was available, so direct on-device comfort remains a maintainer check rather than a claimed hardware qualification.

Actual Chromium screenshots (all synthetic records; no machine/account identity, credentials or tokens):

| View | Evidence |
|---|---|
| Normal Overview, 1440×900 | [Desktop](normal-overview-desktop.png) |
| Normal Overview, 1280×800 | [Handheld landscape](normal-overview-handheld.png) |
| Normal Overview, 390×844 | [Mobile](normal-overview-mobile.png) |
| Normal settings / disabled providers | [Handheld](normal-settings-handheld.png) |
| Empty authorized profile | [Mobile](normal-empty-mobile.png) |
| Forged HTMX profile denied | [Mobile](access-denied-mobile.png) |
| Session expired | [Mobile](session-expired-mobile.png) |
| Recent reauthentication | [Mobile](reauthentication-mobile.png) |
| Generic reauthentication error | [Mobile](reauthentication-error-mobile.png) |
| Login | [Desktop](login-desktop.png), [mobile](login-mobile.png), [generic error](login-error-mobile.png) |
| First-run bootstrap | [Desktop](setup-desktop.png), [mobile](setup-mobile.png) |
| Isolated demo Overview | [Desktop](overview-desktop.png), [handheld](overview-handheld.png), [mobile](overview-mobile.png) |

The normal-instance screenshots exercise ordinary create_app, normal cookies and actual authorized SQLite rows; the absence of a demo banner is deliberate. Data are generated exclusively for verification. Isolated demo screenshots retain the explicit synthetic banner and port-specific demo cookies. Normal UI never hardcodes the invented titles, totals or dates.

[Browser verification JSON](verification.json) records actual flows, zero external requests and zero unexpected browser/CSP errors. Expected 400 login/reauthentication and 403 deliberate authorization failures are classified separately. Bootstrap → login → provider-free onboarding; demo login/invitation/activation; normal profile switching, unknown/stale/empty records/settings; hostile HTMX profile substitution; expiry → branded login; recent reauth without replaying the original administrative action; keyboard tab order/focus, mobile account menu, collapse, reduced motion and document overflow were checked. No traces, cookie/storage-state dumps or terminal transcripts are saved. The child server retains the provider socket/DNS guard and the browser blocks nonlocal requests. Each foreground test server is stopped after its case.

Representative contrast remains body/background 15.62:1, muted/panel 8.10:1, primary button 6.98:1 and focus/panel 11.09:1. These are selected calculated pairs plus actual keyboard/label/render checks, not comprehensive WCAG/OWASP/NIST certification. Chromium only was executed. The 12px handheld text improvement does not replace physical-device review.

Reproduce from the same checkout: install the pinned development environment with uv 0.13.10 (`uv sync --locked`), then `uv run --no-sync playwright install chromium` and `uv run --no-sync python tools/check_browser.py`. No host services/network settings are changed. For interactive synthetic viewing, `./.venv/bin/steamcompass design-demo --port 8765`; hidden synthetic passphrase, username explorer, printed loopback login URL, Ctrl-C cleanup. See DEVELOPMENT.md for the temporary existing uv path and reproducible tool setup. Other services on the same hostname share browser cookies across ports; distinct demo names mitigate accidental collisions only. Real-data/HTTPS/deployment remain unqualified.

## Complete HTTP measurement

[Performance JSON](overview-performance.json) is actual loopback HTTP, including authentication, session touch, scoped SQLite queries, Jinja rendering, security headers and full body read. Each request opens a fresh TCP connection; no remote providers/artwork. Linux x86_64, CPython 3.14.10, SQLite 3.54.1, shared 20-logical-CPU development environment; temporary local storage. Two overlapping profiles, standard account explicitly assigned to both, nullable/zero data, 30 timed warm requests per selected profile per size. No brittle timing assertion is added to CI.

| Games/profile | Selected profile | First request ms | Warm p50 ms | Warm p95 ms | Server RSS / peak MiB |
|---|---|---:|---:|---:|---:|
| 5,000 | 1 | 25.15 | 5.23 | 6.24 | 63.40 / 72.60 |
| 5,000 | 2 | 5.03 | 5.03 | 5.45 | 63.40 / 72.60 |
| 10,000 | 1 | 27.87 | 7.59 | 9.19 | 63.99 / 72.78 |
| 10,000 | 2 | 7.42 | 7.49 | 8.01 | 63.99 / 72.78 |

The first profile request includes initial template loading in a fresh server per size; the second profile's first request uses an already warm process. These are not full cold-machine startup timings. No HTTP-write/concurrent-load benchmark is claimed; the existing independent-connection engine/concurrency suite remains separate. Observed warm p95 meets the applicable 500ms local response budget for this Overview projection. These are complete HTTP page measurements, not repository-only query timing or production capacity guarantees. Reproduce with `uv run --no-sync python tools/measure_overview.py`; it stops its guarded loopback server and removes synthetic databases on exit. An initial harness request omitted the bound CSRF cookie and correctly returned 403; no timing from that failed invocation is counted.
