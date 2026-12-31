"""Neutral owner for casting a spell with Suspend from hand paying its suspend cost.

CR 118.9, 601.2, 602.2, 702.62a:
``{T}: You may cast a spell with suspend from your hand. If you do, pay its
suspend cost rather than its mana cost. Activate only as a sorcery.``

Reuses strictly existing trusted capabilities (zero new capabilities):
- ``casting.alternative_cost.fixed_public``
- ``casting.lifecycle.fixed_public``
- ``casting.lifecycle.fixed_zone_cast``
- ``zone.change.destination_replacement``
- ``zone.move.fixed_public_set``

Inspects compiled cast-lifecycle handlers only (fixed ``FixedCastLifecycleSpec``
and variable ``VariableSuspendSpec``) — zero raw text parsing at runtime.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..cast_lifecycles import FIXED_CAST_LIFECYCLE_RUNTIME_EVENT, FixedCastLifecycleKind
from ..cast_timing import type_line_has_card_type
from ..compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_spec
from ..errors import GameRuleError
from ..mana_undo import clear_mana_undo_stack
from ..replacement.immutable import thaw_value
from ..util import mana_cost_to_vector
from .variable_suspend import (
    VARIABLE_SUSPEND_HANDLER_ID,
    VariableSuspendError,
    VariableSuspendSpec,
)


OPERATION = "cast_hand_spell_for_suspend_cost"
MECHANIC = "cast-hand-spell-for-suspend-cost"
TEMPLATE = "cast-hand-spell-for-suspend-cost-v1"
VERSION = 1

ALTERNATIVE_COST_MARKER = "suspend_cost_hand_cast"
EVENT_CODE = "casting.suspend_cost_hand_cast"

CORE_MECHANICS: tuple[str, ...] = (
    MECHANIC,
    "cr-118-9-alternative-costs",
    "cr-601-2-casting-spells",
    "cr-602-2-activated-abilities",
    "cr-702-62-suspend",
)

DEPENDENCIES: tuple[str, ...] = (
    "casting.alternative_cost.fixed_public",
    "casting.lifecycle.fixed_public",
    "casting.lifecycle.fixed_zone_cast",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

_ALLOWED_EFFECT_KEYS: frozenset[str] = frozenset(
    {"op", "schema_version", "origin_zone", "alternative_cost", "timing", "source"}
)
_SORCERY_PHASES: frozenset[str] = frozenset({"precombat_main", "postcombat_main"})


def sorcery_tap_cost_schema() -> dict[str, Any]:
    """Return canonical cost schema for ``{T}: ... Activate only as a sorcery.``."""
    return {"tap_source": True, "timing": "sorcery"}


def suspend_cost_hand_cast_effect(*, source: str = "$source") -> dict[str, Any]:
    """Build a closed unbound ``cast_hand_spell_for_suspend_cost`` instruction."""
    if source != "$source":
        raise ValueError("Unbound suspend_cost_hand_cast requires source='$source'")
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "origin_zone": "hand",
        "alternative_cost": "suspend",
        "timing": "sorcery",
        "source": source,
    }


def decode_suspend_cost_hand_cast(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Strictly validate an unbound ``cast_hand_spell_for_suspend_cost`` instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("cast_hand_spell_for_suspend_cost effect must be a mapping")
    if set(effect) != _ALLOWED_EFFECT_KEYS:
        raise ValueError("cast_hand_spell_for_suspend_cost effect fields are malformed")
    if (
        effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VERSION
        or effect.get("origin_zone") != "hand"
        or effect.get("alternative_cost") != "suspend"
        or effect.get("timing") != "sorcery"
        or effect.get("source") != "$source"
    ):
        raise ValueError("cast_hand_spell_for_suspend_cost contains invalid field values")
    return dict(effect)


def suspend_cost_hand_cast_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape, cost, and mechanics match."""
    if target_schema is not None:
        return ()
    if not isinstance(cost_schema, Mapping) or thaw_value(cost_schema) != sorcery_tap_cost_schema():
        return ()
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    if not set(CORE_MECHANICS).issubset(set(mechanic_ids)):
        return ()
    try:
        decode_suspend_cost_hand_cast(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def suspend_cost_hand_cast_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a compiled activated program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects):
        return ()
    if getattr(program, "handlers", ()) or getattr(program, "active_zone", None) != "battlefield":
        raise ValueError("cast_hand_spell_for_suspend_cost requires a battlefield activated ability")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = suspend_cost_hand_cast_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS, *coverage))),
        cost_schema=getattr(program, "cost_schema", None),
    )
    if not required:
        raise ValueError("cast_hand_spell_for_suspend_cost program has an invalid shape")
    return required


