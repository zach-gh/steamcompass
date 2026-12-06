# I-1B controlled installation decision — proposal only, blocked for review

**Latest continuation (December6,2026 Eastern):** [Actual C-1-build/I-1B results](PHASE-5-C1-BUILD-I1B-RESULTS.md): exact6253b34 offline derivative verified/retained with selection=false, source cleaned and ledger spent; five exact packages installed under persistent masks with inactive units/policy cleanup and no startup. Two pre-install stops and verified staged-cache continuation preserved. [Targeted Compose scope/expiry](PHASE-5-COMPOSE-TARGETED-REVIEW.md) remains installation-only; [selection/config/start decisions](PHASE-5-NEXT-SELECTION-CONFIG-START.md) are unexecuted. All further operational/provider/security/production/v1 gates remain HOLD; older stage descriptions below are historical.

All five exact packages passed I-1A download/hash/static inspection. No package or extracted binary/script ran. [Actual findings](PHASE-5-C1-I1A-RESULTS.md), [package provenance](phase-5-c1-i1a-results/package-provenance.json), [components](phase-5-c1-i1a-results/components.json), [script inventory](phase-5-c1-i1a-results/control-inventory.json), [vendor units](phase-5-c1-i1a-results/vendor-units.json). This proposal refines the [previous installation plan](PHASE-5-MOJITO-CONTROLLED-INSTALL.md); it grants no host access or change authority.

**Do not execute I-1B:** first independently dispose of Compose's linked BuildKit0.33.1 advisory-range finding and accept exact startup-inhibition/maintainer effects. No silent substitution. A contextual client-only disposition needs explicit review; sampled absent daemon markers are insufficient for blanket clearance. Package installation, no-start configuration validation, first daemon startup and application deployment remain separate decisions. No test container/image pull follows installation.

## Concrete finite scope for a later owner approval

Bind the final reviewed checkpoint, private target/operator/window, exact five versions and signed-index SHA256 values already accepted and independently downloaded/read back. Preserve RP-1 source/key files; do not refresh indexes or download dependencies implicitly. Proposed install uses the **same five versions**, exact local verified package paths and no recommends/removals/upgrades/downgrades. Transfer of exactly those five bytes to a new protected host staging directory, root-private logs/control records, package-created docker system group and expected dpkg/unit/SysV helper state are explicit I-1B effects requiring approval. No user joins docker. No unrelated package maintenance, daemon configuration or network change.

The owner selects a new root-owned0700 stage path in the later private instruction; `$i1b_stage` below denotes it, not a shell value supplied by public evidence. Verify trusted non-symlink root-owned nonwritable ancestors/create-only leaf; transfer with existing strict SSH then root-owned0600 publication/readback. Reverify each SHA256 against [accepted metadata](phase-5-c1-i1a-results/package-provenance.json) and exact Package/Version/Architecture/control hashes, not a directory wildcard. No package is installed on the inspection workstation. Keep the five retained local debs until this decision, then apply only explicitly approved cleanup.

## Pre-mutation stop conditions and baseline

In a short exclusive maintenance window, with no concurrent apt/dpkg/admin work, authorize bounded local facts first: exact policy/simulation, five-package/current dependency status, dpkg audit/pending-trigger and package-manager-lock state; systemd/helper versions/implementation, active/mask/enablement/effective-unit state; exact source/key fingerprints/content; existing root paths listed below; Docker group membership without publishing names; no Docker/containerd processes/socket; candidate config and vendor-path collisions. This continuation performed **none** of these new Mojito reads.

Stop if policy-rc.d, any three service/socket mask/override, package config/conffile/data-root or vendor-path collision exists, or the exact dependency transaction differs from the accepted RP-1 preview. Check `/etc/default/docker`, `/etc/init.d/docker`, `/etc/containerd/config.toml`, `/etc/docker/daemon.json`, `/etc/init/docker.conf`, `/etc/apparmor.d/docker-ce`, `/etc/apparmor.d/local/docker-ce`, `/var/lib/docker`, `/var/lib/containerd`, `/run/docker.sock` and both `/etc` and `/run` systemd unit/drop-in paths. A collision is not permission to read/overwrite arbitrary content. Check task unit entries in helper masked-state storage: a pre-existing helper marker could let package unmask code remove a user mask; stop rather than delete such a marker. Record an exact private before-state for package status, units/wants/SysV links/helper state, group existence/membership and task paths.

