"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-309`` (``p2-b7-09``).

Cards covered:
1. Demilich (Creature — Skeleton Wizard, {U}{U}{U}{U}, 4/3)
   - ``This spell costs {U} less to cast for each instant and sorcery spell
     you've cast this turn.``
   - ``Whenever this creature attacks, exile up to one target instant or
     sorcery card from your graveyard. Copy it. You may cast the copy.``
   - ``You may cast this card from your graveyard by exiling four instant
     and/or sorcery cards from your graveyard in addition to paying its other
     costs.``

2. Devouring Tendrils (Sorcery, {1}{G})
   - ``Target creature you control deals damage equal to its power to target
     creature or planeswalker you don't control. When the permanent you don't
     control dies this turn, you gain 2 life.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..model import StackItem
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DEMILICH_NAME = "Demilich"
DEMILICH_BLUE_PIPS = 4

DEMILICH_COST_REDUCTION_TEMPLATE_ID = "p2-b7-09-demilich-cost-reduction-v1"
DEMILICH_COST_REDUCTION_OP = "p2_b7_09_demilich_cost_reduction"
DEMILICH_COST_REDUCTION_HANDLER_ID = "choice.p2_b7_09.demilich_cost_reduction.v1"
DEMILICH_COST_REDUCTION_CAPABILITY = "static.demilich.cost_reduction_per_instant_sorcery_cast"
DEMILICH_COST_REDUCTION_EVENT = "p2.b7_09.demilich.cost_reduction"
DEMILICH_COST_REDUCTION_STATS_KEY = "p2_b7_09_demilich_cost_reduction_records"

DEMILICH_ATTACK_TEMPLATE_ID = "p2-b7-09-demilich-attack-v1"
DEMILICH_ATTACK_OP = "p2_b7_09_demilich_attack"
DEMILICH_ATTACK_HANDLER_ID = "choice.p2_b7_09.demilich_attack.v1"
DEMILICH_ATTACK_CAPABILITY = "trigger.attacks.demilich_exile_graveyard_instant_sorcery_copy_cast"
DEMILICH_ATTACK_EVENT = "p2.b7_09.demilich.attack_resolved"
DEMILICH_ATTACK_STATS_KEY = "p2_b7_09_demilich_attack_records"
DEMILICH_COPY_SEQ_KEY = "p2_b7_09_demilich_copy_seq"

DEMILICH_GRAVEYARD_CAST_TEMPLATE_ID = "p2-b7-09-demilich-graveyard-cast-v1"
DEMILICH_GRAVEYARD_CAST_OP = "p2_b7_09_demilich_graveyard_cast"
DEMILICH_GRAVEYARD_CAST_HANDLER_ID = "choice.p2_b7_09.demilich_graveyard_cast.v1"
DEMILICH_GRAVEYARD_CAST_CAPABILITY = "static.demilich.cast_from_graveyard_exile_four_instant_sorcery"
DEMILICH_GRAVEYARD_CAST_EVENT = "p2.b7_09.demilich.graveyard_cast"
DEMILICH_GRAVEYARD_CAST_STATS_KEY = "p2_b7_09_demilich_graveyard_cast_records"
DEMILICH_GRAVEYARD_EXILE_COUNT = 4

DEVOURING_TENDRILS_NAME = "Devouring Tendrils"
DEVOURING_TENDRILS_TEMPLATE_ID = "p2-b7-09-devouring-tendrils-v1"
DEVOURING_TENDRILS_OP = "p2_b7_09_devouring_tendrils"
DEVOURING_TENDRILS_HANDLER_ID = "choice.p2_b7_09.devouring_tendrils.v1"
DEVOURING_TENDRILS_CAPABILITY = "spell.devouring_tendrils.bite_damage_and_delayed_death_life_gain"
DEVOURING_TENDRILS_EVENT = "p2.b7_09.devouring_tendrils.resolved"
DEVOURING_TENDRILS_DEATH_EVENT = "p2.b7_09.devouring_tendrils.delayed_life_gain"
DEVOURING_TENDRILS_STATS_KEY = "p2_b7_09_devouring_tendrils_records"
DEVOURING_TENDRILS_DELAYED_KEY = "p2_b7_09_devouring_tendrils_delayed_triggers"
DEVOURING_TENDRILS_LIFE_GAIN = 2

