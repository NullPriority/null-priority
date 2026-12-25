"""Semantic runtime handlers for noncreature-cast optional {1} tap-and-freeze
(Quiet Contemplation) and blocking-creature destruction granting trample to
declared-blocked attackers until end of turn (Ride Down).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

QUIET_CONTEMPLATION_NAME = "Quiet Contemplation"
QUIET_CONTEMPLATION_ORACLE_ID = "f87dfde4-8c57-4543-826c-6b3cf9c11b90"
QUIET_CONTEMPLATION_TEMPLATE_ID = "quiet-contemplation-tap-freeze-v1"
QUIET_CONTEMPLATION_OP = "quiet_contemplation_tap_freeze"
QUIET_CONTEMPLATION_HANDLER_ID = "choice.noncreature_tap_freeze.quiet_contemplation.v1"
QUIET_CONTEMPLATION_CAPABILITY = (
    "trigger.cast_noncreature.optional_pay_one_tap_freeze_opponent_creature"
)
QUIET_CONTEMPLATION_EVENT = "noncreature_tap_freeze.quiet_contemplation.resolved"
QUIET_CONTEMPLATION_STATS_KEY = "quiet_contemplation_records"
UNTAP_FREEZE_LOCKS_KEY = "untap_freeze_locks"
QUIET_CONTEMPLATION_PAYMENT_COST = 1

RIDE_DOWN_NAME = "Ride Down"
RIDE_DOWN_ORACLE_ID = "9d136448-7331-4a61-b2ad-cfeb23dfa464"
RIDE_DOWN_TEMPLATE_ID = "ride-down-destroy-blocker-grant-trample-v1"
RIDE_DOWN_OP = "ride_down_destroy_blocker_grant_trample"
RIDE_DOWN_HANDLER_ID = "choice.blocker_trample.ride_down.v1"
RIDE_DOWN_CAPABILITY = (
    "spell.target_blocking_creature.destroy_grant_trample_to_blocked_attackers"
)
RIDE_DOWN_EVENT = "blocker_trample.ride_down.resolved"
RIDE_DOWN_STATS_KEY = "ride_down_records"
TEMPORARY_KEYWORD_GRANTS_KEY = "temporary_keyword_grants"
COMBAT_BLOCKER_ASSIGNMENTS_KEY = "combat_blocker_assignments"

NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_OPS: frozenset[str] = frozenset(
    {
        QUIET_CONTEMPLATION_OP,
        RIDE_DOWN_OP,
    }
)

_MANA_SPEND_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class QuietContemplationIntent:
    """Intent for Quiet Contemplation's triggered ability: optional {1} payment
    decided on resolution; if paid, tap target creature an opponent controls and
    prevent it from untapping during its controller's next untap step. The lock
    tracks the creature object, not its controller.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    pay_mana: bool = False
    fizzled: bool = False


