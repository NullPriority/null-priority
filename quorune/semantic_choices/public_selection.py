from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..counter_placement_targets import (
    CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD, CONTROLLED_CREATURE_COUNTER_SNAPSHOTS,
    CONTROLLED_CREATURE_SHIELD_COUNTER_CHOICE_VERSION, CONTROLLED_CREATURE_TWO_COUNTERS_CHOICE_VERSION,
    CONTROLLED_CREATURE_VIGILANCE_COUNTER_CHOICE_VERSION,
    OPTIONAL_TWO_COUNTERS_VERSION,
    OPPONENT_CREATURE_COUNTER_CHOICE_VERSION,
    controlled_creature_counter_choice_dependencies,
)
from ..linked_exile_return_model import is_selected_conditional_exile
from ..rules.linked_exile_copy import (
    ANNOUNCED_LINKED_COPY_AMOUNT, ANNOUNCED_LINKED_COPY_CANDIDATES, LINKED_EXILE_COPY_VERSION,
    announced_linked_copy_choice_snapshot, announced_linked_copy_commit, uses_announced_linked_exile_copy,
)
from ..rules.chosen_creature_departure import CHOSEN_CREATURE_CANDIDATES, LINKED_CREATURE_FIELD
from ..rules.linked_loyalty_exile_model import LINKED_LOYALTY_EXILE_FIELD
from .linked_loyalty_exile import (
    LINKED_LOYALTY_CHOICE_OFFERED, complete_linked_loyalty_exile, prepare_linked_loyalty_exile,
)
from ..rules.linked_creature_settlement import FIELD as LINKED_CREATURE_SETTLEMENT, CHOICE_OFFERED as LINKED_CREATURE_OFFERED
from ..rules.linked_death_upkeep import FIELD as LINKED_DEATH_UPKEEP, OFFERED as LINKED_DEATH_UPKEEP_OFFERED
from ..rules.nonland_discard_cast import (
    NONLAND_DISCARD_CAST_FIELD,
    NONLAND_DISCARD_OFFERED_FIELD,
)
from ..rules.controlled_return import CONTROLLED_RETURN_FIELD
from ..rules.controller_damage_redirection import (
    CHOICE_FIELD as DAMAGE_REDIRECTION_CHOICE, CHOSEN as DAMAGE_REDIRECTION_CHOSEN,
    DESTINATION_TYPES as DAMAGE_REDIRECTION_TYPES, redirection_instruction, redirection_payload_dependencies,
)
from ..rules.commander_return_choice import COMMANDER_RETURN_FIELD
from ..rules.token_creation_reflexive import EMPOWER_JACE_FIELD, EMPOWER_JACE_CANDIDATES_FIELD
from .token_creation_intents import complete_empower_jace, prepare_empower_jace
from ..rules.loyalty_spell_results import LOYALTY_IMPULSE_CHOICE_FIELD, LOYALTY_IMPULSE_CANDIDATES_FIELD
from .chosen_counter_removal import complete_loyalty_impulse_choice, prepare_loyalty_impulse_choice
from ..rules.saga_lore_reward import FIELD as SAGA_LORE_REWARD_FIELD, OFFERED as SAGA_LORE_REWARD_OFFERED
from ..rules.owned_commander_amount import OWNED_COMMANDER_AMOUNT_FIELD
from .owned_commander_amount import (
    CANDIDATES_FIELD as COMMANDER_AMOUNT_CANDIDATES, complete_owned_commander_amount, prepare_owned_commander_amount,
)
from ..rules.void_counter_play import CHOICE_FIELD
from ..rules.milled_permanent_recovery import CHOICE_FIELD as MILLED_PERMANENT_CHOICE_FIELD
from .void_counter_play import CANDIDATES_FIELD, complete_void_counter_play, prepare_void_counter_play
from ..rules.silver_exile_loyalty import (
    ARTIFACT_EXILE_RETURN_CANDIDATES, ARTIFACT_EXILE_RETURN_FIELD,
    SILVER_EXILE_RETURN_CANDIDATES, SILVER_EXILE_RETURN_FIELD,
)
from .silver_exile_return import complete_silver_exile_return, prepare_silver_exile_return
from ..rules.distinct_sacrifices import DISTINCT_SACRIFICE_FIELD
from ..rules.opponent_greatest_power_destruction import GREATEST_POWER_DESTRUCTION_FIELD
from ..rules.opponent_greatest_power_exile import GREATEST_POWER_EXILE_FIELD
from .opponent_greatest_power_exile import (
    GREATEST_POWER_EXILE_CHOICES, complete_greatest_power_exile, prepare_greatest_power_exile,
)
from .opponent_greatest_power_destruction import (
    GREATEST_POWER_DESTRUCTION_OFFER, GREATEST_POWER_DESTRUCTION_SELECTIONS,
)
from ..drawing.captured_hand import CAPTURED_DRAW_CAST_FIELD
from ..bounded_hand_cast_model import BOUNDED_HAND_CAST_FIELD
from ..rules.ripple import RIPPLE_FIELD, uses_revealed_library_cast
from ..rules.revealed_library_cast import MANA_VALUE_CAST_FIELD
from ..rules.targeted_discard_spell_copy import COPY_OFFER_FIELD
from ..rules.targeted_return_spell_copy import LAND_PAYMENT_FIELD
from .targeted_discard_spell_copy import complete_targeted_discard_copy, prepare_targeted_discard_copy
from ..rules.permanent_resolution_choices import (
    COUNTER_KEYWORDS_VERSION, controlled_counter_keywords_results,
    CONTROLLED_CREATURE_PROTECTION_FIELD, controlled_creature_protection_dependencies,
    controlled_creature_protection_result,
    SPARE_PERMANENT_FIELD, spare_destruction_scope,
)
from ..semantic_runtime.intents import (
    CreateTokenIntent,
    DestroyPermanentSetIntent,
    LifeChangeIntent,
    MoveObjectsSimultaneouslyIntent,
    PayManaCostIntent,
    PlaceCountersIntent,
    ProliferateIntent,
    ProliferateSubject,
    RecordChoiceIntent,
)
from ..zone_trigger_events import ZoneTransitionKind
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    ObjectChoice,
    ReferenceSetChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _controlled_creature_choice_snapshot(effect, rows, *, resolved_player=None):
    protection = CONTROLLED_CREATURE_PROTECTION_FIELD in effect
    if not protection and CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD not in effect:
        return {}
    try:
        if protection:
            controlled_creature_protection_dependencies(effect)
        else:
            controlled_creature_counter_choice_dependencies(effect, resolved_player=resolved_player)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return {CONTROLLED_CREATURE_COUNTER_SNAPSHOTS: {
        row.ref: row.logical_object_id for row in rows
    }}


