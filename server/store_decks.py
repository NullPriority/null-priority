from __future__ import annotations

"""Deck library, primer, share-link, and room deck persistence helpers extracted from ServerStore."""

import json
import secrets
import sqlite3
from typing import TYPE_CHECKING, Any
import uuid

from quorune import DeckDefinition

from .deck_artwork import ArtworkCarry, ArtworkConflict, ArtworkDeck, ArtworkStore
from .deck_discovery import (
    DeckPublicationEdit,
    library_draft_metadata,
    list_library_decks,
    update_library_publication,
)
from .deck_follows import SharedDeckSource, revision_counts
from .deck_library_store import share_revision_definition
from .deck_primers import (
    DeckPrimer,
    active_revision_id,
    carry_legacy_primer,
    opponent_primer,
    own_submitted_primer,
    read_primer,
    snapshot_primer,
    submitted_primer_rows,
    write_primer,
)
from .lobby_lifecycle import lobby_time, refresh_lobby_lease
from .room_projection import room_deck_editor_source
from .store_errors import StoreConflict, StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .store import ServerStore


def saved_decks(store: ServerStore, guest_id: str) -> list[dict[str, Any]]:
    with store._connection() as connection:
        return list_library_decks(connection, guest_id)


def save_library_deck(
    store: ServerStore,
    guest_id: str,
    deck: DeckDefinition,
    *,
    fingerprint: str,
    previous_id: str | None,
    artwork_carry: ArtworkCarry | None = None,
    public: bool | None = None,
    publication: DeckPublicationEdit | None = None,
    bracket: int | None = None,
    update_bracket: bool = False,
    primer: DeckPrimer | None = None,
) -> dict[str, Any]:
    """Save a library draft, or update publication in place for an unchanged deck."""
    if artwork_carry is not None and previous_id is None:
        raise ArtworkConflict("Carry artwork from an existing saved revision.")
    with store._connection(write=True, attach_artwork=artwork_carry is not None) as connection:
        return store._save_library_deck(
            connection,
            guest_id,
            deck,
            fingerprint=fingerprint,
            previous_id=previous_id,
            artwork_carry=artwork_carry,
            public=public,
            publication=publication,
            bracket=bracket,
            update_bracket=update_bracket,
            primer=primer,
        )


def _load_previous_library_deck(
    connection: sqlite3.Connection,
    guest_id: str,
    previous_id: str | None,
) -> sqlite3.Row | None:
    if not previous_id:
        return None
    previous = connection.execute(
        """SELECT deck_id, name, definition_json, preflight_json, library_public FROM decks
           WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL""",
        (previous_id, guest_id),
    ).fetchone()
    if previous is None:
        raise StoreNotFound(
            "Saved revision is no longer available. Reopen the library to get the latest revision."
        )
    return previous


