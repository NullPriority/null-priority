"""Consolidated P2 Stage B runtime module: draw_library_07_runtime.

Bundles: p2_b3_05_runtime, p2_b5_51_runtime
"""
from __future__ import annotations

from random import Random
from typing import Any, Mapping
import random
from dataclasses import dataclass

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import mana_value_from_cost
from ..rules.p2_common import apnap_order


def _active_opponent_order(host: Any, caster: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if caster not in seats:
        raise ValueError(f"Caster {caster!r} is not in turn order")
    ordered = apnap_order(seats, caster)
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat != caster and seat in active)


from .context import (
    ReadOnlyHandlerContext, SemanticNodeError,
    card_has_semantic_capability,
    shared_bind_versioned_actor_source,
    shared_player_stats,
)
from .state_access import resolve_state as _resolve_state
from .state_access import current_turn_sequence as _current_turn_sequence
from .card_lookup import card_by_object_id_or_ref as _card_by_object_id_or_ref
from .state_access import card_controller as _card_controller
from .state_access import card_owner as _card_owner
from .state_access import on_battlefield as _on_battlefield
from .card_type_queries import card_type_line_card_ann_copied_attr as _card_type_line
from .card_type_queries import is_creature_card_or_flag as _is_creature
from .event_logging import log_event_raw_active as _log_event


def _get_player_stats(state: Any, seat: str) -> dict[str, Any] | None:
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    return stats


from .effect_source_binding import shared_bind_actor_source_fields
from .zone_target_queries import zone_seat_matching_refs as shared_zone_seat_matching_refs
from .library_shuffle import shuffle_library
from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move
from ..characteristic_evaluation import shared_is_historic_type_line


# === p2_b3_05_runtime ===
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
HISTORIC_DRAW_HANDLER_ID = "p2.b3_05.historic_maximum_draw.v1"
HISTORIC_DRAW_DEPS = (TRAVERSE_ETERNITY_CAPABILITY, *TRAVERSE_ETERNITY_DEPS)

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
    """Return True iff ``type_line`` describes a historic permanent (CR 700.6)."""
    return shared_is_historic_type_line(
        type_line,
        type_parts_fn=type_parts,
        casefold=False,
        require_strip=True,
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
    if getattr(card, "phased_out", False):
        return False
    eff = _card_effective_data(host, card)
    type_line = eff.get("type_line")
    if isinstance(type_line, str) and type_line.strip():
        return is_historic_type_line(type_line)
    if getattr(card, "face_down", False):
        return False
    rec = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return is_historic_type_line(rec_tl)
    return False


def permanent_mana_value(host: Any, card: Any) -> int:
    """Return the non-negative integer mana value of ``card`` (X counts as 0)."""
    if getattr(card, "face_down", False):
        return 0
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



def _bind_historic_draw(host, item, effect):
    """Capture one public maximum after responses and before any draw replacements."""
    expected = {"op": TRAVERSE_ETERNITY_OP, "p2_b3_05_version": 1, "player": "$controller"}
    if dict(effect) != expected or type(effect["p2_b3_05_version"]) is not int:
        raise ValueError("A historic draw requires the original controller-only instruction")
    if (item.kind not in {"spell", "spell_copy"} or item.targets or item.modes
            or item.context.get("currently_resolving") is not True
            or not host.state.stack or host.state.stack[-1] is not item
            or item.controller not in host.active_seats):
        raise ValueError("A historic draw needs its original resolving spell and active controller")
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(HISTORIC_DRAW_DEPS) <= set(program.capability_dependencies)
            or tuple(program.effects) != (expected,)):
        raise ValueError("A historic draw requires its complete trusted spell program")
    return {
        **expected,
        "player": item.controller,
        "draw_count": greatest_historic_mana_value(host, item.controller),
        "stack_ref": item.ref,
    }


@dataclass(frozen=True, slots=True)
class HistoricMaximumDrawHandler:
    """Lower the captured value into an ordinary draw instruction."""

    operation: str = TRAVERSE_ETERNITY_OP
    handler_id: str = HISTORIC_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.draw"
    rule_references: tuple[str, ...] = ("121.1", "121.2", "121.2a", "121.2b", "202.3e", "608.2h", "700.6")
    capability_dependencies: tuple[str, ...] = HISTORIC_DRAW_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext):
        from .intents import DrawCardsIntent, IntentPlan

        if (set(effect) != {"op", "p2_b3_05_version", "player", "draw_count", "stack_ref"}
                or effect["op"] != self.operation or type(effect["p2_b3_05_version"]) is not int
                or effect["p2_b3_05_version"] != self.schema_version
                or context.source is None or effect["stack_ref"] != context.source.stack_ref
                or type(effect["player"]) is not str or effect["player"] != context.actor
                or type(effect["draw_count"]) is not int or effect["draw_count"] < 0):
            raise SemanticNodeError("A historic draw lost its captured source, player or count")
        actor = context.query.require_active_seat(context.actor)
        draw = DrawCardsIntent(player=actor, count=effect["draw_count"], reason=context.default_reason, private=True)
        return IntentPlan(self.operation, self.handler_id, (draw,))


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
        return _bind_historic_draw(host, item, raw_effect)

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


