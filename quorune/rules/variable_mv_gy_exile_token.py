"""Neutral runtime and capability owner for announced-X graveyard exile + token with X counters.

CR 111.3, 115.1a, 122.1, 122.6, 400.7, 602.2, 602.5d, 608.2b, 608.2c, 614.1a, 704.5f:
"{X}, {T}: Exile target creature card with mana value X from a graveyard.
Create a <P>/<T> <colors> <subtypes> creature token. Put X +1/+1 counters on it.
Activate only as a sorcery."

Reuses canonical owners:
- ``quorune.public_zone_moves.exile_public_graveyard_card_transition`` for exile & destination replacement
- ``host.create_token`` for token creation & token replacement
- ``quorune.counter_placement.place_counters`` for counter placement & counter replacement
- ``quorune.cast_timing.ActionWindow`` for sorcery-speed timing
- ``quorune.created_token_counter_model.validate_single_created_token`` for token definition validation
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..activation_x import ANNOUNCED_ACTIVATION_X_CAPABILITY
from ..cast_timing import ActionWindow
from ..counter_placement import CounterPlacementRequest, CounterPlacementResult, place_counters
from ..created_token_counter_model import (
    CREATED_TOKEN_COUNTER_CAPABILITY,
    validate_single_created_token,
)
from ..errors import GameRuleError
from ..public_zone_moves import PublicZoneMoveError, exile_public_graveyard_card_transition
from ..query_effect_amount_model import CastXAmountSpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import mana_cost_to_vector
from .graveyard_card_targets import PublicGraveyardCardTargetKind, PublicGraveyardCardTargetSpec


TEMPLATE = "variable-mv-gy-exile-token-v1"
OPERATION = "exile_mv_x_gy_creature_create_token_with_x_counters"
CAPABILITY = "activated.sorcery.exile_mv_x_gy_creature_create_token_with_x_counters"
MECHANIC = "variable-mv-gy-exile-token"

SUPPORTED_OWNER_RELATIONS = frozenset({"any", "you", "opponent"})
SUPPORTED_COUNTER_KIND = "+1/+1"
MANA_VALUE_LIMIT_FIELD = "announced_mana_value_limit"
MANA_VALUE_EQUAL_X_PREDICATE: dict[str, Any] = {
    "schema_version": 1,
    "parameter": "x",
    "comparison": "equal",
    "scope": "public_graveyard_creature",
}

DEPENDENCIES = (
    CAPABILITY,
    ANNOUNCED_ACTIVATION_X_CAPABILITY,
    "quantity_expression.declared_effect_amount",
    "card.exile.public_graveyard",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
    "variant.commander.zone_return",
    "token.creation.fixed_definition",
    "token.creation.quantity_replacement",
    CREATED_TOKEN_COUNTER_CAPABILITY,
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
)

_ALLOWED_EFFECT_KEYS = frozenset(
    {"op", "schema_version", "card", "controller", "source", "token", "token_mechanics", "counter", "amount"}
)
_ALLOWED_TARGET_KEYS = frozenset(
    {"zones", "categories", "owner_relation", "types_any", "count", MANA_VALUE_LIMIT_FIELD}
)
_FORBIDDEN_COST_FLAGS = (
    "untap_source",
    "discard_source",
    "sacrifice_source",
    "exile_source",
    "life_payment",
    "energy_payment",
    "random_discard_payment",
    "loyalty_delta",
    "source_counter_removal_cost",
    "choices",
    "complex_symbols",
    "uncompiled_costs",
    "public_activation",
    "announced_x_minimum",
    "mana_cost_options",
)


@dataclass(frozen=True, slots=True)
class VariableMvGyExileTokenResult:
    """Committed outcome of resolving one variable-MV graveyard exile + token + counters ability."""

    target_ref: str | None
    object_id: str | None
    previous_logical_object_id: str | None
    new_logical_object_id: str | None
    exile_destination: str | None
    exiled: bool
    announced_x: int
    created_token_refs: tuple[str, ...]
    counters_requested: int
    counters_placed: int
    counter_placements: tuple[CounterPlacementResult, ...]
    fizzled: bool
    fizzle_reason: str | None


def _validate_owner_relation(owner_relation: Any) -> str:
    if type(owner_relation) is not str or owner_relation not in SUPPORTED_OWNER_RELATIONS:
        raise ValueError(f"Unsupported owner_relation: {owner_relation!r}")
    return owner_relation


def _validate_nonnegative_int(value: Any, *, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a nonnegative integer")
    return value


def _validate_token_creature_effect(effect: Mapping[str, Any]) -> tuple[str, ...]:
    token_capabilities = validate_single_created_token(effect)
    token = effect["token"]
    characteristics = token.get("characteristics")
    if not isinstance(characteristics, Mapping):
        raise ValueError("Token definition requires characteristics")
    type_line = str(characteristics.get("type_line") or "").split(" — ", 1)[0]
    if "Creature" not in type_line.split():
        raise ValueError("Token instruction must create a creature token")
    return token_capabilities


def variable_mv_gy_exile_target_schema(*, owner_relation: str = "any") -> dict[str, Any]:
    """Return the unbound target schema for a graveyard creature card with mana value X."""
    relation = _validate_owner_relation(owner_relation)
    return {
        **PublicGraveyardCardTargetSpec(
            PublicGraveyardCardTargetKind.CREATURE_CARD,
            owner_relation=relation,
        ).to_target_schema(),
        MANA_VALUE_LIMIT_FIELD: dict(MANA_VALUE_EQUAL_X_PREDICATE),
    }


def bound_variable_mv_gy_exile_target_schema(
    announced_x: int,
    *,
    owner_relation: str = "any",
) -> dict[str, Any]:
    """Return the target schema with ``announced_x`` bound as an exact mana-value equality."""
    value = _validate_nonnegative_int(announced_x, field="announced_x")
    relation = _validate_owner_relation(owner_relation)
    return {
        **PublicGraveyardCardTargetSpec(
            PublicGraveyardCardTargetKind.CREATURE_CARD,
            owner_relation=relation,
        ).to_target_schema(),
        "mana_value": value,
    }


def variable_mv_gy_exile_token_effect(
    *,
    token_effect: Mapping[str, Any],
    token_mechanics: Sequence[str] = ("cr-111-tokens",),
    counter: str = SUPPORTED_COUNTER_KIND,
) -> dict[str, Any]:
    """Return the closed effect descriptor for exiling a MV-X creature card and creating a token."""
    if type(counter) is not str or counter != SUPPORTED_COUNTER_KIND:
        raise ValueError(f"Unsupported counter kind: {counter!r}")
    if (
        isinstance(token_mechanics, (str, bytes))
        or not isinstance(token_mechanics, Sequence)
        or any(type(m) is not str or not m for m in token_mechanics)
    ):
        raise ValueError("token_mechanics must be a sequence of nonempty strings")
    effect: dict[str, Any] = {
        "op": OPERATION,
        "schema_version": 1,
        "card": "$target.0",
        "controller": "$controller",
        "source": "$source",
        "token": thaw_value(token_effect),
        "token_mechanics": list(token_mechanics),
        "counter": counter,
        "amount": CastXAmountSpec().to_dict(),
    }
    validate_effect(effect)
    return effect


def validate_effect(effect: Any) -> dict[str, Any]:
    """Strictly validate the closed effect descriptor shape and token definition."""
    if not isinstance(effect, Mapping):
        raise ValueError("Variable-MV graveyard exile token effect must be a mapping")
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_EFFECT_KEYS:
        raise ValueError("Variable-MV graveyard exile token effect fields are closed")
    if raw["op"] != OPERATION:
        raise ValueError("Unexpected effect operation")
    if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
        raise ValueError("Unsupported variable-MV graveyard exile token schema version")
    if raw["card"] != "$target.0" or raw["controller"] != "$controller" or raw["source"] != "$source":
        raise ValueError("Effect target, controller, and source bindings are closed")
    if raw["counter"] != SUPPORTED_COUNTER_KIND:
        raise ValueError("Counter kind must be +1/+1")
    if raw["amount"] != CastXAmountSpec().to_dict():
        raise ValueError("Counter amount must bind directly to announced X")
    _validate_token_creature_effect(raw)
    return dict(raw)


def validate_target_schema(target_schema: Any) -> str:
    """Strictly validate the unbound target schema and return its ``owner_relation``."""
    if not isinstance(target_schema, Mapping):
        raise ValueError("Target schema must be a mapping")
    raw = thaw_value(target_schema)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_TARGET_KEYS:
        raise ValueError("Variable-MV graveyard exile target schema fields are closed")
    relation = _validate_owner_relation(raw.get("owner_relation"))
    expected = variable_mv_gy_exile_target_schema(owner_relation=relation)
    if type(raw.get("count")) is not int or raw != expected:
        raise ValueError("Variable-MV graveyard exile target schema does not match closed contract")
    return relation


def _is_matching_effect(value: Any) -> bool:
    return isinstance(value, Mapping) and value.get("op") == OPERATION


def _contains_operation(value: Any) -> bool:
    if isinstance(value, Mapping):
        return _is_matching_effect(value) or any(_contains_operation(child) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_operation(child) for child in value)
    return False


def has_variable_mv_gy_exile_token_program(program: Any) -> bool:
    """Return True if ``program`` declares this mechanic's effect operation."""
    effects = getattr(program, "effects", ()) or ()
    return len(effects) == 1 and _is_matching_effect(effects[0])


