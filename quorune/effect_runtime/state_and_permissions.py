from __future__ import annotations
from ..next_spell_costs import apply_next_spell_cost_reduction

from typing import Any, Callable, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import PERMANENT_TYPES

from ..counter_placement import CounterPlacementError, place_counters_on_refs
from ..errors import GameRuleError
from ..effect_contracts import effect_family_contract
from ..model import GoadDesignation
from ..concealed_linked_cast_model import EXILE as CONCEALED_EXILE
from ..rules.concealed_linked_cast import apply_exile as apply_concealed_exile
from ..rules.controller_private_top_exile_model import CONTROLLER_PRIVATE_TOP_EXILE_OPERATION, EACH_PRIVATE_TOP_OPERATION
from ..rules.private_opponent_top_exile import apply_controller_private_top_exile
from ..opponent_library_exile import apply_each_opponent_top_exile, apply_opponent_library_exile_play
from ..rules.target_graveyard_escape import apply_target_graveyard_escape
from ..rules.target_graveyard_flashback import apply_graveyard_flashback_set, apply_target_graveyard_flashback
from ..rules.owned_graveyard_turn_play import apply_owned_graveyard_turn_play
from ..opponent_library_exile_model import EACH_OPPONENT_TOP_EXILE_OPERATION, OPPONENT_LIBRARY_EXILE_PLAY_OPERATION
from ..permanent_designations import (
    AdvanceClassLevelRequest,
    PermanentDesignationError,
    advance_class_level,
)
from ..semantic_runtime.combat_metadata import active_goading_players
from ..trigger_processing import schedule_delayed_trigger
from .all_player_turn_rules import apply_all_player_turn_rule
from .player_speed import apply_speed_increase
from .turn_creature_target_prohibition import apply_turn_creature_target_prohibition


OPERATIONS = effect_family_contract("state-and-permissions.v1").operations
_REASON_FIELD = "reason"


