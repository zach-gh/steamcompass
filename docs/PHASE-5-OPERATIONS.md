# Installation, administration and recovery — prepared Phase 5 workflow

## Supported and qualified scope

Python 3.12–3.14, frozen uv 0.13.10, FastAPI/Jinja2/HTMX/SQLite/TOML, Linux local storage and prepared Linux amd64 Docker Compose. No separate DB, queue, cloud identity, paid API or AI dependency. ARM and actual Mojito/Unraid deployment are not verified. Public internet deployment is unsupported. This guide is prepared source documentation, not authority to enter actual credentials, access providers or deploy. Read the [release register](PHASE-5-RELEASE-READINESS.md) and [provider gates](PHASE-5-PROVIDER-QUALIFICATION.md) first.

Normal development/demo use remains synthetic and loopback-only. Use `examples/config.toml` and the existing protected demo CLI; never mix demo fixtures with operational records. Explicit production mode requires a dedicated canonical HTTPS hostname, one exact trusted immediate proxy address and protected data/key directories. Binding a backend to 0.0.0.0 does not enable production or authorize LAN use. Cookie ports do not isolate services.

## Reproducible install and local validation

From this same checkout, use the pinned uv tool and unchanged lockfile. These commands are separate complete shell lines; config paths contain no secret values.

```sh
uv sync --locked --no-editable --reinstall-package steamcompass
uv run --no-sync python tools/check_package_source.py
uv run --no-sync steamcompass --help
uv run --no-sync steamcompass --config examples/config.toml config-check
uv run --no-sync steamcompass status
uv build
uv export --locked --no-dev --no-emit-project --format requirements-txt -o container/requirements.txt
```

Force the package rebuild after source changes: the version is deliberately unchanged, so cached same-version wheels are not proof of equality. Runtime-only native install uses `--no-dev`; development tests/browser tooling are not shipped in the container. Review exported requirements against uv.lock, including public artifact hashes. The image copies only this wheel and the generated runtime lock, not repository data, host configuration or actual datasets. The default application runs as numeric non-root 10001:10001; choose a reviewed non-root override only with matching pre-provisioned directory ownership.

The Dockerfile pins the official Python/OS base digest and exact reviewed OS security package versions. It performs no unattended apt upgrade. Repository availability and audit findings remain release gates; pinned versions fail rather than silently moving to different versions. Review signatures, immutable manifest, package notices/SBOM and security updates before any future deployment. Do not publish this candidate image or build artifacts without separate approval.

For an offline native install, use a fresh environment with the reviewed Python and uv versions and a previously populated cache of the locked packages and build dependencies for that platform. Run `uv sync --offline --locked --no-dev --no-editable --reinstall-package steamcompass`, then run `uv run --offline --no-sync python tools/check_package_source.py` from the same checkout. A missing artifact stops the offline install. Keep the prior environment available for rollback.

### Unraid storage checklist for future qualification

Use a direct local pool path for the database and its lock files. Exclude live state from mover jobs, network shares and file synchronization. In [Compose](../compose.yaml), web and worker must see the same `SC_DATA` directory and lock inodes. Keep `SC_KEYS`, `SC_BACKUPS` and `SC_CACHE` separate from live data and each other. Mount `SC_CONFIG` and `SC_CACHE` read-only. Check the service UID, owner-only permissions and available space from both containers. A second directory on the same pool still shares its failure risk.

Unraid qualification requires a named target, recorded Engine and Compose versions, verified effective mounts and service locking, and a disposable upgrade, restore and rollback exercise. A successful Compose render alone leaves those checks open.

## Check before starting or upgrading

Use the same explicit config for every command. Run `config-check`, then `status`, then `db status`. The first checks syntax, the second reports local conditions and the third returns zero only for the current validated schema. None probes a running server. Top-level `status` permits absent storage before installation, exits 2 for bad configuration, 3 for invalid or incompatible databases and 4 for busy or unavailable storage. A maintenance hold still requires review even if the schema passes.

| Observation | Next step |
| --- | --- |
| Absent on an existing installation | Stop and verify the selected path and mounts. Initializing a blank database can hide a missing volume. |
| Outdated | Preserve a verified compatible backup, key, configuration and rollback package. Stop both processes before migration. Repeat the checks using the new package. |
| Newer or invalid | Preserve the original. Match the package to the schema or restore a verified copy into isolated storage. Missing required control rows also fail validation. Never fabricate replacements. |
| Busy, unavailable or backup failed | Check active maintenance, local mounts, owner access, free space and separation of database and backup directories. Preserve prior copies and retry after resolving the cause. |
| Review required after restore | Run `maintenance status` and complete offline reconciliation below before login. Check the restored profile, edits and schedules before resuming any separately approved work. |