def variable_mv_gy_exile_token_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    **kwargs: Any,
) -> tuple[str, ...]:
    """Return required capability dependencies when ``effects`` and ``target_schema`` match exactly."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1 or not _is_matching_effect(effects[0]):
        return ()
    try:
        validate_effect(effects[0])
        validate_target_schema(target_schema)
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def variable_mv_gy_exile_token_payload_dependencies(value: Any) -> tuple[str, ...]:
    """Return required capabilities for a payload mapping carrying this operation."""
    if not _is_matching_effect(value):
        return ()
    validate_effect(value)
    return DEPENDENCIES


def _validate_cost_schema(cost_schema: Any) -> None:
    if not isinstance(cost_schema, Mapping):
        raise ValueError("Variable-MV graveyard exile token requires an explicit cost schema")
    cost = thaw_value(cost_schema)
    if cost.get("tap_source") is not True:
        raise ValueError("Variable-MV graveyard exile token requires a tap cost")
    symbols = cost.get("announced_x_symbols")
    if type(symbols) is not int or symbols != 1:
        raise ValueError("Variable-MV graveyard exile token requires exactly one announced X symbol")
    if any(cost.get(flag) for flag in _FORBIDDEN_COST_FLAGS):
        raise ValueError("Variable-MV graveyard exile token forbids unsupported additional costs")
    mana = cost.get("mana")
    if not isinstance(mana, Mapping) or any(
        type(amount) is not int or amount < 0 for amount in mana.values()
    ):
        raise ValueError("Activation mana cost must be a mapping of nonnegative integers")
    text = cost.get("text")
    if type(text) is not str or not text.strip():
        raise ValueError("Activation cost text must be a nonempty string")
    expected_mana, complex_symbols = mana_cost_to_vector(text)
    if (
        complex_symbols.count("X") != 1
        or complex_symbols.count("T") != 1
        or any(symbol not in {"X", "T"} for symbol in complex_symbols)
    ):
        raise ValueError("Activation cost text must contain exactly one {X} and one {T} symbol")
    if any(mana.get(key, 0) != expected_mana.get(key, 0) for key in set(mana) | set(expected_mana)):
        raise ValueError("Activation fixed mana vector does not match printed cost text")


def variable_mv_gy_exile_token_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching activation program."""
    deps = tuple(getattr(program, "capability_dependencies", ()) or ())
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    declared = CAPABILITY in deps
    present = _contains_operation((effects, handlers))
    if not present:
        if declared:
            raise ValueError("Capability requires the matching variable-MV graveyard exile token effect")
        return ()
    if _contains_operation(handlers):
        raise ValueError("Variable-MV graveyard exile token effect cannot be nested inside handlers")
    required = variable_mv_gy_exile_token_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
    )
    if (
        not required
        or getattr(program, "event", None) != "activate"
        or getattr(program, "active_zone", None) != "battlefield"
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "event_condition", None) is not None
    ):
        raise ValueError("Variable-MV graveyard exile token requires one battlefield activation")
    _validate_cost_schema(getattr(program, "cost_schema", None))
    if handlers:
        if len(handlers) != 1:
            raise ValueError("Variable-MV graveyard exile token requires exactly one activation catalog entry")
        from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        ability = ActivatedAbilityCatalogHandler().validate(handlers[0])
        if (
            ability.builtin_semantic_key != program.key
            or ability.target_schema != FrozenMap(program.target_schema)
            or ability.zones != ("battlefield",)
            or not ability.sorcery_speed
            or not ability.tap_source
            or ability.announced_x_symbols != 1
            or ability.mana_ability
            or ability.activation_conditions
            or ability.activation_limit is not None
        ):
            raise ValueError("Activation catalog entry does not match sorcery-speed {X}, {T} contract")
    return required


