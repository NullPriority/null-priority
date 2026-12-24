"""Consolidated P2 Stage B runtime module: damage_removal_07_runtime.

Bundles: p2_b3_26_runtime, p2_b6_21_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError
from ..characteristic_evaluation import type_parts
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref


# === p2_b3_26_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PHYRESIS_OUTBREAK_ORACLE_ID = "47148b5d-3850-4614-822e-6ef2755996f8"
PHYRESIS_OUTBREAK_NAME = "Phyresis Outbreak"
PHYRESIS_OUTBREAK_TEMPLATE_ID = "p2-b3-26-phyresis-outbreak-v1"
PHYRESIS_OUTBREAK_CAPABILITY = "spell.phyresis_outbreak.poison_and_minus_pt"
PHYRESIS_OUTBREAK_OP = "p2_b3_26_phyresis_outbreak"
PHYRESIS_OUTBREAK_DEPS: tuple[str, ...] = (
    PHYRESIS_OUTBREAK_CAPABILITY,
    "counter.producer.fixed_player_effect",
)

CRUEL_REVIVAL_ORACLE_ID = "836d074a-8888-42a0-8dce-11ffce00d2f5"
CRUEL_REVIVAL_NAME = "Cruel Revival"
CRUEL_REVIVAL_TEMPLATE_ID = "p2-b3-26-cruel-revival-v1"
CRUEL_REVIVAL_CAPABILITY = "spell.cruel_revival.destroy_non_zombie_return_zombie"
CRUEL_REVIVAL_OP = "p2_b3_26_cruel_revival"
CRUEL_REVIVAL_DEPS: tuple[str, ...] = (
    CRUEL_REVIVAL_CAPABILITY,
    "card.return.own_graveyard_to_owner_hand",
)

P2_B3_26_OPS: frozenset[str] = frozenset({
    PHYRESIS_OUTBREAK_OP,
    CRUEL_REVIVAL_OP,
})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _card_type_line(host: Any, card: Any) -> str:
    """Best-effort type line lookup for a card instance."""
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        tl = str(chars.get("type_line") or "").strip()
        if tl:
            return tl
    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        rec = None
        oid = getattr(card, "oracle_id", "")
        if oid and hasattr(card_db, "lookup_by_oracle_id"):
            try:
                rec = card_db.lookup_by_oracle_id(str(oid))
            except Exception:
                rec = None
        if rec is None and hasattr(card_db, "lookup"):
            name = getattr(card, "printed_name", None) or getattr(card, "name", None)
            if name:
                try:
                    rec = card_db.lookup(str(name))
                except Exception:
                    rec = None
        if rec is not None:
            tl = str(getattr(rec, "type_line", "") or "").strip()
            if tl:
                return tl
    return ""


def _card_types(host: Any, card: Any) -> set[str]:
    """Return casefolded card types for a CardInstance."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query):
        try:
            result = public_query(card)
            types = getattr(result, "types", None)
            if types is not None:
                return {str(t).casefold() for t in types if t}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        raw_types = chars.get("card_types") or chars.get("types")
        if raw_types:
            return {str(t).casefold() for t in raw_types if t}
    tl = _card_type_line(host, card)
    if tl:
        types, _, _ = type_parts(tl)
        return {str(t).casefold() for t in types if t}
    return set()


def _card_subtypes(host: Any, card: Any) -> set[str]:
    """Return casefolded subtypes for a CardInstance."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query):
        try:
            result = public_query(card)
            subtypes = getattr(result, "subtypes", None)
            if subtypes is not None:
                return {str(s).casefold() for s in subtypes if s}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        raw_subtypes = chars.get("subtypes")
        if raw_subtypes:
            return {str(s).casefold() for s in raw_subtypes if s}
    tl = _card_type_line(host, card)
    if tl:
        _, subs, _ = type_parts(tl)
        return {str(s).casefold() for s in subs if s}
    return set()


def _card_is_creature(host: Any, card: Any) -> bool:
    return "creature" in _card_types(host, card)


def _card_is_zombie(host: Any, card: Any) -> bool:
    return "zombie" in _card_subtypes(host, card)


def _extract_target_ref(raw: Any) -> str:
    if isinstance(raw, Mapping):
        return str(raw.get("ref") or raw.get("id") or raw.get("object") or "").strip()
    return str(raw or "").strip()


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    if not ref:
        return None
    cards = host.state.cards
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if card.ref == ref or card.object_id == ref:
            return card
    return None


def legal_cruel_revival_zombie_refs(host: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of Zombie cards in ``controller``'s graveyard."""
    return tuple(
        sorted(
            card.ref
            for card in host.state.cards.values()
            if card.zone == "graveyard"
            and card.owner == controller
            and _card_is_zombie(host, card)
        )
    )


