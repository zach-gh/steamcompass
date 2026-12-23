# Discover in large libraries

REC-01 and UI-01 retain the 20,000 application cap after library and preference filters, before device evidence. When results exceed the cap, Discover keeps the filters and explains how to narrow across the entire profile. It returns no partial ranking, count or draw. Users can instead select an explicitly labeled group of at most 20,000 applications. Groups partition that profile by Steam AppID before any preference filters. Membership can shift after a library change. Group links cover first, adjacent, current and last groups, at most five links.

Score buckets retain AppIDs in ascending order for deterministic ties. Ranked pagination and the optional uniform draw use all eligible IDs in the selected scope. Only the page and draw load full personal records and explanations, under the same authorized transaction and time cutoff. Small page sizes now reach the last eligible game. Whole-library ranking or uniform random choice across more than 20,000 candidates remains outside this decision.

## Synthetic measurements

Run `PYTHONPATH=src:. .venv/bin/python tools/measure_discover.py`. Each case uses an authenticated in-process ranker with two overlapping libraries, local memberships, mixed statuses and priorities, session estimates, unknown types and compatibility explicitly allowed. Times cover 20 warm requests per case, a 20-card page plus a random draw when eligible. A separate request measures peak traced Python allocations. Figures exclude HTTP, rendering, fixture setup, native SQLite allocations and community evidence. Baseline used the same 10k and 20k query before the ranker change. These are local observations, sensitive to concurrent load.

| Profile | Scope | Eligible | Median ms | p95 ms | Peak traced bytes |
|---|---|---:|---:|---:|---:|
| 10k | Baseline | 10,000 | 49.98 | 64.47 | 15,696,724 |
| 10k | Whole | 10,000 | 19.27 | 19.88 | 527,842 |
| 20k | Baseline | 20,000 | 103.08 | 123.67 | 31,526,540 |
| 20k | Whole | 20,000 | 37.88 | 38.70 | 1,021,650 |
| 50k | Whole | Limit guidance | 38.60 | 39.06 | 818,209 |
| 50k | Group 1 | 20,000 | 40.01 | 41.26 | 1,022,987 |
| 50k | Group 2 | 20,000 | 39.44 | 39.88 | 1,023,231 |
| 50k | Group 3 | 10,000 | 20.80 | 21.09 | 529,199 |
| 50k | In progress, all groups | 10,000 | 39.43 | 40.00 | 529,687 |

These results do not qualify any provider or change previous evidence. Community projections remain separate and can still scale with the authorized profile. Recheck compatibility, latency and memory with any newly approved projection or changed evidence source.

## Rendered checks

A disposable guarded loopback installation with two overlapping 50,000-entry libraries was exercised through Brave (Chromium 159.0.8154.113) with reduced motion. The viewports were 1440×900, 1280×800 and 390×844. At each size the full-profile draw stopped at the limit with no partial cards. Tab from the focused results reached the personal filter link, then the first and second group controls. Enter opened the second group with 20,000 matches. Opening the first explanation by keyboard showed the 29-point total broken down as priority 15, in-progress 8 and session 6. The next page started at rank 21. The group draw retained its scope. Returning to the whole library and choosing in-progress gave 10,000 matches.

Initial visual inspection found identical styling on all three group controls and inconsistent thousands separators. The selected group now has a blue highlight alongside the existing group heading and accessible current-state marker. Result counts and the random pick now use consistent separators. Repeating the checks confirmed distinct selected styling and visible keyboard focus at each size, no horizontal page overflow, no page or console errors and no off-origin browser requests. This covers a single engine at simulated viewport sizes.
