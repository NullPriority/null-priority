from __future__ import annotations

import copy
from typing import Any, Mapping, Protocol, Sequence
from .counter_doubling import named_counter_input_snapshot
from .damage_source import DAMAGE_PREVENTION_RESULT_VERSION_FIELD
from .damage_transaction import damage_proposal_continuation_fields
from .copied_token_aura_entry import (
    COPIED_AURA_TOKEN_SELECTIONS, copied_aura_token_selections, copied_token_instruction,
)
from .errors import GameRuleError

from .aura import AuraEntryChoiceRequired, issue_aura_entry_choice
from .counter_placement import (
    CounterPlacementError,
    validate_counter_event_subjects,
)
from .replacement_effects import (
    ReplacementChoiceRequired,
    ReplacementContinuation,
    ReplacementEffect,
    ReplacementEffectError,
    ReplacementEventBatch,
    next_batch_replacement_choice,
    replacement_choice_payload,
)
from .semantic_runtime import IntentPlan, execute_intent_plan
from .replacement.immutable import thaw_value
from .mana_payment_continuations import (
    resume_mana_choice_capable_priority_action,
)
from .land_entry_coordination import (
    SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT, can_skip_unavailable_land_entry_payment,
    resume_land_entry_priority_action, validate_pending_entry_origins,
)
from .semantic_choices.counter_coordination import (
    resume_semantic_counter_completion,
    resume_semantic_intent_completion,
)
from .semantic_choices.preparation_coordination import (
    resume_semantic_preparation,
)
from .entry_counter_coordination import (
    resume_resolving_entry_replacement,
)
from .turn_counter_coordination import resume_turn_counter_replacement
from .turn_skip_model import TURN_BOUNDARY_SKIP_RESUME, TURN_START_SKIP_RESUME


_PILOT_ROLE = "pilot"


class ReplacementDecisionHost(Protocol):
    state: Any
    permissions: Any

    def _semantic_frame(
        self, item: Any, *, instruction_pointer: int
    ) -> dict[str, Any]: ...

    def _validate_semantic_frame(
        self, frame: Mapping[str, Any], item: Any
    ) -> None: ...

    def _continue_resolution(
        self,
        *,
        stack_ref: str,
        effects: Sequence[Mapping[str, Any]],
        destination: str | None,
        note: str,
        instruction_pointer: int = 0,
        entry_replacement_selections: Sequence[
            str | Mapping[str, Any]
        ] = (),
    ) -> None: ...

    def apply_effect(
        self,
        effect: Mapping[str, Any],
        *,
        actor: str,
        as_cost: bool = False,
    ) -> Any: ...

    def _apply_combat_assignments(
        self,
        assignments: Sequence[Mapping[str, Any]],
        *,
        replacement_selections: Sequence[
            str | None | Mapping[str, Any]
        ] = (),
        replacement_event_ids: Sequence[str] = (),
    ) -> bool: ...

    def _grant_priority(self, seat: str | None) -> None: ...

    def _semantic_pause_annotation(self) -> Mapping[str, Any] | None: ...

def issue_replacement_order_choice(
    host: ReplacementDecisionHost,
    *,
    item: Any,
    effect: Mapping[str, Any],
    remaining: Sequence[Mapping[str, Any]],
    destination: str | None,
    note: str,
    instruction_pointer: int,
    required: ReplacementChoiceRequired,
) -> None:
    """Suspend one semantic instruction at a seat-scoped CR 616 choice."""

    pending = required.pending
    seat = pending.choice.chooser
    context = replacement_choice_payload(pending, required.effects)
    from .token_creation_events import DistributedTokenChoiceRequired

    if isinstance(required, DistributedTokenChoiceRequired):
        history = " ".join(
            f"Earlier replacement for {creator} was {label}."
            for creator, label in required.public_history if creator != seat
        )
        if history:
            context["prompt"] = f"{history} {context['prompt']}"
    sealed_effect = copy.deepcopy(dict(effect))
    if getattr(required, "life_answers", None):
        sealed_effect["_life_answers"] = required.life_answers
    from .rules.library_bottom_results import library_bottom_input_snapshot

    bottom_input = library_bottom_input_snapshot(host, effect, actor=item.controller)
    if bottom_input is not None:
        sealed_effect["_library_bottom_input"] = bottom_input
    from .whole_hand_discard import whole_hand_input_snapshot
    hand_inputs=whole_hand_input_snapshot(host,effect,actor=item.controller)
    if hand_inputs is not None:
        sealed_effect['_whole_hand_input_snapshot']=hand_inputs
    from .random_discard import random_discard_input_snapshot
    random_hand_inputs = random_discard_input_snapshot(host, effect, actor=item.controller)
    if random_hand_inputs is not None:
        sealed_effect['_random_discard_input_snapshot'] = random_hand_inputs
    named_inputs = named_counter_input_snapshot(host, effect, actor=item.controller)
    if named_inputs is not None:
        sealed_effect["_named_counter_input_snapshot"] = named_inputs
    decision = host.permissions.issue(
        kind="replacement.order",
        role=_PILOT_ROLE,
        actors=[seat],
        allowed_actions=["choose"],
        payload_by_actor={seat: context},
        continuation={
            "stack_ref": item.ref,
            "effect": sealed_effect,
            **damage_proposal_continuation_fields(required),
            "remaining": [copy.deepcopy(dict(value)) for value in remaining],
            "destination": destination,
            "note": note,
            "instruction_pointer": instruction_pointer,
            "semantic_frame": host._semantic_frame(
                item,
                instruction_pointer=instruction_pointer,
            ),
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [
                replacement.to_dict() for replacement in required.effects
            ],
        },
    )
    decision.continuation["semantic_frame"]["pending_choice_id"] = (
        decision.decision_id
    )


