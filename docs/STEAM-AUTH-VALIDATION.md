# Authenticated Steam validation evidence

Run date: 2026-11-30 UTC (November 29 US Eastern). Source: maintainer-provided sanitized output from the authorized local read-only validation harness, revision 2. The maintainer confirmed review of Steam API terms and authorized access to a consenting profile. No credentials, raw responses, SteamID, game identifiers, names, exact personal counts, timestamps of gameplay or per-game values are published here. The author did not independently execute the live test.

## Results

| Check | Result |
|---|---|
| IPlayerService/GetOwnedGames | HTTP 200, PASS_SHAPE |
| IPlayerService/GetRecentlyPlayedGames | HTTP 200, PASS_SHAPE |
| Response wrappers | Both present |
| Reported count vs returned count | Match in both responses |
| AppID validity and uniqueness | All returned identifiers passed harness checks; no duplicates |
| Achievement endpoints | Skipped; not validated |
| Credential persistence | None reported by harness |

First attempt stopped on local input validation without making API requests. Revised harness run completed. The evidence establishes a successful read of one consenting profile, not comprehensive validation of privacy, all entitlements, response semantics or rate limits.

## Observed field contract

Owned-games response: appid (integer), name (string), img_icon_url (string), playtime_forever (integer), playtime_windows_forever (integer), playtime_linux_forever (integer), playtime_mac_forever (integer), playtime_deck_forever (integer), playtime_disconnected (integer), rtime_last_played (integer) present on every returned game in this sample. Optional fields: content_descriptorids (list), has_community_visible_stats (boolean), has_leaderboards (boolean), playtime_2weeks (integer). Optional fields were not present on all records.

Recently played response: appid (integer), name (string), img_icon_url (string), playtime_2weeks (integer), playtime_forever (integer), playtime_windows_forever (integer), playtime_linux_forever (integer), playtime_mac_forever (integer), playtime_deck_forever (integer) present in all returned records in this sample. rtime_last_played and playtime_disconnected were not observed in the recent response.

Preserve independently nullable platform metrics, validate minute and timestamp semantics, zero sentinels and overlap before deriving aggregate statistics. Do not sum platform/disconnected counters as disjoint categories. Presence of community-visible stats does not prove achievement support or access. No positive recorded playtime does not establish never played or unfinished. Missing optional fields do not mean false or zero. A successful nonempty response does not establish visibility of hidden games, free-license semantics, Steam Families entitlements or purchases.

## Design implications

Use indexed and paginated library queries, shared AppID metadata, bulk transactional ownership updates and incremental bounded enrichment. Include large synthetic libraries (proposed 5,000 and 10,000 games) in acceptance tests without publishing personal library size or records. Preserve independent platform playtime and last-played evidence for device-aware filtering, with unknown states. Do not fetch achievements for the entire library synchronously; qualify with two selected titles when needed. Do not overwrite owned-game fields merely because the recent response omits them.

## Remaining gates

Authenticated core Steam ownership and recent activity limited live contract checks passed. Achievement endpoints, privacy/empty/error scenarios, schema version and timestamp semantics remain open; use synthetic tests for failure scenarios and separately authorized minimal live checks where needed. ITAD authenticated pricing/mapping remains pending. Conditional providers remain separately gated. No implementation, deployment or further account access authorized by this document.
