from __future__ import annotations

"""Closed Oracle grammar for fixed public Ward payments."""

from . import regex_working_set as re

from ..trigger_participation import (
    WARD_COLLECT_EVIDENCE_VERSION,
    WARD_DISCARD_CARD_TYPES,
    WARD_DISCARD_OR_MANA_VERSION,
    WARD_EXPERIENCE_VERSION,
    WARD_MANA_AND_LIFE_VERSION,
    WARD_POISON_VERSION,
    WARD_QUALIFIED_DISCARD_VERSION,
    WARD_RANDOM_DISCARD_VERSION,
    WARD_SOURCE_POWER_LIFE_VERSION,
    WardSpec,
)
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .ward_sacrifice_templates import ward_sacrifice_scope


_FIXED_GENERIC_WARD = re.compile(
    r"Ward\s+\{(?P<generic>\d+)\}\.?",
    re.IGNORECASE,
)
_FIXED_LIFE_WARD = re.compile(
    rf"Ward[—–-]Pay (?P<amount>{FIXED_COUNT_PATTERN}) life\.?",
    re.IGNORECASE,
)
_FIXED_MANA_LIFE_WARD = re.compile(
    rf"Ward[—–-]\s*\{{(?P<generic>[1-9]\d*)\}}, Pay (?P<life>{FIXED_COUNT_PATTERN}) life\.?", re.I,
)
_DISCARD_ONE_WARD = re.compile(
    r"Ward[—–-]Discard a card\.?",
    re.IGNORECASE,
)
_RANDOM_DISCARD_WARD = re.compile(
    r"Ward[—–-]Discard a card at random\.?",
    re.IGNORECASE,
)
_DISCARD_CARD_TYPE_PATTERN = "|".join(sorted(WARD_DISCARD_CARD_TYPES))
_QUALIFIED_DISCARD_WARD = re.compile(
    rf"Ward[—–-]Discard (?P<article>a|an) "
    rf"(?P<types>(?:{_DISCARD_CARD_TYPE_PATTERN})"
    rf"(?:, (?:{_DISCARD_CARD_TYPE_PATTERN}),? or (?:{_DISCARD_CARD_TYPE_PATTERN})"
    rf"| or (?:{_DISCARD_CARD_TYPE_PATTERN}))?) card\.?",
    re.IGNORECASE,
)


def _qualified_discard_ward_types(material: str) -> tuple[str, ...] | None:
    match = _QUALIFIED_DISCARD_WARD.fullmatch(material)
    if match is None:
        return None
    raw_types = [
        part.strip().casefold()
        for part in re.split(r",\s*(?:or\s+)?|\s+or\s+", match["types"].strip())
        if part.strip()
    ]
    if not 1 <= len(raw_types) <= 3 or len(set(raw_types)) != len(raw_types):
        return None
    first = raw_types[0]
    expected_article = "an" if first[0] in "aeiou" else "a"
    if match["article"].casefold() != expected_article:
        return None
    if not set(raw_types).issubset(WARD_DISCARD_CARD_TYPES):
        return None
    return tuple(sorted(raw_types))


_FIXED_BLIGHT_WARD = re.compile(r"Ward[—–-]Blight (?P<amount>[1-9]\d*)\.?", re.IGNORECASE)


_EXPERIENCE_WARD = re.compile(
    r"Ward\s+\{X\}, where X is the number of experience counters you have\.?", re.I,
)
_COLLECT_EVIDENCE_WARD = re.compile(
    r"Ward[—–-]Collect evidence (?P<amount>[1-9]\d*)\.?", re.I,
)
_POISON_WARD = re.compile(
    rf"Ward[—–-]Get (?P<amount>{FIXED_COUNT_PATTERN}) poison counters?\.?", re.I,
)
_DISCARD_OR_MANA_WARD = re.compile(
    r"Ward[—–-]Discard a card or pay \{(?P<generic>[1-9]\d*)\}\.?", re.I,
)
_SOURCE_POWER_LIFE_WARD = re.compile(
    r"Ward[—–-]Pay life equal to (?P<subject>this creature|[A-Za-z][A-Za-z' -]*)'s power\.?",
    re.I,
)


def _matches_source_power_subject(subject: str, source_name: str | None) -> bool:
    normalized = " ".join(subject.split()).casefold()
    if normalized == "this creature":
        return True
    if not source_name:
        return False
    full = " ".join(source_name.split()).casefold()
    short = source_name.split(",", 1)[0].strip().casefold()
    return normalized in {full, short}


def is_qualified_ward_clause(text: str) -> bool:
    material = text.strip()
    return bool(
        _FIXED_MANA_LIFE_WARD.fullmatch(material)
        or _EXPERIENCE_WARD.fullmatch(material)
        or _COLLECT_EVIDENCE_WARD.fullmatch(material)
        or _POISON_WARD.fullmatch(material)
        or _DISCARD_OR_MANA_WARD.fullmatch(material)
        or _SOURCE_POWER_LIFE_WARD.fullmatch(material)
        or _qualified_discard_ward_types(material) is not None
    )


