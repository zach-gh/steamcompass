"""Narrow NC-1 comparison correction; no host I/O or recursive timer suppression."""

import copy
import math


def normalize(snapshot):
    result = copy.deepcopy(snapshot)
    namespaces = result["namespaces"]
    if not isinstance(namespaces, dict):
        raise ValueError("namespace snapshot required")
    for facts in namespaces.values():
        links = facts["links"]
        if not isinstance(links, list):
            raise ValueError("detailed namespace links required")
        for link in links:
            info = link.get("linkinfo", {})
            if info.get("info_kind") != "bridge":
                continue
            data = info.get("info_data", {})
            if not isinstance(data, dict):
                raise ValueError("bridge data required")
            for name in ("gc_timer", "hello_timer"):
                if name in data:
                    value = data[name]
                    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                        raise ValueError("invalid bridge countdown")
                    del data[name]
    return result


def differences(before, after):
    """Exact private semantic diff; callers persist it before enforcing equality."""
    result = []

    def walk(a, b, path):
        if type(a) is not type(b):
            result.append({"path": path, "before": a, "after": b})
        elif isinstance(a, dict):
            for key in sorted(a.keys() | b.keys()):
                if key not in a or key not in b:
                    result.append(
                        {
                            "path": path + [key],
                            "before": a.get(key),
                            "after": b.get(key),
                            "presence_changed": True,
                        }
                    )
                else:
                    walk(a[key], b[key], path + [key])
        elif isinstance(a, list):
            if len(a) != len(b):
                result.append({"path": path, "before": a, "after": b})
            else:
                for index, (left, right) in enumerate(zip(a, b, strict=True)):
                    walk(left, right, path + [index])
        elif a != b:
            result.append({"path": path, "before": a, "after": b})

    walk(normalize(before), normalize(after), [])
    return result
