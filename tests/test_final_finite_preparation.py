"""Authored TLS/environment, independently stalled native calls and acquisition/build flow."""

import hashlib
import json
import socket
import ssl
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from steamcompass.credentials import CredentialError
from tests import test_operational_cache, test_qualification_execution
from tests.test_qualification_execution import LOCAL_CONNECT
from tools import operational_acquisition as acquisition
from tools.operational_cache import build
from tools.qualification_runtime import Refused
from tools.qualification_transport import FixedTLS, verified_context

tls = test_qualification_execution.tls
cache_prepared = test_operational_cache.prepared


@pytest.mark.parametrize("exists", [False, True])
def test_actual_verified_tls_never_uses_environment_keylog(tls, tmp_path, monkeypatch, exists):
    factory, requests, _ = tls
    sentinel = tmp_path / "keylog-sentinel"
    if exists:
        sentinel.write_bytes(b"authored sentinel\n")
    monkeypatch.setenv("SSLKEYLOGFILE", str(sentinel))
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "untrusted-env-ca"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "untrusted-env-dir"))
    monkeypatch.setattr("certifi.where", lambda: str(tmp_path / "cert.pem"))
    sender = FixedTLS(connect=factory().connect)
    assert sender.context.keylog_filename is None
    assert sender.context.check_hostname and sender.context.verify_mode == ssl.CERT_REQUIRED
    sender.fetch(
        "/IUserReviewsService/GetAppReviews/v1/", "input_json={}", 2000, time.monotonic() + 3
    )
    assert len(requests) == 1
    assert sentinel.read_bytes() == b"authored sentinel\n" if exists else not sentinel.exists()


@pytest.mark.parametrize("name", ["OPENSSL_CONF", "OPENSSL_MODULES"])
def test_external_openssl_configuration_refused_without_value(name, monkeypatch):
    monkeypatch.setenv(name, "invented-private-sentinel-never-echo")
    with pytest.raises(Refused) as error:
        verified_context()
    assert "invented-private-sentinel" not in str(error.value)