def _apply_gain_class_level(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    del operation
    allowed = {"op", "card", "level", "reason", "_runtime_source"}
    if set(effect) - allowed or not {"op", "card", "level"}.issubset(effect):
        raise GameRuleError("Class level effect has an invalid shape")
    level = effect.get("level")
    if type(level) is not int or level not in {2, 3}:
        raise GameRuleError("Class level effect requires level 2 or 3")
    try:
        card = host._resolve_object(
            actor,
            str(effect.get("card") or ""),
            zones={"battlefield"},
        )
    except GameRuleError:
        return None
    runtime_source = effect.get("_runtime_source")
    if not isinstance(runtime_source, Mapping) or (
        runtime_source.get("object_id") != card.object_id
        or runtime_source.get("logical_object_id") != card.logical_object_id
        or runtime_source.get("card_ref") != card.ref
    ):
        return None
    try:
        return advance_class_level(
            host,
            AdvanceClassLevelRequest(
                object_id=card.object_id,
                object_ref=card.ref,
                logical_object_id=card.logical_object_id,
                level=level,
                actor=actor,
                reason=reason,
            ),
        )
    except PermanentDesignationError as exc:
        raise GameRuleError(str(exc)) from exc


def _apply_goad(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    host._require_seat(actor, in_game=True)
    from ..goad_instruction import WATCHED_COMBAT_DRAW_FIELD
    if "attack_history_targets" in effect:
        refs = effect.get("cards")
        if (set(effect) - {"reason", "_runtime_source"} != {"op", "cards", "attack_history_targets"}
                or type(effect["attack_history_targets"]) is not int or effect["attack_history_targets"] != 1
                or not isinstance(refs, (list, tuple)) or any(type(r) is not str or not r for r in refs)
                or len(set(refs)) != len(refs)):
            raise GameRuleError("Malformed attack trigger goad targets")
        for ref in refs:
            _apply_goad(host, {"op": "goad", "card": ref}, actor=actor, operation=operation, reason=reason)
        return tuple(refs)
    if WATCHED_COMBAT_DRAW_FIELD in effect:
        from ..rules.temporary_attack_requirements import resolve_watched_goad_chapter
        try:
            return resolve_watched_goad_chapter(host, effect, actor=actor, reason=reason,
                goad=lambda ref: _apply_goad(host, {"op": "goad", "card": ref}, actor=actor, operation=operation, reason=reason))
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if "schema_version" in effect:
        from ..goad_instruction import GOAD_BLOCK_PROHIBITION_VERSION, resolve_fixed_goad_refs
        try:
            instruction={key:value for key,value in effect.items() if key!='_runtime_source'}
            refs=resolve_fixed_goad_refs(host,instruction,actor=actor)
        except (ValueError,TypeError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
        if effect["schema_version"] == GOAD_BLOCK_PROHIBITION_VERSION:
            from .declaration_effects import commit_goad_snapshot_block_prohibition

            subjects = tuple(host._resolve_object(actor, ref, zones={"battlefield"}) for ref in refs)
        else:
            subjects = ()
        for ref in refs:
            _apply_goad(host,{'op':'goad','card':ref},actor=actor,operation=operation,reason=reason)
        if subjects:
            commit_goad_snapshot_block_prohibition(host, effect, subjects, actor=actor, reason=reason)
        return refs
    card = host._resolve_object(
        actor,
        str(effect["card"]),
        zones={"battlefield"},
    )
    card_types, _, _ = host._type_parts(
        str(host._effective_card_data(card).get("type_line") or "")
    )
    if "creature" not in card_types:
        raise GameRuleError("Only a creature can be goaded")
    prohibition = host._goad_prohibition_source(card)
    if prohibition is not None:
        host._log(
            actor,
            "permanent.goad.prevented",
            f"{card.ref} can't be goaded.",
            {
                "object": card.ref,
                "player": actor,
                "source": prohibition.ref,
                "reason": reason,
            },
            importance=1,
        )
        return card.ref
    if actor in active_goading_players(host, card):
        host._log(
            actor,
            "permanent.goad.redundant",
            f"{card.ref} was already goaded by {actor}.",
            {
                "object": card.ref,
                "player": actor,
                "reason": reason,
            },
            importance=1,
        )
        return card.ref
    designation = GoadDesignation(
        player=actor,
        expires_at_turns_begun=(
            host.state.players[actor].turns_begun + 1
        ),
        created_turn_sequence=host.state.turn_sequence,
    )
    card.goaded_by.append(designation)
    host._log(
        actor,
        "permanent.goad",
        f"{card.ref} was goaded by {actor}.",
        {
            "object": card.ref,
            "player": actor,
            "expires_at_turns_begun": (
                designation.expires_at_turns_begun
            ),
            _REASON_FIELD: reason,
        },
        importance=2,
        changed_objects=[card.object_id],
    )
    return card.ref



def _apply_protect_stack_spell_from_counter(host, effect, *, actor, operation, reason):
    from ..rules.target_spell_counter_protection import apply_target_spell_counter_protection

    return apply_target_spell_counter_protection(host, effect, actor=actor, reason=reason)


def _apply_next_spell_improvise_or_next_spell_uncounterable(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.next_cast_counter_protection import is_versioned_next_cast_protection

    if is_versioned_next_cast_protection(effect):
        return _apply_next_cast_protection(host, effect, actor=actor, reason=reason)
    op = operation
    seat = str(effect.get("player") or actor)
    host.state.players[seat].stats[op] = True
    host._log(
        actor,
        "effect.next_spell",
        (
            f"{seat}'s next spell has "
            + (
                "improvise."
                if op == "next_spell_improvise"
                else "can't be countered."
            )
        ),
        {"player": seat, "effect": op, "reason": reason},
        importance=1,
        changed_players=[seat],
    )
    return True


def _apply_next_cast_protection(host, effect, *, actor, reason):
    from ..rules.next_cast_counter_protection import grant_next_cast_protection, next_cast_protection_effect_scope

    if actor not in host.active_seats:
        raise GameRuleError("Next-cast protection requires the active ability controller")
    try:
        scope = next_cast_protection_effect_scope({key: value for key, value in effect.items()
            if key not in {"reason", "_runtime_source"}}, actor=actor)
        grant_next_cast_protection(host.state.players[actor].stats, host.state.turn_sequence, scope)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(actor, "effect.next_cast_counter_protection", f"{actor} gains next-spell counter protection.",
        {"player": actor, "scope": scope.value, "reason": reason}, importance=1, changed_players=[actor])
    return True


def _apply_next_spell_payment(host, effect, *, actor, operation, reason):
    from ..rules.next_spell_payment import grant_next_spell_payment, next_spell_payment_kind

    if actor not in host.active_seats:
        raise GameRuleError("Next spell payment requires the active ability controller")
    try:
        kind = next_spell_payment_kind({key: value for key, value in effect.items()
                                        if key not in {"reason", "_runtime_source"}}, actor=actor)
        grant_next_spell_payment(host.state.players[actor].stats, host.state.turn_sequence, kind)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(actor, "effect.next_spell_payment", f"{actor}'s next spell has {kind}.",
              {"player": actor, "payment": kind, "reason": reason}, importance=1, changed_players=[actor])
    return True



def _apply_cast_cascade_grant(host, effect, *, actor, operation, reason):
    from ..rules.cast_cascade_grants import cast_cascade_effect_scopes, grant_cast_cascade

    if actor not in host.active_seats:
        raise GameRuleError("Temporary Cascade requires the active ability controller")
    try:
        scopes = cast_cascade_effect_scopes({key: value for key, value in effect.items()
                                            if key not in {"reason", "_runtime_source"}}, actor=actor)
        grant_cast_cascade(host.state.players[actor].stats, host.state.turn_sequence, scopes)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(actor, "effect.cast_cascade_grant", f"{actor} gains a temporary Cascade grant.",
              {"player": actor, "scopes": [scope.value for scope in scopes], "reason": reason},
              importance=1, changed_players=[actor])
    return True


def _apply_veil_of_summer(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    seat = str(effect.get("player") or actor)
    opponent_cast_blue_or_black = any(
        event.turn_sequence == host.state.turn_sequence
        and event.code == "stack.cast"
        and event.actor in host.active_seats
        and event.actor != seat
        and {"U", "B"}.intersection(
            {
                str(value).upper()
                for value in event.details.get("colors", [])
            }
        )
        for event in host.state.events
    )
    if opponent_cast_blue_or_black:
        host._begin_draw_sequence(seat, 1, reason=reason)
    return _apply_grant_uncounterable_hexproof_from_colors_until_end(
        host,
        {"player": seat, "colors": ["U", "B"]},
        actor=actor,
        operation="grant_uncounterable_hexproof_from_colors_until_end",
        reason=reason,
        legacy_label="legacy opponent-color protection effect",
        drew=opponent_cast_blue_or_black,
    )


def _apply_turn_spell_source_color_protection(host, effect, *, actor, operation, reason):
    from ..continuous_effect_state import resolution_effect_source
    from ..target_source import (
        TURN_SPELL_SOURCE_COLOR_PROTECTION_WINDOW, granted_turn_spell_source_colors, turn_spell_source_color_grant,
    )

    instruction = {key: value for key, value in effect.items() if key != "_runtime_source"}
    try:
        colors = turn_spell_source_color_grant(instruction, player=actor)
        source = resolution_effect_source(host, effect)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True):
        raise GameRuleError("Turn-long spell-source protection requires its original resolving spell")
    host._require_seat(actor, in_game=True)
    stats = host.state.players[actor].stats
    stats[TURN_SPELL_SOURCE_COLOR_PROTECTION_WINDOW] = granted_turn_spell_source_colors(
        stats, host.state.turn_sequence, colors,
    )
    host._log(
        actor, "effect.temporary_spell_source_color_protection",
        f"{actor} gained turn-long protection from spells of the specified colors.",
        {"player": actor, "colors": list(colors), _REASON_FIELD: reason},
        importance=2, changed_players=[actor],
    )
    return True


def _apply_scoped_turn_color_spell_protection(host, effect, *, actor, reason):
    from ..continuous_effect_model import ContinuousOperation, Layer
    from ..continuous_effect_state import (
        create_resolution_continuous_effect, matching_battlefield_objects, resolution_effect_source,
    )
    from ..object_predicate import ObjectQuerySpec
    from ..qualified_hexproof import (
        HEXPROOF_COLORS, TURN_PLAYER_COLOR_HEXPROOF, color_hexproof_keywords, turn_color_spell_protection_colors,
    )
    from ..semantic_runtime.player_target_protection import TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS

    instruction = {key: value for key, value in effect.items() if key != "_runtime_source"}
    try:
        colors = turn_color_spell_protection_colors(instruction, player=actor)
        source = resolution_effect_source(host, effect)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True or host.state.continuous_effects is None):
        raise GameRuleError("Turn-long spell and color protection requires its original resolving spell")
    host._require_seat(actor, in_game=True)
    targets = matching_battlefield_objects(host, ObjectQuerySpec(zones=("battlefield",), controller=actor))
    committed = None
    if targets:
        committed = create_resolution_continuous_effect(
            host, source=source, targets=targets, layer=Layer.ABILITY, sublayer="6",
            operations=tuple(ContinuousOperation("add_ability", keyword) for keyword in color_hexproof_keywords(colors)),
        )

    stats = host.state.players[actor].stats
    granted = set(stats.get(TURN_PLAYER_COLOR_HEXPROOF, ())).union(colors)
    stats[TURN_PLAYER_COLOR_HEXPROOF] = [color for color in HEXPROOF_COLORS.values() if color in granted]
    write_timestamp = committed.timestamp if committed is not None else host._next_zone_timestamp()
    existing_timestamps = stats.get(TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS)
    timestamps = dict(existing_timestamps) if isinstance(existing_timestamps, Mapping) else {}
    for color in colors:
        timestamps.setdefault(color, write_timestamp)
    stats[TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS] = timestamps
    stats["spells_cant_be_countered_until_end"] = True
    host._log(
        actor, "effect.temporary_spell_and_hexproof_permissions",
        f"{actor}'s spells gain counter protection and the affected player and permanents gain color hexproof.",
        {"player": actor, "colors": list(colors), _REASON_FIELD: reason},
        importance=2, changed_players=[actor], changed_objects=[card.object_id for card in targets],
    )
    return True


def _apply_grant_uncounterable_hexproof_from_colors_until_end(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
    legacy_label: str | None = None,
    drew: bool | None = None,
) -> Any:
    if "schema_version" in effect:
        return _apply_scoped_turn_color_spell_protection(host, effect, actor=actor, reason=reason)
    seat = str(effect.get("player") or actor)
    host._require_seat(seat, in_game=True)
    raw_colors = effect.get("colors")
    if not isinstance(raw_colors, (list, tuple)) or not raw_colors:
        raise GameRuleError("Temporary hexproof colors must be a nonempty list")
    colors = [str(value).upper() for value in raw_colors]
    if len(colors) != len(set(colors)) or any(
        color not in {"W", "U", "B", "R", "G"} for color in colors
    ):
        raise GameRuleError("Temporary hexproof colors must be unique Magic colors")
    player = host.state.players[seat]
    player.stats["spells_cant_be_countered_until_end"] = True
    player.stats["hexproof_from_colors_until_end"] = colors
    host._log(
        actor,
        "effect.temporary_spell_and_hexproof_permissions",
        (
            f"{seat} gained {legacy_label}'s turn-long effects."
            if legacy_label
            else (
                f"{seat}'s spells can't be countered and {seat} gained "
                f"hexproof from {', '.join(colors)} until end of turn."
            )
        ),
        {
            "player": seat,
            "colors": colors,
            _REASON_FIELD: reason,
            **({"drew": drew} if drew is not None else {}),
        },
        importance=2,
        changed_players=[seat],
    )
    return True



def _apply_add_counter_selected(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    counter = str(effect.get("counter") or "").strip()
    amount = int(effect.get("amount", 1))
    if not counter or amount < 0:
        raise GameRuleError("Counter effect requires a name and nonnegative amount")
    try:
        results = place_counters_on_refs(
            host,
            actor=actor,
            object_refs=tuple(
                str(value) for value in effect.get("cards") or ()
            ),
            counter_name=counter,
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



def _apply_mana(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    from ..rules.fight_excess_mana import RETAIN_ALL_RED_FIELD, is_retained_red

    if RETAIN_ALL_RED_FIELD in effect:
        from ..mana_provenance import RETAIN_RED_MANA_UNTIL_CLEANUP

        if actor not in host.active_seats or not is_retained_red(effect, actor=actor):
            raise GameRuleError("Red mana retention requires the original controller")
        host.state.players[actor].stats[RETAIN_RED_MANA_UNTIL_CLEANUP] = 1
        return 0
    op = operation
    from ..rules.turn_retained_resolution_mana import TURN_POOL_COLOR_FIELD, apply_turn_pool_red
    if TURN_POOL_COLOR_FIELD in effect:
        try:
            return apply_turn_pool_red(host, effect, actor=actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    if set(effect) - {
        "op",
        "player",
        "color",
        "amount",
        "source",
        "retain_until",
        'spend_restriction',
        "_runtime_source",
    }:
        raise GameRuleError("Semantic mana effect has unknown fields")
    seat = str(effect.get("player") or actor)
    color = str(effect.get("color") or "C").upper()
    amount = effect.get("amount", 1)
    if (
        seat not in host.active_seats
        or color not in "WUBRGC"
        or len(color) != 1
        or type(amount) is not int
        or amount < 0
    ):
        raise GameRuleError("Invalid semantic mana effect")
    source_ref = str(effect.get("source") or "")
    retain_until = effect.get("retain_until")
    restriction = effect.get('spend_restriction')
    from ..mana_restriction_model import valid_resolution_mana_spend_restriction
    if restriction is not None and not valid_resolution_mana_spend_restriction(restriction):
        raise GameRuleError('Semantic mana spend restriction is malformed')
    if retain_until == "end_of_turn":
        from ..rules.turn_retained_resolution_mana import validate_resolution

        try:
            validate_resolution(host, effect, actor=actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    elif retain_until == "end_of_combat":
        from ..rules.attack_declaration_mana import validate_resolution

        try:
            validate_resolution(host, effect, actor=actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    elif retain_until is not None:
        raise GameRuleError("Semantic mana retention is unsupported")
    from ..printed_mana_cost_model import records_mana_origins

    snow_ref = source_ref
    origin = {}
    if "_runtime_source" in effect and records_mana_origins(host.state):
        from ..continuous_effect_state import ResolutionEffectSource

        try:
            source = ResolutionEffectSource.from_effect(effect)
        except ValueError as exc:
            raise GameRuleError("Malformed mana resolution source") from exc
        # Attribute spells (including copies) to the stack object. For
        # abilities, forward the captured incarnation for the pool owner's
        # announced-source check. Never derive identity from the new zone.
        item = next((entry for entry in getattr(host.state, "stack", ()) if entry.ref == source.stack_ref), None)
        if item is not None and item.kind in ("spell", "spell_copy", "activated_ability", "triggered_ability"):
            source_ref = source.stack_ref
            if item.kind in ("activated_ability", "triggered_ability") and source.object_id is not None:
                if source.object_id != item.source_object_id:
                    raise GameRuleError("Mana ability source does not match the stack")
                origin["producer_identity"] = (source.object_id, source.logical_object_id)
        elif item is None and source.card_ref and source_ref == source.card_ref and source.object_id:
            origin["producer_identity"] = (source.object_id, source.logical_object_id)

    host._add_mana_to_pool(
        seat,
        {color: amount},
        source_ref=source_ref or None,
        **origin,
        snow_source=(
            bool(snow_ref)
            and bool(host._mana_source_is_snow(snow_ref))
        ),
        retention=retain_until,
        restriction=restriction,
    )
    from ..triggered_mana import queue_resolution_mana
    queue_resolution_mana(host, seat, {color: amount})
    host._log(
        actor,
        "mana.semantic",
        f"{seat} added {amount} {color}.",
        {"bundle": {color: amount}, "reason": reason},
        importance=1,
        changed_players=[seat],
    )
    return amount



def _apply_delayed_mana(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    seat = str(effect.get("player") or actor)
    amount = int(effect.get("amount", 0))
    return schedule_delayed_trigger(
        host,
        controller=seat,
        label=str(effect.get("label") or "Delayed mana"),
        event_kind="step.begin",
        condition={
            "player": seat,
            "phase": ["precombat_main", "postcombat_main"],
            "step": "main",
        },
        stack_template={
            "label": str(effect.get("label") or "Delayed mana"),
            "context": {
                "dynamic_effects": [
                    {
                        "op": "mana",
                        "player": seat,
                        "color": str(effect.get("color") or "C"),
                        "amount": amount,
                    }
                ]
            },
        },
        once=True,
    ).ref



def _apply_delayed_pact_payment(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    op = operation
    seat = str(effect.get("player") or actor)
    cost = dict(effect.get("cost") or {})
    return schedule_delayed_trigger(
        host,
        controller=seat,
        label=str(
            effect.get("label")
            or "Pact of Negation delayed payment"
        ),
        event_kind="step.begin",
        condition={
            "player": seat,
            "phase": "beginning",
            "step": "upkeep",
            "after_turn_sequence": host.state.turn_sequence,
        },
        stack_template={
            "label": str(
                effect.get("label")
                or "Pact of Negation delayed payment"
            ),
            "context": {
                "dynamic_effects": [
                    {
                        "op": "pay_or_lose",
                        "player": seat,
                        "cost": cost,
                    }
                ]
            },
        },
        once=True,
    ).ref


def _apply_set_day_night(host, effect, *, actor, operation, reason):
    from ..day_night_model import validate_day_night_designation
    from ..day_night import set_day_night_designation
    validate_day_night_designation({key:value for key,value in effect.items() if key!='_runtime_source'})
    return set_day_night_designation(host,effect['designation'],reason=reason)


_PERMANENT_ANNOTATION_FLAGS: tuple[str, ...] = (
    "is_artifact",
    "is_battle",
    "is_creature",
    "is_enchantment",
    "is_land",
    "is_planeswalker",
    "is_permanent",
)


def current_turn_sequence(
    host_or_state: Any,
    fallback: int | None = None,
    *,
    resolve_state_fn: Callable[[Any], Any] | None = None,
    attrs: tuple[str, ...] = ("turn_sequence", "turn_number"),
    default: int | None = 0,
) -> int | None:
    """Return the integer turn sequence from ``host_or_state`` or ``fallback``."""
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = resolve_state_fn(host_or_state) if resolve_state_fn is not None else host_or_state
    if state is None:
        return default
    for attr in attrs:
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    return default


def ensure_annotations_list(
    state: Any,
    *,
    suppress_setattr_errors: bool = False,
) -> list[dict[str, Any]]:
    """Ensure ``state.annotations`` is a mutable list and return it."""
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    new_anns: list[dict[str, Any]] = []
    if suppress_setattr_errors:
        try:
            setattr(state, "annotations", new_anns)
        except Exception:
            pass
    else:
        setattr(state, "annotations", new_anns)
    return new_anns


def ensure_stats_list(
    player_state: Any,
    key: str,
    *,
    check_is_dict: bool = True,
    copy_mapping: bool = False,
    copy_tuple_bucket: bool = False,
    create_stats_dict: bool = True,
) -> list[Any]:
    """Ensure ``player_state.stats[key]`` is a mutable list and return it."""
    if player_state is None:
        return []
    stats = getattr(player_state, "stats", None)
    invalid = (not isinstance(stats, dict)) if check_is_dict else (stats is None)
    if invalid:
        if not create_stats_dict:
            return []
        stats = dict(stats) if (copy_mapping and isinstance(stats, Mapping)) else {}
        setattr(player_state, "stats", stats)
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = list(bucket) if (copy_tuple_bucket and isinstance(bucket, (tuple, list))) else []
        stats[key] = bucket
    return bucket


def is_permanent_card(
    host_or_query: Any,
    card: Any,
    permanent_types: frozenset[str] | set[str] = PERMANENT_TYPES,
    *,
    type_line_fn: Callable[..., str] | None = None,
    type_parts_fn: Callable[[Any, Any], tuple[Any, Any, Any]] | None = None,
    check_annotations: bool = False,
    lowercase_types: bool = False,
) -> bool:
    """Return True if ``card`` is a permanent according to its types or annotations."""
    if type_parts_fn is not None:
        types, _sub, _sup = type_parts_fn(host_or_query, card)
    else:
        tl = type_line_fn(host_or_query, card) if type_line_fn is not None else ""
        types = type_parts(tl)[0] if tl else ()
    if types:
        if lowercase_types:
            if any(str(t).lower() in permanent_types for t in types):
                return True
        elif any(t in permanent_types for t in types):
            return True
    if check_annotations:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            if any(annotations.get(flag) is True for flag in _PERMANENT_ANNOTATION_FLAGS):
                return True
    return False


def zone_list(
    pstate: Any,
    zone_name: str,
    *,
    ensure: bool = False,
    mapping_ok: bool = False,
    fallback_attr: bool = False,
    create: bool | str = False,
    coerce: str | None = None,
    missing_zones_error: type[Exception] | None = None,
) -> list[Any] | None:
    """Return (or ensure) the mutable zone list for ``zone_name`` on ``pstate``."""
    default: list[Any] | None = [] if ensure else None
    if pstate is None:
        return default
    zones = getattr(pstate, "zones", None)
    zones_ok = (
        isinstance(zones, Mapping) if (mapping_ok and not ensure) else isinstance(zones, dict)
    )
    if zones_ok:
        z = zones.get(zone_name)
        if isinstance(z, list):
            return z
        if isinstance(zones, dict):
            if coerce == "iterables":
                coerced = list(z or ())
                zones[zone_name] = coerced
                return coerced
            if coerce == "tuple_set":
                coerced = list(z) if isinstance(z, (tuple, set)) else []
                zones[zone_name] = coerced
                return coerced
            if create is True or (create == "if_none" and z is None):
                new_list: list[Any] = []
                zones[zone_name] = new_list
                return new_list
            if ensure:
                bucket = zones.setdefault(zone_name, [])
                if isinstance(bucket, list):
                    return bucket
    elif ensure and missing_zones_error is not None:
        raise missing_zones_error(
            f"PlayerState for {getattr(pstate, 'seat', '?')!r} lacks mutable zones dict"
        )
    elif ensure and create == "zones_dict":
        new_zones: dict[str, Any] = {zone_name: []}
        setattr(pstate, "zones", new_zones)
        return new_zones[zone_name]
    if fallback_attr:
        attr = getattr(pstate, zone_name, None)
        if isinstance(attr, list):
            return attr
    return default


HANDLERS = {
    CONCEALED_EXILE: apply_concealed_exile,
    CONTROLLER_PRIVATE_TOP_EXILE_OPERATION: apply_controller_private_top_exile,
    EACH_PRIVATE_TOP_OPERATION: apply_controller_private_top_exile,
    EACH_OPPONENT_TOP_EXILE_OPERATION: apply_each_opponent_top_exile,
    OPPONENT_LIBRARY_EXILE_PLAY_OPERATION: apply_opponent_library_exile_play,
    'grant_next_spell_cost_reduction': apply_next_spell_cost_reduction,
    'grant_target_graveyard_escape': apply_target_graveyard_escape,
    'grant_target_graveyard_flashback': apply_target_graveyard_flashback,
    'grant_graveyard_spell_set_flashback': apply_graveyard_flashback_set,
    'grant_owned_graveyard_turn_play': apply_owned_graveyard_turn_play,
    'set_day_night': _apply_set_day_night,
    'increase_speed': apply_speed_increase,
    'add_counter_selected': _apply_add_counter_selected,
    'delayed_mana': _apply_delayed_mana,
    'delayed_pact_payment': _apply_delayed_pact_payment,
    'goad': _apply_goad,
    'gain_class_level': _apply_gain_class_level,
    'grant_uncounterable_hexproof_from_colors_until_end': _apply_grant_uncounterable_hexproof_from_colors_until_end,
    'grant_turn_spell_source_color_protection': _apply_turn_spell_source_color_protection,
    'grant_turn_creature_target_prohibition': apply_turn_creature_target_prohibition,
    'all_player_turn_rule': apply_all_player_turn_rule,
    'mana': _apply_mana,
    'grant_next_spell_payment': _apply_next_spell_payment,
    'grant_cast_cascade': _apply_cast_cascade_grant,
    'next_spell_improvise': _apply_next_spell_improvise_or_next_spell_uncounterable,
    'next_spell_uncounterable': _apply_next_spell_improvise_or_next_spell_uncounterable,
    'protect_stack_spell_from_counter': _apply_protect_stack_spell_from_counter,
    'veil_of_summer': _apply_veil_of_summer,
}
