"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-288`` (``p2-b6-48``).

Cards covered:
1. Goblin Psychopath (Creature — Goblin Mutant)
   - ``Whenever this creature attacks or blocks, flip a coin. If you lose the
     flip, the next time it would deal combat damage this turn, it deals that
     damage to you instead.``

2. Interpret the Signs (Sorcery)
   - ``Scry 3, then reveal the top card of your library. Draw cards equal to
     that card's mana value.``
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GOBLIN_NAME = "Goblin Psychopath"
GOBLIN_TEMPLATE_ID = "p2-b6-48-goblin-psychopath-v1"
GOBLIN_OP = "p2_b6_48_goblin_psychopath"
GOBLIN_HANDLER_ID = "choice.p2_b6_48.goblin_psychopath.v1"
GOBLIN_CAPABILITY = "trigger.goblin_psychopath.attack_block_coin_flip_redirect"
GOBLIN_EVENT = "p2.b6_48.goblin_psychopath.resolved"
GOBLIN_REDIRECT_EVENT = "p2.b6_48.goblin_psychopath.redirected"
GOBLIN_STATS_KEY = "p2_b6_48_goblin_psychopath_records"
GOBLIN_SHIELDS_KEY = "p2_b6_48_goblin_psychopath_shields"
GOBLIN_COIN_OUTCOMES: tuple[str, ...] = ("win", "lose")

INTERPRET_NAME = "Interpret the Signs"
INTERPRET_TEMPLATE_ID = "p2-b6-48-interpret-the-signs-v1"
INTERPRET_OP = "p2_b6_48_interpret_the_signs"
INTERPRET_HANDLER_ID = "choice.p2_b6_48.interpret_the_signs.v1"
INTERPRET_CAPABILITY = "spell.interpret_the_signs.scry_three_reveal_draw_mv"
INTERPRET_EVENT = "p2.b6_48.interpret_the_signs.resolved"
INTERPRET_STATS_KEY = "p2_b6_48_interpret_the_signs_records"
INTERPRET_SCRY_COUNT = 3

P2_B6_48_OPS: frozenset[str] = frozenset({GOBLIN_OP, INTERPRET_OP})

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_by_object_id(host_or_query: Any, object_id: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(object_id)


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    """Compute a card's mana value (CR 202.3) using card DB or mana cost."""
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    mana_cost = None
    if card_db is not None and oracle_id:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup):
            entry = lookup(str(oracle_id))
            if entry is not None:
                for attr in ("mana_value", "cmc"):
                    mv = getattr(entry, attr, None)
                    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                        return max(0, int(mv))
                mana_cost = getattr(entry, "mana_cost", None)
                if mana_cost is None and isinstance(entry, Mapping):
                    for key in ("mana_value", "cmc"):
                        mv = entry.get(key)
                        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                            return max(0, int(mv))
                    mana_cost = entry.get("mana_cost")
    if mana_cost is None:
        mana_cost = getattr(card, "mana_cost", None)
    if not mana_cost or not isinstance(mana_cost, str):
        return 0
    return _mana_value_from_cost(mana_cost)


def _mana_value_from_cost(mana_cost: str) -> int:
    """Parse a Scryfall-style mana cost string into its mana value (CR 202.3)."""
    total = 0
    for symbol in _MANA_SYMBOL_RE.findall(mana_cost):
        tok = symbol.strip().upper()
        if not tok or tok in ("X", "Y", "Z"):
            continue
        if tok.isdigit():
            total += int(tok)
        elif "/" in tok:
            parts = [p for p in tok.split("/") if p]
            best = 0
            for part in parts:
                if part.isdigit():
                    best = max(best, int(part))
                elif part not in ("X", "Y", "Z", "P"):
                    best = max(best, 1)
            total += best
        else:
            total += 1
    return total


def _library_top_refs(host_or_query: Any, controller: str, count: int) -> tuple[str, ...]:
    """Return up to ``count`` top library card refs in top-to-bottom order."""
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or []
    cards = getattr(state, "cards", None) or {}
    top_ids = list(reversed(library[-count:]))
    refs: list[str] = []
    for oid in top_ids:
        card = cards.get(oid)
        if card is not None:
            refs.append(str(card.ref))
    return tuple(refs)


