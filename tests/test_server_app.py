from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
from threading import Barrier, Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from common import DB_PATH, ROOT
from quorune import CardDatabase
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.card_programs.trust import FORMAT_PROFILE_CAPABILITIES
from quorune.record import ENGINE_VERSION, database_fingerprint, replay_record
from quorune.record_checkpoint import RECORD_SCHEMA_VERSION
from quorune.record_trust import RecordRulesMismatch, verify_record_build
from server import ServerSettings, community_games, create_app
from server.app import COOKIE_NAME, CSRF_COOKIE_NAME, _websocket_origin_allowed
from server.community_games import _RuntimeTrustCache, describe_game_open_status, warm_game_list_availability
from server.game_reconnect_presence import BrowserGameReconnect, GameReconnectPresence, HumanGameSeat, current_human_game_seats
from server.store import ServerStore, utc_now
from server.spectator_delay import SpectatorDelayBuffer


class SavedGameLoadConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    def _runtime(self):
        from unittest.mock import Mock

        from server.app import ServerRuntime

        runtime = ServerRuntime.__new__(ServerRuntime)
        runtime._game_loads = {}
        runtime._invalid_recovery = set()
        runtime._recovering_games = {}
        runtime.resident_commands = ()
        runtime._acquire_game_writer = lambda _: BytesIO()
        runtime.rewinds = SimpleNamespace(public_state=lambda _: None)
        runtime.priority_policies = SimpleNamespace(restore=Mock(return_value={}))
        runtime._prepared_loop_source = None
        runtime.persistence = None
        runtime.hub = SimpleNamespace(notify=lambda _: None)
        runtime.turn_clocks = SimpleNamespace(observe=lambda _: None)
        runtime.game_response_times = SimpleNamespace(observe=lambda _: None)
        runtime.game_performance = SimpleNamespace(sampler=None, observe=None)
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        runtime.store = ServerStore(folder / "server.sqlite3")
        runtime.codex_lobby = SimpleNamespace(restore=AsyncMock())
        runtime.spectator_delay = SimpleNamespace(activate=lambda _: None)
        actors = {}
        runtime._game_actor = actors.get

        async def add(service, **kwargs):
            game_id = service.session.state.game_id
            self.assertNotIn(game_id, actors)
            actors[game_id] = SimpleNamespace(
                game_id=game_id, requires_recovery=False, release_writer=kwargs["release_writer"],
            )
            self.addCleanup(actors[game_id].release_writer)
            return actors[game_id]

        async def remove(game_id):
            actors.pop(game_id).release_writer()

        runtime.manager = SimpleNamespace(add=add, remove=AsyncMock(side_effect=remove))
        return runtime, actors

    @staticmethod
    def _loaded_service(game_id):
        state = SimpleNamespace(game_id=game_id, turn_order=("A", "B"))
        return SimpleNamespace(session=SimpleNamespace(state=state, commands=[]))

    async def test_slow_game_does_not_block_another_game_or_duplicate_its_own_actor(self):
        from unittest.mock import call
        from server.local_ai import _local_seats

        runtime, actors = self._runtime()
        entered, release = Event(), Event()
        loads = []

        def load(game_id, *, recovering):
            loads.append(game_id)
            if game_id == "slow":
                entered.set()
                if not release.wait(10):
                    raise AssertionError("Slow match was never released")
            return self._loaded_service(game_id)

        runtime._load_game_service = load
        with (
            patch("server.app.attach_practice_runner", new_callable=AsyncMock),
            patch("server.local_ai._local_seats", wraps=_local_seats) as seats,
        ):
            first = asyncio.create_task(runtime.actor("slow"))
            duplicate = asyncio.create_task(runtime.actor("slow"))
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 5))
                cancelled_waiter = asyncio.create_task(runtime.actor("slow"))
                await asyncio.sleep(0)
                cancelled_waiter.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await cancelled_waiter
                other = await asyncio.wait_for(runtime.actor("fast"), timeout=5)
                self.assertEqual("fast", other.game_id)
                self.assertFalse(first.done())
                self.assertFalse(duplicate.done())
                self.assertEqual(["slow", "fast"], loads)
            finally:
                release.set()
                first_result, duplicate_result = await asyncio.gather(first, duplicate)
        self.assertIs(first_result, duplicate_result)
        self.assertCountEqual(runtime.priority_policies.restore.call_args_list, [call("fast", None), call("slow", None)])
        self.assertEqual({}, runtime._game_loads)
        self.assertIs(actors["slow"], first_result)
        self.assertIs(actors["fast"], other)
        self.assertCountEqual(seats.call_args_list, [call(runtime.store, "fast"), call(runtime.store, "slow")])
        runtime.manager.remove.assert_not_awaited()

    async def test_local_seat_failure_releases_the_writer_and_allows_a_clean_reload(self):
        runtime, actors = self._runtime()
        runtime._load_game_service = lambda game_id, *, recovering: self._loaded_service(game_id)
        leases = []

        def acquire(game_id):
            self.assertEqual("saved", game_id)
            leases.append(BytesIO())
            return leases[-1]

        runtime._acquire_game_writer = acquire
        with patch("server.app.attach_practice_runner", new_callable=AsyncMock):
            with patch("server.local_ai._local_seats", side_effect=sqlite3.OperationalError("seat lookup failed")):
                with self.assertRaisesRegex(sqlite3.OperationalError, "seat lookup failed"):
                    await runtime.actor("saved")
            runtime.manager.remove.assert_awaited_once_with("saved")
            self.assertTrue(leases[0].closed)
            self.assertEqual({}, actors)
            self.assertEqual({}, runtime._game_loads)
            restored = await runtime.actor("saved")
            self.assertIs(actors["saved"], restored)
            self.assertIs(await runtime.actor("saved"), restored)
            self.assertEqual(2, len(leases))
            self.assertFalse(leases[1].closed)
            runtime.manager.remove.assert_awaited_once_with("saved")
            self.assertEqual({}, runtime._game_loads)


class GameDirectoryTrustTests(unittest.TestCase):
    def test_restart_warms_existing_game_trust_without_delaying_health_or_checking_manifests(self):
        snapshot = {"schema_version": 2, "capability_registry_fingerprint": "current"}
        provenance_started, allow_provenance, warm_finished = Event(), Event(), Event()
        waiting_requests = Barrier(3, timeout=5)

        def load_provenance():
            provenance_started.set()
            if not allow_provenance.wait(timeout=10):
                raise AssertionError("Health request did not complete while provenance was held")
            return snapshot

        def observe_warm(store):
            try:
                return warm_game_list_availability(store)
            finally:
                warm_finished.set()

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings = ServerSettings(card_db=DB_PATH, database=root / "server.sqlite3", game_root=root / "games",
                                      image_cache=root / "images", static_dir=root / "web")
            store = ServerStore(settings.database)
            guest, token = store.create_guest("Existing directory viewer")
            room, _ = store.create_room(guest["guest_id"], seed=5, player_count=2, visibility="public")
            game_id, now = "1" * 32, utc_now()
            record = settings.game_root / game_id
            record.mkdir(parents=True)
            manifest_path = record / "manifest.json"
            manifest = {"game_id": game_id, "schema_version": RECORD_SCHEMA_VERSION,
                        "engine_version": ENGINE_VERSION, "runtime_trust": snapshot}
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with store._connection(write=True) as connection:
                connection.execute("INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)",
                                   (game_id, room["room_id"], "paused", str(record), 1, now, now))
            authority = root / "authority.json"
            authority.write_text("current", encoding="utf-8")
            trust = _RuntimeTrustCache((authority,))
            get_trust = trust.get

            def observe_read():
                if provenance_started.is_set() and not allow_provenance.is_set():
                    waiting_requests.wait()
                return get_trust()

            app = create_app(settings)
            with patch.object(community_games, "_game_open_block", wraps=community_games._game_open_block) as check_manifest, patch(
                "server.community_games._GAME_OPEN_TRUST", trust,
            ), patch.object(
                trust, "get", side_effect=observe_read,
            ), patch(
                "server.app.warm_game_list_availability", side_effect=observe_warm,
            ), patch("quorune.record_trust.runtime_trust_provenance", side_effect=load_provenance) as load, TestClient(
                app, headers={"Authorization": f"Bearer {token}"},
            ) as client, ThreadPoolExecutor(2) as requests:
                try:
                    self.assertTrue(provenance_started.wait(timeout=5))
                    self.assertEqual("ok", client.get("/api/v1/health").json()["status"])
                    preview = client.get("/api/v1/public/games", params={"availability": "summary"})
                    self.assertEqual(200, preview.status_code)
                    self.assertEqual(game_id, preview.json()["games"][0]["game_id"])
                    check_manifest.assert_not_called()
                    public = requests.submit(client.get, "/api/v1/public/games")
                    recent = requests.submit(client.get, "/api/v1/me/games")
                    waiting_requests.wait()
                    self.assertFalse(public.done())
                    self.assertFalse(recent.done())
                finally:
                    allow_provenance.set()
                self.assertTrue(warm_finished.wait(timeout=5))

                verified = public.result(timeout=5).json()["games"][0]
                self.assertTrue(verified["can_rejoin"])
                self.assertNotIn("open_block", verified)
                recent_row = recent.result(timeout=5).json()["games"][0]
                self.assertEqual(game_id, recent_row["game_id"])
                self.assertNotIn("open_block", recent_row)
                self.assertEqual(1, load.call_count)

                manifest["runtime_trust"] = {**snapshot, "runtime_component_inventory": []}
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                incompatible = client.get("/api/v1/public/games").json()["games"][0]
                self.assertFalse(incompatible["can_rejoin"])
                self.assertEqual("game_rules_build_required", incompatible["open_block"])
                self.assertEqual(1, load.call_count)
            self.assertFalse(app.state.runtime._background)

    def test_empty_library_skips_warming_provenance(self):
        with tempfile.TemporaryDirectory() as temp:
            store = ServerStore(Path(temp) / "server.sqlite3")
            with patch("server.community_games._GAME_OPEN_TRUST.get") as get_trust:
                warm_game_list_availability(store)
            get_trust.assert_not_called()

    def test_failed_startup_warm_cannot_publish_trust_and_verified_read_retries(self):
        snapshot = {"schema_version": 2, "capability_registry_fingerprint": "current"}
        row = {"game_id": "2" * 32, "can_rejoin": True}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            authority = root / "authority.json"
            authority.write_text("current", encoding="utf-8")
            record = root / row["game_id"]
            record.mkdir()
            (record / "manifest.json").write_text(json.dumps({
                "game_id": row["game_id"], "schema_version": RECORD_SCHEMA_VERSION,
                "engine_version": ENGINE_VERSION, "runtime_trust": snapshot,
            }), encoding="utf-8")
            trust = _RuntimeTrustCache((authority,))
            with patch("server.community_games._GAME_OPEN_TRUST", trust), patch(
                "quorune.record_trust.runtime_trust_provenance", side_effect=[ValueError("startup failure"), snapshot],
            ) as load:
                store = MagicMock(spec=ServerStore)
                connection = store._connection.return_value.__enter__.return_value
                connection.execute.return_value.fetchone.return_value = (1,)
                warm_game_list_availability(store)
                self.assertIsNone(trust._snapshot)
                self.assertEqual([row], describe_game_open_status([row], root))
                self.assertEqual(2, load.call_count)

    def test_listings_share_trust_and_recheck_changed_authority_bytes(self):
        original = {"schema_version": 2, "capability_registry_fingerprint": "original"}
        revised = {**original, "capability_registry_fingerprint": "revised"}
        games = [{"game_id": str(index) * 32, "can_rejoin": True} for index in (1, 2)]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            authority = root / "authority.json"
            authority.write_bytes(b"original")
            for row in games:
                path = root / row["game_id"]
                path.mkdir()
                (path / "manifest.json").write_text(json.dumps({
                    "game_id": row["game_id"], "schema_version": RECORD_SCHEMA_VERSION,
                    "engine_version": ENGINE_VERSION, "runtime_trust": original,
                }), encoding="utf-8")
            trust = _RuntimeTrustCache((authority,))
            with patch("server.community_games._GAME_OPEN_TRUST", trust), patch(
                "quorune.record_trust.runtime_trust_provenance", side_effect=[original, revised, revised],
            ) as load:
                self.assertEqual(games, describe_game_open_status(games, root))
                self.assertEqual(games, describe_game_open_status(games, root))
                self.assertEqual(1, load.call_count)
                authority.write_bytes(b"modified")
                updated = describe_game_open_status(games, root)
                self.assertEqual([False, False], [row["can_rejoin"] for row in updated])
                self.assertTrue(all(row["open_block"] == "game_rules_build_required" for row in updated))
                self.assertEqual(2, load.call_count)
                with self.assertRaises(RecordRulesMismatch):
                    verify_record_build({"schema_version": RECORD_SCHEMA_VERSION, "engine_version": ENGINE_VERSION,
                                         "runtime_trust": original}, record_schema=RECORD_SCHEMA_VERSION,
                                        engine_version=ENGINE_VERSION)
                self.assertEqual(3, load.call_count)

    def test_warm_list_readers_share_a_snapshot_without_serializing_exact_hashes(self):
        snapshot = {"schema_version": 2}
        with tempfile.TemporaryDirectory() as temp:
            authority = Path(temp) / "authority.json"
            authority.write_bytes(b"current")
            trust = _RuntimeTrustCache((authority,))
            gate = Barrier(2, timeout=5)
            read_digests = trust._authority_digests

            def rendezvous():
                gate.wait()
                return read_digests()

            with patch("quorune.record_trust.runtime_trust_provenance", return_value=snapshot) as load:
                self.assertIs(snapshot, trust.get())
                with patch.object(trust, "_authority_digests", side_effect=rendezvous), ThreadPoolExecutor(2) as workers:
                    first, second = workers.submit(trust.get), workers.submit(trust.get)
                    self.assertIs(snapshot, first.result(timeout=8))
                    self.assertIs(snapshot, second.result(timeout=8))
                self.assertEqual(1, load.call_count)


class SpectatorDelayBufferTests(unittest.TestCase):
    def test_released_frames_keep_captured_log_redaction_and_restarts_wait(self):
        from fastapi import HTTPException

        buffer = SpectatorDelayBuffer(5)
        previous = {"id": 2, "summary": "A face-down card", "code": "zone.move"}
        buffer.capture(observed_at=10, wire={"packet": {"state": {"event": 2}}, "game": {"status": "active"}},
                       log_rows=[previous])
        previous["summary"] = "Never mutate the captured redaction"
        buffer.capture(observed_at=12, wire={"packet": {"state": {"event": 10}}, "game": {"status": "paused"}},
                       log_rows=[{"id": 2, "summary": "Later public identity"}, {"id": 10, "summary": "New event"}])
        self.assertIsNone(buffer.release(14.999))
        with self.assertRaises(HTTPException) as warming:
            buffer.event_page(14.999, after=0, limit=2, newest=True, before=None)
        self.assertEqual(425, warming.exception.status_code)
        self.assertEqual("active", buffer.release(15).wire["game"]["status"])
        self.assertEqual(["A face-down card"], [
            row["summary"] for row in buffer.event_page(16.999, after=0, limit=200, newest=True, before=None)["events"]
        ])
        self.assertEqual("paused", buffer.release(17).wire["game"]["status"])
        self.assertEqual([10, 2], [
            row["id"] for row in buffer.event_page(17, after=0, limit=200, newest=True, before=None)["events"]
        ])
        self.assertEqual(2, buffer.event_page(17, after=0, limit=10, newest=True, before=10)["next_before"])
        self.assertEqual(10, buffer.event_page(17, after=10, limit=10, newest=False, before=None)["next_after"])
        after_restart = SpectatorDelayBuffer(5)
        self.assertIsNone(after_restart.release(1_000))
        after_restart.capture(observed_at=1_000, wire={"packet": {"state": {"event": 20}}, "game": {"status": "paused"}},
                              log_rows=[])
        self.assertIsNone(after_restart.release(1_004.999))
        self.assertEqual(20, after_restart.release(1_005).wire["packet"]["state"]["event"])


class GameReconnectPresenceTests(unittest.TestCase):
    def test_grace_counts_streams_and_clears_on_return_expiry_or_deliberate_tab_leave(self):
        now_ms = 0
        scheduled: list[tuple[int, Callable[[], None], Event]] = []
        changes: list[str] = []

        def schedule(delay, callback):
            canceled = Event()
            scheduled.append((now_ms + round(delay * 1000), callback, canceled))
            return SimpleNamespace(cancel=canceled.set)

        def advance(milliseconds):
            nonlocal now_ms
            now_ms += milliseconds
            due = [entry for entry in scheduled if entry[0] <= now_ms]
            scheduled[:] = [entry for entry in scheduled if entry[0] > now_ms]
            for _, callback, canceled in due:
                if not canceled.is_set():
                    callback()

        player = HumanGameSeat("game", "guest", "B")
        presence = GameReconnectPresence(changes.append, schedule=schedule)
        first = presence.attach(player, "tab-1")
        second = presence.attach(player, "tab-2")
        presence.detach(first, unexpected=True)
        presence.detach(first, unexpected=True)
        self.assertEqual(set(), presence.reconnecting_occupants("game"))
        self.assertEqual([], changes)
        presence.detach(second, unexpected=True)
        self.assertEqual({player}, presence.reconnecting_occupants("game"))
        self.assertEqual(["game"], changes)
        advance(14_999)
        self.assertEqual({player}, presence.reconnecting_occupants("game"))
        advance(1)
        self.assertEqual(set(), presence.reconnecting_occupants("game"))
        self.assertEqual(["game", "game"], changes)

        old = presence.attach(player, "tab-2")
        presence.detach(old, unexpected=True)
        presence.attach(HumanGameSeat("other-game", "guest", "B"), "tab-2")
        self.assertEqual({player}, presence.reconnecting_occupants("game"))
        returned = presence.attach(player, "tab-3")
        self.assertEqual(set(), presence.reconnecting_occupants("game"))
        other_tab = presence.attach(player, "tab-4")
        presence.leave("game", "guest", "tab-3")
        presence.detach(returned, unexpected=True)
        self.assertEqual(set(), presence.reconnecting_occupants("game"))
        presence.detach(other_tab, unexpected=True)
        self.assertEqual({player}, presence.reconnecting_occupants("game"))
        presence.leave("game", "guest", "tab-3")
        self.assertEqual({player}, presence.reconnecting_occupants("game"))
        presence.leave("game", "guest", "tab-4")
        self.assertEqual(set(), presence.reconnecting_occupants("game"))
        final = presence.attach(player, "tab-4")
        presence.detach(final, unexpected=True)
        presence.close()
        self.assertEqual(set(), presence.reconnecting_occupants("game"))
        self.assertTrue(all(canceled.is_set() for _, _, canceled in scheduled))
        count = len(changes)
        advance(15_000)
        self.assertEqual(count, len(changes))


class ServerApplicationTests(unittest.TestCase):
    _DECK_REVIEW_CACHE: dict[tuple[str, str], tuple[dict, object]] = {}
    _DECK_REVIEW_CACHE_LOCK = Lock()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        static_dir = root / "browser"
        static_dir.mkdir()
        (static_dir / "index.html").write_text(
            "<!doctype html><title>Quorune test</title>",
            encoding="utf-8",
        )
        card_db = root / "cards.sqlite3"
        shutil.copy2(DB_PATH, card_db)
        self.settings = ServerSettings(
            card_db=card_db,
            database=root / "server.sqlite3",
            game_root=root / "games",
            card_snapshot_dir=root / "card-snapshots",
            static_dir=static_dir,
        )
        # Skip the background built-in duel lesson warmup in generic server
        # fixture startups; dedicated practice/lesson tests exercise it directly.
        self.enterContext(patch("server.app.prepare_first_duel", new_callable=AsyncMock))
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def test_browser_encoding_negotiation_keeps_originals_ranges_and_public_304s(self):
        import gzip
        from fastapi import FastAPI
        from server.app_catalog_routes import register_browser_shell
        from server.browser_compression import preferred_encoding

        root = self.settings.static_dir
        (root / "assets").mkdir(exist_ok=True)
        js = root / "assets" / "sample.js"
        shell = root / "index.html"
        js.write_bytes(b"let message = 'Hello world';\n" * 90)
        for path in (js, shell):
            if path == shell:
                path.write_bytes(path.read_bytes() + b" " * 2048)
            path.with_name(path.name + ".gz").write_bytes(gzip.compress(path.read_bytes()))
        app = FastAPI()
        register_browser_shell(app, static_dir=root, proxy_showcase_dir=None)
        with TestClient(app) as client:
            url = "/assets/sample.js"
            for endpoint, source in ((url, js), ("/tabletop", shell)):
                encoded = client.get(endpoint, headers={"Accept-Encoding": "br, gzip"})
                self.assertEqual(encoded.headers["content-encoding"], "gzip")
                self.assertEqual(encoded.content, source.read_bytes())
                self.assertIn("Accept-Encoding", encoded.headers["vary"])
                raw = client.get(endpoint, headers={"Accept-Encoding": "gzip;q=0, identity"})
                self.assertNotIn("content-encoding", raw.headers)
                self.assertEqual(raw.content, source.read_bytes())
                self.assertNotEqual(raw.headers["etag"], encoded.headers["etag"])
            compressed = client.get(url, headers={"Accept-Encoding": "gzip"})
            self.assertIn("javascript", compressed.headers["content-type"])
            cached = client.get(url, headers={"Accept-Encoding": "gzip", "If-None-Match": compressed.headers["etag"]})
            self.assertEqual(cached.status_code, 304)
            self.assertIn("Accept-Encoding", cached.headers["vary"])
            partial = client.get(url, headers={"Range": "bytes=0-5", "Accept-Encoding": "gzip"})
            self.assertEqual(partial.status_code, 206)
            self.assertEqual(partial.content, js.read_bytes()[:6])
            self.assertNotIn("content-encoding", partial.headers)
            self.assertEqual(client.get(url, headers={"Accept-Encoding": "identity;q=0, gzip;q=0"}).status_code, 406)
            js.write_bytes(b"updated")
            self.assertEqual(client.get(url, headers={"Accept-Encoding": "gzip"}).content, b"updated")
        for value, expected in (("gzip, br", "br"), ("gzip;q=.9, br;q=.2", "gzip"),
                                ("br;q=0, *;q=1", "gzip"), ("identity;q=1, gzip;q=0.4", "identity")):
            self.assertEqual(preferred_encoding({"accept-encoding": value}, ("gzip", "br")), expected)

    def test_discovery_files_are_static_and_only_bare_lobby_shell_is_indexable(self):
        self.assertNotIn("x-robots-tag", self.client.get("/").headers)
        for path in ("/tabletop", "/index.html", "/?invite=example", "/unknown"):
            response = self.client.get(path)
            self.assertEqual("noindex", response.headers["x-robots-tag"])
            self.assertIn("Quorune test", response.text)
        for name in ("robots.txt", "sitemap.xml", "llms.txt", "guide.html"):
            body = (Path(__file__).resolve().parents[1] / "web/public" / name).read_bytes()
            (self.settings.static_dir / name).write_bytes(body)
            response = self.client.get("/" + name)
            self.assertEqual(200, response.status_code)
            self.assertEqual(body, response.content)
            self.assertNotIn("x-robots-tag", response.headers)

    def test_emergency_hold_persists_and_prevents_resuming(self):
        game_id, tokens, _ = self.create_ready_game()
        runtime = self.client.app.state.runtime
        headers = self.auth(tokens[0])
        guest_id = runtime.store.authenticate(tokens[0])["guest_id"]
        path = "/api/v1/admin/site-controls"
        game = f"/api/v1/games/{game_id}"

        def switch(control, enabled):
            return self.client.put(path, headers=headers, json={"control": control, "enabled": enabled})

        self.assertEqual(403, switch("frozen", True).status_code)
        with runtime.store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", ("site", "Site",
                       '["admin.manage_roles","account.read","match.pause","match.resume"]'))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (guest_id, "site"))
        self.assertEqual(200, switch("closed", True).status_code)
        self.assertEqual(409, self.client.post("/api/v1/rooms", headers=headers, json={}).status_code)
        self.assertEqual("active", self.client.get(game, headers=headers).json()["game"]["status"])
        response = switch("frozen", True)
        self.assertEqual([], response.json()["failed"])
        self.restart_client()
        self.assertFalse(self.client.get(game, headers=headers).json()["game"]["can_resume"])
        for token in tokens[:2]:
            self.assertEqual(409, self.client.post(game + "/resume", headers=self.auth(token), json={}).status_code)
        self.assertEqual({"closed": True, "frozen": False}, switch("frozen", False).json()["controls"])
        self.assertEqual("paused", self.client.get(game, headers=headers).json()["game"]["status"])
        self.assertEqual(200, self.client.post(game + "/resume", headers=headers, json={}).status_code)
        self.assertEqual(200, switch("closed", False).status_code)

    def test_creation_rate_limits_expire(self):
        with patch("server.site_controls.time", return_value=1000):
            token, _ = self.guest("Host")
            for i in range(29):
                self.guest(f"Player {i}")
            limited = self.client.post("/api/v1/guests", json={"display_name": "Too soon"})
            self.assertEqual(429, limited.status_code)
            self.assertEqual("60", limited.headers["Retry-After"])
            for _ in range(8):
                self.assertEqual(201, self.client.post("/api/v1/rooms", headers=self.auth(token), json={}).status_code)
            self.assertEqual(429, self.client.post("/api/v1/rooms", headers=self.auth(token), json={}).status_code)
        self.guest("New player")
        self.assertEqual(201, self.client.post("/api/v1/rooms", headers=self.auth(token), json={}).status_code)

    def test_match_capacity_serializes_final_slot_and_warns_new_hosts(self):
        from concurrent.futures import ThreadPoolExecutor
        from server.store import StoreConflict

        token, _ = self.guest("Host")
        auth = self.auth(token)
        store = self.client.app.state.runtime.store
        host, _ = store.create_guest("Other host")
        rooms = []
        for i in range(21):
            with patch("server.site_controls.time", return_value=1000 + i * 10):
                rooms.append(store.create_room(host["guest_id"], seed=i)[0]["room_id"])
        writes = []

        def start(room):
            try:
                store.commit_started_game(
                    room, room, "fixture", 0, expected_roster=(("A", host["guest_id"], None, 0),),
                    save_record=lambda: writes.append(room),
                )
            except StoreConflict as exc:
                self.assertIn("20 match slots", str(exc))
                return False
            return True

        for room in rooms[:19]:
            self.assertTrue(start(room))
        store.update_game_state(rooms[0], 1, "paused")
        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual([False, True], sorted(workers.map(start, rooms[19:])))
        self.assertEqual(20, len(writes))
        waiting = next(room for room in rooms if room not in writes)
        with self.assertRaisesRegex(StoreConflict, "20 match slots"):
            store.start_spec(waiting, host["guest_id"])
        for visibility in ("invite", "public"):
            response = self.client.post("/api/v1/rooms", headers=auth, json={"visibility": visibility})
            self.assertEqual(409, response.status_code, response.text)
            self.assertIn("All 20 match slots", response.json()["detail"])
        store.update_game_state(rooms[1], 1, "complete")
        self.assertEqual(201, self.client.post("/api/v1/rooms", headers=auth, json={}).status_code)
        self.assertTrue(start(waiting))

    def test_match_limit_migrates_existing_site_controls_once(self):
        from server import site_controls

        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("""CREATE TABLE site_controls (singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                       closed INTEGER NOT NULL DEFAULT 0, frozen INTEGER NOT NULL DEFAULT 0)""")
            db.execute("INSERT INTO site_controls VALUES(1,1,1)")
            site_controls.initialize(db)
            self.assertEqual(20, site_controls.match_limit(db))
            db.execute("UPDATE site_controls SET match_limit=41")
            site_controls.initialize(db)
            self.assertEqual(41, site_controls.match_limit(db))
            self.assertEqual({"closed": True, "frozen": True}, site_controls.controls(db))
            for value in (0, -1, 1.5, "bad", None, 2147483648):
                with self.subTest(value=value), self.assertRaises(sqlite3.IntegrityError):
                    db.execute("UPDATE site_controls SET match_limit=?", (value,))

    def test_match_limit_requires_current_global_permissions_and_valid_integer(self):
        token, csrf = self.guest("Operator")
        headers = self.auth(token)
        store = self.client.app.state.runtime.store
        actor = store.authenticate(token)["guest_id"]
        endpoint = "/api/v1/admin/match-limit"
        dashboard = "/api/v1/admin/dashboard"
        body = {"match_limit": 35}
        self.assertEqual(403, self.client.put(endpoint, headers=headers, json=body).status_code)
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", ("limits", "Limits", "[]"))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (actor, "limits"))
        required = ["admin.manage_roles", "account.read", "match.pause", "match.resume"]

        def grant(permissions):
            with store._connection(write=True) as db:
                db.execute("UPDATE access_roles SET permissions_json=? WHERE role_id='limits'",
                           (json.dumps(permissions),))

        from server.permissions import effective_permissions

        # Reuse the same login as global grants change. A dashboard read
        # alone must never authorize either direction of a site-wide write.
        for pause, resume in ((False, False), (True, False), (False, True), (True, True), (False, False)):
            with self.subTest(pause=pause, resume=resume):
                grant(["admin.manage_roles", "account.read"]
                      + (["match.pause"] if pause else []) + (["match.resume"] if resume else []))
                with patch("server.user_admin.effective_permissions", wraps=effective_permissions) as lookup:
                    controls = self.client.get(dashboard, headers=headers).json()["controls"]
                    lookup.assert_called_once()
                    self.assertEqual(actor, lookup.call_args.args[2])
                self.assertIs(controls["can_pause_matches"], pause)
                self.assertIs(controls["can_resume_matches"], resume)
                self.assertIs(controls["can_edit_match_limit"], pause and resume)
                for control in ("closed", "frozen"):
                    for enabled in (True, False):
                        allowed = pause if enabled else resume
                        result = self.client.put("/api/v1/admin/site-controls", headers=headers,
                                                 json={"control": control, "enabled": enabled})
                        self.assertEqual(200 if allowed else 403, result.status_code)
                        if allowed:
                            controls[control] = enabled
                self.assertEqual(controls, self.client.get(dashboard, headers=headers).json()["controls"])

        for missing in required:
            with self.subTest(missing=missing):
                grant([key for key in required if key != missing])
                self.assertEqual(403, self.client.put(endpoint, headers=headers, json=body).status_code)
                if missing in ("admin.manage_roles", "account.read"):
                    denied = self.client.get(dashboard, headers=headers)
                    self.assertEqual(403, denied.status_code)
                    self.assertEqual(f"Permission required: {missing}", denied.json()["detail"])
                    self.assertNotIn("controls", denied.json())
                else:
                    controls = self.client.get(dashboard, headers=headers).json()["controls"]
                    self.assertFalse(controls["can_edit_match_limit"])
                    self.assertEqual(20, controls["match_limit"])
        grant(required)
        self.assertEqual(403, self.client.put(endpoint, json=body).status_code)
        for invalid in ({}, {**body, "frozen": False}, *(
            {"match_limit": value} for value in (True, False, 0, -3, 2.5, 3.0, "10", None, 2147483648)
        )):
            with self.subTest(invalid=invalid):
                self.assertEqual(422, self.client.put(endpoint, headers=headers, json=invalid).status_code)
        self.assertEqual(20, self.client.get(dashboard, headers=headers).json()["controls"]["match_limit"])
        saved = self.client.put(endpoint, headers={"X-CSRF-Token": csrf}, json=body)
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertEqual(body, saved.json())
        self.restart_client()
        controls = self.client.get(dashboard, headers=headers).json()["controls"]
        self.assertTrue(controls["can_edit_match_limit"])
        self.assertEqual(35, controls["match_limit"])
        self.assertEqual(0, controls["slots_used"])
        grant(required[:-1])
        self.assertEqual(403, self.client.put(endpoint, headers=headers, json={"match_limit": 1}).status_code)
        self.assertEqual(35, self.client.get(dashboard, headers=headers).json()["controls"]["match_limit"])

    def test_legacy_managed_store_keeps_default_capacity_until_upgrade(self):
        token, _ = self.guest("Operator")
        headers = self.auth(token)
        store = self.client.app.state.runtime.store
        actor = store.authenticate(token)["guest_id"]
        # Model a managed worker opening a store without running initialization.
        with store._connection(write=True) as db:
            db.execute("ALTER TABLE site_controls DROP COLUMN match_limit")
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", ("limits", "Limits",
                       '["admin.manage_roles","account.read","match.pause","match.resume"]'))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (actor, "limits"))
        state = self.client.get("/api/v1/admin/dashboard", headers=headers).json()["controls"]
        self.assertTrue(state["match_limit_upgrade_required"])
        self.assertTrue(state["can_pause_matches"])
        self.assertTrue(state["can_resume_matches"])
        self.assertFalse(state["can_edit_match_limit"])
        self.assertEqual(20, state["match_limit"])
        self.assertEqual(201, self.client.post("/api/v1/rooms", headers=headers, json={}).status_code)
        result = self.client.put("/api/v1/admin/match-limit", headers=headers, json={"match_limit": 10})
        self.assertEqual(409, result.status_code)
        with store._connection() as db:
            self.assertNotIn("match_limit", [row[1] for row in db.execute("PRAGMA table_info(site_controls)")])
        self.restart_client()
        self.assertEqual(200, self.client.put("/api/v1/admin/match-limit", headers=headers,
                                              json={"match_limit": 10}).status_code)

    def test_match_limit_changes_apply_to_new_admissions_only(self):
        from server.store import StoreConflict

        token, _ = self.guest("Host")
        headers = self.auth(token)
        store = self.client.app.state.runtime.store
        host = store.authenticate(token)["guest_id"]
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", ("limits", "Limits",
                       '["admin.manage_roles","account.read","match.pause","match.resume"]'))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (host, "limits"))

        def save(value):
            result = self.client.put("/api/v1/admin/match-limit", headers=headers, json={"match_limit": value})
            self.assertEqual(200, result.status_code, result.text)
            self.assertEqual(value, result.json()["match_limit"])

        def controls():
            return self.client.get("/api/v1/admin/dashboard", headers=headers).json()["controls"]

        first, second, waiting = [store.create_room(host, seed=i)[0]["room_id"] for i in range(3)]
        writes = []

        def start(room):
            store.commit_started_game(room, room, "fixture", 0, expected_roster=(("A", host, None, 0),),
                                      save_record=lambda: writes.append(room))

        start(first)
        start(second)
        store.update_game_state(first, 1, "paused")
        save(1)
        self.assertEqual(2, controls()["slots_used"])
        with store._connection() as db:
            self.assertEqual({first: "paused", second: "active"}, dict(db.execute("SELECT game_id,status FROM games")))
        with self.assertRaisesRegex(StoreConflict, "only match slot"):
            store.start_spec(waiting, host)
        with self.assertRaisesRegex(StoreConflict, "only match slot"):
            start(waiting)
        self.assertEqual([first, second], writes)
        store.update_game_state(second, 1, "complete")
        self.assertEqual(409, self.client.post("/api/v1/rooms", headers=headers, json={}).status_code)
        save(2)
        self.assertEqual(201, self.client.post("/api/v1/rooms", headers=headers, json={}).status_code)
        start(waiting)
        response = self.client.post("/api/v1/rooms", headers=headers, json={})
        self.assertEqual(409, response.status_code)
        self.assertIn("All 2 match slots", response.json()["detail"])
        with store._connection(write=True) as db:
            db.execute("UPDATE site_controls SET closed=1, frozen=1")
        save(25)
        self.assertEqual({"closed": True, "frozen": True, "match_limit": 25, "slots_used": 2,
                          "can_pause_matches": True, "can_resume_matches": True, "can_edit_match_limit": True}, controls())
        self.assertEqual(409, self.client.post("/api/v1/rooms", headers=headers, json={}).status_code)

    def restart_client(self) -> None:
        self.client.__exit__(None, None, None)
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()

    def guest(self, name: str) -> tuple[str, str]:
        response = self.client.post(
            "/api/v1/guests", json={"display_name": name}
        )
        self.assertEqual(201, response.status_code, response.text)
        return response.json()["access_token"], response.json()["csrf_token"]

    @staticmethod
    def auth(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def set_existing_cookie(self, name: str, value: str) -> None:
        cookies = [cookie for cookie in self.client.cookies.jar if cookie.name == name]
        self.assertEqual(1, len(cookies), "Expected one server-issued cookie scope")
        cookie = cookies[0]
        self.client.cookies.set(name, value, domain=cookie.domain, path=cookie.path)

    def test_removed_club_routes_are_unavailable(self):
        token, _ = self.guest("Club route check")
        headers = self.auth(token)
        self.assertEqual(404, self.client.get("/api/v1/me/clubs", headers=headers).status_code)
        self.assertIn(self.client.post("/api/v1/clubs", headers=headers, json={"name": "Old club"}).status_code, (404, 405))
        self.assertIn(
            self.client.post("/api/v1/club-invites/accept", headers=headers, json={"code": "old"}).status_code,
            (404, 405),
        )

    def test_discord_is_optional_and_uses_single_use_browser_bound_reattachment(self):
        from dataclasses import replace
        from urllib.parse import parse_qs, urlsplit

        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings

        provider = "/api/v1/auth/discord"
        prefs = "/api/v1/me/table-preferences"
        disabled = self.client.get("/api/v1/auth/providers")
        self.assertEqual({"discord": False}, disabled.json())
        self.assertEqual("no-store", disabled.headers["Cache-Control"])
        self.assertEqual(404, self.client.post(provider + "/start", json={}).status_code)

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        configured = self.client.get("/api/v1/auth/providers")
        self.assertEqual({"discord": True}, configured.json())
        self.assertEqual("no-store", configured.headers["Cache-Control"])
        first = {"Origin": "http://localhost", "X-Commander-Tab": "1" * 32}
        second = {"Origin": "http://localhost", "X-Commander-Tab": "2" * 32}
        guest = self.client.post("/api/v1/guests", headers=first, json={"display_name": "Linked pilot"}).json()
        original_id = guest["guest"]["guest_id"]
        csrf = {"X-CSRF-Token": guest["csrf_token"]}
        self.assertEqual(200, self.client.patch(prefs, headers={**first, **csrf}, json={
            "guest_id": original_id, "preferences": {"handWidth": 46},
        }).status_code)
        self.assertEqual(403, self.client.post(provider + "/start", headers=first, json={"link_current": True}).status_code)
        self.assertEqual(403, self.client.post(provider + "/start",
            headers={**first, "Origin": "https://external.test"}, json={}).status_code)

        def start(headers, body):
            response = self.client.post(provider + "/start", headers=headers, json=body)
            self.assertEqual(200, response.status_code, response.text)
            url = urlsplit(response.json()["authorization_url"])
            self.assertEqual(("https", "discord.com", "/oauth2/authorize"), (url.scheme, url.netloc, url.path))
            fields = parse_qs(url.query)
            self.assertEqual(["identify"], fields["scope"])
            self.assertEqual(["S256"], fields["code_challenge_method"])
            self.assertNotIn("configured-test-placeholder", url.query)
            self.assertIn("HttpOnly", response.headers["set-cookie"])
            return fields["state"][0]

        first_state = start({**first, **csrf}, {"link_current": True})
        with patch("server.account_routes.exchange_discord_identity",
                   return_value=DiscordIdentity("123456789012345678", "Discord nickname")) as exchange:
            malformed = self.client.get(provider + "/callback",
                params={"code": "fake-code", "state": "é" * len(first_state)}, follow_redirects=False)
            self.assertEqual(422, malformed.status_code)
            self.assertEqual("no-store", malformed.headers["Cache-Control"])
            self.assertEqual("no-referrer", malformed.headers["Referrer-Policy"])
            self.assertNotIn("fake-code", malformed.text)
            mismatch = self.client.get(provider + "/callback",
                params={"code": "fake-code", "state": "x" * len(first_state)}, follow_redirects=False)
            self.assertEqual(400, mismatch.status_code)
            self.assertEqual("no-store", mismatch.headers["Cache-Control"])
            self.assertEqual("no-referrer", mismatch.headers["Referrer-Policy"])
            for issuer in ([("iss", "https://issuer.invalid")], [("iss", "https://discord.com")] * 2):
                invalid_issuer = self.client.get(provider + "/callback", follow_redirects=False,
                    params=[("code", "fake-code"), ("state", first_state), *issuer])
                self.assertEqual(422, invalid_issuer.status_code)
                self.assertNotIn("set-cookie", invalid_issuer.headers)
                self.assertNotIn("fake-code", invalid_issuer.text)
            exchange.assert_not_called()
            linked = self.client.get(provider + "/callback",
                params={"code": "fake-code", "state": first_state, "iss": "https://discord.com"}, follow_redirects=False)
            self.assertEqual(303, linked.status_code, linked.text)
            self.assertEqual("/", linked.headers["location"])
            self.assertEqual(original_id, self.client.get("/api/v1/me", headers=first).json()["guest"]["guest_id"])
            repeated = self.client.get(provider + "/callback",
                params={"code": "fake-code", "state": first_state}, follow_redirects=False)
            self.assertEqual(400, repeated.status_code)
            self.assertEqual("no-store", repeated.headers["Cache-Control"])
            self.assertEqual("no-referrer", repeated.headers["Referrer-Policy"])
            self.assertEqual(1, exchange.call_count)

            second_state = start(second, {})
            signed_in = self.client.get(provider + "/callback",
                params={"code": "new-fake-code", "state": second_state}, follow_redirects=False)
            self.assertEqual(303, signed_in.status_code, signed_in.text)
            self.assertEqual(original_id, self.client.get("/api/v1/me", headers=second).json()["guest"]["guest_id"])
            self.assertEqual({"handWidth": 46}, self.client.get(prefs, headers=second).json()["preferences"])
            self.assertEqual(original_id, self.client.get("/api/v1/me", headers=first).json()["guest"]["guest_id"])
            self.assertEqual(2, exchange.call_count)

    def test_discord_link_uses_the_selected_browser_player_without_accepting_an_alternate_bearer(self):
        from dataclasses import replace
        from urllib.parse import parse_qs, urlsplit

        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        tab = {"Origin": "http://localhost", "X-Commander-Tab": "a" * 32}
        first = self.client.post("/api/v1/guests", headers=tab, json={"display_name": "Same name"}).json()["guest"]
        other = self.client.post("/api/v1/guests", json={"display_name": "Same name"}).json()
        self.assertNotEqual(first["guest_id"], other["guest"]["guest_id"])
        headers = {**tab, "X-CSRF-Token": other["csrf_token"]}
        start = "/api/v1/auth/discord/start"
        callback = "/api/v1/auth/discord/callback"
        body = {"link_current": True}
        denied = self.client.post(start, json=body, headers={**headers, **self.auth(other["access_token"])})
        self.assertEqual(403, denied.status_code)
        self.assertNotIn("set-cookie", denied.headers)
        missing = self.client.post(start, json=body, headers={**headers, "X-Commander-Tab": "b" * 32})
        self.assertEqual(401, missing.status_code)
        self.assertEqual(401, self.client.get("/api/v1/me", headers=self.auth(first["guest_id"])).status_code)
        accepted = self.client.post(start, json=body, headers=headers)
        self.assertEqual(200, accepted.status_code)
        state = parse_qs(urlsplit(accepted.json()["authorization_url"]).query)["state"][0]
        with patch("server.account_routes.exchange_discord_identity",
                   return_value=DiscordIdentity("9007199254740992", "Same name")) as exchange:
            linked = self.client.get(callback, params={"state": state, "code": "fixture"}, follow_redirects=False)
            self.assertEqual(303, linked.status_code)
        exchange.assert_called_once()
        current = self.client.get("/api/v1/me", headers=tab).json()["guest"]
        self.assertEqual((first["guest_id"], True), (current["guest_id"], current["discord_linked"]))
        still_guest = self.client.get("/api/v1/me", headers=self.auth(other["access_token"])).json()["guest"]
        self.assertEqual((other["guest"]["guest_id"], False), (still_guest["guest_id"], still_guest["discord_linked"]))

    def test_guest_creation_and_signout_cancel_only_their_tabs_pending_discord_attempt(self):
        from dataclasses import replace
        from urllib.parse import parse_qs, urlsplit

        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        first = {"Origin": "http://localhost", "X-Commander-Tab": "a" * 32}
        second = {**first, "X-Commander-Tab": "b" * 32}
        provider = "/api/v1/auth/discord"

        def start(tab):
            result = self.client.post(provider + "/start", headers=tab, json={})
            self.assertEqual(200, result.status_code)
            return parse_qs(urlsplit(result.json()["authorization_url"]).query)["state"][0]

        def callback(state):
            return self.client.get(provider + "/callback", params={"state": state, "code": "fixture"},
                                   follow_redirects=False)

        replaced = start(first)
        independent = start(second)
        guest = self.client.post("/api/v1/guests", headers=first, json={"display_name": "Fresh guest"}).json()
        identity = DiscordIdentity("9007199254740992", "Fixture account")
        with patch("server.account_routes.exchange_discord_identity", return_value=identity) as exchange:
            old = callback(replaced)
            self.assertEqual(400, old.status_code)
            self.assertNotIn("set-cookie", old.headers)
            after_guest_creation = start(first)
            logout = self.client.post("/api/v1/auth/logout", headers={**first, "X-CSRF-Token": guest["csrf_token"]})
            self.assertEqual({"signed_out": True}, logout.json())
            old = callback(after_guest_creation)
            self.assertEqual(400, old.status_code)
            self.assertNotIn("set-cookie", old.headers)
            exchange.assert_not_called()
            self.assertEqual(303, callback(independent).status_code)
            self.assertEqual(400, callback(independent).status_code)
        exchange.assert_called_once()
        self.assertEqual(401, self.client.get("/api/v1/me", headers=first).status_code)
        self.assertTrue(self.client.get("/api/v1/me", headers=second).json()["guest"]["discord_linked"])

    def test_discord_logout_preserves_decks_across_sessions_and_restart(self):
        from dataclasses import replace
        from urllib.parse import parse_qs, urlsplit

        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        lobby = {"Origin": "http://localhost", "X-Commander-Tab": "3" * 32}
        device = {**lobby, "X-Commander-Tab": "4" * 32}
        rival = {**lobby, "X-Commander-Tab": "5" * 32}
        library = "/api/v1/me/decks"
        provider = "/api/v1/auth/discord"
        logout = "/api/v1/auth/logout"
        same_name = "Fixture player"
        identities = {
            "first-owner": DiscordIdentity("9007199254740992", same_name),
            "second-owner": DiscordIdentity("9007199254740993", same_name),
        }
        deck = {
            "name": "Account continuity deck",
            "entries": [
                {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander"},
                {"name": "Mountain", "quantity": 99, "board": "mainboard"},
            ],
        }

        def mutation_headers(client, tab):
            return {**tab, "X-CSRF-Token": client.cookies[CSRF_COOKIE_NAME]}

        def sign_in(client, tab, identity, *, link=False):
            headers = mutation_headers(client, tab) if link else tab
            start = client.post(provider + "/start", headers=headers, json={"link_current": link})
            self.assertEqual(200, start.status_code, start.text)
            state = parse_qs(urlsplit(start.json()["authorization_url"]).query)["state"][0]
            with patch("server.account_routes.exchange_discord_identity", return_value=identities[identity]):
                return client.get(provider + "/callback",
                                  params={"code": "test-authorization-code", "state": state},
                                  follow_redirects=False)

        guest = self.client.post("/api/v1/guests", headers=lobby, json={"display_name": same_name}).json()["guest"]
        owner_cookie = f"{COOKIE_NAME}_tab_{lobby['X-Commander-Tab']}"
        original_token = self.client.cookies[owner_cookie]
        self.assertFalse(self.client.get("/api/v1/me", headers=lobby).json()["guest"]["discord_linked"])
        original = self.client.post(library + "/draft", headers=mutation_headers(self.client, lobby), json=deck)
        self.assertEqual(200, original.status_code, original.text)
        deck_id = original.json()["deck"]["id"]
        self.assertEqual(303, sign_in(self.client, lobby, "first-owner", link=True).status_code)
        signed_in = self.client.get("/api/v1/me", headers=lobby).json()["guest"]
        self.assertTrue(signed_in["discord_linked"])
        self.assertEqual(guest["guest_id"], signed_in["guest_id"])
        signed_out_token = self.client.cookies[owner_cookie]
        self.assertNotEqual(original_token, signed_out_token)
        self.assertEqual(401, self.client.get(library, headers=self.auth(original_token)).status_code)

        other_device = TestClient(self.client.app)
        self.addCleanup(other_device.close)
        self.assertEqual(303, sign_in(other_device, device, "first-owner").status_code)
        self.assertEqual([deck_id], [row["id"] for row in other_device.get(library, headers=device).json()["decks"]])
        self.assertEqual(303, sign_in(other_device, rival, "second-owner").status_code)
        other_account = other_device.get("/api/v1/me", headers=rival).json()["guest"]
        self.assertNotEqual(signed_in["guest_id"], other_account["guest_id"])
        self.assertEqual([], other_device.get(library, headers=rival).json()["decks"])
        self.assertEqual(404, other_device.get(f"{library}/{deck_id}", headers=rival).status_code)
        rival_mutations = mutation_headers(other_device, rival)
        self.assertEqual(404, other_device.delete(f"{library}/{deck_id}", headers=rival_mutations).status_code)
        self.assertEqual(404, other_device.post(library + "/draft", headers=rival_mutations, json={
            **deck, "name": "Foreign revision", "previous_id": deck_id,
        }).status_code)
        self.assertEqual(409, sign_in(other_device, rival, "first-owner", link=True).status_code)
        self.assertEqual(other_account["guest_id"], other_device.get("/api/v1/me", headers=rival).json()["guest"]["guest_id"])

        self.assertEqual(403, self.client.post(logout, headers=lobby).status_code)
        response = self.client.post(logout, headers=mutation_headers(self.client, lobby))
        self.assertEqual({"signed_out": True}, response.json())
        self.assertEqual("no-store", response.headers["cache-control"])
        self.assertNotIn(owner_cookie, self.client.cookies)
        self.assertEqual(401, self.client.get(library, headers=lobby).status_code)
        self.assertEqual(401, self.client.get(library, headers=self.auth(signed_out_token)).status_code)
        self.assertEqual(200, other_device.get(f"{library}/{deck_id}", headers=device).status_code)

        self.restart_client()
        self.assertEqual(401, self.client.get(library, headers=self.auth(signed_out_token)).status_code)
        self.assertEqual(303, sign_in(self.client, lobby, "first-owner").status_code)
        self.assertNotEqual(signed_out_token, self.client.cookies[owner_cookie])
        self.assertEqual(signed_in["guest_id"], self.client.get("/api/v1/me", headers=lobby).json()["guest"]["guest_id"])
        self.assertEqual(200, self.client.get(f"{library}/{deck_id}", headers=lobby).status_code)

    def test_discord_remembers_a_linked_browser_session_without_crossing_existing_tabs(self):
        from dataclasses import replace
        from http.cookies import SimpleCookie
        from urllib.parse import parse_qs, urlsplit

        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings
        from server.request_auth import _COOKIE_SUFFIX

        origin = "https://nullpriority.test"
        self.settings = replace(self.settings, secure_cookies=True, discord_oauth=DiscordOAuthSettings.from_environment({
            "QUORUNE_DISCORD_CLIENT_ID": "198765432109876543",
            "QUORUNE_DISCORD_CALLBACK": origin + "/api/v1/auth/discord/callback",
            "QUORUNE_DISCORD_TOKEN_AUTH": "pkce",
        }))
        self.restart_client()
        browser = TestClient(self.client.app, base_url=origin)
        independent = TestClient(self.client.app, base_url=origin)
        self.addCleanup(browser.close)
        self.addCleanup(independent.close)
        owner = {"X-Commander-Tab": "a" * 32, "Sec-Fetch-Site": "same-origin"}
        guest_tab = {**owner, "X-Commander-Tab": "b" * 32}
        returning = {**owner, "X-Commander-Tab": "c" * 32}
        newer_tab = {**owner, "X-Commander-Tab": "d" * 32}
        remembered = "__Host-commander_discord_session" + _COOKIE_SUFFIX

        guest = browser.post("/api/v1/guests", headers=guest_tab, json={"display_name": "Independent guest tab"})
        self.assertEqual(201, guest.status_code, guest.text)
        attempt = browser.post("/api/v1/auth/discord/start", headers={**owner, "Origin": origin}, json={})
        self.assertEqual(200, attempt.status_code, attempt.text)
        state = parse_qs(urlsplit(attempt.json()["authorization_url"]).query)["state"][0]
        with patch("server.account_routes.exchange_discord_identity", return_value=DiscordIdentity("9007199254740993", "Returning owner")) as exchange:
            callback = browser.get("/api/v1/auth/discord/callback", params={"code": "fixture-code", "state": state}, follow_redirects=False)
            self.assertEqual(303, callback.status_code, callback.text)
            cookie = SimpleCookie("; ".join(callback.headers.get_list("set-cookie")))[remembered]
            self.assertTrue(cookie["httponly"] and cookie["secure"])
            self.assertEqual(("strict", "", "/", "604800"), (
                cookie["samesite"], cookie["domain"], cookie["path"], cookie["max-age"],
            ))

            # A live tab from before the upgrade can enroll its existing credential.
            browser.cookies.delete(remembered)
            linked = browser.get("/api/v1/me", headers=owner).json()["guest"]
            self.assertTrue(linked["discord_linked"])
            self.assertIn(remembered, browser.cookies)
            with self.subTest("remembered credentials stay confined to same-origin boot"):
                self.assertEqual(401, browser.get("/api/v1/me/decks", headers=returning).status_code)
                self.assertEqual(401, browser.get("/api/v1/me", headers={**returning, "Sec-Fetch-Site": "same-site"}).status_code)
                self.assertEqual(401, browser.get("/api/v1/me", headers={**returning, "Origin": "https://elsewhere.test"}).status_code)
                self.assertEqual(401, independent.get("/api/v1/me", headers=returning).status_code)

            restored = browser.get("/api/v1/me", headers=returning)
            self.assertEqual(200, restored.status_code, restored.text)
            self.assertEqual(linked, restored.json()["guest"])
            self.assertEqual("no-store", restored.headers["Cache-Control"])
            self.assertEqual(200, browser.get("/api/v1/me/decks", headers=returning).status_code)
            self.assertEqual(guest.json()["guest"]["guest_id"], browser.get("/api/v1/me", headers=guest_tab).json()["guest"]["guest_id"])
            exchange.assert_called_once()

        def sign_out(tab):
            return browser.post("/api/v1/auth/logout", headers={**tab, "X-CSRF-Token": browser.cookies[CSRF_COOKIE_NAME]})

        self.assertEqual(200, sign_out(guest_tab).status_code)
        self.assertEqual(401, browser.get("/api/v1/me", headers=guest_tab).status_code)
        self.assertEqual(linked, browser.get("/api/v1/me", headers=returning).json()["guest"])
        self.assertEqual(200, sign_out(returning).status_code)
        self.assertNotIn(remembered, browser.cookies)
        for tab in (owner, returning, newer_tab):
            self.assertEqual(401, browser.get("/api/v1/me", headers=tab).status_code)

    def test_logout_revokes_only_the_presented_guest_credential(self):
        first = {"X-Commander-Tab": "6" * 32}
        second = {"X-Commander-Tab": "7" * 32}
        self.assertEqual(201, self.client.post("/api/v1/guests", headers=first,
                                               json={"display_name": "First guest"}).status_code)
        first_cookie = f"{COOKIE_NAME}_tab_{first['X-Commander-Tab']}"
        first_token = self.client.cookies[first_cookie]
        self.assertEqual(201, self.client.post("/api/v1/guests", headers=second,
                                               json={"display_name": "Second guest"}).status_code)
        second_token = self.client.cookies[COOKIE_NAME]
        endpoint = "/api/v1/auth/logout"
        self.assertEqual(200, self.client.post(endpoint, headers={
            **first, "X-CSRF-Token": self.client.cookies[CSRF_COOKIE_NAME],
        }).status_code)
        self.assertNotIn(first_cookie, self.client.cookies)
        self.assertEqual(second_token, self.client.cookies[COOKIE_NAME])
        self.assertEqual(401, self.client.get("/api/v1/me", headers=self.auth(first_token)).status_code)
        self.assertEqual("Second guest", self.client.get("/api/v1/me", headers=second).json()["guest"]["display_name"])
        self.assertEqual(200, self.client.post(endpoint, headers=self.auth(first_token)).status_code)
        self.assertEqual(200, self.client.get("/api/v1/me", headers=second).status_code)

    def test_discord_identity_keeps_a_migrated_deck_owner(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.persistence import SQLITE_SCHEMA
        from server.discord_auth import DiscordIdentity
        from server.store import ServerStore, StoreForbidden, token_hash

        legacy = Path(self.temp.name) / "legacy-deck-owner.sqlite3"
        owner, token = "legacy-player", "legacy-test-credential"
        stamp, expiry = "2020-01-01T00:00:00+00:00", "2099-01-01T00:00:00+00:00"
        deck = DeckDefinition("Migrated draft", [DeckEntry("Mountain", 1)], [])
        with closing(sqlite3.connect(legacy)) as connection, connection:
            connection.executescript(SQLITE_SCHEMA)
            connection.execute("INSERT INTO server_schema_migrations(version) VALUES (1)")
            connection.execute(
                "INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (owner, token_hash(token), "Legacy player", stamp, expiry),
            )
            connection.execute(
                "INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint, definition_json, "
                "preflight_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("legacy-draft", owner, deck.name, "legacy-fingerprint", json.dumps(deck.to_dict()), "{}", stamp),
            )
        store = ServerStore(legacy)
        identity = DiscordIdentity("9007199254740992", "Fixture player")
        state, _ = store.create_discord_attempt(tab_id="a" * 32, link_credential=token)
        linked = store.discord_guest(identity, attempt=store.consume_discord_attempt(state))
        self.assertEqual(owner, store.authenticate(linked)["guest_id"])
        # A stale imported primary credential never becomes a sign-in path
        # for a linked profile, even if its stored expiry was not rotated.
        with store._connection(write=True) as connection:
            connection.execute("UPDATE guest_sessions SET token_hash = ?, expires_at = ? WHERE guest_id = ?",
                               (token_hash(token), expiry, owner))
        with self.assertRaises(StoreForbidden):
            store.authenticate(token)
        store.revoke_session(linked)
        reopened = ServerStore(legacy)
        state, _ = reopened.create_discord_attempt(tab_id="a" * 32, link_credential=None)
        fresh = reopened.discord_guest(identity, attempt=reopened.consume_discord_attempt(state))
        self.assertEqual(owner, reopened.authenticate(fresh)["guest_id"])
        self.assertEqual(deck.to_dict(), reopened.saved_deck(owner, "legacy-draft").to_dict())
        with closing(sqlite3.connect(legacy)) as connection:
            self.assertEqual(("text", owner), connection.execute(
                "SELECT typeof(provider_id), guest_id FROM guest_discord_identities WHERE provider_id = ?",
                (identity.provider_id,),
            ).fetchone())

    def test_discord_link_requires_the_initial_credential_to_survive_provider_exchange(self):
        from dataclasses import replace
        from urllib.parse import parse_qs, urlsplit

        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        start_path = "/api/v1/auth/discord/start"
        callback = "/api/v1/auth/discord/callback"
        tab = "a" * 32
        headers = {"Origin": "http://localhost", "X-Commander-Tab": tab}
        guest = self.client.post("/api/v1/guests", headers=headers, json={"display_name": "Fixture guest"}).json()
        headers = {**headers, "X-CSRF-Token": guest["csrf_token"]}
        original_token = self.client.cookies[f"{COOKIE_NAME}_tab_{tab}"]
        start = self.client.post(start_path, headers=headers, json={"link_current": True})
        state = parse_qs(urlsplit(start.json()["authorization_url"]).query)["state"][0]
        store = self.client.app.state.runtime.store
        identity = DiscordIdentity("9007199254740992", "Fixture account")

        def exchange(*args, **kwargs):
            store.revoke_session(original_token)
            return identity

        with patch("server.account_routes.exchange_discord_identity", side_effect=exchange):
            rejected = self.client.get(callback, params={"code": "fixture-code", "state": state}, follow_redirects=False)
        self.assertEqual(403, rejected.status_code)
        self.assertIn("session that started Discord linking is unavailable", rejected.json()["detail"])
        self.assertEqual("no-store", rejected.headers["Cache-Control"])
        self.assertEqual("no-referrer", rejected.headers["Referrer-Policy"])
        self.assertNotIn("set-cookie", rejected.headers)
        self.assertFalse(store.discord_linked(guest["guest"]["guest_id"]))
        self.assertEqual(401, self.client.get("/api/v1/me", headers=headers).status_code)

    def test_discord_link_proof_migration_retires_only_unverifiable_link_attempts(self):
        from server.store import ServerStore, StoreForbidden, token_hash

        legacy = Path(self.temp.name) / "legacy-discord-attempts.sqlite3"
        store = ServerStore(legacy)
        guest, token = store.create_guest("Existing guest")
        expires_at = "2099-01-01T00:00:00+00:00"
        with closing(sqlite3.connect(legacy)) as connection, connection:
            connection.execute("ALTER TABLE discord_oauth_attempts DROP COLUMN link_credential_hash")
            connection.execute("DELETE FROM server_schema_migrations WHERE version = 7")
            connection.executemany(
                "INSERT INTO discord_oauth_attempts(state_hash, verifier, tab_id, link_guest_id, expires_at) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (token_hash("old-link"), "fixture-verifier", "a" * 32, guest["guest_id"], expires_at),
                    (token_hash("old-signin"), "fixture-verifier", "b" * 32, None, expires_at),
                ],
            )
        migrated = ServerStore(legacy)
        self.assertEqual(guest["guest_id"], migrated.authenticate(token)["guest_id"])
        with self.assertRaisesRegex(StoreForbidden, "expired"):
            migrated.consume_discord_attempt("old-link")
        self.assertIsNone(migrated.consume_discord_attempt("old-signin").link_guest_id)
        state, _ = migrated.create_discord_attempt(tab_id="a" * 32, link_credential=token)
        resumed = ServerStore(legacy).consume_discord_attempt(state)
        self.assertEqual(guest["guest_id"], resumed.link_guest_id)
        self.assertEqual(token_hash(token), resumed.link_credential_hash)

    def test_discord_callback_browser_recovery_is_local_and_consumes_attempts(self):
        from dataclasses import replace
        from urllib.parse import parse_qs, urlsplit

        from server.discord_auth import DiscordOAuthFailure, DiscordOAuthSettings

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        provider = "/api/v1/auth/discord"
        browser = {"Accept": "text/html,application/xhtml+xml"}
        tab = {"Origin": "http://localhost", "X-Commander-Tab": "a" * 32}

        def start():
            response = self.client.post(provider + "/start", headers=tab, json={})
            self.assertEqual(200, response.status_code, response.text)
            return parse_qs(urlsplit(response.json()["authorization_url"]).query)["state"][0]

        def callback(params, result):
            response = self.client.get(provider + "/callback", params=params, headers=browser, follow_redirects=False)
            self.assertEqual(303, response.status_code)
            self.assertEqual(f"/?discord_error={result}", response.headers["Location"])
            self.assertEqual("no-store", response.headers["Cache-Control"])
            self.assertEqual("no-referrer", response.headers["Referrer-Policy"])
            self.assertNotIn("set-cookie", response.headers)

        state = start()
        with patch("server.account_routes.exchange_discord_identity") as exchange:
            callback({"error": "access_denied", "state": state, "error_description": "Fixture denial"}, "canceled")
            callback({"code": "fixture-code", "state": state}, "expired")
            exchange.assert_not_called()
        state = start()
        with patch("server.account_routes.exchange_discord_identity",
                   side_effect=DiscordOAuthFailure("Discord sign-in could not be verified")):
            callback({"code": "fixture-code", "state": state}, "provider")
        api_result = self.client.get(provider + "/callback", params={"code": "fixture-code", "state": state})
        self.assertEqual(400, api_result.status_code)
        self.assertEqual({"detail": "Discord sign-in expired. Try again."}, api_result.json())
        callback({"state": "invalid-state"}, "invalid")

    def test_discord_keeps_two_tab_attempts_and_replaces_only_the_restarted_tab(self):
        from dataclasses import replace
        from urllib.parse import parse_qs, urlsplit

        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings, STATE_COOKIE
        from server.request_auth import _COOKIE_SUFFIX

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        provider = "/api/v1/auth/discord"
        first, second = "a" * 32, "b" * 32
        origin = {"Origin": "http://localhost"}

        def start(tab):
            started = self.client.post(provider + "/start", json={}, headers={**origin, "X-Commander-Tab": tab})
            self.assertEqual(200, started.status_code, started.text)
            cookie = started.headers["Set-Cookie"]
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=lax", cookie)
            self.assertIn("Max-Age=480", cookie)
            self.assertIn("Path=/api/v1/auth/discord/callback", cookie)
            state = parse_qs(urlsplit(started.json()["authorization_url"]).query)["state"][0]
            proof = self.client.cookies[f"{STATE_COOKIE}{_COOKIE_SUFFIX}_tab_{tab}"]
            self.assertFalse(proof == state)
            return state

        old_first = start(first)
        second_state = start(second)
        first_state = start(first)
        with patch("server.account_routes.exchange_discord_identity", side_effect=[
            DiscordIdentity("9007199254740992", "Fixture player"),
            DiscordIdentity("9007199254740993", "Fixture player"),
        ]) as exchange:
            for state, status in ((old_first, 400), (first_state, 303), (second_state, 303), (first_state, 400)):
                result = self.client.get(provider + "/callback", params={"code": "fixture-code", "state": state},
                                         follow_redirects=False)
                self.assertEqual(status, result.status_code)
            self.assertEqual(2, exchange.call_count)
        linked_first = self.client.get("/api/v1/me", headers={"X-Commander-Tab": first})
        linked_second = self.client.get("/api/v1/me", headers={"X-Commander-Tab": second})
        self.assertEqual(200, linked_first.status_code)
        self.assertEqual(200, linked_second.status_code)
        self.assertNotEqual(linked_first.json()["guest"]["guest_id"], linked_second.json()["guest"]["guest_id"])

    def test_discord_exchange_cannot_finish_for_a_superseded_tab_attempt(self):
        from server.discord_auth import DiscordIdentity
        from server.store import StoreForbidden

        store = self.client.app.state.runtime.store
        tab_id = "a" * 32
        identity = DiscordIdentity("9007199254740992", "Fixture player")
        state, _ = store.create_discord_attempt(tab_id=tab_id, link_credential=None)
        uncommitted = store.consume_discord_attempt(state)
        replacement, _ = store.create_discord_attempt(tab_id=tab_id, link_credential=None)
        with self.assertRaisesRegex(StoreForbidden, "expired"):
            store.discord_guest(identity, attempt=uncommitted)
        current = store.consume_discord_attempt(replacement)
        token = store.discord_guest(identity, attempt=current)
        self.assertTrue(store.discord_linked(store.authenticate(token)["guest_id"]))
        with self.assertRaisesRegex(StoreForbidden, "expired"):
            store.discord_guest(identity, attempt=current)

    def test_discord_accepts_legacy_cookie_only_for_an_old_format_attempt(self):
        from dataclasses import replace

        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings, STATE_COOKIE
        from server.request_auth import _COOKIE_SUFFIX
        from server.store import token_hash

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        store = self.client.app.state.runtime.store
        tab = "a" * 32
        state, verifier = store.create_discord_attempt(tab_id=tab, link_credential=None)
        route = "/api/v1/auth/discord/callback"
        params = {"state": state, "code": "fixture-code"}
        legacy = {"Cookie": f"{STATE_COOKIE}{_COOKIE_SUFFIX}={state}"}
        with patch("server.account_routes.exchange_discord_identity",
                   return_value=DiscordIdentity("9007199254740992", "Fixture player")) as exchange:
            wrong_mode = self.client.get(route, params=params, headers=legacy, follow_redirects=False)
            self.assertEqual(400, wrong_mode.status_code)
            exchange.assert_not_called()
            with store._connection(write=True) as connection:
                connection.execute("UPDATE discord_oauth_attempts SET verifier = ? WHERE state_hash = ?",
                                   (verifier, token_hash(state)))
            migrated = self.client.get(route, params=params, headers=legacy, follow_redirects=False)
            self.assertEqual(303, migrated.status_code)
            exchange.assert_called_once()

    def test_themed_deck_artwork_requires_commander_approval_and_resumes_exact_owned_faces(self):
        import base64
        from dataclasses import replace
        import struct
        from unittest.mock import Mock
        import zlib

        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database
        from server.openai_artwork_provider import OpenAIArtworkSettings

        # Different valid PNG bytes make the retained art identity observable.
        def png(color):
            def chunk(kind, data):
                return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
            return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(b"\x00" + color)) + chunk(b"IEND", b""))

        generated, retained = png(b"\x00\x00\xff"), png(b"\x00\xff\x00")
        provider = Mock()
        provider.generate.side_effect = [generated, TimeoutError("private example"), generated, generated]
        card_db = Path(self.temp.name) / "batch-cards.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/hand-library-redraw-cards.json"], card_db)
        self.settings = replace(self.settings, card_db=card_db, artwork_openai=OpenAIArtworkSettings("unused-test-key"))

        def restart():
            with patch("server.app.OpenAIArtworkProvider", return_value=provider):
                self.restart_client()

        restart()
        owner = self.client.post("/api/v1/guests", json={"display_name": "Artwork owner"}).json()
        from artwork_authorization import grant_artwork
        grant_artwork(self.client.app.state.runtime.store, owner["guest"]["guest_id"])
        auth = self.auth(owner["access_token"])
        room = self.client.post("/api/v1/rooms", headers=auth, json={}).json()["room"]
        commander = "Arjun, the Shifting Flame"
        deck = DeckDefinition("Private list title", [DeckEntry("Forest", 4), DeckEntry(commander, 1, "commander"),
            DeckEntry("Valakut Awakening // Valakut Stoneforge"), DeckEntry("Forest", 3)], [commander],
            source="https://example.invalid/private-deck-list")
        runtime = self.client.app.state.runtime
        kept_oracle = runtime.card_db.lookup("Forest", fuzzy=False).oracle_id
        saved = runtime.store.save_deck(owner["guest"]["guest_id"], room["room_id"], deck,
                                        fingerprint="batch-test", preflight={})
        path = "/api/v1/me/decks/" + saved["deck_id"] + "/artwork"
        revision = {"deck_revision": self.client.get(path, headers=auth).json()["deck_revision"]}

        def batch():
            return self.client.get(path + "/batch", headers=auth).json()["batch"]

        def post(suffix, **value):
            return self.client.post(path + suffix, headers=auth, json={**revision, **value})

        self.assertIsNone(batch())
        self.assertEqual(409, post("/batch/sample").status_code)
        self.assertEqual(200, self.client.put(path + "/theme", headers=auth,
                         json={**revision, "theme": "Brass observatories"}).status_code)
        existing = post("/candidates/import", oracle=kept_oracle, face=0, png=base64.b64encode(retained).decode()).json()["candidate"]
        self.assertEqual(200, self.client.put(path + f"/candidates/{existing}/review", headers=auth,
                         json={**revision, "approved": True}).status_code)
        original = post("/revisions", name="Existing approved art", candidates=[existing]).json()["revision"]
        self.assertEqual(200, self.client.put(path + "/selection", headers=auth,
                         json={**revision, "revision": original}).status_code)

        sample = post("/batch/sample")
        self.assertEqual(202, sample.status_code, sample.text)
        self.assertTrue(sample.json()["batch"]["active"])
        state = batch()
        batch_id = state["id"]
        sample_id = state["commander"]["candidate"]
        self.assertEqual((commander, "ready", 4), (state["commander"]["name"], state["commander"]["status"], state["total"]))
        self.assertEqual(409, post("/batch/run", batch=batch_id).status_code)
        self.assertEqual(1, provider.generate.call_count)
        self.assertEqual(404, self.client.get(path + "/batch", headers=self.auth(self.guest("Other owner")[0])).status_code)
        self.assertEqual(409, self.client.post(path + "/batch/run", headers=auth,
                         json={"deck_revision": "0" * 64, "batch": batch_id}).status_code)
        sample_preview = self.client.get(path + f"/candidates/{sample_id}/image", headers=auth)
        self.assertEqual(commander, sample_preview.json()["card"]["name"])
        self.assertEqual(200, self.client.put(path + f"/candidates/{sample_id}/review", headers=auth,
                         json={**revision, "approved": True}).status_code)
        self.assertTrue(batch()["commander"]["approved"])
        self.assertEqual(202, post("/batch/run", batch=batch_id).status_code)
        paused = batch()
        self.assertEqual({"ready": 1, "skipped": 1, "waiting": 1, "running": 0, "failed": 1}, paused["counts"])
        self.assertNotIn("private example", json.dumps(paused))
        self.assertEqual(2, provider.generate.call_count)
        restart()
        self.assertEqual(paused, batch())
        self.assertEqual(202, post("/batch/run", batch=batch_id).status_code)
        self.assertEqual({"ready": 3, "skipped": 1, "waiting": 0, "running": 0, "failed": 0}, batch()["counts"])
        self.assertEqual(4, provider.generate.call_count)
        calls = [entry.kwargs for entry in provider.generate.call_args_list]
        self.assertEqual({"Brass observatories"}, {entry["theme"] for entry in calls})
        self.assertIn("iconic portrait", calls[0]["subject"])
        self.assertEqual(calls[1], calls[2])
        self.assertIn("dramatic moment", calls[1]["subject"])
        self.assertIn("environmental scene", calls[3]["subject"])
        for entry in calls:
            self.assertNotIn(deck.source, entry["subject"])
            self.assertNotIn(deck.name, entry["subject"])
            self.assertNotIn(kept_oracle, entry["subject"])
        self.assertEqual(409, post("/batch/run", batch=batch_id).status_code)
        applied = post("/batch/apply", batch=batch_id, name="The observatory")
        self.assertEqual(200, applied.status_code, applied.text)
        selected = applied.json()["revision"]
        self.assertEqual(selected, post("/batch/apply", batch=batch_id, name="Duplicate").json()["revision"])
        workspace = self.client.get(path, headers=auth).json()
        self.assertEqual(selected, workspace["selected_revision"])
        self.assertEqual(4, len(next(row for row in workspace["revisions"] if row["id"] == selected)["faces"]))
        image = lambda seal: self.client.get(path + f"/revisions/{seal}/faces/{kept_oracle}/0/image", headers=auth).json()
        self.assertEqual(image(original), image(selected))

    def test_themed_deck_artwork_fences_interrupted_workers_and_stops_after_one_inflight_face(self):
        import base64
        from unittest.mock import Mock

        from server.deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkStore
        from server.deck_artwork_batch import BatchFace, DeckArtworkBatches

        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgCP0PAAGtAVWRWINUAAAAAElFTkSuQmCC")
        store = ArtworkStore(Path(self.temp.name) / "leases.sqlite3")
        batches = DeckArtworkBatches(store)
        deck = ArtworkDeck("owner", "deck", "digest")
        another = ArtworkDeck("different-owner", "another-deck", "other-digest")
        plan = [BatchFace(f"oracle-{face}", 0, f"Card {face}", f"digest-{face}", f"Subject {face}") for face in range(3)]
        store.theme(deck, "Original world")
        store.theme(another, "Different world")
        lost_lease = batches.sample(deck, plan, "codex")
        with self.assertRaisesRegex(ArtworkConflict, "already running"):
            batches.sample(another, plan, "codex")
        self.assertIsNone(batches.read(another))
        candidate, digest, _, _ = batches._next(deck, lost_lease)
        with store.connection(write=True) as db:
            db.execute("UPDATE art_deck_batches SET lease_until=0 WHERE lease=?", (lost_lease,))
        self.assertTrue(batches.read(deck)["interrupted"])

        batches = DeckArtworkBatches(store)
        resume_lease = batches.sample(deck, plan, "codex")
        self.assertFalse(batches._finish(deck, lost_lease, candidate, digest, png, None))
        make_image = Mock(return_value=png)
        batches.work(deck, resume_lease, make_image)
        after_sample = batches.read(deck)
        self.assertNotEqual(candidate, after_sample["commander"]["candidate"])
        self.assertEqual("failed", store.generation_status(deck, candidate)["status"])
        make_image.assert_called_once_with(theme="Original world", subject="Subject 0")
        store.review(deck, after_sample["commander"]["candidate"], True, plain_face_digest=plan[0].digest)
        with self.assertRaisesRegex(ArtworkConflict, "provider changed"):
            batches.resume(deck, plan, "openai", after_sample["id"])

        def pause_then_return(**prompt):
            self.assertEqual("Subject 1", prompt["subject"])
            batches.pause(deck, after_sample["id"])
            return png

        batches.work(deck, batches.resume(deck, plan, "codex", after_sample["id"]), pause_then_return)
        status = batches.read(deck)
        self.assertFalse(status["active"])
        self.assertEqual({"ready": 2, "skipped": 0, "waiting": 1, "running": 0, "failed": 0}, status["counts"])
        make_image.reset_mock()
        batches.work(deck, batches.resume(deck, plan, "codex", after_sample["id"]), make_image)
        make_image.assert_called_once_with(theme="Original world", subject="Subject 2")
        self.assertEqual(3, batches.read(deck)["counts"]["ready"])

    def test_deck_artwork_keeps_private_face_revisions_and_retries_an_approved_provider(self):
        import base64
        from dataclasses import replace
        import struct
        from unittest.mock import Mock
        import zlib

        from quorune.card_printing import CardPrinting
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database
        from server.openai_artwork_provider import OpenAIArtworkProvider, OpenAIArtworkSettings

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
               + chunk(b"tEXt", b"Author\x00private metadata")
               + chunk(b"IDAT", zlib.compress(b"\x00\x00\x55\xff")) + chunk(b"IEND", b""))
        transport = Mock(side_effect=[
            TimeoutError("private provider error"),
            json.dumps({"data": [{"b64_json": base64.b64encode(png).decode("ascii")}]}).encode(),
            json.dumps({"data": [{"b64_json": base64.b64encode(b"invalid PNG").decode("ascii")}]}).encode(),
        ])
        card_database = Path(self.temp.name) / "artwork-cards.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/hand-library-redraw-cards.json"], card_database)
        self.settings = replace(self.settings, card_db=card_database,
                                artwork_openai=OpenAIArtworkSettings("deterministic-test-key"))
        with patch("server.app.OpenAIArtworkProvider",
                   side_effect=lambda settings: OpenAIArtworkProvider(settings, transport=transport)):
            self.restart_client()

        owner = self.client.post("/api/v1/guests", json={"display_name": "Art owner"}).json()
        from artwork_authorization import grant_artwork
        grant_artwork(self.client.app.state.runtime.store, owner["guest"]["guest_id"])
        auth = self.auth(owner["access_token"])
        room = self.client.post("/api/v1/rooms", headers=auth, json={}).json()["room"]
        card = self.client.app.state.runtime.card_db.lookup("Valakut Awakening // Valakut Stoneforge", fuzzy=False)
        printing = CardPrinting(set_code="znr", collector_number="174", language="en")
        deck = DeckDefinition("Private deck", [DeckEntry(card.name, printing=printing)], [], source="https://example.invalid/private")
        store = self.client.app.state.runtime.store
        first = store.save_deck(owner["guest"]["guest_id"], room["room_id"], deck, fingerprint="canonical", preflight={})
        deck_path = "/api/v1/me/decks/" + first["deck_id"]
        endpoint = deck_path + "/artwork"
        before = self.client.get(deck_path, headers=auth).json()["deck"]
        data = self.client.get(endpoint, headers=auth).json()
        revision = {"deck_revision": data["deck_revision"]}
        key = {**revision, "oracle": card.oracle_id, "face": 1}
        self.assertEqual(["Valakut Awakening", "Valakut Stoneforge"], data["cards"][0]["faces"])
        self.assertTrue(data["generation_available"])
        self.assertEqual("openai", data["generation_provider"])
        self.assertEqual(403, self.client.put(endpoint + "/theme", json={**revision, "theme": "Private fern"}).status_code)
        theme = self.client.put(endpoint + "/theme", headers=auth, json={**revision, "theme": "Private fern"})
        self.assertEqual(200, theme.status_code, theme.text)
        self.assertEqual(409, self.client.put(endpoint + "/theme", headers=auth,
                         json={"deck_revision": "1" * 64, "theme": "Wrong revision"}).status_code)
        self.assertEqual(404, self.client.post(endpoint + "/candidates/generate", headers=auth,
                         json={**key, "face": 4}).status_code)
        failed = self.client.post(endpoint + "/candidates/generate", headers=auth, json={**key, "subject": "A brass lamp"})
        self.assertEqual("failed", failed.json()["status"])
        self.assertNotIn("private provider error", failed.text)
        self.assertEqual(1, transport.call_count)
        generated = failed.json()["candidate"]
        candidate = endpoint + "/candidates/" + generated
        retried = self.client.post(candidate + "/retry", headers=auth, json=revision)
        self.assertEqual("ready", retried.json()["status"])
        self.assertEqual(2, transport.call_count)
        self.assertEqual(transport.call_args_list[0].args[1], transport.call_args_list[1].args[1])
        upstream = json.loads(transport.call_args.args[1])
        self.assertEqual({"model", "n", "size", "quality", "output_format", "prompt"}, set(upstream))
        direction = json.loads(upstream["prompt"].rsplit("\n", 1)[-1])
        self.assertEqual({"theme": "Private fern", "subject": "A brass lamp"}, direction)
        self.assertNotIn(card.oracle_id, str(upstream))
        self.assertNotIn(deck.source, str(upstream))
        self.assertNotIn(deck.name, str(upstream))
        rejected_media = self.client.post(endpoint + "/candidates/generate", headers=auth, json=key)
        self.assertEqual("failed", rejected_media.json()["status"])
        rejected_image = endpoint + "/candidates/" + rejected_media.json()["candidate"] + "/image"
        self.assertEqual(404, self.client.get(rejected_image, headers=auth).status_code)
        image = self.client.get(candidate + "/image", headers=auth)
        self.assertNotIn(b"private metadata", base64.b64decode(image.json()["png"]))
        self.assertEqual("private, no-store", image.headers["cache-control"])
        self.assertEqual({
            "name": "Valakut Stoneforge", "type_line": "Land", "mana_cost": "",
            "oracle_text": "This land enters tapped.\n{T}: Add {R}.", "colors": [],
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "index": 1, "count": 2, "layout": "modal_dfc",
            "related_faces": [card.presentation_face(0)],
            "layout_name": "Double-faced card", "shared_print": False,
        }, image.json()["card"])

        upload = self.client.post(endpoint + "/candidates/import", headers=auth,
                                  json={**key, "face": 0, "png": base64.b64encode(png).decode("ascii")})
        self.assertEqual(201, upload.status_code, upload.text)
        imported = upload.json()["candidate"]
        front = self.client.get(endpoint + "/candidates/" + imported + "/image", headers=auth).json()["card"]
        self.assertEqual(("Valakut Awakening", "{2}{R}", "Instant", 0, 2),
                         (front["name"], front["mana_cost"], front["type_line"], front["index"], front["count"]))
        self.assertIn("then draw that many cards plus one.", front["oracle_text"])
        request = {**revision, "name": "Approved faces", "candidates": [generated, imported]}
        self.assertEqual(409, self.client.post(endpoint + "/revisions", headers=auth, json=request).status_code)
        for candidate_id in (generated, imported):
            reviewed = self.client.put(endpoint + "/candidates/" + candidate_id + "/review", headers=auth,
                                       json={**revision, "approved": True})
            self.assertEqual(200, reviewed.status_code, reviewed.text)
        sealed = self.client.post(endpoint + "/revisions", headers=auth, json=request)
        self.assertEqual(201, sealed.status_code, sealed.text)
        art_revision = sealed.json()["revision"]
        selection = self.client.put(endpoint + "/selection", headers=auth, json={**revision, "revision": art_revision})
        self.assertEqual(200, selection.status_code, selection.text)
        art = endpoint + "/revisions/" + art_revision + "/faces/" + card.oracle_id + "/1/image"

        other, _ = self.guest("Outside owner")
        self.assertEqual(404, self.client.get(candidate + "/image", headers=self.auth(other)).status_code)
        self.assertEqual(404, self.client.get(art, headers=self.auth(other)).status_code)
        self.assertEqual(200, self.client.delete(candidate, headers=auth).status_code)
        self.assertEqual(404, self.client.get(candidate + "/image", headers=auth).status_code)
        later = store.save_deck(owner["guest"]["guest_id"], room["room_id"], deck, fingerprint="new-canonical", preflight={})
        later_endpoint = "/api/v1/me/decks/" + later["deck_id"] + "/artwork"
        self.assertEqual([], self.client.get(later_endpoint, headers=auth).json()["revisions"])
        self.settings = replace(self.settings, artwork_openai=None)
        self.restart_client()
        loaded = self.client.get(endpoint, headers=auth).json()
        self.assertEqual(art_revision, loaded["selected_revision"])
        self.assertFalse(loaded["generation_available"])
        self.assertEqual(409, self.client.post(endpoint + "/candidates/generate", headers=auth, json=key).status_code)
        self.assertEqual(image.json(), self.client.get(art, headers=auth).json())
        self.assertEqual(before, self.client.get(deck_path, headers=auth).json()["deck"])

    def test_owned_draft_carries_only_verified_selected_faces_and_rolls_back_together(self):
        import base64
        from dataclasses import replace
        import struct
        import zlib

        from scripts.build_test_database import build_fixture_database
        from server.deck_artwork import ArtworkConflict, ArtworkStore

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(b"\x00\x44\x55\x99")) + chunk(b"IEND", b""))
        image_text = base64.b64encode(png).decode("ascii")
        catalog = Path(self.temp.name) / "carry-catalog.sqlite3"
        fixture = ROOT / "tests" / "fixtures"
        build_fixture_database([fixture / "bound-effect-program-cards.json",
                                fixture / "hand-library-redraw-cards.json"], catalog)
        self.settings = replace(self.settings, card_db=catalog, artwork_openai=None)
        self.restart_client()
        owner_token, _ = self.guest("Carry owner")
        foreign_token, _ = self.guest("Other carry owner")
        auth, foreign = self.auth(owner_token), self.auth(foreign_token)
        valakut = "Valakut Awakening // Valakut Stoneforge"
        drifted = "Generic Bound Body"
        removed = "Generic Bound Commander"
        plain = "Generic Bound Plains"
        original = {"name": "Original artwork draft", "entries": [
            {"name": name, "board": "mainboard", "quantity": 1, "tags": []}
            for name in (valakut, drifted, removed, plain)
        ]}
        save_route = "/api/v1/me/decks/draft"
        first = self.client.post(save_route, headers=auth, json=original)
        self.assertEqual(200, first.status_code, first.text)
        source = first.json()["deck"]["id"]
        source_path = "/api/v1/me/decks/" + source
        art = source_path + "/artwork"
        source_workspace = self.client.get(art, headers=auth).json()
        source_digest = source_workspace["deck_revision"]
        oracles = {row["name"]: row["oracle"] for row in source_workspace["cards"]}

        def approve(art_path, deck_digest, oracle, face, headers, name=None):
            review = {"deck_revision": deck_digest}
            response = self.client.post(art_path + "/candidates/import", headers=headers, json={
                **review, "oracle": oracle, "face": face, "display_name": name, "png": image_text,
            })
            self.assertEqual(201, response.status_code, response.text)
            candidate = response.json()["candidate"]
            candidate_path = art_path + "/candidates/" + candidate
            image = self.client.get(candidate_path + "/image", headers=headers).json()
            proof = {"display_name": name, "image_sha256": image["image_sha256"],
                     "legibility_confirmed": True} if name else {}
            response = self.client.put(candidate_path + "/review", headers=headers,
                                       json={**review, "approved": True, **proof})
            self.assertEqual(200, response.status_code, response.text)
            return candidate, image

        retained, expected = approve(art, source_digest, oracles[valakut], 1, auth, "River Archive")
        old_plain, _ = approve(art, source_digest, oracles[valakut], 0, auth)
        outdated, _ = approve(art, source_digest, oracles[drifted], 0, auth, "Dated artwork")
        removed_face, _ = approve(art, source_digest, oracles[removed], 0, auth, "Other artwork")
        verified_plain, old_plain_image = approve(art, source_digest, oracles[plain], 0, auth)
        sidecar = self.settings.database.with_name("deck-artwork.sqlite3")
        with closing(sqlite3.connect(sidecar)) as store, store:
            # Represent a historically approved illustration from before face pins were stored.
            store.execute("DELETE FROM art_candidate_face_pins WHERE candidate=?", (old_plain,))
        stage = self.client.post(art + "/revisions", headers=auth, json={
            "deck_revision": source_digest, "name": "Owned selection",
            "candidates": [retained, old_plain, outdated, removed_face, verified_plain],
        })
        self.assertEqual(201, stage.status_code, stage.text)
        revision = stage.json()["revision"]
        selection = {"deck_revision": source_digest, "revision": revision}
        self.assertEqual(200, self.client.put(art + "/selection", headers=auth, json=selection).status_code)
        with closing(sqlite3.connect(catalog)) as db, db:
            db.execute("UPDATE cards SET oracle_text=? WHERE oracle_id=?", ("Flying", oracles[drifted]))

        different = self.client.post(save_route, headers=foreign, json=original).json()["deck"]["id"]
        foreign_art = "/api/v1/me/decks/" + different + "/artwork"
        foreign_workspace = self.client.get(foreign_art, headers=foreign).json()
        foreign_digest = foreign_workspace["deck_revision"]
        foreign_candidate, _ = approve(foreign_art, foreign_digest, oracles[plain], 0, foreign)
        foreign_revision = self.client.post(foreign_art + "/revisions", headers=foreign, json={
            "deck_revision": foreign_digest, "name": "Another owner", "candidates": [foreign_candidate],
        }).json()["revision"]

        changed = [{**row, "tags": ["Art-safe edit"]} for row in original["entries"] if row["name"] != removed]
        carry = {"deck_revision": source_digest, "artwork_revision": revision}
        draft = {**original, "previous_id": source, "entries": changed, "carry_artwork": carry}

        def save(payload=draft, headers=auth):
            return self.client.post(save_route, headers=headers, json=payload)

        self.assertEqual(422, save({key: value for key, value in draft.items() if key != "previous_id"}).status_code)
        self.assertEqual(404, save(headers=foreign).status_code)
        self.assertEqual(404, save({**draft, "carry_artwork": {**carry, "artwork_revision": foreign_revision}}).status_code)
        self.assertEqual(409, save({**draft, "carry_artwork": {**carry, "deck_revision": "0" * 64}}).status_code)
        self.assertEqual(409, save({**draft, "entries": original["entries"]}).status_code)
        self.assertEqual(200, self.client.put(art + "/selection", headers=auth, json={**selection, "revision": None}).status_code)
        self.assertEqual(409, save().status_code)
        self.assertEqual(200, self.client.put(art + "/selection", headers=auth, json=selection).status_code)

        with closing(sqlite3.connect(sidecar)) as store:
            self.assertEqual("wal", store.execute("PRAGMA journal_mode=WAL").fetchone()[0])
        unsupported = save()
        self.assertEqual(409, unsupported.status_code)
        self.assertIn("durable library storage", unsupported.json()["detail"])
        self.assertEqual(200, self.client.get(source_path, headers=auth).status_code)
        normal = save({"name": "Ordinary save under WAL", "entries": changed})
        self.assertEqual(200, normal.status_code, normal.text)
        self.assertNotIn("artwork_carry", normal.json())
        with closing(sqlite3.connect(sidecar)) as store:
            self.assertEqual("wal", store.execute("PRAGMA journal_mode").fetchone()[0])
            self.assertEqual("delete", store.execute("PRAGMA journal_mode=DELETE").fetchone()[0])

        def counts():
            with closing(sqlite3.connect(self.settings.database)) as store:
                deck_count = store.execute("SELECT count(*) FROM decks").fetchone()[0]
            with closing(sqlite3.connect(sidecar)) as store:
                art_count = store.execute("SELECT count(*) FROM art_revisions").fetchone()[0]
                blob_count = store.execute("SELECT count(*) FROM art_assets").fetchone()[0]
            return deck_count, art_count, blob_count

        before = counts()
        actual_carry = ArtworkStore.carry_selected

        def forced_rollback(db, from_deck, to_deck, plan):
            outcome = actual_carry(db, from_deck, to_deck, plan)
            self.assertEqual(2, outcome["carried"])
            self.assertEqual(1, db.execute("SELECT count(*) FROM decks WHERE deck_id=?", (to_deck.deck_id,)).fetchone()[0])
            self.assertEqual(1, db.execute("SELECT count(*) FROM deck_artwork.art_revisions WHERE deck=?",
                                           (to_deck.deck_id,)).fetchone()[0])
            raise ArtworkConflict("Forced rollback after both writes.")

        with patch.object(ArtworkStore, "carry_selected", side_effect=forced_rollback):
            self.assertIn("Forced rollback", save().json()["detail"])
        self.assertEqual(before, counts())
        self.assertEqual(revision, self.client.get(art, headers=auth).json()["selected_revision"])

        result = save()
        self.assertEqual(200, result.status_code, result.text)
        outcome = result.json()["artwork_carry"]
        self.assertEqual({"carried": 2, "off_deck": 1, "unverified": 2},
                         {key: value for key, value in outcome.items() if key != "revision"})
        self.assertNotEqual(revision, outcome["revision"])
        self.assertEqual((before[0] + 1, before[1] + 1, before[2]), counts())
        target_path = "/api/v1/me/decks/" + result.json()["deck"]["id"]
        target_art = target_path + "/artwork"
        info = self.client.get(target_art, headers=auth).json()
        self.assertEqual([], info["candidates"])
        self.assertEqual(outcome["revision"], info["selected_revision"])
        self.assertEqual(changed, self.client.get(target_path, headers=auth).json()["deck"]["entries"])
        url = target_art + "/revisions/" + outcome["revision"] + "/faces/"
        self.assertEqual(expected, self.client.get(url + oracles[valakut] + "/1/image", headers=auth).json())
        self.assertEqual(old_plain_image, self.client.get(url + oracles[plain] + "/0/image", headers=auth).json())
        self.assertEqual(404, self.client.get(url + oracles[valakut] + "/0/image", headers=auth).status_code)
        self.assertEqual(404, self.client.get(url + oracles[removed] + "/0/image", headers=auth).status_code)
        self.assertEqual(404, self.client.get(url + oracles[drifted] + "/0/image", headers=auth).status_code)
        self.assertEqual(404, self.client.get(url + oracles[valakut] + "/1/image", headers=foreign).status_code)
        self.assertEqual(404, self.client.get(art, headers=auth).status_code)
        self.assertEqual(404, save().status_code)
        with closing(sqlite3.connect(sidecar)) as store:
            self.assertEqual(revision, store.execute("SELECT selected FROM art_profiles WHERE deck=?", (source,)).fetchone()[0])
        self.restart_client()
        self.assertEqual(expected, self.client.get(url + oracles[valakut] + "/1/image", headers=auth).json())
        empty = save({
            "name": "No retained faces", "previous_id": result.json()["deck"]["id"], "entries": [],
            "carry_artwork": {"deck_revision": info["deck_revision"], "artwork_revision": outcome["revision"]},
        })
        self.assertEqual(200, empty.status_code, empty.text)
        self.assertEqual({"revision": None, "carried": 0, "off_deck": 2, "unverified": 0},
                         empty.json()["artwork_carry"])
        empty_art = self.client.get("/api/v1/me/decks/" + empty.json()["deck"]["id"] + "/artwork", headers=auth).json()
        self.assertIsNone(empty_art["selected_revision"])
        self.assertEqual([], empty_art["revisions"])

    def test_full_card_artwork_requires_verified_pixels_and_exact_owner_review(self):
        import base64
        from dataclasses import replace
        from hashlib import sha256
        import struct
        from unittest.mock import Mock
        import zlib

        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database
        from server.deck_artwork_media import PortraitReading, clean_artwork_png, fit_generated_portrait

        def png(width, height, color=b"\xd9\xb6\x60"):
            def chunk(kind, data):
                return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
            return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                    + chunk(b"tEXt", b"Artist\x00Owner-private metadata")
                    + chunk(b"IDAT", zlib.compress((b"\x00" + color * width) * height))
                    + chunk(b"IEND", b""))

        canvas = png(50, 70)
        cleaned = clean_artwork_png(canvas)
        digest = sha256(cleaned).hexdigest()
        catalog = Path(self.temp.name) / "full-card-faces.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/hand-library-redraw-cards.json"], catalog)
        self.settings = replace(self.settings, card_db=catalog, artwork_openai=None)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            self.restart_client()
        owner = self.client.post("/api/v1/guests", json={"display_name": "Portrait owner"}).json()
        auth = self.auth(owner["access_token"])
        room = self.client.post("/api/v1/rooms", headers=auth, json={}).json()["room"]
        runtime = self.client.app.state.runtime
        card = runtime.card_db.lookup("Mountain", fuzzy=False)
        deck = DeckDefinition("Complete card deck", [DeckEntry(card.name)], [])
        saved = runtime.store.save_deck(owner["guest"]["guest_id"], room["room_id"], deck, fingerprint="portrait", preflight={})
        endpoint = "/api/v1/me/decks/" + saved["deck_id"] + "/artwork"
        data = self.client.get(endpoint, headers=auth).json()
        self.assertFalse(data["full_card_verification_available"])
        revision = {"deck_revision": data["deck_revision"]}
        title = "Molten Mirror"
        key = {**revision, "oracle": card.oracle_id, "face": 0, "kind": "full_card", "display_name": title}

        def upload(**values):
            body = {**key, "png": base64.b64encode(canvas).decode("ascii"), **values}
            return self.client.post(endpoint + "/candidates/import", headers=auth, json=body)

        self.assertEqual(503, upload().status_code)
        # A controlled reader returns the transcript of only the received sanitized pixels.
        transcript = (title, "Mountain", "Basic Land — Mountain", "({T}: Add {R}.)")
        reader = Mock(return_value=PortraitReading(digest, (50, 70), transcript))
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=reader):
            self.restart_client()
        self.assertTrue(self.client.get(endpoint, headers=auth).json()["full_card_verification_available"])
        face_route = endpoint + "/faces/" + card.oracle_id + "/0"
        face = self.client.get(face_route, headers=auth, params={"display_name": title}).json()
        self.assertEqual("Mountain", face["card"]["name"])
        self.assertIn("Title: Molten Mirror", face["prompt"])
        self.assertIn("Canonical subtitle: Mountain", face["prompt"])
        self.assertIn("Rules text: ({T}: Add {R}.)", face["prompt"])
        self.assertEqual(422, upload(png=base64.b64encode(png(50, 71)).decode("ascii")).status_code)
        reader.assert_not_called()
        self.assertEqual(404, upload(face=1).status_code)
        warned_candidates = set()
        for wrong in (
            ("Molten Window", *transcript[1:]),
            (transcript[0], "Forest", *transcript[2:]),
            (*transcript[:2], "Artifact", *transcript[3:]),
            (*transcript[:-1], "{T}: Add {U}."),
            (*transcript, "Extra"),
        ):
            reader.return_value = PortraitReading(digest, (50, 70), wrong)
            with self.subTest(wrong=wrong):
                warned = upload()
                self.assertEqual(201, warned.status_code, warned.text)
                self.assertIs(True, warned.json()["text_check_warning"])
                warned_candidates.add(warned.json()["candidate"])
        reader.return_value = PortraitReading("0" * 64, (50, 70), transcript)
        self.assertEqual(503, upload().status_code)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=reader):
            self.restart_client()
        reloaded = self.client.get(endpoint, headers=auth).json()["candidates"]
        self.assertEqual(warned_candidates, {row["id"] for row in reloaded})
        self.assertTrue(all(row["text_check_warning"] and row["status"] == "ready" and not row["approved"]
                            for row in reloaded))

        reader.return_value = PortraitReading(digest, (50, 70), transcript)
        accepted = upload()
        self.assertEqual(201, accepted.status_code, accepted.text)
        self.assertNotIn("text_check_warning", accepted.json())
        reader.assert_called_with(cleaned)
        candidate = accepted.json()["candidate"]
        candidate_route = endpoint + "/candidates/" + candidate
        preview = self.client.get(candidate_route + "/image", headers=auth)
        self.assertEqual("private, no-store", preview.headers["cache-control"])
        self.assertEqual(digest, preview.json()["image_sha256"])
        self.assertEqual(cleaned, base64.b64decode(preview.json()["png"]))
        self.assertEqual({**face["card"], "artwork_kind": "full_card", "display_name": title}, preview.json()["card"])
        request = {**revision, "name": "Confirmed card face", "candidates": [candidate]}
        self.assertEqual(409, self.client.post(endpoint + "/revisions", headers=auth, json=request).status_code)

        def attest(**fields):
            return self.client.put(candidate_route + "/review", headers=auth, json={**revision, "approved": True, **fields})

        self.assertEqual(409, attest().status_code)
        self.assertEqual(409, attest(image_sha256=digest, glyphs_confirmed=True).status_code)
        review = {"display_name": title, "image_sha256": digest, "glyphs_confirmed": True,
                  "legibility_confirmed": True, "rules_symbols": "{T}{R}"}
        for invalid in ({"image_sha256": "0" * 64}, {"display_name": "Molten Window"}, {"rules_symbols": "{T}{U}"}):
            with self.subTest(invalid=invalid):
                self.assertEqual(409, attest(**{**review, **invalid}).status_code)
        warned_id = reloaded[0]["id"]
        warned_route = endpoint + "/candidates/" + warned_id
        warned_revision = {**request, "candidates": [warned_id]}

        def approve_warned(**fields):
            return self.client.put(warned_route + "/review", headers=auth, json={
                **revision, "approved": True, **review, **fields,
            })

        self.assertEqual(409, approve_warned().status_code)
        self.assertEqual(409, approve_warned(accept_text_check_warning=True, rules_symbols="{T}{U}").status_code)
        self.assertEqual(409, approve_warned(accept_text_check_warning=True, image_sha256="0" * 64).status_code)
        self.assertEqual(409, self.client.post(endpoint + "/revisions", headers=auth, json=warned_revision).status_code)
        self.assertEqual(200, approve_warned(accept_text_check_warning=True).status_code)
        stored_warned = self.client.post(endpoint + "/revisions", headers=auth, json=warned_revision)
        self.assertEqual(201, stored_warned.status_code, stored_warned.text)
        self.assertEqual(200, self.client.put(endpoint + "/selection", headers=auth, json={
            **revision, "revision": stored_warned.json()["revision"],
        }).status_code)
        self.assertEqual(stored_warned.json()["revision"], self.client.get(endpoint, headers=auth).json()["selected_revision"])
        self.assertEqual(200, attest(**review).status_code)
        stored = self.client.post(endpoint + "/revisions", headers=auth, json=request)
        self.assertEqual(201, stored.status_code, stored.text)
        art_revision = stored.json()["revision"]
        self.assertEqual(200, self.client.put(endpoint + "/selection", headers=auth,
                         json={**revision, "revision": art_revision}).status_code)
        art = endpoint + "/revisions/" + art_revision + "/faces/" + card.oracle_id + "/0/image"
        other, _ = self.guest("Unrelated viewer")
        for private_route in (candidate_route + "/image", art, face_route):
            self.assertEqual(404, self.client.get(private_route, headers=self.auth(other)).status_code)
        self.assertEqual(200, self.client.delete(candidate_route, headers=auth).status_code)
        self.assertEqual(404, self.client.get(candidate_route + "/image", headers=auth).status_code)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            self.restart_client()
        self.assertEqual(preview.json(), self.client.get(art, headers=auth).json())
        self.assertEqual(art_revision, self.client.get(endpoint, headers=auth).json()["selected_revision"])
        illustration = upload(kind="illustration").json()["candidate"]
        illustration_route = endpoint + "/candidates/" + illustration
        typed = self.client.get(illustration_route + "/image", headers=auth).json()
        self.assertEqual({**face["card"], "display_name": title}, typed["card"])
        self.assertEqual(digest, typed["image_sha256"])
        self.assertEqual(409, self.client.put(illustration_route + "/review", headers=auth,
                         json={**revision, "approved": True}).status_code)
        self.assertEqual(200, self.client.put(illustration_route + "/review", headers=auth,
                         json={**revision, "approved": True, "image_sha256": digest,
                               "legibility_confirmed": True, "display_name": title}).status_code)


        # Complete-card feedback uses the exact prior image, including candidates with a text warning.
        from server.deck_artwork_routes import CodexArtworkPairing
        from server.codex_artwork_provider import CodexArtworkSettings

        provider = Mock()
        draft_bytes, revised_bytes = png(55, 77), png(60, 84, b"\xa3\x74\x50")
        fitted_draft = fit_generated_portrait(draft_bytes)
        fitted_revision = fit_generated_portrait(revised_bytes)
        provider.edit_full_card.side_effect = [draft_bytes, revised_bytes, png(65, 91)]
        self.settings = replace(self.settings, artwork_codex=(
            CodexArtworkSettings(Path(self.temp.name) / "codex.exe"), CodexArtworkPairing(b"fixture"),
        ))

        def read_generated(body):
            lines = (title, *transcript[1:]) if body == fitted_revision else ("Wrong title", *transcript[1:])
            width, height = struct.unpack_from(">II", body, 16)
            return PortraitReading(sha256(body).hexdigest(), (width, height), lines)

        with patch("server.app.CodexArtworkProvider", return_value=provider), patch(
            "server.deck_artwork_routes.windows_portrait_reader", return_value=read_generated,
        ):
            self.restart_client()
        runtime = self.client.app.state.runtime
        with runtime.store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?, ?, ?)",
                       ("a" * 32, "Artwork feedback owner", json.dumps(["deck.codex_artwork"])))
            db.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)",
                       (owner["guest"]["guest_id"], "a" * 32))
        self.assertTrue(self.client.get(endpoint, headers=auth).json()["full_card_editing_available"])

        def edit_from(previous, previous_hash, feedback, **overrides):
            return self.client.post(endpoint + "/candidates/feedback", headers=auth, json={
                **key, "candidate": previous, "image_sha256": previous_hash, "feedback": feedback, **overrides,
            })

        self.assertEqual(409, edit_from(illustration, "0" * 64, "Keep the illustration.").status_code)
        provider.edit_full_card.assert_not_called()
        first = edit_from(illustration, digest, "Keep the illustration and add the card fields.",
                          layout="overframe_title_band")
        self.assertEqual(202, first.status_code, first.text)
        self.assertIn("Overframe title band layout.", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertIn("former level-star symbols", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertIn("12 percent down the card", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertIn("Type: [Basic Land/Mountain]", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertIn("ITC Stone Serif Semibold-style small caps", provider.edit_full_card.call_args.kwargs["prompt"])
        first_id = first.json()["candidate"]
        first_path = endpoint + "/candidates/" + first_id
        self.assertEqual({"status": "ready", "text_check_warning": True},
                         self.client.get(first_path + "/status", headers=auth).json())
        first_image = self.client.get(first_path + "/image", headers=auth).json()
        self.assertEqual(fitted_draft, base64.b64decode(first_image["png"]))
        self.assertIn("63 × 88 mm print trim", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertEqual(409, self.client.put(first_path + "/review", headers=auth, json={
            **revision, "approved": True, **review, "image_sha256": first_image["image_sha256"],
        }).status_code)

        second = edit_from(first_id, first_image["image_sha256"], "Correct the title only.")
        self.assertEqual(202, second.status_code, second.text)
        second_path = endpoint + "/candidates/" + second.json()["candidate"]
        self.assertEqual({"status": "ready"}, self.client.get(second_path + "/status", headers=auth).json())
        self.assertEqual([cleaned, fitted_draft],
                         [call.kwargs["image"] for call in provider.edit_full_card.call_args_list])
        self.assertIn("Correct the title only.", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertIn("Canonical subtitle: Mountain", provider.edit_full_card.call_args.kwargs["prompt"])
        second_image = self.client.get(second_path + "/image", headers=auth).json()
        self.assertEqual(200, self.client.put(second_path + "/review", headers=auth, json={
            **revision, "approved": True, **review, "image_sha256": second_image["image_sha256"],
        }).status_code)

        backing = edit_from(second.json()["candidate"], second_image["image_sha256"],
                            "Retain all artwork and clear the print.", kind="illustration",
                            layout="text_free_backing")
        self.assertEqual(202, backing.status_code, backing.text)
        backing_path = endpoint + "/candidates/" + backing.json()["candidate"]
        self.assertEqual({"status": "ready"}, self.client.get(backing_path + "/status", headers=auth).json())
        backing_image = self.client.get(backing_path + "/image", headers=auth).json()
        self.assertNotIn("artwork_kind", backing_image["card"])
        self.assertIn("text-free backing", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertEqual(fitted_revision, provider.edit_full_card.call_args.kwargs["image"])

        uploaded = self.client.post(endpoint + "/candidates/import", headers=auth, json={
            **key, "kind": "illustration", "display_name": title,
            "overart_source": "printing", "png": base64.b64encode(canvas).decode("ascii"),
        })
        self.assertEqual(201, uploaded.status_code, uploaded.text)
        original = uploaded.json()["candidate"]
        provider.edit_full_card.side_effect = [png(500, 700), png(510, 714)]
        patch_args = {"kind": "illustration", "layout": "yugioh_overart_blank", "display_name": title}
        bad = edit_from(original, digest, "Extend the artwork.", overart_source="cropped", **patch_args)
        self.assertEqual(409, bad.status_code, bad.text)
        extended = edit_from(original, digest, "Pull the silhouette forward.", overart_source="printing", **patch_args)
        self.assertEqual(202, extended.status_code, extended.text)
        identifier = extended.json()["candidate"]
        blank_path = endpoint + "/candidates/" + identifier
        exact = self.client.get(blank_path + "/image", headers=auth).json()
        self.assertEqual(title, exact["card"]["display_name"])
        self.assertIn("subject itself must break the frame", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertEqual(cleaned, provider.edit_full_card.call_args.kwargs["image"])
        rows = {row["id"]: row for row in self.client.get(endpoint, headers=auth).json()["candidates"]}
        self.assertEqual("printing", rows[original]["overart_source"])
        self.assertTrue(rows[identifier]["overart_blank"])
        self.assertEqual(409, self.client.put(blank_path + "/review", headers=auth, json={
            **revision, "approved": True, **review, "image_sha256": exact["image_sha256"],
        }).status_code)
        edited = edit_from(identifier, exact["image_sha256"], "Strengthen the foreground overlap.",
                           overart_source="blank", overart_bleed=True, **patch_args)
        self.assertEqual(202, edited.status_code, edited.text)
        self.assertEqual(clean_artwork_png(png(500, 700)), provider.edit_full_card.call_args.kwargs["image"])
        self.assertIn("110%", provider.edit_full_card.call_args.kwargs["prompt"])
        extended_row = next(row for row in self.client.get(endpoint, headers=auth).json()["candidates"]
                            if row["id"] == edited.json()["candidate"])
        self.assertTrue(extended_row["overart_bleed"])

        cropped = self.client.post(endpoint + "/candidates/import", headers=auth, json={
            **key, "kind": "illustration", "display_name": title,
            "overart_source": "cropped", "png": base64.b64encode(canvas).decode("ascii"),
        })
        self.assertEqual(201, cropped.status_code, cropped.text)
        provider.edit_overart_with_template.return_value = png(500, 700)
        templated = edit_from(cropped.json()["candidate"], digest, "Keep the cropped subject.",
                              overart_source="cropped", **patch_args)
        self.assertEqual(202, templated.status_code, templated.text)
        template_inputs = provider.edit_overart_with_template.call_args.kwargs
        self.assertEqual(template_inputs["image"], cleaned)
        self.assertEqual((504, 704), struct.unpack_from(">II", clean_artwork_png(template_inputs["template"]), 16))
        self.assertIn("second image is the reusable Amber Overframe layout", template_inputs["prompt"])
        self.assertIn("uniformly about 25 percent", template_inputs["prompt"])

        self.assertEqual(200, self.client.put(endpoint + "/theme", headers=auth, json={
            **revision, "theme": "Copper illustration",
        }).status_code)
        provider.generate_full_card.side_effect = [draft_bytes, revised_bytes]
        generated = self.client.post(endpoint + "/candidates/generate", headers=auth, json=key)
        self.assertEqual(202, generated.status_code, generated.text)
        generation_path = endpoint + "/candidates/" + generated.json()["candidate"]
        self.assertEqual({"status": "ready", "text_check_warning": True},
                         self.client.get(generation_path + "/status", headers=auth).json())
        self.assertEqual(200, self.client.put(generation_path + "/review", headers=auth, json={
            **revision, "approved": True, **review, "image_sha256": first_image["image_sha256"],
            "accept_text_check_warning": True,
        }).status_code)
        self.assertEqual(202, self.client.post(generation_path + "/retry", headers=auth, json=revision).status_code)
        self.assertEqual({"status": "ready"}, self.client.get(generation_path + "/status", headers=auth).json())
        retried = next(row for row in self.client.get(endpoint, headers=auth).json()["candidates"]
                       if row["id"] == generated.json()["candidate"])
        self.assertFalse(retried["approved"])
        self.assertNotIn("text_check_warning", retried)

    def test_full_card_ocr_checks_names_prose_and_decimals_outside_symbol_positions(self):
        from quorune.carddb import PrintedCardFace
        from server.deck_artwork_media import _transcript_matches

        face = {
            "name": "Reaper King", "mana_cost": "{2/W}{2/U}{2/B}{2/R}{2/G}",
            "type_line": "Legendary Artifact Creature — Scarecrow", "power": "6", "toughness": "6",
            "loyalty": None, "defense": None, "colors": [], "index": 0, "count": 1,
            "oracle_text": "({2/W} can be paid with any two mana or with {W}. This card's mana value is 10.)\n"
                           "Other Scarecrow creatures you control get +1/+1.\n"
                           "Whenever another Scarecrow you control enters, destroy target permanent.",
        }
        name = "Sung Jinwoo, Shadow Monarch"
        rows = (
            "Sung Jinwoo,Shadow Monarch 2* 26 2' 29", "Reaper King", face["type_line"],
            "( 2* can be paid with any two mana or with * .", "This card's mana value is 10.)",
            "Other Scarecrow creatures you control get +1/+1.",
            "Whenever another Scarecrow you control enters,", "destroy target permanent.", "6/6",
        )
        self.assertTrue(_transcript_matches(rows, PrintedCardFace.from_view(face), name))
        for position, replacement in (
            (0, "Sung Jinwoo, Shadow Monarch 3* 26 2' 29"), (1, "Reaper Queen"),
            (2, "Legendary Artifact Creature — Wizard"),
            (3, "( 2* can be paid with any ten mana or with * ."), (4, "This card's mana value is 11.)"),
            (5, "Other Scarecrow creatures you control get +1/+0."), (7, "destroy target land."), (8, "6/8"),
        ):
            with self.subTest(line=position):
                self.assertFalse(_transcript_matches((*rows[:position], replacement, *rows[position + 1:]), PrintedCardFace.from_view(face), name))
        renamed = PrintedCardFace.from_view({
            **face, "name": "Veyran, Voice of Duality", "mana_cost": "{1}{U}{R}",
            "oracle_text": "Veyran gets +1/+1. A card named Veyran, Voice of Duality keeps its name.",
        })
        renamed_header = ("The Dark Magicians 1", renamed.name, renamed.type_line)
        canonical = renamed.rules
        display = "The Dark Magicians gets +1/+1. A card named Veyran, Voice of Duality keeps its name."
        for rules in (canonical, display):
            self.assertTrue(_transcript_matches((*renamed_header, rules, "6/6"), renamed, "The Dark Magicians"))
        for invalid in (display.replace("+1/+1", "+2/+2"), display.replace("named Veyran, Voice of Duality",
                                                                          "named The Dark Magicians")):
            self.assertFalse(_transcript_matches((*renamed_header, invalid, "6/6"), renamed, "The Dark Magicians"))

        vanilla = {**face, "mana_cost": "{3}{B}", "oracle_text": ""}
        self.assertTrue(_transcript_matches(("Reaper King 3", vanilla["type_line"], "6/6"), PrintedCardFace.from_view(vanilla), None))
        self.assertFalse(_transcript_matches(("Reaper King", vanilla["type_line"], "6/6"), PrintedCardFace.from_view(vanilla), None))
        self.assertFalse(_transcript_matches(("Reaper King 4", vanilla["type_line"], "6/6"), PrintedCardFace.from_view(vanilla), None))
        self.assertTrue(_transcript_matches(("Reaper King 3", "O", vanilla["type_line"], "6/6"), PrintedCardFace.from_view(vanilla), None))
        self.assertTrue(_transcript_matches(("Reaper King", "3O", vanilla["type_line"], "6/6"), PrintedCardFace.from_view(vanilla), None))
        self.assertFalse(_transcript_matches(("Reaper King", "4O", vanilla["type_line"], "6/6"), PrintedCardFace.from_view(vanilla), None))

        long_name = "Blue-Eyes White Dragon, the White Phantom Beast"
        alternate_lines = ("Blue-Eyes White Dragon,", "the White Phantom Beast")
        expected = PrintedCardFace.from_view(vanilla)
        lower = (vanilla["type_line"], "6/6")
        for header in (
            (*alternate_lines, "3O", "Reaper King"),
            (*alternate_lines, "Reaper King 3O"),
            (*alternate_lines, "Reaper King", "3O"),
            (alternate_lines[0], "3O", alternate_lines[1], "Reaper King"),
            ("Blue-Eyes White Dragon,", "the White Phantom Beast 3O", "Reaper King"),
        ):
            self.assertTrue(_transcript_matches((*header, *lower), expected, long_name))
        for header in (
            ("Blue-Eyes White Dragon,", "the Phantom Beast", "Reaper King 3O"),
            (*alternate_lines, "Reaper Queen 3O"),
            (*alternate_lines, "Reaper King 4O"),
            (alternate_lines[0], "4O", alternate_lines[1], "Reaper King"),
            (*alternate_lines, "Reaper King 3O", "3O"),
        ):
            self.assertFalse(_transcript_matches((*header, *lower), expected, long_name))

        sliver = PrintedCardFace.from_view({**vanilla, "type_line": "Legendary Creature — Sliver"})
        for printed in ("[Legendary Creature/Sliver]", "[LEGENDARY CREATURE / SLIVER]"):
            self.assertTrue(_transcript_matches((*alternate_lines, "Reaper King 3O", printed, "6/6"),
                                                sliver, long_name))
        for printed in ("[Creature/Sliver]", "[Legendary Creature/Dragon]", "Legendary Creature/Sliver"):
            self.assertFalse(_transcript_matches((*alternate_lines, "Reaper King 3O", printed, "6/6"),
                                                 sliver, long_name))

        isolated = PrintedCardFace.from_view({**vanilla, "mana_cost": "{2}",
                                             "type_line": "Artifact Creature — Shapeshifter"})
        scanned = ("Cyber Dragon", "Reaper King", "ARTIFACT CREATURE/SHAPESHIFTER]", "6/6")
        self.assertFalse(_transcript_matches(scanned, isolated, "Cyber Dragon"))
        self.assertTrue(_transcript_matches(scanned, isolated, "Cyber Dragon", review_isolated_mana=True))
        for altered in (
            ("Cyber Dragon", "Reaper King 3", *scanned[2:]),
            ("Cyber Dragon", "Reaper King", "Creature/Shapeshifter]", "6/6"),
            ("Cyber Dragon", "Reaper King", scanned[2], "6/7"),
        ):
            self.assertFalse(_transcript_matches(altered, isolated, "Cyber Dragon", review_isolated_mana=True))

        colored = PrintedCardFace.from_view({**vanilla, "mana_cost": "{W}{U}{B}{R}{G}",
                                            "type_line": "Legendary Creature — Sliver"})
        self.assertTrue(_transcript_matches((*[line.upper() for line in alternate_lines], "OOOAOO", "REAPER KING",
                                            "[LEGENDARY CREATURE/SLIVER]", "6/6"), colored, long_name))
        self.assertFalse(_transcript_matches(("BLUE-EYES BLACK DRAGON,", "THE WHITE PHANTOM BEAST", "OOOAOO",
                                              "REAPER KING", "[LEGENDARY CREATURE/SLIVER]", "6/6"), colored, long_name))
        for cost in ("oooaeo", "OOOAOO"):
            self.assertTrue(_transcript_matches((*alternate_lines, cost, "Reaper King",
                                                "[Legendary Creature/Sliver]", "6/6"), colored, long_name))
        self.assertFalse(_transcript_matches((*alternate_lines, "ooo3o", "Reaper King",
                                             "[Legendary Creature/Sliver]", "6/6"), colored, long_name))

    def test_codex_artwork_requires_live_permission_before_generation_and_retry(self):
        import base64
        from dataclasses import replace
        from unittest.mock import Mock

        from quorune.deck import DeckDefinition, DeckEntry
        from server.app import _codex_artwork_environment

        root = Path(self.temp.name)
        binary = root / "codex.exe"
        binary.touch()
        pairing_file = root / "private-pairing.txt"
        code = "synthetic-pairing-" + "K" * 30
        pairing_file.write_text(code + "\n", encoding="ascii")
        environment = {"QUORUNE_ARTWORK_PROVIDER": "codex", "QUORUNE_ARTWORK_CODEX_BINARY": str(binary),
                       "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE": str(pairing_file)}
        self.settings = replace(self.settings, secure_cookies=True, artwork_codex=_codex_artwork_environment(environment))
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgCP0PAAGtAVWRWINUAAAAAElFTkSuQmCC")
        provider = Mock()
        provider.generate.side_effect = [RuntimeError("private child failure"), png]
        self.client.__exit__(None, None, None)
        with patch("server.app.CodexArtworkProvider", return_value=provider) as constructor:
            self.client = TestClient(create_app(self.settings), base_url="https://artwork.example.test")
            self.client.__enter__()
        self.assertEqual(binary, constructor.call_args.args[0].binary)
        self.assertNotIn(code, repr(constructor.call_args))

        runtime = self.client.app.state.runtime
        card = runtime.card_db.lookup("Forest", fuzzy=False)

        def creator(name, selector):
            tab = {"X-Commander-Tab": selector * 32}
            guest = self.client.post("/api/v1/guests", headers=tab, json={"display_name": name}).json()
            guest_id = guest["guest"]["guest_id"]
            room, _ = runtime.store.create_room(guest_id, seed=1)
            deck = DeckDefinition(name + " deck", [DeckEntry(card.name)], [])
            saved = runtime.store.save_deck(guest_id, room["room_id"], deck, fingerprint="test", preflight={})
            path = f"/api/v1/me/decks/{saved['deck_id']}/artwork"
            workspace = self.client.get(path, headers=tab).json()
            csrf = {**tab, "X-CSRF-Token": guest["csrf_token"]}
            self.assertEqual("codex", workspace["generation_provider"])
            self.assertFalse(workspace["generation_available"])
            return path, csrf, {"deck_revision": workspace["deck_revision"]}

        other, other_headers, other_revision = creator("Other creator", "b")
        path, headers, revision = creator("Artwork creator", "a")
        other_headers["X-CSRF-Token"] = headers["X-CSRF-Token"]
        generate = path + "/candidates/generate"
        prompt = {**revision, "oracle": card.oracle_id, "face": 0, "subject": "Sunlit branches"}
        self.assertEqual(200, self.client.put(path + "/theme", json={**revision, "theme": "A quiet forest"}, headers=headers).status_code)
        self.assertEqual(403, self.client.post(generate, json=prompt, headers=headers).status_code)
        self.assertEqual(403, self.client.post(path + "/batch/sample", json=revision, headers=headers).status_code)
        self.assertEqual([], self.client.get(path, headers=headers).json()["candidates"])
        provider.generate.assert_not_called()
        self.assertEqual(403, self.client.post(generate, json=prompt,
                                              headers={"X-Commander-Tab": headers["X-Commander-Tab"]}).status_code)
        owner = self.client.get("/api/v1/me", headers=headers).json()["guest"]["guest_id"]
        role_id = "e" * 32
        with runtime.store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?, ?, ?)",
                       (role_id, "Artwork creator", json.dumps(["deck.codex_artwork"])))
            db.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)", (owner, role_id))
        workspace = self.client.get(path, headers=headers)
        self.assertTrue(workspace.json()["generation_available"])
        self.assertNotIn(code, workspace.text)
        self.assertNotIn("set-cookie", workspace.headers)
        self.assertFalse(self.client.get(other, headers=other_headers).json()["generation_available"])
        foreign = self.client.post(other + "/candidates/generate", headers=other_headers, json={**prompt, **other_revision})
        self.assertEqual(403, foreign.status_code)
        self.assertEqual([], self.client.get(other, headers=other_headers).json()["candidates"])

        failed = self.client.post(generate, json=prompt, headers=headers)
        self.assertEqual(200, failed.status_code, failed.text)
        self.assertEqual("failed", failed.json()["status"])
        self.assertNotIn("private child failure", failed.text)
        retry = path + "/candidates/" + failed.json()["candidate"] + "/retry"
        with runtime.store._connection(write=True) as db:
            db.execute("DELETE FROM access_grants WHERE guest_id = ?", (owner,))
        self.assertEqual(403, self.client.post(retry, json=revision, headers=headers).status_code)
        provider.generate.assert_called_once_with(theme="A quiet forest", subject="Sunlit branches")
        with runtime.store._connection(write=True) as db:
            db.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)", (owner, role_id))
        ready = self.client.post(retry, json=revision, headers=headers)
        self.assertEqual({**failed.json(), "status": "ready"}, ready.json())
        self.assertEqual(2, provider.generate.call_count)

        def revoke_while_generating(**_):
            with runtime.store._connection(write=True) as db:
                db.execute("DELETE FROM access_grants WHERE guest_id = ?", (owner,))
            return png

        provider.generate.side_effect = revoke_while_generating
        cancelled = self.client.post(generate, json=prompt, headers=headers)
        self.assertEqual("failed", cancelled.json()["status"])
        self.assertEqual(3, provider.generate.call_count)
        self.assertFalse(self.client.get(path, headers=headers).json()["generation_available"])

    def test_codex_artwork_environment_is_exclusive_and_keeps_secrets_out_of_provider_settings(self):
        from server.app import _codex_artwork_environment
        from server.openai_artwork_provider import OpenAIArtworkSettings

        root = Path(self.temp.name)
        binary = root / "codex.exe"
        binary.touch()
        code_file = root / "pairing.txt"
        code = "C" * 43
        code_file.write_text(code, encoding="ascii")
        environment = {"QUORUNE_ARTWORK_PROVIDER": "codex", "QUORUNE_ARTWORK_CODEX_BINARY": str(binary),
                       "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE": str(code_file),
                       "QUORUNE_ARTWORK_OPENAI_API_KEY": "malformed\nignored in Codex mode"}
        settings, pairing = _codex_artwork_environment(environment)
        self.assertEqual((binary, None), (settings.binary, settings.model))
        self.assertIsNone(OpenAIArtworkSettings.from_environment(environment))
        self.assertNotIn(code, repr(pairing))
        from hashlib import sha256

        original = pairing.key
        self.assertEqual(sha256(code.encode("ascii")).digest(), original)
        self.assertNotIn(repr(original), repr(pairing))
        code_file.write_text("N" * 43, encoding="ascii")
        self.assertNotEqual(original, _codex_artwork_environment(environment)[1].key)
        self.assertIsNone(_codex_artwork_environment({**environment, "QUORUNE_ARTWORK_PROVIDER": "off"}))
        with self.assertRaisesRegex(ValueError, "QUORUNE_ARTWORK_CODEX_BINARY"):
            _codex_artwork_environment({**environment, "QUORUNE_ARTWORK_CODEX_BINARY": "relative.exe"})
        with self.assertRaisesRegex(ValueError, "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE"):
            _codex_artwork_environment({**environment, "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE": str(root / "missing")})
        code_file.write_text("p" * 131, encoding="ascii")
        with self.assertRaisesRegex(ValueError, "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE"):
            _codex_artwork_environment(environment)

    def test_openai_artwork_provider_settings_and_response_bounds(self):
        import base64
        from unittest.mock import Mock

        from server.deck_artwork_media import MAX_ARTWORK_BYTES
        from server.openai_artwork_provider import (
            ArtworkGenerationError, OpenAIArtworkProvider, OpenAIArtworkSettings,
        )

        self.assertIsNone(OpenAIArtworkSettings.from_environment({"QUORUNE_ARTWORK_OPENAI_API_KEY": "unused"}))
        self.assertIsNone(OpenAIArtworkSettings.from_environment({"QUORUNE_ARTWORK_PROVIDER": "off"}))
        for env in (
            {"QUORUNE_ARTWORK_PROVIDER": "custom"},
            {"QUORUNE_ARTWORK_PROVIDER": "openai"},
            {"QUORUNE_ARTWORK_PROVIDER": "openai", "QUORUNE_ARTWORK_OPENAI_API_KEY": "bad\r\nkey"},
        ):
            with self.subTest(env=env), self.assertRaises(ValueError):
                OpenAIArtworkSettings.from_environment(env)
        settings = OpenAIArtworkSettings.from_environment({
            "QUORUNE_ARTWORK_PROVIDER": "openai", "QUORUNE_ARTWORK_OPENAI_API_KEY": "test-secret-placeholder",
        })
        self.assertNotIn("test-secret-placeholder", repr(settings))
        transport = Mock()
        provider = OpenAIArtworkProvider(settings, transport=transport)
        for change in ({"theme": "x" * 4001}, {"theme": "leaf " * 201}, {"subject": "x" * 401},
                       {"reference": "x" * 121}, {"theme": " "}):
            with self.subTest(change=change), self.assertRaises(ArtworkGenerationError):
                provider.generate(**{"theme": "Fern", "subject": "Lamp", **change})
        transport.assert_not_called()

        transport.side_effect = lambda _key, _body, *, timeout, limit: b"x" * (limit + 1)
        with self.assertRaisesRegex(ArtworkGenerationError, "supported size"):
            provider.generate(theme="Fern", subject="")
        self.assertEqual(120, transport.call_args.kwargs["timeout"])
        transport.side_effect = None
        for malformed in (
            b'{"data":[{"url":"https://example.invalid/untrusted.png"}]}',
            b'{"data":[{"b64_json":"!"}]}',
            b'{"data":[{"b64_json":"eA=="},{"b64_json":"eQ=="}]}',
        ):
            transport.return_value = malformed
            with self.subTest(malformed=malformed), self.assertRaises(ArtworkGenerationError):
                provider.generate(theme="Fern", subject="")
        encoded = base64.b64encode(b"x" * (MAX_ARTWORK_BYTES + 1)).decode("ascii")
        transport.return_value = json.dumps({"data": [{"b64_json": encoded}]}).encode()
        with self.assertRaisesRegex(ArtworkGenerationError, "supported size"):
            provider.generate(theme="Fern", subject="")
        self.assertTrue(provider.slots.acquire(blocking=False))
        self.assertTrue(provider.slots.acquire(blocking=False))
        before = transport.call_count
        try:
            with self.assertRaisesRegex(ArtworkGenerationError, "busy"):
                provider.generate(theme="Fern", subject="")
            self.assertEqual(before, transport.call_count)
        finally:
            provider.slots.release()
            provider.slots.release()

    def test_openai_artwork_transport_pins_origin_and_caps_the_stream(self):
        from unittest.mock import MagicMock

        from server.openai_artwork_provider import ArtworkGenerationError, _https_image_transport

        connection = MagicMock()
        response = connection.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.getheader.return_value = None
        with patch("server.openai_artwork_provider.http.client.HTTPSConnection", return_value=connection) as client:
            response.read1.side_effect = [b"{", b"}", b""]
            self.assertEqual(b"{}", _https_image_transport("test-credential", b"{}", timeout=1.0, limit=8))
            client.assert_called_once_with("api.openai.com", timeout=1.0)
            method, path, payload, headers = connection.request.call_args.args
            self.assertEqual(("POST", "/v1/images/generations", b"{}"), (method, path, payload))
            self.assertEqual("Bearer test-credential", headers["Authorization"])
            self.assertEqual("identity", headers["Accept-Encoding"])
            self.assertTrue(connection.close.called)

            response.read1.side_effect = [b"123456789"]
            with self.assertRaisesRegex(ArtworkGenerationError, "supported size"):
                _https_image_transport("test-credential", b"{}", timeout=1.0, limit=8)
            response.read1.reset_mock()
            response.status = 302
            with self.assertRaises(ArtworkGenerationError):
                _https_image_transport("test-credential", b"{}", timeout=1.0, limit=8)
            response.read1.assert_not_called()
            connection.getresponse.side_effect = TimeoutError("private socket error")
            with self.assertRaisesRegex(TimeoutError, "^Artwork generation timed out"):
                _https_image_transport("test-credential", b"{}", timeout=1.0, limit=8)
            connection.request.reset_mock()
            scheduled = MagicMock()
            def expire_immediately(_seconds, interrupt):
                scheduled.start.side_effect = interrupt
                return scheduled

            with patch("server.openai_artwork_provider.Timer", side_effect=expire_immediately):
                with self.assertRaisesRegex(TimeoutError, "^Artwork generation timed out"):
                    _https_image_transport("test-credential", b"{}", timeout=1.0, limit=8)
            connection.request.assert_not_called()
            scheduled.cancel.assert_called_once()

    def test_match_artwork_authority_reads_only_the_current_original_public_face(self):
        from types import SimpleNamespace

        from quorune.match_artwork_subject import MatchArtworkSubject, projected_print_faces, visible_match_artwork_subject
        from quorune.continuous_effect_model import Layer
        from quorune.model import CardInstance, StackItem
        from quorune.projection import StateProjector
        from scripts.build_test_database import build_fixture_database

        path = Path(self.temp.name) / "match-artwork-faces.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/hand-library-redraw-cards.json"], path)
        with CardDatabase(path) as database:
            definition = database.lookup("Valakut Awakening // Valakut Stoneforge", fuzzy=False)
            card = CardInstance(
                object_id="original", ref="public-card", oracle_id=definition.oracle_id,
                printed_name=definition.name, owner="A", controller="B", zone="battlefield",
            )
            state = SimpleNamespace(
                cards={card.object_id: card}, continuous_effects=[], stack=[], pending_decision=None, pending_trigger_batches=[],
                game_over=False,
                players={seat: SimpleNamespace(in_game=True, stats={}) for seat in "ABC"},
            )
            session = SimpleNamespace(
                state=state, initial_checkpoint={"state": {"cards": {
                    card.object_id: {"owner": "A", "oracle_id": definition.oracle_id, "zone": "library"},
                }}},
                projector=StateProjector(database, state), engine=object(),
            )
            subject = lambda ref, face: visible_match_artwork_subject(session, ref, face)

            def keys(zone, face=0, *, top=False, viewer="pilot:B"):
                row = {"id": card.ref, "cid": card.oracle_id[:8], "n": card.printed_name, "face": face}
                public = {"players": {"A": {zone: [row], "public_top": top}}}
                return projected_print_faces(session, public, {}, viewer)

            self.assertFalse(keys("bf", viewer="spectator"))
            self.assertFalse(keys("hand"))
            self.assertEqual(keys("bf"), ((card.ref, "A", (definition.oracle_id, 0, None)),))
            with patch("quorune.match_artwork_subject.active_resolution_effects",
                       return_value=[SimpleNamespace(layer=Layer.COPY)]):
                self.assertFalse(keys("bf"))
            card.zone = "library"
            state.players["A"].zones = {"library": [card.object_id]}
            self.assertIsNone(subject(card.ref, 0))
            session.projector.library_top_visibility_resolver = lambda seat, viewer: viewer == "A"
            self.assertIsNone(visible_match_artwork_subject(session, card.ref, 0, "A"))
            self.assertIsNone(subject(card.ref, 0))
            session.projector.library_top_visibility_resolver = lambda seat, viewer: seat == "A"
            self.assertEqual(MatchArtworkSubject("A", definition.oracle_id, 0), subject(card.ref, 0))
            self.assertFalse(keys("known_top"))
            self.assertTrue(keys("known_top", top=True))
            self.assertIsNone(subject(card.ref, 1))
            state.players["A"].zones["library"].append("new-top")
            self.assertFalse(keys("known_top", top=True))
            self.assertIsNone(subject(card.ref, 0))
            state.players["A"].zones["library"].pop()
            session.projector.library_top_visibility_resolver = None
            self.assertIsNone(subject(card.ref, 0))
            card.zone = "battlefield"
            self.assertEqual(MatchArtworkSubject("A", definition.oracle_id, 0), subject(card.ref, 0))
            self.assertIsNone(subject(card.ref, 1))
            card.active_face = "Valakut Stoneforge"
            self.assertFalse(keys("bf", 0))
            self.assertTrue(keys("bf", 1))
            self.assertIsNone(subject(card.ref, 0))
            self.assertEqual(MatchArtworkSubject("A", definition.oracle_id, 1), subject(card.ref, 1))
            card.face_down = True
            self.assertFalse(keys("bf", 1))
            self.assertIsNone(subject(card.ref, 1))
            card.face_down = False
            card.zone = "hand"
            self.assertFalse(keys("known_hand", 1))
            self.assertIsNone(subject(card.ref, 1))
            self.assertIsNone(visible_match_artwork_subject(session, card.ref, 1, "B"))
            self.assertEqual(MatchArtworkSubject("A", definition.oracle_id, 1, public=False),
                             visible_match_artwork_subject(session, card.ref, 1, "A"))
            card.revealed_to = ["B"]
            self.assertTrue(keys("known_hand", 1))
            self.assertFalse(keys("known_hand", 1, viewer="pilot:C"))
            revealed = visible_match_artwork_subject(session, card.ref, 1, "B")
            self.assertEqual(MatchArtworkSubject("A", definition.oracle_id, 1, public=False, other_visible_hand=True), revealed)
            self.assertTrue(revealed.allows_shared_artwork)
            self.assertIsNone(visible_match_artwork_subject(session, card.ref, 1, "C"))
            self.assertIsNone(subject(card.ref, 1))
            state.players["B"].in_game = False
            self.assertIsNone(visible_match_artwork_subject(session, card.ref, 1, "B"))
            card.face_down = True
            self.assertIsNone(visible_match_artwork_subject(session, card.ref, 1, "A"))
            card.face_down = False
            card.zone = "stack"
            state.stack.append(StackItem("spell", "S1", "spell", "B", card.printed_name, card_object_id=card.object_id))
            self.assertEqual(MatchArtworkSubject("A", definition.oracle_id, 1), subject("S1", 1))
            card.face_down = True
            self.assertIsNone(subject("S1", 1))
            card.face_down = False
            state.stack.clear()
            card.zone = "graveyard"
            self.assertEqual(MatchArtworkSubject("A", definition.oracle_id, 1), subject(card.ref, 1))
            card.zone = "battlefield"
            card.ref = "new-public-card"
            self.assertIsNone(subject("public-card", 1))
            session.initial_checkpoint["state"]["cards"].clear()
            self.assertFalse(keys("bf", 1))
            self.assertIsNone(subject(card.ref, 1))

    def test_match_preview_marks_absent_art_only_for_an_authorized_card(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2)
        base = f"/api/v1/games/{game_id}"
        cards = self.client.get(f"{base}/state?full=true", headers=self.auth(tokens[0])).json()["packet"]["state"]["players"]["A"]
        missing = self.client.get(f"{base}/artwork/image", headers=self.auth(tokens[1]), params={
            "reference": cards["cmd"][0]["id"], "face": 0, "preview": True,
        })
        self.assertEqual(200, missing.status_code)
        self.assertEqual({"png": None, "missing": True}, missing.json())

        hidden = self.client.get(f"{base}/artwork/image", headers=self.auth(tokens[1]), params={
            "reference": cards["hand"][0]["id"], "face": 0, "preview": True,
        })
        self.assertEqual(200, hidden.status_code)
        self.assertEqual({"png": None}, hidden.json())

    def test_discord_provider_exchange_pins_endpoint_credentials_scope_and_callback(self):
        from urllib.parse import parse_qs
        from server.discord_auth import DiscordOAuthSettings, exchange_discord_identity

        settings = DiscordOAuthSettings(
            "198765432109876543", "placeholder", "https://quorune.test/api/v1/auth/discord/callback",
        )
        with patch("server.discord_auth._provider_json", side_effect=[
            {"access_token": "fake-token", "token_type": "Bearer"},
            {"id": "123456789012345678", "username": "player", "global_name": " Play Tester "},
        ]) as provider:
            identity = exchange_discord_identity(settings, code="mock-code", verifier="test-verifier")
        token_request, user_request = [call.args[0] for call in provider.call_args_list]
        self.assertEqual("https://discord.com/api/oauth2/token", token_request.full_url)
        self.assertEqual("https://discord.com/api/v10/users/@me", user_request.full_url)
        self.assertTrue(token_request.get_header("Authorization").startswith("Basic "))
        self.assertEqual({
            "grant_type": ["authorization_code"], "code": ["mock-code"],
            "redirect_uri": [settings.callback], "code_verifier": ["test-verifier"],
        }, parse_qs(token_request.data.decode("ascii")))
        self.assertEqual("Bearer fake-token", user_request.get_header("Authorization"))
        self.assertEqual(("123456789012345678", "Play Tester"), (identity.provider_id, identity.display_name))

    def test_table_settings_migrates_existing_version_one_database_without_recreating_guests(self):
        from quorune.persistence import SQLITE_SCHEMA
        from server.store import ServerStore, token_hash

        legacy = Path(self.temp.name) / "legacy-v1.sqlite3"
        guest_id, token = "3" * 32, "existing-bearer"
        with closing(sqlite3.connect(legacy)) as connection:
            connection.executescript(SQLITE_SCHEMA)
            connection.execute("INSERT INTO server_schema_migrations(version) VALUES (1)")
            connection.execute(
                "INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                (guest_id, token_hash(token), "Legacy pilot", "2020-01-01T00:00:00+00:00", "2099-01-01T00:00:00+00:00"),
            )
            connection.commit()

        store = ServerStore(legacy)
        self.assertEqual(guest_id, store.authenticate(token)["guest_id"])
        self.assertEqual({"guest_id": guest_id, "preferences": None, "colors": None}, store.table_settings(guest_id))
        ServerStore(legacy)
        with closing(sqlite3.connect(legacy)) as connection:
            versions = connection.execute("SELECT version FROM server_schema_migrations WHERE version <= 2 ORDER BY version").fetchall()
        self.assertEqual([(1,), (2,)], versions)

    def test_table_settings_are_durable_scope_checked_and_merge_independent_edits(self):
        from server.table_settings import account_priority_defaults

        first, _ = self.guest("Settings pilot A")
        second, _ = self.guest("Settings pilot B")
        first_headers, second_headers = self.auth(first), self.auth(second)
        endpoint = "/api/v1/me/table-preferences"
        first_id = self.client.get("/api/v1/me", headers=first_headers).json()["guest"]["guest_id"]
        second_id = self.client.get("/api/v1/me", headers=second_headers).json()["guest"]["guest_id"]

        unconfigured = self.client.get(endpoint, headers=first_headers)
        self.assertEqual("no-store", unconfigured.headers["Cache-Control"])
        self.assertEqual({"guest_id": first_id, "preferences": None, "colors": None}, unconfigured.json())
        updated = self.client.patch(endpoint, headers=first_headers, json={
            "guest_id": first_id, "preferences": {"autoPass": False, "handWidth": 41},
            "colors": {"accent": "#FFFFFF", "background": "#123AbC"},
        })
        self.assertEqual(200, updated.status_code, updated.text)
        self.assertEqual({"accent": "#ffffff", "background": "#123abc"}, updated.json()["colors"])
        merged = self.client.patch(endpoint, headers=first_headers, json={
            "guest_id": first_id, "preferences": {"priorityStops": ["draw"], "seatPatterns": True, "holdNewSpells": False,
                                                "holdNewAbilities": True, "holdTargetedCreatures": False, "holdOpponentAttacks": True},
        })
        self.assertEqual(200, merged.status_code, merged.text)
        self.assertEqual({"autoPass": False, "handWidth": 41, "priorityStops": ["draw"], "seatPatterns": True,
                          "holdNewSpells": False, "holdNewAbilities": True, "holdTargetedCreatures": False, "holdOpponentAttacks": True},
                         merged.json()["preferences"])
        self.assertTrue(account_priority_defaults({"autoPass": True, "holdOpponentAttacks": True}).preserve_empty)
        self.assertFalse(account_priority_defaults({"autoPass": True, "holdOpponentAttacks": False}).preserve_empty)

        wrong_owner = self.client.patch(endpoint, headers=second_headers, json={
            "guest_id": first_id, "preferences": {"autoPass": True},
        })
        self.assertEqual(403, wrong_owner.status_code)
        self.assertEqual({"guest_id": second_id, "preferences": None, "colors": None},
                         self.client.get(endpoint, headers=second_headers).json())
        for bad in ({"handWidth": True}, {"privateDeck": "artifact"}, {"priorityStops": ["unknown"]}, {"seatPatterns": "true"},
                    {"holdNewSpells": "true"}, {"holdOpponentAttacks": 1}):
            with self.subTest(bad=bad):
                invalid = self.client.patch(endpoint, headers=first_headers,
                    json={"guest_id": first_id, "preferences": bad})
                self.assertEqual(422, invalid.status_code, invalid.text)

        self.restart_client()
        self.assertEqual(401, self.client.get(endpoint).status_code)
        self.assertEqual(merged.json(), self.client.get(endpoint, headers=first_headers).json())

    def test_table_settings_browser_session_is_protected_by_tab_auth_and_csrf(self):
        endpoint = "/api/v1/me/table-preferences"
        tab_headers = {"X-Commander-Tab": "1" * 32}
        issued = self.client.post("/api/v1/guests", headers=tab_headers, json={"display_name": "Browser pilot"})
        payload = issued.json()
        self.assertNotIn("access_token", payload)
        guest_id = payload["guest"]["guest_id"]
        changes = {"guest_id": guest_id, "preferences": {"holdNewStack": True}}
        self.assertEqual(403, self.client.patch(endpoint, headers=tab_headers, json=changes).status_code)
        accepted = self.client.patch(endpoint,
            headers={**tab_headers, "X-CSRF-Token": payload["csrf_token"]}, json=changes)
        self.assertEqual(200, accepted.status_code, accepted.text)
        self.assertEqual({"holdNewStack": True}, self.client.get(endpoint, headers=tab_headers).json()["preferences"])
        self.assertEqual(401, self.client.get(endpoint, headers={"X-Commander-Tab": "2" * 32}).status_code)

    def _insert_community_record(self, room_id, game_id, *, status, winner=None, draw=False):
        record_path = self.settings.game_root / game_id
        record_path.mkdir(parents=True)
        (record_path / "manifest.json").write_text(json.dumps({
            "game_id": game_id, "status": status, "winner": winner, "draw": draw,
            "schema_version": RECORD_SCHEMA_VERSION, "engine_version": ENGINE_VERSION,
            "private_probe": "private artifact cannot appear in public APIs",
        }), encoding="utf-8")
        with closing(sqlite3.connect(self.settings.database)) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 0, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')
                    """,
                    (game_id, room_id, status, str(record_path)),
                )

    def test_public_spectator_delay_settings_are_retired_on_restart(self):
        owner_token, _ = self.guest("Public host")
        host = self.auth(owner_token)
        opened = self.client.post("/api/v1/rooms", headers=host, json={"visibility": "public"}).json()
        room_id = opened["room"]["room_id"]
        endpoint = f"/api/v1/rooms/{room_id}/spectator-delay"
        with self.client.app.state.runtime.store._connection(write=True) as connection:
            connection.execute(
                "INSERT INTO room_spectator_delay (room_id, delay_seconds) VALUES (?, 5)", (room_id,),
            )
        self.restart_client()
        room = self.client.get(f"/api/v1/rooms/{room_id}", headers=host)
        self.assertEqual(200, room.status_code, room.text)
        self.assertNotIn("spectator_delay_seconds", room.json()["room"])
        response = self.client.put(endpoint, headers={**host, "Origin": "http://testserver"},
                                   json={"delay_seconds": 5})
        self.assertEqual(405, response.status_code)

    def test_delayed_viewer_waits_without_learning_live_actor_build_failure(self):
        from server.app import GameRulesBuildRequired
        from server.spectator_delay import configure_spectator_delay

        host_token, _ = self.guest("Warm-up host")
        viewer_token, _ = self.guest("Warm-up watcher")
        runtime = self.client.app.state.runtime
        store = runtime.store
        host_id = store.authenticate(host_token)["guest_id"]
        viewer_id = store.authenticate(viewer_token)["guest_id"]
        room, _ = store.create_room(host_id, seed=19, player_count=2, visibility="public")
        configure_spectator_delay(store, room["room_id"], host_id, 5)
        game_id = "f" * 32
        self._insert_community_record(room["room_id"], game_id, status="active")
        store.watch_public_game(game_id, viewer_id)

        attempted, release = Event(), Event()

        async def unavailable(_game_id):
            attempted.set()
            if not await asyncio.to_thread(release.wait, 8):
                raise AssertionError("The held viewer waited on live actor hydration.")
            raise GameRulesBuildRequired()

        game = f"/api/v1/games/{game_id}"
        with patch.object(runtime, "actor", side_effect=unavailable) as load:
            try:
                for suffix in ("", "/state?full=true", "/events?after=0", "/events/history"):
                    response = self.client.get(game + suffix, headers=self.auth(viewer_token))
                    self.assertEqual(425, response.status_code, response.text)
                    self.assertEqual("spectator_delay_waiting", response.json()["detail"]["code"])
                    self.assertNotIn("game_rules_build_required", response.text)
                self.assertTrue(attempted.wait(5))
                with self.client.websocket_connect(
                    game + "/stream", headers={"Origin": "http://testserver", "Cookie": f"{COOKIE_NAME}={viewer_token}"},
                ) as socket:
                    self.assertEqual({"type": "spectator_delay_waiting"}, socket.receive_json())
                self.assertEqual(1, load.await_count)
            finally:
                release.set()
            owner = self.client.get(game, headers=self.auth(host_token))
            self.assertEqual(409, owner.status_code, owner.text)
            self.assertEqual("game_rules_build_required", owner.json()["detail"]["code"])

    def test_game_reconnect_excludes_system_codex_and_spectator_streams(self):
        store = self.client.app.state.runtime.store
        guests = [self.guest(name)[0] for name in ("Human A", "System B", "Codex C", "Human D", "Viewer")]
        owner, system, codex, human, viewer = [store.authenticate(token)["guest_id"] for token in guests]
        room, invite = store.create_room(owner, seed=5, player_count=4, visibility="public")
        for seat, guest_id in zip("BCD", (system, codex, human), strict=True):
            store.join_room(guest_id, invite_code=invite, seat=seat)
        store.join_spectator(viewer, invite_code=invite)
        game_id = "e" * 32
        self._insert_community_record(room["room_id"], game_id, status="active")
        with store._connection(write=True) as connection:
            connection.execute("UPDATE guest_sessions SET is_system_account=1 WHERE guest_id=?", (system,))
            connection.execute("""
                INSERT INTO room_codex_seats(room_id, seat, model, reasoning_effort, ultrafast, call_limit, instructions)
                VALUES (?, 'C', 'fixture', 'medium', 0, 1, '')
            """, (room["room_id"],))

        expected = {HumanGameSeat(game_id, owner, "A"), HumanGameSeat(game_id, human, "D")}
        self.assertEqual(expected, current_human_game_seats(store, game_id))
        live_changes = []
        presence = GameReconnectPresence(live_changes.append, schedule=lambda *_: SimpleNamespace(cancel=lambda: None))
        for guest, seat, principal in (
            (system, "B", "pilot:B"), (codex, "C", "pilot:C"), (viewer, None, "spectator"),
        ):
            watcher = BrowserGameReconnect(presence, store, game_id, guest, seat, "tab")
            watcher.observe(principal)
            watcher.transport_lost()
            watcher.finish(lambda: None)
        self.assertEqual([], live_changes)
        self.assertEqual([], presence.seats_for_game(store, game_id))

        former_pilot = BrowserGameReconnect(presence, store, game_id, human, "D", "tab")
        former_pilot.observe("pilot:D")
        former_pilot.observe("spectator")
        former_pilot.transport_lost()
        former_pilot.finish(lambda: None)
        self.assertEqual([], presence.seats_for_game(store, game_id))

        stream = BrowserGameReconnect(presence, store, game_id, owner, "A", "tab")
        stream.observe("pilot:A")
        stream.transport_lost()
        stream.finish(lambda: None)
        self.assertEqual(["A"], presence.seats_for_game(store, game_id))
        self.assertEqual((room["room_id"], "A"), store.game_access(game_id, owner))
        store.update_game_state(game_id, 0, "aborted")
        self.assertEqual([], presence.seats_for_game(store, game_id))
        presence.close()

    def test_public_game_browse_is_authenticated_and_never_grants_a_seat_or_private_game_access(self):
        from server.store import StoreForbidden

        owner, _ = self.guest("Public host")
        watcher, _ = self.guest("Public observer")
        host, observer = self.auth(owner), self.auth(watcher)
        public_room = self.client.post("/api/v1/rooms", headers=host, json={}).json()["room"]
        private_room = self.client.post("/api/v1/rooms", headers=host, json={"visibility": "invite"}).json()["room"]
        self.assertEqual(("public", "invite"), (public_room["visibility"], private_room["visibility"]))
        public_game, private_game, finished_game = "1" * 32, "2" * 32, "3" * 32
        self._insert_community_record(public_room["room_id"], public_game, status="active")
        self._insert_community_record(private_room["room_id"], private_game, status="paused")
        finished_room = self.client.post("/api/v1/rooms", headers=host, json={}).json()["room"]
        self._insert_community_record(finished_room["room_id"], finished_game, status="complete", winner="A")
        endpoint = "/api/v1/public/games"
        self.client.cookies.clear()
        self.assertEqual(401, self.client.get(endpoint).status_code)
        rows = {row["game_id"]: row for row in self.client.get(endpoint, headers=observer).json()["games"]}
        self.assertEqual({public_game: "public", private_game: "invite"},
                         {game_id: row["visibility"] for game_id, row in rows.items()})
        fields = {"game_id", "created_at", "status", "format_profile", "seat_count", "host", "visibility", "can_rejoin"}
        self.assertEqual(fields, set(rows[public_game]))
        self.assertEqual(fields, set(rows[private_game]))
        self.assertEqual("Public host", rows[public_game]["host"])
        self.assertEqual("", rows[private_game]["host"])
        self.assertTrue(all(not row["can_rejoin"] for row in rows.values()))
        owned = self.client.get(endpoint, headers=host).json()["games"]
        self.assertTrue(all(row["can_rejoin"] for row in owned))
        self.assertEqual([], self.client.get(endpoint + "/" + finished_game, headers=host).json()["games"])
        profile = self.client.get("/api/v1/me/profile", headers=host).json()["games"]
        self.assertEqual("complete", next(row["status"] for row in profile if row["game_id"] == finished_game))
        self.assertEqual([rows[private_game]],
                         self.client.get(endpoint + "/" + private_game, headers=observer).json()["games"])
        self.assertEqual(404, self.client.post(endpoint + "/" + private_game + "/watch", headers=observer).status_code)
        admitted = self.client.post(endpoint + "/" + public_game + "/watch", headers=observer)
        self.assertEqual({"game_id": public_game, "room_id": public_room["room_id"]}, admitted.json())

        store = self.client.app.state.runtime.store
        watcher_id = self.client.get("/api/v1/me", headers=observer).json()["guest"]["guest_id"]
        self.assertEqual("spectator", store.game_membership(public_game, watcher_id)["role"])
        watched_room = self.client.get("/api/v1/rooms/" + public_room["room_id"], headers=observer).json()["room"]
        self.assertEqual("", watched_room["owner_guest_id"])
        self.assertTrue(all(seat["guest_id"] is None and seat["deck"] is None for seat in watched_room["seats"]))
        with self.assertRaises(StoreForbidden):
            store.game_access(public_game, watcher_id)
        with self.assertRaises(StoreForbidden):
            store.game_membership(private_game, watcher_id)

    def test_profile_includes_only_own_recent_seats_and_closed_authoritative_outcomes(self):
        owner, _ = self.guest("Profile pilot")
        watcher, _ = self.guest("Other pilot")
        host, observer = self.auth(owner), self.auth(watcher)
        for game_id, status, winner, draw in (
            ("3" * 32, "complete", "A", False),
            ("4" * 32, "complete", "B", False),
            ("5" * 32, "complete", None, True),
            ("6" * 32, "active", None, False),
        ):
            room = self.client.post("/api/v1/rooms", headers=host, json={}).json()["room"]
            self._insert_community_record(room["room_id"], game_id, status=status, winner=winner, draw=draw)
        endpoint = "/api/v1/me/profile"
        profile = self.client.get(endpoint, headers=host)
        self.assertEqual(200, profile.status_code, profile.text)
        self.assertEqual("no-store", profile.headers["Cache-Control"])
        self.assertEqual({"games": 4, "wins": 1, "losses": 1, "draws": 1}, profile.json()["stats"])
        self.assertEqual({"3" * 32: "win", "4" * 32: "loss", "5" * 32: "draw", "6" * 32: None},
                         {row["game_id"]: row["outcome"] for row in profile.json()["games"]})
        self.assertNotIn("private_probe", profile.text)
        self.assertNotIn("record_path", profile.text)
        self.assertTrue(all(row["player_count"] is None and row["deck"] is None for row in profile.json()["games"]))
        self.assertEqual([], self.client.get(endpoint, headers=observer).json()["games"])

    def test_profile_lifetime_results_are_bounded_durable_and_scoped_to_the_account(self):
        from server.community_games import read_profile_outcome
        from server.discord_auth import DiscordIdentity

        store = self.client.app.state.runtime.store

        def account(provider_id):
            original, _ = self.guest("Same display name")
            state, _ = store.create_discord_attempt(tab_id="a" * 32, link_credential=original)
            return self.auth(store.discord_guest(DiscordIdentity(provider_id, "Same display name"),
                                                  attempt=store.consume_discord_attempt(state)))

        owner = account("9007199254740992")
        other = account("9007199254740993")

        def record(index, headers, *, status="complete", winner=None, draw=False):
            # Historical games were created in separate rate-limit windows.
            with patch("server.site_controls.time", return_value=1000 + 61 * index):
                room = self.client.post("/api/v1/rooms", headers=headers, json={})
            self.assertEqual(201, room.status_code, room.text)
            game_id = f"{index:032x}"
            self._insert_community_record(room.json()["room"]["room_id"], game_id, status=status, winner=winner, draw=draw)
            return game_id

        for index in range(16):
            record(index, owner, winner="A" if index < 10 else "B" if index < 14 else None, draw=index >= 14)
        missing_id = record(16, owner)
        record(17, owner, winner="B")
        record(18, owner, status="aborted")
        record(19, owner, status="active")
        record(20, other, winner="A")
        profile = "/api/v1/me/profile"

        with patch("server.store.read_profile_outcome", side_effect=AssertionError("summary indexed outcomes")):
            overview = self.client.get(profile, params={"availability": "summary"}, headers=owner)
        self.assertEqual(200, overview.status_code, overview.text)
        self.assertEqual(18, overview.json()["lifetime"]["pending"])
        self.assertEqual(12, len(overview.json()["games"]))
        self.assertTrue(all(row["outcome"] is None for row in overview.json()["games"]))

        with patch("server.store.read_profile_outcome", wraps=read_profile_outcome) as reader:
            first = self.client.get(profile, headers=owner).json()
            self.assertEqual(16, reader.call_count)
            self.assertEqual(12, len(first["games"]))
            self.assertEqual({"completed": 16, "wins": 10, "losses": 4, "draws": 2, "pending": 2,
                              "unavailable": 0, "aborted": 1, "unfinished": 1}, first["lifetime"])
            final = self.client.get(profile, headers=owner).json()["lifetime"]
            self.assertEqual(18, reader.call_count)
            self.assertEqual({"completed": 17, "wins": 10, "losses": 5, "draws": 2, "pending": 0,
                              "unavailable": 1, "aborted": 1, "unfinished": 1}, final)
            separate = self.client.get(profile, headers=other).json()
            self.assertEqual(19, reader.call_count)
            self.assertEqual(1, len(separate["games"]))
            self.assertEqual({"completed": 1, "wins": 1, "losses": 0, "draws": 0, "pending": 0,
                              "unavailable": 0, "aborted": 0, "unfinished": 0}, separate["lifetime"])
            self.assertNotIn(missing_id, json.dumps(separate))

        self.restart_client()
        with patch("server.store.read_profile_outcome", side_effect=AssertionError("record already checked")):
            self.assertEqual(final, self.client.get(profile, headers=owner).json()["lifetime"])
        with closing(sqlite3.connect(self.settings.database)) as connection, connection:
            connection.execute("UPDATE profile_game_outcomes SET checked_at = ? WHERE game_id = ?",
                               ("2000-01-01T00:00:00+00:00", missing_id))
        manifest = self.settings.game_root / missing_id / "manifest.json"
        manifest.write_text(json.dumps({"game_id": missing_id, "status": "complete", "winner": "A"}), encoding="utf-8")
        with patch("server.store.read_profile_outcome", wraps=read_profile_outcome) as reader:
            recovered = self.client.get(profile, headers=owner).json()["lifetime"]
            self.assertEqual({**final, "completed": 18, "wins": 11, "unavailable": 0}, recovered)
            self.assertEqual(recovered, self.client.get(profile, headers=owner).json()["lifetime"])
            self.assertEqual(1, reader.call_count)

    def test_profile_attributes_only_the_viewers_submitted_deck_and_started_roster(self):
        from quorune.deck import DeckDefinition, DeckEntry

        owner, _ = self.guest("History owner")
        peer, _ = self.guest("History peer")
        third, _ = self.guest("History third seat")
        host, participant, third_seat = self.auth(owner), self.auth(peer), self.auth(third)
        store = self.client.app.state.runtime.store
        owner_id = store.authenticate(owner)["guest_id"]
        peer_id = store.authenticate(peer)["guest_id"]

        def played_table(size, game_id, name, commander):
            created = self.client.post("/api/v1/rooms", headers=host, json={"player_count": 2 if size == 2 else 4})
            self.assertEqual(201, created.status_code, created.text)
            room = created.json()
            room_id = room["room"]["room_id"]
            for seat, headers in list(zip("BC", (participant, third_seat), strict=True))[:size - 1]:
                joined = self.client.post("/api/v1/rooms/join", headers=headers,
                                          json={"invite_code": room["invite_code"], "seat": seat})
                self.assertEqual(200, joined.status_code, joined.text)
            own_deck = DeckDefinition(name, [DeckEntry(commander, 1, "commander")], [commander])
            peer_deck = DeckDefinition("Peer private list", [DeckEntry("Mishra, Eminent One", 1, "commander")],
                                       ["Mishra, Eminent One"])
            original = store.save_deck(owner_id, room_id, own_deck, fingerprint=name, preflight={})
            opposing = store.save_deck(peer_id, room_id, peer_deck, fingerprint="peer", preflight={})
            with store._connection(write=True) as connection:
                connection.execute("UPDATE rooms SET status = 'started' WHERE room_id = ?", (room_id,))
            self._insert_community_record(room_id, game_id, status="complete", winner="A")
            return original["deck_id"], opposing["deck_id"]

        duel, peer_duel = played_table(2, "a" * 32, "Original duel revision", "Zimone and Dina")
        pod, peer_pod = played_table(3, "b" * 32, "Original pod revision", "Yargle and Multani")
        store.delete_saved_deck(owner_id, duel)
        endpoint = "/api/v1/me/profile"
        owner_response = self.client.get(endpoint, headers=host)
        self.assertEqual(200, owner_response.status_code, owner_response.text)
        games = {game["game_id"]: game for game in owner_response.json()["games"]}
        self.assertEqual(("commander_duel", 2), (games["a" * 32]["format_profile"], games["a" * 32]["player_count"]))
        self.assertEqual(("commander_multiplayer", 3), (games["b" * 32]["format_profile"], games["b" * 32]["player_count"]))
        self.assertEqual({"id": duel, "name": "Original duel revision", "commanders": ["Zimone and Dina"]},
                         games["a" * 32]["deck"])
        self.assertEqual({"id": pod, "name": "Original pod revision", "commanders": ["Yargle and Multani"]},
                         games["b" * 32]["deck"])
        self.assertNotIn("Peer private list", owner_response.text)
        self.assertNotIn(peer_duel, owner_response.text)
        self.assertNotIn(peer_pod, owner_response.text)
        self.assertEqual(2, owner_response.json()["lifetime"]["wins"])
        peer_response = self.client.get(endpoint, headers=participant).json()
        self.assertEqual({peer_duel, peer_pod}, {row["deck"]["id"] for row in peer_response["games"]})
        self.assertEqual(2, peer_response["lifetime"]["losses"])
        unsubmitted, = self.client.get(endpoint, headers=third_seat).json()["games"]
        self.assertEqual(3, unsubmitted["player_count"])
        self.assertIsNone(unsubmitted["deck"])

    def test_deck_library_removal_migrates_existing_database(self):
        from quorune.deck import DeckEntry, DeckDefinition
        from server.store import ServerStore, utc_now

        database = Path(self.temp.name) / "older-library.sqlite3"
        deck = DeckDefinition("Previously saved", [DeckEntry("Mountain", 99)], [])
        stamp = utc_now()
        schema = (ROOT / "migrations" / "0001_server.sql").read_text(encoding="utf-8")
        with closing(sqlite3.connect(database)) as connection, connection:
            connection.executescript(schema)
            connection.execute(
                "INSERT INTO guest_sessions (guest_id, token_hash, display_name, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                ("prior-owner", "token-hash", "Prior owner", stamp, stamp),
            )
            connection.execute(
                "INSERT INTO decks (deck_id, owner_guest_id, name, deck_list_fingerprint, definition_json, preflight_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("prior-deck", "prior-owner", deck.name, "fingerprint", json.dumps(deck.to_dict()), "{}", stamp),
            )
        store = ServerStore(database)
        self.assertEqual("prior-deck", store.saved_decks("prior-owner")[0]["id"])
        self.assertEqual(deck.to_dict(), store.saved_deck("prior-owner", "prior-deck").to_dict())
        store.delete_saved_deck("prior-owner", "prior-deck")

        reopened = ServerStore(database)
        self.assertEqual([], reopened.saved_decks("prior-owner"))
        with closing(sqlite3.connect(database)) as connection:
            self.assertEqual((5,), connection.execute(
                "SELECT version FROM server_schema_migrations WHERE version = 5",
            ).fetchone())
            definition, removed_at = connection.execute(
                "SELECT definition_json, library_removed_at FROM decks WHERE deck_id = 'prior-deck'",
            ).fetchone()
        self.assertEqual(deck.to_dict(), json.loads(definition))
        self.assertTrue(removed_at)

    def test_public_card_name_suggestions_are_commander_faces_only(self):
        owner, _ = self.guest("Name picker")

        def names(query, scope="any"):
            response = self.client.post("/api/v1/me/card-names", headers=self.auth(owner),
                                        json={"query": query, "scope": scope})
            self.assertEqual(200, response.status_code, response.text)
            return response.json()["names"]

        self.assertEqual(["Sol Ring"], names("Sol Ring"))
        self.assertEqual([], names("A-Lantern of Revealing"))
        self.assertIn("Agadeem, the Undercrypt", names("Agadeem", "land"))
        self.assertEqual(["Agadeem's Awakening"], names("Agadeem's Awakening", "nonland"))
        self.assertNotIn("Agadeem, the Undercrypt", names("Agadeem", "nonland"))

    def test_library_workspace_saves_private_immutable_drafts_without_a_room(self):
        workspace = "/api/v1/me/decks/draft"
        search = "/api/v1/me/deck-editor/search"
        owner, _ = self.guest("Workspace owner")
        outsider, _ = self.guest("Workspace outsider")
        auth = self.auth(owner)
        entries = [
            {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander", "tags": []},
            {"name": "Mountain", "quantity": 99, "board": "mainboard", "tags": [" Mana ", " Mana "],
             "printing": {"set_code": "m21", "collector_number": "269", "language": "ja", "finish": "foil"}},
        ]
        found = self.client.get(search, headers=auth, params={"query": "Tin Street Kingpin"})
        self.assertEqual(200, found.status_code, found.text)
        self.assertEqual("Krenko, Tin Street Kingpin", found.json()["cards"][0]["name"])
        self.assertEqual(["R"], found.json()["cards"][0]["color_identity"])

        body = {"name": "First workspace revision", "entries": entries}
        first = self.client.post(workspace, headers=auth, json=body)
        self.assertEqual(200, first.status_code, first.text)
        old_id = first.json()["deck"]["id"]
        self.assertEqual({"revision": 1, "previous_id": None}, first.json()["deck"]["draft"])
        self.assertEqual(404, self.client.post(workspace, headers=self.auth(outsider), json={
            **body, "previous_id": old_id,
        }).status_code)

        second = self.client.post(workspace, headers=auth, json={
            **body, "name": "Updated workspace revision", "previous_id": old_id,
        })
        self.assertEqual(200, second.status_code, second.text)
        revision = second.json()["deck"]
        self.assertEqual({"revision": 2, "previous_id": old_id}, revision["draft"])
        self.assertEqual([revision], self.client.get("/api/v1/me/decks", headers=auth).json()["decks"])
        self.assertEqual(404, self.client.get(f"/api/v1/me/decks/{old_id}", headers=auth).status_code)
        self.assertEqual(404, self.client.get(f"/api/v1/me/decks/{revision['id']}",
                                             headers=self.auth(outsider)).status_code)
        saved = self.client.get(f"/api/v1/me/decks/{revision['id']}", headers=auth).json()
        self.assertEqual(["Mana"], saved["deck"]["entries"][1]["tags"])
        self.assertEqual(entries[1]["printing"], saved["deck"]["entries"][1]["printing"])

        replay = self.client.post(workspace, headers=auth, json={
            **body, "name": revision["name"], "previous_id": revision["id"],
        })
        self.assertEqual(revision, replay.json()["deck"])
        with closing(sqlite3.connect(self.settings.database)) as connection:
            self.assertEqual(0, connection.execute("SELECT COUNT(*) FROM rooms").fetchone()[0])
            self.assertEqual(2, connection.execute("SELECT COUNT(*) FROM decks").fetchone()[0])

    def test_deck_primer_follows_owned_revisions_and_respects_public_and_game_access(self):
        owner, _ = self.guest("Primer author")
        peer, _ = self.guest("Primer reader")
        outsider, _ = self.guest("Primer outsider")
        auth, peer_auth, outsider_auth = self.auth(owner), self.auth(peer), self.auth(outsider)
        store = self.client.app.state.runtime.store
        owner_id = store.authenticate(owner)["guest_id"]
        saved_url = "/api/v1/me/decks/draft"
        draft = {"name": "Primer deck", "entries": [{"name": "Mountain", "quantity": 1, "board": "mainboard"}]}
        first = self.client.post(saved_url, headers=auth, json=draft).json()["deck"]
        self.assertTrue(first["public"])
        first_url = f"/api/v1/me/decks/{first['id']}/primer"
        self.assertEqual({"markdown": "", "visibility": "public"}, self.client.get(first_url, headers=auth).json())
        primer = "# Playing the deck\n\nStart with **Mountain**."
        body = {"markdown": primer, "visibility": "public"}
        self.assertEqual(404, self.client.put(first_url, headers=peer_auth, json=body).status_code)
        self.assertEqual(body, self.client.put(first_url, headers=auth, json=body).json())
        public = f"/api/v1/public/decks/{first['id']}"
        self.assertEqual(primer, self.client.get(public, headers=peer_auth).json()["deck"]["primer"])

        created = self.client.post("/api/v1/rooms", headers=auth, json={"player_count": 2}).json()
        room_id = created["room"]["room_id"]
        joined = self.client.post("/api/v1/rooms/join", headers=peer_auth, json={
            "invite_code": created["invite_code"], "seat": "B",
        })
        self.assertEqual(200, joined.status_code, joined.text)
        definition = store.saved_deck(owner_id, first["id"])
        store.save_deck(owner_id, room_id, definition, fingerprint="primer-game", preflight={}, saved_source_id=first["id"])
        game_id = "a" * 32
        self._insert_community_record(room_id, game_id, status="complete", winner="A")
        game_url = f"/api/v1/games/{game_id}/my-deck"
        peers_url = f"/api/v1/games/{game_id}/deck-primers"
        self.assertEqual(primer, self.client.get(game_url, headers=auth).json()["primer"])
        self.assertEqual(403, self.client.get(game_url, headers=peer_auth).status_code)
        self.assertEqual(403, self.client.get(peers_url, headers=outsider_auth).status_code)

        def opponent_read():
            response = self.client.get(peers_url, headers=peer_auth)
            self.assertEqual(200, response.status_code, response.text)
            self.assertIn("no-store", response.headers["Cache-Control"])
            return response.json()["primers"]

        self.assertEqual([{"seat": "A", "deck_name": "Primer deck", "markdown": primer}], opponent_read())
        private_primer = {**body, "visibility": "private"}
        self.assertEqual(private_primer, self.client.put(first_url, headers=auth, json=private_primer).json())
        self.assertNotIn("primer", self.client.get(public, headers=peer_auth).json()["deck"])
        self.assertEqual([], opponent_read())
        self.assertEqual(primer, self.client.get(game_url, headers=auth).json()["primer"])

        follower_primer = {**body, "visibility": "followers"}
        self.assertEqual(follower_primer, self.client.put(first_url, headers=auth, json=follower_primer).json())
        self.assertNotIn("primer", self.client.get(public, headers=peer_auth).json()["deck"])
        self.assertEqual([], opponent_read())
        self.assertEqual(200, self.client.put(public + "/follow", headers=peer_auth).status_code)
        self.assertEqual(primer, self.client.get(public, headers=peer_auth).json()["deck"]["primer"])
        self.assertNotIn("primer", self.client.get(public, headers=outsider_auth).json()["deck"])
        self.assertEqual(primer, opponent_read()[0]["markdown"])

        revision = self.client.post(saved_url, headers=auth, json={
            **draft, "name": "Private primer deck", "public": False, "previous_id": first["id"],
        }).json()["deck"]
        revision_url = f"/api/v1/me/decks/{revision['id']}/primer"
        self.assertEqual(follower_primer, self.client.get(revision_url, headers=auth).json())
        self.assertEqual(404, self.client.get(first_url, headers=auth).status_code)
        self.assertEqual(404, self.client.get(revision_url, headers=peer_auth).status_code)
        revised_public_url = f"/api/v1/public/decks/{revision['id']}"
        hidden = self.client.get(revised_public_url, headers=peer_auth)
        self.assertEqual({"deck": None, "following": True}, hidden.json())
        self.assertEqual([], opponent_read())
        latest = {**follower_primer, "markdown": "## Latest match primer"}
        self.assertEqual(latest, self.client.put(revision_url, headers=auth, json=latest).json())
        self.assertEqual(latest["markdown"], self.client.get(game_url, headers=auth).json()["primer"])
        self.assertEqual([], opponent_read())
        self.assertEqual(200, self.client.post(saved_url, headers=auth, json={
            **draft, "name": revision["name"], "public": True, "previous_id": revision["id"],
        }).status_code)
        self.assertEqual([{"seat": "A", "deck_name": revision["name"], "markdown": latest["markdown"]}], opponent_read())
        self.assertEqual(200, self.client.delete(revised_public_url + "/follow", headers=peer_auth).status_code)
        self.assertEqual([], opponent_read())
        cleared = {**latest, "markdown": ""}
        self.assertEqual(cleared, self.client.put(revision_url, headers=auth, json=cleared).json())
        self.assertNotIn("primer", self.client.get(game_url, headers=auth).json())

    def test_workspace_revision_urls_and_primer_snapshots_remain_owner_only(self):
        owner = self.auth(self.guest("Revision owner")[0])
        reader = self.auth(self.guest("Another reader")[0])
        save_url = "/api/v1/me/decks/draft"
        definition = {
            "name": "Snapshot deck", "public": False, "bracket": 3,
            "entries": [{"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander"}],
            "primer": {"markdown": "Original private primer", "visibility": "private"},
        }
        first = self.client.post(save_url, headers=owner, json=definition).json()["deck"]
        latest = self.client.post(save_url, headers=owner, json={
            **definition, "previous_id": first["id"], "name": "Updated private deck",
            "primer": {"markdown": "Updated private primer", "visibility": "private"},
        }).json()["deck"]
        old_url = f"/api/v1/me/decks/{first['id']}?workspace=true"
        current_url = f"/api/v1/me/decks/{latest['id']}?workspace=true"
        history_url = f"/api/v1/me/decks/{latest['id']}/previous-revision?workspace=true"
        old = self.client.get(old_url, headers=owner).json()
        current = self.client.get(current_url, headers=owner).json()
        self.assertTrue(old["summary"]["archived"])
        self.assertEqual("Snapshot deck", old["deck"]["name"])
        self.assertEqual("Original private primer", old["primer"]["markdown"])
        self.assertEqual("Updated private primer", current["primer"]["markdown"])
        self.assertTrue(self.client.get(history_url, headers=owner).json()["primer_changed"])
        for url in (old_url, current_url, history_url):
            self.assertEqual(404, self.client.get(url, headers=reader).status_code)
        with self.client.app.state.runtime.store._connection(write=True) as connection:
            connection.execute("DELETE FROM deck_primer_revisions WHERE deck_id = ?", (first["id"],))
        self.assertIsNone(self.client.get(old_url, headers=owner).json()["primer"])
        self.assertIsNone(self.client.get(history_url, headers=owner).json()["primer_changed"])
        discovery = self.client.get("/api/v1/public/decks?facets=true").json()
        self.assertNotIn("Revision owner", discovery["filters"]["creators"])
        self.assertNotIn(3, discovery["filters"]["brackets"])
        self.assertEqual(200, self.client.delete(current_url, headers=owner).status_code)
        self.assertEqual(404, self.client.get(old_url, headers=owner).status_code)

    def test_deck_codex_review_and_primer_require_independent_live_permissions(self):
        owner, _ = self.guest("Codex deck author")
        headers = self.auth(owner)
        runtime = self.client.app.state.runtime
        store = runtime.store
        guest_id = store.authenticate(owner)["guest_id"]
        options = "/api/v1/me/deck-editor/codex"
        rows = [
            {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander", "tags": ["#private-captain"]},
            {"name": "Mountain", "quantity": 98, "board": "mainboard", "tags": ["#Mana-Ramp"],
             "printing": {"set_code": "m21", "collector_number": "269", "finish": "foil"}},
            {"name": "Arcane Signet", "quantity": 1, "board": "mainboard"},
        ]
        saved = self.client.post("/api/v1/me/decks/draft", headers=headers, json={
            "name": "Codex deck", "entries": rows, "bracket": 3, "public": False,
            "primer": {"markdown": "Unshared primer text", "visibility": "private"},
        }).json()["deck"]
        body = {"name": "Detached Codex deck", "entries": rows, "previous_id": saved["id"],
                "brief": "Aim at Bracket 2 on a low budget and keep this tutorless."}
        dispatched = []
        swap = {
            "title": "Bring the first acceleration forward",
            "cuts": [{"row": 2, "quantity": 1}], "adds": [{"name": "Sol Ring", "quantity": 1}],
            "job": "Accelerate generic costs while retaining the Mountain count.",
            "required_state": "One mana and a red source for Krenko.",
            "first_return": "One mana to cast, then two colorless mana when tapped.",
            "alternative": "Keep Arcane Signet for fixing.",
            "tradeoff": "The incoming rock supplies no red mana.",
            "confidence": "strongly_supported",
        }
        answer = {
            "brief": "Bracket 2, low budget, no tutors.", "thesis": "Grow a board through Krenko and turn it into pressure.",
            "archetypes": ["tokens", "aggro"],
            "roles": [{"row": 0, "roles": ["engine"]}, {"row": 2, "roles": ["ramp"]}, {"row": 181, "roles": ["mana"]}],
            "win_lines": [{"title": "Goblin pressure", "rows": [0], "prerequisite": "Krenko can attack.",
                           "outcome": "A wider board", "interruption": "Remove Krenko before the attack."}],
            "engine": {role: role.title() + " for the requested plan." for role in
                       ("commander", "supply", "conversion", "replenishment", "support", "finish")},
            "findings": [
                {"topic": "bottleneck", "title": "Colored startup", "analysis": "Krenko requires red mana.",
                 "confidence": "demonstrated", "rows": [0, 1]},
                {"topic": "stress_state", "title": "Unknown row", "analysis": "This reference could not be grounded.",
                 "confidence": "demonstrated", "rows": [181]},
            ],
            "packages": [
                swap,
                {**swap, "title": "Cut unavailable copies", "cuts": [{"row": 1, "quantity": 99}]},
                {**swap, "title": "Outside identity", "cuts": [{"row": 1, "quantity": 1}],
                 "adds": [{"name": "Island", "quantity": 1}]},
                {**swap, "title": "Unknown addition", "cuts": [{"row": 1, "quantity": 1}],
                 "adds": [{"name": "Definitely Not A Printed Card", "quantity": 1}]},
                {**swap, "title": "Duplicate singleton", "cuts": [{"row": 1, "quantity": 1}]},
            ],
        }

        class Provider:
            def catalog(self):
                return [{"id": "fixture-model", "reasoning_efforts": ["medium"]}]

            def choose(self, *, prompt, schema, deck_task, **_settings):
                dispatched.append((prompt, deck_task, schema))
                if "markdown" in schema["properties"]:
                    return {"markdown": "## Game plan\n\nPlay a land."}, "fixture"
                return {"review": json.dumps(answer)}, "fixture"

        with patch.object(runtime.codex_lobby, "provider", Provider()):
            self.assertEqual({"review": False, "primer": False}, self.client.get(options, headers=headers).json())
            self.assertEqual(403, self.client.post(options + "/review", headers=headers, json=body).status_code)
            self.assertEqual([], dispatched)
            with store._connection(write=True) as connection:
                connection.execute("INSERT INTO access_roles VALUES (?, ?, ?)", ("fixture-role", "Review decks", '["deck.codex_review"]'))
                connection.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)", (guest_id, "fixture-role"))
            self.assertEqual({"review": True, "primer": False}, self.client.get(options, headers=headers).json())
            response = self.client.post(options + "/review", headers=headers, json=body)
            self.assertEqual(200, response.status_code, response.text)
            result = response.json()
            prompt, deck_task, contract = dispatched[0]
            data = json.loads(prompt.split("Deck data (JSON):\n", 1)[1])
            self.assertTrue(deck_task)
            self.assertEqual({"review": {"type": "string"}}, contract["properties"])
            self.assertEqual(3, data["saved_bracket"])
            self.assertEqual(body["brief"], data["brief"])
            self.assertEqual(body["name"], data["name"])
            self.assertEqual("#Mana-Ramp", data["list"][1]["tags"][0])
            self.assertEqual("commander", data["list"][0]["board"])
            self.assertIn("Whenever Krenko", data["catalog"][rows[0]["name"]]["faces"][0]["oracle_text"])
            self.assertIn("intended table experience", prompt)
            self.assertIn("Separate finite", prompt)
            self.assertIn("current author brief, then deck-specific", prompt)
            self.assertNotIn("Unshared primer text", prompt)
            self.assertEqual(answer["thesis"], result["thesis"])
            self.assertEqual(["archetype:tokens", "archetype:aggro"], result["deck_tags"])
            self.assertEqual([0, 2], [row["row"] for row in result["row_tags"]])
            self.assertEqual(["role:ramp"], result["row_tags"][1]["tags"])
            self.assertEqual([rows[0]["name"]], result["win_lines"][0]["cards"])
            self.assertEqual("demonstrated", result["findings"][0]["confidence"])
            self.assertEqual("conditional", result["findings"][1]["confidence"])
            self.assertEqual(["Sol Ring"], [row["name"] for row in result["packages"][0]["adds"]])
            self.assertIn("Add {C}{C}", result["packages"][0]["oracle"]["Sol Ring"]["faces"][0]["oracle_text"])
            self.assertEqual(4, len(result["skipped_packages"]))
            self.assertEqual(100, result["validation"]["starting_count"])
            self.assertEqual([], result["validation"]["issues"])
            adjusted = result["proposed_entries"]
            self.assertEqual("commander", adjusted[0]["board"])
            self.assertEqual(rows[1]["printing"], adjusted[1]["printing"])
            self.assertEqual(rows[1]["tags"], adjusted[1]["tags"])
            self.assertNotIn("Arcane Signet", [entry["name"] for entry in adjusted])
            incomplete = {**body, "entries": [rows[0], {**rows[1], "quantity": 96}, rows[2]],
                          "review_bracket": 2, "playstyle": "Goblin combat and resilient recovery"}
            fill = {**swap, "title": "Fill two open slots", "cuts": [],
                    "adds": [{"name": "Mountain", "quantity": 2}]}
            with patch.object(runtime.codex_lobby.provider, "choose", side_effect=[
                ({"review": json.dumps({**answer, "packages": [swap]})}, "fixture"),
                ({"review": json.dumps({**answer, "packages": [fill, swap]})}, "fixture"),
            ]) as reviewer:
                completion = self.client.post(options + "/review", headers=headers, json=incomplete)
            self.assertEqual(200, completion.status_code, completion.text)
            self.assertEqual(2, reviewer.call_count)
            prompt = reviewer.call_args_list[0].kwargs["prompt"]
            review_input = json.loads(prompt.split("Deck data (JSON):\n", 1)[1])
            self.assertEqual(2, review_input["missing_slots"])
            self.assertEqual(2, review_input["review_bracket"])
            self.assertEqual(incomplete["playstyle"], review_input["playstyle"])
            completed = completion.json()
            self.assertEqual(100, completed["validation"]["starting_count"])
            self.assertEqual([], completed["validation"]["issues"])
            self.assertEqual(["Fill two open slots", swap["title"]], [item["title"] for item in completed["packages"]])
            self.assertIn("Sol Ring", completed["proposed_card_details"])
            calls_before = len(dispatched)
            missing_commander = self.client.post(options + "/review", headers=headers, json={**body, "entries": rows[1:]})
            self.assertEqual(422, missing_commander.status_code, missing_commander.text)
            self.assertIn("Select a commander", missing_commander.json()["detail"])
            self.assertEqual(calls_before, len(dispatched))
            seed = {**body, "entries": rows[:1], "review_bracket": 2, "playstyle": "Goblin combat and recovery"}
            full = {**swap, "title": "Build the mainboard", "cuts": [],
                    "adds": [{"name": "Mountain", "quantity": 98}, {"name": "Sol Ring", "quantity": 1}]}
            above_bracket = {**full, "adds": [full["adds"][0], {"name": "Mana Vault", "quantity": 1}]}
            with patch.object(runtime.codex_lobby.provider, "choose", side_effect=[
                ({"review": json.dumps({**answer, "packages": [above_bracket]})}, "fixture"),
                ({"review": json.dumps({**answer, "packages": [full]})}, "fixture"),
            ]) as reviewer:
                complete = self.client.post(options + "/review", headers=headers, json=seed)
            self.assertEqual(200, complete.status_code, complete.text)
            self.assertEqual(2, reviewer.call_count)
            self.assertIn("Bracket 2 permits 0 Game Changers. Replace: Mana Vault", reviewer.call_args.kwargs["prompt"])
            original_prompt = reviewer.call_args_list[0].kwargs["prompt"]
            seed_context = json.loads(original_prompt.split("Deck data (JSON):\n", 1)[1])
            self.assertTrue(seed_context["build_from_commander"])
            self.assertEqual(99, seed_context["missing_slots"])
            self.assertEqual(seed["playstyle"], seed_context["playstyle"])
            seeded = complete.json()
            self.assertTrue(seeded["validation"]["built_from_commander"])
            self.assertEqual(2, seeded["validation"]["target_bracket"])
            self.assertEqual(100, sum(row["quantity"] for row in seeded["proposed_entries"]))
            self.assertEqual(rows[0]["name"], seeded["proposed_entries"][0]["name"])
            self.assertEqual(["Mountain", "Sol Ring"], [row["name"] for row in seeded["packages"][0]["adds"]])
            with patch.object(runtime.codex_lobby.provider, "choose", return_value=({"review": "not JSON"}, "fixture")):
                invalid = self.client.post(options + "/review", headers=headers, json=body)
            self.assertEqual(502, invalid.status_code)
            self.assertNotIn("not JSON", invalid.text)
            self.assertEqual(403, self.client.post(options + "/primer", headers=headers, json=body).status_code)
            with store._connection(write=True) as connection:
                connection.execute("UPDATE access_roles SET permissions_json = ? WHERE role_id = ?",
                                   ('["deck.codex_primer"]', "fixture-role"))
            self.assertEqual({"review": False, "primer": True}, self.client.get(options, headers=headers).json())
            primer = self.client.post(options + "/primer", headers=headers, json=body)
            primer_text = primer.json()["markdown"]
            self.assertTrue(primer_text.startswith("## Game plan\n\nPlay a land."))
            self.assertIn("## Card roles", primer_text)
            self.assertIn("**[[Arcane Signet]]**", primer_text)
            self.assertIn("## Tutor targets", primer_text)
            self.assertEqual(2, len(dispatched))
            self.assertIn("standalone Markdown piloting reference", dispatched[1][0])
            self.assertNotIn("Review object schema", dispatched[1][0])
            self.assertEqual([saved["id"]], [row["id"] for row in store.saved_decks(guest_id)])
            unchanged = store.saved_deck(guest_id, saved["id"])
            self.assertEqual("Codex deck", unchanged.name)
            self.assertIn("Arcane Signet", [row.name for row in unchanged.entries])

            history_path = f"/api/v1/me/decks/{saved['id']}/reviews"
            self.assertEqual({"reviews": [], "next_offset": None}, self.client.get(history_path, headers=headers).json())
            with store._connection(write=True) as connection:
                connection.execute("UPDATE access_roles SET permissions_json = ? WHERE role_id = ?",
                                   ('["deck.codex_review", "deck.codex_primer"]', "fixture-role"))
            requested = {**body, "review_revision": saved["id"]}
            disagreement = self.client.post(options + "/review", headers=headers, json=requested)
            self.assertEqual(409, disagreement.status_code, disagreement.text)
            archived_report = self.client.post(options + "/review", headers=headers,
                                               json={**requested, "name": saved["name"]})
            self.assertEqual(200, archived_report.status_code, archived_report.text)
            record = self.client.get(history_path, headers=headers).json()["reviews"][0]
            self.assertEqual(archived_report.json()["saved_review"]["id"], record["id"])
            self.assertEqual(saved["id"], record["revision"])
            decision_path = f"{history_path}/{record['id']}/decision"
            proposal_path = f"{history_path}/{record['id']}/proposal"
            self.assertEqual(409, self.client.post(proposal_path, headers=headers).status_code)
            rejected = self.client.put(decision_path, headers=headers, json={"package": 0, "decision": "rejected"})
            self.assertEqual({"0": "rejected"}, rejected.json()["decisions"])
            self.assertEqual(409, self.client.post(proposal_path, headers=headers).status_code)
            applied_all = self.client.post(proposal_path + "?apply_all=true", headers=headers)
            self.assertEqual(200, applied_all.status_code, applied_all.text)
            self.assertEqual(adjusted, applied_all.json()["entries"])
            approved = self.client.put(decision_path, headers=headers, json={"package": 0, "decision": "approved"})
            self.assertEqual({"0": "approved"}, approved.json()["decisions"])
            staged = self.client.post(proposal_path, headers=headers)
            self.assertEqual(200, staged.status_code, staged.text)
            self.assertEqual(adjusted, staged.json()["entries"])
            self.assertEqual(unchanged.entries, store.saved_deck(guest_id, saved["id"]).entries)
            record["decisions"] = {"0": "approved"}
            replacement = self.client.post(options + "/review", headers=headers, json={**body, "replacement_row": 2})
            self.assertEqual(200, replacement.status_code, replacement.text)
            self.assertEqual(1, len(replacement.json()["packages"]))
            self.assertNotIn("saved_review", replacement.json())
            stranger, _ = self.guest("Unrelated deck author")
            self.assertEqual(404, self.client.get(history_path, headers=self.auth(stranger)).status_code)
            self.assertEqual(404, self.client.put(decision_path, headers=self.auth(stranger),
                                                 json={"package": 0, "decision": "rejected"}).status_code)
            build_input = {"commander": rows[0]["name"], "brief": "A straightforward Goblin token deck", "bracket": 2}
            proposal = {"name": "Goblin march", "plan": "Go wide with Krenko.", "archetypes": ["tokens"],
                        "cards": [{"name": "Mountain", "quantity": 98, "roles": ["mana"]},
                                  {"name": "Sol Ring", "quantity": 1, "roles": ["ramp"]}]}
            off_color = {**proposal, "cards": [proposal["cards"][0], {"name": "Island", "quantity": 1}]}
            with patch.object(runtime.codex_lobby.provider, "choose", side_effect=[
                ({"proposal": json.dumps(off_color)}, "fixture"), ({"proposal": json.dumps(proposal)}, "fixture"),
            ]) as builder:
                built = self.client.post(options + "/build", headers=headers, json=build_input)
            self.assertEqual(200, built.status_code, built.text)
            self.assertEqual(2, builder.call_count)
            self.assertEqual(["archetype:tokens"], built.json()["deck_tags"])
            self.assertEqual(100, sum(row["quantity"] for row in built.json()["deck"]["entries"]))
            self.assertEqual([saved["id"]], [row["id"] for row in store.saved_decks(guest_id)])
            latest = self.client.post("/api/v1/me/decks/draft", headers=headers,
                                      json={"name": "Saved next revision", "entries": rows, "previous_id": saved["id"]})
            self.assertEqual(200, latest.status_code, latest.text)
            latest_history = f"/api/v1/me/decks/{latest.json()['deck']['id']}/reviews"
            self.assertEqual([], self.client.get(latest_history, headers=headers).json()["reviews"])
            self.assertEqual(record, self.client.get(history_path, headers=headers).json()["reviews"][0])
            self.assertEqual(404, self.client.post(proposal_path, headers=headers).status_code)

            def revoke_during_call(**_arguments):
                with store._connection(write=True) as connection:
                    connection.execute("DELETE FROM access_grants WHERE guest_id = ?", (guest_id,))
                return {"markdown": "## Revoked"}, "fixture"

            with patch.object(runtime.codex_lobby.provider, "choose", side_effect=revoke_during_call):
                response = self.client.post(options + "/primer", headers=headers,
                                            json={**body, "previous_id": latest.json()["deck"]["id"]})
            self.assertEqual(403, response.status_code, response.text)
            self.assertNotIn("## Revoked", response.text)

    def test_saved_revision_pair_keeps_public_history_private_and_read_only(self):
        owner, _ = self.guest("Revision owner")
        peer, _ = self.guest("Public deck peer")
        auth, peer_auth = self.auth(owner), self.auth(peer)
        runtime = self.client.app.state.runtime
        self.client.cookies.clear()
        commander = {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander", "tags": []}
        mountain = {
            "name": "Mountain", "quantity": 99, "board": "mainboard", "tags": ["before"],
            "printing": {"set_code": "m21", "collector_number": "269", "language": "ja"},
        }
        prior_entries = [commander, mountain]
        current_entries = [commander, {
            **mountain, "quantity": 98, "board": "mainboard", "tags": ["current"],
            "printing": {"set_code": "dmu", "collector_number": "272", "language": "en"},
        }]

        def save(headers, body):
            response = self.client.post("/api/v1/me/decks/draft", headers=headers, json=body)
            self.assertEqual(200, response.status_code, response.text)
            return response.json()["deck"]

        def compare(deck_id, headers, *, legality=False):
            endpoint = f"/api/v1/me/decks/{deck_id}/previous-revision" + ("/legality" if legality else "")
            response = self.client.get(endpoint, headers=headers)
            self.assertEqual("no-store", response.headers["Cache-Control"])
            return response

        def stored_decks():
            with closing(sqlite3.connect(self.settings.database)) as connection:
                return connection.execute("SELECT * FROM decks ORDER BY deck_id").fetchall()

        first = save(auth, {"name": "Original deck", "entries": prior_entries, "public": True,
                            "origin": {"source_url": "https://moxfield.com/decks/OwnedHistory001"}})
        self.assertEqual({"previous": None}, compare(first["id"], auth).json())
        self.assertEqual({"comparison": None}, compare(first["id"], auth, legality=True).json())
        body = {"name": "Published deck", "entries": current_entries, "previous_id": first["id"]}
        current = save(auth, body)
        current_id = current["id"]
        public_url = f"/api/v1/public/decks/{current_id}"
        public = self.client.get(public_url, headers=peer_auth)
        self.assertEqual(200, public.status_code, public.text)
        self.assertNotIn("tags", public.json()["deck"]["entries"][1])
        self.assertEqual(404, self.client.get(f"/api/v1/public/decks/{first['id']}").status_code)
        for check_legality in (False, True):
            for deck_id, credential, expected in (
                (current_id, peer_auth, 404), (current_id, {}, 401), (first["id"], auth, 404),
            ):
                self.assertEqual(expected, compare(deck_id, credential, legality=check_legality).status_code)

        expected_pair = {
            "previous": {"revision": 1, "deck": {"name": "Original deck", "commanders": [commander["name"]],
                                                "entries": prior_entries}},
            "current": {"revision": 2, "deck": {"name": "Published deck", "commanders": [commander["name"]],
                                               "entries": current_entries}},
        }
        before = stored_decks()
        result = compare(current_id, auth)
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual(expected_pair, result.json())
        self.assertEqual(before, stored_decks())

        hidden = save(auth, {**body, "previous_id": current_id, "public": False})
        # The peer opened this public deck once before its owner hid it.
        current = {**current, "viewer_count": 1, "like_count": 0, "follower_count": 0}
        self.assertEqual({**current, "public": False}, hidden)
        self.assertEqual(404, self.client.get(public_url, headers=peer_auth).status_code)
        self.assertEqual(expected_pair, compare(current_id, auth).json())
        self.assertEqual(current, save(auth, {**body, "previous_id": current_id, "public": True}))

        copied = self.client.post(public_url + "/copy", headers=peer_auth)
        self.assertEqual(201, copied.status_code, copied.text)
        copy_id = copied.json()["deck"]["id"]
        self.assertEqual({"previous": None}, compare(copy_id, peer_auth).json())
        copy_body = {"name": "Edited private copy", "previous_id": copy_id,
                     "entries": public.json()["deck"]["entries"]}
        copy_revision = save(peer_auth, copy_body)
        self.assertFalse(copy_revision["public"])
        copy_history = compare(copy_revision["id"], peer_auth).json()
        self.assertEqual("Published deck", copy_history["previous"]["deck"]["name"])
        self.assertEqual([], copy_history["previous"]["deck"]["entries"][1]["tags"])
        self.assertEqual(404, compare(copy_id, peer_auth).status_code)
        self.assertEqual(404, compare(copy_revision["id"], auth).status_code)

        owner_id = self.client.get("/api/v1/me", headers=auth).json()["guest"]["guest_id"]
        room_id = self.client.post("/api/v1/rooms", headers=auth, json={"player_count": 2}).json()["room"]["room_id"]
        submitted = runtime.store.save_deck(
            owner_id, room_id, runtime.store.saved_deck(owner_id, current_id), fingerprint="history-proof", preflight={},
        )["deck_id"]
        self.assertEqual(404, compare(submitted, auth).status_code)
        self.assertEqual(404, compare(submitted, auth, legality=True).status_code)
        self.assertEqual(expected_pair, compare(current_id, auth).json())
        self.assertEqual(200, self.client.delete(f"/api/v1/me/decks/{current_id}", headers=auth).status_code)
        self.assertEqual(404, compare(current_id, auth).status_code)

    def test_saved_revision_legality_evaluates_only_the_requested_pair_in_one_catalog(self):
        from datetime import date

        from server.deck_workspace import _validate_commander

        owner, _ = self.guest("Legality owner")
        auth = self.auth(owner)
        runtime = self.client.app.state.runtime
        library = "/api/v1/me/decks/"
        commander = {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander"}
        mountain = {"name": "Mountain", "quantity": 99, "board": "mainboard"}

        def save(entries, previous_id=None):
            response = self.client.post(library + "draft", headers=auth, json={
                "name": "Legality history", "entries": entries, "previous_id": previous_id,
            })
            self.assertEqual(200, response.status_code, response.text)
            return response.json()["deck"]["id"]

        def assess(deck_id):
            return self.client.get(library + deck_id + "/previous-revision/legality", headers=auth)

        def stored_decks():
            with closing(sqlite3.connect(self.settings.database)) as connection:
                return connection.execute("SELECT * FROM decks ORDER BY deck_id").fetchall()

        first = save([commander, mountain])
        second = save([commander, {**mountain, "quantity": 98},
                       {"name": "Island", "quantity": 1, "board": "mainboard"}], first)
        unrelated = save([commander, {**mountain, "quantity": 97}])
        before = stored_decks()
        with (
            patch("server.deck_workspace._validate_commander", wraps=_validate_commander) as validate,
            patch.object(runtime.room_rules, "review_deck", side_effect=AssertionError("A read prepared game rules")),
        ):
            self.assertEqual(200, self.client.get(library + second, headers=auth).status_code)
            self.assertEqual(200, self.client.get(library + second + "/previous-revision", headers=auth).status_code)
            self.assertEqual(404, assess(first).status_code)
            self.assertEqual({"comparison": None}, assess(unrelated).json())
            validate.assert_not_called()

            response = assess(second)
            self.assertEqual(200, response.status_code, response.text)
            self.assertEqual("no-store", response.headers["Cache-Control"])
            result = response.json()["comparison"]
            self.assertEqual(database_fingerprint(runtime.card_db)["metadata_hash"], result["catalog"])
            self.assertEqual(date.today().isoformat(), result["checked_on"])
            self.assertEqual({"revision": 1, "available": True, "issues": []}, result["previous"])
            self.assertEqual(2, result["current"]["revision"])
            self.assertTrue(result["current"]["available"])
            self.assertTrue(any("Island" in issue and "outside commander identity" in issue
                                for issue in result["current"]["issues"]), result)
            self.assertEqual(2, validate.call_count)
            old, new = validate.call_args_list
            self.assertIs(old.args[0], new.args[0])
            self.assertIs(runtime.card_db, new.args[0].card_db)
            self.assertEqual(old.kwargs["as_of"], new.kwargs["as_of"])
            self.assertEqual(before, stored_decks())

            third = save([commander, {**mountain, "name": "Missing Fixture Card ZZ742"}], second)
            self.assertEqual(404, assess(second).status_code)
            latest = assess(third).json()["comparison"]
            self.assertTrue(latest["previous"]["available"])
            self.assertFalse(latest["current"]["available"])
            self.assertEqual([], latest["current"]["issues"])
            self.assertIn("Missing Fixture Card ZZ742", latest["current"]["problem"])

    def test_library_workspace_reviews_import_and_uses_normal_room_submission(self):
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        # The full catalog also warms a tutorial on startup. Finish that
        # independent review before counting calls from workspace requests.
        async def finish_lesson_warmup():
            pool = self.client.app.state.runtime.lesson_pool
            await asyncio.gather(*tuple(pool.active), return_exceptions=True)

        self.client.portal.call(finish_lesson_warmup)
        token, _ = self.guest("Workspace player")
        auth = self.auth(token)
        imported = self.client.post("/api/v1/me/deck-editor/import", headers=auth, json={
            "name": "Reviewed workspace",
            "text": "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain\nMaybeboard:\n1 Mountain #Idea",
        })
        self.assertEqual(200, imported.status_code, imported.text)
        deck = imported.json()["deck"]
        self.assertEqual(["commander", "mainboard", "maybeboard"], [entry["board"] for entry in deck["entries"]])
        candidate = {"name": deck["name"], "entries": deck["entries"]}
        pack_reviews = []
        preflight_authorities = []
        load_packs = SemanticRegistry.load_packs

        def observe_pack_load(semantics, paths):
            # Exercise the capability read that component setup needs on a cold server.
            pack_reviews.append((semantics, load_default_capability_registry()))
            return load_packs(semantics, paths)

        def observe_preflight_authority():
            authority = load_default_capability_registry()
            preflight_authorities.append(authority)
            return authority

        with (
            patch.object(SemanticRegistry, "load_packs", observe_pack_load),
            patch("quorune.preflight.load_default_capability_registry", observe_preflight_authority),
        ):
            check = self.client.post("/api/v1/me/deck-editor/check", headers=auth, json=candidate)
            self.assertEqual(200, check.status_code, check.text)
            self.assertEqual([], check.json()["issues"])
            self.assertEqual([], check.json()["legality_issues"])
            self.assertIsNotNone(check.json()["preflight"])
            revision = self.client.post("/api/v1/me/decks/draft", headers=auth, json=candidate).json()["deck"]
            room = self.client.post("/api/v1/rooms", headers=auth, json={"player_count": 2}).json()["room"]
            submitted = self.client.put(f"/api/v1/rooms/{room['room_id']}/deck", headers=auth, json={
                "name": revision["name"], "saved_deck_id": revision["id"],
            })
            self.assertEqual(200, submitted.status_code, submitted.text)
            self.assertNotEqual(revision["id"], submitted.json()["deck"]["deck_id"])

        self.assertEqual(2, len(pack_reviews))
        self.assertEqual(2, len(preflight_authorities))
        for (_, pack_authority), preflight_authority in zip(pack_reviews, preflight_authorities, strict=True):
            self.assertIs(pack_authority, preflight_authority)
        self.assertIsNot(pack_reviews[0][0], pack_reviews[1][0])
        self.assertIsNot(preflight_authorities[0], preflight_authorities[1])

    def test_checked_saved_workspace_submission_reuses_exact_owned_revision(self):
        from quorune.deck import DeckLoader
        from server import deck_readiness

        owner, _ = self.guest("Checked deck owner")
        outsider, _ = self.guest("Separate guest")
        auth = self.auth(owner)
        draft = {"name": "Checked saved revision", "entries": [
            {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander"},
            {"name": "Mountain", "quantity": 99, "board": "mainboard", "tags": ["Mana"]},
        ]}
        revision = self.client.post("/api/v1/me/decks/draft", headers=auth, json=draft).json()["deck"]["id"]
        room = self.client.post("/api/v1/rooms", headers=auth, json={"player_count": 2}).json()["room"]
        endpoint = f"/api/v1/rooms/{room['room_id']}/deck"
        check_url = "/api/v1/me/deck-editor/check"
        request = {"name": draft["name"], "saved_deck_id": revision}
        with patch.object(deck_readiness, "semantic_preflight", wraps=deck_readiness.semantic_preflight) as review:
            # Background lessons also run preflight while this server is live.
            def review_count():
                return sum(call.args[1].name == draft["name"] for call in review.call_args_list)

            checked = self.client.post(check_url, headers=auth, json={**draft, "previous_id": revision})
            self.assertEqual(200, checked.status_code, checked.text)
            self.assertEqual(1, review_count())
            repeated = self.client.post(check_url, headers=auth, json={**draft, "previous_id": revision})
            self.assertEqual(200, repeated.status_code, repeated.text)
            self.assertEqual(checked.json(), repeated.json())
            self.assertEqual(1, review_count())
            submitted = self.client.put(endpoint, headers=auth, json=request)
            self.assertEqual(200, submitted.status_code, submitted.text)
            checked_preflight = checked.json()["preflight"]
            self.assertEqual([], checked_preflight.pop("affected_rows"))
            self.assertEqual(checked_preflight, submitted.json()["preflight"])
            self.assertEqual(1, review_count())
            self.assertEqual(404, self.client.post(check_url, headers=self.auth(outsider), json={
                **draft, "previous_id": revision,
            }).status_code)
            self.assertEqual(404, self.client.put(endpoint, headers=self.auth(outsider), json=request).status_code)
            with patch.object(DeckLoader, "commander_legality_issues", return_value=[{
                "message": "The active catalog rejects this list.", "confirmable": False,
            }]):
                rejected_check = self.client.post(check_url, headers=auth, json={**draft, "previous_id": revision})
                self.assertEqual(200, rejected_check.status_code, rejected_check.text)
                self.assertIsNone(rejected_check.json()["preflight"])
                self.assertTrue(rejected_check.json()["legality_issues"])
                denied = self.client.put(endpoint, headers=auth, json=request)
            self.assertEqual(409, denied.status_code, denied.text)
            self.assertEqual(1, review_count())

    def test_checked_saved_workspace_falls_back_for_changes_and_stale_inputs(self):
        import os
        from server import deck_readiness

        owner, _ = self.guest("Changing deck owner")
        auth = self.auth(owner)
        draft = {"name": "Original saved revision", "entries": [
            {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander"},
            {"name": "Mountain", "quantity": 99, "board": "mainboard"},
        ]}
        save_url, check_url = "/api/v1/me/decks/draft", "/api/v1/me/deck-editor/check"
        revision = self.client.post(save_url, headers=auth, json=draft).json()["deck"]["id"]
        room = self.client.post("/api/v1/rooms", headers=auth, json={"player_count": 2}).json()["room"]
        endpoint = f"/api/v1/rooms/{room['room_id']}/deck"

        def submit(name=draft["name"], saved_id=revision, *, status=200):
            submitted = self.client.put(endpoint, headers=auth, json={"name": name, "saved_deck_id": saved_id})
            self.assertEqual(status, submitted.status_code, submitted.text)

        with patch.object(deck_readiness, "semantic_preflight", wraps=deck_readiness.semantic_preflight) as review:
            # Ignore unrelated background lesson and room reviews on the same server.
            def review_count():
                names = {draft["name"], "Unsaved edit", "Renamed room list"}
                return sum(call.args[1].name in names for call in review.call_args_list)

            edited = {**draft, "name": "Unsaved edit", "previous_id": revision}
            response = self.client.post(check_url, headers=auth, json=edited)
            self.assertEqual(200, response.status_code, response.text)
            self.assertEqual(1, review_count())
            submit()
            self.assertEqual(2, review_count())

            # The first submitted revision is reusable in the editor and the next room.
            checked = self.client.post(check_url, headers=auth, json={**draft, "previous_id": revision})
            self.assertEqual(200, checked.status_code, checked.text)
            self.assertEqual(2, review_count())
            submit()
            self.assertEqual(2, review_count())
            submit(name="Renamed room list")
            self.assertEqual(3, review_count())
            with patch("server.room_rules.current_runtime_capability_fingerprints",
                       return_value=("changed-registry", "changed-evidence")):
                submit()
            self.assertEqual(4, review_count())

            current = self.settings.card_db.stat()
            os.utime(self.settings.card_db, ns=(current.st_atime_ns, current.st_mtime_ns + 2_000_000_000))
            submit()
            self.assertEqual(5, review_count())
            checked_stale = self.client.post(check_url, headers=auth, json={**draft, "previous_id": revision})
            self.assertEqual(200, checked_stale.status_code, checked_stale.text)
            self.assertEqual(6, review_count())
            successor = self.client.post(save_url, headers=auth, json=edited).json()["deck"]["id"]
            submit(status=404)
            submit(name=edited["name"], saved_id=successor)
            self.assertEqual(7, review_count())

    def test_library_workspace_share_is_private_read_only_and_revocable(self):
        from server.store import token_hash

        owner, _ = self.guest("Sharing owner")
        outsider, _ = self.guest("Unrelated guest")
        auth = self.auth(owner)
        save = "/api/v1/me/decks/draft"
        body = {"name": "Krenko <script>unsafe()</script>", "entries": [
            {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander"},
            {"name": "Mountain", "quantity": 99, "board": "mainboard", "tags": ["Mana"],
             "printing": {"set_code": "m21", "collector_number": "269", "language": "ja"}},
        ]}
        revision = self.client.post(save, headers=auth, json=body).json()["deck"]["id"]
        endpoint = f"/api/v1/me/deck-editor/share/{revision}"
        self.assertEqual({"active": False}, self.client.get(endpoint, headers=auth).json())
        for method in ("GET", "POST", "DELETE"):
            outsider_response = self.client.request(method, endpoint, headers=self.auth(outsider))
            self.assertEqual(404, outsider_response.status_code, outsider_response.text)
        made = self.client.post(endpoint, headers=auth)
        self.assertEqual(200, made.status_code, made.text)
        path = made.json()["path"]
        self.client.cookies.clear()
        shared = self.client.get(path)
        self.assertEqual(200, shared.status_code, shared.text)
        self.assertEqual("no-store", shared.headers["cache-control"])
        self.assertEqual("no-referrer", shared.headers["referrer-policy"])
        self.assertIn("&lt;script&gt;unsafe()&lt;/script&gt;", shared.text)
        self.assertNotIn("<script>", shared.text)
        download = self.client.get(path, params={"download": True}).json()
        self.assertEqual("quorune-deck", download["format"])
        self.assertEqual(body["entries"][1]["printing"], download["deck"]["entries"][1]["printing"])
        self.assertEqual({"name", "commanders", "entries"}, set(download["deck"]))
        with closing(sqlite3.connect(self.settings.database)) as connection:
            self.assertEqual((token_hash(path.rsplit("/", 1)[1]),), connection.execute(
                "SELECT token_hash FROM deck_share_links WHERE deck_id = ?", (revision,),
            ).fetchone())

        rotated = self.client.post(endpoint, headers=auth).json()["path"]
        self.assertEqual(404, self.client.get(path).status_code)
        self.assertEqual(200, self.client.get(rotated).status_code)
        self.assertEqual({"active": False}, self.client.delete(endpoint, headers=auth).json())
        self.assertEqual(404, self.client.get(rotated).status_code)
        archived_link = self.client.post(endpoint, headers=auth).json()["path"]
        updated = self.client.post(save, headers=auth, json={
            **body, "name": "Next editing revision", "previous_id": revision,
        })
        self.assertEqual(200, updated.status_code, updated.text)
        self.assertEqual(404, self.client.get(archived_link).status_code)

    def test_library_workspace_resolves_each_public_provider_and_persists_printing_provenance(self):
        from quorune.deck import parse_moxfield_json

        token, _ = self.guest("Importer")
        auth = self.auth(token)
        commander = "Krenko, Tin Street Kingpin"
        moxfield = {"name": "Moxfield fixture", "format": "commander", "boards": {
            "commanders": {"cards": {commander: {"quantity": 1, "card": {"name": commander}}}},
            "mainboard": {"cards": {"Mountain": {"quantity": 99,
                "card": {"name": "Mountain", "set": "m21", "cn": "269", "lang": "ja"}, "tags": ["Mana"]}}},
        }}
        moxfield["boards"]["tokens"] = {"cards": {"Construct": {
            "quantity": 1, "card": {"name": "Construct Token Reference", "set": "tdom", "cn": "1"},
        }}}
        archidekt = {"name": "Archidekt fixture", "cards": [
            {"quantity": 1, "categories": ["Commander"], "card": {"oracleCard": {"name": commander}}},
            {"quantity": 99, "categories": ["Mana"], "card": {"collectorNumber": "269",
                "edition": {"editioncode": "m21"}, "oracleCard": {"name": "Mountain", "lang": "ja"}}},
        ]}
        tappedout = ('Board,Qty,Name,Set,Collector Number,Foil,Tags\n'
                     f'Commander,1,"{commander}",WAR,137,No,\n'
                     'Main,99,Mountain,M21,269,No,Mana\n')
        routes = {
            "moxfield": "https://moxfield.com/decks/commander-fixture",
            "archidekt": "https://archidekt.com/decks/1234/",
            "tappedout": "https://tappedout.net/mtg-decks/commander-fixture/",
        }
        with (
            patch("quorune.deck.fetch_moxfield_deck",
                  side_effect=lambda source, **_options: parse_moxfield_json(moxfield, source=source)),
            patch("quorune.deck_imports._download",
                  side_effect=lambda host, *_args: json.dumps(archidekt) if host == "archidekt.com" else tappedout),
        ):
            for provider, source in routes.items():
                with self.subTest(provider=provider):
                    imported = self.client.post("/api/v1/me/deck-editor/import", headers=auth, json={
                        "name": provider + " copy", "source_url": source,
                    })
                    self.assertEqual(200, imported.status_code, imported.text)
                    deck = imported.json()["deck"]
                    expected_boards = ["commander", "mainboard"]
                    if provider == "moxfield":
                        expected_boards.append("tokens")
                        self.assertEqual("Construct Token Reference", deck["entries"][2]["name"])
                        self.assertEqual("1", deck["entries"][2]["printing"]["collector_number"])
                    self.assertEqual(expected_boards, [entry["board"] for entry in deck["entries"]])
                    self.assertEqual(["Mana"], deck["entries"][1]["tags"])
                    self.assertEqual("269", deck["entries"][1]["printing"]["collector_number"])
                    payload = {"name": deck["name"], "entries": deck["entries"],
                               "origin": {"source_url": deck["source"], "format": deck["metadata"].get("format")}}
                    if provider == "moxfield":
                        checked = self.client.post("/api/v1/me/deck-editor/check", headers=auth, json=payload)
                        self.assertEqual(200, checked.status_code, checked.text)
                        self.assertEqual([], checked.json()["issues"])
                        self.assertEqual([], checked.json()["legality_issues"])
                        self.assertIsNotNone(checked.json()["preflight"])
                    saved = self.client.post("/api/v1/me/decks/draft", headers=auth, json=payload)
                    self.assertEqual(200, saved.status_code, saved.text)
                    deck_id = saved.json()["deck"]["id"]
                    reopened = self.client.get(f"/api/v1/me/decks/{deck_id}", headers=auth).json()["deck"]
                    self.assertEqual(deck["source"], reopened["source"])
                    self.assertEqual(provider, reopened["metadata"]["import_provider"])
                    self.assertEqual(deck["entries"], reopened["entries"])

                    repeat = self.client.post("/api/v1/me/deck-editor/import", headers=auth, json={
                        "name": "Reimport", "source_url": source + "?ref=shared",
                    })
                    self.assertEqual(200, repeat.status_code, repeat.text)
                    self.assertEqual([deck_id], [item["id"] for item in repeat.json()["matches"]])
                    self.assertEqual(provider, repeat.json()["matches"][0]["provider"])

            outsiders = self.auth(self.guest("Other importer")[0])
            response = self.client.post("/api/v1/me/deck-editor/import", headers=outsiders,
                                        json={"name": "Other", "source_url": routes["moxfield"]})
            self.assertNotIn("matches", response.json())
            directory = self.client.get("/api/v1/public/decks", params={"facets": True, "commander": commander}).json()
            self.assertIn(commander, directory["filters"]["commanders"])
            self.assertTrue(directory["decks"])
            self.assertTrue(all(commander in item["commanders"] for item in directory["decks"]))
            self.assertEqual([], self.client.get("/api/v1/public/decks", params={"commander": "Krenko"}).json()["decks"])
            room = self.client.post("/api/v1/rooms", headers=auth, json={"player_count": 2}).json()["room"]
            path = f"/api/v1/rooms/{room['room_id']}/deck"
            conflict = self.client.put(path, headers=auth, json={
                "name": "Repeat", "source_url": routes["moxfield"], "review_import": True,
            })
            self.assertEqual(409, conflict.status_code, conflict.text)
            detail = conflict.json()["detail"]
            self.assertEqual("existing_deck_import", detail["code"])
            self.assertEqual("moxfield", detail["matches"][0]["provider"])
            used = self.client.put(path, headers=auth, json={
                "name": "Existing", "saved_deck_id": detail["matches"][0]["id"],
            })
            self.assertEqual(200, used.status_code, used.text)

    def test_delete_saved_deck_checks_csrf_owner_and_duplicate_table_references(self):
        from quorune.deck import DeckEntry, DeckDefinition

        owner = self.client.post("/api/v1/guests", json={"display_name": "List owner"}).json()
        owner_id = owner["guest"]["guest_id"]
        auth = self.auth(owner["access_token"])
        created = self.client.post("/api/v1/rooms", headers=auth, json={"player_count": 2}).json()
        room_id = created["room"]["room_id"]
        store = self.client.app.state.runtime.store
        deck = DeckDefinition("Library list", [DeckEntry("Mountain", 99)], [])
        with patch("server.store.programs_ready", return_value=True):
            first = store.save_deck(owner_id, room_id, deck, fingerprint="same", preflight={})
        with patch("server.store.programs_ready", return_value=True):
            latest = store.save_deck(owner_id, room_id, deck, fingerprint="same", preflight={})
        endpoint = "/api/v1/me/decks/" + first["deck_id"]
        self.assertEqual(403, self.client.delete(endpoint).status_code)
        self.assertEqual(latest["deck_id"], self.client.get("/api/v1/me/decks", headers=auth).json()["decks"][0]["id"])

        stranger = self.client.post("/api/v1/guests", json={"display_name": "Another pilot"}).json()
        outsider = self.auth(stranger["access_token"])
        joined = self.client.post("/api/v1/rooms/join", headers=outsider, json={
            "invite_code": created["invite_code"], "seat": "B",
        })
        self.assertEqual(200, joined.status_code, joined.text)
        with patch("server.store.programs_ready", return_value=True):
            other = store.save_deck(stranger["guest"]["guest_id"], room_id, deck, fingerprint="same", preflight={})
        self.assertEqual(404, self.client.delete(endpoint, headers=outsider).status_code)

        removed = self.client.delete(endpoint, headers=auth)
        self.assertEqual(200, removed.status_code, removed.text)
        self.assertEqual({"deleted": True}, removed.json())
        self.assertEqual([], self.client.get("/api/v1/me/decks", headers=auth).json()["decks"])
        self.assertEqual(other["deck_id"], self.client.get("/api/v1/me/decks", headers=outsider).json()["decks"][0]["id"])
        for saved in (first, latest):
            item = self.client.get(f"/api/v1/me/decks/{saved['deck_id']}", headers=auth)
            self.assertEqual(404, item.status_code, item.text)
        still_ready = self.client.get(f"/api/v1/rooms/{room_id}", headers=auth).json()["room"]["seats"][0]
        self.assertTrue(still_ready["ready"])
        self.assertEqual(latest["deck_id"], still_ready["deck"]["deck_id"])
        start = store.start_spec(room_id, owner_id)
        self.assertEqual(latest["deck_id"], start.roster[0][2])
        self.assertEqual(deck.to_dict(), start.decks["A"].to_dict())

        fresh = self.client.post("/api/v1/rooms", headers=auth, json={}).json()["room"]["room_id"]
        for archived_selection in (
            {"saved_deck_id": latest["deck_id"]},
            {"edited_deck_id": latest["deck_id"], "entries": [{"name": "Mountain", "quantity": 99, "board": "mainboard"}]},
        ):
            rejected = self.client.put(f"/api/v1/rooms/{fresh}/deck", headers=auth, json={
                "name": deck.name, **archived_selection,
            })
            self.assertEqual(404, rejected.status_code, rejected.text)
        with patch("server.store.programs_ready", return_value=True):
            restored = store.save_deck(owner_id, fresh, deck, fingerprint="same", preflight={})
        self.assertNotEqual(latest["deck_id"], restored["deck_id"])
        self.assertEqual(404, self.client.delete(endpoint, headers=auth).status_code)
        self.assertEqual([restored["deck_id"]], [row["id"] for row in store.saved_decks(owner_id)])
        self.assertEqual(latest["deck_id"], store.start_spec(room_id, owner_id).roster[0][2])

    def test_delete_saved_deck_preserves_retained_game_and_rematch_reference(self):
        from quorune.deck import DeckEntry, DeckDefinition
        from server.store import utc_now

        owner = self.client.post("/api/v1/guests", json={"display_name": "Game host"}).json()
        auth = self.auth(owner["access_token"])
        room_id = self.client.post("/api/v1/rooms", headers=auth, json={}).json()["room"]["room_id"]
        store = self.client.app.state.runtime.store
        deck = DeckDefinition("Archive reference", [DeckEntry("Mountain", 99)], [])
        saved = store.save_deck(owner["guest"]["guest_id"], room_id, deck, fingerprint="archive", preflight={})
        stamp = utc_now()
        with store._connection(write=True) as connection:
            connection.execute("UPDATE rooms SET status = 'started' WHERE room_id = ?", (room_id,))
            connection.execute(
                "INSERT INTO games (game_id, room_id, status, record_path, state_revision, created_at, updated_at) VALUES (?, ?, 'complete', ?, 0, ?, ?)",
                ("retained-game", room_id, "retained-fixture", stamp, stamp),
            )

        response = self.client.delete("/api/v1/me/decks/" + saved["deck_id"], headers=auth)
        self.assertEqual(200, response.status_code, response.text)
        self.restart_client()
        self.assertEqual([], self.client.get("/api/v1/me/decks", headers=auth).json()["decks"])
        games = self.client.get("/api/v1/me/games", headers=auth).json()["games"]
        self.assertEqual(("retained-game", "complete"), (games[0]["game_id"], games[0]["status"]))

        response = self.client.post("/api/v1/games/retained-game/rematch", headers=auth)
        self.assertEqual(200, response.status_code, response.text)
        carried = response.json()["room"]["seats"][0]
        self.assertEqual(saved["deck_id"], carried["deck"]["deck_id"])
        self.assertFalse(carried["ready"])
        self.assertEqual([], self.client.get("/api/v1/me/decks", headers=auth).json()["decks"])

    def test_rematch_keeps_a_discord_relogin_and_an_active_guest_on_their_own_seats(self):
        from dataclasses import replace
        from urllib.parse import parse_qs, urlsplit

        from quorune.deck import DeckDefinition, DeckEntry
        from server.discord_auth import DiscordIdentity, DiscordOAuthSettings

        self.settings = replace(self.settings, discord_oauth=DiscordOAuthSettings(
            "198765432109876543", "configured-test-placeholder", "http://localhost/api/v1/auth/discord/callback",
        ))
        self.restart_client()
        host, _ = self.guest("Host")
        before_link, _ = self.guest("Linked pilot")
        plain_guest, _ = self.guest("Active guest")
        signed_out, _ = self.guest("Signed-out guest")
        opened = self.client.post("/api/v1/rooms", headers=self.auth(host), json={}).json()
        room_id = opened["room"]["room_id"]
        for seat, token in zip("BCD", (before_link, plain_guest, signed_out), strict=True):
            joined = self.client.post("/api/v1/rooms/join", headers=self.auth(token),
                                      json={"invite_code": opened["invite_code"], "seat": seat})
            self.assertEqual(200, joined.status_code, joined.text)

        store = self.client.app.state.runtime.store
        guest_id = store.authenticate(before_link)["guest_id"]
        signed_out_id = store.authenticate(signed_out)["guest_id"]
        deck = DeckDefinition("Linked draft", [DeckEntry("Mountain", 1)], [])
        saved = store.save_deck(guest_id, room_id, deck, fingerprint="linked-fixture", preflight={})
        identity = DiscordIdentity("9007199254740992", "Fixture player")
        state, _ = store.create_discord_attempt(tab_id="a" * 32, link_credential=before_link)
        old_link = store.discord_guest(identity, attempt=store.consume_discord_attempt(state))
        self.assertEqual(200, self.client.post("/api/v1/auth/logout", headers=self.auth(old_link)).status_code)
        self.assertEqual(200, self.client.post("/api/v1/auth/logout", headers=self.auth(signed_out)).status_code)

        game = "a" * 32
        self._insert_community_record(room_id, game, status="complete", winner="B")
        fresh = TestClient(self.client.app)
        self.addCleanup(fresh.close)
        tab = {"Origin": "http://localhost", "X-Commander-Tab": "b" * 32}
        provider = "/api/v1/auth/discord"
        start = fresh.post(provider + "/start", headers=tab, json={})
        self.assertEqual(200, start.status_code, start.text)
        state = parse_qs(urlsplit(start.json()["authorization_url"]).query)["state"][0]
        with patch("server.account_routes.exchange_discord_identity", return_value=identity):
            relogin = fresh.get(provider + "/callback", params={"code": "fixture-code", "state": state},
                                follow_redirects=False)
        self.assertEqual(303, relogin.status_code)
        self.assertEqual(guest_id, fresh.get("/api/v1/me", headers=tab).json()["guest"]["guest_id"])

        endpoint = f"/api/v1/games/{game}/rematch"
        rematch = self.client.post(endpoint, headers=self.auth(host))
        self.assertEqual(200, rematch.status_code, rematch.text)
        room = rematch.json()["room"]
        seats = {seat["seat"]: seat for seat in room["seats"]}
        self.assertEqual(guest_id, seats["B"]["guest_id"])
        self.assertEqual(saved["deck_id"], seats["B"]["deck"]["deck_id"])
        self.assertEqual(store.authenticate(plain_guest)["guest_id"], seats["C"]["guest_id"])
        self.assertIsNone(seats["D"]["guest_id"])
        self.assertEqual(room["room_id"], fresh.post(endpoint, headers={
            **tab, "X-CSRF-Token": fresh.cookies[CSRF_COOKIE_NAME],
        }).json()["room"]["room_id"])
        self.assertEqual("D", store.guest_seat(room_id, signed_out_id))

    def test_structured_deck_editor_preserves_board_tags_and_physical_printing(self):
        token, _ = self.guest("Visual editor owner")
        auth = self.auth(token)
        room = self.client.post("/api/v1/rooms", headers=auth, json={}).json()["room"]["room_id"]
        endpoint = f"/api/v1/rooms/{room}/deck"
        original = self.client.put(endpoint, headers=auth, json={
            "name": "Original", "commander": "Krenko, Tin Street Kingpin",
            "decklist": "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain",
        })
        self.assertEqual(200, original.status_code, original.text)
        prior = original.json()["deck"]["deck_id"]
        edited = self.client.put(endpoint, headers=auth, json={
            "name": "Edited", "edited_deck_id": prior,
            "entries": [
                {"name": "Krenko, Tin Street Kingpin", "quantity": 1, "board": "commander", "tags": ["Token engine"]},
                {"name": "Mountain", "quantity": 99, "board": "mainboard", "tags": ["Mana"],
                 "printing": {"set_code": "dmu", "collector_number": "272", "language": "ja", "finish": "foil"}},
            ],
        })
        self.assertEqual(200, edited.status_code, edited.text)
        new_id = edited.json()["deck"]["deck_id"]
        self.assertNotEqual(prior, new_id)
        visible = self.client.get(endpoint, headers=auth)
        self.assertEqual(200, visible.status_code, visible.text)
        self.assertEqual("private, no-store", visible.headers["Cache-Control"])
        payload = visible.json()
        self.assertEqual(prior, payload["source_deck_id"])
        self.assertEqual(["Krenko, Tin Street Kingpin"], payload["deck"]["commanders"])
        self.assertEqual(["Token engine"], payload["deck"]["entries"][0]["tags"])
        self.assertEqual({
            "set_code": "dmu", "collector_number": "272", "language": "ja", "finish": "foil",
        }, payload["deck"]["entries"][1]["printing"])
        self.assertIn("Mountain", payload["card_refs"])
        self.assertEqual(404, self.client.get(f"/api/v1/me/decks/{new_id}", headers=auth).status_code)
        library = self.client.get("/api/v1/me/decks", headers=auth).json()["decks"]
        self.assertEqual([(prior, "Original")], [(deck["id"], deck["name"]) for deck in library])

        cleared = self.client.delete(endpoint, headers=auth)
        self.assertEqual(200, cleared.status_code, cleared.text)
        self.assertEqual(payload, cleared.json()["editor"])
        self.assertEqual(404, self.client.get(endpoint, headers=auth).status_code)

        resubmitted = self.client.put(endpoint, headers=auth, json={
            "name": payload["deck"]["name"], "edited_deck_id": payload["source_deck_id"],
            "entries": payload["deck"]["entries"],
        })
        self.assertEqual(200, resubmitted.status_code, resubmitted.text)
        self.assertEqual(payload, self.client.get(endpoint, headers=auth).json())
        self.assertEqual(library, self.client.get("/api/v1/me/decks", headers=auth).json()["decks"])

    def test_lobby_import_visibility_separates_table_and_library_decks(self):
        for choice in ("public", "private", "session"):
            with self.subTest(choice=choice):
                host, _ = self.guest(f"Import {choice}")
                headers = self.auth(host)
                room = self.client.post("/api/v1/rooms", headers=headers, json={}).json()["room"]
                endpoint = f"/api/v1/rooms/{room['room_id']}/deck"
                response = self.client.put(endpoint, headers=headers, json={
                    "name": choice, "commander": "Krenko, Tin Street Kingpin",
                    "decklist": "99 Mountain", "import_visibility": choice,
                })
                self.assertEqual(200, response.status_code, response.text)
                submitted = response.json()["deck"]
                library = self.client.get("/api/v1/me/decks", headers=headers).json()["decks"]
                editor = self.client.get(endpoint, headers=headers).json()
                self.assertEqual(choice, editor["deck"]["name"])
                self.assertEqual(submitted.get("saved_deck_id"), editor["source_deck_id"])
                frozen = submitted["deck_id"]
                self.assertEqual(404, self.client.get(f"/api/v1/public/decks/{frozen}").status_code)
                if choice == "session":
                    self.assertNotIn("saved_deck_id", submitted)
                    self.assertEqual([], library)
                    continue
                saved = submitted["saved_deck_id"]
                self.assertNotEqual(frozen, saved)
                self.assertEqual([saved], [deck["id"] for deck in library])
                public = self.client.get(f"/api/v1/public/decks/{saved}")
                self.assertEqual(200 if choice == "public" else 404, public.status_code)
                rejected = self.client.put(endpoint, headers=headers, json={
                    "name": choice, "saved_deck_id": saved, "import_visibility": "public",
                })
                self.assertEqual(422, rejected.status_code)

    def test_room_deck_editor_reads_and_clears_only_the_requesting_seat(self):
        host, _ = self.guest("Room deck owner")
        player, _ = self.guest("Room deck peer")
        outsider, _ = self.guest("Room deck outsider")
        room = self.client.post("/api/v1/rooms", headers=self.auth(host), json={}).json()
        endpoint = f"/api/v1/rooms/{room['room']['room_id']}/deck"
        joined = self.client.post("/api/v1/rooms/join", headers=self.auth(player), json={
            "invite_code": room["invite_code"], "seat": "B",
        })
        self.assertEqual(200, joined.status_code, joined.text)
        for token, name in ((host, "Host list"), (player, "Peer list")):
            response = self.client.put(endpoint, headers=self.auth(token), json={
                "name": name, "commander": "Krenko, Tin Street Kingpin", "decklist": "99 Mountain",
            })
            self.assertEqual(200, response.status_code, response.text)
            editor = self.client.get(endpoint, headers=self.auth(token)).json()
            self.assertEqual(name, editor["deck"]["name"])
            self.assertEqual(response.json()["deck"]["deck_id"], editor["source_deck_id"])
        self.assertEqual(404, self.client.get(endpoint, headers=self.auth(outsider)).status_code)
        self.assertEqual(403, self.client.delete(endpoint, headers=self.auth(outsider)).status_code)
        cleared = self.client.delete(endpoint, headers=self.auth(player)).json()
        self.assertEqual("Peer list", cleared["editor"]["deck"]["name"])
        self.assertEqual(404, self.client.get(endpoint, headers=self.auth(player)).status_code)
        self.assertEqual("Host list", self.client.get(endpoint, headers=self.auth(host)).json()["deck"]["name"])

    def test_land_identity_rejection_preserves_private_room_submission(self):
        owner, _ = self.guest("Land owner")
        peer, _ = self.guest("Land peer")
        created = self.client.post("/api/v1/rooms", headers=self.auth(owner), json={})
        self.assertEqual(201, created.status_code, created.text)
        room = created.json()
        endpoint = f"/api/v1/rooms/{room['room']['room_id']}/deck"
        joined = self.client.post("/api/v1/rooms/join", headers=self.auth(peer), json={
            "invite_code": room["invite_code"], "seat": "B",
        })
        self.assertEqual(200, joined.status_code, joined.text)

        def submit(land):
            return self.client.put(endpoint, headers=self.auth(owner), json={
                "name": f"Private list with {land}", "commander": "Azami, Lady of Scrolls",
                "decklist": f"98 Island\n1 {land}\n",
            })

        def current():
            response = self.client.get(endpoint, headers=self.auth(owner))
            self.assertEqual(200, response.status_code, response.text)
            self.assertIn("no-store", response.headers["cache-control"])
            return response.json()

        # A typed nonbasic and a fetch land mentioning other types are legal.
        for land in ("Mystic Sanctuary", "Scalding Tarn"):
            accepted = submit(land)
            self.assertEqual(200, accepted.status_code, accepted.text)
            self.assertEqual("legal", accepted.json()["format_legality"]["status"])
            saved = current()
            self.assertEqual(accepted.json()["deck"]["deck_id"], saved["source_deck_id"])
        # Cover a basic, a dual subtype, and a second face outside the identity.
        for land in ("Mountain", "Steam Vents", "Riverglide Pathway // Lavaglide Pathway"):
            with self.subTest(land=land):
                rejected = submit(land)
                self.assertEqual(409, rejected.status_code, rejected.text)
                self.assertIn(f"Color identity warning: {land}", rejected.text)
                self.assertNotIn("legality_confirmation_required", rejected.text)
                self.assertEqual(saved, current())
                hidden = self.client.get(endpoint, headers=self.auth(peer))
                self.assertEqual(404, hidden.status_code, hidden.text)
                self.assertNotIn("Scalding Tarn", hidden.text)

    def test_deck_upload_accepts_printed_copy_limits_and_rejects_the_next_copy(self):
        player, _ = self.guest("Copy Limit Pilot")
        created = self.client.post("/api/v1/rooms", headers=self.auth(player), json={"seed": 9035})
        self.assertEqual(201, created.status_code, created.text)
        room = created.json()["room"]["room_id"]
        cases = (
            ("Persistent Petitioners", 2, "Island", "Azami, Lady of Scrolls", 200),
            ("Seven Dwarves", 7, "Mountain", "Krenko, Tin Street Kingpin", 200),
            ("Seven Dwarves", 8, "Mountain", "Krenko, Tin Street Kingpin", 409),
            ("Nazgûl", 9, "Swamp", "Drana, Kalastria Bloodchief", 200),
            ("Nazgûl", 10, "Swamp", "Drana, Kalastria Bloodchief", 409),
        )
        for name, copies, land, commander, status in cases:
            with self.subTest(card=name, copies=copies):
                response = self.client.put(f"/api/v1/rooms/{room}/deck", headers=self.auth(player), json={
                    "name": f"Printed copy limit for {name}", "commander": commander,
                    "decklist": f"Commander:\n1 {commander}\nMainboard:\n{copies} {name}\n{99 - copies} {land}\n",
                })
                self.assertEqual(status, response.status_code, response.text)
                if status == 200:
                    self.assertEqual("legal", response.json()["format_legality"]["status"])
                else:
                    self.assertIn("printed limit", response.text)

    def test_deck_upload_distinguishes_card_rules_from_match_rules(self):
        player, _ = self.guest("Rules Readiness Pilot")
        response = self.client.post("/api/v1/rooms", headers=self.auth(player), json={})
        self.assertEqual(201, response.status_code, response.text)
        room = response.json()["room"]["room_id"]
        deck = {
            "name": "Rules readiness",
            "commander": "Krenko, Tin Street Kingpin",
            "decklist": "Commander:\n1 Krenko, Tin Street Kingpin\nMainboard:\n99 Mountain\n",
        }

        def submit():
            with patch.dict(FORMAT_PROFILE_CAPABILITIES, {"commander_review": ()}):
                response = self.client.put(
                    f"/api/v1/rooms/{room}/deck", headers=self.auth(player), json=deck
                )
            self.assertEqual(200, response.status_code, response.text)
            return response.json()["preflight"]

        ready = submit()
        self.assertEqual(100, ready["fully_playable_cards"])
        self.assertTrue(ready["card_rules_ready"])
        self.assertTrue(ready["programs_ready"])
        self.assertFalse(ready["trusted_only_ready"])

        commander = self.client.app.state.runtime.card_db.lookup(deck["commander"])

        def missing_commander_binding(program, **kwargs):
            binding = bind_card_program_runtime(program, **kwargs)
            if program.oracle_id == commander.oracle_id:
                binding["strict_capability_ready"] = False
            return binding

        with patch("quorune.preflight.bind_card_program_runtime", side_effect=missing_commander_binding):
            blocked = submit()
        self.assertFalse(blocked["card_rules_ready"])
        self.assertFalse(blocked["trusted_only_ready"])
        self.assertTrue(blocked["programs_ready"])

        def untrusted_commander(program, **kwargs):
            binding = missing_commander_binding(program, **kwargs)
            if program.oracle_id == commander.oracle_id:
                binding["compatible_ready"] = False
            return binding

        with patch("quorune.preflight.bind_card_program_runtime", side_effect=untrusted_commander):
            rejected = submit()
        self.assertFalse(rejected["programs_ready"])
        self.assertEqual([commander.name], rejected["problem_card_names"])
        path = f"/api/v1/rooms/{room}"
        seat = self.client.get(path, headers=self.auth(player)).json()["room"]["seats"][0]
        self.assertFalse(seat["ready"])
        editor = self.client.get(path + "/deck", headers=self.auth(player))
        self.assertEqual(200, editor.status_code)
        self.assertIn(commander.name, editor.text)

    def test_websocket_origin_accepts_exact_same_origin_and_rejects_foreign(self):
        configured = ("http://127.0.0.1:5173",)
        for origin, host, scheme, expected in (
            ("http://127.0.0.1:8000", "127.0.0.1:8000", "ws", True),
            ("https://example.test", "example.test:443", "wss", True),
            ("https://example.test:443", "example.test", "https", True),
            ("http://example.test", "example.test:80", "http", True),
            ("http://example.test", "example.test", "wss", False),
            ("https://example.test", "example.test", "ws", False),
            ("https://example.test:8443", "example.test", "wss", False),
            ("https://elsewhere.test", "example.test", "wss", False),
            ("https://example.test/table", "example.test", "wss", False),
            ("http://127.0.0.1:5173", "example.test", "wss", True),
            (None, "example.test", "wss", True),
            ("", "example.test", "wss", False),
        ):
            with self.subTest(origin=origin, host=host, scheme=scheme):
                self.assertEqual(expected, _websocket_origin_allowed(origin, host, scheme, configured))

    def test_secure_stream_applies_scheme_before_projection_and_keeps_raw_clients(self):
        from starlette.websockets import WebSocketDisconnect

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        url = f"wss://testserver/api/v1/games/{game_id}/stream"
        headers = {"cookie": f"{COOKIE_NAME}={tokens[0]}"}
        with self.assertRaises(WebSocketDisconnect) as denied:
            with self.client.websocket_connect(url, headers={**headers, "origin": "http://testserver"}):
                self.fail("The wrong-scheme origin was accepted")
        self.assertEqual(1008, denied.exception.code)

        for origin in ({}, {"origin": "https://testserver"}):
            with self.subTest(origin=origin), self.client.websocket_connect(url, headers={**headers, **origin}) as stream:
                packet = stream.receive_json()["packet"]
                self.assertEqual("pilot:A", packet["principal"])
                self.assertIn("hand", packet["state"]["players"]["A"])
                self.assertNotIn("hand", packet["state"]["players"]["B"])

    def test_submitted_deck_readiness_separates_snapshot_drift_and_private_card_reasons(self):
        from unittest.mock import patch

        host, _ = self.guest("Deck owner")
        guest, _ = self.guest("Second seat")
        created = self.client.post("/api/v1/rooms", headers=self.auth(host), json={"player_count": 2})
        self.assertEqual(201, created.status_code, created.text)
        room = created.json()["room"]["room_id"]
        invite = created.json()["invite_code"]
        joined = self.client.post("/api/v1/rooms/join", headers=self.auth(guest), json={"invite_code": invite, "seat": "B"})
        self.assertEqual(200, joined.status_code, joined.text)

        assessment = {
            "trusted_only_ready": False,
            "source_hash_drift_cards": ["Ornithopter"],
            "cards": [
                {"name": "Ornithopter", "status": "partial", "source_hash_match": False, "unresolved": ["cast_cost"]},
                {"name": "Viscera Seer", "status": "partial", "unresolved": ["activated_ability:ab1"]},
            ],
        }
        with patch("server.deck_readiness.semantic_preflight", return_value=assessment):
            submitted = self.client.put(f"/api/v1/rooms/{room}/deck", headers=self.auth(host), json={
                "name": "Saved deck", "commander": "Yargle and Multani",
                "decklist": "1 Viscera Seer\n1 Ornithopter\n97 Swamp",
            })
        self.assertEqual(200, submitted.status_code, submitted.text)
        self.assertEqual("legal", submitted.json()["format_legality"]["status"])
        readiness = submitted.json()["preflight"]
        self.assertFalse(readiness["trusted_only_ready"])
        self.assertTrue(readiness["data_integrity_issue"])
        self.assertEqual(readiness["affected_cards"], [
            {"name": "Ornithopter", "reasons": ["The verified rules use different card data"]},
            {"name": "Viscera Seer", "reasons": ["Activated ability needs additional rules support"]},
        ])

        self.restart_client()
        owned = self.client.get(f"/api/v1/rooms/{room}", headers=self.auth(host)).json()["room"]["seats"][0]
        public = self.client.get(f"/api/v1/rooms/{room}", headers=self.auth(guest)).json()["room"]["seats"][0]
        self.assertEqual(readiness, owned["deck"]["preflight"])
        self.assertFalse(public["ready"])
        self.assertNotIn("preflight", public["deck"])
        self.assertFalse(owned["deck"]["coverage_complete"])
        self.assertNotIn("coverage_complete", public["deck"])

    def test_rulings_conflict_saves_a_private_draft_and_blocks_admission(self):
        from unittest.mock import AsyncMock, patch

        from quorune.card_programs.adapters import card_program_from_semantic_programs
        from quorune.semantics import SemanticProgram

        host, _ = self.guest("Deck owner")
        guest, _ = self.guest("Other player")
        created = self.client.post("/api/v1/rooms", headers=self.auth(host), json={"player_count": 2}).json()
        room_id = created["room"]["room_id"]
        room_path = f"/api/v1/rooms/{room_id}"
        joined = self.client.post("/api/v1/rooms/join", headers=self.auth(guest), json={"invite_code": created["invite_code"], "seat": "B"})
        self.assertEqual(200, joined.status_code, joined.text)
        deck = {"name": "Rules check witness", "commander": "Yargle and Multani", "decklist": "99 Swamp"}
        warmed = Event()

        async def accept_guest_prints(*args, **kwargs):
            warmed.set()
            return {}

        # The accepted seat's warmup runs in the background. Keep its
        # observer installed until it runs, even on a busy Windows worker.
        with patch("server.app.CardImageCache.prefetch", side_effect=accept_guest_prints):
            ready = self.client.put(f"{room_path}/deck", headers=self.auth(guest), json=deck)
            self.assertEqual(200, ready.status_code, ready.text)
            self.assertTrue(warmed.wait(15), "Accepted deck did not schedule its prints")
        with CardDatabase(self.settings.card_db) as card_db:
            oracle_id = card_db.lookup("Swamp", fuzzy=False).oracle_id
        reviewed = SemanticProgram(key="swamp-reviewed", label="Reviewed fixture", oracle_id=oracle_id, ability_id="ability:reviewed",
            provenance={"authored_by": "fixture review", "source_rulings_hash": "1" * 64})
        generated = SemanticProgram(key="swamp-generated", label="Generated fixture", oracle_id=oracle_id, ability_id="ability:generated",
            provenance={"template_id": "fixture template", "source_rulings_hash": "2" * 64})

        def conflict(*_args, **_kwargs):
            return card_program_from_semantic_programs([reviewed, generated])

        runtime = self.client.app.state.runtime
        with (
            patch("server.deck_readiness.semantic_preflight", side_effect=conflict),
            patch.object(runtime, "warm_room_artwork", wraps=runtime.warm_room_artwork) as scheduled,
            patch("server.app.CardImageCache.prefetch", new_callable=AsyncMock) as prefetch,
        ):
            draft = self.client.put(f"{room_path}/deck", headers=self.auth(host), json=deck)
        scheduled.assert_not_called()
        prefetch.assert_not_called()
        self.assertEqual(200, draft.status_code, draft.text)
        receipt = draft.json()
        self.assertEqual("legal", receipt["format_legality"]["status"])
        self.assertTrue(receipt["preflight"]["data_integrity_issue"])
        blocker, = receipt["preflight"]["data_integrity_blockers"]
        self.assertEqual("rulings_source_mismatch", blocker["kind"])
        self.assertEqual("Swamp", blocker["card"])
        self.assertEqual(oracle_id, blocker["oracle_id"])
        self.assertTrue(blocker["diagnostic_id"].startswith("card-data-"))
        self.assertEqual({"1" * 64, "2" * 64}, {program["rulings_hash"] for program in blocker["programs"]})

        owned = self.client.get(room_path, headers=self.auth(host)).json()["room"]["seats"][0]
        other = self.client.get(room_path, headers=self.auth(guest)).json()["room"]["seats"][0]
        self.assertFalse(owned["ready"])
        self.assertEqual([blocker], owned["deck"]["preflight"]["data_integrity_blockers"])
        self.assertNotIn("preflight", other["deck"])
        deck_id = receipt["deck"]["deck_id"]
        saved = self.client.get(f"/api/v1/me/decks/{deck_id}", headers=self.auth(host))
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertIn("Swamp", {entry["name"] for entry in saved.json()["deck"]["entries"]})
        self.assertEqual(409, self.client.post(f"{room_path}/start", headers=self.auth(host)).status_code)

    def test_deck_review_compares_all_mismatches_and_pins_reviewed_match(self):
        from unittest.mock import AsyncMock, patch

        with CardDatabase(self.settings.card_db) as database:
            earlier_hash = database_fingerprint(database)["metadata_hash"]
            swat = database.lookup("Deflecting Swat", fuzzy=False).oracle_id
            rollick = database.lookup("Deadly Rollick", fuzzy=False).oracle_id
        reviewed_dir = self.settings.card_snapshot_dir / "reviewed"
        reviewed_dir.mkdir(parents=True)
        earlier = reviewed_dir / f"{earlier_hash}.sqlite3"
        self.client.__exit__(None, None, None)
        shutil.copy2(self.settings.card_db, earlier)
        with closing(sqlite3.connect(self.settings.card_db)) as connection, connection:
            connection.execute(
                "INSERT INTO rulings(oracle_id, published_at, source, comment) VALUES (?, ?, ?, ?)",
                (swat, "2026-11-20", "wotc", "A new ruling in the test snapshot."),
            )
            # The all-ASCII variant is a reviewed equivalent. Changing one
            # ruling gives this fixture a distinct formatting-only fingerprint.
            changed = connection.execute(
                """
                UPDATE rulings SET comment = REPLACE(comment, ?, ?)
                WHERE rowid = (
                    SELECT rowid FROM rulings
                    WHERE oracle_id = ? AND INSTR(comment, ?) > 0
                    ORDER BY published_at, source, comment LIMIT 1
                )
                """,
                ("’", "'", rollick, "’"),
            ).rowcount
            self.assertEqual(1, changed)
            connection.execute(
                "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
                ("scryfall_rulings_updated_at", "2026-11-20T12:00:00Z"),
            )
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()

        host, _ = self.guest("Host")
        other, _ = self.guest("Guest")
        created = self.client.post(
            "/api/v1/rooms", headers=self.auth(host), json={"player_count": 2},
        ).json()
        room_path = f"/api/v1/rooms/{created['room']['room_id']}"
        joined = self.client.post(
            "/api/v1/rooms/join", headers=self.auth(other), json={"invite_code": created["invite_code"], "seat": "B"},
        )
        self.assertEqual(200, joined.status_code, joined.text)
        with patch("server.app.CardImageCache.prefetch", new_callable=AsyncMock):
            waiting = self.client.put(f"{room_path}/deck", headers=self.auth(host), json={
                "name": "Source review", "commander": "Mishra, Eminent One",
                "decklist": "1 Deflecting Swat\n1 Deadly Rollick\n49 Mountain\n48 Swamp",
            })
            ready = self.client.put(f"{room_path}/deck", headers=self.auth(other), json={
                "name": "Other deck", "commander": "Yargle and Multani", "decklist": "99 Swamp",
            })
        self.assertEqual(200, waiting.status_code, waiting.text)
        self.assertEqual(200, ready.status_code, ready.text)
        blockers = {
            item["card"]: item["comparison"]["changes"]
            for item in waiting.json()["preflight"]["data_integrity_blockers"]
        }
        self.assertEqual({"Deadly Rollick", "Deflecting Swat"}, set(blockers))
        self.assertEqual([{
            "kind": "added",
            "after": {"text": "A new ruling in the test snapshot.", "source": "wotc", "published_at": "2026-11-20"},
        }], blockers["Deflecting Swat"])
        self.assertEqual({"formatting"}, {change["kind"] for change in blockers["Deadly Rollick"]})
        visible = self.client.get(room_path, headers=self.auth(other)).json()["room"]["seats"][0]
        self.assertFalse(visible["ready"])
        self.assertNotIn("preflight", visible["deck"])

        path = f"{room_path}/start"
        override = {"use_reviewed_card_data": True, "first_player": "B", "starting_life": 27}
        self.assertEqual(409, self.client.post(path, headers=self.auth(host)).status_code)
        self.assertEqual(403, self.client.post(path, headers=self.auth(other), json=override).status_code)
        unavailable = earlier.with_suffix(".unavailable")
        self.client.__exit__(None, None, None)
        earlier.rename(unavailable)
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()
        missing = self.client.post(path, headers=self.auth(host), json=override)
        self.assertEqual(409, missing.status_code, missing.text)
        self.assertIn("No retained card data passed", missing.text)
        unavailable.rename(earlier)
        started = self.client.post(path, headers=self.auth(host), json=override)
        self.assertEqual(200, started.status_code, started.text)
        game_id = started.json()["game_id"]
        record_dir = self.settings.game_root / game_id
        manifest = json.loads((record_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(earlier_hash, manifest["scryfall"]["metadata_hash"])
        self.assertEqual(["B", "A"], manifest["turn_order"])
        with CardDatabase(self.settings.card_db) as active:
            self.assertNotEqual(earlier_hash, database_fingerprint(active)["metadata_hash"])

        self.restart_client()
        resumed = self.client.get(f"/api/v1/games/{game_id}/state?full=true", headers=self.auth(other))
        self.assertEqual(200, resumed.status_code, resumed.text)
        state = resumed.json()["packet"]["state"]
        self.assertEqual(game_id, state["game"]["id"])
        self.assertEqual({27}, {player["life"] for player in state["players"].values()})
        with CardDatabase(earlier) as database:
            self.assertTrue(replay_record(record_dir, database, verify=True)["ok"])

    def test_browser_tabs_keep_distinct_guests_in_one_cookie_jar(self):
        tab_a = "a" * 32
        tab_b = "b" * 32
        alice = self.client.post(
            "/api/v1/guests",
            headers={"X-Commander-Tab": tab_a},
            json={"display_name": "Alice tab"},
        )
        unregistered_tab = self.client.get(
            "/api/v1/me", headers={"X-Commander-Tab": tab_b}
        )
        bob = self.client.post(
            "/api/v1/guests",
            headers={"X-Commander-Tab": tab_b},
            json={"display_name": "Bob tab"},
        )
        self.assertEqual(201, alice.status_code, alice.text)
        self.assertNotIn("access_token", alice.json())
        self.assertEqual(401, unregistered_tab.status_code, unregistered_tab.text)
        self.assertEqual(201, bob.status_code, bob.text)

        restored_a = self.client.get(
            "/api/v1/me", headers={"X-Commander-Tab": tab_a}
        )
        restored_b = self.client.get(
            "/api/v1/me", headers={"X-Commander-Tab": tab_b}
        )
        cookie_fallback = self.client.get("/api/v1/me")

        self.assertEqual("Alice tab", restored_a.json()["guest"]["display_name"])
        self.assertEqual("Bob tab", restored_b.json()["guest"]["display_name"])
        self.assertEqual("Bob tab", cookie_fallback.json()["guest"]["display_name"])

    def test_room_profile_must_match_the_occupied_seats_before_start(self):
        from server.store import StoreConflict

        store = self.client.app.state.runtime.store
        for capacity, seats, expected, wrong in (
            (2, "AB", "commander_duel", "commander_multiplayer"),
            (4, "ACD", "commander_multiplayer", "commander_duel"),
        ):
            with self.subTest(seats=seats):
                room_id, tokens = self.create_ready_room(capacity, occupied=seats)
                with store._connection() as connection:
                    owner = connection.execute(
                        "SELECT owner_guest_id FROM rooms WHERE room_id = ?", (room_id,)
                    ).fetchone()[0]
                self.assertEqual(expected, store.start_spec(room_id, owner).profile)
                with store._connection(write=True) as connection:
                    connection.execute("UPDATE rooms SET format_profile = ? WHERE room_id = ?",
                                       (wrong, room_id))
                with self.assertRaisesRegex(StoreConflict, "profile"):
                    store.start_spec(room_id, owner)
                response = self.client.post(f"/api/v1/rooms/{room_id}/start",
                                            headers=self.auth(tokens[0]), json={"first_player": "A"})
                self.assertEqual(409, response.status_code, response.text)
                with store._connection() as connection:
                    row = connection.execute(
                        "SELECT status, format_profile FROM rooms WHERE room_id = ?", (room_id,)
                    ).fetchone()
                self.assertEqual(("open", wrong), tuple(row))

    def test_two_player_room_starts_as_commander_duel(self):
        from unittest.mock import patch

        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import _VALIDATION_REGISTRY
        from quorune.runtime import GameManager

        alice, _ = self.guest("Duel A")
        bob, _ = self.guest("Duel B")
        carol, _ = self.guest("Duel C")
        created = self.client.post(
            "/api/v1/rooms",
            headers=self.auth(alice),
            json={"seed": 1, "player_count": 2},
        )
        self.assertEqual(201, created.status_code, created.text)
        room = created.json()["room"]
        invite = created.json()["invite_code"]
        self.assertEqual(2, room["seat_count"])
        self.assertEqual("commander_duel", room["format_profile"])
        self.assertEqual(["A", "B"], [seat["seat"] for seat in room["seats"]])
        invalid_seat = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(carol),
            json={"invite_code": invite, "seat": "C"},
        )
        self.assertEqual(404, invalid_seat.status_code, invalid_seat.text)
        joined = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(bob),
            json={"invite_code": invite, "seat": "B"},
        )
        self.assertEqual(200, joined.status_code, joined.text)
        for token, name, commander, fixture in (
            (alice, "Duel A", "Zimone and Dina", "zimone-and-dina.txt"),
            (bob, "Duel B", "Mishra, Eminent One", "mishra-eminent-one.txt"),
        ):
            uploaded = self.client.put(
                f"/api/v1/rooms/{room['room_id']}/deck",
                headers=self.auth(token),
                json={
                    "name": name,
                    "commander": commander,
                    "decklist": (ROOT / "examples" / fixture).read_text(encoding="utf-8"),
                },
            )
            self.assertEqual(200, uploaded.status_code, uploaded.text)
        start_path = f"/api/v1/rooms/{room['room_id']}/start"
        forbidden = self.client.post(
            start_path, headers=self.auth(bob), json={"first_player": "B", "starting_life": 27},
        )
        self.assertEqual(403, forbidden.status_code, forbidden.text)
        for options in ({"first_player": "C"}, {"starting_life": 0}, {"starting_life": True}, {"starting_life": 12.5}):
            with self.subTest(options=options):
                invalid = self.client.post(start_path, headers=self.auth(alice), json=options)
                self.assertEqual(422, invalid.status_code, invalid.text)
        # Change the active reviewer after submission. Both the cached
        # approval and Start must see the same new, rejecting policy.
        with (
            patch("server.room_rules.assess_deck", return_value={"cards": [], "compatibility_ready": True}) as review,
            patch("server.app.assess_deck", review),
        ):
            blocked = self.client.post(start_path, headers=self.auth(alice), json={"first_player": "B"})
        review.assert_called()
        self.assertEqual(409, blocked.status_code, blocked.text)
        self.assertIn("trusted card programs", blocked.text)
        self.assertEqual([], list(self.settings.game_root.glob("*/manifest.json")))
        add = GameManager.add

        async def checked_add(manager, *args, **kwargs):
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            return await add(manager, *args, **kwargs)

        with (
            patch.object(CapabilityRegistry, "from_path", wraps=CapabilityRegistry.from_path) as loader,
            patch.object(GameManager, "add", checked_add),
        ):
            started = self.client.post(
                start_path,
                headers=self.auth(alice),
                json={"first_player": "B"},
            )
        # A separately scoped in-flight room warmup can also load the registry.
        # Session startup still shares one validated input inside its own scope.
        self.assertIn(loader.call_count, (1, 2))
        self.assertEqual(200, started.status_code, started.text)
        self.assertEqual("commander_duel", started.json()["profile"])
        game_id = started.json()["game_id"]
        summary = self.client.get(
            f"/api/v1/games/{game_id}", headers=self.auth(alice)
        ).json()["game"]
        packet = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(alice),
        ).json()["packet"]
        progress = self.client.get(
            f"/api/v1/games/{game_id}/progress",
            headers=self.auth(alice),
        )
        outsider_progress = self.client.get(
            f"/api/v1/games/{game_id}/progress",
            headers=self.auth(carol),
        )
        self.assertEqual("commander_duel", summary["format_profile"])
        self.assertEqual({"A", "B"}, set(packet["state"]["players"]))
        self.assertEqual({40}, {player["life"] for player in packet["state"]["players"].values()})
        self.assertEqual(200, progress.status_code, progress.text)
        self.assertEqual(0, progress.json()["queue_depth"])
        self.assertFalse(progress.json()["persistence"]["pending"])
        self.assertEqual(403, outsider_progress.status_code)
        record_dir = self.settings.game_root / game_id
        checkpoint = json.loads(
            (record_dir / "checkpoint.json").read_text(encoding="utf-8")
        )
        self.assertEqual(["B", "A"], checkpoint["state"]["turn_order"])
        self.assertEqual(
            "trusted_only", checkpoint["state"]["config"]["semantic_policy"]
        )
        self.assertFalse(
            checkpoint["state"]["config"]["auto_pass_empty_priority"]
        )
        self.assertTrue(
            checkpoint["state"]["config"]["manual_active_main_phase"]
        )
        self.assertEqual("debug", checkpoint["state"]["config"]["trace_level"])
        semantics = json.loads(
            (record_dir / "semantics.json").read_text(encoding="utf-8")
        )
        semantic_keys = set(semantics.get("programs", {}))
        self.assertIn(
            "256b8c23-589e-429d-9e6e-433d55079eb4:trigger:enter",
            semantic_keys,
        )
        self.assertIn(
            "ea5103f5-27e0-4eb1-902c-7f34652d6bf3:spell:front",
            semantic_keys,
        )

    def test_owner_removes_a_player_and_replaces_an_unstarted_room(self):
        alice, _ = self.guest("Room owner")
        bob, _ = self.guest("Removable player")
        created = self.client.post(
            "/api/v1/rooms",
            headers=self.auth(alice),
            json={"seed": 1, "player_count": 4},
        )
        room_id = created.json()["room"]["room_id"]
        old_invite = created.json()["invite_code"]
        joined = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(bob),
            json={"invite_code": old_invite, "seat": "B"},
        )
        self.assertEqual(200, joined.status_code, joined.text)
        removed = self.client.delete(
            f"/api/v1/rooms/{room_id}/seats/B",
            headers=self.auth(alice),
        )
        self.assertEqual(200, removed.status_code, removed.text)
        self.assertIsNone(removed.json()["room"]["seats"][1]["guest_id"])
        expelled = self.client.get(
            f"/api/v1/rooms/{room_id}", headers=self.auth(bob)
        )
        self.assertEqual(403, expelled.status_code, expelled.text)

        replacement = self.client.post(
            f"/api/v1/rooms/{room_id}/replace",
            headers=self.auth(alice),
            json={"seed": 2, "player_count": 2},
        )
        self.assertEqual(200, replacement.status_code, replacement.text)
        next_room = replacement.json()["room"]
        self.assertNotEqual(room_id, next_room["room_id"])
        self.assertEqual(2, next_room["seat_count"])
        self.assertEqual("commander_duel", next_room["format_profile"])
        stale = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(bob),
            json={"invite_code": old_invite, "seat": "B"},
        )
        self.assertEqual(404, stale.status_code, stale.text)

    def test_relocated_pinned_catalog_preserves_exact_bird_variant(self):
        from hashlib import sha256
        from unittest.mock import AsyncMock

        from server.deck_tokens import deck_tokens

        tmp_path = self.settings.static_dir.parent
        printing = "38bdfde4-80b7-452e-97dd-691b46d46714"
        wrong_printing = "7f9f2728-b8fc-4f26-a9cf-bd93213c5650"
        bird_oracle = "ee6f463c-5dd3-4a1d-8543-7f7cf7f27f48"
        producer_oracle = "1c9834c6-1f60-48ba-8e2f-f5188b862934"
        token_type = "Token Creature — Bird"
        bulk = tmp_path / "oracle-cards.jsonl"
        bulk.write_text("\n".join(json.dumps(row) for row in [
            {"id": printing, "oracle_id": bird_oracle, "name": "Bird", "layout": "token", "type_line": token_type},
            {"id": wrong_printing, "oracle_id": wrong_printing, "name": "Bird", "layout": "token", "type_line": token_type},
            {"oracle_id": producer_oracle, "layout": "normal", "all_parts": [
                {"id": printing, "component": "token", "name": "Bird", "type_line": token_type},
            ]},
        ]), encoding="utf-8")
        digest = sha256(bulk.read_bytes()).hexdigest()
        faces = {oracle: {
            "name": "Bird", "type_line": token_type, "power": stats, "toughness": stats,
            "colors": color, "oracle_text": text,
        } for oracle, stats, color, text in [(bird_oracle, "2", ["U"], "Flying"), (wrong_printing, "1", ["W"], "Flying")]}
        source = SimpleNamespace(oracle_id=producer_oracle, name="Swan Song", raw={})
        metadata = {"oracle_source": "F:\\\\elsewhere\\\\oracle-cards.jsonl", "oracle_source_sha256": digest}
        database = SimpleNamespace(
            metadata=lambda: metadata,
            lookup=lambda _name, **_options: source,
            by_oracle_id=lambda oracle: SimpleNamespace(
                oracle_id=oracle, layout="token", name="Bird", faces=(), presentation_face=lambda _index: faces[oracle],
            ),
        )
        images = SimpleNamespace(printing_oracle_id=AsyncMock(side_effect=AssertionError("Exact local relationship should win")))
        result = asyncio.run(deck_tokens(database, images, ["Swan Song"], lambda card: card.name, bulk_dir=tmp_path))
        assert result == {"tokens": [{
            "oracle_id": bird_oracle, "name": "Bird", "card": "Bird", "sources": ["Swan Song"], "faces": [faces[bird_oracle]],
        }], "unresolved": []}

        metadata["oracle_source_sha256"] = "0" * 64
        restored = asyncio.run(deck_tokens(database, images, ["Swan Song"], lambda card: card.name, bulk_dir=tmp_path))
        assert restored == {"tokens": [], "unresolved": []}
        images.printing_oracle_id.assert_not_awaited()

    def test_proxy_showcases_use_the_configured_public_directory(self):
        from dataclasses import replace

        root = self.settings.static_dir.parent / "proxy-showcases"
        sliver = root / "the-first-sliver" / "showcase"
        veyran = root / "dark-magicians-veyran"
        sliver.mkdir(parents=True)
        veyran.mkdir(parents=True)
        (sliver / "index.html").write_text("<title>The First Sliver</title>", encoding="utf-8")
        (veyran / "showcase.html").write_text("<title>The Dark Magicians</title>", encoding="utf-8")
        (veyran / "showcase.css").write_text("body { color: white }", encoding="utf-8")
        with TestClient(create_app(replace(self.settings, proxy_showcase_dir=root))) as client:
            self.assertEqual("<title>The First Sliver</title>", client.get("/proxies/the-first-sliver/showcase/").text)
            self.assertEqual("<title>The Dark Magicians</title>", client.get("/proxies/dark-magicians-veyran/showcase.html").text)
            self.assertEqual("body { color: white }", client.get("/proxies/dark-magicians-veyran/showcase.css").text)
            self.assertEqual(404, client.get("/proxies/dark-magicians-veyran/missing.png").status_code)
            self.assertEqual(200, client.get("/").status_code)

    def test_private_http_payloads_use_no_store_and_preserve_public_assets(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        assets = self.settings.static_dir / "assets"
        assets.mkdir()
        (assets / "fixture-0123456789.js").write_text("console.log(1)", encoding="utf-8")
        self.restart_client()

        def private_response(response, status=200):
            self.assertEqual(status, response.status_code, response.text)
            self.assertEqual("no-store", response.headers["Cache-Control"])
            return response.json()

        headers = {"X-Commander-Tab": "a" * 32}
        guest = private_response(self.client.post(
            "/api/v1/guests", headers=headers, json={"display_name": "Fixture pilot"},
        ), 201)
        self.assertNotIn("access_token", guest)
        headers["X-CSRF-Token"] = guest["csrf_token"]
        guest_id = guest["guest"]["guest_id"]
        private_response(self.client.get("/api/v1/me", headers=headers))

        deck = {
            "name": "Fixture deck",
            "entries": [
                {"name": "Yargle and Multani", "quantity": 1, "board": "commander"},
                {"name": "Forest", "quantity": 99, "board": "mainboard"},
            ],
        }
        checked = private_response(self.client.post("/api/v1/me/deck-editor/check", headers=headers, json=deck))
        self.assertIsNotNone(checked["preflight"], checked)
        saved = private_response(self.client.post("/api/v1/me/decks/draft", headers=headers, json=deck))
        deck_path = f"/api/v1/me/decks/{saved['deck']['id']}"
        private_response(self.client.get("/api/v1/me/decks", headers=headers))
        private_response(self.client.get(deck_path, headers=headers))
        private_response(self.client.get("/api/v1/me/decks/" + "0" * 32, headers=headers), 404)
        private_response(self.client.get("/api/v1/me/decks", headers={"Authorization": "Bearer invalid-fixture"}), 401)
        artwork = self.client.get(f"{deck_path}/artwork", headers=headers)
        self.assertEqual(200, artwork.status_code, artwork.text)
        self.assertEqual("private, no-store", artwork.headers["Cache-Control"])

        room = private_response(self.client.post("/api/v1/rooms", headers=headers, json={"player_count": 2}), 201)
        private_response(self.client.get(f"/api/v1/rooms/{room['room']['room_id']}", headers=headers))
        runtime = self.client.app.state.runtime
        actor = SimpleNamespace(observe=AsyncMock(return_value={
            "packet": {"principal": "pilot:A"}, "lifecycle": {"status": "active"},
        }))
        seat = {"spectator": False, "seat": "A"}
        state_path = "/api/v1/games/fixture/state?full=true"
        with (
            patch.object(runtime.store, "game_membership", return_value=seat) as membership,
            patch.object(runtime, "actor", new=AsyncMock(return_value=actor)),
            patch.object(runtime, "describe_game", return_value=seat) as describe,
            patch.object(runtime.store, "replay_clip", return_value={"fixture": True}),
        ):
            projection = private_response(self.client.get(state_path, headers=headers))
            self.assertEqual("pilot:A", projection["packet"]["principal"])
            membership.assert_any_call("fixture", guest_id)
            self.assertEqual(seat, projection["game"])

            describe.return_value = {"spectator": True, "seat": None}
            denied = private_response(self.client.get(state_path, headers=headers), 403)
            self.assertNotIn("packet", denied)
            self.assertNotIn("game", denied)
            private_response(self.client.get("/api/v1/replay-clips/fixture", headers=headers))

        image_path = Path(self.temp.name) / "fixture.jpeg"
        image_path.write_bytes(b"fixture image")
        with patch.object(self.client.app.state.images, "get", new=AsyncMock(return_value=(image_path, "image/jpeg"))):
            image = self.client.get("/api/v1/cards/980e1721/image", headers=headers)
        self.assertEqual(200, image.status_code)
        self.assertEqual("public, max-age=31536000, immutable", image.headers["Cache-Control"])
        asset = self.client.get("/assets/fixture-0123456789.js", headers=headers)
        self.assertEqual(200, asset.status_code)
        self.assertIn("ETag", asset.headers)
        self.assertNotIn("Cache-Control", asset.headers)


    def test_system_status_exposes_local_data_readiness_without_paths(self):
        response = self.client.get("/api/v1/system")
        self.assertEqual(200, response.status_code, response.text)
        payload = response.json()
        self.assertEqual("ready", payload["server"])
        self.assertTrue(payload["card_data"]["ready"])
        self.assertGreater(payload["card_data"]["database"]["cards"], 0)
        self.assertEqual("local_on_demand_cache", payload["images"]["mode"])
        self.assertTrue(payload["browser"]["served_by_server"])
        self.assertNotIn(str(self.settings.card_db), response.text)
        browser = self.client.get("/")
        self.assertEqual(200, browser.status_code, browser.text)
        self.assertIn("Quorune test", browser.text)
        forbidden = self.client.post("/api/v1/system/refresh")
        self.assertEqual(403, forbidden.status_code, forbidden.text)

    def test_future_preview_cards_require_exact_legality_confirmation(self):
        connection = sqlite3.connect(self.settings.card_db)
        try:
            raw = connection.execute(
                "SELECT legalities_json FROM cards WHERE name = 'Sol Ring'"
            ).fetchone()[0]
            legalities = json.loads(raw)
            legalities["commander"] = "not_legal"
            connection.execute(
                "UPDATE cards SET legalities_json = ?, released_at = ? WHERE name = 'Sol Ring'",
                (json.dumps(legalities, sort_keys=True), "2999-01-01"),
            )
            connection.commit()
        finally:
            connection.close()

        alice, _ = self.guest("Preview Player")
        bob, _ = self.guest("Public Observer")
        created = self.client.post(
            "/api/v1/rooms",
            headers=self.auth(alice),
            json={"seed": 42},
        )
        room_id = created.json()["room"]["room_id"]
        invite = created.json()["invite_code"]
        joined = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(bob),
            json={"invite_code": invite, "seat": "B"},
        )
        self.assertEqual(200, joined.status_code, joined.text)
        body = {
            "name": "Preview Mishra",
            "commander": "Mishra, Eminent One",
            "decklist": (ROOT / "examples" / "mishra-eminent-one.txt").read_text(
                encoding="utf-8"
            ),
        }

        warning = self.client.put(
            f"/api/v1/rooms/{room_id}/deck",
            headers=self.auth(alice),
            json=body,
        )

        self.assertEqual(409, warning.status_code, warning.text)
        detail = warning.json()["detail"]
        self.assertEqual("legality_confirmation_required", detail["code"])
        self.assertEqual("Sol Ring", detail["issues"][0]["card"])
        self.assertEqual("2999-01-01", detail["issues"][0]["released_at"])
        self.assertTrue(detail["issues"][0]["confirmable"])
        before = self.client.get(
            f"/api/v1/rooms/{room_id}", headers=self.auth(alice)
        ).json()["room"]
        self.assertFalse(before["seats"][0]["ready"])

        confirmed = self.client.put(
            f"/api/v1/rooms/{room_id}/deck",
            headers=self.auth(alice),
            json={**body, "legality_confirmation": detail["confirmation"]},
        )

        self.assertEqual(200, confirmed.status_code, confirmed.text)
        self.assertEqual(
            "preview_override_confirmed",
            confirmed.json()["format_legality"]["status"],
        )
        owner_room = self.client.get(
            f"/api/v1/rooms/{room_id}", headers=self.auth(alice)
        ).json()["room"]
        owner_deck = owner_room["seats"][0]["deck"]
        self.assertTrue(owner_room["seats"][0]["ready"])
        self.assertEqual(1, owner_deck["format_legality"]["issue_count"])
        self.assertEqual("Sol Ring", owner_deck["format_legality"]["issues"][0]["card"])
        observer_room = self.client.get(
            f"/api/v1/rooms/{room_id}", headers=self.auth(bob)
        ).json()["room"]
        observer_deck = observer_room["seats"][0]["deck"]
        self.assertEqual(1, observer_deck["format_legality"]["issue_count"])
        self.assertEqual([], observer_deck["format_legality"]["issues"])

        cleared = self.client.delete(
            f"/api/v1/rooms/{room_id}/deck",
            headers=self.auth(alice),
        )
        self.assertEqual(200, cleared.status_code, cleared.text)
        own_seat = cleared.json()["room"]["seats"][0]
        self.assertFalse(own_seat["ready"])
        self.assertIsNone(own_seat["deck"])

    def test_active_match_resumes_with_same_pending_choice_after_restart(self):
        game, seats, _ = self.create_ready_game(player_count=2)
        url = f"/api/v1/games/{game}"
        def observe(index):
            reply = self.client.get(url + "/state?full=true", headers=self.auth(seats[index]))
            self.assertEqual(reply.status_code, 200)
            return reply.json()["packet"]
        def keep(index, packet):
            decision = packet["decision"]
            reply = self.client.post(url + "/commands", headers=self.auth(seats[index]), json={
                "protocol_version": "3.0", "game_id": game, "command_id": f"restart-keep-{index}",
                "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"], "choices": {},
            })
            self.assertTrue(reply.json()["receipt"]["ok"])
        keep(0, observe(0))
        before = observe(1)
        self.assertTrue(self.client.app.state.runtime.can_restart())
        self.restart_client()
        after = observe(1)
        self.assertEqual(after["decision"]["id"], before["decision"]["id"])
        self.assertEqual(after["view_revision"], before["view_revision"])
        self.assertEqual(after["state"], before["state"])
        keep(1, after)
        self.assertGreater(observe(0)["view_revision"], after["view_revision"])

    def test_persisted_game_reopens_with_its_retained_card_snapshot(self):
        game_id, tokens, _ = self.create_ready_game()
        with CardDatabase(self.settings.card_db) as current:
            old_hash = str(database_fingerprint(current)["metadata_hash"])
        self.client.__exit__(None, None, None)
        self.settings.card_snapshot_dir.mkdir(parents=True)
        snapshot = self.settings.card_snapshot_dir / f"{old_hash}.sqlite3"
        self.settings.card_db.replace(snapshot)
        shutil.copy2(snapshot, self.settings.card_db)
        connection = sqlite3.connect(self.settings.card_db)
        try:
            connection.execute(
                "INSERT OR REPLACE INTO metadata(key, value) VALUES (?, ?)",
                ("scryfall_oracle_updated_at", "a-newer-snapshot"),
            )
            connection.commit()
        finally:
            connection.close()
        self.client = TestClient(create_app(self.settings))
        self.client.__enter__()

        response = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[0]),
        )

        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual(game_id, response.json()["packet"]["state"]["game"]["id"])

    def test_reopened_match_requires_its_saved_rules_build(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2)
        base = f"/api/v1/games/{game_id}"
        owner = self.auth(tokens[0])
        packet = self.client.get(f"{base}/state?full=true", headers=owner).json()["packet"]
        directory = self.settings.game_root / game_id
        manifest_path = directory / "manifest.json"
        original = manifest_path.read_bytes()
        manifest = json.loads(original)
        manifest["runtime_trust"]["capability_registry_fingerprint"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        before = {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}
        self.restart_client()

        runtime = self.client.app.state.runtime
        with (
            patch("server.app.describe_game_open_status", side_effect=AssertionError("summary checked availability")),
            patch("server.community_routes.describe_game_open_status", side_effect=AssertionError("summary checked availability")),
        ):
            for endpoint in ("/api/v1/me/games", "/api/v1/me/profile", "/api/v1/public/games",
                             f"/api/v1/public/games/{game_id}"):
                summary = self.client.get(endpoint, params={"availability": "summary"}, headers=owner)
                self.assertEqual(200, summary.status_code, summary.text)
                summary_row = next(row for row in summary.json()["games"] if row["game_id"] == game_id)
                self.assertNotIn("open_block", summary_row)
                self.assertNotIn("runtime_trust", summary_row)
        directory_row = next(row for row in self.client.get("/api/v1/public/games", headers=owner).json()["games"]
                             if row["game_id"] == game_id)
        self.assertFalse(directory_row["can_rejoin"])
        self.assertEqual("game_rules_build_required", directory_row["open_block"])
        self.assertNotIn("runtime_trust", directory_row)
        self.assertIsNone(runtime._game_actor(game_id))
        history_row = next(row for row in self.client.get("/api/v1/me/games", headers=owner).json()["games"]
                           if row["game_id"] == game_id)
        self.assertEqual("game_rules_build_required", history_row["open_block"])
        profile_row = next(row for row in self.client.get("/api/v1/me/profile", headers=owner).json()["games"]
                           if row["game_id"] == game_id)
        self.assertFalse(profile_row["can_open"])
        self.assertEqual("game_rules_build_required", profile_row["open_block"])

        refused = self.client.get(f"{base}/state?full=true", headers=owner)
        self.assertEqual(409, refused.status_code, "Cold load must reject mismatched rules before projecting a hand")
        detail = refused.json()["detail"]
        self.assertEqual("game_rules_build_required", detail["code"])
        self.assertNotIn("packet", refused.json())

        command = {
            "protocol_version": "3.0",
            "game_id": game_id,
            "command_id": "previous-build-keep",
            "decision_id": packet["decision"]["id"],
            "action_id": "keep",
            "capability": packet["decision"]["cap"],
            "expected_view_revision": packet["view_revision"],
            "choices": {},
        }
        submitted = self.client.post(f"{base}/commands", headers=owner, json=command)
        self.assertEqual(409, submitted.status_code, submitted.text)
        self.assertEqual(detail, submitted.json()["detail"])
        outsider, _ = self.guest("Outside this room")
        denied = self.client.get(f"{base}/state?full=true", headers=self.auth(outsider))
        self.assertEqual(403, denied.status_code, denied.text)
        self.set_existing_cookie(COOKIE_NAME, tokens[0])
        with self.client.websocket_connect(f"{base}/stream") as socket:
            self.assertEqual({"type": "terminal", **detail}, socket.receive_json())
            self.assertEqual(4409, socket.receive()["code"])

        runtime = self.client.app.state.runtime
        self.assertIsNone(runtime._game_actor(game_id))
        self.assertEqual(before, {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()})

        manifest_path.write_bytes(original)
        restored = self.client.get("/api/v1/public/games/" + game_id, headers=owner).json()["games"][0]
        self.assertTrue(restored["can_rejoin"])
        self.assertNotIn("open_block", restored)
        self.assertIsNone(runtime._game_actor(game_id))
        reopened = self.client.get(f"{base}/state?full=true", headers=owner)
        self.assertEqual(200, reopened.status_code, reopened.text)
        self.assertEqual(packet["view_revision"], reopened.json()["packet"]["view_revision"])

    def test_mod_abandons_previous_build_without_loading_rules_or_casting_an_outcome(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2)
        base = f"/api/v1/games/{game_id}"
        owner = self.auth(tokens[0])
        moderator = self.client.post("/api/v1/guests", json={"display_name": "Archived match moderator"}).json()
        moderator_headers = self.auth(moderator["access_token"])
        store = self.client.app.state.runtime.store
        with store._connection(write=True) as connection:
            connection.execute("INSERT INTO access_roles VALUES (?, ?, ?)",
                               ("archive-mod", "Archived match moderator", '["match.abandon"]'))
            connection.execute("INSERT INTO access_grants VALUES (?, ?, ?)",
                               (moderator["guest"]["guest_id"], "archive-mod", game_id))

        paused = self.client.post(base + "/stop", headers=owner, json={"reason": "Paused before upgrading"})
        self.assertEqual(200, paused.status_code, paused.text)
        directory = self.settings.game_root / game_id
        path = directory / "manifest.json"
        manifest = json.loads(path.read_bytes())
        original_fingerprint = manifest["runtime_trust"]["capability_registry_fingerprint"]
        manifest["runtime_trust"]["capability_registry_fingerprint"] = "0" * 64
        path.write_text(json.dumps(manifest), encoding="utf-8")
        original_record = {file.name: file.read_bytes() for file in directory.iterdir()
                           if file.is_file() and file != path}
        self.restart_client()
        runtime = self.client.app.state.runtime

        self.assertEqual(403, self.client.post(base + "/abandon", headers=owner).status_code)
        self.assertEqual("paused", json.loads(path.read_bytes())["status"])
        self.assertEqual(403, self.client.get(base + "/state?full=true", headers=moderator_headers).status_code)
        response = self.client.post(base + "/abandon", headers=moderator_headers)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual({"game": {"game_id": game_id, "status": "aborted"}}, response.json())
        self.assertIsNone(runtime._game_actor(game_id))
        closed = json.loads(path.read_bytes())
        self.assertEqual("aborted", closed["status"])
        self.assertIsNone(closed["winner"])
        self.assertFalse(closed["draw"])
        self.assertNotIn("pause_reason", closed)
        self.assertEqual("aborted", closed["abort_reason"]["kind"])
        self.assertEqual(manifest["final_state_hash"], closed["final_state_hash"])
        self.assertEqual(manifest["runtime_trust"], closed["runtime_trust"])
        self.assertEqual(original_record, {file.name: file.read_bytes() for file in directory.iterdir()
                                          if file.is_file() and file != path})

        self.restart_client()
        history = self.client.get("/api/v1/me/profile?availability=summary", headers=owner).json()
        row = next(game for game in history["games"] if game["game_id"] == game_id)
        self.assertEqual(("aborted", None), (row["status"], row["outcome"]))
        self.assertEqual([0, 0, 0], [history["lifetime"][key] for key in ("wins", "losses", "draws")])
        self.assertEqual(409, self.client.post(base + "/abandon", headers=moderator_headers).status_code)

        closed["runtime_trust"]["capability_registry_fingerprint"] = original_fingerprint
        path.write_text(json.dumps(closed), encoding="utf-8")
        resumed = self.client.post(base + "/resume", headers=owner, json={})
        self.assertEqual(409, resumed.status_code, resumed.text)
        self.assertEqual("A finished game cannot be resumed", resumed.json()["detail"])

    @contextmanager
    def _cached_deck_reviews(self):
        from hashlib import sha256
        from quorune.util import stable_json
        from server import app as server_app
        from server.community_games import current_runtime_capability_fingerprints
        from server.deck_readiness import has_integrity_blocker
        from server.room_rules import RoomRulesWarmup

        orig_review_deck = RoomRulesWarmup.review_deck
        orig_assess_deck = server_app.assess_deck
        cache = type(self)._DECK_REVIEW_CACHE
        lock = type(self)._DECK_REVIEW_CACHE_LOCK

        def cache_key(card_db, deck):
            payload = dict(deck.to_dict())
            payload["name"] = ""
            deck_hash = sha256(stable_json(payload).encode("utf-8")).hexdigest()
            return (
                str(database_fingerprint(card_db)["metadata_hash"]),
                deck_hash,
            )

        def cached_review_deck(warmup, deck, *, retained_snapshots, checked_revision=None):
            if checked_revision is not None:
                return orig_review_deck(
                    warmup, deck, retained_snapshots=retained_snapshots, checked_revision=checked_revision,
                )
            key = cache_key(warmup._card_db, deck)
            cap_fps = current_runtime_capability_fingerprints()
            with lock:
                hit = cache.get(key)
            if hit is not None:
                report, prepared = hit
                if prepared.capability_fingerprints == cap_fps:
                    copied = deepcopy(report)
                    copied["deck"] = deck.name
                    return copied, replace(prepared, card_db=warmup._card_db)
            report, prepared = orig_review_deck(
                warmup, deck, retained_snapshots=retained_snapshots, checked_revision=None,
            )
            if prepared is not None and not has_integrity_blocker(report):
                with lock:
                    cache[key] = (deepcopy(report), prepared)
            return report, prepared

        def cached_assess_deck(card_db, deck, **kwargs):
            if kwargs:
                return orig_assess_deck(card_db, deck, **kwargs)
            key = cache_key(card_db, deck)
            cap_fps = current_runtime_capability_fingerprints()
            with lock:
                hit = cache.get(key)
            if hit is not None:
                report, prepared = hit
                if prepared.capability_fingerprints == cap_fps:
                    copied = deepcopy(report)
                    copied["deck"] = deck.name
                    return copied
            return orig_assess_deck(card_db, deck)

        with (
            patch.object(RoomRulesWarmup, "review_deck", cached_review_deck),
            patch.object(server_app, "assess_deck", cached_assess_deck),
        ):
            yield

    def create_ready_room(
        self, player_count: int, *, occupied: str | None = None, visibility: str | None = None,
    ) -> tuple[str, list[str]]:
        seats = occupied or "ABCD"[:player_count]
        tokens = [self.guest(f"Player {seat}")[0] for seat in seats]
        response = self.client.post(
            "/api/v1/rooms",
            headers=self.auth(tokens[0]),
            json={"seed": 20260730, "player_count": player_count,
                  **({"visibility": visibility} if visibility is not None else {})},
        )
        self.assertEqual(201, response.status_code, response.text)
        room_id = response.json()["room"]["room_id"]
        invite = response.json()["invite_code"]
        self.last_ready_invite = invite
        for index, seat in enumerate(seats[1:], 1):
            response = self.client.post(
                "/api/v1/rooms/join",
                headers=self.auth(tokens[index]),
                json={"invite_code": invite, "seat": seat},
            )
            self.assertEqual(200, response.status_code, response.text)
        with self._cached_deck_reviews():
            for index, seat in enumerate(seats):
                zimone = seat in "AC"
                path = ROOT / "examples" / (
                    "zimone-and-dina.txt"
                    if zimone
                    else "mishra-eminent-one.txt"
                )
                response = self.client.put(
                    f"/api/v1/rooms/{room_id}/deck",
                    headers=self.auth(tokens[index]),
                    json={
                        "name": f"Deck {seat}",
                        "commander": (
                            "Zimone and Dina" if zimone else "Mishra, Eminent One"
                        ),
                        "decklist": path.read_text(encoding="utf-8"),
                    },
                )
                self.assertEqual(200, response.status_code, response.text)
                preflight = response.json()["preflight"]
                # This helper tests room/game transport. Draft mechanic contracts
                # may conservatively warn and pause when encountered; duplicated
                # browser fixtures are not semantic or matchup evidence.
                self.assertEqual(
                    100,
                    sum(
                        int(preflight[key] or 0)
                        for key in (
                            "fully_playable_cards",
                            "partial_cards",
                            "unresolved_cards",
                        )
                    ),
                )
        return room_id, tokens

    def create_ready_game(
        self, player_count: int = 4, *, first_player: str = "A", starting_life: int | None = None,
        visibility: str | None = None,
    ) -> tuple[str, list[str], str]:
        room_id, tokens = self.create_ready_room(player_count, visibility=visibility)
        with self._cached_deck_reviews():
            response = self.client.post(
                f"/api/v1/rooms/{room_id}/start",
                headers=self.auth(tokens[0]),
                json={"first_player": first_player, "starting_life": starting_life},
            )
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["game_id"], tokens, room_id

    def test_rewind_pauses_until_every_human_approves_and_reopens_verified_boundary(self):
        import time

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        base = f"/api/v1/games/{game_id}"
        first, second = (self.auth(token) for token in tokens)
        outsider = self.auth(self.guest("Outside the rewind")[0])

        def observe(auth):
            response = self.client.get(base + "/state?full=true", headers=auth)
            self.assertEqual(200, response.status_code, response.text)
            return response.json()

        for auth in (first, second):
            packet = observe(auth)["packet"]
            decision = packet["decision"]
            reply = self.client.post(base + "/commands", headers=auth, json={
                "protocol_version": "3.0", "game_id": game_id,
                "command_id": f"keep-for-rewind-{packet['view_revision']}",
                "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"], "choices": {},
            })
            self.assertEqual(200, reply.status_code, reply.text)
            self.assertTrue(reply.json()["receipt"]["ok"], reply.text)

        self.assertEqual(403, self.client.get(base + "/rewind", headers=outsider).status_code)
        options = self.client.get(base + "/rewind", headers=first).json()
        self.assertTrue(options["enabled"])
        self.assertEqual(2, len(options["voters"]))
        target = next(row for row in options["targets"] if row["command"] == 0)
        from server import game_rewinds
        freeze = game_rewinds._freeze_rewind_proposal

        async def resume_after_lookup(runtime, actor, *args):
            # Resume changes the lifecycle without advancing the revision.
            await actor.resume()
            return await freeze(runtime, actor, *args)

        self.assertEqual(200, self.client.post(base + "/stop", headers=first, json={}).status_code)
        request = {"revision": options["revision"], "command": target["command"]}
        with patch.object(game_rewinds, "_freeze_rewind_proposal", side_effect=resume_after_lookup):
            stale = self.client.post(base + "/rewind", headers=first, json=request)
        self.assertEqual(409, stale.status_code)
        self.assertFalse(self.client.app.state.runtime.rewinds.pending(game_id))
        self.assertEqual("active", observe(first)["game"]["status"])
        opened = self.client.post(base + "/rewind", headers=first, json=request)
        self.assertEqual(200, opened.status_code, opened.text)
        proposal = opened.json()["proposal"]
        self.assertEqual("pending", proposal["status"])
        self.assertEqual("paused", observe(second)["game"]["status"])
        self.assertEqual(409, self.client.post(base + "/resume", headers=first, json={}).status_code)
        ballot = {"proposal_id": proposal["id"], "approve": True}
        self.assertEqual(403, self.client.post(base + "/rewind/vote", headers=outsider, json=ballot).status_code)
        self.assertEqual("pending", self.client.post(base + "/rewind/vote", headers=first, json=ballot).json()["proposal"]["status"])

        approved = self.client.post(base + "/rewind/vote", headers=second, json=ballot)
        self.assertEqual(200, approved.status_code, approved.text)
        deadline = time.monotonic() + 30
        while True:
            result = observe(first)
            status = result["game"]["rewind"]["status"]
            if status == "failed" or result["game"]["status"] == "active" or time.monotonic() >= deadline:
                break
            time.sleep(.05)
        self.assertEqual("complete", status, result["game"])
        self.assertEqual("active", result["game"]["status"])
        self.assertEqual(target["revision"], result["game"]["state_revision"])
        self.assertEqual("mulligan.declare", result["packet"]["decision"]["kind"])
        backup = self.settings.game_root / ".rewinds" / game_id / proposal["id"] / "original"
        self.assertTrue((backup / "manifest.json").is_file())
        self.restart_client()
        self.assertEqual("active", observe(second)["game"]["status"])

    def test_rewind_authority_and_holds_are_rechecked_after_voting_starts(self):
        import time

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        base = "/api/v1/games/" + game_id
        runtime = self.client.app.state.runtime
        first, second = (self.auth(token) for token in tokens)
        basic = {"player.pause", "player.resume", "player.rewind"}

        def defaults(*, remove=None, frozen=False):
            with runtime.store._connection(write=True) as db:
                db.execute("UPDATE basic_role SET permissions_json=?", (json.dumps(sorted(basic - {remove})),))
                db.execute("UPDATE site_controls SET frozen=?", (frozen,))

        for hold in ("decline", "revoke-proposal", "revoke-resume", "freeze", "disconnect", "explicit-stop"):
            with self.subTest(hold=hold):
                defaults()
                resumed = self.client.post(base + "/resume", headers=second, json={})
                self.assertEqual(200, resumed.status_code, resumed.text)
                for auth in (first, second):
                    state = self.client.get(base + "/state?full=true", headers=auth).json()
                    packet = state["packet"]
                    decision = packet.get("decision")
                    if not decision or decision["kind"] != "mulligan.declare":
                        continue
                    response = self.client.post(base + "/commands", headers=auth, json={
                        "protocol_version": "3.0", "game_id": game_id,
                        "command_id": f"keep-{hold}-{packet['view_revision']}",
                        "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
                        "expected_view_revision": packet["view_revision"], "choices": {},
                    })
                    self.assertTrue(response.json()["receipt"]["ok"], response.text)
                options = self.client.get(base + "/rewind", headers=second).json()
                opened = self.client.post(base + "/rewind", headers=second, json={
                    "revision": options["revision"], "command": 0,
                })
                self.assertEqual(200, opened.status_code, opened.text)
                proposal = opened.json()["proposal"]
                if hold in {"decline", "revoke-proposal"}:
                    defaults(remove="player.rewind")
                elif hold == "revoke-resume":
                    defaults(remove="player.resume")
                elif hold == "freeze":
                    defaults(frozen=True)
                elif hold == "disconnect":
                    occupant = next(iter(current_human_game_seats(runtime.store, game_id)))
                    with patch.object(runtime.game_reconnects, "reconnecting_occupants", return_value={occupant}):
                        runtime._reconnect_changed(game_id)
                elif hold == "explicit-stop":
                    self.assertEqual(200, self.client.post(base + "/stop", headers=first, json={}).status_code)
                ballot = {"proposal_id": proposal["id"], "approve": hold != "decline"}
                vote = self.client.post(base + "/rewind/vote", headers=first, json=ballot)
                self.assertEqual(200, vote.status_code, vote.text)
                deadline = time.monotonic() + 15
                while True:
                    game = self.client.get(base, headers=first).json()["game"]
                    if game["rewind"]["status"] != "applying" and not runtime.rewinds.resume_candidate(game_id):
                        break
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.05)
                expected = {"decline": "declined", "revoke-proposal": "failed"}.get(hold, "complete")
                self.assertEqual(expected, game["rewind"]["status"])
                self.assertEqual("paused", game["status"])
                self.assertEqual(0 if expected == "complete" else options["revision"], game["state_revision"])
                self.assertEqual(hold not in {"revoke-resume", "freeze"}, game["can_resume"])

    def test_rewind_excludes_conceded_human_and_restores_their_paused_seat(self):
        import time

        game_id, tokens, _ = self.create_ready_game(first_player="B")
        base = f"/api/v1/games/{game_id}"
        first, second = (self.auth(token) for token in tokens[:2])
        store = self.client.app.state.runtime.store

        def observe(auth):
            response = self.client.get(base + "/state?full=true", headers=auth)
            self.assertEqual(200, response.status_code, response.text)
            return response.json()

        def submit(auth, action, key, choices):
            packet = observe(auth)["packet"]
            decision = packet["decision"]
            response = self.client.post(base + "/commands", headers=auth, json={
                "protocol_version": "3.0", "game_id": game_id, "command_id": key,
                "decision_id": decision["id"], "action_id": action, "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"], "choices": choices,
            })
            self.assertEqual(200, response.status_code, response.text)
            self.assertTrue(response.json()["receipt"]["ok"], response.text)

        for index in (1, 2, 3, 0):
            submit(self.auth(tokens[index]), "keep", f"rewind-keep-{index}", {})
        land = None
        for passed in range(16):
            decision = observe(second)["packet"]["decision"] or {}
            land = next((action["id"] for action in decision.get("legal_actions", ())
                         if action["id"].startswith("play-land:")), None)
            if land is not None:
                break
            for token in tokens:
                authorization = self.auth(token)
                pending = observe(authorization)["packet"]["decision"]
                if pending and pending["kind"] == "priority" and pending.get("cap"):
                    submit(authorization, "pass", f"rewind-pass-{passed}", {})
                    break
            else:
                self.fail("No player received priority before Seat B's main phase")
        self.assertIsNotNone(land, "Seat B never reached a land play")
        submit(second, land, "rewind-battlefield-land", {})
        before_concession = observe(first)["packet"]["state"]["players"]["B"]
        battlefield = [card["id"] for card in before_concession["bf"]]
        self.assertIn(land.split(":", 1)[1], battlefield)
        system_ids = [store.authenticate(token)["guest_id"] for token in tokens[2:]]
        with store._connection(write=True) as connection:
            connection.executemany("UPDATE guest_sessions SET is_system_account=1 WHERE guest_id=?",
                                   ((guest_id,) for guest_id in system_ids))
        submit(second, "concede", "rewind-concession", {"confirm_concede": True})
        left = observe(second)
        self.assertEqual("spectator", left["packet"]["principal"])
        self.assertNotIn("B", left["game"]["active_seats"])
        self.assertEqual(403, self.client.get(base + "/rewind", headers=second).status_code)
        self.assertFalse(observe(second)["game"]["can_stop"])
        self.assertEqual(403, self.client.post(base + "/stop", headers=second, json={}).status_code)
        options = self.client.get(base + "/rewind", headers=first).json()
        self.assertEqual(["A"], [voter["seat"] for voter in options["voters"]])
        target = next(row for row in options["targets"] if row["seat"] == "B" and row["action"] == "concede")
        from server import game_rewinds

        prepare_rewind = game_rewinds.prepare_rewind
        replay_started, release_replay = Event(), Event()

        def wait_before_replay(*args, **kwargs):
            replay_started.set()
            if not release_replay.wait(15):
                raise AssertionError("The stream did not report that rewind was waiting")
            return prepare_rewind(*args, **kwargs)

        with (
            patch.object(game_rewinds, "prepare_rewind", side_effect=wait_before_replay),
            patch("quorune.record_rewind._apply_replay_commands", side_effect=AssertionError("Replayed a saved rewind point")) as replay_commands,
        ):
            try:
                self.assertEqual(200, self.client.post(base + "/stop", headers=first,
                                                       json={"reason": "Table break"}).status_code)
                response = self.client.post(base + "/rewind", headers=first, json={
                    "revision": options["revision"], "command": target["command"],
                })
                self.assertEqual(200, response.status_code, response.text)
                self.assertEqual("applying", response.json()["proposal"]["status"])
                self.assertTrue(replay_started.wait(10))
                self.set_existing_cookie(COOKIE_NAME, tokens[1])
                with self.client.websocket_connect(base + "/stream", headers={"origin": "http://testserver"}) as stream:
                    self.assertEqual({"type": "rewind_waiting"}, stream.receive_json())
                    release_replay.set()
                    restored_stream = stream.receive_json()
                self.client.cookies.clear()
                self.assertEqual("projection", restored_stream["type"])
                self.assertEqual("pilot:B", restored_stream["packet"]["principal"])
                self.assertEqual(target["revision"], restored_stream["game"]["state_revision"])
            finally:
                release_replay.set()
        replay_commands.assert_not_called()
        with CardDatabase(self.settings.card_db) as database:
            replayed = replay_record(self.settings.game_root / game_id, database, verify=True)
        self.assertTrue(replayed["ok"], replayed)

        deadline = time.monotonic() + 30
        while True:
            restored = observe(second)
            status = restored["game"]["rewind"]["status"]
            if status in {"complete", "failed"} or time.monotonic() >= deadline:
                break
            time.sleep(.05)
        self.assertEqual("complete", status, restored["game"])
        self.assertEqual("paused", restored["game"]["status"])
        self.assertEqual("pilot:B", restored["packet"]["principal"])
        self.assertIn("B", restored["game"]["active_seats"])
        self.assertEqual(target["revision"], restored["packet"]["view_revision"])
        self.assertEqual(response.json()["proposal"]["id"], restored["game"]["timeline_id"])
        for view in (restored, observe(first)):
            board = view["packet"]["state"]["players"]["B"]
            self.assertEqual(1, board["in"])
            self.assertEqual(battlefield, [card["id"] for card in board["bf"]])

    def test_ready_room_prepares_rules_off_loop_and_start_reuses_them(self):
        from quorune import session as session_module

        room_id, tokens = self.create_ready_room(4)
        self.restart_client()
        room_path = f"/api/v1/rooms/{room_id}"
        host = self.auth(tokens[0])
        entered, release = Event(), Event()
        compile_rules = session_module._compile_session_rules

        def wait_for_room_poll(*args, **kwargs):
            entered.set()
            if not release.wait(timeout=15):
                raise AssertionError("Room poll could not finish during warmup")
            return compile_rules(*args, **kwargs)

        with patch.object(session_module, "_compile_session_rules", side_effect=wait_for_room_poll) as compiler:
            try:
                room = self.client.get(room_path, headers=host)
                self.assertEqual(200, room.status_code, room.text)
                self.assertTrue(entered.wait(timeout=10))
                self.assertEqual(200, self.client.get("/api/v1/health").status_code)
                self.assertEqual("open", self.client.get(room_path, headers=host).json()["room"]["status"])
                self.assertEqual([], list(self.settings.game_root.glob("*/manifest.json")))
            finally:
                release.set()
            with self._cached_deck_reviews():
                started = self.client.post(f"{room_path}/start", headers=host, json={"first_player": "D"})
            self.assertEqual(200, started.status_code, started.text)
            self.assertEqual(1, compiler.call_count)

        game_id = started.json()["game_id"]
        pilot = self.auth(tokens[3])
        game_path = f"/api/v1/games/{game_id}"
        packet = self.client.get(f"{game_path}/state", headers=pilot).json()["packet"]
        decision = packet["decision"]
        kept = self.client.post(f"{game_path}/commands", headers=pilot, json={
            "protocol_version": "3.0",
            "game_id": game_id,
            "command_id": "prepared-room-keep",
            "decision_id": decision["id"],
            "action_id": "keep",
            "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"],
            "choices": {},
        })
        self.assertEqual(200, kept.status_code, kept.text)
        self.assertTrue(kept.json()["receipt"]["ok"], kept.text)
        with CardDatabase(self.settings.card_db) as database:
            replay = replay_record(self.settings.game_root / game_id, database, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_start_uses_submitted_rules_without_waiting_for_a_lobby_poll(self):
        from quorune.session import CommanderSession
        from quorune.record_trust import semantics_fingerprint

        room_id, tokens = self.create_ready_room(4)
        runtime = self.client.app.state.runtime
        host_id = runtime.store.authenticate(tokens[0])["guest_id"]
        spec = runtime.store.start_spec(room_id, host_id)
        with (
            self._cached_deck_reviews(),
            patch("quorune.session._compile_session_rules", side_effect=AssertionError("Deck rules were recompiled")) as compiler,
        ):
            started = self.client.post(
                f"/api/v1/rooms/{room_id}/start", headers=self.auth(tokens[0]), json={"first_player": "D"},
            )
            self.assertEqual(200, started.status_code, started.text)
        compiler.assert_not_called()

        # Compare only after exercising the no-poll start. Building a second
        # complete ruleset first can consume the real lobby lifetime on CI.
        ordinary = CommanderSession.prepare_rules(runtime.card_db, spec.decks, review_profile="commander_review")
        game_id = started.json()["game_id"]
        self.assertTrue((self.settings.game_root / game_id / "manifest.json").is_file())
        actual = runtime.manager.get(game_id).service.session.engine.semantics
        self.assertEqual(semantics_fingerprint(ordinary._semantics), semantics_fingerprint(actual))
        self.assertEqual(ordinary._semantics.card_program_fingerprints(), actual.card_program_fingerprints())
        for oracle_id in actual.card_program_fingerprints():
            self.assertEqual(
                ordinary._semantics.programs_for_oracle(oracle_id),
                actual.programs_for_oracle(oracle_id),
            )

    def test_random_start_draws_a_seat_for_each_room_with_the_same_seed(self):
        rooms = [self.create_ready_room(2) for _ in range(2)]
        with self._cached_deck_reviews(), patch("server.app.secrets.choice", side_effect=("B", "A")) as choose:
            for (room_id, tokens), expected in zip(rooms, ("B", "A"), strict=True):
                started = self.client.post(
                    f"/api/v1/rooms/{room_id}/start", headers=self.auth(tokens[0]),
                    json={"first_player": "random"},
                )
                self.assertEqual(200, started.status_code, started.text)
                manifest = self.settings.game_root / started.json()["game_id"] / "manifest.json"
                self.assertEqual(expected, json.loads(manifest.read_bytes())["turn_order"][0])
        self.assertEqual([(("A", "B"),), (("A", "B"),)], [draw.args for draw in choose.call_args_list])

    def test_host_selected_starting_seat_and_life_survive_replay(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2, first_player="B", starting_life=27)
        base = f"/api/v1/games/{game_id}"
        auth_a, auth_b = (self.auth(token) for token in tokens)

        def observe(auth):
            response = self.client.get(f"{base}/state?full=true", headers=auth)
            self.assertEqual(200, response.status_code, response.text)
            return response.json()["packet"]

        def submit(auth, action):
            packet = observe(auth)
            decision = packet["decision"]
            response = self.client.post(f"{base}/commands", headers=auth, json={
                "protocol_version": "3.0",
                "game_id": game_id,
                "command_id": f"{action}-{packet['view_revision']}",
                "decision_id": decision["id"],
                "action_id": action,
                "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"],
                "choices": {},
            })
            self.assertEqual(200, response.status_code, response.text)
            self.assertTrue(response.json()["receipt"]["ok"], response.text)

        opening = observe(auth_a)["state"]["players"]
        self.assertEqual({"A": 27, "B": 27}, {seat: player["life"] for seat, player in opening.items()})
        submit(auth_b, "keep")
        submit(auth_a, "keep")
        turn = observe(auth_b)["state"]["turn"]
        self.assertEqual((1, "B", "upkeep"), (turn["seq"], turn["active"], turn["step"]))
        submit(auth_b, "pass")
        submit(auth_a, "pass")
        state = observe(auth_b)["state"]
        self.assertEqual(("B", "main"), (state["turn"]["active"], state["turn"]["step"]))
        self.assertEqual(7, state["players"]["B"]["hand_n"])

        record_dir = self.settings.game_root / game_id
        checkpoint = json.loads((record_dir / "checkpoint.json").read_text(encoding="utf-8"))["state"]
        self.assertEqual(27, checkpoint["config"]["starting_life"])
        self.assertEqual(["B", "A"], checkpoint["turn_order"])
        with CardDatabase(self.settings.card_db) as database:
            replay = replay_record(record_dir, database, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_multiplayer_start_rejects_unready_fourth_seat_and_accepts_three(self):
        room_id, tokens = self.create_ready_room(4, occupied="ABD")
        room_path = f"/api/v1/rooms/{room_id}"
        host = self.auth(tokens[0])
        fourth, _ = self.guest("Joining fourth player")
        store = self.client.app.state.runtime.store
        fourth_id = store.authenticate(fourth)["guest_id"]
        commit = store.commit_started_game

        def join_before_commit(*args, **kwargs):
            store.join_room(fourth_id, invite_code=self.last_ready_invite, seat="C")
            commit(*args, **kwargs)

        with self._cached_deck_reviews(), patch.object(store, "commit_started_game", side_effect=join_before_commit):
            raced = self.client.post(f"{room_path}/start", headers=host, json={"first_player": "D"})
        self.assertEqual(409, raced.status_code, raced.text)
        self.assertIn("roster or a deck changed", raced.text)
        self.assertEqual([], list(self.settings.game_root.glob("*/manifest.json")))

        unready = self.client.post(f"{room_path}/start", headers=host)
        self.assertEqual(409, unready.status_code, unready.text)
        self.assertIn("Every seated player must submit a deck", unready.text)
        removed = self.client.delete(f"{room_path}/seats/C", headers=host)
        self.assertEqual(200, removed.status_code, removed.text)
        empty = self.client.post(f"{room_path}/start", headers=host, json={"first_player": "C"})
        self.assertEqual(422, empty.status_code, empty.text)

        with self._cached_deck_reviews():
            started = self.client.post(f"{room_path}/start", headers=host, json={"first_player": "D"})
        self.assertEqual(200, started.status_code, started.text)
        result = started.json()
        self.assertEqual("commander_multiplayer", result["profile"])
        directory = self.settings.game_root / result["game_id"]
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(["D", "A", "B"], manifest["turn_order"])
        late = self.client.post(
            "/api/v1/rooms/join", headers=self.auth(fourth),
            json={"invite_code": self.last_ready_invite, "seat": "C"},
        )
        self.assertEqual(409, late.status_code, late.text)

    def test_lost_durable_ack_reloads_same_move_without_a_second_commit(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2)
        base = f"/api/v1/games/{game_id}"
        auth = self.auth(tokens[0])
        packet = self.client.get(f"{base}/state?full=true", headers=auth).json()["packet"]
        decision = packet["decision"]
        command = {
            "protocol_version": "3.0",
            "game_id": game_id,
            "command_id": "lost-durable-ack",
            "decision_id": decision["id"],
            "action_id": "keep",
            "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"],
            "choices": {},
        }
        runtime = self.client.app.state.runtime
        failed_actor = runtime.manager.get(game_id)
        save = runtime.persistence.save

        def save_without_ack(service):
            save(service)
            raise OSError("Injected interruption after the durable commit")

        with patch.object(runtime.persistence, "save", side_effect=save_without_ack):
            failed = self.client.post(f"{base}/commands", headers=auth, json=command)
        self.assertEqual(503, failed.status_code, failed.text)
        self.assertEqual("game_recovery_required", failed.json()["detail"]["code"])
        self.assertTrue(failed_actor.requires_recovery)

        recovered = self.client.get(f"{base}/state?full=true", headers=self.auth(tokens[1]))
        self.assertEqual(200, recovered.status_code, recovered.text)
        self.assertEqual(packet["view_revision"] + 1, recovered.json()["packet"]["view_revision"])
        self.assertIsNot(failed_actor, runtime.manager.get(game_id))

        retry = self.client.post(f"{base}/commands", headers=auth, json=command)
        self.assertEqual(200, retry.status_code, retry.text)
        self.assertTrue(retry.json()["receipt"]["replayed"])
        self.assertEqual(1, recovered.json()["game"]["commands"])

    def test_priority_holds_require_the_seat_and_do_not_modify_the_game_revision(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2)
        spectator, _ = self.guest("Priority settings spectator")
        watched = self.client.post("/api/v1/rooms/watch", headers=self.auth(spectator),
            json={"invite_code": self.last_ready_invite})
        self.assertEqual(200, watched.status_code, watched.text)
        url = f"/api/v1/games/{game_id}/priority-holds"
        settings = {"steps": ["upkeep"], "preserve_empty": False}
        self.assertEqual(403, self.client.put(url, headers=self.auth(spectator), json=settings).status_code)
        self.assertEqual(422, self.client.put(url, headers=self.auth(tokens[1]),
            json={**settings, "steps": ["upkeep", "upkeep"]}).status_code)
        self.assertEqual(422, self.client.put(url, headers=self.auth(tokens[1]),
            json={**settings, "seat": "A"}).status_code)

        actor = self.client.app.state.runtime.manager.get(game_id)
        revision = actor.service.session.state.revision
        response = self.client.put(url, headers=self.auth(tokens[1]), json=settings)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual(settings, response.json()["holds"])
        self.assertEqual({"B": settings}, {seat: value.to_dict() for seat, value in actor.priority_window_holds.items()})
        self.assertEqual(revision, actor.service.session.state.revision)

    def test_priority_policy_acknowledges_exactly_one_same_revision_edit(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2)
        url = f"/api/v1/games/{game_id}/priority-holds"
        own = self.auth(tokens[0])
        opponent = self.auth(tokens[1])
        spectator, _ = self.guest("Priority policy spectator")
        self.assertEqual(200, self.client.post("/api/v1/rooms/watch", headers=self.auth(spectator),
            json={"invite_code": self.last_ready_invite}).status_code)
        self.assertEqual(403, self.client.get(url, headers=self.auth(spectator)).status_code)
        owner_id = self.client.get("/api/v1/me", headers=own).json()["guest"]["guest_id"]
        prefs_url = "/api/v1/me/table-preferences"
        defaults = {"autoPass": False, "priorityStops": ["draw"], "seatPriorityStops": {"B": ["end_step"]}}
        saved = self.client.patch(prefs_url, headers=own, json={"guest_id": owner_id, "preferences": defaults})
        self.assertEqual(200, saved.status_code, saved.text)
        first_tab = self.client.get(url, headers=own)
        self.assertEqual(200, first_tab.status_code, first_tab.text)
        self.assertEqual("no-store", first_tab.headers["Cache-Control"])
        self.assertIsNone(first_tab.json()["holds"])
        self.assertEqual({"steps": ["draw"], "seat_steps": {"B": ["end_step"]}, "preserve_empty": True},
            first_tab.json()["defaults"])
        revision = first_tab.json()["policy"]["revision"]
        self.assertEqual(revision, self.client.get(url, headers=own).json()["policy"]["revision"])
        actor = self.client.app.state.runtime.manager.get(game_id)
        state_revision = actor.service.session.state.revision
        edits = [
            {"steps": [step], "preserve_empty": False, "policy": {
                "version": 1, "expected_revision": revision, "request_id": ident * 32,
            }} for step, ident in [("upkeep", "1"), ("draw", "2")]
        ]
        barrier = Barrier(2)

        def submit(edit):
            barrier.wait(timeout=5)
            return self.client.put(url, headers=own, json=edit)

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(submit, edits))
        self.assertEqual([200, 409], sorted(item.status_code for item in responses))
        winning = next(index for index, item in enumerate(responses) if item.status_code == 200)
        effective = responses[winning].json()
        receipt = effective["policy"]
        self.assertEqual(edits[winning]["steps"], effective["holds"]["steps"])
        self.assertNotEqual(revision, receipt["revision"])
        self.assertEqual("A", receipt["seat"])
        self.assertEqual("match", receipt["enforced_by"])
        self.assertEqual(["empty_windows"], receipt["scopes"])
        self.assertEqual(state_revision, receipt["applies_after"]["state_revision"])
        self.assertEqual(actor.service.session.state.pending_decision.decision_id, receipt["applies_after"]["decision_id"])
        self.assertEqual(effective, self.client.put(url, headers=own, json=edits[winning]).json())
        self.assertEqual(409, self.client.put(url, headers=own, json={
            **edits[winning], "steps": ["cleanup"],
        }).status_code)
        self.assertEqual(409, self.client.put(url, headers=opponent, json=edits[winning]).status_code)
        self.assertIsNone(self.client.get(url, headers=opponent).json()["holds"])
        self.assertNotIn("decision_id", self.client.get(url, headers=opponent).json()["policy"]["applies_after"])
        self.assertEqual(state_revision, actor.service.session.state.revision)
        self.assertEqual({"A": effective["holds"]}, {seat: holds.to_dict() for seat, holds in actor.priority_window_holds.items()})
        self.assertEqual(defaults, self.client.get(prefs_url, headers=own).json()["preferences"])

        legacy = {"steps": ["end_step"], "preserve_empty": False}
        response = self.client.put(url, headers=own, json=legacy)
        self.assertEqual({"holds": legacy}, response.json())
        self.assertEqual(409, self.client.put(url, headers=own, json={
            **edits[winning], "policy": {
                "version": 1, "expected_revision": receipt["revision"], "request_id": "3" * 32,
            },
        }).status_code)
        baseline = self.client.get(url, headers=own).json()["policy"]["revision"]
        reapplied = {**legacy, "policy": {
            "version": 1, "expected_revision": baseline, "request_id": "4" * 32,
        }}
        reapplied["steps"] = ["cleanup"]
        runtime = self.client.app.state.runtime
        with patch.object(runtime.priority_policies, "save", side_effect=sqlite3.OperationalError("injected write failure")):
            failed = self.client.put(url, headers=own, json=reapplied)
        self.assertEqual(503, failed.status_code, failed.text)
        self.assertEqual("priority_policy_unavailable", failed.json()["detail"]["code"])
        self.assertEqual(baseline, self.client.get(url, headers=own).json()["policy"]["revision"])
        self.assertEqual(("end_step",), actor.priority_window_holds["A"].steps)
        before_restart = self.client.put(url, headers=own, json=reapplied)
        self.assertEqual(200, before_restart.status_code, before_restart.text)
        self.restart_client()
        after_restart = self.client.get(url, headers=own)
        self.assertEqual(200, after_restart.status_code, after_restart.text)
        self.assertNotEqual(before_restart.json()["policy"]["revision"], after_restart.json()["policy"]["revision"])
        self.assertEqual({"steps": ["cleanup"], "preserve_empty": False}, after_restart.json()["holds"])
        self.assertEqual(409, self.client.put(url, headers=own, json=reapplied).status_code)
        runtime = self.client.app.state.runtime
        recovered = runtime.manager.get(game_id)
        self.assertEqual({"steps": ["cleanup"], "preserve_empty": False}, recovered.priority_window_holds["A"].to_dict())
        conservative = runtime.priority_policies.restore(game_id, "another-timeline")
        self.assertEqual({"steps": [], "preserve_empty": True}, conservative["A"].to_dict())

    def test_bug_report_claims_a_match_report_only_after_the_game_ends(self):
        import io
        import os
        from unittest.mock import patch

        from server.bug_reports import _publish_report

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        report_id = "f" * 32
        report = {"report_id": report_id, "game_id": game_id, "title": "A priority delay",
                  "description": "The table waited after an end step.", "client_build": "dev-example"}
        url = "/api/v1/bug-reports"
        runtime = self.client.app.state.runtime
        other, _ = self.guest("Unrelated reporter")
        with patch.dict(os.environ, {"QUORUNE_BUG_REPORT_GITHUB_TOKEN": "test-token"}):
            denied = self.client.post(url, headers=self.auth(other), json=report)
            self.assertEqual(403, denied.status_code)
            for _ in range(2):
                queued = self.client.post(url, headers=self.auth(tokens[0]), json=report)
                self.assertEqual(202, queued.status_code, queued.text)
            amended = self.client.post(url, headers=self.auth(tokens[0]), json={
                **report, "description": "The delay happened during combat.",
            })
            self.assertEqual(409, amended.status_code)

        with patch("server.bug_reports.urlopen", return_value=io.BytesIO(b'{"number": 17}')) as sender:
            self.assertFalse(_publish_report(runtime.store, "test-project/test-repo", "test-token"))
            sender.assert_not_called()
            runtime.store.update_game_state(game_id, runtime.store.game_row(game_id)["state_revision"], "complete")
            self.assertTrue(_publish_report(runtime.store, "test-project/test-repo", "test-token"))
            self.assertFalse(_publish_report(runtime.store, "test-project/test-repo", "test-token"))
            sender.assert_called_once()
            created = json.loads(sender.call_args.args[0].data)
            self.assertIn("A priority delay", created["title"])
            self.assertIn("dev-example", created["body"])
            self.assertIn("Reporter: Seat A", created["body"])
            self.assertIn(report["description"], created["body"])
            self.assertNotIn(game_id, created["body"])
            self.assertNotIn("test-token", created["body"])
            info = json.loads(created["body"].split("```json", 1)[1].split("```", 1)[0])
            self.assertEqual(info["match"]["seat"], "A")
            self.assertIn("recent_public_actions", info)

    def test_bug_report_includes_only_recent_public_actions(self):
        from server.bug_reports import PlayerBugReport, _body
        report = PlayerBugReport(report_id="c" * 32, title="Test", description="Test submission")
        public = [{"id": n, "pub": True, "c": "priority.pass", "a": "B", "s": "B passed priority.",
                   "d": {"hidden": "PRIVATE"}} for n in range(19)]
        body = _body(report, {"seat":"A", "report_events": [
            *public, {"pub": False, "s": "PRIVATE"}, {"s": "PRIVATE"}]}, "test")
        self.assertNotIn("PRIVATE", body)
        info = json.loads(body.split("```json", 1)[1].split("```", 1)[0])
        self.assertEqual([row["event"] for row in info["recent_public_actions"]], list(range(3, 19)))

    def test_bug_report_reconciles_a_lost_github_reply_without_creating_another_issue(self):
        import io
        import os
        from urllib.parse import parse_qs, urlsplit
        from unittest.mock import patch

        from server.bug_reports import _publish_report, _reconcile_reports

        token, _ = self.guest("Report author")
        report_id = "c" * 32
        with patch.dict(os.environ, {"QUORUNE_BUG_REPORT_GITHUB_TOKEN": "test-token"}):
            queued = self.client.post("/api/v1/bug-reports", headers=self.auth(token), json={
                "report_id": report_id, "title": "The board froze", "description": "The table stopped after combat.",
            })
        self.assertEqual(202, queued.status_code, queued.text)
        store = self.client.app.state.runtime.store
        arguments = (store, "test-project/test-repo", "test-token")
        with (
            patch("server.bug_reports.urlopen", side_effect=TimeoutError) as sender,
            self.assertLogs("server.bug_reports", level="WARNING"),
        ):
            self.assertTrue(_publish_report(*arguments))
            self.assertFalse(_publish_report(*arguments))
            sender.assert_called_once()
            request = sender.call_args.args[0]
            self.assertEqual("POST", request.get_method())
            body = json.loads(request.data)["body"]

        first_page = [{"number": 1, "body": body, "pull_request": {}},
                      *[{"number": 2, "body": body.rsplit("\n", 1)[-1]} for _ in range(99)]]
        second_page = [{"number": 19, "body": body, "state": "closed"}]
        with patch("server.bug_reports.urlopen", side_effect=[
            io.BytesIO(json.dumps(rows).encode()) for rows in (first_page, second_page)
        ]) as github:
            _reconcile_reports(*arguments)
            _reconcile_reports(*arguments)
            self.assertFalse(_publish_report(*arguments))
            requests = [call.args[0] for call in github.call_args_list]
            self.assertEqual(["GET", "GET"], [request.get_method() for request in requests])
            queries = [parse_qs(urlsplit(request.full_url).query) for request in requests]
            self.assertEqual([["1"], ["2"]], [query["page"] for query in queries])
            self.assertTrue(all(query["state"] == ["all"] for query in queries))
        with store._connection() as db:
            row = db.execute("SELECT status, issue_number FROM player_bug_reports WHERE id=?", (report_id,)).fetchone()
        self.assertEqual(("published", 19), tuple(row))

    def test_bug_report_retries_confirmed_rate_limit_after_persisted_cooldown(self):
        from email.message import Message
        from urllib.error import HTTPError

        from server.bug_reports import PlayerBugReport, _publish_report, enqueue_report

        store = self.client.app.state.runtime.store
        guest, _ = store.create_guest("Report author")
        for letter in "ab":
            enqueue_report(store, guest["guest_id"], PlayerBugReport(
                report_id=letter * 32, title="A game delay", description="Passing priority froze the table.",
            ), f"Report {letter}")

        now = 1_000.0
        headers = Message()
        headers["Retry-After"] = "12"
        rejected = HTTPError("https://api.github.com/repos/test-project/test-repo/issues", 429,
                             "Rate limit exceeded", headers, None)
        secondary = HTTPError("https://api.github.com/repos/test-project/test-repo/issues", 403,
                              "Forbidden", Message(), BytesIO(b'{"message":"You exceeded a secondary rate limit."}'))
        settings = ("test-project/test-repo", "test-token")
        with (
            patch("server.bug_reports.time", side_effect=lambda: now),
            patch("server.bug_reports.urlopen", side_effect=[
                rejected, secondary, BytesIO(b'{"number": 17}'), BytesIO(b'{"number": 18}'),
            ]) as sender,
        ):
            self.assertFalse(_publish_report(store, *settings))
            restarted = ServerStore(store.path)
            now += 11
            self.assertFalse(_publish_report(restarted, *settings))
            sender.assert_called_once()
            now += 1
            self.assertFalse(_publish_report(restarted, *settings))
            now += 119
            self.assertFalse(_publish_report(restarted, *settings))
            self.assertEqual(2, sender.call_count)
            now += 1
            self.assertTrue(_publish_report(restarted, *settings))
            self.assertTrue(_publish_report(restarted, *settings))
            self.assertFalse(_publish_report(restarted, *settings))
            self.assertEqual(["Report a", "Report a", "Report a", "Report b"], [
                json.loads(call.args[0].data)["body"] for call in sender.call_args_list
            ])
        with restarted._connection() as db:
            receipts = db.execute("SELECT status, issue_number FROM player_bug_reports ORDER BY id").fetchall()
        self.assertEqual([("published", 17), ("published", 18)], list(map(tuple, receipts)))

    def test_interrupted_record_save_restores_previous_revision(self):
        from quorune.record_checkpoint import VerifiedJournalWriter

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        base = f"/api/v1/games/{game_id}"
        auth = self.auth(tokens[0])
        original = self.client.get(f"{base}/state?full=true", headers=auth).json()["packet"]
        decision = original["decision"]
        command = {
            "protocol_version": "3.0", "game_id": game_id, "command_id": "interrupted-record-save",
            "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
            "expected_view_revision": original["view_revision"], "choices": {},
        }
        runtime = self.client.app.state.runtime
        failed_actor = runtime.manager.get(game_id)
        directory = runtime.records.game_directory(game_id)
        before = {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()}
        write_journal = VerifiedJournalWriter.write

        def fail_after_checkpoint(writer, path, rows):
            write_journal(writer, path, rows)
            if path.name == "commands.jsonl":
                self.assertNotEqual(before["checkpoint.json"], (directory / "checkpoint.json").read_bytes())
                self.assertNotEqual(before["commands.jsonl"], path.read_bytes())
                raise OSError("Injected interruption after replacing the command journal")

        with patch.object(VerifiedJournalWriter, "write", fail_after_checkpoint):
            failed = self.client.post(f"{base}/commands", headers=auth, json=command)
        self.assertEqual(503, failed.status_code, failed.text)
        self.assertTrue(failed_actor.requires_recovery)

        result = self.client.get(f"{base}/state?full=true", headers=auth)
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual(before, {path.name: path.read_bytes() for path in directory.iterdir() if path.is_file()})
        recovered = result.json()
        packet = recovered["packet"]
        self.assertEqual(original["view_revision"], packet["view_revision"])
        self.assertEqual(0, recovered["game"]["commands"])
        self.assertIsNot(failed_actor, runtime.manager.get(game_id))

        retry = self.client.post(f"{base}/commands", headers=auth, json={
            **command, "decision_id": packet["decision"]["id"], "capability": packet["decision"]["cap"],
        })
        self.assertTrue(retry.json()["receipt"]["ok"], retry.text)
        self.assertFalse(retry.json()["receipt"]["replayed"])
        self.assertEqual(1, len((directory / "commands.jsonl").read_text(encoding="utf-8").splitlines()))

    def test_http_state_captures_projection_and_lifecycle_in_one_actor_read(self):
        game_id, tokens, _ = self.create_ready_game(player_count=4, first_player="D")
        actor = self.client.app.state.runtime.manager.get(game_id)
        for index, seat in enumerate("ABCD"):
            with self.subTest(seat=seat):
                before = actor.processed_messages
                response = self.client.get(
                    f"/api/v1/games/{game_id}/state?full=true",
                    headers=self.auth(tokens[index]),
                )
                self.assertEqual(200, response.status_code, response.text)
                self.assertEqual(before + 1, actor.processed_messages)
                payload = response.json()
                packet, game = payload["packet"], payload["game"]
                self.assertEqual(f"pilot:{seat}", packet["principal"])
                self.assertEqual(seat, game["seat"])
                self.assertEqual(packet["view_revision"], game["state_revision"])
                for other, player in packet["state"]["players"].items():
                    self.assertEqual(other == seat, "hand" in player)

    def test_admin_analytics_counts_real_games_and_first_saves_only(self):
        store = self.client.app.state.runtime.store
        owner, _ = self.guest("Activity owner")
        headers = self.auth(owner)
        player = store.authenticate(owner)["guest_id"]
        base = "/api/v1/admin"
        path = base + "/analytics"
        self.assertEqual(403, self.client.get(path, headers=headers).status_code)
        with store._connection(write=True) as db:
            profile = db.execute("SELECT public_id FROM profile_social WHERE guest_id=?", (player,)).fetchone()[0]
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", ("stats", "Stats", '["account.read"]'))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (player, "stats"))
        self.assertEqual(403, self.client.get(path + "?player=" + player, headers=headers).status_code)
        self.assertEqual(403, self.client.get(base + "?profile=" + profile, headers=headers).status_code)
        now, bot = utc_now(), "b" * 32
        with store._connection(write=True) as db:
            db.execute("UPDATE access_roles SET permissions_json=? WHERE role_id='stats'",
                       ('["admin.manage_roles","account.read"]',))
            db.execute("""INSERT INTO guest_sessions(guest_id,token_hash,display_name,created_at,expires_at,is_system_account)
                       VALUES (?,?,?,?,?,1)""", (bot, "placeholder", "fixture bot", now, now))
            for index, owner_id in enumerate((player, player, bot)):
                preflight = {"library_draft": {"revision": 2, "previous_id": "d0"} if index == 1 else {"revision": 1}}
                db.execute("""INSERT INTO decks(deck_id,owner_guest_id,name,deck_list_fingerprint,definition_json,
                    preflight_json,created_at,library_removed_at,library_public) VALUES(?,?,?,?,?,?,?,?,?)""",
                    ("d" + str(index), owner_id, "private notes", "deck", "{}", json.dumps(preflight),
                     now, now if not index else None, int(index == 1)))
            for game, host in (("finished", player), ("tutorial", player), ("auto", bot)):
                room, _ = store._insert_room(db, host, seed=42, player_count=2)
                db.execute("UPDATE room_seats SET guest_id=? WHERE room_id=? AND seat='A'", (host, room))
                if game == "tutorial":
                    db.execute("""INSERT INTO practice_setups(setup_id,owner_guest_id,name,source_deck_id,definition_json,
                               catalog_hash,seed,first_player,opponent_recipe,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                               ("setup", player, "tutorial", "d1", "{}", "stub", 1, "A", "lesson", now))
                    db.execute("INSERT INTO practice_rooms(room_id,setup_id,owner_guest_id,opponent_guest_id) VALUES(?,?,?,?)",
                               (room, "setup", player, bot))
                db.execute("""INSERT INTO games(game_id,room_id,status,record_path,state_revision,created_at,updated_at)
                           VALUES(?,?,?,?,?,?,?)""", (game, room, "complete", "fixture", 1, now, now))

        response = self.client.get(path, headers=headers)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("private, no-store", response.headers["cache-control"])
        self.assertNotIn(player, response.text)
        self.assertNotIn("private notes", response.text)
        days = response.json()["days"]
        self.assertEqual(90, len(days))
        self.assertEqual(90, len({row["date"] for row in days}))
        for key in ("accounts", "games", "players", "completed", "lobbies", "decks", "revisions"):
            self.assertEqual(1, sum(row[key] for row in days), key)
        accounts = self.client.get(base + "?profile=" + profile, headers=headers).json()["accounts"]
        self.assertEqual([player], [user["guest_id"] for user in accounts])
        self.assertEqual(404, self.client.get(path + "?player=" + bot, headers=headers).status_code)
        metrics = self.client.get(path + "?player=" + player, headers=headers).json()
        self.assertEqual([1, 1, 1, 1, 1, 0], [metrics[k] for k in
                         ("games", "completed", "hosted", "decks", "published", "abandoned")])
        dashboard = self.client.get(base + "/dashboard", headers=headers).json()
        account = next(row for row in dashboard["users"] if row["profile"] == profile)
        self.assertEqual(metrics, account["stats"])
        self.assertNotIn("fixture bot", str(dashboard["users"]))

    def test_admin_dashboard_scopes_activity_and_deduplicates_token_totals(self):
        from server.admin_dashboard import note_presence, record_usage

        owner, _ = self.guest("Dashboard reader")
        headers = self.auth(owner)
        store = self.client.app.state.runtime.store
        actor = store.authenticate(owner)["guest_id"]
        path = "/api/v1/admin/dashboard"
        self.assertEqual(403, self.client.get(path, headers=headers).status_code)
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?,?,?)",
                       ("operations", "Operations", '["admin.manage_roles"]'))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (actor, "operations"))
        self.assertEqual(403, self.client.get(path, headers=headers).status_code)
        with store._connection(write=True) as db:
            db.execute("UPDATE access_roles SET permissions_json=? WHERE role_id='operations'",
                       ('["admin.manage_roles","account.read"]',))
        settings = dict(kind="review", model="fixture-model", effort="high", fast=False)
        for total in (40, 40, 60):
            record_usage(store, None, "private-thread", {"totalTokens": total, "cachedInputTokens": 30,
                         "outputTokens": 5}, 14, **settings)
        self.assertFalse(record_usage(store, None, "private-thread", {"totalTokens": 60}, 0,
                                      historical=True, **settings))
        record_usage(store, None, "private-primer", {"totalTokens": 123}, 0, historical=True,
                     reports=None, kind="primer", model="other", effort="low", fast=None)
        response = self.client.get(path, headers=headers)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual("private, no-store", response.headers["cache-control"])
        data = response.json()
        self.assertNotIn("private-thread", response.text)
        self.assertNotIn(actor, response.text)
        rows = {r["kind"]: r for r in data["ai_activity"]}
        self.assertEqual((60, 30, 2, "high"), tuple(rows["review"][k] for k in
                         ("measured_tokens", "uncached_tokens", "measured_calls", "reasoning_effort")))
        self.assertIsNone(rows["primer"]["uncached_tokens"])
        self.assertIsNone(rows["primer"]["ultrafast"])
        user = next(r for r in data["users"] if r["name"] == "Dashboard reader")
        self.assertTrue(user["online"])
        self.assertTrue(user["last_login"])
        with store._connection(write=True) as db:
            db.execute("UPDATE dashboard_activity SET last_seen=? WHERE guest_id=?", ("2001-01-01", actor))
        self.assertEqual(0, self.client.get(path, headers=headers).json()["totals"]["online"])
        note_presence(store, actor)
        self.assertEqual(1, self.client.get(path, headers=headers).json()["totals"]["online"])

    def test_performance_profiles_capture_real_commands_and_require_administration(self):
        import time

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        base = f"/api/v1/games/{game_id}"
        endpoint = "/api/v1/admin/game-performance"
        first, other = (self.auth(token) for token in tokens)
        runtime = self.client.app.state.runtime
        self.client.cookies.clear()
        self.assertEqual(401, self.client.get(endpoint).status_code)
        self.assertEqual(403, self.client.get(endpoint, headers=first).status_code)
        guest = runtime.store.authenticate(tokens[0])["guest_id"]
        with runtime.store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?, ?, ?)",
                       ("performance-reader", "Profile reader", '["match.performance"]'))
            db.execute("INSERT INTO access_grants (guest_id,role_id) VALUES (?, ?)", (guest, "performance-reader"))
        self.assertEqual(403, self.client.get(endpoint, headers=first).status_code)
        self.assertEqual(403, self.client.get(endpoint + "/" + game_id, headers=first).status_code)
        with runtime.store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?, ?, ?)",
                       ("performance-admin", "Performance administrator", '["admin.manage_roles"]'))
            db.execute("INSERT INTO access_grants (guest_id,role_id) VALUES (?, ?)", (guest, "performance-admin"))
        games = self.client.get(endpoint, headers=first)
        self.assertEqual(200, games.status_code, games.text)
        self.assertEqual("private, no-store", games.headers["Cache-Control"])
        self.assertEqual(404, self.client.get("/api/v1/me/game-performance", headers=first).status_code)
        self.assertIn(game_id, [item["id"] for item in games.json()["games"]])
        self.assertEqual(403, self.client.get(endpoint + "/" + game_id, headers=other).status_code)
        self.assertEqual(404, self.client.get(endpoint + "/" + "1" * 32, headers=first).status_code)
        packet = self.client.get(base + "/state?full=true", headers=first).json()["packet"]
        decision = packet["decision"]
        reply = self.client.post(base + "/commands", headers={**first, "X-NP-Decision-Timing": "m:42:12"}, json={
            "protocol_version": "3.0", "game_id": game_id, "command_id": "profile-action-secret",
            "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"], "choices": {},
        })
        self.assertTrue(reply.json()["receipt"]["ok"], reply.text)
        for _ in range(80):
            response = self.client.get(endpoint + "/" + game_id, headers=first)
            self.assertEqual(200, response.status_code, response.text)
            captures = [event for event in response.json()["events"] if event["kind"] == "command"]
            if captures:
                break
            time.sleep(.04)
        self.assertEqual(1, len(captures), response.text)
        event = captures[0]
        self.assertEqual(reply.json()["receipt"]["state_revision"], event["revision"])
        self.assertEqual(False, event["response"]["automated"])
        self.assertEqual(42, event["response"]["browser_ms"])
        self.assertEqual(12, event["response"]["browser_render_ms"])
        self.assertGreaterEqual(event["response"]["ready_to_receive_ms"], 0)
        self.assertGreaterEqual(event["response"]["request_intake_ms"], 0)
        self.assertIn("Rules execution", {phase["name"] for phase in event["phases"]})
        self.assertIn("Persistence", {phase["name"] for phase in event["phases"]})
        phases = {phase["name"]: phase for phase in event["phases"]}
        self.assertGreaterEqual(phases["Request authorization"]["wall_ms"], 0)
        self.assertIn("Decision capability lookup", {span["name"] for span in phases["Rules execution"]["spans"]})
        self.assertIn("Apply rules action", {span["name"] for span in phases["Rules execution"]["spans"]})
        self.assertIn("Write game record", {span["name"] for span in phases["Persistence"]["spans"]})
        self.assertGreaterEqual(phases["Rules execution"]["cpu_ms"], 0)
        self.assertNotIn(decision["cap"], response.text)
        self.assertNotIn("profile-action-secret", response.text)
        older = self.client.get(endpoint + "/" + game_id, headers=first, params={"before": event["id"]})
        self.assertTrue(all(row["id"] < event["id"] for row in older.json()["events"]))
        with runtime.store._connection(write=True) as db:
            db.execute("DELETE FROM access_grants WHERE role_id=?", ("performance-reader",))
        self.assertEqual(403, self.client.get(endpoint, headers=first).status_code)

    def test_command_progress_shows_only_the_requesting_pilots_timing(self):
        game_id, tokens, _room = self.create_ready_game(player_count=2)
        base = f"/api/v1/games/{game_id}"
        spectator, _ = self.guest("Timing spectator")
        watched = self.client.post("/api/v1/rooms/watch", headers=self.auth(spectator),
            json={"invite_code": self.last_ready_invite})
        self.assertEqual(200, watched.status_code, watched.text)
        packet = self.client.get(f"{base}/state?full=true", headers=self.auth(tokens[0])).json()["packet"]
        decision = packet["decision"]
        interaction_id = "timing-test-a-keep"
        reply = self.client.post(f"{base}/commands", headers=self.auth(tokens[0]), json={
            "protocol_version": "3.0", "game_id": game_id, "command_id": interaction_id,
            "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
            "expected_view_revision": packet["view_revision"], "choices": {},
        })
        self.assertEqual(200, reply.status_code, reply.text)
        self.assertTrue(reply.json()["receipt"]["ok"], reply.text)
        revision = reply.json()["receipt"]["state_revision"]
        yours = self.client.get(f"{base}/progress", headers=self.auth(tokens[0])).json()["last_command"]
        self.assertEqual(interaction_id, yours["interaction_id"])
        self.assertEqual(revision, yours["revision"])
        for field in ("queue_ms", "execution_ms", "persistence_ms", "actor_ms"):
            self.assertGreaterEqual(yours[field], 0)
        for token in (tokens[1], spectator):
            progress = self.client.get(f"{base}/progress", headers=self.auth(token))
            self.assertEqual(200, progress.status_code, progress.text)
            self.assertIsNone(progress.json()["last_command"])
            self.assertNotIn(interaction_id, progress.text)
        after = self.client.get(f"{base}/state?full=true", headers=self.auth(tokens[1])).json()["packet"]
        self.assertEqual(revision, after["view_revision"])

    def test_spectator_sharing_requires_separate_current_seat_consent_and_rechecks_after_wait(self):
        game_id, tokens, room_id = self.create_ready_game(2)
        wager, _ = self.guest("Card share observer")
        stranger, _ = self.guest("Outside observer")
        watcher = self.auth(wager)
        host, player = map(self.auth, tokens)
        outsider = self.auth(stranger)
        joined = self.client.post("/api/v1/rooms/watch", headers=watcher, json={"invite_code": self.last_ready_invite})
        self.assertEqual(200, joined.status_code, joined.text)
        base = f"/api/v1/games/{game_id}"
        shares = f"{base}/spectator-shares"
        store = self.client.app.state.runtime.store
        actor = self.client.app.state.runtime.manager.get(game_id)
        before = store.game_row(game_id)
        command_count = len(actor.service.session.commands)

        self.assertEqual(403, self.client.get(f"{shares}/viewer", headers=outsider).status_code)
        self.assertEqual(403, self.client.post(shares, headers=player, json={"seat": "B", "scope": "deck"}).status_code)
        hand = self.client.post(shares, headers=watcher, json={"seat": "B", "scope": "hand"}).json()
        deck = self.client.post(shares, headers=watcher, json={"seat": "B", "scope": "deck"}).json()
        self.assertEqual("pending", hand["status"])
        self.assertEqual("pending", deck["status"])
        self.assertNotEqual(hand["id"], deck["id"])
        hand_path, deck_path = shares + "/" + hand["id"], shares + "/" + deck["id"]
        self.assertEqual(403, self.client.get(f"{hand_path}/content", headers=watcher).status_code)
        self.assertEqual(403, self.client.put(hand_path, headers=host, json={"decision": "approve"}).status_code)
        self.assertEqual({"requests": []}, self.client.get(f"{shares}/owner", headers=host).json())
        owner_rows = self.client.get(f"{shares}/owner", headers=player).json()["requests"]
        self.assertEqual({("hand", "pending"), ("deck", "pending")}, {(row["scope"], row["status"]) for row in owner_rows})

        self.assertEqual({"status": "approved"}, self.client.put(hand_path, headers=player, json={"decision": "approve"}).json())
        self.assertEqual(403, self.client.get(f"{deck_path}/content", headers=watcher).status_code)
        self.assertEqual(403, self.client.get(f"{hand_path}/content", headers=outsider).status_code)
        captured = self.client.get(f"{hand_path}/content", headers=watcher)
        self.assertEqual(200, captured.status_code, captured.text)
        self.assertEqual("private, no-store", captured.headers["Cache-Control"])
        self.assertEqual({"scope", "cards"}, set(captured.json()))
        visible_hand = self.client.get(f"{base}/state?full=true", headers=player).json()["packet"]["state"]["players"]["B"]["hand"]
        self.assertEqual(sorted(row["n"] for row in visible_hand), sorted(
            row["name"] for row in captured.json()["cards"] for _ in range(row["quantity"])
        ))
        self.assertTrue(all(set(row) == {"name", "cid", "quantity", "printing"} for row in captured.json()["cards"]))
        for private_row in visible_hand:
            self.assertNotIn(private_row["id"], captured.text)
        public = self.client.get(f"{base}/state?full=true", headers=watcher).json()["packet"]
        self.assertIsNone(public["decision"])
        self.assertNotIn("hand", public["state"]["players"]["B"])
        self.assertNotIn("known_top", public["state"]["players"]["B"])

        self.assertEqual({"status": "approved"}, self.client.put(deck_path, headers=player, json={"decision": "approve"}).json())
        own_deck = self.client.get(f"{base}/my-deck", headers=player).json()
        shared_deck = self.client.get(f"{deck_path}/content", headers=watcher)
        self.assertEqual({"scope": "deck", **own_deck}, shared_deck.json())
        self.assertEqual(200, shared_deck.status_code, shared_deck.text)
        self.assertEqual(403, self.client.get(f"{base}/my-deck", headers=watcher).status_code)

        ready, resume = Event(), Event()
        original = actor.hand_display

        async def hold_display(seat):
            result = await original(seat)
            ready.set()
            if not await asyncio.to_thread(resume.wait, 10):
                raise AssertionError("The owner did not get a chance to revoke during the read")
            return result

        with patch.object(actor, "hand_display", side_effect=hold_display), ThreadPoolExecutor(max_workers=1) as worker:
            delayed = worker.submit(self.client.get, f"{hand_path}/content", headers=watcher)
            try:
                self.assertTrue(ready.wait(10))
                self.assertEqual({"status": "revoked"}, self.client.put(hand_path, headers=player, json={"decision": "revoke"}).json())
            finally:
                resume.set()
            late = delayed.result(timeout=12)
        self.assertEqual(403, late.status_code, late.text)
        self.assertNotIn('"cards"', late.text)
        self.assertEqual(200, self.client.get(f"{deck_path}/content", headers=watcher).status_code)

        with store._connection(write=True) as connection:
            connection.execute("UPDATE room_guest_admission SET seat_token='replacement-seat' WHERE room_id=? "
                               "AND guest_id=(SELECT guest_id FROM room_seats WHERE room_id=? AND seat='B')",
                               (room_id, room_id))
        self.assertEqual(403, self.client.get(f"{deck_path}/content", headers=watcher).status_code)
        replacement = self.client.post(shares, headers=watcher, json={"seat": "B", "scope": "deck"}).json()
        self.assertNotEqual(replacement["id"], deck["id"])
        self.assertEqual("pending", replacement["status"])
        replacement_path = shares + "/" + replacement["id"]
        self.assertEqual({"status": "approved"},
                         self.client.put(replacement_path, headers=player, json={"decision": "approve"}).json())
        self.assertEqual(200, self.client.delete(f"{base}/room-membership", headers=player).status_code)
        self.assertEqual(403, self.client.get(f"{replacement_path}/content", headers=watcher).status_code)
        self.assertEqual(before, store.game_row(game_id))
        self.assertEqual(command_count, len(actor.service.session.commands))

    def test_current_decision_bookmarks_are_private_and_preserve_exact_replay(self):
        game_id, tokens, room_id = self.create_ready_game(2)
        owner, peer = map(self.auth, tokens)
        viewer_token, _ = self.guest("Bookmark spectator")
        viewer = self.auth(viewer_token)
        joined = self.client.post("/api/v1/rooms/watch", headers=viewer, json={"invite_code": self.last_ready_invite})
        self.assertEqual(200, joined.status_code, joined.text)
        path = f"/api/v1/games/{game_id}"
        bookmark_path = f"{path}/decision-bookmarks"
        history = "/api/v1/me/decision-bookmarks"
        for index, headers in enumerate((owner, peer)):
            packet = self.client.get(path + "/state?full=true", headers=headers).json()["packet"]
            decision = packet["decision"]
            result = self.client.post(path + "/commands", headers=headers, json={
                "protocol_version": "3.0", "game_id": game_id, "command_id": f"bookmark-keep-{index}",
                "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"], "choices": {},
            })
            self.assertTrue(result.json()["receipt"]["ok"], result.text)
        packet = self.client.get(path + "/state?full=true", headers=owner).json()["packet"]
        self.assertEqual("pilot:A", packet["principal"])
        self.assertIsNone(self.client.get(path + "/state?full=true", headers=peer).json()["packet"]["decision"])
        body = {
            "decision_id": packet["decision"]["id"], "expected_view_revision": packet["view_revision"],
            "label": "  My private priority bookmark  ",
        }
        runtime = self.client.app.state.runtime
        actor = runtime.manager.get(game_id)
        session = actor.service.session
        record = self.settings.game_root / game_id
        before = {file: (record / file).read_bytes() for file in ("manifest.json", "checkpoint.json", "commands.jsonl", "events.jsonl")}
        with patch.object(runtime, "actor", side_effect=AssertionError("spectator cannot request a bookmark actor")) as load_actor:
            self.assertEqual(403, self.client.post(bookmark_path, headers=viewer, json=body).status_code)
            load_actor.assert_not_called()
        self.assertEqual(403, self.client.post(bookmark_path, headers=peer, json=body).status_code)
        self.assertEqual(409, self.client.post(bookmark_path, headers=owner, json={**body, "decision_id": "stale"}).status_code)
        self.assertEqual(409, self.client.post(bookmark_path, headers=owner, json={**body, "expected_view_revision": 12345}).status_code)
        for invalid in ({"label": "\x00"}, {"label": " "}, {"label": "x" * 81}, {"expected_view_revision": True}, {"capability": "extra"}):
            self.assertEqual(422, self.client.post(bookmark_path, headers=owner, json={**body, **invalid}).status_code)

        saved = self.client.post(bookmark_path, headers=owner, json=body)
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertEqual("private, no-store", saved.headers["Cache-Control"])
        row = saved.json()["bookmark"]
        self.assertEqual({
            "id": row["id"], "game_id": game_id, "seat": "A", "decision_id": body["decision_id"],
            "state_revision": body["expected_view_revision"], "command_count": len(session.commands),
            "event_sequence": session.state.event_sequence, "label": body["label"].strip(), "created_at": row["created_at"],
        }, row)
        self.assertEqual(row, self.client.post(bookmark_path, headers=owner, json=body).json()["bookmark"])
        private = self.client.get(history, headers=owner)
        self.assertEqual("private, no-store", private.headers["Cache-Control"])
        self.assertEqual({"bookmarks": [row]}, private.json())
        for headers in (viewer, peer):
            denied_history = self.client.get(history, headers=headers, params={"bookmark_id": row["id"], "game_id": game_id})
            self.assertEqual({"bookmarks": []}, denied_history.json())
        self.assertEqual(401, self.client.get(history, headers=self.auth("invalid-session")).status_code)

        self.assertEqual(200, self.client.delete(path + "/room-membership", headers=owner).status_code)
        self.assertEqual((room_id, "A"), runtime.store.game_access(game_id, runtime.store.authenticate(tokens[0])["guest_id"]))
        self.assertEqual(row, self.client.post(bookmark_path, headers=owner, json=body).json()["bookmark"])
        self.assertEqual(before, {file: (record / file).read_bytes() for file in before})
        with CardDatabase(self.settings.card_db) as database:
            self.assertTrue(replay_record(record, database, verify=True)["ok"])

        paused = self.client.post(path + "/stop", headers=owner, json={"reason": "Bookmark pause test"})
        self.assertEqual(200, paused.status_code, paused.text)
        self.assertEqual(409, self.client.post(bookmark_path, headers=owner, json=body).status_code)
        self.restart_client()
        self.assertEqual({"bookmarks": [row]}, self.client.get(history, headers=owner).json())

    def test_spectator_projection_public_log_and_restart_are_read_only(self):
        game_id, tokens, room_id = self.create_ready_game()
        spectator, _ = self.guest("Table watcher")
        outsider, _ = self.guest("Uninvited watcher")

        joined = self.client.post(
            "/api/v1/rooms/watch",
            headers=self.auth(spectator),
            json={"invite_code": self.last_ready_invite},
        )
        self.assertEqual(200, joined.status_code, joined.text)
        watched_room = joined.json()["room"]
        self.assertEqual(room_id, watched_room["room_id"])
        self.assertEqual(game_id, watched_room["game_id"])
        self.assertTrue(watched_room["spectator"])
        self.assertFalse(any(seat["mine"] for seat in watched_room["seats"]))

        projection = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(spectator),
        )
        self.assertEqual(200, projection.status_code, projection.text)
        packet = projection.json()["packet"]
        self.assertEqual("spectator", packet["principal"])
        self.assertIsNone(packet["decision"])
        self.assertNotIn('"cap"', json.dumps(packet, sort_keys=True))
        for player in packet["state"]["players"].values():
            self.assertNotIn("hand", player)
            self.assertNotIn("known_hand", player)
            self.assertNotIn("known_top", player)

        summary = projection.json()["game"]
        self.assertTrue(summary["spectator"])
        self.assertEqual("spectator", summary["role"])
        self.assertIsNone(summary["seat"])
        self.assertFalse(summary["owner"])
        self.assertFalse(summary["can_stop"])
        self.assertFalse(summary["can_resume"])

        denied_outsider = self.client.get(
            f"/api/v1/games/{game_id}/events",
            headers=self.auth(outsider),
        )
        self.assertEqual(403, denied_outsider.status_code)

        first_page = self.client.get(
            f"/api/v1/games/{game_id}/events?after=0&limit=1",
            headers=self.auth(spectator),
        )
        self.assertEqual(200, first_page.status_code, first_page.text)
        first_payload = first_page.json()
        self.assertEqual(1, len(first_payload["events"]))
        self.assertTrue(first_payload["has_more"])
        self.assertGreater(first_payload["next_after"], 0)
        self.assertEqual(
            {"id", "code", "actor", "summary", "importance"},
            set(first_payload["events"][0]),
        )

        public_events: list[dict] = []
        after = 0
        while True:
            page = self.client.get(
                f"/api/v1/games/{game_id}/events?after={after}&limit=2",
                headers=self.auth(spectator),
            )
            self.assertEqual(200, page.status_code, page.text)
            payload = page.json()
            public_events.extend(payload["events"])
            self.assertGreaterEqual(payload["next_after"], after)
            if not payload["has_more"]:
                break
            self.assertGreater(payload["next_after"], after)
            after = payload["next_after"]
        self.assertTrue(public_events)
        self.assertEqual(
            sorted({event["id"] for event in public_events}),
            [event["id"] for event in public_events],
        )
        self.assertTrue(any(event["code"] == "game.created" for event in public_events))
        self.assertFalse(
            any(event["code"] in {"card.draw.private", "library.look"} for event in public_events)
        )
        history_path = f"/api/v1/games/{game_id}/events/history"
        self.assertEqual(403, self.client.get(history_path, headers=self.auth(outsider)).status_code)
        self.assertEqual(422, self.client.get(history_path + "?before=0", headers=self.auth(spectator)).status_code)
        descending = []
        before = None
        while True:
            params = {"limit": 2, **({"before": before} if before is not None else {})}
            page = self.client.get(history_path, params=params, headers=self.auth(spectator))
            self.assertEqual(200, page.status_code, page.text)
            payload = page.json()
            descending.extend(payload["events"])
            if not payload["has_more"]:
                break
            cursor = payload["next_before"]
            self.assertEqual(payload["events"][-1]["id"], cursor)
            if before is not None:
                self.assertLess(cursor, before)
            before = cursor
        self.assertEqual(list(reversed(public_events)), descending)
        self.assertEqual({"events": [], "next_before": None, "has_more": False},
                         self.client.get(history_path, params={"before": 1}, headers=self.auth(spectator)).json())

        seat_packet = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[0]),
        ).json()["packet"]
        stolen = {
            "protocol_version": "3.0",
            "game_id": game_id,
            "command_id": "spectator-stolen-command",
            "decision_id": seat_packet["decision"]["id"],
            "action_id": "keep",
            "capability": seat_packet["decision"]["cap"],
            "expected_view_revision": seat_packet["view_revision"],
            "choices": {},
        }
        denied_command = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(spectator),
            json=stolen,
        )
        self.assertEqual(403, denied_command.status_code, denied_command.text)

        self.set_existing_cookie(COOKIE_NAME, spectator)
        with self.client.websocket_connect(
            f"/api/v1/games/{game_id}/stream"
        ) as websocket:
            initial = websocket.receive_json()
            self.assertEqual("spectator", initial["packet"]["principal"])
            self.assertIsNone(initial["packet"]["decision"])

            accepted = self.client.post(
                f"/api/v1/games/{game_id}/commands",
                headers=self.auth(tokens[0]),
                json=stolen | {"command_id": "seat-a-public-update"},
            )
            self.assertEqual(200, accepted.status_code, accepted.text)
            self.assertTrue(accepted.json()["receipt"]["ok"])
            update = websocket.receive_json()
            self.assertEqual("spectator", update["packet"]["principal"])
            self.assertIsNone(update["packet"]["decision"])

        for index in range(1, 4):
            seat_packet = self.client.get(
                f"/api/v1/games/{game_id}/state?full=true",
                headers=self.auth(tokens[index]),
            ).json()["packet"]
            keep = self.client.post(
                f"/api/v1/games/{game_id}/commands",
                headers=self.auth(tokens[index]),
                json={
                    "protocol_version": "3.0",
                    "game_id": game_id,
                    "command_id": f"seat-{'ABCD'[index]}-public-log-keep",
                    "decision_id": seat_packet["decision"]["id"],
                    "action_id": "keep",
                    "capability": seat_packet["decision"]["cap"],
                    "expected_view_revision": seat_packet["view_revision"],
                    "choices": {},
                },
            )
            self.assertEqual(200, keep.status_code, keep.text)
            self.assertTrue(keep.json()["receipt"]["ok"])

        low_importance_public_event = False
        for pass_sequence in range(20):
            current_log = self.client.get(
                f"/api/v1/games/{game_id}/events?after=0&limit=200",
                headers=self.auth(spectator),
            ).json()["events"]
            if any(event["importance"] == 0 for event in current_log):
                low_importance_public_event = True
                break
            active_index, active_packet = next(
                (index, packet)
                for index, token in enumerate(tokens)
                for packet in [
                    self.client.get(
                        f"/api/v1/games/{game_id}/state?full=true",
                        headers=self.auth(token),
                    ).json()["packet"]
                ]
                if packet["decision"] is not None
            )
            pass_action = next(
                action
                for action in active_packet["decision"]["legal_actions"]
                if action["id"] == "pass"
            )
            passed = self.client.post(
                f"/api/v1/games/{game_id}/commands",
                headers=self.auth(tokens[active_index]),
                json={
                    "protocol_version": "3.0",
                    "game_id": game_id,
                    "command_id": (
                        f"seat-{'ABCD'[active_index]}-public-log-pass-"
                        f"{pass_sequence}"
                    ),
                    "decision_id": active_packet["decision"]["id"],
                    "action_id": pass_action["id"],
                    "capability": active_packet["decision"]["cap"],
                    "expected_view_revision": active_packet["view_revision"],
                    "choices": {},
                },
            )
            self.assertEqual(200, passed.status_code, passed.text)
            self.assertTrue(passed.json()["receipt"]["ok"])
        self.assertTrue(
            low_importance_public_event,
            "the scenario must create a low-importance public event",
        )

        self.restart_client()
        recovered = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(spectator),
        )
        self.assertEqual(200, recovered.status_code, recovered.text)
        self.assertEqual("spectator", recovered.json()["packet"]["principal"])
        recovered_log = self.client.get(
            f"/api/v1/games/{game_id}/events?after=0&limit=200",
            headers=self.auth(spectator),
        )
        self.assertEqual(200, recovered_log.status_code, recovered_log.text)
        self.assertGreaterEqual(
            len(recovered_log.json()["events"]), len(public_events)
        )
        self.assertTrue(
            any(
                event["importance"] == 0
                for event in recovered_log.json()["events"]
            ),
            "the complete public log must retain low-importance public events",
        )

        left = self.client.delete(
            f"/api/v1/rooms/{room_id}/membership",
            headers=self.auth(spectator),
        )
        self.assertEqual(200, left.status_code, left.text)
        denied_after_leave = self.client.get(
            f"/api/v1/games/{game_id}", headers=self.auth(spectator)
        )
        self.assertEqual(403, denied_after_leave.status_code)

    def test_guest_csrf_room_and_atomic_seat_claims(self):
        blank = self.client.post(
            "/api/v1/guests", json={"display_name": "   "}
        )
        self.assertEqual(422, blank.status_code, blank.text)

        alice, csrf = self.guest("Alice")
        bob, _ = self.guest("Bob")
        carol, _ = self.guest("Carol")

        denied = self.client.post("/api/v1/rooms", json={"seed": 1})
        self.assertEqual(403, denied.status_code)
        self.set_existing_cookie(COOKIE_NAME, alice)
        self.set_existing_cookie(CSRF_COOKIE_NAME, csrf)
        created = self.client.post(
            "/api/v1/rooms",
            headers={"X-CSRF-Token": csrf},
            json={"seed": 1},
        )
        self.assertEqual(201, created.status_code, created.text)
        room = created.json()["room"]
        invite = created.json()["invite_code"]
        self.assertTrue(room["seats"][0]["mine"])
        self.assertEqual("A", room["seats"][0]["seat"])
        unsafe_source = self.client.put(
            f"/api/v1/rooms/{room['room_id']}/deck",
            headers=self.auth(alice),
            json={
                "name": "Unsafe",
                "source_url": "https://example.invalid/deck",
            },
        )
        self.assertEqual(422, unsafe_source.status_code)
        self.assertIn("public Moxfield", unsafe_source.text)

        joined = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(bob),
            json={"invite_code": invite, "seat": "B"},
        )
        self.assertEqual(200, joined.status_code, joined.text)

        denied_rotation = self.client.post(
            f"/api/v1/rooms/{room['room_id']}/invite",
            headers=self.auth(bob),
            json={},
        )
        self.assertEqual(403, denied_rotation.status_code, denied_rotation.text)
        rotated = self.client.post(
            f"/api/v1/rooms/{room['room_id']}/invite",
            headers=self.auth(alice),
            json={},
        )
        self.assertEqual(200, rotated.status_code, rotated.text)
        replacement = rotated.json()["invite_code"]
        self.assertNotEqual(invite, replacement)

        stale_invite = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(carol),
            json={"invite_code": invite, "seat": "C"},
        )
        self.assertEqual(404, stale_invite.status_code, stale_invite.text)
        replacement_join = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(carol),
            json={"invite_code": replacement, "seat": "C"},
        )
        self.assertEqual(200, replacement_join.status_code, replacement_join.text)
        conflict = self.client.post(
            "/api/v1/rooms/join",
            headers=self.auth(carol),
            json={"invite_code": replacement, "seat": "B"},
        )
        self.assertEqual(409, conflict.status_code)

        dave, _ = self.guest("Dave")
        outsider = self.client.get(
            f"/api/v1/rooms/{room['room_id']}", headers=self.auth(dave)
        )
        self.assertEqual(403, outsider.status_code)
        me = self.client.get("/api/v1/me", headers=self.auth(alice))
        self.assertEqual("Alice", me.json()["guest"]["display_name"])

    def test_websocket_display_text_offer_preserves_tab_auth_and_legacy_delivery(self):
        from copy import deepcopy

        from quorune.protocol import view_hash
        from server.projection_text import DISPLAY_TEXT_PROTOCOL
        from server.request_auth import TAB_PROTOCOL_PREFIX, _tab_cookie_name

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        tab = "c" * 32
        selector = TAB_PROTOCOL_PREFIX + tab
        stream_url = f"/api/v1/games/{game_id}/stream"
        headers = {"origin": "http://testserver", "cookie": f"{_tab_cookie_name(tab)}={tokens[0]}"}
        actor = self.client.app.state.runtime.manager.get(game_id)
        observe = actor.observe
        text = "Whenever this creature attacks, you gain 1 life. " * 15

        async def observe_repeated_public_text(*args, **kwargs):
            capture = await observe(*args, **kwargs)
            if capture["packet"]["mode"] != "full":
                return capture
            packet = deepcopy(capture["packet"])
            battlefield = packet["state"]["players"]["A"]["bf"]
            battlefield.extend(
                {"id": ref, "n": "Test token", "tok": 1, "display_v1": {"text_mode": "override", "text": text}}
                for ref in ("T41", "T42")
            )
            packet["view"] = view_hash(packet["state"])
            return {**capture, "packet": packet}

        frames = []
        with patch.object(actor, "observe", side_effect=observe_repeated_public_text):
            for protocols in ([selector], [selector, DISPLAY_TEXT_PROTOCOL]):
                with self.client.websocket_connect(stream_url, subprotocols=protocols, headers=dict(headers)) as stream:
                    frame = stream.receive_json()
                    self.assertEqual(selector, stream.accepted_subprotocol)
                    self.assertEqual("pilot:A", frame["packet"]["principal"])
                    self.assertEqual("full", frame["packet"]["mode"])
                    self.assertIn("hand", frame["packet"]["state"]["players"]["A"])
                    self.assertNotIn("hand", frame["packet"]["state"]["players"]["B"])
                    frames.append(frame)

        legacy, negotiated = frames
        self.assertNotIn("display_texts_v1", legacy)
        self.assertEqual([text], negotiated["display_texts_v1"])
        self.assertEqual(legacy["packet"]["view"], negotiated["packet"]["view"])
        def token_texts(frame):
            battlefield = frame["packet"]["state"]["players"]["A"]["bf"]
            return [card["display_v1"]["text"] for card in battlefield[-2:]]

        self.assertEqual([text, text], token_texts(legacy))
        self.assertEqual([{"text_ref": 0}] * 2, token_texts(negotiated))

    def test_websocket_preserves_packet_and_lifecycle_revision_when_a_move_commits(self):
        from quorune import CommandEnvelope

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        actor = self.client.app.state.runtime.manager.get(game_id)
        observe = actor.observe
        committed = []

        async def capture_then_commit(*args, **kwargs):
            captured = await observe(*args, **kwargs)
            if not committed:
                packet = captured.get("packet", captured)
                decision = packet["decision"]
                envelope = CommandEnvelope.from_mapping({
                    "protocol_version": "3.0", "game_id": game_id, "command_id": "between-projections",
                    "decision_id": decision["id"], "action_id": "keep", "capability": decision["cap"],
                    "expected_view_revision": packet["view_revision"], "choices": {},
                })
                committed.append(await actor.command("pilot:A", envelope))
            return captured

        self.set_existing_cookie(COOKIE_NAME, tokens[0])
        with patch.object(actor, "observe", side_effect=capture_then_commit), self.client.websocket_connect(
            f"/api/v1/games/{game_id}/stream", headers={"origin": "http://testserver"},
        ) as socket:
            initial = socket.receive_json()
            self.assertTrue(committed[0].ok, committed[0].summary)
            first = initial["packet"]["view_revision"]
            self.assertEqual(first + 1, committed[0].state_revision)
            self.assertEqual(first, initial["game"]["state_revision"])
            self.assertIn("pilot:A", initial["game"]["pending_principals"])

            updated = socket.receive_json()
            self.assertEqual(first + 1, updated["packet"]["view_revision"])
            self.assertEqual(first + 1, updated["game"]["state_revision"])
            self.assertNotIn("pilot:A", updated["game"]["pending_principals"])

    def test_websocket_tab_offer_selects_one_principal_or_denies_before_projection(self):
        from httpx2 import Headers
        from starlette.websockets import WebSocketDisconnect

        from server.request_auth import TAB_PROTOCOL_PREFIX, _tab_cookie_name

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        tab_a, tab_b, tab_without_cookie = "a" * 32, "b" * 32, "c" * 32
        selector_a = TAB_PROTOCOL_PREFIX + tab_a
        selector_b = TAB_PROTOCOL_PREFIX + tab_b
        missing_selector = TAB_PROTOCOL_PREFIX + tab_without_cookie
        malformed_selector = TAB_PROTOCOL_PREFIX + "invalid"
        cookies = "; ".join((
            f"{COOKIE_NAME}={tokens[1]}",
            f"{_tab_cookie_name(tab_a)}={tokens[0]}",
            f"{_tab_cookie_name(tab_b)}={tokens[1]}",
        ))

        def connect(*header_values):
            headers = Headers([
                ("origin", "http://testserver"),
                ("cookie", cookies),
                *(("sec-websocket-protocol", value) for value in header_values),
            ])
            return self.client.websocket_connect(f"/api/v1/games/{game_id}/stream", headers=headers)

        for header_values, selected, principal in (
            ((selector_a,), selector_a, "pilot:A"),
            (("unrelated, " + selector_a,), selector_a, "pilot:A"),
            ((), None, "pilot:B"),
            (("unrelated",), None, "pilot:B"),
        ):
            with self.subTest(header_values=header_values), connect(*header_values) as socket:
                self.assertEqual(selected, socket.accepted_subprotocol)
                packet = socket.receive_json()["packet"]
                self.assertEqual(principal, packet["principal"])
                own, other = ("A", "B") if principal == "pilot:A" else ("B", "A")
                self.assertIn("hand", packet["state"]["players"][own])
                self.assertNotIn("hand", packet["state"]["players"][other])

        for header_values in (
            (f"{selector_a}, {selector_b}",),
            (selector_a, selector_b),
            (missing_selector,),
            (malformed_selector,),
        ):
            with self.subTest(header_values=header_values), connect(*header_values) as socket:
                self.assertIsNone(socket.accepted_subprotocol)
                terminal = socket.receive_json()
                self.assertEqual(("terminal", "game_access_lost"), (terminal["type"], terminal["code"]))
                self.assertNotIn("packet", terminal)
                with self.assertRaises(WebSocketDisconnect) as closed:
                    socket.receive_json()
                self.assertEqual(4401, closed.exception.code)

    def test_logout_closes_only_the_websocket_with_the_revoked_credential(self):
        from starlette.websockets import WebSocketDisconnect

        from server.discord_auth import DiscordIdentity
        from server.request_auth import TAB_PROTOCOL_PREFIX

        game_id, tokens, _ = self.create_ready_game(player_count=2)
        store = self.client.app.state.runtime.store
        first_tab, other_tab, peer_tab = "c" * 32, "d" * 32, "e" * 32
        account = DiscordIdentity("9007199254740992", "Fixture pilot")
        state, _ = store.create_discord_attempt(tab_id=first_tab, link_credential=tokens[0])
        first = store.discord_guest(account, attempt=store.consume_discord_attempt(state))
        state, _ = store.create_discord_attempt(tab_id=other_tab, link_credential=None)
        other = store.discord_guest(account, attempt=store.consume_discord_attempt(state))
        game_path = f"/api/v1/games/{game_id}"

        def stream(tab, token):
            return self.client.websocket_connect(
                f"{game_path}/stream",
                subprotocols=[TAB_PROTOCOL_PREFIX + tab],
                headers={"origin": "http://testserver", "cookie": f"{COOKIE_NAME}_tab_{tab}={token}"},
            )

        with stream(first_tab, first) as revoked, stream(other_tab, other) as retained, stream(peer_tab, tokens[1]) as peer:
            initial = revoked.receive_json()["packet"]
            packet = retained.receive_json()["packet"]
            self.assertEqual("pilot:A", initial["principal"])
            self.assertIn("hand", initial["state"]["players"]["A"])
            self.assertEqual("pilot:A", packet["principal"])
            self.assertEqual("pilot:B", peer.receive_json()["packet"]["principal"])
            signout = self.client.post("/api/v1/auth/logout", headers=self.auth(first))
            self.assertEqual(200, signout.status_code, signout.text)
            command = self.client.post(f"{game_path}/commands", headers=self.auth(other), json={
                "protocol_version": "3.0",
                "game_id": game_id,
                "command_id": "retained-account-session-keep",
                "decision_id": packet["decision"]["id"],
                "action_id": "keep",
                "capability": packet["decision"]["cap"],
                "expected_view_revision": packet["view_revision"],
                "choices": {},
            })
            self.assertEqual(200, command.status_code, command.text)
            self.assertTrue(command.json()["receipt"]["ok"], command.text)
            terminal = revoked.receive_json()
            self.assertEqual(("terminal", "game_access_lost"), (terminal["type"], terminal["code"]))
            self.assertEqual({"type", "code", "message"}, set(terminal))
            with self.assertRaises(WebSocketDisconnect) as closed:
                revoked.receive_json()
            self.assertEqual(4401, closed.exception.code)
            self.assertEqual("pilot:A", retained.receive_json()["packet"]["principal"])
            self.assertEqual("pilot:B", peer.receive_json()["packet"]["principal"])

    def test_four_seat_projection_websocket_reconnect_and_exact_replay(self):
        game_id, tokens, _ = self.create_ready_game()
        packets = []
        for index, seat in enumerate("ABCD"):
            response = self.client.get(
                f"/api/v1/games/{game_id}/state?full=true",
                headers=self.auth(tokens[index]),
            )
            self.assertEqual(200, response.status_code, response.text)
            packet = response.json()["packet"]
            self.assertEqual(f"pilot:{seat}", packet["principal"])
            self.assertEqual(game_id, packet["state"]["game"]["id"])
            packets.append(packet)

        a_players = packets[0]["state"]["players"]
        self.assertIn("hand", a_players["A"])
        self.assertNotIn("hand", a_players["B"])
        self.assertNotIn("hand", a_players["C"])
        self.assertNotIn("hand", a_players["D"])

        self.set_existing_cookie(COOKIE_NAME, tokens[0])
        with self.client.websocket_connect(
            f"/api/v1/games/{game_id}/stream",
            headers={"origin": "http://testserver"},
        ) as websocket_a:
            initial_a = websocket_a.receive_json()
            self.assertEqual("full", initial_a["packet"]["mode"])
            self.set_existing_cookie(COOKIE_NAME, tokens[1])
            with self.client.websocket_connect(
                f"/api/v1/games/{game_id}/stream"
            ) as websocket_b:
                initial_b = websocket_b.receive_json()
                self.assertEqual("pilot:B", initial_b["packet"]["principal"])
                packet = initial_a["packet"]
                envelope = {
                    "protocol_version": "3.0",
                    "game_id": game_id,
                    "command_id": "browser-A-0001",
                    "decision_id": packet["decision"]["id"],
                    "action_id": "keep",
                    "capability": packet["decision"]["cap"],
                    "expected_view_revision": packet["view_revision"],
                    "choices": {},
                }
                response = self.client.post(
                    f"/api/v1/games/{game_id}/commands",
                    headers=self.auth(tokens[0]),
                    json=envelope,
                )
                self.assertEqual(200, response.status_code, response.text)
                self.assertTrue(response.json()["receipt"]["ok"])
                self.assertEqual(
                    "pilot:A", websocket_a.receive_json()["packet"]["principal"]
                )
                update_b = websocket_b.receive_json()["packet"]
                self.assertEqual("pilot:B", update_b["principal"])

                duplicate = self.client.post(
                    f"/api/v1/games/{game_id}/commands",
                    headers=self.auth(tokens[0]),
                    json=envelope,
                )
                self.assertTrue(duplicate.json()["receipt"]["replayed"])

                b_decision = update_b["decision"]
                stolen = {
                    **envelope,
                    "command_id": "browser-A-stolen",
                    "decision_id": b_decision["id"],
                    "capability": b_decision["cap"],
                    "expected_view_revision": update_b["view_revision"],
                }
                rejected = self.client.post(
                    f"/api/v1/games/{game_id}/commands",
                    headers=self.auth(tokens[0]),
                    json=stolen,
                )
                self.assertEqual(
                    "unauthorized_capability",
                    rejected.json()["receipt"]["code"],
                )

        self.set_existing_cookie(COOKIE_NAME, tokens[0])
        with self.client.websocket_connect(
            f"/api/v1/games/{game_id}/stream"
        ) as reconnected:
            packet = reconnected.receive_json()["packet"]
            self.assertEqual("full", packet["mode"])
            self.assertEqual(1, packet["view_revision"])

        bad = {**envelope, "principal": "pilot:B"}
        response = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(tokens[0]),
            json=bad,
        )
        self.assertEqual(422, response.status_code)

        record_dir = self.settings.game_root / game_id
        commands = [
            json.loads(line)
            for line in (record_dir / "commands.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertEqual(1, len(commands))
        self.assertEqual("browser-A-0001", commands[0]["client_command_id"])
        capability = envelope["capability"]
        for path in (
            record_dir / "commands.jsonl",
            record_dir / "checkpoint.json",
            self.settings.database,
        ):
            self.assertNotIn(capability.encode(), path.read_bytes(), path.name)

        database = CardDatabase(DB_PATH)
        try:
            replay = replay_record(record_dir, database, verify=True)
        finally:
            database.close()
        self.assertTrue(replay["ok"])

    def test_stale_game_websocket_stops_reconnecting_with_terminal_message(self):
        game_id, _, _ = self.create_ready_game()
        outsider, _ = self.guest("Stale game tab")
        self.set_existing_cookie(COOKIE_NAME, outsider)

        with self.client.websocket_connect(
            f"/api/v1/games/{game_id}/stream"
        ) as websocket:
            message = websocket.receive_json()

        self.assertEqual("terminal", message["type"])
        self.assertEqual("game_access_lost", message["code"])
        self.assertIn("Return to the lobby", message["message"])

    def test_persisted_arbiter_decision_becomes_browser_rules_pause(self):
        game_id, tokens, _ = self.create_ready_game()
        runtime = self.client.app.state.runtime
        service = runtime.manager.get(game_id).service
        service.session.engine.permissions.invalidate_current()
        service.session.state.pending_decision = None
        service.session.engine.permissions.issue(
            kind="arbiter.resolve",
            role="arbiter",
            actors=["arbiter"],
            allowed_actions=["resolve", "register_and_resolve"],
            payload_by_actor={
                "arbiter": {
                    "label": "Legacy unresolved permanent",
                    "stack": "S1",
                }
            },
        )
        service.session.record_status = "in_progress"
        service.session.pause_reason = None
        # Save through the raw record adapter to model a record written by a
        # pre-boundary browser build. The next server process must recognize
        # that no authenticated browser principal can answer this decision.
        original_card_db = service.session.card_db
        test_thread_card_db = CardDatabase(self.settings.card_db)
        try:
            service.session.card_db = test_thread_card_db
            service.session.engine.card_db = test_thread_card_db
            runtime.records.save(service)
        finally:
            service.session.card_db = original_card_db
            service.session.engine.card_db = original_card_db
            test_thread_card_db.close()
        runtime.store.update_game_state(
            game_id,
            service.session.state.revision,
            "active",
        )

        self.restart_client()

        response = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[0]),
        )
        self.assertEqual(200, response.status_code, response.text)
        payload = response.json()
        self.assertEqual("paused", payload["game"]["status"])
        self.assertEqual(
            "browser_rules_boundary",
            payload["game"]["pause_reason"]["kind"],
        )
        self.assertIn(
            "no player is passing priority",
            payload["game"]["pause_reason"]["label"],
        )
        self.assertIsNone(payload["packet"]["decision"])
        self.assertFalse(payload["game"]["can_resume"])
        persisted = json.loads(
            (self.settings.game_root / game_id / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual("paused", persisted["status"])
        self.assertEqual(
            "browser_rules_boundary",
            persisted["pause_reason"]["kind"],
        )

    def test_server_restart_recovers_decision_idempotency_and_replay(self):
        game_id, tokens, _ = self.create_ready_game()
        response = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[0]),
        )
        self.assertEqual(200, response.status_code, response.text)
        packet_a = response.json()["packet"]
        envelope_a = {
            "protocol_version": "3.0",
            "game_id": game_id,
            "command_id": "restart-A-0001",
            "decision_id": packet_a["decision"]["id"],
            "action_id": "keep",
            "capability": packet_a["decision"]["cap"],
            "expected_view_revision": packet_a["view_revision"],
            "choices": {},
        }
        accepted_a = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(tokens[0]),
            json=envelope_a,
        )
        self.assertEqual(200, accepted_a.status_code, accepted_a.text)
        self.assertTrue(accepted_a.json()["receipt"]["ok"])
        revision_after_a = accepted_a.json()["receipt"]["state_revision"]

        # A second runtime must refuse the game until the live actor drains.
        with TestClient(create_app(self.settings)) as competing:
            unavailable = competing.get(
                f"/api/v1/games/{game_id}/state?full=true", headers=self.auth(tokens[1]),
            )
            self.assertEqual(503, unavailable.status_code, unavailable.text)

        before_restart = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[1]),
        )
        self.assertEqual(200, before_restart.status_code, before_restart.text)
        packet_b_before = before_restart.json()["packet"]
        self.assertIsNotNone(packet_b_before["decision"])

        receipt_key = (game_id, "pilot:A", envelope_a["command_id"])
        repository = self.client.app.state.runtime.idempotency
        recorded = repository.get(*receipt_key)
        self.assertIsNotNone(recorded)

        # Restore the missing receipt from the durable journal after restart.
        with ServerStore(self.settings.database)._connection(write=True) as connection:
            connection.execute("DELETE FROM idempotency_records WHERE game_id = ?", (game_id,))
        self.assertIsNone(repository.get(*receipt_key))
        self.restart_client()

        recovered = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[1]),
        )
        self.assertEqual(200, recovered.status_code, recovered.text)
        repository = self.client.app.state.runtime.idempotency
        self.assertEqual(recorded, repository.get(*receipt_key))
        packet_b = recovered.json()["packet"]
        self.assertEqual("pilot:B", packet_b["principal"])
        self.assertEqual(revision_after_a, packet_b["view_revision"])
        self.assertEqual(
            packet_b_before["decision"]["id"],
            packet_b["decision"]["id"],
        )
        self.assertNotEqual(
            packet_b_before["decision"]["cap"],
            packet_b["decision"]["cap"],
        )

        duplicate = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(tokens[0]),
            json=envelope_a,
        )
        self.assertEqual(200, duplicate.status_code, duplicate.text)
        self.assertTrue(duplicate.json()["receipt"]["ok"])
        self.assertTrue(duplicate.json()["receipt"]["replayed"])
        self.assertEqual(revision_after_a, duplicate.json()["receipt"]["state_revision"])

        envelope_b = {
            "protocol_version": "3.0",
            "game_id": game_id,
            "command_id": "restart-B-0001",
            "decision_id": packet_b["decision"]["id"],
            "action_id": "keep",
            "capability": packet_b["decision"]["cap"],
            "expected_view_revision": packet_b["view_revision"],
            "choices": {},
        }
        accepted_b = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(tokens[1]),
            json=envelope_b,
        )
        self.assertEqual(200, accepted_b.status_code, accepted_b.text)
        self.assertTrue(accepted_b.json()["receipt"]["ok"])

        database = CardDatabase(DB_PATH)
        try:
            replay = replay_record(
                self.settings.game_root / game_id,
                database,
                verify=True,
            )
        finally:
            database.close()
        self.assertTrue(replay["ok"])

    def test_conceding_pilot_stays_connected_as_a_public_observer(self):
        game_id, tokens, _ = self.create_ready_game()
        state_url = f"/api/v1/games/{game_id}/state"
        command_url = f"/api/v1/games/{game_id}/commands"
        stream_url = f"/api/v1/games/{game_id}/stream"

        def submit(token, packet, action, command_id, choices):
            decision = packet["decision"]
            envelope = {
                "protocol_version": "3.0", "game_id": game_id,
                "command_id": command_id, "decision_id": decision["id"],
                "action_id": action, "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"], "choices": choices,
            }
            response = self.client.post(command_url, headers=self.auth(token), json=envelope)
            self.assertEqual(200, response.status_code, response.text)
            return envelope, response.json()["receipt"]

        for index, token in enumerate(tokens):
            response = self.client.get(state_url, headers=self.auth(token))
            self.assertEqual(200, response.status_code, response.text)
            _, receipt = submit(token, response.json()["packet"], "keep", f"keep-{index}", {})
            self.assertTrue(receipt["ok"], receipt)

        self.set_existing_cookie(COOKIE_NAME, tokens[0])
        with self.client.websocket_connect(stream_url) as socket:
            pilot = socket.receive_json()["packet"]
            self.assertEqual("pilot:A", pilot["principal"])
            self.assertIn("hand", pilot["state"]["players"]["A"])
            envelope, receipt = submit(tokens[0], pilot, "concede", "observer-A", {"confirm_concede": True})
            self.assertTrue(receipt["ok"], receipt)
            updated = socket.receive_json()
            self.assertEqual("active", updated["game"]["status"])
            packet = updated["packet"]
            self.assertEqual("full", packet["mode"])
            self.assertEqual("spectator", packet["principal"])
            self.assertEqual(0, packet["state"]["players"]["A"]["in"])
            self.assertIsNone(packet["decision"])
            self.assertTrue(all(event.get("pub") is True for event in packet["events"]))
            self.assertIn("Conceded the game.", [event["s"] for event in packet["events"]])
            for player in packet["state"]["players"].values():
                self.assertNotIn("hand", player)

        http = self.client.get(state_url, headers=self.auth(tokens[0])).json()["packet"]
        self.assertEqual(("full", "spectator"), (http["mode"], http["principal"]))
        with self.client.websocket_connect(stream_url) as socket:
            self.assertEqual("spectator", socket.receive_json()["packet"]["principal"])

        retry = self.client.post(command_url, headers=self.auth(tokens[0]), json=envelope).json()["receipt"]
        self.assertTrue(retry["replayed"])
        self.assertEqual(receipt["state_revision"], retry["state_revision"])
        rejection = self.client.post(
            command_url, headers=self.auth(tokens[0]),
            json={**envelope, "command_id": "no-observer-command", "action_id": "pass", "choices": {}},
        ).json()["receipt"]
        self.assertEqual("player_not_active", rejection["code"])
        self.assertEqual(receipt["state_revision"], rejection["state_revision"])

    def test_replay_clip_keeps_historical_private_and_audience_frames_separate_and_dry(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2, visibility="invite")
        first, second = self.auth(tokens[0]), self.auth(tokens[1])
        view = f"/api/v1/games/{game_id}/state?full=true"
        command = f"/api/v1/games/{game_id}/commands"
        create = f"/api/v1/games/{game_id}/replay-clips"
        draft = {
            "first_command": 0, "last_command": 3, "audience": "table",
            "expires_minutes": 30, "consent": True,
        }
        self.assertEqual(409, self.client.post(create, headers=first, json=draft).status_code)

        def submit(auth, action, key, choices):
            previous = self.client.get(view, headers=auth).json()["packet"]
            receipt = self.client.post(command, headers=auth, json={
                "protocol_version": "3.0", "game_id": game_id, "command_id": key,
                "decision_id": previous["decision"]["id"], "action_id": action,
                "capability": previous["decision"]["cap"], "expected_view_revision": previous["view_revision"],
                "choices": choices,
            })
            self.assertEqual(200, receipt.status_code, receipt.text)
            self.assertTrue(receipt.json()["receipt"]["ok"])
            return previous

        opening = submit(first, "keep", "clip-before-A", {})
        submit(second, "keep", "clip-before-B", {})
        submit(first, "concede", "clip-concede", {"confirm_concede": True})
        self.assertEqual(403, self.client.post(create, headers=first,
            json={**draft, "audience": "public_preview"}).status_code)
        self.assertEqual(422, self.client.post(create, headers=first,
            json={**draft, "consent": False}).status_code)
        # A terminal command can acknowledge before the derived review has
        # replaced its manifest. Read a settled record on Windows as well.
        import time
        records = self.client.app.state.runtime.records
        deadline = time.monotonic() + 30
        while game_id in records.pending_terminal_review_game_ids():
            if time.monotonic() >= deadline:
                self.fail("Terminal review did not finish before replay projection")
            time.sleep(0.05)
        opened = self.client.post(create, headers=first, json=draft)
        self.assertEqual(201, opened.status_code, opened.text)
        clip = opened.json()
        self.assertEqual((1, 2), (clip["consents_given"], clip["consents_required"]))
        self.assertEqual([0, 1, 2, 3], [frame["command"] for frame in clip["requester_preview"]])
        historical = clip["requester_preview"][0]["players"]
        self.assertEqual([card["n"] for card in opening["state"]["players"]["A"]["hand"]],
                         [card["n"] for card in historical["A"]["hand"]])
        self.assertNotIn("hand", historical["B"])
        self.assertEqual((1, 0), (historical["A"]["in"], clip["requester_preview"][-1]["players"]["A"]["in"]))
        self.assertTrue(all("hand" not in player for frame in clip["share_preview"]
                            for player in frame["players"].values()))

        clip_endpoint = "/api/v1/replay-clips/" + clip["clip_id"]
        allowed = self.client.get(clip_endpoint, headers=second).json()
        self.assertNotIn("requester_preview", allowed)
        self.assertEqual(clip["share_preview"], allowed["share_preview"])
        stranger, _ = self.guest("Uninvited preview viewer")
        self.assertEqual(404, self.client.get(clip_endpoint, headers=self.auth(stranger)).status_code)
        self.assertEqual(409, self.client.post(clip_endpoint + "/dry-delivery", headers=first).status_code)
        approved = self.client.post(clip_endpoint + "/consent", headers=second, json={"consent": True})
        self.assertEqual(200, approved.status_code, approved.text)
        dry = self.client.post(clip_endpoint + "/dry-delivery", headers=first)
        self.assertEqual(200, dry.status_code, dry.text)
        self.assertEqual("dry_run", dry.json()["mode"])
        self.assertEqual(clip["share_preview"], dry.json()["frames"])

        self.assertEqual(200, self.client.post(clip_endpoint + "/consent", headers=second,
            json={"consent": False}).status_code)
        self.assertEqual(409, self.client.post(clip_endpoint + "/dry-delivery", headers=first).status_code)
        with closing(sqlite3.connect(self.settings.database)) as connection:
            with connection:
                connection.execute("UPDATE replay_clip_drafts SET expires_at = '2000-01-01T00:00:00+00:00'")
        self.assertEqual(404, self.client.get(clip_endpoint, headers=first).status_code)

    def test_completed_concession_survives_restart_and_exact_replay(self):
        game_id, tokens, _ = self.create_ready_game(player_count=2)
        for index in range(2):
            projected = self.client.get(
                f"/api/v1/games/{game_id}/state?full=true",
                headers=self.auth(tokens[index]),
            )
            self.assertEqual(200, projected.status_code, projected.text)
            packet = projected.json()["packet"]
            accepted = self.client.post(
                f"/api/v1/games/{game_id}/commands",
                headers=self.auth(tokens[index]),
                json={
                    "protocol_version": "3.0",
                    "game_id": game_id,
                    "command_id": f"terminal-keep-{index}",
                    "decision_id": packet["decision"]["id"],
                    "action_id": "keep",
                    "capability": packet["decision"]["cap"],
                    "expected_view_revision": packet["view_revision"],
                    "choices": {},
                },
            )
            self.assertEqual(200, accepted.status_code, accepted.text)
            self.assertTrue(accepted.json()["receipt"]["ok"])

        active = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[0]),
        )
        packet = active.json()["packet"]
        concession = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(tokens[0]),
            json={
                "protocol_version": "3.0",
                "game_id": game_id,
                "command_id": "terminal-concede-A",
                "decision_id": packet["decision"]["id"],
                "action_id": "concede",
                "capability": packet["decision"]["cap"],
                "expected_view_revision": packet["view_revision"],
                "choices": {"confirm_concede": True},
            },
        )
        self.assertEqual(200, concession.status_code, concession.text)
        self.assertTrue(concession.json()["receipt"]["ok"])

        self.restart_client()

        recovered = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[1]),
        )
        self.assertEqual(200, recovered.status_code, recovered.text)
        payload = recovered.json()
        self.assertEqual("complete", payload["game"]["status"])
        self.assertTrue(payload["game"]["game_over"])
        self.assertEqual("B", payload["game"]["winner"])
        self.assertFalse(payload["game"]["draw"])
        self.assertIsNone(payload["packet"]["decision"])
        self.assertEqual(0, payload["packet"]["state"]["players"]["A"]["in"])

        with CardDatabase(DB_PATH) as database:
            replay = replay_record(
                self.settings.game_root / game_id,
                database,
                verify=True,
            )
        self.assertTrue(replay["ok"])

        for index, token in enumerate(tokens[:2]):
            outcome = self.client.get("/api/v1/me/profile", headers=self.auth(token)).json()["lifetime"]
            self.assertEqual({"completed": 1, "wins": index, "losses": 1 - index, "draws": 0, "pending": 0,
                              "unavailable": 0, "aborted": 0, "unfinished": 0}, outcome)
        next_table = f"/api/v1/games/{game_id}/rematch"
        self.assertIsNone(self.client.get(next_table, headers=self.auth(tokens[1])).json()["room"])
        too_early = self.client.post(next_table, headers=self.auth(tokens[1]))
        self.assertEqual(409, too_early.status_code, too_early.text)
        opened = self.client.post(next_table, headers=self.auth(tokens[0]))
        self.assertEqual(200, opened.status_code, opened.text)
        room = opened.json()["room"]
        self.assertNotEqual(payload["game"]["room_id"], room["room_id"])
        self.assertIsNone(room["game_id"])
        self.assertTrue(all(not seat["ready"] for seat in room["seats"]))
        self.assertEqual(room["room_id"], self.client.get(next_table, headers=self.auth(tokens[1])).json()["room"]["room_id"])
        for token in tokens[:2]:
            reused = self.client.post(next_table, headers=self.auth(token))
            self.assertEqual(room["room_id"], reused.json()["room"]["room_id"])

        own = self.client.get("/api/v1/me/decks", headers=self.auth(tokens[0])).json()["decks"]
        opposing = self.client.get("/api/v1/me/decks", headers=self.auth(tokens[1])).json()["decks"]
        self.assertTrue(own)
        self.assertTrue(opposing)
        self.assertTrue({deck["id"] for deck in own}.isdisjoint(deck["id"] for deck in opposing))
        private = self.client.get(
            f"/api/v1/me/decks/{opposing[0]['id']}", headers=self.auth(tokens[0]),
        )
        self.assertEqual(404, private.status_code, private.text)

        room_id = room["room_id"]
        unready = self.client.delete(f"/api/v1/rooms/{room_id}/deck", headers=self.auth(tokens[0]))
        self.assertEqual(200, unready.status_code, unready.text)
        reused = self.client.put(
            f"/api/v1/rooms/{room_id}/deck", headers=self.auth(tokens[0]),
            json={"name": "Rematch list", "saved_deck_id": own[0]["id"]},
        )
        self.assertEqual(200, reused.status_code, reused.text)

        removed = self.client.delete(f"/api/v1/rooms/{room_id}/seats/B", headers=self.auth(tokens[0]))
        self.assertEqual(200, removed.status_code, removed.text)
        newcomer, _ = self.guest("Next table guest")
        joined = self.client.post(
            "/api/v1/rooms/join", headers=self.auth(newcomer),
            json={"invite_code": opened.json()["invite_code"], "seat": "B"},
        )
        self.assertEqual(200, joined.status_code, joined.text)
        historical = self.client.get(f"/api/v1/games/{game_id}/state", headers=self.auth(tokens[1]))
        self.assertEqual(200, historical.status_code, historical.text)
        inaccessible = self.client.get(f"/api/v1/games/{game_id}/state", headers=self.auth(newcomer))
        self.assertEqual(403, inaccessible.status_code, inaccessible.text)

    def test_match_scoped_administration_and_session_revocation(self):
        from dataclasses import replace
        from datetime import datetime, timedelta, timezone

        from quorune.deck import DeckDefinition
        from server.store import token_hash

        administrator = self.client.post("/api/v1/guests", json={"display_name": "Red October"}).json()
        admin_id = administrator["guest"]["guest_id"]
        admin_token = administrator["access_token"]
        ordinary = self.client.post("/api/v1/guests", json={"display_name": "Match moderator"}).json()
        moderator_id = ordinary["guest"]["guest_id"]
        moderator = self.auth(ordinary["access_token"])
        game_id, tokens, _ = self.create_ready_game(player_count=2)
        match = f"/api/v1/games/{game_id}"
        self.settings = replace(self.settings, system_account_operator=admin_id)
        self.restart_client()
        store = self.client.app.state.runtime.store
        admin = self.auth(admin_token)
        self.assertEqual(403, self.client.get("/api/v1/admin", headers=admin).status_code)
        with store._connection(write=True) as connection:
            connection.execute("INSERT INTO guest_discord_identities VALUES (?, ?)", ("123456789012345678", admin_id))
            expires = datetime.now(timezone.utc) + timedelta(days=1)
            connection.execute("INSERT INTO guest_extra_sessions VALUES (?, ?, ?)",
                               (token_hash(admin_token), admin_id, expires.isoformat()))

        base = "/api/v1/admin"
        response = self.client.put(base + "/roles/new", headers=admin, json={
            "name": "Match moderation", "permissions": ["match.pause", "match.abandon", "deck.codex_review"],
        })
        self.assertEqual(200, response.status_code, response.text)
        grant = {"guest_id": moderator_id, "role_id": response.json()["role_id"], "game_id": game_id, "enabled": True}
        self.assertEqual(403, self.client.post(match + "/stop", headers=moderator, json={"reason": "Pause"}).status_code)
        self.assertEqual(200, self.client.put(base + "/grants", headers=admin, json=grant).status_code)
        basic = {"player.pause", "player.resume", "player.rewind"}
        self.assertEqual(basic, set(self.client.get("/api/v1/me/permissions", headers=moderator).json()["permissions"]))
        self.assertEqual(basic | {"match.abandon", "match.pause"}, set(self.client.get(
            "/api/v1/me/permissions", headers=moderator, params={"game_id": game_id},
        ).json()["permissions"]))
        self.assertEqual(403, self.client.get(base + "/matches/another-match", headers=moderator).status_code)
        self.assertEqual([{"game_id": game_id, "status": "active"}], self.client.get(
            base + "/matches", headers=moderator,
        ).json()["games"])
        paused = self.client.post(match + "/stop", headers=moderator, json={"reason": "Pause"})
        self.assertEqual({"game": {"game_id": game_id, "status": "paused"}}, paused.json())
        self.assertEqual(403, self.client.get(match + "/state?full=true", headers=moderator).status_code)
        self.assertEqual(200, self.client.put(base + "/grants", headers=admin, json={**grant, "enabled": False}).status_code)
        self.assertEqual(403, self.client.post(match + "/abandon", headers=moderator).status_code)
        self.assertEqual(200, self.client.put(base + "/grants", headers=admin, json=grant).status_code)
        abandoned = self.client.post(match + "/abandon", headers=moderator)
        self.assertEqual({"game": {"game_id": game_id, "status": "aborted"}}, abandoned.json())
        self.assertEqual(409, self.client.post(match + "/resume", headers=self.auth(tokens[0]), json={}).status_code)
        manifest = json.loads((self.settings.game_root / game_id / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual("aborted", manifest["status"])
        self.assertFalse(manifest.get("winner"))
        history = self.client.get("/api/v1/me/profile?availability=summary", headers=self.auth(tokens[0])).json()
        self.assertEqual(("aborted", None), (history["games"][0]["status"], history["games"][0]["outcome"]))
        self.assertEqual([0, 0, 0], [history["lifetime"][key] for key in ("wins", "losses", "draws")])
        table = self.client.get(match + "/state?full=true", headers=self.auth(tokens[1])).json()
        self.assertIsNone(table["packet"]["decision"])

        private_room, _ = store.create_room(moderator_id, seed=2)
        own_deck = DeckDefinition("Private notes", [], [], source="operator-private")
        saved = store.save_deck(moderator_id, private_room["room_id"], own_deck, fingerprint="private-test", preflight={})
        store.saved_deck_primer(moderator_id, saved["deck_id"], {"markdown": "Private plan", "visibility": "private"})
        artwork_path = self.settings.database.with_name("deck-artwork.sqlite3")
        with closing(sqlite3.connect(artwork_path)) as artwork:
            with artwork:
                artwork.execute("INSERT INTO art_profiles (owner,deck,digest,theme) VALUES (?, ?, ?, ?)",
                                (moderator_id, saved["deck_id"], "a" * 64, "Private paint notes"))

        self.assertEqual(200, self.client.post(base + f"/accounts/{moderator_id}/revoke-sessions", headers=admin).status_code)
        self.assertEqual(401, self.client.get("/api/v1/me/permissions", headers=moderator).status_code)
        erased = self.client.post(base + f"/accounts/{moderator_id}/delete", headers=admin)
        self.assertEqual(200, erased.status_code, erased.text)
        with store._connection() as connection:
            account = connection.execute("SELECT display_name, revoked_at FROM guest_sessions WHERE guest_id = ?",
                                         (moderator_id,)).fetchone()
            self.assertEqual("Deleted player", account["display_name"])
            self.assertIsNotNone(account["revoked_at"])
            self.assertIsNone(connection.execute("SELECT 1 FROM access_grants WHERE guest_id = ?", (moderator_id,)).fetchone())
            self.assertIsNone(connection.execute("SELECT 1 FROM decks WHERE deck_id = ?", (saved["deck_id"],)).fetchone())
            self.assertIsNone(connection.execute("SELECT 1 FROM deck_primers WHERE deck_id = ?", (saved["deck_id"],)).fetchone())
            lobby = connection.execute("SELECT status FROM rooms WHERE room_id = ?", (private_room["room_id"],)).fetchone()
            self.assertEqual("closed", lobby["status"])
        with closing(sqlite3.connect(artwork_path)) as artwork:
            self.assertIsNone(artwork.execute("SELECT 1 FROM art_profiles WHERE owner = ?", (moderator_id,)).fetchone())

        host_id = self.client.get("/api/v1/me", headers=self.auth(tokens[0])).json()["guest"]["guest_id"]
        self.assertEqual(200, self.client.post(base + f"/accounts/{host_id}/delete", headers=admin).status_code)
        self.restart_client()
        historical = self.client.get(match + "/state?full=true", headers=self.auth(tokens[1]))
        self.assertEqual(200, historical.status_code, historical.text)
        self.assertEqual("aborted", historical.json()["game"]["status"])
        self.assertIsNone(historical.json()["packet"]["decision"])
        room_id = historical.json()["game"]["room_id"]
        roster = self.client.get("/api/v1/rooms/" + room_id, headers=self.auth(tokens[1])).json()["room"]
        former_host = next(seat for seat in roster["seats"] if seat["display_name"] == "Deleted player")
        self.assertIsNone(former_host["guest_id"])
        self.assertIsNone(former_host["deck"])
        self.assertEqual("", roster["owner_guest_id"])

    def test_basic_role_is_implicit_bounded_and_survives_legacy_role_migration(self):
        from server.permissions import effective_permissions

        store = self.client.app.state.runtime.store
        admin, player = (self.guest(name)[0] for name in ("Manager", "Player"))
        manager, guest = (store.authenticate(token)["guest_id"] for token in (admin, player))
        basic = ["player.pause", "player.resume", "player.rewind"]
        legacy = "b" * 32
        with store._connection(write=True) as db:
            db.execute("DROP TABLE basic_role")
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", (legacy, "Basic", '["admin.manage_roles"]'))
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,?)", (manager, legacy))
        self.restart_client()
        admin_headers, user_headers = self.auth(admin), self.auth(player)
        directory = "/api/v1/admin"
        path = directory + "/roles/basic"
        self.assertEqual({"permissions": basic, "has_match_roles": False},
                         self.client.get("/api/v1/me/permissions", headers=user_headers).json())
        self.assertEqual(403, self.client.get(directory, headers=user_headers).status_code)
        self.assertEqual(403, self.client.get(directory + "/matches", headers=user_headers).status_code)
        roles = self.client.get(directory, headers=admin_headers).json()["roles"]
        self.assertEqual(["basic", legacy], [role["role_id"] for role in roles])
        self.assertTrue(roles[0]["implicit"])
        self.assertEqual(["admin.manage_roles"], roles[1]["permissions"])
        for name, keys in [("Renamed", basic), ("Basic", ["admin.manage_roles"]), ("Basic", ["match.resume"])]:
            denied = self.client.put(path, headers=admin_headers, json={"name": name, "permissions": keys})
            self.assertEqual(422, denied.status_code, denied.text)
        self.assertEqual(403, self.client.delete(path, headers=admin_headers).status_code)
        self.assertEqual(422, self.client.put(directory + "/grants", headers=admin_headers, json={
            "guest_id": guest, "role_id": "basic", "enabled": True,
        }).status_code)
        change = {"name": "Basic", "permissions": []}
        self.assertEqual(403, self.client.put(path, headers=user_headers, json=change).status_code)
        self.assertEqual(200, self.client.put(path, headers=admin_headers, json=change).status_code)
        self.restart_client()
        self.assertEqual([], self.client.get("/api/v1/me/permissions", headers=user_headers).json()["permissions"])
        with self.client.app.state.runtime.store._connection() as db:
            self.assertEqual({"admin.manage_roles"}, effective_permissions(db, store, manager))
            self.assertEqual(1, db.execute("SELECT count(*) FROM access_grants").fetchone()[0])

    def test_basic_match_permissions_are_independent_and_seat_scoped(self):
        game_id, tokens, room = self.create_ready_game(player_count=2)
        base = "/api/v1/games/" + game_id
        store = self.client.app.state.runtime.store
        player = store.authenticate(tokens[1])["guest_id"]
        seat, host = self.auth(tokens[1]), self.auth(tokens[0])

        def revoke_during_lookup(*args, **kwargs):
            with store._connection(write=True) as db:
                db.execute("UPDATE basic_role SET permissions_json='[]'")
            return []

        with patch.object(self.client.app.state.runtime.rewinds, "targets", side_effect=revoke_during_lookup):
            self.assertEqual(403, self.client.get(base + "/rewind", headers=seat).status_code)
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?,?,?)", ("pause", "Pause", '["player.pause"]'))
            db.execute("INSERT INTO access_grants VALUES (?,?,?)", (player, "pause", game_id))
        self.assertEqual(403, self.client.post(base + "/stop", headers=host, json={}).status_code)
        self.assertEqual(403, self.client.get(base + "/rewind", headers=seat).status_code)
        self.assertEqual(403, self.client.post(base + "/rewind", headers=seat, json={
            "revision": 0, "command": 0,
        }).status_code)
        self.assertEqual(403, self.client.get("/api/v1/admin/matches", headers=seat).status_code)
        self.assertEqual(403, self.client.post(base + "/abandon", headers=seat).status_code)
        self.assertTrue(self.client.get(base, headers=seat).json()["game"]["can_stop"])
        paused = self.client.post(base + "/stop", headers=seat, json={})
        self.assertEqual(200, paused.status_code, paused.text)
        self.assertFalse(paused.json()["game"]["can_resume"])
        self.assertEqual(403, self.client.post(base + "/resume", headers=seat, json={}).status_code)
        with store._connection(write=True) as db:
            db.execute("""UPDATE basic_role SET permissions_json='["player.resume","player.rewind"]'""")
            db.execute("UPDATE room_guest_admission SET decision='ban' WHERE room_id=? AND guest_id=?", (room, player))
        self.assertEqual(403, self.client.post(base + "/resume", headers=seat, json={}).status_code)
        self.assertEqual(403, self.client.get(base + "/rewind", headers=seat).status_code)
        self.assertEqual(200, self.client.post(base + "/resume", headers=host, json={}).status_code)

    def test_owner_stop_resume_inspection_and_restart_are_durable(self):
        game_id, tokens, _ = self.create_ready_game()
        owner_inspection = self.client.get(
            f"/api/v1/games/{game_id}", headers=self.auth(tokens[0])
        )
        self.assertEqual(200, owner_inspection.status_code, owner_inspection.text)
        owner_game = owner_inspection.json()["game"]
        self.assertEqual("active", owner_game["status"])
        self.assertTrue(owner_game["owner"])
        self.assertTrue(owner_game["can_stop"])
        self.assertNotIn("record_path", owner_game)
        self.assertNotIn("hand", json.dumps(owner_game).casefold())

        member_inspection = self.client.get(
            f"/api/v1/games/{game_id}", headers=self.auth(tokens[1])
        )
        self.assertEqual(200, member_inspection.status_code)
        self.assertFalse(member_inspection.json()["game"]["owner"])
        self.assertTrue(member_inspection.json()["game"]["can_stop"])

        member_stop = self.client.post(
            f"/api/v1/games/{game_id}/stop",
            headers=self.auth(tokens[1]),
            json={"reason": "Seat B needs a break"},
        )
        self.assertEqual(200, member_stop.status_code, member_stop.text)
        self.assertTrue(member_stop.json()["game"]["can_resume"])
        self.assertEqual(200, self.client.post(
            f"/api/v1/games/{game_id}/resume", headers=self.auth(tokens[1]), json={},
        ).status_code)

        packet_response = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[0]),
        )
        self.assertEqual(200, packet_response.status_code)
        packet = packet_response.json()["packet"]
        paused_envelope = {
            "protocol_version": "3.0",
            "game_id": game_id,
            "command_id": "paused-A-0001",
            "decision_id": packet["decision"]["id"],
            "action_id": "keep",
            "capability": packet["decision"]["cap"],
            "expected_view_revision": packet["view_revision"],
            "choices": {},
        }
        stopped = self.client.post(
            f"/api/v1/games/{game_id}/stop",
            headers=self.auth(tokens[0]),
            json={"reason": "Table break"},
        )
        self.assertEqual(200, stopped.status_code, stopped.text)
        stopped_game = stopped.json()["game"]
        self.assertEqual("paused", stopped_game["status"])
        self.assertTrue(stopped_game["can_resume"])
        self.assertEqual("Table break", stopped_game["pause_reason"]["label"])
        self.assertEqual(
            {"kind", "label"}, set(stopped_game["pause_reason"])
        )
        repeated_stop = self.client.post(
            f"/api/v1/games/{game_id}/stop",
            headers=self.auth(tokens[0]),
            json={"reason": "A retry must not replace the first reason"},
        )
        self.assertEqual(200, repeated_stop.status_code, repeated_stop.text)
        self.assertEqual(
            "Table break",
            repeated_stop.json()["game"]["pause_reason"]["label"],
        )

        rejected = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(tokens[0]),
            json=paused_envelope,
        )
        self.assertEqual(200, rejected.status_code, rejected.text)
        self.assertFalse(rejected.json()["receipt"]["ok"])
        self.assertEqual("game_paused", rejected.json()["receipt"]["code"])
        manifest_path = self.settings.game_root / game_id / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual("paused", manifest["status"])
        self.assertEqual("administrative_stop", manifest["pause_reason"]["kind"])

        # Simulate a crash after the Game Record commit but before the
        # denormalized SQLite status update. The record remains authoritative.
        connection = sqlite3.connect(self.settings.database)
        try:
            connection.execute(
                "UPDATE games SET status = 'active' WHERE game_id = ?",
                (game_id,),
            )
            connection.commit()
        finally:
            connection.close()

        self.restart_client()
        recovered = self.client.get(
            f"/api/v1/games/{game_id}", headers=self.auth(tokens[1])
        )
        self.assertEqual(200, recovered.status_code, recovered.text)
        self.assertEqual("paused", recovered.json()["game"]["status"])
        connection = sqlite3.connect(self.settings.database)
        try:
            status = connection.execute(
                "SELECT status FROM games WHERE game_id = ?", (game_id,)
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual("paused", status)
        self.assertTrue(recovered.json()["game"]["can_resume"])
        outsider_token, _ = self.guest("Unrelated visitor")
        forbidden_resume = self.client.post(
            f"/api/v1/games/{game_id}/resume",
            headers=self.auth(outsider_token),
            json={},
        )
        self.assertEqual(403, forbidden_resume.status_code, forbidden_resume.text)

        resumed = self.client.post(
            f"/api/v1/games/{game_id}/resume",
            headers=self.auth(tokens[1]),
            json={},
        )
        self.assertEqual(200, resumed.status_code, resumed.text)
        self.assertEqual("active", resumed.json()["game"]["status"])
        self.assertFalse(resumed.json()["game"]["can_resume"])
        repeated_resume = self.client.post(
            f"/api/v1/games/{game_id}/resume",
            headers=self.auth(tokens[0]),
            json={},
        )
        self.assertEqual(200, repeated_resume.status_code, repeated_resume.text)
        self.assertEqual("active", repeated_resume.json()["game"]["status"])
        malformed_resume = self.client.post(
            f"/api/v1/games/{game_id}/resume",
            headers=self.auth(tokens[0]),
            json={"seat": "B"},
        )
        self.assertEqual(422, malformed_resume.status_code)

        replayed_rejection = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(tokens[0]),
            json=paused_envelope,
        )
        self.assertEqual(200, replayed_rejection.status_code)
        self.assertEqual(
            "game_paused", replayed_rejection.json()["receipt"]["code"]
        )
        self.assertTrue(replayed_rejection.json()["receipt"]["replayed"])

        fresh = self.client.get(
            f"/api/v1/games/{game_id}/state?full=true",
            headers=self.auth(tokens[0]),
        ).json()["packet"]
        accepted = self.client.post(
            f"/api/v1/games/{game_id}/commands",
            headers=self.auth(tokens[0]),
            json={
                "protocol_version": "3.0",
                "game_id": game_id,
                "command_id": "resumed-A-0002",
                "decision_id": fresh["decision"]["id"],
                "action_id": "keep",
                "capability": fresh["decision"]["cap"],
                "expected_view_revision": fresh["view_revision"],
                "choices": {},
            },
        )
        self.assertEqual(200, accepted.status_code, accepted.text)
        self.assertTrue(accepted.json()["receipt"]["ok"])

        database = CardDatabase(DB_PATH)
        try:
            replay = replay_record(
                self.settings.game_root / game_id,
                database,
                verify=True,
            )
        finally:
            database.close()
        self.assertTrue(replay["ok"])


class ReplayClipAdmissionTests(unittest.TestCase):
    def test_busy_replay_slot_preserves_authorization_and_allows_retry(self):
        import asyncio
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace
        from unittest.mock import Mock

        from fastapi import FastAPI, Header
        from server.replay_clip_routes import register_replay_clip_routes
        from server.request_auth import _csrf, _guest, _runtime
        from server.store import StoreForbidden

        def membership(_game_id, guest_id):
            if guest_id == "outsider":
                raise StoreForbidden("Fixture guest is outside the room")
            return {
                "status": "complete", "visibility": "public", "spectator": guest_id == "watcher",
                "seat": {"first": "A", "second": "B"}.get(guest_id),
            }

        def preview(_game_id, guest_id, _body, frames):
            return {"requester": guest_id, "seat": frames["requester_frames"][0]["seat"]}

        def guest(x_fixture_guest: str = Header()):
            return {"guest_id": x_fixture_guest}

        entered = Event()
        release = Event()

        def render(_directory, _cards, *, private_seat, first_command, last_command, rules_cache=None):
            entered.set()
            if not release.wait(6):
                raise TimeoutError("Replay fixture renderer was not released")
            self.assertEqual((0, 0), (first_command, last_command))
            self.assertIs(rules_cache, runtime.records.rules_cache)
            return {"requester_frames": [{"seat": private_seat}], "share_frames": []}

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            catalog = root / "fixture.sqlite3"
            with closing(sqlite3.connect(catalog)):
                pass
            runtime = SimpleNamespace(
                store=SimpleNamespace(
                    game_summary=Mock(side_effect=membership),
                    new_replay_clip=Mock(side_effect=preview),
                    _connection=ServerStore(root / "replay-index.sqlite3")._connection,
                ),
                records=SimpleNamespace(game_directory=Mock(return_value=root), rules_cache=object()),
                replay_clip_lock=asyncio.Lock(),
                _database_for_game=Mock(return_value=SimpleNamespace(path=catalog)),
            )
            app = FastAPI()
            register_replay_clip_routes(app)
            app.dependency_overrides[_guest] = guest
            app.dependency_overrides[_csrf] = lambda: None
            app.dependency_overrides[_runtime] = lambda: runtime

            with (
                TestClient(app) as client,
                ThreadPoolExecutor(max_workers=1) as pool,
                patch("server.replay_clip_routes.project_replay_clip", side_effect=render) as projector,
            ):
                def request(guest_id, audience="self"):
                    return client.post(
                        "/api/v1/games/fixture/replay-clips",
                        headers={"X-Fixture-Guest": guest_id},
                        json={"first_command": 0, "last_command": 0, "consent": True, "audience": audience},
                    )

                first = pool.submit(request, "first")
                try:
                    if not entered.wait(6):
                        response = first.result(timeout=1)
                        self.fail(f"Fixture render did not start: {response.status_code} {response.text}")
                    self.assertEqual(403, request("outsider").status_code)
                    self.assertEqual(403, request("watcher", "table").status_code)
                    busy = request("second")
                    self.assertEqual(503, busy.status_code, busy.text)
                    self.assertEqual("no-store", busy.headers["Cache-Control"])
                    projector.assert_called_once()
                    runtime._database_for_game.assert_called_once()
                    runtime.records.game_directory.assert_called_once()
                    runtime.store.new_replay_clip.assert_not_called()
                finally:
                    release.set()

                result = first.result(timeout=8)
                self.assertEqual(201, result.status_code, result.text)
                self.assertEqual({"requester": "first", "seat": "A"}, result.json())
                retry = request("second")
                self.assertEqual(201, retry.status_code, retry.text)
                self.assertEqual({"requester": "second", "seat": "B"}, retry.json())
                self.assertEqual(2, projector.call_count)


class WindowsOcrOutputTests(unittest.TestCase):
    def test_ocr_child_output_limit_deadline_reap_and_recovery(self):
        import os
        import subprocess
        import sys

        from server import deck_artwork_media as media

        if os.name != "nt":
            self.skipTest("Windows OCR worker process")
        payload = {"width": 32, "height": 32, "lines": [{"text": "café", "x": 0, "y": 0}]}
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        child_program = '''
import os, sys, time
data = bytes.fromhex(sys.argv[1])
size, mode = int(sys.argv[2]), sys.argv[3]
if mode != "read-wait":
    sys.stdout.buffer.write(data + b" " * (size - len(data)))
    sys.stdout.flush()
if mode == "exit-wait":
    os.close(sys.stdout.fileno())
    with open(sys.argv[4], "w", encoding="ascii") as marker:
        marker.write("closed")
if mode != "exit":
    time.sleep(5)
'''
        executable = str(Path(sys.base_prefix) / "python.exe")
        environment = {key: os.environ[key] for key in ("SystemRoot", "TEMP", "TMP") if key in os.environ}
        children = []
        real_popen = subprocess.Popen

        def track(*args, **kwargs):
            child = real_popen(*args, **kwargs)
            children.append(child)
            return child

        with tempfile.TemporaryDirectory() as temporary, patch.object(media.subprocess, "Popen", side_effect=track):
            marker_path = Path(temporary) / "closed-stdout"

            def read(size, mode="exit"):
                return media._read_bounded_ocr_output(
                    [executable, "-I", "-B", "-c", child_program, encoded.hex(), str(size), mode, str(marker_path)],
                    environment,
                    Path(temporary),
                )

            limit = media._OCR_MAX_OUTPUT
            exact = read(limit)
            self.assertEqual(limit, len(exact))
            self.assertEqual(payload, json.loads(exact))
            with self.assertRaisesRegex(ValueError, "Invalid OCR result size"):
                read(limit + 1, "overflow")
            with patch.object(media, "_OCR_TIMEOUT_SECONDS", 1.5):
                for phase in ("read-wait", "exit-wait"):
                    with self.subTest(phase=phase), self.assertRaises(subprocess.TimeoutExpired):
                        read(len(encoded), phase)
            self.assertEqual("closed", marker_path.read_text(encoding="ascii"))
            self.assertEqual(encoded, read(len(encoded)))
            self.assertEqual(5, len(children))
            self.assertEqual(0, children[0].returncode)
            self.assertEqual(0, children[-1].returncode)
            for child in children[1:-1]:
                self.assertNotIn(child.returncode, (None, 0))
            self.assertTrue(all(child.stdout.closed for child in children))


if __name__ == "__main__":
    unittest.main()
