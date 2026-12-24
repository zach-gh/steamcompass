# Phase 0A — Public technical validation and integration contracts

**D-065 · 23 December 2026** · [Two operating models and current qualification matrix](phase-5-beta/README.md). Prioritize a single private owner. Qualify public self-hosting separately. Retire the household operating track while retaining multi-profile functionality and synthetic security tests. [E-1, E-2, E-4 and E-5 fallbacks](V1-ACCEPTANCE-SPEC.md#approved-conditional-fallbacks) are accepted. D-064 and the operational holds remain. Earlier scope and experimental authority below are historical where superseded.

**Latest continuation (December6,2026 Eastern):** [Actual C-1-build/I-1B results](PHASE-5-C1-BUILD-I1B-RESULTS.md): exact6253b34 offline derivative verified/retained with selection=false, source cleaned and ledger spent; five exact packages installed under persistent masks with inactive units/policy cleanup and no startup. Two pre-install stops and verified staged-cache continuation preserved. [Targeted Compose scope/expiry](PHASE-5-COMPOSE-TARGETED-REVIEW.md) remains installation-only; [selection/config/start decisions](PHASE-5-NEXT-SELECTION-CONFIG-START.md) are unexecuted. All further operational/provider/security/production/v1 gates remain HOLD; older stage descriptions below are historical.

**Latest continuation (December5,2026 Eastern):** [Actual C-1/I-1A results](PHASE-5-C1-I1A-RESULTS.md): exact2cc4f48 one verified November acquisition/zero retries, protected retained source and permanently spent ledger; no build. Five pinned debs verified/inspected without execution or Mojito change; Compose linked BuildKit0.33.1 advisory applicability remains unresolved before I-1B. [Exact offline-build/recipient decision](PHASE-5-C1-BUILD-DECISION.md) and [installation/inhibition commands](PHASE-5-I1B-INSTALL-DECISION.md) remain unexecuted. A-1 supported-case evidence accepted; recurring/unobserved/provider/security/production/v1 gates remain HOLD. Earlier unexecuted-stage descriptions below are historical.

**Latest continuation (December5,2026):** [Actual A-1/RP-1 results](PHASE-5-A1-RP1-RESULTS.md) supersede earlier unexecuted A-1/repository-preparation status only. A-1 exact845e536: four complete responses, zero retries, both supported and private owner comparison, permanently spent. RP-1 signed repository retained; exact five-new-package preview, no installation/start/firewall change. [Controlled installation](PHASE-5-MOJITO-CONTROLLED-INSTALL.md) and [C-1 acquisition/build](PHASE-5-C1-NEXT-AUTHORIZATION.md) remain separate unexecuted decisions. E-4 supported-case evidence awaits independent disposition; E-3/E-6 accepted, other gates/full production/security/v1 HOLD. Earlier stage descriptions below remain historical.

**Latest library evidence:** [Phase5 actual S-1](PHASE-5-S1-RESULTS.md) completed owned/recent normalization and private owner comparison on exact752fcd1, two requests/zero retries with permanently spent authority. Identity is request-bound, not provider-echo verified. No personal data is retained publicly or imported; recurring sync/activation and unobserved edge cases remain unqualified.

**Latest finite evidence:** [Phase5 actual R-1](PHASE-5-R1-RESULTS.md) completed exactly two anonymous aggregate responses on approved034e805 with zero retries and permanently consumed authority. This adds limited current request/normalization evidence for REV-01, without recurring quota/cache permission or operational activation. Other provider contracts and gates below remain unchanged.

Current scope: Phase 4 bounded engineering accepted and PR #18 merged at `9f3ec86a367e0d14f4cb00d73a04ad06ddfed402` (reviewed head `8cab98d5e278b255bd8b8f3480de7fdfc3f03179`). Phase 5 production engineering, synthetic verification, public documentation research and disposable local testing are authorized; see [Phase 5 implementation](PHASE-5-IMPLEMENTATION.md). Initial checkpoint excludes actual provider/archive access, real credential entry, personal access, correspondence, external delivery, real-cache activation, host changes, deployment, final PR, merge and release. Prior qualification budgets remain permanently spent. Every mandatory v1 requirement and conditional/provider/security/licensing gate remains in force; full v1 release is HOLD.

Date: 2026-11-29. Scope authorized: public, read-only research and public technical validation, no personal account access, registration, credential acquisition, application implementation or deployment. Status: public contract review complete with blocked empirical checks; Phase 0B pending separate authorization. This is not live integration qualification.

## Subsequent public validation — 2026-11-30 UTC (2026-11-29 US Eastern)

Maintainer executed the authorized standalone Python public-only validation harness on the intended Linux test environment and returned sanitized output. Start: 2026-11-30T00:31:38.418777+00:00. See [public validation evidence](PUBLIC-VALIDATION-EVIDENCE.md). The live public checks described below are no longer blocked: Steam reviews and ITAD US shop discovery returned HTTP 200 and passed limited contract checks; the pinned ProtonDB archive was downloaded and its archive structure and first 20 JSON records were inspected. The original Phase 0A research limits below remain historical. No authenticated endpoints, full dataset parse, provider permission determinations or application tests have been completed.

## Subsequent authenticated Steam validation — 2026-11-30 UTC

See [authenticated Steam validation evidence](STEAM-AUTH-VALIDATION.md). Owned-games and recently-played methods both passed limited live shape checks with a consenting profile. Platform-specific playtime and last-played field presence are documented; achievement validation was skipped. Personal counts and identifiers deliberately omitted. Original research gates below are historical; remaining privacy, error, semantics and other provider checks remain open.

## Subsequent authenticated ITAD validation — 2026-11-30 UTC

See [authenticated ITAD validation evidence](ITAD-AUTH-VALIDATION.md). All seven authorized requests returned HTTP 200 and passed limited shape checks: public US retailer discovery, three Steam AppID mappings, batched prices, general historical lows and Steam store lows. Three of five offers lacked DRM entries; overlap with Steam storefront offers is not established. No price values, secrets, account identifiers or network details published. Original Phase 0A research dispositions below are retained for provenance; this subsequent evidence supersedes the pending live checks for the tested paths only. D-010 conditions and outstanding failure, quota, comparability and scope tests remain in force.

## 1. Evidence levels and disposition

- D: official documentation reviewed.
- S: provider-published machine-readable schema retrieved and parsed, examples structurally inspected (not live response tests or full schema-conformance validation).
- M: public source repository metadata retrieved.
- C: community-discovered candidate, not a supported official contract or permission.
- B: public retrieval attempted but blocked by research tooling; no upstream status or availability inference.
- L: successful live endpoint response; none established in this exercise.

| Capability | Evidence | Proposed disposition |
|---|---|---|
| Inventory, recent activity | D | Adopt documented Steam methods; Phase 0B |
| Achievements | D | Adopt incremental; Phase 0B |
| Reviews | D/B | Adopt replacement IUserReviewsService; public local probe pending |
| ProtonDB exports | D/M/B | Adopt licensed path, inspect archive locally first |
| ProtonDB exact tier | C | Conditional; no permission or runtime qualification |
| Valve compatibility | D/C | Conditional, fallback link/unknown |
| Store metadata and artwork | C/D | Conditional; rights and access unresolved |
| Wishlist | C | Manual import available in design; automatic gated |
| ITAD | S/B | Selected D-010; local credentials, terms and live validation pending |
| IGDB | D | Optional; authenticated coverage and terms pending |
| ntfy | D | Optional; local delivery test pending |

## 2. Steam library and achievements

Sources: https://partner.steamgames.com/doc/webapi_overview ; https://partner.steamgames.com/doc/webapi/IPlayerService ; https://partner.steamgames.com/doc/webapi/ISteamUserStats ; https://steamcommunity.com/dev/apiterms .

Use HTTPS public api.steampowered.com; official documentation explicitly distinguishes publisher-only partner.steam-api.com (publisher key required, strict 403 limits). Service methods accept URL-encoded input_json; key and format separate. No publisher credentials. Phase 0B must establish successful requests with a standard authorized user key.

| Method | Parameters to validate | Candidate normalized fields |
|---|---|---|
| GET /IPlayerService/GetOwnedGames/v1/ | steamid uint64, include_appinfo true, include_played_free_games configurable, omit appids_filter for whole visible library | appid, optional name/icon, playtime minutes nullable, optional platform totals/last played only if actually returned |
| GET /IPlayerService/GetRecentlyPlayedGames/v1/ | steamid, count bounded or omitted | appid, recent playtime and optional total |
| GET /ISteamUserStats/GetPlayerAchievements/v1/ | steamid, appid, optional l | achievement identifier, unlocked state, optional unlock timestamp |
| GET /ISteamUserStats/GetSchemaForGame/v2/ | appid, key, optional l; validate key access/version | shared definitions, names and descriptions |

Owned-games access depends on visibility. Played free titles included only by flag; do not label all visible titles as paid entitlements. Single-game playtime method requires an app-associated key; do not use it as the core playtime source. Response field names beyond official input documentation are hypotheses to verify locally, not guaranteed contracts. Store SteamID64 as decimal text; preserve uint32 AppID and nonnegative integer minutes; reject malformed types, allow missing optional fields. Test duplicate AppIDs, ambiguous empty, hidden playtime, public/private or consent-revoked profile, error, unsupported achievements and no achievements. Never treat HTTP 200 alone as an authoritative snapshot; never delete notes on disappearance. Manual CSV/JSON import remains supported.

## 3. Steam reviews — change from original assessment

Critical correction: Valve's current official page https://partner.steamgames.com/doc/store/getreviews?l=english explicitly deprecates store.steampowered.com/appreviews/{appid}?json=1 and directs developers to https://partner.steamgames.com/doc/webapi/IUserReviewsService . Do not build a new adapter around the legacy endpoint. This supersedes the legacy review recommendation in PROVIDER-ASSESSMENT.md.

New method: GET https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/ with URL-encoded input_json. Anonymous access documented, lower rate limit than publisher-associated key; anonymous cache up to ten minutes, 429 on throttling. No publisher key needed. Use first page only, review_type=0 (all), languages=["all"], purchase_type=0 (Steam purchases) as proposed storefront-like scope, filter_offtopic_activity=true, small num_per_page (1 initially; zero not assumed supported). Record scope explicitly; validate parity against storefront, do not promise exact equality. filter enum 0 helpful, 1 recent, 2 updated, 3 funny. No success field; HTTP status and response validation required. query_summary includes total_positive, total_negative, total_reviews, review_score and review_score_desc on first page with all review types; distinguish page num_reviews and total_matching from score denominator. Keep aggregate only, discard author IDs/text immediately. Zero reviews is unrated; missing summary unavailable. Hardware filters (hardware_os, hardware_cpu, hardware_gpu, hardware_device_type, primarily_steam_deck) are an additional documented candidate for future hardware-specific review insight, not direct performance metrics or ProtonDB replacement. No mass review downloads.

Attempted a single public read for AppID 620 with one review page; research web interface reported inaccessible. Legacy endpoint read also inaccessible. No HTTP response or upstream status established. Locally repeat the documented anonymous new endpoint with minimal data; no credentials needed. Never print or commit reviewer records.

## 4. ProtonDB export evidence

Sources: https://github.com/bdefore/protondb-data ; https://github.com/bdefore/protondb-data/blob/master/reports/README.md ; https://opendatacommons.org/licenses/odbl/1-0/ ; https://opendatacommons.org/licenses/dbcl/1-0/ .

Directly retrieved repository head via GitHub metadata: commit beb766004cd58e386e59e85e86f5212728f86a63 dated 2026-11-02T04:27:00Z, message nov 2026 update, file reports/reports_nov1_2026.tar.gz. Pinned evidence: https://github.com/bdefore/protondb-data/commit/beb766004cd58e386e59e85e86f5212728f86a63 . Recent publication is established, not actual data freshness or coverage. Attempted public archive retrieval; binary fetch disabled by research interface, download not performed. Directory metadata web requests also inaccessible/restricted. No archive bytes, checksum, compression ratio, member listing, row count, schema or sample personally inspected.

Maintainer documents October 2019 questionnaire transition and February 2022 schema transition (March 2022 export onward): variant enum experimental/ge/native/notListed/official/older; protonVersion only for older; prior type omitted and dynamically calculated; extra optional responses customProtonVersion, launchOptions, triedOob, tinkerOverride, verdictOob. Do not assume all exports are disjoint monthly increments or complete snapshots. Need inspect pinned recent and boundary exports before choosing dedup or retention strategy.

Proposed local qualification (no account necessary): fetch only pinned public export on authorized host; record byte count, SHA-256, tar member names/types and uncompressed size limits; read members as streams without extraction or executing content; determine JSON/other representation, root shape, version fields, aggregate counts, min/max dates, app ID coverage, hardware fields and overlap with predecessor. Do not publish reporter identifiers or raw report bodies. Set resource bounds before full import, test corrupt archive, malformed row, duplicate/stale data and atomic replacement. Track ODbL/DbCL attribution, derivative/public-use obligations, provenance and separate cache; no bundled data. Exact tier summary endpoint remains community-discovered (https://www.protondb.com/api/v1/reports/summaries/{appid}.json), not qualified; no bulk calls. Locally derived compatibility evidence must not be represented as the official ProtonDB tier.

## 5. Valve compatibility, store metadata and artwork

Official compatibility criteria: https://partner.steamgames.com/doc/steamhardware/compat ; https://help.steampowered.com/en/faqs/view/7DD4-C618-182E-0E49 . Community discovery: https://steamapi.xpaw.me/IStoreBrowseService ; https://github.com/revadike/internalsteamwebapi/wiki/Get-Deck-Compatibility-Report .

Community sample for store saleaction/ajaxgetdeckappcompatibilityreport indicates wrapper success/results with appid, resolved_category and resolved_items, separate steamos_resolved_category and machine_resolved_category, and possibly frame fields. No live sample or permission established; numeric mapping (0 unknown, 1 unsupported, 2 playable, 3 verified commonly used) is candidate only, verify before using. Record independent platform assessments, reason tokens and unknown future enum; never map retrieval failure to unsupported. Do not infer Deck status from Linux support or ProtonDB. If access unresolved, link to official storefront, accept personal device notes and show unavailable.

Candidate store /api/appdetails returns app-specific success/data wrapper, type, genres/categories, platforms, image URLs and other fields in community documentation; IStoreBrowseService/GetItems another candidate. Neither supported public contract nor permitted automated usage established. No probes of unofficial endpoints undertaken. Do not implement enabled adapters until approved. Distinguish false from missing category/platform, app vs DLC/demo/tool, language and regional scope. Cover artwork URL display/cache rights remain open; placeholders and owned-game names/icons where permitted. Never copy commercial artwork into public source or tests. Validate authoritative store comparison for a small diverse set, including delisted and unsupported titles. Avoid HTML scraping, arbitrary remote URL fetch and unapproved redistribution.

## 6. Wishlist

Community reference https://steamapi.xpaw.me/IWishlistService documents GET GetWishlist/v1 with steamid and no listed key, GetWishlistItemCount/v1, and GetWishlistSortedFiltered/v1 with structured context, data_request, filters, start_index/page_size, sort_order and share_token affecting visibility. Some category/share methods require access keys; do not assume ordinary user key authorizes them. No live calls to a real Steam profile, no share tokens collected, no automated retrieval permission established. Candidate GetWishlist response items with appid, priority and date_added from community examples require qualification. Never use write methods. Public visibility != permission or consent. Manual AppID import, explicit membership and local target prices are the reliable baseline; filtered/share responses never authoritative whole-list snapshots. Preserve local notes and independently tracked entries. Test missing pages, duplicates, zero count vs private/error, revoked shares, category filters and purchase/removal. Treat share token as secret, never send to ITAD. Fallback link to Steam and manual list.

## 7. ITAD machine-readable contract

Successfully fetched and parsed provider-owned https://github.com/IsThereAnyDeal/API/blob/master/dist/openapi.json via GitHub read; OpenAPI info version 2.11.0; blob 876c6d55953b4977b62ffd8635290813d5627521; repo head 7be4a2c68faad323ba770bfd32e1d4dc4f9c7c3f. Pinned source https://github.com/IsThereAnyDeal/API/blob/7be4a2c68faad323ba770bfd32e1d4dc4f9c7c3f/dist/openapi.json . Parsed paths, auth schemes, request and response components and inspected existence/top-level shape of eight published response examples. Not full schema validation, no sample copied to repo. Direct docs.isthereanydeal.com returned 403 in web interface; indexed docs and parsed provider schema support conclusions. Anonymous shop-list URL attempted but research interface inaccessible; no live response. No account registration or API key.

Provider explicitly permits private personal use and retains competition restriction. D-010 selection stands; verify current terms/registration and resolve material ambiguity before live activation/distribution of enabled adapter. App registration https://isthereanydeal.com/apps/my/ . API key header ITAD-API-Key preferable to query key. Verified-email default 1000 requests/5 min documented, actual account quota in app setup; cache conservatively and honor Retry-After on 429; do not evade limits. No OAuth or ITAD account waitlist modification necessary. No internal endpoints or unstable endpoints needed for planned feature set.

| Method/path | Request and response contract from schema |
|---|---|
| GET /service/shops/v1 | country; unauthenticated documented; list id,title,deals,games,nullable update |
| GET /service/shops/map/v1 | unauthenticated documented; historical shop id/title map |
| GET /games/lookup/v1 | appid; key; object found:boolean, game object if found (UUID id, slug,title,type,mature,assets) |
| POST /lookup/id/shop/{shopId}/v1 | array of shop-native string IDs (example app/220), map each ID to UUID or null; optional auth documented; verify Steam shop ID and request limit before batching, do not assume 200 limit applies here |
| POST /games/prices/v3 | country, shops, deals, vouchers, capacity; body 1–200 UUID strings; array {id,historyLow,deals} |
| POST /games/overview/v2 | body 1–200 UUIDs; prices and bundles arrays; current nullable, lowest nullable (all covered stores even when current filtered) |
| POST /games/historylow/v1 | country; body 1–200 UUIDs; array {id,low} |
| POST /games/storelow/v2 | country, shops; body 1–200 UUIDs; array {id,lows} |
| GET /games/history/v2 | id,country,shops,since; history records timestamp/shop/deal (deal nullable); default past 3 months documented |

Price object amount (number), amountInt (integer), currency (three letters) all required. Use amountInt as provider-supplied integer and preserve original amount/currency; validate minor-unit semantics before assuming all currencies use two decimals. For US USD 3199 corresponds to $31.99 in documented example. Do not transform supplied data or affiliate URLs; derived local comparisons labeled separately. Deal contains shop{id,name}, price,regular,cut,voucher (nullable),storeLow(nullable),flag,drm array,platforms,timestamp,expiry(nullable),url. DRM item id,name. Current Steam shop can be identified by verified shop mapping; third-party empty/unknown DRM does not prove Steam activation. Edition/package, region, voucher and activation comparability must be verified; exclude unknown from strict recommendation. Preserve vouchers/conditions, default exclude vouchers for unconditional target alert unless user opts in; no auto purchasing. No invented shipping/tax. Expired/stale offer not actionable.

Prices historyLow has nullable all/y1/m3 fields. Historical low and per-store low records lack offer-level DRM and edition evidence beyond mapped game ID; history records also lack DRM. Thus provider-reported low is not necessarily a historical Steam-key-only price; do not compare as like-for-like unless scope proven. Overview explicitly returns lowest across covered stores even if shops filters current. Local observations under matching scope establish lowest observed since start, not all-time low. No price change on missing record; handle null, empty deals, omitted IDs and errors separately. Price history may contain a null deal (no offer); not zero price. Preserve verified links and attribution.

Recommended flow: deduplicate tracked AppIDs across authorized profiles; resolve and cache verified AppID→UUID mappings, consider bulk shop-ID lookup after testing; refresh current prices in chunks <=200 UUIDs per country/shop policy; history/store lows less frequently or on demand; no global catalog poll. For 100 mapped games, one country, six refreshes/day, six current-price requests/day versus 600 unbatched; mappings, historical endpoints, retries and separate scopes additional. Quotas not an entitlement to poll excessively. Never send SteamID/share token to ITAD. Fixture plan: found/not found, invalid UUID, 200/201 batch splitting, partial response, currency/amount precision, empty DRM, wrong edition, expired offer, voucher, null lows, history gap, history scope mismatch, 429, key error, stale suppression, duplicate alerts. Authenticated live validation pending.

## 8. IGDB and ntfy

Official https://api-docs.igdb.com/ documents POST /v4/external_game_sources (id,name), /v4/external_games (external_game_source,uid,game,platform,name,url), and /v4/game_time_to_beats (game_id,hastily,normally,completely,count,updated_at). Legacy category enum steam=1 is deprecated; resolve current source reference by name and verify uid representation rather than hardcode old enum. Durations seconds, submission count; count zero or missing duration unknown, no title-only automatic match. Optional client ID + OAuth bearer client-credentials via Twitch; 60-day token guidance, 4 requests/sec and 8 concurrent per docs. Confirm current terms, source mapping and coverage with optional separately authorized credentials; no mandatory Twitch account. IGDB data is not HLTB. Manual estimate/link fallback.

Official https://docs.ntfy.sh/publish/ and https://docs.ntfy.sh/config/ document publishing POST to a topic URL and Authorization: Bearer token. Opt-in admin-configured restricted topic, validated destination and TLS. In-app notifications remain independent; no default hosted endpoint or public topic. Delivery test is a write to external service, not authorized in 0A. Later send exactly one generic test message to consenting restricted topic and inspect status; no personal game information.

## 9. Shared integration contract for implementation planning

Define normalized result categories: success complete/partial, unavailable/private, not found, unsupported, auth required/denied, rate limited (retry time), transient failure, schema mismatch, disabled/not configured. Provider facts carry source, source version/endpoint, observed_at UTC, scope, freshness and provenance. Never convert failure/missing/unknown to zero or destructive delete. Provider data validated before transactional upsert; no network inside DB transaction; preserve last-known-good subject to consent/rights. Explicit identity mapping with conflict quarantine; do not match only names silently. Shared metadata keyed AppID/provider/locale; profile-specific records never exposed across profiles. Price scope includes country, currency, retailer/edition/activation and voucher policy. Worker enforces permission, quota, bounded concurrency and single-flight. No raw bodies, keys, personal IDs in public tests or logs. Synthetic contract fixtures independently authored; no live calls in hosted CI. Provider-specific gate before enablement, optional provider failure cannot stop core app. Security controls in approved D-011 apply.

## 10. Remaining validation plan and limits

Phase 0A completed source inspection to accessible extent; **not** a live pass. Blockers: web retrieval of public review and shop endpoints and binary archive disabled/inaccessible; exact quota, dataset contents, account visibility, actual response coverage and permissions not established. No use of real personal data, no app registration, no contacting providers, no modification or execution of third-party code, no application coding, no host changes. No formal legal determination.

Proposed next separate authorization:
- Local public-only residual checks: pinned ProtonDB archive metadata/content inspection, one documented anonymous review query, one documented anonymous ITAD shops query, sanitized summaries only. These may be done without user secrets, on an explicitly authorized host.
- Phase 0B Steam: locally obtain standard key following official terms; consenting owner profile; bounded one owned-games request and one recent-games request, one achievement-bearing and one unsupported/no-achievement title, record field types and counts only, verify privacy/empty behavior without changing settings unless separately authorized. No secrets in prompts, command arguments, logs, GitHub or evidence. Stop on auth/rate errors.
- Phase 0B ITAD: user registers app only after applicable terms review; local key; shop mapping, 2–3 known AppIDs plus unmatched case, small price/history/store-low batch; compare region/activation/edition and scope, account quota; no purchases, no ITAD account modifications.
- Conditional Steam store/Deck/wishlist: resolve permitted usage first, then separately authorize minimal non-personal or consenting read-only probes; defer if not resolved.
- Optional IGDB and ntfy: do not block core Phase 1, separately authorize and validate when scheduled.

No unresolved optional provider should block provider-independent core work after final requirements and explicit Phase 1 authorization. Do not claim live integration complete or enable a conditional provider on basis of this document. Final requirements and exact acceptance criteria remain pending.

## Phase 2B checkpoint, 2026-11-30

New public documentation/source/license research and synthetic implementation are recorded in [qualification proposal](PHASE-2B-PROVIDER-QUALIFICATION.md). Review replacement GetAppReviews v1, achievement v1/schema v2, Valve hardware criteria, pinned ProtonDB transition notes and ODbL/DbCL separately. Repository-tree metadata pins October 2026 predecessor; no archive was acquired. No live probe or personal-account request was made. Required anonymous review/dataset qualification and conditional metadata/artwork/Deck/personal achievement access gates remain HOLD. No source was silently waived or enabled.

## Authorized A+B results, 2026-12-01

[Measured results and failure record](PHASE-2B-QUALIFICATION-RESULTS.md) supersede the prior proposed execution state. Purchase enum0 is Steam-only;1 is all purchases. Eight exact anonymous probes completed; all denominators reconciled, page count1 differs from total, observed ratings8/9 had provider labels and responses advertised max-age600. No error/rate-limit/zero qualification claimed. No further A budget.

October immutable export verified (Git-object hash, full SHA256, safe regular member), but characterization stopped with a coarse ValidationError and cleanup; no November acquisition/full semantic or overlap findings. Remains HOLD pending an explicitly bounded diagnostic reacquisition. No undocumented provider probes. Valve overview establishes api.steampowered.com as public host and partner.steam-api.com as publisher-key-only; update synthetic achievement endpoints without a personal request or app activation. Store artwork/metadata, Valve Deck and official ProtonDB tiers remain conditional.

## Focused dispatch corrections, still pre-acquisition

[SC-4-06/07/08](PHASE-4-DISPATCH-CORRECTIONS.md) resolves the synthetic population/reporting/question findings under schema5 validation contract. Zero actual requests or new approval/reservation; prior unused528ae100 authority does not authorize corrected code. Real qualitative usefulness and final COMP-01/03/REC-01/Phase4 remain HOLD pending independent exact-code review and renewed finite approval. IGDB conditional deferral, manual estimates, C/D/spent-pricing and licensing gates remain unchanged.

## Actual restricted November outcome qualification — 2026-12-04

Renewed exactcd17aff approval was exercised once with0 retries, superseding previous unused528ae100 authority. [Sanitized actual report](PHASE-4-ACTUAL-NOVEMBER-QUALIFICATION.md) records verified fixed identities, exact structural populations, independent occurrence/canonical/generation/question/context reconciliation, bounded resources and all isolation/cleanup checks. The permanent private ledger is spent; no second acquisition. The narrow independently inferred2022 Linux desktop/streaming-host subset is useful for substantive review, while producer prompting/default/branch confirmation and handheld conclusions remain unresolved. No ordinary activation or public-use/licensing waiver; final COMP-01/03, REC-01 and Phase4 HOLD pending review.

## Final bounded qualitative acceptance

The maintainer independently accepts8dada3d technical and substantive COMP-01/03 PASS within supported Linux desktop/explicit Linux streaming-host engineering scope. [Final traceability](PHASE-4-FINAL.md) supersedes earlier pending-review HOLD recommendations only within that scope. The actual evidence/report stay unchanged, source semantics remain inferred and no ordinary selection/refresh or new acquisition is authorized. Final bounded PR/hosted review is authorized; all remaining conditional/licensing/production/v1 gates persist.
