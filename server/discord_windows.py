"""Managed Discord credentials. No access on import."""

from __future__ import annotations

import ctypes as ct
from ctypes import wintypes
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING

from . import discord_invite_sender as sender

if TYPE_CHECKING:
    from .app import ServerSettings

_TARGET = "NullPriority_Discord_PrivateTest"
_LIVE = "NullPriority_Discord_Bot"


class _Credential(ct.Structure):
    _fields_ = [
        ("flags", wintypes.DWORD), ("kind", wintypes.DWORD), ("target", ct.c_wchar_p),
        ("comment", ct.c_wchar_p), ("updated", wintypes.FILETIME), ("size", wintypes.DWORD),
        ("data", ct.c_void_p), ("persist", wintypes.DWORD), ("count", wintypes.DWORD),
        ("attributes", ct.c_void_p), ("alias", ct.c_wchar_p), ("username", ct.c_wchar_p),
    ]


def _read(*, production: bool = False) -> str:
    """Read only the named Windows Generic Credential for this service login."""
    target = _LIVE if production else _TARGET
    api = ct.WinDLL("advapi32.dll", winmode=0x800)  # System32 only
    item = ct.POINTER(_Credential)()
    api.CredReadW.argtypes = [ct.c_wchar_p, wintypes.DWORD, wintypes.DWORD, ct.POINTER(type(item))]
    api.CredReadW.restype = wintypes.BOOL
    api.CredFree.argtypes = [ct.c_void_p]
    api.CredFree.restype = None
    if not api.CredReadW(target, 1, 0, ct.byref(item)):  # CRED_TYPE_GENERIC
        raise ValueError("Discord credential unavailable")
    try:
        value = item.contents
        if (value.kind != 1 or value.target != target or value.username != "bot"
                or not value.data or value.size % 2 or not 2 <= value.size <= 1024):
            raise ValueError("Unexpected credential format")
        return ct.wstring_at(value.data, value.size // 2).removesuffix("\x00")
    finally:
        api.CredFree(item)


def configure_test(settings: ServerSettings, recipient: str) -> None:
    """Call before create_app in a separate, approved test launcher. Abort on failure."""
    origin = sender._origin()
    if (os.name != "nt" or not sender.valid_snowflake(recipient)
            or settings.database.resolve() != Path("C:/NullPriority-Private/Discord/trial-data/server.sqlite3")
            or "MTG_DISCORD_BOT_TOKEN" in os.environ or sender._windows_delivery is not None
            or not origin or origin in {"https://nullpriority.com", "https://www.nullpriority.com"}
            or tuple(settings.allowed_origins) != (origin,) or settings.secure_cookies is not True
            or os.environ.get("MTG_DISCORD_GUILD_ID") != "1583926700952256674"
            or os.environ.get("MTG_DISCORD_CHANNEL_ID") != "1584998179823161434"
            or os.environ.get("MTG_DISCORD_PRIVATE_THREADS") != "1"):
        raise RuntimeError("Discord private test configuration refused")
    try:
        value = _read()
        if re.fullmatch(r"[A-Za-z0-9_.-]{1,512}", value):
            sender._windows_delivery = sender._WindowsDelivery(recipient, value)
            return
    except Exception:
        pass
    raise RuntimeError("Discord private test credential unavailable")


def configure_live(*, presence: bool = False) -> None:
    """Explicit call on a protected production launch only, before create_app."""
    if (os.name != "nt" or sender._windows_delivery is not None or type(presence) is not bool
            or any(key.startswith("MTG_DISCORD_") for key in os.environ)):
        raise RuntimeError("Conflicting Discord activation")
    try:
        value = _read(production=True)
        if re.fullmatch(r"[A-Za-z0-9_.-]{1,512}", value):
            os.environ.update(
                MTG_DISCORD_GUILD_ID="1583926700952256674",
                MTG_DISCORD_CHANNEL_ID="1584998179823161434",
                MTG_DISCORD_PRIVATE_THREADS="1",
                MTG_DISCORD_LOBBY_URL="https://nullpriority.com",
                MTG_DISCORD_PRESENCE="1" if presence else "0",
            )
            sender._windows_delivery = sender._WindowsDelivery(None, value)
            return
    except Exception:
        pass
    raise RuntimeError("Discord production credential unavailable")
