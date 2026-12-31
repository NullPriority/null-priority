"""Offline Gateway protocol and privacy checks. No real transport or credentials."""

import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from websockets.exceptions import ConnectionClosedError
from websockets.frames import Close

from server import discord_presence as gateway


_GUILD, _ONE, _TWO, _FOREIGN, _ROLE = (str(10**17 + n) for n in range(5))


def _member(uid):
    return {"user": {"id": uid}, "roles": [_ROLE]}


def _status(uid, value):
    return {"user": {"id": uid}, "status": value, "activities": [{"name": "never retain this"}]}


def _chunk(nonce, **overrides):
    return {
        "guild_id": _GUILD, "nonce": nonce, "chunk_count": 1, "chunk_index": 0,
        "members": [_member(_ONE)], "presences": [_status(_ONE, "online")],
    } | overrides


class TargetProofTests(unittest.TestCase):
    def setUp(self):
        self.roster = gateway._Roster(_GUILD)
        self.roster.dispatch("GUILD_CREATE", {"id": _GUILD}, 0)

    def request(self):
        return next(self.roster.request({_ONE}, 1))["nonce"]

    def test_guild_member_and_status_must_match_the_targeted_request(self):
        for changes in (
            {"guild_id": _FOREIGN}, {"nonce": "foreign"}, {"nonce": None},
            {"chunk_index": False}, {"chunk_count": 2}, {"members": []},
            {"members": [_member(_ONE), _member(_ONE)]}, {"members": [_member(_TWO)]},
            {"members": [dict(_member(_ONE), pending=True)]},
            {"members": [dict(_member(_ONE), pending=0)]},
            {"members": [dict(_member(_ONE), roles=[_ROLE, _ROLE])]},
            {"members": [dict(_member(_ONE), roles="invalid")]},
            {"members": [{"user": {"id": _ONE}}]},
            {"members": [{"user": {"id": _ONE, "bot": True}, "roles": []}]},
            {"presences": []}, {"presences": [_status(_TWO, "online")]},
            {"presences": [dict(_status(_ONE, "online"), guild_id=_FOREIGN)]},
            {"presences": [_status(_ONE, "online"), _status(_ONE, "offline")]},
            {"not_found": [_ONE]},
        ):
            with self.subTest(fields=list(changes)):
                self.roster.chunk(_chunk(self.request()) | changes, 2)
                self.assertFalse(self.roster.online)

    def test_unverified_updates_and_late_responses_cannot_establish_online(self):
        self.roster.dispatch("PRESENCE_UPDATE", dict(_status(_ONE, "online"), guild_id=_GUILD), 1)
        self.assertFalse(self.roster.online)
        nonce = self.request()
        self.roster.dispatch("PRESENCE_UPDATE", dict(_status(_ONE, "idle"), guild_id=_GUILD), 2)
        self.roster.chunk(_chunk(nonce), 3)
        self.assertFalse(self.roster.online)
        self.roster.chunk(_chunk(self.request()), 1 + gateway._REPLY_TIMEOUT)
        self.assertFalse(self.roster.online)

    def test_only_explicit_online_survives_and_proof_expires(self):
        self.roster.chunk(_chunk(self.request()), 2)
        self.assertEqual({_ONE}, self.roster.online)
        for status in ("idle", "dnd", "invisible", "offline", "ONLINE", None):
            self.roster.dispatch("PRESENCE_UPDATE", dict(_status(_ONE, status), guild_id=_GUILD), 3)
            self.assertFalse(self.roster.online)
            self.roster.dispatch("PRESENCE_UPDATE", dict(_status(_ONE, "online"), guild_id=_GUILD), 4)
            self.assertEqual({_ONE}, self.roster.online)
        self.roster.dispatch("PRESENCE_UPDATE", dict(_status(_ONE, "offline"), guild_id=_FOREIGN), 5)
        self.assertEqual({_ONE}, self.roster.online)
        self.roster.dispatch("PRESENCE_UPDATE", dict(_status(_ONE, "online"), guild_id=_GUILD), 2 + gateway._MAX_AGE)
        self.assertFalse(self.roster.online)

    def test_opt_out_unavailable_guild_and_rate_limit_clear_positives(self):
        self.roster.chunk(_chunk(self.request()), 2)
        self.assertEqual([], list(self.roster.request(set(), 3)))
        self.assertFalse(self.roster.online)
        self.roster.chunk(_chunk(self.request()), 2)
        self.roster.dispatch("RATE_LIMITED", {"opcode": 8, "retry_after": 120}, 3)
        self.assertFalse(self.roster.online)
        self.assertGreaterEqual(self.roster.poll_at, 123)
        self.roster.chunk(_chunk(self.request()), 2)
        self.roster.dispatch("GUILD_DELETE", {"id": _GUILD, "unavailable": True}, 3)
        self.assertFalse(self.roster.available)
        self.assertFalse(self.roster.online)
        self.assertFalse(self.roster.verified)

    def test_timed_out_refresh_invalidates_prior_answer(self):
        self.roster.chunk(_chunk(self.request()), 2)
        self.assertEqual({_ONE}, self.roster.online)
        nonce = self.request()
        self.roster.expire()
        self.roster.chunk(_chunk(nonce), 4)
        self.assertFalse(self.roster.online)

    def test_ambiguous_json_stops_before_dispatch(self):
        for malformed in ('{"op":0,"op":1}', '{"op":false}', '{"op":0,"d":NaN}', b"binary"):
            with self.assertRaises(ValueError):
                gateway._decode(malformed)


