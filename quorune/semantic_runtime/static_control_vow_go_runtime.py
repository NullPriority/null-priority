"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-193`` (``p2-b5-13``).

Cards covered:
1. Vow to Erebor (``f8961618-ae68-4d13-84eb-8b5464ce4971``)
   - ``Untap target creature you control. It gets +2/+2 until end of turn.
     If it's a Dwarf, you may attach an Equipment you control to it.``

2. Go Nuts! (``0efe1357-bfbb-42c0-9cc9-6a919d686c66``)
   - ``Teamwork 3 (As an additional cost to cast this spell, you may tap any
     number of creatures you control with total power 3 or more.)``
   - ``Choose one. If this spell was cast using teamwork, choose both instead.
     • Put a +1/+1 counter on target creature.
     • Target creature you control fights target creature an opponent controls.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import (
    SemanticNodeError,
    shared_bind_versioned_actor_source,
    shared_resolve_state_cards,
)

def _bind_actor_source_optional_ids(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Copy an effect and conditionally bind ``_source_ref`` and ``_source_object_id``."""
    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller
    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid
    return bound


# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VOW_TO_EREBOR_ORACLE_ID = "f8961618-ae68-4d13-84eb-8b5464ce4971"
VOW_TO_EREBOR_NAME = "Vow to Erebor"
VOW_TO_EREBOR_CAPABILITY = "spell.vow_to_erebor.untap_pump_dwarf_equip"
VOW_TO_EREBOR_TEMPLATE_ID = "p2-b5-13-vow-to-erebor-v1"
VOW_TO_EREBOR_OP = "p2_b5_13_vow_to_erebor"
VOW_TO_EREBOR_EQUIP_OP = "p2_b5_13_vow_to_erebor_equip"
VOW_TO_EREBOR_HANDLER_ID = "choice.p2_b5_13.vow_to_erebor.v1"
VOW_TO_EREBOR_EQUIP_HANDLER_ID = "choice.p2_b5_13.vow_to_erebor_equip.v1"
VOW_TO_EREBOR_EVENT = "p2.b5_13.vow_to_erebor.resolved"
VOW_TO_EREBOR_EQUIP_EVENT = "p2.b5_13.vow_to_erebor.equipped"
VOW_TO_EREBOR_ANNOTATION = "p2_b5_13_vow_to_erebor_pump"
VOW_TO_EREBOR_STATS_KEY = "p2_b5_13_vow_to_erebor_pumps"
VOW_TO_EREBOR_POWER_BONUS = 2
VOW_TO_EREBOR_TOUGHNESS_BONUS = 2

GO_NUTS_ORACLE_ID = "0efe1357-bfbb-42c0-9cc9-6a919d686c66"
GO_NUTS_NAME = "Go Nuts!"
GO_NUTS_CAPABILITY = "spell.go_nuts.teamwork_modal_counter_or_fight"
GO_NUTS_TEAMWORK_TEMPLATE_ID = "p2-b5-13-go-nuts-teamwork-v1"
GO_NUTS_TEMPLATE_ID = "p2-b5-13-go-nuts-v1"
GO_NUTS_TEAMWORK_OP = "p2_b5_13_go_nuts_teamwork"
GO_NUTS_OP = "p2_b5_13_go_nuts"
GO_NUTS_HANDLER_ID = "choice.p2_b5_13.go_nuts.v1"
GO_NUTS_EVENT = "p2.b5_13.go_nuts.resolved"
GO_NUTS_TEAMWORK_THRESHOLD = 3
GO_NUTS_MODE_COUNTER = "counter"
GO_NUTS_MODE_FIGHT = "fight"
GO_NUTS_MODES = (GO_NUTS_MODE_COUNTER, GO_NUTS_MODE_FIGHT)

P2_B5_13_ORACLE_IDS: dict[str, str] = {
    VOW_TO_EREBOR_NAME: VOW_TO_EREBOR_ORACLE_ID,
    GO_NUTS_NAME: GO_NUTS_ORACLE_ID,
}

P2_B5_13_OPS: frozenset[str] = frozenset(
    {
        VOW_TO_EREBOR_OP,
        VOW_TO_EREBOR_EQUIP_OP,
        GO_NUTS_TEAMWORK_OP,
        GO_NUTS_OP,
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
from ..target_predicates import controlled_creature_refs_unsorted


from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield




from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record


from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line


from .semantic_runtime_helpers_03 import shared_is_creature_card_ae813483 as _is_creature_card


def _is_dwarf(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "dwarf" in type_parts(tl)[1]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("all_creature_types") is True:
            return True
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "dwarf" for s in subtypes):
                return True
    return False


def _is_equipment(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, subtypes, _ = type_parts(tl)
        if "equipment" in subtypes and ("artifact" in types or "equipment" in subtypes):
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_equipment") is True:
            return True
        subtypes = annotations.get("subtypes")
        if isinstance(subtypes, (list, tuple, set, frozenset)):
            if any(str(s).lower() == "equipment" for s in subtypes):
                return True
    return False


def _card_power(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    def _parse_int(val: Any, *, allow_float: bool = False) -> int | None:
        if isinstance(val, bool) or val is None:
            return None
        if isinstance(val, int) or (allow_float and isinstance(val, float)):
            return int(val)
        if isinstance(val, str) and (s := val.strip()).lstrip("-").isdigit() and s not in ("", "-"):
            return int(s)
        return None
    oid = getattr(card, "object_id", None)
    hosts = (host_or_query, getattr(host_or_query, "host", None))
    if oid:
        for obj in hosts:
            if obj is None or not callable(fn := getattr(obj, "effective_power", None)):
                continue
            try:
                if (v := _parse_int(fn(str(oid)), allow_float=True)) is not None:
                    return v
            except Exception:
                continue
    if oid is not None:
        for obj in hosts:
            if obj is None or not callable(fn := getattr(obj, "_numeric_stat", None)):
                continue
            try:
                if (v := _parse_int(fn(oid, "power"), allow_float=True)) is not None:
                    return v
            except Exception:
                continue
    base = _parse_int(getattr(card, "power", None), allow_float=True)
    ann = getattr(card, "annotations", None)
    if base is None and isinstance(ann, Mapping):
        base = _parse_int(ann.get("power"), allow_float=True)
    if base is None and (rec := _lookup_card_record(host_or_query, card)) is not None:
        base = _parse_int(getattr(rec, "power", None), allow_float=True)
    total = 0 if base is None else base
    cmap = getattr(card, "counters", None)
    if isinstance(cmap, Mapping):
        total += (_parse_int(cmap.get("+1/+1")) or 0) - (_parse_int(cmap.get("-1/-1")) or 0)
    if isinstance(ann, Mapping):
        total += _parse_int(ann.get("power_mod")) or 0
    return total


from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_bd992ab6 as _ensure_annotations_list


def _ensure_card_annotations(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, dict):
        return anns
    new_anns: dict[str, Any] = dict(anns) if isinstance(anns, Mapping) else {}
    setattr(card, "annotations", new_anns)
    return new_anns


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list


from ..counter_state import ensure_card_counters_dict as _ensure_counters_dict


def _attach_equipment(state: Any, equipment: Any, target: Any) -> None:
    """Attach ``equipment`` to ``target`` on the battlefield (CR 301.5 / 701.3)."""
    eq_oid = str(getattr(equipment, "object_id", "") or "")
    tgt_oid = str(getattr(target, "object_id", "") or "")
    if not eq_oid or not tgt_oid:
        return
    cards = getattr(state, "cards", None) or {}
    old_host_id = getattr(equipment, "attached_to", None)
    if old_host_id and old_host_id != tgt_oid:
        old_host = cards.get(old_host_id)
        if old_host is not None:
            old_atts = getattr(old_host, "attachments", None)
            if isinstance(old_atts, list):
                old_atts[:] = [a for a in old_atts if a != eq_oid]
    equipment.attached_to = tgt_oid
    tgt_atts = getattr(target, "attachments", None)
    if not isinstance(tgt_atts, list):
        tgt_atts = []
        setattr(target, "attachments", tgt_atts)
    if eq_oid not in tgt_atts:
        tgt_atts.append(eq_oid)


from .semantic_runtime_helpers_03 import (
    shared_current_turn_sequence_d6fcaa9f as _shared_current_turn_sequence,
    shared_resolve_state_87928090 as _shared_resolve_state,
)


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
    state = _shared_resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_shared_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )
from .semantic_runtime_helpers_03 import shared_build_teamwork_declaration_explicit


def build_teamwork_declaration(
    host_or_query: Any,
    declared: bool,
    tap_refs: tuple[str, ...] = (),
    *,
    threshold: int = GO_NUTS_TEAMWORK_THRESHOLD,
) -> Any:
    """Build a ``TeamworkDeclaration`` reusing the canonical casting owner."""
    return shared_build_teamwork_declaration_explicit(
        host_or_query,
        tap_refs,
        threshold=threshold,
        declared=declared,
        error_cls=ValueError,
        error_message="Teamwork tap object not found: {ref}",
    )


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_creatures_controlled_by(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield controlled by ``controller``."""
    return controlled_creature_refs_unsorted(
        host_or_query,
        controller,
        on_battlefield_fn=_on_battlefield,
        controller_fn=_card_controller,
        is_creature_fn=_is_creature_card,
    )


def legal_all_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_opponent_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield controlled by opponents."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        ref = str(getattr(card, "ref", "") or "")
        ctrl = str(getattr(card, "controller", None) or getattr(card, "owner", "") or "")
        if ref and ctrl and ctrl != controller and _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_equipment_controlled_by(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all Equipment on the battlefield controlled by ``controller``."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and _is_equipment(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VowToEreborIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    equipment_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class VowToEreborEquipIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    equipment_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class GoNutsIntent:
    actor: str
    source_ref: str
    teamwork_declared: bool
    teamwork_tap_refs: tuple[str, ...]
    modes: tuple[str, ...]
    counter_target_ref: str | None
    fight_source_ref: str | None
    fight_target_ref: str | None
    turn_sequence: int


P2_B5_13_INTENT_TYPES = (
    VowToEreborIntent,
    VowToEreborEquipIntent,
    GoNutsIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_13_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_13_OPS:
        return None
    bound = shared_bind_versioned_actor_source(host, item, raw_effect, version_key="p2_b5_13_version", op=op, bind_fn=_bind_actor_source_optional_ids)

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op in (VOW_TO_EREBOR_OP, VOW_TO_EREBOR_EQUIP_OP):
            for key in ("target_ref", "equipment_ref"):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]
        elif op in (GO_NUTS_OP, GO_NUTS_TEAMWORK_OP):
            for key in (
                "teamwork_declared",
                "teamwork_tap_refs",
                "mode",
                "modes",
                "counter_target_ref",
                "fight_source_ref",
                "fight_target_ref",
            ):
                if key not in bound and key in item_ctx and item_ctx[key] is not None:
                    bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets and op in (VOW_TO_EREBOR_OP, VOW_TO_EREBOR_EQUIP_OP):
        if "target_ref" not in bound and isinstance(targets[0], str):
            bound["target_ref"] = targets[0]

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_vow_to_erebor(
    sink: Any,
    intent: VowToEreborIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref

    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "untapped": False,
            "pumped": False,
            "is_dwarf": False,
            "equipped_ref": None,
            "reason": "no_legal_creature_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            VOW_TO_EREBOR_EVENT,
            f"{VOW_TO_EREBOR_NAME}: no legal target creature",
            details,
        )
        return actor, details

    target = _card_by_ref(sink, target_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_card(sink, target)
        or _card_controller(target) != actor
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "untapped": False,
            "pumped": False,
            "is_dwarf": False,
            "equipped_ref": None,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            VOW_TO_EREBOR_EVENT,
            f"{VOW_TO_EREBOR_NAME}: illegal target {target_ref}",
            details,
        )
        return actor, details

    was_tapped = bool(getattr(target, "tapped", False))
    target.tapped = False

    # Layer 7c +2/+2 until end of turn pump annotation
    card_anns = _ensure_card_annotations(target)
    card_anns["power_mod"] = int(card_anns.get("power_mod", 0) or 0) + VOW_TO_EREBOR_POWER_BONUS
    card_anns["toughness_mod"] = int(card_anns.get("toughness_mod", 0) or 0) + VOW_TO_EREBOR_TOUGHNESS_BONUS

    pump_record = {
        "kind": VOW_TO_EREBOR_ANNOTATION,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_object_id": str(getattr(target, "object_id", "")),
        "power_bonus": VOW_TO_EREBOR_POWER_BONUS,
        "toughness_bonus": VOW_TO_EREBOR_TOUGHNESS_BONUS,
        "duration": "until_end_of_turn",
        "layer": "7c",
        "controller": actor,
        "turn_sequence": intent.turn_sequence,
    }
    _ensure_annotations_list(state).append(pump_record)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, VOW_TO_EREBOR_STATS_KEY).append(dict(pump_record))

    target_is_dwarf = _is_dwarf(sink, target)
    equipped_ref: str | None = None
    reason: str | None = None

    if target_is_dwarf and intent.equipment_ref:
        eq = _card_by_ref(sink, intent.equipment_ref)
        if (
            eq is not None
            and _on_battlefield(eq)
            and _card_controller(eq) == actor
            and _is_equipment(sink, eq)
        ):
            _attach_equipment(state, eq, target)
            equipped_ref = intent.equipment_ref
        else:
            reason = "illegal_or_missing_equipment"
    elif not target_is_dwarf and intent.equipment_ref:
        reason = "target_not_dwarf"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "was_tapped": was_tapped,
        "untapped": True,
        "pumped": True,
        "power_bonus": VOW_TO_EREBOR_POWER_BONUS,
        "toughness_bonus": VOW_TO_EREBOR_TOUGHNESS_BONUS,
        "is_dwarf": target_is_dwarf,
        "equipped_ref": equipped_ref,
        "turn_sequence": intent.turn_sequence,
    }
    if reason is not None:
        details["reason"] = reason

    _log_event(
        sink,
        actor,
        VOW_TO_EREBOR_EVENT,
        (
            f"{VOW_TO_EREBOR_NAME}: untapped {target_ref}, +2/+2 until EOT"
            + (f", attached {equipped_ref}" if equipped_ref else "")
        ),
        details,
    )
    return actor, details


