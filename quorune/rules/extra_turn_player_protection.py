"""Neutral owner for cast-entry extra turn plus protection from that opponent.

CR 400.7, 500.7, 603.4, 608.2b, 608.2c, 608.2h, 611.2a, 611.2c, 613.10,
702.16b, 702.16c, 702.16e, 702.16j, 702.16k, 800.4m:

"When this creature enters, if you cast it, target opponent takes an extra turn
after this one. Until your next turn, you and planeswalkers you control gain
protection from that player."

Reuses ``source_entry_cast_condition()``, the canonical extra-turn queue,
``ProtectionSpec(ProtectionQualityKind.PLAYER, seat, schema_version=4)``, and
``create_resolution_continuous_effect(..., expires_on_next_turn_of=actor)`` so
the set of affected planeswalkers is locked at resolution time (CR 611.2c) and
automatically expires at the start of the controller's next turn (or on the
departed turn slot under CR 800.4m).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import (
    ProtectionQualityKind,
    ProtectionSpec,
    ability_fragment_to_dict,
)
from ..compiler.descriptor_template_common import player_target_schema
from ..compiler.extra_turn_templates import (
    FIXED_EXTRA_TURN_CAPABILITY,
    FIXED_EXTRA_TURN_MECHANIC,
)
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from ..continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..source_entry_cast_information import (
    SOURCE_ENTRY_CAST_CAPABILITY,
    SOURCE_ENTRY_CAST_HAND_MECHANIC,
    SOURCE_ENTRY_CAST_MECHANIC,
    source_entry_cast_condition,
    source_entry_cast_program_dependencies,
)
from ..team import TeamLedger


CAPABILITY = "protection.player_and_planeswalkers.opponent_with_extra_turn_until_next_turn"
MECHANIC = "fixed-cast-entry-extra-turn-player-protection"
TEMPLATE = "fixed-cast-entry-extra-turn-player-protection-v1"

PROTECTION_OPERATION = "protection_from_player_until_next_turn"
PROTECTION_VERSION = 1
PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY = "protection_from_players_until_next_turn"

DEPENDENCIES = (
    CAPABILITY,
    FIXED_EXTRA_TURN_CAPABILITY,
    SOURCE_ENTRY_CAST_CAPABILITY,
    "protection.typed.debt",
    "target.revalidate_resolution",
    "continuous.resolution.until_controller_next_turn",
)

_ALLOWED_EFFECT_KEYS = frozenset(
    {
        "op",
        "schema_version",
        "player",
        "from_player",
        "source",
        "include_controlled_planeswalkers",
    }
)
_RUNTIME_META_KEYS = frozenset({"_runtime_source", "reason"})


@dataclass(frozen=True, slots=True)
class ProtectionFromPlayerGrantResult:
    """Committed outcome of granting protection from one opposing player."""

    protected_player: str
    from_player: str
    timestamp: int
    locked_planeswalker_refs: tuple[str, ...]
    locked_planeswalker_ids: tuple[str, ...]
    continuous_effect_id: str | None


@dataclass(frozen=True, slots=True)
class ExtraTurnPlayerProtectionResult:
    """Committed outcome of scheduling an extra turn and granting protection."""

    extra_turn_id: str
    extra_turn_player: str
    protection: ProtectionFromPlayerGrantResult


def opponent_target_schema() -> dict[str, Any]:
    """Return the closed single-opponent player target schema."""
    return player_target_schema("opponent")


def extra_turn_effect() -> dict[str, Any]:
    """Return the canonical targeted extra-turn instruction."""
    return {"op": "extra_turn", "player": "$target.0", "source": "$source"}


def protection_from_player_effect() -> dict[str, Any]:
    """Return the closed player-and-planeswalkers protection-from-player instruction."""
    return {
        "op": PROTECTION_OPERATION,
        "schema_version": PROTECTION_VERSION,
        "player": "$controller",
        "from_player": "$target.0",
        "source": "$stack",
        "include_controlled_planeswalkers": True,
    }


def extra_turn_player_protection_effects() -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the exact two-effect tuple for this mechanic."""
    return (extra_turn_effect(), protection_from_player_effect())


def protection_from_player_fragment(from_player: str) -> dict[str, Any]:
    """Build the typed CR 702.16k ProtectionSpec dict for one player seat."""
    if type(from_player) is not str or not from_player or from_player != from_player.strip():
        raise ValueError("Protection from a player requires a nonempty seat string")
    return ability_fragment_to_dict(
        ProtectionSpec(ProtectionQualityKind.PLAYER, from_player, schema_version=4)
    )


