from __future__ import annotations

"""Commit a typed simultaneous-movement intent through the canonical zone port."""

from dataclasses import dataclass, replace
from typing import Any
from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
from ..semantic_runtime.zone_move_intent import (
    FrontFaceGraveyardCreatureReturnIntent, SacrificeReturnMove,
    GroupedLibraryLandReturnIntent,
    ReturnedCreatureCounterIntent,
    LinkedGraveyardManaExileIntent,
)
from ..rules.committed_quantity_followups import CommittedQuantityFollowup, token_followup_from_committed_controllers
from ..semantic_runtime.targeted_exile_token_intent import (
    CommittedTargetExileIntent, OpponentExileDrawIntent, TargetedExileTokensIntent,
)
from ..semantic_runtime.targeted_power_sacrifice_life_intent import TargetedPowerSacrificeLifeIntent
from ..semantic_runtime.counted_sacrifice_token_intent import CountedSacrificeIntent, CountedSacrificeTokenIntent
from ..rules.counted_sacrifice_tokens import committed_sacrifice_count, token_followup_after_sacrifices
from ..rules.any_number_sacrifice import resolve_any_number_sacrifice_followup
from ..rules.committed_sacrifice_permanent_return import (
    GROUPED_RETURN_COMMIT_VERSIONS, capture_controller_sacrifice, committed_permanent_return,
)
from ..rules.targeted_power_sacrifice_life import capture_sacrifice_life_amount, committed_sacrifice_life_amount


def _commit_physical_movement(host, intent, changes, prepared):
    from ..composition_departure_batch import PreparedCompositionDepartureBatch
    from ..composition_departure_commit import commit_prepared_composition_departures
    from ..errors import GameRuleError
    from ..zone_transitions import ZoneTransitionOwner

    if (
        not isinstance(prepared, PreparedCompositionDepartureBatch) or prepared.orders is None
        or tuple(changes) != prepared.changes or prepared.reason != intent.reason
        or any(
            group.actor != intent.actor or group.subject.transition_kind != intent.transition_kind.value
            for group in prepared.groups
        )
    ):
        raise GameRuleError("APNAP physical departures changed before the movement could commit")
    return commit_prepared_composition_departures(ZoneTransitionOwner(host), prepared)


def _graveyard_creature_front_faces(host, cards) -> dict[str, str]:
    """Seal any MDFC's lawful front before entry replacements are measured."""
    from ..errors import GameRuleError

    faces = {}
    for card in cards:
        record = host.card_record(card)
        if record is None or not card.is_card_object:
            raise GameRuleError("Graveyard creature entry requires the original card record")
        if record.layout != "modal_dfc":
            continue
        face = record.faces[0] if record.faces else {}
        name = face.get("name")
        types, _, _ = host._type_parts(str(face.get("type_line") or ""))
        if type(name) is not str or not name or "creature" not in types:
            raise GameRuleError("A returned modal card requires its printed creature front")
        faces[card.object_id] = name
    return faces


def _prepare_private_hand_entry(host, intent, cards, entry):
    from ..errors import GameRuleError
    from ..hand_entry_move import private_hand_entry_characteristics
    from ..object_query import object_matches_query, object_query_result
    from ..zone_transitions import ZoneTransitionOwner
    move_batch = ZoneTransitionOwner(host).move_cards_simultaneously
    selected_rows = []
    for card in cards:
        effective = private_hand_entry_characteristics(host, card)
        row = object_query_result(card, effective,
            type_parts=host._type_parts(str(effective.get('type_line') or '')),
            known_to_actor=True, attached_to_ref=None)
        if (card.logical_object_id != intent.selected_identities[card.ref]
                or not object_matches_query(row, intent.selection.query)):
            raise GameRuleError('Selected hand entry changed its incarnation or predicate')
        selected_rows.append(row)
    if any(len(group["refs"]) > group["maximum"] for group in intent.selection.card_type_limits(selected_rows)):
        raise GameRuleError("Selected hand cards no longer fit distinct creature and land slots")
    entry['aura_target_refs'] = dict(intent.aura_target_refs)
    return move_batch


def _capture_counted_sacrifice(intent, cards):
    if not isinstance(intent, CountedSacrificeIntent):
        return (), None
    from ..errors import GameRuleError

    selected = intent.payload["selected_incarnations"]
    if any(card.phased_out or card.logical_object_id != selected[card.ref] for card in cards):
        raise GameRuleError("A selected counted sacrifice changed its public incarnation")
    origins = tuple((card.object_id, card.logical_object_id) for card in cards)
    if intent.payload["schema_version"] not in GROUPED_RETURN_COMMIT_VERSIONS:
        return origins, None
    original, excluded = capture_controller_sacrifice(
        cards, actor=intent.actor, selected_ref=intent.payload["controller_choice"],
    )
    return origins, (original, excluded, intent.payload["followup"]["selection"]["schema_version"])


