"""Public deck follows and distinct detail readers, keyed to the original draft revision."""

from dataclasses import dataclass
import json
import sqlite3
from typing import Any

from quorune import DeckDefinition

from .deck_discovery import public_deck_definition, public_deck_details, public_deck_row
from .store_errors import StoreConflict, StoreNotFound


@dataclass(frozen=True, slots=True)
class SharedDeckSource:
    """A projected public revision, optionally selected through a library relationship."""

    lineage_id: str | None
    revision_id: str
    deck: DeckDefinition
    liked: bool = False

    def bind_submission(
        self, connection: sqlite3.Connection, guest_id: str, preflight: dict[str, Any],
    ) -> dict[str, Any]:
        """Recheck publication and access inside the same transaction that freezes the deck."""
        if self.lineage_id is None:
            if public_deck_row(connection, self.revision_id) is None:
                raise StoreNotFound("This deck is no longer public. Choose another deck.")
            marker = "discovered_deck"
        else:
            rows = followed_deck_rows(connection, guest_id, self.lineage_id, liked=self.liked)
            if not rows or rows[0]["deck_id"] is None or rows[0]["creator"] is None:
                raise StoreNotFound("This deck is no longer public or in your library.")
            if rows[0]["deck_id"] != self.revision_id:
                raise StoreConflict("This deck changed. Try selecting it again.")
            marker = "liked_deck" if self.liked else "followed_deck"
        return {**preflight, marker: True, "primer_followed_deck_id": self.revision_id}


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
    if not active or active[0]["deck_id"] is None or active[0]["creator"] is None:
        return None
    rows = published_revision_rows(connection, active[0]["deck_id"], revision_id=revision_id)
    return rows[0] if rows else None


def followed_deck_rows(
    connection: sqlite3.Connection, guest_id: str, lineage_id: str | None = None, *, liked: bool = False,
) -> list[sqlite3.Row]:
    table, timestamp = ("public_deck_likes", "liked_at") if liked else ("public_deck_follows", "followed_at")
    return connection.execute(
        f"""
        WITH RECURSIVE followed AS (
            SELECT f.lineage_id, f.{timestamp} AS followed_at, root.owner_guest_id, root.library_removed_at
            FROM {table} f JOIN decks root ON root.deck_id = f.lineage_id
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
        SELECT f.lineage_id, d.deck_id, d.owner_guest_id, d.name,
               CASE WHEN :lineage_id IS NOT NULL THEN d.definition_json END AS definition_json,
               json_extract(d.definition_json, '$.commanders') AS commanders,
               json_extract(d.definition_json, '$.metadata.format') AS format,
               json_extract(d.preflight_json, '$.library_bracket') AS bracket, g.display_name AS creator
        FROM followed f LEFT JOIN heads h ON h.lineage_id = f.lineage_id
        LEFT JOIN decks d ON d.deck_id = h.deck_id AND d.library_public = 1
        LEFT JOIN guest_sessions g ON g.guest_id = d.owner_guest_id AND g.is_system_account = 0 AND g.revoked_at IS NULL
        ORDER BY f.followed_at DESC, f.lineage_id
        """,
        {"guest_id": guest_id, "lineage_id": lineage_id},
    ).fetchall()


def followed_deck_summary(row: sqlite3.Row) -> dict[str, Any]:
    deck = None
    if row["deck_id"] is not None and row["creator"] is not None:
        deck = {
            "id": row["deck_id"],
            "name": row["name"], "bracket": row["bracket"], "creator": row["creator"],
            "commanders": json.loads(row["commanders"] or "[]")[:4],
            **({"format": row["format"]} if isinstance(row["format"], str) else {}),
        }
    return {"id": row["lineage_id"], "deck": deck}


def revision_counts(connection: sqlite3.Connection, deck_id: str) -> dict[str, int]:
    """Read counts for one already-authorized revision, including archived drafts."""
    lineage = draft_lineage_id(connection, deck_id)
    if not lineage:
        return {}
    counts = {}
    for key, table in (("like_count", "likes"), ("follower_count", "follows"), ("viewer_count", "views")):
        counts[key] = connection.execute(f"""
            SELECT COUNT(*) FROM public_deck_{table} JOIN guest_sessions g USING (guest_id)
            WHERE lineage_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
        """, (lineage,)).fetchone()[0]
    return counts if any(counts.values()) else {}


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
        WHERE f.lineage_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
        """,
        (viewer_id, lineage_id),
    ).fetchone()
    likes = connection.execute("""
        SELECT COUNT(*) AS total, COALESCE(MAX(l.guest_id = ?), 0) AS liked
        FROM public_deck_likes l JOIN guest_sessions g ON g.guest_id = l.guest_id
        WHERE l.lineage_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
    """, (viewer_id, lineage_id)).fetchone()
    result = {
        "deck": public_deck_details(row),
        "like_count": likes["total"],
        "liked": bool(likes["liked"]),
        **({"liked_id": lineage_id} if likes["liked"] else {}),
        "is_owner": owner,
        "can_follow": viewer_id is not None and not owner,
        "following": bool(counts["following"]),
        "follower_count": counts["follower_count"],
    }
    if owner:
        result["viewer_count"] = connection.execute(
            """SELECT COUNT(*) FROM public_deck_views JOIN guest_sessions g USING (guest_id)
               WHERE lineage_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0""", (lineage_id,),
        ).fetchone()[0]
    return result
