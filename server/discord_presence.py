"""Optional live Discord status for eligible invite recipients. No durable state."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from heapq import nsmallest
from itertools import batched
import json
import logging
import math
import os
from random import random
from threading import Lock
from time import monotonic
from uuid import uuid4

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from . import discord_invite_sender as sender

_URL = "wss://gateway.discord.gg/?v=10&encoding=json"
_INTENTS = (1 << 0) | (1 << 8)  # GUILDS and GUILD_PRESENCES only
_MAX_TRACKED = 500
_REFRESH = 30
_REPLY_TIMEOUT = 10
_MAX_AGE = 45
_FATAL_CLOSE = {4004, 4010, 4011, 4012, 4013, 4014}
# WebSocket frame debugging must never print IDENTIFY or unsolicited activities.
_QUIET = logging.Logger("nullpriority.discord.presence")
_QUIET.disabled = True
_QUIET.propagate = False


def configured() -> bool:
    return os.environ.get("MTG_DISCORD_PRESENCE") == "1" and bool(sender.configured_guild())


class _Gateway(connect):
    def process_redirect(self, exc):
        return exc  # Never send the bot credential to a redirect destination.


def _decode(raw: str) -> dict:
    if not isinstance(raw, str):
        raise ValueError
    frame = json.loads(raw, object_pairs_hook=sender._unique_fields, parse_constant=sender._invalid_number)
    if not isinstance(frame, dict) or type(frame.get("op")) is not int:
        raise ValueError
    return frame


async def _send(socket, op: int, data) -> None:
    raw = json.dumps({"op": op, "d": data}, separators=(",", ":"))
    if len(raw) > 4096:  # json.dumps defaults to ASCII.
        raise ValueError
    async with asyncio.timeout(4):
        await socket.send(raw)


def _user(row) -> str:
    user = row.get("user") if isinstance(row, dict) else None
    if not isinstance(user, dict) or not sender.valid_snowflake(user.get("id")):
        raise ValueError
    return user["id"]


def _eligible_member(row: dict, guild: str) -> bool:
    roles = row.get("roles")
    return (
        row.get("guild_id", guild) == guild and row.get("pending", False) is False
        and row["user"].get("bot", False) is False and row["user"].get("system", False) is False
        and isinstance(roles, list) and all(sender.valid_snowflake(role) for role in roles)
        and len(roles) == len(set(roles)) and guild not in roles
    )


class _Roster:
    """One connection's bounded, nonce-bound membership proofs."""

    def __init__(self, guild: str):
        self.guild = guild
        self.available = False
        self.pending: dict[str, set[str]] = {}
        self.verified: dict[str, float] = {}
        self.online: set[str] = set()
        self.superseded: set[str] = set()
        self.poll_at = self.expire_at = math.inf

    def forget(self, ids: set[str]) -> None:
        self.online.difference_update(ids)
        for uid in ids:
            self.verified.pop(uid, None)

    def reset(self) -> None:
        self.pending.clear()
        self.superseded.clear()
        self.verified.clear()
        self.online.clear()
        self.expire_at = math.inf

    def request(self, ids: set[str], now: float):
        self.forget(self.verified.keys() - ids)
        self.pending.clear()
        self.superseded.clear()
        self.poll_at = now + _REFRESH
        self.expire_at = now + _REPLY_TIMEOUT if ids else math.inf
        for batch in batched(sorted(ids), 100):
            nonce = uuid4().hex
            self.pending[nonce] = set(batch)
            # No query or prefix, even when the supplied set is empty.
            yield {"guild_id": self.guild, "user_ids": list(batch), "presences": True, "nonce": nonce}

    def expire(self) -> None:
        for ids in self.pending.values():
            self.forget(ids)
        self.pending.clear()
        self.superseded.clear()
        self.expire_at = math.inf

    def chunk(self, data: dict, now: float) -> None:
        nonce = data.get("nonce")
        if data.get("guild_id") != self.guild or not isinstance(nonce, str) or nonce not in self.pending:
            return
        requested = self.pending.pop(nonce)
        self.forget(requested)
        if (now >= self.expire_at or type(data.get("chunk_count")) is not int or data["chunk_count"] != 1
                or type(data.get("chunk_index")) is not int or data["chunk_index"] != 0):
            return
        # Up to 100 specific users fit in one chunk. Missing, contradictory
        # or unverified rows can never establish positive presence.
        members, statuses = data.get("members"), data.get("presences")
        missing = data.get("not_found", [])
        if not all(isinstance(rows, list) and len(rows) <= 100 for rows in (members, statuses, missing)):
            return
        if not all(sender.valid_snowflake(uid) and uid in requested for uid in missing):
            return
        seen = set(missing)
        valid: set[str] = set()
        for member in members:
            uid = _user(member)
            if uid not in requested or uid in seen:
                return
            seen.add(uid)
            if _eligible_member(member, self.guild):
                valid.add(uid)
        seen.clear()
        active = set()
        for status in statuses:
            uid = _user(status)
            if uid in seen or uid not in requested or status.get("guild_id", self.guild) != self.guild:
                return
            seen.add(uid)
            if uid in valid and status.get("status") == "online":
                active.add(uid)
        self.verified.update(dict.fromkeys(valid, now + _MAX_AGE))
        self.online.update(active - self.superseded)

    def dispatch(self, event: str, data: dict, now: float) -> None:
        if event in {"GUILD_CREATE", "GUILD_DELETE"} and data.get("id") == self.guild:
            # Never use, retain, or enumerate the unsolicited initial member list.
            self.reset()
            self.available = event == "GUILD_CREATE" and data.get("unavailable", False) is False
            self.poll_at = now if self.available else math.inf
        elif event == "RATE_LIMITED" and data.get("opcode") == 8:
            self.reset()
            delay = data.get("retry_after")
            if type(delay) not in (float, int) or not math.isfinite(delay) or delay <= 0:
                raise ValueError
            self.poll_at = now + max(delay, _REFRESH) if self.available else math.inf
        elif self.available and event == "GUILD_MEMBERS_CHUNK":
            self.chunk(data, now)
        elif self.available and event == "PRESENCE_UPDATE":
            if sender.valid_snowflake(data.get("guild_id")) and data["guild_id"] != self.guild:
                return
            uid = _user(data)
            if data.get("guild_id") == self.guild and self.verified.get(uid, 0) > now and data.get("status") == "online":
                self.online.add(uid)
            else:
                self.online.discard(uid)
                # An older in-flight lookup must never resurrect a later offline event.
                if any(uid in ids for ids in self.pending.values()):
                    self.superseded.add(uid)


