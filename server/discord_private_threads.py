"""One fresh private thread per notice. No reuse, DMs or public fallback.

Discord moderators with MANAGE_THREADS can view and modify private threads.
No REST preflight can exclude staff intervention during or after delivery.
"""

import json
import os
from base64 import urlsafe_b64encode
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from http.client import HTTPException, HTTPSConnection

from server import discord_invite_sender as sender


def configured() -> bool:
    return (
        os.environ.get("MTG_DISCORD_PRIVATE_THREADS") == "1"
        and bool(sender.configured_guild()) and sender.configured()
    )


def recipient_configured(recipient_id: str) -> bool:
    return configured() and sender.valid_snowflake(recipient_id)


def _request(
    token: str, method: str, path: str, *, body: dict | None = None, read_channel: bool = False,
) -> tuple[sender.DeliveryResult, dict]:
    """Single direct request. Never follow redirects, log headers or expose provider errors."""
    failed = sender.DeliveryResult("failed")
    try:
        connection = HTTPSConnection("discord.com", timeout=5)
        try:
            headers = {
                "Authorization": f"Bot {token}",
                "Content-Type": "application/json",
                "User-Agent": "DiscordBot (https://nullpriority.com, 1.0)",
            }
            payload = json.dumps(body).encode() if body is not None else None
            connection.request(method, "/api/v10/channels/" + path, payload, headers)
            with connection.getresponse() as response:
                result = sender._result(response)
                if result.status != "sent":
                    return result, {}
                failed = sender.DeliveryResult("failed", result.retry_after)
                if response.status != (204 if method == "PUT" else 200):
                    return failed, {}
                if not read_channel:
                    return result, {}
                raw = response.read(65537)
                if len(raw) > 65536:
                    return failed, {}
                data = json.loads(raw.decode("utf-8"), object_pairs_hook=sender._unique_fields,
                                  parse_constant=sender._invalid_number)
                if not isinstance(data, dict) or "code" in data:
                    return failed, {}
                return result, data
        finally:
            connection.close()
    except (HTTPException, OSError):
        return sender.DeliveryResult("retry", failed.retry_after), {}
    except (ValueError, RecursionError):
        return failed, {}


def _private(channel: dict, guild: str, parent: str, count: int) -> bool:
    meta = channel.get("thread_metadata")
    return (
        channel.get("guild_id") == guild and channel.get("parent_id") == parent
        and type(channel.get("type")) is int and channel["type"] == 12
        and isinstance(meta, dict) and meta.get("invitable") is False
        and meta.get("archived") is False and meta.get("locked") is False
        # Supplemental rejection only. Count is approximate. Privacy relies on
        # fresh creation, non-invitability and adding only the verified target.
        and type(channel.get("member_count")) is int and channel["member_count"] == count
    )


def send(
    event: sender.InviteEvent, revalidate: Callable[[], bool], reserve_creation: Callable[[], bool],
) -> sender.DeliveryResult:
    """The outbox durably reserves the irreversible attempt before the first POST."""
    failed = sender.DeliveryResult("failed")
    recipient = event.recipient_id
    if not (recipient_configured(recipient) and sender.valid_snowflake(event.sender_id)
            and recipient != event.sender_id and type(event.friend_request) is bool):
        return failed
    link = sender.lobby_url(event.invite_id, request=event.friend_request)
    if not link or link != event.lobby_url:
        return failed
    try:
        expires = datetime.fromisoformat(event.expires_at)
    except (TypeError, ValueError):
        return failed
    if expires.utcoffset() != timedelta(0):
        return failed

    guild = sender.configured_guild()
    parent = os.environ.get("MTG_DISCORD_CHANNEL_ID", "")
    token = sender._token()

    def authorized() -> bool:
        return (
            expires > datetime.now(UTC) and revalidate() is True and configured()
            and sender.configured_guild() == guild and sender._token() == token
            and os.environ.get("MTG_DISCORD_CHANNEL_ID") == parent
            and sender.lobby_url(event.invite_id, request=event.friend_request) == link
        )

    if not authorized():
        return failed
    result, channel = _request(token, "GET", parent, read_channel=True)
    if result.status != "sent":
        return result
    if (channel.get("guild_id") != guild or channel.get("id") != parent
            or type(channel.get("type")) is not int or channel["type"] != 0
            or not authorized() or reserve_creation() is not True):
        return sender.DeliveryResult("failed", result.retry_after)

    # Distinct routes. Carry every bucket's cooldown into subsequent jobs.
    delay = result.retry_after
    result, created = _request(token, "POST", f"{parent}/threads", read_channel=True, body={
        "name": "Null Priority", "type": 12, "invitable": False, "auto_archive_duration": 60,
    })
    delay = max(delay, result.retry_after)
    thread = created.get("id")
    owner = created.get("owner_id")
    if (result.status != "sent" or not sender.valid_snowflake(thread) or thread == parent
            or not sender.valid_snowflake(owner) or owner in (recipient, event.sender_id)
            or not _private(created, guild, parent, 1) or not authorized()):
        return sender.DeliveryResult("failed", delay)
    result, _ = _request(token, "PUT", f"{thread}/thread-members/{recipient}")
    delay = max(delay, result.retry_after)
    if result.status != "sent":
        return sender.DeliveryResult("failed", delay)

    result, current = _request(token, "GET", thread, read_channel=True)
    delay = max(delay, result.retry_after)
    if (result.status != "sent" or current.get("id") != thread or current.get("owner_id") != owner
            or not _private(current, guild, parent, 2) or not authorized()):
        return sender.DeliveryResult("failed", delay)

    label = "a friend request" if event.friend_request else "a table invitation"
    nonce = urlsafe_b64encode(bytes.fromhex(event.invite_id)).decode("ascii").rstrip("=")
    result, _ = _request(token, "POST", f"{thread}/messages", body={
        "content": f"<@{recipient}> You have {label}.\n{link}",
        "allowed_mentions": {"parse": [], "users": [recipient]},
        "flags": 4,  # SUPPRESS_EMBEDS
        "nonce": ("fr" if event.friend_request else "tb") + nonce,
        "enforce_nonce": True,
    })
    return sender.DeliveryResult("sent" if result.status == "sent" else "failed",
                                 max(delay, result.retry_after))
