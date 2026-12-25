"""Stage B semantic runtime for P2 Bundle ``p2-b3-22`` (``p2-sb-82``).

Cards wired end-to-end:
1. ``Mirror-Style Master`` (``6a871d70-a46d-4357-8c7d-876f7a004eb7``)
   - ``{4}{R}{R}`` Creature — Human Warrior (3/3)
   - ``Backup 1`` (CR 702.165): when this creature enters, put a ``+1/+1``
     counter on target creature. If that's another creature, it gains the
     attack trigger below until end of turn.
   - ``Whenever this creature attacks, for each attacking modified creature you
     control, create a tapped and attacking token that's a copy of that
     creature. Exile those tokens at end of combat.``
     (CR 508.1, 508.4, 603.2, 603.7, 700.9, 707.2).

2. ``Rashmi and Ragavan`` (``bdef246c-cf66-40a1-aae4-a591846e73ca``)
   - ``{1}{G}{U}{R}`` Legendary Creature — Elf Monkey (2/4)
   - ``Whenever you cast your first spell during each of your turns, exile the
     top card of target opponent's library and create a Treasure token. Then
     you may cast the exiled card without paying its mana cost if it's a spell
     with mana value less than the number of artifacts you control. If you
     don't cast it this way, you may cast it this turn.``
     (CR 601.2, 603.2, 608.2g, 701.10).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..entity_models import StackItem
from ..rules.p2_common import non_empty_str
from ..rules.p2_host_helpers import lookup_card_by_ref

# ---------------------------------------------------------------------------
# Card, oracle, template, op, handler, and capability constants
# ---------------------------------------------------------------------------

MIRROR_STYLE_MASTER_NAME = "Mirror-Style Master"
MIRROR_STYLE_MASTER_ORACLE_ID = "6a871d70-a46d-4357-8c7d-876f7a004eb7"
MIRROR_STYLE_MASTER_HANDLER_ID = "p2-b3-22-mirror-style-master"
MIRROR_STYLE_MASTER_BACKUP_TEMPLATE_ID = "p2-b3-22-mirror-style-master-backup-v1"
MIRROR_STYLE_MASTER_ATTACK_TEMPLATE_ID = "p2-b3-22-mirror-style-master-attack-v1"
MIRROR_STYLE_MASTER_BACKUP_OP = "p2_b3_22_mirror_style_master_backup"
MIRROR_STYLE_MASTER_ATTACK_OP = "p2_b3_22_mirror_style_master_attack"
MIRROR_STYLE_MASTER_BACKUP_CAPABILITY = "trigger.etb.mirror_style_master_backup"
MIRROR_STYLE_MASTER_ATTACK_CAPABILITY = "trigger.attack.mirror_style_master_copy_modified"
MIRROR_STYLE_MASTER_BACKUP_DEPS: tuple[str, ...] = (
    MIRROR_STYLE_MASTER_BACKUP_CAPABILITY,
    "counter.producer.fixed_effect",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
)
MIRROR_STYLE_MASTER_ATTACK_DEPS: tuple[str, ...] = (
    MIRROR_STYLE_MASTER_ATTACK_CAPABILITY,
    "token.creation.fixed_copy",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

RASHMI_AND_RAGAVAN_NAME = "Rashmi and Ragavan"
RASHMI_AND_RAGAVAN_ORACLE_ID = "bdef246c-cf66-40a1-aae4-a591846e73ca"
RASHMI_AND_RAGAVAN_HANDLER_ID = "p2-b3-22-rashmi-and-ragavan"
RASHMI_AND_RAGAVAN_CHOICE_HANDLER_ID = "choice.p2-b3-22.rashmi-and-ragavan.v1"
RASHMI_AND_RAGAVAN_TEMPLATE_ID = "p2-b3-22-rashmi-and-ragavan-v1"
RASHMI_AND_RAGAVAN_OP = "p2_b3_22_rashmi_and_ragavan_trigger"
RASHMI_AND_RAGAVAN_CAPABILITY = "trigger.cast.rashmi_and_ragavan_first_spell"
RASHMI_AND_RAGAVAN_DEPS: tuple[str, ...] = (
    RASHMI_AND_RAGAVAN_CAPABILITY,
    "token.creation.fixed_definition",
    "target.revalidate_resolution",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

P2_B3_22_OPS: frozenset[str] = frozenset({
    MIRROR_STYLE_MASTER_BACKUP_OP,
    MIRROR_STYLE_MASTER_ATTACK_OP,
    RASHMI_AND_RAGAVAN_OP,
})

P2_B3_22_CAPABILITIES: tuple[str, ...] = (
    MIRROR_STYLE_MASTER_BACKUP_CAPABILITY,
    MIRROR_STYLE_MASTER_ATTACK_CAPABILITY,
    RASHMI_AND_RAGAVAN_CAPABILITY,
)

P2_B3_22_ORACLE_IDS: dict[str, str] = {
    MIRROR_STYLE_MASTER_NAME: MIRROR_STYLE_MASTER_ORACLE_ID,
    RASHMI_AND_RAGAVAN_NAME: RASHMI_AND_RAGAVAN_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Pure rules helpers (shared between runtime, choices, and tests)
# ---------------------------------------------------------------------------


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return active seats rotated so ``active_seat`` is first."""
    seat_tuple = tuple(seats)
    if not seat_tuple:
        return ()
    if active_seat not in seat_tuple:
        return seat_tuple
    idx = seat_tuple.index(active_seat)
    return seat_tuple[idx:] + seat_tuple[:idx]


