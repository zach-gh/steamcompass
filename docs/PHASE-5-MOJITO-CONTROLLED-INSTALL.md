# Controlled Engine installation proposal — unexecuted

**Latest continuation (December6,2026 Eastern):** [Actual C-1-build/I-1B results](PHASE-5-C1-BUILD-I1B-RESULTS.md): exact6253b34 offline derivative verified/retained with selection=false, source cleaned and ledger spent; five exact packages installed under persistent masks with inactive units/policy cleanup and no startup. Two pre-install stops and verified staged-cache continuation preserved. [Targeted Compose scope/expiry](PHASE-5-COMPOSE-TARGETED-REVIEW.md) remains installation-only; [selection/config/start decisions](PHASE-5-NEXT-SELECTION-CONFIG-START.md) are unexecuted. All further operational/provider/security/production/v1 gates remain HOLD; older stage descriptions below are historical.

**Latest continuation (December5,2026 Eastern):** [Actual C-1/I-1A results](PHASE-5-C1-I1A-RESULTS.md): exact2cc4f48 one verified November acquisition/zero retries, protected retained source and permanently spent ledger; no build. Five pinned debs verified/inspected without execution or Mojito change; Compose linked BuildKit0.33.1 advisory applicability remains unresolved before I-1B. [Exact offline-build/recipient decision](PHASE-5-C1-BUILD-DECISION.md) and [installation/inhibition commands](PHASE-5-I1B-INSTALL-DECISION.md) remain unexecuted. A-1 supported-case evidence accepted; recurring/unobserved/provider/security/production/v1 gates remain HOLD. Earlier unexecuted-stage descriptions below are historical.

[RP-1 results](PHASE-5-A1-RP1-RESULTS.md) establish a signed repository and an exact five-new-package preview, not installation/startup authority. Mojito remains the first deployment host; Unraid portability and all effective Compose isolation constraints remain required. The steps below are the proposed subsequent decision, not commands executed by this checkpoint.

## I-1 scope to approve separately

Bind the reviewed published checkpoint, private host, operator, maintenance window, exact five versions/public package hashes from the [transaction evidence](phase-5-a1-rp1-results/rp1-repository-transaction.json), proposed runtime paths and rollback. Approve download/inspection and installation separately from first daemon startup. Explicitly account for package-created docker system group, package files/database state and new unit enablement; **no interactive user membership change**. No other upgrade/removal/dependency or version substitution. Re-run policy and the exact simulation immediately before installation; any drift is a stop, not automatic approval.

Before installation, review the five downloaded, signed-index-hash-matching debs and maintainer scripts/unit files privately: actual bundled runc/Go/BuildKit versions, supported daemon flags, start/enable/restart paths and policy-rc.d compliance. Download-only preparation must itself be authorized; none occurred in RP-1. Refuse a script that directly starts a daemon outside the reviewed inhibition. Current advisory review is contextual; refresh against actual bytes, not version labels alone. Check unrelated workloads' dependence on containerd/runc, and do not replace an existing runtime implicitly.

The exact intended transaction, **proposal only**, is:

```sh
apt-get --simulate install --no-install-recommends \
  docker-ce=5:29.10.1-1~ubuntu.26.04~resolute \
  docker-ce-cli=5:29.10.1-1~ubuntu.26.04~resolute \
  containerd.io=2.4.2-4~ubuntu.26.04~resolute \
  docker-buildx-plugin=0.39.1-1~ubuntu.26.04~resolute \
  docker-compose-plugin=5.8.1-1~ubuntu.26.04~resolute
```

Only a separately approved installation replaces `--simulate` with the reviewed real transaction. Use no recommends, allow-unauthenticated, force, autoremove or general upgrade. Reuse reviewed per-invocation APT hook controls; maintainer scripts are distinct from APT invocation hooks and are not suppressed by them.

## Inhibit package autostart and socket activation

The bounded read found `/usr/sbin/policy-rc.d` absent. Recheck it and all parent/symlink/ownership conditions at the actual operation; if present, stop without reading/overwriting its contents by implication. Create only a temporary root:root0755, create-exclusive task-owned policy file containing:

```sh
#!/bin/sh
exit 101
```

This intentionally denies service actions during the short package transaction, including any unrelated request; use an exclusive maintenance window with no concurrent package work. Save inode/owner/mode/content identity and original unit enablement/active/mask state privately. Before the transaction, add separately approved **runtime** masks for docker.service, docker.socket and containerd.service only after verifying they are absent/inactive, unmasked and have no existing runtime-path collision. Do not use `--now` to stop an unexpected existing service. Verify all three masks before installation. A reviewed package script that ignores either inhibition is a stop before executing it.