P2_B7_09_OPS: frozenset[str] = frozenset({
    DEMILICH_COST_REDUCTION_OP,
    DEMILICH_ATTACK_OP,
    DEMILICH_GRAVEYARD_CAST_OP,
    DEVOURING_TENDRILS_OP,
})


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


def _card_db(host_or_query: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    return card_db


def _card_db_entry(host_or_query: Any, card: Any) -> Any | None:
    db = _card_db(host_or_query)
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and oracle_id:
        lookup = getattr(db, "by_oracle_id", None)
        if callable(lookup):
            return lookup(str(oracle_id))
    return None


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    entry = _card_db_entry(host_or_query, card)
    if entry is not None:
        tl = getattr(entry, "type_line", None)
        if not tl and isinstance(entry, Mapping):
            tl = entry.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        tl = annotations.get("type_line")
        if isinstance(tl, str) and tl:
            return tl
    return ""


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    return type_parts(_card_type_line(host_or_query, card))


def _is_instant_or_sorcery(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "instant" in types or "sorcery" in types


def _is_creature(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _card_power(host_or_query: Any, card: Any) -> int:
    base: int | None = None
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        raw = annotations.get("power")
        if isinstance(raw, int) and not isinstance(raw, bool):
            base = raw
        elif isinstance(raw, str):
            try:
                base = int(raw)
            except ValueError:
                base = None
    if base is None:
        entry = _card_db_entry(host_or_query, card)
        if entry is not None:
            raw = getattr(entry, "power", None)
            if raw is None and isinstance(entry, Mapping):
                raw = entry.get("power")
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str):
                try:
                    base = int(raw)
                except ValueError:
                    base = None
    power = base if base is not None else 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = counters.get("+1/+1", 0)
        minus = counters.get("-1/-1", 0)
        if isinstance(plus, int) and not isinstance(plus, bool):
            power += plus
        if isinstance(minus, int) and not isinstance(minus, bool):
            power -= minus
    return max(0, power)


def _move_card_to_exile(sink: Any, card: Any, exiling_controller: str) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    owner_seat = str(getattr(card, "owner", exiling_controller) or exiling_controller)
    used_owner = False
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        try:
            owner = ZoneTransitionOwner(sink)
            owner.move_card(oid, "exile", exiling_controller=exiling_controller)
            used_owner = True
        except Exception:
            used_owner = False
    if not used_owner:
        state = _resolve_state(sink)
        players = getattr(state, "players", None) or {}
        src_zone = str(getattr(card, "zone", "") or "")
        owner_state = players.get(owner_seat)
        if owner_state is not None and isinstance(getattr(owner_state, "zones", None), dict):
            if src_zone and src_zone in owner_state.zones:
                src_list = owner_state.zones[src_zone]
                if oid in src_list:
                    src_list.remove(oid)
            exile_list = owner_state.zones.setdefault("exile", [])
            if oid not in exile_list:
                exile_list.append(oid)
        card.zone = "exile"
        card.controller = owner_seat


def _apply_damage_to_permanent(host_or_query: Any, card: Any, amount: int) -> None:
    if amount <= 0:
        return
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    if "creature" in types:
        current = getattr(card, "marked_damage", 0)
        if not isinstance(current, int) or isinstance(current, bool):
            current = 0
        card.marked_damage = current + amount
    if "planeswalker" in types:
        counters = getattr(card, "counters", None)
        if isinstance(counters, dict):
            loyalty = counters.get("loyalty", 0)
            if isinstance(loyalty, int) and not isinstance(loyalty, bool):
                counters["loyalty"] = max(0, loyalty - amount)


# ---------------------------------------------------------------------------
# Demilich helpers
# ---------------------------------------------------------------------------

def count_instant_sorcery_spells_cast_this_turn(
    host_or_query: Any,
    controller: str,
) -> int:
    """Count instant and sorcery spells cast this turn by ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    count = 0
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            direct = stats.get("instant_sorcery_spells_cast_this_turn")
            if isinstance(direct, int) and not isinstance(direct, bool):
                count = max(count, direct)
            instants = stats.get("instants_cast_this_turn")
            sorceries = stats.get("sorceries_cast_this_turn")
            if (
                isinstance(instants, int) and not isinstance(instants, bool)
                and isinstance(sorceries, int) and not isinstance(sorceries, bool)
            ):
                count = max(count, instants + sorceries)
            turn_seq = _current_turn_sequence(host_or_query)
            cast_log = stats.get("spells_cast_this_turn")
            if isinstance(cast_log, list):
                log_count = 0
                for entry in cast_log:
                    if isinstance(entry, Mapping):
                        entry_turn = entry.get("turn_sequence")
                        if entry_turn is not None and entry_turn != turn_seq:
                            continue
                        tl = str(entry.get("type_line", "") or "")
                        if tl:
                            types, _sub, _sup = type_parts(tl)
                            if "instant" in types or "sorcery" in types:
                                log_count += 1
                count = max(count, log_count)
    return count


def demilich_blue_cost_reduction(
    host_or_query: Any,
    controller: str,
) -> dict[str, Any]:
    """Compute Demilich's {U} cost reduction and remaining blue pips."""
    cast_count = count_instant_sorcery_spells_cast_this_turn(host_or_query, controller)
    reduction = min(DEMILICH_BLUE_PIPS, max(0, cast_count))
    remaining_u = max(0, DEMILICH_BLUE_PIPS - reduction)
    return {
        "controller": controller,
        "instant_sorcery_cast_count": cast_count,
        "blue_reduction": reduction,
        "remaining_blue_pips": remaining_u,
        "remaining_mana_cost": "{U}" * remaining_u if remaining_u else "{0}",
    }


def _legal_graveyard_instant_sorcery_refs(
    host_or_query: Any,
    controller: str,
    *,
    exclude_object_id: str = "",
) -> tuple[str, ...]:
    """Return refs for instant or sorcery cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    graveyard = zones.get("graveyard") or ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in graveyard:
        if exclude_object_id and str(oid) == exclude_object_id:
            continue
        card = cards.get(oid)
        if card is None or getattr(card, "zone", None) != "graveyard":
            continue
        if _is_instant_or_sorcery(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def _next_demilich_copy_seq(pstate: Any) -> int:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    seq = stats.get(DEMILICH_COPY_SEQ_KEY, 0)
    if not isinstance(seq, int) or isinstance(seq, bool):
        seq = 0
    seq += 1
    stats[DEMILICH_COPY_SEQ_KEY] = seq
    return seq


# ---------------------------------------------------------------------------
# Devouring Tendrils helpers
# ---------------------------------------------------------------------------

def _legal_tendrils_source_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs for creatures controlled by ``controller`` on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "")) != controller:
            continue
        if _is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def _legal_tendrils_victim_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs for creatures or planeswalkers NOT controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "")) == controller:
            continue
        if _is_creature_or_planeswalker(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(refs)


def check_devouring_tendrils_death_trigger(
    sink: Any,
    victim: Any,
) -> list[dict[str, Any]]:
    """Fire any pending Devouring Tendrils CR 603.7 delayed death triggers.

    Checks all players' ``stats[DEVOURING_TENDRILS_DELAYED_KEY]`` riders for
    entries matching ``victim`` (object_id or ref) on the current
    ``turn_sequence`` that have not yet triggered. Grants 2 life to the
    controller of each matching Devouring Tendrils resolution.
    """
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    if isinstance(victim, str):
        victim_oid = victim
        victim_ref = victim
    else:
        victim_oid = str(getattr(victim, "object_id", "") or "")
        victim_ref = str(getattr(victim, "ref", "") or "")

    triggered: list[dict[str, Any]] = []
    for seat, pstate in players.items():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(DEVOURING_TENDRILS_DELAYED_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or rider.get("triggered"):
                continue
            if rider.get("turn_sequence") != turn_seq:
                continue
            match_oid = str(rider.get("victim_object_id", "") or "")
            match_ref = str(rider.get("victim_ref", "") or "")
            if (
                (victim_oid and victim_oid in (match_oid, match_ref))
                or (victim_ref and victim_ref in (match_oid, match_ref))
            ):
                rider["triggered"] = True
                life_gain = int(rider.get("life_gain", DEVOURING_TENDRILS_LIFE_GAIN))
                if hasattr(pstate, "life"):
                    pstate.life += life_gain
                details = {
                    "controller": seat,
                    "source_ref": rider.get("source_ref", ""),
                    "victim_object_id": match_oid,
                    "victim_ref": match_ref,
                    "life_gained": life_gain,
                    "turn_sequence": turn_seq,
                }
                _log_event(
                    sink,
                    seat,
                    DEVOURING_TENDRILS_DEATH_EVENT,
                    f"{DEVOURING_TENDRILS_NAME}: delayed trigger — {seat} gains {life_gain} life",
                    details,
                )
                triggered.append(details)
    return triggered


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DemilichCostReductionIntent:
    controller: str
    source_ref: str
    instant_sorcery_cast_count: int
    blue_reduction: int
    remaining_blue_pips: int


@dataclass(frozen=True)
class DemilichAttackIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    cast_copy: bool = False


@dataclass(frozen=True)
class DemilichGraveyardCastIntent:
    controller: str
    source_ref: str
    source_object_id: str
    exile_refs: tuple[str, ...]


@dataclass(frozen=True)
class DevouringTendrilsResolveIntent:
    controller: str
    source_ref: str
    attacker_ref: str
    victim_ref: str


P2_B7_09_INTENT_TYPES: tuple[type, ...] = (
    DemilichCostReductionIntent,
    DemilichAttackIntent,
    DemilichGraveyardCastIntent,
    DevouringTendrilsResolveIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_demilich_cost_reduction(
    sink: Any,
    intent: DemilichCostReductionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "instant_sorcery_cast_count": intent.instant_sorcery_cast_count,
        "blue_reduction": intent.blue_reduction,
        "remaining_blue_pips": intent.remaining_blue_pips,
        "remaining_mana_cost": "{U}" * intent.remaining_blue_pips if intent.remaining_blue_pips else "{0}",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, DEMILICH_COST_REDUCTION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DEMILICH_COST_REDUCTION_EVENT,
        f"{DEMILICH_NAME}: cost reduced by {intent.blue_reduction} {{U}} "
        f"(remaining {details['remaining_mana_cost']})",
        details,
    )
    return intent.controller, details


def _execute_demilich_attack(
    sink: Any,
    intent: DemilichAttackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "exiled_ref": None,
        "copied_name": None,
        "copy_ref": None,
        "cast_copy": False,
        "skipped": False,
    }
    if not intent.target_ref:
        details["skipped"] = True
        if pstate is not None:
            _ensure_stats_list(pstate, DEMILICH_ATTACK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DEMILICH_ATTACK_EVENT,
            f"{DEMILICH_NAME}: attack trigger skipped (no target chosen)",
            details,
        )
        return intent.controller, details

    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "zone", None) != "graveyard"
        or str(getattr(target, "owner", "")) != intent.controller
        or not _is_instant_or_sorcery(sink, target)
    ):
        details["skipped"] = True
        if pstate is not None:
            _ensure_stats_list(pstate, DEMILICH_ATTACK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DEMILICH_ATTACK_EVENT,
            f"{DEMILICH_NAME}: target {intent.target_ref} is no longer legal",
            details,
        )
        return intent.controller, details

    _move_card_to_exile(sink, target, intent.controller)
    details["exiled_ref"] = str(getattr(target, "ref", ""))
    copied_name = str(getattr(target, "printed_name", "") or "")
    details["copied_name"] = copied_name

    seq = _next_demilich_copy_seq(pstate) if pstate is not None else 1
    copy_ref = f"copy:demilich:{intent.controller}:{seq}"
    details["copy_ref"] = copy_ref

    if intent.cast_copy:
        stack = getattr(state, "stack", None)
        if isinstance(stack, list):
            copy_item = StackItem(
                ref=copy_ref,
                stack_id=f"sid_demilich_copy_{seq}",
                label=f"{copied_name} (copy)",
                kind="spell",
                controller=intent.controller,
                source_object_id=str(getattr(target, "object_id", "") or ""),
                context={
                    "is_copy": True,
                    "copied_from_ref": str(getattr(target, "ref", "")),
                    "copied_by": DEMILICH_NAME,
                    "type_line": _card_type_line(sink, target),
                    "effects": [],
                },
            )
            stack.append(copy_item)
        if pstate is not None:
            stats = getattr(pstate, "stats", None)
            if not isinstance(stats, dict):
                stats = {}
                pstate.stats = stats
            prev = stats.get("instant_sorcery_spells_cast_this_turn", 0)
            if not isinstance(prev, int) or isinstance(prev, bool):
                prev = 0
            stats["instant_sorcery_spells_cast_this_turn"] = prev + 1
        details["cast_copy"] = True

    if pstate is not None:
        _ensure_stats_list(pstate, DEMILICH_ATTACK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DEMILICH_ATTACK_EVENT,
        f"{DEMILICH_NAME}: exiled and copied {copied_name or intent.target_ref}"
        + (" (cast)" if details["cast_copy"] else " (not cast)"),
        details,
    )
    return intent.controller, details


def _execute_demilich_graveyard_cast(
    sink: Any,
    intent: DemilichGraveyardCastIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    exiled_refs: list[str] = []
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "controller": intent.controller,
        "exiled_refs": exiled_refs,
        "cast_succeeded": False,
        "cost_reduction": None,
    }

    if len(intent.exile_refs) != DEMILICH_GRAVEYARD_EXILE_COUNT or len(set(intent.exile_refs)) != DEMILICH_GRAVEYARD_EXILE_COUNT:
        if pstate is not None:
            _ensure_stats_list(pstate, DEMILICH_GRAVEYARD_CAST_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DEMILICH_GRAVEYARD_CAST_EVENT,
            f"{DEMILICH_NAME}: graveyard cast requires {DEMILICH_GRAVEYARD_EXILE_COUNT} distinct instant/sorcery cards",
            details,
        )
        return intent.controller, details

    cards_to_exile: list[Any] = []
    for ref in intent.exile_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or getattr(card, "zone", None) != "graveyard"
            or str(getattr(card, "owner", "")) != intent.controller
            or not _is_instant_or_sorcery(sink, card)
        ):
            if pstate is not None:
                _ensure_stats_list(pstate, DEMILICH_GRAVEYARD_CAST_STATS_KEY).append(dict(details))
            _log_event(
                sink,
                intent.controller,
                DEMILICH_GRAVEYARD_CAST_EVENT,
                f"{DEMILICH_NAME}: illegal graveyard exile cost card {ref}",
                details,
            )
            return intent.controller, details
        cards_to_exile.append(card)

    for card in cards_to_exile:
        _move_card_to_exile(sink, card, intent.controller)
        exiled_refs.append(str(getattr(card, "ref", "")))

    # Move Demilich itself from graveyard to stack if present.
    demilich_card = None
    cards = getattr(state, "cards", None) or {}
    if intent.source_object_id and intent.source_object_id in cards:
        demilich_card = cards[intent.source_object_id]
    elif intent.source_ref:
        demilich_card = _card_by_ref(sink, intent.source_ref)

    if demilich_card is not None and getattr(demilich_card, "zone", None) == "graveyard":
        oid = str(getattr(demilich_card, "object_id", "") or "")
        if pstate is not None and isinstance(getattr(pstate, "zones", None), dict):
            gy = pstate.zones.get("graveyard")
            if isinstance(gy, list) and oid in gy:
                gy.remove(oid)
            stack_zone = pstate.zones.setdefault("stack", [])
            if oid not in stack_zone:
                stack_zone.append(oid)
        demilich_card.zone = "stack"
        demilich_card.controller = intent.controller

    details["cost_reduction"] = demilich_blue_cost_reduction(sink, intent.controller)
    details["cast_succeeded"] = True

    if pstate is not None:
        _ensure_stats_list(pstate, DEMILICH_GRAVEYARD_CAST_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        DEMILICH_GRAVEYARD_CAST_EVENT,
        f"{DEMILICH_NAME}: cast from graveyard exiling {len(exiled_refs)} instant/sorcery card(s)",
        details,
    )
    return intent.controller, details


def _execute_devouring_tendrils_resolve(
    sink: Any,
    intent: DevouringTendrilsResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    turn_seq = _current_turn_sequence(sink)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "attacker_ref": intent.attacker_ref,
        "victim_ref": intent.victim_ref,
        "damage_dealt": 0,
        "delayed_trigger_registered": False,
        "turn_sequence": turn_seq,
    }

    attacker = _card_by_ref(sink, intent.attacker_ref)
    victim = _card_by_ref(sink, intent.victim_ref)
    if (
        attacker is None
        or victim is None
        or getattr(attacker, "zone", None) != "battlefield"
        or getattr(victim, "zone", None) != "battlefield"
        or str(getattr(attacker, "controller", "")) != intent.controller
        or str(getattr(victim, "controller", "")) == intent.controller
        or not _is_creature(sink, attacker)
        or not _is_creature_or_planeswalker(sink, victim)
    ):
        if pstate is not None:
            _ensure_stats_list(pstate, DEVOURING_TENDRILS_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            DEVOURING_TENDRILS_EVENT,
            f"{DEVOURING_TENDRILS_NAME}: one or more targets are no longer legal",
            details,
        )
        return intent.controller, details

    damage = _card_power(sink, attacker)
    _apply_damage_to_permanent(sink, victim, damage)
    details["damage_dealt"] = damage

    if pstate is not None:
        riders = _ensure_stats_list(pstate, DEVOURING_TENDRILS_DELAYED_KEY)
        riders.append({
            "source_ref": intent.source_ref,
            "victim_object_id": str(getattr(victim, "object_id", "") or ""),
            "victim_ref": str(getattr(victim, "ref", "") or ""),
            "controller": intent.controller,
            "turn_sequence": turn_seq,
            "life_gain": DEVOURING_TENDRILS_LIFE_GAIN,
            "triggered": False,
        })
        details["delayed_trigger_registered"] = True
        _ensure_stats_list(pstate, DEVOURING_TENDRILS_STATS_KEY).append(dict(details))

    _log_event(
        sink,
        intent.controller,
        DEVOURING_TENDRILS_EVENT,
        f"{DEVOURING_TENDRILS_NAME}: {intent.attacker_ref} dealt {damage} damage to {intent.victim_ref}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_09_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DemilichCostReductionIntent):
        return _execute_demilich_cost_reduction(sink, intent)
    if isinstance(intent, DemilichAttackIntent):
        return _execute_demilich_attack(sink, intent)
    if isinstance(intent, DemilichGraveyardCastIntent):
        return _execute_demilich_graveyard_cast(sink, intent)
    if isinstance(intent, DevouringTendrilsResolveIntent):
        return _execute_devouring_tendrils_resolve(sink, intent)
    raise TypeError(f"Unsupported p2_b7_09 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_09_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_09_OPS:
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
