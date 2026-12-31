from __future__ import annotations

"""Pure declared-choice and paid-cost serialization for one real cast spell."""

import copy
from typing import Any
from ...announced_damage import ANNOUNCED_DAMAGE_CONTEXT
from ..action_proposals import thaw_json
from ...evoke import EVOKE_PAYMENT_FIELD
from ...compiled_kicker import KickerAnnouncement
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
    from ..paid_exile_creature_power import PAID_EXILE_POWER_FIELD

    for capability, (field, message) in PAID_SACRIFICE_FACT_FIELDS.items():
        if capability in required and getattr(costs, field) is None:
            raise CastProposalError(message, reason="paid_sacrifice_missing")
    if PAID_EXILE_POWER_FIELD in required and costs.paid_exile_creature_stats is None:
        raise CastProposalError("The exiled creature stats are missing", reason="paid_exile_missing")


def declared_spell_context(proposal,details,selected_option,costs,*,provenance,lifecycle_context,
        method_spec,used_uncounterable,intrinsic_uncounterable,used_improvise,next_payments=()):
    from ...paired_kicker import paired_kicker_stack_context

    return {
        **provenance,
        **({ANNOUNCED_DAMAGE_CONTEXT: copy.deepcopy(details[ANNOUNCED_DAMAGE_CONTEXT])}
           if ANNOUNCED_DAMAGE_CONTEXT in details else {}),
        **qualified_death_stack_context(selected_option),
        **paid_entry_copy_cast_context(selected_option),
        **multikicker_cast_context(selected_option),
        **paired_kicker_stack_context(selected_option),
        **__import__('quorune.rules.variable_kicker_effects', fromlist=('variable_kicker_stack_context',)).variable_kicker_stack_context(selected_option),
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
        "kicked": KickerAnnouncement.from_option(selected_option).count > 0,
        **({MUTATE_PAYMENT_FIELD:copy.deepcopy(selected_option[MUTATE_PAYMENT_FIELD])}
            if MUTATE_PAYMENT_FIELD in selected_option else {}),
        **characteristic_stack_context(details),
        **lifecycle_context,
        **_fixed_cast_lifecycle_cost_context(costs),
        **({PAID_SACRIFICE_STAT_CONTEXT: costs.paid_creature_stats.to_dict()} if costs.paid_creature_stats is not None else {}),
        **({"paid_exile_creature_stats": costs.paid_exile_creature_stats.to_dict()}
           if costs.paid_exile_creature_stats is not None else {}),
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
    from ...native_rules import native
    cast_locked_program_frame_native = native.cast_locked_program_frame_native

    from ...card_programs.admission import program_has_declared_complete_source_admission
    from ...cast_event_amounts import cast_locked_node_dependencies
    from ..effect_shape_walkers import contains_nested_key

    if not cast_locked_program_frame_native(program, contains_nested_key,
                                           program_has_declared_complete_source_admission, require_admission):
        return ()
    required = cast_locked_node_dependencies(effects=program.effects, target_schema=program.target_schema,
                                            mechanic_ids=program.coverage)
    if not required:
        raise ValueError("A cast-locked amount is missing its complete independently closed result pair")
    return required


def capture_cast_locked_amount(host, program, item, card):
    from ...native_rules import native
    cast_locked_amount_receipt = native.cast_locked_amount_receipt
    check_new_cast_locked_amount_native = native.check_new_cast_locked_amount_native

    from ...cast_event_amounts import CAST_LOCKED_AMOUNT_FIELD, CAST_LOCKED_TEMPLATE, decode_cast_locked_result
    from ...public_characteristic_aggregates import current_public_characteristic_aggregate

    if program is None or program.provenance.get("template_id") != CAST_LOCKED_TEMPLATE:
        return
    cast_locked_program_dependencies(program)
    check_new_cast_locked_amount_native(item, card, host.semantic_program_is_current_trusted(program))
    aggregate, _multiplier = decode_cast_locked_result(program.effects)
    value = current_public_characteristic_aggregate(host, item.controller, aggregate)
    item.context[CAST_LOCKED_AMOUNT_FIELD] = cast_locked_amount_receipt(
        item.ref, card.logical_object_id, item.semantic_key, item.controller, item.context.get("cast_origin"), max(0, value),
    )


def bind_cast_locked_result(host, item, effect):
    from ...native_rules import native
    bind_cast_locked_amount_native = native.bind_cast_locked_amount_native
    check_resolving_cast_locked_amount_native = native.check_resolving_cast_locked_amount_native

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    trusted = bool(program is not None and host.semantic_program_is_current_trusted(program)
                   and cast_locked_program_dependencies(program))
    check_resolving_cast_locked_amount_native(item, program, effect, trusted)
    return bind_cast_locked_amount_native(item, host.state.cards.get(item.card_object_id), host.state.stack, effect)


class PendingNextSpellReservation:
    """Keep matched CR 611.2f pending effects attached at CR 601.2a until payment finishes."""

    __slots__ = ("effects",)

    def __init__(self, effects: tuple[Any, ...] = ()) -> None:
        self.effects = effects

    @classmethod
    def reserve(cls, host, proposal, card, *, type_line: str | None = None) -> "PendingNextSpellReservation":
        from ...continuous_effect_state import reserve_pending_next_spell_effects

        return cls(reserve_pending_next_spell_effects(host, proposal.seat, card, type_line=type_line))

    def attach(self, host, proposal, card, *, consume: bool) -> tuple[Any, ...]:
        from ...continuous_effect_state import attach_pending_next_spell_effects

        if not self.effects:
            return ()
        return attach_pending_next_spell_effects(host, proposal.seat, card, self.effects, consume=consume)

    def consume(self, host, proposal) -> int:
        from ...continuous_effect_state import consume_pending_next_spell_effects

        ids = tuple(effect.effect_id for effect in self.effects if effect.consume_on_match)
        if not ids:
            return 0
        return consume_pending_next_spell_effects(host.state, proposal.seat, ids)
