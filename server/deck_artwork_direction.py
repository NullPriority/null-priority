"""Private, revision-bound direction and artwork reference inputs."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import sqlite3
from typing import TYPE_CHECKING, Literal

from .deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkNotFound, ArtworkStore

if TYPE_CHECKING:
    from .deck_artwork_batch import BatchFace


ArtworkRole = Literal["commander", "resources", "creatures", "spells"]
ARTWORK_ROLES = ("commander", "resources", "creatures", "spells")
ARTWORK_REFERENCE_NOTES_LIMIT = 500
GUIDE_STYLE_LIMIT = 42
GUIDE_ROLE_LIMIT = 78
ORIGINAL_ART = "Invent new subjects, poses, and composition. Do not reproduce any published card illustration."


@dataclass(frozen=True, slots=True)
class ThemeDirection:
    asset: str | None = None
    notes: str = ""
    guide: dict[str, str] | None = None

    @property
    def fingerprint(self) -> str:
        if self.asset is None and self.guide is None:
            return ""
        payload = json.dumps([self.asset, self.notes, self.guide], ensure_ascii=False, sort_keys=True)
        return sha256(payload.encode()).hexdigest()

    def owner_view(self) -> dict:
        return {
            "reference": {"sha256": self.asset, "notes": self.notes} if self.asset else None,
            "guide": self.guide,
        }

    def image(self, db: sqlite3.Connection) -> bytes:
        row = db.execute("SELECT png FROM art_assets WHERE hash=?", (self.asset,)).fetchone()
        if row is None:
            raise ArtworkNotFound("Reference image not found.")
        return row["png"]


def read_direction(db: sqlite3.Connection, deck: ArtworkDeck) -> ThemeDirection:
    row = db.execute("SELECT asset, notes, guide FROM art_theme_direction WHERE (owner,deck,digest)=(?,?,?)",
                     deck.key).fetchone()
    if row is None:
        return ThemeDirection()
    return ThemeDirection(row["asset"], row["notes"], json.loads(row["guide"]) if row["guide"] else None)


class ArtworkDirectionStore:
    def __init__(self, store: ArtworkStore):
        self.store = store

    def _ensure_profile(self, db, deck):
        db.execute("INSERT OR IGNORE INTO art_profiles(owner,deck,digest) VALUES(?,?,?)", deck.key)

    def read(self, deck: ArtworkDeck) -> ThemeDirection:
        with self.store.connection() as db:
            return read_direction(db, deck)

    def image(self, deck: ArtworkDeck) -> bytes:
        with self.store.connection() as db:
            db.execute("BEGIN")
            return read_direction(db, deck).image(db)

    def set_guide(self, deck: ArtworkDeck, guide: dict[str, str] | None) -> None:
        with self.store.connection(write=True) as db:
            self._ensure_profile(db, deck)
            db.execute("""INSERT INTO art_theme_direction(owner,deck,digest,guide) VALUES(?,?,?,?)
                          ON CONFLICT(owner,deck,digest) DO UPDATE SET guide=excluded.guide""",
                       (*deck.key, json.dumps(guide, ensure_ascii=False) if guide else None))

    def set_reference(self, deck: ArtworkDeck, png: bytes | None, notes: str) -> None:
        with self.store.connection(write=True) as db:
            current = read_direction(db, deck)
            asset = self.store._asset(db, png) if png is not None else current.asset
            if asset is None:
                raise ArtworkConflict("Choose a reference PNG before saving its notes.")
            self._ensure_profile(db, deck)
            db.execute("""INSERT INTO art_theme_direction(owner,deck,digest,asset,notes) VALUES(?,?,?,?,?)
                          ON CONFLICT(owner,deck,digest) DO UPDATE SET asset=excluded.asset,notes=excluded.notes""",
                       (*deck.key, asset, notes))
            self.store._delete_orphan(db, current.asset)

    def remove_reference(self, deck: ArtworkDeck) -> None:
        with self.store.connection(write=True) as db:
            current = read_direction(db, deck)
            db.execute("UPDATE art_theme_direction SET asset=NULL,notes='' WHERE (owner,deck,digest)=(?,?,?)",
                       deck.key)
            self.store._delete_orphan(db, current.asset)


def proposed_direction(plan: list[BatchFace]) -> dict:
    roles = {role: [] for role in ARTWORK_ROLES}
    for face in plan:
        roles[face.role].append(face.name)
    tones = {"W": "ivory", "U": "blue", "B": "charcoal", "R": "rust", "G": "green"}
    colors = {color for face in plan for color in face.colors}
    palette = ", ".join(tone for key, tone in tones.items() if key in colors)
    return {
        "guide": {
            "palette": palette or "Neutral tones with one warm accent",
            "motifs": "Repeat a material or weather cue",
            "framing": "Keep the focal point within the art crop",
            "commander": "Show a signature pose and a recognizable silhouette.",
            "resources": "Show landmarks and objects with distinctive materials and scale.",
            "creatures": "Show each figure doing its work in the deck's world.",
            "spells": "Capture one readable moment of the effect.",
        },
        "roles": {role: {"faces": len(names), "examples": list(dict.fromkeys(names))[:3]}
                  for role, names in roles.items()},
    }


def directed_subject(face: BatchFace, guide: dict[str, str] | None) -> str:
    if guide is None:
        return face.subject
    return (
        f"{face.name[:60]}. Palette: {guide['palette']}. Motifs: {guide['motifs']}. "
        f"Framing: {guide['framing']}. {guide[face.role]} {ORIGINAL_ART}"
    )
