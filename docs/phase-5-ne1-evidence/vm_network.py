"""Exact VM-only finite network fixture/probes; no standalone execution entry.

Called only inside the future VM bootstrap's armed, lease-bound mutation gate.
Nothing in this module runs at import time. No production endpoint is accepted.
"""

import json
import os
import socket
import struct
import time
from pathlib import Path


def classify_frame(frame, family, destination, identifier):
    """Pure packet-header attribution; no socket or runtime operation."""
    if len(frame) < 14:
        raise ValueError("truncated Ethernet frame")
    typ = struct.unpack("!H", frame[12:14])[0]
    protocol = typ == (0x86DD if family == "-6" else 0x0800)
    echo = False
    if family == "-4" and typ == 0x0800:
        if len(frame) < 34 or frame[14] >> 4 != 4:
            raise ValueError("truncated/malformed IPv4 header")
        offset = 14 + (frame[14] & 15) * 4
        total = struct.unpack("!H", frame[16:18])[0]
        if offset < 34 or len(frame) < 14 + total or total < offset - 14:
            raise ValueError("malformed IPv4 lengths")
        if frame[23] == 1 and socket.inet_ntop(socket.AF_INET, frame[30:34]) == destination:
            echo = (
                len(frame) >= offset + 8
                and frame[offset : offset + 2] == bytes([8, 0])
                and struct.unpack("!H", frame[offset + 4 : offset + 6])[0] == identifier
            )
    elif family == "-6" and typ == 0x86DD:
        if len(frame) < 54 or frame[14] >> 4 != 6:
            raise ValueError("truncated/malformed IPv6 header")
        length = struct.unpack("!H", frame[18:20])[0]
        if len(frame) < 54 + length:
            raise ValueError("truncated IPv6 payload")
        if frame[20] == 58 and socket.inet_ntop(socket.AF_INET6, frame[38:54]) == destination:
            echo = (
                len(frame) >= 62
                and frame[54:56] == bytes([128, 0])
                and struct.unpack("!H", frame[58:60])[0] == identifier
            )
    return protocol, bool(echo)


