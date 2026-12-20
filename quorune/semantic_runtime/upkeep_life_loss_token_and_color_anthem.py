"""Semantic runtime handlers for First Response (upkeep intervening-if trigger
checking whether you lost life last turn to create a 1/1 white Soldier creature
token) and Sanctified Charge (creatures you control get +2/+1 until end of turn,
and white creatures you control also gain first strike until end of turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FIRST_RESPONSE_NAME = "First Response"
FIRST_RESPONSE_ORACLE_ID = "0fe66bc0-8eda-4625-a068-6a5de826466f"
FIRST_RESPONSE_TEMPLATE_ID = "first-response-upkeep-life-lost-token-v1"
FIRST_RESPONSE_OP = "first_response_upkeep_life_lost_token"
FIRST_RESPONSE_HANDLER_ID = "choice.upkeep_life_lost_token.first_response.v1"
FIRST_RESPONSE_CAPABILITY = "trigger.upkeep.if_lost_life_last_turn_soldier_token"
FIRST_RESPONSE_EVENT = "upkeep_life_lost_token.first_response.resolved"
FIRST_RESPONSE_STATS_KEY = "first_response_records"
LIFE_LOST_BY_TURN_STATS_KEY = "life_lost_by_turn"
LOST_LIFE_LAST_TURN_STATS_KEY = "lost_life_last_turn"

SOLDIER_TOKEN_NAME = "Soldier"
SOLDIER_TOKEN_TYPE_LINE = "Token Creature — Soldier"
SOLDIER_TOKEN_COLORS: tuple[str, ...] = ("W",)
SOLDIER_TOKEN_POWER = 1
SOLDIER_TOKEN_TOUGHNESS = 1

SANCTIFIED_CHARGE_NAME = "Sanctified Charge"
SANCTIFIED_CHARGE_ORACLE_ID = "e89b3133-4cd6-44fb-ae86-a01b86bb970c"
SANCTIFIED_CHARGE_TEMPLATE_ID = "sanctified-charge-color-anthem-v1"
SANCTIFIED_CHARGE_OP = "sanctified_charge_color_anthem"
SANCTIFIED_CHARGE_HANDLER_ID = "choice.color_anthem.sanctified_charge.v1"
SANCTIFIED_CHARGE_CAPABILITY = "spell.creatures_pump_white_first_strike_eot"
SANCTIFIED_CHARGE_EVENT = "color_anthem.sanctified_charge.resolved"
SANCTIFIED_CHARGE_STATS_KEY = "sanctified_charge_records"
SANCTIFIED_CHARGE_EOT_KEY = "sanctified_charge_eot"
SANCTIFIED_CHARGE_POWER_BONUS = 2
SANCTIFIED_CHARGE_TOUGHNESS_BONUS = 1
SANCTIFIED_CHARGE_KEYWORD = "first strike"

UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_OPS: frozenset[str] = frozenset(
    {
        FIRST_RESPONSE_OP,
        SANCTIFIED_CHARGE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FirstResponseUpkeepTokenIntent:
    """Intent for First Response: at the beginning of each upkeep, if you lost
    life last turn, create a 1/1 white Soldier creature token.
    """

    controller: str
    source_ref: str
    turn_sequence: int | None = None
    lost_life_last_turn: bool | None = None


@dataclass(frozen=True)
class SanctifiedChargeIntent:
    """Intent for Sanctified Charge: creatures you control get +2/+1 until end
    of turn, and white creatures you control also gain first strike until end
    of turn. Affected creatures and whiteness are locked in at resolution.
    """

    controller: str
    source_ref: str
    turn_sequence: int | None = None


UPKEEP_LIFE_LOSS_TOKEN_AND_COLOR_ANTHEM_INTENT_TYPES: tuple[type[Any], ...] = (
    FirstResponseUpkeepTokenIntent,
    SanctifiedChargeIntent,
)


# ---------------------------------------------------------------------------
# Shared state/card helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _current_turn_sequence(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = _resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    return frozenset(), frozenset(), frozenset()


def _is_on_battlefield(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    zone = str(getattr(card, "zone", "") or "").casefold()
    return zone == "battlefield"


def _is_creature(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    if "creature" in types:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        extra = ann.get("added_types")
        if isinstance(extra, (list, tuple, set, frozenset)):
            if any(str(t).casefold() == "creature" for t in extra):
                return True
    return False


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    """Return uppercase MTG color letters for ``card`` at the current moment."""
    if card is None:
        return frozenset()
    found: set[str] = set()
    raw_colors = getattr(card, "colors", None)
    if isinstance(raw_colors, (list, tuple, set, frozenset)):
        for c in raw_colors:
            s = str(c).strip().upper()
            if s:
                found.add(s)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        override = ann.get("color_override")
        if isinstance(override, (list, tuple, set, frozenset)):
            return frozenset(str(c).strip().upper() for c in override if str(c).strip())
        ann_colors = ann.get("colors")
        if isinstance(ann_colors, (list, tuple, set, frozenset)):
            for c in ann_colors:
                s = str(c).strip().upper()
                if s:
                    found.add(s)
    if not found:
        rec = _card_record_for(host_or_query, card)
        rec_colors = getattr(rec, "colors", None) if rec is not None else None
        if isinstance(rec_colors, (list, tuple, set, frozenset)):
            for c in rec_colors:
                s = str(c).strip().upper()
                if s:
                    found.add(s)
    return frozenset(found)


def _is_white_creature(host_or_query: Any, card: Any) -> bool:
    return "W" in _card_colors(host_or_query, card)


def _card_ref_of(card: Any, fallback_idx: int = 0) -> str:
    for attr in ("ref", "object_id", "id", "logical_object_id"):
        val = getattr(card, attr, None)
        if val:
            return str(val)
    return f"card-{fallback_idx}"


# ---------------------------------------------------------------------------
# First Response helpers & executor
# ---------------------------------------------------------------------------


def record_player_life_loss_this_turn(
    host_or_query: Any,
    player: str,
    amount: int,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Record a life-loss event (including damage dealt to ``player``, per
    CR 120.3) for the given turn. Only positive amounts count as losing life;
    subsequent life gain never clears this record.
    """
    if not player:
        return 0
    loss = int(amount)
    if loss <= 0:
        return 0
    pstate = _player_state(host_or_query, player)
    if pstate is None:
        return 0
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        try:
            setattr(pstate, "stats", stats)
        except Exception:
            return 0
    turn_seq = _current_turn_sequence(host_or_query, turn_sequence)
    by_turn = stats.get(LIFE_LOST_BY_TURN_STATS_KEY)
    if not isinstance(by_turn, dict):
        by_turn = {}
        stats[LIFE_LOST_BY_TURN_STATS_KEY] = by_turn
    key = str(turn_seq)
    prev = int(by_turn.get(key, 0) or 0)
    by_turn[key] = prev + loss
    return by_turn[key]


