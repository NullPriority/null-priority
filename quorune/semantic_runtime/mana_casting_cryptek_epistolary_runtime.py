"""Stage B runtime handlers, binders, and intents for P2 Batch ``p2-b3-33`` (``p2-sb-93``).

Covers 2 single-card bundles:
1. Cryptek (``27a4b633-5a62-4d8c-8cc6-44959c311de9``, ``{3}{B}`` Artifact Creature — Necron Wizard)
   - ``{1}{B}, {T}: Choose another target artifact creature you control. When that
     creature dies this turn, return it to the battlefield tapped under your control.``
   - CR 602 (activated ability), CR 603.7 (delayed triggered ability), CR 700.4 (dies).
2. Epistolary Librarian (``cb4f65b0-2841-42bf-8e18-d04a3b9f1a76``, ``{2}{W}{U}`` Creature — Astartes Wizard)
   - ``Veil of Time — Whenever this creature attacks, you may cast a spell with mana
     value X or less from your hand without paying its mana cost, where X is the
     number of attacking creatures.``
   - CR 603.2 (attacks trigger), CR 118.9 (without paying mana cost), CR 608.2g.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..entity_models import DelayedTrigger, Event
from ..rules.p2_common import mana_value_from_cost
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

CRYPTEK_NAME = "Cryptek"
CRYPTEK_ORACLE_ID = "27a4b633-5a62-4d8c-8cc6-44959c311de9"
CRYPTEK_ACTIVATE_OP = "p2_b3_33_cryptek_activate"
CRYPTEK_DELAYED_RETURN_OP = "p2_b3_33_cryptek_delayed_return"
CRYPTEK_TEMPLATE_ID = "p2-b3-33-cryptek-activate-v1"
CRYPTEK_DELAYED_EVENT_KIND = "creature.dies"
CRYPTEK_CAPABILITY = "activated.cryptek.delayed_return_artifact_creature"
CRYPTEK_DEPS: tuple[str, ...] = (
    "target.revalidate_resolution",
    "trigger.delayed.dies_this_turn",
)
CRYPTEK_TARGET_HANDLER_ID = "choice.p2-b3-33.cryptek-target.v1"

EPISTOLARY_LIBRARIAN_NAME = "Epistolary Librarian"
EPISTOLARY_LIBRARIAN_ORACLE_ID = "cb4f65b0-2841-42bf-8e18-d04a3b9f1a76"
EPISTOLARY_LIBRARIAN_ATTACK_OP = "p2_b3_33_epistolary_librarian_attack"
EPISTOLARY_LIBRARIAN_TEMPLATE_ID = "p2-b3-33-epistolary-librarian-attack-v1"
EPISTOLARY_LIBRARIAN_CAPABILITY = "trigger.epistolary_librarian.attack_free_cast_from_hand"
EPISTOLARY_LIBRARIAN_DEPS: tuple[str, ...] = (
    "casting.resolution.fixed_bounded_hand",
    "trigger.placement.apnap",
)
EPISTOLARY_LIBRARIAN_CHOICE_HANDLER_ID = "choice.p2-b3-33.epistolary-librarian-cast.v1"

P2_B3_33_OPS: frozenset[str] = frozenset({
    CRYPTEK_ACTIVATE_OP,
    CRYPTEK_DELAYED_RETURN_OP,
    EPISTOLARY_LIBRARIAN_ATTACK_OP,
})

P2_B3_33_CAPABILITIES: tuple[str, ...] = (
    CRYPTEK_CAPABILITY,
    EPISTOLARY_LIBRARIAN_CAPABILITY,
)

P2_B3_33_ORACLE_IDS: dict[str, str] = {
    CRYPTEK_NAME: CRYPTEK_ORACLE_ID,
    EPISTOLARY_LIBRARIAN_NAME: EPISTOLARY_LIBRARIAN_ORACLE_ID,
}

_REMINDER_RE = re.compile(r"\([^)]*\)")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _strip_reminder_text(text: str) -> str:
    return _REMINDER_RE.sub("", text or "").strip()


def _emit_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] = (),
    changed_players: list[str] | tuple[str, ...] = (),
    visibility: str = "public",
) -> Event:
    state = sink.state
    state.event_sequence = int(getattr(state, "event_sequence", 0)) + 1
    event = Event(
        event_id=state.event_sequence,
        revision=int(getattr(state, "revision", 0)),
        turn_sequence=int(getattr(state, "turn_sequence", 0)),
        active_player=getattr(state, "active_player", None),
        phase=str(getattr(state, "phase", "")),
        step=str(getattr(state, "step", "")),
        actor=actor,
        code=code,
        summary=summary,
        details=dict(details),
        changed_objects=list(changed_objects),
        changed_players=list(changed_players),
        visibility=visibility,
    )
    if hasattr(state, "events") and isinstance(state.events, list):
        state.events.append(event)
    return event


def _find_card_by_object_id(state: Any, object_id: str | None) -> Any | None:
    if not object_id:
        return None
    card = state.cards.get(object_id)
    if card is not None:
        return card
    for c in state.cards.values():
        if getattr(c, "object_id", None) == object_id:
            return c
    return None


def _find_card_by_ref(state: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    card = state.cards.get(ref)
    if card is not None and getattr(card, "ref", None) == ref:
        return card
    for c in state.cards.values():
        if getattr(c, "ref", None) == ref:
            return c
    return None


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    annotations = getattr(card, "annotations", None) or {}
    type_line = str(annotations.get("type_line") or "")
    if not type_line and hasattr(host, "card_db") and host.card_db is not None:
        record = None
        if hasattr(host.card_db, "lookup_oracle_id") and getattr(card, "oracle_id", None):
            try:
                record = host.card_db.lookup_oracle_id(card.oracle_id)
            except Exception:
                record = None
        if record is None and hasattr(host.card_db, "lookup") and getattr(card, "printed_name", None):
            try:
                record = host.card_db.lookup(card.printed_name)
            except Exception:
                record = None
        if record is not None:
            type_line = str(getattr(record, "type_line", "") or "")
    types, subtypes, supertypes = type_parts(type_line)
    return (
        {str(t).lower() for t in types},
        {str(s).lower() for s in subtypes},
        {str(s).lower() for s in supertypes},
    )


def _is_on_battlefield(state: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    controller = getattr(card, "controller", None)
    if not controller or controller not in state.players:
        return False
    bf = state.players[controller].zones.get("battlefield", ())
    return card.object_id in bf or card.ref in bf


def card_mana_value(host: Any, card: Any) -> int:
    annotations = getattr(card, "annotations", None) or {}
    if "mana_value" in annotations and annotations["mana_value"] is not None:
        try:
            return int(annotations["mana_value"])
        except (TypeError, ValueError):
            pass
    mana_cost = str(annotations.get("mana_cost") or "")
    if mana_cost:
        return int(mana_value_from_cost(mana_cost))
    if hasattr(host, "card_db") and host.card_db is not None:
        record = None
        if hasattr(host.card_db, "lookup_oracle_id") and getattr(card, "oracle_id", None):
            try:
                record = host.card_db.lookup_oracle_id(card.oracle_id)
            except Exception:
                record = None
        if record is None and hasattr(host.card_db, "lookup") and getattr(card, "printed_name", None):
            try:
                record = host.card_db.lookup(card.printed_name)
            except Exception:
                record = None
        if record is not None:
            mv = getattr(record, "mana_value", None)
            if mv is not None:
                try:
                    return int(mv)
                except (TypeError, ValueError):
                    pass
            mc = str(getattr(record, "mana_cost", "") or "")
            if mc:
                return int(mana_value_from_cost(mc))
    return 0


# ---------------------------------------------------------------------------
# Cryptek helpers
# ---------------------------------------------------------------------------

def is_other_controlled_artifact_creature(
    host: Any,
    controller: str,
    card: Any,
    *,
    source_object_id: str | None = None,
    source_ref: str | None = None,
) -> bool:
    state = host.state
    if card is None or not _is_on_battlefield(state, card):
        return False
    if str(getattr(card, "controller", "")) != controller:
        return False
    if source_object_id and card.object_id == source_object_id:
        return False
    if source_ref and card.ref == source_ref:
        return False
    types, _subtypes, _supertypes = _card_type_parts(host, card)
    return "artifact" in types and "creature" in types


def eligible_cryptek_targets(
    host: Any,
    controller: str,
    *,
    source_object_id: str | None = None,
    source_ref: str | None = None,
) -> tuple[Any, ...]:
    state = host.state
    player = state.players.get(controller)
    if player is None:
        return ()
    result: list[Any] = []
    seen: set[str] = set()
    for oid in player.zones.get("battlefield", ()):
        card = state.cards.get(oid)
        if card is None or card.object_id in seen:
            continue
        if is_other_controlled_artifact_creature(
            host,
            controller,
            card,
            source_object_id=source_object_id,
            source_ref=source_ref,
        ):
            seen.add(card.object_id)
            result.append(card)
    return tuple(result)


def collect_cryptek_delayed_triggers(host: Any, dying_card: Any) -> list[DelayedTrigger]:
    """Return active, unexpired Cryptek delayed triggers matching ``dying_card``.

    Consumes (sets ``active = False``) any matching once-only delayed triggers so
    they cannot trigger more than once.
    """
    state = host.state
    delayed = getattr(state, "delayed_triggers", None)
    if not delayed or dying_card is None:
        return []
    current_turn = int(getattr(state, "turn_sequence", 0))
    dying_oid = getattr(dying_card, "object_id", None)
    dying_logical = getattr(dying_card, "logical_object_id", None)
    matched: list[DelayedTrigger] = []
    for dt in delayed:
        if not getattr(dt, "active", False):
            continue
        if getattr(dt, "event_kind", None) != CRYPTEK_DELAYED_EVENT_KIND:
            continue
        template = getattr(dt, "stack_template", None) or {}
        if template.get("op") != CRYPTEK_DELAYED_RETURN_OP:
            continue
        expires = getattr(dt, "expires_turn_sequence", None)
        if expires is not None and int(expires) < current_turn:
            dt.active = False
            continue
        cond = getattr(dt, "condition", None) or {}
        cond_oid = cond.get("card_object_id")
        cond_logical = cond.get("logical_object_id")
        oid_match = bool(cond_oid and dying_oid and cond_oid == dying_oid)
        logical_match = bool(cond_logical and dying_logical and cond_logical == dying_logical)
        if not (oid_match or logical_match):
            continue
        if getattr(dt, "once", True):
            dt.active = False
        matched.append(dt)
    return matched


def _next_timestamp(sink: Any) -> int:
    state = sink.state
    ts = int(getattr(state, "timestamp_sequence", 0)) + 1
    state.timestamp_sequence = ts
    return ts


# ---------------------------------------------------------------------------
# Epistolary Librarian helpers
# ---------------------------------------------------------------------------

def count_attacking_creatures(host: Any) -> int:
    state = host.state
    combat = getattr(state, "combat", None)
    if combat is None:
        return 0
    attackers = getattr(combat, "attackers", None) or ()
    seen: set[str] = set()
    for entry in attackers:
        if isinstance(entry, str):
            card = _find_card_by_object_id(state, entry) or _find_card_by_ref(state, entry)
        else:
            card = entry
        if card is None or not _is_on_battlefield(state, card):
            continue
        if card.object_id in seen:
            continue
        types, _subtypes, _supertypes = _card_type_parts(host, card)
        if "creature" in types or not types:
            seen.add(card.object_id)
    return len(seen)


def eligible_epistolary_librarian_spells(
    host: Any,
    controller: str,
    max_mana_value: int,
) -> tuple[Any, ...]:
    state = host.state
    player = state.players.get(controller)
    if player is None:
        return ()
    result: list[Any] = []
    seen: set[str] = set()
    for oid in player.zones.get("hand", ()):
        card = state.cards.get(oid)
        if card is None or card.object_id in seen:
            continue
        types, _subtypes, _supertypes = _card_type_parts(host, card)
        if "land" in types:
            continue
        mv = card_mana_value(host, card)
        if mv <= max_mana_value:
            seen.add(card.object_id)
            result.append(card)
    return tuple(result)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CryptekRegisterDelayedReturnIntent:
    actor: str
    stack_ref: str
    target_object_id: str
    target_ref: str
    target_logical_object_id: str | None = None
    target_name: str = ""
    source_object_id: str | None = None
    source_ref: str | None = None


@dataclass(frozen=True, slots=True)
class CryptekDelayedReturnIntent:
    actor: str
    stack_ref: str
    target_object_id: str
    target_ref: str
    target_logical_object_id: str | None = None
    source_object_id: str | None = None
    source_ref: str | None = None
    trigger_id: str | None = None


@dataclass(frozen=True, slots=True)
class EpistolaryLibrarianFreeCastIntent:
    actor: str
    stack_ref: str
    card_ref: str | None = None
    expected_logical_object_id: str | None = None
    attacking_count: int = 0
    source_object_id: str | None = None
    source_ref: str | None = None


P2_B3_33_INTENT_TYPES: tuple[type, ...] = (
    CryptekRegisterDelayedReturnIntent,
    CryptekDelayedReturnIntent,
    EpistolaryLibrarianFreeCastIntent,
)


# ---------------------------------------------------------------------------
# Effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_33_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_33_OPS:
        return None

    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")

    ctx = getattr(item, "context", None)
    ctx_map = ctx if isinstance(ctx, Mapping) else {}
    stack_ref = str(getattr(item, "ref", "") or "")
    source_object_id = raw_effect.get("source_object_id") or ctx_map.get("source_object_id")
    source_ref = raw_effect.get("source_ref") or ctx_map.get("source_ref") or getattr(item, "source_ref", None)

    if op == CRYPTEK_ACTIVATE_OP:
        target_object_id = raw_effect.get("target_object_id") or ctx_map.get("target_object_id")
        target_ref = raw_effect.get("target_ref") or ctx_map.get("target_ref")
        candidates = eligible_cryptek_targets(
            host,
            controller,
            source_object_id=source_object_id,
            source_ref=source_ref,
        )
        return {
            "op": CRYPTEK_ACTIVATE_OP,
            "p2_b3_33_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": stack_ref,
            "source_object_id": source_object_id,
            "source_ref": source_ref,
            "target_object_id": target_object_id,
            "target_ref": target_ref,
            "eligible_refs": tuple(c.ref for c in candidates),
            "eligible_object_ids": tuple(c.object_id for c in candidates),
        }

    if op == CRYPTEK_DELAYED_RETURN_OP:
        return {
            "op": CRYPTEK_DELAYED_RETURN_OP,
            "p2_b3_33_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": stack_ref,
            "source_object_id": source_object_id,
            "source_ref": source_ref,
            "target_object_id": raw_effect.get("target_object_id") or ctx_map.get("target_object_id"),
            "target_ref": raw_effect.get("target_ref") or ctx_map.get("target_ref"),
            "target_logical_object_id": (
                raw_effect.get("target_logical_object_id") or ctx_map.get("target_logical_object_id")
            ),
            "trigger_id": raw_effect.get("trigger_id") or ctx_map.get("trigger_id"),
        }

    if op == EPISTOLARY_LIBRARIAN_ATTACK_OP:
        attacking_count = count_attacking_creatures(host)
        candidates = eligible_epistolary_librarian_spells(host, controller, attacking_count)
        return {
            "op": EPISTOLARY_LIBRARIAN_ATTACK_OP,
            "p2_b3_33_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": stack_ref,
            "source_object_id": source_object_id,
            "source_ref": source_ref,
            "attacking_count": attacking_count,
            "eligible_refs": tuple(c.ref for c in candidates),
            "eligible_logical_ids": tuple(str(getattr(c, "logical_object_id", "") or "") for c in candidates),
            "eligible_names": tuple(str(getattr(c, "printed_name", "") or "") for c in candidates),
        }

    return None


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_cryptek_register_delayed_return_intent(
    sink: Any,
    intent: CryptekRegisterDelayedReturnIntent,
) -> tuple[str, dict[str, Any]]:
    from ..trigger_processing import schedule_delayed_trigger

    state = sink.state
    target = _find_card_by_object_id(state, intent.target_object_id) or _find_card_by_ref(state, intent.target_ref)
    if target is None or not is_other_controlled_artifact_creature(
        sink,
        intent.actor,
        target,
        source_object_id=intent.source_object_id,
        source_ref=intent.source_ref,
    ):
        return intent.actor, {"registered": False, "reason": "target_invalid"}

    logical_id = intent.target_logical_object_id or getattr(target, "logical_object_id", None)
    turn_seq = int(getattr(state, "turn_sequence", 0))
    label = f"{CRYPTEK_NAME}: return {target.printed_name} tapped if it dies this turn"
    condition: dict[str, Any] = {
        "card_object_id": target.object_id,
    }
    if logical_id:
        condition["logical_object_id"] = str(logical_id)
    stack_template: dict[str, Any] = {
        "op": CRYPTEK_DELAYED_RETURN_OP,
        "p2_b3_33_version": 1,
        "controller": intent.actor,
        "player": intent.actor,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "target_object_id": target.object_id,
        "target_ref": target.ref,
        "target_logical_object_id": str(logical_id) if logical_id else None,
        "label": label,
    }

    delayed = schedule_delayed_trigger(
        sink,
        controller=intent.actor,
        label=label,
        event_kind=CRYPTEK_DELAYED_EVENT_KIND,
        condition=condition,
        stack_template=stack_template,
        source_object_id=intent.source_object_id,
        referred_object_ids=(target.object_id,),
        once=True,
        expires_turn_sequence=turn_seq,
    )

    _emit_event(
        sink,
        intent.actor,
        "delayed_trigger.registered",
        f"{CRYPTEK_NAME} watches {target.printed_name} until end of turn.",
        {
            "source": CRYPTEK_NAME,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "target_object_id": target.object_id,
            "target_ref": target.ref,
            "target_name": target.printed_name,
            "trigger_id": delayed.trigger_id,
            "expires_turn_sequence": turn_seq,
        },
        changed_objects=(target.object_id,),
    )
    return intent.actor, {
        "registered": True,
        "trigger_id": delayed.trigger_id,
        "target_object_id": target.object_id,
        "target_ref": target.ref,
        "expires_turn_sequence": turn_seq,
    }


def execute_cryptek_delayed_return_intent(
    sink: Any,
    intent: CryptekDelayedReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    target = _find_card_by_object_id(state, intent.target_object_id) or _find_card_by_ref(state, intent.target_ref)
    if target is None:
        return intent.actor, {"returned": False, "reason": "target_missing"}
    if getattr(target, "zone", None) != "graveyard":
        return intent.actor, {"returned": False, "reason": "target_not_in_graveyard"}
    if (
        intent.target_logical_object_id
        and getattr(target, "logical_object_id", None)
        and target.logical_object_id != intent.target_logical_object_id
    ):
        return intent.actor, {"returned": False, "reason": "target_identity_changed"}

    owner = str(getattr(target, "owner", intent.actor))
    if owner in state.players:
        gy = state.players[owner].zones.get("graveyard")
        if isinstance(gy, list):
            if target.object_id in gy:
                gy.remove(target.object_id)
            elif target.ref in gy:
                gy.remove(target.ref)

    controller = intent.actor
    target.zone = "battlefield"
    target.controller = controller
    target.tapped = True
    target.zone_timestamp = _next_timestamp(sink)
    target.entered_battlefield_turn_sequence = int(getattr(state, "turn_sequence", 0))
    if controller in state.players:
        bf = state.players[controller].zones["battlefield"]
        if target.object_id not in bf:
            bf.append(target.object_id)

    _emit_event(
        sink,
        controller,
        "zone.change",
        f"{CRYPTEK_NAME} returned {target.printed_name} to the battlefield tapped under {controller}'s control.",
        {
            "source": CRYPTEK_NAME,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "trigger_id": intent.trigger_id,
            "card_object_id": target.object_id,
            "card_ref": target.ref,
            "card_name": target.printed_name,
            "from_zone": "graveyard",
            "to_zone": "battlefield",
            "controller": controller,
            "tapped": True,
        },
        changed_objects=(target.object_id,),
        changed_players=(controller,),
    )
    return controller, {
        "returned": True,
        "target_object_id": target.object_id,
        "target_ref": target.ref,
        "controller": controller,
        "tapped": True,
    }


def execute_epistolary_librarian_free_cast_intent(
    sink: Any,
    intent: EpistolaryLibrarianFreeCastIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if actor not in sink.state.players:
        return actor, {"cast": False, "reason": "controller_inactive"}

    if not intent.card_ref:
        _emit_event(
            sink,
            actor,
            "spell.free_cast_declined",
            f"{actor} declined to cast a spell with {EPISTOLARY_LIBRARIAN_NAME}.",
            {
                "source": EPISTOLARY_LIBRARIAN_NAME,
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "stack_ref": intent.stack_ref,
                "attacking_count": intent.attacking_count,
            },
            changed_players=(actor,),
        )
        return actor, {"cast": False, "reason": "declined", "attacking_count": intent.attacking_count}

    card = _find_card_by_ref(sink.state, intent.card_ref)
    if card is None or getattr(card, "zone", None) != "hand":
        return actor, {"cast": False, "reason": "card_not_in_hand"}
    max_mv = count_attacking_creatures(sink) or intent.attacking_count
    if card_mana_value(sink, card) > max_mv:
        return actor, {"cast": False, "reason": "mana_value_exceeds_x", "max_mana_value": max_mv}

    from .damage_removal_01_runtime import _commit_selected_free_cast

    result = _commit_selected_free_cast(
        sink,
        actor=actor,
        stack_ref=intent.stack_ref,
        card_ref=intent.card_ref,
        expected_logical_object_id=str(
            intent.expected_logical_object_id or getattr(card, "logical_object_id", "") or ""
        ),
        origin="hand",
        id_prefix="epistolary-librarian-free",
        payment_tag="epistolary-librarian",
    )
    if result.get("cast"):
        _emit_event(
            sink,
            actor,
            "spell.free_cast",
            f"{actor} casts {result.get('name', intent.card_ref)} without paying its mana cost via {EPISTOLARY_LIBRARIAN_NAME}.",
            {
                "source": EPISTOLARY_LIBRARIAN_NAME,
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "stack_ref": intent.stack_ref,
                "card_ref": intent.card_ref,
                "card_name": str(result.get("name") or ""),
                "attacking_count": max_mv,
            },
            changed_objects=(intent.card_ref,),
            changed_players=(actor,),
        )
    return actor, {**result, "attacking_count": max_mv}


def execute_p2_b3_33_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, CryptekRegisterDelayedReturnIntent):
        return execute_cryptek_register_delayed_return_intent(sink, intent)
    if isinstance(intent, CryptekDelayedReturnIntent):
        return execute_cryptek_delayed_return_intent(sink, intent)
    if isinstance(intent, EpistolaryLibrarianFreeCastIntent):
        return execute_epistolary_librarian_free_cast_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_33 intent: {type(intent).__name__}")


__all__ = [
    "CRYPTEK_ACTIVATE_OP",
    "CRYPTEK_CAPABILITY",
    "CRYPTEK_DELAYED_EVENT_KIND",
    "CRYPTEK_DELAYED_RETURN_OP",
    "CRYPTEK_DEPS",
    "CRYPTEK_NAME",
    "CRYPTEK_ORACLE_ID",
    "CRYPTEK_TARGET_HANDLER_ID",
    "CRYPTEK_TEMPLATE_ID",
    "CryptekDelayedReturnIntent",
    "CryptekRegisterDelayedReturnIntent",
    "EPISTOLARY_LIBRARIAN_ATTACK_OP",
    "EPISTOLARY_LIBRARIAN_CAPABILITY",
    "EPISTOLARY_LIBRARIAN_CHOICE_HANDLER_ID",
    "EPISTOLARY_LIBRARIAN_DEPS",
    "EPISTOLARY_LIBRARIAN_NAME",
    "EPISTOLARY_LIBRARIAN_ORACLE_ID",
    "EPISTOLARY_LIBRARIAN_TEMPLATE_ID",
    "EpistolaryLibrarianFreeCastIntent",
    "P2_B3_33_CAPABILITIES",
    "P2_B3_33_INTENT_TYPES",
    "P2_B3_33_OPS",
    "P2_B3_33_ORACLE_IDS",
    "bind_p2_b3_33_effect",
    "card_mana_value",
    "collect_cryptek_delayed_triggers",
    "count_attacking_creatures",
    "eligible_cryptek_targets",
    "eligible_epistolary_librarian_spells",
    "execute_cryptek_delayed_return_intent",
    "execute_cryptek_register_delayed_return_intent",
    "execute_epistolary_librarian_free_cast_intent",
    "execute_p2_b3_33_intent",
    "is_other_controlled_artifact_creature",
]
