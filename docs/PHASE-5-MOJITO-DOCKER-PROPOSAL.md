# Mojito Docker infrastructure proposal — no commands authorized here

The maintainer identifies the intended host as Ubuntu26.04 LTS. The accepted eight reads establish Linux/x86_64 and command-not-found for Docker/Compose in that approved shell, not global absence. No additional host reads, sudo, installation, account/group/service/firewall/storage change or deployment occurred. Existing unrelated services are unknown; this proposal must not remove or replace their runtime.

## Engine and Compose choice

Recommend conventional system Engine with nonroot application containers and operator-only sudo access to the local Unix socket. It directly matches reviewed Compose UID10001:10001, bind mounts, internal backend, external private HTTPS proxy on443, and CPU/memory/PID controls. Do not grant the interactive account docker-group membership: that access is effectively root authority. Do not expose the Engine API on TCP or mount its socket in any container. [Docker operator model](https://docs.docker.com/engine/install/linux-postinstall/).

Rootless reduces daemon privilege, but needs subordinate IDs/uidmap and user-service lifecycle review. Bind ownership must map the container service ID into subordinate host IDs; simply chowning to10001 would not suffice. It also requires proving cgroup delegation for all reviewed limits and a reviewed privileged-port solution for443. That adds host/user-namespace/network changes whose prerequisites are uninspected. Keep rootless a supported alternative requiring its own mapped-ownership/resource/HTTPS evidence rather than silently weakening controls. [Rootless prerequisites](https://docs.docker.com/engine/security/rootless/), [resource/port constraints](https://docs.docker.com/engine/security/rootless/tips/).

**Compose version decision is explicit:** official documentation supports both v2 and v5 and describes v5 as functionally equivalent CLI plus Go SDK. The current resolute stable apt index offers v5, not v2. Do not label v5 as v2 or install it silently. To meet the literal requested v2 proposal, use the official standalone CLI-plugin artifact **v2.40.3**, the newest published stable v2 tag found in official tag metadata, released2025-10-30. Its age requires current artifact/advisory review before installation; tag existence alone is no security acceptance. Alternative recommendation for simpler package stewardship is the current signed apt plugin v5.8.1, only if the maintainer expressly accepts that version choice. Neither choice is installed. [Official version history](https://docs.docker.com/compose/intro/history/), [plugin installation](https://docs.docker.com/compose/install/linux/), [v2.40.3 release](https://github.com/docker/compose/releases/tag/v2.40.3).

## Exact sources, signature chain and versions

Use only Docker's HTTPS Ubuntu apt source, `https://download.docker.com/linux/ubuntu`, suite `resolute`, component `stable`, architecture `amd64`. Deb822 source file `/etc/apt/sources.list.d/docker.sources` must name `Signed-By: /etc/apt/keyrings/docker.asc`; no global apt-key or trusted=yes. Retrieve the public key from `/linux/ubuntu/gpg`, compare primary fingerprint `9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88`, and fail on mismatch. A disposable local public-key check verified the December4 InRelease signature under that key's signing subkey. It did not change Mojito or existing credentials/trust stores. Future apt must verify InRelease and index/package hashes again. [Official Ubuntu installation](https://docs.docker.com/engine/install/ubuntu/).

Public resolute/amd64 package metadata reviewed2026-12-05 supplies these exact intended candidates:

| Package | Version |
|---|---|
|docker-ce|5:29.10.1-1~ubuntu.26.04~resolute|
|docker-ce-cli|5:29.10.1-1~ubuntu.26.04~resolute|
|containerd.io|2.4.2-4~ubuntu.26.04~resolute|
|docker-buildx-plugin|0.39.1-1~ubuntu.26.04~resolute|
|docker-compose-plugin, **alternative v5 only**|5.8.1-1~ubuntu.26.04~resolute|

[Official signed-index location](https://download.docker.com/linux/ubuntu/dists/resolute/). Engine/CLI must match; no unpinned latest or convenience script. Review native Ubuntu prerequisite packages ca-certificates/curl/gnupg and full apt dependency transaction before approval; their exact versions require host package facts. A missing candidate or changed dependency plan stops execution for review, not substitution. No unattended Docker major/package updates; refresh security advisories and approve supported fixes with rollback, rather than indefinitely freezing vulnerable versions.

For literal v2: proposed artifact URL is `https://github.com/docker/compose/releases/download/v2.40.3/docker-compose-linux-x86_64`; official release API reports digest `sha256:dba9d98e1ba5bfe11d88c99b9bd32fc4a0624a30fafe68eea34d61a3e42fd372`. This is metadata, not a downloaded/audited binary. During separately approved installation, fetch into protected operator staging, compare sha256 against that reviewed digest and official checksum asset, review provenance/available attestations and current vulnerabilities, then install root-owned0755 at `/usr/local/lib/docker/cli-plugins/docker-compose`. Do not install the apt Compose5 plugin simultaneously or permit a user plugin to shadow the reviewed one. The release-metadata checksum is an integrity pin, not a detached signature or a claim that provenance was independently verified. Manual plugin updates need explicit reviewed replacement and prior-binary rollback.

## Exact additional read-only facts proposed — unexecuted

The following bounded reads need new authority; the earlier eight-read authorization is spent/completed. No sudo, private configuration content, environment dump, logs or home traversal is proposed. Raw outputs remain private; publish only sanitized dispositions.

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

Missing packages/inactive services/unassigned numeric IDs can return nonzero; classify rather than run broader diagnostics. Any existing containerd/runc/Docker/Podman dependency or service blocks automatic replacement. Existing firewall/router/service compatibility requires maintainer-reviewed policy/topology facts and, if necessary, its own bounded inspection approval; these reads do not prove isolation or absence of unrelated workloads. Do not execute Docker's blanket conflict-removal example against this host.

## Proposed finite change sequence — requires later approval

1. Bind exact host, reviewed installation commands/package transaction/Compose choice and rollback, baseline service/package/network states, maintenance window, protected paths and stop conditions in a finite infrastructure authorization. Confirm administrator access separately. This is not SteamCompass deployment approval.
2. After checking existing source/key files for collisions under that future scope, provision the reviewed Signed-By key/source and refresh apt indexes. Verify candidate and simulated transaction. Stop on removals, downgrades, unrelated service/reboot demands, different versions or unresolved signatures. No general dist-upgrade, apt autoremove or conflict removal.
3. The intended privileged package transaction for the literal v2 route is:

```sh
sudo apt-get install --no-install-recommends docker-ce=5:29.10.1-1~ubuntu.26.04~resolute docker-ce-cli=5:29.10.1-1~ubuntu.26.04~resolute containerd.io=2.4.2-4~ubuntu.26.04~resolute docker-buildx-plugin=0.39.1-1~ubuntu.26.04~resolute
```

Package installation can create/start system docker/containerd services and a docker group, even with no containers. Approve that explicitly only after networking/unrelated-service review. No account is added to that group. Install the reviewed v2 plugin separately as above; alternative v5 uses the exact apt plugin only after an explicit version decision. No Docker Desktop, rootless-extras/convenience script or host service replacement.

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

Confirm exact CLI plugin source/digest and no shadowing privately; do not dump resolved secret configuration. For rollback of an entirely new, unused Engine only, first stop docker.socket/docker.service and newly introduced containerd.service, then remove **only the four recorded newly installed packages** with `sudo apt-get remove docker-ce docker-ce-cli containerd.io docker-buildx-plugin`. If apt Compose5 was selected, include only that newly installed plugin. Stop if any unrelated workload/service now depends on them. Restore preexisting service enablement and explicitly reviewed network state from the installation baseline; no generic firewall flush or guessed sysctl reset. Remove only the created Docker source/key/plugin files, or restore their recorded prior versions. Retain `/var/lib/docker`, `/var/lib/containerd`, logs and every application/key/backup/cache directory for operator review; no purge, autoremove or rm-rf. A rollback that needs unrelated runtime changes returns for approval.

Mojito remains first host. Unraid portability retains the same Compose isolation/ownership/backup/HTTPS contracts; do not apply Ubuntu apt instructions to Unraid or assume its existing Docker state. Full production/security/v1 and exact deployment-candidate audit remain HOLD.
