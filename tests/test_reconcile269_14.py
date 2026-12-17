from contextlib import contextmanager
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.persistence import DirectoryGamePersistence
from server.store import ServerStore, StoreNotFound


class InitialRecordTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.records = DirectoryGamePersistence(Path(tmp.name) / "games")
        self.store = ServerStore(Path(tmp.name) / "server.sqlite3")
        host, _ = self.store.create_guest("Host")
        room, _ = self.store.create_room(host["guest_id"], seed=7, player_count=2)
        self.room = room["room_id"]
        with self.store._connection() as db:
            self.roster = tuple(map(tuple, db.execute(
                "SELECT seat, guest_id, deck_id, ready FROM room_seats "
                "WHERE room_id = ? AND guest_id IS NOT NULL ORDER BY seat", (self.room,),
            )))
        self.gid = "a" * 32
        self.directory = self.records.game_directory(self.gid)
        self.file = self.directory / "manifest.json"
        self.service = SimpleNamespace(session=SimpleNamespace(state=SimpleNamespace(game_id=self.gid)))

    def start(self, mode="success"):
        connection = self.store._connection

        @contextmanager
        def injected(*, write=False):
            if not write and mode == "unknown":
                raise sqlite3.OperationalError("unavailable")
            with connection(write=write) as db:
                yield db
                if write and mode in {"rollback", "unknown"}:
                    self.assertEqual(b"new", self.file.read_bytes())
                    raise sqlite3.OperationalError("commit failed")
            if write and mode == "lost":
                raise sqlite3.OperationalError("ack lost")

        def save(service):
            self.file.write_bytes(b"new")
            if mode == "partial":
                raise OSError("partial save")

        with self.records.acquire_writer(self.gid), patch.object(self.records, "save", save), patch.object(
            self.store, "_connection", injected,
        ), self.records.initial_save(self.service, self.store.game_absent) as publish:
            self.store.commit_started_game(
                self.room, self.gid, str(self.directory), 1, expected_roster=self.roster, save_record=publish,
            )

    def test_rollback_then_retry(self):
        for mode, error in (("rollback", sqlite3.OperationalError), ("partial", OSError)):
            with self.assertRaises(error):
                self.start(mode)
            self.assertFalse(self.directory.exists())
            with self.assertRaises(StoreNotFound):
                self.store.game_row(self.gid)
        self.start()
        self.assertEqual(self.room, self.store.game_row(self.gid)["room_id"])
        self.assertEqual(b"new", self.file.read_bytes())

    def test_existing_directory_preserved(self):
        self.directory.mkdir()
        self.file.write_bytes(b"old")
        with self.assertRaises(FileExistsError):
            self.start()
        self.assertEqual(b"old", self.file.read_bytes())
        with self.assertRaises(StoreNotFound):
            self.store.game_row(self.gid)

    def test_lost_ack_preserves_record(self):
        with self.assertRaisesRegex(sqlite3.OperationalError, "ack lost"):
            self.start("lost")
        self.assertEqual(self.room, self.store.game_row(self.gid)["room_id"])
        self.assertEqual(b"new", self.file.read_bytes())

    def test_unavailable_lookup_preserves_record(self):
        with self.assertRaisesRegex(sqlite3.OperationalError, "commit failed"):
            self.start("unknown")
        self.assertEqual(b"new", self.file.read_bytes())