def is_closed_variable_mv_gy_exile_token_program(program: Any) -> bool:
    """Return True iff ``program`` is completely closed and declares every required capability."""
    try:
        required = variable_mv_gy_exile_token_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError, AttributeError):
        return False
    return bool(required) and set(required) <= set(getattr(program, "capability_dependencies", ()))


def _owner_relation_matches(host: Any, card: Any, *, actor: str | None, owner_relation: str) -> bool:
    if owner_relation == "any":
        return True
    if actor is None:
        return True
    if type(actor) is not str or not actor:
        return False
    if owner_relation == "you":
        return card.owner == actor
    if owner_relation == "opponent":
        return card.owner != actor and card.owner in host.active_seats
    return False


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def _card_mana_value(host: Any, card: Any) -> int | None:
    """Return integer nonnegative mana value for ``card``, or None if unavailable/non-integer."""
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        return None
    raw_mv = data.get("mana_value")
    if raw_mv is None:
        raw_mv = data.get("cmc")
    if raw_mv is not None and type(raw_mv) is not bool:
        try:
            mv_float = float(raw_mv)
        except (TypeError, ValueError):
            return None
        if mv_float >= 0 and mv_float.is_integer():
            return int(mv_float)
        return None
    mana_cost = data.get("mana_cost")
    if isinstance(mana_cost, str):
        vector, _complex = mana_cost_to_vector(mana_cost)
        return sum(v for v in vector.values() if isinstance(v, int) and v > 0)
    return None


