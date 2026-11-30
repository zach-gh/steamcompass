"""Synthetic demo startup never selects a normal database or a nonloopback address."""

import socket
import sys
from types import SimpleNamespace

import pytest

from steamcompass.cli import main
from steamcompass.config import ConfigError
from steamcompass.design_demo import DemoStartupError, demo_listener, serve_demo

SYNTHETIC = "synthetic violet compass preview"


@pytest.fixture
def terminal(monkeypatch, capsys):
    class Terminal:
        stdin = SimpleNamespace(isatty=lambda: True)
        stdout = SimpleNamespace(isatty=lambda: True)

        @property
        def stderr(self):
            return sys.stderr

    monkeypatch.setattr("steamcompass.cli.sys", Terminal())


def available_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_help_exposes_explicit_port_without_terminal(capsys):
    with pytest.raises(SystemExit) as result:
        main(["design-demo", "--help"])
    assert result.value.code == 0
    assert "--port" in capsys.readouterr().out


@pytest.mark.parametrize("port", [0, 1023, 65536, -1, True])
def test_invalid_demo_ports_fail_closed(port):
    with pytest.raises(ConfigError), demo_listener(port):
        pytest.fail("invalid port was accepted")


def test_conflict_rejected_before_password_prompt(terminal, monkeypatch, capsys):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        port = occupied.getsockname()[1]

        def no_prompt(*args):
            pytest.fail("password prompted before conflict detection")

        monkeypatch.setattr("steamcompass.cli.getpass.getpass", no_prompt)
        assert main(["design-demo", "--port", str(port)]) == 4
        assert occupied.getsockname() == ("127.0.0.1", port)
        assert occupied.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 1
    message = capsys.readouterr().err
    assert f"Demo port {port} unavailable on 127.0.0.1" in message
    assert "choose another --port" in message


def test_cli_selected_port_reserved_through_prompt_and_closed(terminal, monkeypatch, capsys):
    port = available_port()
    captured = []

    def prompt(message):
        with pytest.raises(DemoStartupError), demo_listener(port):
            pytest.fail("reserved port was stolen")
        return SYNTHETIC

    def run(secret, listener):
        assert secret == SYNTHETIC
        assert listener.family == socket.AF_INET
        assert listener.getsockname() == ("127.0.0.1", port)
        captured.append(listener)

    monkeypatch.setattr("steamcompass.cli.getpass.getpass", prompt)
    monkeypatch.setattr("steamcompass.design_demo.serve_demo", run)
    assert main(["design-demo", "--port", str(port)]) == 0
    assert captured[0].fileno() == -1
    assert SYNTHETIC not in capsys.readouterr().out


def test_default_demo_port_is_independent_of_normal_server(terminal, monkeypatch, tmp_path):
    from contextlib import contextmanager

    chosen = []

    @contextmanager
    def reservation(port):
        chosen.append(port)
        yield object()

    config = tmp_path / "settings.toml"
    config.write_text("[server]\nport=8000\n")
    monkeypatch.setattr("steamcompass.design_demo.demo_listener", reservation)
    monkeypatch.setattr("steamcompass.cli.getpass.getpass", lambda message: SYNTHETIC)
    monkeypatch.setattr("steamcompass.design_demo.serve_demo", lambda *args: None)
    assert main(["--config", str(config), "design-demo"]) == 0
    assert chosen == [8765]


def test_demo_handoff_actual_url_authentication_and_temporary_cleanup(monkeypatch, capsys):
    seen = []

    def run(server, *, sockets):
        assert len(sockets) == 1 and sockets[0].family == socket.AF_INET
        assert sockets[0].getsockname() == ("127.0.0.1", port)
        assert server.config.host == "127.0.0.1" and server.config.port == port
        auth = server.config.app.state.auth
        seen.append(auth.db.path)
        assert auth.db.path.is_file()
        token, _ = auth.login("explorer", SYNTHETIC, "synthetic-loopback")
        assert auth.resolve(token).username == "explorer"
        with auth.db.transaction() as c:
            assert c.execute("SELECT count(*) FROM library").fetchone()[0] == 12
        raise RuntimeError("synthetic shutdown")

    monkeypatch.setattr("steamcompass.design_demo.uvicorn.Server.run", run)
    port = available_port()
    with pytest.raises(RuntimeError, match="synthetic shutdown"), demo_listener(port) as listener:
        serve_demo(SYNTHETIC, listener)
    assert seen and not seen[0].parent.exists()
    output = capsys.readouterr().out
    assert f"http://127.0.0.1:{port}/login" in output
    assert "Ctrl-C" in output and "Username: explorer" in output
    assert SYNTHETIC not in output


@pytest.mark.parametrize("phase", ["prompt", "seed", "server"])
def test_intentional_interrupt_unwinds_resources(phase, terminal, monkeypatch, capsys):
    from contextlib import contextmanager

    sockets = []
    paths = []
    reserve = demo_listener

    @contextmanager
    def reservation(port):
        with reserve(port) as listener:
            sockets.append(listener)
            yield listener

    def prompt(message):
        if phase == "prompt":
            raise KeyboardInterrupt()
        return SYNTHETIC

    def initialize(database, secret):
        database.initialize()
        paths.append(database.path)
        if phase == "seed":
            raise KeyboardInterrupt()

    def run(server, *, sockets):
        raise KeyboardInterrupt()

    monkeypatch.setattr("steamcompass.design_demo.demo_listener", reservation)
    monkeypatch.setattr("steamcompass.design_demo.seed", initialize)
    monkeypatch.setattr("steamcompass.design_demo.uvicorn.Server.run", run)
    monkeypatch.setattr("steamcompass.cli.getpass.getpass", prompt)
    assert main(["design-demo", "--port", str(available_port())]) == 0
    assert sockets and sockets[0].fileno() == -1
    assert all(not p.parent.exists() for p in paths)
    output = capsys.readouterr()
    assert "Demo stopped;" in output.out
    assert "Traceback" not in output.err and "Traceback" not in output.out


def test_unexpected_cancellation_is_not_suppressed(terminal, monkeypatch):
    import asyncio

    paths = []
    listeners = []

    def run(server, *, sockets):
        paths.append(server.config.app.state.auth.db.path)
        listeners.extend(sockets)
        raise asyncio.CancelledError("synthetic unexpected cancellation")

    monkeypatch.setattr("steamcompass.design_demo.uvicorn.Server.run", run)
    monkeypatch.setattr("steamcompass.cli.getpass.getpass", lambda message: SYNTHETIC)
    with pytest.raises(asyncio.CancelledError, match="synthetic unexpected cancellation"):
        main(["design-demo", "--port", str(available_port())])
    assert paths and not paths[0].parent.exists()
    assert listeners[0].fileno() == -1