def player_lost_life_last_turn(
    host_or_query: Any,
    player: str,
    *,
    current_turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``player`` lost any life during the immediately
    preceding turn. Checks life-loss events regardless of whether net life
    increased (e.g. lost 2, gained 8 still returns True) and regardless of
    whether First Response was on the battlefield last turn.
    """
    if not player:
        return False
    cur_turn = _current_turn_sequence(host_or_query, current_turn_sequence)
    if cur_turn <= 1:
        # Turn 1 has no previous turn.
        return False
    prev_turn = cur_turn - 1

    # 1. Explicit per-turn life-loss ledger on PlayerState.stats.
    pstate = _player_state(host_or_query, player)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            by_turn = stats.get(LIFE_LOST_BY_TURN_STATS_KEY)
            if isinstance(by_turn, Mapping):
                raw = by_turn.get(str(prev_turn), by_turn.get(prev_turn, 0))
                if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
                    return True
            if stats.get(LOST_LIFE_LAST_TURN_STATS_KEY) is True:
                return True

    # 2. Previous-turn history events (if exposed on turn_history).
    state = _resolve_state(host_or_query)
    history = getattr(state, "turn_history", None) if state is not None else None
    if history is not None:
        prev_seq = getattr(history, "previous_turn_sequence", None)
        if prev_seq == prev_turn:
            prev_events = getattr(history, "previous_events", None)
            if isinstance(prev_events, (list, tuple)):
                for ev in prev_events:
                    kind = getattr(ev, "kind", None)
                    target = getattr(ev, "target", None)
                    amt = getattr(ev, "amount", 0)
                    if (
                        kind in ("player_lost_life", "player_damaged")
                        and target == player
                        and isinstance(amt, int)
                        and not isinstance(amt, bool)
                        and amt > 0
                    ):
                        return True
            prev_life_lost = getattr(history, "previous_life_lost_players", None)
            if isinstance(prev_life_lost, Mapping):
                val = prev_life_lost.get(player, 0)
                if isinstance(val, int) and not isinstance(val, bool) and val > 0:
                    return True
            elif isinstance(prev_life_lost, (set, frozenset, list, tuple)):
                if player in prev_life_lost:
                    return True

    return False


def soldier_token_characteristics() -> dict[str, Any]:
    """Return the canonical characteristics of First Response's Soldier token."""
    return {
        "name": SOLDIER_TOKEN_NAME,
        "type_line": SOLDIER_TOKEN_TYPE_LINE,
        "types": ("creature",),
        "subtypes": ("soldier",),
        "colors": SOLDIER_TOKEN_COLORS,
        "power": SOLDIER_TOKEN_POWER,
        "toughness": SOLDIER_TOKEN_TOUGHNESS,
        "keywords": (),
        "is_token": True,
        "summoning_sick": True,
    }


@dataclass
class _FallbackSoldierToken:
    """Lightweight token object used when a host/stub lacks create_tokens."""

    ref: str
    object_id: str
    name: str
    type_line: str
    colors: tuple[str, ...]
    power: int
    toughness: int
    controller: str
    owner: str
    zone: str = "battlefield"
    is_token: bool = True
    tapped: bool = False
    summoning_sick: bool = True
    phased_out: bool = False
    annotations: dict[str, Any] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.annotations is None:
            self.annotations = {
                "type_line": self.type_line,
                "colors": list(self.colors),
                "is_token": True,
                "summoning_sick": self.summoning_sick,
            }


def _create_one_soldier_token(sink: Any, controller: str) -> str:
    """Create exactly one 1/1 white Soldier creature token with summoning
    sickness. Uses ``quorune.token_creation.create_tokens`` when running on a
    real GameState host; otherwise inserts a structured token stub.
    """
    state = _resolve_state(sink)
    if state is not None and hasattr(state, "stack") and hasattr(sink, "semantics"):
        try:
            from ..token_creation import create_tokens

            refs = create_tokens(
                sink,
                controller,
                name=SOLDIER_TOKEN_NAME,
                quantity=1,
                tapped=False,
                characteristics=soldier_token_characteristics(),
                reason=FIRST_RESPONSE_NAME,
            )
            if refs:
                return str(refs[0])
        except Exception:
            pass

    existing = _iter_state_cards(sink)
    idx = len(existing) + 1
    ref = f"token-soldier-{controller}-{idx}"
    token = _FallbackSoldierToken(
        ref=ref,
        object_id=ref,
        name=SOLDIER_TOKEN_NAME,
        type_line=SOLDIER_TOKEN_TYPE_LINE,
        colors=SOLDIER_TOKEN_COLORS,
        power=SOLDIER_TOKEN_POWER,
        toughness=SOLDIER_TOKEN_TOUGHNESS,
        controller=controller,
        owner=controller,
    )
    if state is not None:
        cards = getattr(state, "cards", None)
        if isinstance(cards, dict):
            cards[ref] = token
        elif isinstance(cards, list):
            cards.append(token)
        battlefield = getattr(state, "battlefield", None)
        if isinstance(battlefield, list):
            battlefield.append(ref)
    return ref


def execute_first_response_upkeep_token(
    sink: Any,
    intent: FirstResponseUpkeepTokenIntent,
) -> dict[str, Any]:
    """Execute First Response's upkeep intervening-if trigger (CR 603.4).

    Creates at most one 1/1 white Soldier creature token regardless of how much
    life was lost last turn. Does nothing if the controller did not lose life
    during the entire previous turn.
    """
    if not isinstance(intent, FirstResponseUpkeepTokenIntent):
        raise SemanticNodeError(
            f"{FIRST_RESPONSE_NAME}: expected FirstResponseUpkeepTokenIntent"
        )
    if not intent.controller:
        raise SemanticNodeError(f"{FIRST_RESPONSE_NAME}: missing controller")

    cur_turn = _current_turn_sequence(sink, intent.turn_sequence)
    if intent.lost_life_last_turn is not None:
        triggered = bool(intent.lost_life_last_turn)
    else:
        triggered = player_lost_life_last_turn(
            sink,
            intent.controller,
            current_turn_sequence=cur_turn,
        )

    token_ref: str | None = None
    if triggered:
        token_ref = _create_one_soldier_token(sink, intent.controller)

    record: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "turn_sequence": cur_turn,
        "lost_life_last_turn": triggered,
        "created_token_count": 1 if token_ref is not None else 0,
        "token_ref": token_ref,
        "summoning_sick": True if token_ref is not None else False,
    }

    pstate = _player_state(sink, intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, FIRST_RESPONSE_STATS_KEY)
        records.append(record)

    summary = (
        f"{FIRST_RESPONSE_NAME} created a 1/1 white Soldier creature token for {intent.controller}."
        if token_ref is not None
        else f"{FIRST_RESPONSE_NAME} did not create a token (no life lost last turn)."
    )
    _log_event(sink, intent.controller, FIRST_RESPONSE_EVENT, summary, record)
    return record