@pytest.mark.parametrize("operation", ["dns", "parse", "human"])
def test_native_stall_is_killed_reaped_and_cannot_resume(tmp_path, operation):
    # An external fixture supervisor reaps the monitor after it kills its stalled parent.
    # PyDLL holds the GIL and SIGALRM is blocked: Python signal delivery cannot help.
    root = str(Path(__file__).resolve().parents[1])
    script = f"""
import sys,os,json,time,signal,ctypes,socket
from pathlib import Path
sys.path.insert(0,{root!r})
from tools import execute_qualification as q
from tools import qualification_deadlines as hd
from tools.qualification_transport import FixedTLS
from tests.test_qualification_execution import Identity,Operator
folder=Path({str(tmp_path)!r}); folder.chmod(0o700)
identity=Identity({{"fixture":"native-noncooperative"}})
purpose='S-1' if {operation!r}=='human' else 'R-1'
path=folder/'approval.json'
scope=({{"appids":[620,440]}} if purpose=='R-1'
 else {{"owner_confirmed":True,"steamid":"10001","include_free":False}})
path.write_text(json.dumps(dict(format='steamcompass-finite-approval-v1',authorization_id='b'*32,
 purpose=purpose,issued=time.time()-1,expires=time.time()+30,identity=identity.identity,scope=scope,
 approved=True,approval_file=str(path),ledger_root=str(folder))))
path.chmod(0o600)
lib=ctypes.PyDLL(None)
def stall(*a,**k):
 (folder/'monitor-pid').write_text(str(hd._ACTIVE.process.pid))
 signal.pthread_sigmask(signal.SIG_BLOCK,{{signal.SIGALRM}})
 lib.sleep(5)
 (folder/'late-dispatch').write_text('must never execute')
 raise RuntimeError
class Human(Operator):
 def key(self):
  # Scaled authored input deadline, not the production120s constant.
  with q.deadline(time.monotonic()+0.35):return stall()
class Parse:
 def fetch(self,*a):
  q.bounded_json=stall
  return bytearray(b'{{}}')
if {operation!r}=='dns':
 socket.getaddrinfo=stall
 transport=FixedTLS
else:transport=Parse
q.execute(path,folder,identity=lambda:identity,terminal=Human if purpose=='S-1' else Operator,
          transport=transport,request_seconds=0.35)
raise RuntimeError('native operation should have been killed')
"""
    wrapper = f"""
import ctypes,subprocess,sys,os,json,time
assert ctypes.CDLL(None).prctl(36,1,0,0,0)==0
started=time.monotonic()
p=subprocess.Popen([sys.executable,'-I','-c',{script!r}],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
out,err=p.communicate(timeout=6)
assert p.returncode == -9,(p.returncode,err.decode())
child,status=os.waitpid(-1,0)
assert os.waitstatus_to_exitcode(status)==0
print(json.dumps({{"elapsed":time.monotonic()-started,"monitor":child}}))
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", wrapper], capture_output=True, text=True, timeout=8
    )
    assert result.returncode == 0, result.stderr
    proof = json.loads(result.stdout)
    assert proof["elapsed"] < 3
    assert int((tmp_path / "monitor-pid").read_text()) == proof["monitor"]
    assert not (tmp_path / "late-dispatch").exists()
    ledger = next(tmp_path.glob("*.jsonl")).read_text()
    assert "consumed" in ledger
    if operation != "human":
        assert "dispatch_intent" in ledger
    assert not Path(f"/proc/{proof['monitor']}").exists()


@pytest.fixture
def acquisition_flow(cache_prepared, tls, tmp_path, monkeypatch):
    store, make = cache_prepared
    build_approval, original, identity = make(1)
    source = json.loads(build_approval.read_text())["source"]
    compressed = original.read_bytes()
    pin = {
        **acquisition.SOURCE,
        "sha256": source["sha256"],
        "compressed_bytes": len(compressed),
        "member_bytes": source["member_bytes"],
        "git_blob": hashlib.sha1(
            b"blob " + str(len(compressed)).encode() + b"\0" + compressed, usedforsecurity=False
        ).hexdigest(),
    }
    monkeypatch.setattr(acquisition, "SOURCE", pin)
    requests = []
    behavior = {"mode": "ok"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            requests.append(self.path)
            assert self.path == acquisition.PATH
            mode = behavior["mode"]
            self.send_response(302 if mode == "redirect" else 200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(compressed)))
            self.end_headers()
            if mode != "redirect":
                body = bytearray(compressed)
                if mode == "digest":
                    body[-1] ^= 1
                self.wfile.write(body[:10] if mode == "truncated" else body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / "cert.pem", tmp_path / "key.pem")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    trusted = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    trusted.load_verify_locations(cafile=str(tmp_path / "cert.pem"))

    # Certificate authored for the Steam fixture; separate exact raw-host SNI refusal
    # is already enforced by SSL. Use the same authored name for this local-only subclass.
    class LocalArchive(acquisition.ArchiveTLS):
        @property
        def host(self):
            return "api.steampowered.com"

    def connect(address, timeout):
        assert address == ("api.steampowered.com", 443)
        raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw.settimeout(timeout)
        LOCAL_CONNECT(raw, server.server_address)
        return raw

    destination = build_approval.parent / "operational-source.tar.gz"
    approval = build_approval.parent / "acquire.json"
    data = {
        "format": "steamcompass-operational-acquisition-v1",
        "authorization_id": "c" * 32,
        "purpose": "C-1-acquire",
        "issued": time.time() - 1,
        "expires": time.time() + 60,
        "identity": identity.identity,
        "approved": True,
        "approval_file": str(approval),
        "ledger_root": str(approval.parent),
        "destination": str(destination),
        "source": pin,
        "limits": acquisition.LIMITS,
        "cleanup_failed": True,
        "retain_verified_for_separate_build": True,
    }
    approval.write_text(json.dumps(data))
    approval.chmod(0o600)
    yield (
        approval,
        destination,
        identity,
        lambda: LocalArchive(context=trusted, connect=connect),
        requests,
        behavior,
        build_approval,
        store,
        source,
    )
    server.shutdown()
    server.server_close()
    thread.join(2)


def test_authored_acquisition_to_separate_offline_build(acquisition_flow):
    approval, destination, identity, transport, requests, _, build_approval, store, source = (
        acquisition_flow
    )
    result = acquisition.acquire(
        approval, destination, identity=lambda: identity, transport=transport
    )
    assert result["state"] == "complete" and len(requests) == 1
    assert destination.stat().st_mode & 0o777 == 0o600
    data = json.loads(build_approval.read_text())
    data["source_file"] = str(destination)
    build_approval.write_text(json.dumps(data))
    assert (
        build(build_approval, destination, store, identity=lambda: identity)["state"] == "complete"
    )
    assert not destination.exists()
    assert len(list(approval.parent.glob("*.jsonl"))) == 2
    assert json.loads((store / "state.json").read_text())["selection_enabled"] is False
    with pytest.raises((Refused, OSError, CredentialError)):
        acquisition.acquire(approval, destination, identity=lambda: identity, transport=transport)
    assert len(requests) == 1


@pytest.mark.parametrize("mode", ["redirect", "digest", "truncated"])
def test_acquisition_terminal_failure_cleans_without_retry(acquisition_flow, mode):
    approval, destination, identity, transport, requests, behavior, *_ = acquisition_flow
    behavior["mode"] = mode
    with pytest.raises(Refused):
        acquisition.acquire(approval, destination, identity=lambda: identity, transport=transport)
    assert len(requests) == 1 and not destination.exists()
    assert not list(destination.parent.glob(".acquire-*"))
    assert (
        next(approval.parent.glob("C-1-acquire-*.jsonl"))
        .read_text()
        .endswith('{"state":"stopped"}\n')
    )


def test_acquisition_exact_authority_refuses_changed_source(acquisition_flow):
    approval, destination, identity, transport, requests, *_ = acquisition_flow
    data = json.loads(approval.read_text())
    data["source"]["commit"] = "d" * 40
    approval.write_text(json.dumps(data))
    with pytest.raises(Refused):
        acquisition.acquire(approval, destination, identity=lambda: identity, transport=transport)
    assert not requests and not list(approval.parent.glob("*.jsonl"))
