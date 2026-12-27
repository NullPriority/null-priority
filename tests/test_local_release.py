"""Isolated local release tests. No listener, installer, credentials or live data."""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from starlette.background import BackgroundTasks

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


with patch.object(sys, "path", list(sys.path)):
    controller = module("local_release", "scripts/local_release.py")
    worker = module("release_worker", "scripts/release_worker.py")
    import release_contract as contract
    import release_slots as slots

runtime = module("release_runtime", "server/release_runtime.py")
native = module("build_native", "rust/migration/build_native.py")


def fixture(root):
    for name in ("releases", "control", "recovery", "server-data/games", "private"):
        (root / name).mkdir(parents=True)
    (root / "private/settings.py").write_text("# isolated", "utf-8")
    for name in ("server", "deck-artwork", "game-performance", "coverage-requests"):
        with closing(sqlite3.connect(root / f"server-data/{name}.sqlite3")) as db, db:
            db.execute("CREATE TABLE saved (id integer primary key, value blob)")
            db.execute("INSERT INTO saved VALUES (1,?)", (b"retained",))
            if name == "server":
                db.execute("CREATE TABLE server_schema_migrations (version integer primary key)")
                db.execute("INSERT INTO server_schema_migrations VALUES (1)")
    return {
        "format": 2, "generation": "first", "port": 8000,
        "precons": "2" * 64, "catalog": "d" * 64, "compatibility": "e" * 64,
        "settings": slots.sha(root / "private/settings.py"),
        "storage": contract.storage_contract(root / "server-data"),
        "identity": contract.identity(root),
    }


def package(root, state, letter):
    build = letter * 40
    directory = slots.reserve(root, build)
    files = {}
    for relative in (".quorune-build", "server/release_runtime.py", "_quorune_rules_native.pyd",
                     ".venv/Scripts/python.exe", "web/dist/index.html", "web/dist/assets/main.js"):
        path = directory / "app" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(build.encode())
        files[f"app/{relative}"] = slots.sha(path)
    record = {
        "build": build, "source_commit": build, "source_tree": "0" * 40, "verified": True,
        "previous_live": "a" * 40, "durable_store": str(root / "server-data"), "storage": state["storage"],
        "precons_sha256": state["precons"], "compatibility": state["compatibility"], "catalog_sha256": state["catalog"],
        "file_checks": [{"path": k, "sha256": v} for k, v in files.items()],
        "native_sha256": files["app/_quorune_rules_native.pyd"], "browser_probes": ["/assets/main.js"],
        "verification": {
            "approval_sha256": "f" * 64, "manifest": slots.key(files),
            "checks": ["operator_cutover", "independent_review", "pilot_standby_and_rollback",
                       "http_browser_probe", "installation_and_native", "catalog_and_precons",
                       "backup_restore_rehearsal", "compatible_storage", "rollback_rehearsal"],
        },
    }
    record["production_browser"] = {
        "environment": contract.production_flags(build), "suite": "@browser-production-root", "passed": True,
        "distribution": slots.key({name[13:]: digest for name, digest in files.items()
                                   if name.startswith("app/web/dist/")}),
        "tree": record["source_tree"], "report_sha256": "9" * 64,
    }
    proof = directory / "verified-release-candidate.json"
    slots.atomic(proof, record)
    return {"slot": build, "build": build, "receipt": slots.sha(proof)}


def fake(target):
    return Mock(candidate=target, drain=Mock(return_value=True))


class StableReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        state = fixture(self.root)
        self.a = package(self.root, state, "a")
        self.b = package(self.root, state, "b")
        self.state = {**state, "active": self.a, "rollback": None}
        slots.atomic(self.root / "current.json", self.state)
        self.incumbent, self.new, self.fallback = fake(self.a), fake(self.b), fake(self.a)

    def change(self, target=None):
        with patch.object(controller, "Worker", side_effect=[self.new, self.fallback]):
            return controller.transition(self.root, self.incumbent, {
                "candidate": target or self.b, "previous": slots.key(self.state),
            })

    def test_live_legacy_anchor_retires_app_only_before_any_fourth_build(self):
        c = package(self.root, self.state, "c")
        anchor = self.root / "releases" / c["slot"]
        (self.root / "server-data").rename(anchor / "server-data")
        for target in (self.a, self.b):
            path = self.root / "releases" / target["slot"] / "verified-release-candidate.json"
            record = slots.read(path)
            record["durable_store"] = str(anchor / "server-data")
            slots.atomic(path, record)
            target["receipt"] = slots.sha(path)
        pointer = self.root / "current.json"
        slots.atomic(pointer, {"build": self.a["build"], "release": str(self.root / "releases" / self.a["slot"]),
                               "previous_release": "obsolete", "running_pid": 123,
                               "durable_store": str(anchor / "server-data")})
        slots.atomic(self.root / "control/legacy.json", {
            "active": self.a, "rollback": self.b, "pointer": slots.sha(pointer),
            "workers_checked": True, "rollback_tested": True,
        })
        plan = slots.retirement(self.root, c["slot"], c["receipt"])
        slots.prune(self.root, c["slot"], c["receipt"], slots.key(plan))
        self.assertFalse((anchor / "app").exists())
        self.assertEqual(contract.storage_contract(anchor / "server-data"), self.state["storage"])
        slots.reserve(self.root, "d" * 40)
        with self.assertRaises(slots.Refused):
            slots.reserve(self.root, "e" * 40)

    def test_browser_refresh_requires_dist_certification_and_exact_production_flags(self):
        import shutil

        target = self.a.copy()
        old = self.root / "releases" / target["slot"]
        new = slots.reserve(self.root, target["build"], "web")
        shutil.copytree(old / "app", new / "app")
        record = slots.read(old / "verified-release-candidate.json")
        path = new / "verified-release-candidate.json"
        record["production_browser"]["environment"]["VITE_TABLETOP_DUAL_RENDERER"] = "1"
        slots.atomic(path, record)
        target.update(slot=new.name, receipt=slots.sha(path))
        with self.assertRaises(slots.Refused):
            self.change(target)
        record["production_browser"]["environment"]["VITE_TABLETOP_DUAL_RENDERER"] = "0"
        record["production_browser"]["suite"] = "@T21"
        slots.atomic(path, record)
        target.update(receipt=slots.sha(path))
        with self.assertRaises(slots.Refused):
            self.change(target)
        record["production_browser"]["suite"] = "@browser-production-root"
        slots.atomic(path, record)
        target.update(receipt=slots.sha(path))
        self.assertEqual(self.change(target)[1], "browser-refreshed")
        self.incumbent.drain.assert_not_called()
        self.incumbent.refresh.assert_called_once()

    def test_lobby_admission_preserves_only_unexpired_open_rooms(self):
        db_path = self.root / "server-data/server.sqlite3"
        with closing(sqlite3.connect(db_path)) as db:
            db.executescript("""
                CREATE TABLE rooms (room_id TEXT, status TEXT, game_id TEXT);
                CREATE TABLE release_handoff (expires_at INTEGER);
                CREATE TABLE room_lobby_leases (room_id TEXT, expires_at TEXT);
                INSERT INTO rooms VALUES ('open','open',NULL),('expired','open',NULL),('closed','closed',NULL);
                INSERT INTO room_lobby_leases VALUES ('expired','2000'),('closed','1999');
                INSERT INTO room_lobby_leases VALUES ('open',strftime('%Y-%m-%dT%H:%M:%S','now','+15 seconds'));
            """)
            before = dict(db.execute("SELECT * FROM room_lobby_leases"))
            self.assertTrue(worker.preserve_lobbies(db_path))
            after = dict(db.execute("SELECT * FROM room_lobby_leases"))
            self.assertGreater(after.pop("open"), before.pop("open"))
            self.assertEqual(after, before)
            db.executescript("INSERT INTO release_handoff VALUES(unixepoch() + 60)")
            self.assertFalse(worker.preserve_lobbies(db_path))

    def test_failed_open_after_replace_restores_prior_pointer_and_writer(self):
        self.new.commit.side_effect = slots.Refused("listener lost")
        self.assertEqual(self.change(), (self.fallback, "rolled-back"))
        self.new.abort.assert_called_once()
        self.fallback.commit.assert_called_once()
        self.assertEqual(controller.load(self.root), self.state)

    def test_lost_standby_before_drain_keeps_incumbent(self):
        self.fallback.check_ready.side_effect = slots.Refused("fallback lost")
        with self.assertRaises(slots.Refused):
            self.change()
        self.incumbent.drain.assert_not_called()
        self.assertFalse((self.root / "control/pending.json").exists())

    def test_maintenance_and_writer_contention_refuse_changes(self):
        with slots.Lease(self.root / "control/change.lock"):
            with self.assertRaises(slots.Contended):
                controller.submit(self.root, self.b, self.a["build"])
        (self.root / "maintenance.pause").touch()
        with self.assertRaises(slots.Contended):
            controller.submit(self.root, self.b, self.a["build"])
        self.assertEqual(controller.load(self.root), self.state)

    def test_boot_journal_before_and_after_replace(self):
        journal = self.root / "control/pending.json"
        pending = {"candidate": self.b, "old": self.a, "previous": slots.key(self.state)}
        for target in (self.a, self.b):
            if target == self.b:
                controller.replace(self.root, self.state, self.b)
            slots.atomic(journal, pending)
            with patch.object(controller, "Worker", return_value=fake(target)) as launch:
                controller.boot(self.root)
                self.assertEqual(launch.call_args.args[2], target)
                self.assertFalse(journal.exists())

    def test_commit_once_after_probe_and_explicit_rollback(self):
        pointer = self.root / "current.json"
        self.new.activate.side_effect = lambda: self.assertEqual(slots.read(pointer), self.state)
        self.assertEqual(self.change(), (self.new, "promoted"))
        self.fallback.abort.assert_called_once()
        self.incumbent.drain.assert_called_once()
        self.new.commit.assert_called_once()
        self.assertEqual(slots.read(pointer)["active"], self.b)
        self.assertEqual(slots.read(pointer)["rollback"], self.a)
        self.state = slots.read(pointer)
        self.incumbent = self.new
        self.new, self.fallback = fake(self.a), fake(self.b)
        self.assertEqual(self.change(self.a)[1], "promoted")
        self.assertEqual(slots.read(pointer)["active"], self.a)
        self.assertEqual(contract.identity(self.root), self.state["identity"])

    def test_same_build_noop_or_busy_no_double_drain(self):
        self.assertEqual(self.change(self.a)[1], "unchanged")
        self.incumbent.drain.assert_not_called()
        self.incumbent.drain.return_value = False
        self.assertEqual(self.change()[1], "busy")
        self.incumbent.drain.assert_called_once()
        self.new.activate.assert_not_called()
        self.fallback.activate.assert_not_called()

    def test_failed_health_aborts_before_fallback_and_keeps_pointer(self):
        self.new.activate.side_effect = slots.Refused("wrong asset")
        self.fallback.activate.side_effect = lambda: self.new.abort.assert_called_once()
        self.assertEqual(self.change(), (self.fallback, "rolled-back"))
        self.assertEqual(controller.load(self.root), self.state)
        self.assertFalse((self.root / "control/pending.json").exists())

    def test_no_recovery_writer_when_candidate_may_still_own_data(self):
        self.new.activate.side_effect = slots.Refused("lost worker")
        with slots.Lease(self.root / "control/writer.lock"):
            with self.assertRaises(slots.Refused):
                self.change()
        self.fallback.activate.assert_not_called()
        self.assertTrue((self.root / "control/pending.json").exists())

    def test_storage_drift_or_binary_tamper_never_drains(self):
        art = self.root / "server-data/deck-artwork.sqlite3"
        with closing(sqlite3.connect(art)) as db:
            db.execute("CREATE TABLE incompatible (x)")
            with self.assertRaises(slots.Refused):
                self.change()
            db.execute("DROP TABLE incompatible")
        path = self.root / "releases" / self.b["slot"] / "app/web/dist/assets/main.js"
        path.write_bytes(b"unexpected")
        with self.assertRaises(slots.Refused):
            self.change()
        self.incumbent.drain.assert_not_called()

    def test_one_time_same_volume_adoption_and_exact_undo(self):
        old = self.root / "releases" / self.a["slot"] / "server-data"
        (self.root / "server-data").rename(old)
        slots.atomic(self.root / "current.json", {"durable_store": str(old)})
        (old / "games/.rewinds").mkdir()
        sentinel = old / "games/.rewinds/proof"
        sentinel.write_bytes(b"unaltered")
        slots.move_store(self.root, self.a["slot"])
        self.assertEqual(contract.identity(self.root), self.state["identity"])
        slots.move_store(self.root, self.a["slot"], undo=True)
        self.assertEqual(sentinel.read_bytes(), b"unaltered")

    def test_three_slots_include_rollback_staging_and_retiring_renders(self):
        c = package(self.root, self.state, "c")
        with self.assertRaises(slots.Refused):
            slots.reserve(self.root, "d" * 40)
        self.change()
        for keep in (self.a, self.b):
            with self.assertRaises(slots.Refused):
                slots.retirement(self.root, keep["slot"], keep["receipt"])
        old = self.root / "releases" / c["slot"]
        (old / "probe-data").mkdir()
        (old / "probe-data/unclassified").write_bytes(b"save")
        plan = slots.retirement(self.root, c["slot"], c["receipt"])
        with slots.Lease(self.root / "control" / f"render-{c['slot']}.lock"):
            with self.assertRaises(slots.Refused):
                slots.prune(self.root, c["slot"], c["receipt"], slots.key(plan))
        slots.prune(self.root, c["slot"], c["receipt"], slots.key(plan))
        self.assertEqual((self.root / "recovery" / c["slot"] / "probe-data/unclassified").read_bytes(), b"save")
        self.assertEqual(len(slots.slots(self.root)), 2)
        slots.reserve(self.root, "d" * 40)
        self.assertEqual(len(slots.slots(self.root)), 3)

    def test_prune_refuses_unsealed_files_and_continues_only_its_own_journal(self):
        entry = self.b["slot"]
        package_dir = self.root / "releases" / entry
        plan = slots.retirement(self.root, entry, self.b["receipt"])
        extra = package_dir / "app/unlisted"
        extra.write_bytes(b"save")
        with self.assertRaises(slots.Refused):
            slots.prune(self.root, entry, self.b["receipt"], slots.key(plan))
        self.assertEqual(extra.read_bytes(), b"save")
        extra.unlink()
        slots.atomic(self.root / "control" / f"retire-{entry}.json", plan)
        (package_dir / "app/web/dist/index.html").unlink()
        slots.prune(self.root, entry, self.b["receipt"], slots.key(plan))
        self.assertFalse(package_dir.exists())


