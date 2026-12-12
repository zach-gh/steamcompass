"""Exact VM-only finite network fixture/probes; no standalone execution entry.

Called only inside the future VM bootstrap's armed, lease-bound mutation gate.
Nothing in this module runs at import time. No production endpoint is accepted.
"""

import ipaddress
import json
import os
import re
import socket
import struct
import time
from pathlib import Path

GUARD_TABLES = (
    ("inet", "steamcompass_first_start_guard"),
    ("bridge", "steamcompass_first_start_l2"),
)
OWNED_IPV4 = ["192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/25", "203.0.113.128/25"]


def guard_layout(family):
    def match(left, right, op="=="):
        return {"match": {"op": op, "left": left, "right": right}}

    def interface(key):
        return match({"meta": {"key": key}}, "@owned_bridges", "in")

    def address(key):
        return match({"payload": {"protocol": "ip", "field": key}}, "@owned_v4", "in")

    if family == "bridge":
        bridge = interface("ibrname")
        return {
            "prerouting": (
                -450,
                [
                    (
                        "l2-v4",
                        [bridge, match({"payload": {"protocol": "ether", "field": "type"}}, "ip")],
                    ),
                    (
                        "l2-v6",
                        [bridge, match({"payload": {"protocol": "ether", "field": "type"}}, "ip6")],
                    ),
                    ("l2-other", [bridge]),
                ],
            )
        }
    return {
        "prerouting": (
            -450,
            [
                ("bridge-origin", [interface("iifname")]),
                ("v4-source", [address("saddr")]),
                ("v4-destination", [address("daddr")]),
            ],
        ),
        "input": (
            -310,
            [
                ("input-bridge", [interface("iifname")]),
                ("input-v4", [address("daddr")]),
                (
                    "input-original-v4",
                    [
                        match({"meta": {"key": "nfproto"}}, "ipv4"),
                        match(
                            {"ct": {"key": "daddr", "family": "ip", "dir": "original"}},
                            "@owned_v4",
                            "in",
                        ),
                    ],
                ),
            ],
        ),
        "forward": (
            -310,
            [
                ("forward-from-bridge", [interface("iifname")]),
                ("forward-to-bridge", [interface("oifname")]),
                ("forward-v4-source", [address("saddr")]),
                ("forward-v4-destination", [address("daddr")]),
            ],
        ),
    }


def ipv4_intervals(elements):
    intervals = []
    for element in elements:
        if isinstance(element, dict) and element.keys() == {"prefix"}:
            address, length = element["prefix"]["addr"], element["prefix"]["len"]
            network = ipaddress.IPv4Network((address, length))
            first, last = network.network_address, network.broadcast_address
        elif isinstance(element, dict) and element.keys() == {"range"}:
            first, last = map(ipaddress.IPv4Address, element["range"])
        elif isinstance(element, str):
            network = ipaddress.IPv4Network(element)
            first, last = network.network_address, network.broadcast_address
        else:
            raise ValueError("unexpected owned IPv4 element")
        if first > last:
            raise ValueError("invalid owned IPv4 interval")
        intervals.append((int(first), int(last)))
    merged = []
    for first, last in sorted(intervals):
        if merged and first <= merged[-1][1]:
            raise ValueError("overlapping owned IPv4 intervals")
        if merged and first == merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], last)
        else:
            merged.append((first, last))
    return merged


