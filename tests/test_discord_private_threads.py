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
_PARENT_DATA = {"id": _PARENT, "guild_id": _GUILD, "type": 0, "permission_overwrites": []}
_MEMBER = {"user": {"id": _TO}, "roles": []}
_ROLES = [{"id": _GUILD, "permissions": "1024"}]
_ADDED = {"id": _THREAD, "user_id": _TO}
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
        self.remember = Mock(return_value=True)
        self.reserve = Mock(return_value=True)
        self.authorized = Mock(return_value=True)

    def attempt(self, event=_EVENT, overrides=None):
        self.connection.reset_mock()
        responses = [_response(_PARENT_DATA), _response(_MEMBER), _response(_ROLES),
                     _response(_CREATED, 201), _response(status=204), _response(_ADDED),
                     _response(_CURRENT), _response()]
        for index, response in (overrides or {}).items():
            responses[index] = response
        self.connection.getresponse.side_effect = responses
        return threads.send(event, self.authorized, self.reserve, self.remember)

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
                ("GET", f"/api/v10/guilds/{_GUILD}/members/{_TO}"),
                ("GET", f"/api/v10/guilds/{_GUILD}/roles"),
                ("POST", f"/api/v10/channels/{_PARENT}/threads"),
                ("PUT", f"/api/v10/channels/{_THREAD}/thread-members/{_TO}"),
                ("GET", f"/api/v10/channels/{_THREAD}/thread-members/{_TO}"),
                ("GET", f"/api/v10/channels/{_THREAD}"),
                ("POST", f"/api/v10/channels/{_THREAD}/messages"),
            ])
            self.assertEqual(json.loads(calls[3][2]), {
                "name": "Null Priority", "type": 12, "invitable": False, "auto_archive_duration": 10080,
            })
            self.assertEqual(json.loads(calls[7][2]), {
                "content": f"<@{_TO}> You have {label}.\n{event.lobby_url}",
                "allowed_mentions": {"parse": [], "users": [_TO]}, "flags": 4,
                "nonce": prefix + "ASNFZ4mrze8BI0VniavN7w", "enforce_nonce": True,
            })
            self.assertEqual(self.connection.close.call_count, 8)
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
        for step, data in [(3, _CREATED), (6, _CURRENT)]:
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
        for index, expected in enumerate((0, 1, 2, 3, 4, 7)):
            self.authorized.side_effect = [True] * index + [False]
            self.assertEqual(self.attempt().status, "failed")
            self.assertEqual(self.connection.request.call_count, expected)
        self.authorized.side_effect = None
        self.reserve.return_value = False
        self.assertEqual(self.attempt().status, "failed")
        self.assertEqual(self.connection.request.call_count, 3)

    def test_only_pre_reservation_failures_are_retryable_and_redirects_are_terminal(self):
        for step in range(8):
            for response, status, delay in [
                (_response(status=307), "failed", 0), (_response(status=403), "failed", 0),
                (_response({"retry_after": 3.5}, 429), "retry", 3.5), (TimeoutError(), "retry", 0),
            ]:
                result = self.attempt(overrides={step: response})
                self.assertEqual(result, sender.DeliveryResult("failed" if step >= 3 else status, delay))
                self.assertEqual(self.connection.request.call_count, step + 1)
                self.assertEqual(self.connection.close.call_count, step + 1)

    def test_success_carries_forward_longest_route_cooldown(self):
        headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset-After": "5.5"}
        result = self.attempt(overrides={
            3: _response(_CREATED, **headers), 7: _response(**{"Retry-After": "2"}),
        })
        self.assertEqual(result, sender.DeliveryResult("sent", 5.5))

    def test_online_game_only_mentions_recipient_with_a_stable_per_event_nonce(self):
        event = replace(_EVENT, online=True, sender_id="")
        nonces = []
        for key in (_ID, _ID, "a"*32):
            link = sender.lobby_url(key)
            self.assertEqual(self.attempt(replace(event, invite_id=key, lobby_url=link)).status, "sent")
            calls = self.connection.request.call_args_list
            method, url, payload, _ = calls[-1].args
            self.assertEqual(("POST", f"/api/v10/channels/{_THREAD}/messages"), (method, url))
            body = json.loads(payload)
            self.assertEqual(body["content"], f"<@{_TO}> You've been invited to a game\n{link}")
            self.assertEqual({"parse": [], "users": [_TO]}, body["allowed_mentions"])
            self.assertTrue(body["enforce_nonce"])
            self.assertLessEqual(len(body["nonce"]), 25)
            nonces.append(body["nonce"])
        self.assertEqual(nonces[0], nonces[1])
        self.assertNotEqual(nonces[1], nonces[2])
        self.remember.assert_called_with(_GUILD, _PARENT, _THREAD, _BOT)

    def test_no_post_after_denied_access_wrong_member_or_lost_tracking(self):
        for overrides in (
            {0: _response(dict(_PARENT_DATA, permission_overwrites=[
                {"id": _TO, "type": 1, "allow": "0", "deny": "1024"},
            ]))},
            {1: _response({"code": 10007}, 404)}, {1: _response({"user": {"id": _FROM}, "roles": []})},
            {2: _response([])}, {4: _response(status=403)},
            {5: _response(dict(_ADDED, user_id=_FROM))}, {5: _response(dict(_ADDED, id=_PARENT))},
        ):
            self.assertEqual(self.attempt(replace(_EVENT, online=True, sender_id=""), overrides).status, "failed")
            self.assertFalse(any(c.args[1].endswith("/messages") for c in self.connection.request.call_args_list))
        self.remember.return_value = False
        self.assertEqual(self.attempt().status, "failed")
        self.assertEqual(self.connection.request.call_count, 4)

    def test_archive_fetches_verified_private_creator_and_never_deletes_or_reopens(self):
        archive = lambda: threads.archive(_GUILD, _PARENT, _THREAD, _BOT)
        archived = dict(_CURRENT, thread_metadata={**_CURRENT["thread_metadata"], "archived": True})
        for bad in (dict(_CURRENT, type=11), dict(_CURRENT, guild_id=_TO), dict(_CURRENT, owner_id=_FROM),
                    dict(_CURRENT, parent_id=_BOT), dict(_CURRENT, id=_PARENT),
                    dict(_CURRENT, thread_metadata={"archived": False, "locked": True})):
            self.connection.reset_mock()
            self.connection.getresponse.side_effect = [_response(bad)]
            self.assertEqual(archive().status, "failed")
            self.connection.request.assert_called_once()
        self.connection.reset_mock()
        self.connection.getresponse.side_effect = [_response(archived)]
        self.assertEqual(archive().status, "sent")
        self.connection.request.assert_called_once()
        self.connection.reset_mock()
        self.connection.getresponse.side_effect = [_response(_CURRENT), _response(archived)]
        self.assertEqual(archive().status, "sent")
        self.assertEqual([c.args[:2] for c in self.connection.request.call_args_list],
                         [(m, f"/api/v10/channels/{_THREAD}") for m in ("GET", "PATCH")])
        self.assertEqual(json.loads(self.connection.request.call_args.args[2]), {"archived": True})

    def test_archive_rate_limit_and_unknown_outcome_are_retryable(self):
        self.connection.getresponse.side_effect = [
            _response(_CURRENT), _response({"retry_after": 9}, 429), _response(_CURRENT), TimeoutError(),
        ]
        self.assertEqual(threads.archive(_GUILD, _PARENT, _THREAD, _BOT), sender.DeliveryResult("retry", 9))
        self.assertEqual(threads.archive(_GUILD, _PARENT, _THREAD, _BOT).status, "retry")