def target_matches(
    host: Any,
    card: Any,
    *,
    announced_x: int | None = None,
    actor: str | None = None,
    owner_relation: str = "any",
) -> bool:
    """Return True iff ``card`` is a legal graveyard creature card matching ``announced_x``."""
    relation = _validate_owner_relation(owner_relation)
    if announced_x is not None:
        _validate_nonnegative_int(announced_x, field="announced_x")
    if card is None or not getattr(card, "is_card_object", False) or card.zone != "graveyard":
        return False
    if getattr(card, "face_down", False):
        return False
    if not _owner_relation_matches(host, card, actor=actor, owner_relation=relation):
        return False
    if "creature" not in _card_effective_types(host, card):
        return False
    mv = _card_mana_value(host, card)
    if mv is None or mv < 0:
        return False
    if announced_x is not None and mv != announced_x:
        return False
    return True


def eligible_targets(
    host: Any,
    *,
    actor: str,
    announced_x: int | None = None,
    owner_relation: str = "any",
) -> tuple[Any, ...]:
    """Return all currently legal graveyard creature cards in deterministic order."""
    relation = _validate_owner_relation(owner_relation)
    if announced_x is not None:
        _validate_nonnegative_int(announced_x, field="announced_x")
    found = [
        card
        for card in host.state.cards.values()
        if target_matches(
            host,
            card,
            announced_x=announced_x,
            actor=actor,
            owner_relation=relation,
        )
    ]
    found.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(found)


def x_bounds_by_ref(
    host: Any,
    *,
    actor: str,
    owner_relation: str = "any",
) -> dict[str, dict[str, int]]:
    """Return exact ``{ref: {'minimum': mv, 'maximum': mv}}`` bounds for public offering."""
    bounds: dict[str, dict[str, int]] = {}
    for card in eligible_targets(host, actor=actor, announced_x=None, owner_relation=owner_relation):
        mv = _card_mana_value(host, card)
        if mv is not None and mv >= 0:
            bounds[card.ref] = {"minimum": mv, "maximum": mv}
    return bounds


