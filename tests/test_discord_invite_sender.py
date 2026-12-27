"""Offline contract tests for Discord's create-message boundary."""

import json
import os
import unittest
from dataclasses import replace
from http.client import BadStatusLine, HTTPResponse
from unittest.mock import MagicMock, patch

from server import discord_invite_sender as sender


_ORIGIN = "https://game.example.org"
_CHANNEL = "100000000000000001"
_RECIPIENT = "100000000000000002"
_ID = "0123456789abcdef" * 2
_LINK = f"{_ORIGIN}/#/invitations/{_ID}"
_EVENT = sender.InviteEvent(_RECIPIENT, _LINK, _ID, "2099-01-01T00:00:00Z")


class DiscordInviteSenderTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "MTG_DISCORD_LOBBY_URL": _ORIGIN + "/",
            "MTG_DISCORD_CHANNEL_ID": _CHANNEL,
            "MTG_DISCORD_BOT_TOKEN": "placeholder",
        }))
        self.https = self.enterContext(patch.object(sender, "HTTPSConnection", autospec=True))
        self.connection = self.https.return_value
        self.response = MagicMock(spec=HTTPResponse)
        self.connection.getresponse.return_value.__enter__.return_value = self.response
        self.response.status = 200
        self.response.getheader.side_effect = {}.get

    def test_single_guild_member_request_has_no_body_or_redirect(self):
        with patch.dict(os.environ, MTG_DISCORD_GUILD_ID=_CHANNEL):
            self.response.read.return_value = json.dumps({"user": {"id": _RECIPIENT}}).encode()
            self.assertEqual(sender.MembershipResult("member"), sender.check_membership(_CHANNEL, _RECIPIENT))
        self.https.assert_called_once_with("discord.com", timeout=5)
        self.connection.request.assert_called_once_with(
            "GET", f"/api/v10/guilds/{_CHANNEL}/members/{_RECIPIENT}",
            headers={"Authorization": "Bot placeholder", "User-Agent": "DiscordBot (https://nullpriority.com, 1.0)"},
        )
        self.connection.close.assert_called_once()

    def test_member_lookup_requires_configured_bot_guild_and_verified_snowflake(self):
        for token, configured, requested, identity in [
            ("", _CHANNEL, _CHANNEL, _RECIPIENT), ("fixture", "", "", _RECIPIENT),
            ("fixture", _CHANNEL, _RECIPIENT, _RECIPIENT), ("fixture", "bad", "bad", _RECIPIENT),
            ("fixture", _CHANNEL, _CHANNEL, "../members"),
        ]:
            with patch.dict(os.environ, MTG_DISCORD_BOT_TOKEN=token, MTG_DISCORD_GUILD_ID=configured):
                self.assertEqual(sender.MembershipResult("unknown"), sender.check_membership(requested, identity))
        self.https.assert_not_called()

    def test_only_unknown_member_code_on_404_proves_absence(self):
        with patch.dict(os.environ, MTG_DISCORD_GUILD_ID=_CHANNEL):
            for status, payload, expected in (
                (404, b'{"code":10007}', "not_member"),
                (404, b'{"code":10004}', "unknown"),
                (404, b'{"code":"10007"}', "unknown"),
                (404, b'{"code":10007.0}', "unknown"),
                (404, b'{"code":10007,"other":NaN}', "unknown"),
                (404, b'{"code":10004,"code":10007}', "unknown"),
                (404, b'{"code":10007,"user":{}}', "unknown"),
                (404, b'{"code":10007}' + b" " * 65536, "unknown"),
                (404, b"invalid", "unknown"),
                (200, b'{"code":10007}', "unknown"),
                (200, b'{"user":{"id":"100000000000000001"}}', "unknown"),
                (200, b'{"user":null}', "unknown"),
                (200, b'[]', "unknown"),
                (302, b'{"code":10007}', "unknown"),
                (401, b'{"code":10007}', "unknown"),
                (403, b'{"code":10007}', "unknown"),
                (503, b'{"code":10007}', "unknown"),
            ):
                with self.subTest(status=status, expected=expected):
                    self.response.status = status
                    self.response.read.return_value = payload
                    self.assertEqual(sender.check_membership(_CHANNEL, _RECIPIENT).status, expected)

    def test_membership_honors_retry_delay_and_suppresses_transport_errors(self):
        with patch.dict(os.environ, MTG_DISCORD_GUILD_ID=_CHANNEL):
            self.response.status = 429
            self.response.getheader.side_effect = {"Retry-After": "2"}.get
            self.response.read.return_value = b'{"retry_after":4.25,"global":true}'
            self.assertEqual(sender.check_membership(_CHANNEL, _RECIPIENT), sender.MembershipResult("unknown", 4.25))
            self.response.status = 403
            self.assertEqual(sender.check_membership(_CHANNEL, _RECIPIENT), sender.MembershipResult("unknown", 2))
            self.connection.getresponse.side_effect = TimeoutError("sensitive")
            self.assertEqual(sender.check_membership(_CHANNEL, _RECIPIENT), sender.MembershipResult("unknown"))

    def test_only_recipient_and_public_link_sent_to_configured_channel(self):
        self.assertTrue(sender.configured())
        self.assertEqual(sender.lobby_url(_ID), _LINK)
        self.assertEqual(sender.send_invite(_EVENT), sender.DeliveryResult("sent"))
        self.https.assert_called_once_with("discord.com", timeout=5)
        self.connection.close.assert_called_once()
        method, path, body, headers = self.connection.request.call_args.args
        self.assertEqual((method, path), ("POST", f"/api/v10/channels/{_CHANNEL}/messages"))
        self.assertEqual(headers, {
            "Authorization": "Bot placeholder",
            "Content-Type": "application/json",
            "User-Agent": "DiscordBot (https://nullpriority.com, 1.0)",
        })
        self.assertEqual(json.loads(body), {
            "content": f"<@{_RECIPIENT}> You've been invited to a game\n{_LINK}",
            "allowed_mentions": {"parse": [], "users": [_RECIPIENT]},
            "nonce": "ASNFZ4mrze8BI0VniavN7w",
            "enforce_nonce": True,
        })

    def test_retry_reuses_nonce_and_different_invite_does_not(self):
        self.response.status = 502
        self.assertEqual(sender.send_invite(_EVENT), sender.DeliveryResult("retry"))
        self.response.status = 200
        sender.send_invite(_EVENT)
        other = _ID[:-1] + "a"
        sender.send_invite(replace(_EVENT, invite_id=other, lobby_url=sender.lobby_url(other)))
        first, retry, second = [
            json.loads(call.args[2])["nonce"] for call in self.connection.request.call_args_list
        ]
        self.assertEqual(first, retry)
        self.assertNotEqual(first, second)

    def test_invalid_configuration_never_sends(self):
        for key, values in {
            "MTG_DISCORD_LOBBY_URL": [
                "", "http://game.example.org", "https://localhost", "https://127.0.0.1",
                "https://user@game.example.org", "https://game.example.org:443",
                _ORIGIN + "//", _ORIGIN + "/path", _ORIGIN + "?key=value", _ORIGIN + "#/",
                _ORIGIN + "\n@everyone",
            ],
            "MTG_DISCORD_CHANNEL_ID": ["", _CHANNEL + "/messages", "0" * 18, str(2**64)],
            "MTG_DISCORD_BOT_TOKEN": ["", " ", "bad\r\nvalue"],
        }.items():
            for value in values:
                with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                    self.assertFalse(sender.configured())
                    self.assertEqual(sender.send_invite(_EVENT), sender.DeliveryResult("failed"))
        self.https.assert_not_called()

    def test_untrusted_events_fail_closed(self):
        for field, values in {
            "lobby_url": [
                "", _LINK + "\n@everyone", _LINK + "?key=value", _LINK + "#extra",
                _LINK.replace("example.org", "other.org"), _LINK.replace(_ID, "a" * 32),
            ],
            "recipient_id": ["@everyone", _RECIPIENT + "> <@123", "1", "１" * 18, str(2**64)],
            "invite_id": ["", "z" * 32, _ID + "/", _ID.upper()],
            "expires_at": ["invalid", "2099-01-01T00:00:00", "2000-01-01T00:00:00+00:00"],
        }.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    event = replace(_EVENT, **{field: value})
                    self.assertEqual(sender.send_invite(event), sender.DeliveryResult("failed"))
        self.https.assert_not_called()

    def test_rate_limit_respects_longest_usable_backoff(self):
        self.response.status = 429
        for header, body, expected in [
            ("3", b'{"retry_after": 2.5}', 3),
            ("1", b'{"retry_after": 3.25}', 3.25),
            (None, b'{"retry_after": 0.25}', 0.25),
            ("4", b"non-JSON", 4),
            ("NaN", b'{"retry_after": -5}', 1),
            ("-1", b'{"retry_after": 1e999}', 1),
        ]:
            with self.subTest(header=header):
                self.response.getheader.side_effect = {"Retry-After": header}.get
                self.response.read.return_value = body
                self.assertEqual(sender.send_invite(_EVENT), sender.DeliveryResult("retry", expected))
        self.response.read.assert_called_with(8192)

    def test_success_handles_exhaustion_without_retrying_delivered_message(self):
        for remaining, expected in [("1", 0), ("0", 3.125)]:
            self.response.getheader.side_effect = {
                "X-RateLimit-Remaining": remaining, "X-RateLimit-Reset-After": "3.125",
            }.get
            self.assertEqual(sender.send_invite(_EVENT), sender.DeliveryResult("sent", expected))

    def test_redirects_and_permanent_rejections_are_terminal(self):
        for status in (301, 302, 303, 307, 308, 400, 401, 403, 404):
            with self.subTest(status=status):
                self.response.status = status
                self.response.getheader.side_effect = {"Location": "https://other.example.org"}.get
                self.assertEqual(sender.send_invite(_EVENT), sender.DeliveryResult("failed"))
                self.connection.request.assert_called_once()
                self.connection.request.reset_mock()
        self.response.read.assert_not_called()

    def test_transport_errors_are_opaque_and_connection_closes(self):
        for error in (TimeoutError(), BadStatusLine("invalid"), ConnectionResetError()):
            self.connection.getresponse.side_effect = error
            self.assertEqual(sender.send_invite(_EVENT), sender.DeliveryResult("retry"))
            self.connection.close.assert_called_once()
            self.connection.close.reset_mock()
