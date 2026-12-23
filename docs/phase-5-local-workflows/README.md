# Phase 5 · Local library workflows

This application checkpoint builds on `b75fa12` on the Phase 5 development branch. All examples, measurements and screenshots use disposable fictional data. The [release register](../PHASE-5-RELEASE-READINESS.md), selected first-start image, operational evidence, provider budgets and gate decisions remain unchanged.

## What a user can do

| Scenario | Change and decision | Coverage |
| --- | --- | --- |
| Start with an empty profile | A recently authenticated administrator with local storage consent can preview and confirm up to 100 games in version 1 CSV or JSON. The browser accepts at most 15,000 encoded bytes. Use the local CLI for larger files. Changing the content, session, profile or consent invalidates the preview. It expires after ten minutes or an app restart. | LIB-01/02, OPS-02, SEC-01–09 scoped checks |
| Find a game and organize a backlog | Search by title or AppID, narrow by status, priority or exclusion, remove individual filters and sort columns. Check specific games on one page for an atomic status change. A stale selection stops the whole edit. | LIB-02, BACK-01 |
| Decide what to play | Overview links to high-priority active games, the selected wishlist and account alerts. Discover explains score contributions, estimates, unknowns and ways to widen an empty result. The ranking model and strict defaults stay intact. Game detail separates evidence sources and dates. | REC-01, COMP-01/02/03, UI-01 |
| Check a price alert | Distinguish saved rules, reset rules and missing rules from an alert preference. Preserve the current list filters after edits. Only qualifying observations can mark a target reached. | WISH-01, ALERT-01, PRICE-01 presentation only |
| Switch profiles or recover data | Navigation follows the current profile. Account changes require explicit selections. Backup verification checks the actual removal of temporary authentication state and rejects extra files. Retention skips renamed bundles. Restore honors the saved local maintenance cadence and retains the reconciliation hold. See the [operations guide](../PHASE-5-OPERATIONS.md). | UI-01, OPS-01/02, NFR-04/07 |

## Rendered comparisons

Same synthetic scenarios in headless Chromium 159 with reduced motion. Eight views at each of three viewport sizes showed no document overflow, page errors or external requests in the final capture. The other views covered backlog, wishlist, settings and an empty profile. Viewport emulation leaves physical devices, other browser engines and assistive technology review open.

| View | Original | Updated |
| --- | --- | --- |
| Overview · 1440 × 900 | [Before](before/overview-desktop.png) | [After](after/overview-desktop.png) |
| Overview · 390 × 844 | [Before](before/overview-mobile.png) | [After](after/overview-mobile.png) |
| Library · 1280 × 800 | [Before](before/library-handheld.png) | [After](after/library-handheld.png) |
| Discover · 1440 × 900 | [Before](before/discover-desktop.png) | [After](after/discover-desktop.png) |
| Game detail · 390 × 844 | [Before](before/detail-mobile.png) | [After](after/detail-mobile.png) |

## Local evidence

- Python 3.14.10 passed 1,433 tests, including all 1,389 original identities and 44 additions. The existing hidden-terminal test emitted one forkpty deprecation warning. Two earlier compatibility disclosure assertions failed and passed after restoring the original disclosure. Tests also caught and now cover consent revocation and regrant within the same second.
- Ruff, formatting, mypy, offline wheel and source distribution builds, installed source comparison, CLI configuration, guarded sync exercise and demo terminal smoke passed. No dependency or migration changes.
- Seven guarded Playwright groups passed using Brave's Chromium engine. These covered authentication, library, qualification, semantic context, wishlist, personal workflows and semantic browser behavior. The authentication suite now waits for the browser to finish loading before server shutdown. It exercises an empty profile through import, discovery and bulk editing.
- [Large library timings](large-library.json) cover nine in-process routes against two overlapping 10,000-game profiles on the installed wheel. Each route had one initial request and 30 warm samples. Library warm p95 was 16.68 ms, the 100-row table on page 50 was 27.92 ms and the slowest view was Overview at 59.92 ms. Peak process memory was 106.35 MiB.
- [Resource and recovery measurements](resources.json) from the integrated dashboard, library and recovery changes cover two users, 5,000 and 10,000 games, 20 HTTP cases with 30 warm requests each, and isolated recovery. At 10,000 games, concurrent browsing during backup had a 12.31 ms warm p95. Fresh restore took 0.0372 seconds excluding operator reconciliation. Both sizes retained the maintenance hold and invalidated sessions. These are local NFR-01/02/03 measurements.
- Local HTTPS execution was blocked by approval review. No local container run, live dependency audit, provider request, notification delivery, host qualification or deployment occurred. Hosted checks are recorded on the commit. Full security acceptance, external pricing, compatibility permissions, key recovery and physical portability remain open.