def can_activate_timing(host: Any, seat: str) -> bool:
    """Return True iff ``seat`` may activate a sorcery-speed ability right now (CR 307.1 / 602.5d)."""
    if type(seat) is not str or not seat or seat not in host.active_seats:
        return False
    return ActionWindow.capture(host.state, seat).empty_own_main and host.state.step == "main"


def validate_activation_cost(
    host: Any,
    *,
    seat: str,
    source_card: Any,
    announced_x: Any,
) -> int:
    """Validate sorcery-speed timing, battlefield control, untapped source, and non-negative X."""
    if type(seat) is not str or not seat or seat not in host.active_seats:
        raise GameRuleError("Activation requires an active player")
    if not can_activate_timing(host, seat):
        raise GameRuleError("Sorcery-speed ability can only be activated during your empty main phase")
    if source_card is None or source_card.zone != "battlefield" or getattr(source_card, "phased_out", False):
        raise GameRuleError("Activation source must be on the battlefield")
    if source_card.controller != seat:
        raise GameRuleError("Only the controller of the source may activate this ability")
    if getattr(source_card, "tapped", False):
        raise GameRuleError("Activation source is already tapped")
    try:
        value = _validate_nonnegative_int(announced_x, field="announced_x")
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    return value


def _fizzle(
    target_ref: str | None,
    announced_x: int,
    reason: str,
    *,
    object_id: str | None = None,
    previous_logical_object_id: str | None = None,
) -> VariableMvGyExileTokenResult:
    return VariableMvGyExileTokenResult(
        target_ref=target_ref,
        object_id=object_id,
        previous_logical_object_id=previous_logical_object_id,
        new_logical_object_id=None,
        exile_destination=None,
        exiled=False,
        announced_x=announced_x,
        created_token_refs=(),
        counters_requested=0,
        counters_placed=0,
        counter_placements=(),
        fizzled=True,
        fizzle_reason=reason,
    )


def _validate_mv_gy_exile_inputs(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    announced_x: int,
    owner_relation: str,
    target_ref: str | None,
    target_snapshot: Mapping[str, Any] | None,
    stack_item: Any | None,
    exile_replacement_selections: Sequence[str | Mapping[str, Any]],
    token_replacement_selections: Sequence[str | Mapping[str, Any]],
    counter_replacement_selections: Sequence[str | Mapping[str, Any]],
) -> tuple[dict[str, Any], str, int, str | None, Mapping[str, Any] | None]:
    """Validate resolution arguments and bind stack-item metadata before mutation."""
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Variable-MV graveyard exile requires an active acting player")
    try:
        validated = validate_effect(effect)
        relation = _validate_owner_relation(owner_relation)
        value_x = _validate_nonnegative_int(announced_x, field="announced_x")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    for label, selections in (
        ("exile", exile_replacement_selections),
        ("token", token_replacement_selections),
        ("counter", counter_replacement_selections),
    ):
        if isinstance(selections, (str, bytes)) or not isinstance(selections, Sequence):
            raise GameRuleError(f"{label} replacement selections must be a sequence")
    if stack_item is not None:
        if getattr(stack_item, "controller", None) != actor:
            raise GameRuleError("Acting player does not control the resolving ability")
        item_x = getattr(stack_item, "x_value", None)
        if item_x is not None and (type(item_x) is not int or item_x != value_x):
            raise GameRuleError("Resolving stack item's X value does not match announced_x")
        item_targets = tuple(getattr(stack_item, "targets", ()) or ())
        if target_ref is None and item_targets:
            target_ref = item_targets[0]
        ctx = getattr(stack_item, "context", None) or {}
        override = ctx.get("target_schema_override")
        if override is not None:
            expected_override = bound_variable_mv_gy_exile_target_schema(value_x, owner_relation=relation)
            if thaw_value(override) != expected_override:
                raise GameRuleError("Stack target schema override does not match announced X")
        if target_snapshot is None and target_ref is not None:
            snapshots = ctx.get("target_snapshots") or {}
            if isinstance(snapshots, Mapping):
                target_snapshot = snapshots.get(target_ref)
    return validated, relation, value_x, target_ref, target_snapshot


