"""Read-only Antigravity Desktop child observations. This is not a launcher.

The controller selects the local account. There is no dispatch-selected filename,
tool-output parser or JSON alternative. Reject unfamiliar host layouts.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from urllib.parse import unquote, urlsplit

HOST = "antigravity"
MODEL = "gemini-helium"
# These are actual Desktop usage/model identifiers, *not* model names to infer
# from preferences. Admission requires all independent fields to agree.
_VARIANTS = {1556: ("high", b"gemini-helium-high", b"Gemini Helium (High)"),
             1557: ("medium", b"gemini-helium-medium", b"Gemini Helium (Medium)"),
             1558: ("low", b"gemini-helium-low", b"Gemini Helium (Low)")}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def _uuid(value):
    require(isinstance(value, str) and re.fullmatch(
        r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}", value
    ) and value.replace("-", "").strip("0"), "invalid Antigravity identifier")
    return value


def _home():
    path = Path.home() / ".gemini" / "antigravity"
    require(path.resolve(strict=True) == path, "redirected Antigravity profile")
    return path


def require_channel(parent):
    """Only Antigravity's own agentapi environment can admit new work."""
    _uuid(parent)
    require(os.environ.get("ANTIGRAVITY_LS_ADDRESS"), "no native Antigravity launch channel")
    api = _home() / "bin" / ("agentapi.bat" if os.name == "nt" else "agentapi")
    require(api.resolve(strict=True) == api and api.is_file(), "missing host agentapi")
    try:
        def call(*args):
            return subprocess.run([str(api), *args], stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=10, check=True).stdout
        require(b"new-conversation" in call("--help"), "missing native launch command")
        info = json.loads(call("get-conversation-metadata", parent))
        require(isinstance(info, dict) and info and "error" not in info
                and info.get("conversation_id", info.get("conversationId")) == parent,
                "host cannot confirm the parent conversation")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise ValueError("Antigravity launch channel unavailable") from exc


def _fields(blob):
    """Bounded protobuf wire reader. Duplicate queried singular fields fail closed."""
    require(type(blob) is bytes and 0 < len(blob) <= 32 * 1024 * 1024, "invalid native record")
    pos = 0

    def number():
        nonlocal pos
        result = 0
        for shift in range(0, 70, 7):
            require(pos < len(blob), "truncated varint")
            byte = blob[pos]
            pos += 1
            result |= (byte & 127) << shift
            if byte < 128:
                require(result < 1 << 64, "oversized varint")
                return result
        raise ValueError("invalid varint")

    while pos < len(blob):
        tag = number()
        field, wire = tag >> 3, tag & 7
        require(0 < field < 1 << 29 and wire in (0, 1, 2, 5), "unsupported native record")
        if wire == 0:
            value = number()
        else:
            size = number() if wire == 2 else (8 if wire == 1 else 4)
            require(size <= len(blob) - pos, "truncated native field")
            value = blob[pos:pos + size] if wire == 2 else None
            pos += size
        yield field, value


def _get(blob, *path, default=None):
    for step in path:
        values = [value for field, value in _fields(blob) if field == step]
        if not values and default is not None:
            return default
        require(len(values) == 1 and values[0] is not None, "missing or ambiguous native field")
        blob = values[0]
    return blob


def _open(path):
    require(path.is_file() and path.resolve(strict=True) == path, "missing or redirected native database")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("BEGIN")
    return db


def _one(connection, sql, args=()):
    rows = connection.execute(sql, args).fetchmany(2)
    require(len(rows) == 1, "ambiguous or missing native observation")
    return rows[0]


def _workspace(value):
    paths = json.loads(value)
    require(type(paths) is list and len(paths) == 1, "ambiguous native workspace")
    url = urlsplit(paths[0])
    require(url.scheme == "file" and not any((url.netloc, url.query, url.fragment)), "nonlocal workspace")
    path = unquote(url.path)
    if os.name == "nt" and re.match(r"^/[a-zA-Z]:/", path):
        path = path[1:]
    require(Path(path).is_absolute(), "missing native workspace")
    return str(Path(path).resolve(strict=True))


