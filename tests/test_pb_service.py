"""Shell guard branches run as the ordinary test user against invented command output only."""

import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1] / "deploy/native"


def guard(body, path):
    script = (DEPLOY / "pbctl").read_text()
    functions = script[script.index("valid_uuid()") : script.index("attach()")]
    assert "mkfs" not in functions and "sudo" not in functions
    return subprocess.run(
        ["/usr/bin/bash", "--noprofile", "--norc", "-ec", "set -uo pipefail\n" + functions + body],
        cwd=path,
        env={"PATH": "/usr/bin"},
        capture_output=True,
        timeout=5,
    ).returncode


@pytest.mark.parametrize("name", ["pbctl", "open-browser", "install-offline"])
def test_operator_script_syntax(name):
    subprocess.run(["/usr/bin/bash", "-n", DEPLOY / name], check=True)


@pytest.mark.parametrize(
    "scenario",
    [
        "pass",
        "ss-failed",
        "missing",
        "wrong",
        "extra",
        "wildcard",
        "worker-down",
        "web-down",
        "pid-error",
    ],
)
def test_both_units_and_only_expected_listener(tmp_path, scenario):
    result = guard(
        f"scenario={scenario}\n"
        + """
units=(web worker)
systemctl() {
    if [[ $1 == is-active ]]; then
        [[ $scenario != "$2-down" ]]
    else
        echo 123
        [[ $scenario != pid-error ]]
    fi
}
ss() {
    local line='LISTEN 0 50 127.0.0.1:8443 0.0.0.0:* users:(("python",pid=123,fd=4))'
    case $scenario in
        ss-failed) echo "$line"; return 1 ;;
        missing) return 0 ;;
        wrong) echo "${line/123/9123}" ;;
        extra) echo "$line"; echo "$line" ;;
        wildcard) echo "${line/127.0.0.1/0.0.0.0}" ;;
        *) echo "$line" ;;
    esac
}
check_services
""",
        tmp_path,
    )
    assert (result == 0) == (scenario == "pass")


def test_no_failed_probe_counts_as_free_or_equal(tmp_path):
    assert guard("ss() { return 1; }; check_port_free", tmp_path) != 0
    assert guard("ss() { :; }; check_port_free", tmp_path) == 0
    (tmp_path / "volume.uuid").write_text("")
    (tmp_path / "state").touch()
    setup = "container=state; cryptsetup() { cat volume.uuid; }; "
    assert guard(setup + "check_volume", tmp_path) != 0
    (tmp_path / "volume.uuid").write_text("12345678-aaaa-bbbb-cccc-123456789012\n")
    assert guard(setup + "check_volume", tmp_path) == 0
    assert guard(setup + "cryptsetup() { cat volume.uuid; return 1; }; check_volume", tmp_path) != 0
    assert guard(setup + "cryptsetup() { echo other; }; check_volume", tmp_path) != 0


@pytest.mark.parametrize("which", ["original", "drill", "missing", "mismatch", "unreadable"])
def test_scratch_and_original_cannot_share_filesystem_id(tmp_path, which):
    primary = "12345678-aaaa-bbbb-cccc-123456789012"
    drill = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    if which != "missing":
        (tmp_path / "filesystem.uuid").write_text(drill if which == "drill" else primary)
    observed = drill if which in ("drill", "mismatch") else primary
    probe = f"""
check_mapping() {{ devno=254:1; }}
device=fixture
blkid() {{ echo {observed}; return {int(which == "unreadable")}; }}
findmnt() {{ echo 254:1; }}
state=fixture
check_mount
"""
    assert (guard(probe, tmp_path) == 0) == (which in ("original", "drill"))


@pytest.mark.parametrize("mode", ["", "drill", "unknown"])
def test_browser_trust_is_pinned_to_correct_copy(mode):
    script = (DEPLOY / "open-browser").read_text()
    selection = script[script.index("case ") : script.index("esac") + 4]
    result = subprocess.run(
        [
            "/usr/bin/bash",
            "-euc",
            selection + '\necho "$ca"',
            "test",
            "testfingerprint",
            *([mode] if mode else []),
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if mode == "unknown":
        assert result.returncode == 2
    else:
        assert result.returncode == 0
        assert result.stdout.strip() == f"/opt/steamcompass/{mode or 'local'}-ca.pem"
