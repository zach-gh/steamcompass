# Synthetic reliability and application evidence

23 December 2026 · Compared with `2685e95`. No schema, dependency, deployment or external integration changes. No real users, provider operations, notification delivery or operational qualification. The retained first-start artifacts and their acceptance boundaries remain separate.

## Concurrent household

[Reproduction tool](../../tools/measure_sustained.py) · Run with assertions enabled from the checkout under the ordinary test account on compatible local disposable storage.

```sh
PYTHONPATH=tests/network_guard:src:. .venv/bin/python -m tools.measure_sustained --days 21 --seconds 120 --size 10000
PYTHONPATH=tests/network_guard:src:. .venv/bin/python -m tools.measure_history
```

Two assigned standard users share 10,000 AppIDs with profile-specific imported names. One has 12 additional games. Each simulated day advances the clock beyond session idle expiry, rejects both old tokens, logs in again, reconstructs the services and runs simultaneous authenticated library, filtered search and recommendation loops. The writer alternates profiles, checks single-flight submission, changes private backlog metadata inside a mocked request, commits 500 observations and replays a 500-game manual update twice. It adds a wish and evaluates a synthetic target below threshold, a repeat, a failed high, another low and a valid rearm. Each day checks exactly one additional event and none on the other profile.

Scheduled backup and retention run after writes while readers can continue. The second tick must do nothing. Verify the latest bundle, checked data and foreign keys in both databases, exact distinct library counts, notes, tags and retention. Three daily copies exercise rotation quickly. The default remains 14. Compare with [interruption and isolated restore evidence](../phase-5-offline/recovery.md). This run tests re-opening services and worker interruption. It does not measure a full web server restart, host failure or a real multi-week soak.

| Run | Duration and CPU | Successful browse / filter / Discover · p95 ms | RSS and main DB growth |
| --- | --- | --- | --- |
| [14 simulated days](household-14.json), initial in-process lease abandonment | 300.03 s, 154.30 CPU s | 7,243 / 8,684 / 1,457 · 8.84 / 11.42 / 38.32 | 105.97 → 114.11 MiB, 13,578,240 → 15,187,968 bytes |
| [21 simulated days](household-21.json), worker process exits and forced lock checks | 120.03 s, 71.60 CPU s | 2,775 / 3,320 / 574 · 13.82 / 16.30 / 46.38 | 105.73 → 111.88 MiB, 13,578,240 → 15,896,576 bytes |

The final 21-day run recovered all 21 deliberate writer conflicts after releasing the opposing lock. The seven disposable worker processes exited after durable claims. Recovery refused active leases, then recovered each expired job. Sixteen full and five partial syncs finished, including seven mock 429 retries. All 42 expired sessions were rejected. Twenty-one daily backup checks and the profile isolation checks passed. No unplanned reader BUSY failures occurred in either passing run. Final counts were 20,012 distinct profile/game pairs, 41,000 snapshot memberships, 22 wishlist entries and 21 target events visible only to the intended profile. Peak parent RSS was 111.88 MiB on this run.

The first run preceded the additional database checks and worker process test. It completed ten full syncs, four partial results, five expired leases, four injected throttles and fourteen verified daily copies. A missing synthetic adapter stopped the first child-worker attempt safely. A subsequent 240-second exercise wrote complete JSON but the command exited 143. Exclude it from passing evidence. The final rerun adds deliberate zero-wait writer conflicts.

Timings include session-touch writes and domain queries on successful reads, with cold and warm requests mixed. They exclude HTTP, templates and remote calls. BUSY counts are surfaced read-attempt errors, including session writes. They exclude lock waits resolved within SQLite's timeout. Parent RSS, high water and CPU exclude child resources. The clock starts after setup. The database includes retained snapshot history. Local development load and other tests varied. Do not extrapolate lifetime growth or certify server latency from these samples. Retain the [HTTP and file-import baseline](../phase-5-offline/README.md) within its original scope.

## What changed

* **REC-01 / UI-01 / NFR-01–05** · [Ranking and rendered evidence](discover.md), [keyboard and provider guidance](usability.md). Independent review compared 720 synthetic cases with the original ranker, covering device types, personal filters, seeded draws and group slices. No mismatches. The 20k limit remains. Memory measurements are Python allocations for the ranking path. They exclude licensed evidence.
* **SEC-08 / NFR-03** · The [history exercise](../../tools/measure_history.py) combines an actual synthetic 10k import with 50 generated historical snapshots. A single compressed download hit its 500k-row guard. Part 0 retained 50,052 records. Three parts reproduced all 510,000 memberships row by row, with no repeated snapshot. [Measured sizes and timings](history.json) include peak process RSS during decoding. Each part remains authorized, completed and bounded before response. A changed snapshot set requires restarting. [Operating limits](../PHASE-5-OPERATIONS.md#export-and-destructive-deletion) apply. At three viewport sizes the guarded browser downloaded both types for a 1,000-game import and confirmed 1,000 library and 1,000 history entries.
* **OPS-02 / SEC-09 / CLI-01 / NFR-04,07** · Missing required authentication, operation or schedule rows could pass database status and leave the CLI without a record to display. Validate them on version checks, including normal use and before migration. Offer [redacted guidance](../PHASE-5-OPERATIONS.md#check-before-starting-or-upgrading) for storage, upgrade, backup and reconciliation. Unknown outcome text stays private. Independent synthetic checks upgraded all 21 clean schema versions. All 22 missing-control cases were refused with original bytes preserved. These were constructed fixtures. Existing populated upgrade and restore tests remain in the suite.

## Validation

All 1,483 prior pytest node IDs retained. 31 added across Discover, exports, UI and database status. Local Python 3.14 passed 1,514 tests, no skips, one forkpty deprecation warning. Ruff checks, formatting, strict mypy, wheel and source build, installed package comparison (104 files), version, config and guarded synthetic sync passed. Local archives are disposable. CI builds independently from committed files.

All seven guarded Chromium groups passed together after correcting a stale browser assumption. Mark all read now disables when caught up. The test explicitly creates unread state at each subsequent viewport, checks re-enablement, clears the alerts and verifies the disabled state. Prior attempts timed out on the disabled control. Firefox screenshot shutdown limitations are in the usability record. Hosted validation covers the separate HTTPS, container and dependency checks. Neither the synthetic runs nor successful CI authorizes activation.