def _validate_opponent_counter_actor(query, stack_ref, player):
    stack = query.stack_object(stack_ref)
    if (stack is None or type(player) is not str or player not in query.active_seats
            or player == stack.controller or tuple(stack.targets) != (player,)):
        raise SemanticChoiceError("The counter recipient choice belongs to the announced opponent")


def _check_controlled_creature_choice(effect, rows, actor):
    if (CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD not in effect
            and CONTROLLED_CREATURE_PROTECTION_FIELD not in effect):
        return
    snapshots = effect.get(CONTROLLED_CREATURE_COUNTER_SNAPSHOTS)
    if (not rows and effect.get(CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD) == OPTIONAL_TWO_COUNTERS_VERSION
            and isinstance(snapshots, Mapping)):
        return
    if len(rows) != 1 or not isinstance(snapshots, Mapping):
        raise SemanticChoiceError("The selected creature's original incarnation is unavailable")
    row = rows[0]
    if (row is None or row.zone != "battlefield" or row.phased_out or row.controller != actor
            or "creature" not in row.types or not row.logical_object_id
            or row.logical_object_id != snapshots.get(row.ref)):
        raise SemanticChoiceError("The selected creature is no longer controlled and present")


def _public_choice_candidates(effect, query):
    refs = query.choice_candidate_refs()
    followups = effect.get("then") or ()
    if not any(isinstance(result, Mapping) and result.get("op") == "sacrifice_selected" for result in followups):
        return refs
    return tuple(ref for ref in refs if (row := query.object(ref)) is not None and not row.sacrifice_prohibited)


