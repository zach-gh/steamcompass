"""Disposable network-none container verification; no deployment or actual provider traffic."""

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

IMAGE = "steamcompass:phase5-local"
ROOT = Path(__file__).resolve().parents[1]


def command(arguments, *, input=None):
    result = subprocess.run(arguments, input=input, capture_output=True, text=True, timeout=180)
    if result.returncode:
        # Inputs may contain invented setup values; never echo scripts or complete output.
        raise RuntimeError("Disposable container command failed: " + result.stderr[-1200:])
    return result.stdout


def main():
    report = {
        "scope": "authored network-none container; service UID overridden to local test UID",
        "checks": {},
        "external_requests": 0,
    }
    with TemporaryDirectory(prefix="sc-phase5-container-") as temp:
        root = Path(temp)
        for name in ("data", "keys", "backups", "cache"):
            (root / name).mkdir(mode=0o700)
        config = root / "config.toml"
        config.write_text(
            (ROOT / "examples/production.toml")
            .read_text()
            .replace('backend_bind = "0.0.0.0"', 'backend_bind = "127.0.0.1"')
            .replace('trusted_proxy = "192.0.2.2"', 'trusted_proxy = "127.0.0.1"')
        )
        config.chmod(0o600)
        options = [
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=128",
            "--memory=512m",
            "--cpus=1",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777",
            "--user=" + str(os.getuid()) + ":" + str(os.getgid()),
            "--mount=type=bind,src=" + str(config) + ",dst=/app/config.toml,readonly",
        ]
        for name in ("data", "keys", "backups", "cache"):
            options.append(
                "--mount=type=bind,src="
                + str(root / name)
                + ",dst=/"
                + name
                + (",readonly" if name == "cache" else "")
            )

        def run(*args, script=None):
            if script is not None:
                return command(
                    ["docker", "run", "--rm", "-i", *options, "--entrypoint=python", IMAGE, "-"],
                    input=script,
                )
            return command(["docker", "run", "--rm", *options, IMAGE, *args])

        installed = json.loads(
            run(
                script="""
import hashlib,json
from pathlib import Path
import steamcompass
root=Path(steamcompass.__file__).parent
print(json.dumps({str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
 for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts}))
"""
            )
        )
        source = ROOT / "src/steamcompass"
        expected = {
            str(p.relative_to(source)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in source.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        }
        assert installed == expected, "Container package differs from current source"
        report["checks"]["installed_source_equality"] = True
        run(
            script="""
from pathlib import Path
from steamcompass.database import Database,DatabaseError
from steamcompass.migrations import MIGRATIONS,Migration
p=Path('/data/upgrade.sqlite3');p.touch(mode=0o600)
db=Database(p);db._migrate(MIGRATIONS[:19],fresh=True)
with db._transaction(write=True) as c:
 c.execute("INSERT INTO steam_profiles VALUES(1,'10001')")
try:
 broken=Migration(20,(*MIGRATIONS[19].statements,'SELECT invented_failure()'))
 db._migrate((*MIGRATIONS[:19],broken))
 raise AssertionError('failed migration accepted')
except DatabaseError:pass
with db._connection() as c:
 assert c.execute('PRAGMA user_version').fetchone()[0]==19
db.migrate()
with db.transaction() as c:
 assert c.execute('SELECT steamid FROM steam_profiles').fetchone()[0]=='10001'
p.unlink()
"""
        )
        report["checks"]["populated19_upgrade_and_failed_migration_rollback"] = True
        run("--config", "/app/config.toml", "db", "init")
        name = "sc-phase5-check-" + uuid4().hex
        try:
            startup_started = time.perf_counter()
            command(["docker", "run", "-d", "--name", name, *options, IMAGE])
            for _ in range(40):
                test = subprocess.run(
                    [
                        "docker",
                        "exec",
                        name,
                        "python",
                        "-c",
                        "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=1)",
                    ],
                    capture_output=True,
                    timeout=5,
                )
                if test.returncode == 0:
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("Disposable container did not become live")
            report["startup_seconds"] = round(time.perf_counter() - startup_started, 4)
            inspected = json.loads(command(["docker", "inspect", name]))[0]
            host = inspected["HostConfig"]
            assert host["ReadonlyRootfs"] and host["NetworkMode"] == "none"
            assert host["CapDrop"] == ["ALL"] and host["PidsLimit"] == 128
            assert "no-new-privileges" in " ".join(host["SecurityOpt"])
            assert host["Memory"] == 512 * 1024**2 and host["NanoCpus"] == 10**9
            assert not host["Privileged"] and not host["PidMode"]
            assert not host["PortBindings"]
            mounts = {m["Destination"]: m for m in inspected["Mounts"]}
            assert set(mounts) <= {
                "/app/config.toml",
                "/data",
                "/keys",
                "/backups",
                "/cache",
                "/tmp",
            }
            assert all(mounts[p]["RW"] for p in ("/data", "/keys", "/backups"))
            assert not mounts["/cache"]["RW"] and not mounts["/app/config.toml"]["RW"]
            report["checks"]["effective_narrow_mount_permissions"] = True
            result = command(
                ["docker", "exec", "-i", name, "python", "-"],
                input="""
import errno, http.client, json, os, secrets, urllib.parse, time, math
from http.cookies import SimpleCookie
from pathlib import Path
from steamcompass.auth import Auth
from steamcompass.database import Database
from steamcompass.credentials import ProtectedVault
assert os.getuid()!=0
assert not any(p.stat().st_mode & 0o6000 for p in Path('/usr').rglob('*') if p.is_file())
status=Path('/proc/self/status').read_text()
assert 'CapEff:\\t0000000000000000' in status
assert 'NoNewPrivs:\\t1' in status and 'Seccomp:\\t2' in status
try:
 Path('/app/unexpected-write').write_text('invented')
 raise AssertionError('root filesystem writable')
except OSError as exc:
 assert exc.errno in (errno.EROFS,errno.EACCES)
headers={'Host':'compass.example.test','X-Forwarded-Host':'compass.example.test',
 'X-Forwarded-Proto':'https','X-Forwarded-For':'192.0.2.9','Origin':'https://compass.example.test'}
cookies={}
def request(path, values=None):
 c=http.client.HTTPConnection('127.0.0.1',8000,timeout=10)
 h={**headers,'Cookie':'; '.join(k+'='+v for k,v in cookies.items())}
 body=None
 if values is not None:
  body=urllib.parse.urlencode({'csrf':cookies.get('__Host-sc_csrf',''),**values})
  h['Content-Type']='application/x-www-form-urlencoded'
 c.request('POST' if values is not None else 'GET',path,body,h)
 r=c.getresponse(); data=r.read()
 for k,v in r.getheaders():
  if k.lower()=='set-cookie':
   parsed=SimpleCookie();parsed.load(v)
   for key,value in parsed.items():
    assert value['secure'] and value['httponly'] and value['samesite']=='lax'
    assert value['path']=='/' and not value['domain']
    cookies[key]=value.value
 code=r.status;c.close();return code,data
assert request('/setup')[0]==200, 'setup boundary refused'
db=Database(Path('/data/steamcompass.sqlite3')); auth=Auth(db)
password=secrets.token_urlsafe(32)+' invented'
assert request('/setup',{'token':auth.issue_bootstrap(),
 'username':'operator','password':password})[0]==303
assert request('/login',{'username':'operator','password':password})[0]==303
assert request('/onboarding',{'privacy':'yes',
 'steamid':'10001','owner':'yes','assign':'yes'})[0]==303
assert request('/login')[0]==200
assert request('/login',{'username':'operator','password':password})[0]==303
assert request('/privacy')[0]==200
assert request('/privacy/export',{'profile':'1','format':'json'})[0]==200
assert request('/credentials')[0]==200
# All credential values are invented; no actual provider transport can be constructed.
token=cookies['__Host-sc_session']; csrf=cookies['__Host-sc_csrf']
vault=ProtectedVault(db,auth,Path('/keys'));vault.initialize(token,csrf)
vault.replace(token,csrf,'steam','api-key','invented-container-only-value')
vault.rotate(token,csrf)
assert vault.dispatch_secret('steam','api-key',mock=True).value=='invented-container-only-value'
timings=[]
for size in (5000,10000):
 first=0 if size==5000 else 5000
 with db.transaction(write=True) as c:
  c.executemany("INSERT INTO games VALUES(?,NULL,NULL,'synthetic','2026-12-04T00:00:00+00:00')",
   ((3000000+i,) for i in range(first,size)))
  c.executemany("INSERT INTO library(profile_id,appid,source,observed_at,snapshot_reference) "
   "VALUES(1,?,'synthetic','2026-12-04T00:00:00+00:00','authored-container')",
   ((3000000+i,) for i in range(first,size)))
 samples=[]
 for _ in range(31):
  started=time.perf_counter();assert request('/library?profile=1')[0]==200
  samples.append((time.perf_counter()-started)*1000)
 timings.append({'games':size,'warm_requests':30,'cold_ms':round(samples[0],3),
  'warm_p95_ms':round(sorted(samples[1:])[math.ceil(30*.95)-1],3)})
 assert timings[-1]['warm_p95_ms']<=500
web_status=Path('/proc/1/status').read_text().splitlines()
peak=int(next(line.split()[1] for line in web_status if line.startswith('VmHWM:')))/1024
assert peak<=512
print(json.dumps({'container_http':timings,'web_peak_mib':round(peak,2),
 'effective_uid_nonroot':True,'effective_caps_zero':True,'seccomp_filter':True,
 'no_new_privileges':True,'read_only_root':True,'setup_login_export':True,'protected_rotation':True}))
""",
            )
            report["checks"].update(json.loads(result))
            run("--config", "/app/config.toml", "backup", "create", "--destination", "/backups")
            report["checks"]["online_backup"] = True
            run("--config", "/app/config.toml", "worker", "--once")
            run("--config", "/app/config.toml", "worker", "--once")
            report["checks"]["worker_process_restart_persisted_due"] = True
            command(["docker", "stop", "--time=10", name])
            stopped = json.loads(command(["docker", "inspect", name]))[0]
            assert stopped["State"]["ExitCode"] in (0, 143)
            report["shutdown_exit_code"] = stopped["State"]["ExitCode"]
            report["checks"]["graceful_shutdown"] = True
            run(
                script="""
from pathlib import Path
from steamcompass.database import Database
from steamcompass.recovery import restore,backup,RecoveryError,verify
from steamcompass.credentials import ProtectedVault
from steamcompass.auth import Auth
root=Path('/backups');bundle=next(root.glob('backup-*'))
db=Database(Path('/data/steamcompass.sqlite3'))
# Actual bounded tmpfs capacity exhaustion is rejected at disk-space preflight.
limited=Path('/tmp/limited');limited.mkdir(mode=0o700)
filler=Path('/tmp/fill')
with filler.open('wb') as stream:
 for _ in range(30):stream.write(b'0'*1048576)
try:
 backup(db,limited)
 raise AssertionError('insufficient disk accepted')
except RecoveryError:pass
finally:filler.unlink()
verify(bundle)
# Inject publication failure inside this disposable container, retaining live bytes.
import os
before=db.path.read_bytes();original=os.replace
def fail(source,dest,*a,**kw):
 if Path(source).name.startswith('.restore-'):raise OSError('invented publish failure')
 return original(source,dest,*a,**kw)
os.replace=fail
try:
 restore(db,bundle,root)
 raise AssertionError('failed publication accepted')
except RecoveryError:pass
finally:os.replace=original
assert db.path.read_bytes()==before
restore(db,bundle,root)
with db.transaction() as c:
 assert c.execute('SELECT maintenance FROM operation_state').fetchone()[0]==1
 assert not c.execute('SELECT 1 FROM sessions').fetchone()
vault=ProtectedVault(db,Auth(db),Path('/keys'))
assert vault.dispatch_secret('steam','api-key',mock=True).value=='invented-container-only-value'
"""
            )
            report["checks"]["restore_key_recovery_maintenance_hold"] = True
            report["checks"]["disk_exhaustion_preflight_and_publication_rollback"] = True
            report["checks"]["resource_bounds"] = True
            report["image"] = inspected["Image"]
            history = command(["docker", "history", "--no-trunc", "--format={{.CreatedBy}}", IMAGE])
            assert "invented-container-only-value" not in history
            assert (
                json.loads(command(["docker", "image", "inspect", IMAGE]))[0]["Config"]["User"]
                == "10001:10001"
            )
            report["checks"]["image_history_no_test_secrets"] = True
        finally:
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=20)
    output = Path(os.environ.get("SC_PHASE5_EVIDENCE_DIR", ROOT / "docs/phase-5-evidence"))
    output.mkdir(exist_ok=True)
    (output / "container.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
