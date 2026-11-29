# SteamCompass — Phase 0 provider feasibility and selection report

Research date: 2026-11-29. Status: documentation assessment complete; recommendations pending maintainer review. No application code, credential acquisition, live API probes, account access, provider registration or external correspondence was performed. Source documentation was retrieved via public web research; accessible text may be cached. Findings are not legal advice, provider approval or measured integration results.

## Phase 0A update (2026-11-29)

See [Provider Technical Validation and Integration Contracts](PROVIDER-TECHNICAL-VALIDATION.md) for current contract evidence and residual validation gates. Valve now deprecates the legacy appreviews endpoint; use documented IUserReviewsService/GetAppReviews instead. The historical research below is retained for provenance; the newer contract supersedes its legacy review recommendation. ITAD schema 2.11.0 was parsed and recent ProtonDB export metadata verified; no live integration pass.

## Maintainer disposition (2026-11-29)

Following acceptance of this report, the maintainer selected ITAD for the initial small-scale personal self-hosted use case (D-010). Further planning may proceed without first contacting ITAD. The report below preserves the original research findings; the written-clarification sequencing recommendation is superseded by D-010. Selection is not provider permission: review applicable current terms and registration requirements and resolve material ambiguity before live activation or distribution of an enabled adapter. Reassess if adoption, scope or policies change. CheapShark is deferred. No provider contact, registration, live probes or coding have been authorized by this decision.

## 1. Executive recommendation

Proceed with the approved Python/FastAPI/Jinja2/HTMX/SQLite/TOML/Docker architecture. The core library, local backlog, profile-scoped preferences, deterministic recommendations, scheduler and in-app alerts are feasible without paid services. Provider-dependent features must be independently gated. No core application startup should require an optional integration or a paid subscription.

Status vocabulary: ADOPT = recommended documented/licensed path, subject to normal implementation validation; CONDITIONAL = candidate only, disabled until its permission/access/contract gate is resolved; DEFER = later or unresolved source; REJECT = unsuitable for the proposed method. No status authorizes coding.

| Capability | Recommended route | Status |
|---|---|---|
| Inventory/playtime/recent activity | Official Steam Web API, local user-provided key | ADOPT |
| Backlog/manual import/recommendations | Local records | ADOPT |
| Reviews | Documented Steam appreviews aggregate | ADOPT |
| Achievements | Official Steam user stats API, progressive enrichment | ADOPT |
| Proton community observations | ProtonDB licensed exports, versioned local cache | ADOPT |
| Exact ProtonDB tier | Community-documented summary endpoint | CONDITIONAL |
| Valve Deck/SteamOS/Machine rating | Permitted Valve compatibility retrieval, not yet confirmed | CONDITIONAL |
| Store categories, genres, native platform support | Steam appdetails or approved alternative | CONDITIONAL |
| Artwork | Permitted Steam-provided image URLs; placeholders | CONDITIONAL |
| Wishlist | Manual AppID/CSV/JSON first; Steam read-only import candidate | ADOPT manual; CONDITIONAL automatic |
| Retail prices/historical lows | IsThereAnyDeal preferred after written clarification | CONDITIONAL |
| CheapShark | USD/on-demand candidate after policy and offer validation | CONDITIONAL; not approved for autonomous polling |
| Steam-only current prices | Permitted Steam store access | CONDITIONAL |
| Completion time | IGDB game_time_to_beats, optional credentials | CONDITIONAL |
| HowLongToBeat scraping | No documented authorized public API identified | DEFER |
| SteamDB scraping | Explicitly disallowed by SteamDB | REJECT |
| In-app alerts | SQLite event/outbox records | ADOPT |
| ntfy | Optional authenticated HTTP publishing | ADOPT with privacy controls |
| Hardware-specific recommendations | Licensed community reports and personal observations | ADOPT evidence model; conditional coverage |
| Anti-cheat data | AreWeAntiCheatYet candidate, verify data license | DEFER |

## 2. Official Steam APIs

