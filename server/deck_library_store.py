"""Store operations for reading and copying public and saved decks."""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, TYPE_CHECKING
import uuid

from quorune import CardDatabase, DeckDefinition, deck_list_fingerprint

from .deck_discovery import (
    export_public_deck, library_deck_summary, list_public_decks,
    public_deck_definition, public_deck_details, public_deck_row,
)
from .deck_follows import (
    SharedDeckSource, draft_lineage_id, followed_deck_rows, followed_deck_summary,
    followed_revision_row, public_deck_view, published_revision_rows, revision_counts,
)
from .deck_primers import DeckPrimer, active_revision_id, read_primer, visible_primer
from .deck_tokens import project_saved_token_oracles
from .store_errors import StoreForbidden, StoreNotFound


def initialize_saved_deck_reviews(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS saved_deck_reviews (
            review_id TEXT PRIMARY KEY,
            deck_id TEXT NOT NULL REFERENCES decks(deck_id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            report_json TEXT NOT NULL
        )
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS saved_deck_reviews_by_revision
        ON saved_deck_reviews(deck_id, created_at DESC, review_id DESC)
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS saved_deck_review_decisions (
            review_id TEXT NOT NULL REFERENCES saved_deck_reviews(review_id) ON DELETE CASCADE,
            package_no INTEGER NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('approved', 'rejected')),
            PRIMARY KEY(review_id, package_no)
        )
    """)


def _owned_review_revision(connection: sqlite3.Connection, guest_id: str, deck_id: str) -> None:
    row = connection.execute(
        "SELECT library_removed_at FROM decks WHERE owner_guest_id = ? AND deck_id = ?",
        (guest_id, deck_id),
    ).fetchone()
    if row is None or (row["library_removed_at"] is not None and not active_revision_id(connection, deck_id)):
        raise StoreNotFound("Saved deck not found")


def _review_decisions(connection: sqlite3.Connection, review_id: str) -> dict[str, str]:
    return {str(row["package_no"]): row["decision"] for row in connection.execute(
        "SELECT package_no, decision FROM saved_deck_review_decisions WHERE review_id = ?", (review_id,),
    )}


def _saved_review(connection: sqlite3.Connection, review_id: str, deck_id: str) -> dict[str, Any]:
    row = connection.execute("SELECT report_json FROM saved_deck_reviews WHERE review_id = ? AND deck_id = ?",
                             (review_id, deck_id)).fetchone()
    if row is None:
        raise StoreNotFound("Saved review not found")
    return json.loads(row["report_json"])


class DeckLibraryStore:
    """Share the owning store's connections and revision writer."""

    if TYPE_CHECKING:
        def _connection(self, *, write: bool = False) -> AbstractContextManager[sqlite3.Connection]: ...

        def _save_library_deck(
            self, connection: sqlite3.Connection, guest_id: str, definition: DeckDefinition, **kwargs: Any,
        ) -> dict[str, Any]: ...

    def _save_room_submission(
        self, connection: sqlite3.Connection, guest_id: str, deck: DeckDefinition, *,
        deck_id: str, fingerprint: str, now: str, preflight: dict[str, Any],
        import_visibility: str | None, followed_source: SharedDeckSource | None,
        saved_source_id: str | None, precon_source_id: str | None,
    ) -> tuple[str | None, dict[str, Any]]:
        """Freeze the submission and optionally save a separate editable copy in one transaction."""
        if import_visibility in ("public", "private"):
            draft = self._save_library_deck(
                connection, guest_id, deck, fingerprint=fingerprint, previous_id=None,
                public=import_visibility == "public",
            )
            saved_source_id = draft["id"]
            preflight = {**preflight, "primer_source_deck_id": saved_source_id}
        elif import_visibility == "session":
            preflight = {**preflight, "session_only": True}
        if followed_source is not None:
            preflight = followed_source.bind_submission(connection, guest_id, preflight)
        connection.execute(
            """
            INSERT INTO decks(
                deck_id, owner_guest_id, name, deck_list_fingerprint,
                definition_json, preflight_json, created_at, library_removed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                deck_id,
                guest_id,
                deck.name,
                fingerprint,
                json.dumps(deck.to_dict(), sort_keys=True),
                json.dumps(preflight, sort_keys=True),
                now,
                now if (followed_source is not None or saved_source_id is not None
                        or precon_source_id is not None or import_visibility == "session") else None,
            ),
        )
        return saved_source_id, preflight

    def public_decks(
        self, query: str, page: int, *, bracket: int | None = None, creator: str = "", facets: bool = False,
        commander: str = "", alphabetical: bool = False, most_liked: bool = False,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            return list_public_decks(connection, query, page, bracket=bracket, creator=creator, facets=facets,
                                     commander=commander, alphabetical=alphabetical, most_liked=most_liked)

    def public_deck(
        self, deck_id: str, *, viewer_id: str | None = None, include_revisions: bool = False,
        token_catalog: CardDatabase | None = None,
    ) -> dict[str, Any]:
        with self._connection(write=viewer_id is not None) as connection:
            if viewer_id is None:
                connection.execute("BEGIN")
            detail = public_deck_view(connection, deck_id, viewer_id)
            if detail and detail["deck"] is not None:
                deck = detail["deck"]
                if row := public_deck_row(connection, deck["id"]):
                    if token_catalog is not None and any(entry["board"] == "tokens" for entry in deck["entries"]):
                        saved = DeckDefinition.from_dict(json.loads(row["definition_json"]))
                        project_saved_token_oracles(token_catalog, saved.entries, deck["entries"])
                    if primer := visible_primer(connection, row, viewer_id):
                        deck["primer"] = primer
                    if include_revisions and detail["following"]:
                        detail["followed_id"] = draft_lineage_id(connection, deck["id"])
                        detail["revisions"] = [
                            {"id": revision["deck_id"], "revision": revision["revision"],
                             "name": revision["name"], "saved_at": revision["created_at"]}
                            for revision in published_revision_rows(connection, deck["id"])
                        ]
        if detail is None:
            raise StoreNotFound("Public deck not found")
        return detail

    def public_deck_export(self, deck_id: str) -> bytes | None:
        with self._connection() as connection:
            return export_public_deck(connection, deck_id)

    def set_public_deck_like(self, guest_id: str, deck_id: str, *, liked: bool) -> bool:
        return self._set_deck_relationship(guest_id, deck_id, enabled=liked, like=True)

    def set_public_deck_follow(self, guest_id: str, deck_id: str, *, following: bool) -> bool:
        return self._set_deck_relationship(guest_id, deck_id, enabled=following, like=False)

    def _set_deck_relationship(self, guest_id: str, deck_id: str, *, enabled: bool, like: bool) -> bool:
        table, timestamp = ("public_deck_likes", "liked_at") if like else ("public_deck_follows", "followed_at")
        with self._connection(write=True) as connection:
            lineage_id = draft_lineage_id(connection, deck_id)
            if not enabled:
                connection.execute(f"DELETE FROM {table} WHERE guest_id = ? AND lineage_id = ?",
                                   (guest_id, lineage_id))
                return False
            row = public_deck_row(connection, deck_id)
            if row is None or lineage_id is None:
                raise StoreNotFound("Public deck not found")
            if row["owner_guest_id"] == guest_id:
                raise StoreForbidden("You already own this deck")
            connection.execute(f"""
                INSERT INTO {table}(guest_id, lineage_id, {timestamp}) VALUES (?, ?, ?)
                ON CONFLICT(guest_id, lineage_id) DO NOTHING
            """, (guest_id, lineage_id, datetime.now(timezone.utc).isoformat()))
            return True

    def followed_decks(self, guest_id: str, *, liked: bool = False) -> list[dict[str, Any]]:
        with self._connection() as connection:
            return [followed_deck_summary(row) for row in followed_deck_rows(connection, guest_id, liked=liked)]

    def public_deck_for_play(self, deck_id: str) -> SharedDeckSource:
        with self._connection() as connection:
            row = public_deck_row(connection, deck_id)
        if row is None:
            raise StoreNotFound("This deck is no longer public. Choose another deck.")
        return SharedDeckSource(None, deck_id, public_deck_definition(row))

    def followed_deck_for_play(self, guest_id: str, lineage_id: str, *, liked: bool = False) -> SharedDeckSource:
        with self._connection() as connection:
            rows = followed_deck_rows(connection, guest_id, lineage_id, liked=liked)
        if not rows or rows[0]["deck_id"] is None or rows[0]["creator"] is None:
            raise StoreNotFound("Followed deck is no longer public or in your library")
        row = rows[0]
        return SharedDeckSource(lineage_id, row["deck_id"], public_deck_definition(row), liked=liked)

    def followed_deck_revision(
        self, guest_id: str, lineage_id: str, revision_id: str,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = followed_revision_row(connection, guest_id, lineage_id, revision_id)
            if row is None:
                raise StoreNotFound("This followed revision is unavailable")
            return public_deck_details(row)

    def copy_followed_deck_revision(self, guest_id: str, lineage_id: str, revision_id: str) -> dict[str, Any]:
        with self._connection(write=True) as connection:
            row = followed_revision_row(connection, guest_id, lineage_id, revision_id)
            return self._copy_public_deck_row(connection, guest_id, row)

    def copy_public_deck(self, guest_id: str, deck_id: str) -> dict[str, Any]:
        """Check current publication and save the private copy under one write lock."""
        with self._connection(write=True) as connection:
            return self._copy_public_deck_row(connection, guest_id, public_deck_row(connection, deck_id))

    def _copy_public_deck_row(
        self, connection: sqlite3.Connection, guest_id: str, row: sqlite3.Row | None,
    ) -> dict[str, Any]:
        if row is None:
            raise StoreNotFound("Public deck not found")
        if row["owner_guest_id"] == guest_id:
            raise StoreForbidden("You already own this deck")
        deck = public_deck_definition(row)
        deck.source = "browser-editor"
        # Keep intentional copies independent of other matching decks.
        deck.metadata["library_copy_id"] = uuid.uuid4().hex
        return self._save_library_deck(
            connection, guest_id, deck, fingerprint=deck_list_fingerprint(deck), previous_id=None, public=False,
            bracket=json.loads(row["preflight_json"]).get("library_bracket"),
        )

    def saved_deck(self, guest_id: str, deck_id: str) -> DeckDefinition:
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT definition_json FROM decks
                WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL
                """,
                (deck_id, guest_id),
            ).fetchone()
        if row is None:
            raise StoreNotFound("Saved deck not found")
        return DeckDefinition.from_dict(json.loads(row["definition_json"]))

    def saved_deck_workspace(self, guest_id: str, deck_id: str) -> tuple[dict[str, Any], DeckDefinition, DeckPrimer | None]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = connection.execute(
                """SELECT deck_id, name, definition_json, preflight_json, library_public, library_removed_at
                   FROM decks WHERE deck_id = ? AND owner_guest_id = ?""",
                (deck_id, guest_id),
            ).fetchone()
            if row is None:
                raise StoreNotFound("Saved deck not found")
            summary = library_deck_summary(row)
            summary.update(revision_counts(connection, deck_id))
            if row["library_removed_at"] is None:
                primer = read_primer(connection, deck_id)
            else:
                if not active_revision_id(connection, deck_id):
                    raise StoreNotFound("Saved deck not found")
                summary["archived"] = True
                summary["public"] = False
                saved = connection.execute(
                    "SELECT markdown, visibility FROM deck_primer_revisions WHERE deck_id = ?", (deck_id,),
                ).fetchone()
                primer = dict(saved) if saved else None
        return summary, DeckDefinition.from_dict(json.loads(row["definition_json"])), primer

    def saved_deck_reviews(self, guest_id: str, deck_id: str, offset: int = 0) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            _owned_review_revision(connection, guest_id, deck_id)
            rows = connection.execute(
                """
                SELECT review_id, created_at, report_json FROM saved_deck_reviews WHERE deck_id = ?
                ORDER BY created_at DESC, review_id DESC LIMIT 6 OFFSET ?
                """, (deck_id, offset),
            ).fetchall()
            reports = [{"id": row["review_id"], "revision": deck_id, "created_at": row["created_at"],
                        "report": json.loads(row["report_json"]),
                        "decisions": _review_decisions(connection, row["review_id"])} for row in rows[:5]]
        return {"reviews": reports,
                "next_offset": offset + 5 if len(rows) > 5 else None}

    def save_deck_review(self, guest_id: str, deck_id: str, report: dict[str, Any]) -> dict[str, Any]:
        review_id = uuid.uuid4().hex
        created = datetime.now(timezone.utc).isoformat()
        with self._connection(write=True) as connection:
            _owned_review_revision(connection, guest_id, deck_id)
            connection.execute(
                "INSERT INTO saved_deck_reviews(review_id, deck_id, created_at, report_json) VALUES (?, ?, ?, ?)",
                (review_id, deck_id, created, json.dumps(report, ensure_ascii=False, separators=(",", ":"))),
            )
        return {"id": review_id, "revision": deck_id, "created_at": created}

    def decide_deck_review(self, guest_id: str, deck_id: str, review_id: str,
                           package_no: int, decision: str | None) -> dict[str, str]:
        with self._connection(write=True) as connection:
            _owned_review_revision(connection, guest_id, deck_id)
            report = _saved_review(connection, review_id, deck_id)
            if package_no >= len(report["packages"]) or "cut_rows" not in report["packages"][package_no]:
                raise StoreNotFound("This review suggestion is unavailable")
            if decision is None:
                connection.execute("DELETE FROM saved_deck_review_decisions WHERE review_id = ? AND package_no = ?",
                                   (review_id, package_no))
            else:
                connection.execute("""
                    INSERT INTO saved_deck_review_decisions(review_id, package_no, decision) VALUES (?, ?, ?)
                    ON CONFLICT(review_id, package_no) DO UPDATE SET decision = excluded.decision
                """, (review_id, package_no, decision))
            return _review_decisions(connection, review_id)

    def reviewed_deck_for_staging(self, guest_id: str, deck_id: str, review_id: str) -> tuple[DeckDefinition, dict, dict]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            row = connection.execute("""
                SELECT definition_json FROM decks WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL
            """, (deck_id, guest_id)).fetchone()
            if row is None:
                raise StoreNotFound("The reviewed revision is no longer the active saved deck")
            return (DeckDefinition.from_dict(json.loads(row["definition_json"])), _saved_review(connection, review_id, deck_id),
                    _review_decisions(connection, review_id))


def share_revision_definition(connection: sqlite3.Connection, guest_id: str, deck_id: str) -> str:
    row = connection.execute(
        """SELECT definition_json FROM decks
           WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL""",
        (deck_id, guest_id),
    ).fetchone()
    if row is None:
        raise StoreNotFound("Saved deck not found")
    return row["definition_json"]