def _check_opponent_counter_completion(effect, continuation, query, actor, selected):
    if effect.get(CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD) == OPPONENT_CREATURE_COUNTER_CHOICE_VERSION:
        _validate_opponent_counter_actor(query, continuation.stack_ref, actor)
        fields = {"_choice_actor", "_legal_refs", "_minimum", "_maximum", "_stack_label",
                  CONTROLLED_CREATURE_COUNTER_SNAPSHOTS}
        try:
            controlled_creature_counter_choice_dependencies(
                FrozenMap({key: val for key, val in effect.items() if key not in fields}),
                resolved_player=actor,
            )
        except (ValueError, TypeError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if not query.counter_placement_allowed(selected[0], "deathtouch", 1):
            raise SemanticChoiceError("The selected creature can no longer receive its counter")


@dataclass(frozen=True, slots=True)
class PublicObjectChoiceHandler:
    operation: str = "choose_objects"
    handler_id: str = "choice.public.objects-then.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2d",)
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        LINKED_CREATURE_FIELD, CHOSEN_CREATURE_CANDIDATES,
        "selector",
        "minimum",
        "maximum",
        "prompt",
        "then",
        "_choice_actor",
        "_legal_refs",
        "_minimum",
        "_maximum",
        "_stack_label",
        CONTROLLED_RETURN_FIELD, LOYALTY_IMPULSE_CHOICE_FIELD, LOYALTY_IMPULSE_CANDIDATES_FIELD,
        SAGA_LORE_REWARD_FIELD, SAGA_LORE_REWARD_OFFERED,
        EMPOWER_JACE_FIELD, EMPOWER_JACE_CANDIDATES_FIELD,
        DAMAGE_REDIRECTION_CHOICE,
        "_damage_redirection_incarnations",
        COMMANDER_RETURN_FIELD, CHOICE_FIELD, CANDIDATES_FIELD, "source",
        SILVER_EXILE_RETURN_FIELD, SILVER_EXILE_RETURN_CANDIDATES,
        ARTIFACT_EXILE_RETURN_FIELD, ARTIFACT_EXILE_RETURN_CANDIDATES,
        OWNED_COMMANDER_AMOUNT_FIELD, COMMANDER_AMOUNT_CANDIDATES,
        MILLED_PERMANENT_CHOICE_FIELD,
        CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD,
        CONTROLLED_CREATURE_PROTECTION_FIELD,
        SPARE_PERMANENT_FIELD, "_spare_offered_incarnations",
        LINKED_EXILE_COPY_VERSION, "ability_pair", ANNOUNCED_LINKED_COPY_AMOUNT, ANNOUNCED_LINKED_COPY_CANDIDATES,
        CONTROLLED_CREATURE_COUNTER_SNAPSHOTS,
        GREATEST_POWER_DESTRUCTION_FIELD,
        GREATEST_POWER_DESTRUCTION_OFFER,
        GREATEST_POWER_DESTRUCTION_SELECTIONS,
        GREATEST_POWER_EXILE_FIELD,
        GREATEST_POWER_EXILE_CHOICES,
        BOUNDED_HAND_CAST_FIELD,
        RIPPLE_FIELD,
        MANA_VALUE_CAST_FIELD,
        "cast_snapshot",
        "ripple_state",
        COPY_OFFER_FIELD,
        "demonstrate",
        "demonstrate_state",
        "gravestorm",
        "_gravestorm_copies",
        "counter_kinds_cast_copy",
        "_counter_kinds_cast_copy_count",
        "free_hand_spell_attack",
        "copy_source",
        "player",
        "creature_damage_table_spare_choice",
        "_options_fingerprint",
        "_return_candidates",
        LINKED_LOYALTY_EXILE_FIELD,
        LINKED_LOYALTY_CHOICE_OFFERED, LINKED_CREATURE_SETTLEMENT, LINKED_CREATURE_OFFERED,
        LINKED_DEATH_UPKEEP, LINKED_DEATH_UPKEEP_OFFERED, "binding_id",
        NONLAND_DISCARD_CAST_FIELD, NONLAND_DISCARD_OFFERED_FIELD,
        "meld_pair",
        "meld_choice_candidates",
        "schema_version",
    )
    private_data: tuple[str, ...] = ("actor hand casting options",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "objects",
        "legal_actions.choice_schema.legal_refs",
        "cast_options",
        "legal_actions.choice_schema.legal_values",
        "legal_actions.choice_schema.cast_options",
        "legal_actions.choice_schema.cast_options_when",
    )
    mutation_path: tuple[str, ...] = (
        "MoveObjectsSimultaneouslyIntent",
        "PlaceCountersIntent",
        "LifeChangeIntent",
    )
    replay_fixture: str = "semantic-choice-public-objects"
    test_modules: tuple[str, ...] = ("tests.test_interactions_v070",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        special = _prepare_special_public_choice(effect, context)
        if special is not None:
            return special
        refs, redirection_incarnations, resolved_player = _eligible_public_choice_refs(effect, context)
        if not refs:
            _controlled_creature_choice_snapshot(effect, (), resolved_player=resolved_player)
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="no eligible public objects",
            )
        selector = dict(effect.get("selector") or {})
        minimum = min(
            int(selector.get("min", effect.get("minimum", 1))),
            len(refs),
        )
        maximum = min(
            int(
                selector.get(
                    "max",
                    effect.get("maximum", minimum),
                )
            ),
            len(refs),
        )
        if minimum > maximum:
            raise SemanticChoiceError("Object selection bounds are invalid")
        rows = tuple(
            row
            for ref in refs
            for row in [context.query.object(ref)]
            if row is not None
        )
        zones = tuple(dict.fromkeys(row.zone for row in rows))
        return requested_preparation(
            prompt=str(
                effect.get("prompt")
                or "Choose the required public object(s)."
            ),
            choice=ObjectChoice(
                field_name="objects",
                legal_refs=refs,
                zones=zones or ("battlefield",),
                minimum=minimum,
                maximum=maximum,
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "objects": [
                        {"id": row.ref, "name": row.printed_name}
                        for row in rows
                    ],
                }
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    **_controlled_creature_choice_snapshot(effect, rows, resolved_player=resolved_player),
                    "_choice_actor": context.actor,
                    "_legal_refs": refs,
                    "_minimum": minimum,
                    "_maximum": maximum,
                    "_stack_label": context.stack_label,
                    **({"_damage_redirection_incarnations": redirection_incarnations}
                       if redirection_incarnations is not None else {}),
                }
            ),
        )

    def complete(
        self, continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any], query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        if LINKED_CREATURE_FIELD in effect:
            from .chosen_creature_departure import complete_chosen_creature_departure

            return complete_chosen_creature_departure(continuation, response, query)
        from ..meld_model import uses_meld_pair

        if uses_meld_pair(effect):
            from .meld_partner import complete_meld_partner

            return complete_meld_partner(continuation, response, query)
        if "linked_exile_reanimate_choice" in effect:
            from .linked_exile_counter_reanimate import complete_linked_exile_reanimate

            return complete_linked_exile_reanimate(continuation, response, query)
        if "_committed_token_sweep" in effect:
            from .token_sweep import complete_token_sweep

            return complete_token_sweep(continuation, response, query)
        if "linked_landfall_settlement" in effect:
            from .linked_landfall_settlement import complete_linked_settlement_order
            return complete_linked_settlement_order(continuation,response,query)
        if any(field in effect for field in (
            LINKED_LOYALTY_EXILE_FIELD, LINKED_CREATURE_SETTLEMENT, LINKED_DEATH_UPKEEP,
            NONLAND_DISCARD_CAST_FIELD,
        )):
            return complete_linked_loyalty_exile(continuation, response, query)
        if is_selected_conditional_exile(effect):
            from ..conditional_exile_return import complete_selected_conditional_exile

            return complete_selected_conditional_exile(continuation, response, query)
        if "gravestorm" in effect or "prior_qualified_cast_copy" in effect or "counter_kinds_cast_copy" in effect:
            raise SemanticChoiceError("Cast-occurrence copies delegate choices to their canonical copy instructions")
        if COPY_OFFER_FIELD in effect or LAND_PAYMENT_FIELD in effect:
            return complete_targeted_discard_copy(continuation, response, query)
        if 'demonstrate' in effect:
            from .demonstrate import complete_demonstrate
            return complete_demonstrate(continuation,response,query)
        if uses_revealed_library_cast(effect):
            from .ripple import complete_ripple
            return complete_ripple(continuation,response,query)
        if BOUNDED_HAND_CAST_FIELD in effect:
            from .bounded_hand_cast import complete_bounded_hand_cast
            return complete_bounded_hand_cast(continuation, response, query)
        if CAPTURED_DRAW_CAST_FIELD in effect:
            from .captured_draw_cast import complete_captured_draw_cast
            return complete_captured_draw_cast(continuation, response, query)
        if GREATEST_POWER_EXILE_FIELD in effect:
            return complete_greatest_power_exile(continuation, response, query)
        if GREATEST_POWER_DESTRUCTION_FIELD in effect:
            from .opponent_greatest_power_destruction import complete_greatest_power_destruction
            return complete_greatest_power_destruction(continuation, response, query)
        if DISTINCT_SACRIFICE_FIELD in effect:
            from .distinct_sacrifices import complete_distinct_sacrifices
            return complete_distinct_sacrifices(continuation, response, query)
        if SAGA_LORE_REWARD_FIELD in effect:
            from .saga_lore_reward import complete_saga_lore_reward

            return complete_saga_lore_reward(continuation, response, query)
        if LOYALTY_IMPULSE_CHOICE_FIELD in effect:
            return complete_loyalty_impulse_choice(continuation, response, query)
        if EMPOWER_JACE_FIELD in effect:
            return complete_empower_jace(continuation, response, query)
        if SILVER_EXILE_RETURN_FIELD in effect or ARTIFACT_EXILE_RETURN_FIELD in effect:
            return complete_silver_exile_return(continuation, response, query)
        if CHOICE_FIELD in effect:
            return complete_void_counter_play(continuation, response, query)
        if COMMANDER_RETURN_FIELD in effect:
            from .commander_return import complete_commander_return

            return complete_commander_return(continuation, response, query)
        if OWNED_COMMANDER_AMOUNT_FIELD in effect:
            return complete_owned_commander_amount(continuation, response, query)
        if CONTROLLED_RETURN_FIELD in effect:
            from .controlled_return import complete_controlled_return
            return complete_controlled_return(continuation, response, query)
        from ..rules.bounce_power_counters import FIELD as BOUNCE_POWER_COUNTERS_FIELD
        if BOUNCE_POWER_COUNTERS_FIELD in effect:
            from ..rules.bounce_power_counters import complete_bounce_power_counters
            return complete_bounce_power_counters(continuation, response, query)
        from ..rules.exile_donate_source import FIELD as EXILE_DONATE_SOURCE_FIELD
        if EXILE_DONATE_SOURCE_FIELD in effect:
            from ..rules.exile_donate_source import complete_exile_donate_source
            return complete_exile_donate_source(continuation, response, query)
        from ..rules.free_hand_spell_attack import FIELD as FREE_HAND_SPELL_ATTACK_FIELD
        if FREE_HAND_SPELL_ATTACK_FIELD in effect:
            from ..rules.free_hand_spell_attack import complete_free_hand_spell_attack
            return complete_free_hand_spell_attack(continuation, response, query)
        if SPARE_PERMANENT_FIELD in effect:
            return _complete_spared_permanent(continuation, response, query)
        if uses_announced_linked_exile_copy(effect):
            return _complete_announced_linked_copy(continuation, response, query)
        return _complete_selected_public_objects(query, continuation, response, effect)