@dataclass(frozen=True)
class RideDownIntent:
    """Intent for Ride Down: destroy target blocking creature; attacking
    creatures that were declared as blocked by that creature this combat gain
    trample until end of turn and remain blocked even if no blockers remain.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    fizzled: bool = False


NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_INTENT_TYPES: tuple[type[Any], ...] = (
    QuietContemplationIntent,
    RideDownIntent,
)


# ---------------------------------------------------------------------------
# Shared classification helpers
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
    out: list[Any] = []
    seen: set[int] = set()
    for zone_name in ("battlefield", "graveyard", "hand", "exile", "library", "stack"):
        zone = getattr(state, zone_name, None)
        if isinstance(zone, (list, tuple)):
            for c in zone:
                if id(c) not in seen:
                    seen.add(id(c))
                    out.append(c)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        for pstate in players.values():
            for zone_name in ("battlefield", "graveyard", "hand", "exile", "library"):
                zone = getattr(pstate, zone_name, None)
                if isinstance(zone, (list, tuple)):
                    for c in zone:
                        if id(c) not in seen:
                            seen.add(id(c))
                            out.append(c)
    return out


def _card_ref(card: Any) -> str:
    for attr in ("object_id", "ref", "id", "instance_id"):
        val = getattr(card, attr, None)
        if val is not None and str(val):
            return str(val)
    return ""


def _card_zone(card: Any) -> str:
    return str(getattr(card, "zone", "") or "").lower()


from .semantic_runtime_helpers_04 import shared_is_creature_via_type_line


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    return shared_is_creature_via_type_line(host_or_query, card, type_line_fn=_card_type_line)


def _card_keywords_lower(card: Any) -> set[str]:
    out: set[str] = set()
    for attr in ("keywords", "granted_keywords", "temp_keywords", "base_keywords"):
        raw = getattr(card, attr, None)
        if isinstance(raw, (list, tuple, set, frozenset)):
            for kw in raw:
                if kw is not None:
                    out.add(str(kw).strip().lower())
    return out


def _has_indestructible(card: Any) -> bool:
    return "indestructible" in _card_keywords_lower(card)


def _player_state(state: Any, player_id: str) -> Any | None:
    if state is None:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(player_id)
    return None


def _stats_owner(state: Any, controller: str) -> Any:
    pstate = _player_state(state, controller)
    if pstate is not None and hasattr(pstate, "stats"):
        return pstate
    return state


def _ensure_state_stats_list(state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(state, "stats", None)
    if isinstance(stats, dict):
        existing = stats.get(key)
        if not isinstance(existing, list):
            existing = []
            stats[key] = existing
        return existing
    if state is not None:
        try:
            stats = {}
            setattr(state, "stats", stats)
            existing = []
            stats[key] = existing
            return existing
        except Exception:
            pass
    return []


def _get_mana_pool(state: Any, controller: str) -> dict[str, int] | None:
    """Return a mutable mana-pool dict for *controller* if available on state."""
    pstate = _player_state(state, controller)
    if pstate is not None:
        pool = getattr(pstate, "mana_pool", None)
        if isinstance(pool, dict):
            return pool
    pools = getattr(state, "mana_pools", None)
    if isinstance(pools, Mapping):
        pool = pools.get(controller)
        if isinstance(pool, dict):
            return pool
    return None


def available_mana_total(host_or_query: Any, controller: str) -> int:
    """Return total mana currently available in *controller*'s mana pool."""
    state = _resolve_state(host_or_query)
    pool = _get_mana_pool(state, controller)
    if pool is None:
        return 0
    total = 0
    for val in pool.values():
        try:
            n = int(val)
        except (TypeError, ValueError):
            continue
        if n > 0:
            total += n
    return total


def can_pay_generic_mana(host_or_query: Any, controller: str, amount: int = 1) -> bool:
    """Return True if *controller*'s mana pool can pay *amount* generic mana."""
    if amount <= 0:
        return True
    return available_mana_total(host_or_query, controller) >= amount


def _spend_generic_mana(state: Any, controller: str, amount: int = 1) -> dict[str, int]:
    """Deterministically spend *amount* generic mana from *controller*'s pool."""
    if amount <= 0:
        return {}
    pool = _get_mana_pool(state, controller)
    if pool is None:
        raise SemanticNodeError(
            f"{QUIET_CONTEMPLATION_NAME}: no mana pool available for {controller!r} to pay {{{amount}}}"
        )
    remaining = amount
    spent: dict[str, int] = {}
    ordered_keys: list[str] = [k for k in _MANA_SPEND_ORDER if k in pool]
    for k in sorted(pool.keys()):
        if k not in ordered_keys:
            ordered_keys.append(k)
    for sym in ordered_keys:
        if remaining <= 0:
            break
        try:
            avail = int(pool.get(sym, 0))
        except (TypeError, ValueError):
            avail = 0
        if avail <= 0:
            continue
        take = min(avail, remaining)
        pool[sym] = avail - take
        spent[sym] = spent.get(sym, 0) + take
        remaining -= take
    if remaining > 0:
        # Roll back partial spend before failing closed.
        for sym, taken in spent.items():
            pool[sym] = int(pool.get(sym, 0)) + taken
        raise SemanticNodeError(
            f"{QUIET_CONTEMPLATION_NAME}: insufficient mana for {controller!r} to pay {{{amount}}}"
        )
    return spent


# ---------------------------------------------------------------------------
# Quiet Contemplation helpers
# ---------------------------------------------------------------------------


def is_noncreature_spell(host_or_query: Any, spell_or_ref: Any) -> bool:
    """Return True if *spell_or_ref* is a noncreature spell (type line lacks 'creature')."""
    if isinstance(spell_or_ref, str):
        card = _card_by_ref(host_or_query, spell_or_ref)
        if card is None:
            return False
    else:
        card = spell_or_ref
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" not in types


