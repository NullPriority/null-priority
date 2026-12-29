from __future__ import annotations

from typing import Any, Mapping

from .context import SemanticNodeError
from .stack_instruction_preparation import prepare_source_bound_resolution


def prepare_pre_binding_stack_effect(
    host,
    item,
    raw_effect: Mapping[str, Any],
    instruction_pointer: int,
) -> tuple[bool, Any]:
    """Run source-bound and pre-event bindings before resolving effect values."""
    from ..rules import sacrifice_power_emblem

    if sacrifice_power_emblem.uses_effect(raw_effect):
        try:
            return True, sacrifice_power_emblem.bind(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..chosen_attack_turn_model import DESTROY as DESTROY_CHOSEN_NONATTACKERS
    if raw_effect.get("op") == DESTROY_CHOSEN_NONATTACKERS:
        from ..rules.chosen_attack_turn import resolve_chosen_nonattackers

        return True, resolve_chosen_nonattackers(host, item, raw_effect)
    handled, bound = prepare_source_bound_resolution(host, item, raw_effect, instruction_pointer)
    if handled:
        return True, bound
    from ..rules.linked_exile_owner_tokens import FIELD as LINKED_EXILE_OWNER_TOKEN_FIELD

    if LINKED_EXILE_OWNER_TOKEN_FIELD in raw_effect:
        from ..rules.linked_exile_owner_tokens import bind_linked_exile_owner_tokens

        try:
            return True, bind_linked_exile_owner_tokens(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.currency_converter_linked import (
        SPEND_OP as LINKED_DISCARD_SPEND_OP,
        bind_linked_discard_exile_source,
        bind_linked_discard_spend,
        uses_linked_discard_exile,
    )

    if raw_effect.get("op") == LINKED_DISCARD_SPEND_OP:
        try:
            return True, bind_linked_discard_spend(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if uses_linked_discard_exile(raw_effect):
        try:
            raw_effect = bind_linked_discard_exile_source(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..scheduled_player import scheduled_player_instruction_is_impossible
    from ..rules.event_outcome_shapes import cast_event_token_recipient_has_left_game
    from ..end_combat_counterpart_model import END_COMBAT_COUNTERPART_FIELD
    from ..rules.post_exchange_token import POST_EXCHANGE_TOKEN_VERSION_FIELD, bind_post_exchange_token
    from ..fixed_effect_payment import EQUIPPED_DEATH_LIFE_DRAW_FIELD, bind_equipped_death_life_draw

    if EQUIPPED_DEATH_LIFE_DRAW_FIELD in raw_effect:
        try:
            return True, bind_equipped_death_life_draw(item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if POST_EXCHANGE_TOKEN_VERSION_FIELD in raw_effect:
        try:
            return True, bind_post_exchange_token(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if END_COMBAT_COUNTERPART_FIELD in raw_effect:
        from ..end_combat_counterpart_runtime import bind_end_combat_counterpart_result

        try:
            return True, bind_end_combat_counterpart_result(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    if cast_event_token_recipient_has_left_game(host, item, raw_effect):
        return True, None
    from ..rules.first_main_named_copy import FIELD as FIRST_MAIN_COPY_FIELD, bind_effect as bind_first_main_copy

    if FIRST_MAIN_COPY_FIELD in raw_effect:
        try:
            raw_effect = bind_first_main_copy(item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if raw_effect is None:
            return True, None
    from ..rules.combat_source_power_subtype import (
        FIELD as OPTIONAL_POWER_SUBTYPE_FIELD,
        bind_effect as bind_optional_power_subtype,
    )
    if OPTIONAL_POWER_SUBTYPE_FIELD in raw_effect:
        try:
            raw_effect = bind_optional_power_subtype(item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if raw_effect is None:
            return True, None
    if 'optional_target_result' in raw_effect:
        from ..rules.optional_target_results import bind_optional_target_result
        try:
            raw_effect = bind_optional_target_result(raw_effect, item.targets)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if raw_effect is None:
            return True, None

    if scheduled_player_instruction_is_impossible(host, item, raw_effect):
        host._log(
            item.controller, 'effect.player.skipped',
            f'Skipped a part of {item.ref} for a player who left the game.',
            {'stack': item.ref, 'operation': raw_effect.get('op'),
             'player': item.context['player'], 'reason': 'scheduled_player_departed'},
            importance=1,
        )
        return True, None

    from ..rules.reanimation_followup import bind_returned_creature_counter_subjects

    try:
        raw_effect = bind_returned_creature_counter_subjects(host, raw_effect)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if raw_effect is None:
        return True, None
    return False, raw_effect


def prepare_post_binding_stack_effect(
    host,
    scoped_item,
    raw_effect: Mapping[str, Any],
    bound_effect: Mapping[str, Any],
) -> tuple[bool, Any]:
    """Normalize and bind resolved effect payloads before finalization."""
    from ..card_overrides import normalize_game_record_v3_effect
    from ..rules.entry_return_payment import ENTRY_RETURN_PAYMENT_VERSION_FIELD, bind_checked_entry_return_payment
    from ..stack_counter import bind_conditional_stack_counter

    effect = normalize_game_record_v3_effect(bound_effect)
    if raw_effect.get("op") == "choose_option":
        from .tap_state_handlers import bind_optional_equipped_tap_state

        effect = bind_optional_equipped_tap_state(host.state, raw_effect, effect)
        if effect is None:
            return True, None
    from ..rules.attacking_entry_copy import materialize_copy, uses_copy

    if uses_copy(raw_effect):
        # Populate already chose a token at resolution. The destination handler
        # validates its incarnation at preparation and again at completion.
        # Only the targeted entry copy needs an attacking target snapshot.
        if raw_effect.get("token_entry_version") == 7 and "populate_identity" in raw_effect:
            return True, effect
        try:
            return True, materialize_copy(host, scoped_item, raw_effect, effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from .fixed_target_set_handlers import bind_revalidated_tap_target_cards

    effect = bind_revalidated_tap_target_cards(scoped_item, raw_effect, effect)
    from ..counter_placement_sets import bind_counter_receipt_source_exclusion
    from ..rules.affected_player_discard_capability_shapes import bind_equipped_damage_discard_player
    from ..rules.conditional_target_preparation import bind_resolution_target_color
    from ..rules.entry_x_support import entry_x_support_has_no_targets

    try:
        if entry_x_support_has_no_targets(scoped_item, raw_effect, effect):
            return True, None
        effect = bind_counter_receipt_source_exclusion(
            host, scoped_item, bind_equipped_damage_discard_player(host.state, raw_effect, effect),
        )
        if effect is not None:
            effect = bind_resolution_target_color(host, scoped_item, raw_effect, effect)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if effect is None:
        return True, None
    from ..rules.temporary_copy_subject import REVEALED_TOP_COPY_OPERATION, bind_revealed_top_copy

    if effect.get("op") == REVEALED_TOP_COPY_OPERATION:
        try:
            return True, bind_revealed_top_copy(host, scoped_item, raw_effect, effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.temporary_occurrence_copy import TEMPORARY_OCCURRENCE_COPY_OPERATION, bind_temporary_occurrence_copy
    if effect.get("op") == TEMPORARY_OCCURRENCE_COPY_OPERATION:
        try:
            return True, bind_temporary_occurrence_copy(host, scoped_item, raw_effect, effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..source_tap_effect import OPTIONAL_SOURCE_CONTROL_UNTAP_VERSION, SOURCE_CONTROL_UNTAP_FIELD

    if (effect.get("op") == "tap" and raw_effect.get(SOURCE_CONTROL_UNTAP_FIELD) == OPTIONAL_SOURCE_CONTROL_UNTAP_VERSION
            and effect.get("card") is None):
        return True, None
    effect = bind_conditional_stack_counter(host, scoped_item, raw_effect, effect)
    if effect is None:
        return True, None
    if ENTRY_RETURN_PAYMENT_VERSION_FIELD in raw_effect:
        effect = bind_checked_entry_return_payment(host, scoped_item, raw_effect, effect)
    from ..rules.animate_land_source_power import (
        FIELD as ANIMATE_LAND_POWER_FIELD,
        bind_animate_land_source_power,
    )
    if ANIMATE_LAND_POWER_FIELD in raw_effect:
        try:
            effect = bind_animate_land_source_power(host, scoped_item, effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    return False, effect
