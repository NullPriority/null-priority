"""Windows-only disposable handoff. Fake app and operator, real Uvicorn and legacy protocol."""

from __future__ import annotations

from contextlib import closing
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import local_release as ctl
    import release_adoption as adoption
    import release_contract as contract
    import release_slots as slots

APP = r'''from pathlib import Path
import os
from types import SimpleNamespace
from contextlib import asynccontextmanager
from starlette.applications import Starlette
from starlette.responses import JSONResponse, FileResponse
from starlette.routing import Route
from server import release_runtime

class ServerSettings:
    @classmethod
    def from_environment(cls):
        store = Path(os.environ["MTG_SERVER_DATA"])
        managed = Path(os.environ["MTG_DATA_ROOT"])
        return SimpleNamespace(database=store / "server.sqlite3", game_root=store / "games",
                               build_id=os.environ["QUORUNE_BUILD_ID"], auto_update_cards=False,
                               card_db=managed / "catalog.sqlite3", image_cache=managed / "images",
                               card_snapshot_dir=managed / "snapshots", bulk_dir=managed / "bulk",
                               precon_cache=managed / "precons", static_dir=Path(os.environ["MTG_WEB_DIST"]))

def create_app(settings):
    store=settings.database.parent
    @asynccontextmanager
    async def lifespan(app):
        with (store/"synthetic-owner").open("x",encoding="ascii") as out:
            out.write(str(os.getpid()))
        try:
            app.state.runtime=SimpleNamespace(can_restart=lambda: True)
            yield
        finally:
            (store/"synthetic-owner").unlink()
    async def health(request):
        return JSONResponse({"build":settings.build_id,"status":"ok","authority":"server","protocol":"3.0"})
    async def pid(request):
        owner=release_runtime.current
        return JSONResponse({"pid":os.getpid(),"artwork":owner is not None and owner.artwork is not None})
    async def submit(request):
        import asyncio
        from starlette.background import BackgroundTasks
        async def fake_render():
            (store/"render.started").write_text(str(os.getpid()),"ascii")
            while not (store/"allow-render").exists():
                await asyncio.sleep(.03)
            assert not release_runtime.current.gameplay
            assert release_runtime.current.artwork is not None
            (store/"render.finished").write_text(str(os.getpid()),"ascii")
        tasks=BackgroundTasks()
        release_runtime.add_artwork_task(tasks,fake_render)
        return JSONResponse({},status_code=202,background=tasks)
    async def asset(request):
        owner=release_runtime.current
        roots=(owner.browser_roots if owner is not None and owner.browser_roots else (settings.static_dir,))
        name=request.path_params.get("name")
        if name=="new.js" and (store/"bad-probe").is_file():
            return JSONResponse({"wrong":"asset"})
        for root in roots:
            target=root/"assets"/name if name else root/"index.html"
            if target.is_file():
                return FileResponse(target)
        return JSONResponse({},status_code=404)
    return Starlette(routes=[Route("/api/v1/health",health),Route("/synthetic",pid),
                             Route("/fake-render",submit,methods=["POST"]),
                             Route("/",asset),Route("/assets/{name}",asset)],lifespan=lifespan)
'''

SETTINGS = r'''from pathlib import Path
import sys,os

def configure(root, package):
    assert os.environ["CODEX_HOME"]==str(root/"mock-home")
    assert not (root/"mock-home/AGENTS.md").exists()
    assert not any(k.startswith(("QUORUNE_", "DISCORD_", "MTG_", "OPENAI_", "VITE_")) for k in os.environ)
    sys.path.insert(0, "__SYNTHETIC_LIB__")
    sys.dont_write_bytecode=True
    os.environ["MTG_DATA_ROOT"]=str(root/"managed")
    pipes=[]
    def guard(event, args):
        if event=="socket.bind":
            if args[1]==("127.0.0.1",0):
                pipes.append(args[0])
            elif args[1]!=("127.0.0.1",__PORT__):
                raise RuntimeError("foreign bind")
        if event=="socket.connect" and any(sock.fileno()>=0 and sock.getsockname()==args[1] for sock in pipes):
            return  # asyncio's local socketpair wake-up pipe on Windows
        if event=="socket.getaddrinfo" and args[0]=="127.0.0.1":
            return
        if event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
            with (root/"boundary-violation").open("a",encoding="utf8") as f:f.write(event)
            raise RuntimeError("external action forbidden")
        if event=="open" and isinstance(args[0],str):
            lower=args[0].casefold().replace("\\","/")
            if "/nullpriority-local/" in lower or "/.codex/" in lower or lower.endswith("/.env"):
                with (root/"boundary-violation").open("a",encoding="utf8") as f:f.write(event)
                raise RuntimeError("sensitive path forbidden")
    sys.addaudithook(guard)
    (root/"control"/(package.name+".synthetic")).write_text(str(os.getpid()),encoding="ascii")
'''