def verify_guard_table(readback, family, table):
    rows = readback["nftables"]
    objects = {key: [] for key in ("table", "chain", "set", "rule")}
    if readback.keys() != {"nftables"} or not isinstance(rows, list) or not rows:
        raise ValueError("invalid installed guard listing")
    for index, entry in enumerate(rows):
        if len(entry) != 1:
            raise ValueError("ambiguous installed guard object")
        ((key, value),) = entry.items()
        if key == "metainfo" and index == 0:
            continue
        if key not in objects or value.get("family") != family:
            raise ValueError("foreign installed guard object")
        body = value.copy()
        handle = body.pop("handle", None)
        if type(handle) is not int or handle <= 0:
            raise ValueError("missing installed guard handle")
        body.pop("family")
        if key != "table" and body.pop("table", None) != table:
            raise ValueError("foreign installed guard table")
        objects[key].append(body)
    layout = guard_layout(family)
    chains = [
        dict(name=hook + "_guard", type="filter", hook=hook, prio=priority, policy="accept")
        for hook, (priority, _) in layout.items()
    ]
    if objects["table"] != [{"name": table}] or objects["chain"] != chains:
        raise ValueError("installed guard table, chains or hooks differ")
    sets = {}
    for body in objects["set"]:
        name = body.get("name")
        if name in sets:
            raise ValueError("duplicate installed guard set")
        sets[name] = body
    expected_bridge = {"name": "owned_bridges", "type": "ifname", "elem": ["sc-rh-br0"]}
    if sets.pop("owned_bridges", None) != expected_bridge:
        raise ValueError("installed guard interface set differs")
    if family == "inet":
        addresses = sets.pop("owned_v4", {}).copy()
        if ipv4_intervals(addresses.pop("elem", [])) != ipv4_intervals(OWNED_IPV4) or addresses != {
            "name": "owned_v4",
            "type": "ipv4_addr",
            "flags": ["interval"],
        }:
            raise ValueError("installed guard IPv4 set differs")
    if sets:
        raise ValueError("unexpected installed guard set")
    expected_rules = [
        (hook + "_guard", "SC-FS1-v2-" + comment, expressions)
        for hook, (_, rules) in layout.items()
        for comment, expressions in rules
    ]
    if len(objects["rule"]) != len(expected_rules):
        raise ValueError("installed guard rule count differs")
    for rule, (chain, comment, expected) in zip(objects["rule"], expected_rules, strict=True):
        if (
            rule.keys() != {"chain", "comment", "expr"}
            or rule["chain"] != chain
            or rule["comment"] != comment
        ):
            raise ValueError("installed guard rule order or identity differs")
        expr = rule["expr"]
        if not isinstance(expr, list) or len(expr) != len(expected) + 2:
            raise ValueError("installed guard rule expression count differs")
        for actual, want in zip(expr[:-2], expected, strict=True):
            observed = actual.get("match", {}).copy()
            left = observed.get("left")
            if left == {"ct": {"dir": "original", "key": "ip daddr"}}:
                observed["left"] = {"ct": {"key": "daddr", "family": "ip", "dir": "original"}}
            if left == {"meta": {"key": "ibridgename"}}:
                observed["left"] = {"meta": {"key": "ibrname"}}
            if left == {"payload": {"protocol": "ether", "field": "type"}}:
                val = observed.get("right")
                if type(val) is int and val in (2048, 34525):
                    observed["right"] = {2048: "ip", 34525: "ip6"}[val]
            if (
                isinstance(observed.get("right"), str)
                and observed["right"].startswith("@")
                and observed.get("op") == "=="
            ):
                observed["op"] = "in"
            if actual.keys() != {"match"} or {"match": observed} != want:
                raise ValueError("installed guard match differs")
        counter = expr[-2].get("counter", {})
        if (
            expr[-2].keys() != {"counter"}
            or counter.keys() != {"packets", "bytes"}
            or any(type(value) is not int or value != 0 for value in counter.values())
            or expr[-1] != {"drop": None}
        ):
            raise ValueError("installed guard counter or verdict differs")


def verify_installed_guards(adapter):
    readbacks = []
    for family, table in GUARD_TABLES:
        data = json.loads(adapter.command("nft", ["-j", "-a", "list", "table", family, table]))
        verify_guard_table(data, family, table)
        readbacks.append(data)
    adapter.s.write("guards-before-bridge.json", readbacks, once=True)