def exercise(adapter):
    a, s = adapter, adapter.s
    for name in ["sc-rh-origin", "sc-rh-ingress"]:
        if os.path.lexists("/run/netns/" + name):
            raise ValueError("foreign namespace collision")
        a.mutate("ip", ["netns", "add", name])
    for i, ns in [(0, "sc-rh-origin"), (1, "sc-rh-ingress")]:
        host, peer = "sc-rh-h" + str(i), "sc-rh-n" + str(i)
        a.mutate("ip", ["link", "add", host, "type", "veth", "peer", "name", peer, "netns", ns])
        a.mutate("ip", ["link", "set", "dev", host, "addrgenmode", "none"])
        for key, value in [("accept_ra", "0"), ("disable_ipv6", "1")]:
            with a.mutation():
                path = Path("/proc/sys/net/ipv6/conf") / host / key
                path.write_text(value + "\n")
                if path.read_text().strip() != value:
                    raise ValueError("owned host-veth IPv6 prevention failed")
        a.mutate("ip", ["-n", ns, "link", "set", peer, "addrgenmode", "none"])
        a.mutate("ip", ["-n", ns, "link", "set", "lo", "up"])
    for args in [
        ["link", "set", "sc-rh-h0", "master", "sc-rh-br0"],
        ["-n", "sc-rh-origin", "addr", "add", "192.0.2.254/24", "dev", "sc-rh-n0"],
        ["addr", "add", "198.18.0.1/30", "dev", "sc-rh-h1"],
        ["-n", "sc-rh-ingress", "addr", "add", "198.18.0.2/30", "dev", "sc-rh-n1"],
        [
            "-n",
            "sc-rh-ingress",
            "route",
            "add",
            "192.0.2.1/32",
            "via",
            "198.18.0.1",
            "dev",
            "sc-rh-n1",
        ],
    ]:
        a.mutate("ip", args)

    def link(name):
        rows = json.loads(a.command("ip", ["-j", "-d", "link", "show", "dev", name]))
        if len(rows) != 1 or rows[0]["ifname"] != name:
            raise ValueError("exact owned interface identity")
        return rows[0]

    bridge, other = link("sc-rh-br0"), link("sc-rh-h1")
    for ns, ip, mac, dev in [
        ("sc-rh-origin", "192.0.2.1", bridge["address"], "sc-rh-n0"),
        ("sc-rh-ingress", "198.18.0.1", other["address"], "sc-rh-n1"),
    ]:
        a.mutate(
            "ip", ["-n", ns, "neigh", "add", ip, "lladdr", mac, "nud", "permanent", "dev", dev]
        )
    for args in [
        ["link", "set", "sc-rh-h0", "up"],
        ["link", "set", "sc-rh-h1", "up"],
        ["-n", "sc-rh-origin", "link", "set", "sc-rh-n0", "up"],
        ["-n", "sc-rh-ingress", "link", "set", "sc-rh-n1", "up"],
        ["-n", "sc-rh-origin", "-6", "addr", "add", "2001:db8:ffff::2/128", "dev", "sc-rh-n0"],
        [
            "-n",
            "sc-rh-origin",
            "-6",
            "route",
            "add",
            "2001:db8:ffff::1/128",
            "dev",
            "sc-rh-n0",
            "src",
            "2001:db8:ffff::2",
        ],
        [
            "-n",
            "sc-rh-origin",
            "-6",
            "neigh",
            "add",
            "2001:db8:ffff::1",
            "lladdr",
            bridge["address"],
            "nud",
            "permanent",
            "dev",
            "sc-rh-n0",
        ],
    ]:
        a.mutate("ip", args)
    s.write(
        "network-ownership.json",
        {
            "links": [link(x) for x in ["sc-rh-br0", "sc-rh-h0", "sc-rh-h1"]],
            "namespace_inodes": {
                ns: os.stat("/run/netns/" + ns).st_ino for ns in ["sc-rh-origin", "sc-rh-ingress"]
            },
            "other_ingress_operand_change_requires_approval": "198.18.0.0/30 benchmark prefix",
        },
        once=True,
    )

    def tables():
        return [
            json.loads(a.command("nft", ["-j", "-a", "list", "table", family, name]))
            for family, name in [
                ("inet", "steamcompass_first_start_guard"),
                ("bridge", "steamcompass_first_start_l2"),
            ]
        ]

    def counter(data, comment):
        found = []
        for table in data:
            for row in table["nftables"]:
                rule = row.get("rule", {})
                if rule.get("comment") == comment:
                    found.extend(x["counter"]["packets"] for x in rule["expr"] if "counter" in x)
        if len(found) != 1:
            raise ValueError("exact owned counter missing or ambiguous")
        return found[0]

    # Exact task-only packet sockets: no promiscuous mode, BPF attach or host capture.
    # <=128 frames/cell, <=2048 bytes/frame; record metadata only, never payloads.
    results = []
    probe_end = time.monotonic() + 60
    cells = [
        ("origin4", "sc-rh-origin", "sc-rh-h0", "-4", "192.0.2.1", "SC-FS1-v2-l2-v4"),
        ("origin6", "sc-rh-origin", "sc-rh-h0", "-6", "2001:db8:ffff::1", "SC-FS1-v2-l2-v6"),
        (
            "destination4",
            "sc-rh-ingress",
            "sc-rh-h1",
            "-4",
            "192.0.2.1",
            "SC-FS1-v2-v4-destination",
        ),
        ("positive4", "sc-rh-ingress", "sc-rh-h1", "-4", "198.18.0.1", None),
    ]
    for index, (label, ns, iface, family, destination, comment) in enumerate(cells):
        if time.monotonic() >= probe_end:
            raise TimeoutError("60-second finite VM probe budget")
        before = tables()
        identity = link(iface)
        identifier = 42001 + index
        with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3)) as packet:
            packet.bind((iface, 0))
            packet.setblocking(False)
            probe = a.mutate_probe(
                [
                    "netns",
                    "exec",
                    ns,
                    "/usr/bin/ping",
                    family,
                    "-n",
                    "-i",
                    "0.2",
                    "-c",
                    "3",
                    "-s",
                    "56",
                    "-W",
                    "1",
                    "-w",
                    "2",
                    "-e",
                    str(identifier),
                    destination,
                ]
            )
            frames, echoes = 0, 0
            protocol_frames = 0
            while True:
                try:
                    frame, address = packet.recvfrom(2049)
                except BlockingIOError:
                    break
                frames += 1
                if frames > 128 or len(frame) > 2048:
                    raise ValueError("bounded task-interface capture exhausted")
                if address[2] == socket.PACKET_OUTGOING or len(frame) < 14:
                    continue
                protocol, echo = classify_frame(frame, family, destination, identifier)
                protocol_frames += int(protocol)
                echoes += int(echo)
            if link(iface)["ifindex"] != identity["ifindex"] or echoes != 3:
                raise ValueError("positive exact ingress attribution missing")
        after = tables()
        delta = counter(after, comment) - counter(before, comment) if comment else None
        if comment and (delta != protocol_frames or delta < echoes or probe["returncode"] != 1):
            raise ValueError("unattributed guard counter or unexpected replies")
        if not comment and probe["returncode"] != 0:
            raise ValueError("controlled positive path failed")
        cell_result = {
            "cell": label,
            "frames": frames,
            "echo_ingress": echoes,
            "protocol_frames": protocol_frames,
            "guard_delta": delta,
            "probe": probe,
            "before": before,
            "after": after,
        }
        s.write("probe-" + label + ".json", cell_result, once=True)
        results.append(
            {k: value for k, value in cell_result.items() if k not in {"before", "after"}}
        )
        if time.monotonic() > probe_end:
            raise TimeoutError("60-second finite VM probe budget")
    s.write("network-results.json", results, once=True)
    return results


if __name__ == "__main__":
    raise SystemExit("NE-1B network fixture CLOSED; no standalone execution authority")
