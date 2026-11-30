from __future__ import annotations

"""Presentation-only replay drafts. This owner has no delivery connector."""

from datetime import datetime, timedelta, timezone
import json
import sqlite3
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator

from quorune.record_clip import MAX_CLIP_COMMANDS, MAX_REPLAY_PREFIX


class ReplayClipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    first_command: int = Field(ge=0, le=MAX_REPLAY_PREFIX)
    last_command: int = Field(ge=0, le=MAX_REPLAY_PREFIX)
    audience: Literal["self", "table", "public_preview"] = "self"
    expires_minutes: int = Field(default=60, ge=1, le=1440)
    consent: bool

    @model_validator(mode="after")
    def valid_range_and_consent(self) -> ReplayClipRequest:
        if not self.consent:
            raise ValueError("Confirm consent to prepare a dry replay preview")
        if not 0 <= self.last_command - self.first_command < MAX_CLIP_COMMANDS:
            raise ValueError("Choose a represented replay range")
        return self


class ReplayClipConsent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    consent: bool


def create_replay_draft(
    connection: sqlite3.Connection, *, game_id: str, guest_id: str,
    draft: ReplayClipRequest, frames: dict[str, Any], participants: tuple[str, ...],
) -> str:
    now = datetime.now(timezone.utc)
    clip_id = uuid.uuid4().hex
    connection.execute("DELETE FROM replay_clip_drafts WHERE expires_at <= ?", (now.isoformat(),))
    connection.execute(
        """
        INSERT INTO replay_clip_drafts(clip_id, game_id, author_guest_id, audience,
                                      requester_json, share_json, expires_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (clip_id, game_id, guest_id, draft.audience, json.dumps(frames["requester_frames"]),
         json.dumps(frames["share_frames"]), (now + timedelta(minutes=draft.expires_minutes)).isoformat()),
    )
    connection.executemany(
        "INSERT INTO replay_clip_consents(clip_id, guest_id, allowed) VALUES (?, ?, ?)",
        [(clip_id, seat_guest, int(seat_guest == guest_id)) for seat_guest in participants],
    )
    return clip_id


def active_replay_draft(connection: sqlite3.Connection, clip_id: str, guest_id: str) -> sqlite3.Row | None:
    return connection.execute(
        """
        SELECT c.* FROM replay_clip_drafts c JOIN games g ON g.game_id = c.game_id
        JOIN room_members m ON m.room_id = g.room_id AND m.guest_id = ?
        WHERE c.clip_id = ? AND c.expires_at > ?
            AND (c.author_guest_id = ? OR EXISTS(
                SELECT 1 FROM replay_clip_consents a WHERE a.clip_id = c.clip_id AND a.guest_id = ?
            ))
        """,
        (guest_id, clip_id, datetime.now(timezone.utc).isoformat(), guest_id, guest_id),
    ).fetchone()


def preview_replay_draft(connection: sqlite3.Connection, row: sqlite3.Row, guest_id: str) -> dict[str, Any]:
    approved = connection.execute(
        "SELECT guest_id, allowed FROM replay_clip_consents WHERE clip_id = ?",
        (row["clip_id"],),
    ).fetchall()
    author = guest_id == row["author_guest_id"]
    own = json.loads(row["requester_json"]) if author else None
    share = own if row["audience"] == "self" else json.loads(row["share_json"])
    response = {
        "clip_id": row["clip_id"], "game_id": row["game_id"], "audience": row["audience"],
        "expires_at": row["expires_at"], "author": author,
        "consents_required": len(approved),
        "consents_given": sum(bool(consent["allowed"]) for consent in approved),
        "can_consent": any(consent["guest_id"] == guest_id for consent in approved),
        "share_preview": share,
    }
    if author:
        response["requester_preview"] = own
    return response
