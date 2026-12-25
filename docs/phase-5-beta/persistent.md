# Persistent private beta · 24 December 2026

See the [native offline installation and recovery steps](native.md) for the current implementation.

## S-2 closure

The operator reports independent verification of the protected receipts and completion marker for [bfbacda](https://github.com/zach-gh/steamcompass/commit/bfbacdadd585d7797facb216343ab063bef06405). Both attended windows passed in order, owned games then recent play in each. Account continuity, playtime reconciliation across worker restart, personal edits and isolation passed. Four of four requests consumed. The allowance is permanently spent. Keep private receipts and the spent ledger protected. Never copy the disposable database or credentials into the beta. This record makes no claim about disposal, ordinary access, unattended operation or deployment.

## One desktop, one owner

Keep the native desktop private and loopback-only. Do not use a LAN listener. No other provider, secondary host, scheduled refresh or purchasing feature is needed. D-067 removes commercial pricing and price alerts from all planned releases. Preserve local wishlist membership, notes, import and compatibility notifications.

### PB-1 · Before first start

Use a dedicated unprivileged account and verified encrypted local storage. Check snapshot, swap and backup coverage on the actual machine. Prepare separate empty private directories for the database, credential keyring, TLS identity and local snapshots. Review the [offline example](../../examples/private-beta.toml) and verify its fixed local origin, storage paths and processing country. Run `python -m tools.check_private_beta /absolute/path/to/config.toml` as that account with the matching package installed. This read-only check applies before initialization only. It cannot establish encryption, recoverability, host trust or domain control.

### PB-2 · Synthetic installation

Keep Steam disabled. Confirm package identity and security review. Use the [direct HTTPS rehearsal](../../tools/check_pb_native.py) in isolation. On the selected host verify the dedicated name and certificate chain, loopback-only HTTPS listener, rejected foreign hosts and forwarded headers, closed bootstrap, administrator login, logout, session expiry and CSRF rejection. Verify that plaintext access fails and no backend listener exists. Confirm the storage disclosure, attribution, retention and deletion policy. Use invented credentials and mocked owner requests to check replacement, revocation and worker restart.

### PB-3 · Recovery and rollback

Use [backup and restore](../../src/steamcompass/recovery.py) on populated synthetic data. Verify the bundle before transfer. Encrypt the independent backup and keep the matching keyring under separate protected custody. With the source unavailable, retrieve both independently. Restore into a clean private location, verify integrity, notes, grants, invalidated sessions and maintenance hold. Require fresh login. Confirm no outgoing requests. Reconcile deletions, consent and accounting before resumption. Record elapsed time and recovery point. Verify a new backup. Rehearse upgrade and rollback with the prior package and its matching pre-upgrade snapshot. Never run an older binary against a newer schema.

### PB-4 · Import decision

Review the preceding evidence before requesting a fresh manual-only authorization for the exact installation, build, account, expiry and scopes. The build policy remains closed. The D-066 rolling ceiling of 60 attempts per installation per 24 hours is a limit only. Apply stricter limits where applicable. No scheduled tasks. Start from a new library, then request owned games and recent play. Compare locally with Steam, edit a note, restart and repeat a manual refresh when eligible. Confirm personal edits, profile boundaries, counts, playtime and no duplicate records. Exercise search, filters, backlog, recommendations and device profiles. Verify the first persistent backup. Stop on account mismatch, unexplained data loss or unexpected outbound activity.
