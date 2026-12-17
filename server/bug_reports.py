"""Durable player reports published outside the serialized match command path."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import json
import logging
import os
import re
from time import time
from typing import Any, Literal, TYPE_CHECKING
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import Depends, FastAPI, HTTPException
from pydantic import Field

from .game_stream_routes import scoped_game_packet
from .request_auth import StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound, utc_now


_LOG = logging.getLogger(__name__)
_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_TERMINAL = ("complete", "aborted")
_REPORT_MARKER = re.compile(r"<!-- null-priority-report:([0-9a-f]{32}) -->")
_RECONCILE_SECONDS = 60


if TYPE_CHECKING:
    from .app import ServerRuntime
else:
    ServerRuntime = Any


class ReportContext(StrictModel):
    # Only stable UI labels, never URLs, route parameters, text scraped from
    # the screen, browser fingerprints, raw requests or projected card data.
    section: Literal["lobby", "public", "invite", "ai-games", "practice", "tutorials", "administration",
                     "replay-chapter", "replay-playlists", "shared-replay-playlist", "recap", "watch",
                     "decks", "discover-decks", "owned-decks", "new-deck", "deck", "deck-artwork",
                     "profile", "profiles", "player", "room", "game", "gallery"]
    view: Literal["cards", "runs", "advanced", "upload", "visual", "transfer", "settings", "style",
                  "accounts", "roles", "permissions", "matches", "artwork", "performance", "dashboard",
                  "tokens", "gameplay", "board", "editor", "match", "spectator", "practice", "tutorial",
                  "host", "player"] | None = None
    display: Literal["tabletop", "classic"]
    viewport: Literal["phone", "tablet", "desktop"]
    observed_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
    revision: int | None = Field(default=None, ge=0, le=2**53 - 1, strict=True)
    command_count: int | None = Field(default=None, ge=0, le=2**53 - 1, strict=True)
    turn: int | None = Field(default=None, ge=0, le=2**53 - 1, strict=True)


class PlayerBugReport(StrictModel):
    report_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    title: str = Field(min_length=3, max_length=100)
    description: str = Field(min_length=5, max_length=3000)
    game_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    room_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    context: ReportContext | None = None
    client_build: str = Field(default="", max_length=80, pattern=r"^[A-Za-z0-9_.+ -]*$")


def initialize_bug_reports(connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS player_bug_reports (
            id TEXT PRIMARY KEY, guest_id TEXT NOT NULL, game_id TEXT, room_id TEXT,
            title TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued', issue_number INTEGER
        )
    """)
    if "room_id" not in {row[1] for row in connection.execute("PRAGMA table_info(player_bug_reports)")}:
        connection.execute("ALTER TABLE player_bug_reports ADD COLUMN room_id TEXT")
    connection.execute("CREATE INDEX IF NOT EXISTS player_bug_reports_queue ON player_bug_reports(status, created_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS player_bug_reports_guest ON player_bug_reports(guest_id, created_at)")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS player_bug_report_cooldown (
            id INTEGER PRIMARY KEY CHECK (id = 1), retry_at REAL NOT NULL, attempts INTEGER NOT NULL
        )
    """)


def _settings() -> tuple[str, str] | None:
    token = os.environ.get("QUORUNE_BUG_REPORT_GITHUB_TOKEN")
    repository = os.environ.get("QUORUNE_BUG_REPORT_REPOSITORY", "NullPriority/null-priority")
    return (repository, token) if token and _REPOSITORY.fullmatch(repository) else None


def _report_prefix(report: PlayerBugReport) -> str:
    description = "\n".join("> " + line for line in report.description.strip().splitlines())
    location = ""
    if report.context:
        context = report.context
        path = context.section + (" / " + context.view if context.view else "")
        location = (f"- Screen: {path} ({context.display}, {context.viewport})\n"
                    f"- Observed: {context.observed_at}\n")
        if context.revision is not None:
            location += f"- Observed revision: {context.revision}\n"
        if context.turn is not None:
            location += f"- Observed turn: {context.turn}\n"
        if context.command_count is not None:
            location += f"- Observed command count: {context.command_count}\n"
    return (
        "## What happened\n\n" + description + "\n\n## Game context\n\n"
        + f"- Browser build: {report.client_build or 'Unavailable'}\n" + location
    )


def _body(report: PlayerBugReport, game: dict[str, Any] | None, server_build: str) -> str:
    metadata = [f"- Server build: {server_build}", f"- Report reference: `{report.report_id}`"]
    if game:
        metadata.extend(f"- {title}: {game[field]}" for field, title in (
            ("format_profile", "Format"), ("turn_sequence", "Turn"), ("active_player", "Active seat"),
            ("phase", "Phase"), ("step", "Step"), ("state_revision", "Revision"), ("commands", "Commands"),
        ) if game.get(field) is not None)
        metadata.append(f"- Reporter: {'Seat ' + game['seat'] if game.get('seat') else 'Spectator'}")
    # Never copy raw events, payloads, decisions or player identifiers into a public issue.
    public = [event for event in (game or {}).get("report_events", [])
              if isinstance(event, dict) and event.get("pub") is True]
    diagnostics = {
        "version": 2, "received_at": utc_now(),
        "screen": report.context.model_dump(exclude_none=True) if report.context else None,
        "server_build": server_build, "browser_build": report.client_build,
        "match": {key: game[key] for key in ("format_profile", "turn_sequence", "active_player",
                  "phase", "step", "state_revision", "seat", "commands") if game and key in game},
        "recent_public_actions": [
            # A publicly visible summary can still contain a player name or chat text.
            {"event": event["id"] if type(event.get("id")) is int else None,
             "action": event["c"] if isinstance(event.get("c"), str)
             and re.fullmatch(r"[a-z][a-z0-9_.-]{0,79}", event["c"]) else None,
             "seat": event.get("a") if event.get("a") in ("A", "B", "C", "D") else None}
            for event in public[-16:]
        ],
    }
    diagnostic_text = json.dumps(diagnostics, ensure_ascii=False, indent=2).replace("`", "\\u0060").replace("@", "\\u0040")
    metadata.extend(["", "<details><summary>Report diagnostics</summary>", "", "```json",
                     diagnostic_text, "```", "", "</details>"])
    return (
        _report_prefix(report) + "\n".join(metadata)
        + f"\n\n<!-- null-priority-report:{report.report_id} -->"
    )


def enqueue_report(store: ServerStore, guest_id: str, report: PlayerBugReport, body: str,
                   *, room_id: str | None = None) -> None:
    if report.game_id and report.room_id:
        raise HTTPException(422, detail="Supply only one match or room reference")
    room_id = report.room_id or room_id
    with store._connection(write=True) as db:
        existing = db.execute(
            "SELECT guest_id, game_id, room_id, title, body FROM player_bug_reports WHERE id=?", (report.report_id,),
        ).fetchone()
        if existing is not None:
            if (
                (existing["guest_id"], existing["game_id"], existing["room_id"], existing["title"])
                != (guest_id, report.game_id, room_id, report.title.strip())
                or not existing["body"].startswith(_report_prefix(report))
            ):
                raise StoreConflict("The report identifier is already in use")
            return
        if report.room_id and not db.execute(
            "SELECT 1 FROM room_members WHERE room_id=? AND guest_id=?", (report.room_id, guest_id)
        ).fetchone():
            raise StoreForbidden("Guest is not a room member")
        count, = db.execute(
            "SELECT count(*) FROM player_bug_reports WHERE guest_id=? AND julianday(created_at) >= julianday('now', '-1 day')",
            (guest_id,),
        ).fetchone()
        if count >= 5:
            raise HTTPException(429, detail="You can submit another report tomorrow")
        db.execute("""
            INSERT INTO player_bug_reports(id,guest_id,game_id,room_id,title,body,created_at) VALUES (?,?,?,?,?,?,?)
        """, (report.report_id, guest_id, report.game_id, room_id, report.title.strip(), body, utc_now()))


def _claim_report(store: ServerStore):
    with store._connection() as db:
        report = db.execute("""
            SELECT r.id, r.title, r.body FROM player_bug_reports r LEFT JOIN games g ON g.game_id=r.game_id
            WHERE r.status='queued' AND (r.game_id IS NULL OR g.status IN (?,?))
            AND NOT EXISTS (SELECT 1 FROM player_bug_report_cooldown WHERE retry_at>?)
            ORDER BY r.created_at, r.id LIMIT 1
        """, (*_TERMINAL, time())).fetchone()
    if report is None:
        return None
    with store._connection(write=True) as db:
        claimed = db.execute("""
            UPDATE player_bug_reports SET status='publishing' WHERE id=? AND status='queued' AND
            (game_id IS NULL OR EXISTS (SELECT 1 FROM games WHERE game_id=player_bug_reports.game_id AND status IN (?,?)))
            AND NOT EXISTS (SELECT 1 FROM player_bug_report_cooldown WHERE retry_at>?)
        """, (report["id"], *_TERMINAL, time())).rowcount
    return report if claimed else None


def _github_issues(repository: str, token: str, *, body: dict | None = None, query: dict | None = None):
    request = Request(
        "https://api.github.com/repos/" + repository + "/issues" + ("?" + urlencode(query) if query else ""),
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json",
            "User-Agent": "Null-Priority-Bug-Reports",
        },
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def _pause_rate_limited_publisher(store: ServerStore, error: HTTPError, report_id: str | None = None) -> bool:
    if error.code not in {403, 429}:
        return False
    headers = error.headers or {}
    retry_after = headers.get("Retry-After", "")
    remaining = headers.get("X-RateLimit-Remaining")
    reset_at = headers.get("X-RateLimit-Reset", "") if remaining == "0" else ""
    if error.code == 403 and not (remaining == "0" or retry_after):
        if error.fp is None or b"secondary rate limit" not in error.read(16_384).lower():
            return False
    now = time()
    requested = [
        float(value) + offset for value, offset in ((retry_after, now), (reset_at, 0))
        if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 12
    ]
    with store._connection(write=True) as db:
        previous = db.execute("SELECT retry_at, attempts FROM player_bug_report_cooldown WHERE id=1").fetchone()
        attempts = min(previous["attempts"] + 1, 6) if previous is not None else 1
        fallback = now + 60 * 2 ** (attempts - 1)
        retry_at = max([now + 1, *requested]) if requested and attempts == 1 else max([fallback, *requested])
        if previous is not None:
            retry_at = max(retry_at, previous["retry_at"])
        db.execute("""
            INSERT INTO player_bug_report_cooldown(id,retry_at,attempts) VALUES (1,?,?)
            ON CONFLICT(id) DO UPDATE SET retry_at=excluded.retry_at, attempts=excluded.attempts
        """, (retry_at, attempts))
        if report_id is not None:
            db.execute("UPDATE player_bug_reports SET status='queued' WHERE id=? AND status='publishing'", (report_id,))
    return True


def _publish_report(store: ServerStore, repository: str, token: str) -> bool:
    report = _claim_report(store)
    if report is None:
        return False
    try:
        issue_number = _github_issues(repository, token, body={"title": report["title"], "body": report["body"]})["number"]
        if type(issue_number) is not int or issue_number < 1:
            raise ValueError("Invalid issue result")
    except (KeyError, OSError, TypeError, ValueError) as exc:
        if isinstance(exc, HTTPError) and _pause_rate_limited_publisher(store, exc, report["id"]):
            return False
        # A lost response may mean GitHub created the issue. The persisted
        # claim and public marker allow reconciliation without a duplicate POST.
        _LOG.warning("A player report needs reconciliation (%s)", report["id"])
        return True
    with store._connection(write=True) as db:
        db.execute("UPDATE player_bug_reports SET status='published', issue_number=? WHERE id=?",
                   (issue_number, report["id"]))
        db.execute("DELETE FROM player_bug_report_cooldown WHERE retry_at<=?", (time(),))
    return True


def _reconcile_reports(store: ServerStore, repository: str, token: str) -> None:
    with store._connection() as db:
        pending = {row["id"]: row for row in db.execute(
            """SELECT id, created_at, body FROM player_bug_reports WHERE status='publishing'
               AND NOT EXISTS (SELECT 1 FROM player_bug_report_cooldown WHERE retry_at>?)""",
            (time(),),
        )}
    if not pending:
        return
    since = datetime.fromisoformat(min(row["created_at"] for row in pending.values())) - timedelta(seconds=1)
    query = {"state": "all", "since": since.strftime("%Y-%m-%dT%H:%M:%SZ"), "per_page": 100, "page": 1}
    while pending:
        try:
            issues = _github_issues(repository, token, query=query)
        except HTTPError as exc:
            if _pause_rate_limited_publisher(store, exc):
                return
            raise
        if not isinstance(issues, list):
            raise ValueError("Invalid issue list")
        found = {}
        for issue in issues:
            if not isinstance(issue, dict) or "pull_request" in issue:
                continue
            body, number = issue.get("body"), issue.get("number")
            if not isinstance(body, str) or type(number) is not int or number < 1:
                continue
            marker = _REPORT_MARKER.fullmatch(body.rstrip().rsplit("\n", 1)[-1])
            if marker is not None and marker[1] in pending and body.rstrip() == pending[marker[1]]["body"].rstrip():
                found[marker[1]] = number
        if found:
            with store._connection(write=True) as db:
                db.executemany(
                    "UPDATE player_bug_reports SET status='published', issue_number=? WHERE id=? AND status='publishing'",
                    ((number, report_id) for report_id, number in found.items()),
                )
            for report_id in found:
                pending.pop(report_id)
        if len(issues) < query["per_page"]:
            break
        query["page"] += 1


async def publish_pending_bug_reports(store: ServerStore) -> None:
    settings = _settings()
    if settings is None:
        return
    clock = asyncio.get_running_loop().time
    next_reconcile = clock()
    while True:
        if clock() >= next_reconcile:
            try:
                await asyncio.to_thread(_reconcile_reports, store, *settings)
            except Exception as exc:
                _LOG.warning("Player report reconciliation failed (%s)", type(exc).__name__)
            next_reconcile = clock() + _RECONCILE_SECONDS
        try:
            if await asyncio.to_thread(_publish_report, store, *settings):
                continue
        except Exception as exc:
            _LOG.warning("The player report publisher could not read its queue (%s)", type(exc).__name__)
        await asyncio.sleep(5)


def register_bug_report_routes(app: FastAPI, *, server_build: str) -> None:
    @app.post("/api/v1/bug-reports", dependencies=[Depends(_csrf)], status_code=202)
    async def bug_report(
        body: PlayerBugReport, guest: dict = Depends(_guest),
        token: str = Depends(_bearer), runtime: ServerRuntime = Depends(_runtime),
    ) -> dict[str, str]:
        if _settings() is None:
            raise HTTPException(503, detail="GitHub bug reporting is unavailable on this server")
        if len(body.title.strip()) < 3 or len(body.description.strip()) < 5:
            raise HTTPException(422, detail="Enter a title and describe what happened")
        guest_id = guest["guest_id"]
        try:
            game = None
            if body.game_id:
                snapshot = await scoped_game_packet(runtime, body.game_id, guest_id, token, full=True, cursor="report")
                game = {**snapshot["game"], "report_events": snapshot["packet"].get("events", [])}
            text = _body(body, game, server_build)
            await asyncio.to_thread(enqueue_report, runtime.store, guest_id, body, text,
                                    room_id=game.get("room_id") if game else None)
        except (StoreConflict, StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        return {"report_id": body.report_id, "status": "queued"}