# === p2_b5_51_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KATARA_TOPH_ORACLE_ID = "7c376ea9-d50a-4cc3-ae40-7bac3a926f20"
KATARA_TOPH_NAME = "Tale of Katara and Toph"
KATARA_TOPH_CAPABILITY = "static.tale_of_katara_and_toph.grant_first_tap_counter_trigger"
KATARA_TOPH_TEMPLATE_ID = "p2-b5-51-tale-of-katara-and-toph-v1"
KATARA_TOPH_OP = "p2_b5_51_tale_of_katara_and_toph"
KATARA_TOPH_HANDLER_ID = "choice.p2_b5_51.tale_of_katara_and_toph.v1"
KATARA_TOPH_EVENT = "p2.b5_51.tale_of_katara_and_toph.resolved"
KATARA_TOPH_COUNTER_TYPE = "+1/+1"
KATARA_TOPH_COUNTER_AMOUNT = 1
KATARA_TOPH_TAPPED_STATS_KEY = "p2_b5_51_tapped_this_turn_by_creature"

TALE_OF_MOMO_ORACLE_ID = "728157a3-fcd4-4295-85ff-1162dbb64f8a"
TALE_OF_MOMO_NAME = "Tale of Momo"
TALE_OF_MOMO_COST_CAPABILITY = "casting.cost_reduction.tale_of_momo_creature_left_battlefield"
TALE_OF_MOMO_CAPABILITY = (
    "spell.tale_of_momo.search_library_or_graveyard_ally_creature_shuffle_if_library"
)
TALE_OF_MOMO_COST_TEMPLATE_ID = "p2-b5-51-tale-of-momo-cost-reduction-v1"
TALE_OF_MOMO_TEMPLATE_ID = "p2-b5-51-tale-of-momo-v1"
TALE_OF_MOMO_COST_OP = "p2_b5_51_tale_of_momo_cost_reduction"
TALE_OF_MOMO_OP = "p2_b5_51_tale_of_momo"
TALE_OF_MOMO_COST_HANDLER_ID = "choice.p2_b5_51.tale_of_momo_cost_reduction.v1"
TALE_OF_MOMO_HANDLER_ID = "choice.p2_b5_51.tale_of_momo.v1"
TALE_OF_MOMO_COST_EVENT = "p2.b5_51.tale_of_momo.cost_reduction"
TALE_OF_MOMO_EVENT = "p2.b5_51.tale_of_momo.resolved"
TALE_OF_MOMO_GENERIC_REDUCTION = 2
TALE_OF_MOMO_LEFT_BF_STATS_KEY = "p2_b5_51_creature_left_bf_turn"
TALE_OF_MOMO_SEARCH_MODES: tuple[str, ...] = (
    "library_and_graveyard",
    "library",
    "graveyard",
)

P2_B5_51_ORACLE_IDS: dict[str, str] = {
    KATARA_TOPH_NAME: KATARA_TOPH_ORACLE_ID,
    TALE_OF_MOMO_NAME: TALE_OF_MOMO_ORACLE_ID,
}

