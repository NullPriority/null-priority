"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-118`` (``p2-b3-58``).

Cards covered:
1. Risky Move (``1a4c03ab-519a-4840-893a-769dfc5cf161``, ONS)
   - ``At the beginning of each player's upkeep, that player gains control of
     this enchantment.``
   - ``When you gain control of this enchantment from another player, choose a
     creature you control and an opponent. Flip a coin. If you lose the flip,
     that opponent gains control of that creature.``

2. Squee's Revenge (``3c9f3f26-339e-459e-9847-4e33aafb6f9b``, APC)
   - ``Choose a number. Flip a coin that many times or until you lose a flip,
     whichever comes first. If you win all the flips, draw two cards for each
     flip.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.random_selection import resolve_coin
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RISKY_MOVE_ORACLE_ID = "1a4c03ab-519a-4840-893a-769dfc5cf161"
RISKY_MOVE_NAME = "Risky Move"
RISKY_MOVE_UPKEEP_CAPABILITY = "trigger.risky_move.upkeep_control_transfer"
RISKY_MOVE_GAIN_CONTROL_CAPABILITY = "trigger.risky_move.gain_control_coin_flip"
RISKY_MOVE_UPKEEP_TEMPLATE_ID = "p2-b3-58-risky-move-upkeep-v1"
RISKY_MOVE_GAIN_CONTROL_TEMPLATE_ID = "p2-b3-58-risky-move-gain-control-v1"
RISKY_MOVE_UPKEEP_OP = "p2_b3_58_risky_move_upkeep"
RISKY_MOVE_GAIN_CONTROL_OP = "p2_b3_58_risky_move_gain_control"
RISKY_MOVE_CHOOSE_OPPONENT_OP = "p2_b3_58_risky_move_choose_opponent"
RISKY_MOVE_UPKEEP_HANDLER_ID = "choice.p2_b3_58.risky_move_upkeep.v1"
RISKY_MOVE_GAIN_CONTROL_HANDLER_ID = "choice.p2_b3_58.risky_move_gain_control.v1"
RISKY_MOVE_CHOOSE_OPPONENT_HANDLER_ID = "choice.p2_b3_58.risky_move_choose_opponent.v1"
RISKY_MOVE_CONTROL_EVENT = "p2.b3_58.risky_move.control_transferred"
RISKY_MOVE_FLIP_EVENT = "p2.b3_58.risky_move.coin_flipped"
RISKY_MOVE_CREATURE_EVENT = "p2.b3_58.risky_move.creature_transferred"

SQUEES_REVENGE_ORACLE_ID = "3c9f3f26-339e-459e-9847-4e33aafb6f9b"
SQUEES_REVENGE_NAME = "Squee's Revenge"
SQUEES_REVENGE_CAPABILITY = "spell.squees_revenge.coin_flip_draw"
SQUEES_REVENGE_TEMPLATE_ID = "p2-b3-58-squees-revenge-v1"
SQUEES_REVENGE_OP = "p2_b3_58_squees_revenge"
SQUEES_REVENGE_HANDLER_ID = "choice.p2_b3_58.squees_revenge.v1"
SQUEES_REVENGE_EVENT = "p2.b3_58.squees_revenge.resolved"

VALID_COIN_CALLS: tuple[str, ...] = ("heads", "tails")

P2_B3_58_ORACLE_IDS: dict[str, str] = {
    RISKY_MOVE_NAME: RISKY_MOVE_ORACLE_ID,
    SQUEES_REVENGE_NAME: SQUEES_REVENGE_ORACLE_ID,
}

