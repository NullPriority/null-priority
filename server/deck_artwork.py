from __future__ import annotations

"""Private artwork revisions keyed to an existing authorized deck definition."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Literal
import sqlite3
from time import time
from uuid import uuid4
from zipfile import ZipFile

from . import artwork_type_policy as typography
from quorune.carddb import CardDatabase, PrintedCardFace
from quorune.card_printing import CardPrinting
from quorune.deck import DeckDefinition

from .artwork_frames import ArtworkCrop, ArtworkFrame
from .artwork_studio_direction import artwork_brief_base
from .deck_artwork_media import portrait_face_digest
from .deck_tokens import resolve_saved_deck_card


ARTWORK_TEXT_LIMIT = 400
ARTWORK_THEME_WORD_LIMIT = 200
ARTWORK_UNUSED_DAYS = 90
_ARTWORK_RETENTION_SECONDS = ARTWORK_UNUSED_DAYS * 24 * 60 * 60
_ORPHAN_PREDICATE = """
    NOT EXISTS(SELECT 1 FROM art_candidates WHERE asset=art_assets.hash)
    AND NOT EXISTS(SELECT 1 FROM art_revision_faces WHERE asset=art_assets.hash)
    AND NOT EXISTS(SELECT 1 FROM art_revision_copy_faces WHERE asset=art_assets.hash)
    AND NOT EXISTS(SELECT 1 FROM art_theme_direction WHERE asset=art_assets.hash)
    AND NOT EXISTS(SELECT 1 FROM art_candidate_presentations WHERE reviewed_asset=art_assets.hash)
    AND NOT EXISTS(SELECT 1 FROM art_candidate_printing_references WHERE asset=art_assets.hash)
    AND NOT EXISTS(SELECT 1 FROM art_candidate_layer_proofs WHERE asset=art_assets.hash)
    AND NOT EXISTS(SELECT 1 FROM art_studio_adjustments WHERE source_asset=art_assets.hash)
"""
ARTWORK_THEME_LENGTH_LIMIT = 4000
ARTWORK_REFERENCE_LIMIT = 120
_GENERATION_EXPIRY_SECONDS = 370
_QUEUED_RENDER_EXPIRY_SECONDS = 90


def recipe_item(oracle: str, copy_number: int | None) -> str:
    """Use the queue's opaque item column. Unnumbered legacy keys remain unchanged."""
    return f"{oracle}#{copy_number}" if copy_number is not None else oracle


def recipe_destination(item: str) -> tuple[str, int | None]:
    oracle, separator, number = item.partition("#")
    return (oracle, int(number)) if separator and number.isdecimal() else (item, None)


class ArtworkNotFound(ValueError):
    pass


class ArtworkConflict(ValueError):
    pass


class ArtworkStorageBusy(sqlite3.OperationalError):
    """An artwork SQLite transaction could not obtain a lock."""


class ArtworkQueueFull(ArtworkConflict):
    pass