def protection_from_player_dependencies(value: Any) -> tuple[str, ...]:
    """Validate one protection-from-player effect instruction and return its capability."""
    if not isinstance(value, Mapping) or value.get("op") != PROTECTION_OPERATION:
        return ()
    raw = thaw_value(value)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or type(raw.get("schema_version")) is not int
        or raw.get("include_controlled_planeswalkers") is not True
        or raw != protection_from_player_effect()
    ):
        raise ValueError(
            "Protection from a player requires the exact versioned controller, target opponent, and planeswalker instruction"
        )
    return (CAPABILITY,)


def extra_turn_player_protection_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Any,
) -> tuple[str, ...]:
    """Return required capability dependencies when effects/targets/mechanics match exactly."""
    required_mechanics = {
        MECHANIC,
        SOURCE_ENTRY_CAST_MECHANIC,
        FIXED_EXTRA_TURN_MECHANIC,
        "cr-115-targets",
    }
    if (
        not required_mechanics.issubset(mechanic_ids)
        or SOURCE_ENTRY_CAST_HAND_MECHANIC in mechanic_ids
        or not isinstance(target_schema, Mapping)
        or type(target_schema.get("count")) is not int
        or FrozenMap(thaw_value(target_schema)) != FrozenMap(opponent_target_schema())
        or not isinstance(effects, (list, tuple))
        or len(effects) != 2
    ):
        return ()
    turn_inst, prot_inst = (thaw_value(item) for item in effects)
    if not isinstance(turn_inst, Mapping) or dict(turn_inst) != extra_turn_effect():
        return ()
    try:
        if protection_from_player_dependencies(prot_inst) != (CAPABILITY,):
            return ()
    except ValueError:
        return ()
    return DEPENDENCIES


def extra_turn_player_protection_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return runtime capability dependencies for a matching program."""
    from .effect_shape_walkers import nested_effects

    effects = tuple(nested_effects((getattr(program, "effects", ()), getattr(program, "handlers", ()))))
    marked = (
        MECHANIC in getattr(program, "coverage", ())
        or CAPABILITY in getattr(program, "capability_dependencies", ())
        or any(
            isinstance(effect, Mapping) and effect.get("op") == PROTECTION_OPERATION
            for effect in effects
        )
    )
    if not marked:
        return ()
    required = extra_turn_player_protection_node_capabilities(
        effects=getattr(program, "effects", ()),
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=getattr(program, "coverage", ()),
    )
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    condition = getattr(program, "event_condition", None)
    if (
        not required
        or (event, active_zone) != ("permanent.enter.self", "battlefield")
        or getattr(program, "handlers", ())
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "destination", None) is not None
        or not isinstance(condition, Mapping)
        or FrozenMap(thaw_value(condition)) != FrozenMap(source_entry_cast_condition())
        or not source_entry_cast_program_dependencies(program)
    ):
        raise ValueError(
            "Extra-turn player protection requires the original untimed opponent-targeted cast-conditioned self entry"
        )
    return required


def validate_resolving_extra_turn_player_protection(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
) -> tuple[str, Any]:
    """Validate the materialized protection instruction against its resolving cast-entry trigger."""
    from .entry_cast_information import source_entry_cast_value

    if not isinstance(effect, Mapping):
        raise ValueError("Protection from a player instruction must be a mapping")
    source = effect.get("source")
    from_player = effect.get("from_player")
    if type(source) is not str or not source or type(from_player) is not str or not from_player:
        raise ValueError("Protection from a player requires a sealed stack reference and target opponent")
    if type(effect.get("schema_version")) is not int or effect.get("include_controlled_planeswalkers") is not True:
        raise ValueError("Protection from a player requires the exact schema version and planeswalker scope")
    expected = {
        **protection_from_player_effect(),
        "player": actor,
        "from_player": from_player,
        "source": source,
    }
    instruction = {key: value for key, value in effect.items() if key not in _RUNTIME_META_KEYS}
    if instruction != expected:
        raise ValueError("Protection from a player requires its exact resolving controller and target opponent")
    active = tuple(getattr(host, "active_seats", ()))
    if actor not in active or from_player not in active:
        raise ValueError("Protection from a player requires live controller and opponent seats")
    if not TeamLedger.read(host.state).are_opponents(actor, from_player):
        raise ValueError("Protection from a player requires an opposing target seat")
    item = next(
        (
            row
            for row in host.state.stack
            if row.ref == source
            and row.controller == actor
            and row.kind == "triggered_ability"
            and row.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise ValueError("Protection from a player requires its resolving triggered ability")
    if item.context.get("targets_revalidated") is not True or tuple(item.targets) != (from_player,):
        raise ValueError("Protection from a player requires its revalidated target opponent")
    if not source_entry_cast_value(
        host,
        item.context,
        controller=actor,
        source=ContinuousObjectIdentity(
            item.source_object_id,
            item.context.get("source_logical_object_id"),
        ),
    ):
        raise ValueError("Protection from a player requires the original cast-conditioned entry trigger")
    return from_player, item


def _parse_protection_from_players_map(stats: Mapping[str, Any]) -> tuple[tuple[str, int], ...]:
    raw = stats.get(PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY)
    if raw is None:
        return ()
    if not isinstance(raw, Mapping):
        raise ValueError("Player protection-from-players state must be a mapping")
    entries: list[tuple[str, int]] = []
    for from_seat, timestamp in raw.items():
        if type(from_seat) is not str or not from_seat or from_seat != from_seat.strip():
            raise ValueError("Protected-from player key must be a nonempty seat string")
        if type(timestamp) is not int or timestamp < 0:
            raise ValueError("Protected-from player timestamp must be a nonnegative integer")
        entries.append((from_seat, timestamp))
    entries.sort(key=lambda pair: (pair[1], pair[0]))
    return tuple(entries)


def player_protection_from_players_entries(host: Any, seat: str) -> tuple[tuple[str, int, dict[str, Any]], ...]:
    """Return sorted ``(from_seat, timestamp, fragment_dict)`` entries for ``seat``."""
    player = host.state.players.get(seat)
    if player is None:
        return ()
    stats = getattr(player, "stats", None) or {}
    return tuple(
        (from_seat, timestamp, protection_from_player_fragment(from_seat))
        for from_seat, timestamp in _parse_protection_from_players_map(stats)
    )


def player_protection_from_players_fragments(host: Any, seat: str) -> tuple[dict[str, Any], ...]:
    """Return typed ProtectionSpec dicts currently granted to player ``seat`` until next turn."""
    return tuple(fragment for _, _, fragment in player_protection_from_players_entries(host, seat))


def expire_player_protection_from_players(state: Any, player: str) -> bool:
    """Expire ``player``'s until-next-turn protection-from-players stat entries."""
    record = state.players.get(player)
    if record is None or not getattr(record, "stats", None):
        return False
    return record.stats.pop(PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY, None) is not None


