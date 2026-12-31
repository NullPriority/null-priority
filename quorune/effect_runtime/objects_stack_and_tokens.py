from __future__ import annotations

from typing import Any, Mapping

from ..counter_placement import (
    CounterPlacementError,
    place_counters_on_controlled_subtype,
    place_counters_on_refs,
)
from ..counter_removal import (
    commit_counter_removal_effect,
    CounterRemoval,
    CounterRemovalError,
    plan_counter_removal_effect,
)
from ..continuous_effect_state import (
    create_resolution_continuous_effect,
    create_resolution_continuous_effect_components,
    resolution_effect_source,
)
from ..errors import GameRuleError
from ..saddle import SADDLE_OPERATION, apply_saddle_effect
from ..effect_contracts import effect_family_contract
from ..impulse_access import apply_single_card_cast_permission
from ..permanent_transform import commit_transform_batch
from ..delayed_object_actions import apply_delayed_object_action
from ..token_creation import TokenCreationError, create_token_batch
from .delayed_trigger_results import _apply_delayed_trigger
from ..rules.next_creature_cast_entry import OPERATION as CAST_ENTRY_COUNTER, apply_next_creature_cast_entry
from .owned_dispatch import apply_owned_effect
from .temporary_characteristic_effects import (
    _REASON_FIELD,
    _apply_add_subtype,
    _apply_add_subtype_until_end_of_turn,
    _apply_add_type,
    _apply_add_type_until_end_of_turn,
    _apply_add_types_until_end_of_turn,
    _apply_change_control_until_end_of_turn,
    _apply_copy_until_end_of_turn,
    _apply_grant_keyword_until_end_of_turn,
    _apply_modify_stats_until_end_of_turn,
    _apply_source_characteristics_until_end_of_turn,
    _commit_temporary_characteristic_effect,
    _commit_temporary_creature_copies,
    _log_temporary_copy,
    _record_temporary_copy,
)


OPERATIONS = effect_family_contract("objects-stack-and-tokens.v1").operations
VERSIONED_CHARACTERISTIC_OPERATION = "apply_source_characteristics_until_end_of_turn"