def fixed_ward_spec(text: str, *, source_name: str | None = None) -> WardSpec | None:
    """Parse one represented fixed Ward cost."""

    material = text.strip()
    from ..native_rules import native
    native_ward_waterbend_cost = native.native_ward_waterbend_cost
    if (waterbend:=native_ward_waterbend_cost(material.replace('–','—'))) is not None:
        return WardSpec(schema_version=7,waterbend_cost=waterbend)
    if _EXPERIENCE_WARD.fullmatch(material):
        return WardSpec(schema_version=WARD_EXPERIENCE_VERSION, experience_cost=True)
    if evidence := _COLLECT_EVIDENCE_WARD.fullmatch(material):
        return WardSpec(
            schema_version=WARD_COLLECT_EVIDENCE_VERSION,
            collect_evidence_amount=int(evidence["amount"]),
        )
    if poison := _POISON_WARD.fullmatch(material):
        amount = fixed_number(poison["amount"])
        return (
            WardSpec(
                schema_version=WARD_POISON_VERSION,
                poison_counters=amount,
            )
            if amount > 0
            else None
        )
    if discard_or_mana := _DISCARD_OR_MANA_WARD.fullmatch(material):
        return WardSpec(
            schema_version=WARD_DISCARD_OR_MANA_VERSION,
            discard_cards=1,
            generic_cost=int(discard_or_mana["generic"]),
        )
    if power_life := _SOURCE_POWER_LIFE_WARD.fullmatch(material):
        return (
            WardSpec(
                schema_version=WARD_SOURCE_POWER_LIFE_VERSION,
                source_power_life=True,
            )
            if _matches_source_power_subject(power_life["subject"], source_name)
            else None
        )
    if combined := _FIXED_MANA_LIFE_WARD.fullmatch(material):
        life_amount = fixed_number(combined["life"])
        return WardSpec(schema_version=WARD_MANA_AND_LIFE_VERSION,
                        generic_cost=int(combined["generic"]), life_payment=life_amount) if life_amount > 0 else None
    generic = _FIXED_GENERIC_WARD.fullmatch(material)
    if generic is not None:
        return WardSpec(generic_cost=int(generic.group("generic")))
    life = _FIXED_LIFE_WARD.fullmatch(material)
    if life is not None:
        amount = fixed_number(life.group("amount"))
        return WardSpec(life_payment=amount) if amount > 0 else None
    if _DISCARD_ONE_WARD.fullmatch(material) is not None:
        return WardSpec(discard_cards=1)
    if _RANDOM_DISCARD_WARD.fullmatch(material) is not None:
        return WardSpec(
            schema_version=WARD_RANDOM_DISCARD_VERSION,
            discard_cards=1,
            discard_random=True,
        )
    discard_types = _qualified_discard_ward_types(material)
    if discard_types is not None:
        return WardSpec(
            schema_version=WARD_QUALIFIED_DISCARD_VERSION,
            discard_cards=1,
            discard_types_any=discard_types,
        )
    blight = _FIXED_BLIGHT_WARD.fullmatch(material)
    if blight is not None:
        return WardSpec(blight_amount=int(blight["amount"]))
    scope = ward_sacrifice_scope(material)
    return WardSpec(sacrifice_scope=scope) if scope is not None else None


def quoted_fixed_life_ward_spec(text: str) -> WardSpec | None:
    """Parse the quoted keyword as an ability instance, with a closed life-only cost."""
    match = re.fullmatch(r'"(?P<ward>Ward[^"]+\.)"', text.strip(), re.I)
    if match is None:
        return None
    spec = fixed_ward_spec(match["ward"])
    return spec if spec is not None and spec.generic_cost is None and spec.life_payment is not None else None


def quoted_other_creature_life_ward(subject: str, text: str):
    """Lower the fixed-life Ward fragment granted to other controlled creatures."""
    if subject.casefold() != "other creatures you control":
        return None
    quoted = re.fullmatch(r'"(Ward[—–-]Pay [^"]+ life\.)"', text, flags=re.IGNORECASE)
    ward = fixed_ward_spec(quoted[1]) if quoted is not None else None
    if ward is None or ward.generic_cost is not None or ward.life_payment is None:
        return None
    from ..ability_fragments import ability_fragment_to_dict

    granted = ((f"Ward—Pay {ward.life_payment} life",), (ability_fragment_to_dict(ward),))
    return granted, ward.capability_id


__all__ = [
    "fixed_ward_spec",
    "is_qualified_ward_clause",
    "quoted_fixed_life_ward_spec",
    "quoted_other_creature_life_ward",
]
