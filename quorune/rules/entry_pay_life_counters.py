"""Typed entry life payments and power-based entry counter triggers."""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..errors import GameRuleError
from ..object_query import exact_numeric_characteristic
from ..replacement.immutable import FrozenMap, thaw_value
from .dependency_validators import validate_effect_field_trigger_program


LINKED_CAPABILITY = "artifact.etb_pay_any_life_linked_token_factory"
LINKED_DEPENDENCIES = (LINKED_CAPABILITY, "life.change.effect", "token.creation.fixed_definition")
LINKED_ENTRY_HANDLER_ID = "replacement.zone.entry-linked-life.v1"
LINKED_LIFE_FIELD = "linked_entry_life"


def linked_entry_handler() -> dict:
    return {"handler_id": LINKED_ENTRY_HANDLER_ID, "schema_version": 1, "event": "zone.change"}


def linked_token_effect() -> dict:
    return {"op": "create_token", "controller": "$controller", "quantity": 1, LINKED_LIFE_FIELD: 1}


def linked_program_dependencies(program) -> tuple[str, ...]:
    """Admit only the as-entry writer or the untargeted, paid tap reader."""
    from .dependency_validators import activation_matches_program, require_original_battlefield_activation
    from .effect_shape_walkers import nested_effects
    from ..util import stable_json

    writer = any(row.get("handler_id") == LINKED_ENTRY_HANDLER_ID for row in program.handlers)
    reader = any(LINKED_LIFE_FIELD in row for row in nested_effects(program.effects))
    if not (writer or reader or LINKED_CAPABILITY in program.capability_dependencies):
        return ()
    error = "Linked life requires a single as-entry payment or its original paid tap activation"
    if (writer == reader or program.target_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None):
        raise ValueError(error)
    if writer:
        if ((program.active_zone, program.event) != ("all", "zone.change")
                or program.cost_schema is not None or program.effects
                or stable_json(thaw_value(program.handlers)) != stable_json([linked_entry_handler()])):
            raise ValueError(error)
    else:
        ability = require_original_battlefield_activation(program, error)
        from ..abilities import ActivatedAbility

        expected = ActivatedAbility(
            ability_id="ab2", line_index=1, oracle_line=ability.oracle_line, effect_text=ability.effect_text,
            cost_text="{4}, {T}", tap_source=True, zones=("battlefield",),
            mana={"B": 0, "C": 0, "G": 0, "GENERIC": 4, "R": 0, "U": 0, "W": 0},
            builtin_semantic_key=program.key,
        )
        if (ability != expected or not activation_matches_program(program, ability)
                or stable_json(thaw_value(program.effects)) != stable_json([linked_token_effect()])):
            raise ValueError(error)
    return LINKED_DEPENDENCIES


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
    normalized = " ".join(text.replace("Ã¢â‚¬â„¢", "'").split())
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
    deps = validate_effect_field_trigger_program(
        program,
        field=FIELD,
        event=EVENT,
        event_condition=EVENT_CONDITION,
        expected_effects=(instruction(),),
        dependencies=DEPENDENCIES,
        error_message="Entry pay-life-equal-power counters requires its exact creature-entry trigger",
    )
    if not deps:
        return ()
    try:
        validate_child(program.effects[0]["effects"][0])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError("Entry pay-life-equal-power counters child is malformed") from exc
    return deps


def apply_entry_pay_life_counters(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from .scope_store_common import resolving_stack_item
    from ..counter_placement import CounterPlacementRequest, place_counters
    from ..life_state import LifeStateError, commit_life_payments, prepare_life_payment

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    try:
        validate_child(clean)
        source_meta, item = resolving_stack_item(host, effect)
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
