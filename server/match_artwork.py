from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING
import json

from quorune.deck import DeckDefinition
from quorune.match_artwork_subject import MatchArtworkSubject

from .artwork_frames import ArtworkCrop, ArtworkFrame
from .deck_artwork import ArtworkDeck, ArtworkPresentation, ArtworkStore
from .deck_artwork_media import portrait_cache_key
from .deck_primers import active_revision_id
from .personal_seats import PERSONAL_MODEL, personal_seats

if TYPE_CHECKING:
    from .store import ServerStore


_SCHEMA = """
CREATE TABLE IF NOT EXISTS match_artwork_state (
  game TEXT PRIMARY KEY, epoch INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS match_artwork_choices (
  game TEXT NOT NULL, seat TEXT NOT NULL, revision TEXT NOT NULL REFERENCES art_revisions(id),
  PRIMARY KEY (game, seat)
);
CREATE TABLE IF NOT EXISTS match_artwork_original_choices (
  game TEXT NOT NULL, seat TEXT NOT NULL,
  PRIMARY KEY (game, seat)
);
"""


@dataclass(frozen=True, slots=True)
class PublicArtwork:
    cache_key: str
    png: bytes | None
    presentation: ArtworkPresentation | None
    frame: ArtworkFrame | None = None
    crop: ArtworkCrop | None = None


def match_artwork_decks(store: ServerStore, game: str) -> dict[str, ArtworkDeck]:
    """Find the approved-artwork source for each frozen seat without exposing a deck list."""
    return _artwork_decks(store, game=game)


def room_artwork_decks(store: ServerStore, room: str) -> dict[str, ArtworkDeck]:
    """Use the same saved source while seats are still in the lobby."""
    return _artwork_decks(store, room=room)


def _artwork_decks(store: ServerStore, *, game: str | None = None, room: str | None = None) -> dict[str, ArtworkDeck]:
    with store._connection() as db:
        db.execute("BEGIN")
        if room is None:
            saved = db.execute("SELECT room_id FROM games WHERE game_id=?", (game,)).fetchone()
            if not saved:
                return {}
            room = saved["room_id"]
        players = {p.seat: p.owner for p in personal_seats(db, room=room, include_closed=True)}
        rows = db.execute("""
            SELECT seat.seat, source.library_removed_at AS archived,
                   COALESCE(source.owner_guest_id, submitted.owner_guest_id) AS owner,
                   COALESCE(source.deck_id, submitted.deck_id) AS deck_id,
                   COALESCE(source.definition_json, submitted.definition_json) AS definition_json
            FROM rooms room
            JOIN room_seats seat ON seat.room_id = room.room_id
            JOIN decks submitted ON submitted.deck_id = seat.deck_id
                AND submitted.owner_guest_id = seat.guest_id
            LEFT JOIN room_codex_seats codex ON (codex.room_id, codex.seat) = (room.room_id, seat.seat)
            LEFT JOIN practice_rooms practice ON practice.room_id = room.room_id
                AND practice.owner_guest_id = seat.guest_id
            LEFT JOIN practice_setups setup ON setup.setup_id = practice.setup_id
                AND setup.owner_guest_id = seat.guest_id
            LEFT JOIN decks source ON source.deck_id = COALESCE(
                codex.source_deck_id, setup.source_deck_id,
                json_extract(submitted.preflight_json, '$.primer_source_deck_id')
            ) AND source.owner_guest_id = CASE
                WHEN codex.model = ? THEN json_extract(?, '$.' || seat.seat)
                WHEN codex.source_deck_id IS NOT NULL THEN room.owner_guest_id ELSE seat.guest_id END
                AND source.deck_list_fingerprint = submitted.deck_list_fingerprint
            WHERE room.room_id = ?
            ORDER BY seat.seat
        """, (PERSONAL_MODEL, json.dumps(players), room)).fetchall()
        # A revision archives its predecessor. The match keeps its submitted
        # face selections, never the contents of a later, potentially different
        # deck. Deleting the whole lineage still withdraws the saved source.
        return {
            row["seat"]: ArtworkDeck.from_deck(
                row["owner"], row["deck_id"], DeckDefinition.from_dict(json.loads(row["definition_json"])),
            )
            for row in rows if row["archived"] is None or active_revision_id(db, row["deck_id"])
        }


