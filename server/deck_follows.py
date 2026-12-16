"""Public deck follows and distinct detail readers, keyed to the original draft revision."""

from dataclasses import dataclass
import json
import sqlite3
from typing import Any

from quorune import DeckDefinition

from .deck_discovery import public_deck_definition, public_deck_details, public_deck_row


@dataclass(frozen=True, slots=True)
class FollowedDeckSource:
    lineage_id: str
    revision_id: str
    deck: DeckDefinition


_DRAFT_ANCESTORS = """
    WITH RECURSIVE ancestors(deck_id, owner_guest_id, revision, previous_id) AS (
        SELECT deck_id, owner_guest_id, json_extract(preflight_json, '$.library_draft.revision'),
               json_extract(preflight_json, '$.library_draft.previous_id')
        FROM decks
        WHERE deck_id = ? AND json_type(preflight_json, '$.library_draft.revision') = 'integer'
          AND json_extract(preflight_json, '$.library_draft.revision') >= 1
        UNION ALL
        SELECT prior.deck_id, prior.owner_guest_id, child.revision - 1,
               json_extract(prior.preflight_json, '$.library_draft.previous_id')
        FROM ancestors child JOIN decks prior ON prior.deck_id = child.previous_id
        WHERE child.revision > 1 AND prior.owner_guest_id = child.owner_guest_id
          AND prior.library_removed_at IS NOT NULL
          AND json_type(prior.preflight_json, '$.library_draft.revision') = 'integer'
          AND json_extract(prior.preflight_json, '$.library_draft.revision') = child.revision - 1
    )
"""


def draft_lineage_id(connection: sqlite3.Connection, deck_id: str) -> str | None:
    row = connection.execute(
        _DRAFT_ANCESTORS + "SELECT deck_id FROM ancestors WHERE revision = 1", (deck_id,),
    ).fetchone()
    return row["deck_id"] if row is not None else None


def published_revision_rows(
    connection: sqlite3.Connection, current_id: str, *, revision_id: str | None = None,
) -> list[sqlite3.Row]:
    """Return currently public ancestors of an already authorized, unique public head."""
    fields = "d.deck_id, d.name, d.created_at" if revision_id is None else "d.*"
    return connection.execute(
        _DRAFT_ANCESTORS + f"""
        SELECT {fields}, a.revision FROM ancestors a JOIN decks d ON d.deck_id = a.deck_id
        WHERE d.library_public = 1 AND (? IS NULL OR d.deck_id = ?)
        ORDER BY a.revision DESC
        """,
        (current_id, revision_id, revision_id),
    ).fetchall()


def followed_revision_row(
    connection: sqlite3.Connection, guest_id: str, lineage_id: str, revision_id: str,
) -> sqlite3.Row | None:
    active = followed_deck_rows(connection, guest_id, lineage_id)
    if not active or active[0]["deck_id"] is None:
        return None
    rows = published_revision_rows(connection, active[0]["deck_id"], revision_id=revision_id)
    return rows[0] if rows else None


