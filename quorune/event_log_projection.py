"""Browser narration for the card identities already authorized by a journal event."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping, Sequence
from itertools import islice
from typing import Any

from .event_log_projection_activity import (
    _COPY_BATCHES as _COPY_BATCHES,
    _EFFECT_REASON_FIELDS as _EFFECT_REASON_FIELDS,
    _MANA_COLOR_NAMES as _MANA_COLOR_NAMES,
    _PUBLIC_MOVE_ZONES as _PUBLIC_MOVE_ZONES,
    _STACK_END_CODES as _STACK_END_CODES,
    _STACK_SOURCE_KINDS as _STACK_SOURCE_KINDS,
    TargetActivity as TargetActivity,
    _activity_commit_card as _activity_commit_card,
    _committed_damage_source as _committed_damage_source,
    _live_cast_label as _live_cast_label,
    combat_activity_detail as combat_activity_detail,
    compact_activity_summary as compact_activity_summary,
    legacy_resolution_label as legacy_resolution_label,
    life_payment_summary as life_payment_summary,
    public_activity_cards as public_activity_cards,
    public_activity_target_label as public_activity_target_label,
    public_attack_summary as public_attack_summary,
    public_block_summary as public_block_summary,
    public_damage_summary as public_damage_summary,
    public_event_source as public_event_source,
    public_mana_summary as public_mana_summary,
    public_outcome_summary as public_outcome_summary,
)
from .event_log_projection_cards import (
    ActivitySource as ActivitySource,
    ActivitySourceKind as ActivitySourceKind,
    CardEventPresentation as CardEventPresentation,
    _DESTINATIONS as _DESTINATIONS,
    _LEGACY_DISCARD_REASONS as _LEGACY_DISCARD_REASONS,
    _NamedCard as _NamedCard,
    _REVEAL_EVENTS as _REVEAL_EVENTS,
    _activity_source as _activity_source,
    _discard as _discard,
    _effect_phrase as _effect_phrase,
    _has_explicit_search_reveal as _has_explicit_search_reveal,
    _journal_activity_source as _journal_activity_source,
    _legacy_discard as _legacy_discard,
    _look as _look,
    _named_card as _named_card,
    _preceding_protection_grant as _preceding_protection_grant,
    _preview_cards as _preview_cards,
    _protection_event as _protection_event,
    _protection_grant_card as _protection_grant_card,
    _public_search_result as _public_search_result,
    _recorded_effect_source as _recorded_effect_source,
    _revealed_cards as _revealed_cards,
    _strings as _strings,
    committed_damage_hits as committed_damage_hits,
    journaled_move_name as journaled_move_name,
    library_placement_presentation as library_placement_presentation,
    present_card_event as present_card_event,
    public_activity_identity as public_activity_identity,
    public_attack_assignments as public_attack_assignments,
    public_block_assignments as public_block_assignments,
)
from .event_motion_projection import (
    CombatMotion as CombatMotion,
    CombatMotionEndpoint as CombatMotionEndpoint,
    CombatMotionHit as CombatMotionHit,
    DamageMotionHit as DamageMotionHit,
    DepartureMotion as DepartureMotion,
    DrawMotion as DrawMotion,
    EffectDamageMotion as EffectDamageMotion,
    EntryHistoryBoundary as EntryHistoryBoundary,
    LandMotion as LandMotion,
    MillMotion as MillMotion,
    OpponentLossMotion,
    PublicSpellPosition as PublicSpellPosition,
    PublicZonePosition as PublicZonePosition,
    StackArrival as StackArrival,
    StackMotion as StackMotion,
    _motion_incarnations as _motion_incarnations,
    _public_damage_permanent as _public_damage_permanent,
    attach_permanent_entries as attach_permanent_entries,
    attach_public_zone_transfers as attach_public_zone_transfers,
    attach_resolved_damage as attach_resolved_damage,
    attach_stack_arrivals as attach_stack_arrivals,
    entry_history_boundary as entry_history_boundary,
    project_departure_motion as project_departure_motion,
    project_draw_motion as project_draw_motion,
    project_land_motion as project_land_motion,
    public_combat_motion as public_combat_motion,
    public_effect_damage_motion as public_effect_damage_motion,
    public_life_cues,
    public_opponent_loss_motion,
    public_spell_positions as public_spell_positions,
    public_stack_motion as public_stack_motion,
    public_zone_positions as public_zone_positions,
)
from .model import CardInstance, Event, GameState
from .outcome_projection import public_outcome
from .turn_history_model import DRAWN_HAND_CARD_EVENT, LAND_PLAY_HISTORY_EVENT


def _same_counter_placement(placed: Event, applied: Event) -> bool:
    """A replacement and its counter placement may describe one public change."""
    if (placed.code != "counter.add" or applied.code != "replacement.apply"
            or applied.event_id != placed.event_id + 1 or placed.revision != applied.revision
            or len(placed.changed_objects) != 1 or placed.changed_objects != applied.changed_objects):
        return False
    before, after = placed.details, applied.details
    changes = after.get("counters")
    return bool(
        after.get("destination") == "battlefield"
        and str(after.get("effect_id", "")).startswith("replacement.effect-entry-counter:")
        and before.get("source") and before["source"] == after.get("source")
        and before.get("object") and before["object"] == after.get("object")
        and isinstance(changes, (list, tuple)) and len(changes) == 1 and isinstance(changes[0], Mapping)
        and type(before.get("placed")) is int and before["placed"] > 0
        and before["placed"] == changes[0].get("amount")
        and before.get("counter") and before["counter"] == changes[0].get("name")
    )


def live_event_tail(
    state: GameState, *, after: int, principal: str, visible_to_viewer: Callable[[Event], bool],
    is_public: Callable[[Event], bool], describe: Callable[[Event, bool], CardEventPresentation],
    public_card: Callable[[CardInstance], bool], stack_commit: Callable[[Event, object], Event | None],
) -> list[dict[str, Any]]:
    """Project live events and their public animation evidence."""
    result = []
    live_stack = {item.ref: item for item in state.stack}
    replaced_moves: set[int] = set()
    drawn: set[tuple[str | None, str | None]] | None = None
    played: set[tuple[str | None, str | None]] | None = None
    departed: set[tuple[str | None, str | None]] | None = None
    following: Event | None = None
    for event in reversed(state.events):
        receipt, following = following, event
        if event.event_id <= after:
            break
        if event.event_id in replaced_moves or not visible_to_viewer(event):
            continue
        if event.code == "library.shuffle":
            # Shuffles are quiet journal entries. Animate the affected library,
            # which need not belong to the actor, without projecting the reason,
            # the shuffle counter, any card identities, or a private event.
            if not is_public(event) or len(event.changed_players) != 1:
                continue
            owner = event.changed_players[0]
            if not isinstance(owner, str) or owner not in state.players or event.actor not in state.players:
                continue
            result.append({
                "id": event.event_id, "pub": True, "c": event.code, "a": event.actor,
                "s": f"{owner} shuffled." if owner == event.actor else f"{event.actor} shuffled {owner}'s library.",
                "motion": {"v": 1, "kind": "shuffle", "seat": owner},
            })
            if len(result) == 24:
                break
            continue
        if event.importance <= 0 and event.code not in {"decision.response", "action.rejected"}:
            continue
        public = is_public(event)
        row = describe(event, public)
        if not public and row.public_move is not None:
            replaced_moves.add(row.public_move)
        details = event.details
        if event.code == "game.created":
            details = {key: value for key, value in details.items() if key != "seed"}
        motion: (CombatMotion | EffectDamageMotion | OpponentLossMotion | StackMotion | DrawMotion | LandMotion |
                 DepartureMotion | MillMotion | None) = None
        if public and row.code == event.code:
            if row.code == "combat.damage":
                motion = public_combat_motion(state, event, public_card)
            elif row.code == "effect.damage":
                motion = public_effect_damage_motion(state, event, public_card)
            elif row.code == "effect.life":
                motion = public_opponent_loss_motion(state, event)
            elif row.code == "card.draw":
                if drawn is None and principal == f"pilot:{event.actor}":
                    drawn = _motion_incarnations(state, DRAWN_HAND_CARD_EVENT)
                motion = project_draw_motion(state, event, receipt, principal, drawn or set())
            elif row.code == "land.play":
                if played is None:
                    played = _motion_incarnations(state, LAND_PLAY_HISTORY_EVENT)
                motion = project_land_motion(state, event, played, public_card)
            elif row.code == "card.mill":
                seat, count = event.details.get("player"), event.details.get("count")
                if (isinstance(seat, str) and seat in state.players and seat in event.changed_players
                        and type(count) is int and 1 <= count <= (1 << 53) - 1):
                    motion = {"v": 1, "kind": "mill", "count": count, "seat": seat}
            elif row.code in {"permanent.destroyed", "permanent.exile"} or row.code == "zone.move" and event.details.get("from") == "battlefield":
                if departed is None:
                    departed = _motion_incarnations(state, "permanent_left")
                motion = project_departure_motion(state, event, departed, public_card)
            else:
                motion = public_stack_motion(state, event, live_stack, stack_commit, public_card)
        if (public and receipt is not None and result and result[-1].get("pub") is True
                and result[-1]["id"] == receipt.event_id and _same_counter_placement(event, receipt)):
            result[-1]["counter_event"] = event.event_id
        result.append({
            "id": event.event_id,
            **(public_outcome(event, row.code) if public else {}),
            **(public_life_cues(state, event) if public and row.code == "effect.life" else {}),
            "c": row.code,
            "a": row.actor,
            "s": row.summary,
            **({"pub": True} if public else {}),
            **({"motion": motion} if motion else {}),
            **({"replaces": row.public_move} if not public and row.public_move is not None else {}),
            **({"d": details} if event.importance >= 3 and row.code == event.code
                and event.code not in {"library.scry", "library.surveil"} else {}),
            **({"cards": list(row.cards)} if row.cards else {}),
            **({"detail": row.detail} if row.detail else {}),
            **({"source": row.source} if row.source else {}),
        })
        if len(result) == 24:
            break
    return result[::-1]


def activity_event_page(
    events: Sequence[Event], sequence: int, *,
    visible_to_viewer: Callable[[Event], bool],
    describe: Callable[[Event], CardEventPresentation],
    is_public: Callable[[Event], bool],
    after: int, limit: int, newest: bool, before: int | None,
) -> dict:
    if after < 0:
        raise ValueError("after must not be negative")
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    if newest:
        end = len(events) if before is None else bisect_left(events, before, key=lambda event: event.event_id)
        indices = range(end - 1, -1, -1)
    else:
        start = bisect_right(events, after, key=lambda event: event.event_id)
        indices = range(start, len(events))
    visible = list(islice((events[index] for index in indices if visible_to_viewer(events[index])), limit + 1))
    page = visible[:limit]
    result = []
    for event in page:
        row = describe(event)
        result.append({
            "id": event.event_id,
            **(public_outcome(event, row.code) if is_public(event) else {}),
            "code": row.code,
            "actor": row.actor,
            "summary": row.summary,
            "importance": event.importance,
            **({"cards": list(row.cards)} if row.cards else {}),
            **({"detail": row.detail} if row.detail else {}),
            **({"source": row.source} if row.source else {}),
        })
    last = page[-1].event_id if page else None
    cursor = {"next_before": last} if newest else {"next_after": sequence if last is None else last}
    return {"events": result, **cursor, "has_more": len(visible) > len(page)}
