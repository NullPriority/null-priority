from __future__ import annotations

"""Pure declared-choice and paid-cost serialization for one real cast spell."""

import copy
from typing import Any
from ...announced_damage import ANNOUNCED_DAMAGE_CONTEXT
from ...cast_event_amounts import (
    CAST_LOCKED_AMOUNT_FIELD, CAST_LOCKED_COPY_FIELD, CAST_LOCKED_RESULT_FIELD, CAST_LOCKED_TEMPLATE,
    CastLockedAmount, cast_locked_node_dependencies, decode_cast_locked_result,
)
from ..action_proposals import thaw_json
from ...evoke import EVOKE_PAYMENT_FIELD
from ...kicker import KICKER_MECHANIC_ID
from ...morph import MORPH_CAST_METHOD
from ...mutate_model import MUTATE_PAYMENT_FIELD
from ...object_query import exact_numeric_characteristic
from ...public_quantity_reductions import public_mana_value
from ...scalar_effect_amount_model import (
    PAID_SACRIFICE_MANA_VALUE_CAPABILITY, PAID_SACRIFICE_STAT_CAPABILITY,
    PAID_SACRIFICE_MANA_VALUE_CONTEXT, PAID_SACRIFICE_STAT_CONTEXT, PaidCreatureStatSnapshot,
    PaidSacrificeManaValueSnapshot,
)
from ...paid_sacrifice_conditions import (
    PAID_SACRIFICE_CHARACTERISTICS_CONTEXT, PAID_SACRIFICE_CONDITION_CAPABILITY, PaidSacrificeCharacteristics,
)
from .paid_entry_copy_costs import paid_entry_copy_cast_context
from ..death_cast_permissions import qualified_death_stack_context
from .multikicker_costs import multikicker_cast_context
from .replicate_costs import replicate_cast_context
from .conspire_costs import conspire_cast_context
from .casualty_costs import casualty_cast_context
from .bargain_costs import declared_bargain_context
from .gift_card_costs import gift_card_context
from .characteristic_methods import characteristic_stack_context
from .model import CastProposalError
from .spell_text import CAST_TEXT_FRAMES


PAID_SACRIFICE_FACT_FIELDS = {
    PAID_SACRIFICE_STAT_CAPABILITY: ("paid_creature_stats", "The paid creature stats are missing"),
    PAID_SACRIFICE_MANA_VALUE_CAPABILITY: ("paid_sacrifice_mana_value", "The paid mana value is missing"),
    PAID_SACRIFICE_CONDITION_CAPABILITY: ("paid_sacrifice_characteristics", "The paid characteristics are missing"),
}


def fixed_cast_cost_object_context(host, paid) -> dict[str, Any]:
    combat = host.state.combat
    attack_context = copy.deepcopy(combat.attack_target_context.get(paid.object_id)) if combat is not None else None
    return {
        'card_ref': paid.ref,
        'logical_object_id': paid.logical_object_id,
        **({'attack_target_context': attack_context} if attack_context is not None else {}),
    }


def _fixed_cast_lifecycle_cost_context(
    costs,
) -> dict[str, Any]:
    return (
        {
            "fixed_cast_lifecycle_cost_objects": copy.deepcopy(
                costs.paid_contexts
            )
        }
        if costs.paid_contexts
        else {}
    )


def capture_paid_creature_stats(host, creature, previous):
    if previous is not None:
        raise ValueError('The paid stat result requires one sacrificed creature')
    effective = host._effective_card_data(creature)
    return PaidCreatureStatSnapshot(
        creature.logical_object_id,
        exact_numeric_characteristic(creature, effective, 'power'),
        exact_numeric_characteristic(creature, effective, 'toughness'),
    )


def capture_paid_sacrifice_mana_value(logical_id, effective, previous):
    try:
        if previous is not None:
            raise ValueError('The paid mana value requires one sacrificed permanent')
        return PaidSacrificeManaValueSnapshot(logical_id, public_mana_value(effective))
    except ValueError as exc:
        raise CastProposalError(str(exc), reason='paid_sacrifice_mana_value_invalid') from exc