def followed_deck_rows(
    connection: sqlite3.Connection, guest_id: str, lineage_id: str | None = None,
) -> list[sqlite3.Row]:
    return connection.execute(
        """
        WITH RECURSIVE followed AS (
            SELECT f.lineage_id, f.followed_at, root.owner_guest_id, root.library_removed_at
            FROM public_deck_follows f JOIN decks root ON root.deck_id = f.lineage_id
            WHERE f.guest_id = :guest_id AND root.owner_guest_id != :guest_id
              AND (:lineage_id IS NULL OR f.lineage_id = :lineage_id)
              AND json_type(root.preflight_json, '$.library_draft.revision') = 'integer'
              AND json_extract(root.preflight_json, '$.library_draft.revision') = 1
        ), revisions(lineage_id, deck_id, owner_guest_id, revision, removed_at) AS (
            SELECT lineage_id, lineage_id, owner_guest_id, 1, library_removed_at FROM followed
            UNION ALL
            SELECT parent.lineage_id, successor.deck_id, successor.owner_guest_id,
                   parent.revision + 1, successor.library_removed_at
            FROM revisions parent JOIN decks successor
              ON successor.owner_guest_id = parent.owner_guest_id
             AND json_extract(successor.preflight_json, '$.library_draft.previous_id') = parent.deck_id
             AND json_extract(successor.preflight_json, '$.library_draft.revision') = parent.revision + 1
            WHERE parent.removed_at IS NOT NULL
              AND json_type(successor.preflight_json, '$.library_draft.revision') = 'integer'
        ), heads AS (
            SELECT lineage_id, MIN(deck_id) AS deck_id FROM revisions
            WHERE removed_at IS NULL GROUP BY lineage_id HAVING COUNT(*) = 1
        )
        SELECT f.lineage_id, d.deck_id, d.owner_guest_id, d.name, d.definition_json,
               json_extract(d.preflight_json, '$.library_bracket') AS bracket, g.display_name AS creator
        FROM followed f LEFT JOIN heads h ON h.lineage_id = f.lineage_id
        LEFT JOIN decks d ON d.deck_id = h.deck_id AND d.library_public = 1
        LEFT JOIN guest_sessions g ON g.guest_id = d.owner_guest_id AND g.is_system_account = 0
        ORDER BY f.followed_at DESC, f.lineage_id
        """,
        {"guest_id": guest_id, "lineage_id": lineage_id},
    ).fetchall()


def followed_deck_summary(row: sqlite3.Row) -> dict[str, Any]:
    deck = None
    if row["deck_id"] is not None and row["creator"] is not None:
        definition = json.loads(row["definition_json"])
        deck = {
            "id": row["deck_id"],
            "name": row["name"], "bracket": row["bracket"], "creator": row["creator"],
            "commanders": definition.get("commanders", [])[:4],
            **({"format": value} if isinstance(value := (definition.get("metadata") or {}).get("format"), str) else {}),
        }
    return {"id": row["lineage_id"], "deck": deck}


def public_deck_view(
    connection: sqlite3.Connection, deck_id: str, viewer_id: str | None,
) -> dict[str, Any] | None:
    lineage_id = draft_lineage_id(connection, deck_id)
    if lineage_id is None:
        return None
    row = public_deck_row(connection, deck_id)
    if row is None:
        followed = followed_deck_rows(connection, viewer_id, lineage_id) if viewer_id is not None else []
        if not followed:
            return None
        current_id = followed[0]["deck_id"]
        row = public_deck_row(connection, current_id) if current_id is not None else None
        if row is None:
            return {"deck": None, "following": True}

    owner = viewer_id == row["owner_guest_id"]
    if viewer_id is not None and not owner:
        connection.execute(
            """
            INSERT INTO public_deck_views(lineage_id, guest_id) VALUES (?, ?)
            ON CONFLICT(lineage_id, guest_id) DO NOTHING
            """,
            (lineage_id, viewer_id),
        )
    counts = connection.execute(
        """
        SELECT COUNT(*) AS follower_count,
               COALESCE(MAX(f.guest_id = ?), 0) AS following
        FROM public_deck_follows f JOIN guest_sessions g ON g.guest_id = f.guest_id
        WHERE f.lineage_id = ? AND g.revoked_at IS NULL
        """,
        (viewer_id, lineage_id),
    ).fetchone()
    result = {
        "deck": public_deck_details(row),
        "is_owner": owner,
        "can_follow": viewer_id is not None and not owner,
        "following": bool(counts["following"]),
        "follower_count": counts["follower_count"],
    }
    if owner:
        result["viewer_count"] = connection.execute(
            "SELECT COUNT(*) FROM public_deck_views WHERE lineage_id = ?", (lineage_id,),
        ).fetchone()[0]
    return result
