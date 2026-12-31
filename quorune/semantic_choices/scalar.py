from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..creature_subtypes import CREATURE_SUBTYPES, canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..object_query import count_objects
from ..all_colors import ALL_COLORS
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_color_model import is_targeted_color_choice, targeted_color_response
from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, CHOSEN_SUBTYPE_SETTING_VERSION, decode_temporary_creature_type_choice,
    CHOSEN_CREATURE_TYPE_MODIFIER_FIELD, CHOSEN_CREATURE_TYPE_RESULT_FIELD,
    ChosenCreatureTypeModifier, ChosenCreatureTypeResult,
)
from ..rules.destruction_result_model import CREATURE_TYPE_DESTRUCTION_FIELD, ChosenCreatureTypeDestruction
from ..rules.named_card_copy import MARKER as NAMED_COPY_MARKER
from ..rules.resolved_land_name import (
    FIELD as LAND_NAME_FIELD, SOURCE_LOGICAL_FIELD, SOURCE_PHYSICAL_FIELD, SOURCE_PROGRAM_FIELD, matches_choice,
)
from ..rules.draw_step_drawing_settlement import (
    DRAW_STEP_SETTLEMENT_VERSION_FIELD, draw_step_settlement_can_draw,
)
from ..rules.entry_permanent_results import UNTAPPED_ENTRY_TAP_FIELD, available_untapped_entrant
from ..rules.graveyard_return_choices import EACH_GRAVEYARD_RETURN_FIELD, is_each_graveyard_return, is_paired_graveyard_return
from ..rules.hand_or_top_reveal import FIELD as HAND_OR_TOP_REVEAL
from ..rules.milled_permanent_battlefield import MILL_PERMANENT_CHOICE
from ..rules.mill_paid_hand_return import MILL_HAND_CHOICE_FIELD
from ..rules.milled_creature_land_to_hand import is_committed_mill_hand_subset_choice
from ..rules.paired_token_creators import uses_paired_token_creators
from ..semantic_runtime.intents import (
    AddManaIntent,
    RecordChoiceIntent,
    SetCardDesignationIntent,
    SetPermanentTappedIntent,
)
from .context import SemanticChoiceContext, SemanticChoiceQuery
from ..rules.opponent_graveyard_trigger_return import FIELD as OPPONENT_GRAVEYARD_RETURN_FIELD, is_opponent_graveyard_return
from .opponent_graveyard_trigger_return import SNAPSHOT_FIELD as OPPONENT_GRAVEYARD_RETURN_SNAPSHOT
from ..rules.temporary_target_interactions import (
    CHOSEN_CARD_TYPE_PROTECTION_FIELD, LAND_COUNT_SIGN_FIELD,
    chosen_card_type_protection_target_result, land_count_signed_target_result,
)
from ..rules.permanent_resolution_choices import (
    TYPE_DESTRUCTION_FIELD, TYPE_DESTRUCTION_TYPES, permanent_type_destruction_result,
)
from .model import (
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _effect_with_context(
    effect: Mapping[str, Any],
    context: SemanticChoiceContext,
) -> FrozenMap:
    return FrozenMap(
        {
            **dict(effect),
            "_choice_actor": context.actor,
            "_source_ref": context.source_ref,
        }
    )


@dataclass(frozen=True, slots=True)
class ChooseManaHandler:
    operation: str = "choose_mana"
    handler_id: str = "choice.scalar.mana.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 106.3", "CR 608.2d")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "colors",
        "amount",
        "player",
        "_choice_actor",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "options",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "AddManaIntent",
        "CommanderEngine.apply_mana_intent",
    )
    replay_fixture: str = "semantic-choice-scalar-mana"
    test_modules: tuple[str, ...] = (
        "tests.test_semantic_choice_characterization",
    )

    @staticmethod
    def _colors(effect: Mapping[str, Any]) -> tuple[str, ...]:
        colors = tuple(
            str(value).upper()
            for value in effect.get("colors", tuple("WUBRGC"))
            if isinstance(value, str)
            and len(value) == 1
            and value.upper() in "WUBRGC"
        )
        if not colors:
            raise SemanticChoiceError(
                "Semantic mana choice requires at least one legal color"
            )
        return colors

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        if {'schema_version','selection','source'}&set(effect):
            from .resolution_mana import prepare_resolution_mana
            return prepare_resolution_mana(effect,context)
        colors = self._colors(effect)
        return requested_preparation(
            prompt="Choose a mana color.",
            choice=ScalarChoice(
                field_name="choice",
                legal_values=colors,
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "options": list(colors),
                }
            ),
            continuation_effect=_effect_with_context(effect, context),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        if {'schema_version','selection','source'}&set(effect):
            from .resolution_mana import complete_resolution_mana
            return complete_resolution_mana(continuation,response,query)
        choice = str(
            response.get("choice")
            or response.get("color")
            or response.get("mana")
            or ""
        ).upper()
        colors = self._colors(effect)
        if choice not in colors:
            raise SemanticChoiceError("Choose one of " + ", ".join(colors))
        amount = int(effect.get("amount", 1))
        if amount < 0:
            raise SemanticChoiceError("Chosen mana amount cannot be negative")
        actor = str(effect["_choice_actor"])
        player = str(effect.get("player") or actor)
        return intent_completion(
            intent=AddManaIntent(
                player=player,
                color=choice,
                amount=amount,
                actor=actor,
                reason="semantic mana choice",
                source_ref=continuation.stack_ref,
            ),
        )