# ---------------------------------------------------------------------------
# Sanctified Charge helpers & executor
# ---------------------------------------------------------------------------


def execute_sanctified_charge_color_anthem(
    sink: Any,
    intent: SanctifiedChargeIntent,
) -> dict[str, Any]:
    """Execute Sanctified Charge: lock in all creatures controlled by
    ``intent.controller`` on the battlefield at resolution (CR 611.2c). Every
    such creature gets +2/+1 until end of turn (CR 613.4c), and each one that
    is white at resolution also gains first strike until end of turn
    (CR 613.1f, CR 702.7a/b).
    """
    if not isinstance(intent, SanctifiedChargeIntent):
        raise SemanticNodeError(
            f"{SANCTIFIED_CHARGE_NAME}: expected SanctifiedChargeIntent"
        )
    if not intent.controller:
        raise SemanticNodeError(f"{SANCTIFIED_CHARGE_NAME}: missing controller")

    cur_turn = _current_turn_sequence(sink, intent.turn_sequence)
    pumped_refs: list[str] = []
    first_strike_refs: list[str] = []

    for idx, card in enumerate(_iter_state_cards(sink)):
        if not _is_on_battlefield(card):
            continue
        if _card_controller(card) != intent.controller:
            continue
        if not _is_creature(sink, card):
            continue

        ref = _card_ref_of(card, idx)
        pumped_refs.append(ref)
        is_white = _is_white_creature(sink, card)
        if is_white:
            first_strike_refs.append(ref)

        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            try:
                setattr(card, "annotations", ann)
            except Exception:
                ann = None
        if ann is not None:
            eot_list = ann.get(SANCTIFIED_CHARGE_EOT_KEY)
            if not isinstance(eot_list, list):
                eot_list = []
                ann[SANCTIFIED_CHARGE_EOT_KEY] = eot_list
            eot_list.append(
                {
                    "source_ref": intent.source_ref,
                    "controller": intent.controller,
                    "turn_sequence": cur_turn,
                    "power_bonus": SANCTIFIED_CHARGE_POWER_BONUS,
                    "toughness_bonus": SANCTIFIED_CHARGE_TOUGHNESS_BONUS,
                    "granted_keywords": [SANCTIFIED_CHARGE_KEYWORD] if is_white else [],
                }
            )
            # Also reflect live numeric modifiers when stubs track them directly.
            if isinstance(getattr(card, "power_bonus_eot", None), int):
                card.power_bonus_eot += SANCTIFIED_CHARGE_POWER_BONUS
            if isinstance(getattr(card, "toughness_bonus_eot", None), int):
                card.toughness_bonus_eot += SANCTIFIED_CHARGE_TOUGHNESS_BONUS
            if is_white:
                kw_eot = ann.get("keywords_eot")
                if not isinstance(kw_eot, list):
                    kw_eot = []
                    ann["keywords_eot"] = kw_eot
                if SANCTIFIED_CHARGE_KEYWORD not in kw_eot:
                    kw_eot.append(SANCTIFIED_CHARGE_KEYWORD)

    record: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "turn_sequence": cur_turn,
        "power_bonus": SANCTIFIED_CHARGE_POWER_BONUS,
        "toughness_bonus": SANCTIFIED_CHARGE_TOUGHNESS_BONUS,
        "pumped_refs": tuple(pumped_refs),
        "first_strike_refs": tuple(first_strike_refs),
    }

    pstate = _player_state(sink, intent.controller)
    if pstate is not None:
        records = _ensure_stats_list(pstate, SANCTIFIED_CHARGE_STATS_KEY)
        records.append(record)
        eot_records = _ensure_stats_list(pstate, SANCTIFIED_CHARGE_EOT_KEY)
        eot_records.append(record)

    summary = (
        f"{SANCTIFIED_CHARGE_NAME} gave +2/+1 to {len(pumped_refs)} creature(s) "
        f"and first strike to {len(first_strike_refs)} white creature(s) until end of turn."
    )
    _log_event(sink, intent.controller, SANCTIFIED_CHARGE_EVENT, summary, record)
    return record


