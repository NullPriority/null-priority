"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-260`` (``p2-b6-20``).

Cards covered:
1. No Witnesses (``0639bd82-084f-47d5-b158-05dfc29efa40``)
   - ``Each player who controls the most creatures investigates. Then destroy
     all creatures.``

2. Projektor Inspector (``58b27a79-ba63-45d4-84ee-423ce0d91f6b``)
   - ``Whenever this creature or another Detective you control enters and
     whenever a Detective you control is turned face up, you may draw a card.
     If you do, discard a card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..face_up_effect_model import TURN_FACE_UP_EVENT
from ..fixed_token_production import CLUE_TOKEN_CHARACTERISTICS
from ..entity_models import StackItem
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError, shared_require_version_flag
from ..characteristic_evaluation import type_parts
from .card_type_queries import card_record_for as shared_card_record_for
from ..rules.p2_host_helpers import active_seat

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

NO_WITNESSES_ORACLE_ID = "0639bd82-084f-47d5-b158-05dfc29efa40"
NO_WITNESSES_NAME = "No Witnesses"
NO_WITNESSES_TEMPLATE_ID = "p2-b6-20-no-witnesses-v1"
NO_WITNESSES_OP = "p2_b6_20_no_witnesses"
NO_WITNESSES_HANDLER_ID = "choice.p2_b6_20.no_witnesses.v1"
NO_WITNESSES_CAPABILITY = (
    "spell.no_witnesses.most_creatures_investigate_destroy_all_creatures"
)
NO_WITNESSES_EVENT = "p2.b6_20.no_witnesses.resolved"

PROJEKTOR_INSPECTOR_ORACLE_ID = "58b27a79-ba63-45d4-84ee-423ce0d91f6b"
PROJEKTOR_INSPECTOR_NAME = "Projektor Inspector"
PROJEKTOR_INSPECTOR_TEMPLATE_ID = "p2-b6-20-projektor-inspector-v1"
PROJEKTOR_INSPECTOR_OP = "p2_b6_20_projektor_inspector"
PROJEKTOR_INSPECTOR_DISCARD_OP = "p2_b6_20_projektor_inspector_discard"
PROJEKTOR_INSPECTOR_HANDLER_ID = "choice.p2_b6_20.projektor_inspector.v1"
PROJEKTOR_INSPECTOR_DISCARD_HANDLER_ID = (
    "choice.p2_b6_20.projektor_inspector_discard.v1"
)
PROJEKTOR_INSPECTOR_CAPABILITY = (
    "triggered.projektor_inspector.detective_etb_or_face_up_may_loot"
)
PROJEKTOR_INSPECTOR_DRAW_EVENT = "p2.b6_20.projektor_inspector.drew"
PROJEKTOR_INSPECTOR_DECLINE_EVENT = "p2.b6_20.projektor_inspector.declined"
PROJEKTOR_INSPECTOR_DISCARD_EVENT = "p2.b6_20.projektor_inspector.discarded"
PROJEKTOR_INSPECTOR_STATS_KEY = "p2_b6_20_projektor_inspector_pending_draws"

PROJEKTOR_OPTION_YES = "yes"
PROJEKTOR_OPTION_NO = "no"

_ETB_EVENT_CODES: frozenset[str] = frozenset(
    {
        "card.entered_battlefield",
        "permanent.entered",
        "permanent.entered_battlefield",
        "zone.entered",
    }
)
_TURN_FACE_UP_EVENT_CODES: frozenset[str] = frozenset(
    {
        TURN_FACE_UP_EVENT,
        "card.turned_face_up",
        "permanent.turn_face_up",
    }
)

P2_B6_20_ORACLE_IDS: dict[str, str] = {
    NO_WITNESSES_NAME: NO_WITNESSES_ORACLE_ID,
    PROJEKTOR_INSPECTOR_NAME: PROJEKTOR_INSPECTOR_ORACLE_ID,
}

