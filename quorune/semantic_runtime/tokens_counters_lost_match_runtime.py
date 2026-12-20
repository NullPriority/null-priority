"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-229`` (``p2-b5-49``).

Cards covered:
1. Lost Days (``3bc47eae-cf6f-4b5e-96e1-94a4f307f474``)
   - ``The owner of target creature or enchantment puts it into their library
     second from the top or on the bottom. You create a Clue token.``

2. Match the Odds (``797d8776-9dcf-45b1-8c5e-1d025f916773``)
   - ``Create a 1/1 white Ally creature token. Put a +1/+1 counter on it for
     each creature your opponents control.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

LOST_DAYS_ORACLE_ID = "3bc47eae-cf6f-4b5e-96e1-94a4f307f474"
LOST_DAYS_NAME = "Lost Days"
LOST_DAYS_CAPABILITY = "spell.lost_days.tuck_second_or_bottom_and_clue"
LOST_DAYS_TEMPLATE_ID = "p2-b5-49-lost-days-v1"
LOST_DAYS_OP = "p2_b5_49_lost_days"
LOST_DAYS_HANDLER_ID = "choice.p2_b5_49.lost_days.v1"
LOST_DAYS_EVENT = "p2.b5_49.lost_days.resolved"
LOST_DAYS_TARGET_TYPES: frozenset[str] = frozenset({"creature", "enchantment"})
LOST_DAYS_POSITION_SECOND = "second_from_top"
LOST_DAYS_POSITION_BOTTOM = "bottom"
LOST_DAYS_POSITIONS: tuple[str, ...] = (
    LOST_DAYS_POSITION_SECOND,
    LOST_DAYS_POSITION_BOTTOM,
)

MATCH_THE_ODDS_ORACLE_ID = "797d8776-9dcf-45b1-8c5e-1d025f916773"
MATCH_THE_ODDS_NAME = "Match the Odds"
MATCH_THE_ODDS_CAPABILITY = "spell.match_the_odds.ally_token_scaled_counters"
MATCH_THE_ODDS_TEMPLATE_ID = "p2-b5-49-match-the-odds-v1"
MATCH_THE_ODDS_OP = "p2_b5_49_match_the_odds"
MATCH_THE_ODDS_HANDLER_ID = "choice.p2_b5_49.match_the_odds.v1"
MATCH_THE_ODDS_EVENT = "p2.b5_49.match_the_odds.resolved"
MATCH_THE_ODDS_COUNTER_NAME = "+1/+1"

P2_B5_49_ORACLE_IDS: dict[str, str] = {
    LOST_DAYS_NAME: LOST_DAYS_ORACLE_ID,
    MATCH_THE_ODDS_NAME: MATCH_THE_ODDS_ORACLE_ID,
}

