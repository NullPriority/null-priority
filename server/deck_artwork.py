from __future__ import annotations

"""Private artwork revisions keyed to an existing authorized deck definition."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from time import time
from uuid import uuid4

from quorune.carddb import CardDatabase, PrintedCardFace
from quorune.deck import DeckDefinition

from .deck_artwork_media import portrait_face_digest


ARTWORK_TEXT_LIMIT = 400
_GENERATION_EXPIRY_SECONDS = 370


class ArtworkNotFound(ValueError):
    pass


class ArtworkConflict(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ArtworkDeck:
    owner: str
    deck_id: str
    digest: str

    @classmethod
    def from_deck(cls, owner: str, deck_id: str, definition: DeckDefinition) -> ArtworkDeck:
        digest = sha256(json.dumps(definition.to_dict(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return cls(owner, deck_id, digest)

    @property
    def key(self) -> tuple[str, str, str]:
        return self.owner, self.deck_id, self.digest


@dataclass(frozen=True, slots=True)
class ArtworkCarry:
    deck_revision: str
    artwork_revision: str
    current_faces: Mapping[tuple[str, int], str]

    @classmethod
    def from_decks(
        cls, deck_revision: str, artwork_revision: str, cards: CardDatabase,
        source: DeckDefinition, target: DeckDefinition,
    ) -> ArtworkCarry:
        def resolve(deck: DeckDefinition) -> set[str]:
            oracles = set()
            for name in dict.fromkeys(row.name for row in deck.entries):
                try:
                    oracles.add(cards.lookup(name, fuzzy=False).oracle_id)
                except KeyError:
                    continue
            return oracles

        current = {}
        for oracle in resolve(source) & resolve(target):
            card = cards.by_oracle_id(oracle)
            for face in range(len(card.faces) or 1):
                printed = PrintedCardFace.from_view(card.presentation_face(face))
                current[(oracle, face)] = portrait_face_digest(oracle, printed)
        return cls(deck_revision, artwork_revision, current)


@dataclass(frozen=True, slots=True)
class ArtworkPresentation:
    kind: str
    face_digest: str
    display_name: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> ArtworkPresentation | None:
        if row["presentation_kind"] is None:
            return None
        return cls(row["presentation_kind"], row["presentation_digest"], row["display_name"])


@dataclass(frozen=True, slots=True)
class ArtworkImage:
    oracle: str
    face: int
    png: bytes
    asset: str
    presentation: ArtworkPresentation | None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS art_profiles (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL,
  theme TEXT NOT NULL DEFAULT '', selected TEXT,
  PRIMARY KEY (owner, deck, digest)
);
CREATE TABLE IF NOT EXISTS art_assets (hash TEXT PRIMARY KEY, png BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS art_candidates (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL,
  oracle TEXT NOT NULL, face INTEGER NOT NULL, origin TEXT NOT NULL,
  theme TEXT NOT NULL, subject TEXT NOT NULL, attempt INTEGER NOT NULL,
  approved INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL,
  asset TEXT REFERENCES art_assets(hash)
);
CREATE INDEX IF NOT EXISTS art_candidates_deck ON art_candidates(owner, deck, digest);
CREATE TABLE IF NOT EXISTS art_generation_progress (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  expires_at REAL NOT NULL, failure TEXT
);
CREATE TABLE IF NOT EXISTS art_revisions (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL, name TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS art_revisions_deck ON art_revisions(owner, deck, digest);
CREATE TABLE IF NOT EXISTS art_revision_faces (
  revision TEXT NOT NULL REFERENCES art_revisions(id),
  oracle TEXT NOT NULL, face INTEGER NOT NULL, asset TEXT NOT NULL REFERENCES art_assets(hash),
  PRIMARY KEY (revision, oracle, face)
);
CREATE TABLE IF NOT EXISTS art_candidate_presentations (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, face_digest TEXT NOT NULL, display_name TEXT,
  reviewed_asset TEXT REFERENCES art_assets(hash)
);
CREATE TABLE IF NOT EXISTS art_revision_face_presentations (
  revision TEXT NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL,
  kind TEXT NOT NULL, face_digest TEXT NOT NULL, display_name TEXT,
  PRIMARY KEY (revision, oracle, face),
  FOREIGN KEY (revision, oracle, face) REFERENCES art_revision_faces(revision, oracle, face)
);
CREATE TABLE IF NOT EXISTS art_candidate_face_pins (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  face_digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_revision_face_pins (
  revision TEXT NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL,
  face_digest TEXT NOT NULL,
  PRIMARY KEY (revision, oracle, face),
  FOREIGN KEY (revision, oracle, face) REFERENCES art_revision_faces(revision, oracle, face)
);
"""


class ArtworkStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connection() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=8)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _profile(db: sqlite3.Connection, deck: ArtworkDeck) -> sqlite3.Row | None:
        return db.execute(
            "SELECT theme, selected FROM art_profiles WHERE owner=? AND deck=? AND digest=?", deck.key,
        ).fetchone()

    @staticmethod
    def _candidate(db: sqlite3.Connection, deck: ArtworkDeck, candidate: str) -> sqlite3.Row:
        row = db.execute(
            """SELECT c.*, portrait.kind AS presentation_kind, portrait.face_digest AS presentation_digest,
                      portrait.display_name, portrait.reviewed_asset, pin.face_digest AS plain_face_digest,
                      generation.expires_at, generation.failure
               FROM art_candidates c LEFT JOIN art_candidate_presentations portrait ON portrait.candidate=c.id
               LEFT JOIN art_candidate_face_pins pin ON pin.candidate=c.id
               LEFT JOIN art_generation_progress generation ON generation.candidate=c.id
               WHERE c.owner=? AND c.deck=? AND c.digest=? AND c.id=?""", (*deck.key, candidate),
        ).fetchone()
        if row is None:
            raise ArtworkNotFound("Artwork candidate not found.")
        return row

    @staticmethod
    def _generation_state(row: sqlite3.Row) -> dict[str, str]:
        if row["status"] == "pending" and (row["expires_at"] is None or row["expires_at"] <= time()):
            return {"status": "failed", "failure": "generation_interrupted"}
        result = {"status": row["status"]}
        if row["status"] == "failed" and row["failure"]:
            result["failure"] = row["failure"]
        return result

    @staticmethod
    def _start_generation_attempt(db: sqlite3.Connection, candidate: str) -> None:
        db.execute(
            """INSERT INTO art_generation_progress(candidate, expires_at, failure) VALUES (?, ?, NULL)
               ON CONFLICT(candidate) DO UPDATE SET expires_at=excluded.expires_at, failure=NULL""",
            (candidate, time() + _GENERATION_EXPIRY_SECONDS),
        )

    def generation_status(self, deck: ArtworkDeck, candidate: str) -> dict[str, str]:
        with self.connection() as db:
            return self._generation_state(self._candidate(db, deck, candidate))

    @staticmethod
    def _revision(db: sqlite3.Connection, deck: ArtworkDeck, revision: str) -> None:
        if db.execute(
            "SELECT 1 FROM art_revisions WHERE owner=? AND deck=? AND digest=? AND id=?", (*deck.key, revision),
        ).fetchone() is None:
            raise ArtworkNotFound("Artwork revision not found.")

    def read(self, deck: ArtworkDeck) -> dict:
        with self.connection() as db:
            profile = self._profile(db, deck)
            candidates = []
            for row in db.execute(
                """SELECT c.id, c.oracle, c.face, c.origin, c.status, c.approved, c.attempt,
                          portrait.kind AS presentation_kind, portrait.display_name,
                          generation.expires_at, generation.failure
                   FROM art_candidates c LEFT JOIN art_candidate_presentations portrait ON portrait.candidate=c.id
                   LEFT JOIN art_generation_progress generation ON generation.candidate=c.id
                   WHERE c.owner=? AND c.deck=? AND c.digest=? ORDER BY c.rowid DESC""", deck.key,
            ):
                value = {key: row[key] for key in ("id", "oracle", "face", "origin", "status", "approved", "attempt")}
                value.update(self._generation_state(row))
                if row["presentation_kind"] is not None:
                    value.update(kind=row["presentation_kind"], display_name=row["display_name"])
                candidates.append(value)
            revisions = [
                {
                    **dict(row),
                    "faces": [dict(face) for face in db.execute(
                        "SELECT oracle, face FROM art_revision_faces WHERE revision=? ORDER BY oracle, face",
                        (row["id"],),
                    )],
                }
                for row in db.execute(
                    "SELECT id, name FROM art_revisions WHERE owner=? AND deck=? AND digest=? ORDER BY rowid DESC",
                    deck.key,
                )
            ]
        return {
            "deck_revision": deck.digest, "theme": profile["theme"] if profile else "",
            "selected_revision": profile["selected"] if profile else None,
            "candidates": candidates, "revisions": revisions,
        }

    def theme(self, deck: ArtworkDeck, theme: str) -> None:
        with self.connection(write=True) as db:
            db.execute(
                """INSERT INTO art_profiles(owner, deck, digest, theme) VALUES(?,?,?,?)
                   ON CONFLICT(owner, deck, digest) DO UPDATE SET theme=excluded.theme""",
                (*deck.key, theme),
            )

    @staticmethod
    def _asset(db: sqlite3.Connection, png: bytes) -> str:
        digest = sha256(png).hexdigest()
        db.execute("INSERT OR IGNORE INTO art_assets VALUES(?,?)", (digest, png))
        return digest

    @staticmethod
    def _delete_orphan(db: sqlite3.Connection, asset: str | None) -> None:
        if asset is not None:
            db.execute(
                """DELETE FROM art_assets WHERE hash=?
                   AND NOT EXISTS(SELECT 1 FROM art_candidates WHERE asset=?)
                   AND NOT EXISTS(SELECT 1 FROM art_revision_faces WHERE asset=?)""",
                (asset, asset, asset),
            )

    def add_upload(
        self, deck: ArtworkDeck, oracle: str, face: int, png: bytes, *, presentation: ArtworkPresentation | None = None,
    ) -> str:
        candidate = uuid4().hex
        with self.connection(write=True) as db:
            db.execute(
                """INSERT INTO art_candidates(id,owner,deck,digest,oracle,face,origin,theme,subject,attempt,status,asset)
                   VALUES(?,?,?,?,?,?,'import','','',1,'ready',?)""",
                (candidate, *deck.key, oracle, face, self._asset(db, png)),
            )
            self._add_presentation(db, candidate, presentation)
        return candidate

    @staticmethod
    def _add_presentation(
        db: sqlite3.Connection, candidate: str, presentation: ArtworkPresentation | None,
    ) -> None:
        if presentation is not None:
            db.execute(
                "INSERT INTO art_candidate_presentations VALUES(?,?,?,?,NULL)",
                (candidate, presentation.kind, presentation.face_digest, presentation.display_name),
            )

    def begin_generation(
        self, deck: ArtworkDeck, oracle: str, face: int, subject: str, *, candidate: str | None = None,
        presentation: ArtworkPresentation | None = None,
    ) -> tuple[str, int, str, str]:
        with self.connection(write=True) as db:
            if candidate is not None:
                row = self._candidate(db, deck, candidate)
                if row["origin"] != "generation" or self._generation_state(row)["status"] == "pending":
                    raise ArtworkConflict("This candidate cannot be retried right now.")
                attempt = row["attempt"] + 1
                db.execute(
                    """UPDATE art_candidates SET status='pending', approved=0, attempt=?, asset=NULL WHERE id=?""",
                    (attempt, candidate),
                )
                db.execute("UPDATE art_candidate_presentations SET reviewed_asset=NULL WHERE candidate=?", (candidate,))
                self._start_generation_attempt(db, candidate)
                self._delete_orphan(db, row["asset"])
                return candidate, attempt, row["theme"], row["subject"]
            profile = self._profile(db, deck)
            theme = profile["theme"] if profile else ""
            if not theme:
                raise ArtworkConflict("Save a deck theme before generating artwork.")
            candidate = uuid4().hex
            db.execute(
                """INSERT INTO art_candidates(id,owner,deck,digest,oracle,face,origin,theme,subject,attempt,status)
                   VALUES(?,?,?,?,?,?,'generation',?,?,1,'pending')""",
                (candidate, *deck.key, oracle, face, theme, subject),
            )
            self._add_presentation(db, candidate, presentation)
            self._start_generation_attempt(db, candidate)
        return candidate, 1, theme, subject

    def finish_generation(
        self, deck: ArtworkDeck, candidate: str, attempt: int, png: bytes | None, *, failure: str | None = None,
    ) -> None:
        with self.connection(write=True) as db:
            row = db.execute(
                """SELECT 1 FROM art_candidates
                   WHERE owner=? AND deck=? AND digest=? AND id=? AND attempt=? AND status='pending'""",
                (*deck.key, candidate, attempt),
            ).fetchone()
            if row is not None:
                db.execute(
                    "UPDATE art_candidates SET status=?, asset=? WHERE id=?",
                    ("ready" if png else "failed", self._asset(db, png) if png else None, candidate),
                )
                db.execute("UPDATE art_generation_progress SET failure=? WHERE candidate=?",
                           (None if png else failure, candidate))

    def review(
        self, deck: ArtworkDeck, candidate: str, approved: bool, *,
        presentation_review: tuple[str, str, str | None] | None = None, plain_face_digest: str | None = None,
    ) -> None:
        with self.connection(write=True) as db:
            row = self._candidate(db, deck, candidate)
            if row["status"] != "ready":
                raise ArtworkConflict("Open a finished candidate before reviewing it.")
            if row["presentation_kind"] is not None:
                expected = row["asset"], row["presentation_digest"], row["display_name"]
                if approved and presentation_review != expected:
                    raise ArtworkConflict("Review this exact image and confirm the card details before approving.")
                db.execute("UPDATE art_candidate_presentations SET reviewed_asset=? WHERE candidate=?",
                           (row["asset"] if approved else None, candidate))
            elif approved and plain_face_digest is not None:
                db.execute(
                    """INSERT INTO art_candidate_face_pins VALUES(?,?)
                       ON CONFLICT(candidate) DO UPDATE SET face_digest=excluded.face_digest""",
                    (candidate, plain_face_digest),
                )
            elif not approved:
                db.execute("DELETE FROM art_candidate_face_pins WHERE candidate=?", (candidate,))
            db.execute("UPDATE art_candidates SET approved=? WHERE id=?", (int(approved), candidate))

    def candidate_presentation(
        self, deck: ArtworkDeck, candidate: str,
    ) -> tuple[str, int, ArtworkPresentation | None]:
        with self.connection() as db:
            row = self._candidate(db, deck, candidate)
            return row["oracle"], row["face"], ArtworkPresentation.from_row(row)

    def remove(self, deck: ArtworkDeck, candidate: str) -> None:
        with self.connection(write=True) as db:
            row = self._candidate(db, deck, candidate)
            db.execute("DELETE FROM art_candidates WHERE id=?", (candidate,))
            self._delete_orphan(db, row["asset"])

    def create_revision(self, deck: ArtworkDeck, name: str, candidates: list[str]) -> str:
        revision = uuid4().hex
        with self.connection(write=True) as db:
            rows = [self._candidate(db, deck, candidate) for candidate in candidates]
            if len({(row["oracle"], row["face"]) for row in rows}) != len(rows):
                raise ArtworkConflict("Choose one approved candidate per card face.")
            if any(not row["approved"] or row["status"] != "ready" or (
                row["presentation_kind"] is not None and row["reviewed_asset"] != row["asset"]
            ) for row in rows):
                raise ArtworkConflict("Approve each selected candidate before creating a revision.")
            db.execute("INSERT INTO art_revisions VALUES(?,?,?,?,?)", (revision, *deck.key, name))
            db.executemany(
                "INSERT INTO art_revision_faces VALUES(?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["asset"]) for row in rows],
            )
            db.executemany(
                "INSERT INTO art_revision_face_presentations VALUES(?,?,?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["presentation_kind"],
                  row["presentation_digest"], row["display_name"])
                 for row in rows if row["presentation_kind"] is not None],
            )
            db.executemany(
                "INSERT INTO art_revision_face_pins VALUES(?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["plain_face_digest"])
                 for row in rows if row["plain_face_digest"] is not None],
            )
        return revision

    def select_revision(self, deck: ArtworkDeck, revision: str | None) -> None:
        with self.connection(write=True) as db:
            if revision is not None:
                self._revision(db, deck, revision)
            db.execute(
                """INSERT INTO art_profiles(owner, deck, digest, selected) VALUES(?,?,?,?)
                   ON CONFLICT(owner, deck, digest) DO UPDATE SET selected=excluded.selected""",
                (*deck.key, revision),
            )

    @staticmethod
    def carry_selected(
        db: sqlite3.Connection, source: ArtworkDeck, target: ArtworkDeck, plan: ArtworkCarry,
    ) -> dict:
        """Copy immutable approved references inside the library save transaction."""
        if source.owner != target.owner or source.digest != plan.deck_revision or source.deck_id == target.deck_id:
            raise ArtworkConflict("Artwork carry requires the exact previous saved revision and a new deck revision.")
        selected = db.execute(
            """SELECT r.name, p.selected FROM deck_artwork.art_revisions r
               LEFT JOIN deck_artwork.art_profiles p ON p.owner=r.owner AND p.deck=r.deck AND p.digest=r.digest
               WHERE r.owner=? AND r.deck=? AND r.digest=? AND r.id=?""",
            (*source.key, plan.artwork_revision),
        ).fetchone()
        if selected is None:
            raise ArtworkNotFound("Artwork revision not found.")
        if selected["selected"] != plan.artwork_revision:
            raise ArtworkConflict("The selected artwork changed. Reopen the deck before carrying it forward.")

        retained = []
        off_deck = unverified = 0
        for row in db.execute(
            """SELECT f.oracle, f.face, f.asset, portrait.kind, portrait.display_name,
                      COALESCE(portrait.face_digest, pin.face_digest) AS face_digest
               FROM deck_artwork.art_revision_faces f
               LEFT JOIN deck_artwork.art_revision_face_presentations portrait
                 ON portrait.revision=f.revision AND portrait.oracle=f.oracle AND portrait.face=f.face
               LEFT JOIN deck_artwork.art_revision_face_pins pin
                 ON pin.revision=f.revision AND pin.oracle=f.oracle AND pin.face=f.face
               WHERE f.revision=? ORDER BY f.oracle, f.face""", (plan.artwork_revision,),
        ):
            expected = plan.current_faces.get((row["oracle"], row["face"]))
            if expected is None:
                off_deck += 1
            elif row["face_digest"] != expected:
                unverified += 1
            else:
                retained.append(row)

        revision = uuid4().hex if retained else None
        if revision:
            db.execute("INSERT INTO deck_artwork.art_revisions VALUES(?,?,?,?,?)", (revision, *target.key, selected["name"]))
            db.executemany(
                "INSERT INTO deck_artwork.art_revision_faces VALUES(?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["asset"]) for row in retained],
            )
            db.executemany(
                "INSERT INTO deck_artwork.art_revision_face_presentations VALUES(?,?,?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["kind"], row["face_digest"], row["display_name"])
                 for row in retained if row["kind"] is not None],
            )
            db.executemany(
                "INSERT INTO deck_artwork.art_revision_face_pins VALUES(?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["face_digest"])
                 for row in retained if row["kind"] is None],
            )
            db.execute(
                "INSERT INTO deck_artwork.art_profiles(owner, deck, digest, selected) VALUES(?,?,?,?)",
                (*target.key, revision),
            )
        return {"revision": revision, "carried": len(retained), "off_deck": off_deck, "unverified": unverified}

    def image(self, deck: ArtworkDeck, identifier: str, *, face: tuple[str, int] | None = None) -> ArtworkImage:
        with self.connection() as db:
            if face is None:
                row = self._candidate(db, deck, identifier)
            else:
                self._revision(db, deck, identifier)
                row = db.execute(
                    """SELECT f.oracle, f.face, f.asset, portrait.kind AS presentation_kind,
                              portrait.face_digest AS presentation_digest, portrait.display_name
                       FROM art_revision_faces f LEFT JOIN art_revision_face_presentations portrait
                       ON portrait.revision=f.revision AND portrait.oracle=f.oracle AND portrait.face=f.face
                       WHERE f.revision=? AND f.oracle=? AND f.face=?""",
                    (identifier, *face),
                ).fetchone()
            if row is None or row["asset"] is None:
                raise ArtworkNotFound("Artwork image not found.")
            png = db.execute("SELECT png FROM art_assets WHERE hash=?", (row["asset"],)).fetchone()["png"]
            return ArtworkImage(row["oracle"], row["face"], png, row["asset"], ArtworkPresentation.from_row(row))
