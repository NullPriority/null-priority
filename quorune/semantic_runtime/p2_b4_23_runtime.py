"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-143`` (``p2-b4-23``).

Cards covered:
1. Spectral Searchlight (``511b1174-8ef7-4d17-93de-01b9b81bda6a``)
   - ``{T}: Choose a player. That player adds one mana of any color they choose.``
   - Mana ability (CR 605.1a): does not target and does not use the stack.
   - Two-step choice: controller chooses a player still in the game, then that
     chosen player chooses one color (``W``, ``U``, ``B``, ``R``, ``G``) and adds
     one mana of that color to their mana pool.

2. Willowdusk, Essence Seer (``94723d61-3e29-4180-91bc-df37c4086a66``)
   - ``{1}, {T}: Choose another target creature. Put a number of +1/+1 counters
     on it equal to the amount of life you gained this turn or the amount of
     life you lost this turn, whichever is greater. Activate only as a sorcery.``
   - Enforces sorcery-speed timing helper (CR 307.5 / 602.5d) and excludes
     Willowdusk itself from legal targets.
   - Reads ``player_gained_life`` and ``player_lost_life`` from canonical
     ``state.turn_history`` at resolution time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..turn_history import current_turn_history_events
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SPECTRAL_SEARCHLIGHT_ORACLE_ID = "511b1174-8ef7-4d17-93de-01b9b81bda6a"
SPECTRAL_SEARCHLIGHT_NAME = "Spectral Searchlight"
SPECTRAL_SEARCHLIGHT_CAPABILITY = (
    "activated.spectral_searchlight.choose_player_add_any_color_mana"
)
SPECTRAL_SEARCHLIGHT_TEMPLATE_ID = "p2-b4-23-spectral-searchlight-v1"
SPECTRAL_SEARCHLIGHT_OP = "p2_b4_23_spectral_searchlight"
SPECTRAL_SEARCHLIGHT_HANDLER_ID = "choice.p2_b4_23.spectral_searchlight.v1"
SPECTRAL_SEARCHLIGHT_EVENT = "p2.b4_23.spectral_searchlight.resolved"
MANA_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")

WILLOWDUSK_ORACLE_ID = "94723d61-3e29-4180-91bc-df37c4086a66"
WILLOWDUSK_NAME = "Willowdusk, Essence Seer"
WILLOWDUSK_CAPABILITY = (
    "activated.willowdusk_essence_seer.sorcery_counters_by_max_life_delta"
)
WILLOWDUSK_TEMPLATE_ID = "p2-b4-23-willowdusk-essence-seer-v1"
WILLOWDUSK_OP = "p2_b4_23_willowdusk_essence_seer"
WILLOWDUSK_HANDLER_ID = "choice.p2_b4_23.willowdusk_essence_seer.v1"
WILLOWDUSK_EVENT = "p2.b4_23.willowdusk_essence_seer.resolved"

_MAIN_PHASE_NAMES: frozenset[str] = frozenset(
    {
        "main",
        "main1",
        "main2",
        "precombat_main",
        "postcombat_main",
    }
)

P2_B4_23_ORACLE_IDS: dict[str, str] = {
    SPECTRAL_SEARCHLIGHT_NAME: SPECTRAL_SEARCHLIGHT_ORACLE_ID,
    WILLOWDUSK_NAME: WILLOWDUSK_ORACLE_ID,
}