def capture_paid_sacrifice_facts(host, paid, logical_id, data, costs, required):
    if PAID_SACRIFICE_STAT_CAPABILITY in required:
        try:
            costs.paid_creature_stats = capture_paid_creature_stats(host, paid, costs.paid_creature_stats)
        except ValueError as exc:
            raise CastProposalError(str(exc), reason="paid_sacrifice_stats_invalid") from exc
    if PAID_SACRIFICE_MANA_VALUE_CAPABILITY in required:
        costs.paid_sacrifice_mana_value = capture_paid_sacrifice_mana_value(
            logical_id, data, costs.paid_sacrifice_mana_value,
        )
    if PAID_SACRIFICE_CONDITION_CAPABILITY in required:
        if costs.paid_sacrifice_characteristics is not None:
            raise CastProposalError("The paid characteristic requires one sacrificed permanent",
                                    reason="paid_sacrifice_characteristic_invalid")
        type_parts = host._type_parts(data["type_line"])
        costs.paid_sacrifice_characteristics = PaidSacrificeCharacteristics(
            logical_id, *(tuple(sorted(values)) for values in type_parts),
        )


def require_paid_sacrifice_facts(costs, required):
    for capability, (field, message) in PAID_SACRIFICE_FACT_FIELDS.items():
        if capability in required and getattr(costs, field) is None:
            raise CastProposalError(message, reason="paid_sacrifice_missing")


def declared_spell_context(proposal,details,selected_option,costs,*,provenance,lifecycle_context,
        method_spec,used_uncounterable,intrinsic_uncounterable,used_improvise,next_payments=()):
    return {
        **provenance,
        **({ANNOUNCED_DAMAGE_CONTEXT: copy.deepcopy(details[ANNOUNCED_DAMAGE_CONTEXT])}
           if ANNOUNCED_DAMAGE_CONTEXT in details else {}),
        **qualified_death_stack_context(selected_option),
        **paid_entry_copy_cast_context(selected_option),
        **multikicker_cast_context(selected_option),
        **replicate_cast_context(selected_option),
        **conspire_cast_context(selected_option),
        **casualty_cast_context(selected_option),
        **declared_bargain_context(selected_option),
        **gift_card_context(selected_option),
        **({CAST_TEXT_FRAMES: copy.deepcopy(selected_option[CAST_TEXT_FRAMES])}
            if CAST_TEXT_FRAMES in selected_option else {}),
        "target_groups": thaw_json(proposal.target_groups),
        "target_snapshots": thaw_json(proposal.target_snapshots),
        "targets_revalidated": False,
        "targets_chosen_at_creation": True,
        "aura_spell": bool(details.get("aura_spell", False)),
        **(
            {
                "aura_enchant_spec": copy.deepcopy(
                    details["aura_enchant_spec"]
                )
            }
            if details.get("aura_enchant_spec") is not None
            else {}
        ),
        "cant_be_countered": (
            used_uncounterable or intrinsic_uncounterable
        ),
        "granted_improvise": used_improvise or "improvise" in next_payments,
        **({"next_spell_payment_grants": list(next_payments)} if next_payments else {}),
        "cost_option": proposal.cost_option_id,
        'kicked': selected_option.get('kind') == KICKER_MECHANIC_ID,
        **({MUTATE_PAYMENT_FIELD:copy.deepcopy(selected_option[MUTATE_PAYMENT_FIELD])}
            if MUTATE_PAYMENT_FIELD in selected_option else {}),
        **characteristic_stack_context(details),
        **lifecycle_context,
        **_fixed_cast_lifecycle_cost_context(costs),
        **({PAID_SACRIFICE_STAT_CONTEXT: costs.paid_creature_stats.to_dict()} if costs.paid_creature_stats is not None else {}),
        **({PAID_SACRIFICE_MANA_VALUE_CONTEXT: costs.paid_sacrifice_mana_value.to_dict()}
           if costs.paid_sacrifice_mana_value is not None else {}),
        **({PAID_SACRIFICE_CHARACTERISTICS_CONTEXT: costs.paid_sacrifice_characteristics.to_dict()}
           if costs.paid_sacrifice_characteristics is not None else {}),
        **(
            {
                EVOKE_PAYMENT_FIELD: copy.deepcopy(
                    selected_option[EVOKE_PAYMENT_FIELD]
                )
            }
            if selected_option.get(EVOKE_PAYMENT_FIELD) is not None
            else {}
        ),
        **(
            {
                "cast_method": method_spec.method,
                (
                    "morph_spec_fingerprint"
                    if method_spec.method == MORPH_CAST_METHOD
                    else "face_down_method_spec_fingerprint"
                ): method_spec.fingerprint,
            }
            if method_spec is not None
            else {}
        ),
        **(
            {"target_schema_override": details["target_schema_override"]}
            if details.get("target_schema_override") is not None
            else {}
        ),
        **(
            {
                "cast_option_effects": copy.deepcopy(
                    list(selected_option.get("effects", []))
                ),
                "dynamic_effects": copy.deepcopy(
                    list(selected_option.get("effects", []))
                ),
            }
            if "effects" in selected_option
            else {}
        ),
    }


