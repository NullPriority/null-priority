from __future__ import annotations

"""CR 702.124n compiler lowering and runtime predicates for pairing-ability references."""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from ..ability_fragments import AbilityFragmentError, PartnerWithSpec
from ..characteristic_evaluation import type_parts
from ..commander_pairing import (
    CommanderPairingDeclaration,
    CommanderPairingKind,
    PartnerReference,
    effective_partner_effect_matches,
    printed_partner_effect_matches,
)
from ..util import stable_json


PARTNER_REFERENCE_TEMPLATE_ID = "partner-ability-reference-v1"
PARTNER_REFERENCE_CAPABILITY_ID = "format.commander.pairing.partner"
PARTNER_REFERENCE_DECLARATIONS_ANNOTATION = "commander_pairing_declarations"
ROSE_NOBLE_NAME = "Rose Noble"
AN_UNEARTHLY_CHILD_NAME = "An Unearthly Child"
AKROMA_IXIDOR_NAME = "Akroma, Vision of Ixidor"

_DASH_NORM = re.compile(r"[\u2010-\u2015\u2212-]+")
_APOS_NORM = re.compile(r"[\u2018\u2019'`]")
_PARTNER_WITH_RE = re.compile(
    r"^partner with\s+(?P<name>[A-Za-z0-9][A-Za-z0-9 ,&'’\u2019-]*[A-Za-z0-9])\.?$",
    re.IGNORECASE,
)
_CLAUSE_PREFIX_RE = re.compile(
    r"^(?:a\s+|an\s+|any\s+|each\s+|target\s+)?"
    r"(?:(?:legendary\s+)?(?:creature|permanent|card|commander)\s+spell|"
    r"(?:legendary\s+)?(?:creature|permanent|card|commander|spell))?\s*"
    r"(?:with|that\s+has|that\s+have|has|have)\s+(?P<ref>.+?)\.?$",
    re.IGNORECASE,
)


def _normalize_phrase(text: str) -> str:
    cleaned = _APOS_NORM.sub("'", " ".join(text.strip().rstrip(".").split()))
    cleaned = _DASH_NORM.sub("—", cleaned)
    return cleaned.casefold()