@dataclass(frozen=True)
class IndividualAction:
    """A player or an object with its controller captured before execution."""

    seat: str
    object_ref: str | None = None


def order_individual_actions(
    host, actions: tuple[IndividualAction, ...], *, stack_ref: str | None = None,
    chooser: str | None = None, ordered_ties: tuple[IndividualAction, ...] = (),
) -> tuple[IndividualAction, ...]:
    """CR 608.2f. Validate the entire order before executing any individual action."""
    from ..errors import GameRuleError
    from ..target_cardinality import TargetCardinalityError, ordered_selected_players

    if not isinstance(actions, tuple) or not isinstance(ordered_ties, tuple):
        raise GameRuleError("Expected immutable action sequences")
    seats = host.apnap_order()
    groups: dict[str, list[IndividualAction]] = {}
    objects = set()
    for action in actions:
        if not isinstance(action, IndividualAction) or type(action.seat) is not str:
            raise GameRuleError("Invalid individual action")
        ref = action.object_ref
        if ref is not None:
            if type(ref) is not str or not ref or ref in objects:
                raise GameRuleError("Invalid or duplicate individual object")
            objects.add(ref)
        group = groups.setdefault(action.seat, [])
        if action in group:
            raise GameRuleError("Duplicate individual subject")
        group.append(action)
    try:
        order = ordered_selected_players(tuple(groups), seats)
    except TargetCardinalityError as exc:
        raise GameRuleError("Invalid individual action controller") from exc
    tied = tuple(action for seat in order if len(groups[seat]) > 1 for action in groups[seat])
    if tied:
        from ..errors import StateInvariantError
        from ..stack_resolution import live_resolution_item

        try:
            source = live_resolution_item(host, stack_ref)
        except StateInvariantError as exc:
            raise GameRuleError("Ordering requires one live resolving parent") from exc
        if (source.context.get("currently_resolving") is not True
                or source.controller not in seats or chooser != source.controller):
            raise GameRuleError("Only the resolving controller can order tied actions")
        if (len(ordered_ties) != len(tied)
                or any(not isinstance(row, IndividualAction) or row not in tied for row in ordered_ties)
                or len(set(ordered_ties)) != len(tied)
                or tuple(row.seat for row in ordered_ties) != tuple(row.seat for row in tied)):
            raise GameRuleError("Expected an APNAP permutation of tied actions")
    elif chooser is not None or ordered_ties:
        raise GameRuleError("Unexpected order for untied actions")
    choices = iter(ordered_ties)
    return tuple(
        next(choices) if len(groups[seat]) > 1 else action
        for seat in order for action in groups[seat]
    )


def _settle_committed_target_exile(host, intent, moved, exile_controllers):
    """Settle the selected follow-up for the actual new exile incarnations."""
    committed = dict.fromkeys(card.object_id for card in moved
        if card.zone == "exile" and card.object_id in exile_controllers
        and card.logical_object_id != exile_controllers[card.object_id][0])
    creators = tuple(exile_controllers[object_id][1] for object_id in committed)
    from ..semantic_runtime.targeted_exile_token_intent import ExileControllerLandSearchIntent

    if isinstance(intent, ExileControllerLandSearchIntent):
        from ..rules.affected_library_search_batch import committed_exile_land_search

        return committed_exile_land_search(host, intent.actor, creators)
    if isinstance(intent, TargetedExileTokensIntent):
        from ..rules.targeted_exile_token_results import NON_SALAMANDER_FOLLOWUP_VERSION

        if intent.followup.schema_version == NON_SALAMANDER_FOLLOWUP_VERSION:
            creators = tuple(controller for _, controller in exile_controllers.values())
        return token_followup_from_committed_controllers(intent.followup.token, creators)
    from ..rules.opponent_exile_draw_results import opponent_exile_draw_followup

    # Only the subsequent draws are individual. Keep the exile atomic.
    draws = order_individual_actions(
        host, tuple(IndividualAction(seat) for seat in creators),
    )
    return opponent_exile_draw_followup(tuple(draw.seat for draw in draws))


