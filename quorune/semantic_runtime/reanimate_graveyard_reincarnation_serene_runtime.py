"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-174`` (``p2-b4-54``).

Cards covered:
1. Reincarnation (``d6bf5e22-8d33-43a9-8824-435068e0a87a``)
   - ``Choose target creature. When that creature dies this turn, return a
     creature card from its owner's graveyard to the battlefield under the
     control of that creature's owner.``

2. Serene Master (``2ce0d583-81ca-4dca-bde0-52f86b683afd``)
   - ``Whenever this creature blocks, exchange its power and the power of
     target creature it's blocking until end of combat.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

REINCARNATION_ORACLE_ID = "d6bf5e22-8d33-43a9-8824-435068e0a87a"
REINCARNATION_NAME = "Reincarnation"
REINCARNATION_CAPABILITY = "spell.reincarnation.delayed_death_reanimate_owner_graveyard"
REINCARNATION_TEMPLATE_ID = "p2-b4-54-reincarnation-v1"
REINCARNATION_OP = "p2_b4_54_reincarnation"
REINCARNATION_HANDLER_ID = "choice.p2_b4_54.reincarnation.v1"
REINCARNATION_EVENT = "p2.b4_54.reincarnation.armed"
REINCARNATION_ANNOTATION = "p2_b4_54_reincarnation_rider"
REINCARNATION_STATS_KEY = "p2_b4_54_reincarnation_riders"

REINCARNATION_RETURN_OP = "p2_b4_54_reincarnation_return"
REINCARNATION_RETURN_HANDLER_ID = "choice.p2_b4_54.reincarnation_return.v1"
REINCARNATION_RETURN_EVENT = "p2.b4_54.reincarnation.returned"

SERENE_MASTER_ORACLE_ID = "2ce0d583-81ca-4dca-bde0-52f86b683afd"
SERENE_MASTER_NAME = "Serene Master"
SERENE_MASTER_CAPABILITY = "trigger.blocks.serene_master_exchange_power"
SERENE_MASTER_TEMPLATE_ID = "p2-b4-54-serene-master-v1"
SERENE_MASTER_OP = "p2_b4_54_serene_master"
SERENE_MASTER_HANDLER_ID = "choice.p2_b4_54.serene_master.v1"
SERENE_MASTER_EVENT = "p2.b4_54.serene_master.power_exchanged"
SERENE_MASTER_ANNOTATION = "p2_b4_54_serene_master_exchange"
SERENE_MASTER_STATS_KEY = "p2_b4_54_power_exchanges"

P2_B4_54_ORACLE_IDS: dict[str, str] = {
    REINCARNATION_NAME: REINCARNATION_ORACLE_ID,
    SERENE_MASTER_NAME: SERENE_MASTER_ORACLE_ID,
}

