# Mojito prerequisite findings and deployment preparation — no deployment authority

**Latest continuation (December6,2026 Eastern):** [Actual C-1-build/I-1B results](PHASE-5-C1-BUILD-I1B-RESULTS.md): exact6253b34 offline derivative verified/retained with selection=false, source cleaned and ledger spent; five exact packages installed under persistent masks with inactive units/policy cleanup and no startup. Two pre-install stops and verified staged-cache continuation preserved. [Targeted Compose scope/expiry](PHASE-5-COMPOSE-TARGETED-REVIEW.md) remains installation-only; [selection/config/start decisions](PHASE-5-NEXT-SELECTION-CONFIG-START.md) are unexecuted. All further operational/provider/security/production/v1 gates remain HOLD; older stage descriptions below are historical.

## Scope and current stop point

Mojito is the intended first private installation. All eight specifically approved read-only prerequisite commands completed through existing authentication, IPv4 and strict supplied host-key alias, without forwarding or sudo. [Sanitized findings](phase-5-readiness-evidence/mojito-prerequisites.json): Linux x86_64/nonroot, candidate ext4/rw, >=6GiB free, account-owned parent mode751. Docker and Compose version commands returned127 (command not found in the approved shell); global installation state was not inspected. No host changes or deployment occurred. Public internet deployment remains unsupported; full production/security and public v1 remain HOLD.

Initial disposable testing uses invented data, loopback TLS and network-none containers. It cannot establish Mojito or client/network readiness. Before actual installation the maintainer must approve a finite plan naming the exact reviewed commit/image digest, host, local paths/ownership, hostname, network scope, ports, changes, stop conditions and rollback. No previous code, provider, credential or documentation approval supplies that authority.

## Proposed deployment architecture

One non-root web process and one separately supervised maintenance/provider worker share a local SQLite directory and protected key directory. SQLite stays on local ext4/XFS/Btrfs/ZFS storage, never SMB/NFS or a folder synchronized by Syncthing. Use a dedicated service UID/GID and 0700 directories/0600 files. The prepared image defaults to 10001:10001; an explicitly chosen non-root service identity can be supplied after ownership review. Do not automatically chown existing host data.

A dedicated canonical HTTPS hostname terminates at an operator-reviewed reverse proxy. The web backend has **no published port**, on an isolated internal Docker network with only its immediate proxy. The proxy strips client forwarding/identity headers and overwrites one Host, X-Forwarded-Host, X-Forwarded-Proto=https and canonical single X-Forwarded-For address. Backend configuration names the exact proxy peer address; unrestricted Uvicorn proxy trust stays off. No alternate forwarded host or comma chain is accepted. Direct backend personal routes are refused. A container-loopback-only /health response is minimal liveness, not authentication/provider/database readiness.

The worker has no network in initial maintenance-only configuration. Future actual provider networking is a separately reviewed change after exact provider activation gates. No renderer performs provider requests. No multi-worker web startup, host networking/PID, Docker socket, privileged container or automatic updater.

