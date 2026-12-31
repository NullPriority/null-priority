"""Deck artwork batch schema, face planning, and prompt direction helpers."""

from __future__ import annotations

from dataclasses import dataclass
import re

from quorune.carddb import CardDatabase, PrintedCardFace
from quorune.deck import DeckDefinition

from .deck_artwork import ARTWORK_TEXT_LIMIT, ArtworkConflict
from .deck_artwork_direction import ArtworkRole, ORIGINAL_ART
from .deck_artwork_media import checked_display_name, portrait_face_digest

_LEASE_SECONDS = 370
_MAX_FACES = 512
_MAX_ATTEMPTS = 3
DEFAULT_BATCH_REQUEST_LIMIT = _MAX_FACES
_CANCELLED_ATTEMPT = "generation_cancelled"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS art_deck_batches (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL, id TEXT NOT NULL UNIQUE,
  theme TEXT NOT NULL, provider TEXT NOT NULL, started INTEGER NOT NULL DEFAULT 0,
  lease TEXT, lease_until REAL, stopping INTEGER NOT NULL DEFAULT 0, revision TEXT,
  PRIMARY KEY (owner, deck, digest)
);
CREATE TABLE IF NOT EXISTS art_deck_batch_faces (
  batch TEXT NOT NULL REFERENCES art_deck_batches(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL, name TEXT NOT NULL,
  face_digest TEXT NOT NULL, subject TEXT NOT NULL, candidate TEXT,
  state TEXT NOT NULL DEFAULT 'waiting', attempts INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (batch, position), UNIQUE(batch, oracle, face)
);
CREATE INDEX IF NOT EXISTS art_deck_batch_faces_candidate ON art_deck_batch_faces(candidate);
CREATE TABLE IF NOT EXISTS art_deck_batch_cancellations (
  batch TEXT PRIMARY KEY REFERENCES art_deck_batches(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_deck_batch_sample_titles (
  batch TEXT PRIMARY KEY REFERENCES art_deck_batches(id) ON DELETE CASCADE,
  display_name TEXT
);
CREATE TABLE IF NOT EXISTS art_deck_batch_references (
  batch TEXT PRIMARY KEY REFERENCES art_deck_batches(id) ON DELETE CASCADE,
  reference TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_deck_batch_direction (
  batch TEXT PRIMARY KEY REFERENCES art_deck_batches(id) ON DELETE CASCADE,
  fingerprint TEXT NOT NULL
);
"""


@dataclass(frozen=True, slots=True)
class BatchFace:
    oracle: str
    face: int
    name: str
    digest: str
    subject: str
    role: ArtworkRole = "spells"
    colors: tuple[str, ...] = ()


def suggested_commander_title(theme: str, canonical: str) -> str | None:
    mapping = r"\s+as\s+" + re.escape(canonical)
    explicit = re.findall(r"(?:^|[.!?]\s+|[\r\n]+)\s*Cast\s+([^\r\n;]+?)" + mapping
                          + r"(?=[.!?](?:\s|$)|\s*$)", theme, flags=re.IGNORECASE)
    if explicit:
        titles = {row.strip().strip("\"“”") for row in explicit}
        if len(titles) != 1:
            return None
        subject = titles.pop()
    else:
        legacy = re.search(mapping + r"\s*[.!?]?\s*$", theme, re.IGNORECASE)
        if legacy is None:
            return None
        subject = re.split(r"\bwith\s+", theme[:legacy.start()], flags=re.IGNORECASE)[-1].strip().strip("\"“”")
    if any(mark in subject for mark in ";\r\n"):
        return None
    try:
        return checked_display_name(subject, canonical)
    except ValueError:
        return None


def _artwork_role(printed: PrintedCardFace, board: str) -> ArtworkRole:
    types = printed.type_line.partition("—")[0].lower().split()
    if board == "commander":
        return "commander"
    if "land" in types:
        return "resources"
    if "creature" in types or "planeswalker" in types:
        return "creatures"
    return "resources" if "artifact" in types else "spells"


def _art_direction(printed: PrintedCardFace, role: ArtworkRole) -> str:
    types = printed.type_line.partition("—")[0].lower().split()
    if role == "commander":
        direction = "An iconic portrait with a distinct silhouette and a setting that defines the deck's world."
    elif "land" in types:
        direction = "An expansive environmental scene with a distinct landmark and atmospheric depth."
    elif "artifact" in types and "creature" not in types:
        direction = "A distinctive crafted object with readable materials, detail and scale."
    elif "creature" in types or "planeswalker" in types:
        direction = "A character or creature in action, with a clear silhouette and a specific role in the scene."
    elif "instant" in types or "sorcery" in types:
        direction = "A single dramatic moment that visually communicates the action, with clear motion and contrast."
    else:
        direction = "A distinct supernatural scene with an environmental or symbolic effect."
    return (
        f"{printed.name[:76]} ({printed.type_line[:70]}). {direction} {ORIGINAL_ART}"
    )[:ARTWORK_TEXT_LIMIT]


def _with_sample_style(subject: str, sample_brief: str) -> str:
    if not sample_brief.endswith(ORIGINAL_ART):
        return subject
    # Use the scene direction without carrying over the commander's name or type.
    _, separator, brief = sample_brief.removesuffix(ORIGINAL_ART).rpartition("). ")
    if not separator or not brief.strip():
        return subject
    cue = "\nStyle only from approved commander brief: "
    remaining = ARTWORK_TEXT_LIMIT - len(subject) - len(cue)
    return subject + cue + brief.strip()[:remaining] if remaining > 0 else subject


def batch_faces(cards: CardDatabase, deck: DeckDefinition, *, require_commander: bool = True) -> list[BatchFace]:
    """Build an exact Oracle-face queue, headed by the first designated commander."""
    face_plan = []
    seen = set()
    roles = [(name, "commander") for name in deck.commanders]
    roles.extend((entry.name, entry.board) for entry in deck.entries
                 if entry.board in {"commander", "mainboard", "companion"})
    if require_commander and not deck.commanders:
        raise ArtworkConflict("Choose and save a commander before creating a themed deck batch.")
    for name, role in dict.fromkeys(roles):
        try:
            card = cards.lookup(name, fuzzy=False)
        except KeyError as exc:
            raise ArtworkConflict("A saved card is unavailable in the current catalog.") from exc
        for face in range(len(card.faces) or 1):
            key = card.oracle_id, face
            if key in seen:
                continue
            seen.add(key)
            printed = PrintedCardFace.from_view(card.presentation_face(face))
            art_role = _artwork_role(printed, role)
            face_plan.append(BatchFace(*key, printed.name, portrait_face_digest(card.oracle_id, printed),
                                       _art_direction(printed, art_role), art_role, tuple(card.color_identity)))
    if not face_plan or len(face_plan) > _MAX_FACES:
        raise ArtworkConflict("This deck has too many distinct faces for one artwork batch.")
    return face_plan
