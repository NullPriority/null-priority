"""Resolve fixed library-top exile through the canonical zone owner."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_ability_exile_state import exile_for_linked_ability
from ..rules.linked_color_cast_exile import LINKED_COLOR_TOP_EXILE, LinkedColorCastExile


def apply_exile_top_library_card(host, effect, *, actor, operation, reason):
    from ..rules.linked_exile_play import LINKED_EXILE_PLAY_FIELD, apply_linked_exile_play_top
    from ..rules.linked_landfall_play import EXPLORE_EXILE_FIELD, apply_exploration_exile

    from ..rules.controller_top_exile_activation import LATEST_EXILE_FIELD

    if LATEST_EXILE_FIELD in effect:
        return _apply_latest_exile(host, effect, actor=actor, reason=reason)

    from ..rules.share_the_spoils import EXILE_FIELD, resolve_shared_exile
    if EXILE_FIELD in effect:
        return resolve_shared_exile(host, effect, actor=actor, reason=reason)
    if LINKED_EXILE_PLAY_FIELD in effect:
        return apply_linked_exile_play_top(host, effect, actor=actor, reason=reason)
    if EXPLORE_EXILE_FIELD in effect:
        return apply_exploration_exile(host,effect,actor=actor,reason=reason)
    if LINKED_COLOR_TOP_EXILE in effect:
        return apply_linked_color_cast_exile(host, effect, actor=actor, reason=reason)
    if set(effect) not in (
        {"op", "player"},
        {"op", "player", "_runtime_source"},
    ):
        raise GameRuleError("Top-library exile effect is malformed")
    seat = str(effect.get("player") or "")
    if seat not in host.active_seats:
        raise GameRuleError("Top-library exile player is unavailable")
    library = host.state.players[seat].zones["library"]
    if not library:
        return None
    card = host.state.cards[library[-1]]
    moved = host.move_card(
        card.object_id,
        "exile",
        reason=reason,
        semantic_events=True,
    )
    host._log(
        actor,
        "library.ingest",
        f"{seat} moved the top card of their library to {moved.zone}.",
        {
            "player": seat,
            "object": moved.ref,
            "destination": moved.zone,
            "reason": reason,
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[seat],
    )
    return moved.ref


def _apply_latest_exile(host, effect, *, actor, reason):
    from ..impulse_access import grant_latest_linked_normal_play, latest_exile_pair
    from ..rules.controller_top_exile_activation import (
        LATEST_EXILE_FIELD, LATEST_EXILE_REQUIRED, controller_top_exile_runtime_dependencies, require_latest_cast,
    )

    runtime = effect.get("_runtime_source")
    ref = runtime.get("stack_ref") if isinstance(runtime, Mapping) else None
    item = next((candidate for candidate in host.state.stack if candidate.ref == ref), None)
    version = effect.get(LATEST_EXILE_FIELD)
    if (item is None or type(version) is not int or version not in (1, 2)
            or version == 1 and item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.controller != actor or actor not in host.active_seats or item.targets or item.modes
            or item.context.get("currently_resolving") is not True
            or set(effect) - {"op", "player", LATEST_EXILE_FIELD, "_runtime_source", "_replacement_selections", "reason"}
            or effect.get("op") != "exile_top_library_card" or effect.get("player") != actor):
        raise GameRuleError("Latest exile requires a resolving untargeted ability and its controller")
    try:
        if version == 2:
            program = require_latest_cast(host, item, actor)
        else:
            program = host.semantics.get(item.semantic_key)
            if program is None or not host.semantic_program_is_current_trusted(program):
                raise GameRuleError("Latest exile lost the original activation program")
            required = controller_top_exile_runtime_dependencies(program)
            if required != LATEST_EXILE_REQUIRED or not set(required) <= set(program.capability_dependencies):
                raise ValueError("Latest exile lost a required authority")
        source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
        pair = latest_exile_pair(source, actor, program.key)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    library = host.state.players[actor].zones["library"]
    if not library:
        return None
    top = host.state.cards[library[-1]]
    moved = exile_for_linked_ability(
        host, card=top, source=source, ability_pair=pair, reason=reason,
        replacement_selections=effect.get("_replacement_selections", ()),
    )
    if not moved or top.zone != "exile" or top.face_down or not top.is_card_object:
        return None
    grant_latest_linked_normal_play(host, card=top, actor=actor, source=source, ability=program.key)
    return top.ref


def apply_linked_color_cast_exile(host, effect, *, actor, reason):
    source_context = effect.get("_runtime_source")
    stack_ref = source_context.get("stack_ref") if isinstance(source_context, Mapping) else None
    item = next((candidate for candidate in host.state.stack if candidate.ref == stack_ref), None)
    instruction = {key: value for key, value in effect.items()
                   if key not in {"reason", "_runtime_source", "_replacement_selections"}}
    try:
        spec = LinkedColorCastExile.from_effect(instruction, resolved=True)
        player = instruction["player"]
        if (item is None or item.kind != "triggered_ability" or item.controller != actor
                or item.context.get("currently_resolving") is not True
                or item.targets != [player] or player not in host.active_seats):
            raise ValueError("Linked top exile requires its resolving trigger and original player target")
        source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    library = host.state.players[player].zones["library"]
    if not library:
        return None
    moved = exile_for_linked_ability(
        host, card=host.state.cards[library[-1]], source=source, ability_pair=spec.binding_id,
        reason=reason, replacement_selections=effect.get("_replacement_selections", ()),
    )
    return moved[0] if moved else None