def cast_locked_program_dependencies(program, *, require_admission=True):
    from ..effect_shape_walkers import contains_nested_key

    template = getattr(program, "provenance", {}).get("template_id")
    if template != CAST_LOCKED_TEMPLATE and not contains_nested_key((program.effects, program.handlers), CAST_LOCKED_RESULT_FIELD):
        return ()
    if (template != CAST_LOCKED_TEMPLATE or program.event != "resolve" or program.active_zone != "stack"
            or not program.ability_id.startswith("spell:") or program.handlers or program.cost_schema is not None
            or getattr(program, "event_condition", None) is not None or getattr(program, "trigger_limit", None) is not None):
        raise ValueError("A cast-locked amount requires its original ordinary untargeted spell")
    if require_admission:
        from ...card_programs.admission import program_has_declared_complete_source_admission

        if not program_has_declared_complete_source_admission(program):
            raise ValueError("A cast-locked amount requires declared complete source admission")
    required = cast_locked_node_dependencies(effects=program.effects, target_schema=program.target_schema,
                                             mechanic_ids=program.coverage)
    if not required:
        raise ValueError("A cast-locked amount is missing its complete independently closed result pair")
    return required


def capture_cast_locked_amount(host, program, item, card):
    if program is None or program.provenance.get("template_id") != CAST_LOCKED_TEMPLATE:
        return
    cast_locked_program_dependencies(program)
    if (not host.semantic_program_is_current_trusted(program) or item.kind != "spell"
            or item.card_object_id != card.object_id or card.zone != "stack"
            or CAST_LOCKED_AMOUNT_FIELD in item.context or CAST_LOCKED_COPY_FIELD in item.context):
        raise ValueError("A cast-locked amount requires the newly committed original spell")
    from ...public_characteristic_aggregates import current_public_characteristic_aggregate

    aggregate, _multiplier = decode_cast_locked_result(program.effects)
    value = current_public_characteristic_aggregate(host, item.controller, aggregate)
    fact = CastLockedAmount(item.ref, card.logical_object_id, item.semantic_key,
                            item.controller, item.context.get("cast_origin"), max(0, value))
    item.context[CAST_LOCKED_AMOUNT_FIELD] = fact.to_dict()


def _read_cast_locked_amount(host, item):
    context = item.context
    fact = CastLockedAmount.from_dict(context.get(CAST_LOCKED_AMOUNT_FIELD))
    card = host.state.cards.get(item.card_object_id)
    if card is None or card.zone != "stack" or fact.program != item.semantic_key:
        raise ValueError("The cast-locked public amount lost its spell and program identity")
    if item.kind == "spell":
        if (card.is_spell_copy or fact.original_stack != item.ref or fact.original_object != card.logical_object_id
                or fact.caster != item.controller or fact.origin != context.get("cast_origin")
                or CAST_LOCKED_COPY_FIELD in context):
            raise ValueError("The cast-locked public amount changed its original cast facts")
    elif item.kind == "spell_copy" and card.is_spell_copy and fact.original_stack != item.ref:
        root = context.get(CAST_LOCKED_COPY_FIELD)
        parent = context.get("copied_from_stack")
        if (root is not None and root != fact.original_stack
                or root is None and parent is None
                or parent is not None and (type(parent) is not str or not parent or parent == item.ref)):
            raise ValueError("The cast-locked amount copy lost its authoritative lineage")
        if parent is not None:
            live = next((entry for entry in host.state.stack if entry.ref == parent), None)
            if live is not None and (live.semantic_key != fact.program
                    or live.context.get(CAST_LOCKED_AMOUNT_FIELD) != fact.to_dict()):
                raise ValueError("The cast-locked amount contradicts its live parent spell")
    else:
        raise ValueError("The cast-locked amount requires the original cast or its spell copy")
    return fact


def bind_cast_locked_result(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not cast_locked_program_dependencies(program) or effect not in program.effects
            or item.targets or item.context.get("currently_resolving") is not True):
        raise ValueError("A cast-locked result requires its original trusted resolving spell")
    fact = _read_cast_locked_amount(host, item)
    if effect["op"] == "draw":
        return {"op": "draw", "player": item.controller, "count": fact.amount, "private": True}
    if item.kind != "spell" or fact.origin != "exile" or not fact.amount:
        return None
    multiplier = effect[CAST_LOCKED_RESULT_FIELD]["multiplier"]
    return {"op": "life", "player": item.controller, "delta": multiplier * fact.amount}