def issue_combat_damage_replacement_choice(
    host: ReplacementDecisionHost,
    *,
    assignments: Sequence[Mapping[str, Any]],
    selections: Sequence[str | None | Mapping[str, Any]],
    required: ReplacementChoiceRequired,
) -> None:
    """Suspend simultaneous combat damage before any damage mutation."""

    if any(
        not (
            (isinstance(value, str) and bool(value))
            or isinstance(value, Mapping)
        )
        for value in selections
    ):
        raise ReplacementEffectError(
            "Combat replacement selections must be canonical values"
        )

    pending = required.pending
    seat = pending.choice.chooser
    context = replacement_choice_payload(pending, required.effects)
    host.permissions.issue(
        kind="replacement.order",
        role=_PILOT_ROLE,
        actors=[seat],
        allowed_actions=["choose"],
        payload_by_actor={seat: context},
        continuation={
            "replacement_resume_kind": "combat_damage",
            **damage_proposal_continuation_fields(required),
            "combat_assignments": [
                copy.deepcopy(dict(value)) for value in assignments
            ],
            "replacement_selections": list(selections),
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [
                replacement.to_dict()
                for replacement in required.effects
            ],
        },
    )


def _mana_damage_event_id(batch: ReplacementEventBatch) -> str:
    origins: set[str] = set()
    for event in batch.events:
        if event.kind == "damage":
            origins.add(event.event_id)
        raw = event.payload.get("damage_event_ids")
        if isinstance(raw, (list, tuple)):
            origins.update(str(value) for value in raw if str(value))
    if len(origins) != 1:
        raise ReplacementEffectError(
            "Mana-payment replacement continuation lost its damage event"
        )
    return next(iter(origins))


def _priority_action_cost_event_id(batch: ReplacementEventBatch) -> str:
    if len(batch.events) != 1:
        raise ReplacementEffectError(
            "Priority-action cost continuation must identify one event"
        )
    event = batch.events[0]
    from .replacement.face_status_copy import FACE_UP_COPY_EVENT

    if event.kind not in {"counter.place", "zone.change", "life.change", "mill.amount", FACE_UP_COPY_EVENT} or not event.event_id:
        raise ReplacementEffectError(
            "Priority-action cost continuation has an unsupported event"
        )
    return event.event_id


def _validate_mana_payment_frame(
    host: ReplacementDecisionHost,
    frame: Mapping[str, Any],
) -> None:
    current = {
        "active_player": host.state.active_player,
        "phase": host.state.phase,
        "step": host.state.step,
        "turn_sequence": host.state.turn_sequence,
        "priority_player": host.state.priority_player,
        "priority_epoch": host.state.priority_epoch,
        "stack_refs": [item.ref for item in host.state.stack],
    }
    if dict(frame) != current:
        raise ReplacementEffectError(
            "Mana-payment continuation state changed before resume"
        )


