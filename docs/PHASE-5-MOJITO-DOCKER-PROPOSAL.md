# Mojito Docker infrastructure proposal — inspected prerequisites, no installation authority

**Latest continuation (December5,2026):** [Actual A-1/RP-1 results](PHASE-5-A1-RP1-RESULTS.md) supersede earlier unexecuted A-1/repository-preparation status only. A-1 exact845e536: four complete responses, zero retries, both supported and private owner comparison, permanently spent. RP-1 signed repository retained; exact five-new-package preview, no installation/start/firewall change. [Controlled installation](PHASE-5-MOJITO-CONTROLLED-INSTALL.md) and [C-1 acquisition/build](PHASE-5-C1-NEXT-AUTHORIZATION.md) remain separate unexecuted decisions. E-4 supported-case evidence awaits independent disposition; E-3/E-6 accepted, other gates/full production/security/v1 HOLD. Earlier stage descriptions below remain historical.

**Current infrastructure review:** [operator firewall assessment and concrete next decisions](PHASE-5-MOJITO-NETWORK-REVIEW.md) supersede earlier unknown-rule and autostart assumptions. Additional seven source/backend reads and three exact operator-admin reads are complete, read-only. No installation or further read authority.

The maintainer accepts conventional Engine, operator-only sudo administration, nonroot application containers and signed APT-managed Compose5 as the proposed architecture/version choice. The newly authorized fourteen read-only commands completed using existing strict SSH, in addition to the previously accepted eight reads. [Sanitized results](phase-5-r1-results/mojito-prerequisites.json) confirm Ubuntu26.04/resolute amd64, no queried runtime packages returned, inspected services inactive/not-found, ext4/rw storage with about205GiB available and cgroup v2. This is not global proof that no manually installed runtime or unrelated service exists. No sudo, apt update, installation, account/group/service/firewall/storage change or deployment occurred.

## Engine and Compose choice