def _commit_movement_batch(host, intent, cards, move_batch, entry, prepared, *, log):
    changes = [(card.object_id, intent.destination) for card in cards]
    kinds = {card.object_id: intent.transition_kind for card in cards}
    cause = intent.triggered_movement_cause
    if prepared is None:
        if cause is not None:
            entry["triggered_movement_cause"] = cause
        return move_batch(
            changes, reason=intent.reason, log=log, replacement_selections=intent.replacement_selections,
            transition_kinds=kinds, **entry,
        )

    from ..errors import GameRuleError

    if entry:
        raise GameRuleError("APNAP physical departures require their own complete arrival plan")
    if cause is not None:
        from ..semantic_runtime.triggered_token_movement import filter_triggered_token_moves

        allowed, _ = filter_triggered_token_moves(host, changes, kinds, cause)
        if tuple(allowed) != tuple(changes):
            raise GameRuleError("A selected physical departure is now prohibited by its triggered source")
    return _commit_physical_movement(host, intent, changes, prepared)


def _prepare_graveyard_entry(host, intent, cards, entry, move_batch):
    from ..rules.announced_graveyard_animation import (
        AnnouncedGraveyardAnimationIntent, prepare_announced_graveyard_animation_entry,
    )
    from ..rules.graveyard_attached_return import GraveyardAttachedReturnIntent, prepare_graveyard_attached_batch

    if isinstance(intent, AnnouncedGraveyardAnimationIntent):
        entry.update(prepare_announced_graveyard_animation_entry(host, intent, cards))
    elif isinstance(intent, GraveyardAttachedReturnIntent):
        entry.update(prepare_graveyard_attached_batch(host, intent, cards))
    else:
        return move_batch
    from ..zone_transitions import ZoneTransitionOwner

    return ZoneTransitionOwner(host).move_cards_simultaneously


def _prepare_movement_batch(host, intent, cards, graveyard_orders, require_graveyard_order):
    entry={}
    if intent.battlefield_controller is not None:
        from ..public_zone_moves import PublicBattlefieldController
        host._require_seat(intent.actor,in_game=True)
        entry={'tapped':intent.battlefield_tapped,'destination_controllers':{
            card.object_id:card.owner if intent.battlefield_controller is PublicBattlefieldController.OWNER else intent.actor
            for card in cards}}
    from ..semantic_runtime.private_hand_entry_intent import PrivateHandEntryIntent
    move_batch = host._move_cards_simultaneously
    cause = intent.triggered_movement_cause
    if cause is not None:
        from ..zone_transitions import ZoneTransitionOwner

        move_batch = ZoneTransitionOwner(host).move_cards_simultaneously
    move_batch = _prepare_graveyard_entry(host, intent, cards, entry, move_batch)
    if isinstance(intent, SacrificeReturnMove) and intent.destination == "battlefield":
        from ..rules.sacrifice_return_monarch import prepare_entry
        from ..zone_transitions import ZoneTransitionOwner

        entry["effect_entry_counters"] = prepare_entry(host, intent, cards)
        move_batch = ZoneTransitionOwner(host).move_cards_simultaneously
    if isinstance(intent, FrontFaceGraveyardCreatureReturnIntent):
        faces = _graveyard_creature_front_faces(host, cards)
        if faces:
            from ..zone_transitions import ZoneTransitionOwner

            move_batch = ZoneTransitionOwner(host).move_cards_simultaneously
            entry["entry_faces"] = faces
    if intent.entry_life_payment_refs:
        from ..zone_transitions import ZoneTransitionOwner

        move_batch = ZoneTransitionOwner(host).move_cards_simultaneously
        entry["entry_pay_life"] = {card.object_id: True for card in cards if card.ref in intent.entry_life_payment_refs}
    if isinstance(intent, PrivateHandEntryIntent):
        move_batch = _prepare_private_hand_entry(host, intent, cards, entry)
    from ..semantic_runtime.revealed_remainder_intent import RevealedBattlefieldMoveIntent, RevealedRemainderMoveIntent
    if isinstance(intent, RevealedBattlefieldMoveIntent):
        from ..zone_transitions import ZoneTransitionOwner
        move_batch = ZoneTransitionOwner(host).move_cards_simultaneously
        from .revealed_entry_choices import revealed_battlefield_entry_options
        entry.update(revealed_battlefield_entry_options(host, cards, intent))
    if isinstance(intent, RevealedRemainderMoveIntent):
        graveyard_orders, require_graveyard_order = intent.graveyard_orders, True
    from ..semantic_runtime.opponent_land_prefix_intent import OpponentLandPrefixMoveIntent
    if isinstance(intent, OpponentLandPrefixMoveIntent):
        from .opponent_land_prefix import validate_opponent_prefix_move

        validate_opponent_prefix_move(host, intent, cards)
        graveyard_orders, require_graveyard_order = intent.graveyard_orders, True
    if graveyard_orders is not None or require_graveyard_order:
        from ..errors import GameRuleError
        from ..zone_transitions import ZoneTransitionOwner

        if intent.destination != "graveyard":
            raise GameRuleError("Graveyard order requires a graveyard movement")
        move_batch = ZoneTransitionOwner(host).move_cards_simultaneously
        entry.update(graveyard_orders=graveyard_orders, require_graveyard_order=require_graveyard_order)
    if intent.library_order is not None:
        by_ref = {card.ref: card.object_id for card in cards}
        entry["library_order"] = replace(
            intent.library_order, members=tuple(by_ref[ref] for ref in intent.library_order.members),
        )
    if intent.discard_effect_origin is not None:
        entry["discard_effect_origin"] = intent.discard_effect_origin
    return move_batch, entry