def _quantity_followup_plan(plan: IntentPlan) -> bool:
    from .rules.door_excess_life import FIELD as DOOR_LIFE_FIELD
    from .excess_damage import BITE_EXCESS_ELF_FIELD, EXCESS_TRAMPLE_FIELD, PERMANENT_EXCESS_TREASURE_FIELD
    from .rules.fight_excess_mana import FIGHT_EXCESS_MANA_FIELD
    from .rules.referenced_damage_shapes import ENTRY_DINOSAUR_DAMAGE_FIELD
    from .fixed_damage_set_model import DEALT_LIFE_GAIN_FIELD, TARGETED_DEALT_LIFE_GAIN_VERSION
    from .semantic_runtime.domain_intent import DomainEffectIntent
    from .semantic_runtime.earthbend_intents import EarthbendIntent
    from .rules.token_mill_repeat import TokenMillRepeatIntent
    from .source_sacrifice_model import FixedSourceSacrificeIntent
    from .rules.library_bottom_results import LibraryBottomResultIntent
    from .rules.graveyard_return_subtype_draw import ReturnGraveyardCardSubtypeDrawIntent
    from .rules.subtype_gy_return_power_life import ReturnGraveyardCardSubtypePowerLifeIntent
    from .semantic_runtime.graveyard_card_result_intent import GraveyardCardCounterLifeIntent
    from .semantic_runtime.graveyard_exile_branch_intent import GraveyardExileBranchIntent
    from .semantic_runtime.graveyard_exile_token_intent import GraveyardExileTokenIntent
    from .semantic_runtime.graveyard_exile_type_outcome_intent import GraveyardExileTypeOutcomeIntent
    from .semantic_runtime.targeted_graveyard_outcome_intent import TargetedGraveyardExileOutcomeIntent
    from .semantic_runtime.targeted_exile_token_intent import CommittedTargetExileIntent
    from .rules.exile_distributed_copy import ExileDistributedCopyIntent
    from .semantic_runtime.token_creation_intent import DistributedTokenCreationIntent
    from .semantic_runtime.zone_move_intent import ReturnedCreatureCounterIntent
    from .semantic_runtime.intents import (
        DealFixedDamageSetIntent, DestroyPermanentIntent, DestroyPermanentSetIntent, DestroyPermanentTargetsIntent,
        ImpulseAccessIntent, MillCardsIntent, MovePublicZoneSetIntent, RemoveCountersIntent, RevealEachLibraryTopIntent,
        ReturnPermanentToOwnerHandIntent,
    )
    from .impulse_access_model import REPLACEMENT_RESUMABLE_IMPULSE_VERSIONS

    from .delayed_object_model import RESOLVE_OBJECT_ACTION, SOURCE_BOUND_RETURN_OFFER, is_source_bound_creature_return
    from .rules.granted_death_role_return import is_granted_death_role_return
    from .rules.committed_mill_cards import uses_town_mill_hand_move
    from .rules.hand_entry_followup import uses_committed_hand_entry_life
    from .rules.reanimation_toughness_life import uses_returned_toughness_life
    from .rules.keyword_counter_choice import uses_reanimation_keyword_counter_choice
    from .rules.reanimation_followup import CONDITIONAL_ELF_WARRIORS_VERSION, QUALITY_VERSION, REANIMATE_OPERATION
    from .phasing_model import uses_counted_creature_phase_hold
    from .public_zone_moves import FixedMixedZoneExileSpec, MixedZoneExileScope
    from .rules.excess_damage_treasure import EXCESS_TREASURE_FIELD
    from .rules.random_graveyard_returns import RandomGraveyardReturnIntent
    from .semantic_runtime.graveyard_recycling import GraveyardRecyclingIntent
    from .rules.hand_entry_followup import uses_committed_hand_entry_draw_repeat
    from .rules.optional_death_exile_return import FIELD as OPTIONAL_DEATH_EXILE_FIELD
    from .semantic_runtime.conditional_activations import EntryCountersIntent

    return any(
        isinstance(intent, DomainEffectIntent) and intent.operation == RESOLVE_OBJECT_ACTION
        and is_source_bound_creature_return(intent.effect) and intent.effect.get("action") == SOURCE_BOUND_RETURN_OFFER
        or isinstance(intent, DomainEffectIntent) and is_granted_death_role_return(intent.effect)
        or isinstance(intent, DomainEffectIntent) and uses_town_mill_hand_move(intent.effect)
        or (isinstance(intent, DomainEffectIntent) and intent.operation == "move_if_in_zone"
            and OPTIONAL_DEATH_EXILE_FIELD in intent.effect)
        or isinstance(intent, DomainEffectIntent) and uses_committed_hand_entry_life(intent.effect)
        or isinstance(intent, DomainEffectIntent) and uses_returned_toughness_life(intent.effect)
        or isinstance(intent, DomainEffectIntent) and uses_reanimation_keyword_counter_choice(intent.effect)
        or (isinstance(intent, DomainEffectIntent) and intent.operation == REANIMATE_OPERATION
            and "due_combat_departure_v1" in intent.effect)
        or (isinstance(intent, DomainEffectIntent) and intent.operation == REANIMATE_OPERATION
            and intent.effect.get("schema_version") in {QUALITY_VERSION, CONDITIONAL_ELF_WARRIORS_VERSION})
        or isinstance(intent, DomainEffectIntent) and uses_counted_creature_phase_hold(intent.effect)
        or isinstance(intent, (EntryCountersIntent, TokenMillRepeatIntent, LibraryBottomResultIntent, EarthbendIntent, GraveyardCardCounterLifeIntent, GraveyardExileBranchIntent,
            GraveyardExileTokenIntent, GraveyardExileTypeOutcomeIntent, TargetedGraveyardExileOutcomeIntent,
            CommittedTargetExileIntent, ExileDistributedCopyIntent, ReturnedCreatureCounterIntent))
        or isinstance(intent, ReturnGraveyardCardSubtypeDrawIntent)
        or isinstance(intent, ReturnGraveyardCardSubtypePowerLifeIntent)
        or isinstance(intent, RandomGraveyardReturnIntent) and intent.selection.exile_for_cast
        or isinstance(intent, GraveyardRecyclingIntent) and intent.recycling.gain_life_for_nonlands
        or isinstance(intent, DistributedTokenCreationIntent) and (
            intent.reward_treasure_creators or bool(intent.exiled_power))
        or isinstance(intent, FixedSourceSacrificeIntent) and (
            intent.cast_participant is not None or intent.create_spirits or intent.free_subset
        )
        or isinstance(intent, ImpulseAccessIntent) and intent.schema_version in REPLACEMENT_RESUMABLE_IMPULSE_VERSIONS
        or isinstance(intent, DealFixedDamageSetIntent) and intent.gain_life_from_dealt
        or isinstance(intent, RemoveCountersIntent) and (intent.gain_life_from_removed or intent.mana_from_removed_charge)
        or (isinstance(intent, DomainEffectIntent) and intent.operation == "bounce"
            and "return_artifact_counter_version" in intent.effect)
        or isinstance(intent, ReturnPermanentToOwnerHandIntent) and (intent.draw_if_previously_controlled or intent.offer_plains_search)
        or (isinstance(intent, MovePublicZoneSetIntent) and isinstance(intent.spec, FixedMixedZoneExileSpec)
            and intent.spec.scope is MixedZoneExileScope.CONTROLLER_HAND_DRAW_AND_PLAY)
        or (
            isinstance(intent, DomainEffectIntent)
            and intent.operation == "damage"
            and (intent.effect.get(DEALT_LIFE_GAIN_FIELD) == TARGETED_DEALT_LIFE_GAIN_VERSION
                 or EXCESS_TREASURE_FIELD in intent.effect or PERMANENT_EXCESS_TREASURE_FIELD in intent.effect
                 or intent.effect.get(DOOR_LIFE_FIELD) == 1
                 or intent.effect.get(EXCESS_TRAMPLE_FIELD) == 1
                 or intent.effect.get(ENTRY_DINOSAUR_DAMAGE_FIELD) == 1)
        )
        or (
            isinstance(intent, DomainEffectIntent)
            and intent.operation == "creature_power_damage"
            and (intent.effect.get(FIGHT_EXCESS_MANA_FIELD) == 1 or intent.effect.get(BITE_EXCESS_ELF_FIELD) == 1)
        )
        or isinstance(intent, DomainEffectIntent) and uses_committed_hand_entry_draw_repeat(intent.effect)
        or (
            isinstance(intent, (DestroyPermanentIntent, DestroyPermanentSetIntent, DestroyPermanentTargetsIntent,
                                MillCardsIntent, MovePublicZoneSetIntent, RevealEachLibraryTopIntent))
            and intent.followup is not None
        )
        for intent in plan.intents
    )


def _execute_quantity_followup(host, plan, remaining):
    from .conditional_exile_return import defer_conditional_cost_returns
    from .rules.committed_quantity_followups import CommittedQuantityFollowup

    with defer_conditional_cost_returns() as waiting:
        result = execute_intent_plan(host, plan)
    if not isinstance(result, CommittedQuantityFollowup):
        raise ReplacementEffectError("Counted action did not produce its committed result")
    effects = tuple(thaw_value(effect) for effect in result.effects)
    return (*effects, *remaining), waiting


