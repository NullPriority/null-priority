from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from quorune.match_artwork_subject import MatchArtworkSubject

from .deck_artwork import ArtworkDeck, ArtworkPresentation, ArtworkStore
from .deck_artwork_media import portrait_cache_key


_SCHEMA = """
CREATE TABLE IF NOT EXISTS match_artwork_state (
  game TEXT PRIMARY KEY, epoch INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS match_artwork_choices (
  game TEXT NOT NULL, seat TEXT NOT NULL, revision TEXT NOT NULL REFERENCES art_revisions(id),
  PRIMARY KEY (game, seat)
);
"""


@dataclass(frozen=True, slots=True)
class PublicArtwork:
    cache_key: str
    png: bytes | None
    presentation: ArtworkPresentation | None


class MatchArtworkStore(ArtworkStore):
    def __init__(self, path: Path):
        super().__init__(path)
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

    def select(self, game: str, seat: str, deck: ArtworkDeck, revision: str | None) -> None:
        with self.connection(write=True) as db:
            if revision is None:
                db.execute("DELETE FROM match_artwork_choices WHERE game=? AND seat=?", (game, seat))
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

    def public_image(
        self, game: str, subject: MatchArtworkSubject, known: str | None = None,
    ) -> PublicArtwork | None:
        with self.connection() as db:
            row = db.execute(
                """SELECT f.asset, portrait.kind AS presentation_kind,
                          portrait.face_digest AS presentation_digest, portrait.display_name
                   FROM match_artwork_choices c
                   JOIN art_revision_faces f ON f.revision=c.revision
                   LEFT JOIN art_revision_face_presentations portrait
                   ON portrait.revision=f.revision AND portrait.oracle=f.oracle AND portrait.face=f.face
                   WHERE c.game=? AND c.seat=? AND f.oracle=? AND f.face=?""",
                (game, subject.seat, subject.oracle, subject.face),
            ).fetchone()
            if row is None:
                return None
            asset = row["asset"]
            presentation = ArtworkPresentation.from_row(row)
            cache_key = (
                portrait_cache_key(asset, presentation.face_digest, presentation.kind, presentation.display_name)
                if presentation else asset
            )
            png = None if cache_key == known else db.execute(
                "SELECT png FROM art_assets WHERE hash=?", (asset,),
            ).fetchone()["png"]
            return PublicArtwork(cache_key, png, presentation)