def controlled_planeswalkers(host: Any, controller: str) -> tuple[Any, ...]:
    """Snapshot live non-phased-out planeswalkers controlled by ``controller`` (CR 611.2c)."""
    player = host.state.players.get(controller)
    if player is None:
        return ()
    matched: list[Any] = []
    for object_id in tuple(player.zones.get("battlefield", ())):
        card = host.state.cards.get(object_id)
        if card is None or card.controller != controller or card.phased_out:
            continue
        effective = host._effective_card_data(card)
        type_line = str(effective.get("type_line") or "")
        card_types = {str(part).casefold() for part in host._type_parts(type_line)[0]}
        if "planeswalker" in card_types:
            matched.append(card)
    matched.sort(key=lambda card: card.object_id)
    return tuple(matched)


def grant_protection_from_player_until_next_turn(
    host: Any,
    *,
    actor: str,
    from_player: str,
    source: ResolutionEffectSource,
    reason: str = "",
) -> ProtectionFromPlayerGrantResult:
    """Grant ``actor`` and their current planeswalkers protection from ``from_player``.

    Expires at the start of ``actor``'s next turn (or on ``actor``'s departed
    turn slot under CR 800.4m). Multiple grants from different opponents coexist
    with independent CR 613.10 timestamps.
    """
    host._require_seat(actor, in_game=True)
    host._require_seat(from_player, in_game=True)
    if not TeamLedger.read(host.state).are_opponents(actor, from_player):
        raise GameRuleError("Protection from a player requires an opposing player")
    if host.state.continuous_effects is None:
        raise GameRuleError("Continuous-effect state is unavailable for next-turn protection")

    timestamp = host._next_zone_timestamp()
    player_state = host.state.players[actor]
    existing = dict(_parse_protection_from_players_map(player_state.stats))
    existing[from_player] = timestamp
    player_state.stats[PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY] = existing

    planeswalkers = controlled_planeswalkers(host, actor)
    fragment = protection_from_player_fragment(from_player)
    continuous_effect_id: str | None = None
    if planeswalkers:
        committed = create_resolution_continuous_effect(
            host,
            source=source,
            targets=planeswalkers,
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(
                ContinuousOperation("add_ability", "Protection"),
                ContinuousOperation("add_ability_fragment", fragment),
            ),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            expires_on_next_turn_of=actor,
        )
        continuous_effect_id = committed.effect_id if committed is not None else None

    host._log(
        actor,
        "player.protection",
        (
            f"{actor} and planeswalkers they control gained protection from "
            f"{from_player} until {actor}'s next turn."
        ),
        {
            "player": actor,
            "from_player": from_player,
            "duration": "until_next_turn",
            "include_controlled_planeswalkers": True,
            "planeswalker_count": len(planeswalkers),
            "reason": reason,
        },
        importance=2,
        changed_players=[actor],
    )
    return ProtectionFromPlayerGrantResult(
        protected_player=actor,
        from_player=from_player,
        timestamp=timestamp,
        locked_planeswalker_refs=tuple(card.ref for card in planeswalkers),
        locked_planeswalker_ids=tuple(card.object_id for card in planeswalkers),
        continuous_effect_id=continuous_effect_id,
    )


