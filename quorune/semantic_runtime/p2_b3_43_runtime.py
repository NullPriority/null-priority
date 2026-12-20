"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-103`` (``p2-b3-43``).

Cards covered:
1. Contractual Safeguard (``8ac43884-9f03-4945-98ea-c744d0403f32``)
   - Node 0: ``Addendum — If you cast this spell during your main phase, put a
     shield counter on a creature you control.``
   - Node 1: ``Choose a kind of counter on a creature you control. Put a
     counter of that kind on each other creature you control.``

2. Cryptic Pursuit (``214cfbc8-369e-4035-9b65-80d0e0024889``)
   - Node 0: Already lowered by compiler (``fixed-typed-effect-spell-cast-trigger-v1``
     with ``manifest_card`` mode ``"top"``).
   - Node 1: ``Whenever a face-down creature you control dies, exile it if it's
     an instant or sorcery card. You may cast that card until the end of your
     next turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CONTRACTUAL_SAFEGUARD_ORACLE_ID = "8ac43884-9f03-4945-98ea-c744d0403f32"
CONTRACTUAL_SAFEGUARD_NAME = "Contractual Safeguard"
CONTRACTUAL_SAFEGUARD_ADDENDUM_CAPABILITY = "spell.contractual_safeguard.addendum_shield_counter"
CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY = "spell.contractual_safeguard.spread_counter_kind"
CONTRACTUAL_SAFEGUARD_ADDENDUM_OP = "p2_b3_43_contractual_safeguard_addendum"
CONTRACTUAL_SAFEGUARD_SPREAD_OP = "p2_b3_43_contractual_safeguard_spread"
CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP = "p2_b3_43_contractual_safeguard_spread_kind"
CONTRACTUAL_SAFEGUARD_ADDENDUM_HANDLER_ID = "choice.p2_b3_43.contractual_safeguard_addendum.v1"
CONTRACTUAL_SAFEGUARD_SPREAD_HANDLER_ID = "choice.p2_b3_43.contractual_safeguard_spread.v1"
CONTRACTUAL_SAFEGUARD_SPREAD_KIND_HANDLER_ID = "choice.p2_b3_43.contractual_safeguard_spread_kind.v1"
CONTRACTUAL_SAFEGUARD_SHIELD_EVENT = "p2.b3_43.contractual_safeguard.shield_placed"
CONTRACTUAL_SAFEGUARD_ADDENDUM_SKIPPED_EVENT = "p2.b3_43.contractual_safeguard.addendum_skipped"
CONTRACTUAL_SAFEGUARD_SPREAD_EVENT = "p2.b3_43.contractual_safeguard.spread_resolved"
CONTRACTUAL_SAFEGUARD_SPREAD_SKIPPED_EVENT = "p2.b3_43.contractual_safeguard.spread_skipped"

CRYPTIC_PURSUIT_ORACLE_ID = "214cfbc8-369e-4035-9b65-80d0e0024889"
CRYPTIC_PURSUIT_NAME = "Cryptic Pursuit"
CRYPTIC_PURSUIT_DIES_CAPABILITY = "trigger.dies.cryptic_pursuit_face_down_exile_cast"
CRYPTIC_PURSUIT_DIES_OP = "p2_b3_43_cryptic_pursuit_dies"
CRYPTIC_PURSUIT_DIES_HANDLER_ID = "choice.p2_b3_43.cryptic_pursuit_dies.v1"
CRYPTIC_PURSUIT_EXILED_EVENT = "p2.b3_43.cryptic_pursuit.exiled_instant_or_sorcery"
CRYPTIC_PURSUIT_SKIPPED_EVENT = "p2.b3_43.cryptic_pursuit.dies_skipped"
CRYPTIC_PURSUIT_PERMISSIONS_ANNOTATION = "cryptic_pursuit_cast_permissions"

P2_B3_43_ORACLE_IDS: dict[str, str] = {
    CONTRACTUAL_SAFEGUARD_NAME: CONTRACTUAL_SAFEGUARD_ORACLE_ID,
    CRYPTIC_PURSUIT_NAME: CRYPTIC_PURSUIT_ORACLE_ID,
}

P2_B3_43_OPS: frozenset[str] = frozenset(
    {
        CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
        CONTRACTUAL_SAFEGUARD_SPREAD_OP,
        CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
        CRYPTIC_PURSUIT_DIES_OP,
    }
)

