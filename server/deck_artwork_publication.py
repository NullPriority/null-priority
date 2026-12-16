from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import sqlite3
from typing import TYPE_CHECKING, Iterator, NotRequired, TypedDict
from uuid import uuid4

from quorune.carddb import CardDatabase, PrintedCardFace
from quorune.deck import DeckDefinition

from .artwork_frames import ArtworkCrop, ArtworkFrame
from .deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkNotFound
from .deck_artwork_media import portrait_face_digest
from .deck_discovery import public_deck_row

if TYPE_CHECKING:
    from .store import ServerStore


class ArtworkPublicationStatus(TypedDict):
    deck_public: bool
    shared_revision: str | None


class PublicArtworkFace(TypedDict):
    name: str
    oracle: str
    face: int
    image_url: str
    card: NotRequired[dict]
    frame: NotRequired[dict]


def initialize_deck_artwork_publications(connection: sqlite3.Connection) -> None:
    connection.execute("""
        CREATE TABLE IF NOT EXISTS deck_artwork_publications (
          deck_id TEXT PRIMARY KEY REFERENCES decks(deck_id) ON DELETE CASCADE,
          deck_digest TEXT NOT NULL, artwork_revision TEXT NOT NULL, token TEXT NOT NULL UNIQUE
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS deck_artwork_opt_out (
          deck_id TEXT PRIMARY KEY REFERENCES decks(deck_id) ON DELETE CASCADE
        )
    """)
    connection.execute("""
        CREATE TRIGGER IF NOT EXISTS remember_public_artwork_withdrawal
        AFTER UPDATE OF library_public ON decks
        WHEN OLD.library_public = 1 AND NEW.library_public = 0
        BEGIN
          INSERT OR IGNORE INTO deck_artwork_opt_out(deck_id) VALUES(OLD.deck_id);
        END
    """)
    connection.execute("""
        CREATE TRIGGER IF NOT EXISTS clear_public_artwork_when_deck_hidden
        AFTER UPDATE OF library_public, library_removed_at ON decks
        WHEN NEW.library_public != 1 OR NEW.library_removed_at IS NOT NULL
        BEGIN
          DELETE FROM deck_artwork_publications WHERE deck_id=NEW.deck_id;
        END
    """)


