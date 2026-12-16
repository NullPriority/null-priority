"""Owner-requested recovery from the immediate parent of an unpainted draft."""

from __future__ import annotations

from dataclasses import dataclass
import json
import sqlite3
from typing import TYPE_CHECKING

from quorune.deck import DeckDefinition

from .deck_artwork import ArtworkCarry, ArtworkConflict, ArtworkDeck, ArtworkStore

if TYPE_CHECKING:
    from .store import ServerStore


@dataclass(frozen=True)
class PreviousArtwork:
    source: ArtworkDeck
    definition: DeckDefinition
    selected: str


def _previous(db: sqlite3.Connection, target: ArtworkDeck) -> PreviousArtwork | None:
    row = db.execute("""
        SELECT old.deck_id, old.definition_json, current.definition_json AS active
        FROM decks current JOIN decks old
          ON old.deck_id=json_extract(current.preflight_json,'$.library_draft.previous_id')
         AND old.owner_guest_id=current.owner_guest_id AND old.library_removed_at IS NOT NULL
         AND json_extract(old.preflight_json,'$.library_draft.revision') + 1
             = json_extract(current.preflight_json,'$.library_draft.revision')
        WHERE current.deck_id=? AND current.owner_guest_id=? AND current.library_removed_at IS NULL
          AND NOT EXISTS (SELECT 1 FROM deck_artwork.art_revisions WHERE owner=? AND deck=? AND digest=?)
    """, (target.deck_id, target.owner, *target.key)).fetchone()
    if not row:
        return None
    current = DeckDefinition.from_dict(json.loads(row["active"]))
    if ArtworkDeck.from_deck(target.owner, target.deck_id, current) != target:
        return None
    definition = DeckDefinition.from_dict(json.loads(row["definition_json"]))
    source = ArtworkDeck.from_deck(target.owner, row["deck_id"], definition)
    selected = db.execute("""
        SELECT p.selected FROM deck_artwork.art_profiles p JOIN deck_artwork.art_revisions r
          ON (r.owner,r.deck,r.digest,r.id)=(p.owner,p.deck,p.digest,p.selected)
        WHERE (p.owner,p.deck,p.digest)=(?,?,?)
    """, source.key).fetchone()
    return PreviousArtwork(source, definition, selected[0]) if selected else None


def previous_artwork(store: ServerStore, target: ArtworkDeck) -> PreviousArtwork | None:
    with store._connection(attach_artwork=True) as db:
        db.execute("BEGIN")
        return _previous(db, target)


def recover_previous(store: ServerStore, target: ArtworkDeck, plan: ArtworkCarry) -> dict:
    # Revalidate the entire link under the same writer lock as the new selection.
    with store._connection(write=True, attach_artwork=True) as db:
        previous = _previous(db, target)
        if not previous or previous.selected != plan.artwork_revision:
            raise ArtworkConflict("This artwork or deck changed. Reopen the artwork studio.")
        result = ArtworkStore.carry_selected(db, previous.source, target, plan)
        if not result["carried"]:
            raise ArtworkConflict("No approved artwork matches the current card faces.")
        return result
