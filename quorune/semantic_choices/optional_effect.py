from __future__ import annotations

"""Generic resolution-time choice for one already represented effect clause."""

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..compiler.optional_effect_templates import OPTIONAL_EFFECT_OPERATION
from ..rules.fixed_homogeneous_target_set_capability_shapes import (
    OPTIONAL_GRAVEYARD_TARGET_RETURN_VERSION, validate_optional_graveyard_target_return,
)
from ..rules.hand_inspection import (
    DEFENDING_HAND_OBSERVATION_VERSION_FIELD, is_defending_hand_observation,
)
from ..rules.optional_draw_discard import (
    is_source_shared_type_draw_discard, validate_source_shared_type_draw_discard,
)
from ..rules.optional_targeted_control import is_optional_targeted_control, validate_optional_targeted_control
from ..rules.prevention_component_shapes import (
    CYCLED_OPTIONAL_PREVENTION_FIELD, cycled_optional_prevention_effect, uses_cycled_optional_prevention,
)
from ..rules.opposing_owner_entry_life import uses_opposing_graveyard_life, validate_opposing_graveyard_life
from ..rules.landfall_life_loss_counters import (
    uses_optional_loss_source_counters, validate_optional_loss_source_counters,
)
from ..rules.source_upkeep_handoff import uses_source_upkeep_handoff
from .source_upkeep_handoff import complete_source_upkeep_handoff, prepare_source_upkeep_handoff
from ..replacement.immutable import FrozenMap, freeze_value
from ..rules.discarded_card_exile import (
    discarded_card_play_available, discarded_card_play_choice, uses_discarded_card_play,
)
from ..rules.currency_converter_linked import (
    linked_discard_exile_available, linked_discard_exile_choice, uses_linked_discard_exile,
)
from ..linked_exile_return_model import validate_linked_instruction
from ..library_search_model import (
    FixedCountedLibrarySearchTemplate,
    SubtypeGraveyardSearchSpec,
    is_counted_library_search,
    is_subtype_graveyard_search,
)
from ..rules.event_outcome_shapes import (
    cast_reveal_counter_program_dependencies,
    uses_cast_reveal_counter,
    validate_cast_reveal_counter,
)
from ..rules.event_player_result_shapes import uses_opponent_creature_entry_loss
from ..semantic_runtime.intents import RevealLibraryCardsIntent
from ..semantic_runtime import SemanticNodeError, default_semantic_interpreter
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _represented_payment_player_selection(effect, *, actor, query):
    """Check a resolved affected-player choice without inspecting its objects."""
    players=effect.get('players')
    if (effect.get('actor')!=actor or not isinstance(players,(list,tuple))
            or any(type(player)is not str or player not in query.seats for player in players)
            or len(players)!=len(set(players))):
        raise SemanticChoiceError('Optional affected-player selection has an invalid origin or participant')
    restored={**effect,'actor':'$controller','players':['$controller']}
    if effect.get('then')=='discard':
        from ..rules.affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities
        owned=fixed_affected_player_discard_node_capabilities(effects=(restored,),target_schema=None,
            mechanic_ids=('fixed-affected-player-discard','cr-402-hand'),allow_controller=True)
    elif effect.get('then')=='sacrifice':
        from ..rules.affected_player_sacrifice_capability_shapes import fixed_affected_player_sacrifice_node_capabilities
        owned=fixed_affected_player_sacrifice_node_capabilities(effects=(restored,),target_schema=None,
            mechanic_ids=('fixed-affected-player-sacrifice','sacrifice'))
    else:owned=()
    if not owned:raise SemanticChoiceError('Optional affected-player selection is outside its closed primitive')


def _represented_targeted_player_discard(effect, *, actor, query, allow_targeted_four=False):
    from ..rules.affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities
    players=effect.get('players');target=effect.get('target')
    if (effect.get('actor')!=actor or not isinstance(players,(list,tuple)) or len(players)!=1
            or type(target)is not str or target not in query.active_seats or tuple(players)!=(target,)):
        raise SemanticChoiceError('Optional targeted discard requires its one bound affected player')
    symbolic={**effect,'actor':'$controller','players':['$target.0'],'target':'$target.0'}
    schema={'zones':['player'],'categories':['player'],'player_relation':'any','count':1}
    if not fixed_affected_player_discard_node_capabilities(effects=(symbolic,),target_schema=schema,
            mechanic_ids=('fixed-affected-player-discard','cr-402-hand','cr-115-targets'),
            allow_targeted_four=allow_targeted_four):
        raise SemanticChoiceError('Targeted discard lacks its closed result owner')


