import json

import pytest

from steamcompass.cli import main
from steamcompass.config import ConfigError, Settings, load_config
from steamcompass.engine_models import MAX_BODY, MAX_ROWS
from steamcompass.imports import commit, parse_import, preview
from steamcompass.records import ValidationError
from steamcompass.repository import AccessDenied
from tests.engine_support import build


def test_cli_import_and_redacted_status(tmp_path, capsys):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    config = tmp_path / "settings.toml"
    config.write_text('[database]\npath="' + str(db.path) + '"')
    file = tmp_path / "synthetic.json"
    file.write_text('{"schema_version":1,"games":[{"appid":1,"name":"private-test-marker"}]}')
    prefix = ["--config", str(config)]
    args = [
        "import",
        "--operator-user",
        str(user.id),
        "--profile",
        str(profile.id),
        "--file",
        str(file),
    ]
    assert main(prefix + args) == 0
    assert store.personal(actor).count(profile.id) == 0
    assert main(prefix + args + ["--commit"]) == 0
    assert store.personal(actor).count(profile.id) == 1
    for op in ("status", "inspect"):
        assert (
            main(
                prefix + ["sync", op, "--operator-user", str(user.id), "--profile", str(profile.id)]
            )
            == 0
        )
    output = capsys.readouterr()
    assert "private-test-marker" not in output.out + output.err
    assert str(file) not in output.out + output.err
    assert str(db.path) not in output.out + output.err
    assert main(prefix + ["sync", "tick"]) == 0
    assert main(prefix + ["sync", "recover"]) == 0
    assert main(["sync", "exercise"]) == 0
    assert "successful" in capsys.readouterr().out


def test_unauthorized_import_and_atomic_failure(tmp_path):
    db, store, host, user, profile, actor, clock, jobs = build(tmp_path)
    result = parse_import(b'{"schema_version":1,"games":[{"appid":1}]}', "json", clock())
    other = host.create_user("synthetic-other")
    foreign = store.trusted_actor(other.id)
    before = db.path.read_bytes()
    with pytest.raises(AccessDenied):
        preview(store, foreign, profile.id, result)
    with pytest.raises(AccessDenied):
        commit(store, foreign, profile.id, result)
    assert db.path.read_bytes() == before
    assert store.personal(actor).count(profile.id) == 0


@pytest.mark.parametrize(
    "format,payload",
    [
        ("json", b"x" * (MAX_BODY + 1)),
        (
            "json",
            json.dumps(
                {"schema_version": 1, "games": [{"appid": i + 1} for i in range(MAX_ROWS + 1)]}
            ).encode(),
        ),
        ("csv", b"schema_version,appid,name\n1,1," + b"x" * 8193 + b"\n"),
    ],
)
def test_import_resource_limits(format, payload):
    with pytest.raises(ValidationError):
        parse_import(payload, format, 1_800_000_000)


def test_cadence_config_and_no_live_enablement(tmp_path):
    config = tmp_path / "cadence.toml"
    config.write_text("[steam]\nenabled=true\nowned_hours=24\nrecent_hours=6")
    settings = load_config(config).settings
    assert settings.steam_enabled and settings.owned_hours == 24 and settings.recent_hours == 6
    assert Settings().steam_enabled is False
    assert Settings().owned_hours == Settings().recent_hours == 12
    for content in ('enabled="true"', "owned_hours=0", "recent_hours=true", 'key="synthetic"'):
        config.write_text("[steam]\n" + content)
        with pytest.raises(ConfigError):
            load_config(config)
