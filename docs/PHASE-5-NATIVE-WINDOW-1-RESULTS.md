# Native Window 1 · supervised restart and interruption

The maintainer accepted this result as scoped evidence on the selected native desktop host. The application ran from the clean source of `ef6d5d5f51706c25448da538beba18ea141eacc1` in the existing CPython 3.14.10 environment. The supervised app and maintenance worker used transient user systemd units, a private IPv4 loopback listener and a new disposable database on local Btrfs. All state was synthetic. The [local synthetic baseline](PHASE-5-DAILY-USE-READINESS.md) remains separately applicable.

| Event | Seconds from window start | Evidence |
| --- | ---: | --- |
| Synthetic profile ready | 191.861 | Operator confirmed onboarding and profile creation. |
| Initial fixture snapshot committed | 192.338 | Launcher recorded baseline success. |
| Local edits saved | 251.265 | Operator confirmed the note, backlog status, tag and recommendation exclusion. |
| Supervised restart verified | 289.343 | Operator confirmed fresh login and saved edits. Launcher verified separate app and maintenance-worker lifetimes. |
| Fixture and verification complete | 350.049 | Captured restart and fixture results matched the reviewed invariants. |
| Final closure | 350.122 | Launcher and closure checker returned PASS. |

The maintenance worker was stopped and verified gone before the fixture ran. The fixture parent signaled only its precommit child using a pidfd. The original job expired after 60.006 seconds from claim through recovery, advanced from fence 1 to 2, cleared its lease and did not replay. One replacement succeeded on its first attempt in 0.075 seconds. It added one snapshot and preserved the local edits. A read-only database check found two snapshots total, one library row, one membership row, the saved values, no bootstrap token record, and no SQLite sidecars. The fixture runner reported no duplicate effects.

Closure verified the exact units inactive, their cgroups empty, the listener closed, and both existing lock files acquirable. Separate readback found zero matching units and zero listeners on the test port. The 30-minute window ended early after proof. Verification finished before the minute-25 cutoff and preserved the five-minute closure allowance. Raw records and state remain private.

This scopes OPS-01/02, BACK-01 and NFR-04/07 to the native host, runtime, supervisor and storage exercised. Physical power loss, another host or runtime, LAN exposure and permitted live sync remain unqualified. Window 2 off-host restore and independent key recovery remain at preparation and require separate review of recovery-machine independence. Connected HTTPS acquisition, installation and launch, Mojito Docker first-start, and all existing HOLDs remain.
