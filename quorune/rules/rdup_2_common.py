"""Shared helpers for rules_near_dup_clusters slice R-dup-2."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
import re
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


EFFECT_META_KEYS = ("_runtime_source", "reason", "_replacement_selections")
_LEADING_ABILITY_WORD_RE = re.compile(r"^[A-Z][A-Za-z' ]{0,40} [—-] ")


def normalize_clause(text: str, *, strip_prefix: bool = False) -> str:
    """Collapse whitespace, normalize smart apostrophes, and optionally strip an ability word prefix."""
    normalized = " ".join(text.replace("’", "'").split())
    if strip_prefix:
        normalized = _LEADING_ABILITY_WORD_RE.sub("", normalized)
    return normalized


def clause_matches(text: str, pattern: str, *, strip_prefix: bool = False) -> bool:
    """Return whether normalized ``text`` fully matches ``pattern`` case-insensitively."""
    normalized = normalize_clause(text, strip_prefix=strip_prefix)
    return re.fullmatch(pattern, normalized, re.IGNORECASE) is not None


def program_contains_effect(
    program: Any,
    *,
    ops: Collection[str] = (),
    fields: Collection[str] = (),
) -> bool:
    """Return whether any nested effect in ``program`` uses an op in ``ops`` or key in ``fields``."""
    return any(
        (ops and effect.get("op") in ops) or any(field in effect for field in fields)
        for effect in nested_effects((program.effects, program.handlers))
    )


def clean_effect(effect: Mapping) -> dict:
    """Return a shallow copy of an effect mapping with runtime metadata keys removed."""
    return {k: v for k, v in effect.items() if k not in EFFECT_META_KEYS}


def validate_trigger_program(
    program: Any,
    *,
    event: str,
    event_condition: Mapping,
    expected_effects: Sequence[Mapping],
    dependencies: tuple[str, ...],
    error: str,
    check_schema_version_index: int | None = None,
) -> tuple[str, ...]:
    """Validate a standard untargeted, costless battlefield trigger program shape."""
    if (
        (program.event, program.active_zone) != (event, "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(event_condition)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != len(expected_effects)
        or any(
            thaw_value(FrozenMap(actual)) != expected
            for actual, expected in zip(program.effects, expected_effects)
        )
        or (
            check_schema_version_index is not None
            and type(program.effects[check_schema_version_index].get("schema_version")) is not int
        )
    ):
        raise ValueError(error)
    return dependencies


def validate_op_trigger_program(
    program: Any,
    *,
    ops: Collection[str],
    fields: Collection[str],
    event: str,
    event_condition: Mapping,
    expected_effects: Sequence[Mapping],
    dependencies: tuple[str, ...],
    error: str,
    check_schema_version_index: int = 0,
) -> tuple[str, ...]:
    """Validate an op/field-matched untargeted battlefield trigger program with schema version check."""
    if not program_contains_effect(program, ops=ops, fields=fields):
        return ()
    return validate_trigger_program(
        program,
        event=event,
        event_condition=event_condition,
        expected_effects=expected_effects,
        dependencies=dependencies,
        error=error,
        check_schema_version_index=check_schema_version_index,
    )


def validate_field_trigger_program(
    program: Any,
    *,
    field: str,
    event: str,
    event_condition: Mapping,
    expected_effects: Sequence[Mapping],
    dependencies: tuple[str, ...],
    error: str,
) -> tuple[str, ...]:
    """Validate a marker-field-matched ``trigger:``-prefixed battlefield trigger program."""
    if not program_contains_effect(program, fields=(field,)):
        return ()
    if not isinstance(program.ability_id, str) or not program.ability_id.startswith("trigger:"):
        raise ValueError(error)
    return validate_trigger_program(
        program,
        event=event,
        event_condition=event_condition,
        expected_effects=expected_effects,
        dependencies=dependencies,
        error=error,
    )


def validate_resolving_trigger(
    host: Any,
    effect: Mapping,
    *,
    actor: str,
    event: str,
    program_dependencies: Callable[[Any], tuple[str, ...]],
    dependencies: tuple[str, ...],
    error: str,
    step: str | None = None,
    missing_item_error: str | None = None,
    reflexive_error: str | None = None,
) -> Any:
    """Validate that ``effect`` comes from a trusted, currently resolving trigger on the stack."""
    from .scope_store_common import resolving_stack_item

    source_meta, item = resolving_stack_item(host, effect)
    if item is None:
        raise ValueError(missing_item_error or error)
    if reflexive_error is not None and item.context.get("event") == "trigger.reflexive":
        if (
            item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor
            or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or not item.context.get("reflexive_parent")
        ):
            raise ValueError(reflexive_error)
        return item
    program = host.semantics.get(item.semantic_key)
    if (
        item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.controller != actor
        or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
        or item.context.get("event") != event
        or (step is not None and item.context.get("step") != step)
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not program_dependencies(program)
        or not set(dependencies).issubset(program.capability_dependencies)
    ):
        raise ValueError(error)
    return item


def shuffle_and_clear_knowledge(
    owner_transitions: Any,
    cards_by_id: Mapping[str, Any],
    pile: list[str],
    seed_key: str,
) -> None:
    """Shuffle ``pile`` deterministically and clear ``known_to``/``revealed_to`` on its cards."""
    owner_transitions._shuffle_private_pile(pile, seed_key)
    for oid in pile:
        card = cards_by_id.get(oid)
        if card is not None:
            card.known_to = []
            card.revealed_to = []


def move_rest_to_library_bottom(
    owner_transitions: Any,
    cards_by_id: Mapping[str, Any],
    library: list[str],
    rest: list[str],
    seed_key: str,
) -> None:
    """Shuffle ``rest``, clear its visibility metadata, and place it on the bottom of ``library``."""
    shuffle_and_clear_knowledge(owner_transitions, cards_by_id, rest, seed_key)
    rest_set = set(rest)
    remaining = [oid for oid in library if oid not in rest_set]
    library[:] = [*rest, *remaining]


def effective_card_name(host: Any, card: Any) -> str:
    """Return a card's effective name from ``host._effective_card_data``, falling back to ``card.name``."""
    if hasattr(host, "_effective_card_data"):
        data = host._effective_card_data(card)
        if isinstance(data, Mapping):
            name = str(data.get("name") or "")
            if name:
                return name
    return str(getattr(card, "name", "") or "")