def _card_record(card_db: Any, card: Any) -> Any | None:
    if card is None or card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    for method_name, arg in (
        ("lookup_by_oracle_id", str(oracle_id) if oracle_id else ""),
        ("lookup", str(name) if name else ""),
    ):
        if not arg:
            continue
        fn = getattr(card_db, method_name, None)
        if not callable(fn):
            continue
        try:
            rec = fn(arg)
            if rec is not None:
                return rec
        except Exception:
            continue
    return None


def card_type_line(card: Any, card_db: Any = None, *, host: Any = None) -> str:
    """Resolve the best available type line for a ``CardInstance``."""
    if host is not None:
        public_query = getattr(host, "_public_object_query_result", None)
        if callable(public_query):
            try:
                result = public_query(card)
                tl = str(getattr(result, "type_line", "") or "").strip()
                if tl:
                    return tl
            except Exception:
                pass
        effective_data = getattr(host, "_effective_card_data", None)
        if callable(effective_data):
            try:
                data = effective_data(card)
                if isinstance(data, Mapping):
                    tl = str(data.get("type_line") or "").strip()
                    if tl:
                        return tl
            except Exception:
                pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("type_line", "creation_type_line"):
            tl = str(ann.get(key) or "").strip()
            if tl:
                return tl
        for nested_key in ("token_characteristics", "characteristics", "token"):
            nested = ann.get(nested_key)
            if isinstance(nested, Mapping):
                tl = str(nested.get("type_line") or "").strip()
                if tl:
                    return tl
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        tl = str(chars.get("type_line") or "").strip()
        if tl:
            return tl
    rec = _card_record(card_db, card)
    if rec is not None:
        tl = str(getattr(rec, "type_line", "") or "").strip()
        if tl:
            return tl
    return ""


def _card_types_and_subtypes(card: Any, card_db: Any = None, *, host: Any = None) -> tuple[set[str], set[str]]:
    types: set[str] = set()
    subtypes: set[str] = set()
    if host is not None:
        public_query = getattr(host, "_public_object_query_result", None)
        if callable(public_query):
            try:
                result = public_query(card)
                q_types = getattr(result, "types", None)
                q_subs = getattr(result, "subtypes", None)
                if q_types:
                    types.update(str(t).casefold() for t in q_types if t)
                if q_subs:
                    subtypes.update(str(s).casefold() for s in q_subs if s)
                if types:
                    return types, subtypes
            except Exception:
                pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        raw_types = chars.get("types")
        raw_subs = chars.get("subtypes")
        if raw_types:
            types.update(str(t).casefold() for t in raw_types if t)
        if raw_subs:
            subtypes.update(str(s).casefold() for s in raw_subs if s)
    tl = card_type_line(card, card_db, host=host)
    if tl:
        t_parts, s_parts, _ = type_parts(tl)
        if not types:
            types.update(str(t).casefold() for t in t_parts if t)
        if not subtypes:
            subtypes.update(str(s).casefold() for s in s_parts if s)
    return types, subtypes


def card_is_creature(card: Any, card_db: Any = None, *, host: Any = None) -> bool:
    types, _ = _card_types_and_subtypes(card, card_db, host=host)
    return "creature" in types


def card_is_artifact(card: Any, card_db: Any = None, *, host: Any = None) -> bool:
    types, _ = _card_types_and_subtypes(card, card_db, host=host)
    return "artifact" in types


def card_is_land(card: Any, card_db: Any = None, *, host: Any = None) -> bool:
    types, _ = _card_types_and_subtypes(card, card_db, host=host)
    return "land" in types


def card_is_equipment(card: Any, card_db: Any = None, *, host: Any = None) -> bool:
    types, subtypes = _card_types_and_subtypes(card, card_db, host=host)
    return "artifact" in types and "equipment" in subtypes


def card_is_aura(card: Any, card_db: Any = None, *, host: Any = None) -> bool:
    types, subtypes = _card_types_and_subtypes(card, card_db, host=host)
    return "enchantment" in types and "aura" in subtypes


