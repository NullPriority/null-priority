"""Stage B runtime helpers and stack binders for P2 Batch 3 ``p2-sb-65`` (``p2-b3-05``).

Cards covered:
1. Traverse Eternity (``ac5c2975-6a56-42c7-97c5-6a0e75c000bb``)
   - Draw cards equal to the greatest mana value among historic permanents you control.
   - Artifacts, legendaries, and Sagas are historic (CR 700.6).
   - X in a permanent's mana cost counts as 0 when determining mana value
     (CR 202.3e / ruling 54436).
   - Evaluated at resolution time (CR 608.2h) in ``bind_p2_b3_05_effect`` and
     dispatched through the engine's standard CR 121 ``draw`` pipeline.

2. Truth or Consequences (``58d944fb-d1ba-4141-baaf-37dd10978656``)
   - Secret council: each active player secretly votes for ``"truth"`` or
     ``"consequences"``, then those votes are revealed simultaneously via
     ``RecordChoiceIntent``.
   - Controller draws cards equal to the number of ``"truth"`` votes.
   - Then chooses an active opponent at random via deterministic RNG seeded from
     game state and deals 3 damage per ``"consequences"`` vote to that player
     through ``damage_fixed_set``.
"""

from __future__ import annotations

from random import Random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order, mana_value_from_cost

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TRAVERSE_ETERNITY_ORACLE_ID = "ac5c2975-6a56-42c7-97c5-6a0e75c000bb"
TRAVERSE_ETERNITY_NAME = "Traverse Eternity"
TRAVERSE_ETERNITY_CAPABILITY = "spell.traverse_eternity.draw_greatest_historic_mv"
TRAVERSE_ETERNITY_TEMPLATE_ID = "p2-b3-05-traverse-eternity-resolve-v1"
TRAVERSE_ETERNITY_OP = "p2_b3_05_traverse_eternity_draw"
TRAVERSE_ETERNITY_HANDLER_ID = "choice.p2_b3_05.traverse_eternity_draw.v1"
TRAVERSE_ETERNITY_DEPS: tuple[str, ...] = (
    "zone.draw.library_to_hand",
)

TRUTH_OR_CONSEQUENCES_ORACLE_ID = "58d944fb-d1ba-4141-baaf-37dd10978656"
TRUTH_OR_CONSEQUENCES_NAME = "Truth or Consequences"
TRUTH_OR_CONSEQUENCES_CAPABILITY = "spell.truth_or_consequences.secret_council_draw_random_damage"
TRUTH_OR_CONSEQUENCES_TEMPLATE_ID = "p2-b3-05-truth-or-consequences-resolve-v1"
TRUTH_OR_CONSEQUENCES_OP = "p2_b3_05_truth_or_consequences_secret_council"
TRUTH_OR_CONSEQUENCES_HANDLER_ID = "choice.p2_b3_05.truth_or_consequences_secret_council.v1"
TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP = "p2_b3_05_truth_or_consequences_random_damage"
TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_HANDLER_ID = (
    "choice.p2_b3_05.truth_or_consequences_random_damage.v1"
)
TRUTH_OR_CONSEQUENCES_REVEAL_EVENT = "p2.b3_05.truth_or_consequences.votes_revealed"
TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT = "p2.b3_05.truth_or_consequences.opponent_chosen"
TRUTH_OR_CONSEQUENCES_CHOICES: tuple[str, ...] = ("truth", "consequences")
TRUTH_OR_CONSEQUENCES_DEPS: tuple[str, ...] = (
    "damage.batch.fixed_set",
    "zone.draw.library_to_hand",
)

P2_B3_05_ORACLE_IDS: dict[str, str] = {
    TRAVERSE_ETERNITY_NAME: TRAVERSE_ETERNITY_ORACLE_ID,
    TRUTH_OR_CONSEQUENCES_NAME: TRUTH_OR_CONSEQUENCES_ORACLE_ID,
}

P2_B3_05_OPS: frozenset[str] = frozenset(
    {
        TRAVERSE_ETERNITY_OP,
        TRUTH_OR_CONSEQUENCES_OP,
        TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
    }
)