def effective_type_line(host: Any, card: Any) -> str:
    """Return a card's effective type line from ``host._effective_card_data``, falling back to ``card.type_line``."""
    if hasattr(host, "_effective_card_data"):
        data = host._effective_card_data(card)
        if isinstance(data, Mapping):
            return str(data.get("type_line") or "")
    return str(getattr(card, "type_line", "") or "")


def split_host_type_parts(host: Any, type_line: str) -> tuple[set[str], set[str], set[str]]:
    """Split ``type_line`` via ``host._type_parts`` when available, else syntactically on em-dash."""
    if hasattr(host, "_type_parts"):
        types, subtypes, supertypes = host._type_parts(type_line)
        return (
            {str(t).casefold() for t in types},
            {str(s).casefold() for s in subtypes},
            {str(u).casefold() for u in supertypes},
        )
    parts = type_line.replace("\u2014", "—").split("—", 1)
    left = {tok.casefold() for tok in parts[0].split()}
    right = {tok.casefold() for tok in parts[1].split()} if len(parts) > 1 else set()
    return (left, right, set())


def active_named_battlefield_sources(host: Any, seat: str, card_name: str) -> list[Any]:
    """Return active (battlefield, phased-in) permanents named ``card_name`` controlled by ``seat``."""
    sources: list[Any] = []
    cards = getattr(getattr(host, "state", None), "cards", {})
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if getattr(card, "controller", None) != seat:
            continue
        if effective_card_name(host, card) == card_name:
            sources.append(card)
    return sources


def validate_effect_operation_and_actor(
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    expected_operation: str,
    operation_error: str,
    controller_error: str,
) -> None:
    """Validate that an effect handler received its expected operation and matching actor controller."""
    if operation != expected_operation:
        raise GameRuleError(operation_error)
    declared_controller = effect.get("controller")
    if declared_controller is not None and declared_controller != actor:
        raise GameRuleError(controller_error)