def legal_opponent_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield controlled by an
    opponent of *controller*. Already-tapped creatures ARE legal targets.
    """
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = _card_ref(card)
        if not ref or ref in seen:
            continue
        if _card_zone(card) != "battlefield":
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        card_ctrl = _card_controller(card)
        if not card_ctrl or card_ctrl == controller:
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


def _get_freeze_locks(state: Any) -> list[dict[str, Any]]:
    locks = _ensure_state_stats_list(state, UNTAP_FREEZE_LOCKS_KEY)
    return locks


def has_active_untap_freeze(host_or_query: Any, target_ref: str) -> bool:
    """Return True if *target_ref* has an unconsumed untap-freeze lock."""
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    stats = getattr(state, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    locks = stats.get(UNTAP_FREEZE_LOCKS_KEY)
    if not isinstance(locks, list):
        return False
    return any(
        isinstance(entry, Mapping)
        and entry.get("target_ref") == target_ref
        and not bool(entry.get("consumed", False))
        for entry in locks
    )


def consume_untap_freeze_for_permanent(
    host_or_query: Any,
    target_ref: str,
    current_controller: str | None = None,
) -> bool:
    """Consume an untap-freeze lock on *target_ref* during its current
    controller's untap step. Tracks the creature object, NOT its controller:
    if control changed before its previous controller's untap step, the lock
    applies during its new controller's next untap step.
    """
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    stats = getattr(state, "stats", None)
    if not isinstance(stats, dict):
        return False
    locks = stats.get(UNTAP_FREEZE_LOCKS_KEY)
    if not isinstance(locks, list):
        return False
    for entry in locks:
        if (
            isinstance(entry, dict)
            and entry.get("target_ref") == target_ref
            and not bool(entry.get("consumed", False))
        ):
            entry["consumed"] = True
            if current_controller is not None:
                entry["consumed_during_controller_untap"] = current_controller
            return True
    return False


def execute_quiet_contemplation_tap_freeze(
    sink: Any,
    intent: QuietContemplationIntent,
) -> dict[str, Any]:
    """Execute Quiet Contemplation's triggered ability resolution."""
    state = _resolve_state(sink)
    stats_host = _stats_owner(state, intent.controller)
    records = _ensure_stats_list(stats_host, QUIET_CONTEMPLATION_STATS_KEY)

    if intent.fizzled or not intent.target_ref:
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "paid": False,
            "tapped": False,
            "frozen": False,
            "fizzled": True,
            "reason": "no_legal_target",
        }
        records.append(record)
        _log_event(
            sink,
            intent.controller,
            QUIET_CONTEMPLATION_EVENT,
            f"{QUIET_CONTEMPLATION_NAME}: fizzled (no legal target)",
            record,
        )
        return record

    target_card = _card_by_ref(sink, intent.target_ref)
    if (
        target_card is None
        or _card_zone(target_card) != "battlefield"
        or not _is_creature_card(sink, target_card)
        or _card_controller(target_card) == intent.controller
    ):
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "paid": False,
            "tapped": False,
            "frozen": False,
            "fizzled": True,
            "reason": "target_illegal_on_resolution",
        }
        records.append(record)
        _log_event(
            sink,
            intent.controller,
            QUIET_CONTEMPLATION_EVENT,
            f"{QUIET_CONTEMPLATION_NAME}: target illegal on resolution",
            record,
        )
        return record

    if not intent.pay_mana:
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "paid": False,
            "tapped": False,
            "frozen": False,
            "fizzled": False,
            "reason": "declined_payment",
        }
        records.append(record)
        _log_event(
            sink,
            intent.controller,
            QUIET_CONTEMPLATION_EVENT,
            f"{QUIET_CONTEMPLATION_NAME}: declined to pay {{1}}",
            record,
        )
        return record

    spent = _spend_generic_mana(state, intent.controller, QUIET_CONTEMPLATION_PAYMENT_COST)
    was_already_tapped = bool(getattr(target_card, "tapped", False))
    setattr(target_card, "tapped", True)

    target_controller = _card_controller(target_card)
    freeze_entry: dict[str, Any] = {
        "target_ref": intent.target_ref,
        "source_ref": intent.source_ref,
        "source_controller": intent.controller,
        "controller_at_resolution": target_controller,
        "tracks_object_not_controller": True,
        "consumed": False,
    }
    locks = _get_freeze_locks(state)
    locks.append(freeze_entry)

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "target_controller_at_resolution": target_controller,
        "paid": True,
        "mana_spent": spent,
        "was_already_tapped": was_already_tapped,
        "tapped": True,
        "frozen": True,
        "fizzled": False,
        "reason": "paid_and_froze",
    }
    records.append(record)
    _log_event(
        sink,
        intent.controller,
        QUIET_CONTEMPLATION_EVENT,
        f"{QUIET_CONTEMPLATION_NAME}: paid {{1}}, tapped and froze {intent.target_ref}",
        record,
    )
    return record