def _resolve_card_source_identity(
    host_or_query: Any,
    source_ref: str,
    source_object_id: str,
) -> tuple[str, str]:
    card = _card_by_object_id(host_or_query, source_object_id) if source_object_id else None
    if card is None and source_ref:
        card = _card_by_ref(host_or_query, source_ref)
    if card is not None:
        return str(card.ref), str(card.object_id)
    return source_ref, source_object_id


def apply_goblin_psychopath_combat_damage_replacement(
    sink: Any,
    source_card: Any,
    intended_recipient: str,
    amount: int,
    *,
    is_combat_damage: bool = True,
) -> tuple[str, int, bool]:
    """Apply Goblin Psychopath's CR 614.1a one-shot replacement shield.

    If ``is_combat_damage`` is True, ``amount > 0``, and an unconsumed shield
    matches ``(source_card.ref, source_card.object_id)`` on the current
    ``turn_sequence`` (CR 400.7), consumes one shield and redirects the damage
    to that shield's controller.
    """
    if not is_combat_damage or amount <= 0 or source_card is None:
        return intended_recipient, amount, False
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    src_ref = str(getattr(source_card, "ref", "") or "")
    src_oid = str(getattr(source_card, "object_id", "") or "")
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        shields = stats.get(GOBLIN_SHIELDS_KEY)
        if not isinstance(shields, list):
            continue
        for shield in shields:
            if (
                not shield.get("consumed")
                and shield.get("turn_sequence") == turn_seq
                and shield.get("source_object_id") == src_oid
                and shield.get("source_ref") == src_ref
            ):
                shield["consumed"] = True
                redirect_target = str(shield.get("controller") or getattr(pstate, "seat", intended_recipient))
                target_pstate = players.get(redirect_target)
                if target_pstate is not None and hasattr(target_pstate, "life"):
                    target_pstate.life -= amount
                details = {
                    "source_ref": src_ref,
                    "source_object_id": src_oid,
                    "intended_recipient": intended_recipient,
                    "redirected_to": redirect_target,
                    "amount": amount,
                    "turn_sequence": turn_seq,
                }
                _log_event(
                    sink,
                    redirect_target,
                    GOBLIN_REDIRECT_EVENT,
                    f"{GOBLIN_NAME}: redirected {amount} combat damage to {redirect_target}",
                    details,
                )
                return redirect_target, amount, True
    return intended_recipient, amount, False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GoblinPsychopathCoinFlipIntent:
    controller: str
    source_ref: str
    source_object_id: str
    outcome: str  # "win" or "lose"


@dataclass(frozen=True)
class InterpretTheSignsScryIntent:
    controller: str
    source_ref: str
    bottom_refs: tuple[str, ...]
    top_order: tuple[str, ...]


@dataclass(frozen=True)
class InterpretTheSignsRevealDrawIntent:
    controller: str
    source_ref: str