def is_suspend_cost_hand_cast_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed suspend-cost hand-cast activation."""
    try:
        return bool(suspend_cost_hand_cast_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def compiled_variable_suspend_spec(host: Any, card: Any) -> VariableSuspendSpec | None:
    """Return the compiled ``VariableSuspendSpec`` for ``card`` without reading raw text."""
    record = host.card_record(card)
    if (
        record is None
        or card.object_kind != "card"
        or card.annotations.get("copy_overrides") is not None
    ):
        return None
    programs = host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id,
        active_zone="all",
        event=FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
    )
    for program in programs:
        if not host.semantic_program_is_current_trusted(program):
            continue
        for handler in getattr(program, "handlers", ()) or ():
            if not isinstance(handler, Mapping):
                continue
            if handler.get("handler_id") != VARIABLE_SUSPEND_HANDLER_ID:
                continue
            raw = handler.get("lifecycle")
            if not isinstance(raw, Mapping):
                continue
            try:
                return VariableSuspendSpec.from_dict(raw)
            except (VariableSuspendError, TypeError, ValueError):
                continue
    return None


def suspend_hand_cast_spec(host: Any, card: Any) -> tuple[str, Any] | None:
    """Return ``("fixed", FixedCastLifecycleSpec)`` or ``("variable", VariableSuspendSpec)``."""
    fixed = compiled_fixed_cast_lifecycle_spec(host, card, FixedCastLifecycleKind.SUSPEND)
    if fixed is not None:
        return ("fixed", fixed)
    variable = compiled_variable_suspend_spec(host, card)
    if variable is not None:
        return ("variable", variable)
    return None


def can_cast_hand_card_for_suspend_cost(host: Any, card: Any, *, actor: str) -> bool:
    """Return True iff ``card`` is an owned nonland card in hand with printed Suspend."""
    if card.zone != "hand" or card.owner != actor or card.object_kind != "card":
        return False
    type_line = str(host._effective_card_data(card).get("type_line") or "")
    if type_line_has_card_type(type_line, "land"):
        return False
    return suspend_hand_cast_spec(host, card) is not None


def suspend_hand_cast_requirements(
    spec_kind: str,
    spec: Any,
    *,
    x_value: int | None = None,
) -> dict[str, int]:
    """Compute exact mana requirements for casting a card via its Suspend cost."""
    if spec_kind == "fixed":
        if x_value is not None:
            raise GameRuleError("Fixed Suspend cost does not accept an X value")
        raw_cost = getattr(spec, "mana_cost", None)
        if isinstance(raw_cost, Mapping):
            requirements = thaw_value(raw_cost)
        else:
            mana_cost = str(raw_cost or "")
            requirements, complex_symbols = mana_cost_to_vector(mana_cost)
            if complex_symbols:
                raise GameRuleError(f"Unsupported complex symbols in Suspend cost: {mana_cost!r}")
        return {k: int(v) for k, v in requirements.items() if int(v) > 0}
    if spec_kind == "variable":
        try:
            requirements = spec.requirements_for_x(x_value)
        except (VariableSuspendError, TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return {k: int(v) for k, v in requirements.items() if int(v) > 0}
    raise GameRuleError(f"Unsupported Suspend spec kind: {spec_kind!r}")


def eligible_hand_suspend_cast_cards(host: Any, actor: str) -> list[Any]:
    """Return all owned nonland hand cards with printed fixed or variable Suspend."""
    player = host.state.players.get(actor)
    if player is None:
        return []
    result: list[Any] = []
    for object_id in player.zones.get("hand", ()):
        card = host.state.cards.get(object_id)
        if card is not None and can_cast_hand_card_for_suspend_cost(host, card, actor=actor):
            result.append(card)
    return result


def _validate_sorcery_activation(host: Any, actor: str, source_card_ref: str) -> Any:
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if host.state.active_player != actor:
        raise GameRuleError("May activate only as a sorcery during your own turn")
    if host.state.phase not in _SORCERY_PHASES or host.state.stack:
        raise GameRuleError("May activate only as a sorcery during a main phase with an empty stack")
    source = None
    for card in host.state.cards.values():
        if card.ref == source_card_ref and card.zone == "battlefield":
            source = card
            break
    if source is None or source.phased_out or source.controller != actor:
        raise GameRuleError("Activation source must be an active battlefield permanent you control")
    if source.tapped:
        raise GameRuleError("Activation source is already tapped")
    return source


def resolve_suspend_cost_hand_cast(
    host: Any,
    *,
    actor: str,
    source_card_ref: str,
    chosen_hand_ref: str | None = None,
    x_value: int | None = None,
    payment_response: Mapping[str, Any] | None = None,
    reason: str = OPERATION,
) -> dict[str, Any]:
    """Activate and resolve ``{T}: You may cast a spell with suspend from your hand...``."""
    from ..model import StackItem

    source = _validate_sorcery_activation(host, actor, source_card_ref)
    if chosen_hand_ref is None:
        source.tapped = True
        payload = {
            "source": source.ref,
            "declined": True,
            "cast_ref": None,
            "requirements": {},
        }
        host._log(
            actor,
            EVENT_CODE,
            f"{actor} activated {source.printed_name} and declined to cast a spell from hand.",
            payload,
            importance=2,
            changed_objects=[source.object_id],
            changed_players=[actor],
        )
        return payload

    card = None
    for candidate in host.state.cards.values():
        if candidate.ref == chosen_hand_ref and candidate.zone == "hand":
            card = candidate
            break
    if card is None or not can_cast_hand_card_for_suspend_cost(host, card, actor=actor):
        raise GameRuleError("Chosen card must be an owned nonland card in your hand with suspend")
    found = suspend_hand_cast_spec(host, card)
    if found is None:
        raise GameRuleError("Chosen card does not have a compiled Suspend cost")
    spec_kind, spec = found
    requirements = suspend_hand_cast_requirements(spec_kind, spec, x_value=x_value)
    if requirements and not host._cost_is_affordable(actor, requirements, spend_context=None):
        raise GameRuleError("Insufficient mana to pay the chosen card's suspend cost")

    source.tapped = True
    clear_mana_undo_stack(host.state.players[actor].stats)
    if requirements:
        host._pay_for_cost(actor, requirements, dict(payment_response or {"auto_pay": True}), spend_context=None)

    host._remove_from_zone(card)
    host._reset_zone_change(card, "stack")
    card.zone = "stack"
    card.controller = actor
    stack_ref = host._next_ref("S")
    item = StackItem(
        stack_id=host._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="spell",
        controller=actor,
        label=card.printed_name,
        card_object_id=card.object_id,
        source_object_id=source.object_id,
        x_value=x_value,
        visibility=list(host.seats),
        context={
            "alternative_cost": "suspend",
            "alternative_cost_marker": ALTERNATIVE_COST_MARKER,
            "paid_suspend_cost": True,
            "suspend_spec_kind": spec_kind,
            "suspend_requirements": dict(requirements),
            "source_ref": source.ref,
            "origin_zone": "hand",
        },
    )
    host.state.stack.append(item)
    payload = {
        "source": source.ref,
        "declined": False,
        "cast_ref": card.ref,
        "stack_ref": item.ref,
        "spec_kind": spec_kind,
        "x_value": x_value,
        "requirements": dict(requirements),
    }
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} cast {card.printed_name} from hand paying its suspend cost.",
        payload,
        importance=2,
        changed_objects=[source.object_id, card.object_id],
        changed_players=[actor],
    )
    return payload


__all__ = [
    "ALTERNATIVE_COST_MARKER",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT_CODE",
    "MECHANIC",
    "OPERATION",
    "TEMPLATE",
    "VERSION",
    "can_cast_hand_card_for_suspend_cost",
    "compiled_variable_suspend_spec",
    "decode_suspend_cost_hand_cast",
    "eligible_hand_suspend_cast_cards",
    "is_suspend_cost_hand_cast_program",
    "resolve_suspend_cost_hand_cast",
    "sorcery_tap_cost_schema",
    "suspend_cost_hand_cast_effect",
    "suspend_cost_hand_cast_node_capabilities",
    "suspend_cost_hand_cast_runtime_dependencies",
    "suspend_hand_cast_requirements",
    "suspend_hand_cast_spec",
]
