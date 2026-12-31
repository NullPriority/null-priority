"""First sign-in belongs to a player, across session rotation and dashboard upgrades."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest

from quorune.persistence import initialize_sqlite
from server.account_identities import create_linked_guest, issue_linked_session
from server.admin_dashboard import dashboard, note_presence
from server.profile_social import initialize_profile_social
from server.store import ServerStore


class AdminFirstLoginTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "index.sqlite3"
        initialize_sqlite(self.path)
        # A player already present when dashboard tracking is installed has unknown history.
        db = sqlite3.connect(self.path)
        try:
            with db:
                db.execute("""INSERT INTO guest_sessions(guest_id,token_hash,display_name,created_at,expires_at)
                              VALUES ('old','old-hash','Legacy','2000-01-01','2000-01-02')""")
        finally:
            db.close()
        self.store = ServerStore(self.path)
        with self.store._connection(write=True) as db:
            initialize_profile_social(db)

    def players(self):
        with self.store._connection() as db:
            return {row["name"]: row for row in dashboard(db, self.root)["users"]}

    def test_guest_and_legacy_across_rotation_and_restart(self):
        guest, _ = self.store.create_guest("New")
        rows = self.players()
        first = rows["New"]["first_login"]
        self.assertIsNotNone(first)
        self.assertEqual(first, rows["New"]["last_login"])
        self.assertIsNone(rows["Legacy"]["first_login"])
        note_presence(self.store, "old")
        with self.store._connection(write=True) as db:
            for owner in ("old", guest["guest_id"]):
                issue_linked_session(db, datetime.now(timezone.utc), owner, None)
            db.execute("DELETE FROM guest_extra_sessions")
        self.store = ServerStore(self.path)
        rows = self.players()
        self.assertEqual(first, rows["New"]["first_login"])
        self.assertTrue(rows["Legacy"]["last_login"])
        self.assertIsNone(rows["Legacy"]["first_login"])
        self.assertNotIn("guest_id", rows["New"])

    def test_linked_issuance_is_transactional_and_retained(self):
        now = datetime.now(timezone.utc)
        with self.store._connection(write=True) as db:
            owner = create_linked_guest(db, now - timedelta(days=1), "Linked")
            self.assertIsNone(db.execute("SELECT first_login FROM dashboard_first_session WHERE guest_id=?",
                                         (owner,)).fetchone()[0])
            db.execute("SAVEPOINT attempt")
            issue_linked_session(db, now, owner, None)
            db.execute("ROLLBACK TO attempt")
            self.assertIsNone(db.execute("SELECT first_login FROM dashboard_first_session WHERE guest_id=?",
                                         (owner,)).fetchone()[0])
            issue_linked_session(db, now, owner, None)
        player = self.players()["Linked"]
        first = player["first_login"]
        self.assertEqual(first, player["last_login"])
        self.assertEqual(timedelta(0), datetime.fromisoformat(first).utcoffset())
        self.assertGreater(datetime.fromisoformat(first), now - timedelta(minutes=1))
        with self.store._connection(write=True) as db:
            issue_linked_session(db, now, owner, None)
            db.execute("DELETE FROM guest_extra_sessions")
        self.assertEqual(first, self.players()["Linked"]["first_login"])
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM guest_sessions WHERE guest_id=?", (owner,))
            self.assertIsNone(db.execute("SELECT 1 FROM dashboard_first_session WHERE guest_id=?",
                                         (owner,)).fetchone())
