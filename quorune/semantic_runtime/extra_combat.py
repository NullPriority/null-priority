from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping

from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..extra_combat_model import (
    EXTRA_COMBAT_FOLLOWUP_FIELD, FIRST_PHASE_ATTACK_COMBAT_MODES, MAIN_PHASE_COMBAT_GRANT_FIELD, ExtraCombatUntap,
    ScheduleExtraCombatIntent, decode_extra_combat_effect,
)
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..rules.effect_node_capabilities import main_phase_extra_combat_program_dependencies
from ..public_tap_state_sets import resolve_public_tap_state_set
from ..tap_state import set_permanent_tapped
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan


_CONTROLLED_CREATURES = AffectedPermanentSetSpec(
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    controller_relation=PermanentControllerRelation.ACTOR,
)
_ATTACKING_CREATURES = AffectedPermanentSetSpec(
    query=ObjectQuerySpec(
        zones=("battlefield",), types_all=("creature",), state_predicate=PermanentStatePredicateSpec(attacking=True),
    ),
)


@dataclass(frozen=True, slots=True)
class ExtraCombatHandler:
    """Bind the closed follow-up on an existing untap operation."""

    handler_id: str = "generic.extra-combat-after-current.v1"

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        source = context.source
        if source is None:
            raise SemanticNodeError("Extra combat requires a resolving stack source")
        try:
            untap = decode_extra_combat_effect(effect, resolved=True)
            followup = effect[EXTRA_COMBAT_FOLLOWUP_FIELD]
            targeted = untap in {ExtraCombatUntap.TARGET_CREATURE, ExtraCombatUntap.DELIRIUM_TARGET_CREATURE}
            fields = ("target_card", "target_untap_combat", "source_card", "exclude_source_card", "source_and_controlled_samurai")
            card_ref = next((followup[key] for key in fields if key in followup), None)
            if not targeted and card_ref is not None and card_ref != source.card_ref:
                raise ValueError("Extra combat untap must retain its source reference")
            grant = targeted or untap in FIRST_PHASE_ATTACK_COMBAT_MODES or untap in {
                ExtraCombatUntap.GRANTED_COMBAT_CREATURES, ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR,
                ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS,
            }
            intent = ScheduleExtraCombatIntent(
                actor=context.query.require_active_seat(context.actor),
                source_ref=source.card_ref or source.stack_ref,
                reason=context.default_reason,
                untap=untap,
                permanent_ref=card_ref,
                logical_object_id=source.logical_object_id if card_ref is not None and not targeted else None,
                grant_stack_ref=source.stack_ref if grant else None,
                grant_source_object_id=source.object_id if grant and source.logical_object_id else None,
                grant_source_logical_id=source.logical_object_id if grant and source.object_id else None,
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(effect["op"], self.handler_id, (intent,))


def _schedule_main_phase_combat(sink, intent: ScheduleExtraCombatIntent) -> None:
    item = next((item for item in sink.state.stack if item.ref == intent.grant_stack_ref), None)
    if (item is None or item.kind != "triggered_ability" or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True):
        raise SemanticNodeError("Main-phase combat needs its original resolving landfall trigger")
    program = sink.semantics.get(item.semantic_key)
    if program is None or not main_phase_extra_combat_program_dependencies(program):
        raise SemanticNodeError("Main-phase combat lost its original landfall program")
    sink.turn_steps.schedule_main_phase_combat(intent.actor, source=intent.source_ref, grant=item.ref)
    label = "Untap creatures at the beginning of the granted combat"
    sink.schedule_delayed_trigger(
        controller=intent.actor, label=label, event_kind="step.begin",
        condition={"phase": "combat", "step": "beginning_combat", "player": intent.actor,
                   MAIN_PHASE_COMBAT_GRANT_FIELD: item.ref},
        stack_template={"label": label, "context": {"dynamic_effects": [
            {"op": "set_public_tap_state", "source": None, "set": _CONTROLLED_CREATURES.to_dict(), "tapped": False},
        ]}},
        source_object_id=intent.grant_source_object_id, source_logical_object_id=intent.grant_source_logical_id,
        once=True, expires_turn_sequence=sink.state.turn_sequence,
    )


def _execute_activated_combat_and_main(sink, intent):
    from ..extra_combat_model import own_main_phase_for_combat
    from ..rules.controlled_creature_main_combat import controlled_main_combat_runtime_dependencies

    item = next((item for item in sink.state.stack if item.ref == intent.grant_stack_ref), None)
    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"} or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True):
        raise SemanticNodeError("Additional combat and main need their original resolving activation")
    program = sink.semantics.get(item.semantic_key)
    if (program is None or not sink.semantic_program_is_current_trusted(program)
            or not controlled_main_combat_runtime_dependencies(program)):
        raise SemanticNodeError("Additional combat and main lost their original sorcery-timed activation")
    resolve_public_tap_state_set(
        sink, actor=intent.actor, spec=_CONTROLLED_CREATURES, tapped=False, reason=intent.reason, source_ref=intent.source_ref,
    )
    if own_main_phase_for_combat(sink.state, sink.state.active_player):
        sink.turn_steps.schedule_main_phase_combat(intent.actor, source=intent.source_ref, grant=item.ref, follow_with_main=True)


def _execute_targeted_combat_and_main(sink, intent):
    from ..extra_combat_model import is_closed_main_combat_spell, own_main_phase_for_combat
    from ..rules.main_phase_combat_model import MainPhaseCombatInstruction

    item = next((row for row in sink.state.stack if row.ref == intent.grant_stack_ref), None)
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True
            or tuple(item.targets) != (intent.permanent_ref,)):
        raise SemanticNodeError("Targeted additional combat requires its resolving spell and original target")
    program = sink.semantics.get(item.semantic_key)
    if (program is None or not sink.semantic_program_is_current_trusted(program)
            or not is_closed_main_combat_spell(program)):
        raise SemanticNodeError("Targeted additional combat lost its registered spell authority")
    card = sink._resolve_object(intent.actor, intent.permanent_ref, zones={"battlefield"})
    if card.phased_out or "creature" not in sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))[0]:
        raise SemanticNodeError("The original untap target is no longer a current creature")
    set_permanent_tapped(sink, card.ref, actor=intent.actor, tapped=False, reason=intent.reason,
                         logical_object_id=card.logical_object_id)
    if sink.state.main_phase_combat_schedule is None and sink.state.main_phase_extra_combats is not None:
        if own_main_phase_for_combat(sink.state, sink.state.active_player):
            sink.turn_steps.schedule_main_phase_combat(intent.actor, source=intent.source_ref, grant=item.ref,
                                                       follow_with_main=True)
    else:
        sink.turn_steps.schedule_fixed_combats_after_main(
            intent.actor, source=intent.source_ref,
            instruction=MainPhaseCombatInstruction.COMBAT_THEN_MAIN_IMMEDIATE_UNTAP,
        )


