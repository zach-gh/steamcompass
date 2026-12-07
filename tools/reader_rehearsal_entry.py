"""Trusted-terminal authored-only enclosure rehearsal; never an actual G1 approval builder."""

import os
import resource
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.pycache_prefix = "/proc/self/steamcompass-no-bytecode"
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import signal  # noqa: E402
import subprocess  # noqa: E402
import tarfile  # noqa: E402
import time  # noqa: E402
from dataclasses import asdict  # noqa: E402
from uuid import uuid4  # noqa: E402

from steamcompass.proton_cache import DBCL, ODBL, Source, disposable_area  # noqa: E402
from steamcompass.restricted_outcomes import END, METHOD, START, build_restricted  # noqa: E402
from tools.finite_cache_reader import FIXTURE, LIMITS, OPERATIONS, qualify  # noqa: E402
from tools.qualification_runtime import Refused, attest, digest  # noqa: E402
from tools.reader_namespace import execution_scope, file_state  # noqa: E402
from tools.restricted_fixture import record  # noqa: E402


def require(value):
    if not value:
        raise Refused()


def save(path, value):
    with path.open("x") as f:
        os.chmod(path, 0o600)
        json.dump(value, f, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def prepare(root):
    root.mkdir(mode=0o700)
    values = []
    for aid in (620, 440, 3000000):
        for variant in ("official", "experimental"):
            for index in range(3):
                r = record(0)
                r["app"]["steam"]["appId"] = aid
                r["timestamp"] += index
                r["responses"]["variant"] = variant
                r["notes"] = "authored discarded " + str(aid) + " " + variant + " " + str(index)
                if aid == 440 and index:
                    r["responses"]["verdict"] = "no"
                if aid == 3000000:
                    r["responses"]["verdict"] = "unknown"
                values.append(r)
    body = json.dumps(values).encode()
    archive = root / "authored.tar.gz"
    with tarfile.open(archive, "w:gz", format=tarfile.USTAR_FORMAT) as t:
        info = tarfile.TarInfo("synthetic.json")
        info.size = len(body)
        t.addfile(info, io.BytesIO(body))
    source = Source(
        "authored:SC50607-readonly-offline", digest(archive), "synthetic.json", len(body)
    )
    original = root / "authored-original"
    original.mkdir(mode=0o700)
    with disposable_area() as area:
        manifest = build_restricted(archive, area, source, now=time.time())
        # Initial fixture publication is0600 from creation. No permission workaround
        # or copy/rebuild occurs once this original is established for qualification.
        fd = os.open(original / "reports.sqlite3", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with (
            os.fdopen(fd, "wb") as target,
            (area.path / "licensed-cache/reports.sqlite3").open("rb") as staged,
        ):
            shutil.copyfileobj(staged, target)
            target.flush()
            os.fsync(target.fileno())
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    receipt = {
        "source": asdict(source),
        "recipient": {
            "database_license": ODBL,
            "contents_license": DBCL,
            "method_url": METHOD,
            "free_source_and_method_access": True,
            "attribution_visible": True,
            "no_extra_restrictions": True,
            "recipient_process_reviewed": True,
        },
        "selection_enabled": False,
        "schema": 5,
        "reproduction_commit": commit,
        "method_access": (
            "Public complete transformation/source method; "
            "no private approval needed for recipient reproduction"
        ),
        "verified": True,
    }
    save(original / "receipt.json", receipt)
    import sqlite3

    with sqlite3.connect((original / "reports.sqlite3").as_uri() + "?mode=ro", uri=True) as c:
        value = c.execute("SELECT value FROM manifest").fetchone()[0]
    binding = {
        "database_bytes": (original / "reports.sqlite3").stat().st_size,
        "database_sha256": digest(original / "reports.sqlite3"),
        "receipt_sha256": digest(original / "receipt.json"),
        "manifest_sha256": hashlib.sha256(value.encode()).hexdigest(),
        "source": asdict(source),
        "build_commit": commit,
    }
    save(
        root / "fixture.json",
        {
            "binding": binding,
            "manifest": manifest,
            "original_mode_from_creation": "0600",
            "actual_G1_accessed": False,
        },
    )
    return binding


def approval(root, binding, index, fault):
    folder = root / (str(index) + "-" + fault)
    folder.mkdir(mode=0o700)
    source = root / "authored-original"
    path = folder / "approval.json"
    application = folder / "application"
    view = folder / "readonly-view"
    execution = execution_scope(source, view)
    execution["rehearsal_fault"] = fault
    identity = attest(clean=False)
    data = {
        "format": "steamcompass-finite-reader-v2",
        "authorization_id": uuid4().hex,
        "purpose": "C-1-reader",
        "issued": time.time() - 1,
        "expires": time.time() + 1800,
        "identity": identity.identity,
        "scope": {
            "generation": str(source),
            "binding": binding,
            "source_choice": "authored",
            "source_contract_reviewed": True,
            "semantic_interval": [START, END],
            "method": METHOD,
            "application_directory": str(application),
            "application_fixture": FIXTURE,
            "library_appids": [620, 440, 3000000],
            "operations": OPERATIONS,
            "limits": LIMITS,
            "execution": execution,
        },
        "approved": True,
        "approval_file": str(path),
        "ledger_root": str(folder),
    }
    save(path, data)
    return path, data


def worker(path):
    data = json.loads(path.read_text())
    root = path.parent.parent
    require(
        data["scope"]["source_choice"] == "authored"
        and Path(data["scope"]["generation"]) == root / "authored-original"
        and root.name.startswith("reader-closure-rehearsal-")
        and data["scope"]["binding"]["source"]["identity"] == "authored:SC50607-readonly-offline"
    )
    result = qualify(
        path,
        root / "authored-original",
        Path(data["scope"]["application_directory"]),
        identity=lambda: attest(clean=False),
    )
    print(json.dumps(result, sort_keys=True))


def operator(root):
    require(all(x.isatty() for x in (sys.stdin, sys.stdout, sys.stderr)))
    require(
        root.parent == Path.home() / ".local/state/steamcompass-finite-qualification"
        and root.name.startswith("reader-closure-rehearsal-")
        and not os.path.lexists(root)
    )
    print(
        "LOCAL authored rehearsal only; no SSH/Mojito or actual G1. Review "
        "tools/reader_namespace_setup.py, reader_namespace.py, "
        "finite_cache_reader.py and reader_acceptance.py first."
    )
    print(
        "Additional administrator operation: THREE separately consumed "
        "authored cases (success, deliberate post-proof failure, "
        "cancellation). Each sudo unshare creates private mount/net/PID "
        "namespaces; readonly bind of new0600 authored fixture, empty "
        "readonly original alias, private /run and /tmp, loopback only. "
        "Reader runs existing owner UID/GID, no supplementary "
        "groups/capabilities, no-new-privileges. Root guardian accepts only "
        "liveness EOF, kills its own reader on cancellation/<=550s timeout. "
        "Kernel exit tears down namespace mounts. Parent removes only its "
        "unchanged empty view. No host "
        "service/sysctl/fstab/firewall/group/deployment change. Original "
        "authored files/modes/hashes retained."
    )
    require(
        input(
            "Approve this exact local authored scope and short exclusive "
            "window; type AUTHORIZE_LOCAL_AUTHORED_NAMESPACES: "
        ).strip()
        == "AUTHORIZE_LOCAL_AUTHORED_NAMESPACES"
    )
    binding = prepare(root)
    initial = file_state(root / "authored-original")
    cases = []
    for index, fault in enumerate(("none", "after-offline-proof", "wait-for-owner-cancel"), 1):
        path, data = approval(root, binding, index, fault)
        authid = data["authorization_id"]
        folder = path.parent
        print(
            "Authored case "
            + str(index)
            + " of3: "
            + fault
            + "; enter any password ONLY at local sudo prompt."
        )
        with (folder / "worker-output.json").open("xb") as out:
            p = subprocess.Popen(
                [sys.executable, "-I", str(Path(__file__).resolve()), "worker", str(path)],
                stdout=out,
            )
            if fault == "wait-for-owner-cancel":
                end = time.monotonic() + 60
                while (
                    not (folder / (authid + ".isolation-proof.json")).exists()
                    and p.poll() is None
                    and time.monotonic() < end
                ):
                    time.sleep(0.1)
                require(p.poll() is None and (folder / (authid + ".isolation-proof.json")).exists())
                time.sleep(0.3)
                p.send_signal(signal.SIGTERM)
            code = p.wait(timeout=610)
            out.flush()
            os.fsync(out.fileno())
        proof = json.loads((folder / (authid + ".isolation-proof.json")).read_text())
        audit = json.loads((folder / (authid + ".namespace-intent.audit.json")).read_text())
        ledger = [
            json.loads(x)
            for x in (folder / ("C-1-reader-" + authid + ".jsonl")).read_text().splitlines()
        ]
        require(
            proof["kernel_verified"]
            and proof["open_for_write_EROFS"]
            and audit["source_unchanged"]
            and audit["namespace_exited"]
            and audit["view_teardown_verified"]
        )
        require(
            file_state(root / "authored-original") == initial
            and not Path(data["scope"]["application_directory"]).exists()
        )
        require(
            code == 0 and ledger[-1]["state"] == "complete"
            if fault == "none"
            else code != 0
            and ledger[-1]["state"] == "stopped"
            and not any(x["state"] == "complete" for x in ledger)
        )
        entry = {
            "case": fault,
            "expected_outcome_verified": True,
            "exit_code": code,
            "ledger_states": [x["state"] for x in ledger],
            "kernel_proof": proof,
            "source_identity_modes_hashes_unchanged": True,
            "namespace_exited": True,
            "view_removed": True,
            "disposable_app_absent": True,
        }
        if fault == "none":
            result = json.loads((folder / "worker-output.json").read_text())
            entry["acceptance"] = result
        cases.append(entry)
    save(
        root / "rehearsal-summary.json",
        {
            "status": "PASS_AUTHORED_REHEARSAL",
            "actual_G1_accessed": False,
            "cases": cases,
            "original_source_ST_RDONLY": bool(
                os.statvfs(root / "authored-original").f_flag & os.ST_RDONLY
            ),
            "original_owner_write_access": os.access(
                root / "authored-original/reports.sqlite3", os.W_OK
            ),
            "original_before": initial,
            "original_after": file_state(root / "authored-original"),
        },
    )
    print(
        "Authored rehearsal finished locally; all three expected outcomes "
        "verified. Report only finished/stopped in chat; keep raw captures "
        "private."
    )


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(len(sys.argv) == 3)
        if sys.argv[1] == "operator":
            operator(Path(sys.argv[2]))
        elif sys.argv[1] == "worker":
            worker(Path(sys.argv[2]))
        else:
            raise Refused()
    except BaseException:
        print(
            "Authored rehearsal stopped; retain private state/audits. No automatic rerun.",
            file=sys.stderr,
        )
        raise SystemExit(2) from None
