# Phase 3 — bounded engineering completion

## Authority and disposition

Maintainer accepted the documented a8a0481 engineering scope subject to SC-3-01/02 corrections and final verification, and authorized proceeding directly to the final Phase3 PR. Same checkout and focused branch. **Bounded local engineering PASS; final-head hosted3.12/3.13/3.14 checks are required and reported on the final PR/handoff.** No merge. This is not full PRICE-01, v1 acceptance, real provider activation, operational encrypted-vault entry or production readiness. No mandatory requirement is waived.

Category A is accepted **PASS_LIMITED_SHAPE**:10 authorized requests,10 HTTP200, zero retries, three distinct supported mappings, US/USD sample validation, temporary credential removed and consumed ledger preserved. Its budget is fully spent. [Unchanged aggregate evidence](phase-3-evidence/category-a-qualification.json). No further actual request, credential input, account inspection, personal access or external message occurred during final completion. B and C deferred; D closed.

## SC-3-01 resolution — distinguish the five scopes

1. **Installation price facts:** permitted shared normalized observations/current offers. Current price cards can use a fresh installation fact without claiming this profile collected it.
2. **Applicable retained history:** provider observation falls inside one of this profile's half-open active tracking intervals. The chart labels this as installation evidence fitting those periods; no inferred continuous prices across gaps/pauses. It does not claim this profile collected every point. Shared refresh timestamps/activity are not rendered.
3. **Recorded profile lifetime low:** minimum fresh comparable evidence evaluated for this profile in its current active interval, accumulated across those intervals. Combined eligible direct Steam/affirmatively Steam-activatable key offers and direct-Steam-only minima have distinct scopes. Observation, initial applicable retrieval and known tracking start are distinct. These summaries survive detail pruning and rule resets; mapping revisions do not inherit them.
4. **Rule baseline:** explicit rule revision's first applicable evidence establishes its baseline/condition. Reset creates a new revision, independently of tracking history/lifetime summary; preference/source/mapping changes suppress obsolete rules.
5. **Provider historical low:** provider-reported broad/store/time-window scope, possibly predating tracking, never silently relabelled as a local lifetime or strict comparable low.

Additive v16 preserves v1–v15 and all old data. Existing v15 records get a conservative migration boundary, not an invented earlier start. Earlier unqualified lifetime rows remain archived unchanged and are not promoted. A new manual item starts at local creation if tracking is enabled; initially paused records have no interval. Pause/manual removal closes an interval. Readdition retains notes/targets and remains paused unless tracking is explicitly enabled; resume opens a new interval. Source-only effective absence/reappearance closes/reopens intervals and advances private revision; unchanged membership and additional sources/manual membership do not create transient gaps. External addition dates/other profiles' observations never establish the local start; boundaries cannot move backward. Resumed alert evaluation requires an observation from the current active interval.

## SC-3-02 resolution — prove an episode ended

A target episode durably records every known qualifying lower-price series, binding game/retailer/URL/region/currency/edition/activation/provenance/voucher and rule/population scope. A different higher offer, stale/missing/partial/failed/unknown data or default empty response never opens the latch. A fresh unchanged-price reappearance stays in the existing episode.

Each known qualifying series needs newer affirmative exact-series repricing or recorded expiry, or removal through a qualified same-population complete snapshot with an authoritative newer observation cutoff. Population/scope changes suppress rather than silently reset. Actual ITAD DTO parsing uses observed-series coverage and makes **no complete-population claim**. Complete-population assertions and eligibility fixtures are authored domain tests, not independently qualified provider evidence.

Independent retailer observation timestamps are compared to their own witnesses. Later retrieval cannot overwrite newer end proof or reverse an established condition using an older observation. A subsequent genuinely fresh qualifying observation starts the next episode only after rearming. Explicit rule reset is a new authorized revision, not an automatic replay. Witness, latch, event and optional outbox intent remain one transaction, with durable uniqueness, restart and concurrent-evaluation coverage.

[Correction regressions](../tests/test_phase3_corrections.py) cover overlapping profile starts/preexisting history, pause/resume, initially paused creation, removal/readdition, source membership, mapping, retention, direct/combined minima and independent resets; stale/missing $9.99 versus fresh $19.99/$15 target, fresh unchanged-price reappearance, independently timestamped retailers, partial/failure/unknown/valid-empty/scope/end proofs, older observations, explicit expiry and concurrent restart-safe evaluation. [Migration regression](../tests/test_phase3_final_migrations.py) freezes15 definitions and verifies failed16 rollback/upgrade/legacy preservation.

## Complete-diff review and security/operations

Reviewed accumulated changes against merged Phase2B907e2a5: modular source boundaries; private manual/source membership versus shared AppID metadata; authenticated bounded SQL, imports and first-membership detail authorization; credential source/rotation/recovery and protected immutable destination generations; persisted role/recent-auth/CSRF/consent/identity/assignment/wish/mapping/credential/lease fences; fixed approved mock-only providers, precise USD and offer identity; bounded batch/schedule/provider budget/restart; target/local-low/state/event/outbox/read transactions; privacy/retention; UI/CLI/resources and hosted-only least-privilege pinned-action CI. SC-3-01/02 and lifecycle edge defects were corrected; all766 prior cases retained. The new CI package-equality check verifies the actual noneditable wheel instead of relying on a version string. No new dependency, action pin, arbitrary origin, default worker or real-entry switch was introduced by final corrections.