P2_B6_20_OPS: frozenset[str] = frozenset(
    {
        NO_WITNESSES_OP,
        PROJEKTOR_INSPECTOR_OP,
        PROJEKTOR_INSPECTOR_DISCARD_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence


def _active_seat(host_or_query: Any) -> str:
    return active_seat(host_or_query, resolve_state_fn=_resolve_state, check_current_turn=True, use_players_fallback=True)


def _apnap_seats(host_or_query: Any, seats: list[str] | tuple[str, ...]) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    turn_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()))
    wanted = set(str(s) for s in seats)
    if turn_order:
        ordered = [s for s in apnap_order(turn_order, _active_seat(host_or_query)) if s in wanted]
        leftovers = sorted(wanted - set(ordered))
        return tuple(ordered + leftovers)
    return tuple(sorted(wanted))


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    return shared_card_record_for(host_or_query, card, require_card=True, by_oid_mode="callable_or_mapping")


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_type_parts_lower(
    host_or_query: Any, card: Any
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(sp.lower() for sp in supertypes),
    )


def _is_creature(host_or_query: Any, card: Any) -> bool:
    return card is not None and "creature" in _card_type_parts_lower(host_or_query, card)[0]


def _is_detective(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    _, subtypes, _ = _card_type_parts_lower(host_or_query, card)
    if "detective" in subtypes:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        granted = ann.get("subtypes") or ann.get("granted_subtypes")
        if isinstance(granted, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "detective" for s in granted):
                return True
    return False


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("indestructible"):
            keywords.add("indestructible")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            keywords.add("indestructible")
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)):
                keywords.update(str(k).lower() for k in granted)
    return keywords


from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


def _ensure_player_stats(state: Any, seat: str) -> dict[str, Any] | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        try:
            pstate.stats = stats
        except Exception:
            return None
    return stats


def _pending_draw_key(source_ref: str, draw_token: str) -> str:
    return f"{source_ref}::{draw_token}" if draw_token else str(source_ref or "default")


def _record_pending_draw(
    state: Any, seat: str, source_ref: str, draw_token: str, drew: bool
) -> None:
    stats = _ensure_player_stats(state, seat)
    if stats is None:
        return
    bucket = stats.get(PROJEKTOR_INSPECTOR_STATS_KEY)
    if not isinstance(bucket, dict):
        bucket = {}
        stats[PROJEKTOR_INSPECTOR_STATS_KEY] = bucket
    bucket[_pending_draw_key(source_ref, draw_token)] = bool(drew)


def consume_projektor_inspector_draw_result(
    host_or_query: Any, seat: str, source_ref: str, draw_token: str
) -> bool:
    """Return True if the paired draw step actually drew a card, and clear the flag."""
    state = _resolve_state(host_or_query)
    stats = _ensure_player_stats(state, seat)
    if stats is None:
        return False
    bucket = stats.get(PROJEKTOR_INSPECTOR_STATS_KEY)
    if not isinstance(bucket, dict):
        return False
    key = _pending_draw_key(source_ref, draw_token)
    if key in bucket:
        return bool(bucket.pop(key))
    if source_ref in bucket:
        return bool(bucket.pop(source_ref))
    return False


def peek_projektor_inspector_draw_result(
    host_or_query: Any, seat: str, source_ref: str, draw_token: str
) -> bool:
    """Return True if the paired draw step recorded a successful draw."""
    state = _resolve_state(host_or_query)
    stats = _ensure_player_stats(state, seat)
    if stats is None:
        return False
    bucket = stats.get(PROJEKTOR_INSPECTOR_STATS_KEY)
    if not isinstance(bucket, dict):
        return False
    key = _pending_draw_key(source_ref, draw_token)
    if key in bucket:
        return bool(bucket[key])
    if source_ref in bucket:
        return bool(bucket[source_ref])
    return False


from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _draw_resolve_state


def _draw_one_card(sink: Any, actor: str) -> tuple[bool, str | None]:
    """Draw a single card for ``actor`` using engine API when available."""
    state = _draw_resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return False, None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return False, None
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return False, None

    top_id = str(library[-1])
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            draw_fn(actor, 1)
            return True, top_id
        except Exception:
            pass

    library.pop()
    hand = zones.get("hand")
    if not isinstance(hand, list):
        hand = []
        zones["hand"] = hand
    hand.append(top_id)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(top_id)
    if card is not None:
        card.zone = "hand"
        card.controller = actor
    return True, top_id