P2_B6_48_INTENT_TYPES: tuple[type, ...] = (
    GoblinPsychopathCoinFlipIntent,
    InterpretTheSignsScryIntent,
    InterpretTheSignsRevealDrawIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_goblin_psychopath_coin_flip(
    sink: Any,
    intent: GoblinPsychopathCoinFlipIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    src_ref, src_oid = _resolve_card_source_identity(
        sink, intent.source_ref, intent.source_object_id
    )
    outcome = intent.outcome if intent.outcome in GOBLIN_COIN_OUTCOMES else "win"
    shield_installed = outcome == "lose"
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is not None:
        if shield_installed:
            _ensure_stats_list(pstate, GOBLIN_SHIELDS_KEY).append(
                {
                    "controller": intent.controller,
                    "source_ref": src_ref,
                    "source_object_id": src_oid,
                    "turn_sequence": turn_seq,
                    "consumed": False,
                }
            )
    details: dict[str, Any] = {
        "source_ref": src_ref,
        "source_object_id": src_oid,
        "controller": intent.controller,
        "outcome": outcome,
        "shield_installed": shield_installed,
        "turn_sequence": turn_seq,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, GOBLIN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GOBLIN_EVENT,
        f"{GOBLIN_NAME}: coin flip {outcome}"
        + (" (redirect shield armed for this turn)" if shield_installed else ""),
        details,
    )
    return intent.controller, details


def _execute_interpret_the_signs_scry(
    sink: Any,
    intent: InterpretTheSignsScryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        return intent.controller, {
            "source_ref": intent.source_ref,
            "bottom_refs": [],
            "top_refs": [],
        }
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return intent.controller, {
            "source_ref": intent.source_ref,
            "bottom_refs": [],
            "top_refs": [],
        }
    cards = getattr(state, "cards", None) or {}
    look_count = min(INTERPRET_SCRY_COUNT, len(library))
    looked_ids = list(reversed(library[-look_count:]))
    ref_to_oid = {
        str(cards[oid].ref): oid for oid in looked_ids if oid in cards
    }
    bottom_oids: list[str] = []
    seen_bottom: set[str] = set()
    for ref in intent.bottom_refs:
        oid = ref_to_oid.get(ref)
        if oid is not None and oid not in seen_bottom:
            bottom_oids.append(oid)
            seen_bottom.add(oid)
    top_oids: list[str] = []
    seen_top: set[str] = set()
    for ref in intent.top_order:
        oid = ref_to_oid.get(ref)
        if oid is not None and oid not in seen_bottom and oid not in seen_top:
            top_oids.append(oid)
            seen_top.add(oid)
    for oid in looked_ids:
        if oid not in seen_bottom and oid not in seen_top:
            top_oids.append(oid)
            seen_top.add(oid)

    # Rebuild library: bottom cards at index 0 (deepest bottom), untouched middle,
    # and remaining top cards at the end (top_oids[0] at library[-1]).
    remaining_library = library[:-look_count]
    new_library = list(reversed(bottom_oids)) + remaining_library + list(reversed(top_oids))
    library[:] = new_library

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "bottom_refs": [str(cards[oid].ref) for oid in bottom_oids if oid in cards],
        "top_refs": [str(cards[oid].ref) for oid in top_oids if oid in cards],
    }
    return intent.controller, details


def _execute_interpret_the_signs_reveal_draw(
    sink: Any,
    intent: InterpretTheSignsRevealDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "revealed_ref": None,
        "revealed_name": None,
        "mana_value": 0,
        "drawn_refs": [],
    }
    if pstate is None:
        return intent.controller, details
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        _ensure_stats_list(pstate, INTERPRET_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            INTERPRET_EVENT,
            f"{INTERPRET_NAME}: library empty, revealed nothing and drew 0",
            details,
        )
        return intent.controller, details
    cards = getattr(state, "cards", None) or {}
    top_oid = library[-1]
    top_card = cards.get(top_oid)
    if top_card is None:
        _ensure_stats_list(pstate, INTERPRET_STATS_KEY).append(dict(details))
        return intent.controller, details

    mana_value = _card_mana_value(sink, top_card)
    details["revealed_ref"] = str(top_card.ref)
    details["revealed_name"] = str(getattr(top_card, "printed_name", "") or "")
    details["mana_value"] = mana_value

    hand = zones.get("hand")
    if not isinstance(hand, list):
        hand = []
        zones["hand"] = hand
    drawn_refs: list[str] = []
    for _ in range(mana_value):
        if not library:
            break
        drawn_oid = library.pop()
        drawn_card = cards.get(drawn_oid)
        if drawn_card is None:
            continue
        drawn_card.zone = "hand"
        drawn_card.controller = intent.controller
        hand.append(drawn_oid)
        drawn_refs.append(str(drawn_card.ref))
    details["drawn_refs"] = drawn_refs

    _ensure_stats_list(pstate, INTERPRET_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        INTERPRET_EVENT,
        f"{INTERPRET_NAME}: revealed {details['revealed_name'] or details['revealed_ref']} "
        f"(mana value {mana_value}), drew {len(drawn_refs)} card(s)",
        details,
    )
    return intent.controller, details


def execute_p2_b6_48_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GoblinPsychopathCoinFlipIntent):
        return _execute_goblin_psychopath_coin_flip(sink, intent)
    if isinstance(intent, InterpretTheSignsScryIntent):
        return _execute_interpret_the_signs_scry(sink, intent)
    if isinstance(intent, InterpretTheSignsRevealDrawIntent):
        return _execute_interpret_the_signs_reveal_draw(sink, intent)
    raise TypeError(f"Unsupported p2_b6_48 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_48_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_48_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    return bound