def _prepare_special_public_choice(
    effect: Mapping[str, Any],
    context: SemanticChoiceContext,
) -> SemanticChoicePreparation | None:
    """Dispatch specialized public-object choice workflows before generic selection."""
    from ..meld_model import uses_meld_pair

    if LINKED_CREATURE_FIELD in effect:
        from .chosen_creature_departure import prepare_chosen_creature_departure

        return prepare_chosen_creature_departure(effect, context)
    if uses_meld_pair(effect):
        from .meld_partner import prepare_meld_partner

        return prepare_meld_partner(effect, context)
    if "linked_exile_reanimate_choice" in effect:
        from .linked_exile_counter_reanimate import prepare_linked_exile_reanimate

        return prepare_linked_exile_reanimate(effect, context)
    if "_committed_token_sweep" in effect:
        from .token_sweep import prepare_token_sweep

        return prepare_token_sweep(effect, context)
    if "linked_landfall_settlement" in effect:
        from .linked_landfall_settlement import prepare_linked_settlement

        return prepare_linked_settlement(effect, context)
    if any(
        field in effect
        for field in (
            LINKED_LOYALTY_EXILE_FIELD,
            LINKED_CREATURE_SETTLEMENT,
            LINKED_DEATH_UPKEEP,
            NONLAND_DISCARD_CAST_FIELD,
        )
    ):
        return prepare_linked_loyalty_exile(effect, context)
    if is_selected_conditional_exile(effect):
        from ..conditional_exile_return import prepare_selected_conditional_exile

        return prepare_selected_conditional_exile(effect, context)
    if "gravestorm" in effect or "prior_qualified_cast_copy" in effect:
        from .gravestorm import prepare_gravestorm, prepare_prior_cast_copy

        prepare = prepare_gravestorm if "gravestorm" in effect else prepare_prior_cast_copy
        return prepare(effect, context)
    if "counter_kinds_cast_copy" in effect:
        from .gravestorm import prepare_counter_kinds_cast_copy

        return prepare_counter_kinds_cast_copy(effect, context)
    if COPY_OFFER_FIELD in effect or LAND_PAYMENT_FIELD in effect:
        return prepare_targeted_discard_copy(effect, context)
    if "demonstrate" in effect:
        from .demonstrate import prepare_demonstrate

        return prepare_demonstrate(effect, context)
    if uses_revealed_library_cast(effect):
        from .ripple import prepare_ripple

        return prepare_ripple(effect, context)
    if BOUNDED_HAND_CAST_FIELD in effect:
        from .bounded_hand_cast import prepare_bounded_hand_cast

        return prepare_bounded_hand_cast(effect, context)
    if CAPTURED_DRAW_CAST_FIELD in effect:
        from .captured_draw_cast import prepare_captured_draw_cast

        return prepare_captured_draw_cast(effect, context)
    if GREATEST_POWER_EXILE_FIELD in effect:
        return prepare_greatest_power_exile(effect, context)
    if GREATEST_POWER_DESTRUCTION_FIELD in effect:
        from .opponent_greatest_power_destruction import prepare_greatest_power_destruction

        return prepare_greatest_power_destruction(effect, context)
    if DISTINCT_SACRIFICE_FIELD in effect:
        from .distinct_sacrifices import prepare_distinct_sacrifices

        return prepare_distinct_sacrifices(effect, context)
    if SAGA_LORE_REWARD_FIELD in effect:
        from .saga_lore_reward import prepare_saga_lore_reward

        return prepare_saga_lore_reward(effect, context)
    if LOYALTY_IMPULSE_CHOICE_FIELD in effect:
        return prepare_loyalty_impulse_choice(effect, context)
    if EMPOWER_JACE_FIELD in effect:
        return prepare_empower_jace(effect, context)
    if SILVER_EXILE_RETURN_FIELD in effect or ARTIFACT_EXILE_RETURN_FIELD in effect:
        return prepare_silver_exile_return(effect, context)
    if CHOICE_FIELD in effect:
        return prepare_void_counter_play(effect, context)
    if COMMANDER_RETURN_FIELD in effect:
        from .commander_return import prepare_commander_return

        return prepare_commander_return(effect, context)
    if OWNED_COMMANDER_AMOUNT_FIELD in effect:
        return prepare_owned_commander_amount(effect, context)
    if CONTROLLED_RETURN_FIELD in effect:
        from .controlled_return import prepare_controlled_return

        return prepare_controlled_return(effect, context)
    from ..rules.bounce_power_counters import FIELD as BOUNCE_POWER_COUNTERS_FIELD

    if BOUNCE_POWER_COUNTERS_FIELD in effect:
        from ..rules.bounce_power_counters import prepare_bounce_power_counters

        return prepare_bounce_power_counters(effect, context)
    from ..rules.exile_donate_source import FIELD as EXILE_DONATE_SOURCE_FIELD

    if EXILE_DONATE_SOURCE_FIELD in effect:
        from ..rules.exile_donate_source import prepare_exile_donate_source

        return prepare_exile_donate_source(effect, context)
    from ..rules.free_hand_spell_attack import FIELD as FREE_HAND_SPELL_ATTACK_FIELD

    if FREE_HAND_SPELL_ATTACK_FIELD in effect:
        from ..rules.free_hand_spell_attack import prepare_free_hand_spell_attack

        return prepare_free_hand_spell_attack(effect, context)
    if SPARE_PERMANENT_FIELD in effect:
        return _prepare_spared_permanent(effect, context)
    if uses_announced_linked_exile_copy(effect):
        return _prepare_announced_linked_copy(effect, context)
    return None