def clear_sanctified_charge_eot(host_or_query: Any, *, turn_sequence: int | None = None) -> int:
    """Cleanup helper (CR 514.2): expire Sanctified Charge's +2/+1 and first
    strike modifiers at end of turn.
    """
    cleared = 0
    for card in _iter_state_cards(host_or_query):
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            continue
        entries = ann.get(SANCTIFIED_CHARGE_EOT_KEY)
        if not isinstance(entries, list) or not entries:
            continue
        kept: list[dict[str, Any]] = []
        for entry in entries:
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                kept.append(entry)
                continue
            cleared += 1
            if isinstance(getattr(card, "power_bonus_eot", None), int):
                card.power_bonus_eot -= int(entry.get("power_bonus", 0))
            if isinstance(getattr(card, "toughness_bonus_eot", None), int):
                card.toughness_bonus_eot -= int(entry.get("toughness_bonus", 0))
            if entry.get("granted_keywords"):
                kw_eot = ann.get("keywords_eot")
                if isinstance(kw_eot, list):
                    for kw in entry["granted_keywords"]:
                        while kw in kw_eot:
                            kw_eot.remove(kw)
        if kept:
            ann[SANCTIFIED_CHARGE_EOT_KEY] = kept
        else:
            ann.pop(SANCTIFIED_CHARGE_EOT_KEY, None)

    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) if state is not None else None
    if isinstance(players, Mapping):
        for pstate in players.values():
            stats = getattr(pstate, "stats", None)
            if isinstance(stats, dict) and SANCTIFIED_CHARGE_EOT_KEY in stats:
                if turn_sequence is None:
                    stats.pop(SANCTIFIED_CHARGE_EOT_KEY, None)
                else:
                    stats[SANCTIFIED_CHARGE_EOT_KEY] = [
                        r for r in stats[SANCTIFIED_CHARGE_EOT_KEY]
                        if r.get("turn_sequence") != turn_sequence
                    ]
    return cleared