def verify_bridge_ipv6(adapter, stage):
    def mode_checked_object(pairs):
        row = {}
        for key, value in pairs:
            if key in {"inet6_addr_gen_mode", "addrgenmode"} and key in row:
                raise ValueError("duplicate bridge address-generation mode")
            row[key] = value
        return row

    def read_ip(*args):
        return json.loads(
            adapter.command("ip", ["-j", *args]), object_pairs_hook=mode_checked_object
        )

    name = "sc-rh-br0"
    links = read_ip("-d", "link", "show", "dev", name)
    addresses = read_ip("address", "show", "dev", name)
    routes = read_ip("-6", "route", "show", "table", "all", "dev", name)
    base = Path("/proc/sys/net/ipv6/conf") / name
    sysctls = {key: (base / key).read_text().strip() for key in ("disable_ipv6", "accept_ra")}
    values = {"link": links, "addresses": addresses, "routes": routes, "sysctls": sysctls}
    name_of_record = "bridge-ipv6-" + stage + ".json"
    if not adapter.s.exists(name_of_record):
        adapter.s.write(name_of_record, values, once=True)
    expected = adapter.s.read("bridge-created.json")["link"][0]["ifindex"]
    if (
        len(links) != 1
        or links[0].get("ifname") != name
        or links[0].get("ifindex") != expected
        or links[0].get("linkinfo", {}).get("info_kind") != "bridge"
        or links[0].get("inet6_addr_gen_mode") != "none"
        or links[0].get("addrgenmode", "none") != "none"
        or len(addresses) != 1
        or addresses[0].get("ifindex") != expected
        or not isinstance(addresses[0].get("addr_info"), list)
        or any(address.get("family") != "inet" for address in addresses[0]["addr_info"])
        or routes != []
        or sysctls != {"disable_ipv6": "1", "accept_ra": "0"}
    ):
        raise ValueError("owned bridge IPv6 proof failed at " + stage)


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


def verify_ingress_route(adapter):
    # The exact device-filtered iproute2 listing can omit the redundant dev key.
    peer = "sc-rh-n1"
    rows = json.loads(
        adapter.command(
            "ip", ["-n", "sc-rh-ingress", "-j", "-4", "route", "show", "192.0.2.1/32", "dev", peer]
        )
    )
    adapter.s.write("ingress-route-readback.json", rows, once=True)
    if (
        len(rows) != 1
        or rows[0].get("dst") not in {"192.0.2.1", "192.0.2.1/32"}
        or rows[0].get("gateway") != "198.18.0.1"
        or rows[0].get("dev", peer) != peer
        or rows[0].get("type", "unicast") != "unicast"
        or "nexthops" in rows[0]
    ):
        raise ValueError("dependent ingress route readback differs")


def owned_link(adapter, name):
    rows = json.loads(adapter.command("ip", ["-j", "-d", "link", "show", "dev", name]))
    if len(rows) != 1 or rows[0].get("ifname") != name:
        raise ValueError("exact owned interface identity")
    return rows[0]


