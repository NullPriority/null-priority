from __future__ import annotations

from typing import Any, Mapping, Sequence
from ..connive import bind_connive_instruction, connive_discard_characteristic_ids
from ..counter_state import player_counter_snapshot
from ..errors import GameRuleError
from ..model import StackItem
from ..private_opponent_library_cast_model import uses_private_opponent_library_cast_selection
from ..replacement.immutable import FrozenMap, thaw_value
from ..replacement_effects import ReplacementChoiceRequired
from ..ring_state import materialized_ring_choice_plans
from ..rules.defender_land_reveal import scoped_defender_library
from ..rules.hand_library_redraw import result_hand_snapshot as discard_result_hand_snapshot
from ..rules.name_stickers import choice_facts as name_sticker_choice_facts
from ..rules.recruit import OPERATION as RECRUIT_OPERATION, bind_recruit_instruction
from ..semantic_runtime import IntentPlan, prepare_draw_resolution
from ..semantic_runtime.context import semantic_source_context
from ..semantic_runtime.draw_restrictions import current_draw_permission
from .context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
from .counter_coordination import continue_semantic_completion
from .defaults import default_semantic_choice_registry
from .endure import bind_endure_instruction
from .mana_contribution_draw import bind_mana_contribution_draw
from .mana_contribution_steps import complete_contribution_mana_choice
from .model import (
    DistributionChoice,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from .optional_effect import optional_choice_uses_draw_permission
from .preparation_coordination import continue_semantic_preparation
from .targeted_exile_land_entry import exile_land_entry_life_facts
from .token_creation_queries import token_creation_choice_facts
from .coordination_candidates import (
    SemanticChoiceCandidateQueryMixin,
    _LIBRARY_CHOICE_FIELDS,
)
from .coordination_facts import SemanticChoiceFactsQueryMixin
from .untargeted_distribution import (
    UntargetedDistributionSpec,
    build_untargeted_distribution_choice,
    validate_untargeted_distribution,
)


def _require_trigger_result(host, item, instruction, effect, continuation):
    from ..semantic_runtime.values import resolve_semantic_value
    from ..replacement.immutable import immutable_fingerprint

    op = instruction["op"]
    if op == "offer_optional_counter_placement":
        from ..counter_placement_events import bind_placement_copy

        expected = bind_placement_copy(host, item, instruction)
    elif op == "connive":
        from ..rules.connive_type_facts import ACTIVE, validate
        from .connive import _validate

        spec, retained, stage = _validate(effect, effect.get("player"))
        if (not item.targets or retained.ref != item.targets[0] or spec.to_dict() != instruction["spec"]
                or (continuation is not None and continuation.semantic_frame.pending_choice_id is not None
                    and stage != "choose_discard")):
            raise SemanticChoiceError("Connive lost its targeted instruction")
        if ACTIVE in item.context:
            snapshot = validate(item.context[ACTIVE])
            if any(snapshot[k] != v for k, v in retained.to_dict().items()):
                raise SemanticChoiceError("Connive lost its committed object")
        elif stage == "choose_discard":
            live = host.state.cards.get(retained.object_id)
            if (live is None or live.ref != retained.ref or live.logical_object_id != retained.logical_object_id
                    or live.controller != retained.controller):
                raise SemanticChoiceError("Connive lost its original recipient")
        return
    else:
        expected = resolve_semantic_value(host, thaw_value(instruction), item)
    if expected is None or immutable_fingerprint(expected) != immutable_fingerprint(effect):
        raise SemanticChoiceError("Choice lost its original triggered result")


def _require_trigger_choice(host, item, original, effect, handler, registry, continuation):
    from .registry import require_linked_choice_owner, trigger_choice_factory

    if not original or len(original) > 2:
        return False
    instruction = original[-1]
    owner = trigger_choice_factory(instruction, instructions=original)
    if owner is None:
        return False
    op = instruction["op"]
    if op != "connive" and len(original) != 1:
        return False
    from ..card_programs.binding import default_semantic_handler_registry
    from . import defaults

    if (op != effect.get("op") or default_semantic_handler_registry().describe(op) is not None
            or not host.semantic_program_is_current_trusted(host.semantics.get(item.semantic_key))):
        raise SemanticChoiceError("Triggered choice lost its original owner")
    require_linked_choice_owner(registry, effect, handler, expected=owner)
    current = defaults.default_semantic_choice_registry()
    if current is not registry:
        require_linked_choice_owner(current, effect, current.handler_for_operation(op), expected=owner)
    if continuation is not None:
        frame = continuation.semantic_frame
        if (op in ("offer_optional_effect", "offer_optional_counter_placement") and frame.instruction_pointer != 0):
            raise SemanticChoiceError("Triggered choice moved to another instruction")
        if op == "connive" and effect.get("_connive_stage") == "choose_discard" and frame.instruction_pointer != 2:
            raise SemanticChoiceError("Connive discard moved to another instruction")
        if (continuation.handler_id != handler.handler_id or type(continuation.handler_version) is not int
                or continuation.handler_version != handler.schema_version or continuation.remaining):
            raise SemanticChoiceError("Triggered choice continuation changed")
    try:
        _require_trigger_result(host, item, instruction, effect, continuation)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return True


def require_saved_trigger_choice(
    host, item, continuation, actor, *, registry=None, handler=None, saved=None, suspended=None,
):
    if registry is None:
        registry = default_semantic_choice_registry()
    effect = continuation.effect
    original = getattr(host.semantics.get(item.semantic_key), "effects", ())
    if not original or len(original) > 2:
        return
    from .registry import trigger_choice_factory

    if not trigger_choice_factory(original[-1], instructions=original):
        return
    if handler is None:
        handler = registry.handler_for_operation(effect["op"])
    if _require_trigger_choice(host, item, original, effect, handler, registry, continuation):
        if actor != effect.get("player", item.controller):
            raise SemanticChoiceError("Saved trigger choice actor changed")
        if saved is not None and saved["kind"] == "prepared_semantic_request":
            from ..replacement.immutable import immutable_fingerprint

            # Rebuild the discard request from the already drawn hand, never the draw.
            request_effect = effect
            if effect["op"] == "connive":
                from .connive import _phase

                if effect.get("_connive_stage") != "choose_discard":
                    raise SemanticChoiceError("Connive lost the pending discard")
                request_effect = _phase(effect, "discard")
            context = host._semantic_choice_context(item, actor, request_effect)
            prepared = handler.prepare(request_effect, context)
            if (prepared.request is None
                    or immutable_fingerprint(prepared.continuation_effect) != immutable_fingerprint(effect)
                    or immutable_fingerprint(prepared.request.payload()) != immutable_fingerprint(saved["payload"])):
                raise SemanticChoiceError("Saved trigger choice no longer matches its offer")


def _require_linked_choice_program(host, item, effect, handler, registry, *, continuation=None):
    program = host.semantics.get(item.semantic_key)
    original = getattr(program, "effects", ())
    if _require_trigger_choice(host, item, original, effect, handler, registry, continuation):
        return
    from . import defaults
    from .registry import linked_choice_handler_type, require_linked_choice_owner

    expected = linked_choice_handler_type(original[0]) if len(original) == 1 else None
    supplied = linked_choice_handler_type(effect)
    if expected is None and supplied is None:
        return
    if supplied is not expected or not host.semantic_program_is_current_trusted(program):
        raise SemanticChoiceError("Linked choice lost its original program")
    require_linked_choice_owner(registry, effect, handler, expected=expected)
    current = defaults.default_semantic_choice_registry()
    if registry is not current:
        require_linked_choice_owner(current, effect, current.handler_for_operation(effect["op"]), expected=expected)


def _require_round_responder(handler, continuation, decision):
    if getattr(handler, "requires_round_responder", False) is not True:
        return
    player = continuation.effect.get("player")
    if (type(player) is not str or tuple(decision.actors) != (player,)
            or tuple(decision.responses) != (player,)):
        raise GameRuleError("Only the current round participant may answer")


def _preparation_draw_request(handler, intents):
    """Only a single typed draw can leave preparation for the draw coordinator."""
    # Multi-intent preparations such as explore commit each intent in order.
    if len(intents) != 1:
        return None
    plan = IntentPlan(operation=handler.operation, handler_id=handler.handler_id, intents=intents)
    return prepare_draw_resolution(plan, ())


class SemanticChoiceCoordinationMixin(
    SemanticChoiceCandidateQueryMixin,
    SemanticChoiceFactsQueryMixin,
):
    def _semantic_choice_query_core_inputs(
        self,
        actor: str,
        choice_effect: Mapping[str, Any],
        response: Mapping[str, Any] | None,
        stack_item: StackItem | None,
    ) -> dict[str, Any]:
        from ..rules.event_player_result_shapes import require_opponent_creature_entry_loss_choice
        from ..rules.named_card_copy import remaining_names, uses_named_copy
        from .optional_effect import require_optional_choice_source

        scoped_defender_library(self, stack_item, actor, choice_effect)
        require_optional_choice_source(self, stack_item, actor, choice_effect, response=response)
        named_copy_choices = (
            remaining_names(self, stack_item, actor)
            if uses_named_copy(choice_effect) and choice_effect.get("stage") is None else ()
        )
        require_opponent_creature_entry_loss_choice(self, stack_item, actor, choice_effect)
        object_rows = (
            self._semantic_choice_object_rows(actor, choice_effect, stack_item=stack_item)
            if default_semantic_choice_registry().requires_object_rows(choice_effect)
            else ()
        )
        target_schemas, validated_targets = self._semantic_choice_target_facts(
            actor, choice_effect, response, stack_item=stack_item,
        )
        search_permissions, search_refs = self._semantic_choice_library_search_facts(actor, choice_effect)
        return {
            "named_copy_choices": named_copy_choices,
            "object_rows": object_rows,
            "target_schemas": target_schemas,
            "validated_targets": validated_targets,
            "search_permissions": search_permissions,
            "search_refs": search_refs,
        }

    def _semantic_choice_query_supplemental_facts(
        self,
        actor: str,
        choice_effect: Mapping[str, Any],
        response: Mapping[str, Any] | None,
        source_ref: str | None,
        stack_item: StackItem | None,
        object_rows: tuple[Any, ...],
    ) -> dict[str, Any]:
        from ..attack_reselection import reselection_choice_facts
        from ..rules.attacking_card_entry import attacking_card_entry_choice_facts, attacking_choice_candidates
        from ..rules.winota_attack_trigger import WINOTA_VERSION, winota_attack_recipients
        from .one_revealed_card_placement import revealed_card_entry_choice_facts
        from .hand_entry_collections import private_hand_life_facts

        return {
            "draw_permissions_by_seat": (
                {
                    seat: current_draw_permission(self, seat).to_dict()
                    for seat in self.active_seats
                }
                if optional_choice_uses_draw_permission(choice_effect)
                else {}
            ),
            "materialized_choice_candidates": (
                attacking_choice_candidates(self, actor, choice_effect, object_rows)
                if "attacking_card_entry" in choice_effect else
                winota_attack_recipients(self, actor, object_rows)
                if choice_effect.get("schema_version") == WINOTA_VERSION and choice_effect.get("op") == "fixed_library_selection" else
                self._semantic_choice_candidates(actor, choice_effect, source_ref, stack_item=stack_item)
            ),
            "materialized_damage_source_candidates": (
                self._semantic_choice_damage_source_candidates(actor, object_rows)
                if object_rows else ()
            ),
            **token_creation_choice_facts(self, actor, choice_effect),
            **attacking_card_entry_choice_facts(self, actor, choice_effect),
            **reselection_choice_facts(self, actor, choice_effect, object_rows),
            **revealed_card_entry_choice_facts(self, actor, choice_effect),
            **exile_land_entry_life_facts(self, actor, choice_effect, object_rows),
            **private_hand_life_facts(self, actor, choice_effect, object_rows, stack_item),
            "current_turn_sequence": self.state.turn_sequence,
            "committed_discard_ids": (
                tuple(event.object_incarnation for event in self._current_turn_history('card_discarded')
                      if event.actor == actor and event.object_incarnation)
                if choice_effect.get('op') in {'connive', RECRUIT_OPERATION} else ()
            ),
            "defined_discard_characteristic_ids": (
                connive_discard_characteristic_ids(self, actor, choice_effect)
                if choice_effect.get('op') in {'connive', RECRUIT_OPERATION} else ()
            ),
            "resolution_condition_facts": self._semantic_choice_resolution_condition_facts(actor, choice_effect, stack_item),
            "name_sticker_facts": name_sticker_choice_facts(self, stack_item, choice_effect),
        }

    def _semantic_choice_query(
        self,
        actor: str,
        *,
        response: Mapping[str, Any] | None = None,
        effect: Mapping[str, Any] | None = None,
        source_ref: str | None = None,
        stack_item: StackItem | None = None,
    ) -> SnapshotSemanticChoiceQuery:
        """Materialize immutable facts under the instruction's visibility scope."""
        from .sector_selection import SECTOR_CHOICES, sector_query

        if effect is not None and effect.get("op") in SECTOR_CHOICES:
            return sector_query(
                self, actor=actor, stack_item=stack_item, effect=effect, response=response,
            )


        from ..discard_effect_origin import origin_for_resolving_hand_choice
        from ..dungeon_progress import DUNGEON_VENTURE_FIELD, DungeonJourney
        from ..rules.influence_snapshot import influence_snapshot
        from ..rules.shared_type_library import materialize_shared_type_library_source
        from ..rules.time_travel import time_subjects
        from ..semantic_runtime.counter_permissions import collect_counter_permissions
        from ..semantic_runtime.entry_admission import prohibited_revealed_library_entry_refs
        from ..semantic_runtime.explore import materialize_explore_source_types
        from ..semantic_runtime.life_prohibitions import life_permissions_for_choice
        from ..semantic_runtime.venture_limit import current_venture_allowed
        from ..team import TeamLedger
        from .chosen_name_reveal import materialize_resolving_library_names
        from .exile_until_same_name import materialize_exile_offer_names
        from .manifest import manifest_dread_entry_is_prohibited
        from .stack_counter_name_scan import materialize_name_scan_exile_names

        choice_effect = effect or {}
        from ..reveal_until_library_selection_model import GROUPED_RECEIPT_FIELD, uses_grouped_assimilation
        if (uses_grouped_assimilation(choice_effect)
                or stack_item is not None and GROUPED_RECEIPT_FIELD in stack_item.context):
            from .reveal_until_library_selection import grouped_choice_query

            return grouped_choice_query(self, stack_item, actor, choice_effect)
        core = self._semantic_choice_query_core_inputs(actor, choice_effect, response, stack_item)
        object_rows = core["object_rows"]
        teams = TeamLedger.read(self.state)
        return SnapshotSemanticChoiceQuery(
            time_travel_subjects=time_subjects(self, actor) if choice_effect.get("op") == "time_travel" else (),
            influence_snapshot=influence_snapshot(self.state),
            team_groups=teams.opposition_groups(tuple(self.seats)),
            shared_poison_groups=teams.pairs,
            target_chooser=actor,
            manifest_dread_entry_prohibited=manifest_dread_entry_is_prohibited(self, actor, choice_effect),
            prohibited_library_entry_refs=(
                prohibited_revealed_library_entry_refs(self, actor, choice_effect)
                if response is None else frozenset()
            ),
            resolution_source_is_physical_card=(
                (self.state.cards[stack_item.card_object_id].object_kind == 'card')
                if stack_item is not None and stack_item.card_object_id in self.state.cards else False),
            explore_action_version=getattr(self.state, 'explore_action_version', None),
            ward_discard_order_version=self.state.ward_discard_order_version,
            explore_source_types=materialize_explore_source_types(self, stack_item, choice_effect),
            shared_type_library_source=materialize_shared_type_library_source(self, stack_item, choice_effect),
            resolution_source=semantic_source_context(stack_item, self.state.cards) if stack_item is not None else None,
            discard_effect_origin=origin_for_resolving_hand_choice(self.state, stack_item, choice_effect),
            ring_choice_plans=materialized_ring_choice_plans(self, actor, choice_effect),
            venture_journey=((self.state.players[actor].dungeon_journey or DungeonJourney())
                             if DUNGEON_VENTURE_FIELD in choice_effect else None),
            venture_allowed=DUNGEON_VENTURE_FIELD not in choice_effect or current_venture_allowed(self, actor),
            counter_permissions=collect_counter_permissions(self),
            life_gain_permissions=life_permissions_for_choice(self, choice_effect),
            library_search_allowed_by_seat=core["search_permissions"],
            library_search_refs_by_seat=core["search_refs"],
            rules_profile=self.state.config.effective_profile(len(self.seats)),
            seat_order=tuple(self.seats),
            active_order=tuple(self.active_seats),
            apnap_order=tuple(self.apnap_order()),
            discard_hand_inputs=discard_result_hand_snapshot(self, actor, choice_effect),
            object_rows=object_rows,
            named_copy_choices=core["named_copy_choices"],
            exile_offer_rule_names={**materialize_exile_offer_names(self, choice_effect, actor),
                                    **materialize_name_scan_exile_names(self, choice_effect, actor)},
            stack_rows=self._semantic_choice_stack_rows(choice_effect),
            life_by_seat={seat: self.state.players[seat].life for seat in self.seats},
            counters_by_seat={seat: player_counter_snapshot(self.state.players[seat]) for seat in self.seats},
            libraries_by_seat=self._semantic_choice_libraries(actor, choice_effect, stack_item),
            mana_by_seat={actor: dict(self.state.players[actor].mana_pool)},
            affordable_costs=self._semantic_choice_affordable_costs(actor, choice_effect, object_rows),
            authorized_cast_option_rows=tuple(
                FrozenMap(value)
                for value in self._semantic_choice_authorized_cast_options(
                    actor, choice_effect, source_ref, stack_item=stack_item,
                )
            ),
            canonical_names=self._semantic_choice_canonical_names(response, effect=choice_effect),
            resolving_library_name_rows=materialize_resolving_library_names(self, stack_item, actor, choice_effect),
            target_schemas=core["target_schemas"],
            validated_targets=core["validated_targets"],
            **self._semantic_choice_draw_history(actor),
            opponent_cast_colors_by_seat=self._semantic_choice_opponent_cast_colors(actor, choice_effect),
            **self._semantic_choice_query_supplemental_facts(
                actor, choice_effect, response, source_ref, stack_item, object_rows,
            ),
        )
    def _semantic_choice_context(
        self,
        item: StackItem,
        actor: str,
        effect: Mapping[str, Any],
    ) -> SemanticChoiceContext:
        source_id = item.source_object_id or item.card_object_id or ""
        source = self.state.cards.get(source_id)
        program = self.semantics.get(item.semantic_key)
        return SemanticChoiceContext(
            actor=actor,
            stack_ref=item.ref,
            stack_controller=item.controller,
            stack_label=item.label,
            source_ref=source.ref if source is not None else None,
            card_ref=(
                self.state.cards[item.card_object_id].ref
                if item.card_object_id in self.state.cards
                else None
            ),
            semantic_program_id=item.semantic_key,
            semantic_program_version=program.version if program else None,
            query=self._semantic_choice_query(
                actor,
                effect=effect,
                source_ref=source.ref if source is not None else None,
                stack_item=item,
            ),
            source_logical_object_id=(
                str(item.context.get("source_logical_object_id") or "")
                or (source.logical_object_id if source is not None else None)
            ),
            source_object_id=(
                source.object_id if source is not None else None
            ),
        )

    def _bind_registered_semantic_choice(self, item, effect):
        try:
            from ..rules.opponent_event_mana_payment import bind_event_player_payment_choice
            from ..rules.gravestorm import bind_gravestorm_instruction
            bind_event_player_payment_choice(item, effect)
            from ..rules.scoped_committed_mill import OWNED_LAND_CHOICE_FIELD, bind_owned_land_mill_choice

            if OWNED_LAND_CHOICE_FIELD in effect:
                bind_owned_land_mill_choice(self, item, effect)
            from ..rules.optional_source_damage import require_optional_source_damage_choice
            require_optional_source_damage_choice(self, item, effect)
            from ..rules.target_land_type import require_controlled_land_type_choice
            require_controlled_land_type_choice(self, item, effect)
            from ..rules.entry_permanent_results import require_untapped_entry_tap_choice
            require_untapped_entry_tap_choice(self, item, effect)
            from ..rules.optional_entry_tap_proliferate import require_entry_tap_proliferate
            require_entry_tap_proliferate(self, item, effect)
            from ..rules.collective_source_damage import bind_collective_source_damage
            from ..rules.combat_damage_entry_history import bind_entry_exempt_draw_discard
            effect = bind_collective_source_damage(self, item, effect)
            effect = bind_entry_exempt_draw_discard(self, item, effect)
            from .linked_exile_copy import bind_linked_copy_choice
            effect = bind_linked_copy_choice(self, item, effect)
            from ..rules.unpaid_creature_entry import bind_graveyard_copy_choice

            effect = bind_graveyard_copy_choice(self, item, effect)
            from ..rules.combat_enchantment_copy import bind_choice as bind_combat_enchantment_copy
            effect = bind_combat_enchantment_copy(self, item, effect)
            effect = bind_gravestorm_instruction(self,item,effect)
            from ..rules.all_kind_counter_shapes import bind_counter_kinds_cast_copy_instruction
            effect = bind_counter_kinds_cast_copy_instruction(self, item, effect)
            if effect.get('op') == RECRUIT_OPERATION:
                effect = bind_recruit_instruction(item, effect, self.semantics.get(item.semantic_key))
            effect = bind_connive_instruction(self, item, effect)
            effect = bind_endure_instruction(self, item, effect)
            from ..rules.granted_attack_attachment_counters import bind_attachment_count_counter_instruction
            effect = bind_attachment_count_counter_instruction(self, item, effect)
            from ..drawing.miracle_casting import bind_miracle_cast_instruction
            from ..drawing.captured_hand_casting import bind_captured_draw_offer
            from ..dungeon_runtime import check_dungeon_choice_instruction
            from .life_gain_counted_results import bind_capped_life_gain_draw, bind_life_gain_life_draw
            from .entrant_x_reflexive import bind_entrant_x_payment
            effect = bind_miracle_cast_instruction(item, effect)
            effect = bind_captured_draw_offer(item, effect)
            from ..rules.departing_x_reflexive import bind_choice as bind_departure_x_choice
            effect = bind_entrant_x_payment(self, item, bind_capped_life_gain_draw(self, item, effect))
            from .energy_entry import bind as bind_energy_entry
            effect = bind_energy_entry(self, item, effect)
            from .target_value_energy import bind as bind_target_value_energy
            effect = bind_target_value_energy(self, item, effect)
            from .energy_source_maintenance import bind as bind_energy_source_maintenance
            effect = bind_energy_source_maintenance(self, item, effect)
            effect = bind_departure_x_choice(self, item, effect)
            bind_life_gain_life_draw(self, item, effect)
            check_dungeon_choice_instruction(self, item, effect)
            effect, payer = bind_mana_contribution_draw(self, item, effect)
        except (ValueError, TypeError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        return effect, payer

    def _begin_registered_semantic_choice(
        self,
        *,
        item: StackItem,
        effect: Mapping[str, Any],
        remaining: Sequence[Mapping[str, Any]],
        destination: str | None,
        note: str,
        instruction_pointer: int,
    ) -> None:
        from ..stack_resolution import require_live_resolution_item
        from ..errors import StateInvariantError

        try:
            require_live_resolution_item(self, item)
        except StateInvariantError as exc:
            raise GameRuleError(str(exc)) from exc
        registry = default_semantic_choice_registry()
        effect, payer = self._bind_registered_semantic_choice(item, effect)
        if effect.get("op") == "explore":
            from ..semantic_runtime.explore_replacements import (
                expand_explore_replacement_effects,
            )
            expanded = expand_explore_replacement_effects(self, effect)
            effect = expanded[0]
            if len(expanded) > 1:
                remaining = (*expanded[1:], *remaining)
        try:
            handler = registry.handler_for_operation(str(effect.get("op") or ""))
            _require_linked_choice_program(self, item, effect, handler, registry)
        except SemanticChoiceError as exc:
            raise GameRuleError(str(exc)) from exc
        seat = payer or (item.controller if uses_private_opponent_library_cast_selection(effect)
                         else str(effect.get("player") or item.controller))
        try:
            from ..rules.opponent_event_mana_payment import departed_payment_effects
            from .model import AutoContinue, SemanticChoicePreparation

            unpaid = departed_payment_effects(self, effect)
            from ..rules.linked_death_token_copy import LinkedDeathCopy
            if (effect.get("op") == "offer_optional_effect"
                    and LinkedDeathCopy.unavailable_optional_copy(self, item, effect)):
                preparation = SemanticChoicePreparation(
                    request=None, continuation_effect=FrozenMap(effect),
                    auto_continue=AutoContinue("No card from this death remains in its graveyard"),
                )
            elif unpaid is None:
                context = self._semantic_choice_context(item, seat, effect)
                if hasattr(handler, "prepare_with_host"):
                    preparation = handler.prepare_with_host(self, effect, context)
                else:
                    preparation = handler.prepare(effect, context)
            else:
                preparation = SemanticChoicePreparation(
                    request=None, continuation_effect=effect,
                    auto_continue=AutoContinue("Event payer left the game", prepend_effects=unpaid),
                )
        except ReplacementChoiceRequired as required:
            from ..replacement_decisions import issue_replacement_order_choice

            issue_replacement_order_choice(
                self,
                item=item,
                effect=effect,
                remaining=remaining,
                destination=destination,
                note=note,
                instruction_pointer=instruction_pointer,
                required=required,
            )
            return
        except SemanticChoiceError as exc:
            raise GameRuleError(str(exc)) from exc
        continuation = SemanticChoiceContinuation(
            handler_id=handler.handler_id,
            handler_version=handler.schema_version,
            stack_ref=item.ref,
            effect=preparation.continuation_effect,
            remaining=tuple(dict(value) for value in remaining),
            destination=destination,
            note=note,
            semantic_frame=SemanticChoiceFrame(
                semantic_program_id=str(item.semantic_key or ""),
                semantic_program_version=(
                    self.semantics.get(item.semantic_key).version
                    if self.semantics.get(item.semantic_key)
                    else None
                ),
                stack_object=item.ref,
                instruction_pointer=instruction_pointer,
                controller=item.controller,
            ),
        )
        preparation_intents = tuple(preparation.preparation_intents)
        draw_request = _preparation_draw_request(handler, preparation_intents)
        if draw_request is not None and draw_request.current is not None:
            if preparation.request is not None or preparation.auto_continue is None:
                raise GameRuleError(
                    "A semantic-choice draw must have one automatic resume path"
                )
            self._begin_draw_sequence(
                draw_request.current.player,
                draw_request.current.count,
                reason=draw_request.current.reason,
                private=draw_request.current.private,
                post_draw_actions=draw_request.current.post_draw_actions,
                continuation={
                    "kind": "semantic_resolution",
                    "stack_ref": item.ref,
                    "effects": [
                        *draw_request.remaining_effects,
                        *(
                            thaw_value(value)
                            for value in preparation.auto_continue.prepend_effects
                        ),
                        *(thaw_value(value) for value in remaining),
                    ],
                    "destination": destination,
                    "note": note,
                    "instruction_pointer": instruction_pointer + 1,
                },
            )
            return
        from ..stack_target_change_model import GREATEST_REVEAL_OP
        if handler.operation == GREATEST_REVEAL_OP and preparation.request is not None:
            from ..permissions import current_turn_controller
            from ..rules.action_catalog import _concede_offer
            from .preparation_coordination import issue_semantic_choice

            if preparation_intents or preparation.auto_continue is not None or not effect.get("reveals"):
                raise GameRuleError("Uncommitted target change decision")
            if current_turn_controller(self.state, seat) is None:
                payload = preparation.request.payload()
                payload["legal_actions"].append(_concede_offer(self, seat))
                issue_semantic_choice(self, continuation, seat, payload, allowed_actions=("choose", "concede"))
                return
        try:
            continue_semantic_preparation(
                self,
                continuation=continuation,
                actor=seat,
                preparation=preparation,
            )
        except SemanticChoiceError as exc:
            raise GameRuleError(str(exc)) from exc

    def _validated_choice_parent(self, decision: Any, control_field: str):
        registry = default_semantic_choice_registry()
        try:
            handler, continuation = registry.decode_continuation(
                {key: value for key, value in decision.continuation.items() if key != control_field}
            )
            from .sector_selection import SECTOR_CHOICES, validate_sector_decision

            if handler.operation in SECTOR_CHOICES:
                validate_sector_decision(decision, continuation)
        except SemanticChoiceError as exc:
            raise GameRuleError(str(exc)) from exc
        from .completed_choice import choice_parent

        try:
            item = choice_parent(self, continuation)
            _require_linked_choice_program(self, item, continuation.effect, handler, registry, continuation=continuation)
        except SemanticChoiceError as exc:
            raise GameRuleError(str(exc)) from exc
        if item.kind == "triggered_ability":
            from ..semantic_runtime.scheduled_turn_skip import require_upkeep_skip_resume

            try:
                require_upkeep_skip_resume(self, item, decision, continuation, handler)
            except (TypeError, ValueError, KeyError) as exc:
                raise GameRuleError(str(exc)) from exc
        _require_round_responder(handler, continuation, decision)
        return handler, continuation, item

    def _complete_registered_semantic_choice(self, decision: Any) -> None:
        from ..library_search_control import CONTROL_FIELD
        from ..selection.controlled_search import is_registered_library_search, resolve_controlled_finds

        from ..rules.secret_number_choices import completion_actor_and_response

        handler, continuation, item = self._validated_choice_parent(decision, CONTROL_FIELD)
        seat, response = completion_actor_and_response(decision, item.controller)
        if complete_contribution_mana_choice(self, decision, item, continuation, response):
            return
        from ..rules.opponent_event_mana_payment import uses_opponent_event_mana_payment

        conceding = response.get("action") == "concede"
        from ..stack_target_change_model import GREATEST_REVEAL_OP
        if conceding and handler.operation == GREATEST_REVEAL_OP:
            from ..permissions import current_turn_controller
            from ..turn_priority_owner import commit_confirmed_concession
            from .model import SemanticChoiceCompletion
            from .revealed_library_top import require_reveal_target_effect

            if "reveals" not in continuation.effect or current_turn_controller(self.state, seat) is not None:
                raise GameRuleError("Only the affected winner may concede")
            require_reveal_target_effect(self, item, continuation.effect, seat)
            commit_confirmed_concession(self, seat, response)
            if (not self.state.game_over and item.controller in self.active_seats
                    and any(row is item for row in self.state.stack)):
                continue_semantic_completion(
                    self, item=item, continuation=continuation, actor=seat, response=response,
                    completion=SemanticChoiceCompletion(),
                )
            return
        if conceding and not uses_opponent_event_mana_payment(continuation.effect):
            from .public_library_pile_departure import concede_during_pile_choice
            from .fame_fortune import FameFortuneChoiceHandler, concede_during_fame_fortune

            from .hidden_hand_guess import HiddenHandGuessHandler, concede_during_hand_guess
            from .planar_vote import PlanarVoteHandler, concede_during_vote
            concede = (concede_during_fame_fortune if continuation.handler_id == FameFortuneChoiceHandler().handler_id
                       else concede_during_hand_guess if continuation.handler_id == HiddenHandGuessHandler().handler_id
                       else concede_during_vote if continuation.handler_id == PlanarVoteHandler().handler_id
                       else concede_during_pile_choice)
            try:
                concede(self, item=item, continuation=continuation, actor=seat, response=response)
            except SemanticChoiceError as exc:
                raise GameRuleError(str(exc)) from exc
            return
        try:
            from ..rules.optional_source_damage import require_optional_source_damage_choice
            require_optional_source_damage_choice(self, item, continuation.effect, resuming_actor=seat)
            from ..rules.opponent_event_mana_payment import bind_event_player_payment_choice
            from ..rules.entry_permanent_results import require_untapped_entry_tap_choice
            try:
                require_untapped_entry_tap_choice(self, item, continuation.effect, resuming_actor=seat)
                from ..rules.optional_entry_tap_proliferate import require_entry_tap_proliferate
                require_entry_tap_proliferate(self, item, continuation.effect, resuming_actor=seat)
                bind_event_player_payment_choice(item, continuation.effect, resuming_actor=seat)
                from .target_value_energy import bind as bind_target_value_energy
                bind_target_value_energy(self, item, continuation.effect, resuming_actor=seat)
                from ..rules.scoped_committed_mill import OWNED_LAND_CHOICE_FIELD, bind_owned_land_mill_choice

                if OWNED_LAND_CHOICE_FIELD in continuation.effect:
                    bind_owned_land_mill_choice(self, item, continuation.effect, resuming_actor=seat)
            except (ValueError, TypeError, KeyError) as exc:
                raise GameRuleError(str(exc)) from exc
            from ..rules.collective_source_damage import bind_collective_source_damage
            from ..rules.combat_damage_entry_history import bind_entry_exempt_draw_discard
            bind_collective_source_damage(self, item, continuation.effect, resuming_actor=seat)
            bind_entry_exempt_draw_discard(self, item, continuation.effect, resuming_actor=seat)
            def query_for(answer):
                source = self.state.cards.get(item.source_object_id or item.card_object_id or "")
                query = self._semantic_choice_query(
                    seat, response=answer, effect=continuation.effect, stack_item=item,
                    source_ref=source.ref if source is not None else None,
                )

                if (query.influence_snapshot is not None and continuation.effect.get("op") == "choose_objects"
                        and "_legal_refs" in continuation.effect and "selector" in continuation.effect
                        and answer is not None):
                    picks = answer.get("objects", answer.get("cards", ()))
                    if (not isinstance(picks, (list, tuple))
                            or any(ref not in query.choice_candidate_refs() for ref in picks)):
                        raise SemanticChoiceError("Unavailable object choice")
                return query

            from ..rules.opponent_event_mana_payment import departed_payment_effects
            from .model import SemanticChoiceCompletion

            if conceding:
                # The native binding above checked the sealed payer and price.
                from ..turn_priority_owner import commit_confirmed_concession

                commit_confirmed_concession(self, seat, response)
                if self.state.game_over or item.controller not in self.active_seats:
                    return
                if not any(parent.ref == item.ref for parent in self.state.stack):
                    return
            unpaid = departed_payment_effects(self, continuation.effect)
            if conceding and unpaid is None:
                raise GameRuleError("Concession did not remove the bound payer")
            if unpaid is None:
                query = query_for(response)
                if hasattr(handler, "complete_with_host"):
                    completion = handler.complete_with_host(self, continuation, response, query)
                else:
                    completion = handler.complete(continuation, response, query)
            else:
                response = {}
                completion = SemanticChoiceCompletion(prepend_effects=unpaid)
            if is_registered_library_search(continuation.effect):
                ref = response.get("card")
                control_result = resolve_controlled_finds(
                    self, decision, item=item, actor=seat, zones=("library",),
                    refs=(ref,) if ref else (),
                )
                if control_result == "pending":
                    return
                if control_result == "applied":
                    response = {key: value for key, value in response.items() if key != "card"}
                    completion = handler.complete(continuation, response, query_for(response))
        except SemanticChoiceError as exc:
            raise GameRuleError(str(exc)) from exc
        from ..rules.trigger_limits import OptionalActionObservation

        try:
            observation = OptionalActionObservation.begin(
                self, item, seat, continuation.effect, completion.prepend_effects,
            )
        except (ValueError, TypeError) as exc:
            raise GameRuleError(str(exc)) from exc
        try:
            completed = continue_semantic_completion(
                self,
                item=item,
                continuation=continuation,
                actor=seat,
                response=response,
                completion=completion,
            )
        except SemanticChoiceError as exc:
            raise GameRuleError(str(exc)) from exc

        pending = self.state.pending_decision
        if (
            observation is not None
            and pending is not None
            and "copied_aura_token_choice" in pending.continuation
        ):
            pending.continuation["optional_action_observation"] = observation.to_dict()
        elif observation is not None and completed:
            try:
                observation.finish(self, item, seat)
            except (ValueError, TypeError) as exc:
                raise GameRuleError(str(exc)) from exc

    def _begin_semantic_choice(
        self,
        *,
        item: StackItem,
        effect: Mapping[str, Any],
        remaining: Sequence[Mapping[str, Any]],
        destination: str | None,
        note: str,
        instruction_pointer: int = 0,
    ) -> None:
        operation = str(effect.get("op") or "")
        if operation not in default_semantic_choice_registry().operations:
            raise GameRuleError(
                f"Unregistered semantic choice operation {operation!r}"
            )
        self._begin_registered_semantic_choice(
            item=item,
            effect=effect,
            remaining=remaining,
            destination=destination,
            note=note,
            instruction_pointer=instruction_pointer,
        )

    def _complete_semantic_choice(self, decision: Any) -> None:
        continuation = decision.continuation
        effect = continuation.get("effect")
        operation = (
            str(effect.get("op") or "")
            if isinstance(effect, Mapping)
            else ""
        )
        if operation not in default_semantic_choice_registry().operations:
            raise GameRuleError(
                f"Unregistered semantic choice continuation {operation!r}"
            )
        self._complete_registered_semantic_choice(decision)

    def _build_untargeted_distribution_choice(
        self,
        field_name: str,
        *,
        total: int,
        legal_recipients: Sequence[str],
        exact_total: bool = True,
        minimum_each: int = 1,
        recipient_limits: Mapping[str, int] | None = None,
    ) -> DistributionChoice | None:
        return build_untargeted_distribution_choice(
            field_name,
            total=total,
            legal_recipients=legal_recipients,
            exact_total=exact_total,
            minimum_each=minimum_each,
            recipient_limits=recipient_limits,
        )

    def _validate_untargeted_distribution(
        self,
        allocation: Mapping[str, Any],
        *,
        total: int,
        legal_recipients: Sequence[str],
        exact_total: bool = True,
        minimum_each: int = 1,
        min_recipients: int = 0,
        max_recipients: int | None = None,
        allow_empty: bool = False,
        recipient_limits: Mapping[str, int] | None = None,
    ) -> dict[str, int]:
        return validate_untargeted_distribution(
            allocation,
            total=total,
            legal_recipients=legal_recipients,
            exact_total=exact_total,
            minimum_each=minimum_each,
            min_recipients=min_recipients,
            max_recipients=max_recipients,
            allow_empty=allow_empty,
            recipient_limits=recipient_limits,
        )