from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> bool:
    if card is None:
        return False
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    owner_seat = str(getattr(card, "owner", None) or actor or "")
    return dispatch_zone_move(
        sink,
        card,
        ZoneMoveRequest(oid, "graveyard", controller=owner_seat or None),
    ).moved


def _destroy_cards_simultaneously(
    sink: Any, cards: list[Any], fallback_actor: str
) -> list[str]:
    if not cards:
        return []
    changes = [(str(card.object_id), "graveyard") for card in cards]
    dest_controllers = {
        str(card.object_id): str(getattr(card, "owner", "") or fallback_actor)
        for card in cards
    }
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink, ZoneTransitionOwner) or hasattr(
            sink, "move_cards_simultaneously"
        ):
            sink.move_cards_simultaneously(
                changes,
                reason=NO_WITNESSES_NAME,
                destination_controllers=dest_controllers,
            )
            return [str(card.ref) for card in cards]
    except Exception:
        pass
    destroyed_refs: list[str] = []
    for card in cards:
        _move_card_to_graveyard(sink, card, fallback_actor)
        destroyed_refs.append(str(card.ref))
    return destroyed_refs


def _create_clue_token(sink: Any, seat: str) -> list[str]:
    create_fn = getattr(sink, "create_token", None)
    if callable(create_fn):
        created = create_fn(
            seat,
            name="Clue",
            quantity=1,
            characteristics=dict(CLUE_TOKEN_CHARACTERISTICS),
            reason=NO_WITNESSES_NAME,
        )
        return [str(oid) for oid in (created or ())]
    return []


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------


def creature_counts_by_player(host_or_query: Any) -> dict[str, int]:
    """Return creature counts on the battlefield for every in-game player."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    counts: dict[str, int] = {}
    for seat, pstate in players.items():
        if bool(getattr(pstate, "in_game", True)):
            counts[str(seat)] = 0
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        controller = str(getattr(card, "controller", "") or "")
        if controller not in counts:
            continue
        if _is_creature(host_or_query, card):
            counts[controller] += 1
    return counts


def players_with_most_creatures(host_or_query: Any) -> tuple[int, tuple[str, ...]]:
    """Return ``(max_count, apnap_ordered_seats)`` for No Witnesses."""
    counts = creature_counts_by_player(host_or_query)
    if not counts:
        return 0, ()
    max_count = max(counts.values())
    qualifying = [seat for seat, cnt in counts.items() if cnt == max_count]
    return max_count, _apnap_seats(host_or_query, qualifying)


def legal_hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of cards currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in (getattr(pstate, "zones", None) or {}).get("hand") or ():
        card = cards.get(oid)
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        refs.append(ref)
    return tuple(sorted(refs))


def does_projektor_inspector_trigger(
    host_or_query: Any, source_card: Any, event: Any
) -> bool:
    """Return True if ``event`` triggers ``source_card``'s Projektor Inspector ability."""
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False
    controller = str(getattr(source_card, "controller", "") or "")
    if not controller:
        return False
    code = str(getattr(event, "code", "") or "")
    details = getattr(event, "details", None) or {}
    if not isinstance(details, Mapping):
        return False

    if code in _ETB_EVENT_CODES:
        if code == "zone.entered" and details.get("to_zone") not in (None, "battlefield"):
            return False
        subject_ident = str(
            details.get("object_id")
            or details.get("card_object_id")
            or details.get("card_ref")
            or details.get("ref")
            or ""
        )
        subject = _card_by_object_id_or_ref(host_or_query, subject_ident)
        if subject is None:
            return False
        subject_controller = str(
            details.get("controller") or getattr(subject, "controller", "") or ""
        )
        if subject_controller != controller:
            return False
        if getattr(subject, "object_id", None) == getattr(source_card, "object_id", None):
            return True
        return _is_detective(host_or_query, subject)

    if code in _TURN_FACE_UP_EVENT_CODES:
        subject_ident = str(
            details.get("object_id")
            or details.get("card_object_id")
            or details.get("card_ref")
            or details.get("ref")
            or ""
        )
        subject = _card_by_object_id_or_ref(host_or_query, subject_ident)
        if subject is None:
            return False
        subject_controller = str(
            details.get("controller") or getattr(subject, "controller", "") or ""
        )
        if subject_controller != controller:
            return False
        return _is_detective(host_or_query, subject)

    return False