def _revalidate_mv_gy_target(
    host: Any,
    *,
    actor: str,
    value_x: int,
    relation: str,
    target_ref: str | None,
    target_snapshot: Mapping[str, Any] | None,
) -> tuple[Any | None, VariableMvGyExileTokenResult | None]:
    """Revalidate the targeted graveyard creature card; return ``(card, None)`` or ``(None, fizzle)``."""
    if target_ref is None or type(target_ref) is not str or not target_ref:
        return None, _fizzle(target_ref if isinstance(target_ref, str) else None, value_x, "no_target")

    card = next(
        (
            entry
            for entry in host.state.cards.values()
            if entry.ref == target_ref
            and getattr(entry, "is_card_object", False)
            and entry.zone == "graveyard"
            and not getattr(entry, "face_down", False)
        ),
        None,
    )
    if card is None:
        return None, _fizzle(target_ref, value_x, "left_graveyard")

    prev_logical = card.logical_object_id
    if target_snapshot is not None:
        if not isinstance(target_snapshot, Mapping):
            raise GameRuleError("target_snapshot must be a mapping when provided")
        snap_zcc = target_snapshot.get("zone_change_counter")
        if (
            target_snapshot.get("zone") != "graveyard"
            or target_snapshot.get("object_id") != card.object_id
            or type(snap_zcc) is not int
            or snap_zcc != card.zone_change_counter
        ):
            return None, _fizzle(
                target_ref, value_x, "incarnation_changed",
                object_id=card.object_id, previous_logical_object_id=prev_logical,
            )

    if not _owner_relation_matches(host, card, actor=actor, owner_relation=relation):
        return None, _fizzle(
            target_ref, value_x, "illegal_owner",
            object_id=card.object_id, previous_logical_object_id=prev_logical,
        )
    try:
        card_types = _card_effective_types(host, card)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Could not evaluate targeted graveyard card's effective types") from exc
    if "creature" not in card_types:
        return None, _fizzle(
            target_ref, value_x, "not_creature_card",
            object_id=card.object_id, previous_logical_object_id=prev_logical,
        )
    mv = _card_mana_value(host, card)
    if mv is None or mv != value_x:
        return None, _fizzle(
            target_ref, value_x, "mana_value_mismatch",
            object_id=card.object_id, previous_logical_object_id=prev_logical,
        )
    return card, None


def _place_token_counters(
    host: Any,
    *,
    actor: str,
    created_refs: tuple[str, ...],
    counter_name: str,
    value_x: int,
    source_ref: str | None,
    counter_replacement_selections: Sequence[str | Mapping[str, Any]],
    reason: str,
) -> tuple[tuple[CounterPlacementResult, ...], int]:
    """Place ``value_x`` counters on each created battlefield token (no-op when X == 0)."""
    if value_x <= 0 or not created_refs:
        return (), 0
    requests: list[CounterPlacementRequest] = []
    for token_ref in created_refs:
        token_card = host.state.cards.get(token_ref)
        if token_card is None:
            token_card = next(
                (
                    entry
                    for entry in host.state.cards.values()
                    if entry.ref == token_ref and entry.zone == "battlefield"
                ),
                None,
            )
        if token_card is None or token_card.zone != "battlefield":
            continue
        requests.append(
            CounterPlacementRequest(
                subject_kind="permanent",
                subject_id=token_card.object_id,
                counter_name=counter_name,
                amount=value_x,
                placing_player=actor,
                source_ref=source_ref,
                effect_generated=True,
            )
        )
    if not requests:
        return (), 0
    placements = place_counters(
        host,
        tuple(requests),
        selections=tuple(counter_replacement_selections),
        reason=reason,
        log=True,
    )
    return placements, sum(result.placed for result in placements)


