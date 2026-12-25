from __future__ import annotations

"""Turn-duration controller permission to look at and play from top of library paying life."""

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .rdup_5_common import single_effect_node_capabilities


LIBRARY_TOP_LIFE_PLAY_TURN_OPERATION = "grant_cast_permission"
LIBRARY_TOP_LIFE_PLAY_TURN_FIELD = "library_top_life_play_turn"
LIBRARY_TOP_LIFE_PLAY_TURN_MECHANIC = "temporary-library-top-life-play"
LIBRARY_TOP_LIFE_PLAY_TURN_STAT = "turn_library_top_life_plays"
LIBRARY_TOP_LIFE_PLAY_TURN_TEMPLATE = "temporary-library-top-life-play-v1"
LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES = (
    "library.action.top.static",
    "library.action.top.mana_value_life",
    "library.visibility.top.static",
)


def library_top_life_play_turn_effect(*, player: str = "$controller") -> dict[str, object]:
    return {
        "op": LIBRARY_TOP_LIFE_PLAY_TURN_OPERATION,
        "schema_version": 1,
        "player": player,
        LIBRARY_TOP_LIFE_PLAY_TURN_FIELD: 1,
    }


def validate_library_top_life_play_turn_effect(effect: object, *, player: str = "$controller") -> None:
    if (
        not isinstance(effect, Mapping)
        or type(effect.get("schema_version")) is not int
        or type(effect.get(LIBRARY_TOP_LIFE_PLAY_TURN_FIELD)) is not int
        or FrozenMap(effect) != FrozenMap(library_top_life_play_turn_effect(player=player))
    ):
        raise ValueError("Turn-duration library-top life play requires its exact controller scope")


def library_top_life_play_turn_node_capabilities(*, effects, target_schema, mechanic_ids, **_unused) -> tuple[str, ...]:
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=LIBRARY_TOP_LIFE_PLAY_TURN_MECHANIC,
        payload_dependencies_fn=validate_library_top_life_play_turn_effect,
        capabilities=LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES, exceptions=(ValueError,),
    )


def _read_turn_receipts(stats: Mapping[str, object], turn_sequence: int) -> list[dict[str, object]]:
    raw = stats.get(LIBRARY_TOP_LIFE_PLAY_TURN_STAT)
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Turn-duration library-top life-play receipts must be a list")
    expected_keys = {"version", "turn", "source_ref", "source_logical_object_id", "source_program"}
    active: list[dict[str, object]] = []
    for entry in raw:
        if (
            not isinstance(entry, Mapping)
            or set(entry) != expected_keys
            or type(entry["version"]) is not int
            or entry["version"] != 1
            or type(entry["turn"]) is not int
            or not 0 <= entry["turn"] <= turn_sequence
            or any(type(entry[key]) is not str or not entry[key]
                   for key in ("source_ref", "source_logical_object_id", "source_program"))
        ):
            raise ValueError("Turn-duration library-top life-play receipt is malformed")
        if entry["turn"] == turn_sequence:
            active.append(dict(entry))
    return active


def grant_library_top_life_play_turn(host, effect, *, actor: str, reason: str) -> bool:
    if actor not in host.active_seats:
        raise GameRuleError("Turn-duration library-top life play requires the resolving controller")
    clean = {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}
    try:
        validate_library_top_life_play_turn_effect(clean, player=actor)
        source = ResolutionEffectSource.from_effect(effect)
        item = next((candidate for candidate in host.state.stack if candidate.ref == source.stack_ref), None)
        if (
            item is None
            or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or source.logical_object_id is None
        ):
            raise ValueError("Turn-duration library-top life play requires its resolving source")
        program = host.semantics.get(item.semantic_key)
        if (
            program is None
            or not host.semantic_program_is_current_trusted(program)
            or not library_top_life_play_turn_node_capabilities(
                effects=program.effects,
                target_schema=program.target_schema,
                mechanic_ids=program.coverage,
            )
        ):
            raise ValueError("Turn-duration library-top life play requires its admitted program")
        stats = host.state.players[actor].stats
        turn = host.state.turn_sequence
        receipt = {
            "version": 1,
            "turn": turn,
            "source_ref": source.stack_ref,
            "source_logical_object_id": source.logical_object_id,
            "source_program": program.key,
        }
        existing = _read_turn_receipts(stats, turn)
        if not any(
            entry["source_ref"] == receipt["source_ref"]
            and entry["source_logical_object_id"] == receipt["source_logical_object_id"]
            and entry["source_program"] == receipt["source_program"]
            for entry in existing
        ):
            existing.append(receipt)
        stats[LIBRARY_TOP_LIFE_PLAY_TURN_STAT] = existing
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    host._log(
        actor,
        "permission.library_top_life_play",
        f"{actor} may look at and play cards from the top of their library this turn, paying life for spells.",
        {"player": actor, "source": source.stack_ref, "reason": reason},
        importance=1,
        changed_players=[actor],
    )
    return True


def current_turn_library_top_life_permissions(host, player: str):
    from ..semantic_runtime.action_permissions import (
        ActionPermissionKind,
        LibraryTopSpellPrice,
        LibraryTopVisibility,
        StaticActionPermission,
    )

    state = getattr(host, "state", None)
    state_player = state.players.get(player) if state is not None else None
    if state_player is None or not state_player.in_game:
        return ()
    receipts = _read_turn_receipts(state_player.stats, state.turn_sequence)
    if not receipts:
        return ()
    land_queries = (ObjectQuerySpec(types_all=("land",)),)
    spell_queries = (ObjectQuerySpec(excluded_types=("land",)),)
    permissions = []
    for entry in receipts:
        source_ref = str(entry["source_ref"])
        logical_id = str(entry["source_logical_object_id"])
        program_key = str(entry["source_program"])
        permissions.append(
            StaticActionPermission(
                kind=ActionPermissionKind.LIBRARY_TOP_VISIBILITY,
                player=player,
                source_ref=source_ref,
                source_logical_object_id=logical_id,
                source_semantic_key=program_key,
                visibility=LibraryTopVisibility.CONTROLLER,
            )
        )
        permissions.append(
            StaticActionPermission(
                kind=ActionPermissionKind.LIBRARY_TOP_ACTION,
                player=player,
                source_ref=source_ref,
                source_logical_object_id=logical_id,
                source_semantic_key=program_key,
                top_land_queries=land_queries,
                top_spell_queries=spell_queries,
                top_spell_price=LibraryTopSpellPrice.MANA_VALUE_IN_LIFE,
            )
        )
    return tuple(permissions)