P2_B5_49_OPS: frozenset[str] = frozenset(
    {
        LOST_DAYS_OP,
        MATCH_THE_ODDS_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller


from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner


from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db


from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record


from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line


from .semantic_runtime_helpers_03 import shared_card_has_any_type_3882a08e as _card_has_any_type


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_any_type(host_or_query, card, frozenset({"creature"}))


from .semantic_runtime_helpers_03 import shared_log_event_69e6ee2a as _log_event


def _next_token_id(state: Any, prefix: str) -> tuple[str, str]:
    cards = getattr(state, "cards", None)
    idx = 1
    while True:
        oid = f"tok_{prefix}_{idx}"
        ref = f"token:{prefix}:{idx}"
        if not isinstance(cards, Mapping) or oid not in cards:
            return oid, ref
        idx += 1


def _create_token_on_battlefield(
    sink: Any,
    *,
    prefix: str,
    printed_name: str,
    controller: str,
    oracle_id: str,
    annotations: Mapping[str, Any],
    counters: Mapping[str, int] | None = None,
) -> Any:
    """Create a token ``CardInstance`` directly on ``controller``'s battlefield."""
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    oid, ref = _next_token_id(state, prefix)
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=dict(annotations),
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if counters:
        token.counters = {str(k): int(v) for k, v in counters.items() if int(v) > 0}
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.setdefault("battlefield", [])
            if isinstance(bf, list) and oid not in bf:
                bf.append(oid)
    return token


def _move_card_to_owner_library(sink: Any, card: Any, position: str) -> tuple[bool, int]:
    """Move ``card`` into its owner's library ``second_from_top`` or ``bottom``.

    In Quorune, ``library[-1]`` is the top of the library and ``library[0]`` is
    the bottom. Returns ``(moved, inserted_index)``.
    """
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    card_owner = _card_owner(card)
    if not object_id or not card_owner:
        return False, -1

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    moved_via_owner = False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "library", controller=card_owner)
        moved_via_owner = True
    except Exception:
        pass

    players = getattr(state, "players", None) or {}
    if not moved_via_owner:
        for seat in dict.fromkeys((old_ctrl, card_owner)):
            pstate = players.get(seat)
            if pstate is None:
                continue
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                src_list = zones.get(old_zone)
                if isinstance(src_list, list):
                    src_list[:] = [
                        x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                    ]
        card.zone = "library"
        card.controller = card_owner
        card.tapped = False
        card.marked_damage = 0

    owner_state = players.get(card_owner)
    inserted_index = 0
    if owner_state is not None:
        zones = getattr(owner_state, "zones", None)
        if isinstance(zones, dict):
            library = zones.setdefault("library", [])
            if isinstance(library, list):
                library[:] = [
                    x for x in library if x != object_id and x != getattr(card, "ref", None)
                ]
                if position == LOST_DAYS_POSITION_BOTTOM:
                    inserted_index = 0
                    library.insert(0, object_id)
                else:
                    # second from top: if library has N >= 1 cards, index N - 1
                    # puts it right beneath library[-1] (the top card).
                    inserted_index = max(0, len(library) - 1)
                    library.insert(inserted_index, object_id)
    return True, inserted_index


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_lost_days_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of creatures and enchantments on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_has_any_type(host_or_query, card, LOST_DAYS_TARGET_TYPES):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def validate_lost_days_choice(
    host_or_query: Any,
    target_ref: str | None,
    position: str | None,
) -> tuple[bool, str]:
    """Validate target creature/enchantment and library position for Lost Days."""
    if not position or position not in LOST_DAYS_POSITIONS:
        return (
            False,
            f"Illegal library position for {LOST_DAYS_NAME}: {position!r}; "
            f"expected one of {LOST_DAYS_POSITIONS}",
        )
    if target_ref is None:
        return True, ""
    legal = set(legal_lost_days_target_refs(host_or_query))
    if target_ref not in legal:
        return False, f"Illegal target for {LOST_DAYS_NAME}: {target_ref!r}"
    return True, ""


def count_opponents_creatures(host_or_query: Any, actor: str) -> int:
    """Count creatures on the battlefield controlled by opponents of ``actor``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    opponents = {
        str(seat)
        for seat, pstate in players.items()
        if str(seat) != actor and getattr(pstate, "in_game", True)
    }
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) in opponents and _card_is_creature(host_or_query, card):
            count += 1
    return count


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LostDaysIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    position: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class MatchTheOddsIntent:
    actor: str
    source_ref: str
    turn_sequence: int


P2_B5_49_INTENT_TYPES = (
    LostDaysIntent,
    MatchTheOddsIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_49_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_49_OPS:
        return None
    if raw_effect.get("p2_b5_49_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_49_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping) and op == LOST_DAYS_OP:
        for key in ("target_ref", "position"):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx.get(key)

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_lost_days(
    sink: Any,
    intent: LostDaysIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    moved_ref: str | None = None
    target_owner: str | None = None
    inserted_index: int | None = None
    clue_ref: str | None = None
    clue_object_id: str | None = None
    skipped_target = False

    if intent.target_ref is not None:
        card = _card_by_object_id_or_ref(state, intent.target_ref)
        if (
            card is None
            or not _on_battlefield(card)
            or not _card_has_any_type(sink, card, LOST_DAYS_TARGET_TYPES)
        ):
            skipped_target = True
        else:
            target_owner = _card_owner(card)
            moved, idx = _move_card_to_owner_library(sink, card, intent.position)
            if moved:
                moved_ref = str(getattr(card, "ref", intent.target_ref))
                inserted_index = idx
                clue = _create_token_on_battlefield(
                    sink,
                    prefix="clue",
                    printed_name="Clue",
                    controller=intent.actor,
                    oracle_id="token-clue",
                    annotations={
                        "is_token": True,
                        "token": True,
                        "token_kind": "clue",
                        "type_line": "Artifact — Clue",
                        "is_artifact": True,
                        "subtypes": ("clue",),
                        "activated_ability": "{2}, Sacrifice this token: Draw a card.",
                    },
                )
                clue_ref = str(clue.ref)
                clue_object_id = str(clue.object_id)

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_owner": target_owner,
        "position": intent.position,
        "moved_ref": moved_ref,
        "inserted_index": inserted_index,
        "clue_ref": clue_ref,
        "clue_object_id": clue_object_id,
        "skipped_target": skipped_target,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        LOST_DAYS_EVENT,
        (
            f"{LOST_DAYS_NAME}: put {moved_ref} into {target_owner}'s library "
            f"({intent.position}) and created a Clue token"
            if moved_ref
            else f"{LOST_DAYS_NAME}: target skipped (no longer legal)"
        ),
        details,
    )
    return intent.actor, details


def _execute_match_the_odds(
    sink: Any,
    intent: MatchTheOddsIntent,
) -> tuple[str, dict[str, Any]]:
    count = count_opponents_creatures(sink, intent.actor)
    counters = {MATCH_THE_ODDS_COUNTER_NAME: count} if count > 0 else {}
    token = _create_token_on_battlefield(
        sink,
        prefix="ally",
        printed_name="Ally",
        controller=intent.actor,
        oracle_id="token-ally-1-1-white",
        annotations={
            "is_token": True,
            "token": True,
            "token_kind": "ally",
            "type_line": "Creature — Ally",
            "is_creature": True,
            "colors": ("W",),
            "subtypes": ("ally",),
            "base_power": 1,
            "base_toughness": 1,
        },
        counters=counters,
    )

    details = {
        "source_ref": intent.source_ref,
        "token_ref": str(token.ref),
        "token_object_id": str(token.object_id),
        "opponent_creature_count": count,
        "counters_placed": count,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        MATCH_THE_ODDS_EVENT,
        (
            f"{MATCH_THE_ODDS_NAME}: created 1/1 white Ally token with "
            f"{count} +1/+1 counter(s)"
        ),
        details,
    )
    return intent.actor, details


def execute_p2_b5_49_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, LostDaysIntent):
        return _execute_lost_days(sink, intent)
    if isinstance(intent, MatchTheOddsIntent):
        return _execute_match_the_odds(sink, intent)
    raise TypeError(f"Unsupported p2_b5_49 intent type: {type(intent).__name__}")
