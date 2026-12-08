"""Render one review artifact as text; no kernel, SSH, probing or command execution."""

import ipaddress
from pathlib import Path


def render(prefixes):
    if not isinstance(prefixes, list) or len(prefixes) != 4:
        raise ValueError("exact four privately confirmed networks required")
    nets = [ipaddress.IPv4Network(x, strict=True) for x in prefixes]
    if len(set(nets)) != 4 or any(a.overlaps(b) for i, a in enumerate(nets) for b in nets[i + 1 :]):
        raise ValueError("unique non-overlapping networks required")
    template = Path(__file__).with_name("firewall.nft.in").read_text()
    if template.count("@OWNED_V4@") != 2:  # comment plus exact elements list
        raise ValueError("template parameter count changed")
    return template.replace("@OWNED_V4@", ", ".join(str(n) for n in nets))