def apply_effect_with_replacement_choice(
    host: ReplacementDecisionHost,
    item: Any,
    effect: Mapping[str, Any],
    continuation: tuple[
        Sequence[Mapping[str, Any]], str | None, str, int
    ],
    *,
    plan: IntentPlan | None = None,
) -> bool:
    """Execute one legacy or typed effect, suspending at replacement choice."""

    remaining, destination, note, instruction_pointer = continuation
    if plan is not None and item.kind in {"triggered_ability", "triggered_ability_copy"}:
        from dataclasses import replace
        from .semantic_runtime.triggered_token_movement import seal_triggered_token_move_intents

        plan = replace(plan, intents=seal_triggered_token_move_intents(host, item, plan.intents))
    if COPIED_AURA_TOKEN_SELECTIONS in item.context:
        if not copied_token_instruction(effect):
            raise GameRuleError("Copied Aura token selections require their resolving copy recipe")
        copied_aura_token_selections(item, instruction_pointer=instruction_pointer)
    from .effect_runtime.life_total_setting import LifeRecipientRequired
    from .composition_order_model import CompositionOrderChoiceRequired
    from .transform_order_model import TransformTimestampOrderRequired
    from .transform_timestamp_order import issue_transform_resolution_order
    from .composition_ordering import composition_resolution_actor,issue_composition_order_choice
    from .resolving_library_exile import resolving_library_exile_source
    from .rules.attached_copy_payment import FALLBACK_FIELD, committed_copy_fallback
    from .rules.unique_enchantment_copy import (
        authorize_unique_enchantment_copy,
        committed_unique_copy_followup,
        marks_unique_enchantment_copy,
    )
    from .rules.linked_death_token_copy import (
        EXILE as LINKED_DEATH_COPY_EXILE, RETURN as LINKED_DEATH_COPY_RETURN,
        commit_linked_death_copy, return_linked_death_token_cards,
    )

    committed_followup = False
    result = None
    try:
        with composition_resolution_actor(item.controller), resolving_library_exile_source(host, item):
            from .rules.announced_token_sweep import TOKEN_SWEEP_FIELD, create_tokens_for_sweep

            if TOKEN_SWEEP_FIELD in effect:
                try:
                    remaining = (*create_tokens_for_sweep(host, item, effect), *remaining)
                except ValueError as exc:
                    raise GameRuleError(str(exc)) from exc
                committed_followup = True
            elif marks_unique_enchantment_copy(effect):
                authorize_unique_enchantment_copy(host, item, effect)
                created = (host.apply_effect(effect, actor=item.controller, as_cost=False) if plan is None
                           else execute_intent_plan(host, plan))
                tail = committed_unique_copy_followup(host, item, effect, created)
                if tail:
                    remaining = (*tail, *remaining)
                    committed_followup = True
            elif FALLBACK_FIELD in effect:
                fallback = committed_copy_fallback(effect, player=item.controller)
                created = (host.apply_effect(effect, actor=item.controller, as_cost=False) if plan is None
                           else execute_intent_plan(host, plan))
                if not isinstance(created, (list, tuple)) or any(type(ref) is not str or not ref for ref in created):
                    raise GameRuleError("Copy fallback requires the committed token references")
                if not created:
                    remaining = (fallback, *remaining)
                    committed_followup = True
            elif effect.get("op") == LINKED_DEATH_COPY_EXILE:
                remaining = (*commit_linked_death_copy(host, item, effect), *remaining)
                committed_followup = True
            elif effect.get("op") == LINKED_DEATH_COPY_RETURN:
                return_linked_death_token_cards(host, item, effect)
            elif plan is None:
                result = host.apply_effect(effect, actor=item.controller, as_cost=False)
            elif _quantity_followup_plan(plan):
                from .conditional_exile_return import return_deferred_source_departures

                remaining, waiting = _execute_quantity_followup(host, plan, remaining)
                committed_followup = True
                return_deferred_source_departures(host, waiting)
            else:
                result = execute_intent_plan(host, plan)
    except TransformTimestampOrderRequired as required:
        issue_transform_resolution_order(host,item,required,effect,remaining,destination,note,instruction_pointer)
        return False
    except LifeRecipientRequired as required:
        _issue_life_team(host, item, effect, continuation, required)
        return False
    except CompositionOrderChoiceRequired as required:
        issue_composition_order_choice(host,item,required,effect,remaining,destination,note,instruction_pointer)
        return False
    except ReplacementChoiceRequired as required:
        from .conditional_exile_return import ConditionalReturnChoiceRequired, issue_owner_hand_return_resolution
        if isinstance(required, ConditionalReturnChoiceRequired):
            if issue_owner_hand_return_resolution(host, item, required, remaining=remaining,
                    destination=destination, note=note, instruction_pointer=instruction_pointer):
                return False
            effect = required.return_effect()
        issue_replacement_order_choice(
            host,
            item=item,
            effect=effect,
            remaining=remaining,
            destination=destination,
            note=note,
            instruction_pointer=instruction_pointer,
            required=required,
        )
        return False
    except AuraEntryChoiceRequired as required:
        from .copied_token_aura_entry import CopiedAuraTokenChoiceRequired, issue_copied_aura_token_choice
        if isinstance(required, CopiedAuraTokenChoiceRequired):
            issue_copied_aura_token_choice(host, item=item, effect=effect, remaining=remaining,
                destination=destination, note=note, instruction_pointer=instruction_pointer, required=required)
            return False
        from .conditional_exile_return import ConditionalReturnAuraChoiceRequired, issue_conditional_aura_choice
        if isinstance(required,ConditionalReturnAuraChoiceRequired):
            issue_conditional_aura_choice(host,required,{'stack_ref':item.ref,'remaining':list(remaining),
                'destination':destination,'note':note,'instruction_pointer':instruction_pointer,
                'semantic_frame':host._semantic_frame(item,instruction_pointer=instruction_pointer)})
            return False
        issue_aura_entry_choice(
            host,
            item=item,
            effect=effect,
            remaining=remaining,
            destination=destination,
            note=note,
            instruction_pointer=instruction_pointer,
            required=required,
        )
        return False
    from .rules.death_battlefield_return import CommittedDeathEquipmentFollowup

    if isinstance(result, CommittedDeathEquipmentFollowup) and result.effects:
        remaining = (*(thaw_value(value) for value in result.effects), *remaining)
        committed_followup = True
    can_continue = item in host.state.stack and host._semantic_pause_annotation() is None
    if committed_followup and can_continue:
        host._continue_resolution(
            stack_ref=item.ref, effects=list(remaining), destination=destination,
            note=note, instruction_pointer=instruction_pointer + 1,
        )
    return can_continue and not committed_followup


