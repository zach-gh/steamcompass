# Requirements — draft for maintainer review

## Approved direction

SteamCompass is a new public, independent application built from scratch. Steam Library Matrix is excluded as a codebase or foundation. The product helps users decide what they own, what runs on their devices, what to play, and when a desired game is a good purchase.

## Proposed v1 scope

| ID | Requirement | Proposed acceptance |
|---|---|---|
| LIB-01 | Steam library and playtime import | Owned games keyed by AppID; repeated sync is idempotent; private/unavailable responses are distinguished from valid empty libraries. |
| LIB-02 | Metadata and browsing | Cover/grid and sortable table; search and filters for genres, playtime, reviews, co-op, controller support and compatibility where data is available. |
| COMP-01 | Linux and Steam Deck | Display native Linux, ProtonDB and Deck status independently; include source, freshness and unknown values. |
| COMP-02 | Device profiles | Configurable desktop, handheld and streaming profiles; personal compatibility overrides and notes; no ungrounded FPS claims. |
| BACK-01 | Backlog | Manual statuses, tags, exclusions, saved searches and statistics; playtime is not completion. |
| REC-01 | Game picker | Filter and rank candidates by device, mode, preferences and backlog; explain scoring and allow random selection. |
| WISH-01 | Wishlist | Import or manually maintain wishlist; preserve local targets and notes across syncs. |
| PRICE-01 | Prices | Show current offers, currency, region, retailer, edition/DRM and historical-low scope; unknown or stale prices are labeled. |
| ALERT-01 | Notifications | Optional target price, historical low and material compatibility change alerts; persistent deduplication and history. |
| OPS-01 | Unattended refresh | Independent provider cadences, manual refresh, bounded requests, retries, visible health and last success. |
| OPS-02 | Persistence | Versioned SQLite migrations, transactional writes, consistent backup/restore, and restart recovery. |
| SEC-01 | Security | No credentials in source, frontend or logs; local-only default, authenticated LAN access when enabled, least privilege. |
| UI-01 | Responsive dashboard | Usable from desktop and mobile/handheld browsers; accessible labels and non-color-only status indicators. |
| CLI-01 | Operator CLI | Sync, status and diagnostics; optional library/deal queries. |

## Non-goals for initial release

No automatic purchases, Steam account modifications, DRM circumvention, mandatory cloud backend, mandatory LLM, exact hardware benchmark predictions, or full replacement of the Steam client.

## Later candidates

Multiple household profiles, Steam Families access, manual non-Steam ownership, duplicate purchase warnings, optional local Ollama and read-only MCP, client installation detection, achievements, completion-time estimates and anti-cheat enrichment. Priorities remain open.

## Open decisions

Profile privacy and import alternatives; single/multi-account v1 scope; price-provider terms and store scope; ProtonDB/Deck access and data licensing; notification transport; authentication model; final UI and stack; public release ambition. All external integrations require feasibility validation before commitment.
