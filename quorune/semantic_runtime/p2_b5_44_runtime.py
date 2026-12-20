"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-224`` (``p2-b5-44``).

Cards covered:
1. Razor Rings (``eb5afbd7-4d21-4449-9204-eeb4ebf6a72a``)
   - ``Razor Rings deals 4 damage to target attacking or blocking creature.
     You gain life equal to the excess damage dealt this way.``

2. Bumi Bash (``629f247c-1e64-4c32-8892-0716ed469d1c``)
   - ``Choose one —
     • Bumi Bash deals damage equal to the number of lands you control to
       target creature.
     • Destroy target land creature or nonbasic land.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

RAZOR_RINGS_ORACLE_ID = "eb5afbd7-4d21-4449-9204-eeb4ebf6a72a"
RAZOR_RINGS_NAME = "Razor Rings"
RAZOR_RINGS_CAPABILITY = "spell.razor_rings.damage_attacker_or_blocker_gain_excess_life"
RAZOR_RINGS_TEMPLATE_ID = "p2-b5-44-razor-rings-v1"
RAZOR_RINGS_OP = "p2_b5_44_razor_rings"
RAZOR_RINGS_HANDLER_ID = "choice.p2_b5_44.razor_rings.v1"
RAZOR_RINGS_EVENT = "p2.b5_44.razor_rings.resolved"
RAZOR_RINGS_DAMAGE = 4

BUMI_BASH_ORACLE_ID = "629f247c-1e64-4c32-8892-0716ed469d1c"
BUMI_BASH_NAME = "Bumi Bash"
BUMI_BASH_CAPABILITY = (
    "spell.bumi_bash.modal_land_count_damage_or_destroy_land_creature_nonbasic"
)
BUMI_BASH_TEMPLATE_ID = "p2-b5-44-bumi-bash-v1"
BUMI_BASH_OP = "p2_b5_44_bumi_bash"
BUMI_BASH_TARGET_OP = "p2_b5_44_bumi_bash_target"
BUMI_BASH_HANDLER_ID = "choice.p2_b5_44.bumi_bash.v1"
BUMI_BASH_TARGET_HANDLER_ID = "choice.p2_b5_44.bumi_bash_target.v1"
BUMI_BASH_EVENT = "p2.b5_44.bumi_bash.resolved"

BUMI_BASH_MODE_DAMAGE = "damage_creature"
BUMI_BASH_MODE_DESTROY = "destroy_land_creature_or_nonbasic_land"
BUMI_BASH_MODES: tuple[str, ...] = (
    BUMI_BASH_MODE_DAMAGE,
    BUMI_BASH_MODE_DESTROY,
)

P2_B5_44_ORACLE_IDS: dict[str, str] = {
    RAZOR_RINGS_NAME: RAZOR_RINGS_ORACLE_ID,
    BUMI_BASH_NAME: BUMI_BASH_ORACLE_ID,
}

