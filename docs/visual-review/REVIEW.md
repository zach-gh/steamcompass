# SteamCompass — historical intermediate visual review

Continuation update: the maintainer has explicitly approved this direction and authorized Phase 2A.3. The HOLD statements below describe the historical intermediate checkpoint; final evidence is in [Phase 2A review](../phase-2a-evidence/REVIEW.md).

**Status: visual direction favorably reviewed; intermediate HOLD retained at maintainer request.** This is limited 2A.2, alongside the protected 2A.1 foundation; not final Phase 2A acceptance. Branch `codex/phase-2a-auth-ui`, based on merged Phase 1C `2c69543`. Do not proceed into 2A.3 without separate explicit continuation authorization.

## Working sample

Deep navy/charcoal, restrained compass blue, silver typography, consistent borders/focus and simple navigation. The canonical compass is unchanged. Original geometric cover placeholders provide a gaming-library rhythm without commercial covers or external assets. Three metrics describe actual local synthetic records: ownership rows, observed recent activity and known total-playtime coverage. They do not infer completion or conflate missing playtime with zero. Providers and forthcoming destinations are labeled unavailable; no fake recommendations, compatibility scores or prices.

Desktop has a collapsible sidebar, profile context and concise library-health panel. Handheld landscape keeps compact navigation and two-column cards; mobile uses a short navigation strip with a separate keyboard-accessible account menu and stacked health. Page scrolling is intentional; no horizontal document overflow was observed. The sample's compact typography/density and 2-column mobile artwork are design choices for review, not final accessibility certification.

| Screenshot | Actual viewport |
|---|---|
| [Overview desktop](overview-desktop.png) | 1440 × 900 |
| [Overview handheld landscape](overview-handheld.png) | 1280 × 800 |
| [Overview mobile](overview-mobile.png) | 390 × 844 |
| [Login desktop](login-desktop.png) | 1440 × 900 |
| [Login mobile](login-mobile.png) | 390 × 844 |
| [Generic login error](login-error-mobile.png) | 390 × 844 |
| [First-run setup desktop](setup-desktop.png) | 1440 × 900 |
| [First-run setup mobile](setup-mobile.png) | 390 × 844 |

All screenshots are actual Chromium page renders, taken by `tools/check_browser.py` with isolated temporary SQLite databases and invented records. Login/setup images contain empty form fields; no cookies, tokens, real accounts, machine identity or credential values. No image-generation simulation was used.

## Verification

See [aggregate browser evidence](verification.json). Actual critical flow: protected bootstrap → login → provider-free onboarding → empty state; separate authenticated demo → generic error → successful login → profile switch to empty profile and back via HTMX → administrator invitation/activation/standard-user login → logout. Verified keyboard tab order and visible focus, mobile account menu, labels/error association, desktop collapse, no horizontal overflow at all required sizes, reduced-motion preference, local assets, disabled states and HTMX under strict CSP. Zero external browser requests and zero unexpected browser/CSP errors. The server retained the existing no-outbound socket/DNS guard; pytest's guard was never disabled.

Representative calculated contrast: body/background **15.62:1**, muted text/panel **8.10:1**, primary button label **6.98:1**, focus/panel **11.09:1**. No complete WCAG, OWASP or NIST certification is claimed; comprehensive accessibility review and broader browser/device coverage remain outstanding. Chromium only was executed. Fine artwork captions and dense metadata should receive maintainer scrutiny for preferred reading size.

Two browser findings were resolved without relaxing CSP: native navigation POST with no-referrer produced null Origin, so protected forms use locally served HTMX/XHR with canonical Origin; HTMX default style settling produced inline-style CSP errors, so settling now permits class only. No unsafe-inline/eval exception. Local scripts are required for unsafe forms and the page discloses that if scripting is disabled. Profile GET switching retains ordinary form behavior as a fallback. HTTP 400 generic-login validation is expected and not counted as an unexpected resource failure.

## Inspect interactively

From the same existing checkout, using uv 0.13.10:

```sh
./.venv/bin/steamcompass design-demo --port 8765
```

Choose an uncommon synthetic passphrase (15+ characters) at the hidden trusted-terminal prompt. Open `http://127.0.0.1:8765/login`; username `explorer`, using your chosen passphrase. No default password is supplied. The command uses a new protected temporary database, preserves normal authentication and ignores the configured ordinary database. Providers stay disabled. Ctrl-C stops it and removes temporary data. No unattended process is left running by the evidence script.

Reproduce screenshots: `uv run --no-sync playwright install chromium`, then `uv run --no-sync python tools/check_browser.py`. Browser script uses loopback port 18181 and shuts down its server. No personal data or real provider credentials are permitted. See [development instructions](../DEVELOPMENT.md) for bootstrap/recovery and platform limits.

## Maintainer feedback and continuation HOLD

The maintainer and reviewing assistant inspected all eight screenshots and received the design favorably. Preserve the branding, palette, typography, authentication layouts, desktop sidebar and responsive mobile navigation. Eventual 2A.3 refinements: modestly improve desktop/handheld vertical density; verify comfortable secondary-text reading on a physical Steam Deck OLED; retain functional terminology with compass branding; keep Backlog and Alerts in the future navigation architecture; evaluate sticky mobile navigation on long pages. These are recorded refinements, not implementation authority. No design change is made in the targeted demo correction.

Following separate explicit authorization to continue, 2A.3 remains: finish reusable protected dashboard components/routes, normal-instance authorized metrics and full empty/stale/unavailable/error handling, account/profile/settings foundation, responsive/accessibility verification, final diff/security/local and hosted checks, focused PR and final acceptance recommendation. No Phase 2B, full Library/game details or provider work is included.