# ---------------------------------------------------------------------------
# Ride Down helpers
# ---------------------------------------------------------------------------


def _blocker_assignments_from_state(state: Any) -> list[dict[str, Any]]:
    """Read combat blocker assignments from state.stats or state.combat."""
    if state is None:
        return []
    assignments: list[dict[str, Any]] = []
    stats = getattr(state, "stats", None)
    if isinstance(stats, Mapping):
        raw = stats.get(COMBAT_BLOCKER_ASSIGNMENTS_KEY)
        if isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, Mapping) and entry.get("blocker_ref"):
                    assignments.append(dict(entry))
    combat = getattr(state, "combat", None)
    if combat is not None:
        raw_cb = getattr(combat, "blocker_assignments", None)
        if isinstance(raw_cb, list):
            for entry in raw_cb:
                if isinstance(entry, Mapping) and entry.get("blocker_ref"):
                    assignments.append(dict(entry))
    return assignments


def _is_blocking_creature(host_or_query: Any, card: Any) -> bool:
    """Return True if *card* is currently a blocking creature on the battlefield."""
    if _card_zone(card) != "battlefield":
        return False
    if not _is_creature_card(host_or_query, card):
        return False
    ref = _card_ref(card)
    if not ref:
        return False
    if bool(getattr(card, "blocking", False)):
        return True
    blocking_refs = getattr(card, "blocking_refs", None)
    if isinstance(blocking_refs, (list, tuple, set, frozenset)) and len(blocking_refs) > 0:
        return True
    state = _resolve_state(host_or_query)
    if state is not None:
        for entry in _blocker_assignments_from_state(state):
            if str(entry.get("blocker_ref")) == ref and bool(entry.get("active", True)):
                return True
        combat = getattr(state, "combat", None)
        if combat is not None:
            blockers = getattr(combat, "blockers", None)
            if isinstance(blockers, Mapping) and ref in blockers:
                return True
            if isinstance(blockers, (list, tuple, set, frozenset)) and ref in blockers:
                return True
    return False


def legal_blocking_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all blocking creatures currently on the battlefield."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = _card_ref(card)
        if not ref or ref in seen:
            continue
        if _is_blocking_creature(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def declared_blocked_attacker_refs_for_blocker(
    host_or_query: Any,
    blocker_ref: str,
) -> tuple[str, ...]:
    """Return sorted refs of attacking creatures that were *declared* as blocked
    by *blocker_ref* this combat.

    Per Scryfall rulings (2014-09-20, 2016-07-13): if the blocking creature was
    not declared as a blocking creature this combat (e.g., it entered the
    battlefield blocking), returns an empty tuple so those attackers do not gain
    trample.
    """
    state = _resolve_state(host_or_query)
    blocker_card = _card_by_ref(host_or_query, blocker_ref)
    attacker_refs: list[str] = []
    seen: set[str] = set()

    # Prefer explicit state.stats / state.combat assignments when present.
    assignments = _blocker_assignments_from_state(state)
    matching_assignments = [a for a in assignments if str(a.get("blocker_ref")) == blocker_ref]
    if matching_assignments:
        for entry in matching_assignments:
            # Must have been declared as a blocker this combat.
            if not bool(entry.get("declared", True)) or bool(entry.get("entered_blocking", False)):
                continue
            raw_attackers = entry.get("attacker_refs") or ()
            if isinstance(raw_attackers, str):
                raw_attackers = (raw_attackers,)
            for aref in raw_attackers:
                s = str(aref)
                if s and s not in seen:
                    seen.add(s)
                    attacker_refs.append(s)
        attacker_refs.sort()
        return tuple(attacker_refs)

    # Fallback: read directly from blocker card attributes.
    if blocker_card is not None:
        if bool(getattr(blocker_card, "entered_blocking", False)):
            return ()
        if hasattr(blocker_card, "blocking_declared") and not bool(
            getattr(blocker_card, "blocking_declared")
        ):
            return ()
        raw_attackers = getattr(blocker_card, "blocking_refs", None)
        if isinstance(raw_attackers, (list, tuple, set, frozenset)):
            for aref in raw_attackers:
                s = str(aref)
                if s and s not in seen:
                    seen.add(s)
                    attacker_refs.append(s)
    attacker_refs.sort()
    return tuple(attacker_refs)


def _move_to_graveyard(state: Any, card: Any) -> None:
    ref = _card_ref(card)
    if state is not None and ref:
        _remove_from_all_zones(state, ref)
    setattr(card, "zone", "graveyard")
    setattr(card, "tapped", False)
    setattr(card, "blocking", False)
    if hasattr(card, "blocking_refs"):
        setattr(card, "blocking_refs", ())
    owner = _card_owner(card)
    pstate = _player_state(state, owner)
    if pstate is not None:
        gy = getattr(pstate, "graveyard", None)
        if isinstance(gy, list) and card not in gy:
            gy.append(card)
    else:
        gy = getattr(state, "graveyard", None)
        if isinstance(gy, list) and card not in gy:
            gy.append(card)


def _mark_blocker_removed_from_state(state: Any, blocker_ref: str) -> None:
    """Deactivate *blocker_ref* in combat blocker assignments without clearing
    blocked status on the attacking creatures (CR 509.1h).
    """
    if state is None:
        return
    stats = getattr(state, "stats", None)
    if isinstance(stats, dict):
        raw = stats.get(COMBAT_BLOCKER_ASSIGNMENTS_KEY)
        if isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, dict) and str(entry.get("blocker_ref")) == blocker_ref:
                    entry["active"] = False
    combat = getattr(state, "combat", None)
    if combat is not None:
        raw_cb = getattr(combat, "blocker_assignments", None)
        if isinstance(raw_cb, list):
            for entry in raw_cb:
                if isinstance(entry, dict) and str(entry.get("blocker_ref")) == blocker_ref:
                    entry["active"] = False


