# Mojito prerequisite findings and deployment preparation — no deployment authority

## Scope and current stop point

Mojito is the intended first private installation. The focused continuation authorizes exactly eight read-only prerequisite commands, with existing strict SSH and IPv4 if necessary. The supplied host label failed name resolution before any remote command; the established alias/target is requested. No successful SSH, private configuration inspection, DNS/proxy/firewall/storage change or deployment occurred. The plan does not assume a proxy, DNS service, certificate authority or storage layout already exists. Public internet deployment is unsupported. Production engineering readiness, private operational installation and full public v1 release are separate outcomes. Mandatory provider/pricing and operational/license gates remain HOLD.

Initial disposable testing uses invented data, loopback TLS and network-none containers. It cannot establish Mojito or client/network readiness. Before actual installation the maintainer must approve a finite plan naming the exact reviewed commit/image digest, host, local paths/ownership, hostname, network scope, ports, changes, stop conditions and rollback. No previous code, provider, credential or documentation approval supplies that authority.

## Proposed deployment architecture

One non-root web process and one separately supervised maintenance/provider worker share a local SQLite directory and protected key directory. SQLite stays on local ext4/XFS/Btrfs/ZFS storage, never SMB/NFS or a folder synchronized by Syncthing. Use a dedicated service UID/GID and 0700 directories/0600 files. The prepared image defaults to 10001:10001; an explicitly chosen non-root service identity can be supplied after ownership review. Do not automatically chown existing host data.

A dedicated canonical HTTPS hostname terminates at an operator-reviewed reverse proxy. The web backend has **no published port**, on an isolated internal Docker network with only its immediate proxy. The proxy strips client forwarding/identity headers and overwrites one Host, X-Forwarded-Host, X-Forwarded-Proto=https and canonical single X-Forwarded-For address. Backend configuration names the exact proxy peer address; unrestricted Uvicorn proxy trust stays off. No alternate forwarded host or comma chain is accepted. Direct backend personal routes are refused. A container-loopback-only /health response is minimal liveness, not authentication/provider/database readiness.

The worker has no network in initial maintenance-only configuration. Future actual provider networking is a separately reviewed change after exact provider activation gates. No renderer performs provider requests. No multi-worker web startup, host networking/PID, Docker socket, privileged container or automatic updater.

Proxy ingress must bind only approved private interfaces, authenticate application users and enforce the approved client/subnet policy for both IPv4 and IPv6. Review routing and Docker firewall interactions; port binding alone is not proof of isolation. Require supported patched Docker Engine >=28 and Compose v2; [Docker's documented pre-28 L2 caveat](https://docs.docker.com/engine/network/port-publishing/) remains relevant to any loopback publication. No public DNS forwarding, router port forwarding or automatic firewall edit is proposed.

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

## Separately proposed read-only inspection

Not executed and not yet authorized. The maintainer would identify the private host and candidate paths first. Limit the session to these exact commands (substitute approved private candidates locally), stop on privilege requirements, unexpected output or a needed additional command. No passwords, tokens, environment dumps, home-directory scans, database reads, logs, container environment inspection or proxy/DNS/key file reads.

```sh
uname -srm
id -u
id -g
docker version --format '{{.Client.Version}} {{if .Server}}{{.Server.Version}}{{end}}'
docker compose version --short
findmnt -no FSTYPE,OPTIONS --target <approved-appdata-directory>
findmnt -no FSTYPE,OPTIONS --target <approved-backup-directory>
df -P -- <approved-appdata-directory> <approved-backup-directory>
stat -c '%a %u:%g %F' -- <approved-appdata-directory> <approved-backup-directory>
```

Intended findings: Linux/kernel/runtime versions, effective identity, local filesystem/mount properties, capacity and candidate-directory ownership/mode. Raw identity, mount options/paths and host-specific outputs stay private. Publish only redacted supported/unsupported findings and capacity totals if approved. A separate later ingress inspection would need its own exact approved commands; this proposal intentionally does not inspect current listeners, firewall rules, running services or private proxy configuration.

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

Use a dedicated local appdata/pool location with tested filesystem semantics and explicit service ownership. Prevent mover/network-share/Syncthing handling of the live SQLite directory; exact Unraid share settings require operator review, not assumptions. Map only the reviewed data/key/backup/cache paths, retain non-root identity, read-only root, capability/process/resource bounds, dedicated proxy network and no Docker socket. Back up under the same online API and offline reconciliation process. This is a portability plan; no actual Unraid server inspection or change has occurred.

## Required eventual deployment authorization

Approval must name: reviewed commit/tree and immutable image, exact private host and destination paths, service UID/GID, configuration/key/backup handling, hostname/certificate/proxy, published proxy ports, permitted IPv4/IPv6 client scope, finite commands/changes/tests, provider/delivery scope, stop conditions, backup checkpoint and rollback steps. Any change to those facts returns the affected step for review. No deployment follows automatically from Checkpoint 1, green CI, provider approval or this document.


## Focused prerequisite disposition

The eight approved reads cover OS/kernel/architecture, current UID/GID, Docker client/server and Compose versions, filesystem/mount options for the approved existing parent, capacity and owner/mode/type. They are already authorized; no broader permission is sought. A strict IPv4 BatchMode/StrictHostKeyChecking connection attempt failed name resolution before the first read. Existing SSH alias/target is missing, so all eight remain **unexecuted**, not unsupported or passing. No alternate hostname guessing, private-home traversal, sudo, environment/container/log/listener/firewall inspection, installation or change followed. Raw diagnostic output was kept private; no host/IP/UID/path is committed.

Until the connection target is supplied and these reads succeed, Docker compatibility/access, local SQLite storage suitability, parent ownership/mode, available capacity and independent backup failure domain remain unknown. The existing parent is a candidate only, never an approved destination. Even a suitable local filesystem/free-space result would not prove backup disk independence or ingress/client acceptance. If a Docker read requires privilege, stop only that inspection and report refusal. Use the exact previously approved command list, retain raw output privately and publish only redacted supported/unsupported findings and specifically approved nonidentifying capacity measurements.

After inspection, a separate finite deployment authorization must still choose paths/UID/GID, local appdata and backup storage, exact image/tree, proxy/hostname/certificates, restricted IPv4/IPv6 client scope, ports/changes/stop conditions and rollback. No existing proxy, DNS provider or certificate authority is assumed. Unraid remains a prepared portability plan; no server access/change occurred. Use the [updated backup identity/compatibility procedures](PHASE-5-OPERATIONS.md#focused-security-continuation-backup-locking-health-and-version-compatibility), including new empty backup storage on legacy upgrade and isolated matching-old-image recovery rather than in-place schema downgrade.