class ArtworkTests(unittest.IsolatedAsyncioTestCase):
    async def test_retired_owner_settles_original_render_after_gameplay_handoff(self):
        active = asyncio.Event()
        finish = asyncio.Event()
        handed_off = asyncio.Event()
        attempts = []

        async def render():
            attempts.append("started")
            active.set()
            await finish.wait()
            attempts.append("settled")

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            owner = runtime.Generation(root, lambda: slots.Lease(root / "art.lock"))
            owner.try_artwork()
            with patch.object(runtime, "current", owner):
                tasks = BackgroundTasks()
                runtime.add_artwork_task(tasks, render)
                await tasks()
                await asyncio.wait_for(active.wait(), 2)
                retiring = asyncio.create_task(owner.retire(handed_off.set))
                await asyncio.wait_for(handed_off.wait(), 2)
                self.assertFalse(owner.gameplay)
                self.assertFalse(retiring.done())
                with self.assertRaises(slots.Refused):
                    slots.Lease(root / "art.lock")
                finish.set()
                await retiring
                with slots.Lease(root / "art.lock"):
                    self.assertEqual(attempts, ["started", "settled"])

    async def test_drain_refuses_pending_writes_and_room_starts(self):
        app = Mock()
        gate = worker.Admission(app, Path("."))
        app.state.runtime.can_restart.return_value = False
        self.assertFalse(gate.drain())
        app.state.runtime.can_restart.return_value = True
        gate.writers = 1
        self.assertFalse(gate.drain())
        gate.writers = 0
        self.assertTrue(gate.drain())


class NativeReuseTests(unittest.TestCase):
    def test_consumer_binds_origin_and_rejects_changed_inputs_or_binary(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            checksum = hashlib.sha256(b"native").hexdigest()
            directory = root / "modules" / checksum
            directory.mkdir(parents=True)
            library = directory / ("_quorune_rules_native" + (".pyd" if sys.platform == "win32" else ".so"))
            library.write_bytes(b"native")
            origin = {"source_commit": "a" * 40, "binary_sha256": checksum, "library": str(library),
                      "module_directory": str(directory), "source_sha256": {"a.rs": "x"},
                      "build_input_sha256": "b" * 64}
            data = json.dumps(origin, sort_keys=True).encode()
            expected = hashlib.sha256(data).hexdigest()
            path = directory / f"receipt-{expected}.json"
            path.write_bytes(data)

            def verify(inputs="b" * 64):
                return native.reuse_native(root, path, expected, inputs, origin["source_sha256"], "c" * 40)

            consumer = verify()
            self.assertEqual(consumer["source_commit"], "a" * 40)
            self.assertEqual(consumer["consumer_commit"], "c" * 40)
            self.assertEqual(path.read_bytes(), data)
            with self.assertRaises(ValueError):
                verify("0" * 64)
            library.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify()
