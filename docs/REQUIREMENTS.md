# Requirements — original agreed product direction

**D-067 · 24 December 2026** · [Persistent private beta](phase-5-beta/persistent.md) follows the operator-verified S-2 pass. Remove price monitoring, targets, price history, commercial offers, deal alerts and pricing-provider qualification from all releases. Keep manual wishlist management, notes, imports and compatibility notifications. This supersedes prior price requirements, including provisional v1.1. Historical records and legacy data remain intact.

**D-065 · 23 December 2026** · [Two operating models and current qualification matrix](phase-5-beta/README.md). Prioritize a single private owner. Qualify public self-hosting separately. Retire the household operating track while retaining multi-profile functionality and synthetic security tests. [E-1, E-2, E-4 and E-5 fallbacks](V1-ACCEPTANCE-SPEC.md#approved-conditional-fallbacks) are accepted. D-064 and the operational holds remain. Earlier scope and experimental authority below are historical where superseded.

**Current scope under [D-064](V1-ACCEPTANCE-SPEC.md#current-release-allocation)** · The earlier provider list describes product direction. Ordinary Steam library sync, aggregates, community compatibility and non-pricing alerts remain v1.0 obligations. Preserve manual wishlist import and personal notes.

Current S-1 results checkpoint: accepted R-1 remains PASS_FINITE_AGGREGATE/spent. Exact approved `752fcd1` S-1 completed two normalized complete responses/zero retries and protected owner comparison; authority permanently spent. Seven additional nonprivileged plus three operator-admin firewall reads completed. See [S-1 results and infrastructure review](PHASE-5-S1-RESULTS.md). Preserve1179 prior cases/v1-v21/locks/contracts/history/security decisions/E-3/E-6. No ongoing personal/provider access, A-1/C-1, activation, host change/deployment, PR/merge/release; full production/security/v1 HOLD.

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
| PRICE-01 | Prices · provisional 1.1 | Show current offers, currency, region, retailer, edition/DRM and historical-low scope; unknown or stale prices are labeled. |
| ALERT-01 | Notifications | Material compatibility alerts with persistent deduplication and history. Saved pricing preferences in 1.0, automatic target and historical alerts provisionally in 1.1. |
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