Protected credentials remain synthetic-only in application flows; the accepted standalone temporary plaintext Category A mechanism does not accept operational encrypted-vault use. Production host/root protection, guaranteed memory/disk erasure, HTTPS/privacy/export/delete/backup/restore/container/deployment gates remain. Local pruning retains current references and bounded events/jobs, with retention/aggregation rights still a provider gate.

## Current verification

[Final evidence index](phase-3-final-evidence/README.md) and [machine-readable quality](phase-3-final-evidence/quality-checkpoint.json) contain current measured results; both earlier Phase3 directories are historical and unchanged.

- Clean locked noneditable Python3.12.16/3.13.18/3.14.10: **785 pass each, no skips**,40.16/40.88/40.69s;70 installed source/assets match checkout and final wheel. All766 previous cases and original566 retained.
- Ruff lint/format and strict mypy43 application modules; wheel/sdist; installed version/config/guarded sync on all three; installed demo hidden prompt, login/health200, Ctrl-C exit0/no traceback/full temporary-directory cleanup.
- Actual installed Chromium:60 normal/demo screenshots at1440×900,1280×800,390×844, ten flow groups including the new overlapping-profile history check, zero external requests/page errors. No formal accessibility/cross-engine/physical handheld certification.
- 52 HTTP cases×30 warm samples using nearest-rank p95; full5k/10k core and actual mocked price-job synchronization, concurrent browsing, cold/query/resource evidence in the index. Budgets remain500ms warm p95,60s core10k,512MiB core peak. No live quota/performance guarantee.
- Complete locked dependency audit and offline source scan; exact61 earlier JSON artifacts, all qualification evidence and reviewed v1–v15 definitions preserved. The only new scanner fixture handling is exact public derived migration checksums in its one frozen15-version file.

Final-head hosted results are not inferred from local or earlier commits. Inspect the final PR's current SHA/run/jobs and provide actual links/results in the handoff; no merge or release follows from green CI.

## Requirement traceability and remaining gates

| IDs/class | Bounded Phase3 disposition | Still mandatory/outstanding |
|---|---|---|
|WISH-01 / M+C|Manual tracking/import/preferences/source contracts and SC-3-01 tested|Automatic Steam Wishlist permitted interface/completeness/owner consent and separate personal authorization deferred|
|PRICE-01 / M|Synthetic mapping/retailer/current/history/scope/chronology and limited actual shape accepted|Actual exact product/edition, retailer/activation and strict comparable historical scope **not delivered**|
|ALERT-01 / M+O|Corrected target/local-low/dedup/read/atomic outbox and optional synthetic lifecycle|Actual qualifying alerts depend on PRICE-01; actual ntfy destination/ACL/token/address/delivery deferred; compatibility alerts await qualified Phase4|
|OPS-01/02, CLI-01 / M|Bounded explicit mock schedules/batches/cooldown/health/restart, immutable/additive migrations, CLI/demo|No real recurring worker/activation; production backup/restore/operational recovery remains|
|SEC-01–09 / M|Applicable synthetic auth/profile/credential/browser/consent/privacy/least-disclosure/CI engineering preserved|Production HTTPS/hostname/real-entry/export/delete/rights/retention/backup/restore/container/deployment acceptance remains|
|UI-01, NFR-01–07 / M|Applicable current local browser/runtime/resource/negative/recovery evidence passes|Hardware/formal accessibility/production recovery remain, plus actual final-head hosted CI before bounded handoff PASS|

The [pricing qualification and activation gate](PRICING-QUALIFICATION-ACTIVATION-PLAN.md) is explicit **before operational pricing and final v1 release**. Direct Steam is first only after exact product/edition/seller/activation/population guarantees and rights/quota/security prerequisites. Authorized Steam-key retailers remain the original goal and need their own affirmative evidence. [Unsent provider inquiry](ITAD-INQUIRY-DRAFT.md) addresses documentation gaps; it was not sent. Do not repeat Category A or promote manually asserted eligibility.

The [complete outstanding register](OUTSTANDING-REQUIREMENTS.md) retains every prior mandatory/conditional/optional requirement. COMP-01/03 qualitative compatibility remains required before Phase4 recommendation acceptance. No v1 exception, actual provider/key/personal/notification operation, activation, deployment, merge or Phase4 is authorized by bounded engineering PASS. Stop after the final Phase3 PR/handoff.

## Hosted verification history

Initial final head b903859/[run47021664481](https://github.com/zach-gh/steamcompass/actions/runs/47021664481) passed3.12/3.13 and785-case pytest/package equality on3.14, then exposed a race in the older context browser driver's note-save check. The filled textarea was being tested before persistence/navigation completed. A verification-only follow-up waits for actual POST/HX-Redirect completion and asserts saved content/return query before Back in both older drivers. Product source/assets and785-case/resource results remain unchanged. New final-head hosted results must pass and are recorded on PR#17/handoff; the initial failed run is not a final PASS.