P2_B3_58_OPS: frozenset[str] = frozenset(
    {
        RISKY_MOVE_UPKEEP_OP,
        RISKY_MOVE_GAIN_CONTROL_OP,
        RISKY_MOVE_CHOOSE_OPPONENT_OP,
        SQUEES_REVENGE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(host, "state", None)
    if state is None:
        return None
    return next(
        (card for card in state.cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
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
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_on_battlefield(card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and not bool(getattr(card, "phased_out", False))
    )


def is_creature_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "Creature" in types


def _live_players(host: Any) -> tuple[str, ...]:
    state = getattr(host, "state", None)
    if state is None:
        return ()
    players = getattr(state, "players", {})
    live: list[str] = []
    for name, player in players.items():
        if not bool(getattr(player, "lost", False)) and not bool(
            getattr(player, "eliminated", False)
        ):
            live.append(str(name))
    return tuple(live)


def _game_seed(host: Any) -> Any:
    config = getattr(host, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    state = getattr(host, "state", None)
    if state is not None:
        cfg = getattr(state, "config", None)
        if cfg is not None and getattr(cfg, "seed", None) is not None:
            return cfg.seed
        seed = getattr(state, "seed", None)
        if seed is not None:
            return seed
    return 0


def _turn_sequence(host: Any) -> int:
    state = getattr(host, "state", None)
    return int(getattr(state, "turn_sequence", 0) or 0)


def _emit_log(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _record_annotation(sink: Any, entry: dict[str, Any]) -> None:
    state = getattr(sink, "state", None)
    if state is not None and isinstance(getattr(state, "annotations", None), list):
        state.annotations.append(entry)


def _participants_for_coin(sink: Any, actor: str) -> tuple[str, ...]:
    live = _live_players(sink)
    if actor in live:
        return live
    state = getattr(sink, "state", None)
    all_players = tuple(str(p) for p in getattr(state, "players", {}).keys())
    if actor in all_players:
        return all_players
    return (actor,)


def controlled_creature_refs(host: Any, controller: str) -> tuple[str, ...]:
    state = getattr(host, "state", None)
    if state is None:
        return ()
    refs: list[str] = []
    for card in state.cards.values():
        if (
            _is_on_battlefield(card)
            and getattr(card, "controller", None) == controller
            and is_creature_card(host, card)
            and isinstance(getattr(card, "ref", None), str)
            and card.ref
        ):
            refs.append(card.ref)
    return tuple(sorted(refs))


def live_opponents(host: Any, actor: str) -> tuple[str, ...]:
    return tuple(p for p in _live_players(host) if p != actor)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RiskyMoveUpkeepIntent:
    actor: str
    source_ref: str
    upkeep_player: str
    reason: str = "risky_move_upkeep"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("RiskyMoveUpkeepIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("RiskyMoveUpkeepIntent requires a valid source_ref")
        if type(self.upkeep_player) is not str or not self.upkeep_player:
            raise SemanticNodeError("RiskyMoveUpkeepIntent requires a valid upkeep_player")


@dataclass(frozen=True, slots=True)
class RiskyMoveFlipIntent:
    actor: str
    source_ref: str
    creature_ref: str | None
    opponent: str | None
    call: str = "heads"
    reason: str = "risky_move_gain_control"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("RiskyMoveFlipIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("RiskyMoveFlipIntent requires a valid source_ref")
        if self.creature_ref is not None and (
            type(self.creature_ref) is not str or not self.creature_ref
        ):
            raise SemanticNodeError("RiskyMoveFlipIntent creature_ref must be a nonempty string or None")
        if self.opponent is not None and (
            type(self.opponent) is not str or not self.opponent
        ):
            raise SemanticNodeError("RiskyMoveFlipIntent opponent must be a nonempty string or None")
        if self.call not in VALID_COIN_CALLS:
            raise SemanticNodeError(f"RiskyMoveFlipIntent call must be one of {VALID_COIN_CALLS!r}")


@dataclass(frozen=True, slots=True)
class SqueesRevengeIntent:
    actor: str
    source_ref: str
    chosen_number: int
    call: str = "heads"
    reason: str = "squees_revenge"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("SqueesRevengeIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("SqueesRevengeIntent requires a valid source_ref")
        if type(self.chosen_number) is not int or self.chosen_number < 0:
            raise SemanticNodeError("SqueesRevengeIntent chosen_number must be a non-negative integer")
        if self.call not in VALID_COIN_CALLS:
            raise SemanticNodeError(f"SqueesRevengeIntent call must be one of {VALID_COIN_CALLS!r}")


P2_B3_58_INTENT_TYPES: tuple[type, ...] = (
    RiskyMoveUpkeepIntent,
    RiskyMoveFlipIntent,
    SqueesRevengeIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_risky_move_upkeep_intent(
    sink: Any, intent: RiskyMoveUpkeepIntent
) -> tuple[str, dict[str, Any]]:
    card = _card_by_ref(sink, intent.source_ref)
    if not _is_on_battlefield(card):
        return intent.actor, {
            "transferred": False,
            "triggered_gain_control": False,
            "reason": "source_left_battlefield",
        }

    live = _live_players(sink)
    if intent.upkeep_player not in live:
        return intent.actor, {
            "transferred": False,
            "triggered_gain_control": False,
            "reason": "upkeep_player_not_in_game",
        }

    previous_controller = str(card.controller)
    if previous_controller == intent.upkeep_player:
        return intent.actor, {
            "transferred": False,
            "triggered_gain_control": False,
            "previous_controller": previous_controller,
            "new_controller": previous_controller,
            "reason": "already_controlled",
        }

    sink.change_control(card.object_id, intent.upkeep_player, reason=intent.reason)
    details = {
        "source_ref": intent.source_ref,
        "previous_controller": previous_controller,
        "new_controller": intent.upkeep_player,
        "triggered_gain_control": True,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b3_58_risky_move_control_gained",
            "turn_sequence": _turn_sequence(sink),
            **details,
        },
    )
    _emit_log(
        sink,
        intent.upkeep_player,
        RISKY_MOVE_CONTROL_EVENT,
        f"{intent.upkeep_player} gained control of {RISKY_MOVE_NAME} from {previous_controller}.",
        details,
    )
    return intent.upkeep_player, {
        "transferred": True,
        **details,
    }


def execute_risky_move_flip_intent(
    sink: Any, intent: RiskyMoveFlipIntent
) -> tuple[str, dict[str, Any]]:
    seed = _game_seed(sink)
    turn_seq = _turn_sequence(sink)
    instruction_key = (
        f"p2-b3-58:risky-move:{intent.source_ref}:{turn_seq}:"
        f"{intent.actor}:{intent.creature_ref or 'none'}:{intent.opponent or 'none'}"
    )
    participants = _participants_for_coin(sink, intent.actor)
    outcome = resolve_coin(
        seed=seed,
        instruction_key=instruction_key,
        seat=intent.actor,
        participants=participants,
        call=intent.call,
        caller=intent.actor,
    )
    won = bool(outcome.flipper_won)
    transferred = False
    transfer_reason: str | None = None

    if not won:
        if intent.creature_ref is None:
            transfer_reason = "no_creature_chosen"
        elif intent.opponent is None:
            transfer_reason = "no_opponent_chosen"
        elif intent.opponent not in _live_players(sink) or intent.opponent == intent.actor:
            transfer_reason = "opponent_not_valid"
        else:
            creature = _card_by_ref(sink, intent.creature_ref)
            if not _is_on_battlefield(creature):
                transfer_reason = "creature_left_battlefield"
            elif getattr(creature, "controller", None) != intent.actor:
                transfer_reason = "creature_controller_changed"
            elif not is_creature_card(sink, creature):
                transfer_reason = "object_not_creature"
            else:
                sink.change_control(
                    creature.object_id,
                    intent.opponent,
                    reason="risky_move_lost_flip",
                )
                transferred = True
                _emit_log(
                    sink,
                    intent.actor,
                    RISKY_MOVE_CREATURE_EVENT,
                    f"{intent.opponent} gained control of {intent.creature_ref} from {RISKY_MOVE_NAME}.",
                    {
                        "source_ref": intent.source_ref,
                        "creature_ref": intent.creature_ref,
                        "previous_controller": intent.actor,
                        "new_controller": intent.opponent,
                    },
                )
    else:
        transfer_reason = "won_flip"

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "creature_ref": intent.creature_ref,
        "opponent": intent.opponent,
        "call": intent.call,
        "face": outcome.face,
        "won": won,
        "transferred": transferred,
        "reason": transfer_reason,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b3_58_risky_move_flip",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        RISKY_MOVE_FLIP_EVENT,
        f"{intent.actor} {'won' if won else 'lost'} the coin flip for {RISKY_MOVE_NAME} (face={outcome.face}).",
        details,
    )
    return intent.actor, details


def execute_squees_revenge_intent(
    sink: Any, intent: SqueesRevengeIntent
) -> tuple[str, dict[str, Any]]:
    seed = _game_seed(sink)
    turn_seq = _turn_sequence(sink)
    participants = _participants_for_coin(sink, intent.actor)
    flips: list[dict[str, Any]] = []
    won_all = True

    for idx in range(intent.chosen_number):
        instruction_key = (
            f"p2-b3-58:squees-revenge:{intent.source_ref}:{turn_seq}:"
            f"{intent.actor}:flip-{idx}"
        )
        outcome = resolve_coin(
            seed=seed,
            instruction_key=instruction_key,
            seat=intent.actor,
            participants=participants,
            call=intent.call,
            caller=intent.actor,
        )
        won = bool(outcome.flipper_won)
        flips.append(
            {
                "index": idx,
                "call": intent.call,
                "face": outcome.face,
                "won": won,
            }
        )
        if not won:
            won_all = False
            break

    cards_drawn = 0
    if won_all and intent.chosen_number > 0:
        draw_count = 2 * intent.chosen_number
        sink.draw(intent.actor, draw_count)
        cards_drawn = draw_count

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "chosen_number": intent.chosen_number,
        "flips_performed": len(flips),
        "flips": flips,
        "won_all": won_all,
        "cards_drawn": cards_drawn,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b3_58_squees_revenge",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        SQUEES_REVENGE_EVENT,
        (
            f"{SQUEES_REVENGE_NAME}: {intent.actor} chose {intent.chosen_number}, "
            f"flipped {len(flips)} time(s), won_all={won_all}, drew {cards_drawn} card(s)."
        ),
        details,
    )
    return intent.actor, details


def execute_p2_b3_58_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RiskyMoveUpkeepIntent):
        return execute_risky_move_upkeep_intent(sink, intent)
    if isinstance(intent, RiskyMoveFlipIntent):
        return execute_risky_move_flip_intent(sink, intent)
    if isinstance(intent, SqueesRevengeIntent):
        return execute_squees_revenge_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_58 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_58_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_58_OPS:
        return None
    if raw_effect.get("p2_b3_58_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_58_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    if op == RISKY_MOVE_UPKEEP_OP and not bound.get("_upkeep_player"):
        details = getattr(item, "event_details", None) or getattr(item, "details", None)
        upkeep_player = None
        if isinstance(details, Mapping):
            upkeep_player = details.get("player") or details.get("active_player")
        if not upkeep_player:
            state = getattr(host, "state", None)
            upkeep_player = getattr(state, "active_player", None)
        if isinstance(upkeep_player, str) and upkeep_player:
            bound["_upkeep_player"] = upkeep_player

    return bound
