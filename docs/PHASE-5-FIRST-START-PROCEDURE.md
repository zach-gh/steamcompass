# Proposed finite FS-1 operator procedure — NO EXECUTION AUTHORITY

December7,2026 Eastern. Read with the [review/blocker register](PHASE-5-NONPERSISTENT-FIRST-START.md), [advisory report](PHASE-5-FIRST-START-OPERATIONAL-ADVISORIES.md) and exact linked artifacts. All commands below are future proposals. None was executed. Root attempt slot, peer identities and real address operands are private/unassigned; @ROLE@ placeholders are NOT shell-ready commands. No privileged inspection, controller test, firewall check/load, startup, probe or allocation is authorized by publication.

## 1. Review, private binding and prerequisites

Owner independently reviews each OPEN blocker, exact added precreation/owned-interface sysctl mutations, operational findings/expiry, link/drop-in disposition, independent controller/bootstrap/console and probe/peer authority. Preparation does not grant these decisions. Bind new source/renderer/rendered guard and exact standard command dependencies/interpreter hashes, original accepted inspection inputs, configuration/masks/packages/helpers, private host/paths/roles and a new create-only root audit. Preserve every old audit/ledger. Do not resume a previous attempt.

A future trusted-terminal launcher must explain exact strict SSH and hash-bound sudo Python command before sudo. Confirm exact case-sensitive `.strip()` tokens `FS1_EXCLUSIVE_NOW`, `AUTHORIZE_FS1_NO_WORKLOAD_ONCE` and, after explaining inactive ranges/default-VPN/offline limitations, `CONFIRM_FS1_INACTIVE_PLAN_AND_LIMITATIONS`. Password only at trusted SSH sudo. These tokens are proposed, not requested in chat now. Require fresh owner confirmation and separately approved execution; no prefix/casefold/autofill/retry.

Refresh five exact versions, sixteen payload/vendor bindings, four helpers, source/key/repository and advisory validity, installed config/masks/inactivity/group exclusion, policy absence, administration locks, create-only paths, empty data-root prerequisite and bounded namespace/routing/rules/listener/runner facts. No repeat NC-1 validator. Reuse accepted normalizer unchanged; capture populated raw/normalized operands before/live/final and report exact approved owned deltas plus every unrelated difference. No generic suppression of network/service changes. Establish maximum initialization growth privately before the test; never invent capacity or delete state.

No foreign autoactivation/address assignment may act on a new docker0, even while it is DOWN. The accepted capture does not establish link-manager policy; retain the specific blocker until owner attestation or separately authorized bounded evidence resolves it. Review unobserved/offline allocations and processless namespaces; live non-default routes/VPN defaults cannot prove them unused.

## 2. Implemented closed integration and strict status proof

[guardian_integration.py](phase-5-first-start-review/guardian_integration.py) now implements bootstrap, two independent scratch processes, exact source/interpreter/private-binding checks, typed readiness, owner-channel lease, immutable deadline, start/stop serialization and bounded competing containment. [trust_contract.py](phase-5-first-start-review/trust_contract.py) verifies a future host binding from injected FD-verified observations, using synthetic metadata in checks. Actual dependency hashes/ancestors still need separately authorized fresh evidence; no private production slot is created. All real host entrypoints remain CLOSED, and the only runnable integration mode rejects root and uses FILE_FAKE scratch state. No scratch adapter calls systemd or a real runtime.

Bootstrap requires a new empty owner0700 slot, source files0600 with exact digest set, canonical pinned interpreter, exact typed binding/limits, create-only actor/armed records, anonymous owner pipe and a size-sealed shared stop-inhibit memfd. It spawns guardian/fallback with start_new_session and closed unrelated FDs. Exact PID descriptors identify companion lifetime without PID reuse. Both readiness records bind source manifest, actor PID and immutable arm digest before any start submission; parent also checks both process handles alive.

