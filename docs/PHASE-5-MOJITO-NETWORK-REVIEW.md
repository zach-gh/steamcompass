# Mojito firewall-compatible Engine proposal — no change authority

**Latest continuation (December5,2026):** [Actual A-1/RP-1 results](PHASE-5-A1-RP1-RESULTS.md) supersede earlier unexecuted A-1/repository-preparation status only. A-1 exact845e536: four complete responses, zero retries, both supported and private owner comparison, permanently spent. RP-1 signed repository retained; exact five-new-package preview, no installation/start/firewall change. [Controlled installation](PHASE-5-MOJITO-CONTROLLED-INSTALL.md) and [C-1 acquisition/build](PHASE-5-C1-NEXT-AUTHORIZATION.md) remain separate unexecuted decisions. E-4 supported-case evidence awaits independent disposition; E-3/E-6 accepted, other gates/full production/security/v1 HOLD. Earlier stage descriptions below remain historical.

The maintainer accepts conventional Engine, signed APT Compose5, operator-only sudo and nonroot containers. The accepted fourteen-read inspection is supplemented by exactly seven newly authorized nonprivileged reads and three exact administrator reads run by the operator in a secure local/SSH terminal. All operations were read-only; no repository/index, package, group, service, directory, forwarding or firewall modification occurred on Mojito.

## Measured effective-state findings

[Nonprivileged results](phase-5-s1-results/mojito-nonprivileged.json), [redacted rule assessment](phase-5-s1-results/mojito-firewall-assessment.json). Seven exit codes:1,1,1,1,0,0,0. No queried runtime command name returned; proposed Docker source/key/manual-plugin files were absent at inspection. UFW service active, firewalld inactive; iptables1.8.11 uses nf_tables, nftables1.1.6 is available. Administrator iptables-save/ip6tables-save/nft-list exit codes were0,0,0. Password entry stayed in the operator's SSH sudo prompts; the agent received no password or terminal input. Raw rules and host/interface/address/product details remain protected privately.

Both IPv4 and IPv6 compatibility filter tables have INPUT/FORWARD/OUTPUT policy ACCEPT. Existing non-Docker forwarding, NAT, marking and raw filtering are present. A separate native inet table has early input/forward hooks at priority-110, policy accept with explicit restrictions for one existing network: tightly bounded host access, a constrained egress interface, no forwarded IPv6, and denied private/special-use destinations. Keep those restrictions intact. Default ACCEPT is not proof of unrestricted traffic, and a native accept does not cancel another hook's later drop.

UFW's active service does **not** prove ownership/enforcement of the inspected rules: no UFW-named chains/table were identified. Do not disable/reload UFW, translate/delete the native table or invent a manager attribution. The rules indicate existing networking dependencies, not an exhaustive inventory of running workloads or VPN/policy-routing configuration. Prior authorized sysctl snapshot remains IPv4 forwarding1/IPv6 forwarding0; it is not a fresh boot-persistence guarantee.

## Proposed network/backend decisions for later approval