OLD = r'''from pathlib import Path
import os,sys,runpy
package=Path(__file__).resolve().parent
root=package.parents[1]
runpy.run_path(str(root/"private/settings.py"))["configure"](root,package)
os.environ.update(MTG_SERVER_DATA=str(root/"releases/anchor/server-data"),
                  QUORUNE_BUILD_ID="a"*40,MTG_WEB_DIST=str(package/"app/web/dist"))
sys.path.insert(0,str(package/"app"))
import uvicorn
from server.managed_restart import serve_local_release
from server.app import create_app,ServerSettings
app=create_app(ServerSettings.from_environment())
server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=int(sys.argv[1]),lifespan="on",log_config=None))
serve_local_release(server,package)
'''


def fixture(root, port):
    for name in ("control", "private", "managed/precons", "managed/bulk", "managed/images", "managed/snapshots",
                 "recovery", "mock-home", "releases/anchor/server-data/games", "releases/old/app", "releases/new/app"):
        (root / name).mkdir(parents=True)
    store = root / "releases/anchor/server-data"
    slots.atomic(root / "control/retired-anchor.json", {"slot": "anchor", "plan": "synthetic"})
    (root / "managed/catalog.sqlite3").write_bytes(b"isolated mock catalog")
    (root / "managed/precons/catalog.json").write_bytes(b"{}")
    for name in ("server", "deck-artwork", "game-performance", "coverage-requests"):
        with closing(sqlite3.connect(store / f"{name}.sqlite3")) as db:
            db.executescript("""
                CREATE TABLE retained (id INTEGER PRIMARY KEY, value BLOB);
                INSERT INTO retained VALUES (1, 'preserve');
            """)
            if name == "server":
                db.executescript("""
                    CREATE TABLE games (status TEXT);
                    CREATE TABLE rooms (room_id TEXT, status TEXT, game_id TEXT);
                    CREATE TABLE room_lobby_leases (room_id TEXT, expires_at TEXT);
                    CREATE TABLE release_handoff (expires_at INTEGER);
                    CREATE TABLE server_schema_migrations (version INTEGER PRIMARY KEY);
                    INSERT INTO server_schema_migrations VALUES(1);
                """)
            if name == "deck-artwork":
                db.executescript("""
                    CREATE TABLE art_deck_batches (lease_until REAL);
                    CREATE TABLE art_recipe_runs (lease_until REAL);
                    CREATE TABLE art_generation_progress (candidate TEXT, expires_at REAL, failure TEXT);
                    CREATE TABLE art_candidates (id TEXT,status TEXT);
                    INSERT INTO art_candidates VALUES('done','ready');
                    INSERT INTO art_generation_progress VALUES('done',unixepoch()+600,NULL);
                """)
    lib = Path(sys.prefix) / "Lib/site-packages"
    assert (lib / "uvicorn").is_dir()
    settings = SETTINGS.replace("__SYNTHETIC_LIB__",lib.as_posix()).replace("__PORT__",str(port))
    (root / "private/settings.py").write_text(settings, "utf8")
    for marker in ("maintenance.pause", "handoff-in-progress"):
        (root / marker).write_bytes(b"synthetic-only")
    proof = {
        "action": "adopt-in-place", "operator": "synthetic-test", "reviewer": "synthetic-fixture",
        "legacy_owner_verified": True, "legacy_supervisor_disabled": True, "pilot_verified": True,
        "rollback_rehearsed": True, "restore_tested": True, "public_host_reviewed": True,
        "operator_authorized": True, "lease_sha256": slots.sha(root / "maintenance.pause"),
        "anchor": "anchor", "port": port, "compatibility": "0"*64,
        "settings": slots.sha(root / "private/settings.py"), "catalog": slots.sha(root / "managed/catalog.sqlite3"),
        "precons": slots.key(slots.inventory(root / "managed/precons")),
        "storage": contract.storage_contract(store), "identity": contract.identity(root, {"anchor":"anchor"}),
    }
    for name, build in (("old", "a"*40), ("new", "b"*40)):
        directory = root / "releases" / name
        app = directory / "app"
        for part in ("server", ".venv/Scripts", "web/dist/assets"):
            (app / part).mkdir(parents=True)
        shutil.copyfile(sys.executable, app / ".venv/Scripts/python.exe")
        python = Path(sys._base_executable).parent
        (app / ".venv/pyvenv.cfg").write_text(f"home = {python}\ninclude-system-site-packages = false\n", "utf8")
        (app / "server/__init__.py").write_bytes(b"")
        (app / "server/__main__.py").write_text(
            "MAX_INBOUND_WEBSOCKET_MESSAGE_BYTES=65536\ndef _access_log_config():return None\n","utf8")
        (app / "server/app.py").write_text(APP, "utf8")
        shutil.copyfile(ROOT / "server/release_runtime.py", app / "server/release_runtime.py")
        if name == "old":
            shutil.copyfile(ROOT / "server/managed_restart.py", app / "server/managed_restart.py")
            (app / "server/request_auth.py").write_text('NO_STORE="no-store"\n', "utf8")
            (directory / "run-product-release.py").write_text(OLD, "utf8")
        (app / "_quorune_rules_native.pyd").write_bytes(b"never imported")
        (app / ".quorune-build").write_text(build, "ascii")
        (app / "web/dist/index.html").write_text(f'<script src="/assets/{name}.js"></script>', "utf8")
        (app / f"web/dist/assets/{name}.js").write_bytes(name.encode())
        files = {"app/"+k:v for k,v in slots.inventory(app).items()}
        if name == "old":
            files["run-product-release.py"] = slots.sha(directory / "run-product-release.py")
        browser = slots.key(slots.inventory(app / "web/dist"))
        record = {
            "source_commit": build, "build": build, "source_tree": "e" * 40,
            "previous_live": "a" * 40, "verified": True,
            "native_sha256": files["app/_quorune_rules_native.pyd"], "catalog_sha256": proof["catalog"],
            "precons_sha256": proof["precons"], "storage": proof["storage"], "durable_store": str(store),
            "compatibility": proof["compatibility"], "browser_probes": [f"/assets/{name}.js"],
            "file_checks": [{"path":k,"sha256":v} for k,v in files.items()],
            "production_browser": {"environment":contract.production_flags(build),"tree":"e"*40,
                "suite":"@browser-production-root","passed":True,"distribution":browser,"report_sha256":"1"*64},
            "verification": {"manifest":slots.key(files),"approval_sha256":"2"*64,
                 "checks":["operator_cutover","independent_review","pilot_standby_and_rollback",
                           "http_browser_probe","installation_and_native","catalog_and_precons",
                           "backup_restore_rehearsal","compatible_storage","rollback_rehearsal"]},
        }
        seal = directory / "verified-release-candidate.json"
        slots.atomic(seal,record)
        target = {"slot":name,"build":build,"receipt":slots.sha(seal)}
        if name == "old":
            (app / "web/dist/index.html").write_text("reviewed hotfix","utf8")
            target.update(browser=slots.key(slots.inventory(app / "web/dist")), probes=record["browser_probes"])
        proof["legacy" if name=="old" else "candidate"]=target
    slots.atomic(root/"current.json",{"build":"a"*40,"durable_store":str(store),
                                       "release": str(root / "releases/old"),"running_pid":0})
    shutil.copyfile(root/"current.json",root/"recovery/legacy-current.json")
    proof["pointer"]=slots.sha(root/"current.json")
    return proof


