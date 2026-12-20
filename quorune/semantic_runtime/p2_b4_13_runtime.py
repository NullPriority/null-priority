"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-133`` (``p2-b4-13``).

Cards covered:
1. Danse Macabre (``a9c58cfe-9630-48fa-84ad-50268eb725ed``, {3}{B}{B}, Sorcery)
   - ``Each player sacrifices a nontoken creature of their choice. Roll a d20
     and add the toughness of the creature you sacrificed this way.
     1—14 | Return a creature card put into a graveyard this way to the
     battlefield under your control.
     15+ | Return up to two creature cards put into graveyards this way to the
     battlefield under your control.``

2. Diviner's Portent (``119585c7-ddfa-47ed-b2f8-488ebc156222``, {X}{U}{U}{U}, Instant)
   - ``Roll a d20 and add the number of cards in your hand.
     1—14 | Draw X cards.
     15+ | Scry X, then draw X cards.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from ..rules.random_selection import log_numeric_result, roll_fixed_die
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DANSE_MACABRE_ORACLE_ID = "a9c58cfe-9630-48fa-84ad-50268eb725ed"
DANSE_MACABRE_NAME = "Danse Macabre"
DANSE_MACABRE_CAPABILITY = "spell.danse_macabre.apnap_sac_nontoken_d20_reanimate"
DANSE_MACABRE_TEMPLATE_ID = "p2-b4-13-danse-macabre-v1"
DANSE_MACABRE_OP = "p2_b4_13_danse_macabre"
DANSE_MACABRE_HANDLER_ID = "choice.p2_b4_13.danse_macabre.v1"
DANSE_MACABRE_SAC_EVENT = "p2.b4_13.danse_macabre.sacrificed_and_rolled"
DANSE_MACABRE_EVENT = "p2.b4_13.danse_macabre.resolved"
DANSE_MACABRE_RECEIPT_ANNOTATION = "p2_b4_13_danse_macabre_receipt"

DIVINERS_PORTENT_ORACLE_ID = "119585c7-ddfa-47ed-b2f8-488ebc156222"
DIVINERS_PORTENT_NAME = "Diviner's Portent"
DIVINERS_PORTENT_CAPABILITY = "spell.diviners_portent.d20_hand_size_scry_draw_x"
DIVINERS_PORTENT_TEMPLATE_ID = "p2-b4-13-diviners-portent-v1"
DIVINERS_PORTENT_OP = "p2_b4_13_diviners_portent"
DIVINERS_PORTENT_HANDLER_ID = "choice.p2_b4_13.diviners_portent.v1"
DIVINERS_PORTENT_EVENT = "p2.b4_13.diviners_portent.resolved"

P2_B4_13_ORACLE_IDS: dict[str, str] = {
    DANSE_MACABRE_NAME: DANSE_MACABRE_ORACLE_ID,
    DIVINERS_PORTENT_NAME: DIVINERS_PORTENT_ORACLE_ID,
}