P2_B4_54_OPS: frozenset[str] = frozenset(
    {
        REINCARNATION_OP,
        REINCARNATION_RETURN_OP,
        SERENE_MASTER_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller


from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner


from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .semantic_runtime_helpers_02 import shared_in_graveyard_4c762151 as _in_graveyard


from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db


from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record


from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line


from .semantic_runtime_helpers_03 import shared_is_creature_card_ae813483 as _is_creature_card


from .semantic_runtime_helpers_03 import shared_card_printed_power_a656e297 as _card_printed_power


from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_bd992ab6 as _ensure_annotations_list


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list


from .semantic_runtime_helpers_03 import shared_log_event_70ad093b as _log_event


def _move_card_to_battlefield_under_controller(
    sink: Any,
    card: Any,
    controller: str,
) -> bool:
    """Move ``card`` from its current zone to battlefield under ``controller``."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "battlefield", controller=controller)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    pstate_owner = players.get(card_owner)
    if pstate_owner is not None:
        zones = getattr(pstate_owner, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
    pstate_ctrl = players.get(controller) or pstate_owner
    if pstate_ctrl is not None:
        zones = getattr(pstate_ctrl, "zones", None)
        if isinstance(zones, dict):
            dst_zone = zones.get("battlefield")
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = False
    return True


from .semantic_runtime_helpers_03 import shared_effective_power_raw_723e71c6 as _effective_power_raw


def serene_master_power_override(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> int | None:
    """Return the latest active Serene Master swapped power for ``card_or_ref``,
    or ``None`` if no exchange applies (CR 400.7-aware).
    """
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None or not _on_battlefield(card):
        return None
    card_oid = str(getattr(card, "object_id", "") or "")
    card_ref = str(getattr(card, "ref", "") or "")
    latest: int | None = None
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        exchanges = stats.get(SERENE_MASTER_STATS_KEY)
        if not isinstance(exchanges, list):
            continue
        for entry in exchanges:
            if not isinstance(entry, Mapping):
                continue
            if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
                continue
            src_oid = str(entry.get("source_object_id") or "")
            tgt_oid = str(entry.get("target_object_id") or "")
            if src_oid and src_oid == card_oid:
                latest = int(entry.get("new_source_power", 0) or 0)
            elif tgt_oid and tgt_oid == card_oid:
                latest = int(entry.get("new_target_power", 0) or 0)
            elif not src_oid and entry.get("source_ref") == card_ref:
                latest = int(entry.get("new_source_power", 0) or 0)
            elif not tgt_oid and entry.get("target_ref") == card_ref:
                latest = int(entry.get("new_target_power", 0) or 0)
    return latest


def serene_master_effective_power(
    host_or_query: Any,
    card_or_ref: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return a creature's effective power taking any active Serene Master
    power exchange into account.
    """
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, card_or_ref)
        if isinstance(card_or_ref, str)
        else card_or_ref
    )
    if card is None:
        return 0
    override = serene_master_power_override(
        host_or_query, card, turn_sequence=turn_sequence
    )
    if override is not None:
        return override
    return _effective_power_raw(host_or_query, card)