class Presence:
    """A single optional background client per store; synchronous reads never do I/O."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._guild = ""
        self._online: dict[str, float] = {}
        self._running = False

    def online(self, provider_id: str) -> bool:
        if not sender.valid_snowflake(provider_id) or not configured():
            return False
        with self._lock:
            return self._guild == sender.configured_guild() and self._online.get(provider_id, 0) > monotonic()

    def _clear(self) -> None:
        with self._lock:
            self._guild = ""
            self._online.clear()

    def _publish(self, roster: _Roster, health_deadline: float) -> None:
        current = {uid: min(roster.verified[uid], health_deadline) for uid in roster.online}
        with self._lock:
            self._guild = roster.guild
            self._online = current

    async def _session(self, socket, guild: str, eligible: Callable[[], set[str]]) -> None:
        async with asyncio.timeout(10):
            hello = _decode(await socket.recv())
        if hello["op"] != 10 or not isinstance(hello.get("d"), dict):
            raise ValueError
        milliseconds = hello["d"].get("heartbeat_interval")
        if type(milliseconds) is not int or not 1000 <= milliseconds <= 120000:
            raise ValueError
        interval = milliseconds / 1000
        next_beat = monotonic() + interval * random()
        awaiting = False
        healthy_until = 0.0
        sequence = None
        ready = False
        startup = monotonic() + 60
        roster = _Roster(guild)
        if not configured() or sender.configured_guild() != guild:
            return
        await _send(socket, 2, {
            "token": sender._token(), "intents": _INTENTS, "large_threshold": 50,
            "properties": {"os": os.name, "browser": "Null Priority", "device": "Null Priority"},
        })

        while configured() and sender.configured_guild() == guild:
            now = monotonic()
            if now >= startup:
                raise TimeoutError
            if now >= next_beat:
                if awaiting:
                    raise TimeoutError
                await _send(socket, 1, sequence)
                awaiting = True
                next_beat = monotonic() + interval
            if now >= roster.expire_at:
                roster.expire()
            if now >= roster.poll_at:
                try:
                    async with asyncio.timeout(3):
                        candidates = await asyncio.to_thread(eligible)
                    if not isinstance(candidates, set):
                        raise ValueError
                    ids = set(nsmallest(_MAX_TRACKED, filter(sender.allowed_recipient, candidates)))
                    del candidates
                except Exception:
                    # A failed lookup must not prolong an old invitation entitlement.
                    roster.reset()
                    ids = set()
                if not configured() or sender.configured_guild() != guild:
                    return
                for request in roster.request(ids, monotonic()):
                    await _send(socket, 8, request)
            self._publish(roster, healthy_until)
            deadline = min(startup, next_beat, roster.poll_at, roster.expire_at)
            try:
                async with asyncio.timeout(max(0, deadline - monotonic())) as wait:
                    frame = _decode(await socket.recv())
            except TimeoutError:
                if not wait.expired():
                    raise
                continue
            op = frame["op"]
            if op == 11:
                if awaiting:
                    healthy_until = next_beat + interval
                    awaiting = False
            elif op == 1:
                await _send(socket, 1, sequence)
                if not awaiting:
                    next_beat = monotonic() + interval
                    awaiting = True
            elif op == 0:
                number = frame.get("s")
                event = frame.get("t")
                if (type(number) is not int or number < 0 or sequence is not None and number != sequence + 1
                        or not isinstance(event, str) or not isinstance(frame.get("d"), dict)):
                    raise ValueError
                sequence = number
                if not ready:
                    if event != "READY" or frame["d"].get("v") != 10:
                        raise ValueError
                    ready = True
                    startup = math.inf
                else:
                    roster.dispatch(event, frame["d"], monotonic())
            else:
                # Reconnect/invalid-session and unexpected frames discard all
                # results. Never replay a previous connection's presence.
                raise ValueError
            del frame

    async def run(self, eligible: Callable[[], set[str]]) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
        failures = 0
        try:
            while configured() and failures < 6:
                guild = sender.configured_guild()
                started = monotonic()
                try:
                    async with _Gateway(
                        _URL, proxy=None, compression=None, ping_interval=None,
                        open_timeout=10, close_timeout=2, max_size=2**21, max_queue=4, logger=_QUIET,
                    ) as socket:
                        try:
                            await self._session(socket, guild, eligible)
                        finally:
                            self._clear()
                except ConnectionClosed as exc:
                    if exc.rcvd is not None and exc.rcvd.code in _FATAL_CLOSE:
                        return
                except Exception:
                    # Never propagate provider payloads, connection errors or secrets.
                    pass
                if not configured():
                    return
                # No session token retention. Bound fresh IDENTIFY attempts,
                # even during a sustained transport outage or malformed stream.
                failures = 1 if monotonic() - started >= 900 else failures + 1
                if failures < 6:
                    await asyncio.sleep(min(300, 10 * 2 ** (failures - 1)) + random())
        finally:
            self._clear()
            with self._lock:
                self._running = False
