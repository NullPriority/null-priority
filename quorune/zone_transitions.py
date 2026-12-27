from __future__ import annotations

from .private_opponent_library_cast_model import PrivateLibrarySearchPlaySource

"""Authoritative zone membership and logical-incarnation transitions.

The rules engine remains the transaction facade and supplies typed replacement,
entry, attachment, characteristic, and trigger collaborators.  This module owns
the actual zone-list mutation, CR 400.7 incarnation reset, timestamp allocation,
last-known-information capture, and normalized zone-change announcement.
"""

import copy
import random
from typing import Any, Iterable, Mapping, Sequence

from . import control_history
from .continuous_effect_state import expire_zone_departure_effects
from .token_creation import token_copy_snapshot
from .attachments import (
    attach_objects,
    attachment_target_ref,
    clear_object_attachment_relations,
    record_simultaneous_protection_attachments,
    take_pending_attachment,
    validate_departure_attachments,
)
from .aura import commit_aura_zone_move, preflight_aura_zone_move
from .entry_counters import (
    EffectEntryCounter,
    capture_prospective_entry_characteristics,
    mark_intrinsic_entry_counters_initialized,
    prospective_battle_entry_protector,
)
from . import entry_results
from .errors import GameRuleError, StateInvariantError
from .library_order_model import LibraryArrivalOrder
from .zone_arrival_order import commit_zone_arrival_order
from .rules.graveyard_arrival_order import validate_prepared_graveyard_orders
from .rules.entry_subtype_grants import EntrySubtypeGrant
from .rules.entry_enchantment_setting import (
    EntryEnchantmentSetting, plan_resolution_entry_characteristics,
)
from .rules.library_partition import (
    commit_ordered_library_arrivals, publish_library_search_reveal, validate_ordered_library_destination,
    validated_library_search_results,
)
from .life_state import (
    LifeStateError,
    commit_life_payment,
)
from .model import CardInstance, GameState, StackItem
from .relative_power_target import pin_host_relative_power_source_departures
from .zone_trigger_processing import _damage_source_characteristics
from .rules.permanent_event_state import with_zone_event_numerics
from .scalar_effect_amounts import pin_scalar_characteristic_departures
from .station import pin_host_station_departures
from .semantic_runtime import (
    PreparedZoneChange,
    log_applied_zone_replacements,
    prepare_zone_change_replacement,
    prepare_zone_change_replacement_batch,
)
from .semantic_runtime.explore import capture_explore_source_departure
from .counter_placement_events import dispatch_counter_event_trees
from .resolving_library_exile import resolved_library_exile_trigger_batch
from .trigger_processing import enqueue_trigger_batch, pin_zone_departure_trigger_facts
from .rules.paired_kicker_entry_life import needs_paired_kicker_entry_fact as _needs_paired_kicker_entry_fact
from .zone_object_state import (
    apply_library_exile_visibility, mark_card_manifested, reset_card_after_zone_change,
    stack_entry_cast_facts, validate_face_down_entry_move, validate_library_face_down_exile_move,
)
from .multikicker_result_amounts import needs_multikicker_entry_fact
from .discard_effect_origin import DiscardEffectOrigin
from .zone_trigger_events import (
    ZoneChangeOccurrence,
    ZoneTransitionKind,
    normalized_library_position,
    normalized_transition_kind_map,
    validate_zone_transition_request,
)
from .zone_trigger_processing import (
    _entry_facts,
    capture_batch_occurrences,
    build_zone_change_occurrence,
    dispatch_committed_batch_zone_events,
    dispatch_committed_discard_groups,
    capture_departure_trigger_sources,
    capture_zone_trigger_snapshot,
    dispatch_zone_change_occurrence,
    record_zone_change_history,
    semantic_event_sources,
)
from .day_night import synchronize_day_night
from .permanent_transform import physical_entry_plan
from .zone_transition_model import (
    library_insertion_index, replacement_library_position,
    batch_putting_players, capture_simultaneous_departures, entry_controller, entry_putting_player,
    filter_prohibited_zone_transitions, zone_transition_is_prohibited, validate_simultaneous_controllers,
    prepare_entry_replacement_for_move, prepare_move_entry_characteristics, prepare_move_entry_life_payment,
    validate_single_move_options,
    EXILE_ZONE,
    JOURNAL_REASON_FIELD,
    LIBRARY_ZONE,
    PUBLIC_ZONES,
    ZoneDepartureSnapshot,
    ZoneMovePlan,
    ZoneTransitionHost,
)
from .zone_transition_journal import (
    committed_discard_was_revealed,
    finish_self_graveyard_shuffles,
    journal_prevented_nonpermanent_move,
    journal_prevented_token_move,
    journal_zone_move,
    prepare_zone_side_effects, validate_hidden_search_result_journal,
)