class _Socket:
    def __init__(self, *messages):
        self.messages = iter(messages)
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    async def recv(self):
        message = next(self.messages)
        if callable(message):
            message = message()
        if isinstance(message, BaseException):
            raise message
        return json.dumps(message)

    def lookup(self):
        return next(frame["d"] for frame in self.sent if frame["op"] == 8)


def _dispatch(seq, event, **data):
    return {"op": 0, "t": event, "s": seq, "d": data}


_HELLO = {"op": 10, "d": {"heartbeat_interval": 20000}}
_READY = _dispatch(1, "READY", v=10)
_CREATE = _dispatch(2, "GUILD_CREATE", id=_GUILD, members=[_member(_TWO)], presences=[_status(_TWO, "online")])
_ACK = {"op": 11, "d": None}


class GatewayConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, MTG_DISCORD_PRESENCE="1", MTG_DISCORD_GUILD_ID=_GUILD,
                                     MTG_DISCORD_BOT_TOKEN="offline-fixture"))
        self.clock = self.enterContext(patch.object(gateway, "monotonic", return_value=0))
        self.enterContext(patch.object(gateway, "random", return_value=0))
        self.connect = self.enterContext(patch.object(gateway, "_Gateway"))
        self.presence = gateway.Presence()

    async def test_off_by_default_and_requires_explicit_valid_configuration(self):
        for key, value in (("MTG_DISCORD_PRESENCE", ""), ("MTG_DISCORD_PRESENCE", "true"),
                           ("MTG_DISCORD_BOT_TOKEN", ""), ("MTG_DISCORD_GUILD_ID", "invalid")):
            with patch.dict(os.environ, {key: value}):
                self.assertFalse(gateway.configured())
                await self.presence.run(lambda: {_ONE})
        self.connect.assert_not_called()

    async def test_identify_heartbeat_ack_targeted_lookup_and_stale_disconnect(self):
        def reply():
            lookup = socket.lookup()
            self.assertEqual(set(lookup), {"guild_id", "user_ids", "presences", "nonce"})
            self.assertEqual([_ONE], lookup["user_ids"])
            self.assertTrue(lookup["presences"])
            self.assertEqual(_GUILD, lookup["guild_id"])
            self.assertEqual(32, len(lookup["nonce"]))
            return _dispatch(3, "GUILD_MEMBERS_CHUNK", **_chunk(lookup["nonce"]))

        def before_ack():
            self.assertFalse(self.presence.online(_ONE))
            return _ACK

        def after_ack():
            self.assertTrue(self.presence.online(_ONE))
            self.assertFalse(self.presence.online(_TWO))
            self.assertNotIn("never retain this", repr(vars(self.presence)))
            return {"op": 1, "d": None}

        def missed_ack():
            self.assertEqual({"op": 1, "d": 3}, socket.sent[-1])
            self.clock.return_value = 41
            self.assertFalse(self.presence.online(_ONE))
            return _dispatch(4, "IGNORED")

        socket = _Socket(_HELLO, _READY, _CREATE, reply, before_ack, after_ack, missed_ack)
        with self.assertRaises(TimeoutError):
            await self.presence._session(socket, _GUILD, lambda: {_ONE, "invalid"})
        self.assertEqual(257, socket.sent[0]["d"]["intents"])
        self.assertEqual({"op": 1, "d": None}, socket.sent[1])

    async def test_bounded_target_batches_no_prefix_or_enumeration(self):
        candidates = {str(10**17 + i) for i in range(1, 1000)}
        socket = _Socket(_HELLO, _ACK, _READY, _CREATE, {"op": 7})
        with self.assertRaises(ValueError):
            await self.presence._session(socket, _GUILD, lambda: candidates)
        pages = [msg["d"] for msg in socket.sent if msg["op"] == 8]
        self.assertEqual(gateway._MAX_TRACKED, sum(len(page["user_ids"]) for page in pages))
        for page in pages:
            self.assertTrue(0 < len(page["user_ids"]) <= 100)
            self.assertNotIn("query", page)
            self.assertNotIn("limit", page)
            self.assertTrue(set(page["user_ids"]) <= candidates)
        empty = _Socket(_HELLO, _ACK, _READY, _CREATE, {"op": 9})
        with self.assertRaises(ValueError):
            await self.presence._session(empty, _GUILD, lambda: set())
        self.assertFalse(any(msg["op"] == 8 for msg in empty.sent))

    async def test_disconnect_clears_immediately_and_disallowed_intent_stops(self):
        observations = []
        def reply():
            return _dispatch(3, "GUILD_MEMBERS_CHUNK", **_chunk(socket.lookup()["nonce"]))

        def drop():
            observations.append(self.presence.online(_ONE))
            return ConnectionClosedError(Close(4014, ""), None)

        socket = _Socket(_HELLO, _ACK, _READY, _CREATE, reply, drop)
        self.connect.return_value.__aenter__.return_value = socket
        await self.presence.run(lambda: {_ONE})
        self.assertEqual([True], observations)
        self.assertFalse(self.presence.online(_ONE))
        self.connect.assert_called_once()
        self.assertEqual(gateway._URL, self.connect.call_args.args[0])
        options = self.connect.call_args.kwargs
        self.assertIsNone(options["proxy"])
        self.assertTrue(options["logger"].disabled)

    async def test_failure_backoff_is_bounded_and_cancellation_propagates(self):
        self.connect.side_effect = OSError("private error")
        with patch.object(gateway.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            await self.presence.run(lambda: {_ONE})
            self.assertEqual([10, 20, 40, 80, 160], [call.args[0] for call in sleep.await_args_list])
        self.assertEqual(6, self.connect.call_count)
        self.connect.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.presence.run(lambda: {_ONE})
        self.assertFalse(self.presence.online(_ONE))


    async def test_eligibility_failure_clears_previous_answer_and_never_requests_everyone(self):
        calls = 0

        def eligible():
            nonlocal calls
            calls += 1
            if calls > 1:
                raise RuntimeError("fixture source unavailable")
            return {_ONE}

        def reply():
            return _dispatch(3, "GUILD_MEMBERS_CHUNK", **_chunk(socket.lookup()["nonce"]))

        def refresh():
            self.assertTrue(self.presence.online(_ONE))
            self.clock.return_value = gateway._REFRESH + 1
            return _dispatch(4, "IGNORED")

        def end():
            self.assertFalse(self.presence.online(_ONE))
            return {"op": 7}

        socket = _Socket(_HELLO, _ACK, _READY, _CREATE, reply, refresh, end)
        with self.assertRaises(ValueError):
            await self.presence._session(socket, _GUILD, eligible)
        self.assertEqual(2, calls)
        self.assertEqual(1, sum(message["op"] == 8 for message in socket.sent))

    async def test_disabled_during_database_read_does_not_send_ids(self):
        def opted_out():
            os.environ["MTG_DISCORD_PRESENCE"] = "0"
            return {_ONE}

        socket = _Socket(_HELLO, _ACK, _READY, _CREATE)
        await self.presence._session(socket, _GUILD, opted_out)
        self.assertFalse(self.presence.online(_ONE))
        self.assertFalse(any(message["op"] == 8 for message in socket.sent))

    async def test_synchronous_foreign_thread_reads_expire_even_when_worker_stalls(self):
        roster = gateway._Roster(_GUILD)
        query = next(roster.request({_ONE}, 0))
        roster.chunk(_chunk(query["nonce"]), 0)
        self.presence._publish(roster, 1000)
        self.assertTrue(await asyncio.to_thread(self.presence.online, _ONE))
        with patch.dict(os.environ, MTG_DISCORD_GUILD_ID=_FOREIGN):
            self.assertFalse(await asyncio.to_thread(self.presence.online, _ONE))
        self.clock.return_value = gateway._MAX_AGE
        self.assertFalse(await asyncio.to_thread(self.presence.online, _ONE))