Containerd package postinst enables and invokes start/restart. Docker postinst creates docker group if absent, registers SysV defaults, calls invoke-rc.d, enables both Docker units and calls deb-systemd-invoke; both scripts call daemon-reload. Docker also has a **conditional AppArmor profile/local-include creation and parser reload** path, plus legacy-conffile migration. Its package supplies no AppArmor profile: require that conditional profile path be absent before installation, otherwise stop for explicit impact review. Do not pretend policy-rc.d blocks group creation, enablement, daemon-reload, conffile migration, AppArmor or unrelated dpkg triggers. Review outstanding/global file-trigger effects before authorizing a transaction; no generic `dpkg --configure -a`, trigger flush or unattended recovery.

## Startup inhibition, persistent across reboot

Use temporary policy-rc.d returning101 **plus create-only administrator persistent masks** for docker.service, docker.socket and containerd.service. Persistent masks are the proposed supported stronger alternative to runtime-only masks: `/run` masks disappear on reboot while postinst may enable units. Keep these three masks after installation, until separately approved first start. Never mask/stop an existing active service or overwrite a mask/path.

Reviewed Debian helper source unmask removes only masks with its own state marker; it preserves an administrator mask without that marker. Verify the actual installed Ubuntu helper conforms before proceeding; Debian upstream source alone is not a host-version check. [Helper source](https://sources.debian.org/src/init-system-helpers/1.69%2Bnmu3/script/deb-systemd-helper/), [policy-aware systemd invocation](https://manpages.debian.org/testing/init-system-helpers/deb-systemd-invoke.1p.en.html), [SysV policy](https://manpages.debian.org/bookworm/init-system-helpers/invoke-rc.d.8.en.html).

After all create-only and baseline guards succeed, these are the exact proposed inhibition operations, **unexecuted**:

```sh
# Root, approved maintenance window only; no pre-existing leaf/helper marker.
ln -s /dev/null /etc/systemd/system/docker.service
ln -s /dev/null /etc/systemd/system/docker.socket
ln -s /dev/null /etc/systemd/system/containerd.service
umask 077
i1b_policy_tmp=$(mktemp -d /usr/sbin/.steamcompass-i1b-policy.XXXXXX)
printf '#!/bin/sh\nexit 101\n' > "$i1b_policy_tmp/policy"
chown root:root "$i1b_policy_tmp/policy"
chmod 0755 "$i1b_policy_tmp/policy"
sync -f "$i1b_policy_tmp/policy"
ln "$i1b_policy_tmp/policy" /usr/sbin/policy-rc.d
# Record task-owned published inode/owner/mode/content identity privately here.
rm -- "$i1b_policy_tmp/policy"
rmdir -- "$i1b_policy_tmp"
sync -f /usr/sbin
systemctl daemon-reload
systemctl is-enabled docker.service docker.socket containerd.service
systemctl show docker.service docker.socket containerd.service \
  -p Id -p LoadState -p ActiveState -p SubState -p UnitFileState
```

Do not combine these snippets into an unguarded paste. Use create-only link publication from a same-parent root-owned staging file for policy-rc.d; fsync file/parent and record inode/mode/uid/gid/content. Confirm all three masked/inactive and policy101 before apt. No `--now`, force overwrite, global preset, automatic unmask/enable or reboot. Temporary policy denies all service actions globally for the short transaction, including unrelated legitimate actions; exclusive maintenance and immediate identity-checked removal afterward are required. Persistent masks protect the three units if policy is removed or the host reboots.

## Exact policy, simulation and intended installation commands

Reuse RP-1's privately reviewed per-invocation APT hook suppression and source-scoped config; review current hooks without publishing private values, no general index update/cache cleanup. Recheck policy for exact versions:

```sh
apt-cache policy docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
apt-get --simulate install --no-install-recommends \
  docker-ce=5:29.10.1-1~ubuntu.26.04~resolute \
  docker-ce-cli=5:29.10.1-1~ubuntu.26.04~resolute \
  containerd.io=2.4.2-4~ubuntu.26.04~resolute \
  docker-buildx-plugin=0.39.1-1~ubuntu.26.04~resolute \
  docker-compose-plugin=5.8.1-1~ubuntu.26.04~resolute
```

Also simulate the five **explicit verified local filenames** below. Both previews must show exactly five new packages and zero other changes. In the eventual guarded launcher, `-c "$i1b_stage/apt.conf" --no-download` makes hook control and no-extra-download requirements explicit. All files/config/logs must already be protected and reviewed. Proposed real command, only after the separate I-1B decision and all guards:

```sh
apt-get -c "$i1b_stage/apt.conf" --no-download install --no-install-recommends \
  "$i1b_stage/docker-ce_29.10.1-1~ubuntu.26.04~resolute_amd64.deb" \
  "$i1b_stage/docker-ce-cli_29.10.1-1~ubuntu.26.04~resolute_amd64.deb" \
  "$i1b_stage/containerd.io_2.4.2-4~ubuntu.26.04~resolute_amd64.deb" \
  "$i1b_stage/docker-buildx-plugin_0.39.1-1~ubuntu.26.04~resolute_amd64.deb" \
  "$i1b_stage/docker-compose-plugin_5.8.1-1~ubuntu.26.04~resolute_amd64.deb"
```

No `--assume-yes` bypass of unexpected prompts, no dependency substitution or external download, no `--fix-broken`, purge/autoremove or general configure. The operator's terminal is required for privilege; password never enters conversation/capture. Verify mask identities before/during/after the transaction and inactive units/no socket/process after it. If a unit becomes active, stop and report; the no-start package decision must explicitly authorize the bounded emergency stop of only a newly started owned unit before executing any recovery.

New package-created unit wants/SysV links/helper state may exist even under masks. Record them; keep administrator persistent masks in place so reboot cannot start the units. Do not use generic disable to remove unrelated links. If later cleaning new enablement, unlink only exact new unchanged package-owned links documented against the baseline, not any wildcard directory. Temporary policy-rc.d is removed only after matching identity/content and inactivity/mask verification; changed state is retained/reported. No need to remove persistent masks to declare the install complete. Docker group may remain empty/package-created; never add an account or delete a pre-existing group.

## Root-only socket and validation, still separate from startup

The actual vendor unit listens on `/run/docker.sock`, root:docker0660. Before any future activation, create-only root:root0644 drop-in at `/etc/systemd/system/docker.socket.d/10-root-only.conf` must set SocketUser=root, SocketGroup=root, SocketMode=0600. Vendor Engine uses `/usr/bin/dockerd -H fd:// --containerd=/run/containerd/containerd.sock`; do not add a conflicting JSON hosts key or Engine TCP listener. Containerd's package config disables CRI and its service runs `/usr/bin/containerd` with an overlay modprobe pre-start; neither runs in I-1B.

No-start validation may be separately included after installation: stage the previously proposed daemon JSON, then `/usr/bin/dockerd --validate --config-file <protected-staged-json>` with units still masked. Actual inspected dockerd contains the validate-help/success and intended network-option strings; [official docs](https://docs.docker.com/reference/cli/dockerd/) describe no-start validation. We did **not** execute the extracted binary or validate config now. Exact behavioral/unit/flag validation is still a future gate. Do not publish daemon.json or allocate candidate pools before owner allocation/policy-routing/host-input review.

First startup requires its own finite approval: exact masks to remove, persistent enablement decision, validated configs/root-only socket, accepted addresses, host storage/backup, bounded before/after network and existing-service checks/rollback. Preserve current forwarding1/0, filter policies, unrelated NAT/marking/native restrictions and UFW state. New bridge addresses can expose wildcard-bound host services. No sysctl edit, network allocation, broad bridge trust, rule flush/global firewall restore, container workload or application deployment here.

## Partial installation recovery and rollback

Keep policy/masks active on failure until inactivity and actual partial package state are reviewed. Preserve root-private logs/baseline. No automatic attempt rerun, generic `dpkg --configure -a` or `apt -f install`. For only those five packages that actually became new installed/half-configured state, prepare an exact removal simulation under the same inhibition/no-download controls. If it affects anything else, stop. Only a separately accepted recovery executes that exact removal; do not purge conffiles, delete data roots, group, repository files, AppArmor caches or unrelated systemd/helper state.

Remove only unchanged task-owned staging/policy/drop-in/mask/enablement artifacts when rollback has made it safe and the operator approves the final state. If packages remain installed, keep masks to prevent reboot startup; do not silently restore an unsafe unmasked baseline. RP-1 repository configuration remains retained. Firewall rollback is unnecessary for a successful no-start install; any unexpected network effect is an incident to inspect, never permission to restore/flush a whole ruleset. No first-start recovery is executable from this package-only proposal.