def get(port,path,method="GET"):
    with closing(http.client.HTTPConnection("127.0.0.1",port,timeout=3)) as client:
        client.request(method,path)
        response=client.getresponse()
        return response.status,response.read()


def wait_until(condition, timeout=20):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if condition():
            return
        time.sleep(.03)
    raise AssertionError("Synthetic handoff deadline")


@unittest.skipUnless(os.name=="nt", "Windows release handoff")
class WindowsHandoffTests(unittest.TestCase):
    def test_real_legacy_drain_and_generation_probe(self):
        self.handoff("good")

    def test_real_failed_asset_restores_verified_legacy_listener_under_original_owner(self):
        self.handoff("bad-asset")

    def test_real_render_outlives_gameplay_ownership(self):
        self.handoff("render")

    def handoff(self,scenario):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1",0))
                port=sock.getsockname()[1]
            self.assertNotIn(port,(8000,5173))
            proof=fixture(root,port)
            old=root/"releases/old"
            store=root/"releases/anchor/server-data"
            if scenario=="bad-asset":
                (store/"bad-probe").touch()
            before={p.name:slots.sha(p) for p in store.glob("*.sqlite3")}
            env={k:os.environ[k] for k in ("SYSTEMROOT","WINDIR","PROCESSOR_ARCHITECTURE") if k in os.environ}
            env.update(PATH=str(Path(env["SYSTEMROOT"])/"System32"),TEMP=temp,TMP=temp,
                       CODEX_HOME=str(root/"mock-home"),USERPROFILE=temp,HOME=temp,APPDATA=temp,LOCALAPPDATA=temp)
            spawn=subprocess.Popen
            children=[]
            times={}
            errors=[]
            stop=threading.Event()
            with (root/"process.log").open("w+",encoding="utf8") as log:
                def start(*args,**kwargs):
                    child=spawn(*args,**kwargs,env=env,stderr=log,stdout=log)
                    children.append(child)
                    return child

                if scenario=="render":
                    try:
                        with patch.object(subprocess,"Popen",side_effect=start):
                            self.render_restart(root,proof,store,port)
                    finally:
                        (store/"allow-render").touch()
                        for child in children:
                            if child.stdin is not None and not child.stdin.closed:
                                child.stdin.close()
                            child.wait(timeout=12)
                        log.seek(0)
                        if content:=log.read():
                            print(content[-1500:])
                    return

                incumbent=start([str(old/"app/.venv/Scripts/python.exe"),"-I","-B",
                                 str(old/"run-product-release.py"),str(port)],cwd=old/"app")
                try:
                    def ready():
                        if incumbent.poll() is not None:
                            raise AssertionError("Synthetic legacy worker exited early")
                        try:
                            return get(port,"/")[1]==b"reviewed hotfix"
                        except OSError:
                            return False
                    wait_until(ready)
                    pid=json.loads(get(port,"/synthetic")[1])["pid"]
                    with adoption.old_process(pid) as (created,exited):
                        self.assertFalse(exited())
                    proof.update(pid=pid,created=created)
                    draft=adoption.adoption_draft(root,"new",proof["candidate"]["receipt"],pid,port,"/assets/old.js")
                    self.assertFalse(draft["operator_authorized"])
                    for field in ("legacy","candidate","pointer","pid","created","identity","storage","anchor"):
                        self.assertEqual(draft[field],proof[field])
                    output=root/"control/adoption.json"
                    slots.atomic(output,proof)
                    digest=slots.sha(output)

                    def drain():
                        try:
                            wait_until(lambda:stop.is_set() or (root/"control/adopting.json").exists())
                            if stop.is_set():
                                return
                            self.assertEqual(get(port,"/")[1],b"reviewed hotfix")
                            self.assertEqual(slots.sha(root/"current.json"),proof["pointer"])
                            self.assertEqual(int((store/"synthetic-owner").read_text("ascii")),pid)
                            times["drain"]=time.monotonic()
                            (old/f"drain-{pid}").touch(exist_ok=False)
                            wait_until(lambda:(old/f"drained-{pid}").exists())
                            times["released"]=time.monotonic()
                        except BaseException as error:
                            errors.append(error)

                    def observed(directory,worker):
                        try:
                            self.assertEqual(get(port,"/api/v1/health")[0],200)
                            times["healthy"]=time.monotonic()
                            self.assertEqual(get(port,"/assets/new.js"),(200,b"new"))
                            self.assertEqual(get(port,"/assets/old.js"),(200,b"old"))
                            self.assertEqual(get(port,"/")[1],b'<script src="/assets/new.js"></script>')
                            self.assertNotEqual(json.loads(get(port,"/synthetic")[1])["pid"],pid)
                            self.assertEqual(ctl.load(directory)["active"],proof["candidate"])
                            self.assertEqual(ctl.load(directory)["legacy_rollback"],proof["legacy"])
                            self.assertEqual(before,{p.name:slots.sha(p) for p in store.glob("*.sqlite3")})
                            self.assertFalse((root/"server-data").exists())
                            self.assertFalse((root/"boundary-violation").exists())
                            self.assertTrue((root/"maintenance.pause").exists())
                        finally:
                            worker.abort()
                            self.assertEqual(worker.child.wait(timeout=8),0)

                    thread=threading.Thread(target=drain,daemon=True)
                    thread.start()
                    times["start"]=time.monotonic()
                    if scenario=="bad-asset":
                        with patch.object(subprocess,"Popen",side_effect=start):
                            with self.assertRaisesRegex(slots.Refused,"Wrong browser asset"):
                                adoption.adopt(root,digest,ctl.Worker,observed)
                        thread.join(5)
                        self.assertEqual(incumbent.wait(timeout=5),0)
                        self.assertEqual(children[-1].wait(timeout=8),0)
                        self.assertEqual(proof["pointer"],slots.sha(root/"current.json"))
                        self.assertFalse((store/"synthetic-owner").exists())
                        self.assertTrue((root/"control/adopting.json").exists())
                        self.assertTrue((root/"maintenance.pause").exists())
                        self.assertTrue((root/"handoff-in-progress").exists())
                        self.assertEqual(before,{p.name:slots.sha(p) for p in store.glob("*.sqlite3")})
                        # The independent fixture operator, never the new supervisor, owns this rollback.
                        incumbent=start([str(old/"app/.venv/Scripts/python.exe"),"-I","-B",
                                         str(old/"run-product-release.py"),str(port)],cwd=old/"app")
                        wait_until(ready)
                        restored=json.loads(get(port,"/synthetic")[1])["pid"]
                        self.assertNotEqual(pid,restored)
                        self.assertEqual(get(port,"/")[1],b"reviewed hotfix")
                        self.assertFalse((root/"boundary-violation").exists())
                        (old/f"drain-{restored}").touch()
                        self.assertEqual(incumbent.wait(timeout=8),0)
                        print(json.dumps({"port":port,"bad_asset_refused":True,"legacy_recovered":True,
                                          "store_unchanged":True,"holds_retained":True}))
                        return
                    with patch.object(subprocess,"Popen",side_effect=start):
                        adoption.adopt(root,digest,ctl.Worker,observed)
                    thread.join(5)
                    self.assertFalse(thread.is_alive())
                    self.assertFalse(errors)
                    self.assertEqual(incumbent.wait(timeout=5),0)
                    self.assertFalse((store/"synthetic-owner").exists())
                    self.assertFalse((root/"boundary-violation").exists())
                    print(json.dumps({"environment":"Windows synthetic only","port":port,"matches":len(before),
                        "prepare_ms":round((times["drain"]-times["start"])*1000,2),
                        "drain_to_healthy_ms":round((times["healthy"]-times["drain"])*1000,2),
                        "old_drained_to_healthy_ms":round((times["healthy"]-times["released"])*1000,2),
                        "listener":"127.0.0.1","external_contact":False,"legacy_lazy_asset":True,
                        "new_index":True,"pointer_after_probes":True,"render_provider":"disabled"}))
                finally:
                    stop.set()
                    if incumbent.poll() is None and (root/"control/old.synthetic").exists():
                        owner=int((root/"control/old.synthetic").read_text("ascii"))
                        (old/f"drain-{owner}").touch()
                    for child in children:
                        if child.stdin is not None and not child.stdin.closed:
                            child.stdin.close()
                        try:
                            child.wait(timeout=8)
                        except subprocess.TimeoutExpired:
                            child.terminate()
                            child.wait(timeout=8)
                    log.seek(0)
                    content=log.read()
                    if content:
                        print(content[-2400:])

    def render_restart(self,root,proof,store,port):
        state={k:proof[k] for k in ("anchor","identity","storage","precons","catalog","compatibility",
                                    "settings","port")}
        state.update(active=proof["candidate"],format=2,generation="render",rollback=None)
        slots.atomic(root/"current.json",state)
        assets=contract.verify(root,proof["candidate"],state)
        old=ctl.boot(root)
        old_pid=json.loads(get(port,"/synthetic")[1])["pid"]
        self.assertEqual(get(port,"/fake-render","POST")[0],202)
        wait_until(lambda:(store/"render.started").exists())
        new=ctl.Worker(root,state,proof["candidate"],assets)
        new.ready()
        started=time.monotonic()
        self.assertTrue(old.drain())
        self.assertEqual(slots.read(old.run/"drained"),{"renders":1})
        self.assertIsNone(old.child.poll())
        new.activate()
        self.assertEqual(get(port,"/synthetic")[0],503)
        new.commit()
        status=json.loads(get(port,"/synthetic")[1])
        elapsed=time.monotonic()-started
        self.assertNotEqual(status["pid"],old_pid)
        self.assertFalse(status["artwork"])
        self.assertFalse((store/"render.finished").exists())
        self.assertIsNone(old.child.poll())
        (store/"allow-render").touch()
        self.assertEqual(old.child.wait(timeout=8),0)
        self.assertEqual(int((store/"render.finished").read_text("ascii")),old_pid)
        wait_until(lambda:json.loads(get(port,"/synthetic")[1])["artwork"])
        self.assertFalse((root/"boundary-violation").exists())
        new.abort()
        self.assertEqual(new.child.wait(timeout=8),0)
        print(json.dumps({"port":port,"old_render_finished":True,"new_artwork_admission_after_finish":True,
                          "handoff_while_render_deliberately_blocked_ms":round(elapsed*1000,2)}))
