"""Zone transitions, library ordering and controlled access to hidden cards."""

from __future__ import annotations
from ..semantic_runtime.exploit_intent import ExploitSacrificeIntent
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
import random
from ..errors import GameRuleError
from ..effect_runtime.hand_inspection import commit_hand_inspection
from ..carddb_characteristics import library_reveal_printed_identity
from ..semantic_runtime.intents import RevealEachLibraryTopIntent
from ..rules.library_scry import ScryError, commit_scry_arrangement
from ..rules.library_surveillance import SurveilError, commit_surveil_arrangement
from ..replacement.immutable import thaw_value
from ..semantic_runtime import (
    ChooseOneRestBottomRandomIntent,
    InspectHandIntent,
    LibrarySelectionIntent,
    MoveLibraryCardsToBottomIntent,
    ScryLibraryIntent,
    SurveilLibraryIntent,
    MoveObjectsSimultaneouslyIntent,
    MovePublicZoneSetIntent,
    RecordZoneMoveIntent,
    ReorderLibraryTopIntent,
    ReturnCardsToLibraryTopIntent,
    RevealLibraryCardsIntent,
    ShuffleLibraryIntent,
    ZoneMoveIntent,
)
from .public_zone_move_intent import commit_public_zone_move_intent
from ..semantic_runtime.zone_replacements import prepare_zone_change_replacement


def _track_top_reveal(host, intent, refs):
    """Bind temporary public visibility to the resolving object and original top."""
    end = intent.end_public_top_visibility
    ref = intent.public_top_stack_ref
    if type(end) is not bool:
        raise GameRuleError("Invalid end of public reveal")
    if not end and ref is None:
        return
    if (type(ref) is not str or not ref or len(refs) != 1 or intent.public is not True
            or intent.actor != intent.player or intent.viewer != intent.actor
            or intent.retain_public_top_visibility is end
            or (intent.announce_public_prefix or intent.announce_public_top) is end):
        raise GameRuleError("Expected one bound public top reveal")
    item = next((i for i in host.state.stack if i.ref == ref), None)
    if (item is None or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True):
        raise GameRuleError("Public top reveal lost its resolving source")
    card = host.state.cards[host.state.players[intent.player].zones["library"][-1]]
    key = "retained_public_top"
    if not end:
        if key in item.context:
            raise GameRuleError("A public top reveal is already active")
        item.context[key] = {"ref": card.ref, "actor": intent.actor, "previous": list(card.revealed_to)}
        return
    saved = item.context.get(key)
    if (not isinstance(saved, dict) or saved.get("ref") != card.ref or saved.get("actor") != intent.actor
            or not isinstance(saved.get("previous"), list)
            or not all(isinstance(seat, str) and seat in host.seats for seat in saved["previous"])
            or set(card.revealed_to) != set(host.seats) or not set(host.seats).issubset(card.known_to)):
        raise GameRuleError("The original public top reveal is no longer active")
    card.revealed_to = list(saved["previous"])
    del item.context[key]