def _replacement_selection(
    response: Mapping[str, Any],
    pending: Any,
    *,
    error_type: type[Exception],
) -> str | Mapping[str, Any]:
    selected = response.get("replacement")
    if not isinstance(selected, str) or not selected:
        raise error_type("A replacement effect selection is required")
    selected_event = response.get("replacement_event")
    if pending.event_order_options:
        if (
            not isinstance(selected_event, str)
            or selected_event not in pending.event_order_options
        ):
            raise error_type(
                "A currently available simultaneous event must be selected"
            )
    elif selected_event is not None:
        raise error_type(
            "This replacement choice does not accept an event selection"
        )
    selected_choice=dict(pending.event_choices).get(selected_event,pending.choice)
    if selected not in selected_choice.legal_selections:
        raise error_type("Selected replacement is not currently available for this event")
    allocation = response.get("prevention_allocation")
    objects = None
    if "replacement_objects" in response:
        from .replacement.operations import entry_object_references

        try:
            objects = entry_object_references(response["replacement_objects"], wire=True)
        except ReplacementEffectError as exc:
            raise error_type(str(exc)) from exc
        if allocation is not None or selected.startswith("decline:"):
            raise error_type("An object choice cannot accompany a decline or prevention allocation")
    allocation_choice = next(
        (
            value
            for value in pending.prevention_allocations
            if value.effect_id == selected
        ),
        None,
    )
    if allocation_choice is None:
        if allocation is not None:
            raise error_type(
                "This replacement does not accept a prevention allocation"
            )
        if objects is not None:
            return {'effect_id':selected,'objects':list(objects),**({'event_id':selected_event} if selected_event is not None else {})}
        return (
            {"effect_id": selected, "event_id": selected_event}
            if selected_event is not None
            else selected
        )
    if allocation is None and allocation_choice.allocation_required:
        raise error_type(
            "The prevention amount must be divided among damage events"
        )
    if allocation is not None and not isinstance(allocation, Mapping):
        raise error_type("Prevention allocation must be an object")
    if allocation is not None:
        return {
            "effect_id": selected,
            "allocation": dict(allocation),
            **(
                {"event_id": selected_event}
                if selected_event is not None
                else {}
            ),
        }
    return (
        {"effect_id": selected, "event_id": selected_event}
        if selected_event is not None
        else selected
    )