Proxy ingress must bind only approved private interfaces, authenticate application users and enforce the approved client/subnet policy for both IPv4 and IPv6. Review routing and Docker firewall interactions; port binding alone is not proof of isolation. Require supported patched Docker Engine >=28 and Compose v2 or a supported functionally compatible successor; the maintainer accepts signed APT Compose5 for Mojito, preserving every isolation/portability requirement; [Docker's documented pre-28 L2 caveat](https://docs.docker.com/engine/network/port-publishing/) remains relevant to any loopback publication. No public DNS forwarding, router port forwarding or automatic firewall edit is proposed.

Certificates must match the dedicated hostname, have a reviewed trust chain and renew under operator control. Client trust, if a private CA is chosen, requires separate explicit operator/client review. Do not bypass certificate warnings. Disposable test trust is process-scoped and never installed globally. Do not share the hostname with unrelated services: cookies are hostname-scoped across ports.

## Proposed storage and configuration review

Choose the actual destinations only after inspection; the following are roles, not assertions about existing paths:

| Role | Required properties / mount contract |
|---|---|
|Application config|Non-secret TOML, explicit production mode/origin/proxy; read-only narrow file mount at /app/config.toml|
|Live private state|Dedicated local directory at /data, service-owned 0700; database/rollback journal/maintenance locks only; no network or sync storage|
|Master keys|Separate protected /keys directory, outside DB/backups, writable only for explicit rotation; separate operator-held key recovery copy|
|Private backups|Protected /backups directory outside live state; prefer a separate failure domain and reviewed protected off-host copies under operator control; no automatic cloud copy|
|Licensed cache|Separate read-only /cache selection mount, independently licensed/source-manifested; no actual data selected at this checkpoint|
|Temporary space|Bounded 32MiB noexec/nosuid/nodev tmpfs; root filesystem read-only|

A separate [private HTTPS overlay](../examples/compose.private-https.yaml) and [candidate proxy template](../examples/proxy-nginx.conf.template) illustrate operator-supplied ingress, fixed proxy/backend addressing and overwritten headers. They are prepare-only, deliberately incomplete and not executed as host/proxy configuration; the actual proxy/image/trust choice still needs review. The prepared Compose file requires explicit SC_CONFIG/SC_DATA/SC_KEYS/SC_BACKUPS/SC_CACHE values and refuses automatic host-path creation. No actual host values are committed. Resource proposal: 512MiB memory, one CPU, 128 PIDs, all capabilities dropped, no-new-privileges, default seccomp, 30s graceful stop. Measured disposable results do not guarantee every workload on Mojito. No secret in TOML/YAML/build arguments/arguments/browser storage/logs. Optional file-supplied credentials override encrypted wizard values and are not copied into SQLite.

## Completed finite prerequisite inspection

Only the eight explicitly approved reads were attempted: OS/kernel/architecture, UID, GID, Docker client/server version, Compose version, filesystem/mount properties, capacity and parent mode/ownership/type. Their exit codes were 0,0,0,127,127,0,0,0. Raw outputs and private host/address/account/path/UID/device details remain outside the repository. No extra command, privilege escalation, configuration scan, listener/firewall inspection or service change followed.

Docker/Compose availability and privilege access need separate host-change review; no installation is authorized. The parent is not a dedicated0700 destination and no child destination was chosen/created. Local ext4/free space does not establish backup failure-domain independence. Proxy/DNS/certificate/ingress/client scope remains uninspected. Standalone qualification tools do not depend on Mojito deployment being ready.

## Finite installation sequence — prepare only

1. Review exact source tree/image digest, dependency and image audit, acceptance matrix and remaining provider scope. Resolve unexplained exploitable high/critical findings before release. Accept no provider waiver by implication.
2. Verify host prerequisites/storage/ownership under separately approved inspection. Operator chooses actual UID/GID, narrow paths and backup destination; provision only under explicit change approval.
3. Review dedicated hostname, proxy certificate/trust, exact immediate peer and permitted IPv4/IPv6 clients. Prepare a private proxy configuration from the contract; never overwrite an existing proxy automatically. Attach only the reviewed proxy/backend network. No backend publication.
4. Initialize/migrate with web and worker stopped. First administrator setup uses a one-time expiring digest-only bootstrap token obtained in a trusted terminal, submitted only over the approved HTTPS origin. Never put passwords/tokens in command arguments. Finish privacy notice and explicitly assigned owner-confirmed local profile setup; provider steps remain skippable.
5. Prove protected local administrator recovery and recent reauthentication. Review per-provider consent, qualification, rights, actual budget and credential generation. Real credential entry and actual transports require independent exercise approval, not this deployment outline.
6. Create and independently verify a protected online backup and a separate master-key recovery copy. Run a fresh isolated restoration and deletion/consent review before trusting recovery. Same-disk backups alone do not cover disk loss. Successful daily copies imply approximately 24h recovery-point exposure; outages/failures increase it.
7. Start only reviewed services. Verify hostname/TLS/cookies/setup closure, container isolation and health, then actual authorized and unauthorized LAN clients/segments including IPv6 under finite client-test approval. Stop on any unexpected access or certificate mismatch.
8. Enable maintenance schedules under explicit configuration. Actual provider activation and ntfy delivery each follow independent evidence/consent/quota/readiness decisions; never replay old outbox work after restore.

## Upgrade, rollback and recovery

Stop both processes; take a verified online or stopped-service SQLite backup through the CLI and preserve the matching old image/config and separate key recovery material. Review additive migrations; v1–v19 remain immutable. Apply explicit migration with the intended new package, inspect redacted schema status, start in the reviewed network topology and verify representative local workflows. No unattended upgrades or in-place schema downgrade.

On failure stop services, retain failed state for protected operator review and restore the matching valid old backup/application pair. Restore verifies manifest/checksum/app/schema/integrity/FKs/storage, snapshots valid current state, stages migration before atomic same-filesystem publication and retains rollback on failure. It invalidates sessions, consents, activations/schedules and old outbox work, then holds browser access. The operator must compare historical state with later deletions/consent and explicitly purge identities/profiles that must remain deleted before offline reconciliation releases access. Regrant current consent and review credentials/provider state separately. Restoring a snapshot never automatically proves later deletions were respected.

Lost key: integrations fail closed. Restore the correct separately held keyring or explicitly discard inaccessible ciphertext under reviewed recovery and reenter credentials through protected input. Never silently generate a replacement over inaccessible data. Full host/root compromise and forensic deletion are outside the threat model; backups/filesystem snapshots/WAL/freelist remnants require operator management. No actual licensed dataset is part of private DB recovery.

## Unraid portability

Bind the live database directory from a dedicated direct local disk or pool path and verify the effective filesystem for the database and service lock inside the container. The FUSE user-share view and network mounts are refused by the service lock. Keep the database and its siblings outside mover and other synchronization jobs. The private storage review must identify the exact pool, filesystem, mount path, service UID/GID and no-mover policy. Map only the reviewed data/key/backup/cache paths and retain the existing isolation settings and recovery procedure. [Unraid share and mount semantics](https://docs.unraid.net/unraid-os/using-unraid-to/manage-storage/shares/)

Compose 5.8.1 rendered the base web and maintenance-worker plan with identical private data and config mounts, distinct backup and key roles, a shared numeric service identity, explicit bind sources and an offline worker. Qualifying Unraid still requires the exact target OS, Engine and Compose versions, effective mount and lock behavior, isolation and an authorized synthetic upgrade and separate-directory rollback on that installation. No Unraid inspection or change was made.

## Required eventual deployment authorization

Approval must name: reviewed commit/tree and immutable image, exact private host and destination paths, service UID/GID, configuration/key/backup handling, hostname/certificate/proxy, published proxy ports, permitted IPv4/IPv6 client scope, finite commands/changes/tests, provider/delivery scope, stop conditions, backup checkpoint and rollback steps. Any change to those facts returns the affected step for review. No deployment follows automatically from Checkpoint 1, green CI, provider approval or this document.


## Current prerequisite disposition

The previously unresolved target is resolved and all eight approved reads are complete. Do not repeat inspection or request credentials. The next host decision would authorize specific prerequisite installation/privilege/storage changes, followed by a separate finite deployment plan binding reviewed image/tree, paths/service identity/backup failure domain, proxy/hostname/certificate and restricted IPv4/IPv6 client tests with stop/rollback. No host change follows from green checks. Use the [backup compatibility procedures](PHASE-5-OPERATIONS.md#focused-security-continuation-backup-locking-health-and-version-compatibility). Unraid remains a prepared portability plan with no server access/change.

## Infrastructure proposal before deployment

The [Docker/Compose infrastructure proposal](PHASE-5-MOJITO-DOCKER-PROPOSAL.md) now names exact official candidates, literal v2/manual versus current v5/apt distinction, conventional/rootless tradeoffs, privilege/service/network/storage impacts, proposed additional bounded reads and rollback. No proposed read/change was executed; the accepted eight-command inspection remains the only remote evidence. No deployment authority.

## Current additional inspection and accepted infrastructure choice

[Actual R-1/Mojito checkpoint](PHASE-5-R1-RESULTS.md) records the completed14 newly authorized reads in addition to the prior eight. Conventional Engine/operator-only sudo/nonroot containers and signed APT Compose5 are accepted architecture/version decisions only. [Exact five-package proposal and remaining gates](PHASE-5-MOJITO-DOCKER-PROPOSAL.md) supersede the manual-v2 option. Existing IPv4 forwarding, private routing/firewall compatibility, source/index/transaction review, protected destinations/backup failure domain and deployment/client acceptance remain unresolved. No new host change authority.

## Operator firewall review before any installation

[Current network review](PHASE-5-MOJITO-NETWORK-REVIEW.md) records the completed7+3 additional reads, existing forwarding/NAT/early native restrictions, candidate-only address pools, root-only Engine socket and bounded repo-prep/install/first-start/rollback decisions. The default install command is not authority to autostart Engine. No host state changed; effective ingress/private HTTPS/client/restore acceptance remains later.