def card_mana_value(card: Any, card_db: Any = None) -> int:
    """Return the integer mana value of a card (0 if none/land)."""
    if card is None:
        return 0
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping) and chars.get("mana_value") is not None:
        return int(chars["mana_value"])
    rec = _card_record(card_db, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            raw = getattr(rec, attr, None)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return int(raw)
    return 0


def _attached_to_matches(attachment: Any, target: Any) -> bool:
    att_to = getattr(attachment, "attached_to", None)
    if not att_to:
        return False
    att_str = str(att_to)
    return att_str == str(getattr(target, "ref", "")) or att_str == str(getattr(target, "object_id", ""))


def is_modified_creature(
    state: Any,
    card: Any,
    card_db: Any = None,
    *,
    controller: str | None = None,
) -> bool:
    """Return True iff ``card`` is a modified creature under CR 700.9.

    A creature is modified if it:
    1. has one or more counters on it (any counter kind), OR
    2. is equipped (has an Equipment attached to it), OR
    3. is enchanted by an Aura controlled by its controller.
    """
    if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return False
    if not card_is_creature(card, card_db):
        return False
    owner_controller = controller if controller is not None else getattr(card, "controller", None)
    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping) and any(int(v) > 0 for v in counters.values()):
        return True
    for other in state.cards.values():
        if other.object_id == card.object_id:
            continue
        if getattr(other, "zone", None) != "battlefield" or getattr(other, "phased_out", False):
            continue
        if not _attached_to_matches(other, card):
            continue
        if card_is_equipment(other, card_db):
            return True
        if card_is_aura(other, card_db) and getattr(other, "controller", None) == owner_controller:
            return True
    return False


def _combat_attacker_refs(state: Any) -> set[str]:
    combat = getattr(state, "combat", None)
    if combat is None:
        return set()
    refs: set[str] = set()
    attackers = getattr(combat, "attackers", None)
    if isinstance(attackers, Mapping):
        refs.update(str(k) for k in attackers.keys())
    elif attackers:
        refs.update(str(a) for a in attackers)
    return refs


def attack_target_for(state: Any, attacker_ref: str) -> str | None:
    """Return the defending player/planeswalker/battle ref that ``attacker_ref`` attacks."""
    combat = getattr(state, "combat", None)
    if combat is None:
        return None
    attackers = getattr(combat, "attackers", None)
    if isinstance(attackers, Mapping):
        target = attackers.get(attacker_ref)
        if target is not None:
            return str(target)
    attack_targets = getattr(combat, "attack_targets", None)
    if isinstance(attack_targets, Mapping):
        target = attack_targets.get(attacker_ref)
        if target is not None:
            return str(target)
    return None


def attacking_modified_creatures(
    state: Any,
    card_db: Any,
    *,
    controller: str,
) -> tuple[Any, ...]:
    """Return sorted tuple of attacking modified creature ``CardInstance``s controlled by ``controller``."""
    attacker_refs = _combat_attacker_refs(state)
    matches = [
        card
        for card in state.cards.values()
        if card.zone == "battlefield"
        and not card.phased_out
        and card.controller == controller
        and card.ref in attacker_refs
        and is_modified_creature(state, card, card_db, controller=controller)
    ]
    matches.sort(key=lambda c: c.ref)
    return tuple(matches)


def backup_grants_ability(source_ref: str, target_ref: str) -> bool:
    """CR 702.165a: Backup grants printed abilities only if target is another creature."""
    return bool(source_ref) and bool(target_ref) and str(source_ref) != str(target_ref)


def count_controlled_artifacts(state: Any, card_db: Any, controller: str, *, host: Any = None) -> int:
    """Return the number of non-phased-out battlefield artifacts controlled by ``controller``."""
    count = 0
    for card in state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != controller:
            continue
        if card_is_artifact(card, card_db, host=host):
            count += 1
    return count


def is_castable_free_by_rashmi(exiled_card: Any, card_db: Any, artifact_count: int) -> bool:
    """Return True iff ``exiled_card`` is a non-land spell with mana value < ``artifact_count``."""
    if card_is_land(exiled_card, card_db):
        return False
    return card_mana_value(exiled_card, card_db) < int(artifact_count)