def prepare_probe_network(adapter):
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
    a.mutate("ip", ["link", "set", "sc-rh-h0", "master", "sc-rh-br0"])
    verify_bridge_ipv6(a, "attached")
    for args in [
        ["-n", "sc-rh-origin", "addr", "add", "192.0.2.254/24", "dev", "sc-rh-n0"],
        ["addr", "add", "198.18.0.1/30", "dev", "sc-rh-h1"],
        ["-n", "sc-rh-ingress", "addr", "add", "198.18.0.2/30", "dev", "sc-rh-n1"],
    ]:
        a.mutate("ip", args)

    bridge, other = owned_link(a, "sc-rh-br0"), owned_link(a, "sc-rh-h1")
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
    ]:
        a.mutate("ip", args)

    peer = json.loads(
        a.command("ip", ["-n", "sc-rh-ingress", "-j", "link", "show", "dev", "sc-rh-n1"])
    )
    gateway = json.loads(
        a.command(
            "ip",
            ["-n", "sc-rh-ingress", "-j", "-4", "route", "get", "198.18.0.1", "oif", "sc-rh-n1"],
        )
    )
    s.write("ingress-gateway-before-route.json", {"peer": peer, "gateway": gateway}, once=True)
    if (
        len(peer) != 1
        or peer[0].get("ifname") != "sc-rh-n1"
        or not {"UP", "LOWER_UP"}.issubset(peer[0].get("flags", []))
        or len(gateway) != 1
        or gateway[0].get("dst") != "198.18.0.1"
        or gateway[0].get("dev") != "sc-rh-n1"
        or gateway[0].get("prefsrc") != "198.18.0.2"
        or gateway[0].get("gateway") is not None
    ):
        raise ValueError("ingress peer or on-link gateway unproven before dependent route")
    a.mutate(
        "ip",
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
    )
    verify_ingress_route(a)

    # This address is unique to the owned, disconnected origin namespace.
    # Avoid a tentative source racing the immediately dependent IPv6 route.
    a.mutate(
        "ip",
        [
            "-n",
            "sc-rh-origin",
            "-6",
            "addr",
            "add",
            "2001:db8:ffff::2/128",
            "dev",
            "sc-rh-n0",
            "nodad",
        ],
    )
    for args in [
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
    verify_bridge_ipv6(a, "ports-up")
    s.write(
        "network-ownership.json",
        {
            "links": [owned_link(a, name) for name in ("sc-rh-br0", "sc-rh-h0", "sc-rh-h1")],
            "namespace_inodes": {
                ns: os.stat("/run/netns/" + ns).st_ino for ns in ["sc-rh-origin", "sc-rh-ingress"]
            },
            "other_ingress_operand_change_requires_approval": "198.18.0.0/30 benchmark prefix",
        },
        once=True,
    )


PROBE_COUNT = 3
PROBE_CELLS = (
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
)


def _probe_cell(adapter, index):
    a, s = adapter, adapter.s
    label, ns, iface, family, destination, comment = PROBE_CELLS[index]

    def tables():
        return [
            json.loads(a.command("nft", ["-j", "-a", "list", "table", family, name]))
            for family, name in GUARD_TABLES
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
    before = tables()
    identity = owned_link(a, iface)
    identifier = 42001 + index
    s.write(
        "probe-" + label + "-intent.json", {"identifier": identifier, "interface": iface}, once=True
    )
    # A ping deadline (-w) would make -c a reply count and can send extra requests.
    # The command adapter independently enforces the three-second process timeout.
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
                str(PROBE_COUNT),
                "-s",
                "56",
                "-W",
                "1",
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
        same_interface = owned_link(a, iface)["ifindex"] == identity["ifindex"]
    after = tables()
    delta = counter(after, comment) - counter(before, comment) if comment else None
    summary = re.findall(
        r"^([0-9]+) packets transmitted, ([0-9]+) received(?:,.*)?$", probe["stdout"], re.MULTILINE
    )
    transmitted, received = map(int, summary[0]) if len(summary) == 1 else (None, None)
    error = None
    if not same_interface or echoes != PROBE_COUNT:
        error = "positive exact ingress attribution missing"
    elif transmitted != PROBE_COUNT:
        error = "fixed probe transmission count not proven"
    elif comment and (
        delta != PROBE_COUNT
        or delta != protocol_frames
        or received != 0
        or probe["returncode"] != 1
    ):
        error = "unattributed guard counter or unexpected replies"
    elif not comment and (received != PROBE_COUNT or probe["returncode"] != 0):
        error = "controlled positive path failed"
    cell_result = {
        "cell": label,
        "frames": frames,
        "transmitted": transmitted,
        "received": received,
        "echo_ingress": echoes,
        "protocol_frames": protocol_frames,
        "guard_delta": delta,
        "verification_error": error,
        "probe": probe,
        "before": before,
        "after": after,
    }
    s.write("probe-" + label + ".json", cell_result, once=True)
    if error is not None:
        raise ValueError(error)
    return {key: value for key, value in cell_result.items() if key not in {"before", "after"}}


def exercise(adapter):
    prepare_probe_network(adapter)
    results = []
    probe_end = time.monotonic() + 60
    for index in range(len(PROBE_CELLS)):
        if time.monotonic() >= probe_end:
            raise TimeoutError("60-second finite VM probe budget")
        results.append(_probe_cell(adapter, index))
        if time.monotonic() > probe_end:
            raise TimeoutError("60-second finite VM probe budget")
    verify_bridge_ipv6(adapter, "after-probes")
    adapter.s.write("network-results.json", results, once=True)
    return results


if __name__ == "__main__":
    raise SystemExit("NE-1B network fixture CLOSED; no standalone execution authority")