def _commit_inspected_movement(host, intent, cards, move_batch, entry, prepared_composition, hand_source):
    from ..rules.invasion_of_gobakhan import grant_gobakhan_exile_play, taxed_hand_origin

    taxed = taxed_hand_origin(host, intent, cards)
    moved = _commit_movement_batch(host, intent, cards, move_batch, entry, prepared_composition, log=hand_source is not None)
    if taxed is not None:
        for card in moved:
            if (card.object_id == taxed[0] and card.logical_object_id != taxed[1] and card.zone == "exile"
                    and not card.face_down and card.is_card_object):
                grant_gobakhan_exile_play(card, exiled_by=intent.actor)
    return moved


def _resolve_movement_objects(host, intent):
    return tuple(
        host._resolve_object(
            intent.actor, ref, zones=set(intent.expected_zones),
            owned_only=intent.owned_only, controlled_only=intent.controlled_only,
        )
        for ref in intent.object_refs
    )


def commit_simultaneous_movement(
    host: Any, intent: MoveObjectsSimultaneouslyIntent, *, graveyard_orders=None, require_graveyard_order=False,
    prepared_composition=None,
) -> tuple[str, ...] | CommittedQuantityFollowup | int:
    from ..semantic_runtime.linked_landfall_settlement_intent import LinkedLandfallSettlementIntent
    if isinstance(intent,LinkedLandfallSettlementIntent):
        from .linked_landfall_settlement import commit_linked_settlement
        return commit_linked_settlement(host,intent)
    from ..semantic_runtime.targeted_graveyard_outcome_intent import TargetedGraveyardExileOutcomeIntent

    if isinstance(intent, TargetedGraveyardExileOutcomeIntent):
        from ..rules.targeted_graveyard_outcomes import commit_targeted_graveyard_outcome

        return commit_targeted_graveyard_outcome(host, intent)
    from ..semantic_runtime.graveyard_exile_result_intent import GraveyardExileLifeResultIntent
    if isinstance(intent, GraveyardExileLifeResultIntent):
        from ..rules.graveyard_exile_results import commit_graveyard_exile_life_result
        return commit_graveyard_exile_life_result(host, intent)
    from ..semantic_runtime.graveyard_library_cost_intent import GraveyardLibraryCostBatchIntent
    if isinstance(intent, GraveyardLibraryCostBatchIntent):
        from .graveyard_library_cost import commit_graveyard_library_cost
        return commit_graveyard_library_cost(host, intent)
    cards = _resolve_movement_objects(host, intent)
    if isinstance(intent, GroupedLibraryLandReturnIntent):
        from ..errors import GameRuleError

        if intent.graveyard_owner not in host.state.players or any(card.owner != intent.graveyard_owner for card in cards):
            raise GameRuleError("Grouped land return changed the original graveyard owner")
    if isinstance(intent, LinkedGraveyardManaExileIntent):
        from ..rules.linked_graveyard_mana import validate_linked_graveyard_mana_exile_commit

        validate_linked_graveyard_mana_exile_commit(host, intent)
    from ..semantic_runtime.zone_move_intent import OpposingHandCreatureExileIntent

    hand_source = None
    if isinstance(intent, OpposingHandCreatureExileIntent):
        from ..rules.opposing_hand_creature_exile import validate_opposing_hand_exile_commit

        hand_source = validate_opposing_hand_exile_commit(host, intent, cards)
        if hand_source is None:
            return ()
        hand_origins = {card.object_id: card.logical_object_id for card in cards}
    counted_origins, grouped_return = _capture_counted_sacrifice(intent, cards)
    sacrifice_life_amount = None
    if isinstance(intent, TargetedPowerSacrificeLifeIntent):
        from ..rules.targeted_power_sacrifice_life import capture_opponent_powers

        sacrifice_life_amount = (capture_opponent_powers(host, intent, cards) if intent.result.opposing_incarnations
                                 else capture_sacrifice_life_amount(host, intent, cards[0]))
    move_batch, entry = _prepare_movement_batch(host, intent, cards, graveyard_orders, require_graveyard_order)
    return_origins = (
        {card.object_id: card.logical_object_id for card in cards}
        if isinstance(intent, ReturnedCreatureCounterIntent) else {}
    )
    exile_controllers = {}
    if isinstance(intent, CommittedTargetExileIntent):
        exile_controllers = {card.object_id: (card.logical_object_id, card.controller) for card in cards}
    if isinstance(intent, OpponentExileDrawIntent):
        from ..errors import GameRuleError

        controllers = {controller for _identity, controller in exile_controllers.values()}
        if (len(controllers) != len(cards) or intent.actor in controllers
                or not controllers.issubset(host.apnap_order())):
            raise GameRuleError("Opponent exile draws require one live target per opposing controller")
    if intent.destination == "battlefield":
        entry["putting_players"] = {card.object_id: intent.actor for card in cards if card.zone != "battlefield"}
    from ..rules.exiled_power import PowerExile, followup
    if isinstance(intent, PowerExile):
        from ..relative_power_target import current_effective_creature_power
        frozen = {c.object_id: (c.logical_object_id, c.controller, current_effective_creature_power(host, c))
                  for c in cards}
    if isinstance(intent, SacrificeReturnMove) and intent.destination == "graveyard":
        from ..rules.sacrifice_battlefield_return import capture_resolution_payment

        from ..rules.sacrifice_return_monarch import committed_result

        with capture_resolution_payment(host, intent, cards) as capture:
            _commit_inspected_movement(host, intent, cards, move_batch, entry, prepared_composition, hand_source)
        return committed_result(host, intent, capture)
    moved = _commit_inspected_movement(
        host, intent, cards, move_batch, entry, prepared_composition, hand_source,
    )
    if isinstance(intent, PowerExile):
        return followup(host.apnap_order(), intent.definition, frozen, moved)
    if isinstance(intent, ReturnedCreatureCounterIntent):
        from ..rules.reanimation_followup import returned_creature_counter_followup

        return returned_creature_counter_followup(host, moved, return_origins, source_ref=intent.source_ref)
    if isinstance(intent, LinkedGraveyardManaExileIntent):
        from ..linked_ability_exile_state import record_linked_ability_exile
        from ..linked_exile_return_model import ExiledObjectIdentity

        record_linked_ability_exile(host, source=intent.source, ability_pair=intent.pair, objects=tuple(
            ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
            for card in moved if card.zone == "exile" and card.is_card_object
        ))
    if hand_source is not None:
        from ..rules.opposing_hand_creature_exile import retain_opposing_hand_exile

        refs = retain_opposing_hand_exile(host, source=hand_source, stack_ref=intent.receipt["stack"],
                                         moved=moved, before=hand_origins)
        return refs
    if isinstance(intent, CommittedTargetExileIntent):
        return _settle_committed_target_exile(host, intent, moved, exile_controllers)
    if grouped_return is not None:
        original, excluded, choice_version = grouped_return
        return committed_permanent_return(host, original, excluded, choice_version=choice_version)
    if counted_origins:
        if isinstance(intent, CountedSacrificeTokenIntent):
            return token_followup_after_sacrifices(host, intent.payload["token"], counted_origins)
        return resolve_any_number_sacrifice_followup(
            host, intent.payload["followup"], committed_sacrifice_count(host, counted_origins),
            target=intent.payload.get("target"), committed_members=tuple(identity for _, identity in counted_origins), actor=intent.actor,
        )
    if sacrifice_life_amount is not None:
        if intent.result.opposing_incarnations:
            from ..rules.targeted_power_sacrifice_life import maximum_committed_power
            return maximum_committed_power(host, sacrifice_life_amount)
        return committed_sacrifice_life_amount(host, intent, cards[0].object_id, sacrifice_life_amount)
    return tuple(card.ref for card in cards)