class ZoneTransitionOwner:
    """Single authoritative mutation owner for represented zone changes."""

    def __init__(self, host: ZoneTransitionHost) -> None:
        self.host = host
        self._staged_library_ids = frozenset()
        self._entry_sticker_stamps = {}
        self._revealed_library_reordered: set[str] = set()

    @property
    def state(self) -> GameState:
        """Expose the canonical write path to structural ownership audits."""

        return self.host.state

    def move_card_blocking(self, oid, *, controller, reason, tapped=False, attacker=None):
        from .block_transition_engine_adapter import prepare_blocking_entry

        return prepare_blocking_entry(self.host, oid, controller=controller, reason=reason,
                                      tapped=tapped, attacker=attacker)

    def next_timestamp(self) -> int:
        self.state.timestamp_sequence += 1
        return self.state.timestamp_sequence

    def _renew_stickers(self, card: CardInstance) -> None:
        """CR 613.7k. Keep placement slots intact while renewing in timestamp order."""
        from .rules.name_stickers import PLACEMENTS, placements

        if PLACEMENTS not in card.annotations:
            return
        rows = placements(card)
        reserved = self._entry_sticker_stamps.pop((card.object_id, card.zone_timestamp), None)
        if reserved is not None and len(reserved) != len(rows):
            raise StateInvariantError("Simultaneous entrant sticker count changed")
        stamps = {row.timestamp: self.next_timestamp() if reserved is None else reserved[index]
                  for index, row in enumerate(sorted(rows, key=lambda row: row.timestamp))}
        card.annotations[PLACEMENTS] = [
            {**row.to_dict(), "timestamp": stamps[row.timestamp]} for row in rows
        ]

    def _reserve_entry_timestamps(self, ordered_ids):
        """Preserve physical movement order while reserving consecutive host/sticker blocks."""
        from .rules.name_stickers import placements

        counts = {oid: len(placements(self.state.cards[oid])) for oid in ordered_ids}
        timestamps = {}
        for oid, count in counts.items():
            timestamps[oid] = stamp = self.next_timestamp()
            if count:
                self._entry_sticker_stamps[oid, stamp] = tuple(self.next_timestamp() for _ in range(count))
        return timestamps

    def turn_face_up(self,card:CardInstance,*,viewers:tuple[str,...],copy_selections=(),aura_attachment_ref: str | None = None)->bool:
        if not isinstance(card,CardInstance) or self.state.cards.get(card.object_id) is not card:
            raise GameRuleError('Turning face up requires its exact current object')
        from .semantic_runtime.face_up_admission import attached_face_up_is_prohibited

        if aura_attachment_ref is not None and (not card.face_down or card.permanent_composition is not None or copy_selections):
            raise GameRuleError("Aura attachment requires an independent face-up transition")
        if attached_face_up_is_prohibited(self.host, card):
            return False
        if card.permanent_composition is not None:
            from .continuous_effect_model import ContinuousObjectIdentity
            from .rules.composition_faces import prepare_composition_face_up
            prepared=prepare_composition_face_up(self.host,
                ContinuousObjectIdentity(card.object_id,card.logical_object_id))
            if prepared is None or prepared.viewers!=viewers:
                raise GameRuleError('Composed face-up viewers or state changed')
            self.commit_composition_face_up(prepared,copy_selections=copy_selections)
            return prepared.can_turn_face_up
        if card.zone=='battlefield' and card.face_down and not card.phased_out and not card.is_token and card.object_kind=='card':
            from .face_down_copy import physical_refusal_type_line
            type_line = physical_refusal_type_line(self.host, card)
            if entry_results.prohibited_entry_type(self.host._type_parts(type_line)[0]):
                self.reveal_face_up_refusal(card,viewers=viewers,components=(
                    {'object':card.ref,'oracle_id':card.oracle_id,'card':card.printed_name},))
                return False
        if aura_attachment_ref is not None:
            from .aura.runtime import prepare_face_up_attachment, commit_aura_entry_attachment

            with self.host.transaction():
                self._turn_face_up_status(card, viewers=viewers)
                plan = prepare_face_up_attachment(self.host, card, aura_attachment_ref)
                commit_aura_entry_attachment(self.host, card, plan)
            return True
        self._turn_face_up_status(card,viewers=viewers,copy_selections=copy_selections)
        return True

    def turn_face_down(self,card:CardInstance)->bool:
        from .composition_face_changes import commit_face_down_status
        if isinstance(card, CardInstance) and card.zone == "command":
            if (self.state.cards.get(card.object_id) is not card
                    or card.object_id not in self.state.players[card.owner].zones["command"]):
                raise GameRuleError("Turning face down requires the current command object")
            if card.face_down:
                return False
            # CR 400.9 changes identity in place, without a zone-change event.
            self.reset_zone_change(card, "command")
            card.face_down = True
            card.known_to = [card.owner]
            card.revealed_to = []
            return True
        return commit_face_down_status(self,card)

    def reveal_face_up_refusal(self,card,*,viewers,components):
        if (self.state.cards.get(card.object_id) is not card or card.zone!='battlefield' or not card.face_down
                or not isinstance(viewers,tuple) or viewers!=tuple(self.host.seats)):
            raise GameRuleError('Refused face-up reveal requires its exact facedown object and public viewers')
        card.known_to=sorted(set(card.known_to).union(viewers))
        self.host._log(card.controller,'card.reveal','A face-down permanent was revealed and remained face down.',
            {'player':card.controller,'object':card.ref,'components':list(components),'reason':'face_up_refused'},
            changed_objects=[card.object_id],changed_players=[card.controller],importance=1)

    def _turn_face_up_status(self,card:CardInstance,*,viewers:tuple[str,...],copy_selections=(),prospective_composition=None)->None:
        from .composition_face_changes import commit_face_up_status
        commit_face_up_status(self,card,viewers=viewers,copy_selections=copy_selections,prospective_composition=prospective_composition)

    def pin_characteristic_departures(
        self,
        cards: Sequence[CardInstance],
    ) -> None:
        """Capture pending characteristic LKI as one rollback-safe update."""

        contexts = tuple(
            (item, copy.deepcopy(item.context))
            for item in self.state.stack
        )
        pending_before = tuple(self.state.pending_trigger_batches)
        delayed_before = tuple(self.state.delayed_triggers)
        try:
            from .counter_keyword_abilities import pin_scavenge_departures

            pin_scavenge_departures(self.host, cards, error_type=StateInvariantError)
            pin_zone_departure_trigger_facts(self.host, cards, error_type=StateInvariantError)
            from .rules.source_charge_life_totals import pin_source_charge_life_departures
            pin_source_charge_life_departures(self.host, cards, error_type=StateInvariantError)
            from .rules.trigger_counter_sources import pin_departures
            pin_departures(self.host, cards, error_type=StateInvariantError)
            from .target_controller_information import pin_target_controller_departures
            pin_target_controller_departures(self.host,cards,error_type=StateInvariantError)
            from .attachment_information import pin_attachment_information_departures
            pin_attachment_information_departures(self.host,cards,error_type=StateInvariantError)
            pin_scalar_characteristic_departures(self.host, cards, error_type=StateInvariantError)
            from .token_copy_references import pin_copy_characteristic_departures
            pin_copy_characteristic_departures(self.host, cards, error_type=StateInvariantError)
            pin_host_relative_power_source_departures(
                self.host,
                cards,
                error_type=StateInvariantError,
            )
            pin_host_station_departures(
                self.host,
                cards,
                error_type=StateInvariantError,
            )
            from .rules.stack_damage_sources import pin_stack_damage_departures, pin_creature_power_damage_departures
            pin_stack_damage_departures(self.host, cards, error_type=StateInvariantError)
            from .target_source import pin_targeting_source_departures
            pin_targeting_source_departures(self.host,cards,error_type=StateInvariantError)
            pin_creature_power_damage_departures(self.host, cards, error_type=StateInvariantError)
        except StateInvariantError:
            for item, context in contexts:
                item.context = context
            from .trigger_processing import restore_waiting_trigger_rows
            restore_waiting_trigger_rows(self.host, pending_before, delayed_before)
            raise

    def semantic_event_sources(self, *, zones: set[str] | None = None) -> list[CardInstance]:
        return semantic_event_sources(
            self.state.cards.values(),
            active_seats=self.host.active_seats,
            zones=zones,
        )

    def remember_conditional_exile(self, binding: Any) -> None:
        """Persist a created CR610.3 instruction on its original source."""
        from .conditional_exile_model import (
            CONDITIONAL_EXILE_BINDINGS, ConditionalExileBinding,
            conditional_source_remains, source_conditional_bindings,
        )
        if not isinstance(binding, ConditionalExileBinding) or not conditional_source_remains(binding.source, self.state.cards):
            raise GameRuleError('Conditional exile storage requires its current battlefield source')
        source = self.state.cards[binding.source.object_id]
        try:
            previous = source_conditional_bindings(source)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if any(value.binding_id == binding.binding_id for value in previous):
            raise GameRuleError('Conditional exile instruction has already been stored')
        if any(set(old.objects).intersection(binding.objects) for old in previous):
            raise GameRuleError("An exile incarnation already belongs to this source's return group")
        if any(not identity.matches_exiled_card(self.state.cards.get(identity.object_id)) for identity in binding.objects):
            raise GameRuleError('Conditional exile storage requires actual exiled incarnations')
        source.annotations[CONDITIONAL_EXILE_BINDINGS] = [value.to_dict() for value in (*previous, binding)]

    def remove_from_zone(self, card: CardInstance) -> None:
        if card.zone == "stack":
            return
        for player in self.state.players.values():
            ids = player.zones.get(card.zone)
            if ids is not None and card.object_id in ids:
                ids.remove(card.object_id)
                return
        if card.zone != "outside":
            raise StateInvariantError(f"Could not remove {card.ref} from {card.zone}")

    def _depart_stack_object(self,card:CardInstance,*,preserve_resolving:bool=True)->None:
        from .rules.event_spell_copy import pin_event_spell_copy_departure
        from .effect_runtime.hand_inspection import cleanup_stack_cost_hand_reveals
        for item in tuple(self.state.stack):
            if item.card_object_id==card.object_id:
                pin_event_spell_copy_departure(self.host,item)
        for item in tuple(self.state.stack):
            if item.card_object_id==card.object_id:
                cleanup_stack_cost_hand_reveals(self.host,item)
        if not preserve_resolving or not any(item.card_object_id==card.object_id
                and item.context.get('currently_resolving') for item in self.state.stack):
            self.state.stack[:]=[item for item in self.state.stack if item.card_object_id!=card.object_id]

    def commit_composition_merge(self,prepared):
        """Commit physical storage only; the resolving rule owns permission and semantics."""
        from .rules.composition_merge import PreparedCompositionMerge,prepare_composition_merge
        if not isinstance(prepared,PreparedCompositionMerge):raise GameRuleError('Physical merge preparation is missing')
        with self.host.transaction():
            current=prepare_composition_merge(self.host,target=prepared.root_identity,
                source=prepared.incoming.identity,stack_ref=prepared.incoming.stack_ref,position=prepared.position)
            if current!=prepared:raise GameRuleError('Physical merge preparation is stale')
            root=self.state.cards[prepared.root_identity.object_id]
            incoming=self.state.cards[prepared.incoming.identity.object_id]
            storage=prepared.storage
            if self.next_timestamp()!=prepared.timestamp:raise StateInvariantError('Merge timestamp changed during commitment')
            from .rules.composition_merge import combine_stickers, pooled_storage
            storage = pooled_storage(storage)

            combine_stickers(root, incoming)
            self._renew_stickers(root)
            self._depart_stack_object(incoming,preserve_resolving=False)
            expire_zone_departure_effects(self.state, incoming)
            from .game_object_store import GameObjectStore
            GameObjectStore(self.host).commit(removals=(incoming.object_id,))
            root.permanent_composition=storage
            root.is_token=storage.topology.is_token
            root.object_kind='token' if root.is_token else 'card'
            root.is_commander=storage.topology.is_commander
            root.face_down=storage.parts[0].card_state['face_down']
            root.active_face=None
            storage.validate_carrier(root)
            self.host._log(prepared.chooser,'composition.merge',f'{root.ref} incorporated another physical part.',
                {'object':root.ref,'part':incoming.ref,'position':prepared.position.value},
                changed_objects=[root.object_id],importance=1)
            return storage

    def commit_composition_transform(self,prepared):
        from .composition_face_changes import commit_composition_transform
        return commit_composition_transform(self,prepared)

    def commit_composition_face_up(self,prepared,*,copy_selections=()):
        from .composition_face_changes import commit_composition_face_up
        return commit_composition_face_up(self,prepared,copy_selections=copy_selections)

    def depart_composition(self,object_id,destination,**kwargs):
        from .composition_departure_commit import depart_composition
        return depart_composition(self,object_id,destination,**kwargs)

    def _is_permanent_spell_card(self, card: CardInstance) -> bool:
        effective = getattr(self.host, "_effective_card_data", None)
        type_parts = getattr(self.host, "_type_parts", None)
        if not callable(effective) or not callable(type_parts):
            return True
        data = effective(card)
        types, _, _ = type_parts(str(data.get("type_line") or ""))
        if not types:
            return True
        permanent_types = {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
        if types.intersection({"instant", "sorcery"}) and not types.intersection(permanent_types):
            return False
        return True

    @staticmethod
    def _static_granted_ability_key(op: Any) -> str | None:
        if op.op == "add_ability":
            return op.value if type(op.value) is str and op.value else None
        if op.op == "add_ability_fragment":
            value = op.value
            if isinstance(value, Mapping):
                key = value.get("semantic_key") or value.get("ability_id")
                if type(key) is str and key:
                    return key
            return str(value) if value is not None else None
        if op.op == "add_rules_text":
            return op.value if type(op.value) is str and op.value else None
        return None

    def _source_permits_static_continuation(
        self,
        card: CardInstance,
        source_id_or_ref: str,
        *,
        by_ref: bool = False,
    ) -> bool:
        if by_ref:
            source = next(
                (candidate for candidate in self.state.cards.values() if candidate.ref == source_id_or_ref),
                None,
            )
        else:
            source = self.state.cards.get(source_id_or_ref)
        if source is None or source.object_id == card.object_id:
            return True
        return source.zone == "battlefield" and not source.phased_out

    def _expire_static_ability_continuations(self, card: CardInstance) -> None:
        from .continuous_effect_model import ContinuousEffect, ContinuousEffectOrigin, ContinuousObjectIdentity
        from .rules.object_continuation import (
            STATIC_ABILITY_CONTINUATION_FIELD,
            ObjectContinuationError,
            StaticAbilityContinuation,
        )

        journal = self.state.continuous_effects
        if not journal:
            return
        identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        tracked_ids: set[str] = set()
        raw = card.annotations.get(STATIC_ABILITY_CONTINUATION_FIELD)
        if raw is not None:
            try:
                cont = StaticAbilityContinuation.from_dict(raw)
                tracked_ids.update(ability.effect_id for ability in cont.abilities)
            except ObjectContinuationError:
                pass
        retained = [
            effect
            for effect in journal
            if not (
                isinstance(effect, ContinuousEffect)
                and effect.origin is ContinuousEffectOrigin.STATIC_ABILITY
                and (
                    effect.related_object == identity
                    or (tracked_ids and effect.effect_id in tracked_ids)
                )
            )
        ]
        if len(retained) != len(journal):
            journal[:] = retained

    def _rebind_cast_cost_provenance(
        self,
        card: CardInstance,
        *,
        origin_logical_id: str,
        destination_logical_id: str,
        is_permanent_spell: bool,
        identity_version: int | None,
    ) -> None:
        from .rules.object_continuation import (
            CAST_COST_PROVENANCE_FIELD,
            CastCostProvenance,
            ObjectContinuationError,
            carry_cast_cost_provenance,
        )

        raw = card.annotations.get(CAST_COST_PROVENANCE_FIELD)
        if raw is None:
            return
        if not is_permanent_spell:
            card.annotations.pop(CAST_COST_PROVENANCE_FIELD, None)
            return
        try:
            existing = CastCostProvenance.from_dict(raw)
            rebound = carry_cast_cost_provenance(
                object_id=card.object_id,
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_id=origin_logical_id,
                destination_logical_id=destination_logical_id,
                is_permanent_spell=is_permanent_spell,
                caster=existing.caster,
                cast_origin=existing.cast_origin,
                origin_owner=existing.origin_owner,
                stack_ref=existing.stack_ref,
                declared_costs=dict(existing.declared_costs),
                mana_spent=dict(existing.mana_spent_by_type),
                treasure_mana_spent=existing.treasure_mana_spent,
                is_spell_copy=existing.is_spell_copy,
                identity_version=identity_version,
            )
        except ObjectContinuationError as exc:
            raise GameRuleError(str(exc)) from exc
        if rebound is None:
            card.annotations.pop(CAST_COST_PROVENANCE_FIELD, None)
        else:
            card.annotations[CAST_COST_PROVENANCE_FIELD] = rebound.to_dict()

    def _advance_resolving_permanent(self, card: CardInstance) -> None:
        """Carry supported CR 400.7a/b/d continuations without reviving stale spell references."""
        from dataclasses import replace
        from .continuous_effect_model import (
            ContinuousEffect,
            ContinuousEffectOrigin,
            ContinuousEffectRelation,
            ContinuousObjectIdentity,
            Layer,
        )
        from .continuous_effect_state import stack_resolution_effects
        from .rules.object_continuation import (
            STATIC_ABILITY_CONTINUATION_FIELD,
            STATIC_ABILITY_GRANTED_FIELD,
            ObjectContinuationError,
            StaticGrantedAbility,
            carry_static_granted_abilities,
        )
        from .stack_resolution_authority_model import permanent_entry_counter

        identity_version = self.state.permanent_entry_identity_version
        origin_logical_id = card.logical_object_id
        counter = permanent_entry_counter(card.zone_change_counter, identity_version)
        origin = ContinuousObjectIdentity(card.object_id, origin_logical_id)
        successor = replace(card, zone_change_counter=counter)
        arrival = ContinuousObjectIdentity(card.object_id, successor.logical_object_id)
        is_permanent_spell = self._is_permanent_spell_card(card)

        self._rebind_cast_cost_provenance(
            card,
            origin_logical_id=origin_logical_id,
            destination_logical_id=successor.logical_object_id,
            is_permanent_spell=is_permanent_spell,
            identity_version=identity_version,
        )

        # CR 400.7b: gather non-Blitz static abilities granting battlefield-functioning
        # abilities to this permanent spell (both live STATIC_ABILITY ContinuousEffects
        # and serialized stack-side StaticGrantedAbility annotations).
        journal = self.state.continuous_effects or ()
        static_effects: list[ContinuousEffect] = []
        static_abilities: list[StaticGrantedAbility] = []
        for effect in journal:
            if (
                isinstance(effect, ContinuousEffect)
                and effect.origin is ContinuousEffectOrigin.STATIC_ABILITY
                and effect.layer is Layer.ABILITY
                and effect.relation is ContinuousEffectRelation.SOURCE_OBJECT
                and effect.related_object == origin
                and (
                    not effect.source_present
                    or self._source_permits_static_continuation(card, effect.source_id, by_ref=False)
                )
            ):
                zones = tuple(effect.applies.zones) if effect.applies is not None else ()
                matched_any = False
                for op in effect.operations:
                    ability_key = self._static_granted_ability_key(op)
                    if ability_key is None:
                        continue
                    matched_any = True
                    static_abilities.append(
                        StaticGrantedAbility(
                            effect_id=effect.effect_id,
                            source_ref=effect.source_id,
                            ability_key=ability_key,
                            applies_zones=zones,
                        )
                    )
                if matched_any:
                    static_effects.append(effect)

        raw_granted = card.annotations.get(STATIC_ABILITY_GRANTED_FIELD)
        if raw_granted is not None:
            if not isinstance(raw_granted, (list, tuple)):
                raise GameRuleError("Static granted abilities annotation must be a sequence")
            try:
                for entry in raw_granted:
                    ability = StaticGrantedAbility.from_dict(entry)
                    if self._source_permits_static_continuation(card, ability.source_ref, by_ref=True):
                        static_abilities.append(ability)
            except ObjectContinuationError as exc:
                raise GameRuleError(str(exc)) from exc

        carried_static = carry_static_granted_abilities(
            object_id=card.object_id,
            origin_zone="stack",
            destination_zone="battlefield",
            origin_logical_id=origin_logical_id,
            destination_logical_id=successor.logical_object_id,
            is_permanent_spell=is_permanent_spell,
            abilities=static_abilities,
            identity_version=identity_version,
        )
        if carried_static is not None:
            card.annotations[STATIC_ABILITY_CONTINUATION_FIELD] = carried_static.to_dict()
        else:
            card.annotations.pop(STATIC_ABILITY_CONTINUATION_FIELD, None)

        if counter == card.zone_change_counter:
            return

        transfers: dict[int, ContinuousEffect] = {}
        # CR 400.7a: Only transfer recognized spell effects which also apply on the
        # battlefield. Preserve their sources, timestamps and other recipients.
        effects = stack_resolution_effects(self.state, card)
        for effect in effects:
            if not effect.applies.zones or "battlefield" in effect.applies.zones:
                transfers[id(effect)] = replace(effect, locked_objects=tuple(
                    arrival if target == origin else target for target in effect.locked_objects
                ))
        if carried_static is not None and static_effects:
            carried_ids = {ability.effect_id for ability in carried_static.abilities}
            for effect in static_effects:
                if effect.effect_id in carried_ids:
                    transfers[id(effect)] = replace(effect, related_object=arrival)
        if transfers:
            live_journal = self.state.continuous_effects
            live_journal[:] = [transfers.get(id(effect), effect) for effect in live_journal]
        card.zone_change_counter = successor.zone_change_counter

    def reset_zone_change(
        self,
        card: CardInstance,
        destination: str,
        *,
        zone_timestamp: int | None = None,
        revealed_library_reorder: bool = False,
        defer_sticker_pool: bool = False,
    ) -> None:
        if card.permanent_composition is not None:
            raise GameRuleError('Composed-permanent reset requires its complete physical group transaction')
        origin = card.zone
        if revealed_library_reorder and (origin != LIBRARY_ZONE or destination != LIBRARY_ZONE):
            raise GameRuleError("A revealed library reorder requires a current library object")
        if revealed_library_reorder:
            self._revealed_library_reordered.add(card.object_id)
        creates_new_object = (
            origin != destination or origin in {EXILE_ZONE, "command"} or revealed_library_reorder
        )
        if not creates_new_object:
            return
        if origin == "hand" and self.state.stack:
            from .rules.casting.reveal_costs import pin_paid_reveals
            pin_paid_reveals(self.host, (card,))
        stack_to_battlefield = origin == "stack" and destination == "battlefield"
        if origin in {"battlefield", "stack"} and not stack_to_battlefield:
            expire_zone_departure_effects(self.state, card)
            self._expire_static_ability_continuations(card)
        self.host._remove_object_from_combat(
            card,
            reason=f"zone change to {destination}",
        )
        if stack_to_battlefield:
            self._advance_resolving_permanent(card)
        else:
            card.zone_change_counter += 1
        card.zone_timestamp = (
            int(zone_timestamp)
            if zone_timestamp is not None
            else self.next_timestamp()
        )
        card.world_supertype_timestamp = None
        if card.is_token and origin == "battlefield" and destination != "battlefield":
            card.has_left_battlefield = True
        clear_object_attachment_relations(
            self.state.cards,
            card,
            players=self.state.players,
        )
        reset_card_after_zone_change(
            card,
            destination=destination,
            stack_to_battlefield=stack_to_battlefield,
        )
        if not defer_sticker_pool:
            self._renew_stickers(card)

    def _entry_controller(self, card, destination, explicit, actor):
        resolved = entry_controller(self.state, explicit, actor)
        if resolved is None and destination == "battlefield" and card.zone == "stack":
            # A change of control survives resolution. An explicit entry
            # instruction or replacement still determines its own controller.
            return card.controller
        return resolved

    @staticmethod
    def _departed_token_cannot_move(card: CardInstance, destination: str) -> bool:
        return (card.is_token and card.has_left_battlefield
                and card.zone not in {"battlefield", "outside"}
                and destination not in {card.zone, "outside"})

    def _preflight_departure(self, card):
        validate_departure_attachments(self.state.cards, card, players=self.state.players)

    def _validate_private_move_options(
        self,
        card: CardInstance,
        destination: str,
        *,
        controller: str | None,
        putting_player: str | None,
        reveal_to: Iterable[str] | None,
        unviewed_library_exile: bool,
        private_library_exile_viewer: str | None,
        private_library_cast_source: str | PrivateLibrarySearchPlaySource | None,
        private_replacement_journal: bool,
        hidden_search_result_viewer: str | None,
    ) -> None:
        validate_library_face_down_exile_move(
            card, destination=destination, reveal_to=reveal_to, unviewed_library_exile=unviewed_library_exile,
            private_library_exile_viewer=private_library_exile_viewer, private_library_cast_source=private_library_cast_source,
            active_seats=self.host.active_seats, stack=self.state.stack, private_replacement_journal=private_replacement_journal,
        )
        validate_hidden_search_result_journal(card, destination, reveal_to=reveal_to, controller=controller,
                                              putting_player=putting_player, hidden_search_result_viewer=hidden_search_result_viewer)

    def _move_entry_characteristics(
        self,
        card: CardInstance,
        destination: str,
        *,
        enter_face: str | None,
        library_face_down_entry: bool,
        cloak_entry: bool,
        meld_entry: Any,
        resolution_entry_subtype: EntrySubtypeGrant | None,
        resolution_entry_enchantment: EntryEnchantmentSetting | None,
    ) -> tuple[dict[str, Any], str]:
        if resolution_entry_subtype is not None and destination == "battlefield":
            from .continuous_effect_state import ResolutionEffectSource
            from .continuous_effect_model import ContinuousEffectOrigin

            if (not isinstance(resolution_entry_subtype, EntrySubtypeGrant)
                    or resolution_entry_subtype.origin is not ContinuousEffectOrigin.RESOLUTION
                    or library_face_down_entry or meld_entry is not None or resolution_entry_enchantment is not None):
                raise GameRuleError("Expected one typed resolving subtype on a face-up entry")
            # Use the simultaneous-entry Rust projection before replacement discovery.
            addition = entry_results.EntryCharacteristicAddition(
                ResolutionEffectSource(resolution_entry_subtype.effect_id), (),
                (resolution_entry_subtype.subtype,), prospective=True,
            )
            entry_characteristics = entry_results.prospective_entry_characteristics(
                self.host, card=card, enter_face=enter_face, addition=addition,
            )
            return entry_characteristics, entry_characteristics["type_line"]
        return prepare_move_entry_characteristics(
            self.host, card, enter_face, library_face_down_entry, destination, cloaked=cloak_entry, meld_entry=meld_entry,
            type_setting=resolution_entry_enchantment,
        )

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        tapped: bool | None = None,
        entry_pay_life: bool = False,
        enter_face: str | None = None,
        entry_instruction: str | None = None,
        battle_protector: str | None = None,
        aura_target_ref: str | None = None,
        resolving_as_aura_spell: bool = False,
        aura_enchant_spec: Any = None,
        zone_timestamp: int | None = None,
        position: str | int = "top",
        reveal_to: Iterable[str] | None = None,
        reason: str = "",
        log: bool = True,
        semantic_events: bool = False,
        replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
        prepared_replacement: PreparedZoneChange | None = None,
        transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY,
        characteristic_lki_prepared: bool = False,
        defer_control_sync: bool = False,
        manifest_entry: bool = False,
        cloak_entry: bool = False,
        effect_face_down: bool = False,
        _devour_batch: bool = False,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        putting_player: str | None = None,
        exiling_controller: str | None = None,
        private_library_exile_viewer: str | None = None,
        unviewed_library_exile: bool = False,
        private_replacement_journal: bool = False,
        hidden_search_result_viewer: str | None = None,
        private_library_cast_source: str | PrivateLibrarySearchPlaySource | None = None,
        resolution_entry_subtype: EntrySubtypeGrant | None = None,
        resolution_entry_enchantment: EntryEnchantmentSetting | None = None,
        _counter_results: list[Any] | None = None,
        suspension_arrival=None,
        _journal_discard_origin: DiscardEffectOrigin | None = None,
        _journal_discard_reveals=(),
        _manifest_exile_batch=None,
        triggered_movement_cause=None,
    ) -> CardInstance:
        validate_single_move_options(defer_control_sync=defer_control_sync, entry_instruction=entry_instruction)
        card = validate_zone_transition_request(self.state.cards, object_id, destination, transition_kind)
        if _manifest_exile_batch is not None:
            from .manifest import ManifestExileBatch

            if (not isinstance(_manifest_exile_batch, ManifestExileBatch) or not _devour_batch
                    or destination != "exile" or card.zone not in {"battlefield", LIBRARY_ZONE}
                    or not _manifest_exile_batch.authorizes_departure(card)):
                raise GameRuleError("Face-down pile movement requires its prepared exile batch")
        if self._command_bound(card, destination):
            return card
        if zone_transition_is_prohibited(self.host, card, destination, transition_kind, triggered_movement_cause):
            return card
        self._validate_private_move_options(
            card, destination, controller=controller, putting_player=putting_player,
            reveal_to=reveal_to, unviewed_library_exile=unviewed_library_exile,
            private_library_exile_viewer=private_library_exile_viewer,
            private_library_cast_source=private_library_cast_source,
            private_replacement_journal=private_replacement_journal,
            hidden_search_result_viewer=hidden_search_result_viewer,
        )
        # Staying on the battlefield is not an entry event.
        if card.zone == destination == "battlefield":
            if putting_player is not None and putting_player not in self.host.active_seats:
                raise GameRuleError("Invalid putting player")
            return card
        putting_player = entry_putting_player(self.host, card, destination, putting_player)
        controller = self._entry_controller(card, destination, controller, putting_player)
        if discard_effect_origin is not None:
            normalized_transition_kind_map(
                [(object_id, destination)], {object_id: transition_kind},
                discard_effect_origin=discard_effect_origin,
            )
        if card.permanent_composition is not None:
            from .composition_ordering import resolve_composition_departure
            moved=resolve_composition_departure(self,object_id,destination,reason=reason,position=position,
                replacement_selections=replacement_selections,transition_kind=transition_kind,
                prepared_replacement=prepared_replacement)
            return next((member for member in moved if member.object_id==object_id),card)
        validate_face_down_entry_move(
            card, destination, enter_face=enter_face,
            entry_instruction=entry_instruction, manifest_entry=manifest_entry,
            cloak_entry=cloak_entry, effect_face_down=effect_face_down, controller=controller,
        )
        # Reject broken graphs before offering replacement choices.
        # The batch path checks the complete graph before detachment.
        if not _devour_batch:
            self._preflight_departure(card)
        plan_or_card = self._prepare_move(
            card,
            destination,
            controller=controller,
            tapped=tapped,
            entry_pay_life=entry_pay_life,
            enter_face=enter_face,
            entry_instruction=entry_instruction,
            battle_protector=battle_protector,
            aura_target_ref=aura_target_ref,
            resolving_as_aura_spell=resolving_as_aura_spell,
            aura_enchant_spec=aura_enchant_spec,
            position=position,
            reason=reason,
            log=log,
            replacement_selections=replacement_selections,
            prepared_replacement=prepared_replacement,
            transition_kind=transition_kind,
            manifest_entry=manifest_entry,
            cloak_entry=cloak_entry,
            effect_face_down=effect_face_down,
            discard_effect_origin=discard_effect_origin,
            resolution_entry_enchantment=resolution_entry_enchantment,
            resolution_entry_subtype=resolution_entry_subtype,
        )
        if isinstance(plan_or_card, CardInstance):
            return plan_or_card
        plan = plan_resolution_entry_characteristics(plan_or_card, resolution_entry_subtype, resolution_entry_enchantment)
        if discard_effect_origin is not None and transition_kind is ZoneTransitionKind.DISCARD and plan.destination == "battlefield":
            putting_player = entry_putting_player(self.host, card, "battlefield", card.owner)
        prepared = plan.prepared_replacement
        self._validate_move_origin(card.object_id, plan.requested_destination, prepared)
        if (prepared.devour_sacrifices or prepared.graveyard_copy_exiles or prepared.entry_land_discard or prepared.entry_basic_land_sacrifice) and not _devour_batch:
            from .zone_devour import commit_single_devour_entry
            return commit_single_devour_entry(self,plan,reason=reason,log=log,aura_target_ref=aura_target_ref,
                semantic_events=semantic_events, putting_player=putting_player)
        from .semantic_runtime.zone_life_followup import validate_zone_life_batches

        if not _devour_batch:
            self._preflight_departure(card)
        life_plans = () if _devour_batch else (plan.prepared_replacement,)
        from .semantic_runtime.graveyard_exile import validate_direct_token_results

        validate_zone_life_batches(self.host, life_plans)
        validate_direct_token_results(self.host, life_plans)
        reveals = () if _devour_batch else prepare_zone_side_effects(self.host, (plan.prepared_replacement,))
        if plan.origin in {"battlefield", "graveyard", "exile"} and not characteristic_lki_prepared:
            self.pin_characteristic_departures((card,))
        departure = self._capture_departure(
            card,
            semantic_events=semantic_events,
            putting_player=putting_player,
            exiling_controller=exiling_controller,
        )
        exposure = self._departure_exposure((card,)) if not _devour_batch else ()
        self._commit_move(
            plan,
            departure,
            controller=controller,
            tapped=tapped,
            enter_face=plan.enter_face,
            aura_target_ref=aura_target_ref,
            zone_timestamp=zone_timestamp,
            reveal_to=tuple(reveal_to or ()),
            private_library_exile_viewer=private_library_exile_viewer,
            unviewed_library_exile=unviewed_library_exile,
            private_library_cast_source=private_library_cast_source,
        )
        if _manifest_exile_batch is not None and plan.destination == "exile":
            _manifest_exile_batch.grant_committed(card)
        self._finish_departure_exposure(exposure)
        if plan.origin == "graveyard":
            from .counter_keyword_abilities import record_scavenge_payment

            record_scavenge_payment(self.host, card, error_type=StateInvariantError)
        from .semantic_runtime.graveyard_exile import commit_direct_token_results

        token_records = commit_direct_token_results(self.host, life_plans)
        zone_life_records = self._journal_committed_move(
            plan, departure, life_plans, reveals,
            reveal_to=tuple(reveal_to or ()), reason=reason, log=log,
            # A shuffled pile cannot give the old owner a private identity trail.
            unviewed_library_exile=(
                (unviewed_library_exile or _manifest_exile_batch is not None) and plan.destination == "exile"
                or plan.origin == "exile" and manifest_entry and plan.destination == "battlefield"
            ),
            discard_effect_origin=discard_effect_origin or _journal_discard_origin,
            discard_reveals=_journal_discard_reveals or reveals,
        )
        self._complete_move(
            plan,
            departure,
            reason=reason,
            log=log,
            semantic_events=semantic_events,
            transition_kind=transition_kind,
            defer_control_sync=defer_control_sync, discard_effect_origin=discard_effect_origin,
            counter_results=_counter_results, zone_life_records=zone_life_records, token_records=token_records,
            suspension_arrival=suspension_arrival,
            committed_reveals=tuple(row for row in reveals if row.object_id in self._revealed_library_reordered),
            replacement_journal_viewer=(
                private_library_exile_viewer if private_replacement_journal else hidden_search_result_viewer
            ),
        )
        return card

    def _command_bound(self, card: CardInstance, destination: str) -> bool:
        """CR 400.4b uses the physical card even when hidden in command."""
        if card.zone == "command" and destination != "command" and card.object_kind == "dungeon":
            return True
        if card.zone != "command" or destination == "command" or not card.is_card_object:
            return False
        if getattr(self.host, "_scheme_command_bound", lambda _: False)(card):
            return True
        record = self.host.card_db.by_oracle_id(card.oracle_id)
        if record is None:
            return False
        # The ordinary permanent parser excludes the variant card types.
        types = record.type_line.partition("—")[0].casefold().split()
        return bool({"conspiracy", "phenomenon", "plane", "scheme", "vanguard"}.intersection(types))

    def _library_top_identity_public(self, card):
        if card.face_down or self.state.players[card.owner].zones[LIBRARY_ZONE][-1:] != [card.object_id]:
            return False
        from .semantic_runtime.action_permissions import LibraryTopVisibility, library_top_visibility

        return (set(self.state.players).issubset(card.revealed_to)
                or library_top_visibility(self.host, card.owner, "") is LibraryTopVisibility.PUBLIC)

    def _prepare_move(
        self,
        card: CardInstance,
        destination: str,
        *,
        controller: str | None,
        tapped: bool | None,
        entry_pay_life: bool,
        enter_face: str | None,
        entry_instruction: str | None = None,
        battle_protector: str | None,
        aura_target_ref: str | None,
        resolving_as_aura_spell: bool,
        aura_enchant_spec: Any,
        position: str | int,
        reason: str,
        log: bool,
        replacement_selections: Sequence[str | None | Mapping[str, Any]],
        prepared_replacement: PreparedZoneChange | None,
        transition_kind: ZoneTransitionKind,
        manifest_entry: bool = False,
        cloak_entry: bool = False,
        effect_face_down: bool = False,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        resolution_entry_enchantment: EntryEnchantmentSetting | None = None,
        resolution_entry_subtype: EntrySubtypeGrant | None = None,
        meld_entry: Any = None,
    ) -> ZoneMovePlan | CardInstance:
        requested_destination = destination
        origin = card.zone
        library_face_down_entry = manifest_entry or cloak_entry or effect_face_down
        if destination == "battlefield" and not library_face_down_entry and meld_entry is None:
            arrival = physical_entry_plan(
                self.host, card, enter_face, entry_instruction=entry_instruction,
            )
            if arrival.destination is None:
                if controller is not None and controller not in self.host.active_seats:
                    raise GameRuleError("Inactive entry controller")
                if replacement_selections or prepared_replacement is not None:
                    raise GameRuleError("No entry can consume the replacement selection")
                return card
            enter_face = arrival.face
            if arrival.destination == "graveyard":
                if prepared_replacement is not None and prepared_replacement.requested_destination != "graveyard":
                    raise GameRuleError("Prepared entry does not match the selected physical face")
                requested_destination = destination = "graveyard"
                tapped = None
                entry_pay_life = False
                battle_protector = aura_target_ref = aura_enchant_spec = None
                resolving_as_aura_spell = False
        library_position = normalized_library_position(destination, position)
        if origin == requested_destination and origin not in {
            LIBRARY_ZONE,
            EXILE_ZONE,
            "command",
        }:
            return card
        origin_identity_public = origin in PUBLIC_ZONES and not card.face_down
        if self._departed_token_cannot_move(card, requested_destination):
            journal_prevented_token_move(self.host, card, origin, requested_destination, log=log)
            return card
        entry_characteristics, destination_type_line = self._move_entry_characteristics(
            card, destination, enter_face=enter_face, library_face_down_entry=library_face_down_entry,
            cloak_entry=cloak_entry, meld_entry=meld_entry,
            resolution_entry_subtype=resolution_entry_subtype,
            resolution_entry_enchantment=resolution_entry_enchantment,
        )
        if (
            destination == "battlefield"
            and card.is_card_object
            and entry_results.prohibited_entry_type(self.host._type_parts(destination_type_line)[0])
        ):
            journal_prevented_nonpermanent_move(self.host, card, origin, requested_destination, log=log)
            return card
        if origin == LIBRARY_ZONE and requested_destination == LIBRARY_ZONE:
            self._reorder_library_card(
                card,
                library_position=library_position,
                reason=reason,
                log=log,
            )
            return card
        replacement = prepare_entry_replacement_for_move(self.host, card, destination, controller=controller,
            entry_characteristics=entry_characteristics,
            tapped=False if effect_face_down and prepared_replacement is None else tapped,
            entry_pay_life=entry_pay_life,
            transition_kind=transition_kind, replacement_selections=replacement_selections,
            prepared_replacement=prepared_replacement, library_face_down_entry=library_face_down_entry, cloaked=cloak_entry,
            discard_effect_origin=discard_effect_origin)
        if replacement.entry_prohibited or self._command_bound(card, replacement.destination):
            return card
        destination = replacement.destination
        if origin == LIBRARY_ZONE and "hand" in (requested_destination, destination):
            # Check public knowledge before the move, including a replacement that redirects to hand.
            origin_identity_public = self._library_top_identity_public(card)
        copied, entry_characteristics, destination_type_line, aura_enchant_spec = entry_results.with_copy_entry_preview(
            self.host, card, replacement, entry_characteristics, destination_type_line,
            aura_enchant_spec, resolution_entry_enchantment,
        )
        prospective_protector = prospective_battle_entry_protector(
            destination=destination,
            entry_characteristics=entry_characteristics,
            controller=replacement.resolved_destination_controller or card.owner,
            supplied_protector=(
                str(battle_protector)
                if battle_protector is not None
                else card.battle_protector
            ),
            state=self.host.state,
            active_seats=self.host.active_seats,
            error_type=GameRuleError,
        )
        aura_move = preflight_aura_zone_move(
            self.host,
            copied or card,
            destination=destination,
            requested_destination=requested_destination,
            destination_type_line=destination_type_line,
            prospective_characteristics=entry_characteristics,
            enter_face=enter_face,
            enchant_spec=aura_enchant_spec,
            controller=replacement.resolved_destination_controller,
            target_ref=aura_target_ref,
            resolving_as_spell=resolving_as_aura_spell,
            origin=origin,
            log=log,
            error_type=GameRuleError,
        )
        if aura_move.remain_in_origin:
            return card
        prepared_life_payment = prepare_move_entry_life_payment(self.host, replacement)
        from .face_down_characteristics_model import reveals_face_down_departure
        from .self_graveyard_exile_model import SELF_DEATH_LIBRARY_POSITION_FIELD
        resolved_library_position = replacement_library_position(replacement, library_position)
        if replacement.destination == "library" and SELF_DEATH_LIBRARY_POSITION_FIELD in replacement.event.payload:
            resolved_library_position = replacement.event.payload[SELF_DEATH_LIBRARY_POSITION_FIELD]
            if resolved_library_position not in {"top", "bottom"}: raise GameRuleError("Self death library position must be 'top' or 'bottom'")
        return ZoneMovePlan(
            card=card,
            requested_destination=requested_destination,
            destination=aura_move.destination,
            origin=origin,
            origin_identity_public=origin_identity_public,
            library_position=resolved_library_position,
            destination_type_line=destination_type_line,
            enter_face=enter_face,
            prepared_replacement=replacement,
            prepared_life_payment=prepared_life_payment,
            prospective_battle_protector=prospective_protector,
            aura_entry_plan=aura_move.entry_plan,
            manifest_entry=manifest_entry,
            cloak_entry=cloak_entry,
            effect_face_down=effect_face_down,
            reveal_face_down_departure=reveals_face_down_departure(self.state, card, aura_move.destination),
            meld_entry=meld_entry,
            prospective_aura_characteristics=(
                entry_characteristics if aura_move.entry_plan is not None else None
            ),
        )

    def _capture_departure(
        self,
        card: CardInstance,
        *,
        semantic_events: bool,
        putting_player: str | None = None,
        exiling_controller: str | None = None,
    ) -> ZoneDepartureSnapshot:
        from .conditional_exile_model import source_conditional_bindings
        from .creature_power_damage import with_occurrence_power_departure
        attachments = tuple(
            self.state.cards[attachment_id].ref
            for attachment_id in card.attachments
            if attachment_id in self.state.cards
        )
        attached_to = attachment_target_ref(
            self.state.cards,
            self.state.players,
            card,
        )
        characteristics = (
            with_occurrence_power_departure(
                self.host, card,
                with_zone_event_numerics(self.host, card, _damage_source_characteristics(self.host, card)),
            )
            if semantic_events
            else {}
        )
        from .death_history_names import capture_departure_rules_names
        characteristics = capture_departure_rules_names(self.host, card, characteristics) if semantic_events else characteristics
        if card.zone == "battlefield":
            capture_explore_source_departure(self.host, card)
            from .connive import capture_connive_source_departure
            capture_connive_source_departure(self.host, card)
        return ZoneDepartureSnapshot(
            origin=card.zone,
            controller=card.controller,
            logical_object_id=card.logical_object_id,
            conditional_returns=source_conditional_bindings(card) if card.zone == 'battlefield' else (),
            characteristics=characteristics,
            counters=dict(card.counters) if semantic_events else None,
            putting_player=putting_player,
            exiling_controller=exiling_controller,
            attachments=attachments,
            attached_to=attached_to,
            trigger_sources=capture_departure_trigger_sources(
                self.host,
                semantic_events=semantic_events,
                origin=card.zone,
            ),
            copy_snapshot=(token_copy_snapshot(self.host, card)
                           if semantic_events and card.zone == "battlefield" else None),
            **stack_entry_cast_facts(
                card,
                include_multikicker_result=needs_multikicker_entry_fact(self.host, card),
                include_paired_kicker_result=_needs_paired_kicker_entry_fact(self.host, card),
            ),
        )

    def _commit_move(
        self,
        plan: ZoneMovePlan,
        departure: ZoneDepartureSnapshot,
        *,
        controller: str | None,
        tapped: bool | None,
        enter_face: str | None,
        aura_target_ref: str | None,
        zone_timestamp: int | None,
        reveal_to: tuple[str, ...],
        already_detached: bool = False,
        private_library_exile_viewer: str | None = None,
        unviewed_library_exile: bool = False,
        private_library_cast_source: str | PrivateLibrarySearchPlaySource | None = None,
    ) -> None:
        card = plan.card
        if plan.destination == "battlefield":
            controller = plan.prepared_replacement.resolved_destination_controller
        shared_type_doors = self._prepared_entry_doors(plan, enter_face)
        if type(already_detached) is not bool:raise StateInvariantError('Detached membership flag must be boolean')
        if already_detached and any(card.object_id in ids for player in self.state.players.values() for ids in player.zones.values()):
            raise StateInvariantError('Detached physical object still has live zone membership')
        if departure.origin == "stack":
            from .trigger_processing import pin_resolving_spell_departure

            pin_resolving_spell_departure(self.host, card)
        if departure.origin == 'hand' and plan.destination != 'hand':
            from .forecast import end_forecast_reveal
            end_forecast_reveal(self.host, card)
        if plan.prepared_life_payment is not None:
            try:
                commit_life_payment(self.host, plan.prepared_life_payment, source_ref=card.ref)
            except LifeStateError as exc:
                raise GameRuleError(str(exc)) from exc
        if departure.origin == "graveyard":
            from .turn_history import record_graveyard_departure

            record_graveyard_departure(self.host, card, plan.destination)
        if departure.origin == "stack":
            self._depart_stack_object(card)
        elif not already_detached:
            self.remove_from_zone(card)
        self.reset_zone_change(
            card,
            plan.destination,
            zone_timestamp=zone_timestamp,
            defer_sticker_pool=plan.meld_entry is not None and plan.destination == "battlefield",
        )
        card.zone = plan.destination
        card.shared_type_doors = shared_type_doors
        if plan.library_face_down_entry and plan.destination == 'battlefield':
            mark_card_manifested(card, controller=controller or card.owner, cloaked=plan.cloak_entry)
            if plan.effect_face_down:
                from .manifest import MANIFEST_MARKER
                card.annotations.pop(MANIFEST_MARKER, None)
        if enter_face is not None and plan.destination == "battlefield":
            card.active_face = enter_face
        if plan.destination == "battlefield":
            if plan.meld_entry is not None:
                from .meld_entry import commit_melded_components

                from .rules.composition_merge import pooled_storage

                storage = pooled_storage(commit_melded_components(self, card, plan.meld_entry))
                self._renew_stickers(card)
                card.is_commander = storage.topology.is_commander
                card.permanent_composition = storage
                storage.validate_carrier(card)
            self._commit_prepared_battlefield_entry(
                plan,
                controller=controller,
                tapped=tapped,
                aura_target_ref=aura_target_ref,
            )
        elif plan.destination == "outside":
            known = set(card.known_to)
            known.add(card.owner)
            card.known_to = sorted(known)
            card.revealed_to = sorted(
                viewer for viewer in set(card.revealed_to) if viewer in known
            )
        else:
            self._enter_owner_zone(
                plan,
                reveal_to=reveal_to,
            )
            apply_library_exile_visibility(
                card, plan.destination, viewer=private_library_exile_viewer,
                unviewed=unviewed_library_exile, cast_source=private_library_cast_source,
            )
            from .rules.linked_graveyard_play import committed_linked_graveyard_exile
            from .rules.turn_controlled_graveyard_exile_return import schedule_cosmic_intervention_return
            committed_linked_graveyard_exile(self.host, card, plan.prepared_replacement); schedule_cosmic_intervention_return(self.host, card, plan.prepared_replacement)

    def _prepared_entry_doors(self, plan, enter_face):
        if plan.destination != "battlefield" or plan.library_face_down_entry:
            return None
        from .shared_type_doors import shared_type_entry_doors

        return shared_type_entry_doors(
            self.state, plan.card, self.host.card_record(plan.card), enter_face=enter_face,
        )

    def _enter_battlefield(
        self, card: CardInstance, *, controller: str | None, tapped: bool, battle_protector: str | None,
    ) -> None:
        card.controller = controller or card.owner
        self.host._require_seat(card.controller)
        card.tapped = tapped
        control_history.record_battlefield_acquisition(self.state, card, card.zone_timestamp)
        card.entered_battlefield_turn_sequence = self.state.turn_sequence
        card.battle_protector = battle_protector
        self.state.players[card.controller].zones["battlefield"].append(card.object_id)

    def _commit_prepared_battlefield_entry(
        self,
        plan: ZoneMovePlan,
        *,
        controller: str | None,
        tapped: bool | None,
        aura_target_ref: str | None,
    ) -> None:
        card = plan.card
        self._enter_battlefield(
            card,
            controller=controller,
            tapped=bool(plan.prepared_replacement.entry_tapped or (plan.effect_face_down and tapped)),
            battle_protector=plan.prospective_battle_protector,
        )
        if plan.origin == "stack":
            from .control_effects import commit_spell_control

            commit_spell_control(self.host, card)
        from .entry_results import commit_entry_designations
        from .semantic_runtime.entry_designations import commit_linked_entry_life
        commit_linked_entry_life(self.host, plan.prepared_replacement, card)
        commit_entry_designations(self.host, card, color=plan.prepared_replacement.entry_chosen_color,
                                  creature_type=plan.prepared_replacement.entry_chosen_creature_type,
                                  card_name=plan.prepared_replacement.entry_chosen_card_name,
                                  faction=plan.prepared_replacement.entry_chosen_faction,
                                  basic_land_type=plan.prepared_replacement.entry_chosen_basic_land_type,
                                  jeskai_temur_faction=plan.prepared_replacement.entry_chosen_jeskai_temur_faction,
                                  temur_sultai_faction=plan.prepared_replacement.entry_chosen_temur_sultai_faction,
                                  number=plan.prepared_replacement.entry_chosen_number)
        commit_aura_zone_move(
            self.host,
            card,
            plan.aura_entry_plan,
            error_type=GameRuleError,
            prospective_type_line=(
                plan.destination_type_line
                if plan.prospective_aura_characteristics is not None or plan.enter_face is not None
                else None
            ),
            prospective_characteristics=plan.prospective_aura_characteristics,
        )
        pending_attachment = take_pending_attachment(card)
        if pending_attachment is not None:
            # CR 303.4h. Consume the instruction even when the entering
            # face cannot attach. Bestow becomes an Aura on attachment.
            subtypes = self.host._type_parts(plan.destination_type_line)[1]
            if not (subtypes.intersection({"aura", "equipment", "fortification"})
                    or card.annotations.get("bestowed") is True):
                pending_attachment = None
        if pending_attachment is not None:
            try:
                target = self.host._resolve_object(
                    card.controller,
                    pending_attachment.target_ref,
                    zones={pending_attachment.target_zone},
                )
            except GameRuleError:
                target = None
            if target is not None:
                from .attachments import renew_attachment_stickers

                transition = attach_objects(
                    self.state.cards,
                    card,
                    target,
                    source_timestamp=self.next_timestamp(),
                    players=self.state.players,
                )
                renew_attachment_stickers(self.host, card, transition)
        if card.face_down:
            card.known_to = sorted({*card.known_to, card.controller})
            card.revealed_to = sorted(
                set(card.revealed_to).intersection(card.known_to)
            )
        else:
            card.known_to = list(self.host.seats)
            card.revealed_to = list(self.host.seats)
        self.host._refresh_world_supertype_timestamp(
            card,
            gained_at=card.zone_timestamp,
        )

    def _enter_owner_zone(
        self,
        plan: ZoneMovePlan,
        *,
        reveal_to: tuple[str, ...],
    ) -> None:
        card = plan.card
        owner_zone = self.state.players[card.owner].zones[plan.destination]
        if plan.destination == LIBRARY_ZONE:
            index = self.library_insertion_index(len(owner_zone), plan.library_position)
            previous = self._interrupted_top(card.owner) if index == len(owner_zone) else None
            owner_zone.insert(index, card.object_id)
            if previous is not None:
                self._finish_library_reorder(previous, (previous.object_id,))
            card.known_to = [card.owner]
            card.revealed_to = []
            return
        owner_zone.append(card.object_id)
        if plan.destination in PUBLIC_ZONES:
            card.known_to = list(self.host.seats)
            card.revealed_to = list(self.host.seats)
            return
        known = {card.owner, *reveal_to}
        if plan.destination == "hand" and (plan.origin_identity_public or plan.reveal_face_down_departure):
            known.update(self.host.seats)
        card.known_to = sorted(known)
        card.revealed_to = sorted(set(reveal_to))

    def _journal_committed_move(
        self, plan, departure, life_plans, reveals, *, reveal_to, reason, log, unviewed_library_exile,
        discard_effect_origin, discard_reveals,
    ):
        from .semantic_runtime.zone_life_followup import commit_zone_life_batches
        from .rules.cipher import reconcile_cipher_links

        zone_life_records = commit_zone_life_batches(self.host, life_plans)
        finish_self_graveyard_shuffles(self, reveals)
        reconcile_cipher_links(self.host)
        self._journal_move(
            plan, departure, reveal_to=reveal_to, reason=reason, log=log,
            unviewed_library_exile=unviewed_library_exile, discard_effect_origin=discard_effect_origin,
            discard_was_revealed=committed_discard_was_revealed(
                discard_reveals, object_id=plan.card.object_id, departure=departure,
                transition_kind=plan.prepared_replacement.transition_kind,
            ),
        )
        return zone_life_records

    def _journal_move(
        self,
        plan: ZoneMovePlan,
        departure: ZoneDepartureSnapshot,
        *,
        reveal_to: tuple[str, ...],
        reason: str,
        log: bool,
        unviewed_library_exile: bool = False,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        discard_was_revealed: bool = False,
    ) -> None:
        journal_zone_move(
            self.host,
            plan,
            departure,
            reveal_to=reveal_to,
            reason=reason,
            log=log,
            unviewed_library_exile=unviewed_library_exile,
            discard_effect_origin=discard_effect_origin,
            discard_was_revealed=discard_was_revealed,
        )

    def _complete_move(
        self,
        plan: ZoneMovePlan,
        departure: ZoneDepartureSnapshot,
        *,
        reason: str,
        log: bool,
        semantic_events: bool,
        transition_kind: ZoneTransitionKind,
        defer_control_sync: bool = False,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        replacement_journal_viewer: str | None = None, counter_results: list[Any] | None = None,
        zone_life_records=(), committed_reveals=(), token_records=(),
        suspension_arrival=None,
    ) -> None:
        card = plan.card
        if departure.paid_beheld_exile is not None:
            from .beheld_exile_state import commit_beheld_exile_entry

            commit_beheld_exile_entry(self.host, card, departure)
        journal_visibility = None
        if replacement_journal_viewer is not None and (card.face_down or card.zone not in PUBLIC_ZONES):
            journal_visibility = (replacement_journal_viewer, "analyst")
        elif not plan.origin_identity_public and (plan.origin, card.zone) in {
            (LIBRARY_ZONE, "hand"), ("hand", LIBRARY_ZONE),
        }:
            # Both the summary and effect ID can identify a hidden card. Scope
            # this audit entry to its committed audience, even when the
            # requested destination was public.
            journal_visibility = tuple(sorted({card.owner, *card.known_to, "analyst"}))
        log_applied_zone_replacements(
            self.host,
            plan.prepared_replacement,
            card,
            requested_destination=plan.requested_destination,
            visibility=journal_visibility,
            error_type=StateInvariantError,
        )
        suspended_counters = None
        if suspension_arrival is not None:
            from .effect_runtime.cast_spell_suspend import commit_suspension_arrival

            if not semantic_events or defer_control_sync or plan.requested_destination != "exile":
                raise GameRuleError("A suspension arrival requires its immediate exile transition")
            suspended_counters = commit_suspension_arrival(
                self.host, suspension_arrival, card=card, origin=departure.origin,
                origin_identity=departure.logical_object_id, reason=reason,
            )
        committed_counters = entry_results.commit_prepared_entry_results(
            self.host,
            plan.prepared_replacement,
            card,
            reason=reason,
            log=log,
            error_type=StateInvariantError,
        )
        if counter_results is not None: counter_results.extend(committed_counters)
        mark_intrinsic_entry_counters_initialized(
            card,
            destination=card.zone,
            destination_type_line=plan.destination_type_line,
        )
        if not defer_control_sync and card.zone == "battlefield" and departure.origin != "battlefield":
            from .semantic_runtime.modal_spells_death_displaced_runtime import apply_displaced_dinosaurs_entry_effect
            apply_displaced_dinosaurs_entry_effect(self.host, card)
        if not defer_control_sync:
            from .control_effects import synchronize_control_effects
            synchronize_control_effects(self.host, reason="control duration source changed zones")
            from .soulbond_state import end_pairs_containing, reconcile_soulbond_pairs
            if departure.origin == 'battlefield' and plan.destination != 'battlefield':
                end_pairs_containing(self.host, (card.object_id,), reason='paired object left the battlefield')
            reconcile_soulbond_pairs(self.host)
        trigger_batch = self._committed_trigger_batch(((card, departure),), deferred=defer_control_sync)
        if semantic_events:
            from .rules.linked_death_token_copy import death_copy_dispatch_facts

            sources = departure.trigger_sources
            self.host._dispatch_zone_change_events(
                card,
                origin=departure.origin,
                destination=plan.destination,
                origin_controller=departure.controller,
                origin_logical_object_id=departure.logical_object_id,
                origin_data=departure.characteristics,
                origin_counters=departure.counters,
                origin_attachments=departure.attachments,
                origin_attached_to=departure.attached_to,
                departure_sources=sources.sources,
                departure_source_zones=sources.source_zones,
                departure_source_characteristics=(
                    sources.source_characteristics
                ),
                reason=reason,
                transition_kind=transition_kind,
                read_ahead_chapter=(
                    plan.prepared_replacement.read_ahead_chapter
                ),
                **({"discard_effect_origin": discard_effect_origin} if discard_effect_origin is not None else {}),
                **({"discard_was_revealed": True} if committed_discard_was_revealed(
                    committed_reveals, object_id=card.object_id, departure=departure, transition_kind=transition_kind,
                ) else {}),
                **death_copy_dispatch_facts(self.host, departure, plan.destination, transition_kind=transition_kind),
                **{key: value for key, value in _entry_facts(departure, card.zone).items()
                   if key != "putting_player" or value is not None},
                committed_reveals=committed_reveals,
                trigger_batch=trigger_batch,
            )
        if not defer_control_sync:
            if suspended_counters is not None:
                from .counter_placement_events import dispatch_prepared_counter_events

                prepared, results = suspended_counters
                dispatch_prepared_counter_events(self.host, prepared, reason=reason,
                                                 trigger_batch=trigger_batch, results=results)
            dispatch_counter_event_trees(self.host, (plan.prepared_replacement,), reason=reason,
                trigger_batch=trigger_batch, results=committed_counters)
            from .rules.state_triggers import observe_public_state_triggers
            observe_public_state_triggers(self.host,trigger_batch=trigger_batch)
            enqueue_trigger_batch(self.host,trigger_batch)
            from .semantic_runtime.zone_life_followup import publish_zone_life_records

            from .semantic_runtime.graveyard_exile import publish_direct_token_results

            publish_zone_life_records(self.host, zone_life_records)
            publish_direct_token_results(self.host, token_records)
            from .conditional_exile_return import return_from_departure_snapshots
            return_from_departure_snapshots(self.host, ((card, departure),))

    def _committed_trigger_batch(self, snapshots, *, deferred=False):
        batch = resolved_library_exile_trigger_batch(self.host, snapshots, deferred=deferred)
        if batch is not None and any(card.zone == "battlefield" or old.origin == "battlefield" for card, old in snapshots):
            synchronize_day_night(self.host, reason="battlefield membership changed", trigger_batch=batch)
        return batch

    def _departure_exposure(self, cards):
        # Compare endpoints of a transaction, never intermediate sources.
        seats = dict.fromkeys(card.controller for card in cards if card.zone == "battlefield")
        return tuple((seat, top, top.logical_object_id) for seat in seats
                     if seat in self.state.players and (top := self._interrupted_top(seat)) is not None)

    def _finish_departure_exposure(self, exposure):
        for seat, top, identity in exposure:
            if (top.zone == LIBRARY_ZONE and top.logical_object_id == identity
                    and self._interrupted_top(seat) is not top):
                self._finish_library_reorder(top, (top.object_id,))


    def _interrupted_top(self, seat):
        from .semantic_runtime.action_permissions import LibraryTopVisibility, library_top_visibility

        library = self.state.players[seat].zones[LIBRARY_ZONE]
        if library and library[-1] not in self._staged_library_ids and library_top_visibility(self.host, seat, "") is LibraryTopVisibility.PUBLIC:
            return self.state.cards[library[-1]]
        return None

    def _finish_library_reorder(self, previous, members, *, randomized=False):
        for key in members:
            card = self.state.cards[key]
            if card is previous or card.revealed_to:
                self.reset_zone_change(card, LIBRARY_ZONE, revealed_library_reorder=True)
                card.known_to = []
                card.revealed_to = []
            elif randomized:
                card.known_to = []

    def commit_library_partition(self, seat, *, top_top_first, bottom_bottom_first, chooser: str | None = None):
        from .rules.library_partition import commit_ordered_library_partition

        library = self.state.players[seat].zones[LIBRARY_ZONE]
        previous = self._interrupted_top(seat)
        positions = {key: index for index, key in enumerate(library)}
        commit_ordered_library_partition(
            library, top_top_first=top_top_first, bottom_bottom_first=bottom_bottom_first,
        )
        selected = set(top_top_first).union(bottom_bottom_first)
        moved = (key for index, key in enumerate(library)
                 if positions[key] != index and (
                     key in selected or previous is not None and key == previous.object_id
                 ))
        self._finish_library_reorder(previous, moved)
        # Even an unchanged private order is a choice. Remembered positions
        # cannot follow the cards for observers. Live reveals remain separate.
        viewer = seat if chooser is None else chooser
        for key in selected:
            card = self.state.cards[key]
            card.known_to = [viewer] if viewer in card.known_to else []

    def _reorder_library_card(
        self,
        card: CardInstance,
        *,
        library_position: str | int | None,
        reason: str,
        log: bool,
    ) -> None:
        library = self.state.players[card.owner].zones[LIBRARY_ZONE]
        if card.object_id not in library:
            raise GameRuleError("Library card is absent from its owner's library")
        previous = self._interrupted_top(card.owner)
        old_index = library.index(card.object_id)
        library.remove(card.object_id)
        library.insert(
            self.library_insertion_index(len(library), library_position),
            card.object_id,
        )
        if library.index(card.object_id) != old_index:
            moved = [card.object_id]
            if previous is not None and previous is not card and library[-1] != previous.object_id:
                moved.append(previous.object_id)
            self._finish_library_reorder(previous, moved)
        if log:
            self.host._log(
                card.owner,
                "library.reorder",
                f"{card.owner} changed a card's library position.",
                {
                    "position": library_position,
                    JOURNAL_REASON_FIELD: reason,
                },
                visibility=[card.owner, "analyst"],
                importance=1,
                changed_objects=[card.object_id],
                changed_players=[card.owner],
            )

    library_insertion_index = staticmethod(library_insertion_index)

    def dispatch_zone_change_events(
        self,
        card: CardInstance,
        *,
        departure: ZoneDepartureSnapshot,
        destination: str | None,
        reason: str,
        transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY,
        read_ahead_chapter: int | None = None,
        trigger_batch: list[StackItem] | None = None,
        history_pre_recorded: bool = False,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        discard_batch_member: bool = False,
        discard_was_revealed: bool = False,
        committed_reveals: Sequence[Any] = (),
        superseded_arrival_of: CardInstance | None = None,
    ) -> tuple[ZoneChangeOccurrence, list[StackItem], bool]:
        from .rules.city_blessing import synchronize_citys_blessing
        synchronize_citys_blessing(self.host,reason='zone transition before trigger facts')
        occurrence = self._zone_change_occurrence(
            card,
            departure=departure,
            destination=destination,
            reason=reason,
            transition_kind=transition_kind,
            read_ahead_chapter=read_ahead_chapter,
            discard_effect_origin=discard_effect_origin,
            discard_was_revealed=discard_was_revealed,
        )
        owns_trigger_batch = trigger_batch is None
        event_triggers = trigger_batch if trigger_batch is not None else []
        sources = departure.trigger_sources
        dispatch_zone_change_occurrence(
            self.host,
            occurrence,
            card,
            departure_sources=sources.sources,
            departure_source_zones=sources.source_zones,
            departure_source_characteristics=sources.source_characteristics,
            trigger_batch=event_triggers,
            history_pre_recorded=history_pre_recorded,
            committed_reveals=committed_reveals,
            superseded_arrival_of=superseded_arrival_of,
        )
        if occurrence.transition_kind is ZoneTransitionKind.DISCARD and not discard_batch_member:
            dispatch_committed_discard_groups(self.host, (occurrence,), trigger_batch=event_triggers)
        if owns_trigger_batch and occurrence.destination == "battlefield":
            synchronize_day_night(
                self.host,
                reason="bound permanent entered the battlefield",
                trigger_batch=event_triggers,
            )
        return occurrence, event_triggers, owns_trigger_batch

    _zone_change_occurrence = build_zone_change_occurrence

    def order_library_arrivals(self, changes, *, position, reason):
        """Issue the private owner choice before committing an unordered arrival."""
        return self.host._issue_library_arrivals(changes, position=position, reason=reason)

    def move_cards_simultaneously(
        self,
        changes: Sequence[tuple[str, str]],
        *,
        reason: str,
        log: bool = False,
        tapped: bool | None = None,
        tapped_by_object: Mapping[str, bool] | None = None,
        entry_pay_life: Mapping[str, bool] | None = None,
        destination_controllers: Mapping[str, str] | None = None,
        effect_entry_counters: Mapping[str, Sequence[EffectEntryCounter]] | None = None,
        entry_characteristic_additions: Mapping[str, entry_results.EntryCharacteristicAddition] | None = None,
        aura_target_refs: Mapping[str, str] | None = None,
        equipment_entry_targets: Mapping[str, ContinuousObjectIdentity] | None = None,
        replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
        transition_kinds: Mapping[str, ZoneTransitionKind] | None = None,
        prepared_replacements: Mapping[str,PreparedZoneChange] | None = None,
        entry_faces: Mapping[str,str] | None = None,
        entry_instructions: Mapping[str, str] | None = None,
        publish_events: bool = True,
        damage_clears: Sequence[tuple[str, str]] = (),
        attacking_entries: Mapping[str, Any] | None = None,
        blocking_entries: Mapping[str, ContinuousObjectIdentity] | None = None,
        library_order: LibraryArrivalOrder | None = None,
        library_positions: Mapping[str, str] | None = None,
        graveyard_orders=None,
        require_graveyard_order: bool = False,
        discard_effect_origin: DiscardEffectOrigin | None = None,
        putting_players: Mapping[str, str] | None = None,
        exiling_controllers: Mapping[str, str] | None = None,
        private_top_exile=None,
        simultaneous_life=None,
        battle_protectors: Mapping[str, str] | None = None,
        timestamp_orders: tuple[tuple[str, tuple[str, ...]], ...] | None = None,
        triggered_movement_cause=None,
        command_return=None,
    ) -> list[CardInstance]:
        for object_id, _destination in changes:
            card = self.state.cards.get(object_id)
            if card is not None and getattr(card, "object_kind", "card") == "dungeon":
                raise GameRuleError("A dungeon moves only through its Venture and completion rules")
        if simultaneous_life is not None:
            from .life_change import validate_life_change_batch

            validate_life_change_batch(self.host, simultaneous_life)
        if private_top_exile is not None:
            from .rules.private_opponent_top_exile import PrivateTopExileBatch

            from .manifest import ManifestExileBatch

            if not isinstance(private_top_exile, (PrivateTopExileBatch, ManifestExileBatch)):
                raise GameRuleError("Private exile requires its typed batch")
            private_top_exile.validate(self.host, changes)
        changes, transition_kinds = filter_prohibited_zone_transitions(self.host, changes, transition_kinds, triggered_movement_cause)
        if command_return is not None:
            if (replacement_selections or transition_kinds or prepared_replacements is not None
                    or damage_clears or publish_events is not True or require_graveyard_order
                    or any(value is not None for value in (
                        tapped, tapped_by_object, entry_pay_life, destination_controllers, effect_entry_counters,
                        entry_characteristic_additions, aura_target_refs, equipment_entry_targets, entry_faces,
                        entry_instructions, attacking_entries, blocking_entries, library_order, library_positions,
                        graveyard_orders, discard_effect_origin, putting_players, exiling_controllers,
                        private_top_exile, simultaneous_life, battle_protectors, timestamp_orders, triggered_movement_cause,
                    ))):
                raise GameRuleError("A direct command return cannot carry choices or unrelated movement options")
        positions = dict(library_positions or {})
        if positions and (library_order is not None or any(
                (oid, LIBRARY_ZONE) not in changes or position not in ("top", "bottom")
                for oid, position in positions.items())):
            raise GameRuleError("Expected one fixed position for each specified library arrival")
        entry_players = batch_putting_players(self.host, changes, putting_players)
        entry_additions, tapped_entries = entry_results.prepare_simultaneous_entries(self.state, changes, entry_characteristic_additions, tapped_by_object)
        library_owner = validate_ordered_library_destination(
            self.host, self.state.cards, changes, library_order,
        ) if library_order is not None else None
        if blocking_entries is not None:
            from .continuous_effect_model import ContinuousObjectIdentity

            entering = {oid for oid, destination in changes if destination == "battlefield"}
            if not isinstance(blocking_entries, Mapping) or any(
                oid not in entering or oid in (attacking_entries or {})
                or not isinstance(target, ContinuousObjectIdentity)
                for oid, target in blocking_entries.items()
            ):
                raise GameRuleError("Blocking entry requires distinct entrants and typed attackers")
        if attacking_entries:
            from .rules.attacking_card_entry import AttackingEntryRecipient

            entering = {object_id for object_id, destination in changes if destination == 'battlefield'}
            if any(object_id not in entering or not isinstance(recipient, AttackingEntryRecipient)
                for object_id, recipient in attacking_entries.items()):
                raise GameRuleError('Attacking entry requires typed recipients for the entering cards')
        if any(self.state.cards.get(object_id) is not None
                and self.state.cards[object_id].permanent_composition is not None for object_id,_ in changes):
            if timestamp_orders is not None:
                raise GameRuleError("A composed departure requires its own physical timestamp plan")
            if graveyard_orders is not None or require_graveyard_order:
                raise GameRuleError("A composed departure needs its complete physical order")
            if blocking_entries:
                raise GameRuleError("Composed departure cannot carry blocking entries")
            from .composition_ordering import resolve_composition_departure_batch
            return resolve_composition_departure_batch(self,changes,reason=reason,replacement_selections=replacement_selections,
                transition_kinds=transition_kinds,prepared_replacements=prepared_replacements,
                damage_clears=damage_clears,command_return=command_return)
        if command_return is not None:
            from .composition_departure_batch import prepare_command_return
            prepared_replacements = prepare_command_return(self, changes, command_return)
        kinds = normalized_transition_kind_map(changes, transition_kinds, discard_effect_origin=discard_effect_origin)
        controllers = dict(destination_controllers or {})
        aura_targets = dict(aura_target_refs or {})
        faces=dict(entry_faces or {})
        instructions = dict(entry_instructions or {})
        requested_by_id = dict(changes)
        if (type(publish_events) is not bool or set(faces)-{oid for oid,_ in changes}
                or set(instructions) - {oid for oid, _ in changes}
                or any(requested_by_id[oid] != "battlefield" for oid in instructions)
                or any(value not in ("transformed", "converted") for value in instructions.values())):
            raise GameRuleError('Simultaneous entry options changed')
        validate_simultaneous_controllers(changes, controllers, aura_targets, self.host.active_seats)
        for oid, destination in changes:
            if destination != "battlefield" or oid not in self.state.cards:
                continue
            resolved = self._entry_controller(self.state.cards[oid], destination, controllers.get(oid), entry_players.get(oid))
            if resolved is not None:
                controllers[oid] = resolved
        from . import land_entry_coordination
        land_entry_coordination.validate_batched_entry_life_requests(changes, prepared_replacements, entry_pay_life)
        # Discard impossible arrivals before LKI, trigger and replacement
        # snapshots. A card that stays put must never publish a departure.
        if len({oid for oid, _ in changes}) != len(changes):
            raise GameRuleError("A simultaneous move cannot repeat an object")
        actual = []
        failed = set()
        for oid, destination in changes:
            card = self.state.cards.get(oid)
            # CR 111.8, 400.6. Do not announce a replacement choice or
            # publish a successor for an object that cannot move again.
            if card is not None and self._departed_token_cannot_move(card, destination):
                failed.add(oid)
                continue
            if card is not None and self._command_bound(card, destination):
                failed.add(oid)
                continue
            if destination == "battlefield":
                if card is None:
                    raise GameRuleError("An entrant is missing from the current state")
                arrival = physical_entry_plan(
                    self.host, card, faces.get(oid), entry_instruction=instructions.get(oid),
                )
                if arrival.destination != "battlefield":
                    failed.add(oid)
                    if arrival.destination is None:
                        continue
                    destination = arrival.destination
                elif arrival.face is not None:
                    faces[oid] = arrival.face
                if destination == "battlefield" and card.is_card_object:
                    _, line = prepare_move_entry_characteristics(
                        self.host, card, arrival.face, False, destination,
                        cloaked=False, meld_entry=None,
                    )
                    if entry_results.prohibited_entry_type(self.host._type_parts(line)[0]):
                        failed.add(oid)
                        continue
            actual.append((oid, destination))
        requested_changes = changes
        changes = tuple(actual)
        if failed:
            # The snapshot validator normally runs downstream. Check the
            # original typed requests before filtering any suppressed ids.
            from .semantic_runtime.zone_replacement_inputs import validated_zone_change_snapshot_inputs

            validated_zone_change_snapshot_inputs(
                self.host, requested_changes, destination_controllers=controllers,
                entry_characteristics=None, effect_entry_counters=effect_entry_counters,
                mana_colors_spent=None, requested_tapped=tapped_by_object,
                entry_pay_life=entry_pay_life, transition_kinds=kinds, error_type=GameRuleError,
            )
            if prepared_replacements is not None:
                raise GameRuleError("Prepared batch retained an impossible physical entry")
            for oid in failed:
                faces.pop(oid, None)
                controllers.pop(oid, None)
                aura_targets.pop(oid, None)
                entry_players.pop(oid, None)

            def remaining(values):
                return None if values is None else {k: v for k, v in values.items() if k not in failed}

            moving_ids = {oid for oid, _ in changes}
            kinds = {oid: kind for oid, kind in kinds.items() if oid in moving_ids}
            effect_entry_counters = remaining(effect_entry_counters)
            entry_pay_life = remaining(entry_pay_life)
            entry_characteristic_additions = remaining(entry_characteristic_additions)
            attacking_entries = remaining(attacking_entries)
            blocking_entries = remaining(blocking_entries)
            battle_protectors = remaining(battle_protectors)
            equipment_entry_targets = remaining(equipment_entry_targets)
            entry_additions, tapped_entries = entry_results.prepare_simultaneous_entries(
                self.state, changes, entry_characteristic_additions, remaining(tapped_by_object),
            )
        if not changes and (effect_entry_counters or prepared_replacements or replacement_selections):
            raise GameRuleError('Empty zone transactions cannot carry per-object replacement inputs')
        if changes:
            # Validate the entire graph before replacement choices or LKI.
            # Recheck it at commit because choices can suspend preparation.
            for oid, _ in changes:
                card = self.state.cards.get(oid)
                if card is None:
                    raise GameRuleError("A departing object is missing from the current state")
                self._preflight_departure(card)
            changes,prepared,kinds,source_snapshot=self._prepare_simultaneous_zone_batch(changes,controllers,aura_targets,faces,
                tapped=tapped,effect_entry_counters=effect_entry_counters,replacement_selections=replacement_selections,
                kinds=kinds,prepared_replacements=prepared_replacements,log=log,tapped_by_object=tapped_entries,
                discard_effect_origin=discard_effect_origin, entry_pay_life=entry_pay_life,
                entry_characteristic_additions=entry_characteristic_additions,
                capture_entry_choices=battle_protectors is not None)
        if battle_protectors is not None:
            from .rules.batched_entry_choices import preflight_batch_protectors
            preflight_batch_protectors(self.host, changes, prepared if changes else {}, controllers, faces, battle_protectors)
        land_entry_coordination.preflight_batched_entry_life_payments(self.host, prepared if changes else {}, entry_pay_life)
        if changes and discard_effect_origin is not None and self.state.battlefield_entry_player_version is not None:
            entry_players.update({oid: self.state.cards[oid].owner for oid, result in prepared.items()
                if result.transition_kind is ZoneTransitionKind.DISCARD and result.destination == "battlefield"})
        from .rules.batched_entry_choices import entry_timestamp_order, ordered_graveyard_batch

        graveyard_clock = bool(changes) and ordered_graveyard_batch(self.host, changes, prepared, timestamp_orders)
        if graveyard_orders is not None or require_graveyard_order or (graveyard_clock and timestamp_orders is not None):
            validate_prepared_graveyard_orders(
                graveyard_orders, prepared=prepared if changes else {}, cards=self.state.cards,
                apnap_order=self.host.apnap_order(),
            )
        ordered_ids = entry_timestamp_order(self.host, changes, prepared if changes else {}, timestamp_orders,
                                            graveyard=graveyard_clock)
        if changes and damage_clears:
            self._validate_prepared_batch(changes, prepared)
        if damage_clears:
            from .damage_results import clear_damage_for_permanents

            clear_damage_for_permanents(self.host, damage_clears)
        if not changes:
            if simultaneous_life is not None:
                from .effect_runtime.life_effects import commit_prepared_life_effect_changes

                commit_prepared_life_effect_changes(self.host, simultaneous_life)
            return []
        committed_counters = []
        # CR 401.6. An intermediate arrival is never exposed between
        # members of a simultaneous batch. Stage bottom orders at the bottom
        # so the old top also retains its identity when it remains exposed.
        if library_order is not None and library_order.position != "top" and library_order.position != 1:
            positions = {oid: "bottom" for oid in library_order.members}
        exposure = self._departure_exposure(self.state.cards[oid] for oid, _ in changes)
        component_stamps = {}
        prior_staging = self._staged_library_ids
        prior_stickers, self._entry_sticker_stamps = self._entry_sticker_stamps, {}
        self._staged_library_ids = prior_staging.union(
            oid for oid, move in prepared.items() if move.destination == LIBRARY_ZONE
        )
        try:
            snapshots,reveals=self._commit_simultaneous_zone_batch(changes,prepared,kinds,controllers,aura_targets,faces,
                source_snapshot,reason=reason,log=log,entry_players=entry_players,private_top_exile=private_top_exile,
                battle_protectors=battle_protectors, counter_results=committed_counters,
                discard_effect_origin=discard_effect_origin, equipment_entry_targets=equipment_entry_targets,
                library_positions=positions, ordered_ids=ordered_ids,
                entry_additions=entry_additions, component_stamps=component_stamps,
                exiling_controllers=exiling_controllers)
        finally:
            self._staged_library_ids = prior_staging
            self._entry_sticker_stamps = prior_stickers
        commit_zone_arrival_order(self.state, snapshots, library_order, library_owner, graveyard_orders,
                                  commit_library=commit_ordered_library_arrivals)
        from .continuous_effect_state import commit_entry_components
        commit_entry_components(self.host, entry_additions, component_stamps)
        self._finish_departure_exposure(exposure)
        return self._publish_simultaneous_zone_batch(snapshots,prepared,kinds,reason=reason,
            publish_events=publish_events,attacking_entries=attacking_entries, blocking_entries=blocking_entries, discard_effect_origin=discard_effect_origin,
            simultaneous_life=simultaneous_life, counter_results=committed_counters, committed_reveals=reveals)

    def _validate_move_origin(self, oid, destination, plan):
        card = self.state.cards.get(oid)
        if (card is None or card.object_id != oid or not isinstance(plan, PreparedZoneChange) or plan.object_id != oid
                or plan.logical_object_id != card.logical_object_id
                or plan.origin != card.zone or plan.requested_destination != destination):
            raise GameRuleError("A prepared batch must match each current zone object")

    def _validate_prepared_batch(self, changes, prepared):
        if len(changes) != len(prepared) or {oid for oid, _ in changes} != set(prepared):
            raise GameRuleError("Prepared movements must match the complete simultaneous batch")
        for oid, destination in changes:
            self._validate_move_origin(oid, destination, prepared[oid])
        # A broken last relation must fail before the first move or reveal.
        for oid, _ in changes:
            self._preflight_departure(self.state.cards[oid])

    def _commit_simultaneous_zone_batch(self,changes,prepared,kinds,controllers,aura_targets,faces,source_snapshot,*,reason,log,destination_timestamp=None,entry_players=None,private_top_exile=None,battle_protectors=None,counter_results=None,discard_effect_origin=None,equipment_entry_targets=None,library_positions=None,ordered_ids=(),entry_additions=(),component_stamps=None,exiling_controllers=None):
        """Commit an already validated group without publishing partial facts."""
        self._validate_prepared_batch(changes, prepared)
        for object_id, destination in changes:
            validate_zone_transition_request(
                self.state.cards, object_id, destination,
                kinds.get(object_id, ZoneTransitionKind.ORDINARY),
            )
        reveals = prepare_zone_side_effects(self.host, prepared.values())
        snapshots = capture_simultaneous_departures(
            self.host, changes, source_snapshot=source_snapshot, putting_players=entry_players,
            exiling_controllers=exiling_controllers,
        )
        self.pin_characteristic_departures(
            tuple(snapshot[0] for snapshot in snapshots)
        )
        entry_stamps = self._reserve_entry_timestamps(ordered_ids)
        if destination_timestamp is None and len(entry_stamps) != len(changes):
            destination_timestamp = self.next_timestamp()
        if entry_additions and getattr(self.state, "entry_timestamp_version", None) == 1:
            # CR 613.7n. Reserve the later stamp now, before event side effects.
            # Native EntryCharacteristicPlans.commit groups by the typed addition.
            groups = {}
            for oid, counter, addition in entry_additions:
                if oid in prepared and prepared[oid].destination == "battlefield":
                    groups.setdefault(addition, set()).add((oid, counter))
            for addition, recipients in groups.items():
                component_stamps[addition.source, frozenset(recipients)] = self.next_timestamp()
        from .protection_attachment_exceptions import simultaneous_protection_attachment_entries
        from .semantic_runtime.modal_spells_death_displaced_runtime import (
            apply_displaced_dinosaurs_entry_effect,
            capture_displaced_dinosaurs_sources,
        )

        pile = None
        if private_top_exile is not None:
            from .manifest import ManifestExileBatch

            if isinstance(private_top_exile, ManifestExileBatch):
                pile = private_top_exile
        displaced_sources = capture_displaced_dinosaurs_sources(self.host)
        entrants = (card.object_id for card, departure in snapshots
                    if departure.origin != "battlefield" and prepared[card.object_id].destination == "battlefield")
        with simultaneous_protection_attachment_entries(self.state, entrants):
            for object_id, destination in changes:
                self.move_card(
                    object_id,
                    destination,
                    zone_timestamp=entry_stamps.get(object_id, destination_timestamp),
                    position=(library_positions or {}).get(object_id, "top"),
                    controller=controllers.get(object_id),
                    aura_target_ref=aura_targets.get(object_id),
                    battle_protector=(battle_protectors or {}).get(object_id),
                    tapped=prepared[object_id].requested_tapped,
                    entry_pay_life=prepared[object_id].requested_entry_pay_life,
                    enter_face=faces.get(object_id),
                    reason=reason,
                    log=log,
                    semantic_events=False,
                    prepared_replacement=prepared[object_id],
                    characteristic_lki_prepared=True,
                    transition_kind=kinds.get(object_id, ZoneTransitionKind.ORDINARY),
                    defer_control_sync=True,
                    _devour_batch=True, _counter_results=counter_results,
                    _journal_discard_origin=discard_effect_origin,
                    _journal_discard_reveals=reveals,
                    **({"_manifest_exile_batch": pile} if pile is not None else {}),
                    **({"unviewed_library_exile": True} if private_top_exile is not None
                       and prepared[object_id].origin == LIBRARY_ZONE else {}),
                )
            if displaced_sources:
                for card, departure in snapshots:
                    if departure.origin != "battlefield" and card.zone == "battlefield":
                        apply_displaced_dinosaurs_entry_effect(
                            self.host, card, eligible_sources=displaced_sources
                        )
            if equipment_entry_targets:
                from .rules.graveyard_attached_return import commit_equipment_entry_attachments

                commit_equipment_entry_attachments(self.host, snapshots, equipment_entry_targets, reason)
        if entry_stamps:
            from .zone_transition_journal import journal_entry_timestamps

            journal_entry_timestamps(self.host, entry_stamps, destination=prepared[next(iter(entry_stamps))].destination)
        record_simultaneous_protection_attachments(self.host, snapshots)
        if private_top_exile is not None and pile is None:
            for card, _ in snapshots:
                private_top_exile.grant_committed(card)
        fixed = frozenset(oid for oid, requested in changes
                          if requested == LIBRARY_ZONE and prepared[oid].destination == LIBRARY_ZONE)
        # A redirect to shuffle may have been staged below a fixed bottom card.
        # Restore fixed slots before selecting the randomized complement.
        if reveals and library_positions:
            for oid, _ in changes:
                if oid in fixed and library_positions.get(oid) == "bottom":
                    library = self.state.players[self.state.cards[oid].owner].zones[LIBRARY_ZONE]
                    library.remove(oid)
                    library.insert(0, oid)
        finish_self_graveyard_shuffles(self, reveals, fixed_arrivals=fixed)
        return snapshots, reveals

    def _publish_simultaneous_zone_batch(
        self, snapshots, prepared, kinds, *, reason, publish_events=True,
        attacking_entries=None, blocking_entries=None, discard_effect_origin=None, simultaneous_life=None, counter_results=(), committed_reveals=(),
    ):
        """Seal history and discover triggers after every group member commits."""
        from .semantic_runtime.zone_life_followup import commit_zone_life_batches, publish_zone_life_records

        if simultaneous_life is not None:
            from .life_change import commit_life_change_batch

            commit_life_change_batch(self.host, simultaneous_life, dispatch_events=False)
        from .semantic_runtime.graveyard_exile import commit_direct_token_results, publish_direct_token_results

        token_records = commit_direct_token_results(self.host, prepared)
        zone_life_records = commit_zone_life_batches(self.host, prepared.values())
        from .control_effects import synchronize_control_effects
        synchronize_control_effects(self.host, reason="control duration sources changed zones simultaneously")
        from .rules.city_blessing import synchronize_citys_blessing
        synchronize_citys_blessing(self.host,reason='simultaneous zone transitions before trigger facts')
        from .soulbond_state import end_pairs_containing, reconcile_soulbond_pairs
        end_pairs_containing(self.host,
            (card.object_id for card, departure in snapshots if departure.origin == 'battlefield'
             and card.zone != 'battlefield'), reason='paired objects left simultaneously')
        reconcile_soulbond_pairs(self.host)
        if attacking_entries:
            from .rules.attacking_card_entry import commit_attacking_entry

            for card, _departure in snapshots:
                if card.object_id in attacking_entries:
                    commit_attacking_entry(self.host, card, attacking_entries[card.object_id])
        block_items = []
        if blocking_entries:
            from .block_transition_engine_adapter import commit_engine_put_blocking
            from .combat_relationship_state import BlockDeclarationAssignment

            groups = {}
            for card, departure in snapshots:
                identity = blocking_entries.get(card.object_id)
                if identity is None or card.zone != "battlefield" or departure.origin == "battlefield":
                    continue
                attacker = self.state.cards.get(identity.object_id)
                if attacker is None or attacker.logical_object_id != identity.logical_object_id:
                    continue
                groups.setdefault(card.controller, []).append(
                    BlockDeclarationAssignment(card.object_id, attacker.object_id)
                )
            for controller, assignments in groups.items():
                commit_engine_put_blocking(
                    self.host, controller=controller, assignments=assignments, trigger_batch=block_items,
                )
        occurrences = capture_batch_occurrences(
            self, snapshots, prepared, kinds, reason, discard_effect_origin, committed_reveals,
        )
        for occurrence in occurrences:
            record_zone_change_history(self.host, occurrence)
        trigger_batch = self._committed_trigger_batch(snapshots)
        trigger_batch.extend(block_items)
        dispatch_counter_event_trees(self.host, tuple(prepared.values()), reason=reason, trigger_batch=trigger_batch, results=counter_results)
        if publish_events:
            dispatch_committed_batch_zone_events(
                self.host, snapshots, occurrences,
                trigger_batch=trigger_batch, committed_reveals=committed_reveals,
            )
        from .rules.state_triggers import observe_public_state_triggers
        observe_public_state_triggers(self.host,trigger_batch=trigger_batch)
        enqueue_trigger_batch(self.host, trigger_batch)
        if simultaneous_life is not None:
            from .player_result_events import dispatch_life_gain_records, dispatch_life_loss_records

            dispatch_life_loss_records(self.host, simultaneous_life.records)
            dispatch_life_gain_records(self.host, simultaneous_life.records)
        publish_zone_life_records(self.host, zone_life_records)
        publish_direct_token_results(self.host, token_records)
        from .conditional_exile_return import return_from_departure_snapshots
        return_from_departure_snapshots(self.host, snapshots)
        return [card for card, _departure in snapshots]

    def _validate_batch_replacement(self, oid, destination, plan, controllers, entry_characteristics, kinds):
        prepare_zone_change_replacement(self.host,self.state.cards[oid],destination,
            destination_controller=controllers.get(oid),entry_characteristics=entry_characteristics.get(oid),
            requested_tapped=plan.requested_tapped,entry_pay_life=plan.requested_entry_pay_life,
            transition_kind=kinds.get(oid,ZoneTransitionKind.ORDINARY),prepared=plan,error_type=GameRuleError)

    def _prepare_simultaneous_zone_batch(self,changes,controllers,aura_targets,faces,*,tapped,
            effect_entry_counters,replacement_selections,kinds,prepared_replacements,log,tapped_by_object=None,
            discard_effect_origin=None,entry_pay_life=None,entry_characteristic_additions=None,capture_entry_choices=False):
        """Capture sources and validate every entry/sacrifice plan before movement."""
        entry_characteristics = {
            object_id: entry_results.prospective_entry_characteristics(
                self.host, card=self.state.cards[object_id], enter_face=faces.get(object_id),
                addition=(entry_characteristic_additions or {}).get(object_id),
            )
            for object_id, destination in changes
            if destination == "battlefield"
        }
        from .zone_trigger_processing import batch_needs_departure_observer_facts

        capture_lki = batch_needs_departure_observer_facts(self.host, changes)
        source_snapshot = capture_zone_trigger_snapshot(self.host, self.semantic_event_sources(), capture_lki=capture_lki)
        sources = source_snapshot.sources
        prepared = prepare_zone_change_replacement_batch(
            self.host,
            tuple(changes),
            requested_tapped={
                object_id: (tapped_by_object or {}).get(object_id, bool(tapped) if tapped is not None else False)
                for object_id, _destination in changes
            },
            destination_controllers={
                object_id: controllers[object_id]
                for object_id, destination in changes
                if destination == "battlefield" and object_id in controllers
            },
            entry_characteristics=entry_characteristics,
            effect_entry_counters=effect_entry_counters,
            entry_pay_life=entry_pay_life,
            sources=sources,
            source_zones=source_snapshot.source_zones,
            selections=tuple(replacement_selections),
            transition_kinds=kinds,
            error_type=GameRuleError,
            discard_effect_origin=discard_effect_origin,
        ) if prepared_replacements is None else dict(prepared_replacements)
        self._validate_prepared_batch(changes, prepared)
        # Prohibited entries are dropped before the full per-move validation
        # below. They must not be usable to suppress a later incarnation.
        for oid, destination in changes:
            plan = prepared[oid]
            card = self.state.cards[oid]
            if self._command_bound(card, plan.destination):
                raise GameRuleError("A replacement cannot remove a bound command card")
            if plan.entry_prohibited:
                self._validate_batch_replacement(oid, destination, prepared[oid], controllers, entry_characteristics, kinds)
        changes = tuple((object_id, destination) for object_id, destination in changes
                        if not prepared[object_id].entry_prohibited)
        from .rules.batched_entry_choices import preflight_batch_auras
        changes = preflight_batch_auras(self.host, changes, prepared, entry_characteristics, controllers, aura_targets, log,
                                        capture_choices=capture_entry_choices)
        if not changes:return (),prepared,kinds,source_snapshot
        prepared={object_id:prepared[object_id] for object_id,_destination in changes}
        from .zone_devour import expand_devour_zone_plans
        from .rules.graveyard_entry_copy import expand_graveyard_copy_zone_plans
        changes,prepared,kinds=expand_devour_zone_plans(self.host,changes,prepared,kinds)
        changes,prepared,kinds=expand_graveyard_copy_zone_plans(self.host,changes,prepared,kinds)
        from .semantic_runtime.entry_cost_preparation import expand_entry_land_discards, expand_entry_land_sacrifices
        changes,prepared,kinds=expand_entry_land_discards(self.host,changes,prepared,kinds,error_type=GameRuleError)
        changes,prepared,kinds=expand_entry_land_sacrifices(self.host,changes,prepared,kinds,error_type=GameRuleError)
        for oid,destination in changes:
            self._validate_batch_replacement(oid, destination, prepared[oid], controllers, entry_characteristics, kinds)
        from .semantic_runtime.zone_life_followup import validate_zone_life_batches

        from .semantic_runtime.graveyard_exile import validate_direct_token_results

        validate_zone_life_batches(self.host, prepared.values())
        validate_direct_token_results(self.host, prepared)
        if not capture_lki and batch_needs_departure_observer_facts(self.host, changes):
            # Expanded entry payments can introduce battlefield departures.
            source_snapshot = capture_zone_trigger_snapshot(self.host, sources)
        return changes,prepared,kinds,source_snapshot

    def move_exiled_cards_to_library_bottom_random(
        self,
        object_ids: Sequence[str],
        *,
        owner: str,
        randomization_key: str,
        reason: str,
        replacement_selections: Sequence[str | Mapping[str,Any]]=(),
    ) -> tuple[CardInstance, ...]:
        """Move one public exile group to its owner's library bottom at random."""

        self.host._require_seat(owner)
        if type(randomization_key) is not str or not randomization_key:
            raise GameRuleError(
                "Random-bottom movement requires an identity key"
            )
        if isinstance(object_ids, (str, bytes)):
            raise GameRuleError("Random-bottom movement requires a sequence of card identities")
        normalized = tuple(object_ids)
        if any(
            type(object_id) is not str or not object_id
            for object_id in normalized
        ):
            raise GameRuleError(
                "Random-bottom object identities must be nonempty strings"
            )
        if len(normalized) != len(set(normalized)):
            raise GameRuleError("Random-bottom object identities must be unique")
        cards = tuple(
            self.state.cards.get(object_id) for object_id in normalized
        )
        if any(
            card is None or card.object_id != oid or not card.is_card_object
            or card.owner != owner or card.zone != EXILE_ZONE or card.face_down
            for oid, card in zip(normalized, cards)
        ):
            raise GameRuleError(
                "Random-bottom movement requires current exiled cards of one owner in public exile"
            )
        if not normalized:
            return ()
        ordered = list(normalized)
        self._shuffle_private_pile(ordered, f"{owner}|library-bottom-random|{randomization_key}")
        moved = tuple(
            self.move_cards_simultaneously(
                [(object_id, LIBRARY_ZONE) for object_id in ordered],
                reason=reason,
                log=False,
                replacement_selections=replacement_selections,
            )
        )
        library = self.state.players[owner].zones[LIBRARY_ZONE]
        bottom = [
            object_id
            for object_id in ordered
            if self.state.cards[object_id].zone == LIBRARY_ZONE
            and self.state.cards[object_id].owner == owner
        ]
        bottom_set = set(bottom)
        library[:] = [
            *bottom,
            *(object_id for object_id in library if object_id not in bottom_set),
        ]
        self.host._log(
            owner,
            "library.bottom.random",
            f"{owner} put {len(bottom)} card(s) on the bottom at random.",
            {"count": len(bottom), JOURNAL_REASON_FIELD: reason},
            importance=2,
            changed_objects=bottom,
            changed_players=[owner],
        )
        return moved

    def reveal_library_search_results(
        self, seat: str, object_ids: Sequence[str], *, public: bool,
        expected_zone: str = LIBRARY_ZONE, announce_public_results: bool = False,
    ) -> None:
        """Retain found-card knowledge before a search's shuffle or placement."""
        self.host._require_seat(seat)
        cards = validated_library_search_results(self.state, seat, object_ids, public=public,
            expected_zone=expected_zone, announce=announce_public_results)
        self._reveal_library_result_cards(seat, cards, public=public)
        if public and cards:
            publish_library_search_reveal(self.host, seat, cards, announce=announce_public_results)

    def reveal_selected_library_cards(self, seat: str, object_ids: Sequence[str]) -> None:
        """Reveal the selected physical cards without revealing their library order."""
        self.host._require_seat(seat, in_game=True)
        cards = validated_library_search_results(self.state, seat, object_ids, public=True,
                                                  expected_zone=LIBRARY_ZONE, announce=True)
        if cards:
            shown = [{"ref": card.ref, "name": card.printed_name} for card in sorted(cards, key=lambda card: card.ref)]
            self.host._log(seat, "library.reveal", f"{seat} revealed {', '.join(row['name'] for row in shown)}.",
                           {"player": seat, "cards": shown}, changed_objects=object_ids, changed_players=[seat])

    def _reveal_library_result_cards(self, seat, cards, *, public):
        viewers = set(self.host.seats) if public else {seat}
        for card in cards:
            card.known_to = sorted(set(card.known_to).union(viewers))
            if public:
                card.revealed_to = sorted(set(card.revealed_to).union(viewers))

    def _shuffle_private_pile(self, ordered: list[str], stream: str) -> None:
        """Permute a server-only working pile without publishing a library event."""
        if (type(stream) is not str or not stream or type(ordered) is not list
                or any(type(key) is not str or not key for key in ordered)
                or len(set(ordered)) != len(ordered)):
            raise GameRuleError("A private permutation requires unique members and a stream")
        random.Random(f"{self.state.config.seed}|{stream}").shuffle(ordered)

    def shuffle_library(
        self, seat: str, *, reason: str = "shuffle",
        excluded_object_ids: Sequence[str] = (),
        actor: str | None = None,
        shuffling_player: str | None = None,
        occurrences: int = 1,
    ) -> None:
        self.host._require_seat(seat)
        if shuffling_player not in (None, seat, actor):
            self.host._require_seat(shuffling_player)
        if actor is None:
            actor = seat
        elif actor != seat:
            self.host._require_seat(actor)
        player = self.state.players[seat]
        excluded = set(excluded_object_ids)
        if len(excluded) != len(excluded_object_ids) or any(
            object_id not in player.zones[LIBRARY_ZONE]
            or self.state.cards[object_id].owner != seat
            or self.state.cards[object_id].zone != LIBRARY_ZONE
            for object_id in excluded
        ):
            raise GameRuleError("Shuffle exclusions must be unique current library objects")
        if type(occurrences) is not int or occurrences < 1:
            raise GameRuleError("Shuffle multiplicity must be a positive integer")
        count = int(player.stats.get("shuffle_count", 0)) + 1
        shuffled = [
            object_id for object_id in player.zones[LIBRARY_ZONE]
            if object_id not in excluded
        ]
        previous = self._interrupted_top(seat)
        self._shuffle_private_pile(shuffled, f"{seat}|shuffle|{count}")
        remaining = iter(shuffled)
        player.zones[LIBRARY_ZONE][:] = [
            object_id if object_id in excluded else next(remaining)
            for object_id in player.zones[LIBRARY_ZONE]
        ]
        self._finish_library_reorder(previous, shuffled, randomized=True)
        # CR 701.24f. One physical permutation, distinct committed occurrences.
        for occurrence in range(count, count + occurrences):
            player.stats["shuffle_count"] = occurrence
            self._publish_shuffle(actor, seat, reason, occurrence, shuffling_player)

    def _publish_shuffle(self, actor, seat, reason, count, shuffling_player):
        self.host._log(
            actor,
            "library.shuffle",
            f"{seat} shuffled." if actor == seat else f"{actor} shuffled {seat}'s library.",
            {JOURNAL_REASON_FIELD: reason, "count": count},
            importance=0,
            changed_players=[seat],
        )
        from .rules.opponent_library_shuffle import dispatch_committed_library_shuffle

        if shuffling_player in (None, seat):
            dispatch_committed_library_shuffle(self.host, seat, count)


__all__ = [
    "ZoneDepartureSnapshot",
    "ZoneMovePlan",
    "ZoneTransitionHost",
    "ZoneTransitionOwner",
]