def _represented_linked_result(effect) -> bool:
    from ..rules.hybrid_combat_payment import OPERATION as HYBRID_COMBAT_RESULT, validate_bound_child

    if effect.get("op") == HYBRID_COMBAT_RESULT:
        validate_bound_child(effect)
        return True
    from ..linked_library_imprint_model import (
        uses_linked_artifact_library_instruction, validate_linked_artifact_library_instruction,
        uses_linked_saga_library_instruction, linked_saga_library_phase,
    )

    if uses_linked_saga_library_instruction(effect):
        try:
            if linked_saga_library_phase(effect) != "enter_permanents":
                raise ValueError("Only the linked Saga battlefield branch is optional")
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return True
    if uses_linked_artifact_library_instruction(effect):
        try:
            validate_linked_artifact_library_instruction(effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return True
    return False


def _represented_effect(
    effect: Mapping[str, Any],
    *,
    actor: str,
    query: SemanticChoiceQuery,
    allow_event_player_results: bool = False,
) -> None:
    operation = effect.get("op")
    if type(operation) is not str or not operation:
        raise SemanticChoiceError(
            "Optional effect instructions require a named operation"
        )
    if operation == OPTIONAL_EFFECT_OPERATION:
        raise SemanticChoiceError("Optional effects cannot nest")
    if operation == "reanimate":
        from ..native_rules import native

        if native.EventPlayerTargets.bound_optional_reanimation(effect, actor):
            return
    if _represented_linked_result(effect):
        return
    from ..rules.sacrifice_battlefield_return import GRAVEYARD_VERSION, VERSION, validate_resolved

    if effect.get(VERSION) == GRAVEYARD_VERSION:
        try:
            validate_resolved(effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return
    if DEFENDING_HAND_OBSERVATION_VERSION_FIELD in effect:
        defender = effect.get("target")
        if defender not in query.seats or not is_defending_hand_observation(
            effect, actor=actor, defender=defender,
        ):
            raise SemanticChoiceError("Optional hand observation requires its bound defending player")
        return
    if operation == "move_if_in_zone":
        from ..rules.optional_death_exile_return import FIELD as OPTIONAL_DEATH_EXILE_FIELD, validate_resolved
        from ..event_card_return import is_event_library_move, validate_event_library_move

        if OPTIONAL_DEATH_EXILE_FIELD in effect:
            try:
                validate_resolved(effect)
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return

        if is_event_library_move(effect):
            try:
                validate_event_library_move(effect, resolved=True)
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return
    if operation == "attach":
        from ..rules.attachment_actions import (
            ENTRY_ATTACHMENT_VERSION, TARGETED_EQUIPMENT_VERSION,
            validate_entry_attachment, validate_targeted_equipment_attachment,
        )

        if TARGETED_EQUIPMENT_VERSION in effect or ENTRY_ATTACHMENT_VERSION in effect:
            validate = (validate_targeted_equipment_attachment if TARGETED_EQUIPMENT_VERSION in effect
                        else validate_entry_attachment)
            try:
                validate(effect, resolved=True)
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return
    if operation == "discard_random_cards":
        from ..random_discard import random_discard_node_capabilities
        restored = {**effect, "actor": "$controller", "players": ["$controller"]}
        if (effect.get("actor") != actor or not isinstance(effect.get("players"), (list, tuple))
                or len(effect["players"])!=1 or effect["players"][0] not in query.active_seats
                or not random_discard_node_capabilities(effects=(restored,), target_schema=None,
                    mechanic_ids=("fixed-random-discard", "cr-402-hand"))):
            raise SemanticChoiceError("Optional single-player random discard instruction is malformed")
        return
    if operation == "choose_cards_apnap":
        if 'target' in effect and effect.get('then')=='discard':
            _represented_targeted_player_discard(effect,actor=actor,query=query)
            return
        if allow_event_player_results and effect.get('players') not in ([actor],(actor,)):
            _represented_payment_player_selection(effect,actor=actor,query=query)
            return
        from ..rules.affected_player_discard_capability_shapes import fixed_affected_player_discard_node_capabilities
        restored={**effect,'actor':'$controller','players':['$controller']}
        if effect.get('actor')!=actor or not isinstance(effect.get('players'),(list,tuple)) or list(effect['players'])!=[actor] or not fixed_affected_player_discard_node_capabilities(effects=(restored,),target_schema=None,mechanic_ids=('fixed-affected-player-discard','cr-402-hand'),allow_controller=True):
            raise SemanticChoiceError("Optional controller discard instruction is malformed")
        return
    from ..rules.searched_library_pairs import is_searched_pair_search, validate_searched_pair_search

    if is_searched_pair_search(effect):
        try:
            validate_searched_pair_search(effect)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return
    if operation == "search" and effect.get('schema_version') == 7:
        from ..qualified_library_search_model import QualifiedLibrarySearchSpec
        try:QualifiedLibrarySearchSpec.from_effect(effect)
        except (ValueError, TypeError, KeyError) as exc:raise SemanticChoiceError("Optional qualified search is malformed") from exc
        return
    if operation == "search":
        from ..named_search_model import (
            LITERAL_NAME_ANY_NUMBER_SEARCH_VERSION, LITERAL_NAME_BATTLEFIELD_SEARCH_VERSION, decode_literal_library_search,
        )

        if effect.get("schema_version") in (LITERAL_NAME_ANY_NUMBER_SEARCH_VERSION, LITERAL_NAME_BATTLEFIELD_SEARCH_VERSION):
            try:
                decode_literal_library_search(effect)
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return
    from ..library_search_model import (
        COMMITTED_ATTACKING_EXILE_SEARCH_VERSION, is_repeat_plains_search,
        validate_committed_attacking_exile_search, validate_repeat_plains_search_leaf,
    )
    if is_repeat_plains_search(effect):
        try:
            validate_repeat_plains_search_leaf(effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return
    if operation == "search" and effect.get("schema_version") == COMMITTED_ATTACKING_EXILE_SEARCH_VERSION:
        try:
            validate_committed_attacking_exile_search(effect)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if effect["searching_player"] != actor:
            raise SemanticChoiceError("The original affected player must choose whether to search")
        return
    return _validate_search_or_replacement_option(effect, actor, operation, query)


def _validate_search_or_replacement_option(effect, actor, operation, query):
    from ..rules.other_attacker_power import FIELD as BONUS_FIELD, validate_child
    from ..rules.self_death_exile_reflexive import (
        FIELD as SELF_DEATH_EXILE_FIELD, validate_child as validate_self_death_exile,
    )
    from ..rules.entry_pay_life_counters import (
        FIELD as ENTRY_PAY_LIFE_FIELD, validate_child as validate_entry_pay_life_counters,
    )

    if ENTRY_PAY_LIFE_FIELD in effect:
        try:
            validate_entry_pay_life_counters(effect)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return

    if BONUS_FIELD in effect:
        try:
            validate_child(effect)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return
    from ..rules.airbend_target_announcement import (
        target_announcement_airbend_effect,
        uses_target_announcement_airbend,
    )
    if uses_target_announcement_airbend(effect):
        from ..replacement.immutable import FrozenMap
        if FrozenMap(effect) != FrozenMap(target_announcement_airbend_effect()):
            raise SemanticChoiceError("Optional target-announcement Airbend is malformed")
        return
    if SELF_DEATH_EXILE_FIELD in effect:
        try:
            validate_self_death_exile(effect)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return
    if operation == "search" and is_counted_library_search(effect):
        try:
            (SubtypeGraveyardSearchSpec if is_subtype_graveyard_search(effect) else FixedCountedLibrarySearchTemplate).from_effect(effect)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError("Optional counted search is malformed") from exc
        return
    if operation == 'search':
        from ..rules.library_search_capability_shapes import fixed_library_search_node_capabilities, fixed_type_to_hand_search_node_capabilities
        if "searching_player" in effect:
            if effect["searching_player"] != actor:
                raise SemanticChoiceError("Optional search must use the chooser's library")
            effect = {key: value for key, value in effect.items() if key != "searching_player"}
        mechanics=('fixed-library-search-to-battlefield','fixed-library-search-to-hand')
        if not any(resolver(effects=(effect,),target_schema=None,mechanic_ids=mechanics)
                for resolver in (fixed_library_search_node_capabilities,fixed_type_to_hand_search_node_capabilities)):
            raise SemanticChoiceError('Optional fixed search is malformed')
        return
    try:
        plan = default_semantic_interpreter().lower_for_seats(
            effect,
            actor=actor,
            default_reason="Optional effect",
            seats=query.seats,
            active_seats=query.active_seats,
            apnap_order=query.active_seats,
            source=getattr(query, 'resolution_source', None),
        )
    except SemanticNodeError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if plan is not None:
        return
    from .defaults import default_semantic_choice_registry

    try:
        default_semantic_choice_registry().handler_for_operation(operation)
    except SemanticChoiceError as exc:
        raise SemanticChoiceError(
            "Optional effect instruction is not represented"
        ) from exc


def optional_choice_uses_draw_permission(effect: Mapping[str, Any]) -> bool:
    from ..permanent_event_state_model import optional_draw_proliferate_is_closed
    from ..rules.optional_draw_discard import is_entry_exempt_draw_discard

    from ..rules.draw_step_drawing_settlement import DRAW_STEP_SETTLEMENT_VERSION_FIELD

    from ..rules.combat_opponent_count_draw_discard import uses_result as uses_grouped_combat_draw_discard

    operation = effect.get("op")
    return (operation == "offer_draw" or is_source_shared_type_draw_discard(effect) or uses_grouped_combat_draw_discard(effect)
            or is_entry_exempt_draw_discard(effect)
            or (operation == "choose_option" and DRAW_STEP_SETTLEMENT_VERSION_FIELD in effect)
            or (operation == "offer_optional_effect" and optional_draw_proliferate_is_closed(
                effect.get("effects"), player=effect.get("player"),
            )))


def _try_validate_special_optional_effect(
    effect: Mapping[str, Any],
    *,
    actor: str,
    query: SemanticChoiceQuery,
) -> tuple[str, tuple[FrozenMap, ...]] | None:
    from ..rules.controller_top_exile_activation import CAST_LATEST_FIELD, cast_latest_offer

    if CAST_LATEST_FIELD in effect:
        from ..replacement.immutable import immutable_fingerprint

        if actor not in query.active_seats or immutable_fingerprint(effect) != immutable_fingerprint(cast_latest_offer(actor)):
            raise SemanticChoiceError("The optional linked exile must retain its exact controller and child")
        return actor, (FrozenMap(effect["effects"][0]),)
    from ..rules.combat_opponent_count_draw_discard import uses_result, validate_bound_effect

    raw_children = effect.get("effects")
    if (
        set(effect) == {"op", "player", "effects"}
        and effect.get("op") == OPTIONAL_EFFECT_OPERATION
        and effect.get("player") == actor
        and actor in query.active_seats
        and isinstance(raw_children, (list, tuple))
        and len(raw_children) == 2
        and all(
            isinstance(child, Mapping)
            and set(child) == {"op", "player", "count", "private"}
            and child.get("op") == "draw"
            and child.get("count") == 3
            and child.get("private") is True
            and isinstance(child.get("player"), str)
            and bool(child["player"])
            for child in raw_children
        )
        and raw_children[0]["player"] != actor
        and raw_children[0]["player"] in query.active_seats
        and raw_children[1]["player"] == actor
    ):
        return actor, tuple(FrozenMap(child) for child in raw_children)
    if uses_result(effect):
        try:
            return actor, tuple(FrozenMap(child) for child in validate_bound_effect(effect, actor))
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if uses_cycled_optional_prevention(effect):
        return actor, (FrozenMap(_bound_cycled_prevention_child(effect, actor)),)
    if uses_optional_loss_source_counters(effect):
        try:
            effects = validate_optional_loss_source_counters(effect, actor=actor, active_seats=query.active_seats)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return actor, effects
    if uses_opposing_graveyard_life(effect):
        if type(actor) is not str or actor not in query.active_seats:
            raise SemanticChoiceError("Graveyard life loss requires its active controller")
        try:
            effects = validate_opposing_graveyard_life(effect, actor=actor)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return actor, tuple(FrozenMap(value) for value in effects)
    return None


def _try_validate_bound_optional_variant(
    effect: Mapping[str, Any],
    *,
    player: str,
    values: Any,
    query: SemanticChoiceQuery,
    entry_exempt: bool,
    shared_entrant_mana: bool,
    targeted_control: bool,
    shared_source: bool,
) -> tuple[str, tuple[FrozenMap, ...]] | None:
    from ..rules.suspended_time_triggers import optional_child

    try:
        child = optional_child(effect, player)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if child is not None:
        return player, (FrozenMap(child),)
    from ..rules.entry_creature_type_mana import validate_bound_entry_shared_type_mana
    from ..rules.optional_draw_discard import validate_entry_exempt_draw_discard

    if uses_discarded_card_play(effect):
        try:
            return player, (FrozenMap(discarded_card_play_choice(effect, actor=player)),)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if uses_linked_discard_exile(effect):
        try:
            return player, (FrozenMap(linked_discard_exile_choice(effect, actor=player)),)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if uses_cast_reveal_counter(effect):
        try:
            validate_cast_reveal_counter(effect, actor=player)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return player, tuple(FrozenMap(value) for value in values)
    if entry_exempt:
        try:
            return player, tuple(FrozenMap(value) for value in validate_entry_exempt_draw_discard(effect, actor=player))
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if shared_entrant_mana:
        try:
            child = validate_bound_entry_shared_type_mana(effect, player)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return player, (FrozenMap(child),)
    if targeted_control:
        try:
            target = validate_optional_targeted_control(effect, actor=player, resolved=True)
        except (ValueError, TypeError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if query.object(target, zones=("battlefield",)) is None:
            raise SemanticChoiceError("The original optional control target is unavailable")
        return player, tuple(FrozenMap(value) for value in values)
    if shared_source:
        try:
            validate_source_shared_type_draw_discard(effect, actor=player)
        except (ValueError, TypeError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return player, tuple(FrozenMap(value) for value in values)
    return None


def _validate_optional_children(
    effect: Mapping[str, Any],
    *,
    player: str,
    values: Any,
    query: SemanticChoiceQuery,
) -> tuple[FrozenMap, ...]:
    linked_pair = (
        isinstance(values, Sequence) and not isinstance(values, (str, bytes))
        and len(values) == 2 and all(isinstance(value, Mapping) for value in values)
        and values[0].get("phase") == "exile" and values[1].get("phase") == "return"
        and values[0].get("op") == "linked_exile_return" and values[1].get("op") == "linked_exile_return"
        and values[0].get("binding_id") == values[1].get("binding_id")
        and values[0].get("spec") == values[1].get("spec")
    )
    if linked_pair:
        try:
            for value in values:
                validate_linked_instruction(value)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
    from ..rules.optional_draw_discard import optional_draw_discard_is_closed
    draw_discard=optional_draw_discard_is_closed(values,player=player)
    from ..permanent_event_state_model import optional_draw_proliferate_is_closed

    draw_proliferate = optional_draw_proliferate_is_closed(values, player=player)
    if (
        not isinstance(values, Sequence)
        or isinstance(values, (str, bytes))
        or (len(values) != 1 and not linked_pair and not draw_discard and not draw_proliferate)
        or any(not isinstance(value, Mapping) for value in values)
    ):
        raise SemanticChoiceError(
            "Optional effect requires one represented instruction"
        )
    from ..rules.linked_death_token_copy import LinkedDeathCopy

    if len(values) == 1 and values[0].get("entry_face") == "choose":
        from ..rules.graveyard_self_return import face_return, graveyard_self_return_dependencies

        if set(effect) != {"op", "player", "effects"} or dict(values[0]) != face_return():
            raise SemanticChoiceError("Invalid optional graveyard entry")
        try:
            graveyard_self_return_dependencies(values[0])
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return (FrozenMap(values[0]),)
    if len(values) == 1 and LinkedDeathCopy.is_stat_copy(values[0]):
        return (FrozenMap(values[0]),)

    frozen: list[FrozenMap] = []
    for value in values:
        _represented_effect(value, actor=player, query=query)
        candidate = freeze_value(value)
        if not isinstance(candidate, FrozenMap):
            raise SemanticChoiceError(
                "Optional effect continuation is malformed"
            )
        frozen.append(candidate)
    return tuple(frozen)


def _validated_effects(
    effect: Mapping[str, Any],
    *,
    actor: str,
    query: SemanticChoiceQuery,
) -> tuple[str, tuple[FrozenMap, ...]]:
    from ..rules.entry_creature_type_mana import is_optional_entry_shared_type_mana
    from ..rules.optional_draw_discard import is_entry_exempt_draw_discard

    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("Optional effect fields are malformed")
    special = _try_validate_special_optional_effect(effect, actor=actor, query=query)
    if special is not None:
        return special
    shared_source = is_source_shared_type_draw_discard(effect)
    targeted_control = is_optional_targeted_control(effect)
    shared_entrant_mana = is_optional_entry_shared_type_mana(effect)
    entry_exempt = is_entry_exempt_draw_discard(effect)
    expected = {"op", "player", "effects"}
    graveyard_return = (
        isinstance(effect, Mapping) and effect.get("schema_version") == OPTIONAL_GRAVEYARD_TARGET_RETURN_VERSION
    )
    if (shared_source or graveyard_return or targeted_control or shared_entrant_mana or entry_exempt
            or uses_opponent_creature_entry_loss(effect)):
        expected.add("schema_version")
    if set(effect) != expected:
        raise SemanticChoiceError("Optional effect fields are malformed")
    if effect.get("op") != OPTIONAL_EFFECT_OPERATION:
        raise SemanticChoiceError("Optional effect operation is invalid")
    player = effect.get("player")
    if (
        type(player) is not str
        or player != actor
        or player not in query.active_seats
    ):
        raise SemanticChoiceError(
            "Optional effect must be issued to its active controller"
        )
    values = effect.get("effects")
    bound = _try_validate_bound_optional_variant(
        effect,
        player=player,
        values=values,
        query=query,
        entry_exempt=entry_exempt,
        shared_entrant_mana=shared_entrant_mana,
        targeted_control=targeted_control,
        shared_source=False,
    )
    if bound is not None:
        return bound
    if graveyard_return:
        try:
            validate_optional_graveyard_target_return(effect, player=player, resolved=True)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if shared_source:
        shared_result = _try_validate_bound_optional_variant(
            effect,
            player=player,
            values=values,
            query=query,
            entry_exempt=False,
            shared_entrant_mana=False,
            targeted_control=False,
            shared_source=True,
        )
        assert shared_result is not None
        return shared_result
    return player, _validate_optional_children(effect, player=player, values=values, query=query)


def _unavailable_defending_hand(effects, query):
    return (len(effects) == 1 and DEFENDING_HAND_OBSERVATION_VERSION_FIELD in effects[0]
            and effects[0]["target"] not in query.active_seats)


def _bound_cycled_prevention_child(effect, actor):
    try:
        child, = effect["effects"]
        source, target = child["source"], child["subject"]
        if (type(effect[CYCLED_OPTIONAL_PREVENTION_FIELD]) is not int or type(child["amount"]) is not int
                or any(type(ref) is not str or not ref or ref.startswith("$") for ref in (source, target))
                or FrozenMap(effect) != FrozenMap(cycled_optional_prevention_effect(actor=actor, source=source, target=target))):
            raise ValueError("Optional prevention changed its fixed ordered instruction")
        return child
    except (KeyError, ValueError, TypeError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def require_cycled_prevention_choice_source(host, item, actor, effect):
    if not uses_cycled_optional_prevention(effect):
        return
    from ..rules.prevention_component_shapes import targeted_prevention_result_runtime_dependencies

    child = _bound_cycled_prevention_child(effect, actor)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or item.context.get("event") != "card.cycled"
            or item.context.get("cycling_kind") != "cycling" or item.context.get("source_zone") != "hand"
            or type(item.context.get("event_id")) is not str or not item.context["event_id"]
            or item.context.get("card") != child["source"] or tuple(item.targets) != (child["subject"],)):
        raise SemanticChoiceError("Optional prevention lost its original cycling occurrence or target")
    program = host.semantics.get(item.semantic_key)
    try:
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not targeted_prevention_result_runtime_dependencies(program)
                or len(program.effects) != 1 or not uses_cycled_optional_prevention(program.effects[0])):
            raise ValueError("Optional prevention lost its exact self-Cycling program")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _cycled_prevention_target_available(effects, query, stack_ref):
    target = effects[0]["subject"]
    stack = query.stack_object(stack_ref)
    if stack is None or stack.targets != (target,):
        raise SemanticChoiceError("Optional prevention lost its announced target")
    if target in query.seats:
        return target in query.active_seats
    snapshot = stack.target_snapshots.get(target)
    if (not isinstance(snapshot, Mapping) or type(snapshot.get("object_id")) is not str
            or type(snapshot.get("zone_change_counter")) is not int):
        raise SemanticChoiceError("Optional prevention requires the announced target incarnation")
    row = query.object(target, zones=("battlefield",))
    expected = f"{snapshot['object_id']}@{snapshot['zone_change_counter']}"
    return (row is not None and not row.phased_out and row.logical_object_id == expected
            and bool(set(row.types) & {"creature", "planeswalker", "battle"}))


def require_cast_reveal_choice_source(host, item, actor, effect):
    if not uses_cast_reveal_counter(effect):
        return
    try:
        stack, mana_value = validate_cast_reveal_counter(effect, actor=actor)
        if (item is None or item.kind != "triggered_ability" or item.controller != actor
                or item.context.get("currently_resolving") is not True or item.context.get("event") != "spell.cast"
                or item.targets or item.context.get("stack") != stack or item.context.get("mana_value") != mana_value
                or type(item.context.get("mana_value")) is not type(mana_value)):
            raise ValueError("The reveal choice lost its resolving trigger or original committed cast")
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not cast_reveal_counter_program_dependencies(program)):
            raise ValueError("The reveal choice lost its exact opponent-cast program")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def require_optional_choice_source(host, item, actor, effect, *, response=None):
    from ..rules.suspended_time_triggers import check_choice

    if effect.get("op") == OPTIONAL_EFFECT_OPERATION:
        if response is not None and item is not None and item.semantic_key:
            from ..rules.cast_spell_color_counters import LIFE_CAPABILITY

            program = host.semantics.get(item.semantic_key)
            if program is not None and LIFE_CAPABILITY in program.capability_dependencies:
                if actor != item.controller or set(response) - {"action", "action_id", "choice_schema", "choice"}:
                    raise SemanticChoiceError("Only the controller may accept or decline cast-color life")
        try:
            check_choice(host, item, actor, effect)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
    from ..rules.controller_top_exile_activation import CAST_LATEST_FIELD, require_latest_cast

    if CAST_LATEST_FIELD in effect:
        try:
            require_latest_cast(host, item, actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if response is not None and set(response) - {"action", "action_id", "choice_schema", "choice"}:
            raise SemanticChoiceError("Only apply or decline the optional top-card exile")
    require_cast_reveal_choice_source(host, item, actor, effect)
    require_cycled_prevention_choice_source(host, item, actor, effect)
    if effect.get("op") == OPTIONAL_EFFECT_OPERATION:
        from ..rules.self_death_exile_reflexive import unavailable_return_exile

        try:
            stale = unavailable_return_exile(host, item, effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if stale:
            raise SemanticChoiceError("The original dying card left its graveyard")


def _complete_cast_reveal_counter(continuation, actor, choice, query):
    if actor != continuation.semantic_frame.controller:
        raise SemanticChoiceError("The resolving controller owns the optional reveal")
    if choice == "decline":
        return SemanticChoiceCompletion()
    stack, mana_value = validate_cast_reveal_counter(continuation.effect, actor=actor)
    refs = query.library_refs(actor, top_first=True)
    top = query.object(refs[0], zones=("library",)) if refs else None
    if top is None or top.owner != actor or not top.physical_card:
        raise SemanticChoiceError("The resolving player cannot reveal a current library top")
    label = continuation.note or "Reveal the top card"
    reveal = RevealLibraryCardsIntent(
        actor, actor, actor, (top.ref,), label, public=True, announce_public_top=True,
    )
    counter = ({"op": "counter_stack_target", "stack": stack},) if (
        top.mana_value == mana_value and query.stack_object(stack) is not None
    ) else ()
    return intent_completion(intent=reveal, prepend_effects=counter)


@dataclass(frozen=True, slots=True)
class OptionalEffectHandler:
    """Offer one choice before resuming ordinary typed effect resolution."""

    operation: str = OPTIONAL_EFFECT_OPERATION
    handler_id: str = "choice.effect.optional-fixed.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 109.5",
        "CR 608.2c",
        "CR 608.2d",
        "CR 609.1",
    )
    capability_dependencies: tuple[str, ...] = (
        "effect.choice.optional_fixed",
    )
    continuation_fields: tuple[str, ...] = ("player", "effects", "schema_version")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "SemanticChoiceCompletion.prepend_effects",
        "CommanderEngine._continue_resolution",
    )
    replay_fixture: str = "fixed-optional-effect-choice"
    test_modules: tuple[str, ...] = (
        "tests.test_fixed_optional_effect_choices",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: SemanticChoiceContext,
    ) -> SemanticChoicePreparation:
        from ..rules.entry_creature_type_mana import is_optional_entry_shared_type_mana
        from ..rules.optional_draw_discard import is_entry_exempt_draw_discard

        if uses_source_upkeep_handoff(effect):
            return prepare_source_upkeep_handoff(effect, context)
        if ((is_optional_targeted_control(effect) or uses_optional_loss_source_counters(effect)
             or uses_opposing_graveyard_life(effect))
                and context.actor != context.stack_controller):
            raise SemanticChoiceError("The resolving controller owns this optional choice")
        if is_optional_entry_shared_type_mana(effect) and context.actor != context.stack_controller:
            raise SemanticChoiceError("The resolving controller owns the optional mana choice")
        player, effects = _validated_effects(
            effect,
            actor=context.actor,
            query=context.query,
        )
        if (uses_cycled_optional_prevention(effect)
                and not _cycled_prevention_target_available(effects, context.query, context.stack_ref)):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The original prevention target is no longer available",
            )
        from ..rules.sacrifice_battlefield_return import graveyard_effect_available, uses_graveyard_option

        if uses_graveyard_option(effect):
            if player != context.stack_controller:
                raise SemanticChoiceError("The resolving controller owns the optional graveyard return")
            if not graveyard_effect_available(effects[0], context.query):
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason="No eligible committed card remains in its graveyard",
                )
        if uses_discarded_card_play(effect):
            if player != context.stack_controller:
                raise SemanticChoiceError("The resolving controller owns the discard-exile choice")
            if not discarded_card_play_available(effects[0], actor=player, query=context.query):
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason="The original discarded card is unavailable in its graveyard",
                )
        if uses_linked_discard_exile(effect):
            if player != context.stack_controller:
                raise SemanticChoiceError("The resolving controller owns the linked discard-exile choice")
            if not linked_discard_exile_available(effects[0], actor=player, query=context.query):
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason="The original discarded card is unavailable in its graveyard",
                )
        if (uses_optional_loss_source_counters(effect)
                and not context.query.life_gain_permissions.allows_loss(effects[0]["player"])):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The targeted player cannot lose life",
            )
        if uses_opposing_graveyard_life(effect) and not _can_choose_observed_life_loss(context.query, effects[0]):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The original graveyard owner cannot lose life",
            )
        from ..rules.controller_top_exile_activation import CAST_LATEST_FIELD

        if CAST_LATEST_FIELD in effect:
            if player != context.stack_controller:
                raise SemanticChoiceError("Only the resolving controller can choose the optional top card")
        cast_reveal = uses_cast_reveal_counter(effect)
        if cast_reveal and not context.query.library_refs(player, top_first=True):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The optional reveal has an empty library",
            )
        from ..rules.combat_opponent_count_draw_discard import uses_result as uses_grouped_combat_draw_discard

        shared_source = is_source_shared_type_draw_discard(effect)
        if ((shared_source or is_entry_exempt_draw_discard(effect) or uses_grouped_combat_draw_discard(effect))
                and not context.query.draw_permission(player).allows_complete_draw(effects[0]["count"])):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The player cannot legally choose that draw",
            )
        from ..rules.announced_destruction_controller_tokens import uses_optional_graveyard_controller_tokens

        if (len(effects) == 1 and uses_optional_graveyard_controller_tokens(effects[0])
                and not effects[0]["cards"]):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The optional destruction has no announced target",
            )
        if effect.get("schema_version") == OPTIONAL_GRAVEYARD_TARGET_RETURN_VERSION and not effects[0]["cards"]:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The optional return has no announced card",
            )
        if _unavailable_defending_hand(effects, context.query):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The defending player is no longer in the game",
            )
        if _unavailable_optional_fixed_mill(effects, player, context.query):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The player cannot legally choose that mill",
            )
        if _prohibited_optional_library_search(effects,player,context.query):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason='The optional library search cannot be chosen',
            )
        if uses_opponent_creature_entry_loss(effect) and not _can_choose_observed_life_loss(context.query, effects[0]):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The original entry controller cannot lose life",
            )
        faces = len(effects) == 1 and effects[0].get("entry_face") == "choose"
        if faces and context.actor != context.stack_controller:
            raise SemanticChoiceError("The resolving controller chooses the entry face")
        prompt = "Reveal the top card of your library?" if cast_reveal else "Apply the optional effect?"
        from ..rules.suspended_time_triggers import MARKER as TIME_REMOVAL

        if CAST_LATEST_FIELD in effect:
            prompt = "Exile the top card of your library? Only a successful exile replaces your previous permission."
        if any(TIME_REMOVAL in child for child in effects):
            prompt = "Remove one time counter from this suspended card?"
        if uses_opponent_creature_entry_loss(effect):
            prompt = f"Have {effects[0]['player']} lose 1 life?"
        return requested_preparation(
            prompt="Return face up, face down, or leave in graveyard?" if faces else prompt,
            choice=ScalarChoice(
                field_name="choice",
                legal_values=("up", "down", "decline") if faces else ("apply", "decline"),
            ),
            public_context=FrozenMap(
                {
                    "stack": context.stack_ref,
                    "operation": self.operation,
                }
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "player": player,
                    "effects": effects,
                    **({CAST_LATEST_FIELD: effect[CAST_LATEST_FIELD]} if CAST_LATEST_FIELD in effect else {}),
                    **({CYCLED_OPTIONAL_PREVENTION_FIELD: effect[CYCLED_OPTIONAL_PREVENTION_FIELD]}
                       if uses_cycled_optional_prevention(effect) else {}),
                    **({"schema_version": effect["schema_version"]} if "schema_version" in effect else {}),
                }
            ),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: SemanticChoiceQuery,
    ) -> SemanticChoiceCompletion:
        from ..rules.entry_creature_type_mana import is_optional_entry_shared_type_mana
        from ..rules.optional_draw_discard import is_entry_exempt_draw_discard

        if uses_source_upkeep_handoff(continuation.effect):
            return complete_source_upkeep_handoff(continuation, response, query)
        actor = continuation.effect.get("player")
        if type(actor) is not str:
            raise SemanticChoiceError(
                "Optional effect continuation chooser is malformed"
            )
        life_counter = uses_optional_loss_source_counters(continuation.effect)
        graveyard_life = uses_opposing_graveyard_life(continuation.effect)
        if ((is_optional_targeted_control(continuation.effect) or life_counter or graveyard_life)
                and actor != continuation.semantic_frame.controller):
            raise SemanticChoiceError("The original resolving controller owns this optional choice")
        if uses_discarded_card_play(continuation.effect) and actor != continuation.semantic_frame.controller:
            raise SemanticChoiceError("The original resolving controller owns the discard-exile choice")
        if uses_linked_discard_exile(continuation.effect) and actor != continuation.semantic_frame.controller:
            raise SemanticChoiceError("The original resolving controller owns the linked discard-exile choice")
        shared_entrant_mana = is_optional_entry_shared_type_mana(continuation.effect)
        if shared_entrant_mana and actor != continuation.semantic_frame.controller:
            raise SemanticChoiceError("The original resolving controller owns the optional mana choice")
        _player, effects = _validated_effects(
            continuation.effect,
            actor=actor,
            query=query,
        )
        from ..rules.suspended_time_triggers import MARKER as TIME_REMOVAL

        if any(TIME_REMOVAL in child for child in effects) and (
            actor != continuation.semantic_frame.controller
            or set(response) - {"action", "action_id", "choice_schema", "choice"}
        ):
            raise SemanticChoiceError("Only the controller may choose whether to remove one time counter")
        from ..rules.self_death_exile_reflexive import FIELD as SELF_DEATH_EXILE_FIELD

        if any(SELF_DEATH_EXILE_FIELD in child for child in effects) and (
            actor != continuation.semantic_frame.controller
            or set(response) - {"action", "action_id", "choice_schema", "choice"}
        ):
            raise SemanticChoiceError("Only the resolving controller may choose whether to exile the source")
        choice = response.get("choice")
        if len(effects) == 1 and effects[0].get("entry_face") == "choose":
            if actor != continuation.semantic_frame.controller or choice not in ("up", "down", "decline"):
                raise SemanticChoiceError("Invalid graveyard return selection")
            return SemanticChoiceCompletion(prepend_effects=(
                () if choice == "decline" else (FrozenMap(dict(effects[0], entry_face=choice)),)
            ))
        if type(choice) is not str or choice not in {"apply", "decline"}:
            raise SemanticChoiceError("Choose apply or decline")
        if uses_cycled_optional_prevention(continuation.effect):
            if actor != continuation.semantic_frame.controller:
                raise SemanticChoiceError("The resolving controller owns this optional choice")
            if choice == "apply" and not _cycled_prevention_target_available(effects, query, continuation.stack_ref):
                return SemanticChoiceCompletion()
        if uses_cast_reveal_counter(continuation.effect):
            return _complete_cast_reveal_counter(continuation, actor, choice, query)
        if choice == "apply" and _unavailable_defending_hand(effects, query):
            raise SemanticChoiceError("The defending player is no longer in the game")
        if (choice == "apply" and uses_opponent_creature_entry_loss(continuation.effect)
                and not _can_choose_observed_life_loss(query, effects[0])):
            raise SemanticChoiceError("The original entry controller can no longer lose life")
        if choice=='apply' and _prohibited_optional_library_search(effects,actor,query):raise SemanticChoiceError('The optional library search cannot be chosen')
        if choice == "apply" and _unavailable_optional_fixed_mill(effects, actor, query):
            raise SemanticChoiceError("The player can no longer legally choose that mill")
        from ..permanent_event_state_model import optional_draw_proliferate_is_closed

        if (choice == "apply" and optional_draw_proliferate_is_closed(effects, player=actor)
                and not query.draw_permission(actor).allows_complete_draw(1)):
            raise SemanticChoiceError("The player can no longer legally choose that draw")
        if choice == "apply" and is_source_shared_type_draw_discard(continuation.effect):
            count = effects[0]["count"]
            if not query.draw_permission(actor).allows_complete_draw(count):
                raise SemanticChoiceError("The player can no longer legally choose that draw")
            if count == 0:
                effects = effects[1:]
        if (choice == "apply" and is_entry_exempt_draw_discard(continuation.effect)
                and not query.draw_permission(actor).allows_complete_draw(1)):
            raise SemanticChoiceError("The player can no longer legally choose that draw")
        if life_counter and choice == "apply":
            loss, counters = effects
            if not query.life_gain_permissions.allows_loss(loss["player"]):
                raise SemanticChoiceError("The targeted player can no longer lose life")
            if counters["card"] is None:
                effects = (loss,)
        if graveyard_life and choice == "apply" and not _can_choose_observed_life_loss(query, effects[0]):
            raise SemanticChoiceError("The original graveyard owner can no longer lose life")
        if shared_entrant_mana and effects[0]["amount"] == 0:
            effects = ()
        return SemanticChoiceCompletion(
            prepend_effects=effects if choice == "apply" else ()
        )


def _can_choose_observed_life_loss(query, loss):
    owner = loss["player"]
    return owner in query.active_seats and query.life_gain_permissions.allows_loss(owner)


def _prohibited_optional_library_search(effects,player,query):
    if len(effects)!=1 or effects[0].get('op')!='search':return False
    zone=effects[0].get('zone','library')
    if zone!='library' and zone!=('library',) and zone!=['library']:return False
    return not query.library_search_allowed(effects[0].get('searching_player') or player)


def _unavailable_optional_fixed_mill(effects, player, query):
    if len(effects) != 1:
        return False
    effect = effects[0]
    count = effect.get("count")
    return (effect.get("op") == "mill" and effect.get("player") == player
            and type(count) is int and count > len(query.library_refs(player, top_first=True)))


OPTIONAL_EFFECT_CHOICE_HANDLERS = (OptionalEffectHandler(),)


__all__ = ["OPTIONAL_EFFECT_CHOICE_HANDLERS", "OptionalEffectHandler"]
