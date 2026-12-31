"""Windows operator hook tests with entirely synthetic inputs. Never open a credential store."""

import ctypes as ct
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from server import discord_invite_sender as sender, discord_private_threads as threads
from server import discord_windows as operator
from test_discord_private_threads import _EVENT, _TO, _FROM


class ControlledTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "MTG_DISCORD_GUILD_ID": "1583926700952256674", "MTG_DISCORD_CHANNEL_ID": "1584998179823161434",
            "MTG_DISCORD_PRIVATE_THREADS": "1", "MTG_DISCORD_LOBBY_URL": "https://game.example.org",
        }, clear=True))
        self.enterContext(patch.object(sender, "_windows_delivery", None))
        self.db = MagicMock()
        self.db.resolve.return_value = Path("C:/NullPriority-Private/Discord/trial-data/server.sqlite3")
        self.settings = SimpleNamespace(allowed_origins=("https://game.example.org",), secure_cookies=True, database=self.db)
        self.actual_read = operator._read
        self.reader = self.enterContext(patch.object(operator, "_read", return_value="placeholder"))

    @unittest.skipUnless(os.name == "nt", "Windows operator")
    def test_trial_only_permits_named_recipient_and_never_exports_token(self):
        operator.configure_test(self.settings, _TO)
        self.assertTrue(threads.recipient_configured(_TO))
        self.assertFalse(threads.recipient_configured(_FROM))
        self.assertNotIn("MTG_DISCORD_BOT_TOKEN", os.environ)
        self.assertNotIn("placeholder", repr(sender._windows_delivery))
        with patch.object(threads, "_request") as transport:
            from dataclasses import replace
            result = threads.send(replace(_EVENT, recipient_id=_FROM, sender_id=_TO),
                                  lambda: True, lambda: True, lambda *a: True)
            self.assertEqual(result.status, "failed")
            transport.assert_not_called()
        with self.assertRaises(RuntimeError):
            operator.configure_test(self.settings, _FROM)
        self.reader.assert_called_once_with()

    def test_no_production_or_ambiguous_boot(self):
        for key, bad in (
            ("MTG_DISCORD_LOBBY_URL", "https://nullpriority.com"),
            ("MTG_DISCORD_BOT_TOKEN", "conflicting"), ("MTG_DISCORD_PRIVATE_THREADS", "0"),
            ("MTG_DISCORD_CHANNEL_ID", _TO), ("MTG_DISCORD_GUILD_ID", _TO),
        ):
            with self.subTest(key=key), patch.dict(os.environ, {key:bad}), self.assertRaises(RuntimeError):
                operator.configure_test(self.settings, _TO)
        with self.assertRaises(RuntimeError):
            operator.configure_test(self.settings, "not-an-id")
        self.db.resolve.return_value = Path("unapproved")
        with self.assertRaises(RuntimeError):
            operator.configure_test(self.settings, _TO)
        self.reader.assert_not_called()
        self.assertFalse(threads.configured())

    @unittest.skipUnless(os.name == "nt", "Windows operator")
    def test_decryption_error_and_malformed_value_abort_without_details(self):
        for value in (RuntimeError("private detail"), "", "white space", "x"*513):
            self.reader.side_effect = [value]
            with self.assertRaisesRegex(RuntimeError, "^Discord private test credential unavailable$"):
                operator.configure_test(self.settings, _TO)
            self.assertFalse(threads.configured())

    @unittest.skipUnless(os.name == "nt", "Windows operator")
    def test_windows_reader_checks_metadata_and_releases_mock_buffer(self):
        fake_api = MagicMock()
        blob = ct.create_unicode_buffer("placeholder")
        row = operator._Credential(kind=1, target=operator._TARGET, username="bot",
                                   size=22, data=ct.addressof(blob))
        def respond(name, kind, flags, result):
            self.assertEqual((name, kind, flags), (row.target, 1, 0))
            ct.cast(result, ct.POINTER(ct.POINTER(operator._Credential)))[0] = ct.pointer(row)
            return 1

        fake_api.CredReadW.side_effect = respond
        with patch.object(ct, "WinDLL", return_value=fake_api):
            self.assertEqual(self.actual_read(), "placeholder")
            row.target = "NullPriority_Discord_Bot"
            self.assertEqual(self.actual_read(production=True), "placeholder")
            row.target = operator._TARGET
            row.username = "unexpected"
            with self.assertRaises(ValueError):
                self.actual_read()
            self.assertEqual(fake_api.CredFree.call_count, 3)
            fake_api.CredReadW.side_effect = None
            fake_api.CredReadW.return_value = 0
            with self.assertRaises(ValueError):
                self.actual_read()
            self.assertEqual(fake_api.CredFree.call_count, 3)

    @unittest.skipUnless(os.name == "nt", "Windows operator")
    def test_production_is_explicit_private_and_does_not_export_secret(self):
        from server import discord_presence
        with patch.dict(os.environ, {}, clear=True):
            self.reader.assert_not_called()
            self.assertFalse(threads.configured())
            operator.configure_live()
            self.reader.assert_called_once_with(production=True)
            self.assertTrue(threads.configured())
            self.assertTrue(threads.recipient_configured(_TO))
            self.assertTrue(threads.recipient_configured(_FROM))
            self.assertFalse(discord_presence.configured())
            self.assertEqual(sender._origin(), "https://nullpriority.com")
            self.assertNotIn("MTG_DISCORD_BOT_TOKEN", os.environ)
            self.assertEqual(sender._token(), "placeholder")
            with self.assertRaises(RuntimeError):
                operator.configure_live(presence=True)

    @unittest.skipUnless(os.name == "nt", "Windows operator")
    def test_missing_and_conflicting_credentials_leave_production_disabled(self):
        with self.assertRaises(RuntimeError):
            operator.configure_live()
        self.reader.assert_not_called()
        with patch.dict(os.environ, {}, clear=True):
            self.reader.side_effect = OSError("sensitive detail")
            with self.assertRaisesRegex(RuntimeError, "^Discord production credential unavailable$"):
                operator.configure_live()
            self.assertFalse(threads.configured())
            self.assertNotIn("MTG_DISCORD_PRIVATE_THREADS", os.environ)