_MAIN_PHASES = frozenset({"precombat_main", "postcombat_main", "main1", "main2"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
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
    db = getattr(host, "card_db", None)
    if db is not None and getattr(card, "oracle_id", None):
        rec = db.by_oracle_id(card.oracle_id)
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""


def _printed_type_line(host: Any, card: Any) -> str:
    """Return the printed/card-face type line (ignoring face-down overrides)."""
    db = getattr(host, "card_db", None)
    if db is not None and getattr(card, "oracle_id", None):
        rec = db.by_oracle_id(card.oracle_id)
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def is_creature_card(host: Any, card: Any) -> bool:
    if getattr(card, "face_down", False):
        return True
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def is_creature_row(row: Any) -> bool:
    if getattr(row, "face_down", False):
        return True
    tl = str(getattr(row, "type_line", "") or "")
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def is_instant_or_sorcery_card(host: Any, card: Any) -> bool:
    tl = _printed_type_line(host, card)
    if not tl:
        return False
    # Handle split/DFC front face or full type line
    for segment in tl.split("//"):
        types, _subtypes, _supertypes = type_parts(segment.strip())
        if "instant" in types or "sorcery" in types:
            return True
    return False


def _controlled_battlefield_creatures(host: Any, controller: str) -> tuple[Any, ...]:
    player = host.state.players.get(controller)
    if player is None:
        return ()
    result = []
    for oid in player.zones.get("battlefield", ()):
        card = host.state.cards.get(oid)
        if card is not None and is_creature_card(host, card):
            result.append(card)
    return tuple(result)


def _turn_sequence(state: Any) -> int:
    return int(getattr(state, "turn_sequence", 0) or getattr(state, "turn", 0) or 0)


def was_item_cast_during_own_main_phase(host: Any, item: Any, actor: str) -> bool:
    """Determine whether ``item`` was cast during ``actor``'s own main phase."""
    ctx = getattr(item, "context", None) or {}
    fact = ctx.get("main_phase_cast")
    if fact is not None:
        if isinstance(fact, bool):
            return fact
        if hasattr(fact, "in_own_main_phase"):
            return bool(fact.in_own_main_phase)
        if hasattr(fact, "own_main_phase"):
            return bool(fact.own_main_phase)
        if isinstance(fact, Mapping):
            if "in_own_main_phase" in fact:
                return bool(fact["in_own_main_phase"])
            if "own_main_phase" in fact:
                return bool(fact["own_main_phase"])
        return bool(fact)
    if "cast_active_player" in ctx or "cast_phase" in ctx:
        cast_active = str(ctx.get("cast_active_player") or "")
        cast_phase = str(ctx.get("cast_phase") or "").casefold()
        return cast_active == actor and cast_phase in _MAIN_PHASES
    state = host.state
    return (
        str(getattr(state, "active_player", "") or "") == actor
        and str(getattr(state, "phase", "") or "").casefold() in _MAIN_PHASES
    )


def _append_event(sink: Any, code: str, summary: str, details: Mapping[str, Any]) -> None:
    from ..model import Event

    sink.state.events.append(
        Event(
            code=code,
            summary=summary,
            details=dict(details),
            turn_sequence=_turn_sequence(sink.state),
        )
    )


def _card_in_player_graveyard(state: Any, owner: str, card: Any) -> bool:
    player = state.players.get(owner)
    if player is None:
        return False
    return card.object_id in player.zones.get("graveyard", ())


def _record_cryptic_pursuit_permission(
    state: Any,
    *,
    card: Any,
    controller: str,
    owner: str,
    source_ref: str,
) -> dict[str, Any]:
    turn_seq = _turn_sequence(state)
    active_player = str(getattr(state, "active_player", "") or "")
    entry = {
        "kind": "cryptic_pursuit_exile_cast",
        "controller": controller,
        "owner": owner,
        "card_object_id": card.object_id,
        "card_ref": card.ref,
        "logical_object_id": str(getattr(card, "logical_object_id", "") or ""),
        "printed_name": str(getattr(card, "printed_name", "") or ""),
        "source_ref": source_ref,
        "granted_turn_sequence": turn_seq,
        "granted_during_own_turn": active_player == controller,
        "duration": "until_end_of_next_turn",
        "owner_next_turn_sequence": None,
        "active": True,
    }
    annotations = list(getattr(state, "annotations", None) or ())
    annotations.append({
        "kind": CRYPTIC_PURSUIT_PERMISSIONS_ANNOTATION,
        **entry,
    })
    state.annotations = annotations
    return entry


def has_cryptic_pursuit_cast_permission(
    state: Any,
    controller: str,
    card_ref: str,
) -> bool:
    """Return True if ``controller`` currently has an active Cryptic Pursuit
    cast permission for ``card_ref`` in exile."""
    for ann in reversed(getattr(state, "annotations", None) or ()):
        if not isinstance(ann, Mapping):
            continue
        if ann.get("kind") != CRYPTIC_PURSUIT_PERMISSIONS_ANNOTATION:
            continue
        if (
            ann.get("active") is True
            and ann.get("controller") == controller
            and ann.get("card_ref") == card_ref
        ):
            return True
    return False


def advance_cryptic_pursuit_permissions(state: Any, ended_turn_owner: str) -> int:
    """Advance/expire Cryptic Pursuit cast permissions at the end of
    ``ended_turn_owner``'s turn.

    Returns the number of permissions expired.
    """
    expired = 0
    turn_seq = _turn_sequence(state)
    new_annotations = []
    for ann in getattr(state, "annotations", None) or ():
        if (
            isinstance(ann, Mapping)
            and ann.get("kind") == CRYPTIC_PURSUIT_PERMISSIONS_ANNOTATION
            and ann.get("active") is True
            and ann.get("controller") == ended_turn_owner
        ):
            updated = dict(ann)
            granted_own = bool(updated.get("granted_during_own_turn"))
            granted_turn = int(updated.get("granted_turn_sequence", -1))
            if granted_own and turn_seq == granted_turn:
                # Ending the turn on which it was granted; it persists through next turn.
                new_annotations.append(updated)
                continue
            updated["active"] = False
            updated["expired_turn_sequence"] = turn_seq
            new_annotations.append(updated)
            expired += 1
        else:
            new_annotations.append(ann)
    state.annotations = new_annotations
    return expired


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ContractualSafeguardShieldIntent:
    actor: str
    target_ref: str
    source_ref: str = ""
    amount: int = 1


@dataclass(frozen=True, slots=True)
class ContractualSafeguardSpreadIntent:
    actor: str
    source_creature_ref: str
    counter_kind: str
    source_ref: str = ""


@dataclass(frozen=True, slots=True)
class CrypticPursuitExileIntent:
    actor: str
    died_card_ref: str
    died_card_owner: str
    died_logical_object_id: str = ""
    source_ref: str = ""


P2_B3_43_INTENT_TYPES = (
    ContractualSafeguardShieldIntent,
    ContractualSafeguardSpreadIntent,
    CrypticPursuitExileIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_43_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ContractualSafeguardShieldIntent):
        card = _card_by_ref(sink, intent.target_ref)
        if card is None:
            _append_event(
                sink,
                CONTRACTUAL_SAFEGUARD_ADDENDUM_SKIPPED_EVENT,
                "Contractual Safeguard addendum skipped: target creature missing.",
                {"actor": intent.actor, "target_ref": intent.target_ref},
            )
            return intent.actor, None
        player = sink.state.players.get(intent.actor)
        if player is None or card.object_id not in player.zones.get("battlefield", ()):
            _append_event(
                sink,
                CONTRACTUAL_SAFEGUARD_ADDENDUM_SKIPPED_EVENT,
                "Contractual Safeguard addendum skipped: creature no longer controlled.",
                {"actor": intent.actor, "target_ref": intent.target_ref},
            )
            return intent.actor, None
        counters = dict(getattr(card, "counters", None) or {})
        counters["shield"] = int(counters.get("shield", 0)) + int(intent.amount)
        card.counters = counters
        _append_event(
            sink,
            CONTRACTUAL_SAFEGUARD_SHIELD_EVENT,
            f"Put {intent.amount} shield counter on {card.printed_name}.",
            {
                "actor": intent.actor,
                "target_ref": card.ref,
                "target_object_id": card.object_id,
                "counter_kind": "shield",
                "amount": int(intent.amount),
                "new_count": counters["shield"],
            },
        )
        return intent.actor, card.ref

    if isinstance(intent, ContractualSafeguardSpreadIntent):
        source_card = _card_by_ref(sink, intent.source_creature_ref)
        if source_card is None:
            _append_event(
                sink,
                CONTRACTUAL_SAFEGUARD_SPREAD_SKIPPED_EVENT,
                "Contractual Safeguard spread skipped: chosen creature missing.",
                {"actor": intent.actor, "source_creature_ref": intent.source_creature_ref},
            )
            return intent.actor, ()
        player = sink.state.players.get(intent.actor)
        if player is None or source_card.object_id not in player.zones.get("battlefield", ()):
            _append_event(
                sink,
                CONTRACTUAL_SAFEGUARD_SPREAD_SKIPPED_EVENT,
                "Contractual Safeguard spread skipped: chosen creature no longer controlled.",
                {"actor": intent.actor, "source_creature_ref": intent.source_creature_ref},
            )
            return intent.actor, ()
        src_counters = dict(getattr(source_card, "counters", None) or {})
        if int(src_counters.get(intent.counter_kind, 0)) <= 0:
            _append_event(
                sink,
                CONTRACTUAL_SAFEGUARD_SPREAD_SKIPPED_EVENT,
                f"Contractual Safeguard spread skipped: {intent.counter_kind} counter no longer on chosen creature.",
                {
                    "actor": intent.actor,
                    "source_creature_ref": intent.source_creature_ref,
                    "counter_kind": intent.counter_kind,
                },
            )
            return intent.actor, ()
        affected_refs: list[str] = []
        for card in _controlled_battlefield_creatures(sink, intent.actor):
            if card.ref == source_card.ref:
                continue
            counters = dict(getattr(card, "counters", None) or {})
            counters[intent.counter_kind] = int(counters.get(intent.counter_kind, 0)) + 1
            card.counters = counters
            affected_refs.append(card.ref)
        _append_event(
            sink,
            CONTRACTUAL_SAFEGUARD_SPREAD_EVENT,
            f"Put a {intent.counter_kind} counter on {len(affected_refs)} other creature(s).",
            {
                "actor": intent.actor,
                "source_creature_ref": source_card.ref,
                "counter_kind": intent.counter_kind,
                "affected_refs": affected_refs,
            },
        )
        return intent.actor, tuple(affected_refs)

    if isinstance(intent, CrypticPursuitExileIntent):
        card = _card_by_ref(sink, intent.died_card_ref)
        if card is None:
            _append_event(
                sink,
                CRYPTIC_PURSUIT_SKIPPED_EVENT,
                "Cryptic Pursuit skipped: died card no longer exists.",
                {"actor": intent.actor, "died_card_ref": intent.died_card_ref},
            )
            return intent.actor, None
        owner = intent.died_card_owner or str(getattr(card, "owner", "") or intent.actor)
        if not _card_in_player_graveyard(sink.state, owner, card):
            _append_event(
                sink,
                CRYPTIC_PURSUIT_SKIPPED_EVENT,
                "Cryptic Pursuit skipped: card is no longer in graveyard.",
                {"actor": intent.actor, "died_card_ref": card.ref, "owner": owner},
            )
            return intent.actor, None
        if not is_instant_or_sorcery_card(sink, card):
            _append_event(
                sink,
                CRYPTIC_PURSUIT_SKIPPED_EVENT,
                f"Cryptic Pursuit skipped: {card.printed_name} is not an instant or sorcery card.",
                {"actor": intent.actor, "died_card_ref": card.ref},
            )
            return intent.actor, None
        sink.move_card(
            card.object_id,
            "exile",
            controller=owner,
            reason="Cryptic Pursuit exile",
            putting_player=intent.actor,
        )
        perm = _record_cryptic_pursuit_permission(
            sink.state,
            card=card,
            controller=intent.actor,
            owner=owner,
            source_ref=intent.source_ref,
        )
        _append_event(
            sink,
            CRYPTIC_PURSUIT_EXILED_EVENT,
            f"Exiled {card.printed_name} with Cryptic Pursuit; may cast until end of next turn.",
            {
                "actor": intent.actor,
                "owner": owner,
                "card_ref": card.ref,
                "card_object_id": card.object_id,
                "printed_name": card.printed_name,
                "permission": perm,
            },
        )
        return intent.actor, card.ref

    raise SemanticNodeError(f"Unsupported p2-b3-43 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_43_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == CONTRACTUAL_SAFEGUARD_ADDENDUM_OP:
        if raw_effect.get("p2_b3_43_version") != 1:
            raise ValueError("Contractual Safeguard addendum requires p2_b3_43_version == 1")
        actor = str(item.controller)
        in_main = was_item_cast_during_own_main_phase(host, item, actor)
        return {
            "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
            "p2_b3_43_version": 1,
            "_actor": actor,
            "_source_ref": str(getattr(item, "ref", "") or ""),
            "_in_own_main_phase": in_main,
        }

    if op == CONTRACTUAL_SAFEGUARD_SPREAD_OP:
        if raw_effect.get("p2_b3_43_version") != 1:
            raise ValueError("Contractual Safeguard spread requires p2_b3_43_version == 1")
        actor = str(item.controller)
        return {
            "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
            "p2_b3_43_version": 1,
            "_actor": actor,
            "_source_ref": str(getattr(item, "ref", "") or ""),
        }

    if op == CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP:
        if raw_effect.get("p2_b3_43_version") != 1:
            raise ValueError("Contractual Safeguard spread kind requires p2_b3_43_version == 1")
        return dict(raw_effect)

    if op == CRYPTIC_PURSUIT_DIES_OP:
        if raw_effect.get("p2_b3_43_version") != 1:
            raise ValueError("Cryptic Pursuit dies trigger requires p2_b3_43_version == 1")
        ctx = getattr(item, "context", None) or {}
        died_card_ref = str(
            ctx.get("died_card_ref")
            or ctx.get("event_object_ref")
            or ctx.get("object_ref")
            or ""
        )
        died_card_owner = str(
            ctx.get("died_card_owner")
            or ctx.get("owner")
            or item.controller
        )
        died_logical_id = str(ctx.get("died_logical_object_id") or "")
        was_face_down = bool(ctx.get("was_face_down", True))
        return {
            "op": CRYPTIC_PURSUIT_DIES_OP,
            "p2_b3_43_version": 1,
            "_actor": str(item.controller),
            "_source_ref": str(getattr(item, "ref", "") or ""),
            "_died_card_ref": died_card_ref,
            "_died_card_owner": died_card_owner,
            "_died_logical_object_id": died_logical_id,
            "_was_face_down": was_face_down,
        }

    return None


__all__ = [
    "CONTRACTUAL_SAFEGUARD_ADDENDUM_CAPABILITY",
    "CONTRACTUAL_SAFEGUARD_ADDENDUM_HANDLER_ID",
    "CONTRACTUAL_SAFEGUARD_ADDENDUM_OP",
    "CONTRACTUAL_SAFEGUARD_ADDENDUM_SKIPPED_EVENT",
    "CONTRACTUAL_SAFEGUARD_NAME",
    "CONTRACTUAL_SAFEGUARD_ORACLE_ID",
    "CONTRACTUAL_SAFEGUARD_SHIELD_EVENT",
    "CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY",
    "CONTRACTUAL_SAFEGUARD_SPREAD_EVENT",
    "CONTRACTUAL_SAFEGUARD_SPREAD_HANDLER_ID",
    "CONTRACTUAL_SAFEGUARD_SPREAD_KIND_HANDLER_ID",
    "CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP",
    "CONTRACTUAL_SAFEGUARD_SPREAD_OP",
    "CONTRACTUAL_SAFEGUARD_SPREAD_SKIPPED_EVENT",
    "CRYPTIC_PURSUIT_DIES_CAPABILITY",
    "CRYPTIC_PURSUIT_DIES_HANDLER_ID",
    "CRYPTIC_PURSUIT_DIES_OP",
    "CRYPTIC_PURSUIT_EXILED_EVENT",
    "CRYPTIC_PURSUIT_NAME",
    "CRYPTIC_PURSUIT_ORACLE_ID",
    "CRYPTIC_PURSUIT_PERMISSIONS_ANNOTATION",
    "CRYPTIC_PURSUIT_SKIPPED_EVENT",
    "ContractualSafeguardShieldIntent",
    "ContractualSafeguardSpreadIntent",
    "CrypticPursuitExileIntent",
    "P2_B3_43_INTENT_TYPES",
    "P2_B3_43_OPS",
    "P2_B3_43_ORACLE_IDS",
    "advance_cryptic_pursuit_permissions",
    "bind_p2_b3_43_effect",
    "execute_p2_b3_43_intent",
    "has_cryptic_pursuit_cast_permission",
    "is_creature_card",
    "is_creature_row",
    "is_instant_or_sorcery_card",
    "was_item_cast_during_own_main_phase",
]