def build_projektor_inspector_trigger_item(
    source_card: Any,
    *,
    trigger_event: str,
    trigger_subject_ref: str = "",
    stack_id: str,
) -> StackItem:
    """Build a ``StackItem`` for Projektor Inspector's triggered ability."""
    controller = str(getattr(source_card, "controller", "") or "")
    source_oid = str(getattr(source_card, "object_id", "") or "")
    source_ref = str(getattr(source_card, "ref", "") or "")
    return StackItem(
        ref=f"stack:{stack_id}",
        stack_id=str(stack_id),
        label=PROJEKTOR_INSPECTOR_NAME,
        kind="triggered_ability",
        controller=controller,
        source_object_id=source_oid,
        card_object_id=None,
        context={
            "source_ref": source_ref,
            "trigger_event": trigger_event,
            "trigger_subject_ref": trigger_subject_ref,
            "effects": [
                {
                    "op": PROJEKTOR_INSPECTOR_OP,
                    "p2_b6_20_version": 1,
                    "player": controller,
                    "source_ref": source_ref,
                    "trigger_event": trigger_event,
                    "trigger_subject_ref": trigger_subject_ref,
                }
            ],
        },
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NoWitnessesIntent:
    source_ref: str
    controller: str
    template_id: str = NO_WITNESSES_TEMPLATE_ID
    capability: str = NO_WITNESSES_CAPABILITY


@dataclass(frozen=True, slots=True)
class ProjektorInspectorDeclineIntent:
    source_ref: str
    controller: str
    trigger_event: str = ""
    trigger_subject_ref: str = ""
    template_id: str = PROJEKTOR_INSPECTOR_TEMPLATE_ID
    capability: str = PROJEKTOR_INSPECTOR_CAPABILITY


@dataclass(frozen=True, slots=True)
class ProjektorInspectorDrawIntent:
    source_ref: str
    controller: str
    draw_token: str = ""
    trigger_event: str = ""
    trigger_subject_ref: str = ""
    template_id: str = PROJEKTOR_INSPECTOR_TEMPLATE_ID
    capability: str = PROJEKTOR_INSPECTOR_CAPABILITY


@dataclass(frozen=True, slots=True)
class ProjektorInspectorDiscardIntent:
    source_ref: str
    controller: str
    discard_card_ref: str
    draw_token: str = ""
    trigger_event: str = ""
    trigger_subject_ref: str = ""
    template_id: str = PROJEKTOR_INSPECTOR_TEMPLATE_ID
    capability: str = PROJEKTOR_INSPECTOR_CAPABILITY


P2_B6_20_INTENT_TYPES: tuple[type, ...] = (
    NoWitnessesIntent,
    ProjektorInspectorDeclineIntent,
    ProjektorInspectorDrawIntent,
    ProjektorInspectorDiscardIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_p2_b6_20_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_20_OPS:
        return None
    shared_require_version_flag(raw_effect, "p2_b6_20_version", op, repr_op=True)

    controller = str(getattr(item, "controller", "") or "")
    source_ref = str(raw_effect.get("source_ref") or "")
    if not source_ref:
        source_oid = getattr(item, "source_object_id", None)
        if source_oid:
            card = _card_by_object_id_or_ref(host, str(source_oid))
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    if not source_ref:
        source_ref = str(getattr(item, "ref", "") or "")

    ctx = getattr(item, "context", None) or {}
    bound: dict[str, Any] = dict(raw_effect)
    bound["player"] = controller
    bound["source_ref"] = source_ref

    if op == PROJEKTOR_INSPECTOR_OP or op == PROJEKTOR_INSPECTOR_DISCARD_OP:
        for key in ("trigger_event", "trigger_subject_ref", "draw_token"):
            if key not in bound and isinstance(ctx, Mapping) and key in ctx:
                bound[key] = ctx[key]
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_no_witnesses(
    sink: Any, intent: NoWitnessesIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    max_count, investigating_players = players_with_most_creatures(sink)

    clue_tokens_created: dict[str, list[str]] = {}
    for seat in investigating_players:
        clue_tokens_created[seat] = _create_clue_token(sink, seat)

    cards = getattr(state, "cards", None) or {}
    to_destroy: list[Any] = []
    indestructible_refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if not _is_creature(sink, card):
            continue
        if "indestructible" in _card_keywords_lower(sink, card):
            indestructible_refs.append(str(card.ref))
        else:
            to_destroy.append(card)
    indestructible_refs.sort()
    to_destroy.sort(key=lambda c: str(getattr(c, "ref", "") or ""))

    destroyed_refs = _destroy_cards_simultaneously(sink, to_destroy, actor)
    destroyed_refs.sort()

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "max_creature_count": max_count,
        "investigating_players": list(investigating_players),
        "clue_tokens_created": clue_tokens_created,
        "destroyed_refs": destroyed_refs,
        "indestructible_refs": indestructible_refs,
    }
    _log_event(
        sink,
        actor,
        NO_WITNESSES_EVENT,
        (
            f"{NO_WITNESSES_NAME}: {len(investigating_players)} player(s) investigated "
            f"(max creatures={max_count}); destroyed {len(destroyed_refs)} creature(s)"
        ),
        details,
    )
    return actor, details


def _execute_projektor_inspector_decline(
    sink: Any, intent: ProjektorInspectorDeclineIntent
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "trigger_event": intent.trigger_event,
        "trigger_subject_ref": intent.trigger_subject_ref,
        "drew_card": False,
        "declined": True,
    }
    _log_event(
        sink,
        actor,
        PROJEKTOR_INSPECTOR_DECLINE_EVENT,
        f"{PROJEKTOR_INSPECTOR_NAME}: {actor} declined to draw",
        details,
    )
    return actor, details


def _execute_projektor_inspector_draw(
    sink: Any, intent: ProjektorInspectorDrawIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    drew, drawn_oid = _draw_one_card(sink, actor)
    _record_pending_draw(state, actor, intent.source_ref, intent.draw_token, drew)

    drawn_ref = ""
    if drew and drawn_oid:
        card = (getattr(state, "cards", None) or {}).get(drawn_oid)
        if card is not None:
            drawn_ref = str(getattr(card, "ref", "") or "")

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "draw_token": intent.draw_token,
        "trigger_event": intent.trigger_event,
        "trigger_subject_ref": intent.trigger_subject_ref,
        "drew_card": drew,
        "drawn_card_ref": drawn_ref,
    }
    _log_event(
        sink,
        actor,
        PROJEKTOR_INSPECTOR_DRAW_EVENT,
        (
            f"{PROJEKTOR_INSPECTOR_NAME}: {actor} drew a card"
            if drew
            else f"{PROJEKTOR_INSPECTOR_NAME}: {actor} could not draw (empty library)"
        ),
        details,
    )
    return actor, details


def _execute_projektor_inspector_discard(
    sink: Any, intent: ProjektorInspectorDiscardIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    consume_projektor_inspector_draw_result(
        state, actor, intent.source_ref, intent.draw_token
    )
    card = _card_by_ref(state, intent.discard_card_ref)
    discarded = False
    if card is not None and getattr(card, "zone", None) == "hand":
        discarded = _move_card_to_graveyard(sink, card, actor)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "draw_token": intent.draw_token,
        "trigger_event": intent.trigger_event,
        "trigger_subject_ref": intent.trigger_subject_ref,
        "discard_card_ref": intent.discard_card_ref,
        "discarded": discarded,
    }
    _log_event(
        sink,
        actor,
        PROJEKTOR_INSPECTOR_DISCARD_EVENT,
        (
            f"{PROJEKTOR_INSPECTOR_NAME}: {actor} discarded {intent.discard_card_ref}"
            if discarded
            else f"{PROJEKTOR_INSPECTOR_NAME}: {intent.discard_card_ref} could not be discarded"
        ),
        details,
    )
    return actor, details


def execute_p2_b6_20_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, NoWitnessesIntent):
        return _execute_no_witnesses(sink, intent)
    if isinstance(intent, ProjektorInspectorDeclineIntent):
        return _execute_projektor_inspector_decline(sink, intent)
    if isinstance(intent, ProjektorInspectorDrawIntent):
        return _execute_projektor_inspector_draw(sink, intent)
    if isinstance(intent, ProjektorInspectorDiscardIntent):
        return _execute_projektor_inspector_discard(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_20 intent: {type(intent).__name__}")