@contextmanager
def _publication_connection(store: ServerStore, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    with store._connection(write=write, attach_artwork=True) as connection:
        if not write:
            connection.execute("BEGIN")
        yield connection


def _public_deck(connection: sqlite3.Connection, deck_id: str) -> ArtworkDeck | None:
    row = public_deck_row(connection, deck_id)
    if row is None:
        return None
    definition = DeckDefinition.from_dict(json.loads(row["definition_json"]))
    return ArtworkDeck.from_deck(row["owner_guest_id"], deck_id, definition)


# A public listing includes its selected, immutable approved artwork. Explicit
# revocation and incomplete legacy grants take precedence over that default.
_VISIBLE_SELECTIONS = """
    SELECT profile.deck, profile.owner, profile.digest, profile.selected AS artwork_revision,
           grant.token AS token, grant.artwork_revision AS granted_revision
    FROM deck_artwork.art_profiles profile
    JOIN deck_artwork.art_revisions revision
      ON (revision.owner,revision.deck,revision.digest,revision.id) =
         (profile.owner,profile.deck,profile.digest,profile.selected)
    LEFT JOIN deck_artwork_publications grant ON grant.deck_id=profile.deck
    LEFT JOIN deck_artwork.art_publication_tokens consent
      ON (consent.owner,consent.deck,consent.digest)=(profile.owner,profile.deck,profile.digest)
    WHERE NOT EXISTS (SELECT 1 FROM deck_artwork_opt_out WHERE deck_id=profile.deck)
      AND ((grant.token IS NULL AND consent.token IS NULL) OR
           (grant.deck_digest=profile.digest AND consent.token=grant.token))
"""


def _grant(connection: sqlite3.Connection, deck: ArtworkDeck) -> sqlite3.Row | None:
    return connection.execute(_VISIBLE_SELECTIONS + """
        AND (profile.owner,profile.deck,profile.digest)=(?,?,?)
    """, deck.key).fetchone()


def _image_token(grant: sqlite3.Row) -> str:
    if grant["token"] is None:
        sequence = grant["deck"] + grant["digest"] + grant["artwork_revision"]
        return sha256(sequence.encode("ascii")).hexdigest()[:32]
    if grant["artwork_revision"] == grant["granted_revision"]:
        return grant["token"]
    return sha256((grant["token"] + grant["artwork_revision"]).encode("ascii")).hexdigest()[:32]


def artwork_publication_status(store: ServerStore, deck: ArtworkDeck) -> ArtworkPublicationStatus:
    # Private saves use the library only, including stores with no artwork database yet.
    with store._connection() as connection:
        if _public_deck(connection, deck.deck_id) != deck:
            return {"deck_public": False, "shared_revision": None}
    with _publication_connection(store) as connection:
        is_public = _public_deck(connection, deck.deck_id) == deck
        grant = _grant(connection, deck) if is_public else None
        return {"deck_public": is_public, "shared_revision": grant["artwork_revision"] if grant else None}


def _revision_faces(
    connection: sqlite3.Connection, deck: ArtworkDeck, revision: str, face: tuple[str, int] | None = None,
) -> list[sqlite3.Row]:
    query = """
        SELECT face.oracle, face.face, face.asset,
          COALESCE(portrait.face_digest, pin.face_digest) AS face_digest,
          portrait.kind, portrait.display_name,
          frame.specification AS frame_specification, crop.specification AS crop_specification
        FROM deck_artwork.art_revisions revision
        JOIN deck_artwork.art_revision_faces face ON face.revision=revision.id
        LEFT JOIN deck_artwork.art_revision_face_presentations portrait
          USING (revision,oracle,face)
        LEFT JOIN deck_artwork.art_revision_face_pins pin
          USING (revision,oracle,face)
        LEFT JOIN deck_artwork.art_revision_frames frame ON frame.revision=revision.id
        LEFT JOIN deck_artwork.art_revision_face_crops crop USING (revision,oracle,face)
        WHERE (revision.owner,revision.deck,revision.digest)=(?,?,?) AND revision.id=?
    """
    if face is not None:
        return connection.execute(query + " AND (face.oracle,face.face)=(?,?)", (*deck.key, revision, *face)).fetchall()
    return connection.execute(query + " ORDER BY face.oracle, face.face", (*deck.key, revision)).fetchall()


def _current_face_name(cards: CardDatabase, face: sqlite3.Row) -> str | None:
    try:
        printed = PrintedCardFace.from_view(cards.by_oracle_id(face["oracle"]).presentation_face(face["face"]))
    except (KeyError, IndexError):
        return None
    if face["face_digest"] is not None and face["face_digest"] != portrait_face_digest(face["oracle"], printed):
        return None
    return printed.name


def set_artwork_publication(
    store: ServerStore, deck: ArtworkDeck, cards: CardDatabase, revision: str | None,
) -> ArtworkPublicationStatus:
    with _publication_connection(store, write=True) as connection:
        is_public = _public_deck(connection, deck.deck_id) == deck
        if revision is None:
            connection.execute("INSERT OR IGNORE INTO deck_artwork_opt_out(deck_id) VALUES(?)", (deck.deck_id,))
            connection.execute("DELETE FROM deck_artwork_publications WHERE deck_id=? AND deck_digest=?",
                               (deck.deck_id, deck.digest))
            connection.execute("DELETE FROM deck_artwork.art_publication_tokens WHERE (owner,deck,digest)=(?,?,?)",
                               deck.key)
            return {"deck_public": is_public, "shared_revision": None}
        if not is_public:
            raise ArtworkConflict("Make this saved deck revision public before sharing artwork.")
        profile = connection.execute("""
            SELECT selected FROM deck_artwork.art_profiles WHERE (owner,deck,digest)=(?,?,?)
        """, deck.key).fetchone()
        if profile is None or profile["selected"] != revision:
            raise ArtworkConflict("The selected artwork changed. Reopen the artwork workspace.")
        if not any(_current_face_name(cards, row) for row in _revision_faces(connection, deck, revision)):
            raise ArtworkConflict("The selected artwork has no available card faces to share.")
        current = _grant(connection, deck)
        if current is None:
            connection.execute("DELETE FROM deck_artwork_opt_out WHERE deck_id=?", (deck.deck_id,))
            token = uuid4().hex
            connection.execute("""
                INSERT INTO deck_artwork_publications VALUES (?,?,?,?)
                ON CONFLICT(deck_id) DO UPDATE SET deck_digest=excluded.deck_digest,
                  artwork_revision=excluded.artwork_revision, token=excluded.token
            """, (deck.deck_id, deck.digest, revision, token))
            connection.execute("""
                INSERT INTO deck_artwork.art_publication_tokens VALUES (?,?,?,?)
                ON CONFLICT(owner,deck,digest) DO UPDATE SET token=excluded.token
            """, (*deck.key, token))
        return {"deck_public": True, "shared_revision": revision}


def public_artwork_version(store: ServerStore) -> str | None:
    """Report a site-wide cache version without disclosing a match's submitted decks."""
    with _publication_connection(store) as connection:
        grants = connection.execute(f"""
            SELECT visible.deck, visible.token, visible.artwork_revision
            FROM ({_VISIBLE_SELECTIONS}) visible
            JOIN decks d ON (d.deck_id,d.owner_guest_id)=(visible.deck,visible.owner)
            WHERE d.library_public=1 AND d.library_removed_at IS NULL
            ORDER BY visible.deck
        """).fetchall()
        if not grants:
            return None
        return sha256(json.dumps([tuple(row) for row in grants]).encode("ascii")).hexdigest()


def _published_deck_source(connection: sqlite3.Connection, deck: ArtworkDeck) -> tuple[ArtworkDeck, str] | None:
    choices = []
    direct = None
    for row in connection.execute(
        "SELECT deck AS deck_id FROM deck_artwork.art_profiles WHERE digest=? AND selected IS NOT NULL", (deck.digest,),
    ):
        source = _public_deck(connection, row["deck_id"])
        if source is None or source.digest != deck.digest:
            continue
        grant = _grant(connection, source)
        if grant is None:
            continue
        granted = (source, grant["artwork_revision"])
        if source.deck_id == deck.deck_id:
            direct = granted
            break
        choices.append(granted)
    if direct is None and len(choices) != 1:
        return None
    return direct or choices[0]


def published_preview_revision(store: ServerStore, deck: ArtworkDeck) -> str | None:
    """Find an unambiguous public fallback for internal preview encoding only."""
    with _publication_connection(store) as connection:
        selected = _published_deck_source(connection, deck)
        return selected[1] if selected else None


def published_match_revision(
    store: ServerStore, cards: CardDatabase, game: str, seat: str, oracle: str, face: int,
) -> str | None:
    """Resolve a live public grant for the exact frozen deck, including identical copies."""
    with _publication_connection(store) as connection:
        submitted = connection.execute("""
            SELECT d.deck_id, d.owner_guest_id, d.definition_json,
                   json_extract(d.preflight_json,'$.primer_followed_deck_id') AS source_id
            FROM games g JOIN room_seats s USING(room_id)
            JOIN decks d ON d.deck_id=s.deck_id AND d.owner_guest_id=s.guest_id
            WHERE g.game_id=? AND s.seat=?
        """, (game, seat)).fetchone()
        if submitted is None:
            return None
        deck = ArtworkDeck.from_deck(
            submitted["owner_guest_id"], submitted["deck_id"],
            DeckDefinition.from_dict(json.loads(submitted["definition_json"])),
        )
        if submitted["source_id"]:
            # A liked or followed submission is a projection, not a copy.
            # Never substitute a different owner's same-name or identical list.
            source = _public_deck(connection, submitted["source_id"])
            if source is None or not (grant := _grant(connection, source)):
                return None
            revision = grant["artwork_revision"]
        else:
            selected = _published_deck_source(connection, deck)
            if selected is None:
                return None
            source, revision = selected
        rows = _revision_faces(connection, source, revision, (oracle, face))
        return revision if rows and _current_face_name(cards, rows[0]) else None


def public_artwork_faces(store: ServerStore, cards: CardDatabase, deck_id: str) -> list[PublicArtworkFace]:
    with _publication_connection(store) as connection:
        deck = _public_deck(connection, deck_id)
        if deck is None:
            raise ArtworkNotFound("Published artwork not found.")
        grant = _grant(connection, deck)
        if grant is None:
            return []
        faces = []
        for row in _revision_faces(connection, deck, grant["artwork_revision"]):
            if name := _current_face_name(cards, row):
                result: PublicArtworkFace = {"name": name, "oracle": row["oracle"], "face": row["face"], "image_url": (
                    f"/api/v1/public/decks/{deck_id}/artwork/{_image_token(grant)}/faces/{row['oracle']}/{row['face']}/image"
                )}
                crop = ArtworkCrop.from_storage(row["crop_specification"])
                frame = ArtworkFrame.from_storage(row["frame_specification"])
                if crop is not None or frame is not None or row["display_name"] or row["kind"] == "full_card":
                    card = cards.by_oracle_id(row["oracle"]).presentation_face(row["face"])
                    if row["display_name"]:
                        card["display_name"] = row["display_name"]
                    if row["kind"] == "full_card":
                        card["artwork_kind"] = "full_card"
                    else:
                        if crop is not None:
                            card["crop"] = crop.payload()
                        if frame is not None:
                            result["frame"] = frame.payload()
                    result["card"] = card
                faces.append(result)
        return faces


def public_artwork_image(
    store: ServerStore, cards: CardDatabase, deck_id: str, token: str, oracle: str, face: int,
) -> bytes:
    with _publication_connection(store) as connection:
        deck = _public_deck(connection, deck_id)
        grant = _grant(connection, deck) if deck is not None else None
        if deck is None or grant is None or _image_token(grant) != token:
            raise ArtworkNotFound("Published artwork not found.")
        rows = _revision_faces(connection, deck, grant["artwork_revision"], (oracle, face))
        if not rows or _current_face_name(cards, rows[0]) is None:
            raise ArtworkNotFound("Published artwork not found.")
        asset = connection.execute("SELECT png FROM deck_artwork.art_assets WHERE hash=?", (rows[0]["asset"],)).fetchone()
        if asset is None:
            raise ArtworkNotFound("Published artwork not found.")
        return asset["png"]


def shared_artwork(
    store: ServerStore, cards: CardDatabase, token_hash: str, *, image: str | None = None,
) -> list[tuple[str, str]] | bytes | None:
    """Resolve only approved selected images inside the exact, still-live read-only share."""
    with _publication_connection(store) as connection:
        shared = connection.execute("""
            SELECT d.deck_id, d.owner_guest_id, d.definition_json FROM deck_share_links s
            JOIN decks d ON d.deck_id=s.deck_id
            WHERE s.token_hash=? AND d.library_removed_at IS NULL
        """, (token_hash,)).fetchone()
        if shared is None:
            return None
        deck = ArtworkDeck.from_deck(shared["owner_guest_id"], shared["deck_id"],
                                     DeckDefinition.from_dict(json.loads(shared["definition_json"])))
        grant = _grant(connection, deck)
        if grant is None:
            return None
        faces = []
        for face in _revision_faces(connection, deck, grant["artwork_revision"]):
            key = sha256(f'{_image_token(grant)}:{face["oracle"]}:{face["face"]}'.encode("ascii")).hexdigest()[:32]
            if image and key != image:
                continue
            if name := _current_face_name(cards, face):
                if image:
                    asset = connection.execute("SELECT png FROM deck_artwork.art_assets WHERE hash=?",
                                               (face["asset"],)).fetchone()
                    return asset["png"] if asset else None
                faces.append((name, key))
        return None if image else faces
