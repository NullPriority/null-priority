"""Consolidated P2 Stage B runtime module: tokens_counters_16_runtime.

Bundles: p2_b3_43_runtime, p2_b6_37_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import random

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_card_by_ref_974c62ad as _card_by_ref
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_stats_dict_a85c4446 as _ensure_stats_dict
from .semantic_runtime_helpers_02 import shared_card_by_object_id_or_ref_644054e1 as _card_by_object_id_or_ref


# === p2_b3_43_runtime ===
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
    actor = details.get("actor")
    sink._log(
        str(actor) if actor else None,
        code,
        summary,
        dict(details),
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
        moved = sink.move_card(
            card.object_id,
            "exile",
            controller=owner,
            reason="Cryptic Pursuit exile",
        )
        exiled_card = moved if moved is not None else card
        perm = _record_cryptic_pursuit_permission(
            sink.state,
            card=exiled_card,
            controller=intent.actor,
            owner=owner,
            source_ref=intent.source_ref,
        )
        _append_event(
            sink,
            CRYPTIC_PURSUIT_EXILED_EVENT,
            f"Exiled {exiled_card.printed_name} with Cryptic Pursuit; may cast until end of next turn.",
            {
                "actor": intent.actor,
                "owner": owner,
                "card_ref": exiled_card.ref,
                "card_object_id": exiled_card.object_id,
                "printed_name": exiled_card.printed_name,
                "permission": perm,
            },
        )
        return intent.actor, exiled_card.ref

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


# === p2_b6_37_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

AXGARD_ARTISAN_ORACLE_ID = "ce8ec966-ecff-425e-944c-36dc8d4aef23"
AXGARD_ARTISAN_NAME = "Axgard Artisan"
AXGARD_ARTISAN_TEMPLATE_ID = "p2-b6-37-axgard-artisan-v1"
AXGARD_ARTISAN_OP = "p2_b6_37_axgard_artisan"
AXGARD_ARTISAN_HANDLER_ID = "choice.p2_b6_37.axgard_artisan.v1"
AXGARD_ARTISAN_CAPABILITY = (
    "trigger.axgard_artisan.first_plus_one_counter_create_treasure"
)
AXGARD_ARTISAN_EVENT = "p2.b6_37.axgard_artisan.resolved"
AXGARD_ARTISAN_STATS_KEY = "p2_b6_37_axgard_artisan_triggered_turns"
TREASURE_TOKEN_ORACLE_ID = "1728ad2d-c8a6-49e4-85bb-29934fa26208"
TREASURE_TOKEN_ORACLE_TEXT = "{T}, Sacrifice this token: Add one mana of any color."

ORACLE_OF_TRAGEDY_ORACLE_ID = "f88e1616-a7c7-4122-b626-bfa799cccaa4"
ORACLE_OF_TRAGEDY_NAME = "Oracle of Tragedy"
ORACLE_OF_TRAGEDY_TEMPLATE_ID = "p2-b6-37-oracle-of-tragedy-v1"
ORACLE_OF_TRAGEDY_OP = "p2_b6_37_oracle_of_tragedy"
ORACLE_OF_TRAGEDY_DISCARD_OP = "p2_b6_37_oracle_of_tragedy_discard"
ORACLE_OF_TRAGEDY_SHUFFLE_OP = "p2_b6_37_oracle_of_tragedy_shuffle"
ORACLE_OF_TRAGEDY_HANDLER_ID = "choice.p2_b6_37.oracle_of_tragedy.v1"
ORACLE_OF_TRAGEDY_DISCARD_HANDLER_ID = "choice.p2_b6_37.oracle_of_tragedy_discard.v1"
ORACLE_OF_TRAGEDY_SHUFFLE_HANDLER_ID = "choice.p2_b6_37.oracle_of_tragedy_shuffle.v1"
ORACLE_OF_TRAGEDY_CAPABILITY = (
    "trigger.oracle_of_tragedy.etb_or_dies_loot_or_shuffle_mv3"
)
ORACLE_OF_TRAGEDY_EVENT = "p2.b6_37.oracle_of_tragedy.resolved"
ORACLE_MODE_LOOT = "draw_then_discard"
ORACLE_MODE_SHUFFLE_GY = "shuffle_mv3_from_graveyard"
ORACLE_LEGAL_MODES: tuple[str, ...] = (ORACLE_MODE_LOOT, ORACLE_MODE_SHUFFLE_GY)
ORACLE_MAX_SHUFFLE_TARGETS = 4
ORACLE_MIN_MANA_VALUE = 3.0

P2_B6_37_ORACLE_IDS: dict[str, str] = {
    AXGARD_ARTISAN_NAME: AXGARD_ARTISAN_ORACLE_ID,
    ORACLE_OF_TRAGEDY_NAME: ORACLE_OF_TRAGEDY_ORACLE_ID,
}

P2_B6_37_OPS: frozenset[str] = frozenset(
    {
        AXGARD_ARTISAN_OP,
        ORACLE_OF_TRAGEDY_OP,
        ORACLE_OF_TRAGEDY_DISCARD_OP,
        ORACLE_OF_TRAGEDY_SHUFFLE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------












def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and callable(getattr(card_db, "lookup", None)):
        try:
            return card_db.lookup(name)
        except Exception:
            pass
    return None


def _card_mana_value(host_or_query: Any, card: Any) -> float | None:
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    return None


def _move_card_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    dest_controller: str,
) -> None:
    """Move ``card`` to ``dest_zone`` under ``dest_controller``."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or dest_controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=dest_controller)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src = players[old_controller].zones.get(old_zone, [])
        if oid in src:
            src.remove(oid)
    elif old_zone:
        for p in players.values():
            src = p.zones.get(old_zone, [])
            if oid in src:
                src.remove(oid)
                break
    dest_player = players.get(dest_controller)
    if dest_player is not None:
        bucket = dest_player.zones.setdefault(dest_zone, [])
        if oid not in bucket:
            bucket.append(oid)
    card.zone = dest_zone
    card.controller = dest_controller
    card.tapped = False