def _create_tokens_with_combat_effects(host, effect, *, actor, reason):
    from ..fixed_token_production import CREATED_TOKEN_HASTE_FIELD, created_token_keyword_grant
    from ..rules.token_creation_capability_shapes import created_token_haste_closure
    from ..token_creation import grant_haste_to_created_tokens
    from ..temporary_attack_requirement_model import CREATED_TOKEN_COMBAT_ATTACK_FIELD
    from ..rules.temporary_attack_requirements import authorize_created_token_combat_attack, commit_created_token_combat_attacks

    public = {key: value for key, value in effect.items() if key not in {"_runtime_source", "_replacement_selections"}}
    if public.get("controller") != actor:
        raise GameRuleError("The resolving controller must own the original token instruction")
    try:
        scoped = {**public, "controller": "$controller"}
        created_token_haste_closure(scoped)
        source = resolution_effect_source(host, effect)
        item = host.state.stack[-1] if host.state.stack else None
        if (item is None or item.ref != source.stack_ref or item.controller != actor
                or item.context.get("currently_resolving") is not True):
            raise ValueError("Created-token haste requires its resolving stack instruction")
        current_combat = CREATED_TOKEN_COMBAT_ATTACK_FIELD in scoped
        if current_combat:
            authorize_created_token_combat_attack(host, item, scoped)
        created = host.create_token(
            actor, name=public["name"], quantity=public["quantity"], characteristics=dict(public["characteristics"]),
            tapped=public.get("tapped", False), reason=reason,
            replacement_selections=tuple(effect.get("_replacement_selections") or ()),
        )
        if created:
            targets = tuple(host._resolve_object(actor, ref, zones={"battlefield"}) for ref in created)
            if CREATED_TOKEN_HASTE_FIELD in public:
                grant_haste_to_created_tokens(
                    host, source, targets, keywords=created_token_keyword_grant(public[CREATED_TOKEN_HASTE_FIELD]),
                )
            if current_combat:
                commit_created_token_combat_attacks(host, targets)
        return created
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def _apply_create_token(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.announced_token_sweep import TOKEN_SWEEP_FIELD
    from ..rules.linked_vehicle_token import FIELD as LINKED_VEHICLE_TOKEN, create_linked_vehicle_token

    if LINKED_VEHICLE_TOKEN in effect:
        return create_linked_vehicle_token(host, effect, actor=actor, reason=reason)
    if TOKEN_SWEEP_FIELD in effect:
        raise GameRuleError("A cast-X token sweep requires its trusted resolving spell")
    from ..fixed_token_production import CREATED_TOKEN_HASTE_FIELD
    from ..temporary_attack_requirement_model import CREATED_TOKEN_COMBAT_ATTACK_FIELD
    from ..reflexive_trigger_model import TOKEN_CREATION_REFLEXIVE_FIELD
    from ..rules.destroyed_creature_copy import COMMITTED_DEATH_COPY_FIELD, apply_committed_death_copy

    if COMMITTED_DEATH_COPY_FIELD in effect:
        return apply_committed_death_copy(host, effect, actor=actor, reason=reason)
    from ..rules.owner_departure_tokens import OWNER_DEPARTURE_TOKEN_FIELD, owner_departure_token_payload

    if OWNER_DEPARTURE_TOKEN_FIELD in effect:
        effect = owner_departure_token_payload(host, effect, actor=actor)
        if effect is None:
            return ()
    if (CREATED_TOKEN_HASTE_FIELD in effect or CREATED_TOKEN_COMBAT_ATTACK_FIELD in effect) and "token_cleanup" not in effect:
        return _create_tokens_with_combat_effects(host, effect, actor=actor, reason=reason)
    controller = str(effect.get("controller") or actor)
    reflexive = None
    if TOKEN_CREATION_REFLEXIVE_FIELD in effect:
        from ..rules.token_creation_reflexive import authorize_token_creation_reflexive

        reflexive = authorize_token_creation_reflexive(host, effect, actor=actor)
    if "target" in effect:
        allowed = {
            "op", "target", "name", "quantity", "characteristics", "tapped",
            "_replacement_selections", "_runtime_source", "reason",
        }
        if set(effect) - allowed:
            raise GameRuleError("Targeted token creation requires one fixed definition")
        controller = effect["target"]
        if type(controller) is not str or not controller:
            raise GameRuleError("Targeted token creation requires a player reference")
    if 'token_cleanup' in effect:
        from ..created_token_cleanup import apply_fixed_token_cleanup_creation
        try:return apply_fixed_token_cleanup_creation(host, effect, actor=actor, reason=reason)
        except (TypeError, ValueError, KeyError) as exc:raise GameRuleError(str(exc)) from exc
    from ..rules.attached_role_batch import ATTACHED_ROLE_BATCH_COMMIT, commit_attached_role_batch

    if ATTACHED_ROLE_BATCH_COMMIT in effect:
        return commit_attached_role_batch(host, effect, actor=actor, reason=reason)
    if '_role_order' in effect:
        from ..role_token_creation import create_ordered_role_token
        return create_ordered_role_token(host, effect, actor=actor, reason=reason)
    from ..rules.announced_artifact_copy import PAID_GRAVEYARD_COPY_FIELD, create_paid_graveyard_artifact_copies

    from ..rules import artifact_model_activation as model
    if model.FIELD in effect:
        return model.resolve(host, effect, actor=actor, reason=reason)
    from ..rules import imprint_tokens
    if imprint_tokens.FIELD in effect:
        return imprint_tokens.resolve(host, effect, actor=actor, reason=reason)
    if PAID_GRAVEYARD_COPY_FIELD in effect:
        return create_paid_graveyard_artifact_copies(host, effect, actor=actor, reason=reason)
    if "copy_spec" in effect:
        from ..token_copy_runtime import apply_copy_recipe
        from ..rules import gift_graveyard_spells as gift

        if gift.COPY_RECEIPT_FIELD in effect:
            try:
                reference = gift.gift_return_copy_reference(host, effect, actor)
            except (TypeError, ValueError, KeyError) as exc:
                raise GameRuleError(str(exc)) from exc
            return apply_copy_recipe(host, effect, actor=actor, reason=reason, bound_reference=reference) if reference else []
        return apply_copy_recipe(host, effect, actor=actor, reason=reason)
    from ..rad_counter_model import (
        TOTAL_RAD_COUNTERS_FIELD,
        total_rad_counters_for_state,
        validate_vault_12_chapter_2_token_effect,
    )

    if TOTAL_RAD_COUNTERS_FIELD in effect:
        try:
            validate_vault_12_chapter_2_token_effect(effect, actor=controller)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        live_count = total_rad_counters_for_state(host.state)
        if live_count == 0:
            return ()
        return host.create_token(
            controller,
            name=str(effect["name"]),
            quantity=live_count,
            tapped=False,
            characteristics=dict(effect.get("characteristics") or {}),
            reason=reason,
            replacement_selections=tuple(
                effect.get("_replacement_selections") or ()
            ),
        )
    if "_opponent_attack_treasure_context" in effect:
        from ..rules.opponent_attack_treasure_trigger import apply_opponent_attack_treasure_token

        treasure_ctx = effect["_opponent_attack_treasure_context"]
        return apply_opponent_attack_treasure_token(
            host,
            trigger_controller=treasure_ctx["trigger_controller"],
            attacking_player=treasure_ctx["attacking_player"],
            defender=treasure_ctx["defender"],
            reason=reason,
            replacement_selections=tuple(effect.get("_replacement_selections") or ()),
        ).created
    copy_source = effect.get("copy_of")
    token_name = (
        str(effect["name"])
        if "name" in effect
        else ("" if copy_source else "Token")
    )
    created = host.create_token(
        controller,
        name=token_name,
        quantity=int(effect.get("quantity", 1)),
        tapped=bool(effect.get("tapped", False)),
        attacking=effect.get("attacking"),
        copy_of=copy_source,
        characteristics=dict(effect.get("characteristics") or {}),
        temporary_keywords=list(effect.get("temporary_keywords") or []),
        # None means an omitted instruction to the internal planner. An
        # explicit unresolved recipient must never open a fresh choice.
        aura_target_ref=("" if "aura_target_ref" in effect and effect["aura_target_ref"] is None
                         else effect.get("aura_target_ref")),
        reason=reason,
        replacement_selections=tuple(
            effect.get("_replacement_selections") or ()
        ),
    )
    chars = effect.get("characteristics") or {}
    if (
        copy_source is None
        and token_name in {"Clue", "Clue Token"}
        and isinstance(chars, Mapping)
        and chars.get("activated_ability_profile") == "two_sac_draw_card_v1"
        and int(effect.get("quantity", 1)) >= 1
    ):
        _record_and_dispatch_investigate(
            host,
            controller=controller,
            count=int(effect.get("quantity", 1)),
            reason=reason,
        )
    if reflexive is not None:
        from ..rules.reflexive_triggers import enqueue_token_creation_reflexive
        from ..rules.token_creation_reflexive import committed_token_creation_triggers

        if committed_token_creation_triggers(host, reflexive[1], created, creator=actor):
            enqueue_token_creation_reflexive(host, *reflexive)
    return created


def _record_and_dispatch_investigate(
    host: Any,
    *,
    controller: str,
    count: int,
    reason: str,
) -> None:
    """Record per-turn investigate actions and emit ``keyword_action.investigate`` triggers."""
    from ..trigger_processing import enqueue_trigger_batch

    player = host.state.players.get(controller)
    if player is None:
        return
    tracker = player.stats.setdefault("investigated_count_by_turn", {})
    turn_key = str(host.state.turn_sequence)
    trigger_batch: list[Any] = []
    for _ in range(count):
        previous = int(tracker.get(turn_key, 0))
        tracker[turn_key] = previous + 1
        host._dispatch_semantic_event(
            "keyword_action.investigate",
            {
                "player": controller,
                "controller": controller,
                "first_time_this_turn": previous == 0,
                "investigated_count_before": previous,
                "investigated_count_after": previous + 1,
                "reason": reason,
            },
            trigger_batch=trigger_batch,
        )
    if trigger_batch:
        enqueue_trigger_batch(host, trigger_batch)


def _apply_create_token_batch(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..token_copy_recipes import TOKEN_COPY_BATCH_FIELD, TokenCopyRecipeError

    try:
        if TOKEN_COPY_BATCH_FIELD in effect:
            from ..token_copy_runtime import apply_copy_batch

            return apply_copy_batch(host, effect, actor=actor, reason=reason)
        return create_token_batch(
            host,
            str(effect.get("controller") or actor),
            tokens=effect.get("tokens"),
            reason=reason,
            replacement_selections=tuple(
                effect.get("_replacement_selections") or ()
            ),
        )
    except (TokenCreationError, TokenCopyRecipeError) as exc:
        raise GameRuleError(str(exc)) from exc



def _apply_create_token_if_no_controlled_subtype(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    controller = str(effect.get("controller") or actor)
    subtype = str(effect.get("subtype") or "").casefold()
    if not subtype:
        raise GameRuleError(
            "Conditional token effect requires a subtype"
        )
    if any(
        host.state.cards[object_id].controller == controller
        and subtype
        in host._type_parts(
            str(
                host._effective_card_data(object_id).get(
                    "type_line"
                )
                or ""
            )
        )[1]
        for object_id in host.state.players[
            controller
        ].zones["battlefield"]
    ):
        return []
    return host.create_token(
        controller,
        name=str(effect.get("name") or subtype.title()),
        quantity=int(effect.get("quantity", 1)),
        tapped=bool(effect.get("tapped", False)),
        characteristics=dict(
            effect.get("characteristics") or {}
        ),
        reason=reason,
    )



def _apply_grant_play_without_mana_cost(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.void_counter_play import GRANT_FIELD

    if GRANT_FIELD in effect:
        from ..impulse_access import grant_void_counter_play_permission

        return grant_void_counter_play_permission(host, effect, actor=actor, reason=reason)
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"exile"},
    )
    if card.owner == actor:
        raise GameRuleError(
            "Dauthi Voidwalker can choose only a card an opponent owns"
        )
    if int(card.counters.get("void", 0)) <= 0:
        raise GameRuleError(
            "The chosen exiled card does not have a void counter"
        )
    card.annotations["temporary_play_permission"] = {
        "player": actor,
        "zone": "exile",
        "turn_sequence": host.state.turn_sequence,
        "without_mana_cost": True,
        "allow_land": True,
        "allow_spell": True,
        "source": str(effect.get("source") or ""),
    }
    host._log(
        actor,
        "permission.play",
        (
            f"{actor} may play {card.ref} from exile this turn "
            "without paying its mana cost."
        ),
        {
            "player": actor,
            "object": card.ref,
            "zone": "exile",
            "turn_sequence": host.state.turn_sequence,
            "without_mana_cost": True,
            "reason": reason,
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[actor],
    )
    return card.ref



def _apply_grant_cast_permission(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.opponent_total_free_cast import GRANT_FIELD as OPPONENT_TOTAL_GRANT, grant_scan_permissions
    from ..rules import opponent_nonland_permission as targeted_nonland
    from ..rules.token_attack_play import GRANT as TOKEN_ATTACK_GRANT, grant as grant_token_attack_play

    if "type_exile_receipt" in effect:
        from ..rules.casting.type_cast_grant import apply_receipt
        return apply_receipt(host, actor, effect)
    if TOKEN_ATTACK_GRANT in effect:
        return grant_token_attack_play(host, effect, actor=actor, reason=reason)
    if OPPONENT_TOTAL_GRANT in effect:
        return grant_scan_permissions(host,effect,actor=actor,reason=reason)
    if targeted_nonland.GRANT in effect:
        return targeted_nonland.grant(host, effect, actor=actor, reason=reason)
    from ..fixed_top_exile import CHOSEN_IMPULSE_GRANT_FIELD
    from ..impulse_access import apply_chosen_impulse_access
    from ..rules.temporary_cast_timing import TEMPORARY_CAST_TIMING_FIELD, apply_temporary_cast_timing
    from ..rules.land_play_permissions import TURN_LAND_PLAY_ALLOWANCE_FIELD, grant_turn_land_plays
    from ..rules.library_top_turn_life_play import (
        LIBRARY_TOP_LIFE_PLAY_TURN_FIELD, grant_library_top_life_play_turn,
    )

    if LIBRARY_TOP_LIFE_PLAY_TURN_FIELD in effect:
        return grant_library_top_life_play_turn(host, effect, actor=actor, reason=reason)

    from ..rules.resolved_graveyard_creature_cast import FIELD as GRAVEYARD_CREATURE_CAST_FIELD, grant_one_graveyard_creature_cast
    from ..rules import linked_death_cast

    if linked_death_cast.FIELD in effect:
        return linked_death_cast.resolve(host, effect, actor=actor, reason=reason)
    if GRAVEYARD_CREATURE_CAST_FIELD in effect:
        return grant_one_graveyard_creature_cast(host, effect, actor=actor, reason=reason)
    if TURN_LAND_PLAY_ALLOWANCE_FIELD in effect:
        return grant_turn_land_plays(host, effect, actor=actor, reason=reason)
    if CHOSEN_IMPULSE_GRANT_FIELD in effect:
        return apply_chosen_impulse_access(host, effect, actor=actor, reason=reason)
    from ..rules.controller_hand_exile import OWNED_EXILE_PLAY_BATCH, grant_hand_exile_play

    if OWNED_EXILE_PLAY_BATCH in effect:
        return grant_hand_exile_play(host, effect, actor)
    if TEMPORARY_CAST_TIMING_FIELD in effect:
        return apply_temporary_cast_timing(host, effect, actor=actor, reason=reason)
    from ..rules.loyalty_graveyard_cast import LOYALTY_GRAVEYARD_CAST_FIELD, grant_loyalty_graveyard_cast_permission

    if LOYALTY_GRAVEYARD_CAST_FIELD in effect:
        return grant_loyalty_graveyard_cast_permission(host, effect, actor=actor, reason=reason)
    return apply_single_card_cast_permission(host, effect, actor=actor, reason=reason)




def _apply_counter(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.overseer_vault_76 import (
        OVERSEER_COMBAT_FIELD,
        OVERSEER_REFLEXIVE_EFFECT_FIELD,
        apply_overseer_effect,
    )

    if OVERSEER_COMBAT_FIELD in effect or OVERSEER_REFLEXIVE_EFFECT_FIELD in effect:
        return apply_overseer_effect(host, effect, actor=actor, operation=operation, reason=reason)
    op = operation
    card = host._resolve_object(actor, str(effect["card"]), zones={"battlefield"})
    name = str(effect.get("counter") or "+1/+1")
    delta = int(effect.get("delta", 1))
    if delta > 0:
        try:
            results = place_counters_on_refs(
                host,
                actor=actor,
                object_refs=(card.ref,),
                counter_name=name,
                amount=delta,
                selections=tuple(
                    effect.get("_replacement_selections") or ()
                ),
                reason=reason,
                source_ref=str(effect.get("source") or "") or None,
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        return results[0].after
    try:
        result = commit_counter_removal_effect(
            host,
            plan_counter_removal_effect(
                host,
                CounterRemoval(
                    object_id=card.object_id,
                    counter_name=name,
                    amount=-delta,
                    expected_zone="battlefield",
                    expected_logical_object_id=card.logical_object_id,
                ),
            ),
        )
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(
        actor,
        "permanent.counter",
        f"{card.ref} {name} changed by {-result.removed}.",
        {
            "object": card.ref,
            "counter": result.counter_name,
            "requested_delta": delta,
            "delta": -result.removed,
            "before": result.before,
            "after": result.after,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    if (
        result.counter_name == "defense"
        and result.before > 0
        and result.after == 0
    ):
        host._queue_siege_defeated_trigger(card)
    return result.after



def _apply_counter_all_subtype(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    from ..rules import query_counter_placement

    if query_counter_placement.QUERY_COUNTER_FIELD in effect:
        return query_counter_placement.apply_query_counter_placement(
            host, effect, actor=actor, operation=operation, reason=reason,
        )
    seat = str(effect.get("player") or actor)
    subtype = str(effect.get("subtype") or "").casefold()
    counter_name = str(effect.get("counter") or "+1/+1")
    amount = int(effect.get("amount", 1))
    try:
        results = place_counters_on_controlled_subtype(
            host,
            actor=actor,
            controller=seat,
            subtype=subtype,
            counter_name=counter_name,
            amount=amount,
            selections=tuple(
                effect.get("_replacement_selections") or ()
            ),
            reason=reason,
            source_ref=str(effect.get("source") or "") or None,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    return [
        host.state.cards[result.object_id].ref
        for result in results
    ]



def _apply_look_top(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    seat = str(effect.get("player") or actor)
    viewer = str(effect.get("viewer") or actor)
    host._require_seat(seat, in_game=True)
    host._require_seat(viewer, in_game=True)
    try:
        count = int(effect.get("count", 1))
    except (TypeError, ValueError) as exc:
        raise GameRuleError(
            "Library look count must be an integer"
        ) from exc
    if count < 0:
        raise GameRuleError(
            "Library look count cannot be negative"
        )
    library = host.state.players[seat].zones["library"]
    ids = (
        list(reversed(library[-count:]))
        if count
        else []
    )
    for oid in ids:
        card = host.state.cards[oid]
        card.known_to = sorted(set(card.known_to).union({viewer}))
    host._log(actor, "library.look", f"{viewer} looked at the top {len(ids)} card(s) of {seat}'s library.", {"player": seat, "count": len(ids)}, visibility=[viewer, "analyst"], importance=1, changed_objects=ids)
    return [host.state.cards[oid].ref for oid in ids]



def _apply_reorder_top(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    seat = str(effect.get("player") or actor)
    viewer = str(effect.get("viewer") or actor)
    host._require_seat(seat, in_game=True)
    host._require_seat(viewer, in_game=True)
    values = list(effect.get("cards") or [])  # top-first
    ids = [host._resolve_object(viewer, str(value), zones={"library"}).object_id for value in values]
    library = host.state.players[seat].zones["library"]
    if len(ids) != len(set(ids)):
        raise GameRuleError(
            "The same library card cannot be reordered twice"
        )
    current_top = (
        list(reversed(library[-len(ids):]))
        if ids
        else []
    )
    if (
        set(ids) != set(current_top)
        or any(
            viewer not in host.state.cards[oid].known_to
            for oid in ids
        )
    ):
        raise GameRuleError(
            "Can only reorder the exact known cards currently on top"
        )
    for oid in ids:
        library.remove(oid)
    # Internal library order stores top at the end.
    library.extend(reversed(ids))
    host._log(actor, "library.reorder", f"{viewer} reordered {len(ids)} known top cards.", {"count": len(ids)}, visibility=[viewer, "analyst"], importance=1, changed_objects=ids)
    return [host.state.cards[oid].ref for oid in ids]



def _apply_change_control(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    card = host._resolve_object(actor, str(effect["card"]), zones={"battlefield"})
    host.change_control(card.object_id, str(effect["controller"]), reason=reason)
    return card.ref



def _apply_note(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    host._log(actor, "rules.note", str(effect.get("text") or ""), {"reason": reason}, visibility=["arbiter", "analyst"], importance=0)
    return None


def _apply_transform(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.paid_noncreature_counter_transform import THRESHOLD_FIELD, paid_cast_source_threshold_holds
    from ..rules.subtype_transform import SUBTYPE_TRANSFORM_VERSION, apply_subtype_transform
    if SUBTYPE_TRANSFORM_VERSION in effect:
        return apply_subtype_transform(host, effect, actor=actor, reason=reason)
    op = operation
    allowed = {
        "op",
        "card",
        "expected_transform_count",
        THRESHOLD_FIELD,
        "end_step_reward_counter_threshold",
        "reason",
        "_runtime_source",
    }
    if set(effect) - allowed:
        raise GameRuleError("Transform effect has unknown fields")
    value = effect.get("card")
    if not value:
        return None
    expected = effect.get("expected_transform_count")
    if type(expected) is not int or expected < 0:
        raise GameRuleError(
            "Triggered transform requires its nonnegative source snapshot"
        )
    try:
        card = host._resolve_object(
            actor,
            str(value),
            zones={"battlefield"},
        )
    except GameRuleError:
        return None
    runtime_source = effect.get("_runtime_source")
    if not isinstance(runtime_source, Mapping) or (
        runtime_source.get("object_id") != card.object_id
        or runtime_source.get("logical_object_id") != card.logical_object_id
    ):
        return None
    if THRESHOLD_FIELD in effect:
        try:
            if not paid_cast_source_threshold_holds(effect[THRESHOLD_FIELD], card):
                return None
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if "end_step_reward_counter_threshold" in effect:
        from ..native_rules import native

        if not native.end_step_reward_threshold_holds(card, effect["end_step_reward_counter_threshold"]):
            return None
    results = commit_transform_batch(
        host,
        (card,),
        reason=reason,
        day_night_instruction=False,
        expected_transform_counts={card.object_id: expected},
    )
    return results[0].card_ref if results else None


def _apply_turn_face_up(host,effect,**context):
    from .face_up import apply_targeted_face_up
    return apply_targeted_face_up(host,effect,**context)



def _apply_phase_out(host, effect, **context):
    from ..phasing import apply_phase_out_effect
    return apply_phase_out_effect(host, effect, **context)


def _apply_additional_loyalty(host, effect, *, actor, operation, reason):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..loyalty_permission_history import record_additional_loyalty_grant
    from ..rules.loyalty_permission_programs import is_closed_additional_loyalty_program, validate_bound_additional_loyalty

    try:
        validate_bound_additional_loyalty(effect, actor)
        origin = ResolutionEffectSource.from_effect(effect)
        item = next((entry for entry in host.state.stack if entry.ref == origin.stack_ref), None)
        if (item is None or item.controller != actor or item.kind not in {"activated_ability", "activated_ability_copy"}
                or not item.context.get("currently_resolving")):
            raise ValueError("Additional loyalty requires the resolving activated ability")
        program = host.semantics.get(item.semantic_key)
        if (program is None or not is_closed_additional_loyalty_program(program)
                or not host.semantic_program_is_current_trusted(program)):
            raise ValueError("Additional loyalty requires a current complete program")
        record_additional_loyalty_grant(host, actor, item.ref)
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc


def _apply_text_exchange(host, effect, *, actor, operation, reason):
    from ..rules.text_box_exchange import execute_text_box_exchange
    from ..text_box_exchange_model import TextBoxExchangeIntent

    try:
        bound = TextBoxExchangeIntent.from_commit(effect, actor=actor, operation=operation)
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError("Invalid text exchange commitment") from exc
    return execute_text_box_exchange(host, bound)


HANDLERS = {
    "exchange_text_boxes_duration": _apply_text_exchange,
    "grant_additional_planeswalker_loyalty_use": _apply_additional_loyalty,
    'phase_out_permanent': _apply_phase_out,
    'turn_face_up': _apply_turn_face_up,
    'add_subtype': _apply_add_subtype,
    'add_subtype_until_end_of_turn': _apply_add_subtype_until_end_of_turn,
    'add_type': _apply_add_type,
    'add_type_until_end_of_turn': _apply_add_type_until_end_of_turn,
    'add_types_until_end_of_turn': _apply_add_types_until_end_of_turn,
    SADDLE_OPERATION: apply_saddle_effect,
    'apply_source_characteristics_until_end_of_turn': _apply_source_characteristics_until_end_of_turn,
    'change_control': _apply_change_control,
    'change_control_until_end_of_turn': _apply_change_control_until_end_of_turn,
    'copy_until_end_of_turn': _apply_copy_until_end_of_turn,
    'counter': _apply_counter,
    'counter_all_subtype': _apply_counter_all_subtype,
    'create_token': _apply_create_token,
    'create_token_batch': _apply_create_token_batch,
    'create_token_if_no_controlled_subtype': _apply_create_token_if_no_controlled_subtype,
    'delayed_trigger': _apply_delayed_trigger,
    CAST_ENTRY_COUNTER: apply_next_creature_cast_entry,
    __import__("quorune.rules.summon_brynhildr", fromlist=("BRYNHILDR_CH1_OPERATION")).BRYNHILDR_CH1_OPERATION:
        __import__("quorune.rules.summon_brynhildr", fromlist=("apply_brynhildr_exile_top")).apply_brynhildr_exile_top,
    __import__("quorune.rules.summon_brynhildr", fromlist=("BRYNHILDR_HASTE_OPERATION")).BRYNHILDR_HASTE_OPERATION:
        __import__("quorune.rules.summon_brynhildr", fromlist=("apply_next_creature_cast_haste")).apply_next_creature_cast_haste,
    'schedule_fixed_object_action': apply_delayed_object_action,
    'resolve_fixed_object_action': apply_delayed_object_action,
    'grant_cast_permission': _apply_grant_cast_permission,
    'grant_keyword_until_end_of_turn': _apply_grant_keyword_until_end_of_turn,
    'grant_play_without_mana_cost': _apply_grant_play_without_mana_cost,
    'look_top': _apply_look_top,
    'modify_stats_until_end_of_turn': _apply_modify_stats_until_end_of_turn,
    'note': _apply_note,
    'reorder_top': _apply_reorder_top,
    'transform': _apply_transform,
    'player_draw_mana_tax': __import__("quorune.rules.player_draw_mana_tax", fromlist=("apply_draw_mana_tax",)).apply_draw_mana_tax,
    'etb_mana_spent_graveyard_return': __import__("quorune.rules.etb_mana_spent_return", fromlist=("apply_etb_mana_spent_return",)).apply_etb_mana_spent_return,
    **__import__("quorune.rules.ashling_the_limitless", fromlist=("ASHLING_EFFECT_HANDLERS",)).ASHLING_EFFECT_HANDLERS,
    **__import__("quorune.rules.unbound_flourishing", fromlist=("UNBOUND_FLOURISHING_EFFECT_HANDLERS",)).UNBOUND_FLOURISHING_EFFECT_HANDLERS,
}


def apply_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    if operation == VERSIONED_CHARACTERISTIC_OPERATION:
        from .characteristic_version_dispatch import apply_versioned_characteristic_effect

        handled, result = apply_versioned_characteristic_effect(host, effect, actor=actor, reason=reason)
        if handled:
            return result
    return apply_owned_effect(HANDLERS, host, effect, actor=actor, operation=operation, reason=reason)