def _source_ids_from_item(host: Any, item: Any) -> tuple[str | None, str | None]:
    src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
    src_lid = None
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        src_lid = ctx.get("source_logical_object_id") or None
    if src_oid and not src_lid:
        src_card = host.state.cards.get(src_oid)
        if src_card is not None:
            src_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    return (str(src_oid) if src_oid else None, str(src_lid) if src_lid else None)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PhyresisOutbreakIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = PHYRESIS_OUTBREAK_NAME


@dataclass(frozen=True, slots=True)
class CruelRevivalIntent:
    actor: str
    stack_ref: str
    target_creature_ref: str | None = None
    target_zombie_ref: str | None = None
    reason: str = CRUEL_REVIVAL_NAME


P2_B3_26_INTENT_TYPES = (
    PhyresisOutbreakIntent,
    CruelRevivalIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_26_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_26_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    if op == PHYRESIS_OUTBREAK_OP:
        src_oid, src_lid = _source_ids_from_item(host, item)
        return PhyresisOutbreakIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            reason=PHYRESIS_OUTBREAK_NAME,
        )
    if op == CRUEL_REVIVAL_OP:
        targets = tuple(getattr(item, "targets", ()) or ())
        creature_ref = _extract_target_ref(targets[0]) if len(targets) >= 1 else None
        zombie_ref = _extract_target_ref(targets[1]) if len(targets) >= 2 else None
        return CruelRevivalIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_creature_ref=creature_ref or None,
            target_zombie_ref=zombie_ref or None,
            reason=CRUEL_REVIVAL_NAME,
        )
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_phyresis_outbreak_intent(
    sink: Any,
    intent: PhyresisOutbreakIntent,
) -> dict[str, Any]:
    """Execute Phyresis Outbreak: poison each opponent, then -P/-P their creatures."""
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        create_resolution_continuous_effect,
    )
    from ..counter_state import (
        CounterChange,
        commit_counter_changes,
        plan_counter_changes,
    )
    from ..rules.p2_common import apnap_order

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None or not actor_player.in_game:
        return {"poisoned": (), "modified": (), "skipped": "actor_not_in_game"}

    all_seats = tuple(str(s) for s in sink.state.players.keys())
    active_seat = str(getattr(sink.state, "active_player", None) or intent.actor)
    if active_seat not in all_seats:
        active_seat = intent.actor
    ordered_opponents = tuple(
        seat
        for seat in apnap_order(all_seats, active_seat)
        if seat != intent.actor and sink.state.players[seat].in_game
    )

    if not ordered_opponents:
        return {"poisoned": (), "modified": ()}

    # Step 1: Each opponent gets a poison counter (respecting replacements/prohibitions).
    changes = tuple(
        CounterChange("player", opp, "poison", 1)
        for opp in ordered_opponents
    )
    plan = plan_counter_changes(sink, changes)
    commit_counter_changes(sink, plan)

    sink._log(
        intent.actor,
        "player.counter_gain",
        f"{PHYRESIS_OUTBREAK_NAME}: each opponent gets a poison counter.",
        {
            "counter": "poison",
            "amount": 1,
            "players": list(ordered_opponents),
            "source": intent.stack_ref,
            "reason": intent.reason,
        },
        importance=1,
        changed_players=list(ordered_opponents),
    )

    # Step 2: Snapshot each opponent's live poison count *after* placement.
    poison_by_opponent: dict[str, int] = {
        opp: max(0, int(getattr(sink.state.players[opp], "poison", 0)))
        for opp in ordered_opponents
    }

    source_oid = intent.source_object_id or None
    source_lid = intent.source_logical_object_id or None
    if source_oid and not source_lid:
        src_card = sink.state.cards.get(source_oid)
        if src_card is not None:
            source_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    source = ResolutionEffectSource(
        object_id=source_oid,
        logical_object_id=source_lid,
        stack_ref=intent.stack_ref,
    )

    # Snapshot affected creatures (CR 611.2c: locked at resolution).
    affected = sorted(
        (
            card
            for card in sink.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller in poison_by_opponent
            and poison_by_opponent[card.controller] > 0
            and _card_is_creature(sink, card)
        ),
        key=lambda c: c.ref,
    )

    modified_refs: list[str] = []
    for card in affected:
        penalty = poison_by_opponent[card.controller]
        create_resolution_continuous_effect(
            sink,
            source=source,
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", (-penalty, -penalty)),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        modified_refs.append(card.ref)
        sink._log(
            intent.actor,
            "effect.modify",
            f"{card.ref} gets -{penalty}/-{penalty} until end of turn ({PHYRESIS_OUTBREAK_NAME}).",
            {
                "object": card.ref,
                "power_delta": -penalty,
                "toughness_delta": -penalty,
                "poison_count": penalty,
                "controller": card.controller,
                "duration": "until_end_of_turn",
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    return {
        "poisoned": ordered_opponents,
        "poison_counts": dict(poison_by_opponent),
        "modified": tuple(modified_refs),
    }


def execute_cruel_revival_intent(
    sink: Any,
    intent: CruelRevivalIntent,
) -> dict[str, Any]:
    """Execute Cruel Revival: destroy non-Zombie creature (no regen), return up to one Zombie."""
    from ..destruction import destroy_permanent_refs

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None or not actor_player.in_game:
        return {"destroyed": (), "returned": None, "skipped": "actor_not_in_game"}

    # Re-validate target 0: non-Zombie creature on the battlefield.
    target_creature = _find_card_by_ref(sink, intent.target_creature_ref) if intent.target_creature_ref else None
    creature_legal = (
        target_creature is not None
        and target_creature.zone == "battlefield"
        and not target_creature.phased_out
        and _card_is_creature(sink, target_creature)
        and not _card_is_zombie(sink, target_creature)
    )

    # Re-validate target 1 (optional): Zombie card in controller's graveyard.
    target_zombie = _find_card_by_ref(sink, intent.target_zombie_ref) if intent.target_zombie_ref else None
    zombie_legal = (
        target_zombie is not None
        and target_zombie.zone == "graveyard"
        and target_zombie.owner == intent.actor
        and _card_is_zombie(sink, target_zombie)
    )

    # CR 608.2b: if all chosen targets are illegal, the spell doesn't resolve.
    if not creature_legal and not zombie_legal:
        return {
            "destroyed": (),
            "returned": None,
            "skipped": "all_targets_illegal",
        }

    destroyed_refs: tuple[str, ...] = ()
    if creature_legal and target_creature is not None:
        result = destroy_permanent_refs(
            sink,
            (target_creature.ref,),
            actor=intent.actor,
            reason=intent.reason,
            regeneration_prohibited=True,
        )
        destroyed_refs = tuple(
            entry.object_ref
            for entry in getattr(result, "entries", ())
            if getattr(entry, "disposition", None) is not None
            and getattr(entry.disposition, "value", str(entry.disposition)) == "destroyed"
        ) or (tuple(result.died_object_ids) if getattr(result, "died_object_ids", ()) else ())

    returned_ref: str | None = None
    if zombie_legal and target_zombie is not None:
        moved = sink.move_card(
            target_zombie.object_id,
            "hand",
            controller=target_zombie.owner,
            reason=intent.reason,
        )
        returned_ref = getattr(moved, "ref", target_zombie.ref)
        sink._log(
            intent.actor,
            "zone.change",
            f"{CRUEL_REVIVAL_NAME}: returned {returned_ref} from graveyard to {intent.actor}'s hand.",
            {
                "object": returned_ref,
                "from_zone": "graveyard",
                "to_zone": "hand",
                "owner": intent.actor,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[getattr(moved, "object_id", target_zombie.object_id)],
            changed_players=[intent.actor],
        )

    return {
        "destroyed": destroyed_refs,
        "returned": returned_ref,
        "creature_legal": creature_legal,
        "zombie_legal": zombie_legal,
    }


def execute_p2_b3_26_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, PhyresisOutbreakIntent):
        return execute_phyresis_outbreak_intent(sink, intent)
    if isinstance(intent, CruelRevivalIntent):
        return execute_cruel_revival_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-26 intent: {type(intent).__name__}")


P2_B3_26_HANDLERS: tuple[Any, ...] = ()


# === p2_b6_21_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PURPHOROS_ORACLE_ID = "e190f086-ebee-447f-907f-7b37ec8824ac"
PURPHOROS_NAME = "Purphoros's Intervention"
PURPHOROS_TEMPLATE_ID = "p2-b6-21-purphoross-intervention-v1"
PURPHOROS_OP = "p2_b6_21_purphoross_intervention"
PURPHOROS_TARGET_OP = "p2_b6_21_purphoross_intervention_target"
PURPHOROS_HANDLER_ID = "choice.p2_b6_21.purphoross_intervention.v1"
PURPHOROS_TARGET_HANDLER_ID = "choice.p2_b6_21.purphoross_intervention_target.v1"
PURPHOROS_CAPABILITY = "spell.purphoross_intervention.modal_x_elemental_or_twice_x_damage"
PURPHOROS_EVENT = "p2.b6_21.purphoross_intervention.resolved"
PURPHOROS_END_STEP_SAC_EVENT = "p2.b6_21.purphoross_intervention.end_step_sacrifice"
PURPHOROS_END_STEP_SAC_STATS_KEY = "p2_b6_21_purphoros_end_step_sacrifices"
PURPHOROS_MODE_TOKEN = "token"
PURPHOROS_MODE_DAMAGE = "damage"
PURPHOROS_TOKEN_NAME = "Elemental"
PURPHOROS_TOKEN_KEYWORDS = ("trample", "haste")

STEER_CLEAR_ORACLE_ID = "2c22af49-c6ef-4de6-bb84-6b3e99879148"
STEER_CLEAR_NAME = "Steer Clear"
STEER_CLEAR_TEMPLATE_ID = "p2-b6-21-steer-clear-v1"
STEER_CLEAR_OP = "p2_b6_21_steer_clear"
STEER_CLEAR_HANDLER_ID = "choice.p2_b6_21.steer_clear.v1"
STEER_CLEAR_CAPABILITY = "spell.steer_clear.combat_creature_damage_mount_bonus"
STEER_CLEAR_EVENT = "p2.b6_21.steer_clear.resolved"
STEER_CLEAR_MOUNT_SNAPSHOT_KEY = "controlled_mount_as_cast"
STEER_CLEAR_BASE_DAMAGE = 2
STEER_CLEAR_MOUNT_DAMAGE = 4

P2_B6_21_ORACLE_IDS: dict[str, str] = {
    PURPHOROS_NAME: PURPHOROS_ORACLE_ID,
    STEER_CLEAR_NAME: STEER_CLEAR_ORACLE_ID,
}

P2_B6_21_OPS: frozenset[str] = frozenset(
    {
        PURPHOROS_OP,
        PURPHOROS_TARGET_OP,
        STEER_CLEAR_OP,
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
    if oracle_id:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if isinstance(by_oid, Mapping) and oracle_id in by_oid:
            return by_oid[oracle_id]
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[set[str], set[str]]:
    types: set[str] = set()
    subtypes: set[str] = set()

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for raw_t in ann.get("types", ()) or ():
            if isinstance(raw_t, str) and raw_t.strip():
                types.add(raw_t.strip().lower())
        for raw_st in ann.get("subtypes", ()) or ():
            if isinstance(raw_st, str) and raw_st.strip():
                subtypes.add(raw_st.strip().lower())
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            parsed_t, parsed_st, _ = type_parts(tl)
            types.update(parsed_t)
            subtypes.update(parsed_st)

    record = _card_record_for(host_or_query, card)
    if record is not None:
        tl = getattr(record, "type_line", None) or ""
        if tl:
            parsed_t, parsed_st, _ = type_parts(tl)
            types.update(parsed_t)
            subtypes.update(parsed_st)

    return types, subtypes


def _is_creature(host_or_query: Any, card: Any) -> bool:
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "planeswalker" in types


def _is_mount(host_or_query: Any, card: Any) -> bool:
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    return "mount" in subtypes


def _is_attacking_or_blocking(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    idents = {i for i in (oid, ref) if i}

    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            if any(k in idents for k in attackers.keys()):
                return True
        elif isinstance(attackers, (list, tuple, set)):
            for entry in attackers:
                if isinstance(entry, str) and entry in idents:
                    return True
                entry_id = getattr(entry, "object_id", None) or getattr(entry, "ref", None)
                if isinstance(entry_id, str) and entry_id in idents:
                    return True

        blockers = getattr(combat, "blockers", None)
        if isinstance(blockers, Mapping):
            for k, v in blockers.items():
                if isinstance(k, str) and k in idents:
                    return True
                if isinstance(v, str) and v in idents:
                    return True
                if isinstance(v, (list, tuple, set)):
                    for b in v:
                        if isinstance(b, str) and b in idents:
                            return True

        attacking_attr = getattr(combat, "attacking_creatures", None)
        if isinstance(attacking_attr, (list, tuple, set, Mapping)) and any(i in attacking_attr for i in idents):
            return True
        blocking_attr = getattr(combat, "blocking_creatures", None)
        if isinstance(blocking_attr, (list, tuple, set, Mapping)) and any(i in blocking_attr for i in idents):
            return True

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("attacking") is True or ann.get("is_attacking") is True:
            return True
        if ann.get("blocking") is True or ann.get("is_blocking") is True:
            return True
    return False


def _next_synthetic_object_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while f"{prefix}_{idx}" in cards:
        idx += 1
    return f"{prefix}_{idx}"


def _next_synthetic_ref(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    existing_refs = {str(getattr(c, "ref", "") or "") for c in cards.values()}
    idx = 1
    while f"{prefix}:{idx}" in existing_refs:
        idx += 1
    return f"{prefix}:{idx}"


def _log_event(
    host: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = _resolve_state(host)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "main") or "main"),
                step=str(getattr(state, "step", "main") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _normalize_x_value(raw: Any) -> int:
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return max(0, raw)
    return 0


def resolve_purphoros_x(item: Any, effect: Mapping[str, Any] | None = None) -> int:
    if isinstance(effect, Mapping):
        for key in ("x_value", "chosen_x", "x"):
            if key in effect and effect[key] is not None:
                return _normalize_x_value(effect[key])
    if item is not None:
        item_x = getattr(item, "x_value", None)
        if item_x is not None:
            return _normalize_x_value(item_x)
        ctx = getattr(item, "context", None)
        if isinstance(ctx, Mapping):
            for key in ("x_value", "chosen_x", "x"):
                if key in ctx and ctx[key] is not None:
                    return _normalize_x_value(ctx[key])
    return 0


def _battlefield_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return [c for c in cards.values() if getattr(c, "zone", None) == "battlefield"]


# ---------------------------------------------------------------------------
# Purphoros's Intervention queries & delayed sacrifice helper
# ---------------------------------------------------------------------------

def legal_purphoros_damage_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of creatures and planeswalkers on the battlefield."""
    refs: list[str] = []
    for card in _battlefield_cards(host_or_query):
        if _is_creature(host_or_query, card) or _is_planeswalker(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_purphoros_modes(host_or_query: Any) -> tuple[str, ...]:
    modes = [PURPHOROS_MODE_TOKEN]
    if legal_purphoros_damage_targets(host_or_query):
        modes.append(PURPHOROS_MODE_DAMAGE)
    return tuple(modes)


def resolve_purphoros_delayed_end_step_sacrifices(
    host: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[str, ...]:
    """Resolve pending Purphoros's Intervention end-step sacrifice riders.

    CR 603.7: The delayed triggered ability sacrifices the Elemental token at
    the beginning of the next end step if it is still on the battlefield.
    """
    state = _resolve_state(host)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    sacrificed_refs: list[str] = []

    for seat, player in players.items():
        stats = getattr(player, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(PURPHOROS_END_STEP_SAC_STATS_KEY)
        if not isinstance(riders, list) or not riders:
            continue

        remaining: list[dict[str, Any]] = []
        for rider in riders:
            if not isinstance(rider, Mapping):
                continue
            token_oid = str(rider.get("token_object_id") or "")
            token_ref = str(rider.get("token_ref") or "")
            controller = str(rider.get("controller") or seat)
            card = cards.get(token_oid) if token_oid else _card_by_ref(host, token_ref)

            if card is None or getattr(card, "zone", None) != "battlefield":
                # Token already left the battlefield (CR 400.7).
                continue

            if turn_sequence is not None:
                sched_turn = rider.get("scheduled_turn_sequence")
                if isinstance(sched_turn, int) and sched_turn > turn_sequence:
                    remaining.append(dict(rider))
                    continue

            old_zone = card.zone
            old_controller = getattr(card, "controller", controller)
            owner = getattr(card, "owner", old_controller)

            move_fn = getattr(host, "move_card", None)
            if callable(move_fn):
                move_fn(card.object_id, "graveyard", controller=owner)
            else:
                src_player = players.get(old_controller)
                if src_player is not None and isinstance(src_player.zones.get(old_zone), list):
                    try:
                        src_player.zones[old_zone].remove(card.object_id)
                    except ValueError:
                        pass
                card.zone = "graveyard"
                card.controller = owner
                dst_player = players.get(owner)
                if dst_player is not None:
                    dst_player.zones.setdefault("graveyard", []).append(card.object_id)

            sacrificed_refs.append(str(getattr(card, "ref", token_ref) or token_ref))
            _log_event(
                host,
                controller,
                PURPHOROS_END_STEP_SAC_EVENT,
                f"Sacrificed {PURPHOROS_TOKEN_NAME} token at the beginning of the end step.",
                {
                    "token_ref": token_ref,
                    "token_object_id": token_oid,
                    "controller": controller,
                    "source_ref": str(rider.get("source_ref") or ""),
                    "turn_sequence": turn_sequence if turn_sequence is not None else _current_turn_sequence(host),
                },
            )

        if remaining:
            stats[PURPHOROS_END_STEP_SAC_STATS_KEY] = remaining
        else:
            stats.pop(PURPHOROS_END_STEP_SAC_STATS_KEY, None)

    return tuple(sacrificed_refs)


# ---------------------------------------------------------------------------
# Steer Clear queries & cast-time snapshot
# ---------------------------------------------------------------------------

def controls_mount(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` controls a Mount permanent on the battlefield."""
    if not controller:
        return False
    for card in _battlefield_cards(host_or_query):
        if getattr(card, "controller", None) == controller and _is_mount(host_or_query, card):
            return True
    return False


def snapshot_steer_clear_cast(host_or_query: Any, controller: str) -> bool:
    """Capture whether ``controller`` controlled a Mount as Steer Clear was cast."""
    return controls_mount(host_or_query, controller)


def legal_steer_clear_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of attacking or blocking creatures on the battlefield."""
    refs: list[str] = []
    for card in _battlefield_cards(host_or_query):
        if _is_creature(host_or_query, card) and _is_attacking_or_blocking(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(set(refs)))


def steer_clear_damage_amount(controlled_mount_as_cast: bool) -> int:
    return STEER_CLEAR_MOUNT_DAMAGE if controlled_mount_as_cast else STEER_CLEAR_BASE_DAMAGE


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PurphorosInterventionTokenIntent:
    controller: str
    source_ref: str
    x_value: int
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class PurphorosInterventionDamageIntent:
    controller: str
    source_ref: str
    target_ref: str
    x_value: int


@dataclass(frozen=True, slots=True)
class SteerClearDamageIntent:
    controller: str
    source_ref: str
    target_ref: str
    controlled_mount_as_cast: bool = False


P2_B6_21_INTENT_TYPES: tuple[type, ...] = (
    PurphorosInterventionTokenIntent,
    PurphorosInterventionDamageIntent,
    SteerClearDamageIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_purphoros_token(
    sink: Any,
    intent: PurphorosInterventionTokenIntent,
) -> tuple[str, dict[str, Any]]:
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        raise SemanticNodeError("Game state cards mapping is unavailable.")
    if intent.controller not in players:
        raise SemanticNodeError(f"Unknown controller seat: {intent.controller}")

    x_val = max(0, int(intent.x_value))
    turn_seq = int(intent.turn_sequence or _current_turn_sequence(sink))

    token_oid = _next_synthetic_object_id(state, "token_elemental")
    token_ref = _next_synthetic_ref(state, "token:elemental")

    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=PURPHOROS_ORACLE_ID,
        printed_name=PURPHOROS_TOKEN_NAME,
        marked_damage=0,
        annotations={
            "is_token": True,
            "power": x_val,
            "toughness": 1,
            "base_power": x_val,
            "base_toughness": 1,
            "colors": ["R"],
            "types": ["Creature"],
            "subtypes": ["Elemental"],
            "keywords": list(PURPHOROS_TOKEN_KEYWORDS),
            "created_by_ref": intent.source_ref,
            "created_turn_sequence": turn_seq,
            "delayed_sacrifice_at_end_step": True,
        },
        zone="battlefield",
        owner=intent.controller,
        controller=intent.controller,
        is_token=True,
    )
    if hasattr(token, "entered_battlefield_turn_sequence"):
        token.entered_battlefield_turn_sequence = turn_seq
    cards[token_oid] = token
    players[intent.controller].zones.setdefault("battlefield", []).append(token_oid)

    player_state = players[intent.controller]
    if not isinstance(getattr(player_state, "stats", None), dict):
        player_state.stats = {}
    riders = player_state.stats.setdefault(PURPHOROS_END_STEP_SAC_STATS_KEY, [])
    riders.append(
        {
            "token_object_id": token_oid,
            "token_ref": token_ref,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "scheduled_turn_sequence": turn_seq,
        }
    )

    result = {
        "mode": PURPHOROS_MODE_TOKEN,
        "x_value": x_val,
        "token_object_id": token_oid,
        "token_ref": token_ref,
        "power": x_val,
        "toughness": 1,
        "colors": ("R",),
        "keywords": PURPHOROS_TOKEN_KEYWORDS,
        "scheduled_end_step_sacrifice": True,
    }
    _log_event(
        sink,
        intent.controller,
        PURPHOROS_EVENT,
        f"{PURPHOROS_NAME} created a {x_val}/1 red Elemental token with trample and haste.",
        result,
    )
    return intent.controller, result


def _execute_purphoros_damage(
    sink: Any,
    intent: PurphorosInterventionDamageIntent,
) -> tuple[str, dict[str, Any]]:
    target = _card_by_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        result = {
            "mode": PURPHOROS_MODE_DAMAGE,
            "x_value": max(0, int(intent.x_value)),
            "damage": max(0, int(intent.x_value)) * 2,
            "target_ref": intent.target_ref,
            "skipped": True,
            "reason": "target_left_battlefield",
        }
        _log_event(
            sink,
            intent.controller,
            PURPHOROS_EVENT,
            f"{PURPHOROS_NAME} damage mode skipped (target no longer on battlefield).",
            result,
        )
        return intent.controller, result

    is_creature = _is_creature(sink, target)
    is_planeswalker = _is_planeswalker(sink, target)
    if not (is_creature or is_planeswalker):
        result = {
            "mode": PURPHOROS_MODE_DAMAGE,
            "x_value": max(0, int(intent.x_value)),
            "damage": max(0, int(intent.x_value)) * 2,
            "target_ref": intent.target_ref,
            "skipped": True,
            "reason": "target_not_creature_or_planeswalker",
        }
        _log_event(
            sink,
            intent.controller,
            PURPHOROS_EVENT,
            f"{PURPHOROS_NAME} damage mode skipped (target illegal).",
            result,
        )
        return intent.controller, result

    x_val = max(0, int(intent.x_value))
    damage = x_val * 2
    applied: dict[str, Any] = {
        "mode": PURPHOROS_MODE_DAMAGE,
        "x_value": x_val,
        "damage": damage,
        "target_ref": intent.target_ref,
        "skipped": False,
    }

    if is_creature and damage > 0:
        before = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = before + damage
        applied["marked_damage"] = int(target.marked_damage)
    elif is_planeswalker and damage > 0:
        counters = getattr(target, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            target.counters = counters
        before = int(counters.get("loyalty", 0) or 0)
        after = max(0, before - damage)
        counters["loyalty"] = after
        applied["loyalty_before"] = before
        applied["loyalty_after"] = after

    _log_event(
        sink,
        intent.controller,
        PURPHOROS_EVENT,
        f"{PURPHOROS_NAME} dealt {damage} damage to {intent.target_ref}.",
        applied,
    )
    return intent.controller, applied


def _execute_steer_clear(
    sink: Any,
    intent: SteerClearDamageIntent,
) -> tuple[str, dict[str, Any]]:
    damage = steer_clear_damage_amount(bool(intent.controlled_mount_as_cast))
    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or not _is_creature(sink, target)
        or not _is_attacking_or_blocking(sink, target)
    ):
        result = {
            "target_ref": intent.target_ref,
            "damage": damage,
            "controlled_mount_as_cast": bool(intent.controlled_mount_as_cast),
            "skipped": True,
            "reason": "illegal_target",
        }
        _log_event(
            sink,
            intent.controller,
            STEER_CLEAR_EVENT,
            f"{STEER_CLEAR_NAME} skipped (target no longer attacking or blocking creature).",
            result,
        )
        return intent.controller, result

    before = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = before + damage
    result = {
        "target_ref": intent.target_ref,
        "damage": damage,
        "controlled_mount_as_cast": bool(intent.controlled_mount_as_cast),
        "marked_damage": int(target.marked_damage),
        "skipped": False,
    }
    _log_event(
        sink,
        intent.controller,
        STEER_CLEAR_EVENT,
        f"{STEER_CLEAR_NAME} dealt {damage} damage to {intent.target_ref}.",
        result,
    )
    return intent.controller, result


def execute_p2_b6_21_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, PurphorosInterventionTokenIntent):
        return _execute_purphoros_token(sink, intent)
    if isinstance(intent, PurphorosInterventionDamageIntent):
        return _execute_purphoros_damage(sink, intent)
    if isinstance(intent, SteerClearDamageIntent):
        return _execute_steer_clear(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_21 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_21_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_21_OPS:
        return None

    controller = str(
        raw_effect.get("controller")
        or raw_effect.get("player")
        or getattr(item, "controller", "")
        or ""
    )
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "ref", "")
        or ""
    )

    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    if op in (PURPHOROS_OP, PURPHOROS_TARGET_OP):
        bound["x_value"] = resolve_purphoros_x(item, raw_effect)
        bound["turn_sequence"] = _current_turn_sequence(host)
        return bound

    if op == STEER_CLEAR_OP:
        # Preserve an existing cast-time snapshot (CR 608.2h).
        if STEER_CLEAR_MOUNT_SNAPSHOT_KEY in raw_effect:
            bound[STEER_CLEAR_MOUNT_SNAPSHOT_KEY] = bool(raw_effect[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])
        else:
            item_ctx = getattr(item, "context", None)
            if isinstance(item_ctx, Mapping) and STEER_CLEAR_MOUNT_SNAPSHOT_KEY in item_ctx:
                bound[STEER_CLEAR_MOUNT_SNAPSHOT_KEY] = bool(item_ctx[STEER_CLEAR_MOUNT_SNAPSHOT_KEY])
            else:
                bound[STEER_CLEAR_MOUNT_SNAPSHOT_KEY] = snapshot_steer_clear_cast(host, controller)
        return bound

    return None