def _eligible_public_choice_refs(effect, context):
    """Apply the recipient scope and retain the corresponding resolution facts."""
    refs = _public_choice_candidates(effect, context.query)
    redirection_incarnations = _damage_redirection_incarnations(effect, refs, context)
    if redirection_incarnations is not None:
        refs = tuple(redirection_incarnations)
    opponent = effect.get(CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD) == OPPONENT_CREATURE_COUNTER_CHOICE_VERSION
    if opponent:
        _validate_opponent_counter_actor(context.query, context.stack_ref, effect.get("player"))
        if effect.get("player") != context.actor:
            raise SemanticChoiceError("The opponent counter choice actor changed")
        refs = tuple(ref for ref in refs if context.query.counter_placement_allowed(ref, "deathtouch", 1))
    fixed_counter = _controlled_creature_fixed_counter(effect.get(CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD))
    if fixed_counter is not None:
        refs = tuple(ref for ref in refs if context.query.counter_placement_allowed(ref, *fixed_counter))
    resolved_player = context.actor if opponent else None
    return refs, redirection_incarnations, resolved_player


def _announced_linked_copy_rows(effect, query):
    try:
        amount, eligible = announced_linked_copy_choice_snapshot(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    matches = []
    for identity in eligible:
        row = query.object(identity.ref, zones=("exile",))
        if (row is not None and row.object_id == identity.object_id and row.logical_object_id == identity.logical_object_id
                and "creature" in row.types and row.mana_value == amount):
            matches.append((identity, row))
    return amount, tuple(matches)


def _prepare_announced_linked_copy(effect, context):
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Only the resolving controller chooses the linked copy")
    _amount, candidates = _announced_linked_copy_rows(effect, context.query)
    if not candidates:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="No linked creature card has the paid mana value",
        )
    return requested_preparation(
        prompt="Choose a linked creature card to copy.",
        choice=ObjectChoice(
            field_name="objects",
            zones=("exile",),
            legal_refs=tuple(row.ref for _, row in candidates),
        ),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": "choose_objects",
            "objects": [{"id": row.ref, "name": row.printed_name} for _, row in candidates]}),
        continuation_effect=FrozenMap(effect),
    )


def _complete_announced_linked_copy(continuation, response, query):
    stack = query.stack_object(continuation.stack_ref)
    if (stack is None or stack.kind != "activated_ability" or stack.controller != continuation.semantic_frame.controller
            or stack.controller not in query.active_seats):
        raise SemanticChoiceError("The original linked copy activation is no longer resolving")
    amount, candidates = _announced_linked_copy_rows(continuation.effect, query)
    selection = response.get("objects", ())
    if not isinstance(selection, (list, tuple)) or len(selection) != 1 or type(selection[0]) is not str:
        raise SemanticChoiceError("Choose one current linked creature card at the paid mana value")
    identity = next((identity for identity, row in candidates if row.ref == selection[0]), None)
    if identity is None:
        raise SemanticChoiceError("The chosen card is not a current linked copy candidate")
    return SemanticChoiceCompletion(prepend_effects=(FrozenMap(
        announced_linked_copy_commit(continuation.effect, identity, amount),
    ),))


def _spare_choice_rows(query, kinds):
    return tuple(row for ref in query.choice_candidate_refs()
                 if (row := query.object(ref, zones=("battlefield",))) is not None
                 and not row.phased_out and not set(kinds).isdisjoint(row.types))


def _validate_spare_permanent(effect, query, stack_ref, actor):
    stack = query.stack_object(stack_ref)
    if (stack is None or stack.kind not in {"spell", "spell_copy"} or stack.controller != actor
            or actor not in query.active_seats):
        raise SemanticChoiceError("Only the resolving spell's controller may choose a permanent to spare")
    try:
        return spare_destruction_scope(effect)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _prepare_spared_permanent(effect, context):
    minimum, kinds = _validate_spare_permanent(effect, context.query, context.stack_ref, context.actor)
    rows = _spare_choice_rows(context.query, kinds)
    if not rows:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="No eligible creature or planeswalker" if minimum else "No eligible creature",
        )
    return requested_preparation(
        prompt=effect["prompt"],
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(row.ref for row in rows),
            zones=("battlefield",),
            minimum=minimum,
        ),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": "choose_objects",
                                  "objects": [{"id": row.ref, "name": row.printed_name} for row in rows]}),
        continuation_effect=FrozenMap({**effect, "_choice_actor": context.actor, "_stack_label": context.stack_label,
            "_spare_offered_incarnations": {row.ref: row.logical_object_id for row in rows}}),
    )


def _complete_spared_permanent(continuation, response, query):
    from ..affected_permanents import AffectedPermanentSetSpec
    from ..object_predicate import ObjectQuerySpec
    from ..ordered_incarnation_exclusion import OrderedIncarnationExclusion

    effect = continuation.effect
    actor = effect.get("_choice_actor")
    offered = effect.get("_spare_offered_incarnations")
    transient = {"_choice_actor", "_spare_offered_incarnations", "_stack_label"}
    instruction = FrozenMap({key: value for key, value in effect.items() if key not in transient})
    minimum, kinds = _validate_spare_permanent(instruction, query, continuation.stack_ref, actor)
    selected = response.get("objects", ())
    if (not isinstance(selected, (list, tuple)) or not minimum <= len(selected) <= 1
            or not isinstance(offered, Mapping)
            or any(type(ref) is not str or ref not in offered for ref in selected)):
        raise SemanticChoiceError("Choose one originally offered creature or planeswalker" if minimum
                                  else "Choose up to one originally offered creature")
    exclusion = None
    if selected:
        row = next((candidate for candidate in _spare_choice_rows(query, kinds) if candidate.ref == selected[0]), None)
        if row is None or row.logical_object_id != offered[row.ref]:
            raise SemanticChoiceError("The permanent to spare changed since the choice was offered")
        exclusion = OrderedIncarnationExclusion(((row.object_id, row.logical_object_id),))
    spec = AffectedPermanentSetSpec(query=ObjectQuerySpec(zones=("battlefield",), types_any=tuple(kinds)))
    return intent_completion(
        intent=DestroyPermanentSetIntent(
            actor=actor, reason=str(effect["_stack_label"]), spec=spec, ordered_exclusion=exclusion,
        ),
    )