def apply_protection_from_player_until_next_turn(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> ProtectionFromPlayerGrantResult:
    """Effect-runtime handler entrypoint for ``protection_from_player_until_next_turn``."""
    del operation
    try:
        from_player, item = validate_resolving_extra_turn_player_protection(
            host, effect, actor=actor
        )
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if "_runtime_source" in effect:
        source = ResolutionEffectSource.from_effect(effect)
    else:
        source = ResolutionEffectSource(
            stack_ref=item.ref,
            object_id=item.source_object_id,
            logical_object_id=item.context.get("source_logical_object_id"),
        )
    return grant_protection_from_player_until_next_turn(
        host,
        actor=actor,
        from_player=from_player,
        source=source,
        reason=reason,
    )


def apply_extra_turn_and_player_protection(
    host: Any,
    *,
    actor: str,
    target_opponent: str,
    source: ResolutionEffectSource,
    reason: str = "",
) -> ExtraTurnPlayerProtectionResult:
    """Execute both halves of the mechanic atomically via canonical owners."""
    host._require_seat(actor, in_game=True)
    host._require_seat(target_opponent, in_game=True)
    if not TeamLedger.read(host.state).are_opponents(actor, target_opponent):
        raise GameRuleError("Extra turn and protection require an opposing target player")
    turn_entry = host.schedule_extra_turn(
        target_opponent,
        source=source.card_ref or source.stack_ref,
    )
    protection = grant_protection_from_player_until_next_turn(
        host,
        actor=actor,
        from_player=target_opponent,
        source=source,
        reason=reason,
    )
    return ExtraTurnPlayerProtectionResult(
        extra_turn_id=turn_entry.turn_id,
        extra_turn_player=target_opponent,
        protection=protection,
    )


def protection_from_player_verdict_for_player(
    host: Any,
    seat: str,
    source: Any,
    *,
    source_player: str | None = None,
):
    """Evaluate this owner's player-scoped Protection fragments against ``source``."""
    from ..protection import ProtectionVerdict, protection_verdict

    fragments = player_protection_from_players_fragments(host, seat)
    if not fragments:
        return ProtectionVerdict.ALLOWED
    return protection_verdict(
        {"ability_fragments": list(fragments)},
        source,
        source_player=source_player,
    )


def protection_from_player_damage_verdict_for_player(host: Any, seat: str, source: Any):
    """Evaluate this owner's player-scoped Protection fragments for damage prevention."""
    from ..protection import ProtectionVerdict, protection_verdict_for_damage

    fragments = player_protection_from_players_fragments(host, seat)
    if not fragments:
        return ProtectionVerdict.ALLOWED
    return protection_verdict_for_damage(
        {"ability_fragments": list(fragments)},
        source,
    )


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "ExtraTurnPlayerProtectionResult",
    "MECHANIC",
    "PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY",
    "PROTECTION_OPERATION",
    "PROTECTION_VERSION",
    "ProtectionFromPlayerGrantResult",
    "TEMPLATE",
    "apply_extra_turn_and_player_protection",
    "apply_protection_from_player_until_next_turn",
    "controlled_planeswalkers",
    "expire_player_protection_from_players",
    "extra_turn_effect",
    "extra_turn_player_protection_effects",
    "extra_turn_player_protection_node_capabilities",
    "extra_turn_player_protection_runtime_dependencies",
    "grant_protection_from_player_until_next_turn",
    "opponent_target_schema",
    "player_protection_from_players_entries",
    "player_protection_from_players_fragments",
    "protection_from_player_damage_verdict_for_player",
    "protection_from_player_dependencies",
    "protection_from_player_effect",
    "protection_from_player_fragment",
    "protection_from_player_verdict_for_player",
    "validate_resolving_extra_turn_player_protection",
]