On completion or failure, verify no daemon/socket became active. Remove the temporary policy file only if its recorded identity/content remain unchanged; otherwise retain/report a collision. Retain task-created runtime masks and deliberately disabled new units until a controlled first-start decision; runtime masks alone do not survive reboot. Prevent persistent package enablement from causing reboot startup: record and remove only the new package-created enablement links under approved unit-specific disable operations, while preserving original unrelated enablement. If that cannot be established exactly, stop with the host explicitly in maintenance and retain inhibition; do not reboot into an unknown service state. No generic unmask/enable/disable command or automatic reboot.

Record exact installed package versions, unchanged pre-existing packages, inactive units, remaining masks, new enablement disposition and group membership. Validate CLI/Compose locally without contacting a daemon. No test container, image pull or `hello-world` follows installation. Docker group existence is a package effect, not permission to add the operator to it.

## Configuration validation without starting Engine

Recheck `/etc/docker/daemon.json` absence; collision means stop without implicit content inspection/replacement. Stage exactly the [accepted proposed daemon JSON](PHASE-5-MOJITO-NETWORK-REVIEW.md): firewall-backend iptables, iptables/ip6tables true, ip-forward false, ip-forward-no-drop true, IPv6 bridge disabled, default bridge172.29.0.1/24 and automatic172.28.0.0/16 split/24. Do not publish even this configuration until address approval and exact daemon/unit review are complete. Use `dockerd --validate --config-file <protected-staged-file>` only; this must exit without starting a daemon. Reconcile unit ExecStart flags, especially socket activation/host arguments, with JSON; omit a competing hosts key. Stop on unsupported options or conflicts. Successful syntax validation does not prove network isolation or daemon behavior.

Propose a create-only `/etc/systemd/system/docker.socket.d/10-root-only.conf`, root:root0644:

```ini
[Socket]
SocketUser=root
SocketGroup=root
SocketMode=0600
```

Review the exact vendor socket/unit first: a drop-in cannot make an unexpected extra TCP listener safe. Verify effective listen addresses and ownership/mode after any later start. No TCP API, agent forwarding, mounted Docker socket or interactive-account docker membership. Stage/validate the drop-in while units stay inhibited; daemon-reload and publication themselves need I-1 scope. Verify effective config with systemd's no-start inspection, never start to test parsing.

## First startup remains a separate gate

The seven-read snapshot found no candidate overlap in any returned route table, but a nonstandard policy rule exists. Obtain finite owner-reviewed allocation/policy/link/namespace/VPN and current host-listener facts before accepting bridge/pools. Candidate backend172.30.0.0/24 and ingress172.30.1.0/24 remain future planning only; no network create or allocation now. Resolve existing wildcard host-service reachability from new bridge addresses **before** creating the bridge. Default ACCEPT and active UFW are not protection proofs.

First-start approval must bind private chosen allocations, ownership/storage/backup, exact units/config, persistent inhibition disposition and bounded observation/rollback. Preserve IPv4 forwarding1/IPv6 forwarding0, existing ACCEPT policies and every unrelated forwarding/NAT/mark/raw rule and early native restriction; use iptables backend through existing nf_tables compatibility. No UFW reload/disable, native-table migration, sysctl edit, broad bridge trust, global DROP/ACCEPT or generic firewall restore. Allow Docker-managed rules only within the explicitly approved first-start effects. The existing restricted network's host-access/egress/private-destination/IPv6 restrictions must continue. Plan before/after bounded comparisons and functional checks for existing unrelated services with owner-approved synthetic traffic; do not invent success from static rules.

Container/application deployment is a later decision even after successful Engine startup. Define host-input, egress/lateral and published-ingress boundaries for the two owned SteamCompass bridges; retain unpublished backend/internal network, network-none worker, private proxy ingress and nonroot/resource/read-only/capability/security constraints. DOCKER-USER sees post-DNAT destinations; any original-host-port match requires reviewed conntrack/equivalent. No blanket private subnet exception or unrelated traffic changes.

## Exact rollback boundaries

Before I-1, record the five-package absence/state, repository files' identities, unit/mask/enablement baseline and task-owned future config paths. On failed install keep starts inhibited; inspect dpkg's actual partial state, simulate removal of only newly installed approved packages and stop if it would affect unrelated packages/services. No automatic purge/autoremove, data-root deletion or broad dependency rollback. Remove only unchanged task-owned config/drop-in/policy/mask/link state when safe; preserve/report changed files. Do not remove a pre-existing system group, users or repository configuration retained by successful RP-1 without explicit rollback authority.

A later failed first startup may need stopping only newly started units and deleting only verified unused task-owned Docker network/rule state. Exact rules depend on that future observed state; **no executable generic firewall restore/delete is proposed**. Never flush tables or delete unrelated NAT/native restrictions. Preserve diagnostic evidence privately and stop if ownership is ambiguous. Pre-start package rollback and post-start networking recovery are distinct decisions; both require bounded operator review.