def _grant_trample_eot(state: Any, source_ref: str, attacker_card: Any) -> None:
    attacker_ref = _card_ref(attacker_card)
    grants = _ensure_state_stats_list(state, TEMPORARY_KEYWORD_GRANTS_KEY)
    grants.append(
        {
            "target_ref": attacker_ref,
            "keyword": "trample",
            "source_ref": source_ref,
            "duration": "end_of_turn",
        }
    )
    if hasattr(attacker_card, "granted_keywords"):
        gk = getattr(attacker_card, "granted_keywords")
        if isinstance(gk, list):
            if "trample" not in gk:
                gk.append("trample")
        elif isinstance(gk, set):
            gk.add("trample")
        elif isinstance(gk, tuple):
            if "trample" not in gk:
                setattr(attacker_card, "granted_keywords", gk + ("trample",))
    if hasattr(attacker_card, "temp_keywords"):
        tk = getattr(attacker_card, "temp_keywords")
        if isinstance(tk, list):
            if "trample" not in tk:
                tk.append("trample")
        elif isinstance(tk, set):
            tk.add("trample")


def has_temporary_trample(host_or_query: Any, attacker_ref: str) -> bool:
    """Return True if *attacker_ref* has an active end-of-turn trample grant."""
    state = _resolve_state(host_or_query)
    if state is not None:
        stats = getattr(state, "stats", None)
        if isinstance(stats, Mapping):
            grants = stats.get(TEMPORARY_KEYWORD_GRANTS_KEY)
            if isinstance(grants, list):
                for g in grants:
                    if (
                        isinstance(g, Mapping)
                        and g.get("target_ref") == attacker_ref
                        and g.get("keyword") == "trample"
                        and g.get("duration") == "end_of_turn"
                    ):
                        return True
    card = _card_by_ref(host_or_query, attacker_ref)
    if card is not None and "trample" in _card_keywords_lower(card):
        return True
    return False


def clear_end_of_turn_trample(host_or_query: Any) -> int:
    """Remove all end-of-turn trample grants at cleanup step. Returns count removed."""
    state = _resolve_state(host_or_query)
    if state is None:
        return 0
    stats = getattr(state, "stats", None)
    if not isinstance(stats, dict):
        return 0
    grants = stats.get(TEMPORARY_KEYWORD_GRANTS_KEY)
    if not isinstance(grants, list):
        return 0
    kept: list[dict[str, Any]] = []
    removed = 0
    for g in grants:
        if isinstance(g, dict) and g.get("duration") == "end_of_turn" and g.get("keyword") == "trample":
            ref = str(g.get("target_ref") or "")
            card = _card_by_ref(host_or_query, ref)
            if card is not None:
                for attr in ("granted_keywords", "temp_keywords"):
                    kw_list = getattr(card, attr, None)
                    if isinstance(kw_list, list):
                        while "trample" in kw_list:
                            kw_list.remove("trample")
                    elif isinstance(kw_list, set):
                        kw_list.discard("trample")
            removed += 1
        else:
            kept.append(g)
    stats[TEMPORARY_KEYWORD_GRANTS_KEY] = kept
    return removed


