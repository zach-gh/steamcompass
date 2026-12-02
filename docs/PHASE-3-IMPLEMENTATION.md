# Phase 3 implementation record

## Authorization and verified baseline

Maintainer accepted bounded Phase 2B, merged PR #16 and explicitly authorized Phase 3 through the supplied Phase 3 instructions (2026-12-01 Eastern). Clean checkout observed at accepted head `6727a780b1329f741c794f6bc8c5d51c9c33ca8c`; fetched `origin/main`, verified merged baseline `907e2a5b5320c62af59854f33ac6d91809655fe3` and ancestry, created `codex/phase-3-wishlist-pricing-alerts` in the same checkout. No clone/worktree/relocation. Maintainer reports final Phase 2B hosted run46791753814 passing566 cases on3.12/3.13/3.14; Phase 3 has not independently inspected that run yet.

Authorization covers synthetic implementation/security verification and public documentation/source/terms research. It does not cover actual provider calls, real credential acquisition/persistence, personal Steam access, ntfy delivery, operational activation, deployment or Phase4. Historical qualification budgets are consumed and never renewed by this phase. Existing qualitative compatibility and all outstanding v1 gates remain mandatory.

## Work packages and acceptance mapping

| Package | Requirements | Status |
|---|---|---|
|3A Wishlist and protected credentials|WISH-01 mandatory/source contracts, SEC-03/04/05/06, OPS-02, UI-01|In progress|
|3B ITAD pricing intelligence|PRICE-01, SEC-05/06/08, NFR-01/04|Pending|
|3C Persistent alerts and optional ntfy|ALERT-01 pricing/optional, SEC-04/06/08|Pending|
|3D Integrated scheduling and acceptance|OPS-01/02, CLI-01, UI-01, applicable NFR-01–07|Pending|

All566 prior tests, released migration definitions/checksums v1–v6, prior ledgers, licensed-cache separation and ordinary real-cache rejection must survive. No provider request during rendering/startup. Actual credentials remain prohibited in ordinary synthetic loopback operation. No release exception is implied.

## Decisions and recovery

Use additive migrations only, explicit operator migration (never web startup). Private wishlist records have profile-local names and do not require owned library membership. Imported provider membership remains separate from manual membership; incomplete/failed snapshots cannot reconcile absence. Omitted import annotations never clear existing values. Reject all duplicate input identities before commit, including identical duplicates, so conflicts cannot be silently resolved.

Credentials use maintained authenticated encryption and provider/identity-bound envelopes. Key storage, rotation recovery and dispatch integration require fault/concurrency tests before SEC-05 can pass. No real key entry or transport is enabled by credential availability.

Continue on this branch/check-out. Before resuming, inspect git status and this record; run targeted tests for changed packages, then the full regression suite and quality matrix at the consolidated qualification checkpoint. Do not retry historical acquisitions. No final PR until applicable qualification/deferral gates pass.

## Verification log

Baseline full regression suite started; result pending. No Phase 3 feature verification claimed yet. Public documentation reads are research only; no pricing, wishlist or notification operation has been made.

## 3A first recoverable checkpoint

Implemented additive v7 Wishlist and v8 credential storage, keeping v1–v6 statements untouched. Wishlist has authenticated navigation/bounded grid/search/sort/pagination, official AppID/URL validation, profile-local names, unowned tracking, notes, USD integer targets, tracking/alert preference flags, revision-checked edit/removal and explicit preview/commit CSV/JSON. JSON/CSV service limit1MiB/10k rows; existing browser perimeter remains16KiB, so the paste UI supports small files only. Full operator file import is still due. Removal withdraws manual membership and pauses tracking/alerts, retaining annotations/source facts; a source member can remain visible paused. Import rejects duplicate/conflicting identities and preserves omitted fields; reimport of identical values is a no-op. Source snapshot contracts preserve manual fields and accept destructive **source-only** absence reconciliation solely from newer authoritative complete owner-visible snapshots. Automatic Steam access remains unqualified and unimplemented.

Vault uses `cryptography==51.0.0` Fernet. PyCA's maintained [Fernet documentation](https://cryptography.io/en/latest/fernet/) and [release metadata](https://pypi.org/project/cryptography/51.0.0/) reviewed. Dual Apache-2.0/BSD-3-Clause license; locked public PyPI hashes. Existing cffi/pycparser dependencies reused without upgrades. No custom cipher. Envelope binds version/key/provider/credential slot; separate random installation-bound encrypted key check detects wrong keys even with no stored credentials. Database holds ciphertext, key ID/version/revision/change time, no master key or plaintext. Secret wrappers redact repr/str. Only invented `synthetic-` inputs accepted; no real-entry switch exists.

Trusted operator must provision a service-owned0700 key directory outside the DB/source. FD-relative no-follow traversal pins directories; owner/mode/regular/single-link checks enforce0600 files and reject writable untrusted ancestors (root sticky temporary ancestors allowed above the protected directory). Master keyring and OS lock live there. All operations acquire nonblocking OS lock then SQLite transaction; busy is explicit. Files use protected temporary creation, flush/fsync, exclusive initial publication or atomic replacement, directory fsync and cleanup. No indefinite lock wait.

Rotation retains all old keys, publishes/fsyncs new+old keyring **before** atomically reencrypting every active ciphertext and switching DB key ID/check/revision. SQLite remains authoritative for active ID. Crash before DB commit leaves old ciphertext readable; after commit new ciphertext readable; either key is present. Prepared unused keys are retained, never silently discarded.32-key/16KiB hard capacity fails closed pending an explicit reviewed compaction procedure. No premature deletion of the only usable key. A failed directory fsync after replacement can leave the prepared superset; DB rollback still uses retained old key. Full power-loss/production recovery is not claimed.

Lost/corrupt key never triggers automatic regeneration. Restore separately protected matching key backup first. Synthetic operator recovery: after confirming no usable key, recent-authenticated admin explicitly invokes discard_lost with its fixed destructive confirmation; ciphertext is revoked transactionally, tombstone revisions retained and initialization state cleared. No files are deleted. Quarantine corrupt keyring separately in protected storage; explicit initialize then synthetic re-entry creates a new random key. A usable key is refused by discard_lost. Host/root can read keys/memory; database-only encryption is not host protection or guaranteed Python zeroization. Production key backup must be protected separately from DB backups and remains SEC-09 work.

Configured protected credential files override DB ciphertext and are never copied into SQLite. Unsafe/unreadable override fails closed rather than falling back. Admin/recent-auth/persisted CSRF checks occur inside mutation transactions. Status exposes provider/slot/source/configured/unchecked/change time only. `dispatch_secret` rejects its default closed live gate before reading secrets; internal synthetic dispatch is explicit. UI credential administration, configuration references, file-replacement revision fencing and integrated job checks remain due; SEC-05 is **partial**, not accepted.

Executed on current Python3.14: baseline566 tests passed19.09s; expanded full620 tests passed20.45s, no skips. Ruff lint and strict mypy pass; formatting initially caught appended test formatting, corrected. Initial sandboxed TestClient run stalled and was interrupted, not counted as a pass; elevated synthetic run retained autouse socket/DNS provider guard. Package resolution first failed on sandbox cache permissions/DNS, then completed with temporary cache and authorized public package-index access. No provider calls or credentials were used. Browser, performance, clean matrix/build/audit and consolidated provider qualification remain pending.
