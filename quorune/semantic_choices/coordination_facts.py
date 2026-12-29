"""Affordable-cost, authorized-cast, resolution-condition, draw-history, library-search,
and opponent-cast-color queries for SemanticChoiceCoordinationMixin.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence
from ..cast_origin_replacement import CAST_REPLACEMENT_VERSIONS
from ..errors import GameRuleError
from ..model import StackItem
from ..paid_sacrifice_conditions import PAID_SACRIFICE_CONDITION_VERSION
from ..resolution_conditions import (
    RESOLUTION_CONDITION_OPERATION,
    ResolutionConditionBinding,
    validate_resolution_condition_instruction,
)
from ..rules.opponent_library_shuffle import scoped_opponent_shuffle_library
from ..rules.target_library_inspection import scoped_target_library_inspection_libraries
from ..turn_history import drawn_hand_incarnations_this_turn
from ..util import stable_json
from .context import ChoiceObjectView, SnapshotSemanticChoiceQuery
from .model import SemanticChoiceError
from .token_creation_queries import semantic_choice_token_creation_preview


class SemanticChoiceFactsQueryMixin:
    """Actor-scoped cost, cast-option, condition, and library fact query methods."""

    def _semantic_choice_affordable_costs(
        self,
        actor: str,
        effect: Mapping[str, Any],
        object_rows: tuple[ChoiceObjectView, ...],
    ) -> frozenset[str]:
        from ..rules.paid_upkeep_untap import OPERATION as PAID_UNTAP, eligible
        if effect.get("op") == PAID_UNTAP:
            count = sum(eligible(row, actor) for row in object_rows)
            affordable = set()
            for n in range(1, count + 1):
                cost = {"GENERIC": 2*n}
                if not self._cost_is_affordable(actor, cost):
                    break
                affordable.add(SnapshotSemanticChoiceQuery._cost_key(actor, cost))
            return frozenset(affordable)
        if effect.get('op')=='ward_counter_unless_pay':
            from ..trigger_participation import WardSpec
            from ..rules.ward_waterbend import payable as waterbend_ward_payable
            spec=WardSpec.from_dict(effect.get('ward_spec'))
            if spec.waterbend_cost is not None:
                key=SnapshotSemanticChoiceQuery._cost_key(actor,{'GENERIC':spec.waterbend_cost})
                return frozenset((key,)) if waterbend_ward_payable(self,actor,spec.waterbend_cost) else frozenset()
        if effect.get('op')=='extort' and effect.get('stage')=='pay':
            return frozenset(SnapshotSemanticChoiceQuery._cost_key(actor,{color:1}) for color in ('W','B') if self._cost_is_affordable(actor,{color:1}))
        if (effect.get('op') == 'offer_optional_mana_payment' and effect.get('schema_version') == 2
            and isinstance(effect.get('payment'), Mapping) and effect['payment'].get('kind') == 'hybrid_mana'):
            from ..fixed_effect_payment import FixedEffectPaymentSpec

            payment = FixedEffectPaymentSpec.from_dict(effect['payment'])
            return frozenset(SnapshotSemanticChoiceQuery._cost_key(actor, option.requirements)
                for option in payment.hybrid_mana_options if self._cost_is_affordable(actor, option.requirements))
        cost_value: Mapping[str, Any] | None = None
        if isinstance(effect.get("_requirements"), Mapping):
            cost_value = effect["_requirements"]
        elif isinstance(effect.get("cost"), Mapping):
            cost_value = effect["cost"]
        elif effect.get("op") == "ward_counter_unless_pay" and self.state.ward_mana_offer_version == 1:
            from ..trigger_participation import WardSpec

            spec = WardSpec.from_dict(effect.get("ward_spec"))
            if spec.generic_cost is not None:
                cost_value = {"GENERIC": spec.generic_cost}
        elif (effect.get('op')=='offer_optional_mana_payment'
                and isinstance(effect.get('payment'),Mapping)
                and effect['payment'].get('kind') in ('mana_discard', 'mana_life')):
            from ..fixed_effect_payment import FixedEffectPaymentSpec
            cost_value=FixedEffectPaymentSpec.from_dict(effect['payment']).requirements
        elif effect.get('op') == 'offer_optional_mana_payment' and effect.get('schema_version') == 3:
            from ..source_maintenance import SourceMaintenanceSpec
            payment = SourceMaintenanceSpec.from_effect({
                key: value for key, value in effect.items() if not key.startswith('_')
            }).payment
            if payment is not None and payment.kind == 'mana':
                cost_value = payment.requirements
        elif effect.get("op") == "etb_opponent_sacrifice_unless_pay":
            from ..rules.etb_opponent_sacrifice_unless_pay import parse_etb_opponent_sacrifice_unless_pay_effect

            spec = parse_etb_opponent_sacrifice_unless_pay_effect(
                {k: v for k, v in effect.items() if not k.startswith("_") and k != "player"}
            )
            cost_value = {"GENERIC": spec.generic_mana_cost}
        elif str(effect.get("op") or "") == "remora_tax":
            cost_value = {"GENERIC": 4}
        elif (
            str(effect.get("op") or "") == "transmute_artifact"
            and str(effect.get("stage") or "") == "pay"
        ):
            cost_value = {
                "GENERIC": max(0, int(effect.get("difference", 0)))
            }
        elif (
            str(effect.get("op") or "") == "cumulative_upkeep"
            and str(effect.get("stage") or "") == "pay"
        ):
            per_counter = self._mana_vector(
                effect.get("cost_per_counter") or {"GENERIC": 1}
            )
            source = next(
                (
                    row
                    for row in object_rows
                    if row.ref == str(effect.get("source") or "")
                ),
                None,
            )
            if source is not None:
                from .cumulative_effect_cost_upkeep import resolved_mana_price

                cost_value, _age = resolved_mana_price(source, per_counter)
        if cost_value is None:
            return frozenset()
        requirements = self._mana_vector(cost_value)
        if not self._cost_is_affordable(actor, requirements):
            return frozenset()
        return frozenset(
            {
                SnapshotSemanticChoiceQuery._cost_key(actor, requirements)
            }
        )

    def _semantic_choice_authorized_cast_options(
        self,
        actor: str,
        effect: Mapping[str, Any],
        source_ref: str | None,
        stack_item: StackItem | None = None,
    ) -> tuple[Mapping[str, Any], ...]:
        from ..discover_model import EXILE_CAST_CHOICE_OPERATIONS
        from ..resolving_cast_budget_model import OPERATION as BUDGETED_RESOLVING_CAST
        from ..rules.named_card_copy import cast_options as named_copy_cast_options, uses_named_copy
        from ..rules.sphinx_attack_mill_cast import OFFER as SPHINX_MILL_OFFER, cast_options as sphinx_cast_options
        from ..rules.first_cast_reveal import OPERATION as FIRST_REVEAL, options as first_reveal_options
        from ..rules.ultimatum_search import OPERATION as ULTIMATUM_SEARCH, options as ultimatum_options

        from ..semantic_runtime.conditional_activations import FREE_CAST, active_hand_cast_options
        if (effect.get("op") in (BUDGETED_RESOLVING_CAST, SPHINX_MILL_OFFER, FREE_CAST)
                or (effect.get("op") == FIRST_REVEAL and "revealed" in effect)
                or (uses_named_copy(effect) and effect.get("stage") == "offer")
                or (effect.get("op") == ULTIMATUM_SEARCH and effect.get("stage") == "cast")):
            from ..stack_resolution import require_live_resolution_item
            from ..errors import StateInvariantError

            try:
                require_live_resolution_item(self, stack_item)
            except StateInvariantError as exc:
                raise SemanticChoiceError(str(exc)) from exc
        offer = {FREE_CAST: active_hand_cast_options, SPHINX_MILL_OFFER: sphinx_cast_options}.get(effect.get("op"))
        if offer:
            return offer(self, item=stack_item, actor=actor, effect=effect)
        from ..semantic_runtime.mana_casting_02_runtime import PERCEPTION_BOBBLEHEAD_OP, perception_bobblehead_cast_options
        from ..rules.free_hand_spell_attack import FIELD as FREE_HAND_SPELL_ATTACK_FIELD
        if FREE_HAND_SPELL_ATTACK_FIELD in effect:
            from ..rules.free_hand_spell_attack import free_hand_spell_attack_options
            return free_hand_spell_attack_options(self, item=stack_item, actor=actor, effect=effect)
        if effect.get("op") == PERCEPTION_BOBBLEHEAD_OP:
            return perception_bobblehead_cast_options(self, item=stack_item, actor=actor, effect=effect)
        if effect.get("op") == FIRST_REVEAL and "revealed" in effect:
            return first_reveal_options(self, item=stack_item, actor=actor, effect=effect)
        if effect.get("op") == ULTIMATUM_SEARCH and effect.get("stage") == "cast":
            return ultimatum_options(self, item=stack_item, actor=actor, effect=effect)

        if uses_named_copy(effect) and effect.get("stage") == "offer":
            from .named_card_copy import offer_copy_ref

            return named_copy_cast_options(self, item=stack_item, actor=actor, ref=offer_copy_ref(effect))
        if effect.get('op') == BUDGETED_RESOLVING_CAST:
            from ..rules.budgeted_resolving_cast import options
            return options(self,item=stack_item,actor=actor,effect=effect)
        from ..semantic_runtime.tokens_counters_04_runtime import (
            COUNTERPOINT_OP,
            VAULT_112_CH3_OP,
            counterpoint_cast_options,
            vault112_play_options,
        )
        if effect.get("op") == VAULT_112_CH3_OP and effect.get("stage") == "play":
            return vault112_play_options(self, item=stack_item, actor=actor, effect=effect)
        if effect.get("op") == COUNTERPOINT_OP and effect.get("stage") == "cast":
            return counterpoint_cast_options(self, item=stack_item, actor=actor, effect=effect)
        from ..drawing.captured_hand import CAPTURED_DRAW_CAST_FIELD
        from ..bounded_hand_cast_model import BOUNDED_HAND_CAST_FIELD
        from ..rules.ripple import uses_revealed_library_cast
        from ..rules.qualified_library_cast import OPERATION as QUALIFIED_LIBRARY_CAST, qualified_library_cast_options
        if effect.get("op") == QUALIFIED_LIBRARY_CAST:
            return qualified_library_cast_options(self, item=stack_item, actor=actor, effect=effect)
        from ..concealed_linked_cast_model import OFFER as CONCEALED_OFFER
        if effect.get("op") == CONCEALED_OFFER:
            from ..rules.concealed_linked_cast import options
            from .hideaway_play import hideaway_offer_instruction

            hideaway_offer_instruction(effect, actor=actor, stack_ref=stack_item.ref if stack_item else None)
            return options(self, item=stack_item, actor=actor)
        from ..hideaway_model import HIDEAWAY_PLAY_OPERATION
        if effect.get("op") == HIDEAWAY_PLAY_OPERATION:
            from ..rules.hideaway_play import hideaway_play_options
            from .hideaway_play import hideaway_offer_instruction

            hideaway_offer_instruction(effect, actor=actor, stack_ref=stack_item.ref if stack_item else None)
            return hideaway_play_options(self, item=stack_item, actor=actor, qualified=effect.get("_qualified") is True)
        if uses_revealed_library_cast(effect):
            from ..rules.ripple_casting import ripple_cast_options
            return ripple_cast_options(self,item=stack_item,actor=actor,effect=effect)
        from ..rules.shared_type_library_model import SHARED_TYPE_LIBRARY_OPERATION
        from ..rules.shared_type_library_play_model import PLAY_STAGE
        if effect.get("op") == SHARED_TYPE_LIBRARY_OPERATION and effect.get("_shared_type_stage") == PLAY_STAGE:
            from ..rules.shared_type_library_play import shared_type_library_play_options
            return shared_type_library_play_options(self, item=stack_item, actor=actor, effect=effect)
        if BOUNDED_HAND_CAST_FIELD in effect:
            from ..rules.bounded_hand_cast import bounded_hand_cast_options
            return bounded_hand_cast_options(self, item=stack_item, actor=actor, effect=effect)
        from ..fixed_top_exile import FIXED_TOP_EXILE_OFFER_OPERATION
        from ..targeted_graveyard_cast_model import GRAVEYARD_CAST_OPERATION, PAID_RELATIVE_CAST_OPERATION
        from ..rules.graveyard_copy_cast_model import GRAVEYARD_COPY_OFFER

        if CAPTURED_DRAW_CAST_FIELD in effect and "_captured" in effect:
            from ..drawing.captured_hand_casting import captured_draw_cast_options
            return captured_draw_cast_options(self, item=stack_item, actor=actor, effect=effect)

        from ..rules.linked_hand_copy_cast import CAST_OFFER
        if effect.get("op") == CAST_OFFER:
            from .linked_exile_copy import linked_copy_cast_options
            return linked_copy_cast_options(self, item=stack_item, actor=actor, effect=effect)

        if effect.get("op") == GRAVEYARD_COPY_OFFER:
            from .graveyard_copy_cast import graveyard_copy_cast_options
            return graveyard_copy_cast_options(self, item=stack_item, actor=actor, effect=effect)

        from ..rules.discarded_card_cast import DISCARDED_CARD_CAST, _DISCARD_FIELD, discarded_card_cast_options

        if effect.get("op") == DISCARDED_CARD_CAST and _DISCARD_FIELD in effect:
            try:
                return discarded_card_cast_options(self, item=stack_item, actor=actor, effect=effect)
            except (ValueError, TypeError) as exc:
                raise SemanticChoiceError(str(exc)) from exc

        if effect.get("op") in (GRAVEYARD_CAST_OPERATION, PAID_RELATIVE_CAST_OPERATION):
            from .targeted_graveyard_cast import targeted_graveyard_cast_options
            try:
                return targeted_graveyard_cast_options(self, item=stack_item, actor=actor, effect=effect)
            except (ValueError, TypeError) as exc:
                raise SemanticChoiceError(str(exc)) from exc

        if effect.get("op") == FIXED_TOP_EXILE_OFFER_OPERATION:
            from ..discover_casting import fixed_top_exile_cast_options
            return fixed_top_exile_cast_options(self, item=stack_item, actor=actor, effect=effect)
        if effect.get('op') in EXILE_CAST_CHOICE_OPERATIONS:
            from ..discover_casting import discover_cast_options
            return discover_cast_options(self,item=stack_item,actor=actor,effect=effect)
        if effect.get('op') == 'miracle_cast_choice':
            from ..drawing.miracle_casting import miracle_cast_options
            try:
                return miracle_cast_options(self,item=stack_item,actor=actor,effect=effect)
            except (ValueError, TypeError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        if (
            str(effect.get("op") or "") != "madness_cast_choice"
            or source_ref is None
        ):
            return ()
        card = next(
            (
                value
                for value in self.state.cards.values()
                if value.ref == source_ref
            ),
            None,
        )
        if card is None:
            return ()
        return tuple(
            self._madness_exile_cast_options(
                actor=actor,
                card=card,
                raw_spec=effect.get("madness"),
            )
        )

    _semantic_choice_token_creation_preview = semantic_choice_token_creation_preview

    def _semantic_choice_resolution_condition_facts(self,actor,choice_effect,stack_item):
        """Snapshot a resolution condition through its existing rules owner."""
        from ..ability_resolution_ordinal import is_ability_resolution_ordinal
        from ..other_spell_history_model import is_other_spell_draw
        from ..rules.announced_x_draw_replacement import uses_announced_x_draw_replacement
        from ..rules.announced_x_token_threshold import uses_announced_x_token_threshold
        from ..rules.announced_x_control_copy import uses as uses_announced_x_control_copy
        from ..rules.entrant_power_branch import uses_entrant_power_branch
        from ..rules.controlled_artifact_token_result import uses_controlled_artifact_result_branch
        from ..rules.counter_recipient_control import uses_counter_recipient_control
        from ..rules.named_cast_win import uses_named_cast_win

        from ..rules.landmark_counter_transform import FIELD as LANDMARK_COUNTER_TRANSFORM

        condition_facts = {}
        if LANDMARK_COUNTER_TRANSFORM in choice_effect:
            return condition_facts
        from ..rules.attachment_reassignment import OPERATION, MECHANIC, attachment_reassignment_snapshot
        from ..rules.countered_death_land import (
            OPERATION as DEATH_LAND, MECHANIC as DEATH_LAND_MECHANIC, countered_death_land_snapshot,
        )
        from ..rules.current_base_power_counters import (
            OPERATION as BASE_POWER, MECHANIC as BASE_POWER_MECHANIC, current_base_power_snapshot,
        )

        bound_choices = {
            OPERATION: (MECHANIC, attachment_reassignment_snapshot),
            DEATH_LAND: (DEATH_LAND_MECHANIC, countered_death_land_snapshot),
            BASE_POWER: (BASE_POWER_MECHANIC, current_base_power_snapshot),
        }
        if choice := bound_choices.get(choice_effect.get("op")):
            mechanic, snapshot = choice
            condition_facts[mechanic] = snapshot(self, actor, stack_item)
            return condition_facts
        from ..rules.combat_point_counters import uses_attack_counter_hand_win, uses_point_game_loss

        from ..rules.attack_trigger_copy import uses_quest_copy

        from ..rules.conditional_artifact_results import uses_artifact_target_branch
        from ..rules.target_destruction_mana_value_tokens import is_removal_threshold

        if is_removal_threshold(choice_effect):
            return condition_facts

        if (uses_point_game_loss(choice_effect) or uses_quest_copy(choice_effect)
                or uses_artifact_target_branch(choice_effect) or uses_attack_counter_hand_win(choice_effect)):
            return condition_facts
        if (uses_announced_x_draw_replacement(choice_effect) or uses_announced_x_token_threshold(choice_effect)
                or uses_announced_x_control_copy(choice_effect)
                or is_ability_resolution_ordinal(choice_effect) or is_other_spell_draw(choice_effect)
                or uses_entrant_power_branch(choice_effect) or uses_controlled_artifact_result_branch(choice_effect)
                or uses_named_cast_win(choice_effect) or uses_counter_recipient_control(choice_effect)):
            return condition_facts
        if choice_effect.get("op") == RESOLUTION_CONDITION_OPERATION and choice_effect.get('schema_version') not in {2,4,5,6,7,10,11,12,18,73,PAID_SACRIFICE_CONDITION_VERSION,*CAST_REPLACEMENT_VERSIONS}:
            try:
                condition, _effects = validate_resolution_condition_instruction(choice_effect, resolved=True)
                if choice_effect["player"] != actor:
                    raise SemanticChoiceError("Resolution condition controller binding changed")
                if choice_effect.get('schema_version') == 17:
                    matched = self.state.day_night == 'night' if condition.scope == 'night' else False
                elif choice_effect.get('schema_version') == 16:
                    from ..conditional_target_preparation import preparation_condition_matches
                    matched = preparation_condition_matches(self, actor, choice_effect)
                else:
                    from ..resolution_conditions import is_other_blue_permanent_draw

                    source_ref = None
                    if is_other_blue_permanent_draw(choice_effect):
                        source = self.state.cards.get(stack_item.source_object_id) if stack_item is not None else None
                        if source is not None and source.logical_object_id == stack_item.context.get("source_logical_object_id"):
                            source_ref = source.ref
                    binding = ResolutionConditionBinding(controller=actor, ref=source_ref)
                    matched = self._fixed_public_state_condition_holds(binding, condition, require_available=True)
                condition_facts[stable_json(condition.to_dict())] = matched
            except (ValueError, TypeError, KeyError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        return condition_facts

    def _semantic_choice_draw_history(self, actor):
        """Capture the recorded and versioned draw facts for this actor."""
        return {
            "drawn_hand_incarnations_by_seat": {actor: drawn_hand_incarnations_this_turn(
                self.state.turn_history, turn_sequence=self.state.turn_sequence, player=actor,
            )},
            "drawn_this_turn_by_seat": {
                actor: tuple(
                    str(entry.get("object"))
                    for entry in self.state.players[actor].draw_history
                    if entry.get("turn_sequence") == self.state.turn_sequence
                )
            },
        }

    def _semantic_choice_library_search_facts(
        self, actor: str, choice_effect: Mapping[str, Any],
    ) -> tuple[dict[str, bool], dict[str, tuple[str, ...]]]:
        """Read search authority and its bounded private candidates for this choice."""
        from ..rules.library_search_rules import (
            library_search_constraint, library_search_object_ids, optional_search_permissions,
        )
        from .artifact_exchange import transmute_search_uses_canonical_scope
        from .artifact_search_exchange import scoped_exchange_search
        from ..rules.qualified_library_cast import OPERATION as QUALIFIED_LIBRARY_CAST

        from ..rules.paid_vehicle_equipment_search import is_paid_equipment_search, qualifying_library_refs
        from ..rules.equipment_search_attachment import is_equipment_search

        search_permissions = optional_search_permissions(self, actor, choice_effect)
        search_refs = {}
        from ..rules.ultimatum_search import OPERATION as ULTIMATUM_SEARCH
        if choice_effect.get('op')==ULTIMATUM_SEARCH and choice_effect.get('stage') in (None,'search'):
            search_permissions[actor]=not library_search_constraint(self,actor).prohibited
            search_refs[actor]=tuple(self.state.cards[oid].ref for oid in library_search_object_ids(self,actor,'library')) if search_permissions[actor] else ()
            return search_permissions,search_refs
        if is_paid_equipment_search(choice_effect) or is_equipment_search(choice_effect):
            search_permissions[actor] = not library_search_constraint(self, actor).prohibited
            scope = library_search_object_ids(self, actor, "library")
            search_refs[actor] = qualifying_library_refs(self, actor, scope) if search_permissions[actor] else ()
            return search_permissions, search_refs
        qualified_search = (choice_effect.get("op") == QUALIFIED_LIBRARY_CAST
                            and choice_effect.get("phase") in (None, "search"))
        if transmute_search_uses_canonical_scope(choice_effect) or scoped_exchange_search(choice_effect) or qualified_search:
            search_permissions[actor] = not library_search_constraint(self, actor).prohibited
            search_refs[actor] = tuple(
                self.state.cards[object_id].ref
                for object_id in library_search_object_ids(self, actor, "library")
            )
        return search_permissions, search_refs

    def _semantic_choice_opponent_cast_colors(self, actor, effect):
        from ..public_history_query_model import current_opponent_spell_colors, uses_sealed_opponent_cast_colors

        if uses_sealed_opponent_cast_colors(effect):
            colors = current_opponent_spell_colors(self.state, actor, include_departed=True)
            if colors is None:
                raise GameRuleError("Current opposing spell-color facts are unavailable")
            return {actor: tuple(sorted(colors))}
        return {
            seat: tuple(sorted({
                str(color).upper()
                for event in self.state.events
                if event.turn_sequence == self.state.turn_sequence
                and event.code == "stack.cast"
                and event.actor in self.active_seats
                and event.actor != seat
                for color in event.details.get("colors", [])
                if str(color).upper() in {"W", "U", "B", "R", "G"}
            }))
            for seat in self.seats
        }

    def _semantic_choice_libraries(
        self, actor: str, choice_effect: Mapping[str, Any], stack_item: StackItem | None,
    ) -> Mapping[str, Sequence[str]]:
        from ..discover_casting import resolving_exile_library_refs
        from ..semantic_runtime.combat_triggers_13_runtime import scoped_lonis_revealed_library

        return {
            actor: [
                self.state.cards[object_id].ref
                for object_id in self.state.players[actor].zones["library"]
            ],
            **resolving_exile_library_refs(self, actor=actor, effect=choice_effect),
            **scoped_target_library_inspection_libraries(self, actor, choice_effect),
            **scoped_opponent_shuffle_library(self, stack_item, actor, choice_effect),
            **scoped_lonis_revealed_library(self, stack_item, actor, choice_effect),
        }