def _complete_selected_public_objects(query, continuation, response, effect) -> SemanticChoiceCompletion:
    selected = tuple(str(value) for value in response.get("objects", response.get("cards", ())))
    legal = {str(value) for value in effect.get("_legal_refs", ())}
    if MILLED_PERMANENT_CHOICE_FIELD in effect and not set(selected) <= set(query.choice_candidate_refs()):
        raise SemanticChoiceError("The selected permanent is no longer a committed arrival from this Mill")
    minimum = int(effect.get("_minimum", 0))
    maximum = int(effect.get("_maximum", len(legal)))
    if (
        len(selected) != len(set(selected))
        or not minimum <= len(selected) <= maximum
        or any(ref not in legal for ref in selected)
    ):
        raise SemanticChoiceError("Object choices do not satisfy the authoritative constraints")
    if MILLED_PERMANENT_CHOICE_FIELD in effect and not selected:
        return SemanticChoiceCompletion()
    rows = tuple(query.object(ref) for ref in selected)
    if any(row is None for row in rows):
        raise SemanticChoiceError("A selected public object is unavailable")
    actor = str(effect["_choice_actor"])
    _check_controlled_creature_choice(effect, rows, actor)
    _check_opponent_counter_completion(effect, continuation, query, actor, selected)
    label = str(effect["_stack_label"])
    from ..rules.die_damage_table import die_damage_spare_followup

    followup = (_owned_public_object_followup(continuation, query, actor, selected, rows)
                or die_damage_spare_followup(continuation, query, actor, selected, rows))
    intents: list[Any] = []
    declined = not selected and effect.get(CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD) == OPTIONAL_TWO_COUNTERS_VERSION
    for raw in (() if followup or declined else effect.get("then", ())):
        if not isinstance(raw, Mapping):
            raise SemanticChoiceError("Object-choice continuation is malformed")
        next_effect = dict(raw)
        next_op = str(next_effect.get("op") or "")
        reason = str(next_effect.get("reason") or label)
        if next_op in {"move_selected", "sacrifice_selected"}:
            intents.append(
                MoveObjectsSimultaneouslyIntent(
                    actor=actor,
                    object_refs=selected,
                    expected_zones=tuple(
                        dict.fromkeys(row.zone for row in rows if row is not None)
                    ),
                    destination=(
                        "graveyard"
                        if next_op == "sacrifice_selected"
                        else str(next_effect.get("destination") or "graveyard")
                    ),
                    reason=reason,
                    transition_kind=(
                        ZoneTransitionKind.SACRIFICE
                        if next_op == "sacrifice_selected"
                        else ZoneTransitionKind.ORDINARY
                    ),
                )
            )
        elif next_op == "add_counter_selected":
            intents.append(
                PlaceCountersIntent(
                    actor=actor,
                    object_refs=selected,
                    counter_name=str(next_effect.get("counter") or "+1/+1"),
                    amount=int(next_effect.get("amount", 1)),
                    reason=reason,
                    source_ref=None,
                )
            )
        elif next_op == "life_if_selected_subtype":
            subtype = str(next_effect.get("subtype") or "").casefold()
            amount = int(next_effect.get("amount", 0))
            if amount and any(
                row is not None and subtype in row.subtypes for row in rows
            ):
                intents.append(
                    LifeChangeIntent(
                        actor=actor,
                        player=actor,
                        amount=amount,
                        reason=reason,
                    )
                )
        else:
            raise SemanticChoiceError(
                f"Unsupported object-choice continuation {next_op!r}"
            )
    intents.append(
        RecordChoiceIntent(
            actor=actor,
            event_code="semantic.objects.chosen",
            message=f"{actor} chose {len(selected)} object(s) for {label}.",
            details=FrozenMap(
                {"stack": continuation.stack_ref, "objects": selected}
            ),
        )
    )
    return SemanticChoiceCompletion(intents=tuple(intents), prepend_effects=followup)


def _valid_damage_redirection_choice_row(row, actor):
    return (
        row is not None and row.zone == "battlefield" and not row.phased_out
        and row.controller == actor and not DAMAGE_REDIRECTION_TYPES[DAMAGE_REDIRECTION_CHOSEN].isdisjoint(row.types)
    )


def _damage_redirection_incarnations(effect, refs, context):
    if DAMAGE_REDIRECTION_CHOICE not in effect:
        return None
    try:
        redirection_payload_dependencies(effect)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return {
        ref: row.logical_object_id for ref in refs
        if _valid_damage_redirection_choice_row(row := context.query.object(ref), context.actor)
    }


def _damage_redirection_followup(continuation, query, actor, rows):
    effect = continuation.effect
    stack = query.stack_object(continuation.stack_ref)
    incarnations = effect.get("_damage_redirection_incarnations")
    if (
        stack is None or stack.controller != actor or actor not in query.active_seats or len(rows) != 1
        or not _valid_damage_redirection_choice_row(row := rows[0], actor)
        or not isinstance(incarnations, Mapping) or incarnations.get(row.ref) != row.logical_object_id
    ):
        raise SemanticChoiceError("The resolving controller must choose one current offered permanent")
    return ({
        **redirection_instruction(DAMAGE_REDIRECTION_CHOSEN),
        "destination": row.ref,
        "destination_incarnation": row.logical_object_id,
    },)


def _controlled_creature_fixed_counter(version):
    if version not in (OPTIONAL_TWO_COUNTERS_VERSION, CONTROLLED_CREATURE_VIGILANCE_COUNTER_CHOICE_VERSION,
                       CONTROLLED_CREATURE_TWO_COUNTERS_CHOICE_VERSION, CONTROLLED_CREATURE_SHIELD_COUNTER_CHOICE_VERSION):
        return None
    from ..native_rules import native

    return native.native_controlled_creature_fixed_counter(version)