def _deterministic_shuffle(state: Any, library: list[str], actor: str) -> None:
    """Shuffle ``library`` deterministically using the state's seed & revision."""
    if len(library) <= 1:
        return
    config = getattr(state, "config", None)
    base_seed = getattr(config, "seed", 0)
    if not isinstance(base_seed, int):
        base_seed = 0
    revision = getattr(state, "revision", 0)
    if not isinstance(revision, int):
        revision = 0
    rng = random.Random(f"{base_seed}:{revision}:{actor}:{len(library)}")
    rng.shuffle(library)


def _create_treasure_token(sink: Any, controller: str, source_ref: str) -> str:
    """Create a single Treasure artifact token under ``controller``."""
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if cards is None:
        cards = {}
        setattr(state, "cards", cards)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)

    next_index = 1
    while f"tok_treasure_{controller}_{next_index}" in cards:
        next_index += 1
    token_oid = f"tok_treasure_{controller}_{next_index}"
    token_ref = f"treasure:{controller}:{next_index}"
    turn_seq = _current_turn_sequence(sink)

    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=TREASURE_TOKEN_ORACLE_ID,
        printed_name="Treasure",
        zone="battlefield",
        owner=controller,
        controller=controller,
        marked_damage=0,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
        annotations={
            "type_line": "Token Artifact \u2014 Treasure",
            "oracle_text": TREASURE_TOKEN_ORACLE_TEXT,
            "source_ref": source_ref,
            "token_name": "Treasure",
        },
    )
    cards[token_oid] = token
    if pstate is not None:
        bf = pstate.zones.setdefault("battlefield", [])
        if token_oid not in bf:
            bf.append(token_oid)
    return token_ref


# ---------------------------------------------------------------------------
# Public legality & trigger-condition helpers
# ---------------------------------------------------------------------------