@dataclass(frozen=True, slots=True)
class ChooseCardNameHandler:
    operation: str = "choose_card_name"
    handler_id: str = "choice.scalar.card-name.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 201.3", "CR 608.2d")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "_choice_actor", "_source_ref", "player", NAMED_COPY_MARKER,
        "stage", "name", "cards", "options_fingerprint", LAND_NAME_FIELD, SOURCE_LOGICAL_FIELD, SOURCE_PHYSICAL_FIELD,
        SOURCE_PROGRAM_FIELD, "required_types", "nonland",
    )
    private_data: tuple[str, ...] = ('actor casting payment options',)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.type",
        "legal_actions.choice_schema.legal_values",
        "legal_actions.choice_schema.cast_options",
        "legal_actions.choice_schema.cast_options_when",
        "cast_options",
    )
    mutation_path: tuple[str, ...] = (
        "SetCardDesignationIntent",
        "CreateNamedCardCopyIntent",
        "SettleNamedCardCopyIntent",
        "CommanderEngine.set_card_designation_intent",
    )
    replay_fixture: str = "semantic-choice-scalar-card-name"
    test_modules: tuple[str, ...] = (
        "tests.test_semantic_choice_characterization",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        if NAMED_COPY_MARKER in effect:
            from .named_card_copy import prepare_named_copy

            return prepare_named_copy(effect, context)
        if LAND_NAME_FIELD in effect:
            if (not matches_choice(effect, actor=context.actor) or not context.source_object_id
                    or not context.source_logical_object_id or context.source_ref is None or not context.semantic_program_id):
                raise SemanticChoiceError("A resolving land name needs its original source occurrence")
            return requested_preparation(
                prompt="Choose a land card name.",
                choice=ScalarChoice(field_name="card_name", value_type="card_name", nonempty=True),
                public_context=FrozenMap({"stack": context.stack_ref, "operation": self.operation}),
                continuation_effect=FrozenMap({
                    **_effect_with_context(effect, context),
                    SOURCE_LOGICAL_FIELD: context.source_logical_object_id,
                    SOURCE_PHYSICAL_FIELD: context.source_object_id,
                    SOURCE_PROGRAM_FIELD: context.semantic_program_id,
                }),
            )
        from ..entry_designations import ResolvingNameRestriction

        try:
            restriction = ResolvingNameRestriction.from_effect(effect)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        traits = (("nonland",) if restriction.nonland else ()) + restriction.required_types
        prompt = "Choose a Magic card name."
        if traits:
            prompt = "Choose a card name matching all of these characteristics. " + ", ".join(traits)
        if context.source_ref is None:
            raise SemanticChoiceError(
                "The naming effect no longer has a source object"
            )
        return requested_preparation(
            prompt=prompt,
            choice=ScalarChoice(
                field_name="card_name",
                value_type="card_name",
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                }
            ),
            continuation_effect=_effect_with_context(effect, context),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        if NAMED_COPY_MARKER in continuation.effect:
            from .named_card_copy import complete_named_copy

            return complete_named_copy(continuation, response, query)
        raw_name = str(response.get("card_name") or "").strip()
        if not raw_name:
            raise SemanticChoiceError("A card name is required")
        chosen = query.canonical_card_name(raw_name)
        if chosen is None:
            raise SemanticChoiceError(
                f"{raw_name!r} is not a recognized Magic card name"
            )
        if LAND_NAME_FIELD in continuation.effect:
            effect = continuation.effect
            source = query.object(effect["_source_ref"], zones=("battlefield",))
            if (source is None or source.logical_object_id != effect[SOURCE_LOGICAL_FIELD]
                    or source.object_id != effect[SOURCE_PHYSICAL_FIELD]):
                return intent_completion(
                    intent=RecordChoiceIntent(
                        actor=effect["_choice_actor"], event_code="card.name.chosen",
                        message=f'{effect["_choice_actor"]} chose {chosen}.',
                        details=FrozenMap({"card_name": chosen, "reason": "land card name chosen"}),
                    ),
                )
            return intent_completion(
                intent=SetCardDesignationIntent(
                    object_ref=source.ref, designation="chosen_name", value=chosen,
                    actor=effect["_choice_actor"], reason="land card name chosen",
                    land_name_scope=(source.logical_object_id, effect[SOURCE_PROGRAM_FIELD]),
                ),
            )
        return intent_completion(
            intent=SetCardDesignationIntent(
                object_ref=str(continuation.effect["_source_ref"]),
                designation="chosen_name",
                value=chosen,
                actor=str(continuation.effect["_choice_actor"]),
                reason="card name chosen",
            ),
        )


@dataclass(frozen=True, slots=True)
class ChooseCreatureTypeHandler:
    operation: str = "choose_creature_type"
    handler_id: str = "choice.scalar.creature-type.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 205.3m", "CR 608.2d")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "apply_as_subtype",
        CREATURE_TYPE_DESTRUCTION_FIELD,
        CHOSEN_CREATURE_TYPE_RESULT_FIELD,
        CHOSEN_CREATURE_TYPE_MODIFIER_FIELD,
        "schema_version",
        "excluded",
        "card",
        "predicate",
        "target_player",
        "_choice_actor",
        "_recipient",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.type",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "SetCardDesignationIntent",
        "CommanderEngine.set_card_designation_intent",
        "RecordChoiceIntent",
        "apply_fixed_resolution_characteristics",
        "DestroyPermanentSetIntent",
        "MovePublicZoneSetIntent",
        "DrawCardsIntent",
        "LifeChangeIntent",
        "create_resolution_continuous_effect",
    )
    replay_fixture: str = "semantic-choice-scalar-creature-type"
    test_modules: tuple[str, ...] = (
        "tests.test_semantic_choice_characterization",
        "tests.test_fixed_source_characteristic_effects",
        "tests.test_chosen_creature_type_destruction",
        "tests.test_chosen_creature_type_results",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        from ..rules.apnap_type_return import TYPE_RETURN_FIELD

        if TYPE_RETURN_FIELD in effect:
            from .apnap_type_return import prepare_type_return
            return prepare_type_return(effect, context, _canonical_creature_type_request)
        if _CREATURE_TYPE_RESULT_FIELDS & effect.keys():
            scope = _creature_type_result_scope(effect)
            if scope is ChosenCreatureTypeResult.TARGET_PLAYER_CREATURE_DRAW_AND_LOSS:
                _require_creature_type_target(context.query, context.stack_ref, effect["target_player"])
            return SemanticChoicePreparation(
                request=_canonical_creature_type_request(context.stack_ref),
                continuation_effect=FrozenMap({**effect, "_choice_actor": context.actor}),
            )
        if "schema_version" in effect:
            return _prepare_temporary_creature_type(effect, context)
        if type(effect.get("apply_as_subtype", False)) is not bool:
            raise SemanticChoiceError(
                "Creature-type subtype application must be boolean"
            )
        if context.source_ref is None:
            raise SemanticChoiceError(
                "The creature-type choice has no source object"
            )
        return SemanticChoicePreparation(
            request=_canonical_creature_type_request(context.stack_ref),
            continuation_effect=_effect_with_context(effect, context),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        from ..rules.apnap_type_return import TYPE_RETURN_FIELD

        if TYPE_RETURN_FIELD in continuation.effect:
            from .apnap_type_return import complete_type_return
            return complete_type_return(continuation, response, query)
        if _CREATURE_TYPE_RESULT_FIELDS & continuation.effect.keys():
            return _complete_creature_type_result(continuation, response, query)
        if "schema_version" in continuation.effect:
            return _complete_temporary_creature_type(continuation, response, query)
        creature_type = _creature_type_response(response)
        return intent_completion(
            intent=SetCardDesignationIntent(
                object_ref=str(continuation.effect["_source_ref"]),
                designation="chosen_creature_type",
                value=creature_type.title(),
                actor=str(continuation.effect["_choice_actor"]),
                reason="creature type chosen",
                apply_as_subtype=bool(
                    continuation.effect.get("apply_as_subtype", False)
                ),
            ),
        )


def _canonical_creature_type_request(stack_ref, *, excluded=None):
    options = tuple(sorted(value.title() for value in CREATURE_SUBTYPES if value != excluded))
    return SemanticChoiceRequest(
        prompt="Choose a creature type.",
        choice=ScalarChoice(
            field_name="creature_type", value_type="creature_type",
            legal_values=options, nonempty=True, max_length=48,
        ),
        public_context=FrozenMap({"stack": stack_ref, "operation": "choose_creature_type"}),
    )


def _require_resolving_type_chooser(continuation, query, actor):
    item = query.stack_object(continuation.stack_ref)
    if item is None or actor != item.controller or actor not in query.active_seats:
        raise SemanticChoiceError("The creature type chooser no longer controls the resolving item")


def _require_creature_type_target(query, stack_ref, player):
    item = query.stack_object(stack_ref)
    if item is None or item.targets != (player,) or player not in query.active_seats:
        raise SemanticChoiceError("The chosen-type result lost its resolving target player")


def _creature_type_response(response, *, excluded=None):
    fields = {"action", "action_id", "reason", "choice_schema", "label", "creature_type", "choice"}
    choices = [response[key] for key in ("creature_type", "choice") if key in response]
    value = choices[0] if len(choices) == 1 else None
    subtype = canonical_creature_subtype(value) if type(value) is str and len(value) <= 48 else None
    if set(response) - fields or subtype is None or subtype == excluded:
        raise SemanticChoiceError("Choose one legal creature type")
    return subtype


def _canonical_creature_type_selection(continuation, response, actor, *, excluded=None):
    subtype = _creature_type_response(response, excluded=excluded)
    chosen = RecordChoiceIntent(
        actor=actor, event_code="semantic.option.chosen",
        message=f"{actor} chose {subtype.title()}.",
        details=FrozenMap({"stack": continuation.stack_ref, "creature_type": subtype}),
    )
    return subtype, chosen


_CREATURE_TYPE_RESULT_FIELDS = {
    CREATURE_TYPE_DESTRUCTION_FIELD, CHOSEN_CREATURE_TYPE_RESULT_FIELD, CHOSEN_CREATURE_TYPE_MODIFIER_FIELD,
}


def _creature_type_result_scope(effect):
    owner = ChosenCreatureTypeDestruction if CREATURE_TYPE_DESTRUCTION_FIELD in effect else ChosenCreatureTypeResult
    try:
        if CHOSEN_CREATURE_TYPE_MODIFIER_FIELD in effect:
            return ChosenCreatureTypeModifier.from_effect(effect, resolved=True)
        if owner is ChosenCreatureTypeResult:
            return owner.from_effect(effect, resolved=True)
        return owner.from_effect(effect)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _creature_type_result_effect(scope, subtype, *, actor, query, stack_ref):
    if isinstance(scope, ChosenCreatureTypeDestruction):
        return scope.destruction_effect(subtype)
    if isinstance(scope, ChosenCreatureTypeModifier):
        return scope.modifier_effect(subtype)
    predicate = scope.battlefield_query(subtype, actor=actor)
    if scope is ChosenCreatureTypeResult.CONTROLLED_PERMANENT_DRAW:
        count = count_objects(query.objects(zones=("battlefield",), controller=actor), predicate)
        return {"op": "draw", "player": actor, "count": count, "private": True}
    if scope is ChosenCreatureTypeResult.CONTROLLED_CREATURE_TREASURE:
        from ..fixed_token_production import treasure_token_effect

        count = count_objects(query.objects(zones=("battlefield",), controller=actor), predicate)
        return {**treasure_token_effect(count), "controller": actor} if count else None
    if scope is ChosenCreatureTypeResult.CONTROLLED_CREATURE_POWER_INDESTRUCTIBLE:
        return {
            "op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": predicate.to_dict(), "power": 1, "toughness": 0, "keywords": ["Indestructible"],
        }
    if scope is ChosenCreatureTypeResult.NONMATCHING_CREATURE_RETURN:
        from ..public_zone_moves import PublicZoneDestination, PublicZoneMoveSetSpec, PublicZoneOrigin

        move = PublicZoneMoveSetSpec(
            query=predicate, origin=PublicZoneOrigin.BATTLEFIELD, destination=PublicZoneDestination.OWNER_HAND,
        )
        return {"op": "move_public_zone_set", "source": stack_ref, "set": move.to_dict()}
    return {
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": predicate.to_dict(), "power": -3, "toughness": -3,
    }


def _complete_creature_type_result(continuation, response, query):
    effect = dict(continuation.effect)
    actor = effect.pop("_choice_actor", None)
    _require_resolving_type_chooser(continuation, query, actor)
    scope = _creature_type_result_scope(effect)
    subtype, chosen = _canonical_creature_type_selection(continuation, response, actor)
    if scope is ChosenCreatureTypeResult.TARGET_PLAYER_CREATURE_DRAW_AND_LOSS:
        from ..native_rules import native

        player = effect["target_player"]
        _require_creature_type_target(query, continuation.stack_ref, player)
        predicate = scope.battlefield_query(subtype, actor=player)
        results = native.native_target_player_chosen_type_results(query, predicate, player)
        return intent_completion(intent=chosen, prepend_effects=tuple(FrozenMap(row) for row in results))
    if scope is ChosenCreatureTypeResult.OTHER_CONTROLLED_PERMANENT_PROTECTION:
        from .chosen_type_protection import complete_chosen_type_protection

        return complete_chosen_type_protection(continuation, query, scope, subtype, chosen, actor)
    if scope is ChosenCreatureTypeResult.OWN_GRAVEYARD_CREATURE_RETURN:
        from .apnap_type_return import chosen_type_graveyard_return_intents

        intents = chosen_type_graveyard_return_intents(
            query, actor=actor, owners=(actor,), chosen_types={subtype},
            reason="Chosen creature type return",
        )
        return SemanticChoiceCompletion(intents=(chosen, *intents))
    if scope in {ChosenCreatureTypeResult.REVEAL_UNTIL_ENTRY, ChosenCreatureTypeResult.CONTROLLED_COUNT_REVEAL_ENTRY}:
        from ..rules.chosen_type_library_entry import chosen_type_library_entry_intents
        try:
            count = 1
            if scope is ChosenCreatureTypeResult.CONTROLLED_COUNT_REVEAL_ENTRY:
                predicate = scope.battlefield_query(subtype, actor=actor)
                count = count_objects(query.objects(zones=("battlefield",), controller=actor), predicate)
            intents = chosen_type_library_entry_intents(query, actor=actor, subtype=subtype,
                                                       stop_count=count,
                                                       stack_ref=continuation.stack_ref, reason="Chosen-type entry")
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return SemanticChoiceCompletion(intents=(chosen, *intents))
    result = _creature_type_result_effect(
        scope, subtype, actor=actor, query=query, stack_ref=continuation.stack_ref,
    )
    return intent_completion(intent=chosen, prepend_effects=(FrozenMap(result),) if result is not None else ())


def _temporary_type_selection(effect, actor):
    try:
        subject, excluded = decode_temporary_creature_type_choice(effect, resolved=True)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if isinstance(subject, ObjectQuerySpec) and subject.controller not in (None, actor):
        raise SemanticChoiceError("The creature set no longer belongs to the resolving controller")
    return subject, excluded


def _creature_type_recipient(query, ref):
    card = query.object(ref, zones=("battlefield",))
    if card is None or card.phased_out:
        return None
    return ContinuousObjectIdentity(card.object_id, card.logical_object_id)


def _prepare_temporary_creature_type(effect, context):
    subject, excluded = _temporary_type_selection(effect, context.actor)
    identity = _creature_type_recipient(context.query, subject) if isinstance(subject, str) else None
    if isinstance(subject, str) and identity is None:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="The original creature type recipient is unavailable",
        )
    return SemanticChoicePreparation(
        request=_canonical_creature_type_request(context.stack_ref, excluded=excluded),
        continuation_effect=FrozenMap({**effect, "_choice_actor": context.actor,
                                       "_recipient": identity.to_dict() if identity else None}),
    )


def _complete_temporary_creature_type(continuation, response, query):
    effect = dict(continuation.effect)
    if not {"_choice_actor", "_recipient"} <= set(effect):
        raise SemanticChoiceError("A temporary creature type choice lost its continuation facts")
    actor = effect.pop("_choice_actor")
    recipient = effect.pop("_recipient")
    _require_resolving_type_chooser(continuation, query, actor)
    subject, excluded = _temporary_type_selection(effect, actor)
    subtype, chosen = _canonical_creature_type_selection(continuation, response, actor, excluded=excluded)
    if isinstance(subject, str):
        try:
            original = ContinuousObjectIdentity.from_dict(recipient)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError("The original creature type recipient is malformed") from exc
        if _creature_type_recipient(query, subject) != original:
            return intent_completion(intent=chosen)
        selection = {"card": subject}
    else:
        if recipient is not None:
            raise SemanticChoiceError("A creature set cannot retain an individual recipient")
        selection = {"predicate": subject.to_dict()}
    result = {"op": CHARACTERISTIC_OPERATION, "schema_version": CHOSEN_SUBTYPE_SETTING_VERSION,
              "characteristics": {"subtype": subtype}, **selection}
    return intent_completion(intent=chosen, prepend_effects=(FrozenMap(result),))


@dataclass(frozen=True, slots=True)
class ChooseOptionHandler:
    operation: str = "choose_option"
    handler_id: str = "choice.scalar.option.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2d",)
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "options",
        "then_by_choice",
        "combat_keyword_share_version",
        "paid_attacker_counter_choice",
        "reselect_attack", "_reselection_identity", "_recipients",
        "chosen_opponent_hand_surplus_version",
        "_legal_values",
        "_choice_actor",
        "cast_trigger_life_payment",
        "original_stack",
        "player",
        "payer_order",
        "payer_index",
        "any_paid",
        EACH_GRAVEYARD_RETURN_FIELD,
        "_each_graveyard_rows",
        OPPONENT_GRAVEYARD_RETURN_FIELD,
        OPPONENT_GRAVEYARD_RETURN_SNAPSHOT,
        "cards",
        UNTAPPED_ENTRY_TAP_FIELD,
        "entrant",
        "creature_exchange_energy_version",
        "creature_exchange_energy_quote",
        "_energy_price",
        "source",
        "target",
        CHOSEN_CARD_TYPE_PROTECTION_FIELD,
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "options",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent",
        "semantic resolution continuation",
    )
    replay_fixture: str = "semantic-choice-scalar-option"
    test_modules: tuple[str, ...] = (
        "tests.test_semantic_choice_characterization",
    )

    @staticmethod
    def _options(effect: Mapping[str, Any]) -> tuple[dict[str, str], ...]:
        options = tuple(
            {
                "id": str(
                    option.get("id")
                    if isinstance(option, Mapping)
                    else option
                ),
                "label": str(
                    option.get("label")
                    if isinstance(option, Mapping)
                    else option
                ),
            }
            for option in effect.get("options") or ()
        )
        if not options or any(not option["id"] for option in options):
            raise SemanticChoiceError(
                "Semantic option choice requires nonempty options"
            )
        if len({option["id"] for option in options}) != len(options):
            raise SemanticChoiceError(
                "Semantic option identifiers must be unique"
            )
        return options

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        from ..rules.paid_attack_counter_results import CHOICE_FIELD, validate_paid_choice
        if CHOICE_FIELD in effect:
            if context.actor != context.stack_controller:
                raise SemanticChoiceError("Only the resolving attack controller can choose")
            if not validate_paid_choice(effect, context.query, actor=context.actor, stack_ref=context.stack_ref):
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason="The declared attacker is no longer present",
                )
        from ..rules.creature_exchange_payment import FIELD as CREATURE_EXCHANGE, QUOTE as CREATURE_EXCHANGE_QUOTE
        if CREATURE_EXCHANGE in effect or CREATURE_EXCHANGE_QUOTE in effect:
            from .creature_exchange_payment import prepare_creature_exchange, prepare_creature_exchange_payment
            prepare = prepare_creature_exchange if CREATURE_EXCHANGE in effect else prepare_creature_exchange_payment
            return prepare(effect, context)
        if uses_paired_token_creators(effect):
            from .paired_token_creators import prepare_paired_token_choice

            return prepare_paired_token_choice(effect, context)
        if HAND_OR_TOP_REVEAL in effect:
            from .hand_or_top_reveal import prepare_hand_or_top_reveal

            return prepare_hand_or_top_reveal(effect, context)
        if "cast_trigger_life_payment" in effect:
            from .cast_trigger_life_payment import prepare_cast_trigger_life_payment

            return prepare_cast_trigger_life_payment(effect, context)
        if is_each_graveyard_return(effect):
            from .graveyard_return import prepare_each_graveyard_return

            return prepare_each_graveyard_return(effect, context)
        if is_paired_graveyard_return(effect):
            from .graveyard_return import prepare_paired_graveyard_return

            return prepare_paired_graveyard_return(effect, context)
        if is_opponent_graveyard_return(effect):
            from .opponent_graveyard_trigger_return import prepare_opponent_graveyard_return

            return prepare_opponent_graveyard_return(effect, context)
        if is_committed_mill_hand_subset_choice(effect):
            from .milled_creature_land_to_hand import prepare_milled_hand_choice

            return prepare_milled_hand_choice(effect, context)
        if MILL_HAND_CHOICE_FIELD in effect:
            from .mill_paid_hand_return import prepare_mill_hand_choice

            return prepare_mill_hand_choice(effect, context)
        from ..rules.scoped_committed_mill import OWNED_LAND_CHOICE_FIELD, prepare_owned_land_mill_choice

        if OWNED_LAND_CHOICE_FIELD in effect:
            return prepare_owned_land_mill_choice(effect, context)
        if MILL_PERMANENT_CHOICE in effect:
            from .milled_permanent_battlefield import prepare_milled_permanent_battlefield

            return prepare_milled_permanent_battlefield(effect, context)
        if "venture" in effect or "take_initiative" in effect:
            from .venture import prepare_dungeon_choice

            return prepare_dungeon_choice(effect, context)
        if "reselect_attack" in effect:
            from .attack_reselection import prepare_reselection
            return prepare_reselection(effect, context)
        if "reselect_attack_batch" in effect:
            from .attack_reselection_batch import prepare_reselection_batch
            return prepare_reselection_batch(effect, context)
        if "attacking_card_entry" in effect:
            from .attacking_card_entry import prepare_attacking_card_entry_choice

            prepared = prepare_attacking_card_entry_choice(effect, context)
            if isinstance(prepared, SemanticChoicePreparation):
                return prepared
            effect = prepared
        prompt = str(effect.get("prompt") or "Choose one option.")
        if UNTAPPED_ENTRY_TAP_FIELD in effect:
            entrant = available_untapped_entrant(effect, context.query)
            if entrant is None:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason="The entered permanent cannot be tapped",
                    prepend_effects=effect["then_by_choice"]["decline"],
                )
            prompt = f"Tap the entered permanent ({entrant.ref})?"
        if DRAW_STEP_SETTLEMENT_VERSION_FIELD in effect:
            try:
                allowed = draw_step_settlement_can_draw(
                    effect, actor=context.actor, controller=context.stack_controller, query=context.query,
                )
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if not allowed:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason="the prospective drawer cannot legally draw two cards",
                )
        options = self._options(effect)
        legal_values = tuple(option["id"] for option in options)
        return requested_preparation(
            prompt=prompt,
            choice=ScalarChoice(
                field_name="choice",
                legal_values=legal_values,
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "options": options,
                }
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(_effect_with_context(effect, context)),
                    "_legal_values": legal_values,
                    "_stack_label": context.stack_label,
                }
            ),
        )

    @staticmethod
    def _dispatch_complete_handler(
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion | None:
        from ..rules.creature_exchange_payment import QUOTE as CREATURE_EXCHANGE_QUOTE
        if "reselect_attack" in continuation.effect:
            from .attack_reselection import complete_reselection
            return complete_reselection(continuation, response, query)
        if "reselect_attack_batch" in continuation.effect:
            from .attack_reselection_batch import complete_reselection_batch
            return complete_reselection_batch(continuation, response, query)
        if CREATURE_EXCHANGE_QUOTE in continuation.effect:
            from .creature_exchange_payment import complete_creature_exchange_payment

            return complete_creature_exchange_payment(continuation, response, query)
        if uses_paired_token_creators(continuation.effect):
            from .paired_token_creators import complete_paired_token_choice

            return complete_paired_token_choice(continuation, response, query)
        if HAND_OR_TOP_REVEAL in continuation.effect:
            from .hand_or_top_reveal import complete_hand_or_top_reveal

            return complete_hand_or_top_reveal(continuation, response, query)
        if "cast_trigger_life_payment" in continuation.effect:
            from .cast_trigger_life_payment import complete_cast_trigger_life_payment

            return complete_cast_trigger_life_payment(continuation, response, query)
        if is_each_graveyard_return(continuation.effect):
            from .graveyard_return import complete_each_graveyard_return

            return complete_each_graveyard_return(continuation, response, query)
        if is_paired_graveyard_return(continuation.effect):
            from .graveyard_return import complete_paired_graveyard_return

            return complete_paired_graveyard_return(continuation, response, query)
        if is_opponent_graveyard_return(continuation.effect):
            from .opponent_graveyard_trigger_return import complete_opponent_graveyard_return

            return complete_opponent_graveyard_return(continuation, response, query)
        if is_committed_mill_hand_subset_choice(continuation.effect):
            from .milled_creature_land_to_hand import complete_milled_hand_choice

            return complete_milled_hand_choice(continuation, response, query)
        if MILL_HAND_CHOICE_FIELD in continuation.effect:
            from .mill_paid_hand_return import complete_mill_hand_choice

            return complete_mill_hand_choice(continuation, response, query)
        from ..rules.scoped_committed_mill import OWNED_LAND_CHOICE_FIELD, complete_owned_land_mill_choice

        if OWNED_LAND_CHOICE_FIELD in continuation.effect:
            return complete_owned_land_mill_choice(continuation, response, query)
        if MILL_PERMANENT_CHOICE in continuation.effect:
            from .milled_permanent_battlefield import complete_milled_permanent_battlefield

            return complete_milled_permanent_battlefield(continuation, response, query)
        if "venture" in continuation.effect:
            from .venture import complete_venture_choice

            return complete_venture_choice(continuation, response, query)
        return None

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        from ..rules.paid_attack_counter_results import CHOICE_FIELD, validate_paid_choice
        if CHOICE_FIELD in continuation.effect:
            validate_paid_choice(continuation.effect, query, actor=continuation.semantic_frame.controller,
                                 stack_ref=continuation.stack_ref, response=response)
        from ..rules.combat_keyword_share import VERSION as SHARE_VERSION, validate_combat_keyword_choice
        if SHARE_VERSION in continuation.effect:
            validate_combat_keyword_choice(continuation, response, query)
        dispatched = self._dispatch_complete_handler(continuation, response, query)
        if dispatched is not None:
            return dispatched
        if is_targeted_color_choice(continuation.effect):
            if "choice_schema" in response and (
                not isinstance(response["choice_schema"], Mapping)
                or FrozenMap(response["choice_schema"]) != FrozenMap(ScalarChoice("choice", ALL_COLORS).choice_schema())
            ):
                raise SemanticChoiceError("The color choice schema changed")
            stack = query.stack_object(continuation.stack_ref)
            if stack is None or stack.controller != continuation.semantic_frame.controller:
                raise SemanticChoiceError("The resolving color choice lost its controller")
            try:
                choice = targeted_color_response(
                    thaw_value(continuation.effect), response,
                    controller=stack.controller, targets=stack.targets,
                )
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
        else:
            choice = str(response.get("choice") or response.get("option") or "")
        legal_values = {
            str(value)
            for value in continuation.effect.get("_legal_values", ())
        }
        if choice not in legal_values:
            raise SemanticChoiceError(
                "Choose one of the authoritative option values"
            )
        from ..rules.chosen_opponent_hand_surplus import uses_instruction as uses_chosen_opponent_hand_surplus

        if uses_chosen_opponent_hand_surplus(continuation.effect) and choice not in query.active_seats:
            raise SemanticChoiceError("Choose an active opponent")
        by_choice = continuation.effect.get("then_by_choice", FrozenMap())
        selected_effects = by_choice.get(choice, ())
        if not isinstance(selected_effects, tuple) or any(
            not isinstance(value, Mapping) for value in selected_effects
        ):
            raise SemanticChoiceError(
                "Chosen option effects must be a list of mappings"
            )
        actor = str(continuation.effect["_choice_actor"])
        tap_intents = ()
        if UNTAPPED_ENTRY_TAP_FIELD in continuation.effect and choice == "tap":
            entrant = available_untapped_entrant(continuation.effect, query)
            if entrant is None:
                raise SemanticChoiceError("The original entered permanent cannot be tapped")
            tap_intents = (SetPermanentTappedIntent(
                object_ref=entrant.ref, actor=actor, tapped=True, reason=continuation.effect["_stack_label"],
                logical_object_id=entrant.logical_object_id,
            ),)

        from ..rules.temporary_target_interactions import (
            CHOSEN_COLOR_TARGET_GRANT_FIELD, chosen_color_target_grant_effect,
        )

        if CHOSEN_COLOR_TARGET_GRANT_FIELD in continuation.effect:
            stack = query.stack_object(continuation.stack_ref)
            if (stack is None or stack.controller != actor or actor != continuation.semantic_frame.controller
                    or len(stack.targets) != 1 or type(stack.targets[0]) is not str):
                raise SemanticChoiceError("The color choice lost its original creature target")
            target, = stack.targets
            expected = FrozenMap(chosen_color_target_grant_effect(player=actor, card=target))
            actual = FrozenMap({key: value for key, value in continuation.effect.items()
                                if key not in {"_choice_actor", "_source_ref", "_legal_values", "_stack_label"}})
            if actual != expected or legal_values != set(expected["then_by_choice"]):
                raise SemanticChoiceError("The color choice lost its bound five-color grant")
            snapshot = stack.target_snapshots.get(target)
            if (not isinstance(snapshot, Mapping) or type(snapshot.get("object_id")) is not str
                    or type(snapshot.get("zone_change_counter")) is not int):
                raise SemanticChoiceError("The color choice requires its announced incarnation snapshot")
            row = query.object(target, zones=("battlefield",))
            identity = f"{snapshot['object_id']}@{snapshot['zone_change_counter']}"
            if row is None or row.phased_out or row.logical_object_id != identity:
                selected_effects = ()

        if CHOSEN_CARD_TYPE_PROTECTION_FIELD in continuation.effect or LAND_COUNT_SIGN_FIELD in continuation.effect:
            resolve_target = (chosen_card_type_protection_target_result
                              if CHOSEN_CARD_TYPE_PROTECTION_FIELD in continuation.effect
                              else land_count_signed_target_result)
            value = {key: item for key, item in continuation.effect.items()
                     if key not in {"_choice_actor", "_source_ref", "_legal_values", "_stack_label"}}
            try:
                selected_effects = resolve_target(
                    value, stack=query.stack_object(continuation.stack_ref), actor=actor,
                    controller=continuation.semantic_frame.controller, choices=legal_values,
                    selected=choice, query=query,
                )
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
        if TYPE_DESTRUCTION_FIELD in continuation.effect:
            if (actor != continuation.semantic_frame.controller or actor not in query.active_seats
                    or legal_values != set(TYPE_DESTRUCTION_TYPES)):
                raise SemanticChoiceError("The resolving controller must choose artifact or enchantment")
            selected_effects = (permanent_type_destruction_result(choice),)
        if DRAW_STEP_SETTLEMENT_VERSION_FIELD in continuation.effect:
            offer = {key: value for key, value in continuation.effect.items()
                     if key not in {"_choice_actor", "_source_ref", "_legal_values", "_stack_label"}}
            try:
                allowed = draw_step_settlement_can_draw(
                    offer, actor=actor, controller=continuation.semantic_frame.controller, query=query,
                )
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if choice == "draw" and not allowed:
                raise SemanticChoiceError("The prospective drawer can no longer legally draw two cards")
        return self._complete_collective_damage_option(actor, choice, continuation, query, selected_effects, tap_intents)


    def _complete_collective_damage_option(self, actor, choice, continuation, query, selected_effects, tap_intents):
        from ..rules.collective_source_damage import COLLECTIVE_SOURCE_DAMAGE_FIELD, collective_damage_option_followup
        if COLLECTIVE_SOURCE_DAMAGE_FIELD in continuation.effect:
            selected_effects = collective_damage_option_followup(
                continuation.effect, choice=choice, actor=actor,
                controller=continuation.semantic_frame.controller, active_seats=query.active_seats,
            )
        return SemanticChoiceCompletion(
            intents=(
                RecordChoiceIntent(
                    actor=actor,
                    event_code="semantic.option.chosen",
                    message=(
                        f"{actor} chose {choice} for "
                        f"{continuation.effect['_stack_label']}."
                    ),
                    details=FrozenMap(
                        {
                            "stack": continuation.stack_ref,
                            "choice": choice,
                        }
                    ),
                ),
                *tap_intents,
            ),
            prepend_effects=tuple(FrozenMap(value) for value in selected_effects),
        )


SCALAR_CHOICE_HANDLERS = (
    ChooseManaHandler(),
    ChooseCardNameHandler(),
    ChooseCreatureTypeHandler(),
    ChooseOptionHandler(),
)
