from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..hideaway_model import uses_hideaway_selection
from ..library_battlefield_model import (
    BUDGETED_NONLAND_ENTRY_VERSION,
    LAND_COUNT_CREATURE_ENTRY_VERSION,
    LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION,
    PRIVATE_CREATURE_ENTRY_COUNTER_VERSION,
    RANDOM_REVEALED_CREATURE_ENTRY_VERSION,
    uses_revealed_creature_and_land_entry,
)
from ..linked_library_imprint_model import uses_library_imprint_selection
from ..object_query import count_objects
from ..private_opponent_library_cast_model import (
    uses_damage_library_cast_selection,
    uses_private_opponent_library_cast_selection,
    uses_private_opponent_top_two_play,
)
from ..replacement.immutable import FrozenMap
from ..rules.blocked_damage_cast import exile_offer, represents_window
from ..rules.library_partition import LibraryPartitionError, partition_refs
from ..rules.library_play_partition import uses_private_hand_bottom_exile
from ..rules.library_selection import (
    LibrarySelectionArrangement,
    LibrarySelectionError,
    LibrarySelectionObjectIdentity,
)
from ..rules.library_selection_capability_shapes import (
    CHOSEN_TYPE_LIBRARY_SELECTION_VERSION,
    FIXED_UP_TO_TWO_HAND_SELECTION_VERSION,
    PRIVATE_ONE_HAND_ORDERED_BOTTOM_VERSION,
    RESOLVED_TOP_RANDOM_BOTTOM_VERSION,
    REVEALED_PERMANENT_COUNTER_VERSION,
    REVEALED_SELECTION_RANDOM_BOTTOM_VERSIONS,
    REVEALED_TOP_CREATURE_OR_GRAVEYARD_VERSION,
    TOP_RANDOM_BOTTOM_VERSIONS,
    uses_double_faced_library_predicate,
)
from ..rules.revealed_legendary_graveyard_treasure import TREASURE_FIELD
from ..semantic_runtime.intents import (
    LibrarySelectionIntent,
    RevealLibraryCardsIntent,
)
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .fixed_library_selection_validation import (
    _EFFECT_FIELDS,
    LibrarySelectionPredicate,
    _specs,
    ordinary_selection_predicates,
    validate_fixed_library_selection_effect,
)
from .fixed_library_selection_windows import (
    _PRIVATE_SINGLETON_SELECTION_VERSIONS,
    _arrangement,
    _complete_permanent_window,
    _complete_private_library_top,
    _complete_revealed_top_creature_or_graveyard,
    _current_library_top,
    _eligible_groups,
    _identity,
    _library_selection_prompt,
    _looked_library_rows,
    _permanent_window,
    _prepare_library_window,
    _prepare_permanent_window,
    _prepare_private_library_top,
    _prepare_random_revealed_creature_entry,
    _prepare_revealed_top_creature_or_graveyard,
    _prepare_revealed_top_hand_life,
    _private_top_after_entry,
    _public_top_destination_intent,
    _selection_limits,
    _slot_assignment_exists,
    _top_choice_options,
)
from .model import (
    LibraryPartitionChoice,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
    automatic_preparation,
    intent_completion,
)
from .revealed_legendary_graveyard_treasure import TREASURE_ORDER, TREASURE_SELECTED