def _execute_attacking_keywords_combat(sink, intent):
    from ..continuous_effect_model import ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource,
        create_resolution_continuous_effect_components, matching_battlefield_objects,
    )
    from ..extra_combat_model import ATTACKING_COMBAT_KEYWORDS
    from ..rules.controlled_creature_main_combat import controlled_keywords_combat_program_is_closed

    sink.turn_steps.require_current_combat()
    item = next((row for row in sink.state.stack if row.ref == intent.grant_stack_ref), None)
    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.controller != intent.actor or item.context.get("currently_resolving") is not True):
        raise SemanticNodeError("The combat keyword grant requires its resolving activation")
    program = sink.semantics.get(item.semantic_key)
    if (program is None or not sink.semantic_program_is_current_trusted(program)
            or not controlled_keywords_combat_program_is_closed(program)):
        raise SemanticNodeError("The combat keyword grant lost its compiled rules")
    recipients = matching_battlefield_objects(sink, _ATTACKING_CREATURES.query)
    resolve_public_tap_state_set(
        sink, actor=intent.actor, spec=_ATTACKING_CREATURES, tapped=False,
        reason=intent.reason, source_ref=intent.source_ref,
    )
    if recipients:
        create_resolution_continuous_effect_components(
            sink, source=ResolutionEffectSource(
                item.ref, intent.grant_source_object_id, intent.grant_source_logical_id, intent.source_ref,
            ), targets=recipients, components=(ResolutionContinuousComponent(
                Layer.ABILITY, "6", tuple(ContinuousOperation("add_ability", word) for word in ATTACKING_COMBAT_KEYWORDS),
            ),),
        )
    sink.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)


def _execute_delirium_target_combat(sink, intent):
    from ..rules.qualified_attacks import delirium_target_combat_program_is_closed

    sink.turn_steps.require_current_combat()
    item = next((row for row in sink.state.stack if row.ref == intent.grant_stack_ref), None)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != intent.actor or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (intent.permanent_ref,)):
        raise SemanticNodeError("Delirium extra combat needs its original legal target and resolving trigger")
    program = sink.semantics.get(item.semantic_key)
    if (program is None or not sink.semantic_program_is_current_trusted(program)
            or not delirium_target_combat_program_is_closed(program)):
        raise SemanticNodeError("Delirium extra combat lost its registered attack program")
    card = sink._resolve_object(intent.actor, intent.permanent_ref, zones={"battlefield"})
    if card.phased_out or "creature" not in sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))[0]:
        raise SemanticNodeError("Delirium extra combat needs its original current creature")
    set_permanent_tapped(sink, card.ref, actor=intent.actor, tapped=False, reason=intent.reason,
                         logical_object_id=card.logical_object_id)
    sink.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)


def _untap_source_and_samurai(sink, intent):
    from ..public_tap_state_sets import commit_public_tap_state_snapshot, snapshot_public_tap_state

    selected = tuple(row for row in sink.affected_permanent_object_rows(intent.actor)
                     if row.zone == "battlefield" and not row.phased_out and (
                         (row.ref, row.logical_object_id) == (intent.permanent_ref, intent.logical_object_id)
                         or row.controller == intent.actor and "samurai" in row.subtypes
                     ))
    commit_public_tap_state_snapshot(sink, snapshot_public_tap_state(selected),
                                     actor=intent.actor, tapped=False, reason=intent.reason)


