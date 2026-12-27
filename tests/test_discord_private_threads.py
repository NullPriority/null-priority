"""Offline tests at Discord's HTTPS boundary."""

import json
import os
import unittest
from dataclasses import replace
from http.client import HTTPResponse
from unittest.mock import MagicMock, Mock, patch

from server import discord_invite_sender as sender
from server import discord_private_threads as threads

_GUILD, _PARENT, _THREAD, _BOT, _TO, _FROM = [str(10**17 + n) for n in range(6)]
_ID = "0123456789abcdef" * 2
_ORIGIN = "https://game.example.org"
_EVENT = sender.InviteEvent(_TO, f"{_ORIGIN}/#/invitations/{_ID}", _ID, "2099-01-01T00:00:00Z", _FROM)
_PARENT_DATA = {"id": _PARENT, "guild_id": _GUILD, "type": 0}
_CREATED = {
    "id": _THREAD, "guild_id": _GUILD, "type": 12, "parent_id": _PARENT,
    "owner_id": _BOT, "member_count": 1,
    "thread_metadata": {"invitable": False, "archived": False, "locked": False},
}
_CURRENT = dict(_CREATED, member_count=2)


def _response(data=None, status=200, **headers):
    response = MagicMock(spec=HTTPResponse)
    response.__enter__.return_value = response
    response.status = status
    response.getheader.side_effect = headers.get
    response.read.return_value = data if isinstance(data, bytes) else json.dumps(data).encode()
    return response


class PrivateThreadTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "MTG_DISCORD_PRIVATE_THREADS": "1", "MTG_DISCORD_GUILD_ID": _GUILD,
            "MTG_DISCORD_CHANNEL_ID": _PARENT, "MTG_DISCORD_BOT_TOKEN": "placeholder",
            "MTG_DISCORD_LOBBY_URL": _ORIGIN,
        }))
        self.https = self.enterContext(patch.object(threads, "HTTPSConnection", autospec=True))
        self.connection = self.https.return_value
        self.reserve = Mock(return_value=True)
        self.authorized = Mock(return_value=True)

    def attempt(self, event=_EVENT, overrides=None):
        self.connection.reset_mock()
        responses = [_response(_PARENT_DATA), _response(_CREATED), _response(status=204),
                     _response(_CURRENT), _response()]
        for index, response in (overrides or {}).items():
            responses[index] = response
        self.connection.getresponse.side_effect = responses
        return threads.send(event, self.authorized, self.reserve)

    def test_exact_private_destinations_and_minimal_messages(self):
        for request, route, label, prefix in [
            (False, "invitations", "a table invitation", "tb"),
            (True, "friend-requests", "a friend request", "fr"),
        ]:
            event = replace(_EVENT, friend_request=request, lobby_url=f"{_ORIGIN}/#/{route}/{_ID}")
            self.reserve.reset_mock()
            self.assertEqual(self.attempt(event), sender.DeliveryResult("sent"))
            self.reserve.assert_called_once_with()
            calls = [call.args for call in self.connection.request.call_args_list]
            self.assertEqual([(method, path) for method, path, _, _ in calls], [
                ("GET", f"/api/v10/channels/{_PARENT}"),
                ("POST", f"/api/v10/channels/{_PARENT}/threads"),
                ("PUT", f"/api/v10/channels/{_THREAD}/thread-members/{_TO}"),
                ("GET", f"/api/v10/channels/{_THREAD}"),
                ("POST", f"/api/v10/channels/{_THREAD}/messages"),
            ])
            self.assertEqual(json.loads(calls[1][2]), {
                "name": "Null Priority", "type": 12, "invitable": False, "auto_archive_duration": 60,
            })
            self.assertEqual(json.loads(calls[4][2]), {
                "content": f"<@{_TO}> You have {label}.\n{event.lobby_url}",
                "allowed_mentions": {"parse": [], "users": [_TO]}, "flags": 4,
                "nonce": prefix + "ASNFZ4mrze8BI0VniavN7w", "enforce_nonce": True,
            })
            self.assertEqual(self.connection.close.call_count, 5)
            self.assertTrue(all(headers["Authorization"] == "Bot placeholder" for *_, headers in calls))
            self.assertTrue(all(call.args == ("discord.com",) and call.kwargs == {"timeout": 5}
                                for call in self.https.call_args_list))

    def test_opt_in_and_validated_identities_required(self):
        for key in ("MTG_DISCORD_PRIVATE_THREADS", "MTG_DISCORD_GUILD_ID",
                    "MTG_DISCORD_CHANNEL_ID", "MTG_DISCORD_BOT_TOKEN", "MTG_DISCORD_LOBBY_URL"):
            with patch.dict(os.environ):
                del os.environ[key]
                self.assertFalse(threads.recipient_configured(_TO))
                self.assertEqual(self.attempt().status, "failed")
        for fields in ({"recipient_id": "@everyone"}, {"sender_id": ""}, {"sender_id": _TO},
                       {"expires_at": "expired"}, {"expires_at": "2001-01-01T00:00:00Z"},
                       {"friend_request": True}, {"lobby_url": _EVENT.lobby_url + "?key=value"}):
            self.assertEqual(self.attempt(replace(_EVENT, **fields)).status, "failed")
        self.https.assert_not_called()

    def test_invalid_parent_and_ambiguous_response_never_reserve(self):
        for data in (dict(_PARENT_DATA, type=5), dict(_PARENT_DATA, guild_id=_BOT),
                     dict(_PARENT_DATA, id=_THREAD), b'{"id":1,"id":2}', b"x" * 65537, None):
            self.assertEqual(self.attempt(overrides={0: _response(data)}).status, "failed")
            self.connection.request.assert_called_once()
        self.reserve.assert_not_called()

    def test_rejects_unexpected_audiences_before_disclosure(self):
        for step, data in [(1, _CREATED), (3, _CURRENT)]:
            for changes in [
                {"id": _PARENT}, {"type": 11}, {"parent_id": _GUILD}, {"guild_id": _BOT},
                {"owner_id": _TO}, {"member_count": 3}, {"thread_metadata": {}},
                *[{"thread_metadata": dict(data["thread_metadata"], **{key: True})}
                  for key in ("archived", "locked", "invitable")],
            ]:
                result = self.attempt(overrides={step: _response(data | changes)})
                self.assertEqual(result.status, "failed")
                self.assertEqual(self.connection.request.call_count, step + 1)

    def test_revocation_or_reserved_attempt_stops_before_next_mutation(self):
        for index, expected in enumerate((0, 1, 2, 4)):
            self.authorized.side_effect = [True] * index + [False]
            self.assertEqual(self.attempt().status, "failed")
            self.assertEqual(self.connection.request.call_count, expected)
        self.authorized.side_effect = None
        self.reserve.return_value = False
        self.assertEqual(self.attempt().status, "failed")
        self.connection.request.assert_called_once()

    def test_only_pre_reservation_failures_are_retryable_and_redirects_are_terminal(self):
        for step in range(5):
            for response, status, delay in [
                (_response(status=307), "failed", 0), (_response(status=403), "failed", 0),
                (_response({"retry_after": 3.5}, 429), "retry", 3.5), (TimeoutError(), "retry", 0),
            ]:
                result = self.attempt(overrides={step: response})
                self.assertEqual(result, sender.DeliveryResult("failed" if step else status, delay))
                self.assertEqual(self.connection.request.call_count, step + 1)
                self.assertEqual(self.connection.close.call_count, step + 1)

    def test_success_carries_forward_longest_route_cooldown(self):
        headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-After": "5.5"}
        result = self.attempt(overrides={
            1: _response(_CREATED, **headers), 4: _response(**{"Retry-After": "2"}),
        })
        self.assertEqual(result, sender.DeliveryResult("sent", 5.5))