def checked_theme_brief(value: str) -> str:
    brief = value.strip()
    if len(brief) > ARTWORK_THEME_LENGTH_LIMIT or len(artwork_brief_base(brief).split()) > ARTWORK_THEME_WORD_LIMIT:
        raise ValueError("Keep the freeform theme to 200 words and the full direction to 4,000 characters.")
    if "Typography: {" in brief:
        typography.recipe_profile(brief, None)
    return brief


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
    copy_counts: Mapping[str, int] = field(default_factory=dict)

    @classmethod
    def from_decks(
        cls, deck_revision: str, artwork_revision: str, cards: CardDatabase,
        source: DeckDefinition, target: DeckDefinition,
    ) -> ArtworkCarry:
        def resolve(deck: DeckDefinition) -> dict[str, int]:
            counts = {}
            for entry in deck.entries:
                if (record := resolve_saved_deck_card(cards, entry)) is not None:
                    counts[record.oracle_id] = counts.get(record.oracle_id, 0) + entry.quantity
            return counts

        target_counts = resolve(target)
        current = {}
        for oracle in resolve(source).keys() & target_counts.keys():
            card = cards.by_oracle_id(oracle)
            for face in range(len(card.faces) or 1):
                printed = PrintedCardFace.from_view(card.presentation_face(face))
                current[(oracle, face)] = portrait_face_digest(oracle, printed)
        return cls(deck_revision, artwork_revision, current, target_counts)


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
    frame: ArtworkFrame | None = None
    crop: ArtworkCrop | None = None
    overart_source: Literal["printing", "cropped"] | None = None
    overart_blank: bool = False
    overart_bleed: bool = False
    recipe_brief: str | None = None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS art_profiles (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL,
  theme TEXT NOT NULL DEFAULT '', selected TEXT,
  PRIMARY KEY (owner, deck, digest)
);
CREATE TABLE IF NOT EXISTS art_profile_references (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL, reference TEXT NOT NULL,
  PRIMARY KEY (owner, deck, digest),
  FOREIGN KEY (owner, deck, digest) REFERENCES art_profiles(owner, deck, digest) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_publication_tokens (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL, token TEXT NOT NULL,
  PRIMARY KEY (owner, deck, digest),
  FOREIGN KEY (owner, deck, digest) REFERENCES art_profiles(owner, deck, digest) ON DELETE CASCADE
);
DROP TRIGGER IF EXISTS clear_public_artwork_when_selection_changes;
DROP TRIGGER IF EXISTS clear_public_artwork_when_selection_cleared;
CREATE TRIGGER IF NOT EXISTS block_implicit_sharing_on_clear
BEFORE UPDATE OF selected ON art_profiles
WHEN OLD.selected IS NOT NULL AND NEW.selected IS NULL
BEGIN
    INSERT INTO art_publication_tokens(owner,deck,digest,token)
    VALUES(OLD.owner,OLD.deck,OLD.digest,'withdrawn')
    ON CONFLICT(owner,deck,digest) DO UPDATE SET token='withdrawn';
END;
CREATE TABLE IF NOT EXISTS art_assets (hash TEXT PRIMARY KEY, png BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS art_theme_direction (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL,
  asset TEXT REFERENCES art_assets(hash), notes TEXT NOT NULL DEFAULT '', guide TEXT,
  PRIMARY KEY (owner, deck, digest),
  FOREIGN KEY (owner, deck, digest) REFERENCES art_profiles(owner, deck, digest) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_candidates (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL,
  oracle TEXT NOT NULL, face INTEGER NOT NULL, origin TEXT NOT NULL,
  theme TEXT NOT NULL, subject TEXT NOT NULL, attempt INTEGER NOT NULL,
  approved INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL,
  asset TEXT REFERENCES art_assets(hash)
);
CREATE INDEX IF NOT EXISTS art_candidates_deck ON art_candidates(owner, deck, digest);
CREATE INDEX IF NOT EXISTS art_candidates_asset ON art_candidates(asset);
CREATE TABLE IF NOT EXISTS art_candidate_activity (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE, touched INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS art_candidate_activity_age ON art_candidate_activity(touched);
CREATE TABLE IF NOT EXISTS art_candidate_retention_holds (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE
);
CREATE TRIGGER IF NOT EXISTS track_art_candidate_insert AFTER INSERT ON art_candidates
BEGIN
  INSERT INTO art_candidate_activity VALUES(NEW.id, unixepoch());
END;
CREATE TRIGGER IF NOT EXISTS track_art_candidate_update AFTER UPDATE OF approved, asset, status ON art_candidates
BEGIN
  INSERT INTO art_candidate_activity VALUES(NEW.id, unixepoch())
  ON CONFLICT(candidate) DO UPDATE SET touched=excluded.touched;
END;
INSERT OR IGNORE INTO art_candidate_activity SELECT id, unixepoch() FROM art_candidates;
CREATE TABLE IF NOT EXISTS art_orphan_activity (
  asset TEXT PRIMARY KEY REFERENCES art_assets(hash) ON DELETE CASCADE, since INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS art_candidate_references (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE, reference TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_candidate_printing_references (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  asset TEXT REFERENCES art_assets(hash)
);
CREATE INDEX IF NOT EXISTS art_candidate_printing_asset ON art_candidate_printing_references(asset);
CREATE TABLE IF NOT EXISTS art_candidate_flavor (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE, flavor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_candidate_copy_targets (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  copy_number INTEGER NOT NULL CHECK (copy_number > 0)
);
CREATE TABLE IF NOT EXISTS art_candidate_source_printings (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  specification TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_candidate_studio_layers (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_candidate_layer_proofs (
  candidate TEXT NOT NULL REFERENCES art_candidate_studio_layers(candidate) ON DELETE CASCADE,
  role TEXT NOT NULL, asset TEXT NOT NULL REFERENCES art_assets(hash),
  PRIMARY KEY (candidate, role)
);
CREATE INDEX IF NOT EXISTS art_candidate_layer_asset ON art_candidate_layer_proofs(asset);
CREATE TABLE IF NOT EXISTS art_studio_adjustments (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  focus TEXT NOT NULL, source_asset TEXT NOT NULL REFERENCES art_assets(hash)
);
CREATE INDEX IF NOT EXISTS art_studio_source_asset ON art_studio_adjustments(source_asset);
CREATE TABLE IF NOT EXISTS art_candidate_text_warnings (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_generation_progress (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  expires_at REAL NOT NULL, failure TEXT
);
CREATE TABLE IF NOT EXISTS art_asset_recipes (
  owner TEXT NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL,
  asset TEXT NOT NULL REFERENCES art_assets(hash) ON DELETE CASCADE, recipe TEXT NOT NULL,
  PRIMARY KEY(owner, oracle, face, asset, recipe)
);
CREATE INDEX IF NOT EXISTS art_asset_recipes_asset ON art_asset_recipes(asset);
CREATE TABLE IF NOT EXISTS art_render_queue (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  queued_at REAL NOT NULL, started_at REAL
);
CREATE TABLE IF NOT EXISTS art_revisions (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL, name TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS art_revisions_deck ON art_revisions(owner, deck, digest);
CREATE TABLE IF NOT EXISTS art_revision_frames (
  revision TEXT PRIMARY KEY REFERENCES art_revisions(id) ON DELETE CASCADE,
  specification TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_revision_faces (
  revision TEXT NOT NULL REFERENCES art_revisions(id),
  oracle TEXT NOT NULL, face INTEGER NOT NULL, asset TEXT NOT NULL REFERENCES art_assets(hash),
  PRIMARY KEY (revision, oracle, face)
);
CREATE INDEX IF NOT EXISTS art_revision_faces_asset ON art_revision_faces(asset);
CREATE TABLE IF NOT EXISTS art_revision_copy_faces (
  revision TEXT NOT NULL REFERENCES art_revisions(id) ON DELETE CASCADE,
  oracle TEXT NOT NULL, face INTEGER NOT NULL, copy_number INTEGER NOT NULL CHECK (copy_number > 0),
  asset TEXT NOT NULL REFERENCES art_assets(hash), presentation_kind TEXT, presentation_digest TEXT NOT NULL,
  display_name TEXT, crop_specification TEXT, recipe_brief TEXT,
  PRIMARY KEY (revision, oracle, face, copy_number)
);
CREATE INDEX IF NOT EXISTS art_revision_copy_faces_asset ON art_revision_copy_faces(asset);
CREATE TABLE IF NOT EXISTS art_revision_face_recipes (
  revision TEXT NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL, brief TEXT NOT NULL,
  PRIMARY KEY (revision, oracle, face),
  FOREIGN KEY (revision, oracle, face) REFERENCES art_revision_faces(revision, oracle, face) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS art_theme_direction_asset ON art_theme_direction(asset);
CREATE TABLE IF NOT EXISTS art_candidate_presentations (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, face_digest TEXT NOT NULL, display_name TEXT,
  reviewed_asset TEXT REFERENCES art_assets(hash)
);
CREATE INDEX IF NOT EXISTS art_candidate_reviewed_asset ON art_candidate_presentations(reviewed_asset);
CREATE TABLE IF NOT EXISTS art_revision_face_presentations (
  revision TEXT NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL,
  kind TEXT NOT NULL, face_digest TEXT NOT NULL, display_name TEXT,
  PRIMARY KEY (revision, oracle, face),
  FOREIGN KEY (revision, oracle, face) REFERENCES art_revision_faces(revision, oracle, face)
);
CREATE TABLE IF NOT EXISTS art_candidate_crops (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  specification TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_revision_face_crops (
  revision TEXT NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL,
  specification TEXT NOT NULL,
  PRIMARY KEY (revision, oracle, face),
  FOREIGN KEY (revision, oracle, face) REFERENCES art_revision_faces(revision, oracle, face)
);
CREATE TABLE IF NOT EXISTS art_candidate_face_pins (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  face_digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_overart_blanks (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_overart_bleed (
  candidate TEXT PRIMARY KEY REFERENCES art_overart_blanks(candidate) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_overart_sources (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  format TEXT NOT NULL CHECK (format IN ('printing', 'cropped'))
);
CREATE TABLE IF NOT EXISTS art_revision_face_pins (
  revision TEXT NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL,
  face_digest TEXT NOT NULL,
  PRIMARY KEY (revision, oracle, face),
  FOREIGN KEY (revision, oracle, face) REFERENCES art_revision_faces(revision, oracle, face)
);
"""


def erase_account_artwork(connection: sqlite3.Connection, owner: str) -> None:
    """Erase account-owned work in the caller's attached artwork transaction."""
    params = (owner,)
    connection.execute("""
        UPDATE deck_artwork.match_artwork_state SET epoch = epoch + 1
        WHERE game IN (
            SELECT m.game FROM deck_artwork.match_artwork_choices m
            JOIN deck_artwork.art_revisions r ON r.id = m.revision WHERE r.owner = ?
        )
    """, params)
    connection.execute("""
        DELETE FROM deck_artwork.match_artwork_choices
        WHERE revision IN (SELECT id FROM deck_artwork.art_revisions WHERE owner = ?)
    """, params)
    connection.execute("""
        DELETE FROM deck_artwork.art_revision_faces
        WHERE revision IN (SELECT id FROM deck_artwork.art_revisions WHERE owner = ?)
    """, params)
    for table in ("art_deck_batches", "art_candidates", "art_revisions", "art_profiles", "art_asset_recipes",
                  "art_recipe_ingredients", "art_saved_recipes", "art_deck_recipe_assignments", "art_recipe_runs"):
        connection.execute(f"DELETE FROM deck_artwork.{table} WHERE owner = ?", params)
    connection.execute("""
        DELETE FROM deck_artwork.art_assets WHERE NOT EXISTS (
            SELECT 1 FROM deck_artwork.art_candidates WHERE asset = art_assets.hash
            UNION ALL SELECT 1 FROM deck_artwork.art_revision_faces WHERE asset = art_assets.hash
            UNION ALL SELECT 1 FROM deck_artwork.art_revision_copy_faces WHERE asset = art_assets.hash
            UNION ALL SELECT 1 FROM deck_artwork.art_theme_direction WHERE asset = art_assets.hash
            UNION ALL SELECT 1 FROM deck_artwork.art_candidate_presentations WHERE reviewed_asset = art_assets.hash
            UNION ALL SELECT 1 FROM deck_artwork.art_candidate_printing_references WHERE asset = art_assets.hash
            UNION ALL SELECT 1 FROM deck_artwork.art_candidate_layer_proofs WHERE asset = art_assets.hash
            UNION ALL SELECT 1 FROM deck_artwork.art_studio_adjustments WHERE source_asset = art_assets.hash
        )
    """)


class ArtworkStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connection() as db:
            db.executescript(_SCHEMA)
            from .artwork_recipe_library import RECIPE_SCHEMA
            db.executescript(RECIPE_SCHEMA)
            db.executescript(typography.SCHEMA)
            self._backfill_revision_recipes(db)

    @staticmethod
    def _backfill_revision_recipes(db: sqlite3.Connection) -> None:
        # Legacy revisions have no candidate ID. A unique matching brief is
        # attributable by owner, face, exact image, and presentation.
        db.execute("""
            INSERT OR IGNORE INTO art_revision_face_recipes(revision,oracle,face,brief)
            SELECT f.revision,f.oracle,f.face,min(c.theme)
              FROM art_revision_faces f JOIN art_revisions r ON r.id=f.revision
              LEFT JOIN art_revision_face_presentations shown ON (shown.revision,shown.oracle,shown.face)=(f.revision,f.oracle,f.face)
              JOIN art_candidates c ON (c.owner,c.oracle,c.face,c.asset)=(r.owner,f.oracle,f.face,f.asset)
              LEFT JOIN art_candidate_presentations candidate ON candidate.candidate=c.id
             WHERE c.approved AND c.status='ready' AND trim(c.theme)!=''
               AND c.origin IN ('generation','feedback','adjustment','batch')
               AND candidate.kind IS shown.kind AND candidate.face_digest IS shown.face_digest
               AND candidate.display_name IS shown.display_name
               AND NOT EXISTS (SELECT 1 FROM art_revision_face_recipes current
                               WHERE (current.revision,current.oracle,current.face)=(f.revision,f.oracle,f.face))
             GROUP BY f.revision,f.oracle,f.face HAVING count(DISTINCT c.theme)=1
        """)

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
        except sqlite3.OperationalError as exc:
            if (getattr(exc, "sqlite_errorcode", 0) & 0xff) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise ArtworkStorageBusy("Artwork storage is busy. Try again shortly.") from exc
            raise
        finally:
            db.close()

    @staticmethod
    def matching_recipe_faces(db: sqlite3.Connection, deck: ArtworkDeck, brief: str) -> set[tuple[str, int]]:
        """Match the active artwork by recipe, including renders from before recipe provenance was stored."""
        matches = typography.cache_filter(db, deck, brief)
        return {
            (row["oracle"], row["face"]) for row in db.execute(
                """SELECT f.oracle, f.face, f.asset FROM art_profiles p JOIN art_revision_faces f ON f.revision=p.selected
                   LEFT JOIN art_revision_face_recipes recipe USING (revision,oracle,face)
                   WHERE (p.owner,p.deck,p.digest)=(?,?,?) AND (
                     recipe.brief=? OR (recipe.brief IS NULL AND (
                     EXISTS(SELECT 1 FROM art_asset_recipes r
                            WHERE (r.owner,r.oracle,r.face,r.asset,r.recipe)=(p.owner,f.oracle,f.face,f.asset,?))
                     OR EXISTS(SELECT 1 FROM art_candidates c JOIN art_candidate_presentations placement ON placement.candidate=c.id
                               WHERE (c.owner,c.oracle,c.face,c.asset,c.theme)=(p.owner,f.oracle,f.face,f.asset,?)
                               AND c.origin IN ('generation','feedback') AND c.status='ready' AND placement.kind='full_card')
                     ))
                   )""",
                (*deck.key, brief, sha256(brief.encode()).hexdigest(), brief),
            ) if matches(row["asset"])
        }

    @staticmethod
    def ready_recipe_drafts(
        db: sqlite3.Connection, deck: ArtworkDeck, brief: str, source_printings: Mapping[tuple[str, int], CardPrinting],
    ) -> tuple[dict[tuple[str, int], str], set[tuple[str, int]]]:
        drafts = {}
        matches = typography.cache_filter(db, deck, brief)
        changed = set()
        for row in db.execute(
            """SELECT c.oracle, c.face, c.id, c.origin, c.theme, c.approved, c.asset, source.specification, target.copy_number, tp.profile
               FROM art_candidates c LEFT JOIN art_candidate_copy_targets target ON target.candidate=c.id
               JOIN art_candidate_presentations p ON p.candidate=c.id AND p.kind='full_card'
               LEFT JOIN art_candidate_typography tp ON tp.candidate=c.id
               LEFT JOIN art_candidate_source_printings source ON source.candidate=c.id
               LEFT JOIN art_overart_blanks b ON b.candidate=c.id
               LEFT JOIN art_overart_sources overart ON overart.candidate=c.id
               WHERE (c.owner,c.deck,c.digest)=(?,?,?) AND c.status='ready' AND c.asset IS NOT NULL
               AND b.candidate IS NULL AND overart.candidate IS NULL ORDER BY c.rowid DESC""",
            deck.key,
        ):
            key = (recipe_item(row["oracle"], row["copy_number"]), row["face"])
            if key in drafts or row["approved"] or row["origin"] not in {"generation", "feedback"}:
                continue
            printing = source_printings.get(key)
            if printing is not None and (
                not row["specification"] or CardPrinting.from_dict(json.loads(row["specification"])) != printing
            ):
                changed.add(key)
                continue
            if row["theme"] == brief and matches(row["asset"], row["profile"]):
                drafts[key] = row["id"]
        return drafts, changed

    @staticmethod
    def _profile(db: sqlite3.Connection, deck: ArtworkDeck) -> sqlite3.Row | None:
        return db.execute(
            """SELECT theme, selected, COALESCE(brief.reference, '') AS reference
               FROM art_profiles profile LEFT JOIN art_profile_references brief USING (owner,deck,digest)
               WHERE (profile.owner,profile.deck,profile.digest)=(?,?,?)""", deck.key,
        ).fetchone()

    @staticmethod
    def _candidate(db: sqlite3.Connection, deck: ArtworkDeck, candidate: str) -> sqlite3.Row:
        row = db.execute(
            """SELECT c.*, portrait.kind AS presentation_kind, portrait.face_digest AS presentation_digest,
                      portrait.display_name, portrait.reviewed_asset, pin.face_digest AS plain_face_digest,
                      crop.specification AS crop_specification, generation.expires_at, generation.failure,
                      queue.queued_at, queue.started_at,
                      text_warning.candidate IS NOT NULL AS text_check_warning, typography.report AS typography_report,
                      typography.profile AS typography_profile,
                      blank.candidate IS NOT NULL AS overart_blank, source.format AS overart_source,
                      bleed.candidate IS NOT NULL AS overart_bleed,
                      COALESCE(brief.reference, '') AS reference
               FROM art_candidates c LEFT JOIN art_candidate_presentations portrait ON portrait.candidate=c.id
               LEFT JOIN art_candidate_face_pins pin ON pin.candidate=c.id
               LEFT JOIN art_candidate_crops crop ON crop.candidate=c.id
               LEFT JOIN art_generation_progress generation ON generation.candidate=c.id
               LEFT JOIN art_render_queue queue ON queue.candidate=c.id
               LEFT JOIN art_overart_blanks blank ON blank.candidate=c.id
               LEFT JOIN art_overart_bleed bleed ON bleed.candidate=c.id
               LEFT JOIN art_overart_sources source ON source.candidate=c.id
               LEFT JOIN art_candidate_references brief ON brief.candidate=c.id
               LEFT JOIN art_candidate_text_warnings text_warning ON text_warning.candidate=c.id
                   LEFT JOIN art_candidate_typography typography ON typography.candidate=c.id
               WHERE c.owner=? AND c.deck=? AND c.digest=? AND c.id=?""", (*deck.key, candidate),
        ).fetchone()
        if row is None:
            raise ArtworkNotFound("Artwork candidate not found.")
        return row

    @staticmethod
    def _generation_state(row: sqlite3.Row) -> dict:
        if row["status"] == "pending" and (row["expires_at"] is None or row["expires_at"] <= time()):
            return {"status": "failed", "failure": "generation_interrupted"}
        result: dict = {"status": row["status"]}
        if row["typography_report"]:
            result["typography_check"] = json.loads(row["typography_report"])
        if row["status"] == "pending" and row["queued_at"] is not None:
            result["queued_at"] = row["queued_at"]
            result["queue_state"] = "queued" if row["started_at"] is None else "rendering"
            if row["started_at"] is not None:
                result["started_at"] = row["started_at"]
        if row["text_check_warning"]:
            result["text_check_warning"] = True
        if row["status"] == "failed" and row["failure"]:
            result["failure"] = row["failure"]
            if row["origin"] in {"feedback", "generation"} and row["asset"] is not None:
                result["editable_draft"] = True
        return result

    @staticmethod
    def _render_expiry_seconds(db: sqlite3.Connection, candidate: str) -> int:
        layered = db.execute("SELECT 1 FROM art_candidate_studio_layers WHERE candidate=?", (candidate,)).fetchone()
        return _GENERATION_EXPIRY_SECONDS * (4 if layered else 2)

    @classmethod
    def _start_generation_attempt(cls, db: sqlite3.Connection, candidate: str, queued: bool = False) -> None:
        now = time()
        expiry_seconds = _QUEUED_RENDER_EXPIRY_SECONDS if queued else cls._render_expiry_seconds(db, candidate)
        db.execute(
            """INSERT INTO art_generation_progress(candidate, expires_at, failure) VALUES (?, ?, NULL)
               ON CONFLICT(candidate) DO UPDATE SET expires_at=excluded.expires_at, failure=NULL""",
            (candidate, now + expiry_seconds),
        )
        if queued:
            db.execute(
                """INSERT INTO art_render_queue(candidate, queued_at) VALUES (?, ?)
                   ON CONFLICT(candidate) DO UPDATE SET queued_at=excluded.queued_at, started_at=NULL""",
                (candidate, now),
            )
        else:
            db.execute("DELETE FROM art_render_queue WHERE candidate=?", (candidate,))

    def claim_render(self, deck: ArtworkDeck, candidate: str, attempt: int, *, start: bool) -> bool:
        with self.connection(write=True) as db:
            now = time()
            claimed = db.execute(
                """UPDATE art_generation_progress SET expires_at=?
                   WHERE candidate=? AND expires_at>?
                   AND EXISTS (SELECT 1 FROM art_candidates WHERE id=? AND (owner,deck,digest)=(?,?,?)
                               AND attempt=? AND status='pending')
                   AND EXISTS (SELECT 1 FROM art_render_queue WHERE candidate=? AND started_at IS NULL)""",
                (now + _QUEUED_RENDER_EXPIRY_SECONDS, candidate, now, candidate, *deck.key, attempt, candidate),
            ).rowcount
            if claimed and start:
                db.execute("UPDATE art_render_queue SET started_at=? WHERE candidate=?", (now, candidate))
                db.execute("UPDATE art_generation_progress SET expires_at=? WHERE candidate=?",
                           (now + self._render_expiry_seconds(db, candidate), candidate))
            return bool(claimed)

    def generation_status(self, deck: ArtworkDeck, candidate: str) -> dict:
        with self.connection() as db:
            status = self._generation_state(self._candidate(db, deck, candidate))
            layers = db.execute("SELECT 1 FROM art_candidate_studio_layers WHERE candidate=?", (candidate,)).fetchone()
            if layers:
                proofs = db.execute("SELECT COUNT(*) FROM art_candidate_layer_proofs WHERE candidate=?", (candidate,))
                return {**status, "layer_proofs": proofs.fetchone()[0]}
            return status

    @staticmethod
    def _revision(db: sqlite3.Connection, deck: ArtworkDeck, revision: str) -> None:
        if db.execute(
            "SELECT 1 FROM art_revisions WHERE owner=? AND deck=? AND digest=? AND id=?", (*deck.key, revision),
        ).fetchone() is None:
            raise ArtworkNotFound("Artwork revision not found.")

    @staticmethod
    def _revision_frame(db: sqlite3.Connection, revision: str) -> ArtworkFrame | None:
        row = db.execute("SELECT specification FROM art_revision_frames WHERE revision=?", (revision,)).fetchone()
        return ArtworkFrame.from_storage(row["specification"]) if row is not None else None

    @staticmethod
    def _workspace_face(row: sqlite3.Row, *, selected: bool) -> dict:
        face = {key: row[key] for key in ("oracle", "face")}
        if row["display_name"]:
            face["display_name"] = row["display_name"]
        if selected:
            rendered = [row[key] for key in ("asset", "kind", "face_digest", "display_name")]
            if row["kind"] != "full_card":
                rendered.extend((row["crop"], row["frame"]))
            face["image_key"] = sha256(json.dumps(rendered, separators=(",", ":")).encode()).hexdigest()
        return face

    @staticmethod
    def _printing_recipes(db: sqlite3.Connection, deck: ArtworkDeck, selected: str | None) -> dict:
        # Only the owner workspace requests this index. Store the original directions
        # once even when every printing in the deck uses the same recipe.
        briefs = {}
        keys = {}
        for key, brief in db.execute(
            """SELECT oracle || '/' || face, brief FROM art_revision_face_recipes WHERE revision=?
               UNION ALL SELECT oracle || '/' || face || '/' || copy_number, recipe_brief
                 FROM art_revision_copy_faces WHERE revision=?
               UNION ALL SELECT id, theme FROM art_candidates
                 WHERE (owner,deck,digest)=(?,?,?) AND status='ready' AND NOT approved""",
            (selected, selected, *deck.key),
        ):
            if brief:
                keys[key] = briefs.setdefault(brief, len(briefs))
        return {"briefs": list(briefs), "keys": keys}

    def read(self, deck: ArtworkDeck, *, include_recipes: bool = False) -> dict:
        with self.connection() as db:
            profile = self._profile(db, deck)
            candidates = []
            for row in db.execute(
                """SELECT c.id, c.oracle, c.face, c.origin, c.status, c.approved, c.attempt, c.asset,
                          target.copy_number,
                          portrait.kind AS presentation_kind, portrait.display_name,
                          generation.expires_at, generation.failure, queue.queued_at, queue.started_at,
                          blank.candidate IS NOT NULL AS overart_blank,
                          text_warning.candidate IS NOT NULL AS text_check_warning, typography.report AS typography_report,
                          studio.candidate IS NOT NULL AS layered, adjustment.focus AS studio_focus,
                          (SELECT COUNT(*) FROM art_candidate_layer_proofs
                           WHERE candidate=c.id AND role IN ('illustration','frame','foreground'))=3 AS editable_layers,
                          source.format AS overart_source, bleed.candidate IS NOT NULL AS overart_bleed,
                          CASE WHEN target.copy_number IS NOT NULL THEN
                            (personal.asset = c.asset AND personal.presentation_kind IS portrait.kind
                             AND personal.display_name IS portrait.display_name
                             AND personal.crop_specification IS candidate_crop.specification)
                          ELSE (chosen.asset = c.asset AND chosen_print.kind IS portrait.kind
                           AND chosen_print.display_name IS portrait.display_name
                           AND chosen_crop.specification IS candidate_crop.specification) END AS is_selected
                   FROM art_candidates c LEFT JOIN art_candidate_presentations portrait ON portrait.candidate=c.id
                   LEFT JOIN art_generation_progress generation ON generation.candidate=c.id
                   LEFT JOIN art_render_queue queue ON queue.candidate=c.id
                   LEFT JOIN art_overart_blanks blank ON blank.candidate=c.id
                   LEFT JOIN art_overart_bleed bleed ON bleed.candidate=c.id
                   LEFT JOIN art_overart_sources source ON source.candidate=c.id
                   LEFT JOIN art_candidate_text_warnings text_warning ON text_warning.candidate=c.id
                   LEFT JOIN art_candidate_typography typography ON typography.candidate=c.id
                   LEFT JOIN art_candidate_studio_layers studio ON studio.candidate=c.id
                   LEFT JOIN art_studio_adjustments adjustment ON adjustment.candidate=c.id
                   LEFT JOIN art_candidate_crops candidate_crop ON candidate_crop.candidate=c.id
                   LEFT JOIN art_candidate_copy_targets target ON target.candidate=c.id
                   LEFT JOIN art_revision_copy_faces personal ON personal.revision=?1 AND personal.oracle=c.oracle
                     AND personal.face=c.face AND personal.copy_number=target.copy_number
                   LEFT JOIN art_revision_faces chosen ON chosen.revision=?1 AND chosen.oracle=c.oracle AND chosen.face=c.face
                   LEFT JOIN art_revision_face_presentations chosen_print
                     ON chosen_print.revision=chosen.revision AND chosen_print.oracle=chosen.oracle AND chosen_print.face=chosen.face
                   LEFT JOIN art_revision_face_crops chosen_crop
                     ON chosen_crop.revision=chosen.revision AND chosen_crop.oracle=chosen.oracle AND chosen_crop.face=chosen.face
                   WHERE c.owner=? AND c.deck=? AND c.digest=? ORDER BY c.rowid DESC""",
                (profile["selected"] if profile else None, *deck.key),
            ):
                value = {key: row[key] for key in ("id", "oracle", "face", "origin", "status", "approved", "attempt")}
                value.update(self._generation_state(row))
                if row["copy_number"] is not None:
                    value["copy_number"] = row["copy_number"]
                if row["is_selected"]:
                    value["is_selected"] = True
                if row["presentation_kind"] is not None:
                    value.update(kind=row["presentation_kind"], display_name=row["display_name"])
                if row["studio_focus"]:
                    value["studio_focus"] = row["studio_focus"]
                if row["editable_layers"]:
                    value["editable_layers"] = True
                if row["layered"]:
                    value["layered"] = True
                if row["overart_blank"]:
                    value["overart_blank"] = True
                if row["overart_bleed"]:
                    value["overart_bleed"] = True
                if row["overart_source"]:
                    value["overart_source"] = row["overart_source"]
                candidates.append(value)
            revisions = [
                {
                    **dict(row),
                    "faces": [
                        self._workspace_face(face, selected=profile is not None and profile["selected"] == row["id"])
                        for face in db.execute(
                            """SELECT f.oracle, f.face, f.asset, p.kind, p.face_digest, p.display_name,
                                      c.specification AS crop, frame.specification AS frame
                               FROM art_revision_faces f
                               LEFT JOIN art_revision_face_presentations p USING (revision,oracle,face)
                               LEFT JOIN art_revision_face_crops c USING (revision,oracle,face)
                               LEFT JOIN art_revision_frames frame USING (revision)
                               WHERE f.revision=? ORDER BY f.oracle,f.face""", (row["id"],),
                        )
                    ],
                }
                for row in db.execute(
                    "SELECT id, name FROM art_revisions WHERE owner=? AND deck=? AND digest=? ORDER BY rowid DESC",
                    deck.key,
                )
            ]
            by_revision = {row["id"]: row for row in revisions}
            for row in db.execute(
                """SELECT f.revision, f.oracle, f.face, f.copy_number, f.asset, f.presentation_kind AS kind,
                          f.presentation_digest AS face_digest, f.display_name, f.crop_specification AS crop,
                          frame.specification AS frame
                   FROM art_revision_copy_faces f JOIN art_revisions r ON r.id=f.revision
                   LEFT JOIN art_revision_frames frame ON frame.revision=f.revision
                   WHERE (r.owner,r.deck,r.digest)=(?,?,?) ORDER BY f.oracle,f.face,f.copy_number""",
                deck.key,
            ):
                by_revision[row["revision"]].setdefault("copy_faces", []).append({
                    **self._workspace_face(row, selected=bool(profile and profile["selected"] == row["revision"])),
                    "copy_number": row["copy_number"],
                })
            extra = {}
            if include_recipes:
                extra["printing_recipes"] = self._printing_recipes(db, deck, profile["selected"] if profile else None)
        return {
            **extra,
            "deck_revision": deck.digest, "theme": profile["theme"] if profile else "",
            "reference": profile["reference"] if profile else "",
            "selected_revision": profile["selected"] if profile else None,
            "candidates": candidates, "revisions": revisions,
        }

    def theme(self, deck: ArtworkDeck, theme: str, *, reference: str | None = None) -> None:
        with self.connection(write=True) as db:
            self._write_theme(db, deck, theme, reference=reference)

    @staticmethod
    def _write_theme(db: sqlite3.Connection, deck: ArtworkDeck, theme: str, *, reference: str | None = None) -> None:
        db.execute(
            """INSERT INTO art_profiles(owner, deck, digest, theme) VALUES(?,?,?,?)
               ON CONFLICT(owner, deck, digest) DO UPDATE SET theme=excluded.theme""",
            (*deck.key, theme),
        )
        if reference is not None:
            db.execute("""INSERT INTO art_profile_references VALUES (?,?,?,?)
                          ON CONFLICT(owner,deck,digest) DO UPDATE SET reference=excluded.reference""",
                       (*deck.key, reference))

    @staticmethod
    def _write_candidate_reference(db: sqlite3.Connection, candidate: str, reference: str) -> None:
        if reference:
            db.execute("INSERT INTO art_candidate_references VALUES (?,?)", (candidate, reference))

    @staticmethod
    def _asset(db: sqlite3.Connection, png: bytes) -> str:
        digest = sha256(png).hexdigest()
        db.execute("INSERT OR IGNORE INTO art_assets VALUES(?,?)", (digest, png))
        return digest

    @staticmethod
    def _delete_orphan(db: sqlite3.Connection, asset: str | None) -> None:
        if asset is not None:
            db.execute(f"DELETE FROM art_assets WHERE hash=? AND {_ORPHAN_PREDICATE}", (asset,))

    def _unused_candidates(self, db: sqlite3.Connection, deck: ArtworkDeck | None = None,
                           before: int | None = None, limit: int = 200, include_kept: bool = False) -> list[dict]:
        return [dict(row) for row in db.execute("""
            SELECT c.id, c.oracle, c.face, c.status, c.asset, p.display_name, t.touched,
                   COALESCE(length(a.png),0) AS image_bytes, hold.candidate IS NOT NULL AS kept
            FROM art_candidate_activity t JOIN art_candidates c ON c.id=t.candidate
            LEFT JOIN art_candidate_presentations p ON p.candidate=c.id
            LEFT JOIN art_assets a ON a.hash=c.asset
            LEFT JOIN art_candidate_retention_holds hold ON hold.candidate=c.id
            WHERE c.approved=0 AND c.status IN ('ready','failed')
              AND NOT EXISTS(SELECT 1 FROM art_deck_batch_faces b WHERE b.candidate=c.id)
              AND NOT EXISTS(SELECT 1 FROM art_revision_faces r WHERE r.asset=c.asset)
              AND NOT EXISTS(SELECT 1 FROM art_revision_copy_faces r WHERE r.asset=c.asset)
              AND NOT EXISTS(SELECT 1 FROM art_theme_direction ref WHERE ref.asset=c.asset)
              AND (? OR hold.candidate IS NULL)
              AND (? IS NULL OR (c.owner,c.deck,c.digest)=(?,?,?))
              AND (? IS NULL OR t.touched<=?)
            ORDER BY t.touched,c.id LIMIT ?
        """, (include_kept, deck.owner if deck else None, *(deck.key if deck else (None, None, None)), before, before, limit))]

    def storage_review(self, deck: ArtworkDeck) -> dict:
        with self.connection() as db:
            rows = self._unused_candidates(db, deck, include_kept=True)
        return {"retention_days": ARTWORK_UNUSED_DAYS, "unused": [
            {key: value for key, value in row.items() if key != "asset"}
            | {"expires_at": None if row["kept"] else row["touched"] + _ARTWORK_RETENTION_SECONDS}
            for row in rows
        ]}

    def set_candidate_keep(self, deck: ArtworkDeck, candidate: str, keep: bool) -> None:
        with self.connection(write=True) as db:
            row = self._candidate(db, deck, candidate)
            if row["approved"] or row["status"] not in ("ready", "failed"):
                raise ArtworkConflict("This candidate is protected by its current status.")
            if keep:
                db.execute("INSERT OR IGNORE INTO art_candidate_retention_holds VALUES(?)", (candidate,))
            elif db.execute("DELETE FROM art_candidate_retention_holds WHERE candidate=?", (candidate,)).rowcount:
                db.execute("UPDATE art_candidate_activity SET touched=unixepoch() WHERE candidate=?", (candidate,))

    def remove_unused_candidates(self, deck: ArtworkDeck, candidates: list[str]) -> int:
        with self.connection(write=True) as db:
            eligible = {row["id"]: row for row in self._unused_candidates(db, deck)}
            chosen = [eligible[candidate] for candidate in dict.fromkeys(candidates) if candidate in eligible]
            if len(chosen) != len(set(candidates)):
                raise ArtworkConflict("Artwork usage changed. Refresh the storage list to see which candidates can be removed.")
            return self._purge_unused(db, chosen)

    def _purge_unused(self, db: sqlite3.Connection, rows: list[dict]) -> int:
        for row in rows:
            self._remove_candidate(db, row["id"], row["asset"])
        return len(rows)

    def _remove_candidate(self, db: sqlite3.Connection, candidate: str, primary_asset: str | None) -> None:
        proofs = db.execute(
            """SELECT asset FROM art_candidate_layer_proofs WHERE candidate=?
               UNION SELECT asset FROM art_candidate_printing_references WHERE candidate=?
               UNION SELECT source_asset FROM art_studio_adjustments WHERE candidate=?""",
            (candidate, candidate, candidate),
        ).fetchall()
        db.execute("DELETE FROM art_candidates WHERE id=?", (candidate,))
        for asset in {primary_asset, *(row["asset"] for row in proofs)}:
            self._delete_orphan(db, asset)

    def sweep_unused(self, now: int) -> int:
        cutoff = now - _ARTWORK_RETENTION_SECONDS
        with self.connection(write=True) as db:
            removed = self._purge_unused(db, self._unused_candidates(db, before=cutoff))
            db.execute(f"INSERT OR IGNORE INTO art_orphan_activity SELECT hash, ? FROM art_assets WHERE {_ORPHAN_PREDICATE}", (now,))
            db.execute(f"DELETE FROM art_orphan_activity WHERE asset IN (SELECT hash FROM art_assets WHERE NOT ({_ORPHAN_PREDICATE}))")
            db.execute(f"""DELETE FROM art_assets WHERE hash IN
                        (SELECT asset FROM art_orphan_activity WHERE since <= ?) AND {_ORPHAN_PREDICATE}""", (cutoff,))
            return removed

    def write_deck_archive(self, output: Path, deck: ArtworkDeck, user_name: str, deck_name: str) -> None:
        def slug(value: str) -> str:
            return (re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")[:64] or "unnamed")

        root = f"{slug(user_name)}--{deck.owner[:8]}/{slug(deck_name)}--{deck.deck_id}"
        with self.connection() as db, ZipFile(output, "w") as archive:
            db.execute("BEGIN")
            drafts = [dict(row) for row in db.execute("""
                SELECT c.id, c.oracle, c.face, c.asset, c.approved, c.status, p.display_name,
                       original.asset AS printing_reference, edit.focus AS studio_focus, edit.source_asset AS before_asset
                FROM art_candidates c LEFT JOIN art_candidate_presentations p ON p.candidate=c.id
                LEFT JOIN art_candidate_printing_references original ON original.candidate=c.id
                LEFT JOIN art_studio_adjustments edit ON edit.candidate=c.id
                WHERE (c.owner,c.deck,c.digest)=(?,?,?) AND (c.asset IS NOT NULL OR original.asset IS NOT NULL
                    OR EXISTS(SELECT 1 FROM art_candidate_layer_proofs WHERE candidate=c.id))
                ORDER BY c.oracle,c.face,c.id
            """, deck.key)]
            revisions = [dict(row) for row in db.execute("""
                SELECT r.id AS revision, r.name, f.oracle, f.face, f.asset, p.display_name, p.kind,
                       crop.specification AS crop, frame.specification AS frame, recipe.brief AS recipe_brief
                FROM art_revisions r JOIN art_revision_faces f ON f.revision=r.id
                LEFT JOIN art_revision_face_recipes recipe ON (recipe.revision,recipe.oracle,recipe.face)=(f.revision,f.oracle,f.face)
                LEFT JOIN art_revision_face_presentations p ON (p.revision,p.oracle,p.face)=(f.revision,f.oracle,f.face)
                LEFT JOIN art_revision_face_crops crop ON (crop.revision,crop.oracle,crop.face)=(f.revision,f.oracle,f.face)
                LEFT JOIN art_revision_frames frame ON frame.revision=r.id
                WHERE (r.owner,r.deck,r.digest)=(?,?,?) ORDER BY r.id,f.oracle,f.face
            """, deck.key)]
            revisions.extend(dict(row) for row in db.execute("""
                SELECT r.id AS revision, r.name, f.oracle, f.face, f.copy_number, f.asset, f.display_name,
                       f.presentation_kind AS kind, f.crop_specification AS crop,
                       frame.specification AS frame, f.recipe_brief
                FROM art_revisions r JOIN art_revision_copy_faces f ON f.revision=r.id
                LEFT JOIN art_revision_frames frame ON frame.revision=r.id
                WHERE (r.owner,r.deck,r.digest)=(?,?,?) ORDER BY r.id,f.oracle,f.face,f.copy_number
            """, deck.key))
            for face in revisions:
                if face["recipe_brief"] is not None:
                    face["recipe_sha256"] = sha256(face["recipe_brief"].encode()).hexdigest()
            reference = db.execute("SELECT asset FROM art_theme_direction WHERE (owner,deck,digest)=(?,?,?)", deck.key).fetchone()
            profile = self._profile(db, deck)
            assets = {row["asset"] for row in (*drafts, *revisions) if row["asset"]}
            assets.update(row["printing_reference"] for row in drafts if row["printing_reference"])
            for draft in drafts:
                if draft["before_asset"]:
                    assets.add(draft["before_asset"])
                proofs = {row["role"]: row["asset"] for row in db.execute(
                    "SELECT role,asset FROM art_candidate_layer_proofs WHERE candidate=?", (draft["id"],),
                )}
                if proofs:
                    draft["layer_proofs"] = proofs
                    assets.update(proofs.values())
            if reference and reference["asset"]:
                assets.add(reference["asset"])
            for asset in sorted(assets):
                png = db.execute("SELECT png FROM art_assets WHERE hash=?", (asset,)).fetchone()
                archive.writestr(f"{root}/images/{asset}.png", png["png"])
            archive.writestr(f"{root}/manifest.json", json.dumps({
                "version": 1, "owner": user_name, "owner_id": deck.owner,
                "deck": deck_name, "deck_id": deck.deck_id, "deck_digest": deck.digest,
                "selected_revision": profile["selected"] if profile else None, "candidates": drafts,
                "revision_faces": revisions, "reference": reference["asset"] if reference else None,
            }, ensure_ascii=False, indent=2))

    def add_upload(
        self, deck: ArtworkDeck, oracle: str, face: int, png: bytes, *,
        presentation: ArtworkPresentation | None = None, crop: ArtworkCrop | None = None,
        origin: Literal["import", "adjustment"] = "import", overart_source: Literal["printing", "cropped"] | None = None,
        text_check_warning: bool = False, art_direction: str = "", reuse_exact: bool = False,
    ) -> str:
        candidate = uuid4().hex
        with self.connection(write=True) as db:
            asset = self._asset(db, png)
            if reuse_exact:
                fields = (presentation.kind, presentation.face_digest, presentation.display_name) if presentation else (None, None, None)
                existing = db.execute(
                    """SELECT c.id FROM art_candidates c
                       LEFT JOIN art_candidate_presentations p ON p.candidate=c.id
                       LEFT JOIN art_candidate_text_warnings w ON w.candidate=c.id
                       LEFT JOIN art_overart_sources overart ON overart.candidate=c.id
                       WHERE (c.owner,c.deck,c.digest,c.oracle,c.face)=(?,?,?,?,?)
                         AND c.origin='import' AND c.status='ready' AND c.asset=? AND c.theme=?
                         AND p.kind IS ? AND p.face_digest IS ? AND p.display_name IS ?
                         AND (w.candidate IS NOT NULL)=? AND overart.candidate IS NULL
                       ORDER BY c.rowid DESC LIMIT 1""",
                    (*deck.key, oracle, face, asset, art_direction, *fields, text_check_warning),
                ).fetchone()
                if existing is not None:
                    return existing["id"]
            db.execute(
                """INSERT INTO art_candidates(id,owner,deck,digest,oracle,face,origin,theme,subject,attempt,status,asset)
                   VALUES(?,?,?,?,?,?,?,?,'',1,'ready',?)""",
                (candidate, *deck.key, oracle, face, origin, art_direction, asset),
            )
            self._add_presentation(db, candidate, presentation, crop=crop)
            if overart_source is not None:
                db.execute("INSERT INTO art_overart_sources VALUES (?,?)", (candidate, overart_source))
            if text_check_warning:
                db.execute("INSERT INTO art_candidate_text_warnings VALUES (?)", (candidate,))
        return candidate

    @staticmethod
    def _add_presentation(
        db: sqlite3.Connection, candidate: str, presentation: ArtworkPresentation | None,
        *, crop: ArtworkCrop | None = None,
    ) -> None:
        if crop is not None:
            if presentation is None or presentation.kind != "illustration":
                raise ArtworkConflict("Choose an illustration to adjust its framing.")
            db.execute("INSERT INTO art_candidate_crops VALUES (?, ?)", (candidate, crop.serialized()))
        if presentation is not None:
            db.execute(
                "INSERT INTO art_candidate_presentations VALUES(?,?,?,?,NULL)",
                (candidate, presentation.kind, presentation.face_digest, presentation.display_name),
            )

    def generation_submission(self, deck: ArtworkDeck, submission: str, oracle: str, face: int) -> dict | None:
        with self.connection() as db:
            row = db.execute("SELECT owner,deck,digest,oracle,face,origin FROM art_candidates WHERE id=?",
                             (submission,)).fetchone()
            if row is None:
                return None
            if tuple(row) != (*deck.key, oracle, face, "generation"):
                raise ArtworkConflict("Choose a new artwork generation request.")
            return self._generation_state(self._candidate(db, deck, submission))

    def begin_generation(
        self, deck: ArtworkDeck, oracle: str, face: int, subject: str, *, candidate: str | None = None,
        presentation: ArtworkPresentation | None = None, feedback_face_digest: str | None = None,
        crop: ArtworkCrop | None = None, overart_blank: bool = False, overart_bleed: bool = False,
        use_original_printing: bool = False, art_direction: str | None = None, layered: bool = False,
        studio_adjustment: tuple[str, bytes] | None = None,
        source_png: bytes | None = None, source_printing: dict | None = None, flavor: str = "",
        submission_id: str | None = None, pending_limit: int | None = None, queued: bool = False,
        copy_number: int | None = None,
    ) -> tuple[str, int, str, str, str]:
        with self.connection(write=True) as db:
            if pending_limit is not None:
                pending = db.execute(
                    "SELECT COUNT(*) FROM art_candidates c JOIN art_generation_progress p ON p.candidate=c.id "
                    "WHERE c.owner=? AND c.status='pending' AND p.expires_at>?",
                    (deck.owner, time()),
                ).fetchone()[0]
                if pending >= pending_limit:
                    raise ArtworkQueueFull(f"Wait for one of your {pending_limit} pending artwork renders to finish.")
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
                db.execute("DELETE FROM art_candidate_text_warnings WHERE candidate=?", (candidate,))
                proofs = db.execute(
                    "SELECT role,asset FROM art_candidate_layer_proofs WHERE candidate=?", (candidate,),
                ).fetchall()
                # On a failed lettering pass, spend only one new request using the saved composite.
                if row["status"] != "failed" or not any(proof["role"] == "composite" for proof in proofs):
                    db.execute("DELETE FROM art_candidate_layer_proofs WHERE candidate=?", (candidate,))
                    for proof in proofs:
                        self._delete_orphan(db, proof["asset"])
                if row["presentation_kind"] == "full_card":
                    typography.pin(db, deck, candidate, row["theme"])
                self._start_generation_attempt(db, candidate, queued)
                self._delete_orphan(db, row["asset"])
                return candidate, attempt, row["theme"], row["reference"], row["subject"]
            profile = self._profile(db, deck)
            theme = art_direction if art_direction is not None else profile["theme"] if profile else ""
            reference = profile["reference"] if profile else ""
            if not theme and feedback_face_digest is None:
                raise ArtworkConflict("Save a deck theme before generating artwork.")
            candidate = submission_id or uuid4().hex
            if submission_id and db.execute("SELECT 1 FROM art_candidates WHERE id=?", (submission_id,)).fetchone():
                raise ArtworkConflict("This artwork generation request has already started.")
            origin = "feedback" if feedback_face_digest is not None else "generation"
            db.execute(
                """INSERT INTO art_candidates(id,owner,deck,digest,oracle,face,origin,theme,subject,attempt,status)
                   VALUES(?,?,?,?,?,?,?,?,?,1,'pending')""",
                (candidate, *deck.key, oracle, face, origin, theme, subject),
            )
            self._add_presentation(db, candidate, presentation, crop=crop)
            self._write_candidate_reference(db, candidate, reference)
            if presentation and presentation.kind == "full_card":
                typography.pin(db, deck, candidate, theme)
            if copy_number is not None:
                db.execute("INSERT INTO art_candidate_copy_targets VALUES(?,?)", (candidate, copy_number))
            if use_original_printing or source_png is not None or source_printing:
                db.execute("INSERT INTO art_candidate_printing_references(candidate,asset) VALUES(?,?)",
                           (candidate, self._asset(db, source_png) if source_png is not None else None))
            if flavor:
                db.execute("INSERT INTO art_candidate_flavor VALUES (?,?)", (candidate, flavor))
            if source_printing:
                db.execute("INSERT INTO art_candidate_source_printings VALUES(?,?)",
                           (candidate, json.dumps(source_printing)))
            if studio_adjustment is not None:
                focus, source_png = studio_adjustment
                db.execute("INSERT INTO art_studio_adjustments VALUES (?,?,?)",
                           (candidate, focus, self._asset(db, source_png)))
            if layered:
                db.execute("INSERT INTO art_candidate_studio_layers VALUES (?)", (candidate,))
            if overart_blank:
                db.execute("INSERT INTO art_overart_blanks VALUES (?)", (candidate,))
                if overart_bleed:
                    db.execute("INSERT INTO art_overart_bleed VALUES (?)", (candidate,))
            if feedback_face_digest is not None:
                db.execute("INSERT INTO art_candidate_face_pins VALUES(?,?)", (candidate, feedback_face_digest))
            self._start_generation_attempt(db, candidate, queued)
        return candidate, 1, theme, reference, subject

    def studio_flavor(self, deck: ArtworkDeck, candidate: str) -> str:
        with self.connection() as db:
            self._candidate(db, deck, candidate)
            row = db.execute("SELECT flavor FROM art_candidate_flavor WHERE candidate=?", (candidate,)).fetchone()
            return row["flavor"] if row else ""
    def studio_lettering_context(self, deck: ArtworkDeck, candidate: str) -> tuple[str, str]:
        with self.connection() as db:
            row = self._candidate(db, deck, candidate)
            if row["status"] != "failed" or row["failure"] != "lettering_required" or not row["asset"]:
                raise ArtworkConflict("This draft is not waiting for lettering.")
            return row["theme"], row["asset"]

    def finish_studio_lettering(
        self, deck: ArtworkDeck, candidate: str, expected_asset: str, png: bytes, *, text_warning: bool, typography_check: dict | None = None,
    ) -> None:
        with self.connection(write=True) as db:
            row = self._candidate(db, deck, candidate)
            if (row["status"], row["failure"], row["asset"]) != ("failed", "lettering_required", expected_asset):
                raise ArtworkConflict("The artwork proof changed. Reopen it before adding lettering.")
            result = self._asset(db, png)
            db.execute("UPDATE art_candidates SET status='ready', asset=? WHERE id=?", (result, candidate))
            db.execute("UPDATE art_generation_progress SET failure=NULL WHERE candidate=?", (candidate,))
            typography.record(db, deck, candidate, result, typography_check)
            if text_warning or typography.needs_review(typography_check):
                db.execute("INSERT INTO art_candidate_text_warnings VALUES (?)", (candidate,))

    def studio_before_image(self, deck: ArtworkDeck, candidate: str) -> bytes:
        with self.connection() as db:
            self._candidate(db, deck, candidate)
            row = db.execute(
                """SELECT a.png FROM art_studio_adjustments s JOIN art_assets a ON a.hash=s.source_asset
                   WHERE s.candidate=?""", (candidate,),
            ).fetchone()
            if row is None:
                raise ArtworkNotFound("This draft has no saved before image.")
            return row["png"]

    def studio_editable_layers(self, deck: ArtworkDeck, candidate: str, source_asset: str) -> tuple[str, dict[str, bytes]]:
        with self.connection() as db:
            db.execute("BEGIN")
            candidate_row = self._candidate(db, deck, candidate)
            if candidate_row["asset"] != source_asset:
                raise ArtworkConflict("The source draft changed. Reopen its preview before editing it.")
            rows = db.execute(
                """SELECT p.role, a.png FROM art_candidate_layer_proofs p JOIN art_assets a ON a.hash=p.asset
                   WHERE p.candidate=? AND p.role IN ('illustration','frame','foreground')""", (candidate,),
            ).fetchall()
            if len(rows) != 3:
                raise ArtworkConflict("Open a source draft with completed image layers.")
            return candidate_row["theme"], {row["role"]: row["png"] for row in rows}

    def studio_layers(self, deck: ArtworkDeck, candidate: str) -> tuple[str, ...] | None:
        with self.connection() as db:
            self._candidate(db, deck, candidate)
            if not db.execute("SELECT 1 FROM art_candidate_studio_layers WHERE candidate=?", (candidate,)).fetchone():
                return None
            return tuple(row["role"] for row in db.execute(
                "SELECT role FROM art_candidate_layer_proofs WHERE candidate=?", (candidate,),
            ))

    def studio_layer_image(self, deck: ArtworkDeck, candidate: str, role: str) -> bytes:
        with self.connection() as db:
            self._candidate(db, deck, candidate)
            row = db.execute(
                """SELECT a.png FROM art_candidate_layer_proofs p JOIN art_assets a ON a.hash=p.asset
                   WHERE p.candidate=? AND p.role=?""", (candidate, role),
            ).fetchone()
            if row is None:
                raise ArtworkNotFound("This proof is not available.")
            return row["png"]

    def add_studio_layer(self, deck: ArtworkDeck, candidate: str, attempt: int, role: str, png: bytes) -> None:
        with self.connection(write=True) as db:
            row = self._candidate(db, deck, candidate)
            if row["attempt"] != attempt or self._generation_state(row)["status"] != "pending":
                raise ArtworkConflict("This proof no longer belongs to the pending attempt.")
            db.execute("INSERT INTO art_candidate_layer_proofs VALUES (?,?,?)",
                       (candidate, role, self._asset(db, png)))

    def printing_reference(self, deck: ArtworkDeck, candidate: str) -> tuple[bool, bytes | None]:
        with self.connection() as db:
            self._candidate(db, deck, candidate)
            source = db.execute("""
                SELECT png FROM art_candidate_printing_references r LEFT JOIN art_assets a ON a.hash=r.asset
                WHERE r.candidate=?
            """, (candidate,)).fetchone()
            return source is not None, source["png"] if source else None

    def source_printing(self, deck: ArtworkDeck, candidate: str) -> dict | None:
        with self.connection() as db:
            self._candidate(db, deck, candidate)
            row = db.execute("SELECT specification FROM art_candidate_source_printings WHERE candidate=?", (candidate,)).fetchone()
            return json.loads(row["specification"]) if row else None

    def pin_printing_reference(self, deck: ArtworkDeck, candidate: str, attempt: int, png: bytes) -> None:
        with self.connection(write=True) as db:
            row = self._candidate(db, deck, candidate)
            reference = db.execute("SELECT asset FROM art_candidate_printing_references WHERE candidate=?", (candidate,)).fetchone()
            if row["attempt"] != attempt or row["status"] != "pending" or reference is None:
                raise ArtworkConflict("This printing reference no longer belongs to the pending attempt.")
            if reference["asset"] is None:
                db.execute("UPDATE art_candidate_printing_references SET asset=? WHERE candidate=?",
                           (self._asset(db, png), candidate))

    def finish_generation(
        self, deck: ArtworkDeck, candidate: str, attempt: int, png: bytes | None, *, failure: str | None = None,
        draft_png: bytes | None = None, text_check_warning: bool = False, typography_check: dict | None = None,
    ) -> None:
        with self.connection(write=True) as db:
            row = db.execute(
                """SELECT c.oracle, c.face, c.theme, c.origin, p.kind FROM art_candidates c
                   LEFT JOIN art_candidate_presentations p ON p.candidate=c.id
                   WHERE (c.owner,c.deck,c.digest)=(?,?,?) AND c.id=? AND c.attempt=? AND c.status='pending'""",
                (*deck.key, candidate, attempt),
            ).fetchone()
            if row is not None:
                asset = self._asset(db, png or draft_png) if png or draft_png else None
                db.execute("UPDATE art_candidates SET status=?, asset=? WHERE id=?",
                           ("ready" if png else "failed", asset, candidate))
                if png and row["origin"] in {"generation", "feedback"} and row["kind"] == "full_card" and row["theme"]:
                    db.execute("INSERT OR IGNORE INTO art_asset_recipes VALUES (?,?,?,?,?)",
                               (deck.owner, row["oracle"], row["face"], asset, sha256(row["theme"].encode()).hexdigest()))
                db.execute("UPDATE art_generation_progress SET failure=? WHERE candidate=?",
                           (None if png else failure, candidate))
                if png:
                    typography.record(db, deck, candidate, asset, typography_check)
                if png and (text_check_warning or typography.needs_review(typography_check)):
                    db.execute("INSERT INTO art_candidate_text_warnings VALUES (?)", (candidate,))

    def review(
        self, deck: ArtworkDeck, candidate: str, approved: bool, *,
        presentation_review: tuple[str, str, str | None] | None = None, plain_face_digest: str | None = None,
        accept_text_check_warning: bool = False,
    ) -> None:
        with self.connection(write=True) as db:
            row = self._candidate(db, deck, candidate)
            if row["status"] != "ready":
                raise ArtworkConflict("Open a finished candidate before reviewing it.")
            if approved and (row["overart_blank"] or row["overart_source"]):
                raise ArtworkConflict("Apply lettering and import the complete card before approving it.")
            if approved and row["text_check_warning"] and not accept_text_check_warning:
                raise ArtworkConflict("Confirm the card text manually and accept the text check warning before approving.")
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
            elif not approved and row["origin"] not in {"batch", "feedback"}:
                db.execute("DELETE FROM art_candidate_face_pins WHERE candidate=?", (candidate,))
            db.execute("UPDATE art_candidates SET approved=? WHERE id=?", (int(approved), candidate))

    def candidate_theme(self, deck: ArtworkDeck, candidate: str) -> str:
        with self.connection() as db:
            return self._candidate(db, deck, candidate)["theme"]

    def applied_recipe(self, deck: ArtworkDeck, source: ArtworkImage) -> str | None:
        if source.recipe_brief is not None:
            return source.recipe_brief
        presentation = source.presentation
        with self.connection() as db:
            row = db.execute(
                """SELECT c.theme FROM art_candidates c
                   LEFT JOIN art_candidate_presentations p ON p.candidate=c.id
                   WHERE (c.owner,c.oracle,c.face,c.asset)=(?,?,?,?) AND c.status='ready' AND c.approved
                     AND c.theme!='' AND p.kind IS ? AND p.face_digest IS ? AND p.display_name IS ?
                   ORDER BY ((c.deck,c.digest)=(?,?)) DESC, c.rowid DESC LIMIT 1""",
                (deck.owner, source.oracle, source.face, source.asset,
                 presentation.kind if presentation else None, presentation.face_digest if presentation else None,
                 presentation.display_name if presentation else None, deck.deck_id, deck.digest),
            ).fetchone()
            return row["theme"] if row else None

    def candidate_presentation(
        self, deck: ArtworkDeck, candidate: str,
    ) -> tuple[str, int, ArtworkPresentation | None]:
        with self.connection() as db:
            row = self._candidate(db, deck, candidate)
            return row["oracle"], row["face"], ArtworkPresentation.from_row(row)

    def remove(self, deck: ArtworkDeck, candidate: str, *, draft_only: bool = False) -> None:
        with self.connection(write=True) as db:
            row = self._candidate(db, deck, candidate)
            if draft_only and (row["status"] != "ready" or row["approved"]):
                raise ArtworkConflict("Only an unapplied draft can be discarded.")
            if row["origin"] in {"batch", "feedback", "adjustment"} and db.execute(
                "SELECT 1 FROM art_deck_batch_faces WHERE candidate=?", (candidate,),
            ).fetchone():
                raise ArtworkConflict("This candidate belongs to the current themed deck batch.")
            self._remove_candidate(db, candidate, row["asset"])

    def discard_card_drafts(self, deck: ArtworkDeck, candidates: set[str] | None = None) -> list[str]:
        """Remove finished card-workspace drafts for the saved deck in one transaction."""
        with self.connection(write=True) as db:
            rows = db.execute("""
                SELECT c.id, c.asset FROM art_candidates c
                JOIN art_candidate_presentations p ON p.candidate=c.id
                WHERE (c.owner,c.deck,c.digest)=(?,?,?) AND c.status='ready' AND NOT c.approved
                  AND p.kind='full_card'
                  AND NOT EXISTS(SELECT 1 FROM art_overart_blanks b WHERE b.candidate=c.id)
                  AND NOT EXISTS(SELECT 1 FROM art_overart_sources s WHERE s.candidate=c.id)
                  AND NOT EXISTS(SELECT 1 FROM art_deck_batch_faces b WHERE b.candidate=c.id)
                  AND NOT EXISTS(SELECT 1 FROM art_deck_recipe_assignments a WHERE a.sample=c.id)
                  AND NOT EXISTS(
                      SELECT 1 FROM art_recipe_run_faces f JOIN art_recipe_runs r ON r.id=f.run
                      WHERE (r.owner,r.deck,r.digest,f.oracle,f.face)=(c.owner,c.deck,c.digest,c.oracle,c.face)
                        AND f.state='working' AND r.lease_until>unixepoch()
                  )
                ORDER BY c.id
            """, deck.key).fetchall()
            if candidates is not None:
                rows = [row for row in rows if row["id"] in candidates]
            for row in rows:
                db.execute("UPDATE art_recipe_run_faces SET candidate=NULL,state='cancelled' "
                           "WHERE candidate=? AND state='ready'", (row["id"],))
                self._remove_candidate(db, row["id"], row["asset"])
            return [row["id"] for row in rows]

    @classmethod
    def reviewed_edit(
        cls, db: sqlite3.Connection, deck: ArtworkDeck, candidate: str,
        oracle: str, face: int, face_digest: str,
    ) -> sqlite3.Row:
        row = cls.reviewed_face(db, deck, candidate, oracle, face, face_digest)
        if row["origin"] not in {"feedback", "adjustment"} or row["presentation_kind"] == "full_card":
            raise ArtworkConflict("The edited illustration does not match this card face.")
        return row

    @classmethod
    def reviewed_face(
        cls, db: sqlite3.Connection, deck: ArtworkDeck, candidate: str,
        oracle: str, face: int, face_digest: str,
    ) -> sqlite3.Row:
        row = cls._candidate(db, deck, candidate)
        sealed_face = row["presentation_digest"] or row["plain_face_digest"]
        if (row["oracle"], row["face"], sealed_face) != (oracle, face, face_digest):
            raise ArtworkConflict("The approved artwork does not match this card face.")
        if (row["status"] != "ready" or not row["approved"] or (
            row["presentation_kind"] is not None and row["reviewed_asset"] != row["asset"]
        )):
            raise ArtworkConflict("Review and approve this artwork first.")
        return row

    def replace_selected_illustration(
        self, deck: ArtworkDeck, revision: str, candidate: str, oracle: str, face: int,
        face_digest: str, name: str,
    ) -> str:
        result = self.replace_selected_face(deck, revision, candidate, oracle, face, face_digest, name, edits_only=True)
        assert result is not None
        return result

    def replace_selected_face(
        self, deck: ArtworkDeck, revision: str | None, candidate: str | None, oracle: str, face: int,
        face_digest: str, name: str, *, edits_only: bool = False, copy_number: int | None = None,
    ) -> str | None:
        with self.connection(write=True) as db:
            profile = self._profile(db, deck)
            if (profile["selected"] if profile is not None else None) != revision:
                raise ArtworkConflict("The selected artwork changed. Open the current revision first.")
            if revision is not None:
                self._revision(db, deck, revision)
            review = self.reviewed_edit if edits_only else self.reviewed_face
            edited = review(db, deck, candidate, oracle, face, face_digest) if candidate is not None else None
            if edited is not None:
                target = db.execute("SELECT copy_number FROM art_candidate_copy_targets WHERE candidate=?",
                                    (candidate,)).fetchone()
                if target and target["copy_number"] != copy_number:
                    raise ArtworkConflict("Apply this draft to its numbered copy.")
            indexed = self._selected_faces(db, revision)
            frame = self._revision_frame(db, revision) if revision else None
            if copy_number is not None:
                prior_copy = db.execute(
                    "SELECT asset FROM art_revision_copy_faces WHERE (revision,oracle,face,copy_number)=(?,?,?,?)",
                    (revision, oracle, face, copy_number),
                ).fetchone()
                if edited is None and prior_copy is None:
                    return revision
                updated = self.write_revision(db, deck, name, list(indexed.values()), frame=frame, copy_from=revision)
                if edited is None:
                    db.execute("DELETE FROM art_revision_copy_faces WHERE (revision,oracle,face,copy_number)=(?,?,?,?)",
                               (updated, oracle, face, copy_number))
                else:
                    db.execute("INSERT OR REPLACE INTO art_revision_copy_faces VALUES(?,?,?,?,?,?,?,?,?,?)", (
                        updated, oracle, face, copy_number, edited["asset"], edited["presentation_kind"],
                        face_digest, edited["display_name"], edited["crop_specification"], self._revision_recipe(edited),
                    ))
                if not indexed and not db.execute("SELECT 1 FROM art_revision_copy_faces WHERE revision=?", (updated,)).fetchone():
                    db.execute("DELETE FROM art_revisions WHERE id=?", (updated,))
                    updated = None
                self._write_selection(db, deck, updated)
                return updated
            original = indexed.get((oracle, face))
            if original is None:
                if edits_only:
                    raise ArtworkConflict("The selected artwork does not contain this card face.")
                if edited is None:
                    return revision
            if edited is None:
                del indexed[(oracle, face)]
            else:
                fields = ("asset", "presentation_kind", "presentation_digest", "display_name", "crop_specification")
                if (original is not None and all(original[field] == edited[field] for field in fields)
                        and self._revision_recipe(original) == self._revision_recipe(edited)):
                    return revision
                indexed[(oracle, face)] = edited
            has_copies = db.execute("SELECT 1 FROM art_revision_copy_faces WHERE revision=?", (revision,)).fetchone()
            updated = self.write_revision(db, deck, name, list(indexed.values()), frame=frame, copy_from=revision) if indexed or has_copies else None
            self._write_selection(db, deck, updated)
            return updated

    @staticmethod
    def _selected_faces(db: sqlite3.Connection, revision: str | None) -> dict[tuple[str, int], sqlite3.Row]:
        originals = db.execute(
            """SELECT f.oracle, f.face, f.asset, p.kind AS presentation_kind, p.face_digest AS presentation_digest,
                      p.display_name, pin.face_digest AS plain_face_digest, crop.specification AS crop_specification,
                      recipe.brief AS recipe_brief
               FROM art_revision_faces f
               LEFT JOIN art_revision_face_recipes recipe USING (revision,oracle,face)
               LEFT JOIN art_revision_face_presentations p USING (revision,oracle,face)
               LEFT JOIN art_revision_face_pins pin USING (revision,oracle,face)
               LEFT JOIN art_revision_face_crops crop USING (revision,oracle,face)
               WHERE f.revision=? ORDER BY f.oracle,f.face""", (revision,),
        ).fetchall()
        return {(row["oracle"], row["face"]): row for row in originals}

    def apply_ready_faces(
        self, deck: ArtworkDeck, revision: str | None, candidates: list[tuple[str, int]],
        face_review: Callable[[str, int, str], tuple[str, bool]], *, override_manual_review: bool = False,
    ) -> dict:
        """Apply one reviewed draft per face and copy in one immutable revision."""
        with self.connection(write=True) as db:
            profile = self._profile(db, deck)
            if (profile["selected"] if profile is not None else None) != revision:
                raise ArtworkConflict("The selected artwork changed. Open the current revision first.")
            if revision is not None:
                self._revision(db, deck, revision)
            selected = self._selected_faces(db, revision)
            applied = []
            manual = overridden = 0
            seen = set()
            approved = []
            copies = []
            active_type = typography.current(db, deck)
            for candidate, attempt in candidates:
                row = self._candidate(db, deck, candidate)
                target = db.execute("SELECT copy_number FROM art_candidate_copy_targets WHERE candidate=?",
                                    (candidate,)).fetchone()
                number = target["copy_number"] if target else None
                face = row["oracle"], row["face"]
                destination = (*face, number)
                if destination in seen:
                    raise ArtworkConflict("Choose one draft per card face and copy.")
                seen.add(destination)
                if row["status"] != "ready" or row["attempt"] != attempt or not row["asset"]:
                    raise ArtworkConflict("A draft changed. Refresh the workspace before applying.")
                if (row["presentation_kind"] != "full_card" or row["overart_blank"] or row["overart_source"]):
                    raise ArtworkConflict("Apply all requires complete card drafts.")
                digest, layout_needs_review = face_review(*face, row["theme"])
                if row["presentation_digest"] != digest:
                    raise ArtworkConflict("A draft no longer matches its saved card face.")
                if row["typography_profile"] and not typography.matches_profile(row, active_type):
                    manual += 1
                    continue
                if (row["typography_report"] and typography.needs_review(json.loads(row["typography_report"]))
                        and not row["approved"]):
                    manual += 1
                    continue
                if row["text_check_warning"] or layout_needs_review:
                    if not override_manual_review:
                        manual += 1
                        continue
                    overridden += 1
                entry = {"candidate": candidate, "oracle": face[0], "face": face[1]}
                if number is None:
                    selected[face] = row
                else:
                    entry["copy_number"] = number
                    copies.append((*destination, row["asset"], row["presentation_kind"], digest,
                                   row["display_name"], row["crop_specification"], self._revision_recipe(row)))
                approved.append((row["asset"], candidate))
                applied.append(entry)
            if applied:
                db.executemany("UPDATE art_candidate_presentations SET reviewed_asset=? WHERE candidate=?", approved)
                db.executemany("UPDATE art_candidates SET approved=1 WHERE id=?", [(row["candidate"],) for row in applied])
                frame = self._revision_frame(db, revision) if revision else None
                name = "Apply all with review override" if overridden else "Apply all verified drafts"
                revision = self.write_revision(db, deck, name, list(selected.values()), frame=frame, copy_from=revision)
                db.executemany("INSERT OR REPLACE INTO art_revision_copy_faces VALUES(?,?,?,?,?,?,?,?,?,?)",
                               [(revision, *copy) for copy in copies])
                self._write_selection(db, deck, revision)
            return {"revision": revision, "applied": applied, "manual_review": manual, "overridden_review": overridden}

    def create_revision(self, deck: ArtworkDeck, name: str, candidates: list[str]) -> str:
        with self.connection(write=True) as db:
            rows = [self._candidate(db, deck, candidate) for candidate in candidates]
            if len({(row["oracle"], row["face"]) for row in rows}) != len(rows):
                raise ArtworkConflict("Choose one approved candidate per card face.")
            if any(not row["approved"] or row["status"] != "ready" or (
                row["presentation_kind"] is not None and row["reviewed_asset"] != row["asset"]
            ) for row in rows):
                raise ArtworkConflict("Approve each selected candidate before creating a revision.")
            profile = self._profile(db, deck)
            frame = ArtworkFrame.from_brief(profile["theme"]) if profile is not None else None
            return self.write_revision(db, deck, name, rows, frame=frame)

    @staticmethod
    def _revision_recipe(row: sqlite3.Row) -> str | None:
        if "recipe_brief" in row.keys():
            return row["recipe_brief"]
        if "origin" in row.keys() and row["origin"] in {"generation", "feedback", "adjustment", "batch"}:
            return row["theme"] or None
        return None

    @staticmethod
    def write_revision(
        db: sqlite3.Connection, deck: ArtworkDeck, name: str, rows: list[sqlite3.Row],
        *, frame: ArtworkFrame | None = None, copy_from: str | None = None,
    ) -> str:
        revision = uuid4().hex
        db.execute("INSERT INTO art_revisions VALUES(?,?,?,?,?)", (revision, *deck.key, name))
        if frame is not None:
            db.execute("INSERT INTO art_revision_frames VALUES (?, ?)", (revision, frame.serialized()))
        db.executemany(
            "INSERT INTO art_revision_faces VALUES(?,?,?,?)",
            [(revision, row["oracle"], row["face"], row["asset"]) for row in rows],
        )
        db.executemany(
            "INSERT INTO art_revision_face_recipes VALUES(?,?,?,?)",
            [(revision, row["oracle"], row["face"], brief)
             for row in rows if (brief := ArtworkStore._revision_recipe(row))],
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
        db.executemany(
            "INSERT INTO art_revision_face_crops VALUES(?,?,?,?)",
            [(revision, row["oracle"], row["face"], row["crop_specification"])
             for row in rows if row["crop_specification"] is not None],
        )
        if copy_from is not None:
            db.execute("""INSERT INTO art_revision_copy_faces
                          SELECT ?,oracle,face,copy_number,asset,presentation_kind,presentation_digest,
                                 display_name,crop_specification,recipe_brief
                          FROM art_revision_copy_faces WHERE revision=?""", (revision, copy_from))
        return revision

    def select_revision(self, deck: ArtworkDeck, revision: str | None) -> None:
        with self.connection(write=True) as db:
            if revision is not None:
                self._revision(db, deck, revision)
            self._write_selection(db, deck, revision)

    @staticmethod
    def _write_selection(db: sqlite3.Connection, deck: ArtworkDeck, revision: str | None) -> None:
        db.execute(
            """INSERT INTO art_profiles(owner, deck, digest, selected) VALUES(?,?,?,?)
               ON CONFLICT(owner, deck, digest) DO UPDATE SET selected=excluded.selected""", (*deck.key, revision),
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
                      COALESCE(portrait.face_digest, pin.face_digest) AS face_digest,
                      crop.specification AS crop_specification, recipe.brief AS recipe_brief
               FROM deck_artwork.art_revision_faces f
               LEFT JOIN deck_artwork.art_revision_face_recipes recipe
                 ON (recipe.revision,recipe.oracle,recipe.face)=(f.revision,f.oracle,f.face)
               LEFT JOIN deck_artwork.art_revision_face_presentations portrait
                 ON portrait.revision=f.revision AND portrait.oracle=f.oracle AND portrait.face=f.face
               LEFT JOIN deck_artwork.art_revision_face_pins pin
                 ON pin.revision=f.revision AND pin.oracle=f.oracle AND pin.face=f.face
               LEFT JOIN deck_artwork.art_revision_face_crops crop
                 ON crop.revision=f.revision AND crop.oracle=f.oracle AND crop.face=f.face
               WHERE f.revision=? ORDER BY f.oracle, f.face""", (plan.artwork_revision,),
        ):
            expected = plan.current_faces.get((row["oracle"], row["face"]))
            if expected is None:
                off_deck += 1
            elif row["face_digest"] != expected:
                unverified += 1
            else:
                retained.append(row)

        copies = []
        for row in db.execute("SELECT * FROM deck_artwork.art_revision_copy_faces WHERE revision=?", (plan.artwork_revision,)):
            expected = plan.current_faces.get((row["oracle"], row["face"]))
            if expected is None or plan.copy_counts.get(row["oracle"], 0) < max(2, row["copy_number"]):
                off_deck += 1
            elif row["presentation_digest"] != expected:
                unverified += 1
            else:
                copies.append(row)
        revision = uuid4().hex if retained or copies else None
        if revision:
            db.execute("INSERT INTO deck_artwork.art_revisions VALUES(?,?,?,?,?)", (revision, *target.key, selected["name"]))
            # Carrying a selection must never reverse an explicit withdrawal.
            db.execute("""
                INSERT OR IGNORE INTO deck_artwork_opt_out(deck_id)
                SELECT ? WHERE EXISTS (SELECT 1 FROM deck_artwork_opt_out WHERE deck_id=?)
                  OR EXISTS (SELECT 1 FROM deck_artwork.art_publication_tokens
                             WHERE (owner,deck,digest)=(?,?,?) AND token='withdrawn')
            """, (target.deck_id, source.deck_id, *source.key))
            db.execute("""
                INSERT INTO deck_artwork.art_revision_frames(revision, specification)
                SELECT ?, specification FROM deck_artwork.art_revision_frames WHERE revision=?
            """, (revision, plan.artwork_revision))
            db.executemany(
                "INSERT INTO deck_artwork.art_revision_faces VALUES(?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["asset"]) for row in retained],
            )
            db.executemany(
                "INSERT INTO deck_artwork.art_revision_face_recipes VALUES(?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["recipe_brief"]) for row in retained if row["recipe_brief"]],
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
            db.executemany(
                "INSERT INTO deck_artwork.art_revision_face_crops VALUES(?,?,?,?)",
                [(revision, row["oracle"], row["face"], row["crop_specification"])
                 for row in retained if row["crop_specification"] is not None],
            )
            db.executemany("INSERT INTO deck_artwork.art_revision_copy_faces VALUES(?,?,?,?,?,?,?,?,?,?)",
                           [(revision, *tuple(row)[1:]) for row in copies])
            db.execute(
                """INSERT INTO deck_artwork.art_profiles(owner, deck, digest, selected) VALUES(?,?,?,?)
                   ON CONFLICT(owner, deck, digest) DO UPDATE SET selected=excluded.selected""",
                (*target.key, revision),
            )
        return {"revision": revision, "carried": len(retained) + len(copies), "off_deck": off_deck, "unverified": unverified}

    def image(self, deck: ArtworkDeck, identifier: str, *, face: tuple[str, int] | None = None,
              copy_number: int | None = None) -> ArtworkImage:
        with self.connection() as db:
            frame = None
            if face is None:
                row = self._candidate(db, deck, identifier)
            else:
                self._revision(db, deck, identifier)
                frame = self._revision_frame(db, identifier)
                if copy_number is not None:
                    row = db.execute("""SELECT * FROM art_revision_copy_faces
                                        WHERE (revision,oracle,face,copy_number)=(?,?,?,?)""",
                                     (identifier, *face, copy_number)).fetchone()
                else:
                    row = db.execute(
                        """SELECT f.oracle, f.face, f.asset, portrait.kind AS presentation_kind,
                                  portrait.face_digest AS presentation_digest, portrait.display_name,
                                  crop.specification AS crop_specification, recipe.brief AS recipe_brief
                           FROM art_revision_faces f LEFT JOIN art_revision_face_presentations portrait
                           USING (revision,oracle,face)
                           LEFT JOIN art_revision_face_crops crop USING (revision,oracle,face)
                           LEFT JOIN art_revision_face_recipes recipe USING (revision,oracle,face)
                           WHERE f.revision=? AND f.oracle=? AND f.face=?""",
                        (identifier, *face),
                    ).fetchone()
            if row is None or row["asset"] is None:
                raise ArtworkNotFound("Artwork image not found.")
            png = db.execute("SELECT png FROM art_assets WHERE hash=?", (row["asset"],)).fetchone()["png"]
            return ArtworkImage(row["oracle"], row["face"], png, row["asset"], ArtworkPresentation.from_row(row),
                                frame, ArtworkCrop.from_storage(row["crop_specification"]),
                                overart_source=row["overart_source"] if face is None else None,
                                overart_blank=face is None and bool(row["overart_blank"]),
                                overart_bleed=face is None and bool(row["overart_bleed"]),
                                recipe_brief=self._revision_recipe(row))