P2_B5_51_OPS: frozenset[str] = frozenset(
    {
        KATARA_TOPH_OP,
        TALE_OF_MOMO_COST_OP,
        TALE_OF_MOMO_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------





def _active_player(host_or_query: Any) -> str:
    state = _resolve_state(host_or_query)
    return str(getattr(state, "active_player", "") or "")




















def _is_ally_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _supertypes = type_parts(tl)
        if "creature" in types and "ally" in subtypes:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        is_c = annotations.get("is_creature") is True or (
            bool(tl) and "creature" in type_parts(tl)[0]
        )
        ann_subtypes = annotations.get("subtypes")
        if is_c and isinstance(ann_subtypes, (list, tuple, set, frozenset)):
            if any(str(st).lower() == "ally" for st in ann_subtypes):
                return True
    return False






def _move_card_to_hand(sink: Any, card: Any, owner_seat: str) -> bool:
    """Move ``card`` from library or graveyard to ``owner_seat``'s hand."""
    if card is None:
        return False
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    return dispatch_zone_move(
        sink,
        card,
        ZoneMoveRequest(
            object_id=oid,
            destination="hand",
            controller=owner_seat or None,
            tapped=False,
        ),
    ).moved


def _shuffle_library(sink: Any, seat: str) -> bool:
    """Deterministically shuffle ``seat``'s library (CR 701.20)."""
    return shuffle_library(sink, seat, seed_fn=lambda _sk, st, _lib: int((getattr(getattr(st, 'config', None), 'seed', 0) if getattr(st, 'config', None) is not None else 0) or 0) + _current_turn_sequence(st) * 9973 + len(getattr(st, 'events', None) or ()) * 31 + hash(seat) % 997, rng_source="sink", check_zones_dict=True)


def _card_in_player_zone(state: Any, card: Any, seat: str, zone: str) -> bool:
    if str(getattr(card, "zone", "") or "").lower() != zone:
        return False
    if _card_owner(card) != seat:
        return False
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return True
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return True
    zlist = zones.get(zone)
    if not isinstance(zlist, list):
        return True
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    if not zlist:
        return False
    return oid in zlist or ref in zlist


# ---------------------------------------------------------------------------
# Public query & tracking helpers — Tale of Katara and Toph
# ---------------------------------------------------------------------------

def tale_of_katara_and_toph_on_battlefield(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of Tale of Katara and Toph controlled by ``seat``."""
    return shared_zone_seat_matching_refs(
        host_or_query,
        seat,
        in_zone_fn=_on_battlefield,
        seat_fn=_card_controller,
        predicate_fn=lambda _host, card: card_has_semantic_capability(card, KATARA_TOPH_CAPABILITY),
        sort=True,
    )


def creature_has_katara_toph_trigger(
    host_or_query: Any,
    creature_ref: str,
) -> bool:
    """Return True if ``creature_ref`` is a creature granted the tap trigger."""
    card = _card_by_object_id_or_ref(host_or_query, creature_ref)
    if card is None or not _on_battlefield(card):
        return False
    if not _is_creature(host_or_query, card):
        return False
    ctrl = _card_controller(card)
    return bool(tale_of_katara_and_toph_on_battlefield(host_or_query, ctrl))


def has_become_tapped_this_turn(
    host_or_query: Any,
    actor: str,
    creature_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``creature_ref`` already became tapped during ``actor``'s turn."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    stats = shared_player_stats(pstate)
    if stats is None:
        return False
    by_turn = stats.get(KATARA_TOPH_TAPPED_STATS_KEY)
    if not isinstance(by_turn, Mapping):
        return False
    tapped_refs = by_turn.get(str(turn_seq))
    if isinstance(tapped_refs, (list, tuple, set, frozenset)):
        return creature_ref in tapped_refs
    return False


def record_creature_became_tapped(
    sink: Any,
    actor: str,
    creature_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Record that ``creature_ref`` became tapped.

    Returns True iff this is the FIRST time ``creature_ref`` became tapped
    during ``actor``'s own turn (and therefore eligible to trigger Tale of
    Katara and Toph). Tapping during an opponent's turn does NOT trigger and
    does NOT consume the player's own-turn first-tap flag.
    """
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    active = _active_player(state)
    if active and active != actor:
        return False
    stats = _get_player_stats(state, actor)
    if stats is None:
        return False
    by_turn = stats.setdefault(KATARA_TOPH_TAPPED_STATS_KEY, {})
    if not isinstance(by_turn, dict):
        by_turn = {}
        stats[KATARA_TOPH_TAPPED_STATS_KEY] = by_turn
    key = str(turn_seq)
    tapped_list = by_turn.get(key)
    if not isinstance(tapped_list, list):
        tapped_list = []
        by_turn[key] = tapped_list
    if creature_ref in tapped_list:
        return False
    tapped_list.append(creature_ref)
    return True


def trigger_tale_of_katara_and_toph_on_tap(
    sink: Any,
    creature_ref: str,
    *,
    turn_sequence: int | None = None,
) -> list[TaleOfKataraAndTophIntent]:
    """Check and produce trigger intents when ``creature_ref`` becomes tapped."""
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(state, creature_ref)
    if card is None or not _on_battlefield(card) or not _is_creature(sink, card):
        return []
    ctrl = _card_controller(card)
    sources = tale_of_katara_and_toph_on_battlefield(state, ctrl)
    if not sources:
        return []
    canonical_ref = str(getattr(card, "ref", creature_ref))
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    is_first = record_creature_became_tapped(
        sink, ctrl, canonical_ref, turn_sequence=turn_seq
    )
    if not is_first:
        return []
    return [
        TaleOfKataraAndTophIntent(
            actor=ctrl,
            source_ref=source_ref,
            creature_ref=canonical_ref,
            counter_type=KATARA_TOPH_COUNTER_TYPE,
            amount=KATARA_TOPH_COUNTER_AMOUNT,
            turn_sequence=turn_seq,
        )
        for source_ref in sources
    ]


# ---------------------------------------------------------------------------
# Public query & tracking helpers — Tale of Momo
# ---------------------------------------------------------------------------

def record_creature_left_battlefield(
    sink: Any,
    seat: str,
    *,
    creature_ref: str = "",
    turn_sequence: int | None = None,
) -> None:
    """Record that a creature left the battlefield under ``seat``'s control."""
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    stats = _get_player_stats(state, seat)
    if stats is None:
        return
    by_turn = stats.setdefault(TALE_OF_MOMO_LEFT_BF_STATS_KEY, {})
    if not isinstance(by_turn, dict):
        by_turn = {}
        stats[TALE_OF_MOMO_LEFT_BF_STATS_KEY] = by_turn
    key = str(turn_seq)
    entries = by_turn.get(key)
    if not isinstance(entries, list):
        entries = []
        by_turn[key] = entries
    entries.append(creature_ref or "creature")


def creature_left_battlefield_this_turn(
    host_or_query: Any,
    seat: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if a creature left the battlefield under ``seat``'s control this turn."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    stats = shared_player_stats(pstate)
    if stats is None:
        return False
    by_turn = stats.get(TALE_OF_MOMO_LEFT_BF_STATS_KEY)
    if isinstance(by_turn, Mapping):
        entries = by_turn.get(str(turn_seq))
        if isinstance(entries, (list, tuple)) and len(entries) > 0:
            return True
        if isinstance(entries, int) and not isinstance(entries, bool) and entries > 0:
            return True
        if entries is True:
            return True
    return False


def tale_of_momo_cost_reduction(
    host_or_query: Any,
    seat: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return generic mana reduction for Tale of Momo (2 if a creature left BF, else 0)."""
    if creature_left_battlefield_this_turn(host_or_query, seat, turn_sequence=turn_sequence):
        return TALE_OF_MOMO_GENERIC_REDUCTION
    return 0


def legal_tale_of_momo_candidates(
    host_or_query: Any,
    seat: str,
    *,
    search_mode: str = "library_and_graveyard",
) -> tuple[str, ...]:
    """Return sorted refs of Ally creature cards in ``seat``'s searched zone(s)."""
    state = _resolve_state(host_or_query)
    mode = search_mode.strip().lower()
    if mode not in TALE_OF_MOMO_SEARCH_MODES:
        mode = "library_and_graveyard"
    zones_to_search: tuple[str, ...]
    if mode == "library":
        zones_to_search = ("library",)
    elif mode == "graveyard":
        zones_to_search = ("graveyard",)
    else:
        zones_to_search = ("library", "graveyard")

    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        zone = str(getattr(card, "zone", "") or "").lower()
        if zone not in zones_to_search:
            continue
        if not _card_in_player_zone(state, card, seat, zone):
            continue
        if not _is_ally_creature(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TaleOfKataraAndTophIntent:
    actor: str
    source_ref: str
    creature_ref: str
    counter_type: str
    amount: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TaleOfMomoCostReductionIntent:
    actor: str
    source_ref: str
    generic_reduction: int
    effective_mana_cost: str
    creature_left_bf: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class TaleOfMomoIntent:
    actor: str
    source_ref: str
    target_ref: str
    search_mode: str
    searched_library: bool
    turn_sequence: int


P2_B5_51_INTENT_TYPES = (
    TaleOfKataraAndTophIntent,
    TaleOfMomoCostReductionIntent,
    TaleOfMomoIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def _make_bind_p2_b5_51_effect():
    from .op_guarded_effect_binder import (
        ContextField,
        OpBindRule,
        coerce_str_or_empty,
        from_versioned_actor_source,
        make_declarative_op_effect_binder,
    )

    return make_declarative_op_effect_binder(
        P2_B5_51_OPS,
        from_versioned_actor_source("p2_b5_51_version", shared_bind_actor_source_fields),
        {
            KATARA_TOPH_OP: OpBindRule(
                context_fields=(
                    ContextField("creature_ref", when="present", coerce=coerce_str_or_empty),
                )
            ),
            TALE_OF_MOMO_OP: OpBindRule(
                copy_context_keys=("target_ref", "search_mode", "searched_library")
            ),
        },
        coerce_op_str=True,
    )


bind_p2_b5_51_effect = _make_bind_p2_b5_51_effect()


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_tale_of_katara_and_toph(
    sink: Any,
    intent: TaleOfKataraAndTophIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    counter_added = False
    creature_ref = intent.creature_ref
    new_count = 0

    if creature_ref:
        card = _card_by_object_id_or_ref(state, creature_ref)
        if card is not None and _on_battlefield(card):
            counters = getattr(card, "counters", None)
            if isinstance(counters, dict):
                new_count = int(counters.get(intent.counter_type, 0)) + intent.amount
                counters[intent.counter_type] = new_count
            else:
                new_count = intent.amount
                card.counters = {intent.counter_type: new_count}
            counter_added = True
            creature_ref = str(getattr(card, "ref", creature_ref))

    details = {
        "source_ref": intent.source_ref,
        "creature_ref": creature_ref,
        "counter_type": intent.counter_type,
        "amount": intent.amount if counter_added else 0,
        "new_count": new_count,
        "counter_added": counter_added,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{KATARA_TOPH_NAME}: put {intent.amount} {intent.counter_type} counter on {creature_ref}"
        if counter_added
        else f"{KATARA_TOPH_NAME}: creature {creature_ref} no longer on battlefield"
    )
    _log_event(sink, actor, KATARA_TOPH_EVENT, summary, details)
    return actor, details


def _execute_tale_of_momo_cost_reduction(
    sink: Any,
    intent: TaleOfMomoCostReductionIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "generic_reduction": intent.generic_reduction,
        "effective_mana_cost": intent.effective_mana_cost,
        "creature_left_bf": intent.creature_left_bf,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{TALE_OF_MOMO_NAME}: costs {{{intent.generic_reduction}}} less "
        f"(effective {intent.effective_mana_cost})"
        if intent.creature_left_bf
        else f"{TALE_OF_MOMO_NAME}: no cost reduction (effective {intent.effective_mana_cost})"
    )
    _log_event(sink, intent.actor, TALE_OF_MOMO_COST_EVENT, summary, details)
    return intent.actor, details


def _execute_tale_of_momo(
    sink: Any,
    intent: TaleOfMomoIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    found = False
    revealed_ref = ""
    revealed_name = ""
    from_zone = ""
    target_ref = intent.target_ref
    search_mode = intent.search_mode if intent.search_mode in TALE_OF_MOMO_SEARCH_MODES else "library_and_graveyard"
    searched_library = bool(intent.searched_library)

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _is_ally_creature(sink, card):
            zone = str(getattr(card, "zone", "") or "").lower()
            allowed_zones = (
                ("library",)
                if search_mode == "library"
                else ("graveyard",)
                if search_mode == "graveyard"
                else ("library", "graveyard")
            )
            if zone in allowed_zones and _card_in_player_zone(state, card, actor, zone):
                from_zone = zone
                revealed_ref = str(getattr(card, "ref", target_ref))
                revealed_name = str(getattr(card, "printed_name", "") or "")
                found = _move_card_to_hand(sink, card, actor)

    shuffled = False
    if searched_library:
        shuffled = _shuffle_library(sink, actor)

    details = {
        "source_ref": intent.source_ref,
        "search_mode": search_mode,
        "searched_library": searched_library,
        "found": found,
        "revealed_ref": revealed_ref,
        "revealed_name": revealed_name,
        "from_zone": from_zone,
        "shuffled": shuffled,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{TALE_OF_MOMO_NAME}: revealed {revealed_name or revealed_ref} from {from_zone} "
        f"into hand (shuffled={shuffled})"
        if found
        else f"{TALE_OF_MOMO_NAME}: no Ally creature card chosen (shuffled={shuffled})"
    )
    _log_event(sink, actor, TALE_OF_MOMO_EVENT, summary, details)
    return actor, details


def execute_p2_b5_51_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TaleOfKataraAndTophIntent):
        return _execute_tale_of_katara_and_toph(sink, intent)
    if isinstance(intent, TaleOfMomoCostReductionIntent):
        return _execute_tale_of_momo_cost_reduction(sink, intent)
    if isinstance(intent, TaleOfMomoIntent):
        return _execute_tale_of_momo(sink, intent)
    raise TypeError(f"Unsupported p2_b5_51 intent type: {type(intent).__name__}")


__all__ = [
    "P2_B3_05_INTENT_TYPES",
    "P2_B3_05_OPS",
    "P2_B3_05_ORACLE_IDS",
    "HISTORIC_DRAW_DEPS",
    "HISTORIC_DRAW_HANDLER_ID",
    "HistoricMaximumDrawHandler",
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
