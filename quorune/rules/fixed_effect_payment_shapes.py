from __future__ import annotations

"""Closed cost and independently owned result binding for payment v2."""

from typing import Any, Iterable, Mapping, Sequence

from _quorune_rules_native import FixedPaymentShapes


FIXED_PAYMENT_MANDATORY_PREFIX_TEMPLATE = "fixed-payment-mandatory-prefix-v2"
SOURCE_COUNTER_UPKEEP_DRAW_COVERAGE = "source-counter-upkeep-draw"
_MANDATORY_COUNTER_DAMAGE_SCHEMA = {
    "zones": ["player", "battlefield"], "categories": ["player", "permanent"],
    "predicate": "damageable", "count": 1,
}


def fixed_payment_result_capabilities(*, effects: Sequence[Mapping[str, Any]],
                                      target_schema: Mapping[str, Any] | None,
                                      mechanic_ids: Iterable[str]) -> tuple[str, ...]:
    return FixedPaymentShapes.result(effects, target_schema, mechanic_ids)


def fixed_effect_payment_node_capabilities(*, effects: Sequence[Mapping[str, Any]],
                                          target_schema: Mapping[str, Any] | None,
                                          mechanic_ids: Iterable[str]) -> tuple[str, ...]:
    return FixedPaymentShapes.node(effects, target_schema, mechanic_ids)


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
    required = FixedPaymentShapes.runtime(program)
    if is_fixed_payment_mandatory_prefix_spell(program):
        return tuple(sorted({*required, *_mandatory_prefix_spell_dependencies(program)}))
    return required


def source_counter_upkeep_draw_condition():
    return FixedPaymentShapes.source_counter_upkeep()
