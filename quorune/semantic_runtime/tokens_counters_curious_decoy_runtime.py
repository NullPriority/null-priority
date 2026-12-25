"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-147`` (``p2-b4-27``).

Cards covered:
1. Curious Herd (``e6f2e363-e361-4571-af37-6c63da04bdbf``)
   - ``Choose target opponent. You create X 3/3 green Beast creature tokens,
     where X is the number of artifacts that player controls.``

2. Decoy Gambit (``94d9878e-9786-438c-8b33-c1dff730b748``)
   - ``For each opponent, choose up to one target creature that player controls,
     then return that creature to its owner's hand unless its controller has
     you draw a card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError, shared_require_version_flag, shared_resolve_state_player
from .semantic_runtime_helpers_03 import shared_bind_raw_actor_source_ref
from ..rules.p2_host_helpers import active_seat

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CURIOUS_HERD_ORACLE_ID = "e6f2e363-e361-4571-af37-6c63da04bdbf"
CURIOUS_HERD_NAME = "Curious Herd"
CURIOUS_HERD_CAPABILITY = (
    "spell.curious_herd.target_opponent_artifact_count_beast_tokens"
)
CURIOUS_HERD_TEMPLATE_ID = "p2-b4-27-curious-herd-v1"
CURIOUS_HERD_OP = "p2_b4_27_curious_herd"
CURIOUS_HERD_HANDLER_ID = "choice.p2_b4_27.curious_herd.v1"
CURIOUS_HERD_EVENT = "p2.b4_27.curious_herd.resolved"
CURIOUS_HERD_STATS_KEY = "p2_b4_27_curious_herd_resolutions"

DECOY_GAMBIT_ORACLE_ID = "94d9878e-9786-438c-8b33-c1dff730b748"
DECOY_GAMBIT_NAME = "Decoy Gambit"
DECOY_GAMBIT_CAPABILITY = "spell.decoy_gambit.per_opponent_bounce_unless_draw"
DECOY_GAMBIT_TEMPLATE_ID = "p2-b4-27-decoy-gambit-v1"
DECOY_GAMBIT_OP = "p2_b4_27_decoy_gambit"
DECOY_GAMBIT_HANDLER_ID = "choice.p2_b4_27.decoy_gambit.v1"
DECOY_GAMBIT_EVENT = "p2.b4_27.decoy_gambit.resolved"
DECOY_GAMBIT_STATS_KEY = "p2_b4_27_decoy_gambit_resolutions"

P2_B4_27_ORACLE_IDS: dict[str, str] = {
    CURIOUS_HERD_NAME: CURIOUS_HERD_ORACLE_ID,
    DECOY_GAMBIT_NAME: DECOY_GAMBIT_ORACLE_ID,
}