## Explicit database setup, serving and recovery

Provision a dedicated owner-only local state directory and separate key/backup directories; do not change ownership of existing unrelated paths. Select them in private non-secret TOML. No raw provider secret belongs in TOML, Compose, build arguments or command arguments. `examples/production.toml` contains reserved example values only and must not be mistaken for actual host configuration.

```sh
steamcompass --config <reviewed-config> db init
steamcompass --config <reviewed-config> db status
steamcompass --config <reviewed-config> auth bootstrap
steamcompass --config <reviewed-config> serve
```

Bootstrap requires a protected interactive terminal and explicit DISPLAY confirmation. The random token is displayed once, digest-only/15-minute expiry, never passed in a URL. The setup form atomically closes initialization; restart cannot reopen it. Use the approved local development origin or separately reviewed dedicated HTTPS topology. Finish the privacy notice; each provider can remain unconfigured. Granting a profile assignment invalidates affected sessions, so a fresh login can be required after onboarding. Host administrator authority is disclosed.

For an upgrade, verify a pre-migration backup and matching old package, config and separately held key. Stop the web and worker before running `steamcompass --config <reviewed-config> db migrate`. Both `db init` and `db migrate` use the exclusive service lock. Repeating `db init` on a current database is safe, and an outdated database requires the explicit migration command. On a lock or storage refusal, keep the state and resolve the cause before retrying. Verify schema status before starting processes on the new version.

Lost administrator access:

```sh
steamcompass --config <reviewed-config> auth recover
```

Username is prompted and new password uses hidden protected input with confirmation. No network reset endpoint or universal password exists. Recovery revokes sessions and pending activation credentials and advances the identity revision so old work cannot commit. Password hashing, generic failure/throttling, idle/absolute expiry, recent reauthentication and last-enabled-admin protection remain enforced.

## Credentials and consent

Production storage uses authenticated Fernet envelopes in SQLite with a protected external keyring; database-only disclosure does not reveal the provider value. SQLite itself is not encrypted. Full host/root access remains outside that confidentiality boundary. File-supplied credentials override wizard ciphertext, stay outside SQLite and have their own inode/time/generation fences. Never fall back from an unsafe or missing explicitly selected file to a hidden wizard value.

Only explicit protected HTTPS mode or the isolated synthetic demo offers storage controls. Initial verification enters invented values exclusively. Ordinary development instances keep entry closed. Recent administrator reauthentication and CSRF are required for initialization/replacement/rotation/revocation; status has no readback. An unqualified share token is not an accepted production credential identity. No actual transport follows from credential storage, test success or a configuration flag.

Before using actual credentials, obtain the specific protected-entry authorization and reviewed provider contract. Copy the keyring separately under trusted operator control with its 0600 file/0700 directory protections; never include it in private database backup bundles. After rotation, update that protected recovery copy. Key publication precedes the transactional DB switch and retains prior keys for interrupted-rotation recovery, bounded to 32 keys. Do not manually prune old keys still needed by retained backups. For offline explicit ciphertext discard, run `steamcompass --config <reviewed-config> credential-recovery` with web/worker stopped. Its protected terminal requires DISCARD UNRECOVERABLE CREDENTIALS and refuses a usable key. It does not regenerate or remove key files. Key loss/wrong/corrupt material closes credential use; restore the correct recovery key or explicitly discard inaccessible ciphertext and reenter through a reviewed protected workflow. Never silently regenerate over inaccessible data.

Privacy is available in onboarding and Settings. Notice privacy-v2 explains administrator access, provider disclosures, external artwork, optional destinations, retention and backup limitations. Consent records are operation/profile-specific with current notice, owner confirmation, time and revision. Configuration, credentials, old backups and upgrades do not grant operational consent. Revoke/regrant cannot revive old jobs. Actual installation permission and every provider-specific gate remain separate from profile consent.

## Export and destructive deletion

Privacy offers versioned JSON, compressed JSON and tall CSV records for the selected authorized profile after recent authentication. The download uses a generic filename, no persistent unprotected temporary file and no credentials, session or activation material, foreign profiles or licensed community tables. CSV record cells preserve typed JSON and mitigate spreadsheet formulas. Compression provides no confidentiality. Protect downloaded data like the original.