The maintainer accepts conventional system Engine with nonroot application containers and operator-only sudo access to the local Unix socket. It directly matches reviewed Compose UID10001:10001, bind mounts, internal backend, external private HTTPS proxy on443, and CPU/memory/PID controls. Do not grant the interactive account docker-group membership: that access is effectively root authority. Do not expose the Engine API on TCP or mount its socket in any container. [Docker operator model](https://docs.docker.com/engine/install/linux-postinstall/).

Rootless reduces daemon privilege, but needs subordinate IDs/uidmap and user-service lifecycle review. Bind ownership must map the container service ID into subordinate host IDs; simply chowning to10001 would not suffice. It also requires proving cgroup delegation for all reviewed limits and a reviewed privileged-port solution for443. That adds host/user-namespace/network changes whose prerequisites are uninspected. Keep rootless a supported alternative requiring its own mapped-ownership/resource/HTTPS evidence rather than silently weakening controls. [Rootless prerequisites](https://docs.docker.com/engine/security/rootless/), [resource/port constraints](https://docs.docker.com/engine/security/rootless/tips/).

**Accepted version decision:** use the current official signed APT-managed Compose plugin **5.8.1**, rather than manually installing the older v2 binary. The original Compose v2 requirement now permits supported functionally compatible successors, including v5, while preserving every effective resource/isolation/ownership/networking/HTTPS and portability requirement. Architecture/version acceptance is not package installation or deployment authority. Future versions still need supported compatibility/security review, not automatic upgrades. [Official version history](https://docs.docker.com/compose/intro/history/), [plugin installation](https://docs.docker.com/compose/install/linux/).

## Exact sources, signature chain and versions

Use only Docker's HTTPS Ubuntu apt source, `https://download.docker.com/linux/ubuntu`, suite `resolute`, component `stable`, architecture `amd64`. Deb822 source file `/etc/apt/sources.list.d/docker.sources` must name `Signed-By: /etc/apt/keyrings/docker.asc`; no global apt-key or trusted=yes. Retrieve the public key from `/linux/ubuntu/gpg`, compare primary fingerprint `9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88`, and fail on mismatch. A disposable local public-key check verified the December4 InRelease signature under that key's signing subkey. It did not change Mojito or existing credentials/trust stores. Future apt must verify InRelease and index/package hashes again. [Official Ubuntu installation](https://docs.docker.com/engine/install/ubuntu/).

Public resolute/amd64 package metadata reviewed2026-12-05 supplies these exact intended candidates:

| Package | Version |
|---|---|
|docker-ce|5:29.10.1-1~ubuntu.26.04~resolute|
|docker-ce-cli|5:29.10.1-1~ubuntu.26.04~resolute|
|containerd.io|2.4.2-4~ubuntu.26.04~resolute|
|docker-buildx-plugin|0.39.1-1~ubuntu.26.04~resolute|
|docker-compose-plugin|5.8.1-1~ubuntu.26.04~resolute|

[Official signed-index location](https://download.docker.com/linux/ubuntu/dists/resolute/). Engine/CLI must match; no unpinned latest or convenience script. The approved dpkg read returned installed prerequisites ca-certificates20261130ubuntu0.26.04.1, curl8.18.0-1ubuntu2.8 and gnupg2.4.8-4ubuntu3.1. No prerequisite upgrade is proposed here. The complete candidate/dependency transaction and any new package/service changes still require review after separately approved repository/index preparation. A missing candidate or changed dependency plan stops execution for review, not substitution. No unattended Docker major/package updates; refresh security advisories and approve supported fixes with rollback, rather than indefinitely freezing vulnerable versions.

The historical manual-v2 alternative is not selected. Do not download or install that artifact, mix manual and APT plugins, or permit a user plugin to shadow the reviewed signed-package plugin. Check source/key/plugin collisions under separately approved bounded prerequisites before any write.

## Completed additional read-only inspection — exact command record

The maintainer authorized exactly the following fourteen commands against the established target. All were attempted once; the operation is complete, not standing inspection authority. Raw outputs remain protected privately. No extra command, sudo, configuration/environment/log/home inspection or modification followed.

```sh
cat /etc/os-release
dpkg --print-architecture
dpkg-query -W -f='${binary:Package} ${Version} ${db:Status-Status}\n' docker.io docker-ce docker-ce-cli containerd containerd.io runc podman-docker docker-compose docker-compose-v2 docker-compose-plugin docker-buildx-plugin ca-certificates curl gnupg
systemctl is-active docker.service docker.socket containerd.service
systemctl is-enabled docker.service docker.socket containerd.service
findmnt -no FSTYPE,OPTIONS --target /var/lib
df -P -- /var/lib
stat -fc '%T' /sys/fs/cgroup
sysctl -n net.ipv4.ip_forward net.ipv6.conf.all.forwarding
ip -j -4 route show
ip -j -6 route show
ss -H -ltn '( sport = :443 or sport = :2375 or sport = :2376 )'
getent passwd 10001
getent group 10001
```

Exit codes were0,0,1,4,4,0,0,0,0,0,0,0,2,2. dpkg-query returned only the three installed prerequisites; the eleven named Docker/containerd/runc/Podman/Compose/Buildx package names were not returned. Both service queries classified the three inspected units as inactive/not-found; code4 is expected for absent units. The candidate UID/GID10001 lookups returned no entry (code2), not an identity reservation or complete storage/process collision proof. No removal of any package is warranted by these reads.

The candidate Engine storage filesystem is local ext4/rw, with about205GiB available at inspection. statfs reports cgroup2fs; controller/resource enforcement is still a later runtime verification. IPv4 forwarding is already1 and IPv6 forwarding0. Both address families have default routes; no inspected nondefault IPv4 route overlapped the standard172.17.0.0/16 bridge range. This does not select a safe address pool or prove policy-routing/VPN/other-namespace compatibility. Raw subnet/interface/gateway details stay private. No TCP listener was returned for443/2375/2376 at that snapshot; firewall reachability, UDP, namespace and later port availability are unproven.

Existing IPv4 forwarding makes the effect of Docker bridge/FORWARD/NAT policy a specific **pre-installation gate**, even without any queried runtime package. Limited reads do not establish full firewall or unrelated-service/dependency compatibility. Do not execute blanket conflict removal, assume that an unused443 means HTTPS is ready, or choose a container subnet without reviewing the private route facts.

## Proposed finite change sequence — requires later approval

1. Bind exact host, reviewed installation commands/package transaction/Compose choice and rollback, baseline service/package/network states, maintenance window, protected paths and stop conditions in a finite infrastructure authorization. Confirm administrator access separately. This is not SteamCompass deployment approval.
2. After checking existing source/key files for collisions under that future scope, provision the reviewed Signed-By key/source and refresh apt indexes. Verify candidate and simulated transaction. Stop on removals, downgrades, unrelated service/reboot demands, different versions or unresolved signatures. No general dist-upgrade, apt autoremove or conflict removal.
3. The intended privileged transaction for the accepted conventional Engine plus signed APT Compose5 choice is:

```sh
sudo apt-get install --no-install-recommends docker-ce=5:29.10.1-1~ubuntu.26.04~resolute docker-ce-cli=5:29.10.1-1~ubuntu.26.04~resolute containerd.io=2.4.2-4~ubuntu.26.04~resolute docker-buildx-plugin=0.39.1-1~ubuntu.26.04~resolute docker-compose-plugin=5.8.1-1~ubuntu.26.04~resolute
```

Package installation can create/start system docker/containerd services and a docker group, even with no containers. Do not run this transaction until the exact network proposal, reviewed autostart inhibition, daemon configuration and root-only socket policy are approved; package creation and controlled first start are separate boundaries. No account is added to that group. Compose5 is part of that exact signed transaction; no separate manual plugin is selected. No Docker Desktop, rootless-extras/convenience script or host service replacement.

4. Docker's default bridge management creates firewall/NAT rules and can enable IPv4/IPv6 forwarding and change forwarding policy. Published container ports can bypass ufw policy. Do not disable rule management, flush host rules or assume unchanged unrelated routing. Keep the reviewed backend unpublished/internal and proxy-only private ingress as a later deployment gate. Default iptables policy and any nftables migration must be reconciled explicitly; official installation/network pages describe different backend scope, so an existing ruleset needs actual review. No firewall edit is part of this installation proposal. [Docker networking implications](https://docs.docker.com/engine/network/packet-filtering-firewalls/).
5. Review collision-free numeric nonroot UID/GID and private destinations before provisioning. Proposed role layout is separate config, data, keys, backups and licensed-cache directories,0700 service-owned with0600 files. An eventual `sudo install -d -m0700 -o <reviewed-uid> -g <reviewed-gid> -- <each-exact-new-role-path>` must name only approved new paths; no recursive chown, inherited home permissions or automatic Compose creation. Dedicated backup storage must establish an independent failure domain; same parent ext4/free space alone does not. Root-owned parent access, separate key recovery, read-only cache mount and recipient notices remain required. Actual paths/identities are private and not chosen here.
6. Verify the exact installed binaries and service states with the commands below. No hello-world download/run, image pull, container or published port is needed for package verification. Service boot enablement is a named change in the eventual authorization, not an automatic step hidden in verification. SteamCompass image/certificates/proxy/client tests and deployment need their own later approval.

## Verification and rollback command forms — not executed

```sh
sudo docker version --format '{{.Client.Version}} {{if .Server}}{{.Server.Version}}{{end}}'
sudo docker compose version --short
sudo docker info --format '{{.CgroupVersion}} {{.CgroupDriver}} {{json .SecurityOptions}}'
systemctl is-active docker.service docker.socket containerd.service
systemctl is-enabled docker.service docker.socket containerd.service
sudo docker compose --project-name steamcompass --file <reviewed-compose> config --quiet
```

Confirm exact CLI plugin source/digest and no shadowing privately; do not dump resolved secret configuration. For rollback of an entirely new, unused Engine only, first stop docker.socket/docker.service and newly introduced containerd.service, then remove **only the five recorded newly installed packages** with `sudo apt-get remove docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin`. Stop if any unrelated workload/service now depends on them. Restore preexisting service enablement and explicitly reviewed network state from the installation baseline; no generic firewall flush or guessed sysctl reset. Remove only the created Docker source/key/plugin files, or restore their recorded prior versions. Retain `/var/lib/docker`, `/var/lib/containerd`, logs and every application/key/backup/cache directory for operator review; no purge, autoremove or rm-rf. A rollback that needs unrelated runtime changes returns for approval.

Mojito remains first host. Unraid portability retains the same Compose isolation/ownership/backup/HTTPS contracts; do not apply Ubuntu apt instructions to Unraid or assume its existing Docker state. Full production/security/v1 and exact deployment-candidate audit remain HOLD.


## Completed source/backend and administrator prerequisites

The maintainer separately authorized and completed the following seven checks; no returned runtime commands or proposed source/key/manual-plugin files, UFW active/firewalld inactive and nf_tables-compatible tooling. Expected absence is evidence, not permission to install:

```sh
command -v docker dockerd containerd runc
test -e /etc/apt/sources.list.d/docker.sources
test -e /etc/apt/keyrings/docker.asc
test -e /usr/local/lib/docker/cli-plugins/docker-compose
systemctl is-active ufw.service firewalld.service
iptables --version
nft --version
```

The operator also completed exactly `sudo iptables-save`, `sudo ip6tables-save` and `sudo nft list ruleset` in a secure terminal, all exit0, with raw rules protected privately and no edits. [Measured rules and proposed compatible startup](PHASE-5-MOJITO-NETWORK-REVIEW.md) show existing ACCEPT forwarding policies, non-Docker routing/NAT dependencies and early native network restrictions. Do not rerun these reads under old authority. Version/service presence alone does not prove manager ownership or every unrelated workload; no firewall/sysctl/service change follows.

A later **repository-preparation** authority must specify source/key collision handling, fingerprint verification, supported candidate/advisory refresh, bounded index refresh and transaction preview. Once approved source/index data exists on the host, the intended read/preview forms are `apt-cache policy docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin` and `apt-get --simulate install --no-install-recommends` with all five exact version assignments above. Do not run apt update, add the source, install, substitute a version or accept new dependency/removal/service effects before that authority and transaction review. Existing prerequisite versions do not prove the future apt resolver plan.

Provisioning still needs approved new private path/ownership values, a numeric service identity collision review, independent backup failure domain, separate key recovery and an explicit isolated network/HTTPS/client plan. No directory, user/group or data ownership was changed. Package installation, service startup/enablement, firewall/storage preparation and application deployment remain separate finite approvals.
