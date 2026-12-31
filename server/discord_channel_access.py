"""Evaluate a single notification recipient's access to the private thread's parent."""

from __future__ import annotations

import re

from .discord_invite_sender import valid_snowflake

_ADMINISTRATOR = 1 << 3
_VIEW_CHANNEL = 1 << 10
_CHANNEL_OBFUSCATED = 1 << 17


def _permissions(value: object) -> int | None:
    # API v10 bitsets are decimal strings. Leave room for new high bits while
    # bounding integer parsing independently of the transport's response cap.
    if not isinstance(value, str) or not re.fullmatch(r"0|[1-9][0-9]{0,127}", value):
        return None
    return int(value)


def can_view_parent(guild_id: str, recipient_id: str, member: dict, roles: list, channel: dict) -> bool:
    """Require affirmative VIEW_CHANNEL evidence from three verified REST responses.

    The caller pins the requested channel ID and both guild-scoped URLs. These
    responses do not establish guild ownership, so never infer an owner bypass.
    """
    if not (valid_snowflake(guild_id) and valid_snowflake(recipient_id) and guild_id != recipient_id
            and isinstance(member, dict) and isinstance(roles, list) and isinstance(channel, dict)):
        return False
    user = member.get("user")
    assigned = member.get("roles")
    if (not isinstance(user, dict) or user.get("id") != recipient_id
            or member.get("guild_id", guild_id) != guild_id or member.get("pending", False) is not False
            or not isinstance(assigned, list) or not all(valid_snowflake(role) for role in assigned)):
        return False
    member_roles = set(assigned)
    if guild_id in member_roles or len(member_roles) != len(assigned):
        return False

    overwrites = channel.get("permission_overwrites")
    flags = channel.get("flags", 0)
    if (not valid_snowflake(channel.get("id")) or channel.get("guild_id") != guild_id
            or type(channel.get("type")) is not int or channel["type"] != 0
            or type(flags) is not int or flags < 0 or flags & _CHANNEL_OBFUSCATED
            or not isinstance(overwrites, list)):
        return False

    known_roles: set[str] = set()
    base = 0
    for role in roles:
        if not isinstance(role, dict) or role.get("guild_id", guild_id) != guild_id:
            return False
        role_id = role.get("id")
        bits = _permissions(role.get("permissions"))
        if (not valid_snowflake(role_id) or role_id == recipient_id
                or role_id in known_roles or bits is None):
            return False
        known_roles.add(role_id)
        if role_id == guild_id or role_id in member_roles:
            base |= bits
    if guild_id not in known_roles or not member_roles <= known_roles:
        return False

    # Discord applies @everyone, then all matching roles together, then the
    # member. An allow wins over a deny from another role at the same level.
    seen: set[str] = set()
    denies = [0, 0, 0]
    allows = [0, 0, 0]
    for overwrite in overwrites:
        if not isinstance(overwrite, dict):
            return False
        target, kind = overwrite.get("id"), overwrite.get("type")
        allow, deny = _permissions(overwrite.get("allow")), _permissions(overwrite.get("deny"))
        if (not valid_snowflake(target) or target in seen or type(kind) is not int or kind not in (0, 1)
                or allow is None or deny is None or allow & deny):
            return False
        seen.add(target)
        if kind == 0:
            if target not in known_roles:
                return False
            if target != guild_id and target not in member_roles:
                continue
            layer = 0 if target == guild_id else 1
        else:
            if target in known_roles:
                return False
            if target != recipient_id:
                continue
            layer = 2
        denies[layer] |= deny
        allows[layer] |= allow

    if base & _ADMINISTRATOR:
        return True
    for deny, allow in zip(denies, allows):
        base = (base & ~deny) | allow
    return bool(base & _VIEW_CHANNEL)