def _appearance(row):
    asset = row["asset"]
    presentation = ArtworkPresentation.from_row(row)
    key = (portrait_cache_key(asset, presentation.face_digest, presentation.kind, presentation.display_name)
           if presentation else asset)
    illustration = presentation is None or presentation.kind == "illustration"
    frame = ArtworkFrame.from_storage(row["revision_frame"]) if illustration else None
    crop = ArtworkCrop.from_storage(row["crop_specification"]) if illustration else None
    variant = [settings.serialized() for settings in (frame, crop) if settings is not None]
    if variant:
        key = sha256("\n".join((key, *variant)).encode("ascii")).hexdigest()
    return key, presentation, frame, crop


class MatchArtworkStore(ArtworkStore):
    def __init__(self, path: Path):
        super().__init__(path)
        from .release_runtime import managed
        if managed(path) is not None:
            return
        with self.connection() as db:
            db.executescript(_SCHEMA)

    def options(self, owner: str, digest: str) -> list[dict]:
        with self.connection() as db:
            return [
                dict(row) for row in db.execute(
                    """SELECT deck, id, name FROM art_revisions
                       WHERE owner=? AND digest=? ORDER BY rowid DESC""",
                    (owner, digest),
                )
            ]

    def current(self, game: str, seat: str) -> str | None:
        with self.connection() as db:
            choice = db.execute(
                "SELECT revision FROM match_artwork_choices WHERE game=? AND seat=?", (game, seat),
            ).fetchone()
            return choice["revision"] if choice is not None else None

    def status(self, game: str) -> dict:
        with self.connection() as db:
            info = db.execute(
                """SELECT epoch, EXISTS(SELECT 1 FROM match_artwork_choices WHERE game=?) AS active
                   FROM match_artwork_state WHERE game=?""", (game, game),
            ).fetchone()
            return {"epoch": info["epoch"] if info else 0, "active": bool(info and info["active"])}

    def select(
        self, game: str, seat: str, deck: ArtworkDeck, revision: str | None, *, use_default: bool = False,
    ) -> None:
        with self.connection(write=True) as db:
            db.execute("DELETE FROM match_artwork_original_choices WHERE game=? AND seat=?", (game, seat))
            if revision is None:
                db.execute("DELETE FROM match_artwork_choices WHERE game=? AND seat=?", (game, seat))
                if not use_default:
                    db.execute("INSERT INTO match_artwork_original_choices VALUES (?,?)", (game, seat))
            else:
                self._revision(db, deck, revision)
                db.execute(
                    """INSERT INTO match_artwork_choices VALUES(?,?,?)
                       ON CONFLICT(game, seat) DO UPDATE SET revision=excluded.revision""",
                    (game, seat, revision),
                )
            db.execute(
                """INSERT INTO match_artwork_state VALUES(?,1)
                   ON CONFLICT(game) DO UPDATE SET epoch=epoch+1""", (game,),
            )

    def own_preference(self, game: str, seat: str, deck: ArtworkDeck) -> dict:
        with self.connection() as db:
            row = db.execute(
                """SELECT profile.selected AS default_revision,
                          EXISTS(SELECT 1 FROM match_artwork_original_choices WHERE game=? AND seat=?) AS original
                   FROM (SELECT 1) anchor
                   LEFT JOIN art_profiles profile ON (profile.owner,profile.deck,profile.digest)=(?,?,?)""",
                (game, seat, *deck.key),
            ).fetchone()
            return {"default_revision": row["default_revision"], "original": bool(row["original"])}

    def selected_revisions(self, game: str, decks: dict[str, ArtworkDeck]) -> dict[str, str]:
        """Resolve approved match overrides and current saved selections, skipping originals."""
        with self.connection() as db:
            rows = db.execute(
                """SELECT seat, revision FROM match_artwork_choices WHERE game=?""", (game,),
            ).fetchall()
            explicit = {row["seat"]: row["revision"] for row in rows}
            originals = {
                row["seat"] for row in db.execute(
                    "SELECT seat FROM match_artwork_original_choices WHERE game=?", (game,),
                )
            }
            result = {}
            for seat, deck in decks.items():
                if seat in originals:
                    continue
                if seat in explicit:
                    result[seat] = explicit[seat]
                    continue
                profile = db.execute(
                    "SELECT selected FROM art_profiles WHERE (owner,deck,digest)=(?,?,?)", deck.key,
                ).fetchone()
                if profile is not None and profile["selected"]:
                    result[seat] = profile["selected"]
            return result

    def preload_faces(
        self, decks: dict[str, ArtworkDeck], revisions: dict[str, str], owner: str,
    ) -> list[dict]:
        """Only the artwork author may preload faces before they are revealed in the match."""
        faces = []
        with self.connection() as db:
            for seat, revision in revisions.items():
                if decks[seat].owner != owner:
                    continue
                rows = db.execute("""
                    SELECT revision.deck, face.oracle, face.face, face.asset,
                        portrait.kind AS presentation_kind, portrait.face_digest AS presentation_digest,
                        portrait.display_name, frame.specification AS revision_frame, crop.specification AS crop_specification
                    FROM art_revisions revision JOIN art_revision_faces face ON face.revision = revision.id
                    LEFT JOIN art_revision_face_presentations portrait
                      ON (portrait.revision, portrait.oracle, portrait.face) = (face.revision, face.oracle, face.face)
                    LEFT JOIN art_revision_frames frame ON frame.revision = face.revision
                    LEFT JOIN art_revision_face_crops crop
                      ON (crop.revision,crop.oracle,crop.face) = (face.revision,face.oracle,face.face)
                    WHERE revision.id = ? AND revision.owner = ?
                      -- A face-only preload cannot authorize the default for a personalized copy.
                      AND NOT EXISTS (SELECT 1 FROM art_revision_copy_faces c
                        WHERE (c.revision,c.oracle,c.face)=(face.revision,face.oracle,face.face))
                    ORDER BY face.oracle, face.face
                """, (revision, owner)).fetchall()
                faces.extend(
                    {"seat": seat, "oracle": row["oracle"], "face": row["face"], "asset": _appearance(row)[0],
                     "path": f"/api/v1/me/decks/{row['deck']}/artwork/revisions/{revision}/faces/{row['oracle']}/{row['face']}/image"}
                    for row in rows
                )
        return faces

    def public_image(
        self, game: str, subject: MatchArtworkSubject, known: str | None = None, *,
        own_deck: ArtworkDeck | None = None, shared_revision: str | None = None,
    ) -> PublicArtwork | None:
        with self.connection() as db:
            # The route checks visibility before resolving the submitted
            # seat's selection. Opponents can see a revealed face, never
            # the seat's private preload manifest or other candidate art.
            owner_scope = own_deck.key if own_deck else (None, None, None)
            revision = db.execute(
                """SELECT COALESCE(
                       (SELECT revision FROM match_artwork_choices WHERE game=? AND seat=?),
                       (SELECT COALESCE(
                           (SELECT selected FROM art_profiles WHERE (owner,deck,digest)=(?,?,?)), ?
                        ) WHERE NOT EXISTS(SELECT 1 FROM match_artwork_original_choices WHERE game=? AND seat=?))
                   )""",
                (game, subject.seat, *owner_scope, shared_revision if subject.allows_shared_artwork else None,
                 game, subject.seat),
            ).fetchone()[0]
            if revision is None:
                return None
            key = (revision, subject.oracle, subject.face)
            row = db.execute(
                """SELECT c.*, frame.specification AS revision_frame
                   FROM art_revision_copy_faces c
                   LEFT JOIN art_revision_frames frame ON frame.revision=c.revision
                   WHERE (c.revision,c.oracle,c.face,c.copy_number)=(?,?,?,?)""",
                (*key, subject.copy_number),
            ).fetchone() if subject.copy_number is not None else None
            row = row or db.execute(
                """SELECT f.asset, portrait.kind AS presentation_kind,
                          portrait.face_digest AS presentation_digest, portrait.display_name,
                          frame.specification AS revision_frame, crop.specification AS crop_specification
                   FROM art_revision_faces f
                   LEFT JOIN art_revision_frames frame ON frame.revision=f.revision
                   LEFT JOIN art_revision_face_crops crop ON crop.revision=f.revision AND crop.oracle=f.oracle AND crop.face=f.face
                   LEFT JOIN art_revision_face_presentations portrait
                   ON portrait.revision=f.revision AND portrait.oracle=f.oracle AND portrait.face=f.face
                   WHERE (f.revision,f.oracle,f.face)=(?,?,?)""", key,
            ).fetchone()
            if row is None:
                return None
            cache_key, presentation, frame, crop = _appearance(row)
            png = None if cache_key == known else db.execute(
                "SELECT png FROM art_assets WHERE hash=?", (row["asset"],),
            ).fetchone()["png"]
            return PublicArtwork(cache_key, png, presentation, frame, crop)