def spells_cast_this_turn(state: Any, controller: str) -> int:
    """Count spells cast by ``controller`` during the current turn from ``state.events``."""
    current_turn = int(getattr(state, "turn_sequence", 0) or getattr(state, "turn", 0) or 0)
    count = 0
    for ev in getattr(state, "events", ()) or ():
        ev_turn = getattr(ev, "turn_sequence", None)
        if ev_turn is None:
            ev_turn = getattr(ev, "turn", None)
        if ev_turn is not None and int(ev_turn) != current_turn:
            continue
        kind = str(
            getattr(ev, "code", "")
            or getattr(ev, "kind", "")
            or getattr(ev, "event_type", "")
            or ""
        ).casefold()
        if kind not in {"spell.cast", "cast", "cast_spell"}:
            continue
        details = getattr(ev, "details", None) or getattr(ev, "payload", None) or {}
        ev_controller = ""
        if isinstance(details, Mapping):
            ev_controller = str(details.get("controller") or details.get("player") or "")
        if not ev_controller:
            ev_controller = str(getattr(ev, "actor", "") or "")
        if ev_controller == controller:
            count += 1
    return count


def is_first_spell_this_turn(state: Any, controller: str) -> bool:
    """Return True iff ``controller`` has cast at most 1 spell this turn (the triggering spell)."""
    return spells_cast_this_turn(state, controller) <= 1


def _extract_target_ref(item: Any, *, field_label: str) -> str:
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        raise ValueError(f"{field_label} requires a target")
    raw = targets[0]
    if isinstance(raw, Mapping):
        val = ""
        for key in ("id", "ref", "player"):
            cand = raw.get(key)
            if cand:
                val = str(cand).strip()
                break
    else:
        val = str(raw).strip()
    if not val:
        raise ValueError(f"{field_label} must be a non-empty string")
    return non_empty_str(val, field=field_label)


def _find_card_by_ref(state: Any, ref: str) -> Any | None:
    return lookup_card_by_ref(state, ref, guard_empty_ref=False, direct_lookup=True)


def _default_opponent_for(state: Any, controller: str) -> str | None:
    for seat in getattr(state, "turn_order", ()) or tuple(state.players.keys()):
        if seat != controller and seat in state.players and state.players[seat].in_game:
            return seat
    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MirrorStyleMasterBackupIntent:
    actor: str
    stack_ref: str
    target_ref: str
    source_ref: str = ""
    amount: int = 1
    reason: str = MIRROR_STYLE_MASTER_NAME


@dataclass(frozen=True, slots=True)
class MirrorStyleMasterAttackIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    source_ref: str | None = None
    reason: str = MIRROR_STYLE_MASTER_NAME


@dataclass(frozen=True, slots=True)
class RashmiAndRagavanTriggerIntent:
    actor: str
    stack_ref: str
    target_opponent: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = RASHMI_AND_RAGAVAN_NAME


@dataclass(frozen=True, slots=True)
class RashmiAndRagavanFreeCastIntent:
    actor: str
    stack_ref: str
    exiled_card_ref: str
    reason: str = RASHMI_AND_RAGAVAN_NAME


@dataclass(frozen=True, slots=True)
class RashmiAndRagavanGrantPermissionIntent:
    actor: str
    stack_ref: str
    exiled_card_ref: str
    reason: str = RASHMI_AND_RAGAVAN_NAME


@dataclass(frozen=True, slots=True)
class RashmiAndRagavanNoopIntent:
    actor: str
    stack_ref: str
    reason: str = RASHMI_AND_RAGAVAN_NAME


