"""Nonroot authored NE-1A bounds checks; synthetic child processes only."""

import importlib.util
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("ne1a", Path(__file__).with_name("ne1a_inspector.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def main():
    assert os.geteuid() != 0, "nonroot authored checks only"
    cases = {}
    x = m.Inspector()
    x.dependency = lambda _: sys.executable
    assert x.run("uname", ["-I", "-S", "-c", 'print("AUTHORED")']).strip() == "AUTHORED"
    cases["bounded_synthetic_child_capture"] = "PASS"
    for label, limits, script in [
        ("output_bound", {"command_bytes": 64}, 'print("x" * 1024)'),
        ("command_time", {"command_seconds": 0.1}, "import time; time.sleep(10)"),
        ("command_count", {"commands": 0}, 'print("must never run")'),
    ]:
        y = m.Inspector()
        y.dependency = lambda _: sys.executable
        with patch.dict(m.LIMITS, limits):
            try:
                y.run("uname", ["-I", "-S", "-c", script])
            except m.Incomplete:
                pass
            else:
                raise AssertionError(label)
        cases[label + "_fails_incomplete"] = "PASS"
    y = m.Inspector()
    y.dependency = lambda _: sys.executable
    try:
        y.run("uname", ["-I", "-S", "-c", "raise SystemExit(7)"])
    except m.Incomplete:
        assert y.result["commands"][0]["returncode"] == 7
    else:
        raise AssertionError("command failure lost")
    cases["nonzero_command_preserved"] = "PASS"
    with patch.object(m.Path, "resolve", side_effect=FileNotFoundError("AUTHORED")):
        y.attempt(
            "missing utility", lambda: y.dependency("uname") if False else y.read("/AUTHORED", 1)
        )
    assert y.result["missing"][-1]["scope"] == "missing utility"
    cases["missing_reference_preserved"] = "PASS"
    assert m.BINDING is None
    with patch.object(m.os, "getuid", return_value=1000):
        try:
            m.Inspector().main()
        except m.Incomplete:
            pass
        else:
            raise AssertionError("unbound inspector executed")
    cases["unbound_nonroot_entry_refuses_before_inspection"] = "PASS"
    print(json.dumps({"scope": "NONROOT_AUTHORED_ONLY", "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
