"""Neutral rule owner for multicolored-cast scry with an all-colors token bonus.

CR 105.2b, 111.1, 601.2i, 603.2, 608.2g, 608.2h, 701.22:
"Whenever you cast a multicolored spell, scry <N>. If that spell was all colors,
create <count> <P/T> <colors> <subtypes> creature token(s) [with <keywords>]."

Note on color snapshot & ``all_colors_definitions`` reuse:
All-colors characteristic-defining abilities (``AllColorsCharacteristicDefinitionSpec``
detected via ``characteristic_evaluation._has_all_colors_definition``) are evaluated
in Layer 5 by ``host._effective_card_data(card)`` when ``SpellCastEvent.colors`` is
captured at CR 601.2i cast commit time. Because CR 608.2h checks whether the spell
*was* all colors, this owner strictly reads the immutable ``SpellCastEvent`` color
snapshot rather than re-evaluating live characteristics or static fragments at
resolution time.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..all_colors import ALL_COLORS
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key
from .mechanic_capability_dependencies import MECHANIC_CAPABILITY_DEPENDENCIES
from .spell_cast_events import (
    CASTER_X_COST_SPELL_NUMBER_FIELD,
    NO_COLORED_MANA_SPENT_FIELD,
    SpellCastEvent,
    _CAST_BASE_KEYS,
    _CAST_VERSION_KEYS,
)
from ..paired_kicker import (
    PAIRED_KICKER_PAID_FIELD,
    PAID_PAIRED_KICKER_LINKS,
    PAID_PAIRED_KICKER_PRICES,
)
from ..spell_mana_counts import TREASURE_MANA_SPENT_FIELD

_FLATTENED_CAST_EVENT_KEYS = frozenset(
    {
        *_CAST_BASE_KEYS,
        *(key for _ver, keys in _CAST_VERSION_KEYS for key in keys),
        "physical_card",
        "kicker_fingerprint",
        PAIRED_KICKER_PAID_FIELD,
        PAID_PAIRED_KICKER_PRICES,
        PAID_PAIRED_KICKER_LINKS,
        NO_COLORED_MANA_SPENT_FIELD,
        CASTER_X_COST_SPELL_NUMBER_FIELD,
        TREASURE_MANA_SPENT_FIELD,
    }
)


def _extract_cast_event(context: Mapping[str, Any]) -> SpellCastEvent:
    """Validate the immutable CR 601.2i SpellCastEvent from nested or flattened trigger context."""
    nested = context.get("event_context")
    if nested is not None:
        return SpellCastEvent.from_context(nested)
    projected = {
        key: context[key]
        for key in _FLATTENED_CAST_EVENT_KEYS
        if key in context
    }
    return SpellCastEvent.from_context(projected)


FIELD = "cast_spell_all_colors_bonus_version"
VERSION = 1
CAPABILITY = "trigger.spell_cast.multicolored_scry_all_colors_token"
MECHANIC = "cast-spell-all-colors-token-bonus"
TEMPLATE = "multicolored-cast-scry-all-colors-token-v1"

BASE_DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    "trigger.event.normalized_spell_cast",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "library.scry.fixed_controller",
    "token.creation.fixed_definition",
)

_ALL_COLORS_SET = frozenset(ALL_COLORS)
_ALLOWED_SCRY_KEYS = frozenset({"op", "player", "count"})
_ALLOWED_TOKEN_KEYS = frozenset({"op", "controller", "name", "quantity", "characteristics"})
_ALLOWED_CHARACTERISTIC_KEYS = frozenset({
    "type_line",
    "literal_token_name_version",
    "colors",
    "power",
    "toughness",
    "keywords",
})
_ALLOWED_TRIGGER_KINDS = frozenset({"triggered_ability", "triggered_ability_copy"})


def multicolored_cast_event_condition() -> dict[str, Any]:
    """Return the canonical CR 105.2b/601.2i condition for a controlled multicolored cast."""
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "colors", "op": "count_gte", "value": 2},
        ]
    }


def has_all_colors_snapshot(colors: Any) -> bool:
    """Return True iff ``colors`` contains exactly all five WUBRG colors."""
    if isinstance(colors, (str, bytes)) or not isinstance(colors, Iterable):
        raise ValueError("Spell color snapshot must be a non-string iterable of color symbols")
    normalized: set[str] = set()
    for value in colors:
        if type(value) is not str:
            raise ValueError("Spell color snapshot entries must be strings")
        symbol = value.strip().upper()
        if symbol not in _ALL_COLORS_SET:
            raise ValueError(f"Invalid spell color symbol: {value!r}")
        normalized.add(symbol)
    return frozenset(normalized) == _ALL_COLORS_SET


def scry_effect(count: int) -> dict[str, Any]:
    """Build the canonical fixed-controller Scry instruction."""
    if type(count) is not int or count <= 0:
        raise ValueError("Scry count must be a positive integer")
    return {"op": "scry", "player": "$controller", "count": count}


def _validate_scry_effect(effect: Any) -> int:
    if not isinstance(effect, Mapping):
        raise ValueError("First effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_SCRY_KEYS
        or raw.get("op") != "scry"
        or raw.get("player") != "$controller"
        or type(raw.get("count")) is not int
        or raw["count"] <= 0
    ):
        raise ValueError("First effect must be a positive fixed-controller scry instruction")
    return raw["count"]


def _keyword_capabilities_for_name(keyword: str) -> tuple[str, ...]:
    lower = keyword.strip().casefold()
    if not lower:
        raise ValueError("Token keyword must be a nonempty string")
    caps = MECHANIC_CAPABILITY_DEPENDENCIES.get(lower)
    if caps is None:
        caps = MECHANIC_CAPABILITY_DEPENDENCIES.get(lower.replace(" ", "-"))
    if caps is None:
        raise ValueError(f"Unsupported token keyword without canonical capability mapping: {keyword!r}")
    return caps


def _validate_base_token_effect(effect: Mapping[str, Any]) -> tuple[dict[str, Any], tuple[str, ...]]:
    if (
        set(effect) != _ALLOWED_TOKEN_KEYS
        or effect.get("op") != "create_token"
        or effect.get("controller") != "$controller"
        or type(effect.get("name")) is not str
        or not effect["name"].strip()
        or type(effect.get("quantity")) is not int
        or effect["quantity"] <= 0
    ):
        raise ValueError("Token bonus must be a closed fixed creature token creation instruction")
    chars = effect.get("characteristics")
    if not isinstance(chars, Mapping) or not set(chars).issubset(_ALLOWED_CHARACTERISTIC_KEYS):
        raise ValueError("Token bonus characteristics must use the closed creature token schema")
    type_line = chars.get("type_line")
    if type(type_line) is not str or "Creature" not in type_line.split():
        raise ValueError("Token bonus must create a creature token")
    power = chars.get("power")
    toughness = chars.get("toughness")
    if (
        type(power) is not str
        or not power.isdigit()
        or type(toughness) is not str
        or not toughness.isdigit()
    ):
        raise ValueError("Token bonus requires fixed nonnegative integer power and toughness strings")
    colors = chars.get("colors")
    if not isinstance(colors, (list, tuple)) or any(
        type(c) is not str or c not in _ALL_COLORS_SET for c in colors
    ):
        raise ValueError("Token bonus requires canonical WUBRG color symbols")
    if len(set(colors)) != len(colors):
        raise ValueError("Token bonus colors must be distinct")
    literal_ver = chars.get("literal_token_name_version")
    if literal_ver is not None and (type(literal_ver) is not int or literal_ver != 1):
        raise ValueError("Token bonus literal_token_name_version must be integer 1")
    keywords = chars.get("keywords", ())
    if not isinstance(keywords, (list, tuple)) or any(type(k) is not str for k in keywords):
        raise ValueError("Token bonus keywords must be a list of strings")
    keyword_caps: list[str] = []
    seen_keywords: set[str] = set()
    for kw in keywords:
        norm = kw.strip().casefold()
        if norm in seen_keywords:
            raise ValueError(f"Duplicate token keyword: {kw!r}")
        seen_keywords.add(norm)
        keyword_caps.extend(_keyword_capabilities_for_name(kw))
    return dict(effect), tuple(dict.fromkeys(keyword_caps))


def token_bonus_effect(token_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Attach the closed all-colors bonus marker to a validated fixed creature token effect."""
    raw = thaw_value(token_effect)
    if not isinstance(raw, Mapping):
        raise ValueError("Token bonus effect must be a mapping")
    validated, _ = _validate_base_token_effect(raw)
    return {**validated, FIELD: VERSION}