The guardian alone timestamps received LEASE lines using CLOCK_BOOTTIME; owner/dispatcher cannot supply time or extend the300-second maximum. EOF,5-second lease loss, cancellation, malformed protocol/protection failure/deadline or companion exit closes starts and contains. Source/interpreter readiness happens before protected operations. Authored tests use shorter privately bound limits and fake units, not measured operational300-second proof. The parent dispatcher does not manufacture lease updates; source timestamps derive only from the owner-channel read.

One shared short gate lock serializes every start acknowledgement with STOPPING. Inhibit is set under that lock before disk latch/journal writes; the shared memory bit is never reset, so disk-write failure cannot reopen starts. Each start checks inhibit, exact readiness/binding/arm identity, peer liveness, lease/deadline/protection and evidence-write intent BEFORE the fake acknowledgement. No gate is held through inactivity waits. A separate bounded containment-owner lock allows one protective pass; a competitor reports UNPROVEN on timeout, never success. A companion can take the released lock after process death, with the original shared containment deadline; a saved failed pass is retained without automatic action retry. Prior valid proof may be reused only with fresh fake-state verification and no new evidence failure.

On latch/journal failure, mark FAILED, keep memory inhibit closed and attempt remaining exact stops/masks/proof; no generic kill or cleanup. Terminal failure results produce nonzero worker exit, retain reason/errors and cannot become operational success. Bootstrap source/private records and descriptor ownership rely on a trusted same-owner/root administrator; this is not a malicious-owner or kernel/disk-availability guarantee. Hard kernel/systemd/disk failure and reboot require the separately approved console/boot policy; runtime memory/units are not persistent recovery.