Every download stops at 32 MiB. Plain formats also stop at 250,000 records or a conservative 128 MiB collection estimate. For large profiles choose compressed JSON. The app reads the same scoped records incrementally under one transaction and checks the completed archive before sending it. The compressed path accepts up to 500,000 records and 128 MiB expanded. Exceeding any limit fails without a partial download. A personal export cannot restore an installation. Use the verified backup procedure for recovery.

For long sync histories, expand **Download separate parts** in Privacy. Save part 0 and all numbered history files. Part 0 contains the profile as of that download, including snapshot headers. Each subsequent file contains retained game IDs for up to 20 snapshots. Match the full `history_set` field, profile and requesting account, check parts 1 through `history_parts` and combine their `snapshot_items` arrays. A changed snapshot list invalidates pending requests. Reload Privacy and restart the set. A set ID identifies the history. Edits to notes or preferences leave it unchanged. Earlier schemas may lack full historical membership. Each part keeps the compressed limits above. More than 25,000 snapshots or an oversized part requires operator review. Never substitute an installation backup for an individual export.

The [browser file importer](MANUAL-IMPORT.md#browser-preview) assumes one web process. Unconfirmed drafts expire in memory and vanish on shutdown. Keep the 16 KiB request limit and avoid request-body logging. After interruption, preview the same file again to check for committed changes.

Administrators can explicitly confirm DELETE for a profile or account. Profile purge transactionally removes dependent private records, work and notifications; late responses cannot recreate the profile. Shared jobs containing private cohort state are removed as a whole and unrelated members may resubmit. Unrelated profiles and permitted public metadata remain. User deletion does not imply shared-profile deletion; the last enabled administrator is protected. Unneeded encrypted credentials are revoked only when no remaining granted provider scope requires them; file-supplied values and external provider revocation remain operator responsibilities. Known legacy quarantine values are removed by snapshot ownership; unattributable legacy values sharing the target inventory block purge for offline operator review, rather than deleting unrelated records or silently retaining deleted content. This legacy recovery case requires reviewed attribution/cleanup before purge can pass. Minimal deletion audit stores random event/time/kind, not deleted content.

SQLite secure_delete is used during purge; this does not promise forensic erasure. Journal/freelist pages, filesystem snapshots, backups and copies outside application control can retain remnants. Existing rollback-journal semantics remain; WAL is not enabled. If operators use additional snapshots or copies they must manage their retention and reconciliation.

## Scheduling and supervision

Web startup never launches workers, initializes schema, grants consent or dispatches providers. Run one explicit worker, supervised separately:

```sh
steamcompass --config <reviewed-config> worker --once
steamcompass --config <reviewed-config> worker
```

The worker has one exclusive process lock plus the shared service replacement boundary. Maintenance schedules persist enable/cadence/due/lease/fence/last-attempt/last-success/outcome. Settings permits recent-authenticated enable/disable and 1–168h interval changes; defaults are daily backup and retention. Non-secret `[operations] backup_copies` configures 1–365 retained daily copies (default 14) for manual and automatic backups. The worker coalesces missed intervals, observes a 60s recovery cooldown for expired maintenance leases and stops gracefully on SIGINT/SIGTERM. A 300s maintenance lease exceeds the bounded 120s snapshot operation. Failure preserves the last success and next scheduled time instead of immediate retry storms. Backup without a configured protected destination is visibly unconfigured.

Existing provider queues retain principal/profile/consent/credential/lease generation fences, shared cooldown, bounded retries/Retry-After, single-flight and persisted independent cadences. Actual provider pumps remain closed; this worker currently performs local maintenance, not operational provider synchronization. Activated synthetic queue pumps in orchestration.py use the existing library/price queues, shared budgets and per-commit activation checks; a guarded mock separately reserves quota immediately before dispatch. Synthetic provider ticks remain explicit injected exercises. Reviewed activation and actual transport integration are still required before unattended real synchronization can be claimed. Defaults proposed for future qualified operations are documented in the provider register; they are not installed quotas.

Retention defaults: 30d security/auth/sync-run detail, 90d price/compatibility notifications, 14 daily private backup copies. Durable price witnesses/rearm/baselines/lifetime minima, consent/identity tombstones and restore safety state remain. Provider-specific stricter obligations take precedence; unknown retention rights keep that integration unavailable. Raw response bodies are not stored by default. Licensed-cache retention remains separate.

## Backup, verify, restore and reconciliation

```sh
steamcompass --config <reviewed-config> backup create --destination <protected-backup-directory>
steamcompass --config <reviewed-config> backup verify --bundle <protected-bundle-directory>
steamcompass --config <reviewed-config> restore --bundle <protected-bundle-directory> --rollback-directory <protected-backup-directory>
steamcompass --config <reviewed-config> maintenance status
steamcompass --config <reviewed-config> maintenance review --purge-profile <local-profile-id>
```

Backup uses SQLite's online API, not a live-file copy. A private atomic directory contains a 0600 snapshot and manifest with version/app/schema/time/size/SHA256; full integrity/FK checks precede pruning. It removes session/CSRF/bootstrap/activation digests from the snapshot. Password hashes and encrypted provider ciphertext remain private. Master keys, logs and actual licensed caches are excluded. Manual and automatic attempts report health, including a missing destination after the service lock is acquired. Verification also requires authentication state and, for schema 20 onward, the operation state and both local maintenance schedules. Multiple same-day copies do not evict earlier retained days, and the just-verified copy survives equal timestamps. A backward wall clock holds pruning while future-dated valid copies remain; operators must review chronology before normal retention can resume. An unsuccessful new copy never prunes the last usable backup; unrecognized/corrupt directories are not automatically deleted. Keep destinations outside live state on known local filesystem types. Same-disk backup alone is not protection against disk failure; protected off-host copies need operator review, no automatic cloud synchronization.

Keep each backup directory intact with exactly `database.sqlite3` and `manifest.json`. Verification checks for duplicate manifest fields and confirms that session, CSRF, authentication token and hashing lease tables are empty. Extra files, including SQLite sidecars, block verification and automatic pruning. Only verified directories named `backup-` followed by 32 lowercase hexadecimal digits enter automatic retention. Keep separate protected copies outside that directory for longer retention and manage their expiry independently.

Stop web, worker and any other database clients before restore. Supported service entrypoints hold a shared lock; restore requires the exclusive boundary. It validates protected paths, manifest, checksum, compatible app/schema, integrity/FKs and disk space. It snapshots existing valid state before staging supported old-version migration and atomic same-filesystem replacement. Publication failure rolls back to the prior inode; failed rollback retains recovery material for operator review. Invalid existing state is not silently overwritten; salvage needs a separate trusted procedure.

Restore preserves each local backup and retention schedule's enabled setting and interval. The next due time is one saved interval after restore. Maintenance blocks the worker until reconciliation. A backup in progress when the snapshot was taken may appear unconfirmed in the restored history.

Restore invalidates all sessions and activation tokens, disables provider consent and activation, clears provider schedules and cancels pending jobs and outbox events. Restored browser access is held, including login, until offline operator review. `maintenance review` requires a protected terminal and RECONCILED confirmation after comparing later deletion/consent records and purging every account/profile that must remain deleted (`--purge-user` and `--purge-profile` may repeat). This is an explicit fail-closed human review, not a claim that old snapshots remember later deletions. Review credentials/keys/provider permissions separately; regrant only current consent and new activation. No network upload/restore/recovery endpoint exists.

Default successful daily backups imply approximately 24h recovery-point exposure, not zero loss. Measured local synthetic backup/restore durations exclude operator review, remote storage and outage repair, so are not a complete RTO promise. Actual fresh Mojito/client/key exercises remain separately authorized.

## Diagnostics and failure handling

`status`, `db status`, `maintenance status`, Settings and provider status disclose classifications, not secret values, host paths, raw provider errors or another profile's data. Help/version read no configuration. Exit codes remain 0 success, 2 usage/config/protected-terminal error, 3 rejected auth/schema/maintenance state, 4 unavailable/busy runtime where existing commands specify it, and 5 partial manual import. Unexpected exceptions remain nonzero, never reported PASS.

On key/path/ownership/symlink/hardlink failure, repair only the exact reviewed local source under operator authority; do not disable checks. On backup failure, retain the last good copy and inspect protected storage/capacity; do not copy a live DB manually. On stale/unqualified/disabled provider, keep local use available and review the exact gate, never enter arbitrary endpoints or relax comparison/consent/rights rules. On migration failure stop and preserve current state; restore the matching prior app/backup through the guarded procedure. Never reset qualification ledgers, rerun spent harnesses or activate a real licensed cache as a diagnostic workaround.

## Focused security continuation: backup locking, health and version compatibility

SC-5-01/02/03 are described in the [closure report](PHASE-5-FOCUSED-CLOSURE.md) and [full schema inventory](PHASE-5-DATA-INVENTORY.md). Additive v21 preserves reviewed v1-v20. Explicitly migrate while services are stopped before starting the new image; keep matching old image/backup/key recovery materials.

Every online manual/scheduled backup takes the shared service lock and a separate exclusive destination `.backup-operation.lock` across snapshot, publication, independent verification and retention. Acquisition waits at most 150 seconds; a refused/busy operation is not success and is not automatically retried. The stable lock is never replaced/unlinked, so native and container paths to the same directory share its inode. Normal database reads/writes continue; restore still needs its exclusive service boundary. Never remove a lock while a process may be using it.

Bootstrap token issuance, password recovery, committed library and Wishlist imports, and manual sync maintenance also take the shared lock. An exclusive migration or restore blocks those writes. Backup failure reporting stays under the lock that covered the attempt. A backup refused at the service boundary writes no attempt health. Check the SQLite database and lock mounts in the runtime namespace. The service guard refuses FUSE and network mounts. The database refuses symbolic links and hard-linked files because aliases can use separate journals and locks. Preserve any dangling links or leftover restore material for operator review. A local mount alone cannot rule out a mover or sync process.

Opaque protected `<database-name>.backup-identity` and destination `.backup-owner` bind a retention directory to one installation across database replacement/container mount aliases. These are not credentials or application authorization. A directory bound to a different identity, or an unbound legacy directory already containing backups, is refused before publication/pruning. **Upgrade uses a new empty protected backup destination**, retaining old copies for independent verify/restore; do not silently adopt/mix them. Preserve identity files with local operational state. If identity material is lost, use a new empty backup destination; old bundles remain independently verifiable, not automatic deletion candidates. Do not copy a running database file or edit lock/identity files to bypass refusal.

A verified copy may intentionally supersede an earlier same-day copy in a later serialized operation. Success means the new artifact was independently verified while its publication/retention lock was held; it is not indefinite retention. Fourteen distinct successful daily copies remain the default; backward clock holds pruning. Failure never prunes the last usable new copy. A retention deletion failure is reported separately: the independently verified artifact remains recorded successful, retention failed, and the CLI fails so the operator can correct storage. Corrupt/unrecognized bundles are not pruned automatically.

`backup_history` records manual versus scheduled attempts/artifact success and separate retention state, without paths, names, response data or secrets. It is separate from `maintenance_schedules`. Only the worker's captured fence, live lease and enabled schedule can update scheduled completion. Disable/reconfigure/expiry during snapshot cannot overwrite the newer schedule's health, even if a valid artifact finishes. Manual backup cannot rewrite scheduled status. A process killed during an attempt may leave a running/unconfirmed artifact-history row; it is not a success claim. Worker lease recovery reports interruption/cooldown; the next backup reacquires the same stable lock. History detail is retained 30 days.

Backup compatibility is an explicit allowlist, independent of reader version equality: private-backup-v1 written by the reviewed `0.1.0.dev0` lineage with schema4 through21 is supported by this reader. New formats/writer versions and schemas beyond this reviewed range are refused, even if someone edits only a manifest version. A future reader may retain that approved old-writer entry after its own version changes; adding another writer requires tested review. The populated schema19 and20 migration cases verify supported upgrade restoration; failed v21 migration cannot change the old DB. Checksum, strict manifest, exact application-ID/schema/catalog/history, integrity/FKs, protected source and capacity checks still apply. No arbitrary upload or unreviewed version range is accepted.

For rollback use the matching old image and old backup; an older reader cannot consume schema21. For supported upgrade recovery use the reviewed newer image to verify/stage/migrate an older approved bundle, then reconcile under maintenance hold before exposing data. Restore never assumes that old consent/deletion/credentials remain valid. Keep operator-held master keys separately; no licensed cache is included. All actual host/operator recovery remains separately gated.

Matching-old-image rollback uses a fresh isolated data directory with that old writer-compatible backup and its matching keys/config under operator review. An old reader must not overwrite or open a newer-schema live DB. Preserve the failed current directory; never downgrade it in place. A newer reader restoring an older snapshot migrates it forward and therefore does not produce an old-image-compatible database.