def resolve_variable_mv_gy_exile_token(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    announced_x: int,
    target_ref: str | None = None,
    target_snapshot: Mapping[str, Any] | None = None,
    owner_relation: str = "any",
    source_ref: str | None = None,
    stack_item: Any | None = None,
    reason: str = OPERATION,
    exile_replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    token_replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    counter_replacement_selections: Sequence[str | Mapping[str, Any]] = (),
) -> VariableMvGyExileTokenResult:
    """Revalidate target, exile it (CR 608.2c), create the token, and place X +1/+1 counters.

    Fails closed before mutation on invalid inputs, fizzles cleanly on illegal target
    (CR 608.2b), still creates the token and places X counters if exile is redirected,
    and emits no counter-placement event when ``announced_x == 0`` (CR 122.6 / 614.1a).
    """
    validated, relation, value_x, resolved_target_ref, resolved_snapshot = (
        _validate_mv_gy_exile_inputs(
            host,
            effect,
            actor=actor,
            announced_x=announced_x,
            owner_relation=owner_relation,
            target_ref=target_ref,
            target_snapshot=target_snapshot,
            stack_item=stack_item,
            exile_replacement_selections=exile_replacement_selections,
            token_replacement_selections=token_replacement_selections,
            counter_replacement_selections=counter_replacement_selections,
        )
    )
    card, fizzle_result = _revalidate_mv_gy_target(
        host,
        actor=actor,
        value_x=value_x,
        relation=relation,
        target_ref=resolved_target_ref,
        target_snapshot=resolved_snapshot,
    )
    if fizzle_result is not None:
        return fizzle_result
    assert card is not None and resolved_target_ref is not None
    prev_logical = card.logical_object_id

    try:
        receipt = exile_public_graveyard_card_transition(
            host,
            resolved_target_ref,
            actor=actor,
            reason=reason,
            replacement_selections=tuple(exile_replacement_selections),
        )
    except PublicZoneMoveError as exc:
        raise GameRuleError(str(exc)) from exc
    exiled = receipt.actual_destination == "exile" and receipt.logical_object_id != prev_logical

    token_spec = validated["token"]
    created_refs = tuple(
        host.create_token(
            actor,
            name=token_spec["name"],
            quantity=token_spec["quantity"],
            tapped=bool(token_spec.get("tapped", False)),
            characteristics=token_spec["characteristics"],
            reason=reason,
            replacement_selections=tuple(token_replacement_selections),
        )
    )
    placements, counters_placed = _place_token_counters(
        host,
        actor=actor,
        created_refs=created_refs,
        counter_name=validated["counter"],
        value_x=value_x,
        source_ref=source_ref,
        counter_replacement_selections=counter_replacement_selections,
        reason=reason,
    )

    return VariableMvGyExileTokenResult(
        target_ref=resolved_target_ref,
        object_id=receipt.object_id,
        previous_logical_object_id=prev_logical,
        new_logical_object_id=receipt.logical_object_id,
        exile_destination=receipt.actual_destination,
        exiled=exiled,
        announced_x=value_x,
        created_token_refs=created_refs,
        counters_requested=value_x * len(created_refs),
        counters_placed=counters_placed,
        counter_placements=placements,
        fizzled=False,
        fizzle_reason=None,
    )


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "MANA_VALUE_EQUAL_X_PREDICATE",
    "MANA_VALUE_LIMIT_FIELD",
    "MECHANIC",
    "OPERATION",
    "SUPPORTED_COUNTER_KIND",
    "SUPPORTED_OWNER_RELATIONS",
    "TEMPLATE",
    "VariableMvGyExileTokenResult",
    "bound_variable_mv_gy_exile_target_schema",
    "can_activate_timing",
    "eligible_targets",
    "has_variable_mv_gy_exile_token_program",
    "is_closed_variable_mv_gy_exile_token_program",
    "resolve_variable_mv_gy_exile_token",
    "target_matches",
    "validate_activation_cost",
    "validate_effect",
    "validate_target_schema",
    "variable_mv_gy_exile_target_schema",
    "variable_mv_gy_exile_token_effect",
    "variable_mv_gy_exile_token_node_capabilities",
    "variable_mv_gy_exile_token_payload_dependencies",
    "variable_mv_gy_exile_token_runtime_dependencies",
    "x_bounds_by_ref",
]
