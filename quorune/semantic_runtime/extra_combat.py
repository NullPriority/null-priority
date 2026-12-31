from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping

from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..extra_combat_model import (
    EXTRA_COMBAT_FOLLOWUP_FIELD, MAIN_PHASE_COMBAT_GRANT_FIELD, ExtraCombatUntap,
    ScheduleExtraCombatIntent, decode_extra_combat_effect,
)
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..rules.effect_node_capabilities import main_phase_extra_combat_program_dependencies
from ..public_tap_state_sets import (
    commit_public_tap_state_snapshot, resolve_public_tap_state_set, snapshot_public_tap_state,
)
from ..tap_state import set_permanent_tapped
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan


_CONTROLLED_CREATURES = AffectedPermanentSetSpec(
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
    controller_relation=PermanentControllerRelation.ACTOR,
)
_CONTROLLED_MODIFIED_CREATURES = AffectedPermanentSetSpec(
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                          state_predicate=PermanentStatePredicateSpec(modified=True)),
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
            targeted = untap is ExtraCombatUntap.TARGET_CREATURE
            card_ref = followup.get("target_card") if targeted else followup.get("source_card", followup.get("exclude_source_card"))
            if not targeted and card_ref is not None and card_ref != source.card_ref:
                raise ValueError("Extra combat untap must retain its source reference")
            grant = targeted or untap in {
                ExtraCombatUntap.GRANTED_COMBAT_CREATURES, ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR,
                ExtraCombatUntap.CONTROLLED_KEYWORDS_MAIN_PAIR,
                ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS, ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ATTACKER,
                ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS, ExtraCombatUntap.CONTROLLED_MODIFIED_CREATURES,
                ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE, ExtraCombatUntap.POWER_DAMAGE_FIRST_OWN_COMBAT,
                ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI,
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


def _execute_controlled_keywords_main_pair(sink, intent):
    from ..continuous_effect_model import ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource,
        create_resolution_continuous_effect_components, matching_battlefield_objects,
    )
    from ..extra_combat_model import (
        CONTROLLED_MAIN_COMBAT_KEYWORDS, is_closed_main_combat_spell, own_main_phase_for_combat,
    )
    from ..rules.main_phase_combat_model import MainPhaseCombatInstruction

    item = next((row for row in sink.state.stack if row.ref == intent.grant_stack_ref), None)
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True or tuple(item.targets)):
        raise SemanticNodeError("Controlled-keywords additional combat requires its resolving untargeted spell")
    program = sink.semantics.get(item.semantic_key)
    if (program is None or not sink.semantic_program_is_current_trusted(program)
            or not is_closed_main_combat_spell(program)):
        raise SemanticNodeError("Controlled-keywords additional combat lost its registered spell authority")
    recipients = tuple(
        row for row in matching_battlefield_objects(sink, _CONTROLLED_CREATURES.query)
        if row.controller == intent.actor
    )
    if recipients:
        create_resolution_continuous_effect_components(
            sink, source=ResolutionEffectSource(
                item.ref, intent.grant_source_object_id, intent.grant_source_logical_id, intent.source_ref,
            ), targets=recipients, components=(ResolutionContinuousComponent(
                Layer.ABILITY, "6",
                tuple(ContinuousOperation("add_ability", word) for word in CONTROLLED_MAIN_COMBAT_KEYWORDS),
            ),),
        )
    if sink.state.main_phase_combat_schedule is None and sink.state.main_phase_extra_combats is not None:
        if own_main_phase_for_combat(sink.state, sink.state.active_player):
            sink.turn_steps.schedule_main_phase_combat(intent.actor, source=intent.source_ref, grant=item.ref,
                                                       follow_with_main=True)
    else:
        sink.turn_steps.schedule_fixed_combats_after_main(
            intent.actor, source=intent.source_ref,
            instruction=MainPhaseCombatInstruction.COMBAT_THEN_MAIN_IMMEDIATE_UNTAP,
        )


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


def _execute_equipped_first_combat(sink, intent):
    from ..native_rules import native
    from ..attack_transition_model import AttackTransitionEvent
    from ..attachment_references import SourceAttachmentSnapshot
    from ..extra_combat_model import equipped_first_combat_program_dependencies
    from ..rules.attack_batches import recheck_equipped_first_combat_phase

    item = next((entry for entry in sink.state.stack if entry.ref == intent.grant_stack_ref), None)
    program = sink.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    required = equipped_first_combat_program_dependencies(program) if program is not None else ()
    if (not required or not sink.semantic_program_is_current_trusted(program)
            or decode_extra_combat_effect(program.effects[0]) is not intent.untap
            or not set(required) <= set(program.capability_dependencies)
            or item.controller != intent.actor or item.context.get("currently_resolving") is not True
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or (item.kind == "triggered_ability_copy" and not item.context.get("copied_from_stack"))):
        raise SemanticNodeError("First-combat Equipment lost its trusted resolving attack ability")
    if not recheck_equipped_first_combat_phase(sink, program, item.context):
        return
    attachment = SourceAttachmentSnapshot.from_dict(item.context.get("source_attachment_snapshot"))
    transition = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    original = native.native_first_equipped_combat_attacker(transition, attachment, item)
    if intent.untap is ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS:
        resolve_public_tap_state_set(
            sink, actor=intent.actor, spec=_ATTACKING_CREATURES, tapped=False, reason=intent.reason,
            source_ref=intent.source_ref,
        )
    else:
        card = sink.state.cards.get(original.object_id)
        if (card is not None and card.zone == "battlefield" and not card.phased_out
                and card.ref == original.reference and card.logical_object_id == original.logical_object_id):
            set_permanent_tapped(sink, card.ref, actor=intent.actor, tapped=False, reason=intent.reason,
                                 logical_object_id=original.logical_object_id)
    sink.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)


