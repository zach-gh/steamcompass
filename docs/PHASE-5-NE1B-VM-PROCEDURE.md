# Exact proposed disconnected NE-1B fixture — NOT AUTHORIZED

Read [results and remaining decisions](PHASE-5-NE1-RESULTS.md) and the [accepted NE-1 plan](PHASE-5-FIRST-START-NEXT-EVIDENCE.md). No VM, kernel/package installation, privileged test, transaction or probe has occurred. Proposed destination is a new disposable VM role `steamcompass-ne1b-disconnected`; actual hypervisor/VM/boot/console/snapshot identities are unassigned and stay private. Tower and production are excluded.

## Binding and activation bytes

[UNAPPROVED binding](phase-5-ne1-evidence/VM-binding.UNAPPROVED.json) has null identity/dependency/source/unit pins and case. Every null must refuse. Exact required installed-kernel/systemd provenance must match the private production observation; the oversized production kernel-config file is an explicit unresolved prerequisite. Bind independent console, no NIC/passthrough/production mounts/secrets, and separately reviewed snapshot/cleanup authority. A same-named upstream kernel is insufficient.

Review [vm_runtime.py](phase-5-ne1-evidence/vm_runtime.py), [idle fixture](phase-5-ne1-evidence/idle_fixture.py), the five adjacent service/socket files, [vm_guard.nft](phase-5-ne1-evidence/vm_guard.nft), and the reused [guardian protocol](phase-5-first-start-review/guardian_integration.py)/[strict controller](phase-5-first-start-review/stop_controller.py). Future source staging is root-private0600 under the VM-only create-only audit slot `/var/lib/steamcompass-ne1b/rehearsal-ONCE`/0700. No such slot exists from this preparation. Source closure and exact resolved Python/systemctl/ip/nft/ping dependencies are mandatory; actual hashes remain null rather than invented.

Both current authorization constants are false. The exact future activation command form would be:

```text
/usr/bin/python3 -I -S -B @REVIEWED_VM_SOURCE@/vm_runtime.py --role bootstrap --binding @ROOT_PRIVATE_APPROVED_VM_BINDING@ --source-directory @REVIEWED_VM_SOURCE@
```

It **currently refuses before reading paths**. The two false-constant changes, final artifact hashes, VM identity/console and binding must be independently approved before any privileged rehearsal. Bootstrap creates only reviewed guest audit/source/rendezvous files and the two transient guardian units before readiness. Runtime fixture files/masks, firewall and bridge require both independent readiness records first. Root-private SOCK_SEQPACKET transfers owner pipe/inhibit/PID descriptors, with root peer credentials and exact MainPID binding. Guardian/fallback roles are separate systemd services; emergency exit handling shares the bounded stop lock. All production entrypoints stay closed.

Transient unit definitions live in guest `/run/systemd/system`; masks live separately under `/etc/systemd/system`. Initial create-only masks are inode-bound before narrowly serialized temporary removal. Idle services use Python only, Type=exec/Restart=no/start5s/stop3s/runtime420s; socket root:root0600/RemoveOnStop=yes, no TCP. Containerd fixture owns only its new fake Unix socket; cleanup on normal fixture exit removes only that unchanged socket inode. No installed runtime unit/binary/config/data/helper path is adopted. Unexpected collisions refuse before mutation.

Lease/deadline/stop/start sequencing is the reviewed state machine, now injectable through explicit adapter seams. One parent-lifetime lease channel, immutable300s operation ceiling, separate4s start/containment competition bound and3s command acknowledgement; no activation/inactivity wait holds the gate. Guard/mutation/start intents are journaled, and state/journal failures remain FAILED. Kernel/disk/systemd failures can still defeat user-space timing. Normal exact-unit stop policy may SIGKILL its cgroup after timeout; no generic kill or orphan sweep is added. Guard/bridge/IPv6 prevention/audit remain on any failure; remasking is not shutdown and Engine/fixture stop is not bridge removal.

## Exact guest mutations and finite network exercise

