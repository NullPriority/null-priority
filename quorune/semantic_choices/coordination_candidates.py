"""Object, stack, damage-source, candidate, target-fact, and canonical-name queries
for SemanticChoiceCoordinationMixin.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping
from ..characteristic_read_frames import characteristic_read_method
from ..hand_entry_move import private_hand_entry_characteristics
from ..model import StackItem
from ..object_query import object_query_result
from ..private_hand_entry_model import PRIVATE_HAND_COLLECTION_OPERATION
from ..private_opponent_library_cast_model import (
    has_private_opponent_library_cast_access,
    has_private_opponent_library_cast_designation,
)
from ..replacement.immutable import thaw_value
from ..rules.hand_inspection import FIXED_HAND_INSPECTION_OPERATION
from ..rules.opponent_library_shuffle import scoped_opponent_shuffle_library
from ..selection.copy_targets import (
    copy_target_public_schema,
    materialize_optional_stack_target_change,
    materialize_single_stack_target_change,
    prepare_copy_targets,
    stack_target_slots,
)
from ..semantic_runtime.hand_visibility import hand_card_is_known_to, public_hand_owners
from ..stack_target_change_model import (
    is_mandatory_single_stack_target_change,
    is_optional_stack_target_change,
)
from ..target_source import stack_copy_targeting_source, stack_targeting_source
from ..targets import TargetGroup, available_modes, target_plan
from ..util import unique_preserving_order
from .context import ChoiceObjectView, ChoiceStackView
from .model import SemanticChoiceError
from .token_creation_queries import attached_token_candidate_refs


_LIBRARY_CHOICE_FIELDS = ("type_line", "colors", "keywords", "mana_value", "power", "toughness")


class SemanticChoiceCandidateQueryMixin:
    """Actor-scoped object/stack/candidate/target-fact query methods."""

    def _semantic_choice_object_scan_scope(
        self,
        actor: str,
        choice_effect: Mapping[str, Any],
        stack_item: StackItem | None,
    ) -> dict[str, Any]:
        from ..rules.graveyard_return_choices import uses_different_name_graveyard_return
        from .revealed_creature_statistics import revealed_creature_top_id
        from ..rules.target_library_inspection import scoped_target_library_inspection_refs
        from ..semantic_runtime.triggered_token_movement import capture_triggered_token_move_cause
        from ..semantic_runtime.combat_triggers_13_runtime import scoped_lonis_revealed_refs
        from .public_library_piles import scoped_searched_pile_refs
        from ..discover_casting import resolving_exile_library_refs
        from ..rules.bounded_hand_cast import damaged_player_hand_inspection_owner
        from ..rules.opposing_hand_creature_exile import opposing_hand_inspection_owners
        from ..rules.library_selection_capability_shapes import is_private_land_or_double_faced_selection

        inspected_library_refs = set(scoped_target_library_inspection_refs(self, actor, choice_effect))
        for refs in scoped_opponent_shuffle_library(self, stack_item, actor, choice_effect).values():
            inspected_library_refs.update(refs)
        inspected_library_refs.update(scoped_lonis_revealed_refs(self, stack_item, actor, choice_effect))
        inspected_library_refs.update(scoped_searched_pile_refs(self, stack_item, actor, choice_effect))
        scan_refs = {
            ref
            for refs in resolving_exile_library_refs(self, actor=actor, effect=choice_effect).values()
            for ref in refs
        }
        inspected_hand_owner = (
            str(choice_effect.get("target") or "")
            if choice_effect.get("op") in {FIXED_HAND_INSPECTION_OPERATION, "etb_hand_exile_until_ltb"}
            else ""
        )
        if (
            inspected_hand_owner not in self.active_seats
            and choice_effect.get("op") == "etb_hand_exile_until_ltb"
            and stack_item is not None
            and getattr(stack_item, "controller", None) == actor
            and getattr(stack_item, "targets", ())
        ):
            candidate = str(stack_item.targets[0])
            if candidate in self.active_seats:
                inspected_hand_owner = candidate
        if inspected_hand_owner not in self.active_seats:
            inspected_hand_owner = damaged_player_hand_inspection_owner(
                self, item=stack_item, actor=actor, effect=choice_effect,
            )
        damage_sources = None
        if choice_effect.get("op") == "choose_damage_source":
            from ..damage_prevention_creation import DamageSourceReferences

            damage_sources = DamageSourceReferences.collect(self.state)
        return {
            "return_names": uses_different_name_graveyard_return(choice_effect),
            "revealed_top_id": revealed_creature_top_id(self, actor, choice_effect),
            "sacrifice_cause": capture_triggered_token_move_cause(self, stack_item, actor),
            "inspected_library_refs": inspected_library_refs,
            "scan_refs": scan_refs,
            "inspected_hand_owner": inspected_hand_owner,
            "inspected_opponents": opposing_hand_inspection_owners(self, stack_item, actor, choice_effect),
            "layout_candidates": (
                set(self.state.players[actor].zones["library"][-choice_effect["look_count"]:])
                if is_private_land_or_double_faced_selection(choice_effect, player=actor) else set()
            ),
            "public_hands": public_hand_owners(self),
            "damage_sources": damage_sources,
        }

    def _materialize_semantic_choice_object_row(
        self,
        card: Any,
        actor: str,
        choice_effect: Mapping[str, Any],
        scope: Mapping[str, Any],
        public_zones: set[str],
    ) -> ChoiceObjectView | None:
        from ..carddb import PhysicalLayout
        from ..carddb_characteristics import public_object_rules_names
        from ..characteristic_evaluation_host import read_library_choice_facts
        from ..rules.composition_faces import has_full_printed_sides
        from ..rules.private_opponent_top_exile import has_private_top_exile_designation, private_top_exile_viewer
        from ..sacrifice_prohibition_model import sacrifice_is_prohibited
        from ..semantic_runtime.triggered_token_movement import denies_triggered_token_move
        from ..zone_trigger_events import ZoneTransitionKind
        from .revealed_creature_statistics import revealed_top_effective_data

        damage_sources = scope["damage_sources"]
        # Apply the same provenance boundary as source pinning before
        # reading characteristics, including the chooser's own library.
        if damage_sources is not None:
            if card.zone == "stack":
                refs = [ref for oid, ref in damage_sources.spells if oid == card.object_id]
                if len(refs) > 1:
                    raise SemanticChoiceError("Ambiguous stack damage source")
                if not refs or not damage_sources.permits(card, refs[0]):
                    return None
            elif not damage_sources.permits(card, card.ref):
                return None
        known_hand = card.owner in self.active_seats and hand_card_is_known_to(
            self, card, actor, public_owners=scope["public_hands"],
        )
        inspected_hidden_card = (
            card.zone == "hand"
            and (card.owner == scope["inspected_hand_owner"] or card.owner in scope["inspected_opponents"])
        )
        inspected_library_refs = scope["inspected_library_refs"]
        if (
            card.zone not in public_zones
            and card.owner != actor
            and not inspected_hidden_card
            and not known_hand
            # permits above requires public knowledge and a live source reference.
            and not (card.zone == 'library' and damage_sources is not None)
            and not (card.zone == 'library' and card.ref in scope["scan_refs"])
            and not (card.zone == 'library' and card.ref in inspected_library_refs)
        ):
            return None
        private_exile_mask = (
            card.face_down and has_private_opponent_library_cast_designation(card)
            and not has_private_opponent_library_cast_access(self, actor=actor, card=card)
        ) or (card.face_down and has_private_top_exile_designation(card)
              and actor != private_top_exile_viewer(self.state, card))
        if private_exile_mask:
            effective = {}
        elif card.object_id == scope["revealed_top_id"]:
            effective = revealed_top_effective_data(self, card)
        elif card.zone == "hand" and choice_effect.get("op") in {"put_card_from_hand", "choose_hand_or_graveyard_land_entry", "choose_hand_or_graveyard_spacecraft_entry", PRIVATE_HAND_COLLECTION_OPERATION}:
            effective = private_hand_entry_characteristics(self, card)
        elif card.zone == "library":
            effective = read_library_choice_facts(self, card, _LIBRARY_CHOICE_FIELDS)
        else:
            effective = self._effective_card_data(card)
            if (
                choice_effect.get("op") == "surveil"
                and card.zone == "battlefield"
                and card.controller == actor
                and not card.phased_out
            ):
                from ..semantic_runtime.draw_library_06_runtime import surveil_grant_keywords_for_card

                extra_surveil = surveil_grant_keywords_for_card(self, card, effective)
                if extra_surveil:
                    effective = {
                        **dict(effective),
                        "keywords": [*list(effective.get("keywords") or ()), *extra_surveil],
                    }
        types, subtypes, supertypes = self._type_parts(str(effective.get("type_line") or ""))
        row = object_query_result(
            card,
            effective,
            type_parts=(types, subtypes, supertypes),
            sacrifice_prohibited=(sacrifice_is_prohibited(self.state, card) or denies_triggered_token_move(
                self, card, "graveyard", ZoneTransitionKind.SACRIFICE, scope["sacrifice_cause"], types=types)),
            public_rules_names=(public_object_rules_names(card, effective, self.card_record(card))
                if scope["return_names"] and card.zone == "graveyard" and card.owner == actor else ()),
            known_to_actor=not private_exile_mask and (
                actor in card.known_to
                or card.zone in public_zones
                or inspected_hidden_card
                or card.zone == 'library' and card.ref in inspected_library_refs
                or known_hand
            ),
            attached_to_ref=(
                self.state.cards[card.attached_to].ref
                if card.attached_to in self.state.cards
                else None
            ),
            entered_this_turn=(
                card.zone == "battlefield"
                and card.entered_battlefield_turn_sequence > 0
                and card.entered_battlefield_turn_sequence == self.state.turn_sequence
            ),
        )
        if card.object_id in scope["layout_candidates"] and row.physical_card:
            record = self.card_record(card)
            if has_full_printed_sides(record) or (
                record is not None and PhysicalLayout.read(record.layout) is PhysicalLayout.MELD
            ):
                row = replace(row, double_faced_card=True)
        if private_exile_mask or (
            card.face_down and choice_effect.get("op") == "choose_damage_source"
        ):
            row = replace(row, printed_name="?")
        if card.zone == "stack":
            item = next(
                (value for value in self.state.stack if value.card_object_id == card.object_id),
                None,
            )
            if item is not None:
                # The stack object is public; its underlying card/copy
                # identity is authoritative implementation data.
                row = replace(row, ref=item.ref)
        return row

    @characteristic_read_method
    def _semantic_choice_object_rows(
        self,
        actor: str,
        effect: Mapping[str, Any] | None = None,
        *,
        stack_item: StackItem | None = None,
    ) -> tuple[ChoiceObjectView, ...]:
        public_zones = {"battlefield", "graveyard", "exile", "command", "stack"}
        choice_effect = effect or {}
        from ..rules.owned_commander_amount import OWNED_COMMANDER_AMOUNT_FIELD
        if OWNED_COMMANDER_AMOUNT_FIELD in choice_effect:
            from ..commander import current_commander_objects
            from .owned_commander_amount import materialize_owned_commander_amount_rows

            return materialize_owned_commander_amount_rows(
                current_commander_objects(self.state, actor), self._effective_card_data, actor, choice_effect,
            )
        scope = self._semantic_choice_object_scan_scope(actor, choice_effect, stack_item)
        rows: list[ChoiceObjectView] = []
        for card in self.state.cards.values():
            row = self._materialize_semantic_choice_object_row(card, actor, choice_effect, scope, public_zones)
            if row is not None:
                rows.append(row)
        return tuple(rows)

    def _semantic_choice_stack_rows(self,effect=None) -> tuple[ChoiceStackView, ...]:
        from .stack_views import project_choice_stack
        from ..rules.event_spell_copy import capture_event_spell_copy_source, resolve_event_spell_copy_source
        from ..rules.targeted_discard_spell_copy import RESOLVING_COPY_FIELD, is_closed_targeted_discard_copy_program
        from ..rules.targeted_return_spell_copy import RETURN_COPY_VERSION, is_closed_targeted_return_copy_program

        source=resolve_event_spell_copy_source(self,effect or {})
        if source is None and RESOLVING_COPY_FIELD in (effect or {}):
            from ..stack_resolution import live_resolution_item
            from ..errors import StateInvariantError

            try:
                item = live_resolution_item(self, effect.get("stack"))
            except StateInvariantError as exc:
                raise SemanticChoiceError("The optional copy requires the current trusted resolving spell") from exc
            if item.kind not in {"spell", "spell_copy"}:
                raise SemanticChoiceError("The optional copy requires a spell")
            program = self.semantics.get(item.semantic_key) if item is not None else None
            origin = (is_closed_targeted_return_copy_program if effect[RESOLVING_COPY_FIELD] == RETURN_COPY_VERSION
                      else is_closed_targeted_discard_copy_program)
            if (item is None or item.context.get("currently_resolving") is not True or program is None
                    or not origin(program)):
                raise SemanticChoiceError("The optional copy requires the current trusted resolving spell")
            source = capture_event_spell_copy_source(self, item)
        return project_choice_stack(self, source)

    def _semantic_choice_damage_source_candidates(
        self,
        actor: str,
        object_rows: tuple[ChoiceObjectView, ...],
    ) -> tuple[str, ...]:
        """Materialize the legally known CR 609.7a source universe.

        Ordinary permanents, spells, and face-up command-zone objects are
        always candidates. Objects outside those zones are included only when
        a public stack object, waiting typed prevention/replacement effect, or
        delayed trigger refers to their physical object.
        """

        from ..damage_prevention_creation import DamageSourceReferences

        references = DamageSourceReferences.collect(self.state)
        return tuple(sorted(
            row.ref for row in object_rows
            if row.known_to_actor
            and (card := self.state.cards.get(row.object_id)) is not None
            and row.logical_object_id == card.logical_object_id
            and row.zone == card.zone
            and references.permits(card, row.ref)
        ))

    def _semantic_choice_candidates(
        self,
        actor: str,
        effect: Mapping[str, Any],
        source_ref: str | None,
        *,
        stack_item: StackItem | None = None,
    ) -> tuple[str, ...]:
        from ..rules.attachment_actions import ATTACH_CREATED_TOKEN, CHOOSE_ENTRY_AURA_RECIPIENT, OFFER_ENTRY_AURA_ATTACHMENT
        from ..untargeted_untap_model import is_scheduled_land_untap
        from ..rules.linked_loyalty_exile_model import LINKED_LOYALTY_EXILE_FIELD
        from ..library_battlefield_model import RANDOM_REVEALED_CREATURE_ENTRY_VERSION

        from ..effect_runtime.controlled_attachment_batch import equipment_choice_candidates
        from .sacrificed_source_inheritance import SELECT as SACRIFICED_SOURCE_EQUIPMENT
        from ..rules.equipment_search_attachment import OPERATION as EQUIPMENT_SEARCH, eligible_recipients

        if effect.get("op") == EQUIPMENT_SEARCH and effect.get("phase") == "attach":
            return eligible_recipients(self, actor, effect)
        if effect.get("op") == SACRIFICED_SOURCE_EQUIPMENT:
            from ..rules.sacrificed_source_inheritance import candidates
            return candidates(self, stack_item, effect)
        selected = equipment_choice_candidates(self, stack_item, actor, effect)
        if selected is not None:
            return selected
        if (effect.get("op") == "fixed_library_selection"
                and effect.get("schema_version") == RANDOM_REVEALED_CREATURE_ENTRY_VERSION):
            from ..rules.library_battlefield_entry import random_revealed_creature_refs

            try:
                return random_revealed_creature_refs(self, actor=actor, stack_item=stack_item, effect=effect)
            except (ValueError, TypeError, KeyError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        from ..meld_model import uses_meld_pair

        if effect.get("op") == "choose_objects" and uses_meld_pair(effect):
            from ..meld_resolution import meld_partner_candidate_refs

            return meld_partner_candidate_refs(self, stack_item, actor, effect)
        from ..rules.linked_creature_settlement import FIELD as LINKED_CREATURE_SETTLEMENT
        from ..rules.linked_death_upkeep import FIELD as LINKED_DEATH_UPKEEP
        from ..rules.nonland_discard_cast import NONLAND_DISCARD_CAST_FIELD

        if effect.get("op") == "choose_objects" and any(
            field in effect for field in (
                LINKED_LOYALTY_EXILE_FIELD, LINKED_CREATURE_SETTLEMENT, LINKED_DEATH_UPKEEP,
                NONLAND_DISCARD_CAST_FIELD,
            )
        ):
            from ..effect_runtime.linked_loyalty_exile import linked_loyalty_choice_refs

            return linked_loyalty_choice_refs(self, stack_item, actor, effect)
        if is_scheduled_land_untap(effect):
            from ..rules.untargeted_untap_shapes import scheduled_land_untap_candidates

            return scheduled_land_untap_candidates(self, actor)
        from ..rules.linked_clue_copy import has_linked_clue_copy_version
        from ..rules.temporary_copy_subject import TEMPORARY_COPY_SUBJECT_OPERATION
        if effect.get("op") == TEMPORARY_COPY_SUBJECT_OPERATION and has_linked_clue_copy_version(effect):
            from .linked_clue_copy import linked_clue_copy_candidates

            return linked_clue_copy_candidates(self, stack_item, actor, effect)
        from ..rules.graveyard_return_choices import (
            OPERATION, graveyard_return_candidates, is_each_graveyard_return, is_paired_graveyard_return,
        )
        if (is_paired_graveyard_return(effect) or is_each_graveyard_return(effect)
                or (effect.get("op") == OPERATION and "opponent_hand_return" in effect)):
            return tuple(sorted(card.ref for card in self.state.cards.values()
                                if card.zone == "graveyard" and card.is_card_object))
        from .committed_mill_choices import committed_mill_choice_refs

        if (milled := committed_mill_choice_refs(effect, actor=actor)) is not None:
            return milled
        from ..rules.targeted_graveyard_exile import targeted_graveyard_exile_candidates
        if effect.get('op') == 'choose_target_player_graveyard_exile':
            try:return targeted_graveyard_exile_candidates(self, actor, effect)
            except (ValueError, TypeError, KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
        if effect.get("op") == ATTACH_CREATED_TOKEN:
            return attached_token_candidate_refs(self, effect)
        from ..rules.death_battlefield_return import ATTACH_RETURNED_WITH_EQUIPMENT

        if effect.get("op") == ATTACH_RETURNED_WITH_EQUIPMENT:
            return attached_token_candidate_refs(self, effect, token_result=False)
        if effect.get("op") in {OFFER_ENTRY_AURA_ATTACHMENT, CHOOSE_ENTRY_AURA_RECIPIENT}:
            return attached_token_candidate_refs(self, effect, attachment_kind="aura")
        if effect.get('op') == OPERATION:
            try:return graveyard_return_candidates(self, actor, effect, stack_item=stack_item)
            except (ValueError, TypeError, KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
        if effect.get("op") == "offer_soulbond_pair":
            from ..soulbond_model import SoulbondOpportunity
            from ..soulbond_state import opportunity_candidates
            return opportunity_candidates(self, SoulbondOpportunity.from_effect(effect))
        from ..rules.void_counter_play import CHOICE_FIELD, eligible_exile_card_refs
        if CHOICE_FIELD in effect:
            return eligible_exile_card_refs(self, actor)
        from ..rules.controlled_return import CONTROLLED_RETURN_FIELD
        from ..rules.milled_permanent_recovery import CHOICE_FIELD, milled_permanent_choice_refs

        if CHOICE_FIELD in effect:
            try:
                return milled_permanent_choice_refs(self, stack_item, actor, effect)
            except (KeyError, TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        if str(effect.get("op") or "") != "choose_objects" or CONTROLLED_RETURN_FIELD in effect:
            return ()
        selector = dict(effect.get("selector") or {})
        selector.setdefault("min", int(effect.get("minimum", 1)))
        selector.setdefault(
            "max", int(effect.get("maximum", selector["min"]))
        )
        group = TargetGroup.from_mapping(selector, default_id="choice")
        return tuple(
            str(row["ref"])
            for row in self._target_candidate_rows(
                actor, group, choice_controller=stack_item.controller if stack_item is not None else actor,
            )
            if self._target_row_matches(
                actor,
                group,
                row,
                source_ref=source_ref,
                as_target=False,
            )
        )

    def _semantic_choice_target_facts(
        self,
        actor: str,
        effect: Mapping[str, Any],
        response: Mapping[str, Any] | None,
        *,
        stack_item: StackItem | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        target_schemas: dict[str, Any] = {}
        validated_targets: dict[str, Any] = {}
        operation = str(effect.get("op") or "")
        from ..stack_target_change_model import GREATEST_REVEAL_OP

        if operation == GREATEST_REVEAL_OP:
            from .revealed_library_top import require_reveal_target_effect
            from .target_change_reveal import materialize_greatest_reveal_targets

            require_reveal_target_effect(self, stack_item, effect, actor)
            if "reveals" not in effect:
                return target_schemas, validated_targets
            return materialize_greatest_reveal_targets(self, effect, response)
        if operation not in {"copy_stack_item", "retarget_stack_item"}:
            return target_schemas, validated_targets
        from ..rules.cast_creature_set_spell_copy import CAST_CREATURE_SET_COPY_FIELD, materialize_cast_creature_set_copy
        from ..rules.cast_source_spell_copy import SOURCE_CAST_COPY_FIELD, materialize_source_cast_copy
        if CAST_CREATURE_SET_COPY_FIELD in effect:
            return materialize_cast_creature_set_copy(self, effect, actor=actor, trigger=stack_item)
        if SOURCE_CAST_COPY_FIELD in effect:
            return materialize_source_cast_copy(self, effect, actor=actor, trigger=stack_item)
        from ..rules.source_directed_redirect_model import is_source_directed_redirect
        if is_source_directed_redirect(effect):
            from ..selection.source_directed_redirect import materialize_source_directed_redirect
            return materialize_source_directed_redirect(self, effect, response, actor=actor, stack_item=stack_item)
        if is_mandatory_single_stack_target_change(effect):
            return materialize_single_stack_target_change(self, effect, response)
        if is_optional_stack_target_change(effect):
            return materialize_optional_stack_target_change(self, effect, response)
        target_ref = str(
            effect.get("_target_stack_ref") or effect.get("stack") or ""
        )
        from ..rules.event_spell_copy import resolve_event_spell_copy_source
        bound_source=resolve_event_spell_copy_source(self,effect)
        target_item = next(
            (item for item in self.state.stack if item.ref == target_ref),
            None,
        )
        if bound_source is not None:target_item=bound_source.item()
        if target_item is None:
            return target_schemas, validated_targets
        validation_actor = str(
            effect.get("_validation_actor")
            or (
                actor
                if operation == "copy_stack_item"
                else target_item.controller
            )
        )
        raw_schema = effect.get("_target_schema")
        if bound_source is not None:raw_schema=thaw_value(bound_source.target_schema) if bound_source.target_schema is not None else None
        if not isinstance(raw_schema, Mapping):
            raw_schema = self._stack_target_schema(
                target_item,
                self.semantics.get(target_item.semantic_key),
            )
        if not isinstance(raw_schema, Mapping) or not target_item.targets:
            return target_schemas, validated_targets
        public_schema: Mapping[str, Any] | None = None
        from ..target_source import TARGETING_SOURCE_CONTEXT, TargetingSource
        bound_spell = bound_source is not None and bound_source.characteristics is not None
        copy_source_ref = (None if bound_spell else
            target_item.context.get(TARGETING_SOURCE_CONTEXT, {}).get('object_ref') if bound_source is not None
            else self._stack_source_ref(target_item))
        if operation == "copy_stack_item":
            # Recover masked slots in announcement order for both offer and reply.
            raw_schema, _, announced = stack_target_slots(target_item, raw_schema)
            acting_copy_source = (
                # CR 112.2. Each spell copy belongs to the player who puts
                # it on the stack, even if the original has since departed.
                TargetingSource.from_characteristics(
                    "spell", bound_source.characteristics, controller=validation_actor, spell_owner=validation_actor,
                )
                if bound_spell else stack_copy_targeting_source(self, target_item, controller=validation_actor)
            )
            public_schema = copy_target_public_schema(
                self, validation_actor, raw_schema, target_item.modes,
                list(announced), dict(target_item.context.get("target_groups") or {}),
                copy_source_ref, acting_source=acting_copy_source,
                original_snapshots=target_item.context.get("target_snapshots"),
            )
        elif available_modes(raw_schema):
            plan = target_plan(
                raw_schema, target_item.modes, require_modes=True
            )
            candidates = self._target_candidate_map(
                target_item.controller,
                plan,
                acting_source=stack_targeting_source(self,target_item), source_ref=self._stack_source_ref(target_item),
            )
            if self._target_plan_feasible(plan, candidates):
                public_schema = {
                    "groups": [
                        group.public_dict(candidates[group.group_id])
                        for group in plan.groups
                    ],
                    "legal_refs": unique_preserving_order(
                        ref
                        for group in plan.groups
                        for ref in candidates[group.group_id]
                    ),
                }
        else:
            public_schema = self._public_target_schema(
                validation_actor,
                raw_schema,
                acting_source=stack_targeting_source(self,target_item), source_ref=self._stack_source_ref(target_item),
            )
        if public_schema is None:
            return target_schemas, validated_targets
        key = f"{validation_actor}:{target_ref}"
        target_schemas[key] = {
            "authoritative": dict(raw_schema),
            "public": dict(public_schema),
        }
        submitted = (response or {}).get("targets")
        if operation == "copy_stack_item":
            assignment = prepare_copy_targets(
                self, actor=validation_actor, schema=raw_schema,
                modes=target_item.modes, source_ref=copy_source_ref,
                original_targets=list(announced),
                original_groups=dict(target_item.context.get("target_groups") or {}),
                original_snapshots=dict(target_item.context.get("target_snapshots") or {}),
                submitted=submitted, acting_source=acting_copy_source,
            )
            validated_targets[key] = {
                "targets": list(assignment.targets), "groups": thaw_value(assignment.groups),
                "snapshots": thaw_value(assignment.snapshots),
            }
        elif submitted is not None:
            selected, grouped = self._validate_semantic_targets(
                validation_actor,
                self.semantics.get(target_item.semantic_key),
                self._normalize_target_submission(submitted),
                modes=list(target_item.modes),
                acting_source=stack_targeting_source(self,target_item), source_ref=self._stack_source_ref(target_item),
                target_schema=dict(raw_schema),
            )
            validated_targets[key] = {
                "targets": selected,
                "groups": grouped,
            }
        return target_schemas, validated_targets

    def _semantic_choice_canonical_names(
        self,
        response: Mapping[str, Any] | None,
        *,
        effect: Mapping[str, Any] | None = None,
    ) -> dict[str, str]:
        from ..reveal_until_library_selection_model import CHOSEN_NAME_REVEAL_VERSION, REVEAL_UNTIL_OPERATION
        from ..entry_designations import ResolvingNameRestriction

        try:
            restriction = ResolvingNameRestriction.from_effect(effect or {})
        except ValueError:
            return {}
        exact_name = bool(restriction.required_types) or restriction.nonland or (
            (effect or {}).get('op') == REVEAL_UNTIL_OPERATION
            and (effect or {}).get('schema_version') == CHOSEN_NAME_REVEAL_VERSION
        )
        from ..cast_face_offers import CURRENT_CAST_FACE_OFFERS_VERSION

        raw = (response or {}).get("card_name")
        if type(raw) is not str or not (value := raw.strip()):
            return {}
        version = getattr(getattr(self, "state", None), "cast_face_offers_version", None)
        if exact_name or version == CURRENT_CAST_FACE_OFFERS_VERSION:
            try:
                name = restriction.resolve(self.card_db, value)
            except ValueError:
                return {}
        else:
            # Historical records stored a combined display label except for preparations.
            from ..runtime_alias import lookup_runtime_alias
            from ..preparation import canonical_preparation_name

            record = lookup_runtime_alias(self.card_db, value)
            if record is None:
                return {}
            try:
                name = canonical_preparation_name(record, value)
            except KeyError:
                return {}
        return {value.casefold(): name} if name is not None else {}