def _execute_modified_attack_combat(sink, intent):
    from ..rules.modified_attack_extra_combat import modified_attack_extra_combat_program_dependencies

    item = next((row for row in sink.state.stack if row.ref == intent.grant_stack_ref), None)
    program = sink.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    required = modified_attack_extra_combat_program_dependencies(program) if program is not None else ()
    if (not required or not sink.semantic_program_is_current_trusted(program)
            or not set(required) <= set(program.capability_dependencies) or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True or item.context.get("event") != "creature.attacks"
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or (item.kind == "triggered_ability_copy" and not item.context.get("copied_from_stack"))):
        raise SemanticNodeError("Modified-creature extra combat requires its original resolving attack grant")
    sink.turn_steps.require_current_combat()
    resolve_public_tap_state_set(sink, actor=intent.actor, spec=_CONTROLLED_MODIFIED_CREATURES, tapped=False,
                                 reason=intent.reason, source_ref=intent.source_ref)
    sink.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)


def _execute_source_and_samurai_combat(sink, intent):
    from ..rules.qualified_attacks import _first_source_attack_dependencies

    item = next((row for row in sink.state.stack if row.ref == intent.grant_stack_ref), None)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != intent.actor or item.context.get("currently_resolving") is not True):
        raise SemanticNodeError("Samurai extra combat requires its original resolving attack trigger")
    program = sink.semantics.get(item.semantic_key)
    if (program is None or not sink.semantic_program_is_current_trusted(program)
            or len(program.effects) != 1 or decode_extra_combat_effect(program.effects[0]) is not intent.untap
            or not _first_source_attack_dependencies(program)):
        raise SemanticNodeError("Samurai extra combat lost its original first source attack authority")
    sink.turn_steps.require_current_combat()
    rows = tuple(
        row for row in sink.affected_permanent_object_rows(intent.actor)
        if row.zone == "battlefield" and not row.phased_out and (
            (row.ref, row.logical_object_id) == (intent.permanent_ref, intent.logical_object_id)
            or (row.controller == intent.actor and "samurai" in row.subtypes)
        )
    )
    commit_public_tap_state_snapshot(
        sink, snapshot_public_tap_state(rows), actor=intent.actor, tapped=False, reason=intent.reason,
    )
    sink.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)


def execute_extra_combat_intent(sink: Any, intent: ScheduleExtraCombatIntent) -> None:
    if intent.untap is ExtraCombatUntap.GOAD_ATTACKERS:
        from ..continuous_effect_state import matching_battlefield_objects
        from ..effect_runtime.state_and_permissions import _apply_goad

        sink.turn_steps.require_current_combat()
        attackers = matching_battlefield_objects(sink, _ATTACKING_CREATURES.query)
        resolve_public_tap_state_set(
            sink, actor=intent.actor, spec=_ATTACKING_CREATURES, tapped=False,
            reason=intent.reason, source_ref=intent.source_ref,
        )
        for attacker in attackers:
            _apply_goad(sink, {"op": "goad", "card": attacker.ref},
                        actor=intent.actor, operation="goad", reason=intent.reason)
        sink.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)
        return
    if intent.untap is ExtraCombatUntap.SOURCE_AND_CONTROLLED_SAMURAI:
        _execute_source_and_samurai_combat(sink, intent)
        return
    if intent.untap in {ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE, ExtraCombatUntap.POWER_DAMAGE_FIRST_OWN_COMBAT}:
        from ..rules.first_combat_outcomes import execute_first_combat_result

        execute_first_combat_result(sink, intent, from_attack=intent.untap is ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE)
        return
    if intent.untap is ExtraCombatUntap.CONTROLLED_MODIFIED_CREATURES:
        _execute_modified_attack_combat(sink, intent)
        return
    if intent.untap in {ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ATTACKER,
                         ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS}:
        _execute_equipped_first_combat(sink, intent)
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
    if intent.untap is ExtraCombatUntap.CONTROLLED_KEYWORDS_MAIN_PAIR:
        _execute_controlled_keywords_main_pair(sink, intent)
        return
    if intent.untap is ExtraCombatUntap.GRANTED_COMBAT_CREATURES:
        _schedule_main_phase_combat(sink, intent)
        return
    conditional = intent.untap is ExtraCombatUntap.CONTROLLED_CREATURES_IF_OWN_COMBAT
    if not conditional:
        sink.turn_steps.require_current_combat()
    if intent.untap is not ExtraCombatUntap.SOURCE:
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