@dataclass(frozen=True, slots=True)
class FixedLibrarySelectionChoiceHandler:
    operation: str = "fixed_library_selection"
    handler_id: str = "choice.library.fixed-selection.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.2",
        "CR 401.4",
        "CR 404.3",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (
        "library.select.fixed_controller",
    )
    continuation_fields: tuple[str, ...] = (
        'schema_version','selected_destination',
        'entry_tapped','mana_value_limit',
        'attacking_entry','indestructible_eot',
        '_winota_recipients','_stack_ref',
        "otherwise_token",
        "_entry_attempt",
        "look_count",
        "maximum",
        "minimum",
        "op",
        "player",
        "predicate_groups",
        "public_reveal",
        "remainder_destination",
        "remainder_order",
        "selected_reveal",
        "selection_policy",
        "_choice_actor",
        "_effective_maximum",
        "_effective_minimum",
        "_eligible_groups",
        "_looked_mana_values",
        "_looked_objects",
        "_stack_label",
    )
    private_data: tuple[str, ...] = (
        "actor library top",
        "looked-at object identities",
        "eligible characteristic groups",
    )
    projected_fields: tuple[str, ...] = (
        "prompt",
        "objects",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent",
        "LibrarySelectionIntent",
        "ZoneTransitionOwner.move_cards_simultaneously",
        "commit_ordered_library_partition",
    )
    replay_fixture: str = "semantic-choice-fixed-library-selection"
    test_modules: tuple[str, ...] = (
        "tests.test_fixed_library_selection",
    )

    def _validated_effect(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> tuple[tuple[LibrarySelectionPredicate, ...], ...]:
        return validate_fixed_library_selection_effect(
            effect,
            context,
            operation=self.operation,
        )

    def _ordinary_selection_predicates(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> tuple[tuple[Any, ...], ...]:
        return ordinary_selection_predicates(
            effect,
            context,
            operation=self.operation,
        )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        from ..rules.winota_attack_trigger import WINOTA_VERSION, prepare_winota_selection

        if effect.get("schema_version") == WINOTA_VERSION:
            return prepare_winota_selection(effect, context)
        prepared = _prepare_library_window(effect, context)
        if prepared is not None:
            return prepared
        groups = self._validated_effect(effect, context)
        private_cast = uses_private_opponent_library_cast_selection(effect)
        player = effect["player"] if private_cast else context.actor
        rows = _looked_library_rows(
            context.query, player, int(effect["look_count"]), require_owner=private_cast,
        )
        refs = tuple(row.ref for row in rows)
        identities = tuple(_identity(row) for row in rows)
        from ..library_battlefield_model import library_mana_value_permits
        from ..player_maximum_model import LAND_COUNT_METRIC

        land_count = None
        if effect.get("schema_version") == LAND_COUNT_CREATURE_ENTRY_VERSION:
            lands = LAND_COUNT_METRIC.predicate()
            land_count = count_objects(context.query.objects(
                zones=("battlefield",), controller=context.actor,
            ), lands)
        creature_and_land_entry = uses_revealed_creature_and_land_entry(effect)
        prohibited = context.query.prohibited_library_entry_refs if creature_and_land_entry else frozenset()
        eligible = _eligible_groups(tuple(
            row for row in rows
            if row.ref not in prohibited and library_mana_value_permits(effect, row, land_count=land_count)
        ), groups)
        policy = str(effect["selection_policy"])
        legal_refs, effective_minimum, effective_maximum = _selection_limits(
            effect, policy, refs, eligible,
        )
        if creature_and_land_entry and effective_maximum == 2 and any(not group for group in eligible):
            effective_maximum = 1

        budget_extra = (
            {"_looked_mana_values": {row.ref: int(row.mana_value) for row in rows}}
            if effect.get("schema_version") == BUDGETED_NONLAND_ENTRY_VERSION
            else {}
        )
        continuation = FrozenMap(
            {
                **dict(effect),
                **budget_extra,
                "_choice_actor": context.actor,
                "_effective_minimum": effective_minimum,
                "_effective_maximum": effective_maximum,
                "_eligible_groups": [list(group) for group in eligible],
                "_looked_objects": [
                    identity.to_dict() for identity in identities
                ],
                "_stack_label": context.stack_label,
            }
        )
        preparation_intents = (
            RevealLibraryCardsIntent(
                actor=context.actor,
                player=player,
                viewer=context.actor,
                refs_top_first=refs,
                reason=context.stack_label,
                public=bool(effect["public_reveal"]),
            ),
        ) if refs else ()

        if TREASURE_FIELD in effect and not refs:
            return automatic_preparation(
                continuation_effect=continuation,
                reason="No library cards can be revealed or moved.",
            )
        sole_partition = len(refs) == 1 and (
            uses_private_hand_bottom_exile(effect)
            or effect["remainder_destination"] in ("library_top", "library_top_then_bottom")
        )
        deterministic = (
            policy == "all_matching" or not refs or sole_partition
            or not legal_refs and (
                represents_window(effect)
                or creature_and_land_entry
                or uses_double_faced_library_predicate(effect)
                or effect.get("schema_version") in {
                    LAND_COUNT_CREATURE_ENTRY_VERSION,
                    BUDGETED_NONLAND_ENTRY_VERSION,
                    LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION,
                    PRIVATE_CREATURE_ENTRY_COUNTER_VERSION,
                    CHOSEN_TYPE_LIBRARY_SELECTION_VERSION,
                    *REVEALED_SELECTION_RANDOM_BOTTOM_VERSIONS,
                }
            )
        )
        needs_remainder_order = (
            effect["remainder_order"] == "chosen"
            and len(refs) - effective_minimum > 1
        )
        if deterministic and not needs_remainder_order:
            selected = legal_refs if policy == "all_matching" or sole_partition else ()
            remainder = tuple(ref for ref in refs if ref not in selected)
            arrangement = _arrangement(effect, identities, selected, remainder)
            return automatic_preparation(
                continuation_effect=continuation,
                reason="the fixed library partition needs no decision",
                intents=(
                    *preparation_intents,
                    self._intent(
                        continuation,
                        arrangement,
                        stack_ref=context.stack_ref,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=self._choice_request(
                effect=effect,
                context=context,
                refs=refs,
                rows=rows,
                legal_refs=legal_refs,
                effective_minimum=effective_minimum,
                effective_maximum=effective_maximum,
            ),
            continuation_effect=continuation,
            preparation_intents=preparation_intents,
        )

    def _choice_request(
        self,
        *,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
        refs: Sequence[str],
        rows: Sequence[Any],
        legal_refs: Sequence[str],
        effective_minimum: int,
        effective_maximum: int,
    ) -> SemanticChoiceRequest:
        public_context = FrozenMap(
            {
                "stack": context.stack_ref,
                "operation": self.operation,
                "objects": [
                    {"id": row.ref, "name": row.printed_name}
                    for row in rows
                ],
            }
        )
        if effect["remainder_destination"] in ("library_top", "library_top_then_bottom"):
            label = ("Top first, then bottom" if effect["remainder_destination"] == "library_top_then_bottom"
                     else "Top of library, top card first")
            return SemanticChoiceRequest(
                prompt=f"Choose one card for your hand and order the rest. {label}.",
                choice=LibraryPartitionChoice(
                    field_name="cards", legal_refs=tuple(refs), visibility="actor_private", legacy_destination=None,
                    partitions=FrozenMap({
                        "hand": {"order": "selection_order", "label": "Hand", "minimum": 1, "maximum": 1},
                        "remainder": {"order": "destination_order", "label": label,
                                      "minimum": len(refs) - 1, "maximum": len(refs) - 1},
                    }),
                ),
                public_context=public_context,
            )
        if uses_private_hand_bottom_exile(effect):
            from .library_play_partition import private_hand_bottom_exile_request

            return private_hand_bottom_exile_request(refs, public_context)
        if uses_private_opponent_library_cast_selection(effect) or uses_hideaway_selection(effect):
            return SemanticChoiceRequest(
                prompt=("Choose one card to exile face down. The rest go to their owner's graveyard."
                        if uses_damage_library_cast_selection(effect) else
                        "Choose one card to exile face down. The other goes to the bottom."
                        if uses_private_opponent_top_two_play(effect) else
                        "Choose one card to exile face down. The rest go to the bottom in a random order."),
                choice=ObjectChoice(
                    field_name="cards",
                    legal_refs=legal_refs,
                    zones=("library",),
                    visibility="actor_private",
                ),
                public_context=public_context,
            )
        if uses_library_imprint_selection(effect):
            return SemanticChoiceRequest(
                prompt="Choose one card to exile face down and order the rest on the bottom of your library.",
                choice=LibraryPartitionChoice(
                    field_name="cards", legal_refs=refs, visibility="actor_private",
                    partitions=FrozenMap({
                        "exile": {"order": "selection_order", "label": "Face-down exile",
                                  "minimum": 1, "maximum": 1},
                        "bottom": {"order": "bottom_to_top", "label": "Bottom of library"},
                    }),
                    legacy_destination=None,
                ),
                public_context=public_context,
            )
        if TREASURE_FIELD in effect:
            return SemanticChoiceRequest(
                prompt="Choose any revealed legendary cards to put into your hand.",
                choice=ObjectChoice(
                    field_name="cards",
                    legal_refs=tuple(legal_refs),
                    zones=("library",),
                    minimum=0,
                    maximum=effective_maximum,
                    optional=True,
                    owner_relation="actor",
                ),
                public_context=public_context,
            )
        if effect["remainder_order"] == "chosen":
            destination = 'exile' if effect['remainder_destination']=='exile' else (
                "graveyard"
                if effect["remainder_destination"] == "graveyard"
                else "bottom"
            )
            choice: Any = LibraryPartitionChoice(
                field_name="cards",
                legal_refs=refs,
                visibility="actor_private",
                partitions=FrozenMap(
                    {
                        ('top' if effect.get('selected_destination')=='library_top' else
                         'battlefield' if effect.get('selected_destination')=='battlefield' else 'hand'): {
                            "order": 'top_to_bottom' if effect.get('selected_destination')=='library_top' else "selection_order",
                            "label": 'Top of library' if effect.get('selected_destination')=='library_top' else
                                'Battlefield' if effect.get('selected_destination')=='battlefield' else "Hand",
                            **({'minimum':effective_minimum,'maximum':effective_maximum}
                               if effect.get('selected_destination')=='library_top'
                               or effect.get("schema_version") in {
                                   FIXED_UP_TO_TWO_HAND_SELECTION_VERSION, PRIVATE_ONE_HAND_ORDERED_BOTTOM_VERSION,
                               } else {}),
                        },
                        destination: {
                            "order": (
                                "graveyard_top_to_bottom"
                                if destination == "graveyard"
                                else 'selection_order' if destination=='exile' else "bottom_to_top"
                            ),
                            "label": (
                                "Graveyard"
                                if destination == "graveyard"
                                else 'Exile' if destination=='exile' else "Bottom of library"
                            ),
                        },
                    }
                ),
                legacy_destination=None,
            )
        else:
            choice = ObjectChoice(
                field_name="cards",
                legal_refs=legal_refs,
                zones=("library",),
                minimum=effective_minimum,
                maximum=effective_maximum,
                optional=effective_minimum == 0,
                visibility="actor_private",
                owner_relation="actor",
            )
        return _library_selection_prompt(effect, choice, public_context, effective_maximum)

    @staticmethod
    def _intent(
        continuation_effect: Mapping[str, Any],
        arrangement: LibrarySelectionArrangement,
        *,
        stack_ref: str,
    ) -> LibrarySelectionIntent:
        actor = str(continuation_effect["_choice_actor"])
        return LibrarySelectionIntent(
            actor=actor,
            player=str(continuation_effect["player"]) if uses_private_opponent_library_cast_selection(continuation_effect) else actor,
            arrangement=arrangement,
            reason=str(continuation_effect["_stack_label"]),
            source_stack_ref=stack_ref,
            looked_are_public=bool(
                continuation_effect["public_reveal"]
            ),
            selected_are_public=bool(
                continuation_effect["selected_reveal"]
            ),
            require_graveyard_order=uses_damage_library_cast_selection(continuation_effect),
            announce_selection=continuation_effect.get("schema_version") in REVEALED_SELECTION_RANDOM_BOTTOM_VERSIONS,
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        from .damage_library_cast_order import DAMAGE_GRAVE_ORDER, DAMAGE_SELECTED, complete_damage_library_graveyard_order

        from ..rules.repeat_top_hand_life import REPEAT_TOP_HAND_LIFE_FIELD
        from .repeat_top_hand_life import complete_repeat_top_hand_life

        from ..rules.private_look_land_or_hand import PRIVATE_LOOK_LAND_OR_HAND_VERSION
        from .private_look_land_or_hand import complete_private_land_hand

        effect = continuation.effect
        from ..rules.revealed_land_hand import VERSION

        if effect.get("schema_version") == REVEALED_PERMANENT_COUNTER_VERSION:
            return _complete_permanent_window(continuation, response, query)

        if effect.get("schema_version") == VERSION:
            from .revealed_land_hand import complete

            return complete(continuation, response, query)
        if effect.get("schema_version") == REVEALED_TOP_CREATURE_OR_GRAVEYARD_VERSION:
            return _complete_revealed_top_creature_or_graveyard(continuation, response, query)
        if REPEAT_TOP_HAND_LIFE_FIELD in effect:
            return complete_repeat_top_hand_life(continuation, response, query)
        if effect.get("schema_version") == PRIVATE_LOOK_LAND_OR_HAND_VERSION:
            return complete_private_land_hand(continuation, response, query)
        from ..rules.winota_attack_trigger import WINOTA_VERSION, complete_winota_selection

        if effect.get("schema_version") == WINOTA_VERSION:
            return complete_winota_selection(continuation, response, query)
        if effect.get("schema_version") == RANDOM_REVEALED_CREATURE_ENTRY_VERSION:
            raise SemanticChoiceError("Random creature entry accepts no player selection")
        if TREASURE_ORDER in effect:
            from .revealed_legendary_graveyard_treasure import complete_legendary_treasure_graveyard_order

            return complete_legendary_treasure_graveyard_order(continuation, response, query)
        if DAMAGE_GRAVE_ORDER in effect:
            return complete_damage_library_graveyard_order(continuation, response, query)
        if effect.get("schema_version") in _PRIVATE_SINGLETON_SELECTION_VERSIONS:
            return _complete_private_library_top(continuation, response, query)
        return self._complete_ordered_library_selection(effect, DAMAGE_SELECTED, continuation, query, response)

    def _complete_ordered_library_selection(self, effect, DAMAGE_SELECTED, continuation, query, response):
        try:
            looked = tuple(
                LibrarySelectionObjectIdentity.from_dict(value)
                for value in effect.get("_looked_objects", ())
            )
        except (LibrarySelectionError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(
                "Library selection continuation identities are malformed"
            ) from exc
        looked_refs = tuple(value.ref for value in looked)
        raw_cards = response.get("cards")
        if effect["remainder_destination"] in ("library_top", "library_top_then_bottom") and (
            not isinstance(raw_cards, Mapping)
            or looked_refs != query.library_refs(effect["player"], top_first=True)[:effect["look_count"]]
        ):
            raise SemanticChoiceError("Submit the current private hand and remainder partition")
        if uses_revealed_creature_and_land_entry(effect) and (
            set(response) - {"action", "choice_schema", "cards"} or not isinstance(raw_cards, (list, tuple))
        ):
            raise SemanticChoiceError("Submit only the optional creature and land cards")
        if effect.get("schema_version") in (LAND_COUNT_CREATURE_ENTRY_VERSION, BUDGETED_NONLAND_ENTRY_VERSION) and not isinstance(raw_cards, (list, tuple)):
            raise SemanticChoiceError("Submit the selected cards only. The remaining order is random.")
        if uses_double_faced_library_predicate(effect) and (
            not isinstance(raw_cards, (tuple, list))
            or looked_refs != query.library_refs(effect["player"], top_first=True)[:effect["look_count"]]
        ):
            raise SemanticChoiceError("Choose zero or one offered card from the unchanged library window")
        if represents_window(effect) and not isinstance(raw_cards, (list, tuple)):
            raise SemanticChoiceError("Choose zero or one nonland from the private damage window")
        if TREASURE_FIELD in effect and not isinstance(raw_cards, (tuple, list)):
            raise SemanticChoiceError("Choose the legendary cards using the issued optional object selection")
        if effect.get("schema_version") in REVEALED_SELECTION_RANDOM_BOTTOM_VERSIONS:
            from ..native_rules import native

            if not native.native_revealed_top_random_bottom_response(
                tuple(response), isinstance(raw_cards, (list, tuple)),
            ):
                raise SemanticChoiceError("Submit only zero or one offered card to reveal")
        if effect.get("schema_version") == RESOLVED_TOP_RANDOM_BOTTOM_VERSION and (
            set(response) - {"action", "choice_schema", "cards"} or ("cards" in response and raw_cards is None)
        ):
            raise SemanticChoiceError("The private top selection accepts only the optional kept card")
        imprint = uses_library_imprint_selection(effect)
        if uses_private_opponent_library_cast_selection(effect) or uses_hideaway_selection(effect):
            player = effect["player"]
            if (not isinstance(raw_cards, (list, tuple)) or player not in query.active_seats
                    or looked_refs != query.library_refs(player, top_first=True)[:int(effect["look_count"])]):
                raise SemanticChoiceError("Choose one card from the unchanged private library window")
        if imprint and not isinstance(raw_cards, Mapping):
            raise SemanticChoiceError("Private library imprint requires both exile and bottom partitions")
        if uses_private_hand_bottom_exile(effect) and not isinstance(raw_cards, Mapping):
            raise SemanticChoiceError("Submit both the private hand selection and the ordered remainder")
        if effect.get("schema_version") == PRIVATE_ONE_HAND_ORDERED_BOTTOM_VERSION and not isinstance(raw_cards, Mapping):
            raise SemanticChoiceError("Submit both the private hand selection and the bottom order")
        if effect.get("schema_version") == FIXED_UP_TO_TWO_HAND_SELECTION_VERSION:
            if (effect["remainder_order"] == "chosen") != isinstance(raw_cards, Mapping):
                raise SemanticChoiceError("Submit only the represented hand selection and ordering fields")
        if isinstance(raw_cards, Mapping):
            if effect.get("schema_version") in TOP_RANDOM_BOTTOM_VERSIONS:
                raise SemanticChoiceError("The private top selection accepts only the card to keep on top")
            if effect["remainder_destination"] == "library_bottom" and effect["remainder_order"] == "random":
                # The server derives the shuffle input from the original, top-first snapshot.
                raise SemanticChoiceError("Submit only the selected cards. The remaining order is random.")
            destination = 'exile' if effect['remainder_destination']=='exile' else (
                "graveyard"
                if effect["remainder_destination"] == "graveyard"
                else "bottom"
            )
            selected_key=('exile' if imprint else 'top' if effect.get('selected_destination')=='library_top' else
                'battlefield' if effect.get('selected_destination')=='battlefield' else 'hand')
            if uses_private_hand_bottom_exile(effect) or effect["remainder_destination"] in (
                "library_top", "library_top_then_bottom",
            ):
                destination = "remainder"
            if set(raw_cards) != {selected_key, destination}:
                raise SemanticChoiceError(
                    "Library partition destinations are malformed"
                )
            try:
                selected = partition_refs(
                    raw_cards[selected_key],
                    field='cards.'+selected_key,
                )
                remainder = partition_refs(
                    raw_cards[destination],
                    field=f"cards.{destination}",
                )
            except LibraryPartitionError as exc:
                raise SemanticChoiceError(str(exc)) from exc
        else:
            try:
                selected = partition_refs(raw_cards, field="cards")
            except LibraryPartitionError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            selected_set = set(selected)
            remainder = tuple(
                ref for ref in looked_refs if ref not in selected_set
            )
        if (
            len(selected) < int(effect["_effective_minimum"])
            or len(selected) > int(effect["_effective_maximum"])
        ):
            raise SemanticChoiceError(
                "Library selection cardinality is not authoritative"
            )
        policy = str(effect["selection_policy"])
        eligible = tuple(
            tuple(str(ref) for ref in group)
            for group in effect.get("_eligible_groups", ())
        )
        if policy in {"fixed_any",'up_to_any'}:
            valid_selection = all(ref in looked_refs for ref in selected)
        elif policy == "optional_slots":
            valid_selection = _slot_assignment_exists(selected, eligible)
        else:
            legal = set(eligible[0]) if eligible else set()
            valid_selection = all(ref in legal for ref in selected)
            if policy == "all_matching":
                valid_selection = valid_selection and set(selected) == legal
        if not valid_selection:
            raise SemanticChoiceError(
                "Selected cards do not satisfy the issued characteristics"
            )
        if effect.get("schema_version") == BUDGETED_NONLAND_ENTRY_VERSION:
            budget = effect.get("total_mana_value_max")
            mana_values = effect.get("_looked_mana_values")
            if (type(budget) is not int or not isinstance(mana_values, Mapping)
                    or any(ref not in mana_values or type(mana_values[ref]) is not int for ref in selected)):
                raise SemanticChoiceError("Budgeted nonland entry lost its authoritative mana-value snapshot")
            if sum(mana_values[ref] for ref in selected) > budget:
                raise SemanticChoiceError(
                    f"Selected cards exceed the total mana value budget of {budget}"
                )
        try:
            arrangement = _arrangement(effect, looked, selected, remainder)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if uses_damage_library_cast_selection(effect):
            return SemanticChoiceCompletion(repeat_effect=FrozenMap({**effect, DAMAGE_SELECTED: arrangement.selected_refs[0]}))
        if TREASURE_FIELD in effect:
            return SemanticChoiceCompletion(repeat_effect=FrozenMap({**effect, TREASURE_SELECTED: arrangement.selected_refs}))
        if represents_window(effect):
            return intent_completion(
                intent=self._intent(effect, arrangement, stack_ref=continuation.stack_ref),
                prepend_effects=exile_offer(looked, selected, actor=effect["_choice_actor"]),
            )
        intent = self._intent(effect, arrangement, stack_ref=continuation.stack_ref)
        if uses_private_hand_bottom_exile(effect):
            from .library_play_partition import private_hand_bottom_exile_intents

            return SemanticChoiceCompletion(intents=private_hand_bottom_exile_intents(intent))
        return intent_completion(intent=intent)


FIXED_LIBRARY_SELECTION_CHOICE_HANDLERS = (
    FixedLibrarySelectionChoiceHandler(),
)



# Top-level assignments preserve static AST exports for capability resolution.
from .fixed_library_selection_windows import (
    _complete_permanent_window as _cap_export_complete_permanent_window,
    _complete_private_library_top as _cap_export_complete_private_library_top,
    _prepare_permanent_window as _cap_export_prepare_permanent_window,
    _prepare_private_library_top as _cap_export_prepare_private_library_top,
    _prepare_revealed_top_creature_or_graveyard as _cap_export_prepare_revealed_top_creature_or_graveyard,
    _prepare_revealed_top_hand_life as _cap_export_prepare_revealed_top_hand_life,
)
_complete_permanent_window = _cap_export_complete_permanent_window
_complete_private_library_top = _cap_export_complete_private_library_top
_prepare_permanent_window = _cap_export_prepare_permanent_window
_prepare_private_library_top = _cap_export_prepare_private_library_top
_prepare_revealed_top_creature_or_graveyard = _cap_export_prepare_revealed_top_creature_or_graveyard
_prepare_revealed_top_hand_life = _cap_export_prepare_revealed_top_hand_life

__all__ = [
    "FIXED_LIBRARY_SELECTION_CHOICE_HANDLERS",
    "FixedLibrarySelectionChoiceHandler",
]
