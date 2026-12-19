"""Optional pay-life-equal-to-entrant's-power for that many +1/+1 counters (Madame Null)."""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..object_query import exact_numeric_characteristic
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


OPERATION = "lose_life"
FIELD = "entry_pay_life_equal_power_counters"
TEMPLATE = "entry-optional-pay-life-equal-power-plus1-counters-v1"
EVENT = "creature.enter"
EVENT_CONDITION = {
    "all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
    ],
}
DEPENDENCIES = (
    "effect.choice.optional_fixed",
    "life.change.effect",
    "counter.producer.fixed_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)


def child_effect() -> dict:
    return {
        "op": OPERATION,
        "schema_version": 1,
        FIELD: 1,
    }


def instruction() -> dict:
    return {
        "op": "offer_optional_effect",
        "player": "$controller",
        "effects": [child_effect()],
    }


def validate_child(effect: Mapping) -> None:
    if (
        not isinstance(effect, Mapping)
        or effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or type(effect.get(FIELD)) is not int
        or thaw_value(FrozenMap(effect)) != child_effect()
    ):
        raise ValueError("Entry pay-life-equal-power counters child is malformed")


def matches_clause(text: str) -> bool:
    normalized = " ".join(text.replace("’", "'").split())
    return (
        re.fullmatch(
            r"whenever another creature you control enters, you may pay life equal to its power\. "
            r"if you do, put that many \+1/\+1 counters on it\.",
            normalized,
            re.IGNORECASE,
        )
        is not None
    )


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(EVENT_CONDITION)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 1
        or thaw_value(FrozenMap(program.effects[0])) != instruction()
    ):
        raise ValueError("Entry pay-life-equal-power counters requires its exact creature-entry trigger")
    try:
        validate_child(program.effects[0]["effects"][0])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError("Entry pay-life-equal-power counters child is malformed") from exc
    return DEPENDENCIES


def apply_entry_pay_life_counters(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..counter_placement import CounterPlacementRequest, place_counters
    from ..life_state import LifeStateError, commit_life_payments, prepare_life_payment

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    try:
        validate_child(clean)
        source_meta = ResolutionEffectSource.from_effect(effect)
        item = next((entry for entry in host.state.stack if entry.ref == source_meta.stack_ref), None)
        program = host.semantics.get(item.semantic_key) if item is not None else None
        if (
            item is None
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor
            or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not program_dependencies(program)
            or not set(DEPENDENCIES).issubset(program.capability_dependencies)
        ):
            raise ValueError("Entry pay-life-equal-power counters lost its trusted resolving trigger")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    entered_ref = item.context.get("card")
    entered_identity = item.context.get("card_object_identity")
    if type(entered_ref) is not str or not entered_ref:
        return None
    card = next((c for c in host.state.cards.values() if c.ref == entered_ref), None)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or (entered_identity is not None and card.logical_object_id != entered_identity)
    ):
        return None
    effective = host._effective_card_data(card)
    power = exact_numeric_characteristic(card, effective, "power")
    if power is None or power < 0:
        return None
    if power == 0:
        return 0
    try:
        payment = prepare_life_payment(host, actor, power)
    except LifeStateError:
        return None
    commit_life_payments(host, (payment,), source_ref=item.ref)
    place_counters(
        host,
        (CounterPlacementRequest("permanent", card.object_id, "+1/+1", power, actor, source_ref=item.ref),),
        selections=effect.get("_replacement_selections", ()),
        reason=reason or "Pay life equal to entrant power for +1/+1 counters",
    )
    return power