def _read(summary, db, agent, invocation, parent):
    status, active, killed, count, spaces, owner = _one(summary, """
        SELECT status,not_fully_idle,killed,step_count,workspace_uris,parent_conversation_id
        FROM conversation_summaries WHERE conversation_id=?""", (agent,))
    require(status == "CASCADE_RUN_STATUS_IDLE" and active == killed == 0 and owner == parent
            and type(count) is int and 2 <= count <= 100000, "incomplete or foreign native conversation")
    trajectory, cascade, kind, source = _one(db, """
        SELECT trajectory_id,cascade_id,trajectory_type,source FROM trajectory_meta""")
    require(cascade == agent and kind == 4 and source == 1, "wrong Antigravity child")
    identity = _uuid(trajectory).encode()
    model = request = response = None
    first = last = generated = 0
    for index, row in enumerate(db.execute("""
            SELECT idx,step_type,status,metadata,step_format,has_subtrajectory,length(error_details)
            FROM steps ORDER BY idx""")):
        idx, step, state, meta, fmt, nested, error = row
        require(idx == index < count and step in (101, 15, 132) and state == 3 and not fmt
                and not nested and not error, "incomplete or unsupported native step")
        require(_get(meta, 12) == invocation.encode() and _get(meta, 20, 1) == identity
                and _get(meta, 20, 4) == agent.encode() and _get(meta, 20, 2, default=0) == idx,
                "wrong native invocation or trajectory")
        if idx == 0 or idx == count - 1:
            payload, = _one(db, "SELECT step_payload FROM steps WHERE idx=?", (idx,))
            require(_get(payload, 1) == step and _get(payload, 4) == 3
                    and _get(payload, 5) == meta, "contradictory step envelope")
        if idx == 0:
            require(step == 101 and _get(meta, 3) == 5 and _get(meta, 40, 1) == parent.encode()
                    and _get(payload, 114, 3) == b"agent_message", "wrong native request origin")
            request = _get(payload, 114, 2, 10, 1)
            require(type(request) is bytes and request and request in _get(payload, 114, 1),
                    "wrong native request")
            first = _get(meta, 1, 1) * 10**9 + _get(meta, 1, 2, default=0)
        else:
            require(step != 101 and _get(meta, 3) == 2, "additional native request")
            code = _get(meta, 11)
            require(code in _VARIANTS and model in (None, code), "unknown or changed native model")
            model = code
            if step == 15:
                require(_get(meta, 9, 1) == code and _get(meta, 20, 3, default=0) == generated,
                        "ambiguous model usage")
                generated += 1
        if idx == count - 1:
            require(step == 15 and _get(payload, 20, 12) == 2, "missing native completion")
            response = _get(payload, 20, 1)
            require(type(response) is bytes and response.strip() and response == _get(payload, 20, 8),
                    "inconsistent final response")
            last = idx
    require(last == count - 1 and generated, "missing terminal generation")
    expected = _VARIANTS[model]
    total, = _one(db, "SELECT count(*) FROM gen_metadata")
    require(total == generated, "generation count differs")
    for index, (idx, data) in enumerate(db.execute("SELECT idx,data FROM gen_metadata ORDER BY idx")):
        require(idx == index and _get(data, 4) == invocation.encode(), "unrelated generation")
        # The host compacts older rows, retaining model and variant in
        # each generation and retaining the full selection on the last row.
        require(_get(data, 1, 19) == b"gemini-4-helium" and _get(data, 1, 21) == expected[2],
                "native model/effort disagreement")
        if index == total - 1 or any(field == 3 for field, _ in _fields(data)):
            require(_get(data, 3, 1) == model and _get(data, 3, 28) == expected[1],
                    "native selection differs from measured usage")
    return dict(provider="gemini", host=HOST, model_id=MODEL, effort=expected[0], agent_id=agent,
                invocation_id=invocation, parent_id=parent, trajectory_id=trajectory, completed=True,
                workspace=_workspace(spaces), started_ns=first, generations=generated,
                request_sha256=hashlib.sha256(request).hexdigest(),
                response_sha256=hashlib.sha256(response).hexdigest())


def observe(agent, invocation, parent):
    """Read the actual local host. No supplied observation or arbitrary DB path."""
    try:
        require(len({_uuid(k) for k in (agent, invocation, parent)}) == 3, "repeated native identifier")
        home = _home()
        with closing(_open(home / "conversation_summaries.db")) as summary, closing(
                _open(home / "conversations" / (agent + ".db"))) as db:
            return _read(summary, db, agent, invocation, parent)
    except (sqlite3.Error, OSError, IndexError, UnicodeError, TypeError, KeyError, OverflowError) as exc:
        raise ValueError("native Antigravity evidence unavailable") from exc