P2_B4_27_OPS: frozenset[str] = frozenset(
    {
        CURIOUS_HERD_OP,
        DECOY_GAMBIT_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


def _active_seat(state: Any, fallback: str = "") -> str:
    return active_seat(state, attrs=("active_player",), require_str=True, fallback=fallback)


def _ordered_seats(state: Any, fallback_actor: str = "") -> tuple[str, ...]:
    turn_order = tuple(str(s) for s in (getattr(state, "turn_order", ()) or ()) if s)
    if not turn_order:
        players = getattr(state, "players", None) or {}
        return tuple(str(s) for s in players.keys())
    active = _active_seat(state, fallback_actor)
    if active in turn_order:
        return tuple(apnap_order(turn_order, active))
    return turn_order


from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _is_artifact(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "artifact" in types


from .semantic_runtime_helpers_02 import shared_is_creature_b91ed467 as _is_creature


from .semantic_runtime_helpers_02 import shared_on_battlefield_19a2d8a1 as _on_battlefield


from .semantic_runtime_helpers_02 import shared_card_controller_62e1619e as _card_controller


from .semantic_runtime_helpers_02 import shared_card_owner_2134a8d8 as _card_owner


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    from ..effect_runtime.state_and_permissions import ensure_stats_list

    return ensure_stats_list(player_state, key, copy_mapping=True, copy_tuple_bucket=True)


from .semantic_runtime_helpers_03 import shared_log_event_b0ad1a91 as _log_event


def _draw_one_card(sink: Any, controller: str) -> str | None:
    draw_fn = getattr(sink, "draw_card", None)
    if callable(draw_fn):
        drawn = draw_fn(controller)
        return str(getattr(drawn, "ref", drawn)) if drawn is not None else None
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None
    zones = getattr(player, "zones", None) or {}
    library = zones.get("library")
    if not library:
        return None
    card_id = library[0]
    card = state.cards.get(card_id) or _card_by_ref(state, card_id)
    if card is None:
        return None
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "hand", controller=controller)
    else:
        library.pop(0)
        zones.setdefault("hand", []).append(card.object_id)
        card.zone = "hand"
        card.controller = controller
    return str(card.ref)


def _move_to_owner_hand(sink: Any, card: Any) -> bool:
    owner = _card_owner(card)
    if not owner:
        return False
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "hand", controller=owner)
        return True
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    ctrl_state = players.get(_card_controller(card))
    if ctrl_state is not None:
        bf = (getattr(ctrl_state, "zones", None) or {}).get("battlefield")
        if isinstance(bf, list) and card.object_id in bf:
            bf.remove(card.object_id)
    owner_state = players.get(owner)
    if owner_state is None:
        return False
    hand = (getattr(owner_state, "zones", None) or {}).setdefault("hand", [])
    if card.object_id not in hand:
        hand.append(card.object_id)
    card.zone = "hand"
    card.controller = owner
    return True


def _next_token_id(state: Any, prefix: str = "tok_beast") -> str:
    existing = set((getattr(state, "cards", None) or {}).keys())
    idx = 1
    while True:
        candidate = f"{prefix}_{idx}"
        if candidate not in existing:
            return candidate
        idx += 1


def _create_beast_tokens(
    sink: Any,
    controller: str,
    count: int,
    *,
    source_ref: str,
) -> tuple[str, ...]:
    if count <= 0:
        return ()
    state, player_state = shared_resolve_state_player(sink, controller, _resolve_state)
    if player_state is None:
        return ()
    bf = (getattr(player_state, "zones", None) or {}).setdefault("battlefield", [])
    created_refs: list[str] = []
    for _ in range(count):
        obj_id = _next_token_id(state, "tok_curious_herd_beast")
        ref = obj_id
        token = CardInstance(
            object_id=obj_id,
            ref=ref,
            oracle_id="",
            printed_name="Beast",
            zone="battlefield",
            owner=controller,
            controller=controller,
            is_token=True,
            annotations={
                "type_line": "Token Creature — Beast",
                "colors": ["G"],
                "power": 3,
                "toughness": 3,
                "is_token": True,
                "source_ref": source_ref,
            },
        )
        state.cards[obj_id] = token
        bf.append(obj_id)
        created_refs.append(ref)
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

def legal_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return opponent seats still in the game, ordered by APNAP."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    out: list[str] = []
    for seat in _ordered_seats(state, actor):
        pstate = players.get(seat) if seat and seat != actor else None
        if pstate is None or not bool(getattr(pstate, "in_game", True)):
            continue
        out.append(seat)
    return tuple(out)


def opponent_artifact_count(host_or_query: Any, opponent_seat: str) -> int:
    """Count artifact permanents currently on the battlefield controlled by
    ``opponent_seat``.
    """
    state = _resolve_state(host_or_query)
    return sum(
        1
        for card in state.cards.values()
        if _on_battlefield(card)
        and _card_controller(card) == opponent_seat
        and _is_artifact(host_or_query, card)
    )


def legal_opponent_creatures(
    host_or_query: Any,
    actor: str,
) -> tuple[Any, ...]:
    """Return all creatures currently on the battlefield controlled by an
    opponent of ``actor``, ordered by opponent APNAP order then ``ref``.
    """
    state = _resolve_state(host_or_query)
    opp_order = {seat: idx for idx, seat in enumerate(legal_opponents(host_or_query, actor))}
    creatures = [
        card
        for card in state.cards.values()
        if _on_battlefield(card)
        and _card_controller(card) in opp_order
        and _is_creature(host_or_query, card)
    ]
    creatures.sort(
        key=lambda c: (opp_order.get(_card_controller(c), 999), str(getattr(c, "ref", "")))
    )
    return tuple(creatures)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CuriousHerdIntent:
    actor: str
    source_ref: str
    target_opponent: str


@dataclass(frozen=True, slots=True)
class DecoyGambitIntent:
    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    controller_draw_choices: tuple[tuple[str, bool], ...] = ()


P2_B4_27_INTENT_TYPES: tuple[type, ...] = (
    CuriousHerdIntent,
    DecoyGambitIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_27_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_27_OPS:
        return None
    shared_require_version_flag(raw_effect, "p2_b4_27_version", op)

    bound = shared_bind_raw_actor_source_ref(item, raw_effect)

    ctx = getattr(item, "context", None) or {}
    if op == CURIOUS_HERD_OP:
        if "target_opponent" not in bound and "target_opponent" in ctx:
            bound["target_opponent"] = str(ctx["target_opponent"])
    elif op == DECOY_GAMBIT_OP:
        if "target_refs" not in bound and "target_refs" in ctx:
            bound["target_refs"] = tuple(str(r) for r in ctx["target_refs"])
        if "controller_draw_choices" not in bound and "controller_draw_choices" in ctx:
            raw_choices = ctx["controller_draw_choices"]
            if isinstance(raw_choices, Mapping):
                bound["controller_draw_choices"] = {
                    str(k): bool(v) for k, v in raw_choices.items()
                }
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_curious_herd(
    sink: Any,
    intent: CuriousHerdIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    opponents = legal_opponents(sink, intent.actor)
    valid_target = intent.target_opponent in opponents
    artifact_count = (
        opponent_artifact_count(sink, intent.target_opponent)
        if valid_target
        else 0
    )
    token_refs = _create_beast_tokens(
        sink,
        intent.actor,
        artifact_count,
        source_ref=intent.source_ref,
    )

    details = {
        "source_ref": intent.source_ref,
        "target_opponent": intent.target_opponent,
        "valid_target": valid_target,
        "artifact_count": artifact_count,
        "tokens_created": len(token_refs),
        "token_refs": token_refs,
    }
    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        entries = _ensure_stats_list(player, CURIOUS_HERD_STATS_KEY)
        entries.append(
            {
                "source_ref": intent.source_ref,
                "target_opponent": intent.target_opponent,
                "artifact_count": artifact_count,
                "tokens_created": len(token_refs),
                "token_refs": list(token_refs),
                "turn_sequence": _current_turn_sequence(state),
            }
        )
    _log_event(
        sink,
        intent.actor,
        CURIOUS_HERD_EVENT,
        f"{CURIOUS_HERD_NAME}: created {len(token_refs)} 3/3 green Beast token(s)",
        details,
    )
    return intent.actor, details


def _execute_decoy_gambit(
    sink: Any,
    intent: DecoyGambitIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    draw_map = {str(k): bool(v) for k, v in intent.controller_draw_choices}
    opp_order = {
        seat: idx for idx, seat in enumerate(legal_opponents(sink, intent.actor))
    }

    target_cards: list[Any] = []
    seen_opponents: set[str] = set()
    seen_refs: set[str] = set()
    for ref in intent.target_refs:
        if not ref or ref in seen_refs:
            continue
        card = _card_by_ref(sink, ref)
        if card is None or not _on_battlefield(card) or not _is_creature(sink, card):
            continue
        ctrl = _card_controller(card)
        if ctrl not in opp_order or ctrl in seen_opponents:
            continue
        seen_refs.add(ref)
        seen_opponents.add(ctrl)
        target_cards.append(card)

    target_cards.sort(key=lambda c: opp_order.get(_card_controller(c), 999))

    bounced_refs: list[str] = []
    drawn_refs: list[str] = []
    outcomes: list[dict[str, Any]] = []

    for card in target_cards:
        ctrl = _card_controller(card)
        ref = str(card.ref)
        chose_draw = draw_map.get(ref, draw_map.get(ctrl, False))
        drew_ref: str | None = None
        if chose_draw:
            drew_ref = _draw_one_card(sink, intent.actor)
        if drew_ref is not None:
            drawn_refs.append(drew_ref)
            outcomes.append(
                {
                    "target_ref": ref,
                    "controller": ctrl,
                    "action": "controller_had_caster_draw",
                    "drawn_ref": drew_ref,
                }
            )
        else:
            moved = _move_to_owner_hand(sink, card)
            if moved:
                bounced_refs.append(ref)
            outcomes.append(
                {
                    "target_ref": ref,
                    "controller": ctrl,
                    "action": "returned_to_hand" if moved else "noop",
                    "drawn_ref": None,
                }
            )

    details = {
        "source_ref": intent.source_ref,
        "target_refs": intent.target_refs,
        "bounced_refs": tuple(bounced_refs),
        "drawn_refs": tuple(drawn_refs),
        "outcomes": tuple(outcomes),
    }
    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        entries = _ensure_stats_list(player, DECOY_GAMBIT_STATS_KEY)
        entries.append(
            {
                "source_ref": intent.source_ref,
                "target_refs": list(intent.target_refs),
                "bounced_refs": list(bounced_refs),
                "drawn_refs": list(drawn_refs),
                "outcomes": list(outcomes),
                "turn_sequence": _current_turn_sequence(state),
            }
        )
    _log_event(
        sink,
        intent.actor,
        DECOY_GAMBIT_EVENT,
        f"{DECOY_GAMBIT_NAME}: bounced {len(bounced_refs)} creature(s), drew {len(drawn_refs)} card(s)",
        details,
    )
    return intent.actor, details


def execute_p2_b4_27_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CuriousHerdIntent):
        return _execute_curious_herd(sink, intent)
    if isinstance(intent, DecoyGambitIntent):
        return _execute_decoy_gambit(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_27 intent: {type(intent).__name__}")