P2_B4_23_OPS: frozenset[str] = frozenset(
    {
        SPECTRAL_SEARCHLIGHT_OP,
        WILLOWDUSK_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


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


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


def legal_players_in_game(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted seats of players still in the game."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", {}) or {}
    return tuple(
        sorted(
            str(seat)
            for seat, player_state in players.items()
            if bool(getattr(player_state, "in_game", True))
        )
    )


def legal_other_battlefield_creatures(
    host_or_query: Any,
    source_ref: str,
) -> tuple[str, ...]:
    """Return sorted refs of battlefield, non-phased-out creatures other than ``source_ref``."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if source_ref and card.ref == source_ref:
            continue
        if _is_creature(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def can_activate_willowdusk_sorcery_speed(
    host_or_query: Any,
    actor: str,
) -> bool:
    """Return True if ``actor`` may currently activate a sorcery-speed ability (CR 307.5)."""
    state = _resolve_state(host_or_query)
    if not actor:
        return False
    active = str(getattr(state, "active_player", "") or "")
    if active != actor:
        return False
    priority = getattr(state, "priority_player", None)
    if priority is not None and str(priority) != actor:
        return False
    step = str(getattr(state, "step", "") or "").strip().lower()
    phase = str(getattr(state, "phase", "") or "").strip().lower()
    if step not in _MAIN_PHASE_NAMES and phase not in _MAIN_PHASE_NAMES:
        return False
    stack = getattr(state, "stack", ()) or ()
    if len(stack) > 0:
        return False
    return True


def _sum_turn_life_events(state_or_host: Any, seat: str, kind: str) -> int:
    state = _resolve_state(state_or_host)
    history = getattr(state, "turn_history", None)
    if (
        history is None
        or getattr(history, "schema_version", None) != 1
        or getattr(history, "turn_sequence", None) != getattr(state, "turn_sequence", None)
    ):
        return 0
    events = current_turn_history_events(
        history,
        turn_sequence=state.turn_sequence,
        kind=kind,
    )
    total = 0
    for event in events:
        if getattr(event, "target", None) == seat:
            amount = getattr(event, "amount", 0)
            if isinstance(amount, int) and amount > 0:
                total += amount
    return total


def player_life_gained_this_turn(state_or_host: Any, seat: str) -> int:
    """Return total life gained by ``seat`` during the current turn from ``turn_history``."""
    return _sum_turn_life_events(state_or_host, seat, "player_gained_life")


def player_life_lost_this_turn(state_or_host: Any, seat: str) -> int:
    """Return total life lost by ``seat`` during the current turn from ``turn_history``."""
    return _sum_turn_life_events(state_or_host, seat, "player_lost_life")


def willowdusk_counter_amount(state_or_host: Any, seat: str) -> tuple[int, int, int]:
    """Return ``(life_gained, life_lost, max(life_gained, life_lost))`` for ``seat``."""
    gained = player_life_gained_this_turn(state_or_host, seat)
    lost = player_life_lost_this_turn(state_or_host, seat)
    return gained, lost, max(gained, lost)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SpectralSearchlightIntent:
    """Add one mana of ``chosen_color`` to ``chosen_player``'s mana pool."""

    actor: str
    source_ref: str
    chosen_player: str
    chosen_color: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("SpectralSearchlightIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("SpectralSearchlightIntent requires a valid source_ref")
        if type(self.chosen_player) is not str or not self.chosen_player:
            raise SemanticNodeError(
                "SpectralSearchlightIntent requires a valid chosen_player"
            )
        if type(self.chosen_color) is not str or self.chosen_color not in MANA_COLORS:
            raise SemanticNodeError(
                f"SpectralSearchlightIntent chosen_color must be one of {MANA_COLORS}; "
                f"got {self.chosen_color!r}"
            )


@dataclass(frozen=True, slots=True)
class WillowduskCountersIntent:
    """Put max(life gained this turn, life lost this turn) +1/+1 counters on another creature."""

    actor: str
    source_ref: str
    target_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("WillowduskCountersIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("WillowduskCountersIntent requires a valid source_ref")
        if type(self.target_ref) is not str or not self.target_ref:
            raise SemanticNodeError("WillowduskCountersIntent requires a valid target_ref")


P2_B4_23_INTENT_TYPES: tuple[type, ...] = (
    SpectralSearchlightIntent,
    WillowduskCountersIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_23_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_23_OPS:
        return None
    if raw_effect.get("p2_b4_23_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_23_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_spectral_searchlight(
    sink: Any,
    intent: SpectralSearchlightIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players.get(intent.chosen_player)
    if player_state is None or not bool(getattr(player_state, "in_game", True)):
        details = {
            "outcome": "skipped",
            "reason": "chosen_player_not_in_game",
            "source_ref": intent.source_ref,
            "chosen_player": intent.chosen_player,
            "chosen_color": intent.chosen_color,
            "mana_added": 0,
            "is_mana_ability": True,
        }
        _log_event(
            sink,
            intent.actor,
            SPECTRAL_SEARCHLIGHT_EVENT,
            f"{SPECTRAL_SEARCHLIGHT_NAME}: skipped (player {intent.chosen_player} not in game)",
            details,
        )
        return intent.actor, details

    pool = player_state.mana_pool
    pool[intent.chosen_color] = int(pool.get(intent.chosen_color, 0)) + 1

    details = {
        "outcome": "mana_added",
        "source_ref": intent.source_ref,
        "chosen_player": intent.chosen_player,
        "chosen_color": intent.chosen_color,
        "mana_added": 1,
        "mana_pool_value": int(pool[intent.chosen_color]),
        "is_mana_ability": True,
    }
    _log_event(
        sink,
        intent.actor,
        SPECTRAL_SEARCHLIGHT_EVENT,
        f"{SPECTRAL_SEARCHLIGHT_NAME}: {intent.chosen_player} added {{{intent.chosen_color}}}",
        details,
    )
    return intent.actor, details


def _execute_willowdusk_counters(
    sink: Any,
    intent: WillowduskCountersIntent,
) -> tuple[str, dict[str, Any]]:
    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or target.zone != "battlefield"
        or getattr(target, "phased_out", False)
    ):
        details = {
            "outcome": "fizzled",
            "reason": "target_missing",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "counters_added": 0,
        }
        _log_event(
            sink,
            intent.actor,
            WILLOWDUSK_EVENT,
            f"{WILLOWDUSK_NAME}: fizzled (target missing)",
            details,
        )
        return intent.actor, details

    if target.ref == intent.source_ref:
        details = {
            "outcome": "fizzled",
            "reason": "cannot_target_self",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "counters_added": 0,
        }
        _log_event(
            sink,
            intent.actor,
            WILLOWDUSK_EVENT,
            f"{WILLOWDUSK_NAME}: fizzled (cannot target itself)",
            details,
        )
        return intent.actor, details

    if not _is_creature(sink, target):
        details = {
            "outcome": "fizzled",
            "reason": "target_not_creature",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "counters_added": 0,
        }
        _log_event(
            sink,
            intent.actor,
            WILLOWDUSK_EVENT,
            f"{WILLOWDUSK_NAME}: fizzled (target not a creature)",
            details,
        )
        return intent.actor, details

    gained, lost, amount = willowdusk_counter_amount(sink, intent.actor)
    if amount > 0:
        before = int(target.counters.get("+1/+1", 0))
        target.counters["+1/+1"] = before + amount
    total_counters = int(target.counters.get("+1/+1", 0))

    details = {
        "outcome": "counters_placed" if amount > 0 else "no_life_change",
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_name": target.printed_name,
        "life_gained_this_turn": gained,
        "life_lost_this_turn": lost,
        "counters_added": amount,
        "total_plus_one_counters": total_counters,
    }
    _log_event(
        sink,
        intent.actor,
        WILLOWDUSK_EVENT,
        f"{WILLOWDUSK_NAME}: put {amount} +1/+1 counter(s) on {target.printed_name} "
        f"(gained={gained}, lost={lost})",
        details,
    )
    return intent.actor, details


def execute_p2_b4_23_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SpectralSearchlightIntent):
        return _execute_spectral_searchlight(sink, intent)
    if isinstance(intent, WillowduskCountersIntent):
        return _execute_willowdusk_counters(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_23 intent: {type(intent).__name__}")
