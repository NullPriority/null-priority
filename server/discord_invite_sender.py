"""Discord bot transport for targeted invitations and individual membership checks."""

import json
import math
import os
import re
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.client import HTTPException, HTTPSConnection, HTTPResponse
from typing import Literal


@dataclass(frozen=True, slots=True)
class InviteEvent:
    recipient_id: str
    lobby_url: str
    invite_id: str
    expires_at: str
    sender_id: str = ""
    friend_request: bool = False


@dataclass(frozen=True, slots=True)
class DeliveryResult:
    status: Literal["sent", "retry", "failed"]
    retry_after: float = 0


def valid_snowflake(value: str) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"[1-9][0-9]{16,19}", value) is not None
        and int(value) < 2**64
    )


def _origin() -> str:
    # Only a canonical HTTPS DNS origin. No userinfo, paths, ports, query or fragment.
    value = os.environ.get("MTG_DISCORD_LOBBY_URL", "").removesuffix("/")
    if len(value) > 261 or not re.fullmatch(
        r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", value
    ):
        return ""
    return value


def lobby_url(invite_id: str, *, request: bool = False) -> str:
    """Return a public locator only. Opening it still requires the recipient's session."""
    origin = _origin()
    if not origin or not isinstance(invite_id, str) or not re.fullmatch(r"[a-f0-9]{32}", invite_id):
        return ""
    route = "friend-requests" if request else "invitations"
    return f"{origin}/#/{route}/{invite_id}"


def _token() -> str:
    value = os.environ.get("MTG_DISCORD_BOT_TOKEN", "")
    return value if re.fullmatch(r"[a-zA-Z0-9_.-]+", value) else ""


def configured() -> bool:
    return bool(_token() and valid_snowflake(os.environ.get("MTG_DISCORD_CHANNEL_ID", "")) and _origin())


def _seconds(value: object) -> float:
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return 0
    try:
        seconds = float(value)
    except (ValueError, OverflowError):
        return 0
    return seconds if math.isfinite(seconds) and seconds > 0 else 0


def _result(response: HTTPResponse) -> DeliveryResult:
    delay = _seconds(response.getheader("Retry-After"))
    if response.getheader("X-RateLimit-Remaining") == "0":
        delay = max(delay, _seconds(response.getheader("X-RateLimit-Reset-After")) or 1)
    if response.status == 429:
        try:
            data = json.loads(response.read(8192))
            if isinstance(data, dict):
                delay = max(delay, _seconds(data.get("retry_after")))
        except (OSError, HTTPException, ValueError, RecursionError):
            pass  # A usable header still applies when the error body is unreadable.
        return DeliveryResult("retry", delay or 1)
    if 200 <= response.status < 300:
        return DeliveryResult("sent", delay)
    if response.status == 408 or 500 <= response.status < 600:
        return DeliveryResult("retry", delay)
    return DeliveryResult("failed", delay)


@dataclass(frozen=True, slots=True)
class MembershipResult:
    status: Literal["member", "not_member", "unknown"]
    retry_after: float = 0


def configured_guild() -> str:
    guild = os.environ.get("MTG_DISCORD_GUILD_ID", "")
    return guild if _token() and valid_snowflake(guild) else ""


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Ambiguous response")
    return fields


def _invalid_number(_value: str) -> None:
    raise ValueError("Invalid JSON number")


def _membership_result(response: HTTPResponse, provider_id: str) -> MembershipResult:
    delay = _result(response).retry_after
    unknown = MembershipResult("unknown", delay)
    if response.status not in (200, 404):
        return unknown
    try:
        body = response.read(65537)
        if len(body) > 65536:
            return unknown
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_fields, parse_constant=_invalid_number)
    except (OSError, HTTPException, ValueError, RecursionError):
        return unknown
    if not isinstance(data, dict):
        return unknown
    if response.status == 404:
        if type(data.get("code")) is int and data["code"] == 10007 and "user" not in data:
            return MembershipResult("not_member", delay)
    elif isinstance(data.get("user"), dict) and data["user"].get("id") == provider_id and "code" not in data:
        return MembershipResult("member", delay)
    return unknown


def check_membership(guild: str, provider_id: str) -> MembershipResult:
    """Check only the verified identity, with no redirect, guild enumeration or member list."""
    token = _token()
    if not token or not guild or guild != configured_guild() or not valid_snowflake(provider_id):
        return MembershipResult("unknown")
    try:
        connection = HTTPSConnection("discord.com", timeout=5)
        try:
            connection.request("GET", f"/api/v10/guilds/{guild}/members/{provider_id}", headers={
                "Authorization": f"Bot {token}",
                "User-Agent": "DiscordBot (https://nullpriority.com, 1.0)",
            })
            with connection.getresponse() as response:
                return _membership_result(response, provider_id)
        finally:
            connection.close()
    except (HTTPException, OSError, ValueError):
        return MembershipResult("unknown")


def send_invite(event: InviteEvent) -> DeliveryResult:
    """Attempt one POST. The outbox owns retries and durable delivery state."""
    channel = os.environ.get("MTG_DISCORD_CHANNEL_ID", "")
    token = _token()
    if event.sender_id or event.friend_request:
        return DeliveryResult("failed")
    link = lobby_url(event.invite_id)
    if not (token and valid_snowflake(channel) and valid_snowflake(event.recipient_id)
            and link and event.lobby_url == link):
        return DeliveryResult("failed")
    try:
        expires = datetime.fromisoformat(event.expires_at)
    except (TypeError, ValueError):
        return DeliveryResult("failed")
    if expires.utcoffset() != timedelta(0) or expires <= datetime.now(UTC):
        return DeliveryResult("failed")

    # Encode all 128 bits within Discord's 25-character nonce limit.
    nonce = urlsafe_b64encode(bytes.fromhex(event.invite_id)).decode("ascii").rstrip("=")
    body = json.dumps({
        "content": f"<@{event.recipient_id}> You've been invited to a game\n{link}",
        "allowed_mentions": {"parse": [], "users": [event.recipient_id]},
        "nonce": nonce,
        "enforce_nonce": True,
    }).encode()
    # Direct HTTPSConnection never follows redirects or consults proxy environment variables.
    try:
        connection = HTTPSConnection("discord.com", timeout=5)
        try:
            connection.request("POST", f"/api/v10/channels/{channel}/messages", body, {
                "Authorization": f"Bot {token}",
                "Content-Type": "application/json",
                "User-Agent": "DiscordBot (https://nullpriority.com, 1.0)",
            })
            with connection.getresponse() as response:
                return _result(response)
        finally:
            connection.close()
    except (HTTPException, OSError, ValueError):
        # Transport errors may include private headers. Never log or propagate them.
        return DeliveryResult("retry")
