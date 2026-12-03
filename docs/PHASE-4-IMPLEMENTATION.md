# Phase 4 — Personalized gaming intelligence

## Authorization and verified baseline

Maintainer accepted bounded Phase3 and explicitly authorized Phase4 through the attached instructions on2026-12-02. Verified fetched `origin/main`=`fb07de249ce33aa04a713d767cff254e54f1a781`, merge parents`907e2a5` and reviewed`18695af51eed26a8f87e6f8a5a7ed9d43bd7866a`. Initial checkout clean. Same folder, focused branch `codex/phase-4-personalized-gaming-intelligence`; no clone/worktree/relocation. Supplied prior hosted run47022655219/785 cases is historical, not current Phase4 evidence. Work resumed2026-12-03 after an approval-review usage interruption; no permission boundary was bypassed.

Verified implementation commit: [5e21dca02adc5bba22109ebbcb48fd40cea09c48](https://github.com/zach-gh/steamcompass/commit/5e21dca02adc5bba22109ebbcb48fd40cea09c48). [Focused branch](https://github.com/zach-gh/steamcompass/tree/codex/phase-4-personalized-gaming-intelligence). The following documentation/evidence commit completes the qualification checkpoint; the published final head is supplied in the handoff.

Current disposition: **synthetic engineering checkpoint; mandatory qualitative provider qualification HOLD.** No final Phase4/REC-01 acceptance, final PR, merge, release exception or Phase5. Public documentation/source/terms reads and mock-only credential lifecycle are the only external/provider-related work. No actual gaming-provider request, archive acquisition, real credential/account/library access, correspondence, notification delivery, worker activation or deployment.

## Work packages and acceptance

| Package | IDs | Actual work / disposition |
|---|---|---|
|4A Backlog|BACK-01, SEC-04, UI-01|Manual statuses, tags, notes reuse, independent exclusion/priority/session/manual estimates, browse/filter/counts, explicit bulk revisions, typed searches; synthetic tests/browser pass|
|4B Devices|COMP-02, SEC-04|Optional typed private devices, streaming host/client separation, scoped experience, context stamps/reassessment and deletion; synthetic tests/browser pass|
|4C Qualitative evidence|COMP-01/03|Historical upstream wording researched; existing real context contracts preserved; **HOLD** for exact wire/branch/deployment applicability and useful real qualitative qualification|
|4D Recommendations/picker|REC-01, NFR-01–03|Whole-population local ranking, hard exclusions, explicit uncertainty policy, component reasons/ties, uniform injectable picker; synthetic verification passes; final acceptance gated by4C|
|4E Estimates/alerts/integration|LIB-04, ALERT-01, OPS/CLI/SEC/UI/NFR|Manual/shared estimate foundation, mock IGDB/OAuth/protected slots, shared notification center/outbox compatibility rules, additive migrations and installed/browser/resource checks; actual integrations remain gated|

## Backlog and saved searches

Explicit statuses: unclassified (default), unstarted, in-progress, completed, abandoned. Zero/unknown playtime never supplies a status; manually completed with zero playtime is valid. Provider/manual imports, partial snapshots, metadata replacement and retained ownership do not touch personal preferences. Notes remain in `annotations`; no second general-notes entity.

Recommendation exclusion is independent of status; priority is0–3. Personal useful-session preference is1–1,440minutes, completion fields independently1–600,000minutes or unknown. New preferences and notes forms carry one optimistic personal revision, and all selected identities/revisions validate before a bulk transaction writes. Bound bulk selection to1–100 explicit AppID:revision pairs, never a filter-based whole-library update. The pre-Phase4 note API retains its earlier no-revision client contract for compatibility and advances the same revision; current browser forms submit a revision. This limitation is explicit, not final security acceptance of legacy clients.

Tags: at most20 per application and200 distinct names/profile;1–32characters, NFC normalization/Unicode casefold equality, deterministic sort, no control characters/surrogates/empty names. Commas delimit the ordinary form and are not tag-name characters. Vocabulary/counts stay profile-local. Notes retain4,096-character bound and autoescape. Private records stay out of public metadata and licensed caches.

Searches: at most50/profile, names1–64characters, optimistic revision and version1 typed `{version, filters}` JSON. Only validated q/status/tag/excluded/sort/size fields persist; no raw SQL, executable expression or URL fragment. Creation/update/rename/application/deletion are scoped. Unknown schema/obsolete fields reject with recreation guidance, never silently execute or migrate. Name uniqueness is scoped; deterministic AppID tie-break and bounded pagination remain. New detail edits preserve validated Library browse and selected-device context.

Statistics use library **applications** as explicit denominators; confirmed `app_type=game` is separate. Status distribution/classified/unclassified/tagged/excluded/explicit backlog (unstarted+in-progress), known playtime and recent-counter coverage are explicit. Unknown/DLC/demo/tool/future types are not confirmed games. Playtime sums use Python integers, avoiding SQLite signed aggregate overflow. No total completion percentage is inferred from unclassified applications; recent activity is recorded evidence, not current interest/completion.

## Device and experience model

At most32 devices/profile: Linux desktop, handheld, streaming client and other desktop. OS/version, CPU/GPU category/model, RAM/VRAM, display, input, execution/Proton variant/version and preferences are optional/bounded; unknown is allowed. There is no automatic hardware/network discovery, actual inventory, hostname/address or remote launch.

A streaming client has one explicit same-profile nonstreaming execution host. Host references are checked by services and database triggers; self/cross-profile/recursive relations reject. Compatibility uses host OS/GPU/execution, while client fields retain input/display preferences. No network quality, latency, resolution/FPS inference. Host deletion leaves the client unresolved; no override migrates to another host/device.

Experience is profile+AppID+device scoped: unknown, works satisfactorily for me, issues, does not work, avoid. Optional notes/date are personal, not provider facts; date may be unknown. Device material context revisions and the explicit host identity/revision form a stamp. A renamed-only device keeps conclusions; hardware/context/preference/host changes require reassessment and remove positive credit. Avoid/failure continues to exclude until explicitly reassessed, even if stale. Each experience edit checks experience revision, device revisions and expected context stamp transactionally. Provider/native/Valve/community facts remain unchanged.

## Qualitative compatibility and evidence strength

[Consolidated provider checkpoint](PHASE-4-PROVIDER-QUALIFICATION.md) records exact immutable upstream text revisions,2019/2022 wording distinctions, proposed narrow observations, unresolved conditional branches/wire encoding/deployment intervals, and [unsent upstream inquiry](PROTONDB-SEMANTICS-INQUIRY-DRAFT.md). No actual outcome normalizer/schema transition was activated. The accepted November context population remains400,906 source/400,903 materialized/3 oversized/172 unsupported/65 conflicted/400,666 usable occurrences/400,499 eligible canonical contents/34,767 AppIDs, with **zero** qualified interpreted outcomes. No ledger/manifest was changed or archive reacquired.

Context-v2 is always outcome-unknown and contributes zero positive ranking credit. Existing separate licensed-cache/parser/quarantine/resource/occurrence/canonical/license/ordinary real-selection protections remain. Existing tests cover generation conflicts, manifest isolation, atomic publication/failure/old readers and real-cache refusal. No personal DB content, free text, commands, fingerprints or persistent reporter identities/digests enter the licensed cache.

The executable synthetic path uses only explicitly authored legacy `sc-synthetic-v1` favorable/problem/failure observations, never actual historical verdict reinterpretation. Matching requires known Linux/vendor and native or supported explicit Proton variant on the selected desktop/execution host; no positive match from unknowns, another vendor, a stronger GPU, guessed version, or handheld equivalence. Only recent365-day observations enter, and at least three normalized groups are required. Negative conflict yields mixed and no positive eligibility; smaller support is insufficient. Legacy normalized-dedup groups are labelled honestly, not occurrence/canonical/independent-reporter counts. Future real occurrence-preserving outcomes require their own versioned policy and at least three occurrences plus three canonical contents, as proposed for review. No FPS, statistical confidence or compatibility probability.

## Ranking and random selection

`sc-rank-v1` evaluates one persisted authorized SQLite read snapshot, attaching one completed cache inode for the operation. SQL applies profile scope and indexed personal/evidence joins; community support is batched by selected context. No network/provider lookup occurs during ranking/rendering. The bound is20,000 candidates, consistent with core import limits; exceeding it fails explicitly instead of silently truncating. Only the requested page is rendered.

Defaults require known game type, positive unconflicted local/provider membership without known withdrawal/conflict, and favorable personal or qualified authored synthetic device evidence. Users must explicitly choose unknown application type, uncertain retained ownership, or exploration of unknown compatibility. Known nongames, global exclusions, personal device avoid/failure/issues and mixed relevant evidence never gain entry via priority/reviews. Required mode/controller/genre/tags must have known matching facts; excluded tags and requested manual status are hard filters. No constraints are relaxed for an empty result. Unowned Wishlist entries never enter.

| Component | Contribution | Actual explanation |
|---|---:|---|
|Current personal works on this device/context|40|Personally confirmed on this device|
|Relevant recent favorable synthetic community evidence|25, only when personal works did not supply suitability|Relevant recent qualified synthetic observations|
|Explicit priority|0/5/10/15|Explicit backlog priority|
|Manual status|8 in-progress;5 unstarted;0 others|Manually classified status|
|Known personal session length fitting requested time|6|Fits your personal session preference|
|Required known mode|4|Matches selected mode|
|Required genre|3|Matches selected genre|
|Required personal tag|3|Matches selected tag|

Personal/community positive suitability components are mutually exclusive. Unknown is not secretly negative/positive or equivalent to confirmed success: exploration includes it with explicit uncertainty and no outcome credit. Reviews, recent playtime and completion are not compatibility evidence and receive no hidden component. Completed status is not itself an exclusion; explicit user filters/exclusions govern. Score is a preference rank, not a probability. Components sum exactly; ties use AppID ascending. Reasons identify unknown type/ownership/session/context reassessment where applicable.

Uniform `SystemRandom`/injectable `randrange` chooses from **all** eligible ranked candidates, independent of current page; pick-again uses the same documented policy/population. No weighted/top-subset variant is installed. Picking does not alter status, launch Steam, purchase or transmit data. Tests select beyond the rendered page and preserve a completed old cache inode during replacement.

## Completion and conditional IGDB

Manual quick/main-story, normal and completionist minutes are private and independently override corresponding shared fields. Shared estimates retain AppID/external game/source IDs, duration seconds, samples, source observation/retrieval and exact-external-ID matching label. Thirty-day retrieval staleness is explicit; unknown/zero-submission values are never zero-minute games. An explicit maximum-normal-playthrough constraint uses a known manual or fresh shared value; ordinary30-minute session filtering never excludes an80-hour game on total completion duration alone.

Mock-only IGDB resolves the returned Steam source ID by name, requires one exact canonical UID→game mapping and rejects ambiguous/missing/unsupported identity. It never matches title/fuzzy text or hardcodes deprecated category enums. Fixed documented POST paths and ephemeral redacted OAuth/client-credential lifecycle are tested for expiry, denial, rate limits, partial/zero/missing/error inputs. Real tokens/transport/registration are absent. Protected synthetic client slots reuse the vault; v19 preserves previous encrypted values/generations. Conditional status is explicit without breaking established status callers.

Actual agreement/retention/distribution/termination and Steam UID/edition coverage are unqualified. Manual/unknown fallback works without a Twitch account. CategoryB proposes conditional deferral review; no token/request budget, credential acquisition or API operation is authorized. These are not HLTB estimates.

## Compatibility alerts and migration decisions

Opt-in is explicit for each profile/game/device and captures principal/consent authorization revisions, personal preference revision and device/host stamp. At most1,000 rules/profile. Initial sufficient evidence establishes a quiet baseline. A changed assessment can emit only on newer comparable qualified source observation under the same contract; source/schema/transform changes reset baseline without an event. Missing/stale/context-only/unavailable data never erases a baseline or creates an improvement alert. Equal/older observations and unchanged assessments deduplicate durably. Device/personal/consent/rule changes suppress stale rules; avoid/failure also fences pending optional delivery.

v17 adds private preferences/tags/searches/devices/experience. v18 introduces a shared notification registry/details view, preserving the existing price event tables and copying every read/outbox column/value to generic FKs. Compatibility rules/baselines/events use the existing center and per-user reads. State/event/optional generic ntfy intent share one transaction. v19 copies/rebuilds only credential constraints for synthetic IGDB slots; ciphertext/key/version/revision fields survive. All reviewed v1–v16 definitions/checksums and previous tests remain unchanged. Fresh initialization, upgrade from16 with populated events/read/outbox/credential rows, each failed migration rollback, cascade cleanup and restart/dedup are tested. Requests/startup do not migrate. Production backup/restore remains separately gated.

## Security and privacy

Existing persisted local accounts/sessions/role/profile checks, exact consent/generation/lease boundaries, CSRF/Host/Origin/CSP/escaping/no-store and closed real transports remain. New browse/count/search/device/experience/recommendation/random/rule identities reauthorize independently. Private device/preferences/notes never leave the installation or enter shared provider metadata/licensed data. No ordinary admin reauthentication is added for personal preferences; existing recent-admin credential/destination controls remain.

D-030 documents the narrow `Origin:null` + same-origin Fetch Metadata document-navigation proof for ordinary browser POSTs under retained no-referrer. All session-CSRF and cross-site/foreign/missing/duplicate-origin protections remain. Actual no-JavaScript forms pass in Chromium; adversarial omissions, same-site, foreign Origin and wrong CSRF reject. Current note forms use revisions and preserve Library context; legacy no-revision note clients remain a disclosed compatibility limitation.

## Executed verification and corrections

Final clean locked **noneditable** Python3.12.16/3.13.18/3.14.10 each passed **865 tests, zero skips**, retaining all785 original cases plus80 new cases. [3.12](phase-4-evidence/quality-3.12.json), [3.13](phase-4-evidence/quality-3.13.json), [3.14](phase-4-evidence/quality-3.14.json). Every environment passed Ruff/format/strict mypy over49 runtime modules,81 packaged source/assets equality, installed version/config and guarded synthetic sync. Wheel/sdist build succeeded with unchanged lock/dependencies. Offline public source secret scan passed; only two newly authored synthetic passphrases needed exact fixture annotations, and the new frozen16-migration fixture uses the established exact-public-checksum exception. Complete locked audit:66 applicable dependencies, zero skipped and zero known vulnerabilities. Installed demo confirmed hidden input, login/health200, foreground Ctrl-C exit0/no traceback and temporary cleanup.

Meaningful failures and corrections, not hidden passes:

- Wrapper-remapped root ownership correctly failed protected credential paths; ran tests with normal host filesystem semantics, never weakened those checks. An initial sandbox TestClient stalled and its identified process was terminated before bounded normal-host reruns.
- First v18 outbox rebuild omitted two v11 columns; restored both and added populated upgrade/cascade tests. IGDB identities initially lacked SQLite enum support; additive v19 now copies existing encrypted rows before widening constraints.
- A context test's generated fixture intentionally exceeded the existing oversized fraction, correctly preserving the old cache; replaced it with a publication-eligible authored context fixture and asserted publication before checking zero outcome credit.
- Conditional credential status initially changed the established empty-slot count; explicit conditional status now preserves old callers and never hides configured conditional slots. A demo enrichment assumed a mocked empty bootstrap fixture had an account; it now leaves that fixture empty while actual initialized demos seed normally.
- Chromium ordinary POSTs first hit the retained origin guard; D-030's narrowly tested Fetch Metadata proof fixes no-JavaScript forms. A TestClient assertion initially followed a303 while retaining artificial null-Origin headers on GET; asserted the actual303 separately, consistent with real browser navigation.
- Final review also corrected delayed generic outbox enqueue to include compatibility events without price-specific joins; immediate/delayed paths and all pricing fences have regressions. Final tree includes additional browse-context and optional compatibility outbox revalidation tests; an intermediate858-case matrix is superseded by the final865-case matrix. One attempted final run was not dispatched because approval review hit a usage limit; resumed only after the user requested continuation. Scanner startup inside the wrapper was unavailable; normal-host offline scan passed.

## Browser and resource evidence

Actual installed Chromium normal/demo at1440×900,1280×800 and390×844: **54 synthetic screenshots**, filters/saved-search apply/status/revisioned notes/device creation/random/no-candidate/unknown/profile states, keyboard/focus, reduced motion, no page overflow and JavaScript-disabled forms. **Zero external browser requests/errors.** [Browser report](phase-4-evidence/browser.json); representative [Discover desktop](phase-4-evidence/normal-discover-desktop.png), [Backlog mobile](phase-4-evidence/normal-backlog-mobile.png), [personal preferences handheld](phase-4-evidence/normal-preferences-handheld.png). Visually inspected final desktop/mobile/handheld captures and corrected narrow summary typography. Physical OLED/cross-engine/formal certification untested.

[Full HTTP measurement](phase-4-evidence/performance.json): two users, overlapping profiles,5k/10k applications, statuses/tags/exclusions/saved searches, three device classes/profile, personal experience and known/unknown authored compatibility. **68 cases ×30 warm HTTP requests**, nearest-rank `ceil(0.95*n)` p95; cold timings separate. Includes Overview/Library/Backlog/combined filters/saved search/detail/devices/candidate selection/whole-population ranking and page2/uniform random/community/streaming/other profile/Wishlist/pricing/Alerts. Worst warm p95 **61.97ms** versus500ms. Four additional30-request ranking/random cases during synthetic cache staging/replacement: worst p95 **57.22ms**. Full durable alert evaluation30 samples/size: worst p95 **29.24ms** (not HTTP, reported separately). Driver peak **103.88MiB**; per-case server RSS/HWM retained in JSON. No provider calls or per-game network work.

[Core full-path import](phase-4-evidence/engine-performance.json):10k applications/profile,20k ownership rows, **0.8489s**, peak **66.75MiB**, versus60s/512MiB. Core parsing/normalization/commit/repeat/manual/concurrent reads are separate in the artifact. Measured on shared Linux x86_64,20 logical processors,31GiB reported RAM,Python3.14.10/SQLite3.54.1; not a hardware-independent SLA. Earlier ProtonDB-specific resource ceilings are unchanged; no structural archive qualification was repeated.

## Exact remaining gates and handoff

[Provider qualification checkpoint](PHASE-4-PROVIDER-QUALIFICATION.md) separates A semantic resolution/possible later one-November qualification, B conditional IGDB deferral, C unestablished permitted Valve/store/tier interfaces and D closed activation. [Outstanding register](OUTSTANDING-REQUIREMENTS.md) preserves every earlier requirement, including actual pricing comparability/retailer/historical scope, Steam Wishlist, actual ntfy, rights/export/delete/HTTPS/hostname/recovery/container/production gates. ITAD CategoryA remains spent; both provider inquiries are unsent.

No final Phase4 PR/hosted CI is claimed at this **qualification checkpoint**; hosted final-head checks remain due when the mandatory gate is resolved and a final PR is appropriate. Publish the exact synthetic tree as a branch checkpoint, not a merge or final acceptance. Resolve authoritative field/encoding/branch/deployment applicability first; then prepare/review a concrete versioned real semantic/cache preflight before any fresh finite acquisition authorization. Do not count context-only observations as compatibility success or start Phase5.

Publication note: the initial HTTPS Git push was rejected by its stored credentials. The connected GitHub integration had confirmed repository write access; its source tree hash matched the local implementation exactly. Publication uses that connection with logical source/documentation commits, and the checkout is aligned only after verifying the final remote tree. Original unpublished local commits remain recoverable in the local reflog; no shared history is rewritten.

## Interruption/resumption

Keep this checkout/branch. Check Git status and current evidence first; preserve unrelated changes, all v1–v16 checksums and historical ledgers. Providers/real credentials/ordinary real cache selection/delivery/activation/deployment stay closed. Existing approved uv/Chromium temporary paths can disappear; restore only approved pinned tools if needed. Rebuild same-version noneditable packages and compare81 source/assets after any runtime/template/style edit. Tests require ordinary protected-path ownership semantics. Browser18181 and performance18182 are isolated guarded local processes; stop only the driver's own process, never an existing listener. No raw dataset/DB/key/cookie/trace artifact belongs in the repository. Stop at the consolidated qualification handoff until separate resolution/authorization changes its gate.