P2_B3_22_INTENT_TYPES = (
    MirrorStyleMasterBackupIntent,
    MirrorStyleMasterAttackIntent,
    RashmiAndRagavanTriggerIntent,
    RashmiAndRagavanFreeCastIntent,
    RashmiAndRagavanGrantPermissionIntent,
    RashmiAndRagavanNoopIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_22_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_22_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    if op == MIRROR_STYLE_MASTER_BACKUP_OP:
        target_ref = _extract_target_ref(item, field_label=f"{MIRROR_STYLE_MASTER_NAME} Backup target")
        src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
        src_ref = ""
        if src_oid and src_oid in host.state.cards:
            src_ref = str(host.state.cards[src_oid].ref)
        elif isinstance(getattr(item, "context", None), Mapping):
            src_ref = str(item.context.get("source_ref") or "")
        return MirrorStyleMasterBackupIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_ref=target_ref,
            source_ref=src_ref,
            amount=int(raw_effect.get("amount", 1)),
            reason=MIRROR_STYLE_MASTER_NAME,
        )
    if op == MIRROR_STYLE_MASTER_ATTACK_OP:
        src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
        src_lid = None
        src_ref = None
        if isinstance(getattr(item, "context", None), Mapping):
            src_lid = item.context.get("source_logical_object_id") or None
            src_ref = item.context.get("source_ref") or None
        if src_oid and src_oid in host.state.cards:
            src_card = host.state.cards[src_oid]
            src_lid = src_lid or str(getattr(src_card, "logical_object_id", "") or "") or None
            src_ref = src_ref or str(getattr(src_card, "ref", "") or "") or None
        return MirrorStyleMasterAttackIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            source_object_id=str(src_oid) if src_oid else None,
            source_logical_object_id=str(src_lid) if src_lid else None,
            source_ref=str(src_ref) if src_ref else None,
            reason=MIRROR_STYLE_MASTER_NAME,
        )
    if op == RASHMI_AND_RAGAVAN_OP:
        target_opponent = _extract_target_ref(item, field_label=f"{RASHMI_AND_RAGAVAN_NAME} target opponent")
        if target_opponent == str(item.controller):
            raise ValueError(f"{RASHMI_AND_RAGAVAN_NAME} target must be an opponent, got {target_opponent!r}")
        src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
        src_lid = None
        if isinstance(getattr(item, "context", None), Mapping):
            src_lid = item.context.get("source_logical_object_id") or None
        if src_oid and not src_lid and src_oid in host.state.cards:
            src_lid = str(getattr(host.state.cards[src_oid], "logical_object_id", "") or "") or None
        return RashmiAndRagavanTriggerIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_opponent=target_opponent,
            source_object_id=str(src_oid) if src_oid else None,
            source_logical_object_id=str(src_lid) if src_lid else None,
            reason=RASHMI_AND_RAGAVAN_NAME,
        )
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_mirror_style_master_backup_intent(
    sink: Any,
    intent: MirrorStyleMasterBackupIntent,
) -> dict[str, Any]:
    """Resolve Backup 1 for Mirror-Style Master (CR 702.165)."""
    target = _find_card_by_ref(sink.state, intent.target_ref)
    if target is None or target.zone != "battlefield" or target.phased_out:
        sink._log(
            intent.actor,
            "trigger.target_illegal",
            f"{MIRROR_STYLE_MASTER_NAME} Backup target {intent.target_ref} is no longer on the battlefield.",
            {"target": intent.target_ref, "source": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"counters_added": 0, "granted_ability": False, "skipped": "target_illegal"}

    if not card_is_creature(target, getattr(sink, "card_db", None)):
        sink._log(
            intent.actor,
            "trigger.target_illegal",
            f"{MIRROR_STYLE_MASTER_NAME} Backup target {intent.target_ref} is no longer a creature.",
            {"target": intent.target_ref, "source": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"counters_added": 0, "granted_ability": False, "skipped": "not_creature"}

    counters = dict(getattr(target, "counters", {}) or {})
    counters["+1/+1"] = int(counters.get("+1/+1", 0)) + int(intent.amount)
    target.counters = counters

    granted = False
    if backup_grants_ability(intent.source_ref, target.ref):
        granted = True
        ann = dict(getattr(target, "annotations", {}) or {})
        grants = list(ann.get("backup_granted_abilities") or [])
        current_turn = int(getattr(sink.state, "turn_sequence", 0) or getattr(sink.state, "turn", 0) or 0)
        grants.append({
            "template_id": MIRROR_STYLE_MASTER_ATTACK_TEMPLATE_ID,
            "op": MIRROR_STYLE_MASTER_ATTACK_OP,
            "source_ref": intent.source_ref,
            "turn": current_turn,
            "duration": "until_end_of_turn",
        })
        ann["backup_granted_abilities"] = grants
        target.annotations = ann

    sink._log(
        intent.actor,
        "effect.backup",
        (
            f"{MIRROR_STYLE_MASTER_NAME} put {intent.amount} +1/+1 counter(s) on {target.ref}"
            + (" and granted its attack ability until end of turn." if granted else ".")
        ),
        {
            "target": target.ref,
            "counter": "+1/+1",
            "amount": int(intent.amount),
            "granted_ability": granted,
            "granted_op": MIRROR_STYLE_MASTER_ATTACK_OP if granted else None,
            "source": intent.stack_ref,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[target.object_id],
        changed_players=[target.controller],
    )
    return {
        "counters_added": int(intent.amount),
        "target_ref": target.ref,
        "granted_ability": granted,
    }


def _schedule_end_of_combat_exile_direct(sink: Any, controller: str, cards: Sequence[Any], *, label: str) -> None:
    """Fallback delayed trigger scheduling when not executing inside a live stack item."""
    from ..created_token_cleanup import schedule_created_token_cleanup
    from ..created_token_cleanup_model import CreatedTokenCleanupSpec

    spec = CreatedTokenCleanupSpec("exile", "end_of_combat")
    schedule_created_token_cleanup(sink, controller, tuple(cards), spec, label=label)


def execute_mirror_style_master_attack_intent(
    sink: Any,
    intent: MirrorStyleMasterAttackIntent,
) -> dict[str, Any]:
    """Resolve Mirror-Style Master's attack trigger (CR 508.1, 508.4, 603.7, 700.9)."""
    from ..created_token_cleanup import CreatedTokenCleanupPlan
    from ..created_token_cleanup_model import CreatedTokenCleanupSpec
    from ..semantic_runtime.context import semantic_source_context
    from ..token_creation import create_tokens

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None or not actor_player.in_game:
        return {"created": (), "modified_attackers": (), "skipped": "actor_not_in_game"}

    card_db = getattr(sink, "card_db", None)
    modified = attacking_modified_creatures(sink.state, card_db, controller=intent.actor)
    if not modified:
        sink._log(
            intent.actor,
            "trigger.noop",
            f"{MIRROR_STYLE_MASTER_NAME}: no attacking modified creatures controlled by {intent.actor}.",
            {"controller": intent.actor, "source": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"created": (), "modified_attackers": ()}

    stack_item = next((i for i in getattr(sink.state, "stack", ()) if i.ref == intent.stack_ref), None)
    cleanup_plan: CreatedTokenCleanupPlan | None = None
    if stack_item is not None and stack_item.controller == intent.actor:
        cleanup_plan = CreatedTokenCleanupPlan(
            spec=CreatedTokenCleanupSpec("exile", "end_of_combat"),
            source=semantic_source_context(stack_item, sink.state.cards),
        )

    created_refs: list[str] = []
    created_cards: list[Any] = []
    for creature in modified:
        defender = attack_target_for(sink.state, creature.ref)
        if defender is None:
            defender = _default_opponent_for(sink.state, intent.actor)
        token_name = str(
            getattr(creature, "printed_name", None)
            or getattr(creature, "name", None)
            or "Copy"
        )
        refs = create_tokens(
            sink,
            intent.actor,
            name=token_name,
            quantity=1,
            tapped=True,
            attacking=defender,
            copy_of=creature.ref,
            reason=intent.reason,
            token_cleanup=cleanup_plan,
        )
        created_refs.extend(refs)
        for ref in refs:
            tok = _find_card_by_ref(sink.state, ref)
            if tok is not None:
                created_cards.append(tok)

    if cleanup_plan is None and created_cards:
        _schedule_end_of_combat_exile_direct(
            sink,
            intent.actor,
            created_cards,
            label=f"{MIRROR_STYLE_MASTER_NAME}: exile tokens at end of combat",
        )

    sink._log(
        intent.actor,
        "effect.create_token_copies",
        f"{MIRROR_STYLE_MASTER_NAME} created {len(created_refs)} tapped and attacking token cop(ies).",
        {
            "controller": intent.actor,
            "modified_attackers": [c.ref for c in modified],
            "created": created_refs,
            "exile_at": "end_of_combat",
            "source": intent.stack_ref,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[c.object_id for c in created_cards],
        changed_players=[intent.actor],
    )
    return {
        "created": tuple(created_refs),
        "modified_attackers": tuple(c.ref for c in modified),
        "exile_at": "end_of_combat",
    }


def execute_rashmi_and_ragavan_trigger_intent(
    sink: Any,
    intent: RashmiAndRagavanTriggerIntent,
) -> dict[str, Any]:
    """Resolve Rashmi and Ragavan's trigger up to the cast-or-grant decision."""
    from ..fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
    from ..impulse_access import grant_temporary_cast_permission
    from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant
    from ..token_creation import create_tokens
    from ..zone_transitions import ZoneTransitionOwner

    actor_player = sink.state.players.get(intent.actor)
    opp_player = sink.state.players.get(intent.target_opponent)
    if actor_player is None or not actor_player.in_game:
        return {"exiled": None, "treasure": (), "skipped": "actor_not_in_game"}
    if opp_player is None or not opp_player.in_game or intent.target_opponent == intent.actor:
        return {"exiled": None, "treasure": (), "skipped": "target_illegal"}

    # Step 1: Exile the top card of target opponent's library (if non-empty).
    library = list(opp_player.zones.get("library", ()))
    exiled_card: Any | None = None
    if library:
        top_oid = library[0]
        top_card = sink.state.cards.get(top_oid)
        if top_card is not None:
            ZoneTransitionOwner(sink).move_card(
                top_card.object_id,
                "exile",
                exiling_controller=intent.actor,
                reason=intent.reason,
            )
            exiled_card = sink.state.cards.get(top_card.object_id)

    # Step 2: Create a Treasure token BEFORE counting artifacts!
    treasure_refs = create_tokens(
        sink,
        intent.actor,
        name="Treasure Token",
        quantity=1,
        tapped=False,
        characteristics=dict(TREASURE_TOKEN_CHARACTERISTICS),
        reason=intent.reason,
    )

    if exiled_card is None:
        return {
            "exiled": None,
            "treasure": tuple(treasure_refs),
            "artifact_count": count_controlled_artifacts(sink.state, getattr(sink, "card_db", None), intent.actor, host=sink),
            "free_cast_eligible": False,
            "permission_granted": False,
        }

    card_db = getattr(sink, "card_db", None)
    artifact_count = count_controlled_artifacts(sink.state, card_db, intent.actor, host=sink)
    if card_is_land(exiled_card, card_db):
        sink._log(
            intent.actor,
            "effect.exile_land_unplayable",
            f"{RASHMI_AND_RAGAVAN_NAME}: exiled card {exiled_card.ref} is a land and cannot be cast.",
            {"exiled": exiled_card.ref, "artifacts": artifact_count, "source": intent.stack_ref},
            importance=1,
            changed_objects=[exiled_card.object_id],
            changed_players=[intent.actor, intent.target_opponent],
        )
        return {
            "exiled": exiled_card.ref,
            "treasure": tuple(treasure_refs),
            "artifact_count": artifact_count,
            "free_cast_eligible": False,
            "permission_granted": False,
        }

    free_eligible = is_castable_free_by_rashmi(exiled_card, card_db, artifact_count)
    if not free_eligible:
        # Cannot cast without paying mana cost; grant cast-from-exile this turn.
        grant_temporary_cast_permission(
            sink,
            card=exiled_card,
            reason=intent.reason,
            grant=TemporaryCastPermissionGrant(
                intent.actor,
                ImpulseAccessDuration.END_OF_TURN,
                None,
                False,
                intent.stack_ref,
            ),
        )
        return {
            "exiled": exiled_card.ref,
            "treasure": tuple(treasure_refs),
            "artifact_count": artifact_count,
            "free_cast_eligible": False,
            "permission_granted": True,
        }

    return {
        "exiled": exiled_card.ref,
        "treasure": tuple(treasure_refs),
        "artifact_count": artifact_count,
        "free_cast_eligible": True,
        "permission_granted": False,
    }


def execute_rashmi_and_ragavan_free_cast_intent(
    sink: Any,
    intent: RashmiAndRagavanFreeCastIntent,
) -> dict[str, Any]:
    """Cast the exiled card without paying its mana cost (CR 608.2g)."""
    from ..impulse_access import grant_temporary_cast_permission
    from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant

    card = _find_card_by_ref(sink.state, intent.exiled_card_ref)
    if card is None or card.zone != "exile":
        return {"cast": False, "skipped": "card_not_in_exile"}
    card_db = getattr(sink, "card_db", None)
    artifact_count = count_controlled_artifacts(sink.state, card_db, intent.actor, host=sink)
    if not is_castable_free_by_rashmi(card, card_db, artifact_count):
        return {"cast": False, "skipped": "not_eligible_free_cast"}

    grant_temporary_cast_permission(
        sink,
        card=card,
        reason=intent.reason,
        grant=TemporaryCastPermissionGrant(
            intent.actor,
            ImpulseAccessDuration.END_OF_TURN,
            None,
            True,
            intent.stack_ref,
        ),
        exclusive_free_cast=True,
    )
    sink._log(
        intent.actor,
        "effect.cast_without_paying",
        f"{RASHMI_AND_RAGAVAN_NAME}: {intent.actor} may cast {card.ref} without paying its mana cost.",
        {
            "player": intent.actor,
            "card": card.ref,
            "without_paying_mana_cost": True,
            "source": intent.stack_ref,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[card.object_id],
        changed_players=[intent.actor],
    )
    return {"cast": True, "card_ref": card.ref, "without_paying_mana_cost": True}


def execute_rashmi_and_ragavan_grant_permission_intent(
    sink: Any,
    intent: RashmiAndRagavanGrantPermissionIntent,
) -> dict[str, Any]:
    """Grant cast-from-exile permission for the rest of this turn (paying mana cost)."""
    from ..impulse_access import grant_temporary_cast_permission
    from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant

    card = _find_card_by_ref(sink.state, intent.exiled_card_ref)
    if card is None or card.zone != "exile":
        return {"permission_granted": False, "skipped": "card_not_in_exile"}
    if card_is_land(card, getattr(sink, "card_db", None)):
        return {"permission_granted": False, "skipped": "land_cannot_be_cast"}

    grant_temporary_cast_permission(
        sink,
        card=card,
        reason=intent.reason,
        grant=TemporaryCastPermissionGrant(
            intent.actor,
            ImpulseAccessDuration.END_OF_TURN,
            None,
            False,
            intent.stack_ref,
        ),
    )
    sink._log(
        intent.actor,
        "effect.impulse_access_granted",
        f"{RASHMI_AND_RAGAVAN_NAME}: {intent.actor} may cast {card.ref} this turn.",
        {
            "player": intent.actor,
            "card": card.ref,
            "duration": "end_of_turn",
            "without_paying_mana_cost": False,
            "source": intent.stack_ref,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[card.object_id],
        changed_players=[intent.actor],
    )
    return {"permission_granted": True, "card_ref": card.ref, "without_paying_mana_cost": False}


def execute_p2_b3_22_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, MirrorStyleMasterBackupIntent):
        return execute_mirror_style_master_backup_intent(sink, intent)
    if isinstance(intent, MirrorStyleMasterAttackIntent):
        return execute_mirror_style_master_attack_intent(sink, intent)
    if isinstance(intent, RashmiAndRagavanTriggerIntent):
        return execute_rashmi_and_ragavan_trigger_intent(sink, intent)
    if isinstance(intent, RashmiAndRagavanFreeCastIntent):
        return execute_rashmi_and_ragavan_free_cast_intent(sink, intent)
    if isinstance(intent, RashmiAndRagavanGrantPermissionIntent):
        return execute_rashmi_and_ragavan_grant_permission_intent(sink, intent)
    if isinstance(intent, RashmiAndRagavanNoopIntent):
        return {"noop": True}
    raise TypeError(f"Unsupported p2-b3-22 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Queue helpers (clean entry points for engine/test integration)
# ---------------------------------------------------------------------------


def queue_mirror_style_master_backup_trigger(
    engine: Any,
    source_card: Any,
    *,
    target_ref: str,
) -> StackItem:
    """Queue Mirror-Style Master's Backup 1 ETB trigger onto ``engine.state.stack``."""
    stack_ref = engine._next_ref("stack")
    item = StackItem(
        ref=stack_ref,
        stack_id=stack_ref,
        label=f"{MIRROR_STYLE_MASTER_NAME} — Backup 1",
        kind="triggered_ability",
        controller=source_card.controller,
        source_object_id=source_card.object_id,
        targets=(target_ref,),
        context={
            "event": "permanent.enter",
            "source_ref": source_card.ref,
            "source_logical_object_id": source_card.logical_object_id,
            "effects": [
                {
                    "op": MIRROR_STYLE_MASTER_BACKUP_OP,
                    "p2_b3_22_version": 1,
                    "amount": 1,
                    "controller": source_card.controller,
                }
            ],
        },
    )
    engine.state.stack.append(item)
    return item


def queue_mirror_style_master_attack_trigger(
    engine: Any,
    source_card: Any,
) -> StackItem:
    """Queue Mirror-Style Master's attack trigger onto ``engine.state.stack``."""
    stack_ref = engine._next_ref("stack")
    item = StackItem(
        ref=stack_ref,
        stack_id=stack_ref,
        label=f"{MIRROR_STYLE_MASTER_NAME} — Attack copy modified",
        kind="triggered_ability",
        controller=source_card.controller,
        source_object_id=source_card.object_id,
        context={
            "event": "creature.attacks",
            "source_ref": source_card.ref,
            "source_logical_object_id": source_card.logical_object_id,
            "effects": [
                {
                    "op": MIRROR_STYLE_MASTER_ATTACK_OP,
                    "p2_b3_22_version": 1,
                    "controller": source_card.controller,
                }
            ],
        },
    )
    engine.state.stack.append(item)
    return item


def queue_rashmi_and_ragavan_spell_cast_trigger(
    engine: Any,
    source_card: Any,
    *,
    target_opponent: str,
    spell_ref: str | None = None,
    force_first_spell: bool | None = None,
) -> StackItem | None:
    """Queue Rashmi and Ragavan's trigger if it's the controller's first spell this turn."""
    first = (
        bool(force_first_spell)
        if force_first_spell is not None
        else is_first_spell_this_turn(engine.state, source_card.controller)
    )
    if not first:
        return None
    if target_opponent == source_card.controller:
        raise ValueError(f"{RASHMI_AND_RAGAVAN_NAME} target must be an opponent")
    stack_ref = engine._next_ref("stack")
    item = StackItem(
        ref=stack_ref,
        stack_id=stack_ref,
        label=f"{RASHMI_AND_RAGAVAN_NAME} — First spell cast",
        kind="triggered_ability",
        controller=source_card.controller,
        source_object_id=source_card.object_id,
        targets=(target_opponent,),
        context={
            "event": "spell.cast",
            "spell_ref": spell_ref,
            "source_ref": source_card.ref,
            "source_logical_object_id": source_card.logical_object_id,
            "effects": [
                {
                    "op": RASHMI_AND_RAGAVAN_OP,
                    "p2_b3_22_version": 1,
                    "controller": source_card.controller,
                }
            ],
        },
    )
    engine.state.stack.append(item)
    return item


# Binding is performed via bind_p2_b3_22_effect + execute_p2_b3_22_intent.
P2_B3_22_HANDLERS: tuple[Any, ...] = ()