def execute_ride_down_destroy_blocker_grant_trample(
    sink: Any,
    intent: RideDownIntent,
) -> dict[str, Any]:
    """Execute Ride Down's resolution."""
    state = _resolve_state(sink)
    stats_host = _stats_owner(state, intent.controller)
    records = _ensure_stats_list(stats_host, RIDE_DOWN_STATS_KEY)

    if intent.fizzled or not intent.target_ref:
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "trample_granted_refs": (),
            "attackers_remain_blocked": True,
            "fizzled": True,
            "reason": "no_legal_target",
        }
        records.append(record)
        _log_event(
            sink,
            intent.controller,
            RIDE_DOWN_EVENT,
            f"{RIDE_DOWN_NAME}: fizzled (no legal blocking creature)",
            record,
        )
        return record

    blocker_card = _card_by_ref(sink, intent.target_ref)
    if blocker_card is None or not _is_blocking_creature(sink, blocker_card):
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "trample_granted_refs": (),
            "attackers_remain_blocked": True,
            "fizzled": True,
            "reason": "target_illegal_on_resolution",
        }
        records.append(record)
        _log_event(
            sink,
            intent.controller,
            RIDE_DOWN_EVENT,
            f"{RIDE_DOWN_NAME}: target no longer a legal blocking creature",
            record,
        )
        return record

    # Snapshot declared-blocked attackers BEFORE destroying the blocker.
    declared_attackers = declared_blocked_attacker_refs_for_blocker(sink, intent.target_ref)

    destroyed = False
    indestructible = _has_indestructible(blocker_card)
    if not indestructible:
        _move_to_graveyard(state, blocker_card)
        _mark_blocker_removed_from_state(state, intent.target_ref)
        destroyed = True

    granted_refs: list[str] = []
    for attacker_ref in declared_attackers:
        attacker_card = _card_by_ref(sink, attacker_ref)
        if attacker_card is None:
            continue
        if _card_zone(attacker_card) != "battlefield":
            continue
        if not _is_creature_card(sink, attacker_card):
            continue
        # Attackers remain blocked (CR 509.1h); do NOT clear blocked=True.
        if hasattr(attacker_card, "blocked"):
            setattr(attacker_card, "blocked", True)
        _grant_trample_eot(state, intent.source_ref, attacker_card)
        granted_refs.append(attacker_ref)

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "destroyed": destroyed,
        "indestructible": indestructible,
        "was_declared_blocker": len(declared_attackers) > 0,
        "trample_granted_refs": tuple(granted_refs),
        "attackers_remain_blocked": True,
        "fizzled": False,
        "reason": "resolved",
    }
    records.append(record)
    _log_event(
        sink,
        intent.controller,
        RIDE_DOWN_EVENT,
        f"{RIDE_DOWN_NAME}: destroyed={destroyed} {intent.target_ref}, trample={granted_refs}",
        record,
    )
    return record


# ---------------------------------------------------------------------------
# Unified dispatch helper
# ---------------------------------------------------------------------------


def execute_noncreature_tap_freeze_and_blocker_trample_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, QuietContemplationIntent):
        return execute_quiet_contemplation_tap_freeze(sink, intent)
    if isinstance(intent, RideDownIntent):
        return execute_ride_down_destroy_blocker_grant_trample(sink, intent)
    raise SemanticNodeError(f"Unsupported intent type: {type(intent).__name__}")


def execute_noncreature_tap_freeze_and_blocker_trample_effect(
    sink: Any,
    op: str,
    intents: Sequence[Any],
) -> list[dict[str, Any]]:
    if op not in NONCREATURE_TAP_FREEZE_AND_BLOCKER_TRAMPLE_OPS:
        raise SemanticNodeError(f"Unsupported operation: {op!r}")
    return [
        execute_noncreature_tap_freeze_and_blocker_trample_intent(sink, intent)
        for intent in intents
    ]