def axgard_artisan_already_triggered_this_turn(
    host_or_query: Any,
    controller: str,
    source_object_id: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if this Axgard Artisan object already triggered this turn (CR 400.7)."""
    if not source_object_id:
        return False
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return False
    record = stats.get(AXGARD_ARTISAN_STATS_KEY)
    if not isinstance(record, Mapping):
        return False
    cur_turn = (
        turn_sequence
        if isinstance(turn_sequence, int) and not isinstance(turn_sequence, bool)
        else _current_turn_sequence(host_or_query)
    )
    return record.get(source_object_id) == cur_turn


def should_trigger_axgard_artisan(
    host_or_query: Any,
    controller: str,
    source_object_id: str,
    counter_kind: str,
    amount: int,
    turn_sequence: int | None = None,
) -> bool:
    """Check whether adding ``amount`` counters of ``counter_kind`` triggers Axgard Artisan."""
    if counter_kind != "+1/+1":
        return False
    if not isinstance(amount, int) or isinstance(amount, bool) or amount < 1:
        return False
    card = _card_by_object_id_or_ref(host_or_query, source_object_id)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "controller", None) != controller:
        return False
    return not axgard_artisan_already_triggered_this_turn(
        host_or_query, controller, str(card.object_id), turn_sequence
    )


def legal_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of cards currently in ``controller``'s hand."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "zone", None) == "hand"
        and getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def legal_graveyard_mv3_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of cards in ``controller``'s graveyard with mana value >= 3."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        owner = getattr(card, "owner", None) or getattr(card, "controller", None)
        if owner != controller:
            continue
        ref = getattr(card, "ref", None)
        if not ref:
            continue
        mv = _card_mana_value(host_or_query, card)
        if mv is not None and mv >= ORACLE_MIN_MANA_VALUE:
            refs.append(str(ref))
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AxgardArtisanCreateTreasureIntent:
    controller: str
    source_object_id: str
    source_ref: str
    turn_sequence: int
    counter_kind: str = "+1/+1"
    counter_amount: int = 1
    capability: str = AXGARD_ARTISAN_CAPABILITY


@dataclass(frozen=True)
class OracleOfTragedyDrawIntent:
    controller: str
    source_ref: str
    amount: int = 1
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY


@dataclass(frozen=True)
class OracleOfTragedyDiscardIntent:
    controller: str
    source_ref: str
    card_ref: str
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY


@dataclass(frozen=True)
class OracleOfTragedyShuffleIntent:
    controller: str
    source_ref: str
    card_refs: tuple[str, ...]
    capability: str = ORACLE_OF_TRAGEDY_CAPABILITY


P2_B6_37_INTENT_TYPES = (
    AxgardArtisanCreateTreasureIntent,
    OracleOfTragedyDrawIntent,
    OracleOfTragedyDiscardIntent,
    OracleOfTragedyShuffleIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_axgard_artisan(
    sink: Any,
    intent: AxgardArtisanCreateTreasureIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    if intent.counter_kind != "+1/+1" or intent.counter_amount < 1:
        details = {
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": intent.turn_sequence,
            "created": False,
            "reason": "not_plus_one_counter",
        }
        _log_event(
            sink,
            actor,
            AXGARD_ARTISAN_EVENT,
            f"{AXGARD_ARTISAN_NAME}: ignored non-+1/+1 counter event",
            details,
        )
        return actor, details

    if axgard_artisan_already_triggered_this_turn(
        sink, actor, intent.source_object_id, intent.turn_sequence
    ):
        details = {
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "controller": actor,
            "turn_sequence": intent.turn_sequence,
            "created": False,
            "reason": "already_triggered_this_turn",
        }
        _log_event(
            sink,
            actor,
            AXGARD_ARTISAN_EVENT,
            f"{AXGARD_ARTISAN_NAME}: already triggered on turn {intent.turn_sequence}",
            details,
        )
        return actor, details

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None and intent.source_object_id:
        record = _ensure_stats_dict(pstate, AXGARD_ARTISAN_STATS_KEY)
        record[intent.source_object_id] = intent.turn_sequence

    token_ref = _create_treasure_token(sink, actor, intent.source_ref)
    details = {
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "controller": actor,
        "turn_sequence": intent.turn_sequence,
        "created": True,
        "token_ref": token_ref,
    }
    _log_event(
        sink,
        actor,
        AXGARD_ARTISAN_EVENT,
        f"{AXGARD_ARTISAN_NAME}: created Treasure token {token_ref}",
        details,
    )
    return actor, details


def _execute_oracle_draw(
    sink: Any,
    intent: OracleOfTragedyDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    drawn_refs: list[str] = []
    if pstate is not None:
        library = pstate.zones.get("library", [])
        cards = getattr(state, "cards", None) or {}
        for _ in range(max(0, int(intent.amount))):
            if not library:
                break
            top_oid = library[0]
            top_card = cards.get(top_oid)
            if top_card is None:
                library.pop(0)
                continue
            _move_card_zone(sink, top_card, "hand", actor)
            drawn_refs.append(str(getattr(top_card, "ref", top_oid)))
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": ORACLE_MODE_LOOT,
        "step": "draw",
        "drawn_refs": drawn_refs,
        "empty_library": len(drawn_refs) < max(0, int(intent.amount)),
    }
    _log_event(
        sink,
        actor,
        ORACLE_OF_TRAGEDY_EVENT,
        f"{ORACLE_OF_TRAGEDY_NAME}: drew {len(drawn_refs)} card(s)",
        details,
    )
    return actor, details


def _execute_oracle_discard(
    sink: Any,
    intent: OracleOfTragedyDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    if not intent.card_ref:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": ORACLE_MODE_LOOT,
            "step": "discard",
            "discarded_ref": "",
            "skipped": True,
        }
        _log_event(
            sink,
            actor,
            ORACLE_OF_TRAGEDY_EVENT,
            f"{ORACLE_OF_TRAGEDY_NAME}: no card to discard",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(sink, intent.card_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "hand"
        or getattr(card, "controller", None) != actor
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": ORACLE_MODE_LOOT,
            "step": "discard",
            "discarded_ref": intent.card_ref,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            ORACLE_OF_TRAGEDY_EVENT,
            f"{ORACLE_OF_TRAGEDY_NAME}: discard fizzled for {intent.card_ref}",
            details,
        )
        return actor, details

    owner = str(getattr(card, "owner", None) or actor)
    _move_card_zone(sink, card, "graveyard", owner)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": ORACLE_MODE_LOOT,
        "step": "discard",
        "discarded_ref": str(getattr(card, "ref", intent.card_ref)),
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        ORACLE_OF_TRAGEDY_EVENT,
        f"{ORACLE_OF_TRAGEDY_NAME}: discarded {details['discarded_ref']}",
        details,
    )
    return actor, details


def _execute_oracle_shuffle(
    sink: Any,
    intent: OracleOfTragedyShuffleIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    legal = set(legal_graveyard_mv3_cards(sink, actor))
    moved_refs: list[str] = []
    for ref in intent.card_refs[:ORACLE_MAX_SHUFFLE_TARGETS]:
        if ref not in legal:
            continue
        card = _card_by_object_id_or_ref(sink, ref)
        if card is None:
            continue
        owner = str(getattr(card, "owner", None) or actor)
        _move_card_zone(sink, card, "library", owner)
        moved_refs.append(str(getattr(card, "ref", ref)))

    pstate = (getattr(state, "players", None) or {}).get(actor)
    shuffled = False
    if pstate is not None:
        library = pstate.zones.setdefault("library", [])
        if moved_refs or len(library) > 1:
            _deterministic_shuffle(state, library, actor)
            shuffled = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": ORACLE_MODE_SHUFFLE_GY,
        "moved_refs": moved_refs,
        "shuffled": shuffled,
    }
    _log_event(
        sink,
        actor,
        ORACLE_OF_TRAGEDY_EVENT,
        f"{ORACLE_OF_TRAGEDY_NAME}: shuffled {len(moved_refs)} card(s) into library",
        details,
    )
    return actor, details


def execute_p2_b6_37_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, AxgardArtisanCreateTreasureIntent):
        return _execute_axgard_artisan(sink, intent)
    if isinstance(intent, OracleOfTragedyDrawIntent):
        return _execute_oracle_draw(sink, intent)
    if isinstance(intent, OracleOfTragedyDiscardIntent):
        return _execute_oracle_discard(sink, intent)
    if isinstance(intent, OracleOfTragedyShuffleIntent):
        return _execute_oracle_shuffle(sink, intent)
    raise TypeError(f"Unsupported p2_b6_37 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b6_37_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_37_OPS:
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