Use Docker's ordinary **iptables backend through the existing nf_tables compatibility tools**, retaining Docker's own rule management. The experimental native Docker nftables backend is not proposed; its ownership and hook model differ. Existing native restrictions must coexist without migration. Do not set iptables=false/ip6tables=false or flush any table. [Docker backend guidance](https://docs.docker.com/engine/network/packet-filtering-firewalls/), [native-backend limitations](https://docs.docker.com/engine/network/firewall-nftables/).

Proposed candidate address plan, **not allocated or globally proven free**:

| Role | Candidate |
|---|---|
|Default bridge|172.29.0.1/24|
|Automatic network pool|172.28.0.0/16 split into /24s|
|Future explicit SteamCompass internal backend|172.30.0.0/24|
|Future dedicated proxy ingress bridge|172.30.1.0/24|

These ranges do not overlap prefixes in the earlier approved main-route snapshot or current IPv4 MASQUERADE source prefixes. Matching a broad private-address deny rule is not evidence of allocated-network overlap; the existing restricted network must remain denied access to these new private destinations. Candidate blocks are public planning examples, not disclosed host addresses. Owner approval and refreshed relevant policy/link/allocation facts are required before reservation. No existing client subnet/interface/address is published or selected here.

The proposed daemon policy is:

```json
{
  "firewall-backend": "iptables",
  "iptables": true,
  "ip6tables": true,
  "ip-forward": false,
  "ip-forward-no-drop": true,
  "ipv6": false,
  "bip": "172.29.0.1/24",
  "default-address-pools": [{"base": "172.28.0.0/16", "size": 24}]
}
```

This is an unexecuted proposal, not a validated installed configuration. Avoid automatic sysctl changes; retain the current forwarding values and filter policies, rather than let startup impose DROP on an existing router. Existing IPv4 forwarding must already be appropriately enabled; a later reboot returning it to0 is a stop condition, not permission to change it. ipv6=false concerns Docker's default bridge, not host IPv6 or an application security waiver. Validate the exact installed daemon/configuration before any start and stop on option conflicts, different unit flags or behavior. [Daemon options and no-start validation](https://docs.docker.com/reference/cli/dockerd/).

Do not assume an UFW rule protects published Docker ports. Before later proxy deployment, define persistent ingress restrictions in the correct Docker forwarding path, limited to **both owned SteamCompass bridge networks**, approved clients and the exact proxy destination. DOCKER-USER sees post-DNAT destinations; matching original host443 requires conntrack or an independently reviewed equivalent. Preserve unrelated forwarding by returning non-SteamCompass traffic to its existing policy. Do not add a global ACCEPT/DROP, wildcard bridge trust, broad private-range exception or bypass of the early native restrictions. Keep the backend unpublished/internal, only the private proxy published, no direct-routing feature and no Docker TCP API. Exact client/interface values and final rules stay private until a finite deployment/network review; none are implemented here. [Docker forwarding policy order](https://docs.docker.com/engine/network/firewall-iptables/).

New bridge addresses also expand the addresses on which existing wildcard-bound host services may be reachable. Before first start, the owner must review that host-input effect; the inspected default ACCEPT policies and active-UFW unit are not proof that new bridge-address access is restricted. Do not change the whole host policy by implication. Before any workload deployment, separately cover owned-bridge-to-host INPUT, forwarded egress and lateral traffic as well as published ingress; default internal networking and DOCKER-USER alone do not prove those boundaries. Allow only reviewed application needs, keep the worker network-none and do not blanket-trust bridge interfaces. No container runs or new host-input rule is authorized here.

## Separate next repository-preparation decision

**RP-1 is a proposal, not authority.** Approve exact private host/time window, collision rechecks, source/key file bytes and rollback before writes. The inspected proposed source/key paths are absent, but stop if they appear or change before execution. Use official HTTPS Ubuntu resolute/stable/amd64, scoped Signed-By and reviewed primary fingerprint9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88 from the [signed-package proposal](PHASE-5-MOJITO-DOCKER-PROPOSAL.md).

The finite repository-preparation operation would stage/verify that public signing key, install only the reviewed docker.asc/docker.sources files, perform an explicitly approved apt index refresh, then return `apt-cache policy` and an `apt-get --simulate install --no-install-recommends` preview for these exact candidates:

- docker-ce and docker-ce-cli:5:29.10.1-1~ubuntu.26.04~resolute.
- containerd.io:2.4.2-4~ubuntu.26.04~resolute.
- docker-buildx-plugin:0.39.1-1~ubuntu.26.04~resolute.
- docker-compose-plugin:5.8.1-1~ubuntu.26.04~resolute.

No install/start/upgrade or daemon configuration in RP-1. Verify signatures/index/package hashes and current advisories; return the full dependency/removal/service transaction for independent review. Refuse candidate substitution, unrelated removals/downgrades/upgrades and changed dependency requirements. Rollback only the newly created source/key files after ownership/content checks, retaining evidence and unrelated repository/index configuration. No global apt cleanup/autoremove.

## Separate installation and first-start decision

Installation is **not ready for unconditional approval** from these reads. First bind package transaction, exact daemon/unit/socket configuration, chosen pools/bridge names, ownership/storage, persistence, maintenance window and rollback. Additional future bounded facts may be needed: `test -e /usr/sbin/policy-rc.d`, `test -e /etc/docker/daemon.json`, `ip -j -4 route show table all`, `ip -j -6 route show table all`, `ip -j -4 rule show`, `ip -j -6 rule show`, `ip -j link show`. None was executed; do not treat this list as permission or assume it covers every unrelated workload. Existing configuration collisions require operator review, not reading or overwriting private files by implication.

1. Prevent package-maintainer automatic Docker/containerd startup while installing. If an operator-approved policy-rc.d mechanism is chosen, it must be checked for existing ownership/policy first, deny the new Docker/containerd units without changing unrelated service policy, and be removed/restored only after matching its reviewed content. No existing policy may be overwritten. The exact inhibition/install/cleanup commands belong in the later installation authority; do not run the five-package install while startup is uncontrolled.
2. Install only the independently accepted transaction, no new user/group memberships. Validate the daemon JSON without starting it. Review vendor unit flags/socket activation before applying a narrowly owned drop-in. To enforce operator-only sudo even if a docker group exists, propose docker.socket `SocketUser=root`, `SocketGroup=root`, `SocketMode=0600`; confirm actual socket permissions after controlled start. Do not add hosts/TCP settings or conflict with vendor `-H` flags.
3. Remove only the task-owned startup inhibition at the approved boundary, then start the reviewed services under finite approval. Verify IPv4/IPv6 forwarding and filter policies remain the approved baseline, all prior forwarding/NAT/native restrictions remain effective, chosen addresses are used, no unexpected interface/route/listener appears and the socket is root-only. Any discrepancy stops new services and returns for review. Do not alter unrelated manager/rules to make a check pass.
4. This first-start phase runs **no SteamCompass container, image pull, published proxy or provider job**. Later deployment additionally needs source/image security audit, private paths/key recovery/backup failure domain, persistent owned ingress filtering and authorized/unauthorized IPv4/IPv6/client tests, including reload/reboot behavior and preserved existing network isolation. No restricted-network access exception is assumed.

## Rollback proposal

Record pre-change service/package/file/network state privately. Stop only newly introduced Engine/socket/containerd services if no unrelated workload depends on them; never stop a preexisting unrelated service. Remove only recorded new Docker packages/files/drop-ins or restore their recorded originals. Restore only configuration/policy changes attributable to this installation, using operator-reviewed current state; **no nft flush, generic iptables-restore, guessed sysctl reset or deletion of foreign chains**. Retain data/key/backup/cache/runtime directories for review; no purge/autoremove/rm-rf. The intended network baseline is preserved v4=1/v6=0 and both compatibility FORWARD policies ACCEPT, with all existing explicit restrictions intact. Concurrent policy changes require operator reconciliation rather than replaying an old entire ruleset.

No repository preparation, package change, service start, firewall/sysctl edit, group/directory creation or deployment was performed. Mojito remains first host; Unraid portability and all production/security/v1 gates remain.
