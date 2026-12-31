"""Only local SQLite, synthetic identities and an injected archive callback."""

from dataclasses import replace
from datetime import UTC, datetime
import os
from pathlib import Path
import sqlite3
from contextlib import closing
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import Mock, call, patch

from server import discord_invite_sender as sender, discord_invites, discord_notice_lifecycle as notices
from server.profile_social import initialize_profile_social
from server.room_presence import _pending_invites, initialize_room_presence
from server.store import ServerStore


GUILD = "345678901234567890"
PARENT = "234567890123456789"
THREAD = "567890123456789012"
BOT = "678901234567890123"
TARGET = "123456789012345678"
HOST = "456789012345678901"
KEY = "a" * 32
TTL = "MTG_DISCORD_NOTICE_TTL_SECONDS"


def stamp(seconds):
    return datetime.fromtimestamp(seconds, UTC).isoformat()


class DiscordNoticeLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.now = int(time())
        self.enterContext(patch.object(notices, "time", side_effect=lambda: self.now))
        self.enterContext(patch.dict(os.environ, {TTL: "604800"}))
        self.path = Path(self.enterContext(TemporaryDirectory())) / "notifications.sqlite3"
        self.store = ServerStore(self.path)
        with self.store._connection(write=True) as db:
            initialize_profile_social(db)
            initialize_room_presence(db)
            notices.initialize(db)
        self.host, self.target, self.other = (
            self.store.create_guest(name)[0]["guest_id"] for name in ("One", "Two", "Three")
        )
        with self.store._connection(write=True) as db:
            db.executemany("INSERT INTO guest_discord_identities(provider_id, guest_id) VALUES (?, ?)",
                           [(TARGET, self.target), (HOST, self.host)])
        self.event = sender.InviteEvent(TARGET, "https://unused.invalid/private", KEY, stamp(self.now + 900),
                                        sender_id=HOST)
        self.archive = Mock(return_value=sender.DeliveryResult("sent"))

    def remember(self, *, event=None, thread=THREAD, posted=True):
        item = event or self.event
        self.assertTrue(notices.remember(self.store, item, GUILD, PARENT, thread, BOT))
        if posted:
            notices.delivered(self.store, item, thread)

    def cleanup(self, inbox=_pending_invites):
        return notices.cleanup_one(self.store, inbox, self.archive)

    def execute(self, sql, *params):
        with self.store._connection(write=True) as db:
            return [tuple(v) for v in db.execute(sql, params)]

    def invitation(self):
        room, _ = self.store.create_room(self.host, seed=3, player_count=4, visibility="invite")
        self.execute("""
            INSERT INTO room_player_invites(invite_id, room_id, inviter_guest_id, target_guest_id, kind, expires_at)
            VALUES (?, ?, ?, ?, 'seat', ?)
        """, KEY, room["room_id"], self.host, self.target, self.event.expires_at)

    def request(self, requester):
        first, second = sorted((self.host, self.target))
        self.execute("""
            INSERT INTO profile_friendships(friendship_id, first_guest_id, second_guest_id, requester_guest_id, requested_at)
            VALUES (?, ?, ?, ?, ?)
        """, KEY, first, second, requester, stamp(self.now))
        return replace(self.event, friend_request=True, expires_at=stamp(self.now + 604800))

    def test_live_invite_is_checked_for_exact_recipient_and_old_locator_is_retired(self):
        self.invitation()
        self.remember()
        check = Mock(wraps=_pending_invites)
        self.assertFalse(self.cleanup(check))
        self.assertEqual((self.target, stamp(self.now), KEY), check.call_args.args[1:])
        self.archive.assert_not_called()
        self.execute("UPDATE room_player_invites SET invite_id = ?", "b" * 32)
        self.now += 15
        self.assertTrue(self.cleanup())
        self.archive.assert_called_once_with(GUILD, PARENT, THREAD, BOT)
        self.assertEqual([("b" * 32,)], self.execute("SELECT invite_id FROM room_player_invites"))
        self.assertFalse(self.cleanup())
        self.assertEqual([], self.execute("SELECT * FROM discord_notice_threads"))

    def test_request_answer_persists_and_withdrawal_cannot_reuse_old_thread(self):
        item = self.request(self.host)
        self.remember(event=item)
        inbox = Mock()
        self.assertFalse(self.cleanup(inbox))
        self.execute("UPDATE profile_friendships SET accepted_at = ?", stamp(self.now))
        self.now += 15
        self.assertTrue(self.cleanup(inbox))
        self.assertIsNotNone(self.execute("SELECT accepted_at FROM profile_friendships")[0][0])
        self.execute("DELETE FROM profile_friendships")
        self.remember(event=self.request(self.host), thread=str(int(THREAD) + 1))
        self.execute("DELETE FROM profile_friendships")
        self.assertTrue(self.cleanup(inbox))
        inbox.assert_not_called()
        self.assertEqual(2, self.archive.call_count)

    def test_request_must_be_incoming_and_unexpired(self):
        self.remember(event=self.request(self.target))
        self.assertTrue(self.cleanup())
        self.execute("DELETE FROM profile_friendships")
        item = self.request(self.host)
        self.execute("UPDATE profile_friendships SET requested_at = ?", stamp(self.now - 604801))
        self.remember(event=item, thread=str(int(THREAD) + 1))
        self.assertTrue(self.cleanup())
        self.assertEqual([(None,)], self.execute("SELECT accepted_at FROM profile_friendships"))

    def test_unlink_even_if_relinked_or_recipient_mismatch_forces_cleanup(self):
        self.invitation()
        self.remember()
        self.execute("DELETE FROM guest_discord_identities WHERE provider_id = ?", TARGET)
        self.execute("INSERT INTO guest_discord_identities(provider_id, guest_id) VALUES (?, ?)", TARGET, self.target)
        self.assertTrue(self.cleanup())
        self.execute("UPDATE room_player_invites SET target_guest_id = ?", self.other)
        self.remember(thread=str(int(THREAD) + 1))
        self.assertTrue(self.cleanup())
        self.assertEqual([(self.other,)], self.execute("SELECT target_guest_id FROM room_player_invites"))

    def test_failed_post_or_lost_queue_is_durable_without_content(self):
        self.invitation()
        self.remember(posted=False)
        notices.delivered(self.store, replace(self.event, invite_id="b" * 32), THREAD)
        self.assertFalse(notices.remember(self.store, self.event, GUILD, PARENT, THREAD, BOT))
        self.assertNotIn(self.event.lobby_url, str(self.execute("SELECT * FROM discord_notice_threads")))
        self.store = ServerStore(self.path)
        with self.store._connection(write=True) as db:
            notices.initialize(db)
        self.assertTrue(self.cleanup())
        self.assertFalse(self.cleanup())
        self.assertEqual([(KEY,)], self.execute("SELECT invite_id FROM room_player_invites"))
        self.archive.assert_called_once_with(GUILD, PARENT, THREAD, BOT)

    def test_orphan_created_during_unlink_is_still_tracked(self):
        self.execute("DELETE FROM guest_discord_identities WHERE provider_id = ?", TARGET)
        self.remember(posted=False)
        self.assertTrue(self.cleanup())
        self.archive.assert_called_once_with(GUILD, PARENT, THREAD, BOT)

    def test_configured_deadline_is_snapshotted_and_does_not_expire_the_invite(self):
        self.invitation()
        with patch.dict(os.environ, {TTL: "5"}):
            self.remember()
        self.assertFalse(self.cleanup())
        self.now += 5
        self.assertTrue(self.cleanup())
        with self.store._connection() as db:
            self.assertEqual([KEY], [v["id"] for v in _pending_invites(db, self.target, stamp(self.now), KEY)])

    def test_default_week_and_earlier_event_expiry(self):
        del os.environ[TTL]
        self.remember(event=replace(self.event, expires_at=stamp(self.now + 700000)))
        self.remember(thread=str(int(THREAD) + 1))
        self.assertEqual([(self.now + 900,), (self.now + 604800,)],
                         self.execute("SELECT deadline FROM discord_notice_threads ORDER BY deadline"))

    def test_no_transport_inside_transaction_and_shared_cooldown(self):
        self.remember(posted=False)
        self.execute("UPDATE discord_invite_delivery SET available_at = ?", self.now + 30)
        self.assertFalse(self.cleanup())
        self.archive.assert_not_called()
        self.now += 30
        observed = []

        def transport(*address):
            with closing(sqlite3.connect(self.path, timeout=0)) as connection:
                connection.execute("BEGIN IMMEDIATE")
                due, = connection.execute("SELECT available_at FROM discord_invite_delivery").fetchone()
                observed.append((address, due))
                connection.rollback()
            return sender.DeliveryResult("sent", retry_after=9)

        self.archive.side_effect = transport
        self.assertTrue(self.cleanup())
        self.assertEqual([((GUILD, PARENT, THREAD, BOT), self.now + discord_invites._LEASE)], observed)
        self.assertEqual([(self.now + 9,)], self.execute("SELECT available_at FROM discord_invite_delivery"))
        self.assertEqual([], self.execute("SELECT * FROM discord_notice_threads"))

    def test_retry_is_per_thread_and_provider_retry_after_is_shared(self):
        self.remember(posted=False)
        other = str(int(THREAD) + 1)
        self.remember(posted=False, thread=other)
        self.archive.side_effect = [
            sender.DeliveryResult("retry"), sender.DeliveryResult("failed"),
            sender.DeliveryResult("retry", retry_after=25), sender.DeliveryResult("sent"),
        ]
        self.assertTrue(self.cleanup())
        self.assertTrue(self.cleanup())
        self.assertFalse(self.cleanup())
        self.now += 2
        self.assertTrue(self.cleanup())
        self.assertEqual([(self.now + 25,)], self.execute("SELECT available_at FROM discord_invite_delivery"))
        self.now += 24
        self.assertFalse(self.cleanup())
        self.now += 1
        self.assertTrue(self.cleanup())
        self.assertEqual([call(GUILD, PARENT, thread, BOT) for thread in (THREAD, other, THREAD, THREAD)],
                         self.archive.call_args_list)
        self.assertFalse(self.cleanup())

    def test_transport_error_and_crashed_attempt_resume_without_duplicate_send(self):
        self.remember(posted=False)
        self.archive.side_effect = [TimeoutError(), sender.DeliveryResult("sent")]
        self.assertTrue(self.cleanup())
        self.assertFalse(self.cleanup())
        self.now += 2
        claim = notices._claim(self.store, _pending_invites)
        self.assertIsNotNone(claim)
        self.store = ServerStore(self.path)
        self.assertFalse(self.cleanup())
        self.now += discord_invites._LEASE
        self.assertTrue(self.cleanup())
        self.assertEqual(2, self.archive.call_count)
        self.assertEqual([], self.execute("SELECT * FROM discord_notice_threads"))

    def test_late_completion_cannot_delete_a_new_retry_or_shorten_a_new_lease(self):
        self.remember(posted=False)
        inner = Mock(return_value=sender.DeliveryResult("retry", retry_after=20))

        def slow(*_):
            self.now += discord_invites._LEASE + 1
            notices.cleanup_one(self.store, _pending_invites, inner)
            return sender.DeliveryResult("sent")

        self.archive.side_effect = slow
        self.assertTrue(self.cleanup())
        inner.assert_called_once_with(GUILD, PARENT, THREAD, BOT)
        self.assertEqual([(2, self.now + 20)], self.execute("SELECT attempts, due FROM discord_notice_threads"))
        self.assertEqual([(self.now + 20,)], self.execute("SELECT available_at FROM discord_invite_delivery"))

    def test_pending_head_cannot_starve_recovery_and_busy_bot_skips_reads(self):
        self.invitation()
        for index in range(notices._SCAN):
            self.remember(thread=str(int(THREAD) + index))
        orphan = str(int(THREAD) + notices._SCAN)
        self.remember(thread=orphan, posted=False)
        self.execute("UPDATE discord_invite_delivery SET available_at = ?", self.now + 1)
        inbox = Mock(wraps=_pending_invites)
        self.assertFalse(self.cleanup(inbox))
        inbox.assert_not_called()
        self.now += 1
        self.assertFalse(self.cleanup(inbox))
        self.assertTrue(self.cleanup(inbox))
        self.archive.assert_called_once_with(GUILD, PARENT, orphan, BOT)
        self.assertFalse(self.cleanup(inbox))
        self.assertEqual(notices._SCAN, inbox.call_count)

    def test_untrusted_identifiers_never_become_archive_addresses(self):
        for thread, owner in ((PARENT, BOT), ("invalid", BOT), (THREAD, TARGET), (THREAD, HOST)):
            with self.subTest(thread=thread, owner=owner):
                self.assertFalse(notices.remember(self.store, self.event, GUILD, PARENT, thread, owner))
        self.assertFalse(self.cleanup())
        self.archive.assert_not_called()