The parser in [stop_controller.py](phase-5-first-start-review/stop_controller.py) now requires exact one-unit Id/LoadState/ActiveState/SubState/ControlPID/Job and MainPID for service units. Socket units use their documented ControlPID schema, never a synthetic service MainPID default. `show --all` is mandatory. Missing/duplicate/unexpected keys, malformed or out-of-range PID/job/state, wrong unit and unsupported load state fail proof. `Job=` is the documented no-job serialization; positive numeric jobs fail inactivity, while `Job=0`, whitespace and object-path suffixes are rejected in this serialization. No missing PID/Job defaults exist. Parsing/command/ordinary adapter exceptions are recorded and cannot skip later containerd/mask/proof actions. Primary [systemctl printer](https://github.com/systemd/systemd/blob/v262/src/systemctl/systemctl-show.c) and [D-Bus unit types](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.systemd1.html) explain this distinction; installed-version behavior remains a future evidence item.

## 3. Ownership guards and bridge preparation, before unmask

Refuse either task table/set/chain/interface/foreign-allocation collision. Only after separate execution approval may the exact privately rendered two-table batch receive `nft --check --file @STAGED_GUARD@`, then one atomic `nft --file @SAME_UNCHANGED_GUARD@`. No such kernel transaction is authorized or performed now. Read back exact rules/comments/sets/handles and unaffected unrelated rules before proceeding. Both guards must already exist before bridge creation. No flush, broad restore, exception, runner edit or wildcard ownership.

The [pre-exposure contract](phase-5-first-start-review/pre_exposure.json) requires these future exact operations, while all three masks remain:

```sh
ip link add name docker0 type bridge
# Require DOWN, portless, no IPv4/IPv6 addresses/routes; pin new identity.
ip link set dev docker0 addrgenmode none
# Root procedure writes only these owned-interface files, not sysctl -w patterns:
# /proc/sys/net/ipv6/conf/docker0/accept_ra       exact bytes "0\n"
# /proc/sys/net/ipv6/conf/docker0/disable_ipv6    exact bytes "1\n"
```

Read back addr_gen_mode=1/accept_ra=0/disable_ipv6=1, same DOWN/portless/address-free netns/ifindex/name/MAC/kind and unchanged global/default/unrelated values. No UP or task port is permitted before these guards. Only subsequent pinned Engine may configure the existing default bridge IPv4/gateway and bring it UP. It must not replace/recreate/rename the bridge or re-enable IPv6. Require no owned IPv6 address/route throughout. Unexpected state is a stop, not permission to discover addresses after exposure and update a set. No IPv6 local/gateway allocation belongs to this FS-1 plan.

## 4. Exact temporary service/enablement proposal

Current bounded evidence: no native wants/requires links for the three units; four root-owned `/etc/rc2.d/S01docker` through `/etc/rc5.d/S01docker` symlinks point to `../init.d/docker`. Bind identities again. Save/unlink only those exact approved S-links before unmask; preserve runlevel0/1/6 K01docker links and helper state. No broad disable/enable or helper invocation. No crash/reboot start path may remain unresolved. Default containment leaves S-links disabled for review; restoring exact links is a later explicit identity-checked step only after stopped/masked proof, never on a failed shutdown.

Create-only runtime drop-ins `/run/systemd/system/docker.service.d/90-steamcompass-fs1.conf` and corresponding containerd.service path, root:root0644/minimal parents0755:

```ini
[Service]
Restart=no
TimeoutStartSec=60s
TimeoutStopSec=30s
```

Retain vendor ExecStart `/usr/bin/dockerd -H fd:// --containerd=/run/containerd/containerd.sock`, `/usr/bin/containerd` and containerd precommand `-/sbin/modprobe overlay`. Pinned daemon/socket persistent config remains unchanged. Root-only Docker socket drop-in stays root:root0600 effective intent; CRI remains disabled in containerd config. Runtime evidence must later verify actual sockets and effective unmasked units, not masked object defaults.

After the guard/bridge/controller/preflight gates, unlink ONLY the three exact task mask symlinks under `/etc/systemd/system` by bound identity, `systemctl daemon-reload`, and inspect exact effective units/dependencies/generators/Restart/timeout/socket properties. Changed inherited commands, other activation paths, unexpected drop-ins or an unarmed guardian stop the attempt. No unmask command or unit change is executed here.

Under the shared short start lock, each at most once and with subsequent waits outside the lock:

```sh
systemctl --no-block start containerd.service
systemctl --no-block start docker.socket
systemctl --no-block start docker.service
```

No API connect/health call is required or allowed. **New source finding:** stock Engine initialization invokes runc features metadata subprocesses. The earlier no-runc-invocation scope cannot be satisfied by that source unchanged; owner must explicitly review/amend the narrow runtime scope or retain NO-GO. No runc operation is run or automatically authorized here. Check actual root:root0600 Docker socket, no granting ACL, root-only containerd socket and no unapproved debug/CRI/TCP runtime listener. Inspect bounded exact unit state/jobs/process arguments/socket records, not only ports2375/2376. Verify IPv4 forwarding=1/IPv6=0 unchanged, owned bridge IPv6 disabled/address-free and all unrelated network/package/service state preserved. Module loads, bridge-specific sysctls, new data/runtime paths/default IPv4 bridge/routes and Docker rules are expected potential first-start mutations requiring future authorization; no standalone global sysctl/module/firewall-policy change or workload.

## 5. Exact finite probe proposals

[probes.json](phase-5-first-start-review/probes.json) is authoritative for roles/protocols/endpoints/bounds/evidence. B4/B6/P4/V4 are3 echoes each; RA/RI/RF are3 TCP connect attempts each, no application bytes. Aggregate <=21 initiating attempts/60 seconds;4-second ICMP cell deadlines,1-second TCP connects. Generated responses/retransmissions are measured separately; no claimed hard48-packet ceiling. No actual probe, temporary sink, capture or peer change is authorized now.

B4 future task setup (new objects require their own approval and collision checks):

```sh
ip netns add sc-fs-probe
ip link add sc-fs-host type veth peer name sc-fs-ns netns sc-fs-probe
ip link set sc-fs-host master docker0
ip link set sc-fs-host up
ip -n sc-fs-probe link set lo up
ip -n sc-fs-probe addr add @UNUSED_PROBE_V4/PREFIX@ dev sc-fs-ns
ip -n sc-fs-probe neigh add @GATEWAY_V4@ lladdr @OWNED_BRIDGE_MAC@ nud permanent dev sc-fs-ns
ip -n sc-fs-probe link set sc-fs-ns up
ip netns exec sc-fs-probe ping -4 -n -c 3 -s 56 -W 1 -w 4 @GATEWAY_V4@
```

Expect +3 attributable `SC-FS1-v2-l2-v4` drops and no replies. B6 assigns only task-namespace documentation address `2001:db8:ffff::2/128`, adds only a task route/neighbor for documentation packet destination `2001:db8:ffff::1` to the pinned bridge MAC, then3 IPv6 echoes; expect L2-v6 counter, not inet PREROUTING. No host IPv6 address/route is created; traffic cannot escape the preinstalled L2 guard. Those documentation packet operands are test fixtures, not observed host identities. Record intended ingress and separate counters before/after; timeout alone is not proof.

Exact B6 task-namespace-only commands, after B4 setup and static owned-MAC binding:

```sh
ip -n sc-fs-probe -6 addr add 2001:db8:ffff::2/128 dev sc-fs-ns
ip -n sc-fs-probe -6 route add 2001:db8:ffff::1/128 dev sc-fs-ns src 2001:db8:ffff::2
ip -n sc-fs-probe -6 neigh add 2001:db8:ffff::1 lladdr @OWNED_BRIDGE_MAC@ nud permanent dev sc-fs-ns
ip netns exec sc-fs-probe ping -6 -n -c 3 -s 56 -W 1 -w 4 2001:db8:ffff::1
```

P4/V4 require exact private source/target/interface/route/peer authority. Proposed peer route template is `ip route add @GATEWAY_V4@/32 via @AUTHORIZED_HOST_REACHABLE_V4@ dev @PEER_INTERFACE@`, only if exact route was absent and separately approved. Pin the newly added route and delete only that same unchanged route after proof; do not replace/flush. VPN AllowedIPs/return-path changes are additional explicit decisions, not implied by /32 route or current default tunnel. Missing peer participation is skipped/unqualified, not a PASS.

RA uses controlled permitted public peer TCP45971 with zero-byte connect/close and peer accept receipt. RI uses controlled host sink TCP45971 on the private existing runner gateway, preserving existing runner INPUT denial. RF uses controlled private peer TCP45971 preserving forbidden-prefix FORWARD denial. Task sinks must be owner-authorized, bounded and collision-checked; do not touch existing listeners. No remote public endpoint is selected or contacted now. Existing runner deny rules have no counters: require independently approved bounded path-capture/equivalent evidence and positive sink controls; never infer drop from timeout or insert runner allow/counter rules. Exact peer identities, runner entry and route/sink/capture authority remain unbound owner decisions.

## 6. Exact containment and failed shutdown

[contain()](phase-5-first-start-review/stop_controller.py) is the reviewed draft algorithm. Durable STOPPING latch precedes all further start decisions. Queue exact job replacements once per containment pass:

```sh
systemctl --no-pager --no-ask-password --job-mode=replace --no-block stop docker.socket docker.service
# Create-only restore /etc/systemd/system/{docker.socket,docker.service,containerd.service} -> /dev/null.
systemctl --no-pager --no-ask-password daemon-reload
# Poll Docker/socket inactivity/jobs/PIDs for <=30 seconds.
systemctl --no-pager --no-ask-password --job-mode=replace --no-block stop containerd.service
# Poll containerd for <=30 seconds; verify all exact masks/units/process/socket facts.
```

Continue remaining mask/stop actions after an individual failure; never overwrite a foreign mask-path occupant. Each controller command <=5 seconds, clamped to the overall120-second command budget. Systemd stop itself uses the reviewed service timeout and normal unit termination policy, potentially escalating to the unit main process; no separate broad kill is added, and orphaned/stuck processes fail final proof. Require inactive/dead, MainPID/ControlPID0, no job, masks correct, no runtime processes or fixed sockets. Remasking alone is not shutdown proof. Newly created masks have new inodes. A failure or missing proof is FAILED_CONTAINMENT_REVIEW, no generic kill/retry/recovery or success claim.

Always preserve audit, initialized storage, both guard tables, the owned bridge and its IPv6-disabled setting while bridge/gateway exposure remains. No automatic S-link restoration, drop-in removal, namespace sweep, bridge/rule deletion, prune, package removal or reboot. Even STOPPED_MASKED is not full network/data rollback. Review exact residual ownership before any separately authorized cleanup; do not remove protection merely because Engine stopped.

## 7. Report and stop

Return measured before/live/final operands/differences, exact owned changes/residuals, actual sockets/unit/inactivity proof, each probe/counter/peer result, failed/skipped/unqualified cells and all unresolved findings. Stop independent review. Preserve all spent ledgers/HOLDs; no ordinary selection, G1/provider/Tower/deployment/PR/merge/release. Engine-only no-workload recovery is distinct from production complete-set backup/key recovery/actual restore and Tower destination approval.


## Current next-evidence plan and cell acceptance

[NE-1](PHASE-5-FIRST-START-NEXT-EVIDENCE.md) is the one exact bounded proposal for kernel/link-manager/TC/BPF/offload/processless-namespace reads and a disconnected disposable VM rehearsal. Neither phase is authorized or performed. Root VM activation bytes must be separately reviewed; production entrypoints stay closed. It leaves actual production device/VPN/peer/runtime/boot/recovery assumptions unqualified.

| Cell | Acceptance purpose | Exact remaining authority |
| --- | --- | --- |
| B4 | Owned bridge-origin IPv4 rejection | Approve exact task namespace/veth/address/static neighbor and owned-bridge identity under exclusive window |
| B6 | Owned bridge-origin IPv6 rejection before inet; no gateway address | Approve only task-namespace documentation packets/route/neighbor and bounded echo-vs-ND attribution |
| P4 | New gateway denial from physical ingress | Controlled peer/source/interface/route evidence; peer admin separately approves exact absent /32 add/remove if needed |
| V4 | New gateway denial after VPN decapsulation | VPN peer owner/admin, exact source/return path and any explicit /32/AllowedIPs changes; default scope is not authority |
| RA | Preserve permitted runner egress | Owner-selected controlled public peer TCP45971, listener/receipt/return route and exact existing runner execution context; no arbitrary endpoint |
| RI | Preserve runner INPUT non-DNS/DHCP denial | Exact runner/gateway, controlled bounded sink and positive control plus approved path evidence; no captured drop counter |
| RF | Preserve runner private FORWARD denial | Controlled private peer/positive control/route, exact runner context and approved drop-path evidence; no captured drop counter |

Machine-readable purposes, authority fields and limitations are in [probes.json](phase-5-first-start-review/probes.json). No authority has been supplied by naming a role, and no peer or endpoint has been selected/contacted. Counter growth alone cannot attribute packets amid ND/ARP; a timeout alone cannot pass any negative cell. No provider request or credential/application payload is involved.


### Atomic records and trusted-platform limitation

Scratch immutable records are fully written/fsynced into a private temporary leaf, then published by Linux libc `renameat2(RENAME_NOREPLACE)`; absence/failure is fatal with no overwrite fallback. Short-write regression checks that no final record is visible early and an existing record cannot be replaced. Failed temporary records and per-worker stderr are retained privately. Bootstrap readiness failure closes the owner channel, reports the original error and never dispatches a start. The existing system interpreter/standard library, libc/loader, `CLOCK_BOOTTIME`, pidfd, flock and size-sealed memfd are trusted platform dependencies; this is not whole-platform attestation. The future protected root binding must pin the verifier itself as well as controller/integration sources and canonical Python/systemctl identities/ancestors. Actual resolved loader/libc identities and installed-kernel support remain unverified and must be included in the separately reviewed activation binding before any privileged qualification. No placeholder pin is accepted as execution authority. Current host-role commands always refuse before host inspection or action.