P2_B5_44_OPS: frozenset[str] = frozenset(
    {
        RAZOR_RINGS_OP,
        BUMI_BASH_OP,
        BUMI_BASH_TARGET_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    if not _is_land(host_or_query, card):
        return False
    tl = _card_type_line(host_or_query, card)
    if tl and "basic" in type_parts(tl)[2]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("basic") is True:
        return True
    return False


def _is_land_creature_or_nonbasic_land(host_or_query: Any, card: Any) -> bool:
    if not _on_battlefield(card):
        return False
    if not _is_land(host_or_query, card):
        return False
    if _is_creature(host_or_query, card):
        return True
    return not _is_basic_land(host_or_query, card)


def _is_attacking_or_blocking(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is currently an attacking or blocking creature."""
    if not _on_battlefield(card) or not _is_creature(host_or_query, card):
        return False
    state = _resolve_state(host_or_query)
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    ids = {x for x in (oid, ref) if x}

    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping) and any(k in attackers for k in ids):
            return True
        if isinstance(attackers, (set, frozenset, list, tuple)) and any(k in attackers for k in ids):
            return True
        if hasattr(combat, "blocker_object_ids"):
            try:
                blocker_ids = set(combat.blocker_object_ids())
                if any(k in blocker_ids for k in ids):
                    return True
            except Exception:
                pass
        else:
            blockers = getattr(combat, "blockers", None)
            if isinstance(blockers, Mapping):
                for assigned in blockers.values():
                    if any(k in assigned for k in ids):
                        return True
            detached = getattr(combat, "detached_blocker_ids", None) or ()
            if any(k in detached for k in ids):
                return True

    if getattr(card, "attacking", False) or getattr(card, "blocking", False):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("attacking") is True or annotations.get("blocking") is True:
            return True
    return False


def _parse_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val)
    if isinstance(val, str):
        stripped = val.strip()
        if stripped.lstrip("-").isdigit():
            return int(stripped)
    return None


def _creature_toughness(host_or_query: Any, card: Any) -> int:
    """Resolve current effective toughness of a creature on the battlefield."""
    try:
        from ..characteristic_evaluation import effective_toughness

        val = effective_toughness(host_or_query, card, _maximum_layer=None)
        parsed = _parse_int(val)
        if parsed is not None:
            return parsed
    except Exception:
        pass

    base = _parse_int(getattr(card, "toughness", None))
    if base is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            base = _parse_int(annotations.get("toughness"))
    if base is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            base = _parse_int(getattr(rec, "toughness", None))
    if base is None:
        base = 0

    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = _parse_int(counters.get("+1/+1", 0)) or 0
        minus = _parse_int(counters.get("-1/-1", 0)) or 0
        base += plus - minus
    return base


def _card_has_indestructible(host_or_query: Any, card: Any) -> bool:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("indestructible") is True:
            return True
        kws = annotations.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == "indestructible" for k in kws):
                return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        kws = getattr(rec, "keywords", None) or ()
        if any(str(k).lower() == "indestructible" for k in kws):
            return True
    return False


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _destroy_permanent(sink: Any, card: Any) -> bool:
    """Move ``card`` from battlefield to its owner's graveyard (CR 701.7)."""
    if not _on_battlefield(card):
        return False
    if _card_has_indestructible(sink, card):
        return False
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    card_owner = _card_owner(card)
    if not object_id or not card_owner:
        return False

    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard", controller=card_owner)
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    dst_pstate = players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            gy_list = zones.setdefault("graveyard", [])
            if isinstance(gy_list, list) and object_id not in gy_list:
                gy_list.append(object_id)

    card.zone = "graveyard"
    card.controller = card_owner
    card.tapped = False
    return True


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_razor_rings_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of attacking or blocking creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if _is_attacking_or_blocking(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def count_controlled_lands(host_or_query: Any, seat: str) -> int:
    """Count lands on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    total = 0
    for card in cards.values():
        if _on_battlefield(card) and _card_controller(card) == seat and _is_land(host_or_query, card):
            total += 1
    return total


def legal_bumi_bash_targets(host_or_query: Any, mode: str) -> tuple[str, ...]:
    """Return sorted legal target refs for the given ``Bumi Bash`` mode."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if mode == BUMI_BASH_MODE_DAMAGE:
            if not _is_creature(host_or_query, card):
                continue
        elif mode == BUMI_BASH_MODE_DESTROY:
            if not _is_land_creature_or_nonbasic_land(host_or_query, card):
                continue
        else:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def legal_bumi_bash_modes(host_or_query: Any) -> tuple[str, ...]:
    """Return modes of ``Bumi Bash`` that currently have at least one legal target."""
    return tuple(
        mode for mode in BUMI_BASH_MODES if legal_bumi_bash_targets(host_or_query, mode)
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RazorRingsIntent:
    actor: str
    source_ref: str
    target_ref: str
    damage: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class BumiBashIntent:
    actor: str
    source_ref: str
    mode: str
    target_ref: str
    turn_sequence: int


P2_B5_44_INTENT_TYPES = (
    RazorRingsIntent,
    BumiBashIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_44_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_44_OPS:
        return None
    if raw_effect.get("p2_b5_44_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_44_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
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
        if op == RAZOR_RINGS_OP:
            for key in ("target_ref", "damage"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op in {BUMI_BASH_OP, BUMI_BASH_TARGET_OP}:
            for key in ("mode", "target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_razor_rings(
    sink: Any,
    intent: RazorRingsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    damage_dealt = 0
    lethal_damage = 0
    excess_damage = 0
    life_gained = 0
    resolved = False

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _is_attacking_or_blocking(sink, card):
            resolved = True
            target_ref = str(getattr(card, "ref", target_ref))
            damage_dealt = max(0, int(intent.damage))
            toughness = _creature_toughness(sink, card)
            existing_marked = max(0, int(getattr(card, "marked_damage", 0) or 0))
            lethal_damage = max(0, toughness - existing_marked)
            excess_damage = max(0, damage_dealt - lethal_damage)
            card.marked_damage = existing_marked + damage_dealt

            if excess_damage > 0:
                players = getattr(state, "players", None) or {}
                pstate = players.get(actor)
                if pstate is not None:
                    pstate.life = int(getattr(pstate, "life", 0)) + excess_damage
                    life_gained = excess_damage

    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "resolved": resolved,
        "damage_dealt": damage_dealt,
        "lethal_damage": lethal_damage,
        "excess_damage": excess_damage,
        "life_gained": life_gained,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{RAZOR_RINGS_NAME}: dealt {damage_dealt} damage to {target_ref}, "
        f"excess={excess_damage}, life_gained={life_gained}"
        if resolved
        else f"{RAZOR_RINGS_NAME}: target {target_ref} no longer legal"
    )
    _log_event(sink, actor, RAZOR_RINGS_EVENT, summary, details)
    return actor, details


def _execute_bumi_bash(
    sink: Any,
    intent: BumiBashIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    mode = intent.mode
    target_ref = intent.target_ref
    damage_dealt = 0
    destroyed = False
    resolved = False

    if target_ref:
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is not None and _on_battlefield(card):
            if mode == BUMI_BASH_MODE_DAMAGE and _is_creature(sink, card):
                resolved = True
                target_ref = str(getattr(card, "ref", target_ref))
                damage_dealt = count_controlled_lands(sink, actor)
                existing_marked = max(0, int(getattr(card, "marked_damage", 0) or 0))
                card.marked_damage = existing_marked + damage_dealt
            elif mode == BUMI_BASH_MODE_DESTROY and _is_land_creature_or_nonbasic_land(sink, card):
                resolved = True
                target_ref = str(getattr(card, "ref", target_ref))
                destroyed = _destroy_permanent(sink, card)

    details = {
        "source_ref": intent.source_ref,
        "mode": mode,
        "target_ref": target_ref,
        "resolved": resolved,
        "damage_dealt": damage_dealt,
        "destroyed": destroyed,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{BUMI_BASH_NAME}: mode={mode} target={target_ref} "
        f"damage_dealt={damage_dealt} destroyed={destroyed}"
        if resolved
        else f"{BUMI_BASH_NAME}: mode={mode} target={target_ref} no longer legal"
    )
    _log_event(sink, actor, BUMI_BASH_EVENT, summary, details)
    return actor, details


def execute_p2_b5_44_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RazorRingsIntent):
        return _execute_razor_rings(sink, intent)
    if isinstance(intent, BumiBashIntent):
        return _execute_bumi_bash(sink, intent)
    raise TypeError(f"Unsupported p2_b5_44 intent type: {type(intent).__name__}")