P2_B3_05_INTENT_TYPES: tuple[type[Any], ...] = ()


# ---------------------------------------------------------------------------
# Historic permanent & mana value helpers (CR 700.6 / CR 202.3e)
# ---------------------------------------------------------------------------

def is_historic_type_line(type_line: str | None) -> bool:
    """Return True iff ``type_line`` describes a historic permanent (CR 700.6).

    Artifacts, legendaries, and Sagas are historic.
    """
    if not isinstance(type_line, str) or not type_line.strip():
        return False
    types, subtypes, supertypes = type_parts(type_line)
    return (
        "artifact" in types
        or "legendary" in supertypes
        or "saga" in subtypes
    )


def _card_effective_data(host: Any, card: Any) -> Mapping[str, Any]:
    getter = getattr(host, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return data
    return {}


def is_historic_permanent(host: Any, card: Any) -> bool:
    """Return True iff live battlefield permanent ``card`` is historic."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "face_down", False):
        return False
    eff = _card_effective_data(host, card)
    type_line = eff.get("type_line")
    if isinstance(type_line, str) and type_line.strip():
        return is_historic_type_line(type_line)
    rec = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return is_historic_type_line(rec_tl)
    return False


def permanent_mana_value(host: Any, card: Any) -> int:
    """Return the non-negative integer mana value of ``card`` (X counts as 0)."""
    eff = _card_effective_data(host, card)
    raw = eff.get("mana_value")
    if raw is None:
        raw = eff.get("cmc")
    if raw is None:
        cost = eff.get("mana_cost")
        if isinstance(cost, str) and cost.strip():
            raw = mana_value_from_cost(cost)
    if raw is None:
        rec = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
            if raw is None:
                cost = getattr(rec, "mana_cost", None)
                if isinstance(cost, str) and cost.strip():
                    raw = mana_value_from_cost(cost)
    if isinstance(raw, bool) or raw is None:
        return 0
    if isinstance(raw, int):
        return max(0, raw)
    if isinstance(raw, float) and raw.is_integer():
        return max(0, int(raw))
    return 0


def greatest_historic_mana_value(host: Any, controller: str) -> int:
    """Return the greatest mana value among historic permanents controlled by ``controller``.

    Returns 0 if ``controller`` controls no historic permanents.
    """
    player = host.state.players.get(controller)
    if player is None:
        return 0
    best = 0
    for card in host.state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if not is_historic_permanent(host, card):
            continue
        mv = permanent_mana_value(host, card)
        if mv > best:
            best = mv
    return best


def _active_opponent_order(host: Any, caster: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if caster not in seats:
        raise ValueError(f"Caster {caster!r} is not in turn order")
    ordered = apnap_order(seats, caster)
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat != caster and seat in active)


# ---------------------------------------------------------------------------
# Stack-item binding helpers (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b3_05_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == TRAVERSE_ETERNITY_OP:
        if raw_effect.get("p2_b3_05_version") != 1:
            raise ValueError("Traverse Eternity effect requires p2_b3_05_version == 1")
        if item.controller not in host.state.players or not host.state.players[item.controller].in_game:
            raise ValueError("Traverse Eternity requires an active controller")
        draw_count = greatest_historic_mana_value(host, item.controller)
        return {
            "op": TRAVERSE_ETERNITY_OP,
            "p2_b3_05_version": 1,
            "player": item.controller,
            "draw_count": draw_count,
        }

    if op == TRUTH_OR_CONSEQUENCES_OP:
        if raw_effect.get("p2_b3_05_version") != 1:
            raise ValueError("Truth or Consequences effect requires p2_b3_05_version == 1")
        if item.controller not in host.state.players or not host.state.players[item.controller].in_game:
            raise ValueError("Truth or Consequences requires an active controller")
        damage_per_consequences = raw_effect.get("damage_per_consequences", 3)
        if type(damage_per_consequences) is not int or damage_per_consequences < 1:
            raise ValueError("Truth or Consequences damage_per_consequences must be a positive integer")
        if "_caster" in raw_effect:
            if raw_effect.get("_caster") != item.controller:
                raise ValueError("Truth or Consequences continuation caster must match stack controller")
            player = raw_effect.get("player")
            if (
                type(player) is not str
                or player not in host.state.players
                or not host.state.players[player].in_game
            ):
                raise ValueError("Truth or Consequences round responder must be an active player")
            order = raw_effect.get("_order")
            votes = raw_effect.get("_votes")
            if not isinstance(order, (list, tuple)) or not isinstance(votes, (list, tuple)):
                raise ValueError("Truth or Consequences continuation order/votes are malformed")
            return {
                "op": TRUTH_OR_CONSEQUENCES_OP,
                "p2_b3_05_version": 1,
                "player": player,
                "damage_per_consequences": damage_per_consequences,
                "_caster": item.controller,
                "_order": tuple(order),
                "_votes": tuple(tuple(row) for row in votes),
            }
        return {
            "op": TRUTH_OR_CONSEQUENCES_OP,
            "p2_b3_05_version": 1,
            "player": item.controller,
            "damage_per_consequences": damage_per_consequences,
        }

    if op == TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP:
        if raw_effect.get("p2_b3_05_version") != 1:
            raise ValueError("Truth or Consequences random damage effect requires p2_b3_05_version == 1")
        if item.controller not in host.state.players or not host.state.players[item.controller].in_game:
            raise ValueError("Truth or Consequences random damage requires an active controller")
        consequences_votes = raw_effect.get("consequences_votes", 0)
        damage_per_consequences = raw_effect.get("damage_per_consequences", 3)
        if type(consequences_votes) is not int or consequences_votes < 0:
            raise ValueError("Truth or Consequences consequences_votes must be a non-negative integer")
        if type(damage_per_consequences) is not int or damage_per_consequences < 1:
            raise ValueError("Truth or Consequences damage_per_consequences must be a positive integer")
        opponents = _active_opponent_order(host, item.controller)
        chosen_opponent: str | None = None
        if opponents:
            rng = Random(
                f"{host.state.config.seed}|p2_b3_05:truth_or_consequences:v1|"
                f"{host.state.revision}|{host.state.event_sequence}|{item.controller}|{item.ref}"
            )
            chosen_opponent = rng.choice(opponents)
        return {
            "op": TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
            "p2_b3_05_version": 1,
            "player": item.controller,
            "consequences_votes": consequences_votes,
            "damage_per_consequences": damage_per_consequences,
            "chosen_opponent": chosen_opponent,
        }

    return None


def execute_p2_b3_05_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    raise TypeError(f"Unsupported p2_b3_05 intent {type(intent).__name__}")


__all__ = [
    "P2_B3_05_INTENT_TYPES",
    "P2_B3_05_OPS",
    "P2_B3_05_ORACLE_IDS",
    "TRAVERSE_ETERNITY_CAPABILITY",
    "TRAVERSE_ETERNITY_DEPS",
    "TRAVERSE_ETERNITY_HANDLER_ID",
    "TRAVERSE_ETERNITY_NAME",
    "TRAVERSE_ETERNITY_OP",
    "TRAVERSE_ETERNITY_ORACLE_ID",
    "TRAVERSE_ETERNITY_TEMPLATE_ID",
    "TRUTH_OR_CONSEQUENCES_CAPABILITY",
    "TRUTH_OR_CONSEQUENCES_CHOICES",
    "TRUTH_OR_CONSEQUENCES_DEPS",
    "TRUTH_OR_CONSEQUENCES_HANDLER_ID",
    "TRUTH_OR_CONSEQUENCES_NAME",
    "TRUTH_OR_CONSEQUENCES_OP",
    "TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT",
    "TRUTH_OR_CONSEQUENCES_ORACLE_ID",
    "TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_HANDLER_ID",
    "TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP",
    "TRUTH_OR_CONSEQUENCES_REVEAL_EVENT",
    "TRUTH_OR_CONSEQUENCES_TEMPLATE_ID",
    "bind_p2_b3_05_effect",
    "execute_p2_b3_05_intent",
    "greatest_historic_mana_value",
    "is_historic_permanent",
    "is_historic_type_line",
    "permanent_mana_value",
]
