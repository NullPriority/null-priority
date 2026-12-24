from __future__ import annotations

"""Immutable canonical spending-predicate encoding, independent of game state."""

_RESTRICTION_PREFIX = "mana-restriction-v1"
ROOM_UNLOCK_SPEND_KIND = "room_unlock"
ROOM_UNLOCK_MANA_SPEND_CONTEXT = "mana-room-unlock-v1"
ROOM_CAST_UNLOCK_MANA_CAPABILITY = "mana.spend.room_cast_or_unlock"
_CLAUSE_AXES = frozenset(
    {"any", "types_any", "types_none", "subtypes_any", "supertypes_any"}
)
_LEGACY_RESTRICTIONS = frozenset(
    {
        "turn_face_up_only",
        "power_up_only",
        "spell_five_or_x", "creature_four_or_x", "x_cost_only",
        "kicked_spell_only", "nonowned_spell_only", "prohibit_spell_from_hand", "nonhand_spell_only",
    "graveyard_spell_only", "devoid_spell_only", "commander_spell_only", "colorless_or_c_cost_only",
        "instant_sorcery_or_kicked", "instant_sorcery_or_disturb",
        "face_down_or_turn_creature_up",
        "colorless_spell_only", "colorless_spell_or_ability", "colorless_eldrazi_spell_or_ability",
        "equipment_spell_or_equip",
        "artifact_spell_or_ability",
        "artifact_spell_only",
        "creature_spell_only",
        "devoid_spell_only",
        "legendary_spell_uncounterable",
        "nonartifact_spell_prohibited",
    }
)

def _token(value: str) -> str:
    return "_".join(value.casefold().split())


def _spend_clause_is_supported(kind: str, axis: str) -> bool:
    if axis in {"creature_subtypes_any", "planeswalker_subtypes_any"}:
        return kind == "spell"
    if kind in {ROOM_UNLOCK_SPEND_KIND, 'class_level'}:
        return axis == "any"
    return kind in {"spell", "ability"} and axis in _CLAUSE_AXES


def canonical_mana_spend_restriction(
    clauses: tuple[tuple[str, str, tuple[str, ...]], ...],
) -> str:
    """Return one canonical disjunction of closed spend-context predicates."""

    normalized: list[str] = []
    for kind, axis, raw_values in clauses:
        if not _spend_clause_is_supported(kind, axis):
            raise ValueError("mana spend restriction clause is unsupported")
        values = tuple(sorted({_token(value) for value in raw_values if value}))
        if axis == "creature_subtypes_any":
            from .creature_subtypes import canonical_creature_subtype

            if len(values) != 1 or canonical_creature_subtype(values[0]) != values[0]:
                raise ValueError("A creature spell requirement needs one canonical subtype")
        if axis == "planeswalker_subtypes_any" and values != ("chandra",):
            raise ValueError("The planeswalker mana predicate requires its represented subtype")
        if axis == "any":
            if values not in {(), ("*",)}:
                raise ValueError("unrestricted ability clause takes no values")
            values = ("*",)
        elif not values:
            raise ValueError("mana spend restriction clause requires values")
        normalized.append(f"{kind}.{axis}={','.join(values)}")
    if not normalized or len(normalized) != len(set(normalized)):
        raise ValueError("mana spend restriction clauses must be nonempty and unique")
    if any(value.startswith(ROOM_UNLOCK_SPEND_KIND + ".") for value in normalized) and set(normalized) != {
        f"{ROOM_UNLOCK_SPEND_KIND}.any=*", "spell.subtypes_any=room",
    }:
        raise ValueError("Room unlock mana requires its complete Room casting restriction")
    if any(value.startswith('class_level.') for value in normalized) and set(normalized)!={'class_level.any=*','spell.types_any=instant,sorcery'}:
        raise ValueError('Class-level mana requires its exact instant/sorcery cast restriction')
    return _RESTRICTION_PREFIX + "|" + "|".join(sorted(normalized))


ROOM_CAST_UNLOCK_MANA_RESTRICTION = canonical_mana_spend_restriction((
    ("spell", "subtypes_any", ("room",)),
    (ROOM_UNLOCK_SPEND_KIND, "any", ()),
))


def _typed_restriction(
    value: str,
) -> tuple[tuple[str, str, frozenset[str]], ...] | None:
    if not value.startswith(_RESTRICTION_PREFIX + "|"):
        return None
    clauses: list[tuple[str, str, frozenset[str]]] = []
    for raw in value.split("|")[1:]:
        left, separator, right = raw.partition("=")
        kind, dot, axis = left.partition(".")
        values = frozenset(part for part in right.split(",") if part)
        if (
            separator != "="
            or dot != "."
            or not _spend_clause_is_supported(kind, axis)
            or (axis == "any" and values != {"*"})
            or (axis != "any" and not values)
        ):
            return None
        clauses.append((kind, axis, values))
    try:
        canonical = canonical_mana_spend_restriction(
            tuple((kind, axis, tuple(values)) for kind, axis, values in clauses)
        )
    except ValueError:
        return None
    return tuple(clauses) if canonical == value else None


def valid_mana_spend_restriction(value: object) -> bool:
    return bool(isinstance(value, str)
        and (value in _LEGACY_RESTRICTIONS or _typed_restriction(value) is not None))


def valid_resolution_mana_spend_restriction(value: object) -> bool:
    from .mana_spend_rules import NONCAST_MANA_PAYMENT_RESTRICTION

    return value == NONCAST_MANA_PAYMENT_RESTRICTION or valid_mana_spend_restriction(value)


def valid_produced_mana_spend_restriction(value: object) -> bool:
    from .mana_spend_rules import decode_mana_spend_rule

    try:
        rule = decode_mana_spend_rule(value)
    except ValueError:
        return False
    return not rule.is_template if rule is not None else valid_mana_spend_restriction(value)


def valid_mana_ability_spend_restriction(value: object) -> bool:
    from .mana_spend_rules import decode_mana_spend_rule

    try:
        rule = decode_mana_spend_rule(value)
    except ValueError:
        return False
    return (not rule.bound if rule is not None else valid_mana_spend_restriction(value))
