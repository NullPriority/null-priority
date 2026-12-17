from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import cache
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping
from uuid import UUID

from .util import normalize_card_name


def _text(value: Any, limit: int) -> str | None:
    if type(value) not in {str, int}:
        return None
    text = str(value).strip()
    return text if 0 < len(text) <= limit and text.isprintable() else None


@dataclass(frozen=True, slots=True)
class CardPrinting:
    """Presentation metadata for a physical copy with a separate Oracle identity."""

    scryfall_id: str | None = None
    set_code: str | None = None
    collector_number: str | None = None
    language: str | None = None
    finish: str | None = None
    provider_id: str | None = None
    faces: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any] | None) -> CardPrinting | None:
        if not isinstance(value, Mapping):
            return None
        raw_id = _text(value.get("scryfall_id"), 36)
        try:
            printing_id = str(UUID(raw_id)) if raw_id else None
        except ValueError:
            printing_id = None
        faces = value.get("faces")
        printing = cls(
            scryfall_id=printing_id,
            set_code=_text(value.get("set_code"), 16),
            collector_number=_text(value.get("collector_number"), 25),
            language=_text(value.get("language"), 12),
            finish=_text(value.get("finish"), 20),
            provider_id=_text(value.get("provider_id"), 36),
            faces=tuple(
                name for face in faces[:10] if (name := _text(face, 140))
            ) if isinstance(faces, (list, tuple)) else (),
        )
        return printing if printing.to_dict() else None

# The archive audit independently derives this review from two bulk sources.
PRINTING_ALIAS_REVIEW = Path(__file__).with_name("rules") / "english-printing-aliases.json"
PRINTING_ALIAS_SHA256 = "606d0c2161567d4102e256fae001a56018ef05ae82773baced33a8885d440f0c"


def validate_printing_aliases(document) -> Mapping[str, tuple[str, str, str]]:
    if (type(document) is not dict or set(document) != {"schema_version", "oracle_sha256", "printings_sha256", "aliases"}
            or type(document["schema_version"]) is not int or document["schema_version"] != 1
            or type(document["aliases"]) is not list or not document["aliases"]):
        raise ValueError("Invalid English printing alias inventory")
    for field_name in ("oracle_sha256", "printings_sha256"):
        digest = document[field_name]
        if type(digest) is not str or len(digest) != 64 or bytes.fromhex(digest).hex() != digest:
            raise ValueError("Invalid printing source digest")
    aliases = {}
    printings = set()
    for row in document["aliases"]:
        if type(row) is not list or len(row) != 4:
            raise ValueError("Malformed printing alias")
        oid, canonical, printed, ids = row
        if (not all(type(v) is str and v.strip() for v in (oid, canonical, printed))
                or str(UUID(oid)) != oid or type(ids) is not list or not ids
                or any(type(i) is not str or str(UUID(i)) != i for i in ids)
                or ids != sorted(set(ids)) or printings.intersection(ids)):
            raise ValueError("Invalid or duplicated English printing identity")
        key = normalize_card_name(printed)
        if key in aliases or key == normalize_card_name(canonical):
            raise ValueError("Duplicate or redundant printing alias")
        printings.update(ids)
        aliases[key] = (oid, canonical, printed)
    return MappingProxyType(aliases)


def reviewed_printing_aliases():
    raw = PRINTING_ALIAS_REVIEW.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != PRINTING_ALIAS_SHA256:
        raise ValueError("English printing alias review does not match its pin")
    document = json.loads(raw)
    validate_printing_aliases(document)
    return document


@cache
def english_printing_aliases() -> Mapping[str, tuple[str, str, str]]:
    return validate_printing_aliases(reviewed_printing_aliases())


def canonical_printing_name(value: str) -> str:
    """Resolve reviewed alternate spellings without rewriting unrelated display names."""
    alternate = english_printing_aliases().get(normalize_card_name(value))
    return alternate[1] if alternate else value


def normalized_printing_name(value: str) -> str:
    return normalize_card_name(canonical_printing_name(value))