Sources (primary, consulted 2026-11-29):
- https://steamcommunity.com/dev/apiterms
- https://partner.steamgames.com/doc/webapi_overview
- https://partner.steamgames.com/doc/webapi_overview/auth
- https://partner.steamgames.com/doc/webapi/IPlayerService
- https://partner.steamgames.com/doc/webapi/ISteamUserStats
- https://partner.steamgames.com/doc/webapi/ISteamUser
- https://partner.steamgames.com/doc/features/auth
- https://help.steampowered.com/en/faqs/view/588C-C67D-0251-C276
- https://help.steampowered.com/en/faqs/view/1150-C06F-4D62-4966
- https://store.steampowered.com/subscriber_agreement/

**Inventory/playtime:** GetOwnedGames retrieves accessible owned games by SteamID64; include app info and played free games explicitly according to configuration. GetRecentlyPlayedGames provides recent activity. Use the public api.steampowered.com host with a standard user key, not the publisher-only host. Keep SteamID64 as a string at API/UI boundaries to avoid JS precision loss; AppID is the shared game identity. Treat playtime as minutes, nullable when not available. Verify actual response fields, last-played timestamp availability and per-platform playtime before promising them. Played free games do not represent paid ownership; distinguish them where evidence permits. Steam Families access is not guaranteed by ownership API. No claims of purchase price, transaction history, all entitlements or installation state from owned-games data.

**Credentials and privacy:** Valve documents standard user keys and a free Web API with 100,000 calls/day under its published terms; additional endpoint-specific limits may apply. Each installation/operator supplies its own credentials in accordance with key registration terms. Prefer key header when supported, TLS, log/trace redaction, no shared project key. Do not request Steam passwords, session cookies, or publisher keys. Profile owner consent required before sync, including when information is public. Private games and hidden playtime can make an accessible inventory incomplete. OpenID can verify identity, but is not authorization to read private game details. Do not require users to change privacy settings; offer manual import and explain visibility tradeoffs. No remote account changes.

**Rights:** Steam terms require user-requested retrieval, privacy notice for nonpublic data, disclosure of storage and countries, as-is/liability notices, confidential key handling and non-affiliation. Plan privacy notice, profile deletion, export and provider-specific purge; define backup retention and restore behavior after deletion. Obtain clarity where necessary for self-hosted distribution and unofficial access. Subscriber agreement has broad automation restrictions; do not infer permission for undocumented endpoints from visibility. Use documented authorized APIs and review terms before enabling other automated access.

**Reconciliation:** An HTTP 200 with an empty object, missing games or missing counts must not erase existing library. Store last successful observation and completeness state. A complete snapshot can identify missing records, but a privately hidden game is not necessarily refunded. Mark no longer visible or pending reconciliation, not confirmed unowned, and retain local notes unless user requests deletion. Distinguish unavailable, unknown, stale, not applicable and actual zero. Avoid inferring completion from playtime. Synthetic tests: repeated import, true empty vs ambiguous empty, hidden playtime, duplicate AppIDs, profile isolation, failed response, private game disappearance, free game, removed title, interrupted transaction.

**Achievements:** GetPlayerAchievements and GetSchemaForGame are documented. Use user/game records separately from shared definitions; report unlocked and total only when denominator and coverage are established. Hidden, unsupported, private, removed, no-achievement and zero-unlocked states distinct. Some games expose no useful stats. Prioritize recent/selected games, stagger full refresh, avoid storing irrelevant stats. Validate key eligibility and several game types during authorized pilot.

## 3. Steam reviews, metadata and artwork

Primary:
- https://partner.steamgames.com/doc/store/getreviews
- https://partner.steamgames.com/doc/webapi/IStoreService
- https://partner.steamgames.com/doc/store/assets/libraryassets
- https://partner.steamgames.com/doc/store/assets/rules
Secondary discovery only:
- https://steamdb.info/blog/store-prices-api/
- https://steamapi.xpaw.me/IStoreBrowseService

**Reviews (ADOPT):** Documented store.steampowered.com/appreviews/{appid}?json=1 returns query_summary with positive/negative totals and review score description. Fetch aggregate only, minimize returned reviews, do not retain reviewer identifiers or review text. Record purchase type, language, off-topic policy, date and denominator so the score is interpretable; use same scope for comparison. Zero reviews is unrated; unavailable is unknown. Exact storefront score parity requires validation.