def cleanup_serene_master_eoc_effects(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove Serene Master end-of-combat power exchanges."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        exchanges = stats.get(SERENE_MASTER_STATS_KEY)
        if not isinstance(exchanges, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in exchanges:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            if turn_sequence is None or entry.get("turn_sequence") == turn_sequence:
                removed += 1
            else:
                kept.append(dict(entry))
        stats[SERENE_MASTER_STATS_KEY] = kept
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        kept_anns = []
        for ann in anns:
            if (
                isinstance(ann, Mapping)
                and ann.get("kind") == SERENE_MASTER_ANNOTATION
                and (turn_sequence is None or ann.get("turn_sequence") == turn_sequence)
            ):
                continue
            kept_anns.append(ann)
        state.annotations = kept_anns
    return removed


def cleanup_reincarnation_riders(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Remove expired Reincarnation delayed-trigger riders at end of turn."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(REINCARNATION_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            if turn_sequence is None or entry.get("turn_sequence") == turn_sequence:
                removed += 1
            else:
                kept.append(dict(entry))
        stats[REINCARNATION_STATS_KEY] = kept
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        kept_anns = []
        for ann in anns:
            if (
                isinstance(ann, Mapping)
                and ann.get("kind") == REINCARNATION_ANNOTATION
                and (turn_sequence is None or ann.get("turn_sequence") == turn_sequence)
            ):
                continue
            kept_anns.append(ann)
        state.annotations = kept_anns
    return removed


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_creatures_for_reincarnation(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_graveyard_creatures_for_owner(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[str, ...]:
    """Return refs of all creature cards in ``owner_seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        if _card_owner(card) != owner_seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def check_reincarnation_death_triggers(
    host_or_query: Any,
    dying_object_id_or_ref: str,
    *,
    turn_sequence: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Find and mark unfired Reincarnation delayed-trigger riders matching the
    dying creature this turn (CR 400.7, CR 603.7), ordered in APNAP order.

    Returns a tuple of effect dicts suitable for ``p2_b4_54_reincarnation_return``.
    """
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    card = _card_by_object_id_or_ref(state, dying_object_id_or_ref)
    dying_oid = str(getattr(card, "object_id", "") or dying_object_id_or_ref)
    dying_ref = str(getattr(card, "ref", "") or "")

    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    active_seat = str(
        getattr(state, "active_player", "")
        or getattr(state, "active_seat", "")
        or (turn_order[0] if turn_order else "")
    )
    seat_order = apnap_order(turn_order, active_seat) if turn_order else tuple(players.keys())

    fired_effects: list[dict[str, Any]] = []
    for seat in seat_order:
        pstate = players.get(seat)
        if pstate is None:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(REINCARNATION_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, dict):
                continue
            if entry.get("triggered"):
                continue
            if entry.get("turn_sequence") != seq:
                continue
            entry_oid = str(entry.get("target_object_id") or "")
            entry_ref = str(entry.get("target_ref") or "")
            if entry_oid:
                if entry_oid != dying_oid:
                    continue
            elif not dying_ref or entry_ref != dying_ref:
                continue
            entry["triggered"] = True
            fired_effects.append(
                {
                    "op": REINCARNATION_RETURN_OP,
                    "p2_b4_54_version": 1,
                    "_actor": str(entry.get("controller") or seat),
                    "_source_ref": str(entry.get("source_ref") or ""),
                    "target_owner": str(entry.get("target_owner") or ""),
                    "dead_object_id": dying_oid,
                }
            )
    return tuple(fired_effects)


def legal_blocked_creatures_for_serene_master(
    host_or_query: Any,
    source_ref: str,
    *,
    blocking_refs: tuple[str, ...] | list[str] | None = None,
) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield that Serene Master is blocking."""
    state = _resolve_state(host_or_query)
    if blocking_refs is not None:
        result: list[str] = []
        for ref in blocking_refs:
            card = _card_by_object_id_or_ref(state, str(ref))
            if card is not None and _on_battlefield(card) and _is_creature_card(host_or_query, card):
                c_ref = str(getattr(card, "ref", "") or "")
                if c_ref and c_ref != source_ref and c_ref not in result:
                    result.append(c_ref)
        return tuple(result)

    # Check combat state if available on state.
    combat = getattr(state, "combat", None)
    if combat is not None:
        blockers_map = getattr(combat, "blockers", None) or getattr(combat, "blocking", None)
        if isinstance(blockers_map, Mapping):
            sm_card = _card_by_ref(state, source_ref)
            sm_oid = str(getattr(sm_card, "object_id", "") or "") if sm_card else ""
            raw = (
                blockers_map.get(source_ref)
                or (blockers_map.get(sm_oid) if sm_oid else None)
            )
            if isinstance(raw, str):
                raw_list = [raw]
            elif isinstance(raw, (list, tuple, set, frozenset)):
                raw_list = [str(x) for x in raw]
            else:
                raw_list = []
            if raw_list:
                return legal_blocked_creatures_for_serene_master(
                    host_or_query, source_ref, blocking_refs=raw_list
                )

    # Fallback: no explicit blocking list on combat state.
    return ()


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReincarnationIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ReincarnationReturnIntent:
    actor: str
    source_ref: str
    target_owner: str
    card_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class SereneMasterIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    turn_sequence: int


P2_B4_54_INTENT_TYPES = (
    ReincarnationIntent,
    ReincarnationReturnIntent,
    SereneMasterIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_54_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_54_OPS:
        return None
    if raw_effect.get("p2_b4_54_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_54_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == REINCARNATION_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == REINCARNATION_RETURN_OP:
            if "target_owner" not in bound and item_ctx.get("target_owner"):
                bound["target_owner"] = str(item_ctx["target_owner"])
            if "card_ref" not in bound and item_ctx.get("card_ref"):
                bound["card_ref"] = str(item_ctx["card_ref"])
        elif op == SERENE_MASTER_OP:
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
            if "blocking_refs" not in bound and item_ctx.get("blocking_refs") is not None:
                bound["blocking_refs"] = tuple(str(x) for x in item_ctx["blocking_refs"])

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op in (REINCARNATION_OP, SERENE_MASTER_OP) and "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_reincarnation(
    sink: Any,
    intent: ReincarnationIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "armed": False,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "armed": False,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target_oid = str(getattr(target, "object_id", "") or "")
    target_owner = _card_owner(target)
    rider = {
        "kind": REINCARNATION_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": target_oid,
        "target_ref": str(target.ref),
        "target_owner": target_owner,
        "expires": "end_of_turn",
        "triggered": False,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, REINCARNATION_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "armed": True,
    }
    _log_event(
        sink,
        actor,
        REINCARNATION_EVENT,
        f"{REINCARNATION_NAME}: armed delayed death trigger on {target.ref} (owner {target_owner})",
        details,
    )
    return actor, details


def _execute_reincarnation_return(
    sink: Any,
    intent: ReincarnationReturnIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    target_owner = intent.target_owner
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_owner": target_owner,
            "card_ref": None,
            "returned": False,
            "reason": "no_creature_card_in_graveyard",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    card = _card_by_ref(sink, intent.card_ref)
    if (
        card is None
        or not _in_graveyard(card)
        or _card_owner(card) != target_owner
        or not _is_creature_card(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_owner": target_owner,
            "card_ref": intent.card_ref,
            "returned": False,
            "reason": "illegal_or_missing_graveyard_creature",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    moved = _move_card_to_battlefield_under_controller(sink, card, target_owner)
    details = {
        "source_ref": intent.source_ref,
        "target_owner": target_owner,
        "card_ref": str(card.ref),
        "new_object_id": str(getattr(card, "object_id", "") or ""),
        "controller": target_owner,
        "returned": moved,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        REINCARNATION_RETURN_EVENT,
        f"{REINCARNATION_NAME}: returned {card.ref} from {target_owner}'s graveyard under {target_owner}'s control",
        details,
    )
    return actor, details


def _execute_serene_master(
    sink: Any,
    intent: SereneMasterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "exchanged": False,
            "reason": "no_legal_blocked_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    source = _card_by_ref(sink, intent.source_ref)
    target = _card_by_ref(sink, intent.target_ref)
    # CR 701.10a: if either creature is no longer on the battlefield, the exchange fails.
    if source is None or not _on_battlefield(source) or target is None or not _on_battlefield(target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "exchanged": False,
            "reason": "creature_left_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    source_power = serene_master_effective_power(sink, source)
    target_power = serene_master_effective_power(sink, target)

    rider = {
        "kind": SERENE_MASTER_ANNOTATION,
        "source_ref": str(source.ref),
        "source_object_id": str(getattr(source, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "controller": actor,
        "old_source_power": source_power,
        "old_target_power": target_power,
        "new_source_power": target_power,
        "new_target_power": source_power,
        "source_power_delta": target_power - source_power,
        "target_power_delta": source_power - target_power,
        "expires": "end_of_combat",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, SERENE_MASTER_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "exchanged": True,
    }
    _log_event(
        sink,
        actor,
        SERENE_MASTER_EVENT,
        (
            f"{SERENE_MASTER_NAME}: exchanged power of {source.ref} ({source_power} -> {target_power}) "
            f"and {target.ref} ({target_power} -> {source_power}) until end of combat"
        ),
        details,
    )
    return actor, details


def execute_p2_b4_54_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ReincarnationIntent):
        return _execute_reincarnation(sink, intent)
    if isinstance(intent, ReincarnationReturnIntent):
        return _execute_reincarnation_return(sink, intent)
    if isinstance(intent, SereneMasterIntent):
        return _execute_serene_master(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_54 intent: {type(intent).__name__}")
