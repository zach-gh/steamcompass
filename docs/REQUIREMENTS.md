# Requirements — original agreed product direction

Current execution-readiness continuation: maintainer accepted `dba910a` SC-5-01/02/03 engineering closure, the bounded exact-image eleven-CVE applicability decision and narrow conditional E-3/E-6 exceptions. Actual fixed-origin S-1/R-1/A-1 transport/terminal tools and offline C-1 operational build/retention are prepared with authored fixtures. All eight approved strict-SSH Mojito reads completed; Docker/Compose commands were unavailable in the approved shell. See [consolidated readiness and requirement register](PHASE-5-EXECUTION-READINESS.md). Full production/security and v1 remain HOLD. No actual provider/archive/key/personal access, correspondence/delivery, ordinary cache activation, host changes/deployment, final PR/merge/release. Prior budgets remain permanently spent.

The accepted consolidated release allocation and acceptance matrix is [v1.0 requirements and implementation acceptance specification](V1-ACCEPTANCE-SPEC.md). It supersedes the detailed proposals and open release-allocation questions below. The original feature direction is preserved for traceability. D-011 security is accepted; core Steam and ITAD limited live checks passed; remaining provider tests are allocated to relevant development phases. No implementation authorization is implied.

## Approved direction

SteamCompass is a new public, independent application built from scratch. Steam Library Matrix is excluded as a codebase or foundation. The product helps users decide what they own, what runs on their devices, what to play, and when a desired game is a good purchase.

The maintainer has agreed in principle to the original fourteen-feature product set and a polished, modern, dark-mode gaming dashboard (2026-11-29). This is approval of product direction, not verification of provider availability, final release allocation, or permission to implement.

## Approved operating requirements (2026-11-29)

- Design for multiple Steam profiles from inception. Separate shared game metadata from profile-specific ownership, playtime, achievements, wishlist, notes, preferences and alerts. Profile selection is not authentication; define application-user access and isolation before LAN release.
- Cover Steam and authorized retailers offering Steam-activated keys. Verify activation, edition, region, currency and provider terms before comparing prices.
- Provide configurable unattended synchronization and an in-app notification center, with optional ntfy delivery.
- Support secure LAN operation without public exposure by default, Docker Compose on an always-on Linux host, and portability to Unraid.
- Design for general public adoption without requiring paid APIs, subscriptions or AI services. Optional AI remains a future enhancement.
- Use Python, FastAPI, Jinja2/HTMX, SQLite and TOML.

## Proposed v1 scope

| ID | Requirement | Proposed acceptance |
|---|---|---|
| LIB-01 | Steam library and playtime import | Owned games keyed by AppID; repeated sync is idempotent; private/unavailable responses are distinguished from valid empty libraries. |
| LIB-02 | Metadata and browsing | Cover/grid and sortable table; search and filters for genres, playtime, reviews, co-op, controller support and compatibility where data is available. |
| COMP-01 | Linux and Steam Deck | Display native Linux, ProtonDB and Deck status independently; include source, freshness and unknown values. |
| COMP-03 | Hardware-specific suitability | Display relevant community observations with hardware, date and confidence where available; never imply measured FPS or guaranteed compatibility. |
| LIB-03 | Achievements | Show unlocked/total and progress where permitted and supported; distinguish unavailable data from zero progress. |
| LIB-04 | Completion-time estimates | Show sourced estimates and matching confidence where lawful and available; label estimates and unknown values. |
| COMP-02 | Device profiles | Configurable desktop, handheld and streaming profiles; personal compatibility overrides and notes; no ungrounded FPS claims. |
| BACK-01 | Backlog | Manual statuses, tags, exclusions, saved searches and statistics; playtime is not completion. |
| REC-01 | Game picker | Filter and rank candidates by device, mode, preferences and backlog; explain scoring and allow random selection. |
| WISH-01 | Wishlist | Import or manually maintain wishlist; preserve local targets and notes across syncs. |
| PRICE-01 | Prices | Show current offers, currency, region, retailer, edition/DRM and historical-low scope; unknown or stale prices are labeled. |
| ALERT-01 | Notifications | Optional target price, historical low and material compatibility change alerts; persistent deduplication and history. |
| OPS-01 | Unattended refresh | Independent provider cadences, manual refresh, bounded requests, retries, visible health and last success. |
| OPS-02 | Persistence | Versioned SQLite migrations, transactional writes, consistent backup/restore, and restart recovery. |
| SEC-01 | Security | No credentials in source, frontend or logs; local-only default, authenticated LAN access when enabled, least privilege. Detailed accepted SEC-02 through SEC-09 requirements and acceptance tests: [security specification](SECURITY-PRIVACY.md). |
| UI-01 | Responsive dashboard | Polished, purpose-built gaming interface; dark mode by default; responsive desktop, handheld and mobile layouts; accessible labels and non-color-only status indicators. See [UI design brief](UI-DESIGN.md). |
| CLI-01 | Operator CLI | Sync, status and diagnostics; optional library/deal queries. |

## Approved feature direction and provider candidates

| Capability | Candidate source | Dependency risk / release consideration |
|---|---|---|
| Steam inventory and playtime | Official Steam Web API | Validate account visibility and credentials. |
| Backlog analysis | Local database | Core; user-defined completion statuses. |
| ProtonDB ratings | Permitted community endpoints or data exports | Validate terms, availability, freshness and licensing. |
| Steam Deck compatibility | Steam compatibility data | Validate access method; independent of ProtonDB. |
| Cover artwork | Steam CDN or permitted metadata URLs | Validate reuse/caching rights. |
| Wishlist sync | Undocumented Steam endpoint | Validate stability and privacy; manual fallback. |
| Current sale prices | Steam or authorized pricing API | Region, edition, activation and currency must match. |
| Historical lowest prices | Authorized third-party API or local price observations | Clearly distinguish historical scope and time coverage. |
| Co-op/multiplayer classification | Steam store metadata | Distinguish local, online and other modes; allow unknown. |
| Steam user reviews | Steam review data | Show score, count and date where available. |
| Achievements | Steam API, subject to access | Planned; unsupported titles and private data are not zero. |
| Completion-time estimates | Permitted third-party data | Planned; conditional on lawful, reliable access and title matching. |
| Hardware-specific performance | Relevant community reports | Planned; evidence-based qualitative suitability, not synthetic benchmarks. |

Inventory and playtime are listed together here but are distinct approved capabilities. All fourteen capabilities remain product targets; integration-dependent features may be deferred if feasibility is not established, with maintainer review. Exact delivery priority remains open.

## Non-goals for initial release

No automatic purchases, Steam account modifications, DRM circumvention, mandatory cloud backend, mandatory LLM, exact hardware benchmark predictions, or full replacement of the Steam client.

## Later candidates

Shared-library access through Steam Families, manual non-Steam ownership, duplicate purchase warnings, optional local Ollama and read-only MCP, client installation detection and anti-cheat enrichment. Priorities remain open.

## Open decisions

Profile privacy and import alternatives; exact multi-profile access controls and authentication model; provider terms, availability, licenses and rate limits; UI details; provider-specific acceptance criteria and release allocation. All external integrations require feasibility validation before commitment.