**Metadata (CONDITIONAL):** Community-documented store /api/appdetails supports categories, genres, platforms, package/price data and artwork fields; no stable public documentation or quota confirmed. IStoreService/GetAppList is documented but is a catalog/change-discovery candidate, not proof of detailed metadata access with a standard key. Validate permitted access before enabling appdetails or other store browse calls. Do not scrape HTML by default. Use explicit category identifiers and localized labels; distinguish local co-op, online co-op, shared/split-screen, competitive multiplayer, Remote Play Together, controller support; missing category is unknown, not necessarily unsupported. Native Linux platform flag is not a performance guarantee. Game, DLC, demo, tool, soundtrack and bundle are different entities; preserve type; default backlog excludes non-games with reversible filter. Metadata shared across profiles; locale-aware caching and conditional requests if supported. Manual fields/links and optional IGDB enrichment as fallback. Validate delisted titles, free games, DLC, localized category labels and missing fields.

**Artwork (CONDITIONAL):** Use permitted image URLs returned by provider; publisher asset guidelines describe dimensions/purpose, not a blanket redistribution grant. No copied commercial art in public source, release images, fixtures or screenshots; original SteamCompass assets and synthetic placeholders only. Validate display, caching, hotlinking and attribution rights before release. Lazy load, use placeholders for unavailable art, restrict remote schemes/hosts and prevent arbitrary server-side URL fetches or browser tracking where practical. Any proxy/cache is subject to provider rights and SSRF safeguards.

## 4. Valve compatibility data

Primary:
- https://partner.steamgames.com/doc/steamhardware/compat
- https://www.steamdeck.com/en/verified
- https://help.steampowered.com/en/faqs/view/7DD4-C618-182E-0E49
Secondary:
- https://steamapi.xpaw.me/IStoreBrowseService
- https://www.gamingonlinux.com/2023/07/valve-adds-ability-to-see-steam-deck-verification-in-desktop-steam/

Valve documents Verified, Playable, Unsupported and Unknown and now describes separate Steam Deck, Steam Machine and other SteamOS ratings. The storefront displays official ratings and reasons, but no supported general-purpose public compatibility retrieval contract was established. Candidate store saleaction/ajaxgetdeckappcompatibilityreport and IStoreBrowseService/GetItems are undocumented/community-discovered; no live validation or permission established. Conditional only. Model compatibility by AppID, platform, rating, reasons, observed_at, source and evidence; retain raw category only when permitted; unknown enum must not map to unsupported. Distinguish Valve Unknown (unreviewed) from failed/unavailable retrieval. Link to official game page if automated access cannot be established. Compare against official pages for representative ratings before enabling. Do not generalize SteamOS/Deck ratings to arbitrary Linux or performance predictions.

## 5. ProtonDB and hardware evidence

Primary:
- https://github.com/bdefore/protondb-data
- https://github.com/bdefore/protondb-data/blob/master/reports/README.md
- https://www.protondb.com/
- https://www.protondb.com/contribute
- https://opendatacommons.org/licenses/odbl/1-0/
- https://opendatacommons.org/licenses/dbcl/1-0/
Secondary endpoint discovery:
- https://github.com/whtsky/skills/blob/main/skills/protondb/SKILL.md

**Licensed exports (ADOPT):** Maintainer's report exports are ODbL; individual contents DbCL. Acquire at runtime from published exports, with attribution and license notices, avoid redistribution in source/images. Public use/redistribution of derivative databases or produced works can invoke attribution, share-alike and database access obligations. Separate logical/physical cache, record upstream version, retrieval date, provenance and transformation; keep proprietary/other provider data separate. This is not a guarantee of compliance: review public exports/backups/produced works before distribution. Software MIT license remains separate. Export freshness, sizes and coverage not measured; historical report schemas changed in 2019 and 2022. Parse versions explicitly; quarantine malformed records, verify archives safely (no path traversal, decompression bounds), atomic cache replacement and rollback. Do not download entire history unnecessarily; choose appropriate recent snapshot/window after reviewing actual export organization and overlap.

**Exact tier (CONDITIONAL):** Community-documented https://www.protondb.com/api/v1/reports/summaries/{appid}.json may expose published tier and confidence. No official supported API/automated request policy found; confirm permission, freshness and fields before recurring use. An export-derived score is not ProtonDB's official tier; maintainer describes deduplication and eligibility rules, and older exports lack calculated fields. Prefer distinct SteamCompass evidence summary, report counts, date range and link to ProtonDB. Missing report is unknown, not Borked. Keep native Linux independent.