P2_B4_13_OPS: frozenset[str] = frozenset(
    {
        DANSE_MACABRE_OP,
        DIVINERS_PORTENT_OP,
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
    printing = getattr(card, "printing", None)
    if printing is not None:
        tl = getattr(printing, "type_line", None)
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _is_token(card: Any) -> bool:
    if getattr(card, "is_token", False):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("is_token"):
        return True
    return False


def _creature_toughness_lki(host_or_query: Any, card: Any) -> int:
    """Measure effective toughness (Layer 7c) as LKI before sacrifice."""
    query_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            val = query_fn(card, _maximum_layer=None).effective_toughness
            if type(val) is int:
                return val
            if isinstance(val, (int, float)):
                return int(val)
        except Exception:
            pass
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            raw = data.get("toughness")
            if raw is not None:
                try:
                    return int(raw)
                except (TypeError, ValueError):
                    pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("toughness") is not None:
        try:
            return int(ann["toughness"])
        except (TypeError, ValueError):
            pass
    printing = getattr(card, "printing", None)
    if printing is not None:
        raw = getattr(printing, "toughness", None)
        if raw is not None:
            try:
                return int(raw)
            except (TypeError, ValueError):
                pass
    return 0


def _active_players_in_apnap_order(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    turn_order = tuple(getattr(state, "turn_order", ()))
    if not turn_order:
        return (actor,)
    active_seat = getattr(state, "active_player", None) or turn_order[0]
    if active_seat not in turn_order:
        active_seat = turn_order[0]
    ordered = apnap_order(turn_order, active_seat)
    live: list[str] = []
    for seat in ordered:
        ps = state.players.get(seat)
        if ps is not None and getattr(ps, "lost", False):
            continue
        if ps is not None:
            live.append(seat)
    return tuple(live)


def legal_nontoken_creatures(host_or_query: Any, player: str) -> tuple[str, ...]:
    """Return sorted refs of nontoken phased-in creatures controlled by ``player``."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if card.controller != player:
            continue
        if _is_token(card):
            continue
        if _is_creature(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def danse_macabre_receipt_for_stack(state: Any, stack_ref: str) -> Mapping[str, Any] | None:
    """Return the recorded Danse Macabre sacrifice/roll receipt for ``stack_ref``."""
    annotations = getattr(state, "annotations", ())
    if not isinstance(annotations, (list, tuple)):
        return None
    for entry in reversed(annotations):
        if (
            isinstance(entry, Mapping)
            and entry.get("kind") == DANSE_MACABRE_RECEIPT_ANNOTATION
            and entry.get("stack_ref") == stack_ref
        ):
            return entry
    return None


def _roll_d20_for_spell(
    host: Any,
    *,
    instruction_key: str,
    seat: str,
    override: Any = None,
) -> int:
    if type(override) is int and 1 <= override <= 20:
        return override
    state = _resolve_state(host)
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    return roll_fixed_die(20, seed=seed, instruction_key=instruction_key, seat=seat)


def _log_event(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DanseMacabreSacrificeIntent:
    """Execute simultaneous sacrifices and the d20 + toughness roll for Danse Macabre."""

    actor: str
    source_ref: str
    stack_ref: str
    chosen_sacs: tuple[tuple[str, str], ...]
    d20_roll_override: int | None = None

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_ref, self.stack_ref)):
            raise SemanticNodeError(
                "DanseMacabreSacrificeIntent requires nonempty actor, source_ref, and stack_ref"
            )
        if not isinstance(self.chosen_sacs, tuple):
            raise SemanticNodeError("DanseMacabreSacrificeIntent chosen_sacs must be a tuple")
        for pair in self.chosen_sacs:
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or any(type(v) is not str or not v for v in pair)
            ):
                raise SemanticNodeError(
                    "DanseMacabreSacrificeIntent chosen_sacs entries must be (player, card_ref) pairs"
                )
        if self.d20_roll_override is not None and (
            type(self.d20_roll_override) is not int or not (1 <= self.d20_roll_override <= 20)
        ):
            raise SemanticNodeError(
                "DanseMacabreSacrificeIntent d20_roll_override must be None or an int in 1..20"
            )


@dataclass(frozen=True, slots=True)
class DanseMacabreReturnIntent:
    """Return chosen creature cards put into graveyards by Danse Macabre to the battlefield."""

    actor: str
    source_ref: str
    stack_ref: str
    chosen_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_ref, self.stack_ref)):
            raise SemanticNodeError(
                "DanseMacabreReturnIntent requires nonempty actor, source_ref, and stack_ref"
            )
        if not isinstance(self.chosen_refs, tuple) or any(
            type(r) is not str or not r for r in self.chosen_refs
        ):
            raise SemanticNodeError(
                "DanseMacabreReturnIntent chosen_refs must be a tuple of nonempty strings"
            )
        if len(set(self.chosen_refs)) != len(self.chosen_refs):
            raise SemanticNodeError("DanseMacabreReturnIntent chosen_refs must be distinct")


@dataclass(frozen=True, slots=True)
class DivinersPortentIntent:
    """Execute the d20 roll log and/or draw X portion of Diviner's Portent."""

    actor: str
    source_ref: str
    stack_ref: str
    d20_roll: int
    hand_count: int
    total: int
    x_value: int
    log_roll: bool
    draw_x: bool

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.source_ref, self.stack_ref)):
            raise SemanticNodeError(
                "DivinersPortentIntent requires nonempty actor, source_ref, and stack_ref"
            )
        if type(self.d20_roll) is not int or not (1 <= self.d20_roll <= 20):
            raise SemanticNodeError("DivinersPortentIntent d20_roll must be an int in 1..20")
        if type(self.hand_count) is not int or self.hand_count < 0:
            raise SemanticNodeError("DivinersPortentIntent hand_count must be a nonnegative int")
        if type(self.total) is not int:
            raise SemanticNodeError("DivinersPortentIntent total must be an int")
        if type(self.x_value) is not int or self.x_value < 0:
            raise SemanticNodeError("DivinersPortentIntent x_value must be a nonnegative int")
        if type(self.log_roll) is not bool or type(self.draw_x) is not bool:
            raise SemanticNodeError("DivinersPortentIntent log_roll and draw_x must be bools")


P2_B4_13_INTENT_TYPES: tuple[type, ...] = (
    DanseMacabreSacrificeIntent,
    DanseMacabreReturnIntent,
    DivinersPortentIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_13_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_13_OPS:
        return None
    if raw_effect.get("p2_b4_13_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_13_version for op={op!r}")

    actor = getattr(item, "controller", None)
    if type(actor) is not str or not actor:
        raise SemanticNodeError(f"{op} requires a valid controller")
    stack_ref = str(getattr(item, "ref", "") or "")
    source_ref = str(getattr(item, "source_ref", None) or stack_ref)
    context = getattr(item, "context", None) or {}
    override = context.get("d20_roll_override") if isinstance(context, Mapping) else None
    valid_override = override if type(override) is int and 1 <= override <= 20 else None

    if op == DANSE_MACABRE_OP:
        players = _active_players_in_apnap_order(host, actor)
        return {
            "op": DANSE_MACABRE_OP,
            "p2_b4_13_version": 1,
            "_phase": "sacrifice",
            "_actor": actor,
            "_source_ref": source_ref,
            "_stack_ref": stack_ref,
            "_remaining_players": players,
            "_chosen_sacs": (),
            "_d20_roll_override": valid_override,
        }

    if op == DIVINERS_PORTENT_OP:
        raw_x = raw_effect.get("x_value")
        if raw_x is None:
            raw_x = getattr(item, "x_value", 0)
        x_value = 0 if raw_x is None else int(raw_x)
        if x_value < 0:
            raise SemanticNodeError(f"{DIVINERS_PORTENT_NAME} requires non-negative x_value")

        state = _resolve_state(host)
        ps = state.players.get(actor)
        hand_count = len(ps.zones.get("hand", ())) if ps is not None else 0
        turn_seq = getattr(state, "turn_sequence", 0)
        roll_key = f"p2_b4_13:diviners_portent:v1|{source_ref}|{turn_seq}|{stack_ref}"
        d20_roll = _roll_d20_for_spell(
            host,
            instruction_key=roll_key,
            seat=actor,
            override=valid_override,
        )
        total = d20_roll + hand_count
        return {
            "op": DIVINERS_PORTENT_OP,
            "p2_b4_13_version": 1,
            "_phase": "roll",
            "_actor": actor,
            "_source_ref": source_ref,
            "_stack_ref": stack_ref,
            "_x_value": x_value,
            "_d20_roll": d20_roll,
            "_hand_count": hand_count,
            "_total": total,
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_danse_macabre_sacrifice(
    sink: Any,
    intent: DanseMacabreSacrificeIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    # 1. Revalidate and snapshot LKI toughness BEFORE sacrificing any creature.
    to_sac: list[tuple[str, Any]] = []
    actor_toughness = 0
    for player, card_ref in intent.chosen_sacs:
        card = _card_by_ref(sink, card_ref)
        if (
            card is None
            or card.zone != "battlefield"
            or getattr(card, "phased_out", False)
            or card.controller != player
            or _is_token(card)
            or not _is_creature(sink, card)
        ):
            continue
        if player == intent.actor:
            actor_toughness = _creature_toughness_lki(sink, card)
        to_sac.append((player, card))

    # 2. Sacrifice all chosen nontoken creatures simultaneously.
    sacrificed_refs: list[str] = []
    for _player, card in to_sac:
        moved = sink.move_card(
            card.object_id,
            "graveyard",
            reason="sacrifice",
        )
        if moved is not None and moved.zone == "graveyard":
            sacrificed_refs.append(moved.ref)

    # 3. Roll a d20 and add the toughness of the creature the controller sacrificed.
    turn_seq = getattr(state, "turn_sequence", 0)
    roll_key = f"p2_b4_13:danse_macabre:v1|{intent.source_ref}|{turn_seq}|{intent.stack_ref}"
    d20_roll = _roll_d20_for_spell(
        sink,
        instruction_key=roll_key,
        seat=intent.actor,
        override=intent.d20_roll_override,
    )
    total = d20_roll + actor_toughness
    outcome_band = "15+" if total >= 15 else "1-14"

    logger = getattr(sink, "_log", None)
    if callable(logger):
        log_numeric_result(
            sink,
            controller=intent.actor,
            stack_ref=intent.stack_ref,
            sides=20,
            result=d20_roll,
        )

    receipt = {
        "kind": DANSE_MACABRE_RECEIPT_ANNOTATION,
        "stack_ref": intent.stack_ref,
        "source_ref": intent.source_ref,
        "actor": intent.actor,
        "sacrificed_refs": list(sacrificed_refs),
        "toughness_modifier": actor_toughness,
        "d20_roll": d20_roll,
        "total": total,
        "outcome_band": outcome_band,
        "turn_sequence": turn_seq,
    }
    state.annotations.append(receipt)

    details = {
        "outcome": "sacrificed_and_rolled",
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "sacrificed_refs": list(sacrificed_refs),
        "toughness_modifier": actor_toughness,
        "d20_roll": d20_roll,
        "total": total,
        "outcome_band": outcome_band,
    }
    _log_event(
        sink,
        intent.actor,
        DANSE_MACABRE_SAC_EVENT,
        f"{DANSE_MACABRE_NAME}: sacrificed {len(sacrificed_refs)} nontoken creature(s); rolled {d20_roll} + ({actor_toughness}) = {total} ({outcome_band})",
        details,
    )
    return intent.actor, details


def _execute_danse_macabre_return(
    sink: Any,
    intent: DanseMacabreReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    receipt = danse_macabre_receipt_for_stack(state, intent.stack_ref)
    if receipt is None:
        raise SemanticNodeError(f"{DANSE_MACABRE_NAME}: missing sacrifice/roll receipt for {intent.stack_ref}")
    allowed = set(str(r) for r in receipt.get("sacrificed_refs", ()))
    total = int(receipt.get("total", 0))
    max_allowed = 2 if total >= 15 else 1
    if len(intent.chosen_refs) > max_allowed:
        raise SemanticNodeError(
            f"{DANSE_MACABRE_NAME}: band allows at most {max_allowed} card(s), got {len(intent.chosen_refs)}"
        )

    returned_refs: list[str] = []
    for ref in intent.chosen_refs:
        if ref not in allowed:
            continue
        card = _card_by_ref(sink, ref)
        if card is None or card.zone != "graveyard" or not _is_creature(sink, card):
            continue
        moved = sink.move_card(
            card.object_id,
            "battlefield",
            controller=intent.actor,
            reason=DANSE_MACABRE_NAME,
        )
        if moved is not None:
            returned_refs.append(moved.ref)

    details = {
        "outcome": "returned" if returned_refs else "none_returned",
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "returned_refs": returned_refs,
        "d20_roll": receipt.get("d20_roll"),
        "toughness_modifier": receipt.get("toughness_modifier"),
        "total": total,
        "outcome_band": receipt.get("outcome_band"),
    }
    _log_event(
        sink,
        intent.actor,
        DANSE_MACABRE_EVENT,
        f"{DANSE_MACABRE_NAME}: returned {len(returned_refs)} creature card(s) to the battlefield under {intent.actor}'s control",
        details,
    )
    return intent.actor, details


def _execute_diviners_portent(
    sink: Any,
    intent: DivinersPortentIntent,
) -> tuple[str, dict[str, Any]]:
    outcome_band = "15+" if intent.total >= 15 else "1-14"
    if intent.log_roll:
        logger = getattr(sink, "_log", None)
        if callable(logger):
            log_numeric_result(
                sink,
                controller=intent.actor,
                stack_ref=intent.stack_ref,
                sides=20,
                result=intent.d20_roll,
            )

    drawn_refs: list[str] = []
    if intent.draw_x and intent.x_value > 0:
        drawn_refs = list(
            sink.draw(intent.actor, intent.x_value, reason=DIVINERS_PORTENT_NAME)
        )

    should_log_resolved = intent.draw_x or intent.x_value == 0 or (intent.log_roll and outcome_band == "1-14")
    details = {
        "outcome": outcome_band,
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "d20_roll": intent.d20_roll,
        "hand_count": intent.hand_count,
        "total": intent.total,
        "outcome_band": outcome_band,
        "x_value": intent.x_value,
        "scried": outcome_band == "15+" and intent.x_value > 0,
        "drawn_count": len(drawn_refs),
        "drawn_refs": drawn_refs,
    }
    if should_log_resolved:
        _log_event(
            sink,
            intent.actor,
            DIVINERS_PORTENT_EVENT,
            f"{DIVINERS_PORTENT_NAME}: rolled {intent.d20_roll} + {intent.hand_count} = {intent.total} ({outcome_band}); X={intent.x_value}, drew {len(drawn_refs)}",
            details,
        )
    return intent.actor, details


def execute_p2_b4_13_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DanseMacabreSacrificeIntent):
        return _execute_danse_macabre_sacrifice(sink, intent)
    if isinstance(intent, DanseMacabreReturnIntent):
        return _execute_danse_macabre_return(sink, intent)
    if isinstance(intent, DivinersPortentIntent):
        return _execute_diviners_portent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_13 intent: {type(intent).__name__}")
