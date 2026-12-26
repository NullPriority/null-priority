from __future__ import annotations

"""Closed cost and independently owned result binding for payment v2."""

from typing import Any, Iterable, Mapping, Sequence

from ..native_rules import native
FixedPaymentShapes = native.FixedPaymentShapes
from .damage_capability_shapes import damageable_target_schema


FIXED_PAYMENT_MANDATORY_PREFIX_TEMPLATE = "fixed-payment-mandatory-prefix-v2"
SOURCE_COUNTER_UPKEEP_DRAW_COVERAGE = "source-counter-upkeep-draw"
_MANDATORY_COUNTER_DAMAGE_SCHEMA = damageable_target_schema()


def fixed_payment_result_capabilities(*, effects: Sequence[Mapping[str, Any]],
                                      target_schema: Mapping[str, Any] | None,
                                      mechanic_ids: Iterable[str]) -> tuple[str, ...]:
    return FixedPaymentShapes.result(effects, target_schema, mechanic_ids)


def fixed_effect_payment_node_capabilities(*, effects: Sequence[Mapping[str, Any]],
                                          target_schema: Mapping[str, Any] | None,
                                          mechanic_ids: Iterable[str]) -> tuple[str, ...]:
    mechanics = tuple(mechanic_ids)
    owned = FixedPaymentShapes.node(effects, target_schema, mechanics)
    if owned:
        from .paid_attack_counter_results import ENERGY_PAYMENT, payment_owner
        if (counter_payment := payment_owner(effects, target_schema, mechanics)) is not None:
            if not counter_payment or ENERGY_PAYMENT not in owned:
                return ()
            return tuple(sorted({*owned, *counter_payment}))
    if not owned or len(effects) != 1 or not _counter_impulse_pair(effects[0]):
        return owned
    if target_schema is not None or not _exact_counter_impulse(effects[0], mechanics):
        return ()
    return tuple(sorted({*owned, UPKEEP_COUNTER_IMPULSE, "counter.placement.quantity_replacement",
                         "zone.change.destination_replacement", "trigger.placement.apnap"}))


UPKEEP_COUNTER_IMPULSE = "trigger.upkeep.may_sacrifice_other_creature_counter_and_impulse_play"


def upkeep_counter_impulse_condition():
    return {"all": [{"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"}]}


def _counter_impulse_pair(effect):
    if effect.get("op") != "offer_optional_mana_payment":
        return False
    payment = effect.get("payment")
    children = effect.get("effects")
    return (isinstance(payment, Mapping) and payment.get("kind") == "sacrifice"
            and isinstance(children, (tuple, list)) and len(children) == 2
            and all(isinstance(child, Mapping) for child in children)
            and {child.get("op") for child in children} == {"place_counters", "fixed_impulse_access"})


def _exact_counter_impulse(effect, mechanics):
    from ..fixed_effect_payment import FixedEffectPaymentSpec
    from ..object_query import ObjectQuerySpec
    from ..replacement.immutable import thaw_value
    from ..util import stable_json

    price = FixedEffectPaymentSpec("sacrifice", amount=1, schema_version=6, predicate=ObjectQuerySpec(
        zones=("battlefield",), controller="$controller", types_any=("creature",),
        known_to_actor=True, exclude_ref="$source.zone_object",
    ))
    expected = {
        "op": "offer_optional_mana_payment", "schema_version": 2, "player": "$controller",
        "payment": price.to_dict(),
        "effects": [
            {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
             "counter": "+1/+1", "amount": 1},
            {"op": "fixed_impulse_access", "player": "$controller", "count": 1, "duration": "until_end_of_turn"},
        ],
    }
    return ({"fixed-optional-mana-payment", "fixed-effect-clause-sequence", "cr-122-counters",
             "fixed-impulse-access"} <= set(mechanics)
            and stable_json(thaw_value(effect)) == stable_json(expected))


def is_fixed_payment_mandatory_prefix_spell(program) -> bool:
    return (
        program.event == "resolve"
        and program.provenance.get("template_id") == FIXED_PAYMENT_MANDATORY_PREFIX_TEMPLATE
    )


def _mandatory_prefix_spell_dependencies(program) -> tuple[str, ...]:
    from ..compiler.optional_payment_templates import OPTIONAL_MANA_PAYMENT_OPERATION
    from .fixed_effect_clause_shapes import fixed_effect_clause_sequence_node_capabilities

    if (
        program.active_zone != "stack" or program.destination != "graveyard"
        or program.target_schema is not None or program.cost_schema is not None
        or program.event_condition is not None or program.handlers or program.trigger_limit is not None
        or len(program.effects) != 2
    ):
        raise ValueError("Mandatory-prefix payment requires its original stack resolution")

    prefix, payment = program.effects
    if (
        not isinstance(prefix, Mapping) or set(prefix) != {"op", "player", "delta"}
        or prefix.get("op") != "life"
        or prefix.get("player") != "$controller"
        or type(prefix.get("delta")) is not int or prefix["delta"] <= 0
        or not isinstance(payment, Mapping)
        or set(payment) != {"op", "schema_version", "player", "payment", "effects"}
        or payment.get("op") != OPTIONAL_MANA_PAYMENT_OPERATION
        or type(payment.get("schema_version")) is not int or payment["schema_version"] != 2
        or payment.get("player") != "$controller"
        or not isinstance(payment.get("payment"), Mapping)
        or payment["payment"].get("kind") != "discard"
        or type(payment["payment"].get("schema_version")) is not int
        or payment["payment"]["schema_version"] != 2
    ):
        raise ValueError("Mandatory-prefix payment requires fixed life gain before an optional discard")
    required = fixed_effect_clause_sequence_node_capabilities(
        effects=program.effects, target_schema=None, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Mandatory-prefix payment requires independently closed clauses")
    return required


def fixed_payment_event_player_runtime_dependencies(program):
    from ..semantic_choices.target_value_energy import runtime_dependencies as target_value_dependencies

    required = FixedPaymentShapes.runtime(program)
    targeted = target_value_dependencies(program)
    if targeted:
        return tuple(sorted({*required, *targeted}))
    if (UPKEEP_COUNTER_IMPULSE in getattr(program, "capability_dependencies", ())
            or any(_counter_impulse_pair(effect) for effect in program.effects)):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        owned = fixed_effect_payment_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (UPKEEP_COUNTER_IMPULSE not in owned or program.event != "step.begin"
                or program.active_zone != "battlefield" or program.event_condition != upkeep_counter_impulse_condition()
                or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or program.provenance.get("template_id") != "fixed-counter-step-trigger-v1"):
            raise ValueError("The controller upkeep must preserve the sacrifice, source counter and current-turn play")
        return tuple(sorted({*required, *owned}))
    if is_fixed_payment_mandatory_prefix_spell(program):
        return tuple(sorted({*required, *_mandatory_prefix_spell_dependencies(program)}))
    return required


def source_counter_upkeep_draw_condition():
    return FixedPaymentShapes.source_counter_upkeep()
