from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quorune import DirectoryGamePersistence
from quorune.record import ENGINE_VERSION
from quorune.record_checkpoint import RECORD_SCHEMA_VERSION
from quorune.record_trust import RecordRulesMismatch
from server.community_routes import register_community_routes
from server.replay_chapters import replay_chapters
from server.replay_clip_routes import register_replay_clip_routes
from server.replay_playlist_routes import register_replay_playlist_routes
from server.replay_playlists import initialize_replay_playlists
from server.request_auth import CSRF_COOKIE_NAME, PrivateResponseHeaders
from server.spectator_delay import _record_terminal_release, configure_spectator_delay
from server.store import ServerStore, StoreForbidden, utc_now


_GAME = "a" * 32


def _event(event_id, code, *, turn=1, seat="A", visibility=None, **details):
    return {"id": event_id, "code": code, "turn": turn, "active_player": seat,
            "visibility": [] if visibility is None else visibility, "details": details}


class ReplayChapterTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "games"
        self.directory = self.root / _GAME
        self.directory.mkdir(parents=True)
        self.manifest = {
            "game_id": _GAME, "status": "complete", "engine_version": ENGINE_VERSION,
            "schema_version": RECORD_SCHEMA_VERSION, "turn_order": ["A", "B"], "replay": {"mode": "command_replay"},
        }

    def record(self, commands, events):
        (self.directory / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        for filename, rows in (("commands.jsonl", commands), ("events.jsonl", events)):
            (self.directory / filename).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def test_chapters_bind_to_recorded_commands_and_filter_hidden_events(self):
        groups = ([1, 2, 3], [4, 5], [6], [7, 8, 9])
        self.record(
            [{"client_receipt": {"event_ids": group}} for group in groups],
            [
                _event(1, "turn.begin", visibility=["A", "B"]),
                _event(2, "stack.cast", stack="S1", label="Raw hidden detail"),
                _event(3, "stack.activate", visibility=["B"], stack="hidden"),
                _event(4, "stack.resolve", stack="S1"),
                _event(5, "turn.begin", visibility=["A"], turn=99),
                _event(6, "turn.begin", turn=2, seat="B"),
                _event(7, "stack.copy", visibility=["spectator"], copy_stack="copy"),
                _event(8, "stack.counter", stack="copy"),
                _event(9, "turn.begin", visibility=["spectator", 7], turn=100),
            ],
        )
        chapters = replay_chapters(self.directory, _GAME, [
            {"id": "d" * 32, "game_id": _GAME, "command_count": 1, "label": "My private keep"},
            {"id": "e" * 32, "game_id": "another", "command_count": 1, "label": "Other game"},
        ])
        bounds = {c["id"]: (c["first_command"], c["last_command"]) for c in chapters}
        self.assertEqual({
            "turn-1": (1, 2), "stack-2": (1, 2), "turn-6": (3, 4), "stack-7": (4, 4),
            "bookmark-" + "d" * 32: (1, 2),
        }, bounds)
        self.assertNotIn("Raw hidden detail", json.dumps(chapters))
        self.assertNotIn("S1", json.dumps(chapters))

    def test_warm_chapters_recheck_journal_bytes_and_scope_private_bookmarks(self):
        commands = [{"client_receipt": {"event_ids": [1]}}]
        self.record(commands, [_event(1, "turn.begin", visibility=["A", "B"])])
        private = [{"id": "first-viewer", "game_id": _GAME, "command_count": 1, "label": "Private"}]
        personal = replay_chapters(self.directory, _GAME, private)
        self.assertEqual({"turn-1", "bookmark-first-viewer"}, {row["id"] for row in personal})
        with patch("server.replay_chapters._command_events", side_effect=AssertionError("Cache missed")):
            public = replay_chapters(self.directory, _GAME, ())
        self.assertEqual(["turn-1"], [row["id"] for row in public])
        public[0]["label"] = "Changed by caller"
        self.assertEqual("Turn 1 · Seat A", replay_chapters(self.directory, _GAME, ())[0]["label"])

        # The rewritten event has the same byte length, but Seat B has lost visibility.
        self.record(commands, [_event(1, "turn.begin", visibility=["A", "A"])])
        self.assertEqual([], replay_chapters(self.directory, _GAME, ()))


    def test_turns_use_a_bounded_clip_and_reject_incompatible_record(self):
        self.record(
            [{"client_receipt": {"event_ids": [index]}} for index in range(1, 30)],
            [_event(1, "turn.begin"), _event(29, "turn.begin", turn=2, seat="B")],
        )
        first, second = replay_chapters(self.directory, _GAME, ())
        self.assertEqual((1, 12), (first["first_command"], first["last_command"]))
        self.assertEqual((29, 29), (second["first_command"], second["last_command"]))
        self.manifest["engine_version"] = "different-engine"
        self.record([], [])
        with self.assertRaises(RecordRulesMismatch):
            replay_chapters(self.directory, _GAME, ())

    def test_chapters_recheck_runtime_trust_before_returning_saved_ranges(self):
        self.manifest["runtime_trust"] = {"schema_version": 2, "fingerprint": "current"}
        self.record([{"client_receipt": {"event_ids": [1]}}], [_event(1, "turn.begin")])
        with patch("server.community_games._GAME_OPEN_TRUST.get", side_effect=[
            self.manifest["runtime_trust"], {"schema_version": 2, "fingerprint": "changed"},
        ]):
            self.assertEqual("turn-1", replay_chapters(self.directory, _GAME, ())[0]["id"])
            with self.assertRaises(RecordRulesMismatch):
                replay_chapters(self.directory, _GAME, ())

    def test_route_authorizes_before_record_read_and_scopes_bookmark_lookup(self):
        self.record([{"client_receipt": {"event_ids": [1]}}], [_event(1, "turn.begin")])
        store = ServerStore(self.root.parent / "server-index.sqlite3")
        owner, credential = store.create_guest("Saved table owner")
        _, outsider = store.create_guest("Saved table owner")
        room, _ = store.create_room(owner["guest_id"], seed=7, player_count=2, visibility="invite")
        now = utc_now()
        with store._connection(write=True) as db:
            db.execute(
                "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)",
                (_GAME, room["room_id"], "complete", str(self.directory), 1, now, now),
            )
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, records=DirectoryGamePersistence(self.root))
        register_replay_clip_routes(app)
        endpoint = "/api/v1/games/" + _GAME + "/replay-chapters"
        with TestClient(app) as client, patch("server.replay_clip_routes.decision_bookmarks_for_game", return_value=[
            {"id": "1" * 32, "game_id": _GAME, "command_count": 0, "label": "A private reminder"},
        ]) as lookup:
            self.assertEqual(401, client.get(endpoint).status_code)
            self.assertEqual(403, client.get(endpoint, headers={"Authorization": "Bearer " + outsider}).status_code)
            lookup.assert_not_called()
            permitted = client.get(endpoint, headers={"Authorization": "Bearer " + credential})
            self.assertEqual(200, permitted.status_code, permitted.text)
            self.assertEqual("no-store", permitted.headers["Cache-Control"])
            self.assertEqual(["A private reminder", "Turn 1 · Seat A"],
                             [chapter["label"] for chapter in permitted.json()["chapters"]])
            lookup.assert_called_once_with(store, owner["guest_id"], _GAME)