class ZoneIntentMixin:
    def public_zone_move_active_seats(self) -> tuple[str, ...]:
        return tuple(self.active_seats)

    def public_zone_move_apnap_order(self) -> tuple[str, ...]:
        return tuple(self.apnap_order())

    def public_zone_move_object_rows(self, actor: str):
        return tuple(self._semantic_choice_object_rows(actor))

    def public_zone_move_rules_names(self, row) -> tuple[str, ...]:
        from ..carddb_characteristics import public_object_rules_names

        card = self.state.cards[row.object_id]
        return public_object_rules_names(card, self._effective_card_data(card), self.card_record(card))

    def move_public_zone_set_intent(
        self,
        intent: MovePublicZoneSetIntent,
    ):
        return commit_public_zone_move_intent(self, intent)

    def _resolve_zone_move_card(self, intent: ZoneMoveIntent):
        """Check the chosen incarnation and entry restrictions before planning replacements."""
        try:
            card = self._resolve_object(
                intent.actor,
                intent.object_ref,
                zones=set(intent.expected_zones),
                owned_only=intent.owned_only,
                controlled_only=intent.controlled_only,
            )
        except GameRuleError:
            if intent.optional_if_missing:
                return None
            raise
        if (
            intent.expected_zone_change_counter is not None
            and card.zone_change_counter
            != intent.expected_zone_change_counter
        ):
            if intent.optional_if_missing:
                return None
            raise GameRuleError(
                "The selected object is no longer the expected zone incarnation"
            )
        types, _, _ = self._type_parts(
            str(self._effective_card_data(card).get("type_line") or "")
        )
        if any(required not in types for required in intent.required_types):
            raise GameRuleError(
                "The selected object no longer has the required card type"
            )
        if intent.destination == "battlefield":
            from ..semantic_runtime.entry_admission import creature_card_entry_is_prohibited

            if creature_card_entry_is_prohibited(self, card, face_down=intent.library_face_down_entry):
                return None
        return card, types

    def move_object_intent(self, intent: ZoneMoveIntent) -> str:
        from ..semantic_runtime.borg_return_intent import LibraryAssimilationIntent

        if isinstance(intent, LibraryAssimilationIntent):
            from ..rules.borg_entry_setting import commit_library_assimilation
            from .reveal_until_library_selection import finish_grouped_assimilation

            # Resolve by physical identity under the public receipt, never by a
            # name lookup into an opponent's private library. Prohibition of the
            # selected entry does not cancel the independent remainder.
            card = self.state.cards.get(intent.endpoint.object_id)
            selected = tuple(thaw_value(row) for row in intent.replacement_selections)
            result = commit_library_assimilation(self, card, intent, selected)
            try:
                finish_grouped_assimilation(self, intent.receipt, intent.object_ref)
            except (KeyError, TypeError, ValueError) as exc:
                raise GameRuleError("The original public library remainder changed") from exc
            return result
        resolved = self._resolve_zone_move_card(intent)
        if resolved is None:
            return ""
        card, types = resolved
        tapped: bool | None = None
        if intent.tapped_policy == "land_entry":
            record = self.card_record(card)
            if record is None or not record.is_land:
                raise GameRuleError("Land-entry movement requires a land card")
        elif intent.tapped_policy == "tapped":
            tapped = True
        elif intent.tapped_policy == "untapped":
            tapped = False
        replacement_selections = tuple(
            thaw_value(value) for value in intent.replacement_selections
        )
        from .zone_move_identity import DelayedBottomDrawIntent

        if isinstance(intent, DelayedBottomDrawIntent):
            from ..rules.reanimation_followup import commit_delayed_bottom_draw

            return commit_delayed_bottom_draw(self, card, intent, replacement_selections)
        prepared_replacement = None
        if intent.entry_enchantment is not None:
            from ..zone_transitions import ZoneTransitionOwner

            if intent.new_controller != card.owner:
                raise GameRuleError("Enchantment return requires its original owner's control")
            ZoneTransitionOwner(self).move_card(
                card.object_id, "battlefield", controller=card.owner, tapped=tapped, reason=intent.reason,
                semantic_events=intent.semantic_events, putting_player=intent.actor,
                replacement_selections=replacement_selections, resolution_entry_enchantment=intent.entry_enchantment,
            )
            return card.ref if card.zone == "battlefield" else ""
        from ..rules.artifact_entry import ArtifactReturnIntent, ArtifactSetting
        if isinstance(intent, ArtifactReturnIntent):
            from ..zone_transitions import ZoneTransitionOwner
            if not card.is_card_object or card.is_token:
                return ""
            moved = ZoneTransitionOwner(self).move_card(
                card.object_id, "battlefield", controller=intent.actor, reason=intent.reason,
                semantic_events=True, putting_player=intent.actor, replacement_selections=replacement_selections,
                resolution_entry_enchantment=ArtifactSetting(intent.entry_source_ref))
            return moved.ref if moved.zone == "battlefield" else ""
        from ..semantic_runtime.borg_return_intent import BorgReturnIntent
        if isinstance(intent, BorgReturnIntent):
            from ..rules.borg_assimilation import commit_assimilation_return

            return commit_assimilation_return(self, card, intent, replacement_selections)
        if intent.library_face_down_entry:
            from ..zone_transitions import ZoneTransitionOwner
            ZoneTransitionOwner(self).move_card(card.object_id, 'battlefield', controller=intent.actor,
                manifest_entry=intent.manifest_entry, cloak_entry=intent.cloak_entry,
                reason=intent.reason, semantic_events=True, putting_player=intent.actor,
                replacement_selections=replacement_selections)
            return card.ref if card.zone == 'battlefield' and card.face_down else ''
        from ..semantic_runtime.entry_enchantment_return_intent import EntryEnchantmentReturnIntent

        if isinstance(intent, EntryEnchantmentReturnIntent):
            from ..rules.entry_enchantment_setting import EntryEnchantmentSetting
            from ..zone_transitions import ZoneTransitionOwner

            if not card.is_card_object or card.is_token or card.owner != intent.new_controller:
                return ""
            moved = ZoneTransitionOwner(self).move_card(
                card.object_id, "battlefield", controller=card.owner, tapped=tapped, reason=intent.reason,
                semantic_events=True, putting_player=intent.actor, replacement_selections=replacement_selections,
                resolution_entry_enchantment=EntryEnchantmentSetting(intent.entry_source_ref),
            )
            return moved.ref if moved.zone == "battlefield" else ""
        if intent.suspend_source is not None:
            from ..rules.targeted_time import suspend_selected
            return suspend_selected(self, card, intent, types, replacement_selections)
        if intent.transformed_entry:
            from ..linked_exile_return import return_tapped_transformed_graveyard_card

            return return_tapped_transformed_graveyard_card(self, card, intent, replacement_selections)
        if intent.effect_entry_counters:
            prepared_replacement = prepare_zone_change_replacement(
                self,
                card,
                intent.destination,
                destination_controller=intent.new_controller,
                requested_tapped=tapped is True,
                effect_entry_counters=intent.effect_entry_counters,
                transition_kind=intent.transition_kind,
                selections=replacement_selections,
                error_type=GameRuleError,
            )
            replacement_selections = ()
        from .public_zone_move_intent import commit_single_zone_move

        return commit_single_zone_move(
            self, card, intent, types=types, tapped=tapped,
            selections=replacement_selections, prepared=prepared_replacement,
        )

    def exploit_sacrifice_intent(self,intent: ExploitSacrificeIntent):
        from ..zone_trigger_processing import capture_departure_trigger_sources
        from ..zone_trigger_events import ZoneTransitionKind
        card=self._resolve_object(intent.actor,intent.object_refs[0],zones={'battlefield'},controlled_only=True)
        if card.logical_object_id!=intent.sacrificed_identity or card.phased_out:
            raise GameRuleError('Exploit selected sacrifice incarnation changed')
        if 'creature' not in self._type_parts(str(self._effective_card_data(card)['type_line']))[0]:
            raise GameRuleError('Exploit can sacrifice only a creature')
        snapshot=capture_departure_trigger_sources(self,semantic_events=True,origin='battlefield')
        source=next((candidate for candidate in snapshot.sources if candidate.ref==intent.source_ref
                     and candidate.logical_object_id==intent.source_identity),None)
        self._move_cards_simultaneously([(card.object_id,'graveyard')],reason=intent.reason,log=False,
            replacement_selections=intent.replacement_selections,transition_kinds={card.object_id:ZoneTransitionKind.SACRIFICE})
        committed=any(event.object_incarnation==intent.sacrificed_identity for event in self._current_turn_history('permanent_sacrificed'))
        if committed and source is not None:
            from ..zone_trigger_events import sealed_public_characteristic_facts
            details={'card':source.ref,'controller':source.controller,'player':intent.actor,
                'exploiter_logical_object_id':intent.source_identity,'exploited_card':card.ref,
                'exploited_logical_object_id':intent.sacrificed_identity,
                'exploited_characteristics':sealed_public_characteristic_facts(snapshot.source_characteristics.get(card.object_id,{}))}
            self._log(intent.actor,'exploit.complete',f'{source.ref} exploited {card.ref}.',details,importance=2)
            self._dispatch_semantic_event('creature.exploits',details,sources=snapshot.sources,
                source_zones=snapshot.source_zones,source_characteristics=snapshot.source_characteristics)
        return card.ref

    def move_objects_simultaneously_intent(
        self,
        intent: MoveObjectsSimultaneouslyIntent,
        *,
        graveyard_orders=None,
        require_graveyard_order=False,
        prepared_composition=None,
    ) -> tuple[str, ...] | CommittedQuantityFollowup | int:
        from .simultaneous_movement import commit_simultaneous_movement
        return commit_simultaneous_movement(
            self, intent, graveyard_orders=graveyard_orders, require_graveyard_order=require_graveyard_order,
            prepared_composition=prepared_composition,
        )

    def choose_one_rest_bottom_random_intent(
        self,
        intent: ChooseOneRestBottomRandomIntent,
    ) -> tuple[str, ...]:
        if intent.chosen_ref not in intent.looked_refs:
            raise GameRuleError("Chosen card was not in the looked-at set")
        library = self.state.players[intent.player].zones["library"]
        cards = tuple(
            self._resolve_object(
                intent.actor,
                ref,
                zones={"library"},
                owned_only=True,
            )
            for ref in intent.looked_refs
        )
        if any(card.object_id not in library for card in cards):
            raise GameRuleError("A looked-at card left the library")
        chosen = next(
            card for card in cards if card.ref == intent.chosen_ref
        )
        for card in cards:
            if card is not chosen:
                library.remove(card.object_id)
        self.move_card(
            chosen.object_id,
            "hand",
            reason=intent.reason,
            log=False,
        )
        bottom = [
            card.object_id for card in cards if card is not chosen
        ]
        random.Random(
            f"{self.state.config.seed}|{intent.player}|fomori-vault|"
            f"{self.state.event_sequence}|{intent.source_stack_ref}"
        ).shuffle(bottom)
        library[0:0] = bottom
        for object_id in bottom:
            card = self.state.cards[object_id]
            card.known_to = [intent.player]
            card.revealed_to = []
        self._log(
            intent.actor,
            intent.event_code,
            (
                f"{intent.player} put one looked-at card into hand and "
                f"{len(bottom)} on the bottom at random."
            ),
            {
                "chosen": chosen.ref,
                "bottom_count": len(bottom),
                "looked_count": len(cards),
            },
            visibility=[intent.player, "analyst"],
            importance=2,
            changed_objects=[card.object_id for card in cards],
            changed_players=[intent.player],
        )
        return tuple(card.ref for card in cards)

    def shuffle_library_intent(self, intent: ShuffleLibraryIntent) -> None:
        self.shuffle_library(intent.player, reason=intent.reason)

    def return_cards_to_library_top_intent(
        self,
        intent: ReturnCardsToLibraryTopIntent,
    ) -> tuple[str, ...]:
        cards = [
            self._resolve_object(
                intent.actor,
                ref,
                zones={"hand"},
                owned_only=True,
            )
            for ref in intent.refs_top_first
        ]
        for card in reversed(cards):
            self.move_card(
                card.object_id,
                "library",
                position="top",
                reason=intent.reason,
                log=False,
            )
        return tuple(card.ref for card in cards)

    def record_zone_move_intent(self, intent: RecordZoneMoveIntent) -> None:
        card = self._resolve_object(intent.actor, intent.object_ref)
        details = dict(intent.details)
        if details.pop("include_tapped_state", False):
            details["tapped"] = card.tapped
        self._log(
            intent.actor,
            intent.event_code,
            intent.message,
            details,
            importance=intent.importance,
            changed_objects=[card.object_id],
            changed_players=(
                [intent.changed_player]
                if intent.changed_player is not None
                else []
            ),
        )

    def reveal_library_cards_intent(
        self,
        intent: RevealLibraryCardsIntent,
        *,
        public_top_name: str | None = None,
    ) -> tuple[str, ...]:
        if type(intent.announce_public_top) is not bool or intent.announce_public_top and (
            not intent.public or intent.player != intent.actor or intent.viewer != intent.actor
            or len(intent.refs_top_first) != 1 or public_top_name is not None
        ):
            raise GameRuleError("A controller's public top reveal has one exact actor and card")
        if type(intent.retain_public_top_visibility) is not bool or (
            intent.retain_public_top_visibility and not (intent.announce_public_top or intent.announce_public_prefix)
        ):
            raise GameRuleError("Only an announced public library reveal can stay revealed")
        if public_top_name is not None and (not intent.public or len(intent.refs_top_first) != 1):
            raise GameRuleError("A public top-card announcement requires one public reveal")
        if type(intent.announce_public_prefix) is not bool or intent.announce_public_prefix and (
            not intent.public or intent.player != intent.actor or intent.viewer != intent.actor
            or not intent.refs_top_first or intent.announce_public_top or public_top_name is not None
        ):
            raise GameRuleError("A public prefix announcement requires the library player's exact public reveal")
        self._require_seat(intent.player, in_game=True)
        self._require_seat(intent.viewer, in_game=True)
        library = self.state.players[intent.player].zones["library"]
        refs = tuple(intent.refs_top_first)
        current = tuple(
            self.state.cards[object_id].ref
            for object_id in reversed(library[-len(refs) :])
        ) if refs else ()
        if current != refs:
            raise GameRuleError("The inspected library top changed")
        if intent.end_public_top_visibility and public_top_name is not None:
            raise GameRuleError("Cannot announce while ending a reveal")
        _track_top_reveal(self, intent, refs)
        if intent.end_public_top_visibility:
            return refs
        if intent.announce_public_prefix:
            from .library_selection_intent_commit import announce_public_library_prefix

            if not intent.retain_public_top_visibility:
                return announce_public_library_prefix(self, intent, tuple(reversed(library[-len(refs):])))
        if intent.announce_public_top:
            card = self.state.cards[library[-1]]
            if card.object_kind != "card":
                public_top_name = card.printed_name
            else:
                public_top_name, _ = library_reveal_printed_identity(self.card_db.by_oracle_id(card.oracle_id))
        object_ids: list[str] = []
        for ref in refs:
            card = self._resolve_object(
                intent.viewer,
                ref,
                zones={"library"},
                owned_only=(intent.viewer == intent.player),
            )
            viewers = set(self.seats) if intent.public else {intent.viewer}
            card.known_to = sorted(set(card.known_to).union(viewers))
            if intent.public and (public_top_name is None or intent.retain_public_top_visibility):
                card.revealed_to = sorted(
                    set(card.revealed_to).union(viewers)
                )
            object_ids.append(card.object_id)
        if intent.announce_public_prefix:
            return announce_public_library_prefix(self, intent, tuple(object_ids))
        if public_top_name is not None:
            self._log(
                intent.actor, "library.top.reveal", f"{intent.player} revealed {public_top_name}.",
                {"player": intent.player, "card": public_top_name}, changed_objects=object_ids,
            )
            return refs
        self._log(
            intent.actor,
            "library.look",
            (
                f"{intent.viewer} looked at the top {len(refs)} card(s) "
                f"of {intent.player}'s library."
            ),
            {"player": intent.player, "count": len(refs)},
            visibility=(
                None
                if intent.public
                else [intent.viewer, "analyst"]
            ),
            importance=1,
            changed_objects=object_ids,
        )
        return refs

    def reveal_each_library_top_intent(
        self, intent: RevealEachLibraryTopIntent,
    ) -> CommittedQuantityFollowup:
        from .revealed_library_top import reveal_each_library_top

        return reveal_each_library_top(self, intent)

    def inspect_hand_intent(
        self,
        intent: InspectHandIntent,
    ) -> tuple[str, ...]:
        return commit_hand_inspection(self, intent)

    def reveal_colored_hand_cards_intent(self, intent):
        from ..effect_runtime.hand_inspection import commit_colored_hand_reveal
        return commit_colored_hand_reveal(self,intent)

    def reveal_selected_hand_card_intent(self, intent):
        from ..effect_runtime.hand_inspection import commit_selected_resolution_hand_reveal

        return commit_selected_resolution_hand_reveal(self, intent)

    def move_library_cards_to_bottom_intent(
        self,
        intent: MoveLibraryCardsToBottomIntent,
    ) -> tuple[str, ...]:
        if intent.random_source_stack_ref is not None:
            from .library_selection_intent_commit import commit_private_random_library_bottom

            return commit_private_random_library_bottom(self, intent)
        library = self.state.players[intent.player].zones["library"]
        object_ids: list[str] = []
        for ref in intent.refs:
            card = self._resolve_object(
                intent.actor,
                ref,
                zones={"library"},
                owned_only=True,
            )
            if card.object_id not in library:
                raise GameRuleError(
                    "A scry card left the library before the choice"
                )
            library.remove(card.object_id)
            object_ids.append(card.object_id)
        for object_id in reversed(object_ids):
            library.insert(0, object_id)
        self._log(
            intent.actor,
            "library.scry",
            f"{intent.actor} put {len(object_ids)} card(s) on the bottom.",
            {
                "count": intent.looked_count,
                "bottom_count": len(object_ids),
            },
            visibility=[intent.actor, "analyst"],
            importance=1,
            changed_objects=object_ids,
        )
        return intent.refs

    def scry_library_intent(
        self,
        intent: ScryLibraryIntent,
    ) -> tuple[str, ...]:
        try:
            return commit_scry_arrangement(
                self,
                actor=intent.actor,
                player=intent.player,
                arrangement=intent.arrangement,
                reason=intent.reason,
                requested_count=intent.requested_count,
            )
        except ScryError as exc:
            raise GameRuleError(str(exc)) from exc

    def surveil_library_intent(
        self,
        intent: SurveilLibraryIntent,
    ) -> object:
        try:
            from ..rules.surveil_reflexive import resolving_parent
            bound = resolving_parent(self, intent)
            result = commit_surveil_arrangement(
                self,
                actor=intent.actor,
                player=intent.player,
                arrangement=intent.arrangement,
                requested_count=intent.requested_count,
                reason=intent.reason,
                replacement_selections=intent.replacement_selections,
            )
            if bound is not None:
                from ..rules.reflexive_triggers import enqueue_resolving_reflexive
                enqueue_resolving_reflexive(self, *bound)
            return result
        except SurveilError as exc:
            raise GameRuleError(str(exc)) from exc

    def library_selection_intent(
        self, intent: LibrarySelectionIntent,
    ) -> tuple[str, ...] | CommittedQuantityFollowup:
        from .library_selection_intent_commit import commit_library_selection_intent

        return commit_library_selection_intent(self, intent)

    def reorder_library_top_intent(
        self,
        intent: ReorderLibraryTopIntent,
    ) -> tuple[str, ...]:
        ids = [
            self._resolve_object(
                intent.viewer,
                ref,
                zones={"library"},
            ).object_id
            for ref in intent.refs_top_first
        ]
        library = self.state.players[intent.player].zones["library"]
        current_top = (
            list(reversed(library[-len(ids) :])) if ids else []
        )
        if (
            len(ids) != len(set(ids))
            or set(ids) != set(current_top)
            or any(
                intent.viewer not in self.state.cards[object_id].known_to
                for object_id in ids
            )
        ):
            raise GameRuleError(
                "Can only reorder the exact known cards currently on top"
            )
        if type(intent.shuffle_remainder) is not bool:
            raise GameRuleError("Private top ordering needs a typed shuffle instruction")
        if intent.shuffle_remainder:
            if intent.actor != intent.player or intent.viewer != intent.player or not 1 <= len(ids) <= 5:
                raise GameRuleError("Shuffle and restore requires the controller's exact looked group")
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(self).shuffle_library(
                intent.player, reason=intent.reason, excluded_object_ids=tuple(ids),
            )
        # A private permutation invalidates prior positional knowledge even
        # when the viewer happens to keep the old order.
        if len(ids) > 1:
            for object_id in ids:
                card = self.state.cards[object_id]
                card.known_to = [intent.viewer]
                card.revealed_to = []
        for object_id in ids:
            library.remove(object_id)
        library.extend(reversed(ids))
        self._log(
            intent.actor,
            "library.reorder",
            f"{intent.viewer} reordered {len(ids)} known top cards.",
            {"count": len(ids)},
            visibility=[intent.viewer, "analyst"],
            importance=1,
            changed_objects=ids,
        )
        return intent.refs_top_first