**Hardware evidence:** Match device type, GPU vendor/model, Proton variant, distribution and recency only when reported. Use minimum evidence thresholds, show sample size and dates, distinguish successful launch from gameplay and conflicting evidence. Do not infer FPS or guarantee performance. Personal device observations override recommendation context but not source data. Treat report text/launch options as untrusted display-only data; never execute them. Minimize reporter identifiers; prefer aggregate evidence. Anti-cheat separate, mode-dependent and time-sensitive. AreWeAntiCheatYet (https://github.com/AreWeAntiCheatYet/AreWeAntiCheatYet) offers a community games list; verify data-specific license and rights before integration (a repository issue questions applicability to games.json). No anti-cheat bypass advice.

## 6. Wishlist

Primary:
- https://help.steampowered.com/en/faqs/view/0CAD-3B4D-B874-A065
- https://help.steampowered.com/en/faqs/view/588C-C67D-0251-C276
- https://store.steampowered.com/news/29129/ (Steam wishlist categories and sharing announcement)
Secondary:
- https://steamwebapi.azurewebsites.net/ (IWishlistService)

Manual local wishlist is reliable and should exist independently of Steam. Candidate read-only IWishlistService/GetWishlist/v1 and GetWishlistSortedFiltered/v1 are community-documented, not in retrieved official public Web API reference. Do not rely on legacy wishlistdata URL or assume stable response/pagination. Valve's July 2026 wishlist improvements include categories and share links that may expose even private lists to link holders; a filtered/category share is not authoritative for the whole wishlist. Explore only after permission and privacy review. Treat share token as secret; no logging or transmission to price services. No browser session scraping, passwords or Steam write calls. Import explicit AppIDs/CSV/JSON with validation, preview and confirmation. Separate source memberships from manual tracking, preserve targets/notes and user exclusions; distinguish filtered, partial and authoritative snapshots. Keep manual watch on removed or acquired games only according to explicit user preference. Tests: pagination/duplicates, private and empty lists, revoked shares, changed category, failed response, purchased game, manually tracked entry.

## 7. Pricing: major release gate

### IsThereAnyDeal (ITAD) — preferred conditional candidate

Primary:
- https://docs.isthereanydeal.com/
- https://github.com/IsThereAnyDeal/API/blob/master/dist/openapi.json
- https://isthereanydeal.com/shops/
- https://isthereanydeal.com/contact/stores/

Provider documentation offers app registration/API keys, shop ID lookup, country-aware offers, historical-low endpoints, DRM data and retailer information. Its shop policy focuses on authorized resellers. These fit the requirements substantially better than a raw store-price feed. However, terms prohibit apps considered competitors and helping competing services; public availability does not override this. Preserve supplied prices and attribution/affiliate URL tags; do not substitute links in violation of terms. App-specific quotas are shown in setup; exact applicable limits, pricing/approval, allowed caching, derived alert logic and distribution of self-hosted BYOK adapters remain unverified. The direct docs page returned 403 to one retrieval, but indexed text and provider-maintained OpenAPI mirror supported the terms finding. Obtain written clarification before implementation/activation for the public open-source application, its unattended multi-profile polling, target/historical-low alerts, cache/retention, and outbound links. No registration or contact has occurred.

### CheapShark — conditional fallback, not automatic replacement

Primary: https://apidocs.cheapshark.com/

Documented free unauthenticated API, AppID search, game lookup, current deals and historical cheapest prices. USD only. Requires descriptive User-Agent and CheapShark redirect links; respect affiliate requirements. 429 and Retry-After; docs discourage excessive automated catalog caching and favor user-driven requests. No published numeric quota established. Ask whether bounded wishlist-only background polling and local cache are allowed before scheduling. Confirm retailer allowlist and offer-level Steam activation/region/edition evidence; game-level Steam AppID does not prove every store offer is a Steam key. Historical cheapest may not be equivalent to Steam-key-only low. Do not label unmatched history as comparable or silently substitute currencies. If approved only for on-demand use, no unattended monitoring via this adapter.

### Steam direct and other options

Candidate /api/appdetails price_overview is undocumented, not an approved rate limit or guaranteed regional/package contract. Validate permitted use and package/edition matching before polling. Steam's own wishlist notifications remain a useful external fallback. SteamDB FAQ (https://steamdb.info/faq/) explicitly disallows scraping and does not offer a general public API; reject automated scraping, allow ordinary user-facing links. No paid provider or gray-market scraper is acceptable.

### Price model and acceptance

Price identity: AppID plus provider product/offer/package ID, edition, retailer, region, currency, activation/DRM, observation timestamp and offer validity if available. Integer minor units plus currency; do not float round. Preserve original provider values/links, distinguish sale discount, tax/fees unknown, membership/coupon restrictions and bundles. Allowlist authorized stores; exclude unknown activation, wrong edition, wrong region or non-Steam products from strict Steam-key comparison. Show unknown separately rather than presenting cheaper wrong product. Historical lows must identify provider, shop set, edition/region/currency/activation scope and observation period; if scope cannot match, label provider-reported low separately. Local history means lowest observed since tracking began, never all-time low. Compare compatible observations only. Support manual target prices and links before provider approval; no fabricated prices, purchase actions or guaranteed alerts. If no approved source supports autonomous prices, Phase 3 remains gated; core release can proceed after maintainer reviews deferral.

Tests: base vs deluxe vs DLC, regional restrictions, multi-DRM, wrong retailer, free vs missing price, expired deal, historic low with mismatched scope, first observation, exact target boundary, stale prices, repeated sale, currency precision, 429 and cache retention. Provider request must not include SteamID, share tokens or other profile data unless necessary and explicitly consented.

## 8. Completion estimates

Primary: https://api-docs.igdb.com/ (Game Time To Beat, External Game, authentication, rate limits, FAQ and partnership sections).

IGDB has a documented game_time_to_beats endpoint with three average durations in seconds (hastily, normally, completely), sample count, IGDB game ID and update date. This is a better first candidate than scraping HowLongToBeat. External game mappings can support Steam AppID matching; verify Steam source identifiers and edition/version coverage. Use exact mappings where possible; unresolved/ambiguous matches require confirmation. Display IGDB source, count, dates, estimates and unknown; do not represent as HLTB or predict session length from total completion time. Coverage not measured.

IGDB documents free non-commercial access, Twitch developer registration with 2FA, confidential client credentials and OAuth client_credentials; documented limit 4 requests/sec, 8 concurrent. FAQ encourages caching and indicates free commercial access through a partnership; confirm applicable terms and attribution for public self-hosted distribution, no embedded shared secret. Twitch developer agreement full text not successfully retrieved in this review; review before adoption. Conditional optional integration; no mandatory Twitch account for core. Do not distribute IGDB datasets without permission. HLTB has no official public API identified; community wrappers use website internals and third-party proxy does not establish rights. Defer unless explicit authorized source becomes available. Manual estimates, unknown and user-facing links are adequate fallback.

## 9. Notifications

Primary:
- https://docs.ntfy.sh/publish/
- https://docs.ntfy.sh/config/
- https://docs.ntfy.sh/privacy/
- https://docs.ntfy.sh/terms/

Local notification center uses persistent event records and per-profile read state, rules and outbox; no external dependency. ntfy supports HTTP publishing, auth tokens and self-hosted access control. Hosted anonymous topics are publicly accessible; opaque topic names alone are not privacy. Use authenticated restricted topic, TLS, least-privilege publish token, secret redaction, opt-in delivery and generic message content by default. Hosted docs list 250 messages/day; quotas may change, no paid tier required for core. For self-hosted iOS timely push may require upstream poll notification and phone reachability; document separately, do not promise mobile background delivery with LAN-only server. Validate access and terms before enabling external delivery. Outbound ntfy URL is admin-only, validate destination and protect against SSRF. Retry bounded; local in-app event remains available when delivery fails. Exactly-once external delivery cannot be guaranteed after ambiguous timeout; persistent event ID, best-effort dedup and explicit retry state. Alert transitions only on fresh credible observations; no repeat on every sync. Baseline first import does not emit mass alerts unless opted in. Compatibility improvements require same source/platform and meaningful transition, not a new unknown observation.

## 10. Cross-cutting design and resource feasibility

Shared game metadata cache by AppID/provider/locale; profile records separate. Pricing shared by eligible region/currency/product scope, not user identity. One scheduler instance or durable lease, transactional short writes, bounded queue, persisted next due/last success, exponential backoff with jitter, honor Retry-After, circuit break on authorization failure, manual refresh respects throttling. Never use proxies/account rotation to evade limits. No calls simply to fill whole Steam catalog. Cache only permitted data; policy-aware expiration and purge. Use last-known-good display for transient outage, but stop alerts on stale data and purge when rights or consent require it. Avoid unbounded retries/initial enrichment; allow cancel/resume, cap per-provider workload, show progress and degraded states. Provider network calls outside DB transactions.

Illustrative workload (not a benchmark): 3 profiles, 1000 unique games and 100 distinct wishlist games. Two library syncs per day = 6 owned-game calls (plus optional recent activity). A per-title weekly metadata pass averages roughly 143/day; achievement full refresh scales with owned game/profile pairs and must be staggered. Six price checks daily could require 600 per-game requests or far fewer with permitted batch endpoints; this is why provider permission and batching matter. Deduplicate shared requests and avoid aggressive polling. Proposed intervals remain configurable upper frequency targets subject to provider limits and approvals; no universal quota inferred for undocumented APIs.

Python/FastAPI/Jinja2/HTMX/SQLite is sufficient for local server-rendered responsive UI with paginated indexed queries, background jobs, lazy artwork and no compulsory LLM. Docker Compose deployment on always-on Linux, portable to Unraid, local filesystem persistent volume, consistent SQLite backup, tested restore; no host-specific addresses or personal details in public docs. Resource limits to measure later (cold import, steady state, large fixture, archive storage, memory/CPU/disk). No performance numbers claimed.

Security follow-up before LAN deployment: application accounts distinct from Steam IDs, owner/admin vs profile permissions; deny cross-profile reads/writes including IDs/exports and notifications, server-side authorization; first-run setup, Argon2id passwords or vetted authentication, secure server sessions, CSRF protection for HTMX writes, XSS escaping, rate-limited login, TLS via local reverse proxy; restrict bind/publish on host, validate actual Docker firewall behavior and prohibit public exposure. No Docker socket or privileged container; non-root, least privileges, narrow writable volumes. Secrets not embedded in logs, backups or CI. Use hosted CI with synthetic fixtures, no untrusted workflows with secrets. Sources: https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html ; https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html ; https://docs.docker.com/engine/network/port-publishing/ ; https://docs.docker.com/engine/network/packet-filtering-firewalls/ . Detailed threat model and auth design still pending.

## 11. Proposed validation gates and order

1. Documentation-only report reviewed; record approval or revisions to recommendations. No provider is authorized by the report alone.
2. Confirm Steam terms/privacy/key eligibility and user consent design; validate documented endpoints with a separately authorized consenting test account and protected local secrets, no sensitive evidence in public issues.
3. Confirm ProtonDB export format, freshness, license notices, lawful processing and archive bounds; separately confirm exact-tier endpoint permission. Compare aggregate evidence against official site without claiming identical algorithm.
4. Resolve permitted Valve compatibility, store metadata/artwork and wishlist access; manual/link/unknown fallback if not approved. Test representative app types and privacy/partial snapshots.
5. Obtain ITAD clarification (or approved alternative) before pricing adapter coding/polling; confirm quotas, offer mapping and history scope. CheapShark contact if intended automated use. Keep provider disabled until resolved. No obligation to delay unrelated Phase 1 work once its own gates are met and maintainer authorizes it.
6. Validate optional IGDB access, coverage and agreement; optional ntfy restricted test topic; no mandatory paid accounts.
7. Finalize security/authentication specification, profile consent/purge, provider policy registry, versioned requirements/acceptance tests and explicit bounded Phase 1 authorization. Live checks opt-in, minimal, redacted, never in default CI. For each provider retain dated evidence and disposition (adopt, conditional, defer, reject). Recheck terms before release and on changes.

## 12. Limitations and unresolved decisions

No live API response, quota test, measured coverage, data sample, account-specific visibility, endpoint availability, actual runtime performance or provider consent was established. Public web text for some documentation was indexed rather than directly accessible; verify current terms before provider enrollment. Exact Steam compatibility and wishlist endpoints are not supported contracts in retrieved official references. Artwork rights, ITAD competitive-use permission, CheapShark background polling, IGDB/Twitch agreement and ProtonDB summary usage remain unresolved. No formal legal opinion. Do not silently drop the approved features: present the resulting limitations and seek maintainer approval for deferrals or fallback-only release. Phase 0 remains open; no implementation or deployment authorized.