def _insert_library_draft(
    connection: sqlite3.Connection,
    guest_id: str,
    deck: DeckDefinition,
    *,
    definition: str,
    fingerprint: str,
    previous: sqlite3.Row | None,
    previous_id: str | None,
    prior_revision: dict[str, Any] | None,
    listing: dict[str, Any] | None,
    bracket: int | None,
    visible: bool,
    artwork_carry: ArtworkCarry | None,
    primer: DeckPrimer | None,
) -> dict[str, Any]:
    from . import store as _store

    draft = {
        "revision": prior_revision["revision"] + 1 if prior_revision else 1,
        "previous_id": previous_id,
    }
    deck_id = uuid.uuid4().hex
    now = _store.utc_now()
    saved_preflight = {
        "library_draft": draft,
        **({"library_publication": listing} if listing is not None else {}),
    }
    if bracket is not None:
        saved_preflight["library_bracket"] = bracket
    connection.execute(
        """INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint,
                             definition_json, preflight_json, created_at, library_public)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (deck_id, guest_id, deck.name, fingerprint, definition, json.dumps(saved_preflight), now, visible),
    )
    if previous_id and prior_revision is None:
        carry_legacy_primer(connection, deck_id, previous_id)
    outcome = None
    if artwork_carry is not None:
        prior_deck = DeckDefinition.from_dict(json.loads(previous["definition_json"]))
        outcome = ArtworkStore.carry_selected(
            connection,
            ArtworkDeck.from_deck(guest_id, previous_id, prior_deck),
            ArtworkDeck.from_deck(guest_id, deck_id, deck),
            artwork_carry,
        )
    if prior_revision:
        connection.execute(
            "UPDATE decks SET library_removed_at = ? WHERE deck_id = ? AND owner_guest_id = ?",
            (now, previous_id, guest_id),
        )
    if primer is not None:
        write_primer(connection, deck_id, primer)
    else:
        snapshot_primer(connection, deck_id, read_primer(connection, deck_id))
    return {
        "id": deck_id,
        "name": deck.name,
        "commanders": list(deck.commanders),
        "draft": draft,
        "public": visible,
        **(revision_counts(connection, deck_id) if prior_revision else {}),
        **({"format": deck.metadata["format"]} if isinstance(deck.metadata.get("format"), str) else {}),
        **({"bracket": bracket} if bracket is not None else {}),
        **({"publication": listing} if listing is not None else {}),
        **({"artwork_carry": outcome} if outcome is not None else {}),
    }


def save_library_deck_tx(
    connection: sqlite3.Connection,
    guest_id: str,
    deck: DeckDefinition,
    *,
    fingerprint: str,
    previous_id: str | None,
    public: bool | None,
    artwork_carry: ArtworkCarry | None = None,
    publication: DeckPublicationEdit | None = None,
    bracket: int | None = None,
    update_bracket: bool = False,
    primer: DeckPrimer | None = None,
) -> dict[str, Any]:
    definition = json.dumps(deck.to_dict(), sort_keys=True)
    previous = _load_previous_library_deck(connection, guest_id, previous_id)
    prior_revision, listing = library_draft_metadata(previous, publication)
    if not update_bracket and previous is not None:
        bracket = json.loads(previous["preflight_json"]).get("library_bracket")
    visible = public if public is not None else bool(previous and previous["library_public"])
    if previous is not None and previous["definition_json"] == definition:
        if artwork_carry is not None:
            raise ArtworkConflict("Make a deck change before carrying artwork to a new revision.")
        # A frozen submission needs its own draft before it can carry publication settings.
        if prior_revision is not None or (not visible and listing is None):
            if primer is not None:
                write_primer(connection, previous_id, primer)
            summary = update_library_publication(connection, previous, visible, listing, bracket)
            return {**summary, **revision_counts(connection, previous["deck_id"])}

    return _insert_library_draft(
        connection,
        guest_id,
        deck,
        definition=definition,
        fingerprint=fingerprint,
        previous=previous,
        previous_id=previous_id,
        prior_revision=prior_revision,
        listing=listing,
        bracket=bracket,
        visible=visible,
        artwork_carry=artwork_carry,
        primer=primer,
    )


def saved_deck_primer(
    store: ServerStore, guest_id: str, deck_id: str, update: DeckPrimer | None = None
) -> DeckPrimer:
    with store._connection(write=update is not None) as connection:
        if update is None:
            connection.execute("BEGIN")
        share_revision_definition(connection, guest_id, deck_id)
        return read_primer(connection, deck_id) if update is None else write_primer(connection, deck_id, update)


def save_first_generated_primer(
    store: ServerStore, guest_id: str, deck_id: str, markdown: str
) -> DeckPrimer | None:
    with store._connection(write=True) as connection:
        try:
            share_revision_definition(connection, guest_id, deck_id)
        except StoreNotFound:
            return None
        primer = read_primer(connection, deck_id)
        if primer["markdown"].strip():
            return None
        return write_primer(connection, deck_id, {**primer, "markdown": markdown})


def submitted_deck_primer(store: ServerStore, game_id: str, guest_id: str, deck_id: str) -> str:
    with store._connection() as connection:
        connection.execute("BEGIN")
        for row in submitted_primer_rows(connection, game_id, guest_id):
            if row["guest_id"] == guest_id and row["deck_id"] == deck_id:
                return own_submitted_primer(connection, row, guest_id)
    return ""


def opposing_deck_primers(store: ServerStore, game_id: str, guest_id: str) -> list[dict[str, str]]:
    with store._connection() as connection:
        connection.execute("BEGIN")
        rows = submitted_primer_rows(connection, game_id, guest_id)
        if not rows:
            raise StoreForbidden("Only seated players can read match primers.")
        return [
            primer
            for row in rows
            if row["guest_id"] != guest_id
            if (primer := opponent_primer(connection, row, guest_id)) is not None
        ]


def saved_deck_revision_pair(
    store: ServerStore, guest_id: str, deck_id: str, *, include_archived: bool = False
) -> tuple[int, DeckDefinition, DeckDefinition, bool | None] | None:
    """Read both definitions for an owned revision in an active lineage."""
    with store._connection() as connection:
        connection.execute("BEGIN")
        row = connection.execute(
            """
            SELECT head.library_removed_at AS current_removed,
                   head.definition_json AS current_definition, prior.definition_json AS prior_definition,
                   json_extract(prior.preflight_json, '$.library_draft.revision') AS prior_revision,
                   CASE WHEN old.deck_id IS NOT NULL AND new.deck_id IS NOT NULL
                        THEN old.markdown != new.markdown OR old.visibility != new.visibility END AS primer_changed
            FROM decks AS head
            LEFT JOIN decks AS prior
                ON prior.deck_id = json_extract(head.preflight_json, '$.library_draft.previous_id')
                AND prior.owner_guest_id = head.owner_guest_id AND prior.library_removed_at IS NOT NULL
                AND json_type(prior.preflight_json, '$.library_draft.revision') = 'integer'
                AND json_extract(prior.preflight_json, '$.library_draft.revision') >= 1
                AND json_extract(prior.preflight_json, '$.library_draft.revision') + 1
                    = json_extract(head.preflight_json, '$.library_draft.revision')
            LEFT JOIN deck_primer_revisions old ON old.deck_id = prior.deck_id
            LEFT JOIN deck_primer_revisions new ON new.deck_id = head.deck_id
            WHERE head.deck_id = ? AND head.owner_guest_id = ?
                AND json_type(head.preflight_json, '$.library_draft.revision') = 'integer'
                AND json_extract(head.preflight_json, '$.library_draft.revision') >= 1
            """,
            (deck_id, guest_id),
        ).fetchone()
        if row is None or (
            row["current_removed"] is not None
            and (not include_archived or not active_revision_id(connection, deck_id))
        ):
            raise StoreNotFound("Saved deck not found")
    if row["prior_definition"] is None:
        return None
    return (
        row["prior_revision"],
        DeckDefinition.from_dict(json.loads(row["prior_definition"])),
        DeckDefinition.from_dict(json.loads(row["current_definition"])),
        None if row["primer_changed"] is None else bool(row["primer_changed"]),
    )


def deck_share_active(store: ServerStore, guest_id: str, deck_id: str) -> bool:
    with store._connection() as connection:
        definition = share_revision_definition(connection, guest_id, deck_id)
        return (
            connection.execute(
                """SELECT 1 FROM deck_share_links s JOIN decks d ON d.deck_id = s.deck_id
                   WHERE d.owner_guest_id = ? AND d.definition_json = ? AND d.library_removed_at IS NULL
                   LIMIT 1""",
                (guest_id, definition),
            ).fetchone()
            is not None
        )


def update_deck_share(store: ServerStore, guest_id: str, deck_id: str, *, active: bool) -> str | None:
    """Revoke or rotate the link for this exact owner-visible definition."""
    from . import store as _store

    token = secrets.token_urlsafe(24) if active else None
    with store._connection(write=True) as connection:
        definition = share_revision_definition(connection, guest_id, deck_id)
        # Exact copies, including the immutable copy made at table submission,
        # remain one library entry and must expose the same owner controls.
        connection.execute(
            """DELETE FROM deck_share_links WHERE deck_id IN (
                   SELECT deck_id FROM decks WHERE owner_guest_id = ? AND definition_json = ?
               )""",
            (guest_id, definition),
        )
        if token:
            connection.execute(
                "INSERT INTO deck_share_links(deck_id, token_hash) VALUES (?, ?)",
                (deck_id, _store.token_hash(token)),
            )
    return token


def shared_deck(store: ServerStore, token: str) -> DeckDefinition:
    from . import store as _store

    with store._connection() as connection:
        row = connection.execute(
            """SELECT d.definition_json FROM deck_share_links s JOIN decks d ON d.deck_id = s.deck_id
               WHERE s.token_hash = ? AND d.library_removed_at IS NULL""",
            (_store.token_hash(token),),
        ).fetchone()
    if row is None:
        raise StoreNotFound("Shared revision not found")
    return DeckDefinition.from_dict(json.loads(row["definition_json"]))


def delete_saved_deck(store: ServerStore, guest_id: str, deck_id: str) -> None:
    """Hide the current library entry and its duplicates in one transaction."""
    from . import store as _store

    with store._connection(write=True) as connection:
        deck = connection.execute(
            """
            SELECT definition_json FROM decks
            WHERE deck_id = ? AND owner_guest_id = ? AND library_removed_at IS NULL
            """,
            (deck_id, guest_id),
        ).fetchone()
        if deck is None:
            raise StoreNotFound("Saved deck not found")
        # All visible exact duplicates represent one library entry.
        connection.execute(
            """
            UPDATE decks SET library_removed_at = ?
            WHERE owner_guest_id = ? AND definition_json = ? AND library_removed_at IS NULL
            """,
            (_store.utc_now(), guest_id, deck["definition_json"]),
        )


def save_deck(
    store: ServerStore,
    guest_id: str,
    room_id: str,
    deck: DeckDefinition,
    *,
    fingerprint: str,
    preflight: dict[str, Any],
    followed_source: SharedDeckSource | None = None,
    saved_source_id: str | None = None,
    precon_source_id: str | None = None,
    import_visibility: str | None = None,
) -> dict[str, Any]:
    from . import store as _store

    deck_id = uuid.uuid4().hex
    now = _store.utc_now()
    if saved_source_id is not None:
        preflight = {**preflight, "primer_source_deck_id": saved_source_id}
    if precon_source_id is not None:
        preflight = {**preflight, "precon_source_id": precon_source_id}
    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT status FROM rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        if room["status"] != "open":
            raise StoreConflict("Decks cannot change after game start")
        seat = connection.execute(
            "SELECT seat FROM room_seats WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        ).fetchone()
        if seat is None:
            raise StoreForbidden("Guest does not occupy a room seat")
        refresh_lobby_lease(connection, room_id, guest_id, lobby_time())
        saved_source_id, preflight = store._save_room_submission(
            connection,
            guest_id,
            deck,
            deck_id=deck_id,
            fingerprint=fingerprint,
            now=now,
            preflight=preflight,
            import_visibility=import_visibility,
            followed_source=followed_source,
            saved_source_id=saved_source_id,
            precon_source_id=precon_source_id,
        )
        connection.execute(
            """
            UPDATE room_seats SET deck_id = ?, ready = ?
            WHERE room_id = ? AND guest_id = ?
            """,
            (deck_id, int(_store.programs_ready(preflight)), room_id, guest_id),
        )
        connection.execute(
            "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
            (now, room_id),
        )
    return {
        "deck_id": deck_id,
        **({"saved_deck_id": saved_source_id} if import_visibility in ("public", "private") else {}),
        "name": deck.name,
        "commanders": list(deck.commanders),
        "deck_list_fingerprint": fingerprint,
        "total_cards": deck.total_cards(),
    }


def room_deck_editor(
    store: ServerStore, guest_id: str, room_id: str
) -> tuple[str | None, DeckDefinition] | None:
    with store._connection() as connection:
        return room_deck_editor_source(connection, room_id, guest_id)


def clear_deck(
    store: ServerStore, guest_id: str, room_id: str
) -> tuple[dict[str, Any], tuple[str | None, DeckDefinition] | None]:
    from . import store as _store

    with store._connection(write=True) as connection:
        room = connection.execute(
            "SELECT status FROM rooms WHERE room_id = ?",
            (room_id,),
        ).fetchone()
        if room is None:
            raise StoreNotFound("Room not found")
        if room["status"] != "open":
            raise StoreConflict("Deck readiness cannot change after game start")
        seat = connection.execute(
            "SELECT seat, deck_id FROM room_seats WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        ).fetchone()
        if seat is None:
            raise StoreForbidden("Guest does not occupy a room seat")
        previous = room_deck_editor_source(connection, room_id, guest_id)
        connection.execute(
            "UPDATE room_seats SET deck_id = NULL, ready = 0 WHERE room_id = ? AND guest_id = ?",
            (room_id, guest_id),
        )
        connection.execute(
            "UPDATE rooms SET updated_at = ? WHERE room_id = ?",
            (_store.utc_now(), room_id),
        )
    return store.room(room_id, guest_id), previous
