from __future__ import annotations

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quorune.persistence import initialize_sqlite
from server import profile_metrics as metrics
from server.deck_workspace import register_deck_workspace_routes
from server.store import ServerStore, token_hash


_OWNER = "guest-owner"
_OTHER = "guest-other"
_SPECTATOR = "guest-spectator"


def _literal_game(own, other=None):
    return {"A": own, "B": other or {"turns_played": 0}}


class ProfileMetricsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.record_root = self.root / "games"
        self.record_root.mkdir()
        self.database = self.root / "shared-store.sqlite3"
        initialize_sqlite(self.database)
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.executemany(
                """
                INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at)
                VALUES (?, ?, 'Private name', '2026-11-28', '2027-11-28T00:00:00+00:00')
                """,
                ((value, "hash-" + value) for value in (_OWNER, _OTHER, _SPECTATOR)),
            )

    def _service(self):
        service = metrics.ProfileMetrics(self.database, self.record_root)
        self.addAsyncCleanup(service.close)
        return service

    def _seed(self, game_id, *, revision=1, status="complete", path=None):
        root = self.record_root / game_id if path is None else path
        root.mkdir(parents=True, exist_ok=True)
        for filename in ("manifest.json", "checkpoint.json", "events.jsonl", "commands.jsonl"):
            (root / filename).write_bytes(b"synthetic stub, reducer is controlled in this test")
        room = "room-" + game_id
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute(
                """
                INSERT INTO rooms(room_id, owner_guest_id, invite_code_hash, visibility, status,
                                  seat_count, format_profile, seed, game_id, created_at, updated_at)
                VALUES (?, ?, ?, 'private', 'started', 2, 'commander_duel', 1, ?, '2026-11-28', '2026-11-28')
                """,
                (room, _OWNER, "invite-" + room, game_id),
            )
            connection.executemany(
                "INSERT INTO room_seats(room_id, seat, guest_id) VALUES (?, ?, ?)",
                ((room, "A", _OWNER), (room, "B", _OTHER)),
            )
            connection.execute(
                "INSERT INTO room_members(room_id, guest_id, spectator, joined_at) VALUES (?, ?, 1, '2026-11-28')",
                (room, _SPECTATOR),
            )
            connection.execute(
                """
                INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, '2026-11-28', '2026-11-28')
                """,
                (game_id, room, status, str(root), revision),
            )
        return root

    def _advance(self, game_id, revision, status="complete"):
        with closing(sqlite3.connect(self.database, timeout=1)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("UPDATE games SET state_revision = ?, status = ? WHERE game_id = ?",
                               (revision, status, game_id))

    def _rows(self):
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute(
                "SELECT game_id, state_revision, metrics_version, seat, xp FROM profile_game_metrics "
                "ORDER BY game_id, state_revision, seat"
            ).fetchall()

    async def _until(self, service, predicate, *, owner=_OWNER):
        async with asyncio.timeout(6):
            while True:
                activity = await asyncio.to_thread(service.activity, owner)
                if predicate(activity):
                    return activity
                await asyncio.sleep(0.01)

    async def test_startup_catch_up_counts_terminal_owner_rows_and_never_duplicates_xp(self):
        self._seed("completed-old")
        self._seed("second-complete")
        self._seed("unavailable")
        for status in ("active", "paused", "aborted"):
            self._seed(f"not-complete-{status}", status=status)
        service = self._service()
        self.assertEqual(3, service.activity(_OWNER)["pending_games"])
        self.assertEqual(0, service.activity(_SPECTATOR)["pending_games"])
        results = {
            "completed-old": _literal_game({
                "turns_played": 3, "spells_cast": 4, "damage_dealt": 9, "tokens_created": 2,
            }),
            "second-complete": _literal_game({
                "turns_played": 2, "spells_cast": 2, "tokens_created": 1,
            }),
            "unavailable": None,
        }

        def reduce(path, *, expected_game_id, expected_state_revision):
            self.assertEqual((self.record_root / expected_game_id, 1), (path, expected_state_revision))
            return results[expected_game_id]

        with patch.object(metrics, "reduce_game_metrics", side_effect=reduce) as worker:
            service.start()
            service.start()
            activity = await self._until(service, lambda row: row["pending_games"] == 0)
            self.assertEqual({"turns_played": 5, "spells_cast": 6, "tokens_created": 3}, activity["totals"])
            self.assertEqual((2, 0, 1), tuple(activity[key] for key in (
                "analyzed_games", "pending_games", "unavailable_games",
            )))
            self.assertEqual({"level": 1, "xp": 93, "level_start_xp": 0, "next_level_xp": 100},
                             activity["progression"])
            self.assertEqual(0, service.activity(_OTHER)["progression"]["xp"])
            self.assertEqual({}, service.activity(_SPECTATOR)["totals"])
            await service.close()

            restarted = self._service()
            restarted.start()
            self.assertEqual(0, await asyncio.to_thread(restarted._process_batch))
            await asyncio.to_thread(restarted.notify_completed)
            self.assertEqual(activity, restarted.activity(_OWNER))
            await restarted.close()
            self.assertEqual(set(results), {call.kwargs["expected_game_id"] for call in worker.call_args_list})
            self.assertEqual(3, worker.call_count)
        self.assertEqual(6, len(self._rows()))

    async def test_finished_spell_mana_backfill_is_idempotent_across_restart(self):
        self._seed("completed")
        service = self._service()
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute(
                """INSERT INTO profile_game_metrics(game_id, state_revision, metrics_version, seat, metrics_json, xp)
                   VALUES ('completed', 1, 1, 'A', ?, 37)""",
                ('{"turns_played":1,"spells_cast":2}',),
            )
        self.assertEqual(1, service.activity(_OWNER)["pending_games"])
        reduced = _literal_game({"turns_played": 1, "spells_cast": 2, "mana_paid_for_cast_spells": 7},
                                {"turns_played": 0, "mana_paid_for_cast_spells": 0})
        with patch.object(metrics, "reduce_game_metrics", return_value=reduced) as parser:
            service.start()
            activity = await self._until(service, lambda row: row["analyzed_games"] == 1)
            self.assertEqual(7, activity["totals"]["mana_paid_for_cast_spells"])
            self.assertEqual(37, activity["progression"]["xp"])
            self.assertEqual(0, service.activity(_OTHER)["totals"]["mana_paid_for_cast_spells"])
            self.assertEqual({}, service.activity(_SPECTATOR)["totals"])
            await service.close()

            restarted = self._service()
            restarted.start()
            self.assertEqual(0, await asyncio.to_thread(restarted._process_batch))
            self.assertEqual(activity, restarted.activity(_OWNER))
            await restarted.close()
            parser.assert_called_once()
        self.assertEqual([1, metrics.PROFILE_METRICS_VERSION, metrics.PROFILE_METRICS_VERSION],
                         sorted(row[2] for row in self._rows()))

    async def test_content_audit_replaces_same_revision_and_preserves_xp_idempotency(self):
        game = self._seed("correctable")
        service = self._service()
        first = _literal_game({"turns_played": 1, "spells_cast": 2})
        second = _literal_game({"turns_played": 2, "spells_cast": 1})
        journal = game / "events.jsonl"
        with patch.object(metrics, "reduce_game_metrics", side_effect=[first, None, second]) as parser:
            self.assertEqual(1, await asyncio.to_thread(service._process_batch))
            self.assertEqual(37, service.activity(_OWNER)["progression"]["xp"])
            await asyncio.to_thread(service._audit_batch)
            parser.assert_called_once()
            journal.write_bytes(b"changed malformed terminal journal")
            await asyncio.to_thread(service._audit_batch)
            current = service.activity(_OWNER)
            self.assertEqual((0, 1, 0), (current["analyzed_games"], current["unavailable_games"], current["progression"]["xp"]))
            journal.write_bytes(b"replaced with clean terminal content")
            await asyncio.to_thread(service._audit_batch)
            self.assertEqual(38, service.activity(_OWNER)["progression"]["xp"])
            self.assertEqual(2, len(self._rows()))
            restarted = self._service()
            self.assertEqual(0, await asyncio.to_thread(restarted._process_batch))
            await asyncio.to_thread(restarted._audit_batch)
            self.assertEqual(service.activity(_OWNER), restarted.activity(_OWNER))
            self.assertEqual(3, parser.call_count)

    def test_owned_performance_reuses_same_list_and_requires_authenticated_revision(self):
        self._seed("played")
        self._seed("unrelated-list")
        self._seed("in-progress", status="active")
        with closing(sqlite3.connect(self.database)) as db, db:
            db.executemany(
                """UPDATE guest_sessions SET token_hash=? WHERE guest_id=?""",
                [(token_hash("synthetic-owner"), _OWNER), (token_hash("synthetic-other"), _OTHER)],
            )
            db.executemany(
                """INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint,
                                      definition_json, preflight_json, created_at, library_removed_at)
                   VALUES (?, ?, 'Saved list', ?, '{}', '{}', '2026-11-28', ?)""",
                [
                    ("saved-a", _OWNER, "list-1", None), ("played-a", _OWNER, "list-1", "2026-11-29"),
                    ("edited-a", _OWNER, "list-2", None), ("other-a", _OWNER, "other", None),
                    ("saved-b", _OTHER, "list-1", None), ("removed-a", _OWNER, "list-1", "2026-11-29"),
                ],
            )
            db.executemany(
                "UPDATE room_seats SET deck_id=? WHERE room_id=? AND seat=?",
                [("played-a", "room-played", "A"), ("saved-b", "room-played", "B"),
                 ("other-a", "room-unrelated-list", "A"), ("played-a", "room-in-progress", "A")],
            )
        service = self._service()
        jobs = {job.game_id: job for job in service._jobs()}
        service._commit(jobs["played"], _literal_game({"turns_played": 2, "spells_cast": 3, "games_won": 1},
                                                     {"turns_played": 5, "spells_cast": 9, "games_won": 0}))
        service._commit(jobs["unrelated-list"], _literal_game({"turns_played": 4, "spells_cast": 7}))
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=ServerStore(self.database), profile_metrics=service)
        register_deck_workspace_routes(app, lambda _card: {})
        owner = {"Authorization": "Bearer synthetic-owner"}
        other = {"Authorization": "Bearer synthetic-other"}
        with TestClient(app) as client, patch.object(service, "_read_record", side_effect=AssertionError("request analyzed a record")):
            path = "/api/v1/me/decks/saved-a/performance"
            denied = client.get(path, headers=other)
            self.assertEqual(404, denied.status_code)
            self.assertEqual(401, client.get(path).status_code)
            response = client.get(path, headers=owner)
            self.assertEqual(200, response.status_code, response.text)
            self.assertEqual("no-store", response.headers["Cache-Control"])
            self.assertEqual({
                "totals": {"turns_played": 2, "spells_cast": 3, "games_won": 1},
                "analyzed_games": 1, "pending_games": 0, "unavailable_games": 0,
            }, response.json())
            self.assertEqual(0, client.get("/api/v1/me/decks/edited-a/performance", headers=owner).json()["analyzed_games"])
            self.assertEqual(404, client.get("/api/v1/me/decks/removed-a/performance", headers=owner).status_code)
            peer = client.get("/api/v1/me/decks/saved-b/performance", headers=other)
            self.assertEqual(9, peer.json()["totals"]["spells_cast"])

    async def test_stale_parse_never_writes_revision_superseded_during_worker_io(self):
        self._seed("race")
        service = self._service()
        entered = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()
        event_loop_thread = threading.get_ident()

        def reduce(_path, *, expected_game_id, expected_state_revision):
            self.assertNotEqual(event_loop_thread, threading.get_ident())
            if expected_state_revision == 1:
                loop.call_soon_threadsafe(entered.set)
                self.assertTrue(release.wait(5))
                return _literal_game({"turns_played": 400, "spells_cast": 400})
            self.assertEqual(("race", 2), (expected_game_id, expected_state_revision))
            return _literal_game({"turns_played": 1, "spells_cast": 1})

        with patch.object(metrics, "reduce_game_metrics", side_effect=reduce) as parser:
            service.start()
            try:
                await asyncio.wait_for(entered.wait(), 4)
                await asyncio.to_thread(self._advance, "race", 2)
                queued = await asyncio.to_thread(service.activity, _OWNER)
                self.assertEqual(1, queued["pending_games"])
                self.assertEqual(0, queued["progression"]["xp"])
                await asyncio.to_thread(service.notify_completed)
            finally:
                release.set()
            activity = await self._until(service, lambda row: row["analyzed_games"] == 1)
            self.assertEqual(35, activity["progression"]["xp"])
            self.assertEqual({"turns_played": 1, "spells_cast": 1}, activity["totals"])
            await service.close()
            self.assertEqual(2, parser.call_count)
        self.assertEqual({2}, {row[1] for row in self._rows()})

    async def test_completed_notify_does_no_io_without_a_worker_and_path_rejects_foreign_files(self):
        self._seed("outside", path=self.root / "outside")
        self._seed("wrong-name", path=self.record_root / "other-game")
        service = self._service()
        with patch.object(service, "_connection", side_effect=AssertionError("notify touched database")):
            await asyncio.to_thread(service.notify_completed)
        with patch.object(metrics, "reduce_game_metrics") as parser:
            service.start()
            activity = await self._until(service, lambda row: row["pending_games"] == 0)
            self.assertEqual(2, activity["unavailable_games"])
            self.assertEqual(0, activity["progression"]["xp"])
            parser.assert_not_called()
            await service.close()

    async def test_exact_revision_visibility_and_duplicate_writers(self):
        self._seed("same")
        first, second = self._service(), self._service()
        job, = first._jobs()
        result = _literal_game({"turns_played": 10, "spells_cast": 10, "damage_dealt": 30, "tokens_created": 20})
        await asyncio.gather(
            asyncio.to_thread(first._commit, job, result),
            asyncio.to_thread(second._commit, job, result),
        )
        await asyncio.to_thread(second._commit, job, None)
        self.assertEqual(100, first.activity(_OWNER)["progression"]["xp"])
        self.assertEqual(2, len(self._rows()))
        await asyncio.to_thread(self._advance, "same", 2)
        self.assertEqual(1, first.activity(_OWNER)["pending_games"])
        self.assertEqual(0, first.activity(_OWNER)["progression"]["xp"])
        await asyncio.to_thread(second._commit, job, result)
        self.assertEqual({1}, {row[1] for row in self._rows()})

    async def test_only_complete_newly_notified_matches_run_after_startup(self):
        self._seed("active-first", status="active")
        service = self._service()
        mocked = Mock(return_value=_literal_game({"turns_played": 1}))
        with patch.object(metrics, "reduce_game_metrics", mocked):
            service.start()
            await asyncio.to_thread(self._advance, "active-first", 4)
            await asyncio.to_thread(service.notify_completed)
            activity = await self._until(service, lambda row: row["analyzed_games"] == 1)
            self.assertEqual(33, activity["progression"]["xp"])
            await service.close()
            mocked.assert_called_once_with(self.record_root / "active-first",
                                           expected_game_id="active-first", expected_state_revision=4)

    def test_xp_thresholds_and_nonparticipant(self):
        self.assertEqual(0, metrics._game_xp({"turns_played": 0, "spells_cast": 100}))
        for xp, level, start, end in (
            (0, 1, 0, 100), (99, 1, 0, 100), (100, 2, 100, 300),
            (299, 2, 100, 300), (300, 3, 300, 600), (600, 4, 600, 1000),
        ):
            with self.subTest(xp=xp):
                self.assertEqual({"xp": xp, "level": level, "level_start_xp": start, "next_level_xp": end},
                                 metrics._progression(xp))
