# Offline backup and recovery

[Seventeen synthetic cases](../../tests/test_offline_recovery.py) exercise OPS-01/02,
SEC-04/09, NFR-04/07 and the recovered UI for BACK-01, COMP-02 and WISH-01.
All use disposable private storage and the test network guard.

## Two failures corrected

- A missing destination left the previous successful backup at the top of Settings.
  Manual and scheduled attempts now enter history under the service lock before
  opening the destination. Failure preserves the last success and shows no path.
  Refusal at the service lock still writes nothing.
- SQLite integrity and foreign-key checks passed after required control rows
  disappeared. A matching checksum could then admit a database unable to enforce
  the maintenance hold or run its schedules. Snapshot creation and verification
  now require authentication state and, from schema 20, operation state plus both
  local schedules. Incomplete backups fail before publication or replacement.

## Failure exercises

| Fault | Observed result |
| --- | --- |
| Child process exited after copying SQLite and before writing the manifest | The incomplete private staging directory remained outside retention. Verification refused it. The previous backup verified. The worker reported interruption after lease expiry, waited 60 simulated seconds and published a valid copy. |
| Interrupt or simulated full disk at final backup rename | Staging cleared, the previous copy verified and a later retry succeeded. |
| Simulated zero free space on the restore volume | The existing target stayed byte-identical or the clean target stayed absent. Both retries succeeded. |
| Missing manifest, truncated SQLite, missing control rows, foreign application or unsupported writer | Verification and restore refused the bundle. The working database stayed byte-identical. Modified databases had recalculated checksums to exercise deeper validation. |

An abrupt exit can leave private staging files and an unconfirmed history entry.
Keep those files protected for operator review. Use a verified published copy
and follow the [offline recovery procedure](../PHASE-5-OPERATIONS.md).

## Clean installation

With the source directory offline, the test restored to an empty data directory.
SQLite integrity and foreign-key checks passed. The test compared 14 tables
covering accounts, assignments, profiles, library, personal organization, saved
searches, device preferences and reports, wishlist, price rules and read state.
The enabled seven-hour backup and disabled 29-hour retention schedules survived.
The separately supplied TOML selected nine daily copies in Settings.

FastAPI TestClient received HTTP 503 until the synthetic protected-terminal
review finished. The old session was rejected and provider consent stayed
revoked. Fresh logins verified the game note, devices, saved search, wishlist
target, settings, another note edit and the second user's profile boundary.

One local pytest run timed the full clean-restore test call at 0.64 seconds,
including synthetic setup, backup, restore, simulated review and UI checks.
This is same-machine evidence only. Human review time, host loss, independently
stored keys, deployment and live services remain outside this exercise.