@dataclass(frozen=True, slots=True)
class PartnerReferenceSpec:
    """Closed schema-1 IR descriptor for a CR 702.124n pairing-ability reference."""

    kind: CommanderPairingKind | None
    partner_name: str | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported PartnerReferenceSpec schema version")
        if self.kind is not None and not isinstance(self.kind, CommanderPairingKind):
            raise ValueError("Expected a typed CommanderPairingKind or None")
        if self.partner_name is not None:
            if self.kind is not CommanderPairingKind.PARTNER_WITH:
                raise ValueError("Only Partner with references accept a partner name")
            PartnerWithSpec(self.partner_name)

    def to_partner_reference(self) -> PartnerReference:
        return PartnerReference(kind=self.kind, partner_name=self.partner_name)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind.value if self.kind is not None else None,
            "partner_name": self.partner_name,
            "aggregate": self.kind is None,
        }

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode("utf-8")).hexdigest()

    @classmethod
    def from_reference(cls, reference: PartnerReference) -> "PartnerReferenceSpec":
        if not isinstance(reference, PartnerReference):
            raise TypeError("Expected a PartnerReference")
        return cls(kind=reference.kind, partner_name=reference.partner_name)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PartnerReferenceSpec":
        expected = {"schema_version", "kind", "partner_name", "aggregate"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("PartnerReferenceSpec has a closed field set")
        raw_kind = value["kind"]
        kind = None if raw_kind is None else CommanderPairingKind(raw_kind)
        if type(value["aggregate"]) is not bool or value["aggregate"] != (kind is None):
            raise ValueError("PartnerReferenceSpec aggregate flag does not match kind")
        return cls(
            schema_version=value["schema_version"],
            kind=kind,
            partner_name=value["partner_name"],
        )


def parse_partner_reference_phrase(phrase: str) -> PartnerReference | None:
    """Parse one exact CR 702.124n pairing-ability name or unqualified 'partner'."""
    if type(phrase) is not str:
        return None
    raw = " ".join(phrase.strip().rstrip(".").split())
    if not raw:
        return None
    norm = _normalize_phrase(raw)
    if norm == "partner":
        return PartnerReference(kind=None)
    if norm == "partner with":
        return PartnerReference(kind=CommanderPairingKind.PARTNER_WITH, partner_name=None)
    pw_match = _PARTNER_WITH_RE.fullmatch(raw)
    if pw_match is not None:
        name = pw_match.group("name").strip()
        if name.casefold() in {"itself", "knight"}:
            return None
        try:
            PartnerWithSpec(name)
        except AbilityFragmentError:
            return None
        return PartnerReference(kind=CommanderPairingKind.PARTNER_WITH, partner_name=name)
    exact_map: dict[str, CommanderPairingKind] = {
        "choose a background": CommanderPairingKind.CHOOSE_A_BACKGROUND,
        "doctor's companion": CommanderPairingKind.DOCTORS_COMPANION,
        "partner—character select": CommanderPairingKind.PARTNER_CHARACTER_SELECT,
        "partner—father & son": CommanderPairingKind.PARTNER_FATHER_AND_SON,
        "partner—father and son": CommanderPairingKind.PARTNER_FATHER_AND_SON,
        "partner—friends forever": CommanderPairingKind.PARTNER_FRIENDS_FOREVER,
        "friends forever": CommanderPairingKind.PARTNER_FRIENDS_FOREVER,
        "partner—survivors": CommanderPairingKind.PARTNER_SURVIVORS,
    }
    kind = exact_map.get(norm)
    if kind is not None:
        return PartnerReference(kind=kind)
    return None


def lower_partner_reference_clause(text: str) -> PartnerReferenceSpec | None:
    """Lower a reference clause like 'a card with doctor's companion' into a typed spec."""
    if type(text) is not str:
        return None
    cleaned = " ".join(text.strip().split())
    match = _CLAUSE_PREFIX_RE.fullmatch(cleaned)
    if match is None:
        return None
    ref = parse_partner_reference_phrase(match.group("ref"))
    if ref is None:
        return None
    return PartnerReferenceSpec.from_reference(ref)


def compile_partner_reference_effect(
    phrase: str,
    *,
    mode: str = "predicate",
) -> dict[str, Any] | None:
    """Compile a CR 702.124n pairing-ability reference into a closed IR effect descriptor."""
    if mode not in {"predicate", "trigger_filter", "search_filter"}:
        raise ValueError(f"Unsupported partner reference lowering mode: {mode!r}")
    ref = parse_partner_reference_phrase(phrase)
    if ref is None:
        return None
    spec = PartnerReferenceSpec.from_reference(ref)
    return {
        "schema_version": 1,
        "op": "match_partner_ability",
        "mode": mode,
        "reference": spec.to_dict(),
        "fingerprint": spec.fingerprint,
    }


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    getter = getattr(host, "_effective_card_data", None)
    if callable(getter):
        try:
            data = getter(card)
            if isinstance(data, Mapping):
                return type_parts(str(data.get("type_line") or ""))
        except Exception:
            pass
    return type_parts(str(getattr(card, "type_line", "") or ""))


def _live_card_declarations(
    host: Any,
    card: Any,
) -> tuple[CommanderPairingDeclaration, ...] | None:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and PARTNER_REFERENCE_DECLARATIONS_ANNOTATION in ann:
        raw = ann[PARTNER_REFERENCE_DECLARATIONS_ANNOTATION]
        if type(raw) is tuple:
            return raw
        if isinstance(raw, list) and all(isinstance(d, CommanderPairingDeclaration) for d in raw):
            return tuple(raw)
        return None
    return None


def live_card_partner_effect_matches(
    host: Any,
    card: Any,
    reference: PartnerReference | PartnerReferenceSpec,
) -> bool:
    """Evaluate a CR 702.124n reference against a live card instance.

    Checks effective declaration snapshots on the card first (never falling back to
    printed text when an explicit empty/invalid snapshot is present); otherwise reads
    certified printed declarations through ``printed_partner_effect_matches``.
    """
    if isinstance(reference, PartnerReferenceSpec):
        ref = reference.to_partner_reference()
    elif isinstance(reference, PartnerReference):
        ref = reference
    else:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and PARTNER_REFERENCE_DECLARATIONS_ANNOTATION in ann:
        return effective_partner_effect_matches(ref, _live_card_declarations(host, card))
    card_db = getattr(host, "card_db", None)
    semantics = getattr(host, "semantics", None)
    if card_db is None or semantics is None:
        return False
    record = None
    record_getter = getattr(host, "card_record", None)
    if callable(record_getter):
        try:
            record = record_getter(card)
        except Exception:
            record = None
    if record is None:
        return False
    return printed_partner_effect_matches(card_db, semantics, record, ref)


def rose_noble_cast_triggers(
    host: Any,
    spell_card: Any,
    *,
    caster: str,
    rose_noble_card: Any,
) -> bool:
    """CR 702.124n predicate for Rose Noble's cast trigger.

    'Whenever you cast a Doctor spell or creature spell with doctor's companion, draw a card.'
    """
    if (
        getattr(rose_noble_card, "zone", None) != "battlefield"
        or getattr(rose_noble_card, "phased_out", False)
        or getattr(rose_noble_card, "controller", None) != caster
    ):
        return False
    types, subtypes, _ = _card_type_parts(host, spell_card)
    if "doctor" in subtypes:
        return True
    if "creature" not in types:
        return False
    return live_card_partner_effect_matches(
        host,
        spell_card,
        PartnerReference(kind=CommanderPairingKind.DOCTORS_COMPANION),
    )


def unearthly_child_reveal_matches(host: Any, revealed_card: Any) -> bool:
    """CR 702.124n predicate for An Unearthly Child's Saga chapters.

    'Reveal cards from the top of your library until you reveal a Doctor card,
    a card with doctor's companion, or a Vehicle card.'
    """
    _, subtypes, _ = _card_type_parts(host, revealed_card)
    if "doctor" in subtypes or "vehicle" in subtypes:
        return True
    return live_card_partner_effect_matches(
        host,
        revealed_card,
        PartnerReference(kind=CommanderPairingKind.DOCTORS_COMPANION),
    )


def akroma_has_partner_bonus(host: Any, creature_card: Any) -> bool:
    """CR 702.124n unqualified 'partner' query for Akroma, Vision of Ixidor."""
    return live_card_partner_effect_matches(host, creature_card, PartnerReference(kind=None))


__all__ = [
    "AKROMA_IXIDOR_NAME",
    "AN_UNEARTHLY_CHILD_NAME",
    "PARTNER_REFERENCE_CAPABILITY_ID",
    "PARTNER_REFERENCE_DECLARATIONS_ANNOTATION",
    "PARTNER_REFERENCE_TEMPLATE_ID",
    "ROSE_NOBLE_NAME",
    "PartnerReferenceSpec",
    "akroma_has_partner_bonus",
    "compile_partner_reference_effect",
    "live_card_partner_effect_matches",
    "lower_partner_reference_clause",
    "parse_partner_reference_phrase",
    "rose_noble_cast_triggers",
    "unearthly_child_reveal_matches",
]
