"""Pure verifier for a future private host binding; no host read or execution API.

An observer supplies bounded, FD-verified metadata. Authored checks supply synthetic
metadata only. A verified snapshot does not grant execution or remain fresh forever.
"""

import re
from pathlib import PurePosixPath

DEPENDENCIES = {"/usr/bin/python3", "/usr/bin/systemctl"}
SOURCE_LEAVES = {"stop_controller.py", "guardian_integration.py", "trust_contract.py"}


def check(binding, observe):
    if set(binding) != {"schema", "scope", "slot", "dependencies", "code"}:
        raise ValueError("exact private binding schema")
    if binding["schema"] != 1 or binding["scope"] != "REVIEW_ONLY_HOST_ENTRY_CLOSED":
        raise ValueError("no executable authority in binding")
    slot = PurePosixPath(binding["slot"])
    if not slot.is_absolute() or ".." in slot.parts or str(slot) != binding["slot"]:
        raise ValueError("exact private slot path")
    if set(binding["dependencies"]) != DEPENDENCIES or set(binding["code"]) != SOURCE_LEAVES:
        raise ValueError("exact dependency/source set")

    def directory(path, private=False):
        value = observe(str(path))
        if set(value) != {"kind", "uid", "gid", "mode", "canonical"}:
            raise ValueError("directory metadata schema")
        if value["kind"] != "directory" or value["uid"] != 0 or value["gid"] != 0:
            raise ValueError("root-controlled ancestors required")
        if (
            type(value["mode"]) is not int
            or value["mode"] & 0o022
            or value["canonical"] != str(path)
        ):
            raise ValueError("unsafe directory/link")
        if private and value["mode"] != 0o700:
            raise ValueError("private slot mode")

    for path in reversed([slot, *slot.parents]):
        directory(path, private=path == slot)
    for path, pin in binding["dependencies"].items():
        if set(pin) != {"canonical", "sha256"}:
            raise ValueError("dependency pins")
        canonical = PurePosixPath(pin["canonical"])
        if canonical.parent != PurePosixPath("/usr/bin") or ".." in canonical.parts:
            raise ValueError("exact resolved system executable path")
        for parent in reversed(canonical.parents):
            directory(parent)
        value = observe(path)
        if set(value) != {"kind", "uid", "gid", "mode", "nlink", "canonical", "sha256"}:
            raise ValueError("dependency metadata schema")
        if (
            value["kind"] != "file"
            or value["uid"] != 0
            or value["gid"] != 0
            or type(value["mode"]) is not int
            or value["mode"] & 0o022
            or not value["mode"] & 0o100
            or value["nlink"] != 1
            or value["canonical"] != str(canonical)
            or not re.fullmatch("[0-9a-f]{64}", pin["sha256"])
            or value["sha256"] != pin["sha256"]
        ):
            raise ValueError("untrusted or changed dependency")
    for leaf, expected in binding["code"].items():
        path = str(slot / leaf)
        value = observe(path)
        if set(value) != {"kind", "uid", "gid", "mode", "nlink", "canonical", "sha256"}:
            raise ValueError("source metadata schema")
        if (
            value["kind"] != "file"
            or value["uid"] != 0
            or value["gid"] != 0
            or value["mode"] != 0o600
            or value["nlink"] != 1
            or value["canonical"] != path
            or not re.fullmatch("[0-9a-f]{64}", expected)
            or value["sha256"] != expected
        ):
            raise ValueError("untrusted or changed source")
    return {"binding_snapshot": "MATCH", "execution": "CLOSED"}


if __name__ == "__main__":
    raise SystemExit("FS-1 host binding inspection/execution CLOSED; pure authored verifier only")