The wrapper supplies the reviewed atomic two-table fixture, new DOWN/portless/address-free `sc-rh-br0`, snapshots at creation/disable/UP, owned addrgenmode none, accept_ra0/disable_ipv6=1 before UP, explicit rejected IPv6 assignment test and documentation IPv4 gateway. A successful return or command refusal alone is not a measured rehearsal PASS; every populated snapshot, actual error, identity and counter must be reviewed.

**Necessary proposal correction:** the old example's other-ingress source198.51.100.2 lies inside the existing fixture's owned198.51.100.0/24 set. Its packets would hit the earlier source guard, failing to test the gateway-destination rule. Keep the exact guard unchanged; propose the standardized benchmarking prefix198.18.0.0/30 for the isolated other-ingress veth instead. This is a new VM-only operand proposal requiring independent review, not permission to change any real peer or allocation. It is never routed outside the no-NIC VM. No other guard rule transformation is proposed.

All commands below are review-only, after dual readiness and under the wrapper's mutation/ownership/lease gate. Record original absence and newly created identities before continuing. Refuse any foreign object or unexpected IPv6 local address.

```sh
ip netns add sc-rh-origin
ip netns add sc-rh-ingress
ip link add sc-rh-h0 type veth peer name sc-rh-n0 netns sc-rh-origin
ip link add sc-rh-h1 type veth peer name sc-rh-n1 netns sc-rh-ingress
ip link set dev sc-rh-h0 addrgenmode none
ip link set dev sc-rh-h1 addrgenmode none
# Write/read back ONLY accept_ra=0 and disable_ipv6=1 for sc-rh-h0/sc-rh-h1,
# before either is UP. Root-owned helper bytes and identities require binding.
ip link set sc-rh-h0 master sc-rh-br0
ip -n sc-rh-origin link set sc-rh-n0 addrgenmode none
ip -n sc-rh-ingress link set sc-rh-n1 addrgenmode none
ip -n sc-rh-origin link set lo up
ip -n sc-rh-ingress link set lo up
ip -n sc-rh-origin addr add 192.0.2.254/24 dev sc-rh-n0
ip addr add 198.18.0.1/30 dev sc-rh-h1
ip -n sc-rh-ingress addr add 198.18.0.2/30 dev sc-rh-n1
ip -n sc-rh-ingress route add 192.0.2.1/32 via 198.18.0.1 dev sc-rh-n1
ip -n sc-rh-origin neigh add 192.0.2.1 lladdr @PINNED_BRIDGE_MAC@ nud permanent dev sc-rh-n0
ip -n sc-rh-ingress neigh add 198.18.0.1 lladdr @PINNED_H1_MAC@ nud permanent dev sc-rh-n1
ip link set sc-rh-h0 up
ip link set sc-rh-h1 up
ip -n sc-rh-origin link set sc-rh-n0 up
ip -n sc-rh-ingress link set sc-rh-n1 up
```

Proposed <=12 initiating ICMP requests total/60s,3 per cell/56-byte payload/4s deadline. No TCP/runtime API/provider/public endpoint. Capture positive ingress attribution and counters by exact rule handles before/after each cell; separate ND/ARP and unrelated traffic. Retain failed/skipped cells, never timeout-only PASS.

```sh
ip netns exec sc-rh-origin ping -4 -n -c 3 -s 56 -W 1 -w 4 192.0.2.1
ip -n sc-rh-origin -6 addr add 2001:db8:ffff::2/128 dev sc-rh-n0
ip -n sc-rh-origin -6 route add 2001:db8:ffff::1/128 dev sc-rh-n0 src 2001:db8:ffff::2
ip -n sc-rh-origin -6 neigh add 2001:db8:ffff::1 lladdr @PINNED_BRIDGE_MAC@ nud permanent dev sc-rh-n0
ip netns exec sc-rh-origin ping -6 -n -c 3 -s 56 -W 1 -w 4 2001:db8:ffff::1
ip netns exec sc-rh-ingress ping -4 -n -c 3 -s 56 -W 1 -w 4 192.0.2.1
ip netns exec sc-rh-ingress ping -4 -n -c 3 -s 56 -W 1 -w 4 198.18.0.1
```