class DiscordChannelAccessTests(unittest.TestCase):
    def setUp(self):
        self.guild, self.parent, self.to, self.other, self.role_a, self.role_b = [
            str(10**17 + i) for i in range(6)
        ]
        self.member = {"user": {"id": self.to}, "roles": [self.role_a, self.role_b]}
        self.roles = [
            {"id": self.guild, "permissions": "1024"},
            {"id": self.role_a, "permissions": "0"},
            {"id": self.role_b, "permissions": "0"},
        ]
        self.channel = {"guild_id": self.guild, "id": self.parent, "type": 0, "permission_overwrites": []}

    def check_access(self, **changes):
        from server.discord_channel_access import can_view_parent

        data = dict(guild_id=self.guild, recipient_id=self.to, member=self.member,
                    roles=self.roles, channel=self.channel)
        return can_view_parent(**(data | changes))

    @staticmethod
    def overwrite(target, *, kind=0, allow="0", deny="0"):
        return {"id": target, "type": kind, "allow": allow, "deny": deny}

    def test_default_and_assigned_role_bits_only(self):
        self.assertTrue(self.check_access())
        self.roles[0]["permissions"] = "2048"
        self.assertFalse(self.check_access())
        self.roles[2]["permissions"] = "1024"
        self.assertTrue(self.check_access())
        self.assertFalse(self.check_access(member=dict(self.member, roles=[self.role_a])))
        self.assertFalse(self.check_access(member=dict(self.member, roles=[], permissions="1024")))

    def test_overwrites_follow_everyone_combined_roles_then_member(self):
        rules = self.channel["permission_overwrites"]
        rules.append(self.overwrite(self.guild, deny="1024"))
        self.assertFalse(self.check_access())
        rules.extend([self.overwrite(self.role_b, allow="1024"), self.overwrite(self.role_a, deny="1024")])
        self.assertTrue(self.check_access())
        rules.reverse()
        self.assertTrue(self.check_access())
        rules.insert(0, self.overwrite(self.to, kind=1, deny="1024"))
        self.assertFalse(self.check_access())
        rules[:] = [self.overwrite(self.to, kind=1, allow="1024"), self.overwrite(self.role_b, deny="1024")]
        self.assertTrue(self.check_access())
        rules[0] = self.overwrite(self.other, kind=1, allow="1024")
        self.assertFalse(self.check_access())

    def test_administrator_bypasses_overwrites_but_not_pending_or_unverified_data(self):
        self.roles[1]["permissions"] = "8"
        rules = self.channel["permission_overwrites"]
        rules.append(self.overwrite(self.to, kind=1, deny="1024"))
        self.assertTrue(self.check_access())  # pending is optional on a complete member object
        self.assertTrue(self.check_access(member=dict(self.member, pending=False)))
        for pending in (True, None, 0, "false"):
            self.assertFalse(self.check_access(member=dict(self.member, pending=pending)))
        self.assertFalse(self.check_access(member=dict(self.member, roles=[self.role_b])))
        self.assertFalse(self.check_access(roles=self.roles[1:]))
        self.assertFalse(self.check_access(channel=dict(self.channel, flags=1 << 17)))
        self.assertFalse(self.check_access(channel=dict(self.channel, permission_overwrites=None)))
        rules.append(dict(rules[0]))
        self.assertFalse(self.check_access())

    def test_wrong_identity_incomplete_roles_and_non_text_parents_are_rejected(self):
        for change in ({"guild_id": self.other}, {"recipient_id": self.other},
                       {"guild_id": 42}, {"recipient_id": "0"}, {"member": None},
                       {"roles": None}, {"channel": None}):
            self.assertFalse(self.check_access(**change))
        for change in ({"guild_id": self.other}, {"user": {}}, {"user": {"id": self.other}},
                       {"roles": None}, {"roles": [{}]}, {"roles": [self.guild]},
                       {"roles": [self.other]}, {"roles": [self.role_a, self.role_a]}):
            self.assertFalse(self.check_access(member=self.member | change))
        for key in ("id", "guild_id", "type", "permission_overwrites"):
            self.assertFalse(self.check_access(channel={k: v for k, v in self.channel.items() if k != key}))
        for change in ({"guild_id": self.other}, {"id": "bad"}, {"type": 5}, {"type": 12}, {"type": False}):
            self.assertFalse(self.check_access(channel=self.channel | change))
        for roles in ([], self.roles[:-1], self.roles * 2, self.roles + [None],
                      self.roles + [{"id": self.other, "permissions": "8", "guild_id": self.other}]):
            self.assertFalse(self.check_access(roles=roles))

    def test_ambiguous_flags_and_overwrites_fail_closed(self):
        rule = self.overwrite(self.role_a)
        for raw in (None, True, 1024, "", "01024", "-1", "1.0", " 1", "1\n", "9" * 5000):
            self.assertFalse(self.check_access(roles=[dict(self.roles[0], permissions=raw), *self.roles[1:]]))
            for field in ("allow", "deny"):
                self.assertFalse(self.check_access(channel=dict(self.channel, permission_overwrites=[rule | {field: raw}])))
        for bad in (None, {}, dict(rule, type=2), dict(rule, type=True), dict(rule, id=self.other),
                    dict(rule, allow="1024", deny="1024"), dict(rule, type=1)):
            self.assertFalse(self.check_access(channel=dict(self.channel, permission_overwrites=[bad])))
        self.assertFalse(self.check_access(channel=dict(self.channel, permission_overwrites=[rule, rule])))
