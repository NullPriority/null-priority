from __future__ import annotations

"""Current untap permission and controller-step participation rules."""

from ..untap_restraint_model import AttachedUntapRestraintSpec
from ..source_untap_rule_model import ResolvedSourceUntapRestraint
from ..object_predicate import ObjectQuerySpec
from ..untap_step import UntapStepParticipation,UntapInstruction,UntapSubjectRelation,UntapTurnRelation


def current_attached_untap_restraints(host,card=None):
    reader=getattr(host,'_effective_ability_fragments',None)
    if reader is None:return ()
    result=[]
    for source in sorted(host.state.cards.values(),key=lambda value:value.ref):
        target=host.state.cards.get(getattr(source,'attached_to',None))
        if (source.zone!='battlefield' or source.phased_out or target is None
                or target.zone!='battlefield' or target.phased_out or card is not None and target.object_id!=card.object_id):continue
        for index,spec in enumerate(reader(source)):
            if not isinstance(spec,AttachedUntapRestraintSpec):continue
            types=host._type_parts(host._effective_card_data(target)['type_line'])[0]
            if not set(spec.types_all)<=set(types):continue
            result.append((source,target,index,spec))
    return tuple(result)


def untap_is_permitted(host,card):
    if getattr(card, 'counters', {}).get('stun', 0):
        from ..semantic_runtime.counter_permissions import removal_prohibited
        if removal_prohibited(host, card, 'stun'):
            return False
    return not any(spec.mode=='all_untaps' for _source,_target,_index,spec in current_attached_untap_restraints(host,card))


def attached_restraint_step_participations(host):
    return tuple(UntapStepParticipation(
        participation_id=f'attached-untap:{source.logical_object_id}:{index}',
        source_object_id=source.object_id,source_ref=source.ref,source_controller=source.controller,
        instruction=UntapInstruction.PROHIBIT,subject_relation=UntapSubjectRelation.ATTACHED_OBJECT,
        turn_relation=UntapTurnRelation.ANY if spec.mode=='all_untaps' else UntapTurnRelation.SUBJECT_CONTROLLER,
        predicate=ObjectQuerySpec(zones=('battlefield',),types_all=spec.types_all),subject_object_id=target.object_id)
        for source,target,index,spec in current_attached_untap_restraints(host))


def commit_source_untap_restraint(host, pending, subjects):
    if pending.source is None or not subjects:
        return
    from ..continuous_effect_state import commit_continuous_effect
    from ..control_effects import prepare_controlled_source_untap_duration, prepare_tapped_source_duration

    controller = pending.duration_controller
    if controller is None:
        history = prepare_tapped_source_duration(
            host.state, pending.source, pending.history, pending.resolution_timestamp,
        )
    else:
        history = prepare_controlled_source_untap_duration(
            host.state, pending.source, pending.history, pending.resolution_timestamp, controller,
        )
    if history is not None:
        commit_continuous_effect(host.state, ResolvedSourceUntapRestraint(
            effect_id=host._next_ref("CE"), timestamp=host._next_zone_timestamp(),
            duration_source=pending.source, duration_history=history, locked_objects=subjects,
            duration_controller=controller,
        ))


def resolved_restraint_step_participations(host):
    from ..control_effects import source_untap_restraint_is_current
    from ..maximum_hand_size import collect_game_rule_effects

    for entry in collect_game_rule_effects(host.state.continuous_effects or ()):
        if entry.kind != "source_untap_restraint":
            continue
        effect = entry.spec
        if not source_untap_restraint_is_current(host.state, effect):
            continue
        source = host.state.cards[effect.source_id]
        for subject in effect.locked_objects:
            card = host.state.cards.get(subject.object_id)
            if card is None or card.logical_object_id != subject.logical_object_id or card.zone != "battlefield" or card.phased_out:
                continue
            yield UntapStepParticipation(
                participation_id=f"{effect.effect_id}:{subject.object_id}",
                source_object_id=source.object_id, source_ref=source.ref, source_controller=source.controller,
                instruction=UntapInstruction.PROHIBIT, subject_relation=UntapSubjectRelation.LOCKED_OBJECT,
                turn_relation=UntapTurnRelation.SUBJECT_CONTROLLER,
                predicate=ObjectQuerySpec(zones=("battlefield",)), subject_object_id=subject.object_id,
            )
