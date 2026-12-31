"""Capture event-time facts before a trigger waits for placement."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping

from .errors import GameRuleError

if TYPE_CHECKING:
    from .semantics import SemanticProgram
    from .trigger_discovery import TriggerDiscoveryHost


def _cast_spell_x_trigger_context(
    host: TriggerDiscoveryHost,
    program: SemanticProgram,
    event: str,
    context: Mapping[str, Any],
) -> dict[str, Any]:
    if event != "spell.cast":
        return {}
    from .scalar_effect_amount_model import ScalarAmountOrigin, scalar_amount_specs

    if not any(
        spec.origin is ScalarAmountOrigin.CAST_SPELL_X_VALUE
        for spec in scalar_amount_specs(program.effects)
    ):
        return {}
    if context.get("has_x_cost") is not True:
        raise ValueError("Cast-X scalar requires a spell with {X} in its mana cost")
    spell = next((item for item in host.state.stack if item.ref == context.get("stack")), None)
    if spell is None or spell.kind != "spell":
        raise ValueError("Cast-X scalar lost its committed triggering spell")
    from .rules.casting_additional_costs import announced_cost_x

    return {"committed_cast_spell_x_value": announced_cost_x(spell.x_value)}


def trigger_occurrence_observations(
    host: TriggerDiscoveryHost,
    program: SemanticProgram,
    event: str,
    context: Mapping[str, Any],
) -> dict[str, Any]:
    from .token_copy_references import triggered_copy_reference_context
    from .target_controller_information import occurrence_controller_context
    from .rules.entry_type_return import landfall_return_trigger_context, shared_entry_return_trigger_context
    from .rules.entry_creature_type_mana import entry_creature_type_trigger_context
    from .rules.entrant_power_branch import entrant_power_trigger_context
    from .rules.entrant_name_absence import entrant_name_trigger_context
    from .rules.defended_attack_draw import defended_attack_draw_trigger_context
    from .rules.entry_control_exchange import entry_exchange_trigger_context
    from .rules.discarded_card_exile import discarded_card_exile_trigger_context
    from .saga_lifecycle import final_saga_life_drain_context
    from .rules.optional_counter_capability_shapes import death_object_power_counter_trigger_context
    from .rules.combat_receiving_life import combat_receiving_life_trigger_context
    from .rules.event_player_result_shapes import damaged_player_artifact_treasure_context
    from .rules.combat_damaged_player_metrics import trigger_context as combat_damage_metric_context

    try:
        return {
            **triggered_copy_reference_context(host, program, event, context),
            **occurrence_controller_context(host, program, event, context),
            **shared_entry_return_trigger_context(program, event, context),
            **landfall_return_trigger_context(program, event, context),
            **entry_creature_type_trigger_context(program, event, context),
            **entrant_power_trigger_context(program, event, context),
            **entrant_name_trigger_context(program, event, context),
            **defended_attack_draw_trigger_context(program, event, context),
            **entry_exchange_trigger_context(program, event, context),
            **discarded_card_exile_trigger_context(program, event),
            **final_saga_life_drain_context(program, event, context, host.state.cards.values()),
            **death_object_power_counter_trigger_context(program, event, context, host.state.cards.values()),
            **combat_receiving_life_trigger_context(host, program, event, context),
            **damaged_player_artifact_treasure_context(program, event, context),
            **combat_damage_metric_context(program, event, context),
            **_cast_spell_x_trigger_context(host, program, event, context),
        }
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