def _validate_marked_token_effect(effect: Any) -> tuple[dict[str, Any], tuple[str, ...]]:
    if not isinstance(effect, Mapping):
        raise ValueError("Second effect must be a mapping")
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or type(raw.get(FIELD)) is not int or raw[FIELD] != VERSION:
        raise ValueError("Token bonus effect requires its exact integer schema marker")
    base = {k: v for k, v in raw.items() if k != FIELD}
    validated, keyword_caps = _validate_base_token_effect(base)
    return validated, keyword_caps


def cast_spell_all_colors_bonus_node_capabilities(
    effects: Any,
    target_schema: Any = None,
    *,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return required capability IDs when ``effects``/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 2:
        return ()
    if event_condition is not None and (
        not isinstance(event_condition, Mapping)
        or FrozenMap(thaw_value(event_condition)) != FrozenMap(multicolored_cast_event_condition())
    ):
        return ()
    try:
        _validate_scry_effect(effects[0])
        _, keyword_caps = _validate_marked_token_effect(effects[1])
    except (TypeError, ValueError, KeyError):
        return ()
    return tuple(sorted({*BASE_DEPENDENCIES, *keyword_caps}))


def cast_spell_all_colors_bonus_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    present = CAPABILITY in deps or contains_nested_key((effects, handlers), FIELD)
    if not present:
        return ()
    if (
        (getattr(program, "event", None), getattr(program, "active_zone", None)) != ("spell.cast", "battlefield")
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in (getattr(program, "coverage", ()) or ())
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or handlers
        or FrozenMap(thaw_value(getattr(program, "event_condition", None) or {}))
        != FrozenMap(multicolored_cast_event_condition())
        or not isinstance(effects, (list, tuple))
        or len(effects) != 2
    ):
        raise ValueError("Multicolored-cast all-colors bonus requires its exact untargeted cast trigger shape")
    _validate_scry_effect(effects[0])
    _, keyword_caps = _validate_marked_token_effect(effects[1])
    return tuple(sorted({*BASE_DEPENDENCIES, *keyword_caps}))


def bind_cast_spell_all_colors_token(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Resolve the conditional token creation instruction from the cast-event snapshot.

    Returns ``None`` (skip instruction cleanly) when the cast spell was multicolored
    but did not have all five colors at CR 601.2i cast time. Raises ``ValueError``
    if the resolving frame, trusted program, or cast-event snapshot fails validation.
    """
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    controller = item.context.get("controller")
    if (
        item.kind not in _ALLOWED_TRIGGER_KINDS
        or item.targets
        or item.context.get("event") != "spell.cast"
        or item.context.get("currently_resolving") is not True
        or type(controller) is not str
        or controller not in host.state.players
        or controller != item.controller
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not cast_spell_all_colors_bonus_runtime_dependencies(program)
    ):
        raise ValueError("All-colors cast bonus lost its trusted resolving trigger frame")
    raw = thaw_value(raw_effect)
    if (
        not isinstance(raw, Mapping)
        or FrozenMap(raw) != FrozenMap(thaw_value(program.effects[1]))
    ):
        raise ValueError("All-colors cast bonus instruction does not match its trusted program")
    base_token, _ = _validate_marked_token_effect(raw)
    cast_event = _extract_cast_event(item.context)
    if (
        cast_event.schema_version < 2
        or cast_event.stack_ref != item.context.get("stack")
        or cast_event.object_id != item.context.get("object_id")
        or cast_event.logical_object_id != item.context.get("logical_object_id")
        or cast_event.card_ref != item.context.get("card")
        or cast_event.controller != controller
    ):
        raise ValueError("All-colors cast bonus lost its original cast-event identity")
    context_colors = item.context.get("colors")
    if not isinstance(context_colors, (list, tuple)) or tuple(context_colors) != cast_event.colors:
        raise ValueError("All-colors cast bonus trigger colors disagree with cast-event snapshot")
    if len(cast_event.colors) < 2:
        raise ValueError("All-colors cast bonus requires a spell that was multicolored when cast")
    if not has_all_colors_snapshot(cast_event.colors):
        return None
    return {**base_token, "controller": controller}


__all__ = [
    "BASE_DEPENDENCIES",
    "CAPABILITY",
    "FIELD",
    "MECHANIC",
    "TEMPLATE",
    "VERSION",
    "bind_cast_spell_all_colors_token",
    "cast_spell_all_colors_bonus_node_capabilities",
    "cast_spell_all_colors_bonus_runtime_dependencies",
    "has_all_colors_snapshot",
    "multicolored_cast_event_condition",
    "scry_effect",
    "token_bonus_effect",
]