def _owned_public_object_followup(continuation, query, actor, selected, rows):
    effect = continuation.effect
    if DAMAGE_REDIRECTION_CHOICE in effect:
        return _damage_redirection_followup(continuation, query, actor, rows)
    version = effect.get(CONTROLLED_CREATURE_COUNTER_CHOICE_FIELD)
    protection = CONTROLLED_CREATURE_PROTECTION_FIELD in effect
    fixed_counter = _controlled_creature_fixed_counter(version)
    if not protection and version != COUNTER_KEYWORDS_VERSION and fixed_counter is None:
        return ()
    stack = query.stack_object(continuation.stack_ref)
    declined = not selected and version == OPTIONAL_TWO_COUNTERS_VERSION
    if stack is None or stack.controller != actor or actor not in query.active_seats or (not declined and len(selected) != 1):
        raise SemanticChoiceError("The resolving controller must choose one controlled creature")
    transient = {"_choice_actor", "_legal_refs", "_minimum", "_maximum", "_stack_label",
                 CONTROLLED_CREATURE_COUNTER_SNAPSHOTS}
    instruction = FrozenMap({key: value for key, value in effect.items() if key not in transient})
    try:
        if protection:
            controlled_creature_protection_dependencies(instruction)
            return (controlled_creature_protection_result(selected[0]),)
        controlled_creature_counter_choice_dependencies(instruction)
    except (ValueError, TypeError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if declined:
        return ()
    if fixed_counter is not None:
        counter, amount = fixed_counter
        if not query.counter_placement_allowed(selected[0], counter, amount):
            suffix = "" if amount == 1 else "s"
            raise SemanticChoiceError(f"The selected creature can no longer receive its {counter} counter{suffix}")
        return ({"op": "place_counters", "card": selected[0], "counter": counter, "amount": amount, "source": "$source"},)
    return controlled_counter_keywords_results(selected[0])


@dataclass(frozen=True, slots=True)
class SpringheartLandfallChoiceHandler:
    operation: str = "springheart_landfall"
    handler_id: str = "choice.token.pay-for-attached-copy.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 702.103", "CR 707.2")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "source",
        "cost",
        "_choice_actor",
        "_source_ref",
        "_attached_ref",
        "_requirements",
        "_stack_label",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "cost",
        "attached_creature",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "PayManaCostIntent",
        "CreateTokenIntent",
    )
    replay_fixture: str = "semantic-choice-springheart-landfall"
    test_modules: tuple[str, ...] = ("tests.test_exact_zimone_closure",)

    @staticmethod
    def _insect(actor: str, label: str) -> CreateTokenIntent:
        return CreateTokenIntent(
            actor=actor,
            controller=actor,
            name="Insect",
            quantity=1,
            characteristics=FrozenMap(
                {
                    "type_line": "Token Creature — Insect",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                }
            ),
            reason=label,
        )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        source_ref = str(effect.get("source") or "")
        source = context.query.object(source_ref, zones=("battlefield",))
        requirements = {
            str(key): int(value)
            for key, value in dict(
                effect.get("cost") or {"GENERIC": 1, "G": 1}
            ).items()
        }
        attached = (
            context.query.object(
                source.attached_to_ref,
                zones=("battlefield",),
            )
            if source is not None and source.attached_to_ref
            else None
        )
        can_copy = bool(
            source is not None
            and source.controller == context.actor
            and attached is not None
            and attached.controller == context.actor
            and context.query.cost_is_affordable(context.actor, requirements)
        )
        if not can_copy:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intent=self._insect(context.actor, context.stack_label),
                reason="the copy option is unavailable",
            )
        assert source is not None and attached is not None
        return requested_preparation(
            prompt=(
                "Pay {1}{G} to create a token copy of the enchanted "
                "creature, or create a 1/1 Insect."
            ),
            choice=ScalarChoice(
                field_name="pay",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "cost": requirements,
                    "attached_creature": attached.ref,
                }
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_choice_actor": context.actor,
                    "_source_ref": source.ref,
                    "_attached_ref": attached.ref,
                    "_requirements": requirements,
                    "_stack_label": context.stack_label,
                }
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = str(effect["_choice_actor"])
        label = str(effect["_stack_label"])
        if not bool(response.get("pay", False)):
            return intent_completion(intent=self._insect(actor, label))
        requirements = {
            str(key): int(value)
            for key, value in dict(effect.get("_requirements") or {}).items()
        }
        source = query.object(str(effect.get("_source_ref") or ""), zones=("battlefield",))
        attached = query.object(str(effect.get("_attached_ref") or ""), zones=("battlefield",))
        if (
            source is None
            or attached is None
            or source.controller != actor
            or attached.controller != actor
            or source.attached_to_ref != attached.ref
        ):
            raise SemanticChoiceError("The attachment changed before payment")
        if not query.cost_is_affordable(actor, requirements):
            raise SemanticChoiceError("The payment is no longer payable")
        return SemanticChoiceCompletion(
            intents=(
                PayManaCostIntent(
                    actor=actor,
                    player=actor,
                    requirements=FrozenMap(requirements),
                    reason=label,
                    event_code="springheart.pay",
                    message=f"{actor} paid to copy {attached.ref}.",
                    details=FrozenMap({"object": attached.ref}),
                    changed_object_ref=source.ref,
                ),
                CreateTokenIntent(
                    actor=actor,
                    controller=actor,
                    name="",
                    quantity=1,
                    copy_of=attached.ref,
                    reason=label,
                ),
            )
        )


