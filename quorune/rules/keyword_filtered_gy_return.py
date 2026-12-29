"""Neutral owner for keyword-filtered own-graveyard card returns to hand.

CR 108.3, 115.1, 400.2, 400.3, 400.7, 603.3d, 608.2b, 608.2c, 608.2h:
"Whenever this creature deals combat damage to a player, return target
<type> card with <keyword> from your graveyard to your hand."

Reuses the canonical ``return_graveyard_card_to_owner_hand`` operation,
``TargetGroup`` / ``TargetCharacteristicSnapshot`` keyword filtering, and
existing trusted capabilities without introducing a duplicate return engine.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..target_characteristics import TargetCharacteristicSnapshot
from ..targets import TargetGroup
from .event_player_targets import is_source_combat_damage_player_binding
from .graveyard_card_targets import GRAVEYARD_RETURN_OPERATION


TEMPLATE = "keyword-filtered-own-graveyard-return-v1"
OPERATION = GRAVEYARD_RETURN_OPERATION
COMBAT_DAMAGE_EVENT = "damage.dealt.self"
COMBAT_DAMAGE_VARIANT = "source_combat_damage_player"
ACTIVE_ZONE = "battlefield"

COMBAT_DAMAGE_PLAYER_CONDITION: dict[str, Any] = {
    "all": [
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {
            "field": "source_logical_object_id",
            "op": "eq",
            "value": "$source.logical_object_id",
        },
    ]
}

CORE_MECHANICS: tuple[str, ...] = (
    "return-to-owner-hand",
    "cr-115-targets",
)

# Reuses existing trusted capabilities (all supported on traditional,
# commander_duel, and commander_review). No new capability ID required.
DEPENDENCIES: tuple[str, ...] = (
    "card.return.own_graveyard_to_owner_hand",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)

COMBAT_TRIGGER_DEPENDENCIES: tuple[str, ...] = (
    *DEPENDENCIES,
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)

_PERMANENT_CARD_TYPES: tuple[str, ...] = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
_NONLAND_PERMANENT_CARD_TYPES: tuple[str, ...] = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "planeswalker",
)

# Closed mapping from normalized <type> phrases in
# "return target <type> card with <keyword> from your graveyard to your hand"
# to canonical (types_any, types_none) tuples.
SUPPORTED_CARD_TYPE_PHRASES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "": ((), ()),
    "artifact": (("artifact",), ()),
    "battle": (("battle",), ()),
    "creature": (("creature",), ()),
    "enchantment": (("enchantment",), ()),
    "instant": (("instant",), ()),
    "land": (("land",), ()),
    "planeswalker": (("planeswalker",), ()),
    "sorcery": (("sorcery",), ()),
    "permanent": (_PERMANENT_CARD_TYPES, ()),
    "nonland permanent": (_NONLAND_PERMANENT_CARD_TYPES, ("land",)),
    "artifact or enchantment": (("artifact", "enchantment"), ()),
    "creature or land": (("creature", "land"), ()),
    "instant or sorcery": (("instant", "sorcery"), ()),
}
_ALLOWED_TYPE_PAIRS = frozenset(SUPPORTED_CARD_TYPE_PHRASES.values())

# Closed allowlist of canonical single keyword abilities accepted in
# "card with <keyword> from your graveyard to your hand".
SUPPORTED_GRAVEYARD_KEYWORDS: frozenset[str] = frozenset(
    {
        "awaken",
        "cascade",
        "convoke",
        "cycling",
        "deathtouch",
        "defender",
        "delve",
        "devoid",
        "double strike",
        "escape",
        "fear",
        "first strike",
        "flash",
        "flashback",
        "flying",
        "haste",
        "hexproof",
        "horsemanship",
        "indestructible",
        "infect",
        "intimidate",
        "kicker",
        "lifelink",
        "madness",
        "menace",
        "mutate",
        "prowess",
        "reach",
        "scavenge",
        "shadow",
        "shroud",
        "skulk",
        "storm",
        "suspend",
        "trample",
        "unearth",
        "vigilance",
        "wither",
    }
)

_REQUIRED_SCHEMA_KEYS = frozenset(
    {"zones", "categories", "owner_relation", "keywords_all", "count"}
)
_OPTIONAL_SCHEMA_KEYS = frozenset({"types_any", "types_none"})
_ALLOWED_SCHEMA_KEYS = _REQUIRED_SCHEMA_KEYS | _OPTIONAL_SCHEMA_KEYS
_DISALLOWED_COVERAGE = frozenset(
    {"one_or_more_event_batch", "intervening_condition"}
)


@dataclass(frozen=True, slots=True)
class KeywordFilteredGraveyardReturnSpec:
    """Closed predicate for one keyword-filtered card in the actor's graveyard."""

    keyword: str
    types_any: tuple[str, ...] = ()
    types_none: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.keyword) is not str:
            raise ValueError("Graveyard return keyword must be a string")
        normalized_kw = " ".join(self.keyword.strip().casefold().split())
        if normalized_kw not in SUPPORTED_GRAVEYARD_KEYWORDS:
            raise ValueError(
                f"Unsupported graveyard return keyword filter: {self.keyword!r}"
            )
        object.__setattr__(self, "keyword", normalized_kw)

        if not isinstance(self.types_any, tuple) or not isinstance(self.types_none, tuple):
            raise ValueError("Graveyard return card types must be tuples")
        for field_name, values in (("types_any", self.types_any), ("types_none", self.types_none)):
            if any(type(item) is not str or not item for item in values):
                raise ValueError(f"Graveyard return {field_name} values must be nonempty strings")
            normalized = tuple(sorted(item.casefold() for item in values))
            if len(normalized) != len(set(normalized)):
                raise ValueError(f"Graveyard return {field_name} values must be unique")
            object.__setattr__(self, field_name, normalized)
        if (self.types_any, self.types_none) not in _ALLOWED_TYPE_PAIRS:
            raise ValueError(
                "Graveyard return card-type domain is outside the closed grammar"
            )

    def to_target_schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "you",
        }
        if self.types_any:
            schema["types_any"] = list(self.types_any)
        if self.types_none:
            schema["types_none"] = list(self.types_none)
        schema["keywords_all"] = [self.keyword]
        schema["count"] = 1
        return schema

    @property
    def target_group(self) -> TargetGroup:
        return TargetGroup.from_mapping(self.to_target_schema())