def _execute_vow_to_erebor_equip(
    sink: Any,
    intent: VowToEreborEquipIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target_ref = intent.target_ref
    eq_ref = intent.equipment_ref

    if not target_ref or not eq_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "equipment_ref": eq_ref,
            "attached": False,
            "reason": "declined_or_missing",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    target = _card_by_ref(sink, target_ref)
    eq = _card_by_ref(sink, eq_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or not _is_creature_card(sink, target)
        or _card_controller(target) != actor
        or not _is_dwarf(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "equipment_ref": eq_ref,
            "attached": False,
            "reason": "target_not_legal_dwarf",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    if (
        eq is None
        or not _on_battlefield(eq)
        or _card_controller(eq) != actor
        or not _is_equipment(sink, eq)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "equipment_ref": eq_ref,
            "attached": False,
            "reason": "illegal_or_missing_equipment",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    _attach_equipment(state, eq, target)
    details = {
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "equipment_ref": eq_ref,
        "attached": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        VOW_TO_EREBOR_EQUIP_EVENT,
        f"{VOW_TO_EREBOR_NAME}: attached {eq_ref} to Dwarf {target_ref}",
        details,
    )
    return actor, details


def _execute_go_nuts(
    sink: Any,
    intent: GoNutsIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    tapped_refs: list[str] = []

    if intent.teamwork_declared:
        declaration = build_teamwork_declaration(
            sink,
            True,
            intent.teamwork_tap_refs,
            threshold=GO_NUTS_TEAMWORK_THRESHOLD,
        )
        source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
        if declaration.identities:
            # Validate power and tap creatures if not already tapped during casting.
            total_power = 0
            selected_cards = []
            for ident in declaration.identities:
                card = _card_by_object_id_or_ref(sink, ident.object_id)
                if (
                    card is None
                    or not _on_battlefield(card)
                    or _card_controller(card) != actor
                    or not _is_creature_card(sink, card)
                ):
                    raise ValueError(
                        f"Teamwork creature is no longer legal: {ident.object_ref}"
                    )
                if source_card is not None and card.object_id == source_card.object_id:
                    raise ValueError("Source spell cannot pay its own teamwork cost")
                selected_cards.append(card)
                total_power += _card_power(sink, card)
            if total_power < declaration.threshold:
                raise ValueError(
                    f"Insufficient total power for teamwork ({total_power} < {declaration.threshold})"
                )
            for card in selected_cards:
                if not getattr(card, "tapped", False):
                    card.tapped = True
                tapped_refs.append(str(getattr(card, "ref", "")))
        modes = GO_NUTS_MODES
    else:
        modes = intent.modes

    counter_applied = False
    counter_target_ref = intent.counter_target_ref
    counters_after: int | None = None

    # CR 608.2c: execute chosen modes in printed order.
    if GO_NUTS_MODE_COUNTER in modes and counter_target_ref:
        target = _card_by_ref(sink, counter_target_ref)
        if target is not None and _on_battlefield(target) and _is_creature_card(sink, target):
            counters = _ensure_counters_dict(target)
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
            counters_after = counters["+1/+1"]
            counter_applied = True

    fought = False
    fight_source_ref = intent.fight_source_ref
    fight_target_ref = intent.fight_target_ref
    damage_to_opponent_creature = 0
    damage_to_own_creature = 0

    if GO_NUTS_MODE_FIGHT in modes and fight_source_ref and fight_target_ref:
        own = _card_by_ref(sink, fight_source_ref)
        opp = _card_by_ref(sink, fight_target_ref)
        if (
            own is not None
            and opp is not None
            and _on_battlefield(own)
            and _on_battlefield(opp)
            and _is_creature_card(sink, own)
            and _is_creature_card(sink, opp)
            and _card_controller(own) == actor
            and _card_controller(opp) != actor
        ):
            own_power = max(0, _card_power(sink, own))
            opp_power = max(0, _card_power(sink, opp))
            opp.marked_damage = int(getattr(opp, "marked_damage", 0) or 0) + own_power
            own.marked_damage = int(getattr(own, "marked_damage", 0) or 0) + opp_power
            damage_to_opponent_creature = own_power
            damage_to_own_creature = opp_power
            fought = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "teamwork_declared": intent.teamwork_declared,
        "teamwork_threshold": GO_NUTS_TEAMWORK_THRESHOLD,
        "teamwork_tapped_refs": tapped_refs,
        "modes": list(modes),
        "counter_target_ref": counter_target_ref,
        "counter_applied": counter_applied,
        "counters_after": counters_after,
        "fight_source_ref": fight_source_ref,
        "fight_target_ref": fight_target_ref,
        "fought": fought,
        "damage_to_opponent_creature": damage_to_opponent_creature,
        "damage_to_own_creature": damage_to_own_creature,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        GO_NUTS_EVENT,
        (
            f"{GO_NUTS_NAME}: teamwork={intent.teamwork_declared}, "
            f"modes={list(modes)}, counter={counter_applied}, fought={fought}"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_13_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, VowToEreborIntent):
        return _execute_vow_to_erebor(sink, intent)
    if isinstance(intent, VowToEreborEquipIntent):
        return _execute_vow_to_erebor_equip(sink, intent)
    if isinstance(intent, GoNutsIntent):
        return _execute_go_nuts(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_13 intent: {type(intent).__name__}")