@dataclass(frozen=True, slots=True)
class ProliferateChoiceHandler:
    operation: str = "proliferate"
    handler_id: str = "choice.counter.proliferate.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 701.34",
        "CR 701.34a",
        "CR 701.34b",
        "CR 122.1",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.producer.proliferate",
    )
    continuation_fields: tuple[str, ...] = (
        "_choice_actor",
        "_legal_refs",
        "_stack_label",
        "_source_ref",
        "_thg_poison_pending_teams",
        "_thg_poison_recipients",
        "_thg_poison_subjects",
        "_thg_poison_choose_phase_out",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "options",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ProliferateIntent",)
    replay_fixture: str = "semantic-choice-proliferate"
    test_modules: tuple[str, ...] = ("tests.test_interactions_v070",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        from ..counter_placement_event_model import has_canonical_proliferate_choice_order
        from ..rules.proliferate_phase_out import (
            uses_proliferate_phase_choice, uses_proliferate_phase_out, validate_proliferate_phase_out,
        )

        if uses_proliferate_phase_choice(effect):
            from .proliferate_phase_out import prepare_counter_phase_out_choice

            return prepare_counter_phase_out_choice(effect, context)
        from ..rules.proliferate_team_poison import (
            is_team_poison_repeat_effect,
            prepare_team_poison_choice,
        )

        if is_team_poison_repeat_effect(effect):
            return prepare_team_poison_choice(effect, context)
        try:
            if uses_proliferate_phase_out(effect):
                validate_proliferate_phase_out(effect)
                canonical = True
            else:
                canonical = has_canonical_proliferate_choice_order(effect)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        objects = tuple(
            row.ref
            for row in context.query.objects(zones=("battlefield",))
            if any(int(amount) > 0 for amount in row.counters.values())
        )
        if canonical:
            objects = tuple(sorted(objects))
        players = tuple(
            seat
            for seat in context.query.active_seats
            if context.query.player_counters(seat)
        )
        refs = (*objects, *players)
        return requested_preparation(
            prompt=(
                "Choose any number of permanents and/or players with "
                "counters to proliferate."
            ),
            choice=ReferenceSetChoice(
                field_name="objects",
                legal_refs=refs,
                minimum=0,
                maximum=len(refs),
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "options": refs,
                }
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_choice_actor": context.actor,
                    "_legal_refs": refs,
                    "_stack_label": context.stack_label,
                    "_source_ref": context.source_ref,
                }
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        from ..rules.proliferate_phase_out import (
            uses_proliferate_phase_choice, uses_proliferate_phase_out, validate_proliferate_phase_out,
        )

        if uses_proliferate_phase_choice(continuation.effect):
            from .proliferate_phase_out import complete_counter_phase_out_choice

            return complete_counter_phase_out_choice(continuation, response, query)
        from ..rules.proliferate_team_poison import (
            build_team_poison_repeat_effect,
            complete_team_poison_choice,
            is_team_poison_repeat_effect,
            shared_poison_conflicts,
        )

        if is_team_poison_repeat_effect(continuation.effect):
            return complete_team_poison_choice(continuation, response, query)
        choose_phase_out = uses_proliferate_phase_out(continuation.effect)
        if choose_phase_out:
            try:
                validate_proliferate_phase_out({
                    key: value for key, value in continuation.effect.items() if key not in self.continuation_fields
                })
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
        submitted = tuple(
            str(value)
            for value in response.get("objects", response.get("choices", ()))
        )
        legal_order = tuple(
            str(value)
            for value in continuation.effect.get("_legal_refs", ())
        )
        legal = set(legal_order)
        if len(submitted) != len(set(submitted)) or any(
            ref not in legal for ref in submitted
        ):
            raise SemanticChoiceError("Proliferate choices are not authoritative")
        selected_set = set(submitted)
        selected = tuple(ref for ref in legal_order if ref in selected_set)
        subjects: list[ProliferateSubject] = []
        for ref in selected:
            if ref in query.seats:
                names = tuple(sorted(query.player_counters(ref)))
                if not names:
                    raise SemanticChoiceError("A selected player has no counters")
                subjects.append(
                    ProliferateSubject(
                        subject_kind="player",
                        subject_id=ref,
                        ref=ref,
                        counter_names=names,
                    )
                )
            else:
                row = query.object(ref, zones=("battlefield",))
                names = (
                    tuple(
                        sorted(
                            name
                            for name, amount in row.counters.items()
                            if int(amount) > 0
                        )
                    )
                    if row is not None
                    else ()
                )
                if row is None or not names:
                    raise SemanticChoiceError("A selected permanent has no counters")
                subjects.append(
                    ProliferateSubject(
                        subject_kind="permanent",
                        subject_id=row.object_id,
                        ref=row.ref,
                        counter_names=names,
                        logical_object_id=row.logical_object_id,
                    )
                )
        actor = str(continuation.effect["_choice_actor"])
        stack_label = str(continuation.effect["_stack_label"])
        source_ref = (
            str(continuation.effect["_source_ref"])
            if continuation.effect.get("_source_ref") is not None
            else None
        )
        shared_poison_groups = getattr(query, "shared_poison_groups", ())
        conflicts = shared_poison_conflicts(subjects, shared_poison_groups)
        if conflicts:
            return SemanticChoiceCompletion(
                repeat_effect=build_team_poison_repeat_effect(
                    subjects=subjects,
                    conflicts=conflicts,
                    actor=actor,
                    stack_label=stack_label,
                    source_ref=source_ref,
                    choose_phase_out=choose_phase_out,
                )
            )
        return intent_completion(
            intent=ProliferateIntent(
                actor=actor,
                subjects=tuple(subjects),
                choose_phase_out=choose_phase_out,
                reason=stack_label,
                source_ref=source_ref,
            ),
        )


PUBLIC_SELECTION_CHOICE_HANDLERS = (
    PublicObjectChoiceHandler(),
    SpringheartLandfallChoiceHandler(),
    ProliferateChoiceHandler(),
)


def shared_controlled_creature_rows(
    query: Any,
    controller: str,
    *,
    case_insensitive: bool = False,
    exclude_phased_out: bool = False,
    sort: bool = True,
) -> tuple[Any, ...]:
    rows = [
        row
        for row in query.objects(zones=("battlefield",), controller=controller)
        if (not exclude_phased_out or not row.phased_out)
        and (
            "creature" in {str(t).casefold() for t in row.types}
            if case_insensitive
            else "creature" in row.types
        )
    ]
    if sort:
        rows.sort(key=lambda row: row.ref)
    return tuple(rows)


def shared_eligible_creature_logical_mv_map(
    query: Any,
    player: str,
    *,
    exclude_object_id: str | None = None,
) -> Any:
    rows = {}
    for row in query.objects(zones=("battlefield",)):
        if (
            row.phased_out
            or row.controller != player
            or "creature" not in row.types
            or (exclude_object_id is not None and row.object_id == exclude_object_id)
        ):
            continue
        rows[row.ref] = (row.logical_object_id, row.mana_value if type(row.mana_value) is int else 0)
    return FrozenMap(rows)