def keyword_filtered_gy_return_effect() -> dict[str, str]:
    """Return the canonical own-graveyard return instruction."""
    return {"op": OPERATION, "card": "$target.0"}


def keyword_filtered_gy_return_target_schema(
    spec: KeywordFilteredGraveyardReturnSpec,
) -> dict[str, Any]:
    """Build the canonical closed target schema for ``spec``."""
    if not isinstance(spec, KeywordFilteredGraveyardReturnSpec):
        raise ValueError("Expected KeywordFilteredGraveyardReturnSpec")
    return spec.to_target_schema()


def _parse_canonical_string_list(value: Any, *, field_name: str) -> tuple[str, ...]:
    if type(value) is not list:
        raise ValueError(f"Keyword-filtered graveyard schema {field_name} must be a list")
    if any(type(item) is not str or not item for item in value):
        raise ValueError(
            f"Keyword-filtered graveyard schema {field_name} entries must be nonempty strings"
        )
    normalized = tuple(item.casefold() for item in value)
    if normalized != tuple(sorted(set(normalized))):
        raise ValueError(
            f"Keyword-filtered graveyard schema {field_name} must be sorted and unique"
        )
    return normalized


def parse_keyword_filtered_gy_return_target_schema(
    target_schema: Any,
) -> KeywordFilteredGraveyardReturnSpec:
    """Strictly parse and validate one closed keyword-filtered graveyard return schema."""
    if not isinstance(target_schema, Mapping):
        raise ValueError("Keyword-filtered graveyard target schema must be a mapping")
    raw = thaw_value(target_schema)
    if not isinstance(raw, Mapping):
        raise ValueError("Keyword-filtered graveyard target schema must be a mapping")
    keys = set(raw)
    if not _REQUIRED_SCHEMA_KEYS <= keys <= _ALLOWED_SCHEMA_KEYS:
        raise ValueError("Keyword-filtered graveyard target schema fields are closed")
    if raw.get("zones") != ["graveyard"] or type(raw.get("zones")) is not list:
        raise ValueError("Keyword-filtered graveyard return must target the graveyard zone")
    if raw.get("categories") != ["card"] or type(raw.get("categories")) is not list:
        raise ValueError("Keyword-filtered graveyard return must target card objects")
    if type(raw.get("owner_relation")) is not str or raw.get("owner_relation") != "you":
        raise ValueError("Keyword-filtered graveyard return must target your own graveyard")
    if type(raw.get("count")) is not int or raw.get("count") != 1:
        raise ValueError("Keyword-filtered graveyard return must require exactly one target")
    keywords = _parse_canonical_string_list(raw.get("keywords_all"), field_name="keywords_all")
    if len(keywords) != 1:
        raise ValueError("Keyword-filtered graveyard return requires exactly one keyword filter")
    types_any = (
        _parse_canonical_string_list(raw["types_any"], field_name="types_any")
        if "types_any" in raw
        else ()
    )
    types_none = (
        _parse_canonical_string_list(raw["types_none"], field_name="types_none")
        if "types_none" in raw
        else ()
    )
    spec = KeywordFilteredGraveyardReturnSpec(
        keyword=keywords[0],
        types_any=types_any,
        types_none=types_none,
    )
    if raw != spec.to_target_schema():
        raise ValueError("Keyword-filtered graveyard target schema is not canonical")
    return spec