def _bind_entry_card_name_choice(host, effects, response, selection, *, error_type):
    from .entry_designations import entry_card_name_operation, resolve_entry_card_name

    selected = selection if isinstance(selection, str) else selection["effect_id"]
    matches = [effect for effect in effects if effect.effect_id == selected]
    if len(matches) > 1 and any(entry_card_name_operation(item) for item in matches):
        raise error_type("Ambiguous replacement effect identity")
    operation = entry_card_name_operation(matches[0]) if matches else None
    submitted = response.get("card_name")
    if operation is None:
        if submitted is not None:
            raise error_type("This replacement does not accept a card name")
        return selection
    try:
        name = resolve_entry_card_name(host.card_db, submitted, nonland=operation.nonland)
    except (TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc
    raw = {"effect_id": selection} if isinstance(selection, str) else dict(selection)
    return {**raw, "card_name": name}


def _resume_combat_replacement(
    host: ReplacementDecisionHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
) -> None:
    waiting = host._apply_combat_assignments(
        restored.thaw_combat_assignments(),
        replacement_selections=[
            *restored.replacement_selections,
            selection,
        ],
        replacement_event_ids=restored.damage_proposal_ids or [
            event.event_id
            for event in restored.batch.events
            if event.kind == "damage"
        ],
    )
    if not waiting:
        host._grant_priority(host.state.active_player)


def _resume_mana_replacement(
    host: ReplacementDecisionHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    from .rules.casting.whole_zone_cost_frame import WHOLE_ZONE_COST_FRAME_FIELD, WholeZoneCostFrame

    try:
        _validate_mana_payment_frame(host, restored.thaw_priority_frame())
        response = restored.thaw_priority_response()
        from .semantic_runtime.graveyard_exile import direct_token_event_id, direct_token_is_pending

        token_id = direct_token_event_id(restored.batch) if direct_token_is_pending(restored.batch) else None
        if WHOLE_ZONE_COST_FRAME_FIELD in response and (
            token_id or all(event.kind == "zone.change" for event in restored.batch.events)
        ):
            frame = WholeZoneCostFrame.from_dict(response[WHOLE_ZONE_COST_FRAME_FIELD])
            response[WHOLE_ZONE_COST_FRAME_FIELD] = frame.append_selection(selection).to_dict()
            resume_mana_choice_capable_priority_action(
                host, seat=restored.priority_seat, action=restored.priority_action, response=response,
            )
            return
        if token_id:
            event_id = token_id
        elif restored.priority_action == "combat_block_payment" and restored.resume_kind == "priority_action_cost":
            from .rules.opponent_block_control import block_payment_mana_event_id

            pending = next_batch_replacement_choice(restored.batch, restored.effects)
            if pending is None or pending.event_order_options:
                raise ReplacementEffectError("Delegated blocker payment lost its selected event")
            event = restored.batch.events[pending.event_index]
            event_id = block_payment_mana_event_id(event, response)
            if event.kind == "zone.change" and not isinstance(selection, str):
                if set(selection) != {"effect_id", "event_id"} or selection["event_id"] != event.event_id:
                    raise ReplacementEffectError("Delegated blocker mana sacrifice selected the wrong event")
                selection = selection["effect_id"]
        else:
            event_id = (
                (restored.damage_proposal_ids or (_mana_damage_event_id(restored.batch),))[0]
                if restored.resume_kind == "mana_payment"
                else _priority_action_cost_event_id(restored.batch)
                if len(restored.batch.events) == 1
                else _counted_activation_cost_event_id(restored)
            )
    except ReplacementEffectError as exc:
        raise error_type(str(exc)) from exc
    if not token_id and restored.priority_action == 'activate' and len(restored.batch.events) > 1:
        pending = next_batch_replacement_choice(restored.batch, restored.effects)
        if pending is None or pending.event_order_options or type(selection) is not str:
            raise error_type('Counted activation replacement choice disappeared')
        event = restored.batch.events[pending.event_index]
        sequence = response.get('_counted_cost_replacement_sequence', [])
        if not isinstance(sequence, (list, tuple)):
            raise error_type('Counted activation replacement sequence is malformed')
        response['_counted_cost_replacement_sequence'] = [
            *sequence, {'object_ref': event.payload['object_ref'], 'selection': selection},
        ]
        resume_mana_choice_capable_priority_action(
            host, seat=restored.priority_seat, action=restored.priority_action, response=response,
        )
        return
    raw_journal = response.get("_mana_replacement_selections") or {}
    if not isinstance(raw_journal, Mapping):
        raise error_type("Mana-payment replacement journal is malformed")
    journal: dict[str, list[Any]] = {}
    for key, values in raw_journal.items():
        if not isinstance(key, str) or not isinstance(values, (list, tuple)):
            raise error_type("Mana-payment replacement journal is malformed")
        journal[key] = [thaw_value(value) for value in values]
    journal.setdefault(event_id, []).append(selection)
    response["_mana_replacement_selections"] = journal
    resume_mana_choice_capable_priority_action(
        host,
        seat=restored.priority_seat,
        action=restored.priority_action,
        response=response,
    )


def _counted_activation_cost_event_id(restored: ReplacementContinuation) -> str:
    """Resume only the current replacement within a decoded exact cost batch."""
    if restored.priority_action != 'activate' or any(
        event.kind != 'zone.change' for event in restored.batch.events
    ):
        raise ReplacementEffectError('Only counted activation costs have multiple cost events')
    pending = next_batch_replacement_choice(restored.batch, restored.effects)
    if pending is None or pending.choice.chooser != restored.priority_seat:
        raise ReplacementEffectError('Counted activation replacement choice disappeared')
    return pending.event_id


def _resume_land_entry_replacement(
    host: ReplacementDecisionHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    try:
        _validate_mana_payment_frame(host, restored.thaw_priority_frame())
        response = restored.thaw_priority_response()
    except ReplacementEffectError as exc:
        raise error_type(str(exc)) from exc
    validate_pending_entry_origins(host.state, restored.batch, error_type=error_type)
    if selection == SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT:
        response["pay_life"] = False
        resume_land_entry_priority_action(host, seat=restored.priority_seat, response=response, selections=())
        return
    resume_land_entry_priority_action(
        host,
        seat=restored.priority_seat,
        response=response,
        selections=[
            *(thaw_value(value) for value in restored.replacement_selections),
            selection,
        ],
    )


def _resume_semantic_replacement(
    host: ReplacementDecisionHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    stack_ref = restored.stack_ref
    item = next(
        (
            candidate
            for candidate in host.state.stack
            if candidate.ref == stack_ref
        ),
        None,
    )
    if item is None:
        raise error_type(
            "Replacement continuation stack object no longer exists"
        )
    host._validate_semantic_frame(restored.thaw_semantic_frame(), item)
    from .effect_runtime.cast_spell_suspend import bind_suspension_counter_choice

    current_effect = restored.thaw_effect()
    from .semantic_choices.manifest import resume_shuffled_pile

    if resume_shuffled_pile(host, item, restored, current_effect, selection):
        return
    try:
        replay = bind_suspension_counter_choice(host, item, current_effect, selection, restored.batch.events)
        if replay is None:
            validate_counter_event_subjects(host, restored.batch.events)
        else:
            selection = replay
    except CounterPlacementError as exc:
        raise error_type(str(exc)) from exc
    life_answers = current_effect.pop("_life_answers", None)
    from .rules.library_bottom_results import library_bottom_input_snapshot

    bottom_input = current_effect.pop("_library_bottom_input", None)
    if library_bottom_input_snapshot(host, current_effect, actor=item.controller) != bottom_input:
        raise error_type("The bottom card changed before replacement resume")
    from .whole_hand_discard import whole_hand_input_snapshot
    hand_snapshot=current_effect.pop('_whole_hand_input_snapshot',None)
    hand_current=whole_hand_input_snapshot(host,current_effect,actor=item.controller)
    if hand_current is not None and hand_current!=hand_snapshot:
        raise error_type('Whole-hand membership changed before replacement resume')
    from .random_discard import random_discard_input_snapshot
    random_hand_snapshot = current_effect.pop('_random_discard_input_snapshot', None)
    random_hand_current = random_discard_input_snapshot(host, current_effect, actor=item.controller)
    if random_hand_current is not None and random_hand_current != random_hand_snapshot:
        raise error_type('Random-discard membership changed before replacement resume')
    snapshot=current_effect.pop('_named_counter_input_snapshot',None)
    current=named_counter_input_snapshot(host,current_effect,actor=item.controller)
    if current is not None and current!=snapshot:
        raise error_type('Named-counter quantity or membership changed before replacement resume')
    current_effect["_replacement_selections"] = [
        *list(current_effect.get("_replacement_selections") or []),
        selection,
    ]
    damage_event_ids = list(restored.damage_proposal_ids) or [
        event.event_id
        for event in restored.batch.events
        if event.kind == "damage"
    ]
    if damage_event_ids:
        current_effect["_replacement_event_ids"] = damage_event_ids
    from .effect_runtime.life_total_setting import retry_recipients
    with retry_recipients(host, life_answers):
        host._continue_resolution(
            stack_ref=stack_ref,
            effects=[current_effect, *restored.thaw_remaining()],
            destination=restored.destination,
            note=restored.note,
            instruction_pointer=restored.instruction_pointer,
        )


def _scope_replayed_event_choice(host, restored, pending, selection):
    from .rules.repeated_apnap_payment import is_payment_round

    if restored.resume_kind == "semantic":
        from .rules.cast_spell_suspend import EXTERNAL_VERSIONS, FIELD

        effect = restored.thaw_effect()
        if (effect.get("op") == "exile" and type(effect.get(FIELD)) is int
                and effect[FIELD] in EXTERNAL_VERSIONS):
            fields = {"effect_id": selection} if isinstance(selection, str) else dict(selection)
            return {**fields, "event_id": fields.get("event_id", pending.event_id)}
    if restored.resume_kind == "semantic" and is_payment_round(restored.thaw_effect()):
        fields = {"effect_id": selection} if isinstance(selection, str) else dict(selection)
        return {**fields, "event_id": fields.get("event_id", pending.event_id)}
    if (restored.resume_kind == 'semantic_intent_completion'
            and restored.semantic_intent_kind == 'graveyard_library_cost_batch'):
        fields = {'effect_id': selection} if isinstance(selection, str) else dict(selection)
        return {**fields, 'event_id': fields.get('event_id', pending.event_id)}
    if (
        getattr(host.state, "effect_destruction_replacement_version", None) != 1
        or restored.resume_kind not in {"semantic", "semantic_preparation", "semantic_intent_completion"}
    ):
        return selection
    fields = {"effect_id": selection} if isinstance(selection, str) else dict(selection)
    event_id = fields.get("event_id", pending.event_id)
    if any(
        event.event_id == event_id and event.kind == "permanent.destroy"
        for event in restored.batch.events
    ):
        return {**fields, "event_id": event_id}
    return selection


def _validate_entry_resume(
    host: ReplacementDecisionHost,
    batch: ReplacementEventBatch,
    effects: tuple[ReplacementEffect, ...],
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    from .zone_devour import validate_devour_resume
    from .entry_results import validate_pending_amplify_reveals
    from .rules.graveyard_entry_copy import validate_graveyard_copy_resume
    validate_devour_resume(host, batch, effects, selection, error_type=error_type)
    validate_graveyard_copy_resume(host, batch, effects, selection, error_type=error_type)
    from .rules.linked_graveyard_entry import validate_linked_graveyard_resume

    validate_linked_graveyard_resume(host, batch, effects, selection, error_type=error_type)
    validate_pending_amplify_reveals(host, batch, effects, selection, error_type=error_type)


def complete_replacement_order_choice(
    host: ReplacementDecisionHost,
    decision: Any,
    *,
    error_type: type[Exception],
) -> None:
    """Validate and append one exact replacement choice before resuming."""

    seat = decision.actors[0]
    response = decision.responses[seat]
    continuation = decision.continuation
    if "life_team" in continuation:
        _resume_life_team(host, decision, seat, response)
        return
    try:
        restored = ReplacementContinuation.from_dict(continuation)
    except ReplacementEffectError as exc:
        raise error_type(str(exc)) from exc
    from .rules.entry_return_capability_shapes import ARTIFACT_RETURN_VERSION_FIELD

    if (restored.effect is not None and ARTIFACT_RETURN_VERSION_FIELD in restored.effect
            and set(response) - {"action", "label", "choice_schema", "replacement", "replacement_event"}):
        raise error_type("The return replacement accepts only the offered destination choice")
    if restored.damage_proposal_ids and getattr(host.state, DAMAGE_PREVENTION_RESULT_VERSION_FIELD, None) != 1:
        raise error_type("The damage replacement record is missing its execution version")
    batch = restored.batch
    effects = restored.effects
    pending = next_batch_replacement_choice(batch, effects)
    if pending is None or pending.choice.chooser != seat:
        raise error_type(
            "Replacement continuation no longer requires this chooser"
        )
    if response.get("replacement") == SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT:
        if not can_skip_unavailable_land_entry_payment(host.state, restored, seat):
            raise error_type("The payment recovery choice is unavailable")
        _resume_land_entry_replacement(host, restored, SKIP_UNAVAILABLE_LAND_ENTRY_PAYMENT, error_type=error_type)
        return
    from .entry_designations import implicit_entry_card_name_selection

    response = implicit_entry_card_name_selection(response, pending, effects)
    selection = _replacement_selection(
        response, pending, error_type=error_type
    )
    selection = _bind_entry_card_name_choice(host, effects, response, selection, error_type=error_type)
    selection = _scope_replayed_event_choice(host, restored, pending, selection)
    from .semantic_runtime.graveyard_exile import scope_direct_token_selection

    selection = scope_direct_token_selection(batch, selection)
    from .semantic_runtime.zone_life_followup import zone_life_is_pending

    if zone_life_is_pending(batch):
        if type(selection) is not str or len(batch.events) != 1:
            raise error_type("A selected zone life result requires one scoped replacement choice")
        selection = {"effect_id": selection, "event_id": batch.events[0].event_id}
    _validate_entry_resume(host, batch, effects, selection, error_type=error_type)
    if restored.resume_kind=='opening_hand_entry':
        from .opening_hand import resume_opening_hand_replacement
        resume_opening_hand_replacement(host,restored,selection)
        return
    if restored.resume_kind == "scheduled_draw_result":
        from .drawing.scheduled_draw_coordination import resume_scheduled_draw_replacement

        resume_scheduled_draw_replacement(host, restored, selection, error_type=error_type)
        return
    if restored.resume_kind == "draw_library_choice_move":
        from .drawing.library_choice_coordination import resume_library_choice_movement

        resume_library_choice_movement(host, restored, selection, error_type=error_type)
        return
    if restored.resume_kind == "draw_dredge_mill":
        from .drawing.coordinator import resume_dredge_mill_replacement

        resume_dredge_mill_replacement(host, restored, selection, error_type=error_type)
        return
    if restored.resume_kind == "special_discard":
        from .rules.action_catalog import resume_special_discard

        resume_special_discard(host, restored, selection, error_type=error_type)
        return
    if restored.resume_kind == "draw_discard_or_mill":
        from .drawing.discard_coordination import resume_draw_discard_replacement

        resume_draw_discard_replacement(host, restored, selection, error_type=error_type)
        return
    if restored.resume_kind == 'conditional_return':
        from .conditional_exile_return import resume_conditional_return
        resume_conditional_return(host,restored,selection)
        return
    if restored.resume_kind in {"state_based_destruction", "state_based_zone_change"}:
        from .state_based_replacement_coordination import resume_state_based_replacement
        resume_state_based_replacement(host, restored, selection, error_type=error_type)
        return
    if restored.resume_kind == "combat_damage":
        if (batch.events and not restored.damage_proposal_ids
                and all(event.kind == "damage" for event in batch.events)):
            from .damage_prevention import validate_pending_damage_modifiers
            validate_pending_damage_modifiers(host, effects, error_type=error_type)
        _resume_combat_replacement(host, restored, selection)
        return
    if restored.resume_kind == "combat_token_aftermath":
        from .rules.combat_prevention_tokens import resume_combat_prevention_tokens

        resume_combat_prevention_tokens(host, restored, selection)
        return
    if restored.resume_kind in {"mana_payment", "priority_action_cost", "face_up_copy"}:
        _resume_mana_replacement(
            host, restored, selection, error_type=error_type
        )
        return
    if restored.resume_kind == "land_entry":
        _resume_land_entry_replacement(
            host, restored, selection, error_type=error_type
        )
        return
    if restored.resume_kind == "semantic_counter_completion":
        resume_semantic_counter_completion(
            host,
            restored,
            selection,
            error_type=error_type,
        )
        return
    if restored.resume_kind == "semantic_intent_completion":
        resume_semantic_intent_completion(
            host,
            restored,
            selection,
            error_type=error_type,
        )
        return
    if restored.resume_kind == "semantic_preparation":
        resume_semantic_preparation(
            host,
            restored,
            selection,
            error_type=error_type,
        )
        return
    if restored.resume_kind == "resolving_entry":
        resume_resolving_entry_replacement(
            host,
            restored,
            selection,
            error_type=error_type,
        )
        return
    if restored.resume_kind == "turn_counter_action":
        resume_turn_counter_replacement(
            host,
            restored,
            selection,
            error_type=error_type,
        )
        return
    if restored.resume_kind == TURN_START_SKIP_RESUME:
        from .turn_skip_replacements import resume_turn_start_skip

        resume_turn_start_skip(host, restored, selection, error_type=error_type)
        return
    if restored.resume_kind == TURN_BOUNDARY_SKIP_RESUME:
        from .turn_skip_replacements import resume_turn_boundary_skip
        resume_turn_boundary_skip(host, restored, selection, error_type=error_type)
        return
    _resume_semantic_replacement(
        host, restored, selection, error_type=error_type
    )


def _issue_life_team(host, item, effect, continuation, required):
    from .effect_runtime.life_total_setting import _signature

    remaining, destination, note, pointer = continuation
    prompt = required.prompt
    if (effect.get("op") != "set_life_total" or effect.get("scope") != "all_active_players"
            or prompt.actor != item.controller):
        raise GameRuleError("Unexpected team life instruction")
    # The first APNAP member submits the team's collective choice.
    seat = prompt.members[0]
    context = {
        "chooser": seat, "prompt": "Choose the member of your team affected by the life setting.",
        "options": [{"id": s, "label": s} for s in prompt.members],
        "legal_actions": [{"id": "choose", "action": "choose", "label": "Choose team member",
                           "choice_schema": {"replacement": {"legal_values": list(prompt.members)}}}],
    }
    decision = host.permissions.issue(
        kind="replacement.order", role=_PILOT_ROLE, actors=[seat], allowed_actions=["choose"],
        payload_by_actor={seat: context},
        continuation={"stack_ref": item.ref, "effect": thaw_value(effect),
                      "remaining": [thaw_value(row) for row in remaining],
                      "destination": destination, "note": note, "instruction_pointer": pointer,
                      "semantic_frame": host._semantic_frame(item, instruction_pointer=pointer),
                      "life_team": _signature(prompt), "answers": required.answers},
    )
    decision.continuation["semantic_frame"]["pending_choice_id"] = decision.decision_id


def _resume_life_team(host, decision, seat, response):
    from .effect_runtime.life_total_setting import retry_recipients

    data = decision.continuation
    prompt = data["life_team"]
    item = next((i for i in host.state.stack if i.ref == data["stack_ref"]), None)
    chosen = response.get("replacement")
    if (item is None or item.controller != prompt["actor"]
            or data["effect"].get("op") != "set_life_total"
            or data["effect"].get("scope") != "all_active_players"
            or len(decision.actors) != 1 or seat != prompt["members"][0]
            or type(chosen) is not str or chosen not in prompt["members"]
            or set(response) - {"action", "action_id", "choice_schema", "replacement"}
            or response.get("action", "choose") != "choose"):
        raise GameRuleError("Invalid team life response")
    host._validate_semantic_frame(data["semantic_frame"], item)
    answers = [*data["answers"], dict(prompt=prompt, chooser=seat, recipient=chosen)]
    with retry_recipients(host, answers):
        host._continue_resolution(
            stack_ref=item.ref, effects=[data["effect"], *data["remaining"]],
            destination=data["destination"], note=data["note"],
            instruction_pointer=data["instruction_pointer"],
        )