def _first_phase_resolution_item(sink, intent):
    from ..rules.qualified_attacks import first_phase_attack_recheck

    item = next((row for row in sink.state.stack if row.ref == intent.grant_stack_ref), None)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != intent.actor or item.context.get("currently_resolving") is not True):
        raise SemanticNodeError("First-phase extra combat requires its original resolving trigger")
    program = sink.semantics.get(item.semantic_key)
    if (program is None or not sink.semantic_program_is_current_trusted(program)
            or first_phase_attack_recheck(sink, program, item.context) is not True
            or decode_extra_combat_effect(program.effects[0]) is not intent.untap):
        raise SemanticNodeError("First-phase extra combat lost its original occurrence or result")
    return item


def _untap_equipped_attack_occurrence(sink, item, intent):
    from ..attack_transition_model import AttackTransitionEvent

    event = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    ref = item.context.get("card")
    declared = {assignment.attacker_object_id for assignment in event.assignments}
    attacker = next((row for row in event.participants if row.reference == ref and row.object_id in declared), None)
    if attacker is None:
        raise SemanticNodeError("First-phase untap requires its original equipped attacker")
    card = sink.state.cards.get(attacker.object_id)
    if (card is not None and card.logical_object_id == attacker.logical_object_id
            and card.zone == "battlefield" and not card.phased_out):
        set_permanent_tapped(sink, card.ref, actor=intent.actor, tapped=False, reason=intent.reason,
                             logical_object_id=attacker.logical_object_id)


def _execute_first_phase_combat(sink, intent):
    from ..continuous_effect_model import ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource,
        create_resolution_continuous_effect_components, matching_battlefield_objects,
    )

    item = _first_phase_resolution_item(sink, intent)
    if intent.untap is ExtraCombatUntap.FIRST_PHASE_EQUIPPED_ATTACKER:
        _untap_equipped_attack_occurrence(sink, item, intent)
    else:
        recipients = (matching_battlefield_objects(sink, _ATTACKING_CREATURES.query)
                      if intent.untap is ExtraCombatUntap.FIRST_PHASE_ATTACKERS_FIRST_STRIKE else ())
        resolve_public_tap_state_set(
            sink, actor=intent.actor, spec=_ATTACKING_CREATURES, tapped=False,
            reason=intent.reason, source_ref=intent.source_ref,
        )
        if recipients:
            source = ResolutionEffectSource(
                item.ref, intent.grant_source_object_id, intent.grant_source_logical_id, intent.source_ref,
            )
            component = ResolutionContinuousComponent(Layer.ABILITY, "6", (ContinuousOperation("add_ability", "First Strike"),))
            create_resolution_continuous_effect_components(sink, source=source, targets=recipients, components=(component,))
    sink.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)


def execute_extra_combat_intent(sink: Any, intent: ScheduleExtraCombatIntent) -> None:
    if intent.untap in FIRST_PHASE_ATTACK_COMBAT_MODES:
        _execute_first_phase_combat(sink, intent)
        return
    if intent.untap is ExtraCombatUntap.DELIRIUM_TARGET_CREATURE:
        _execute_delirium_target_combat(sink, intent)
        return
    if intent.untap is ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS:
        _execute_attacking_keywords_combat(sink, intent)
        return
    if intent.untap is ExtraCombatUntap.TARGET_CREATURE:
        _execute_targeted_combat_and_main(sink, intent)
        return
    if intent.untap is ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR:
        _execute_activated_combat_and_main(sink, intent)
        return
    if intent.untap is ExtraCombatUntap.GRANTED_COMBAT_CREATURES:
        _schedule_main_phase_combat(sink, intent)
        return
    conditional = intent.untap is ExtraCombatUntap.CONTROLLED_CREATURES_IF_OWN_COMBAT
    if not conditional:
        sink.turn_steps.require_current_combat()
    if intent.untap is ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI:
        _untap_source_and_samurai(sink, intent)
    elif intent.untap is not ExtraCombatUntap.SOURCE:
        excluded = None
        if intent.untap is ExtraCombatUntap.OTHER_CONTROLLED_CREATURES and intent.permanent_ref is not None:
            card = next((row for row in sink.state.cards.values() if row.ref == intent.permanent_ref), None)
            if card is not None and card.logical_object_id == intent.logical_object_id:
                excluded = card.ref
        spec = (_ATTACKING_CREATURES if intent.untap in {
                    ExtraCombatUntap.ATTACKING_CREATURES, ExtraCombatUntap.MOST_LIFE_ATTACKING_CREATURES,
                } else replace(_CONTROLLED_CREATURES, exclude_source=excluded is not None))
        resolve_public_tap_state_set(
            sink, actor=intent.actor, spec=spec,
            tapped=False, reason=intent.reason, source_ref=excluded or intent.source_ref,
        )
    elif intent.permanent_ref is not None:
        set_permanent_tapped(
            sink, intent.permanent_ref, actor=intent.actor, tapped=False,
            reason=intent.reason, logical_object_id=intent.logical_object_id,
        )
    if not conditional or sink.turn_steps.in_current_own_combat(intent.actor):
        sink.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)