def is_keyword_filtered_gy_return_schema(target_schema: Any) -> bool:
    """True iff ``target_schema`` is a graveyard card schema carrying ``keywords_all``."""
    if not isinstance(target_schema, Mapping):
        return False
    raw = thaw_value(target_schema)
    return (
        isinstance(raw, Mapping)
        and raw.get("zones") == ["graveyard"]
        and "keywords_all" in raw
    )


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    return isinstance(raw, Mapping) and raw == keyword_filtered_gy_return_effect()


def keyword_filtered_gy_return_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff effect, schema, and mechanics match exactly."""
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not set(CORE_MECHANICS).issubset(mechanics)
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
    ):
        return ()
    try:
        parse_keyword_filtered_gy_return_target_schema(target_schema)
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def _program_involves_keyword_gy_return(program: Any) -> bool:
    schema = getattr(program, "target_schema", None)
    if is_keyword_filtered_gy_return_schema(schema):
        return True
    provenance = getattr(program, "provenance", None) or {}
    return provenance.get("template_id") == TEMPLATE


def keyword_filtered_gy_return_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return runtime capabilities for a keyword-filtered GY return program.

    Returns ``()`` for unrelated programs; raises ``ValueError`` for any malformed
    or tampered keyword-filtered graveyard return program so runtime admission
    fails closed before trust promotion.
    """
    if not _program_involves_keyword_gy_return(program):
        return ()

    schema = getattr(program, "target_schema", None)
    effects = getattr(program, "effects", ())
    handlers = getattr(program, "handlers", ())
    cost_schema = getattr(program, "cost_schema", None)
    trigger_limit = getattr(program, "trigger_limit", None)
    coverage = set(getattr(program, "coverage", ()))
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    event_condition = getattr(program, "event_condition", None)

    if (
        cost_schema is not None
        or handlers
        or trigger_limit is not None
        or _DISALLOWED_COVERAGE.intersection(coverage)
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
    ):
        raise ValueError(
            "Keyword-filtered graveyard return requires one closed return instruction "
            "with no extra handlers, costs, limits, or intervening conditions"
        )

    parse_keyword_filtered_gy_return_target_schema(schema)

    if event == COMBAT_DAMAGE_EVENT:
        if active_zone != ACTIVE_ZONE:
            raise ValueError(
                "Source combat damage graveyard return must be active on the battlefield"
            )
        raw_condition = thaw_value(event_condition) if event_condition is not None else None
        if not isinstance(raw_condition, Mapping) or not is_source_combat_damage_player_binding(
            event, FrozenMap(raw_condition)
        ):
            raise ValueError(
                "Combat damage graveyard return requires the exact source combat damage "
                "to a player occurrence"
            )
        return COMBAT_TRIGGER_DEPENDENCIES

    if (event, active_zone) == ("resolve", "stack"):
        return DEPENDENCIES

    raise ValueError(
        "Keyword-filtered graveyard return requires a closed source combat-damage trigger "
        "or stack resolution frame"
    )


def card_matches_keyword_filtered_gy_target(
    host: Any,
    card: Any,
    spec: KeywordFilteredGraveyardReturnSpec,
    *,
    actor: str,
) -> bool:
    """True iff ``card`` is a legal target for ``spec`` in ``actor``'s graveyard.

    Delegates characteristic and keyword checks to ``TargetCharacteristicSnapshot``
    and ``TargetGroup`` so targeting legality has a single canonical owner.
    """
    if not isinstance(spec, KeywordFilteredGraveyardReturnSpec):
        raise ValueError("Expected KeywordFilteredGraveyardReturnSpec")
    if (
        card is None
        or getattr(card, "zone", None) != "graveyard"
        or getattr(card, "owner", None) != actor
        or not getattr(card, "is_card_object", False)
        or getattr(card, "is_token", False)
    ):
        return False
    data = host._effective_card_data(card)
    snapshot = TargetCharacteristicSnapshot.from_effective_data(data)
    return snapshot.matches(spec.target_group)


__all__ = [
    "ACTIVE_ZONE",
    "COMBAT_DAMAGE_EVENT",
    "COMBAT_DAMAGE_PLAYER_CONDITION",
    "COMBAT_DAMAGE_VARIANT",
    "COMBAT_TRIGGER_DEPENDENCIES",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "KeywordFilteredGraveyardReturnSpec",
    "OPERATION",
    "SUPPORTED_CARD_TYPE_PHRASES",
    "SUPPORTED_GRAVEYARD_KEYWORDS",
    "TEMPLATE",
    "card_matches_keyword_filtered_gy_target",
    "is_keyword_filtered_gy_return_schema",
    "keyword_filtered_gy_return_effect",
    "keyword_filtered_gy_return_node_capabilities",
    "keyword_filtered_gy_return_runtime_dependencies",
    "keyword_filtered_gy_return_target_schema",
    "parse_keyword_filtered_gy_return_target_schema",
]