class ReplayPlaylistTests(unittest.TestCase):
    endpoint = "/api/v1/me/replay-playlists"
    shared = "/api/v1/replay-playlists/open-shared"

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.root = base / "games"
        self.root.mkdir()
        self.store = ServerStore(base / "server.sqlite3")
        with self.store._connection(write=True) as db:
            initialize_replay_playlists(db)
        self.owner, self.author = self.account("Shared display name")
        self.reader, self.viewer = self.account("Shared display name")
        app = FastAPI()
        app.add_middleware(PrivateResponseHeaders)
        app.state.runtime = SimpleNamespace(store=self.store, records=DirectoryGamePersistence(self.root))
        register_replay_clip_routes(app)
        register_replay_playlist_routes(app)
        register_community_routes(app, self.root)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def account(self, name):
        guest, credential = self.store.create_guest(name)
        return guest["guest_id"], {"Authorization": "Bearer " + credential}

    def game(self, suffix, *, visibility="public", delay=None):
        game_id = suffix * 32
        room, _ = self.store.create_room(self.owner, seed=7, player_count=2, visibility=visibility)
        if delay is not None:
            configure_spectator_delay(self.store, room["room_id"], self.owner, delay)
        path = self.root / game_id
        path.mkdir()
        (path / "manifest.json").write_text(json.dumps({
            "game_id": game_id, "status": "complete", "engine_version": ENGINE_VERSION,
            "schema_version": RECORD_SCHEMA_VERSION, "turn_order": ["A", "B"], "replay": {"mode": "command_replay"},
        }), encoding="utf-8")
        commands = [{"client_receipt": {"event_ids": [1, 2]}}, {"client_receipt": {"event_ids": [3, 4]}}]
        events = [_event(1, "turn.begin"), _event(2, "stack.cast", stack="S1", label="Hidden record detail"),
                  _event(3, "stack.resolve", stack="S1"), _event(4, "turn.begin", turn=2, seat="B")]
        for name, rows in (("commands.jsonl", commands), ("events.jsonl", events)):
            (path / name).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        now = utc_now()
        with self.store._connection(write=True) as db:
            db.execute("INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (game_id, room["room_id"], "complete", str(path), 1, now, now))
        return game_id

    @staticmethod
    def entry(game_id, chapter_id="turn-1", note="First note"):
        return {"game_id": game_id, "chapter_id": chapter_id, "note": note}

    def create(self, entries, *, headers=None, title="Teaching notes"):
        return self.client.post(self.endpoint, headers=self.author if headers is None else headers,
                                json={"title": title, "entries": entries})

    def publish(self, draft, headers=None):
        return self.client.post(f"{self.endpoint}/{draft['id']}/share",
                                headers=self.author if headers is None else headers, json={"revision": draft["revision"]})

    def read_shared(self, token, headers=None):
        return self.client.post(self.shared, headers=self.viewer if headers is None else headers, json={"token": token})

    def join(self, game_id):
        joined = self.client.post(f"/api/v1/public/games/{game_id}/watch", headers=self.viewer)
        self.assertEqual(200, joined.status_code, joined.text)

    def test_private_drafts_and_bookmarks_do_not_publish(self):
        private = self.game("a", visibility="invite")
        self.assertEqual(401, self.client.get(self.endpoint).status_code)
        self.assertEqual(403, self.create([], headers={}).status_code)
        with patch("server.replay_playlist_routes.replay_chapters", side_effect=AssertionError):
            self.assertEqual(403, self.create([self.entry(private)], headers=self.viewer).status_code)
        response = self.create([self.entry(private)])
        self.assertEqual(201, response.status_code, response.text)
        draft = response.json()
        self.assertEqual("Turn 1 · Seat A", draft["entries"][0]["label"])
        self.assertEqual(404, self.client.get(f"{self.endpoint}/{draft['id']}", headers=self.viewer).status_code)
        self.assertEqual([], self.client.get(self.endpoint, headers=self.viewer).json()["playlists"])
        self.assertEqual(404, self.publish(draft, self.viewer).status_code)
        self.assertEqual(409, self.publish(draft).status_code)

        game = self.game("b")
        self.join(game)
        bookmark_id = "d" * 32
        with self.store._connection(write=True) as db:
            db.execute("INSERT INTO decision_bookmarks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (bookmark_id, self.owner, game, "A", "decision", 1, 1, 2, "Private reminder", utc_now()))
        bookmark = self.entry(game, "bookmark-" + bookmark_id, "Private annotation")
        result = self.create([bookmark])
        self.assertEqual(201, result.status_code, result.text)
        self.assertEqual("Private reminder", result.json()["entries"][0]["label"])
        refused = self.publish(result.json())
        self.assertEqual(409, refused.status_code)
        self.assertNotIn("Private reminder", refused.text)
        self.assertEqual(404, self.create([bookmark], headers=self.viewer).status_code)
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM decision_bookmarks WHERE id=?", (bookmark_id,))
        item = self.client.get(f"{self.endpoint}/{result.json()['id']}", headers=self.author).json()["entries"][0]
        self.assertFalse(item["available"])
        self.assertNotIn("label", item)

    def test_published_order_and_notes_require_normal_watch_and_deliberate_replacement(self):
        game = self.game("c")
        opening = self.entry(game, note="Keep <the> opening.")
        stack = self.entry(game, "stack-2", "Look at the stack.")
        result = self.create([opening, stack])
        self.assertEqual(201, result.status_code, result.text)
        draft = result.json()
        publication = self.publish(draft)
        self.assertEqual(200, publication.status_code, publication.text)
        active = publication.json()
        token = active["token"]
        self.assertEqual(403, self.read_shared(token, {}).status_code)
        anonymous = self.read_shared(token, {"Cookie": CSRF_COOKIE_NAME + "=csrf", "X-CSRF-Token": "csrf"})
        self.assertEqual(401, anonymous.status_code)
        preview = self.read_shared(token)
        self.assertEqual("no-store", preview.headers["Cache-Control"])
        self.assertEqual([{"kind": "watch", "game_id": game}], preview.json()["entries"])
        with self.assertRaises(StoreForbidden):
            self.store.game_summary(game, self.reader)

        self.join(game)
        allowed = self.read_shared(token).json()["entries"]
        self.assertEqual([opening["note"], stack["note"]], [entry["note"] for entry in allowed])
        chapter_endpoint = f"/api/v1/games/{game}/replay-chapters"
        chapters = self.client.get(chapter_endpoint, headers=self.viewer).json()["chapters"]
        self.assertEqual([opening["chapter_id"], stack["chapter_id"]], [entry["chapter_id"] for entry in allowed])
        self.assertTrue(all(entry["chapter_id"] in {row["id"] for row in chapters} for entry in allowed))
        self.assertNotIn("Hidden record detail", json.dumps(allowed))
        denied_guest, denied_headers = self.account("Banned from the public game")
        room_id = self.store.game_row(game)["room_id"]
        with self.store._connection(write=True) as db:
            db.execute("INSERT INTO room_guest_admission (room_id, guest_id, decision) VALUES (?, ?, 'ban')",
                       (room_id, denied_guest))
            self.assertNotEqual(token, db.execute("SELECT share_hash FROM replay_playlists").fetchone()[0])
        blocked = self.read_shared(token, denied_headers)
        self.assertEqual(404, blocked.status_code)
        self.assertNotIn(game, blocked.text)
        self.assertNotIn(opening["note"], blocked.text)

        target = self.endpoint + "/" + draft["id"]
        latest = {"title": "Tournament primer", "entries": [stack, {**opening, "note": "New opening note"}]}
        stale = self.client.put(target, headers=self.author, json={**latest, "revision": draft["revision"]})
        self.assertEqual(409, stale.status_code)
        updated = self.client.put(target, headers=self.author, json={**latest, "revision": active["playlist"]["revision"]})
        self.assertEqual(200, updated.status_code, updated.text)
        self.assertEqual(allowed, self.read_shared(token).json()["entries"])
        replacement = self.publish(updated.json())
        self.assertEqual(200, replacement.status_code, replacement.text)
        new_token = replacement.json()["token"]
        self.assertEqual(404, self.read_shared(token).status_code)
        new_entries = self.read_shared(new_token).json()["entries"]
        self.assertEqual(["Look at the stack.", "New opening note"], [row["note"] for row in new_entries])
        revoked = self.client.request("DELETE", target + "/share", headers=self.author,
                                      json={"revision": replacement.json()["playlist"]["revision"]})
        self.assertEqual(200, revoked.status_code, revoked.text)
        self.assertEqual(404, self.read_shared(new_token).status_code)

    def test_exact_spectator_release_and_game_revision_gate_publication(self):
        game = self.game("e", delay=60)
        draft = self.create([self.entry(game, note="Wait for the release")]).json()
        self.assertEqual(409, self.publish(draft).status_code)
        self.join(game)
        chapter_url = f"/api/v1/games/{game}/replay-chapters"
        self.assertEqual(409, self.client.get(chapter_url, headers=self.viewer).status_code)
        _record_terminal_release(self.store, game, 0)
        self.assertEqual(409, self.publish(draft).status_code)
        _record_terminal_release(self.store, game, 1)
        allowed = self.publish(draft)
        self.assertEqual(200, allowed.status_code, allowed.text)
        token = allowed.json()["token"]
        self.assertEqual("Wait for the release", self.read_shared(token).json()["entries"][0]["note"])
        self.store.update_game_state(game, 2, "complete")
        denied = self.read_shared(token)
        self.assertEqual(404, denied.status_code)
        self.assertNotIn("Wait for the release", denied.text)
        self.assertNotIn(game, denied.text)

    def test_session_revoked_while_reading_record_prevents_draft_write(self):
        game = self.game("f")

        def revoke_during_index(*args):
            self.store.revoke_session(self.author["Authorization"].removeprefix("Bearer "))
            return replay_chapters(*args)

        with patch("server.replay_playlist_routes.replay_chapters", side_effect=revoke_during_index):
            refused = self.create([self.entry(game)])
        self.assertEqual(403, refused.status_code, refused.text)
        with self.store._connection() as db:
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM replay_playlists").fetchone()[0])
