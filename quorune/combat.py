from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any


FIRST_STRIKE = "first strike"
DOUBLE_STRIKE = "double strike"
DEATHTOUCH = "deathtouch"
TRAMPLE = "trample"
LIFELINK = "lifelink"


def current_attacker_blocker_count(state, attacker_object_id: str) -> int:
    blockers = state.combat.blockers.get(attacker_object_id, ())
    return sum(
        1 for object_id in dict.fromkeys(blockers)
        if (card := state.cards.get(object_id)) is not None
        and card.zone == "battlefield" and not card.phased_out and card.blocking is not None
    )


def current_block_counterpart_ids(
    blockers: Mapping[str, Iterable[str]], source_object_id: str, *,
    live_attackers: Collection[str] | None,
) -> tuple[str, ...]:
    """Return current block relations while leaving former attackers' rows intact."""
    if live_attackers is None:
        live_attackers = blockers
    related = set(blockers.get(source_object_id, ())) if source_object_id in live_attackers else set()
    related.update(
        attacker for attacker, assigned in blockers.items()
        if attacker in live_attackers and source_object_id in assigned
    )
    related.discard(source_object_id)
    return tuple(sorted(related))


def normalized_keywords(values: Iterable[object]) -> frozenset[str]:
    """Return the rules-facing, case-insensitive keyword set."""

    return frozenset(str(value).casefold() for value in values)


def first_strike_step_required(
    keywords_by_object: Mapping[str, frozenset[str]],
) -> bool:
    return any(
        keywords.intersection({FIRST_STRIKE, DOUBLE_STRIKE})
        for keywords in keywords_by_object.values()
    )


def ordinary_second_step_combatants(
    keywords_by_object: Mapping[str, frozenset[str]],
) -> frozenset[str]:
    """Snapshot creatures that had neither strike ability as step one began."""

    return frozenset(
        object_id
        for object_id, keywords in keywords_by_object.items()
        if not keywords.intersection({FIRST_STRIKE, DOUBLE_STRIKE})
    )


def assigns_in_damage_step(
    *,
    object_id: str,
    current_keywords: frozenset[str],
    step_index: int,
    first_strike_step: bool,
    ordinary_second_step: frozenset[str],
) -> bool:
    """Implement the participant split in CR 510.4.

    The ordinary second-step set is frozen when the first damage step begins.
    Double strike is checked again for the second step, as required when the
    ability is gained or lost between steps.
    """

    if not first_strike_step:
        return step_index == 0
    if step_index == 0:
        return bool(
            current_keywords.intersection({FIRST_STRIKE, DOUBLE_STRIKE})
        )
    if step_index == 1:
        return (
            object_id in ordinary_second_step
            or DOUBLE_STRIKE in current_keywords
        )
    return False


def resolve_defending_player(
    host: Any,
    item: Any,
    *,
    controller: str | None = None,
    source_card: Any = None,
    exclude_controller: bool = False,
    check_target_cards: bool = False,
    check_source_annotations: bool = False,
    opponent_fallback_fn: Callable[[Any, str], Sequence[str]] | None = None,
) -> str | None:
    """Resolve the defending player from trigger context, combat attackers, or source annotations."""
    context = getattr(item, "context", None)
    ctx = context if isinstance(context, Mapping) else {}
    active = host.active_seats
    for key in ("defending_player", "defender", "attacking_player_target", "attack_target"):
        if key == "attack_target" and not check_target_cards:
            continue
        candidate = ctx.get(key)
        if not isinstance(candidate, str) or not candidate:
            continue
        if candidate in active and (not exclude_controller or candidate != controller):
            return candidate
        if check_target_cards and key != "defending_player":
            target_card = host._resolve_object(item.controller, candidate, zones={"battlefield"})
            if target_card is not None and target_card.controller in active:
                return target_card.controller
    combat = getattr(host.state, "combat", None)
    attackers = getattr(combat, "attackers", None) if combat is not None else None
    if isinstance(attackers, Mapping):
        info: Any = None
        if source_card is not None:
            info = attackers.get(source_card.object_id) or attackers.get(source_card.ref)
        else:
            source_obj_id = getattr(item, "source_object_id", None)
            if source_obj_id:
                info = attackers.get(source_obj_id)
        if isinstance(info, Mapping):
            target = info.get("defender") or info.get("target") or info.get("defending_player")
        elif info is not None and not isinstance(info, str):
            target = (
                getattr(info, "defending_player", None)
                or getattr(info, "defender", None)
                or getattr(info, "target", None)
            )
        else:
            target = info
        if isinstance(target, str) and target:
            if target in active and (not exclude_controller or target != controller):
                return target
            if check_target_cards:
                target_card = host._resolve_object(item.controller, target, zones={"battlefield"})
                if target_card is not None and target_card.controller in active:
                    return target_card.controller
    if check_source_annotations and source_card is not None:
        ann = getattr(source_card, "annotations", None)
        if isinstance(ann, Mapping):
            ann_def = ann.get("defending_player") or ann.get("attacking_player")
            if isinstance(ann_def, str) and ann_def in active:
                return ann_def
    if opponent_fallback_fn is not None and controller is not None:
        opponents = opponent_fallback_fn(host, controller)
        return opponents[0] if opponents else None
    return None


def resolve_attacking_card_defender(
    state: Any,
    target_card: Any | None,
    controller: str,
    *,
    fallback: str = "",
) -> str:
    """Determine the defender an attacking card is attacking from card state or combat maps (CR 508.4)."""
    if target_card is not None:
        ref = str(getattr(target_card, "ref", None) or getattr(target_card, "object_id", None) or "")
        oid = str(getattr(target_card, "object_id", None) or getattr(target_card, "ref", None) or "")
        for attr in ("attacking_player", "defending_player", "defender"):
            val = getattr(target_card, attr, None)
            if isinstance(val, str) and val:
                return val
        ann = getattr(target_card, "annotations", None)
        if isinstance(ann, Mapping):
            for key in ("attacking_player", "defending_player", "defender"):
                val = ann.get(key)
                if isinstance(val, str) and val:
                    return val
        combat = getattr(state, "combat", None)
        if combat is not None:
            attackers = getattr(combat, "attackers", None)
            if isinstance(attackers, Mapping):
                for key in (ref, oid):
                    val = attackers.get(key)
                    if isinstance(val, str) and val:
                        return val
        combat_attackers = getattr(state, "combat_attackers", None)
        if isinstance(combat_attackers, Mapping):
            for key in (ref, oid):
                val = combat_attackers.get(key)
                if isinstance(val, str) and val:
                    return val
    if fallback:
        return str(fallback)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        for seat in sorted(players.keys()):
            if seat != controller:
                return str(seat)
    return ""
