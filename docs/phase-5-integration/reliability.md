# Household reliability rehearsal

OPS-01, OPS-02, SEC-03, SEC-08, SEC-09 and NFR-01–04, 06–07. **Seven continuous days have not been run.** The [harness](../../tools/household_soak.py) holds one application lifespan open, sends authenticated requests through the ASGI test client, and runs application work concurrently in one worker thread. Disposable child processes exercise actual termination after a durable claim. Both household users, their overlapping libraries, every provider response and all alert observations are invented. The script uses no listener, selected production config, licensed dataset, live transport or external delivery.

## Reproduce the short checks

From the checkout with the project test dependencies installed, use an ordinary user and a disposable local temporary filesystem. The script requires assertions and the repository network guard in the parent and inherited Python path. It accepts 100–10,000 shared games and creates owner-only temporary state. The directory must have at least 256 MiB free at each checkpoint. Allow additional headroom for the live database, all daily backups, temporary copies, a clean restore and logs. Save stdout separately for each invocation as JSON lines.

```sh
PYTHONPATH=tests/network_guard:src:. .venv/bin/python -m tools.household_soak --seconds 45 --size 10000
PYTHONPATH=tests/network_guard:src:. .venv/bin/python -m tools.household_soak --wall-smoke --size 10000
```

* **Accelerated** advances an injected application clock for seven daily cycles, including lease and retry waits. The seconds option sets a minimum duration, capped at 600. Zero still exercises all seven cycles.
* **Wall smoke** runs one cycle for at least 90 seconds, with actual time passing during lease recovery. It covers neither an overnight expiration nor all seven daily failure cases.
* **Future elapsed week** requires separate authorization. Use the same guarded command with both `--week` and `--confirm-week authorized-synthetic-week` in place of the short-mode switches only after approval. There is no duration override. Keep the process in the foreground on protected local storage. An independent supervisor should flag a missing heartbeat after 20 minutes, enforce an outer stop after 169 hours and record exit status. An interrupt, absent final record or nonzero exit invalidates the exercise. Never resume partial evidence as a full week. A forced termination may leave disposable state requiring separate cleanup review.

## What to inspect

1. Expect a start record, seven daily records and a finished record after at least 604,800 seconds of uninterrupted application uptime in elapsed-week mode. The first six cycles leave worker sessions idle for a full day after each batch. The last cycle runs to the one-week deadline. Monitor approximately every 30 seconds in week mode and emit intermediate metrics every 15 minutes. The script rejects observed probe gaps or clock jumps over 90 seconds. Short modes pause 250 ms between request groups.
2. Inspect current and high-water RSS in MiB, cumulative process CPU seconds, main database and backup database bytes, and per-interval request counts, p95 and maxima. Each interval discards its raw samples. CPU and RSS cover the parent process, including the test driver, application and worker thread. Child resources, transport latency, browser rendering and initial setup time are excluded. Daily work latency includes lease and retry waits and the delay until observed completion.
3. Require successful Library, filtered search, detail and Discover responses. Each user must be denied the other profile. Stop on unexpected statuses, foreign names or an unhandled database error. Each intentional zero-wait writer collision must return BUSY and subsequently recover. Successful SQLite waits contribute to latency. Investigate rising RSS or unaccounted database growth, repeated contention, or p95 over the proposed 500 ms local budget. Compare the 512 MiB core target with a separate candidate-specific benchmark.
4. Expect seven mock syncs, including two partial results and two 429 retries, three interrupted worker leases, seven forced writer conflicts, twelve rejected idle sessions, seven distinct daily target crossings and no foreign events. The [shared workload](../../tools/measure_sustained.py) tests duplicate submission, overlapping reimports, retention of personal edits and suppression of duplicate alerts. Price fixtures exercise the preserved event infrastructure. There is no commercial pricing integration.
5. Each daily worker batch calls the actual maintenance scheduler, verifies backup and retention outcomes, requires an immediate second tick to do nothing and checks the newest backup against the populated database. The production default of 14 daily copies is unchanged. After shutdown, restore the last backup into a fresh directory and verify data, empty sessions, revoked consent and maintenance hold. This covers a synthetic application and scheduler. Deployment supervision, actual recurring providers, client networking, independent key custody and recovery from loss of the source host require separate evidence.

## Measured results

[Sanitized samples](reliability-results.json) from two separate short runs during integration development with 10,000 shared games and 12 extra entries on profile 1. Each row counts four successful route types plus deliberate access denials.

| Mode | Elapsed with restore / CPU | Successful / denied | Parent RSS start → peak | Main DB start → end | Backup DBs |
| --- | --- | --- | --- | --- | --- |
| Accelerated seven cycles | 45.32 / 19.47 s | 992 / 248 | 106.87 → 120.34 MiB | 13,582,336 → 14,462,976 B | 99,069,952 B |
| Real-clock single cycle | 90.30 / 29.14 s | 1,944 / 486 | 107.89 → 119.50 MiB | 14,098,432 → 14,286,848 B | 14,286,848 B |

Both runs completed with exit zero and a restored installation under hold. The real-clock exercise observed worker completion after 71.83 seconds. Its p95 values were 16.58 ms for Library, 13.77 ms for a filter, 6.56 ms for detail and 27.30 ms for Discover. In accelerated mode the highest interval p95 across those routes was 38.77 ms. The initial small pilot triggered the normal login throttle when all clients shared one test source. Rehearsals now identify the two synthetic readers separately. Application limits remain unchanged.

[Populated upgrade regressions](../../tests/test_integration_soak.py) compare in-place migration and independent clean restoration from schemas 4, 19 and 20. Each source has two assigned profiles with 1,000 overlapping games, independent playtime and notes. Later schemas add different statuses or preferences, exclusions, tags and wishlist targets. Schema 20 preserves a custom backup interval. The restored app remains unavailable for normal use pending reconciliation. Reuse the [existing recovery cases](../phase-5-offline/recovery.md) for failed publication, corrupted media, unavailable destinations and post-review browser access.