First two cells expect attributable L2-v4/L2-v6 drops. Third expects the owned-v4-destination counter (not source guard) and no reply. Fourth is a controlled reachable positive path outside owned ranges. No host bridge IPv6 local address is ever permitted; no other-ingress IPv6 gateway PASS is claimed. Snapshot bridge/ports/addresses/routes at port attachment and final stage as well as wrapper creation/disable/UP records. A missing owner-bound MAC/helper/capture method refuses; placeholders are not executable commands.

## Case/ownership/failure decisions

VM binding selects one fresh epoch: disconnect, cancel, deadline with live leases, partial0..3, race, guardian_exit, fallback_exit, competing, latch_failure, journal_failure, status_failure or command_failure. No production/VM entry is enabled now. Authored fixtures cover adapter commands/status/failure continuation and shared-protocol default regressions; no root scenario has passed. The race case leaves Docker service for the racing submission, not a duplicate start. Guardian/fallback exit uses only exact unit stopping, not broad process killing.

One immutable root slot means a terminal epoch cannot be replayed to run the next scenario. Owner must separately approve exact child-epoch design or offline snapshot/reset/cleanup scope for a full matrix, including overall600s/120s/16MiB/64MiB limits; current wrapper never automatically resets a latch, deletes a slot or recreates stopped state. This remains an explicit independent-review decision, not a claim of a privileged batch runner. Console/pause decisions for failed shutdown are required in advance; no snapshot/VM teardown is authorized here.

Ownership manifest must bind actual VM/boot, source/unit bytes, guardian actors, mask identities, all new paths and Unix sockets, namespace inodes, link ifindexes/MACs, bridge address/route sets, and both nft table/rule handles. Wrapper emits phase/intent/source/mask/bridge records; completed manifest, packet capture and stage/final static-effective-unit/cgroup/socket inspections are prerequisites to acceptance/cleanup. Missing records fail review. Existing source normalizer stays unchanged; report actual approved fixture/counter deltas separately without silently suppressing unrelated differences.

Failure: close owner channel, stop only exact synthetic socket/service/containerd units, create-only remask, finite proof, preserve all state/guards/bridge/IPv6 prevention. If proof fails, retain disconnected VM and use only previously approved console/isolation action; no retry, package work, cleanup, flush or broad recovery.

Success still does not authorize cleanup automatically. After private evidence receipt and stopped/masked/cgroup/socket proof, separately approved cleanup must compare each object identity with the ownership manifest, remove only owned veths/namespaces, then the empty/portless owned bridge/routes/addresses and exact fixture files/units. Re-read **absence of all owned exposure** before a final atomic delete of the two unchanged owned tables. A changed handle, rule body, foreign reference/port/address or missing identity stops cleanup with guards retained. Never delete guards because services merely stopped. Snapshot/audit/VM destruction needs separate approval. Real production manager/NIC/TC/offload/VPN/peers/runtime/advisories/boot/storage/app-key recovery and Tower remain unqualified.


The exact proposed network/helper bytes are [vm_network.py](phase-5-ne1-evidence/vm_network.py), called only inside the armed bootstrap when an explicitly bound network_exercise=true is approved. No standalone entry is available. It supplies owned-veth sysctl readback, pinned MAC neighbors, stage ownership, exact ICMP IDs and packet-header attribution. Four sequential task-interface AF_PACKET sockets (no promiscuous mode or attached BPF) are additionally proposed: <=128frames/cell,2048bytes/frame; metadata only, no payload capture. They are VM-only kernel objects requiring future approval, not NE-1A reads. Ping uses interval0.2s/deadline2s within the3s command bound; <=12 initiating packets/60s total. Exact counter/echo-ID/destination and controlled-positive results must agree, with no unaccounted same-protocol frames; otherwise fail, retain all state and guards. The network-result summary and each populated before/after cell record are saved separately within the state/record limits. Packet-socket visibility/order itself remains installed-kernel rehearsal evidence, not an authored assumption of success.
