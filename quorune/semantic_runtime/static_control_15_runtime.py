"""Consolidated P2 Stage B runtime module: static_control_15_runtime.

Bundles: p2_b7_14_runtime, p2_b7_17_runtime, p2_b7_31_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_02 import shared_card_by_oid_687b2761 as _card_by_oid
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from .semantic_runtime_helpers_01 import shared_extract_target_ref_8673c423 as _extract_target_ref


# === p2_b7_14_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PRISMARI_APPRENTICE_NAME = "Prismari Apprentice"
PRISMARI_APPRENTICE_TEMPLATE_ID = "p2-b7-14-prismari-apprentice-v1"
PRISMARI_APPRENTICE_OP = "p2_b7_14_prismari_apprentice"
PRISMARI_APPRENTICE_HANDLER_ID = "choice.p2_b7_14.prismari_apprentice.v1"
PRISMARI_APPRENTICE_CAPABILITY = (
    "trigger.prismari_apprentice.magecraft_unblockable_conditional_counter"
)
PRISMARI_APPRENTICE_EVENT = "p2.b7_14.prismari_apprentice.resolved"
PRISMARI_APPRENTICE_STATS_KEY = "p2_b7_14_prismari_apprentice_records"
_MAGECRAFT_SPELL_TYPES: frozenset[str] = frozenset({"instant", "sorcery"})

RESOLUTE_STRIKE_NAME = "Resolute Strike"
RESOLUTE_STRIKE_TEMPLATE_ID = "p2-b7-14-resolute-strike-v1"
RESOLUTE_STRIKE_OP = "p2_b7_14_resolute_strike"
RESOLUTE_STRIKE_HANDLER_ID = "choice.p2_b7_14.resolute_strike.v1"
RESOLUTE_STRIKE_CAPABILITY = (
    "spell.resolute_strike.pump_warrior_optional_attach_equipment"
)
RESOLUTE_STRIKE_EVENT = "p2.b7_14.resolute_strike.resolved"
RESOLUTE_STRIKE_STATS_KEY = "p2_b7_14_resolute_strike_records"

P2_B7_14_OPS: frozenset[str] = frozenset(
    {
        PRISMARI_APPRENTICE_OP,
        RESOLUTE_STRIKE_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------















def _card_mana_value(host_or_query: Any, card: Any) -> int | None:
    if card is None:
        return None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        mv = ann.get("mana_value")
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return int(mv)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        mv = getattr(rec, "mana_value", None)
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return int(mv)
    return None






def _find_card_for_item(host_or_query: Any, source_ref: str, item: Any | None = None) -> Any | None:
    if source_ref:
        card = _card_by_ref(host_or_query, source_ref)
        if card is not None:
            return card
    if item is not None:
        source_oid = getattr(item, "source_object_id", None)
        if source_oid:
            card = _card_by_oid(host_or_query, str(source_oid))
            if card is not None:
                return card
    return None


# ---------------------------------------------------------------------------
# Prismari Apprentice helpers
# ---------------------------------------------------------------------------

def prismari_apprentice_should_trigger(
    host_or_query: Any,
    controller: str,
    *,
    spell_controller: str = "",
    spell_ref: str = "",
    spell_types: Sequence[str] = (),
    is_copy: bool = False,
) -> bool:
    """Return True iff Prismari Apprentice's Magecraft triggers (CR 603.2, CR 707.10)."""
    _ = is_copy
    spell_card = _card_by_ref(host_or_query, spell_ref) if spell_ref else None
    eff_ctrl = spell_controller or str(getattr(spell_card, "controller", "") or "")
    if not eff_ctrl or eff_ctrl != controller:
        return False
    types_seen = {str(t).strip().lower() for t in spell_types if str(t).strip()}
    if spell_card is not None:
        card_types, _ = _card_types_and_subtypes(host_or_query, spell_card)
        types_seen.update(card_types)
    return bool(types_seen & _MAGECRAFT_SPELL_TYPES)


def resolve_spell_mana_value(
    host_or_query: Any,
    effect: Mapping[str, Any],
    *,
    spell_ref: str = "",
) -> int:
    """Resolve the mana value of the spell that triggered Magecraft (CR 202.3)."""
    raw = effect.get("spell_mana_value")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return int(raw)
    if spell_ref:
        spell_card = _card_by_ref(host_or_query, spell_ref)
        mv = _card_mana_value(host_or_query, spell_card)
        if mv is not None:
            return mv
    return 0


def is_cant_be_blocked_this_turn(card: Any, turn_sequence: int) -> bool:
    """Return True iff ``card`` has an active can't-be-blocked-this-turn grant."""
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    turns = ann.get("cant_be_blocked_turns")
    if isinstance(turns, (list, tuple, set, frozenset)) and turn_sequence in turns:
        return True
    return ann.get("cant_be_blocked_until_turn") == turn_sequence


# ---------------------------------------------------------------------------
# Resolute Strike helpers
# ---------------------------------------------------------------------------

def is_warrior_creature(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` is a Warrior permanent."""
    if card is None:
        return False
    _, subtypes = _card_types_and_subtypes(host_or_query, card)
    return "warrior" in subtypes


def controlled_equipment_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all Equipment permanents controlled by ``controller`` on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        _, subtypes = _card_types_and_subtypes(host_or_query, card)
        if "equipment" not in subtypes:
            continue
        ref = getattr(card, "ref", None)
        if ref:
            refs.append(str(ref))
    return tuple(refs)


def attach_equipment_to_creature(
    state: Any,
    equipment_card: Any,
    target_card: Any,
) -> str | None:
    """Attach ``equipment_card`` to ``target_card`` (CR 301.5, CR 701.3a).

    Returns the previous host ``object_id`` if detached from another permanent.
    """
    cards = getattr(state, "cards", None) or {}
    eq_oid = str(getattr(equipment_card, "object_id", "") or "")
    target_oid = str(getattr(target_card, "object_id", "") or "")
    target_ref = str(getattr(target_card, "ref", "") or "")

    previous_host_oid = getattr(equipment_card, "attached_to", None)
    if previous_host_oid and previous_host_oid != target_oid:
        prev_host = cards.get(previous_host_oid)
        if prev_host is not None:
            prev_attachments = getattr(prev_host, "attachments", None)
            if isinstance(prev_attachments, list) and eq_oid in prev_attachments:
                prev_attachments.remove(eq_oid)

    equipment_card.attached_to = target_oid
    eq_ann = getattr(equipment_card, "annotations", None)
    if not isinstance(eq_ann, dict):
        eq_ann = {}
        equipment_card.annotations = eq_ann
    eq_ann["attached_to_ref"] = target_ref

    attachments = getattr(target_card, "attachments", None)
    if isinstance(attachments, list):
        if eq_oid and eq_oid not in attachments:
            attachments.append(eq_oid)
    else:
        target_card.attachments = [eq_oid] if eq_oid else []

    return str(previous_host_oid) if previous_host_oid else None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PrismariApprenticeMagecraftIntent:
    controller: str
    source_ref: str
    spell_ref: str = ""
    spell_mana_value: int = 0
    is_copy: bool = False
    capability: str = PRISMARI_APPRENTICE_CAPABILITY


@dataclass(frozen=True)
class ResoluteStrikeIntent:
    controller: str
    source_ref: str
    target_ref: str
    equipment_ref: str | None = None
    capability: str = RESOLUTE_STRIKE_CAPABILITY


P2_B7_14_INTENT_TYPES = (
    PrismariApprenticeMagecraftIntent,
    ResoluteStrikeIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_prismari_apprentice(
    sink: Any,
    intent: PrismariApprenticeMagecraftIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None

    granted_unblockable = False
    added_counter = False
    reason = ""

    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        reason = "source_not_on_battlefield"
    else:
        ann = getattr(source_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            source_card.annotations = ann
        turns = ann.get("cant_be_blocked_turns")
        if not isinstance(turns, list):
            turns = []
            ann["cant_be_blocked_turns"] = turns
        if tseq not in turns:
            turns.append(tseq)
        ann["cant_be_blocked_until_turn"] = tseq
        granted_unblockable = True

        if int(intent.spell_mana_value) >= 5:
            counters = getattr(source_card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                source_card.counters = counters
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
            added_counter = True
            reason = "unblockable_and_counter"
        else:
            reason = "unblockable_only"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "spell_mana_value": int(intent.spell_mana_value),
        "is_copy": bool(intent.is_copy),
        "turn_sequence": tseq,
        "granted_unblockable": granted_unblockable,
        "added_counter": added_counter,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, PRISMARI_APPRENTICE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        PRISMARI_APPRENTICE_EVENT,
        f"{PRISMARI_APPRENTICE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_resolute_strike(
    sink: Any,
    intent: ResoluteStrikeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None

    pumped = False
    is_warrior = False
    attached = False
    previous_host_oid: str | None = None
    reason = ""

    if target_card is None or getattr(target_card, "zone", None) != "battlefield":
        reason = "target_not_on_battlefield"
    else:
        t_ann = getattr(target_card, "annotations", None)
        if not isinstance(t_ann, dict):
            t_ann = {}
            target_card.annotations = t_ann
        eot_mods = t_ann.get("eot_modifiers")
        if not isinstance(eot_mods, list):
            eot_mods = []
            t_ann["eot_modifiers"] = eot_mods
        eot_mods.append(
            {
                "source_ref": intent.source_ref,
                "power_delta": 2,
                "toughness_delta": 2,
                "turn_sequence": tseq,
            }
        )
        pumped = True

        is_warrior = is_warrior_creature(sink, target_card)
        if not is_warrior:
            reason = "pumped_not_warrior"
        elif not intent.equipment_ref:
            reason = "pumped_warrior_no_attach"
        else:
            eq_card = _card_by_ref(sink, intent.equipment_ref)
            if (
                eq_card is None
                or getattr(eq_card, "zone", None) != "battlefield"
                or getattr(eq_card, "controller", None) != intent.controller
                or "equipment" not in _card_types_and_subtypes(sink, eq_card)[1]
            ):
                reason = "pumped_warrior_equipment_illegal"
            else:
                previous_host_oid = attach_equipment_to_creature(state, eq_card, target_card)
                attached = True
                reason = "pumped_warrior_attached_equipment"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "equipment_ref": intent.equipment_ref,
        "turn_sequence": tseq,
        "power_delta": 2 if pumped else 0,
        "toughness_delta": 2 if pumped else 0,
        "pumped": pumped,
        "is_warrior": is_warrior,
        "attached": attached,
        "previous_host_oid": previous_host_oid,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, RESOLUTE_STRIKE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        RESOLUTE_STRIKE_EVENT,
        f"{RESOLUTE_STRIKE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_14_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PrismariApprenticeMagecraftIntent):
        return _execute_prismari_apprentice(sink, intent)
    if isinstance(intent, ResoluteStrikeIntent):
        return _execute_resolute_strike(sink, intent)
    raise TypeError(f"Unsupported p2_b7_14 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_14_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_14_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == PRISMARI_APPRENTICE_OP:
            for key in (
                "spell_ref",
                "spell_controller",
                "spell_types",
                "spell_mana_value",
                "is_copy",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == RESOLUTE_STRIKE_OP:
            for key in ("target_ref", "targets", "equipment_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# === p2_b7_17_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ROOKIE_MISTAKE_NAME = "Rookie Mistake"
ROOKIE_MISTAKE_TEMPLATE_ID = "p2-b7-17-rookie-mistake-v1"
ROOKIE_MISTAKE_OP = "p2_b7_17_rookie_mistake"
ROOKIE_MISTAKE_HANDLER_ID = "choice.p2_b7_17.rookie_mistake.v1"
ROOKIE_MISTAKE_CAPABILITY = (
    "spell.rookie_mistake.dual_target_creature_plus0_2_minus2_0_eot"
)
ROOKIE_MISTAKE_EVENT = "p2.b7_17.rookie_mistake.resolved"
ROOKIE_MISTAKE_STATS_KEY = "p2_b7_17_rookie_mistake_records"
ROOKIE_MISTAKE_PT_MODS_KEY = "temp_pt_mods"

IRONSCALE_HYDRA_NAME = "Ironscale Hydra"
IRONSCALE_HYDRA_TEMPLATE_ID = "p2-b7-17-ironscale-hydra-v1"
IRONSCALE_HYDRA_OP = "p2_b7_17_ironscale_hydra"
IRONSCALE_HYDRA_HANDLER_ID = "choice.p2_b7_17.ironscale_hydra.v1"
IRONSCALE_HYDRA_CAPABILITY = (
    "replacement.ironscale_hydra.prevent_creature_combat_damage_add_counter"
)
IRONSCALE_HYDRA_EVENT = "p2.b7_17.ironscale_hydra.resolved"
IRONSCALE_HYDRA_STATS_KEY = "p2_b7_17_ironscale_hydra_records"

P2_B7_17_OPS: frozenset[str] = frozenset(
    {
        ROOKIE_MISTAKE_OP,
        IRONSCALE_HYDRA_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------











def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(str(t).strip().lower() for t in added_types if str(t).strip())
    return "creature" in types_found






def _apply_eot_pt_mod(
    card: Any,
    *,
    power_delta: int,
    toughness_delta: int,
    source_ref: str,
    turn_sequence: int,
) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        setattr(card, "annotations", ann)
    mods = ann.get(ROOKIE_MISTAKE_PT_MODS_KEY)
    if not isinstance(mods, list):
        mods = []
        ann[ROOKIE_MISTAKE_PT_MODS_KEY] = mods
    mod_entry = {
        "power_delta": int(power_delta),
        "toughness_delta": int(toughness_delta),
        "duration": "until_end_of_turn",
        "source_ref": source_ref,
        "turn_sequence": int(turn_sequence),
    }
    mods.append(mod_entry)
    return mod_entry


# ---------------------------------------------------------------------------
# Rookie Mistake helpers
# ---------------------------------------------------------------------------

def rookie_mistake_legal_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if not _card_is_creature(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def _target_is_legal_battlefield_creature(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    card = _card_by_ref(host_or_query, ref)
    if card is None:
        return None
    if getattr(card, "zone", None) != "battlefield":
        return None
    if getattr(card, "phased_out", False):
        return None
    if not _card_is_creature(host_or_query, card):
        return None
    return card


# ---------------------------------------------------------------------------
# Ironscale Hydra helpers
# ---------------------------------------------------------------------------

def ironscale_hydra_applies(
    host_or_query: Any,
    *,
    hydra_ref: str,
    recipient_ref: str,
    is_combat: bool,
    damage_amount: int,
    damage_source_ref: str = "",
    source_is_creature: bool | None = None,
    source_types: Sequence[str] = (),
) -> bool:
    """Return True iff Ironscale Hydra's damage-prevention replacement applies (CR 615.1)."""
    if int(damage_amount) <= 0:
        return False
    if not is_combat:
        return False
    if not hydra_ref or recipient_ref != hydra_ref:
        return False
    hydra_card = _card_by_ref(host_or_query, hydra_ref)
    if hydra_card is not None:
        if getattr(hydra_card, "zone", None) != "battlefield":
            return False
        if getattr(hydra_card, "phased_out", False):
            return False
    if source_is_creature is not None:
        return bool(source_is_creature)
    stypes = {str(t).strip().lower() for t in source_types if str(t).strip()}
    if "creature" in stypes:
        return True
    if damage_source_ref:
        src_card = _card_by_ref(host_or_query, damage_source_ref)
        if src_card is not None:
            return _card_is_creature(host_or_query, src_card)
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RookieMistakeIntent:
    controller: str
    source_ref: str
    boost_target_ref: str
    shrink_target_ref: str
    capability: str = ROOKIE_MISTAKE_CAPABILITY

    def __post_init__(self) -> None:
        if self.boost_target_ref and self.shrink_target_ref:
            if self.boost_target_ref == self.shrink_target_ref:
                raise SemanticNodeError(
                    f"{ROOKIE_MISTAKE_NAME} requires two distinct target creatures"
                )


@dataclass(frozen=True)
class IronscaleHydraPreventAndCounterIntent:
    controller: str
    source_ref: str
    damage_source_ref: str = ""
    recipient_ref: str = ""
    damage_amount: int = 0
    is_combat: bool = True
    can_be_prevented: bool = True
    source_is_creature: bool | None = None
    source_types: tuple[str, ...] = ()
    capability: str = IRONSCALE_HYDRA_CAPABILITY


P2_B7_17_INTENT_TYPES = (
    RookieMistakeIntent,
    IronscaleHydraPreventAndCounterIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_rookie_mistake(
    sink: Any,
    intent: RookieMistakeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)

    if not intent.boost_target_ref or not intent.shrink_target_ref:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "boost_target_ref": intent.boost_target_ref,
            "shrink_target_ref": intent.shrink_target_ref,
            "boost_applied": False,
            "shrink_applied": False,
            "fizzled": False,
            "reason": "insufficient_distinct_targets",
        }
        pstate = (getattr(state, "players", None) or {}).get(intent.controller)
        if pstate is not None:
            _ensure_stats_list(pstate, ROOKIE_MISTAKE_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            ROOKIE_MISTAKE_EVENT,
            f"{ROOKIE_MISTAKE_NAME}: insufficient distinct targets",
            details,
        )
        return intent.controller, details

    boost_card = _target_is_legal_battlefield_creature(sink, intent.boost_target_ref)
    shrink_card = _target_is_legal_battlefield_creature(sink, intent.shrink_target_ref)

    boost_applied = False
    shrink_applied = False
    if boost_card is not None:
        _apply_eot_pt_mod(
            boost_card,
            power_delta=0,
            toughness_delta=2,
            source_ref=intent.source_ref,
            turn_sequence=turn_seq,
        )
        boost_applied = True
    if shrink_card is not None:
        _apply_eot_pt_mod(
            shrink_card,
            power_delta=-2,
            toughness_delta=0,
            source_ref=intent.source_ref,
            turn_sequence=turn_seq,
        )
        shrink_applied = True

    fizzled = not boost_applied and not shrink_applied
    if fizzled:
        reason = "fizzled_all_targets_illegal"
    elif boost_applied and shrink_applied:
        reason = "applied_both"
    elif boost_applied:
        reason = "applied_boost_only"
    else:
        reason = "applied_shrink_only"

    details = {
        "source_ref": intent.source_ref,
        "boost_target_ref": intent.boost_target_ref,
        "shrink_target_ref": intent.shrink_target_ref,
        "boost_applied": boost_applied,
        "shrink_applied": shrink_applied,
        "fizzled": fizzled,
        "turn_sequence": turn_seq,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ROOKIE_MISTAKE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ROOKIE_MISTAKE_EVENT,
        f"{ROOKIE_MISTAKE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_ironscale_hydra(
    sink: Any,
    intent: IronscaleHydraPreventAndCounterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    applies = ironscale_hydra_applies(
        sink,
        hydra_ref=intent.source_ref,
        recipient_ref=intent.recipient_ref or intent.source_ref,
        is_combat=intent.is_combat,
        damage_amount=intent.damage_amount,
        damage_source_ref=intent.damage_source_ref,
        source_is_creature=intent.source_is_creature,
        source_types=intent.source_types,
    )

    prevented_damage = 0
    remaining_damage = max(0, int(intent.damage_amount))
    counters_added = 0
    reason = "not_applicable"

    if applies:
        if intent.can_be_prevented:
            prevented_damage = remaining_damage
            remaining_damage = 0
            reason = "prevented_and_added_counter"
        else:
            # CR 615.12 / Gatherer ruling: Ironscale Hydra still gets the +1/+1
            # counter even if the combat damage can't be prevented.
            reason = "unpreventable_still_added_counter"
        hydra_card = _card_by_ref(sink, intent.source_ref)
        if hydra_card is not None:
            counters = getattr(hydra_card, "counters", None)
            if not isinstance(counters, dict):
                counters = dict(counters) if isinstance(counters, Mapping) else {}
                setattr(hydra_card, "counters", counters)
            counters["+1/+1"] = int(counters.get("+1/+1", 0)) + 1
            counters_added = 1

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "damage_source_ref": intent.damage_source_ref,
        "recipient_ref": intent.recipient_ref or intent.source_ref,
        "damage_amount": int(intent.damage_amount),
        "is_combat": bool(intent.is_combat),
        "can_be_prevented": bool(intent.can_be_prevented),
        "applies": applies,
        "prevented_damage": prevented_damage,
        "remaining_damage": remaining_damage,
        "counters_added": counters_added,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, IRONSCALE_HYDRA_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        IRONSCALE_HYDRA_EVENT,
        f"{IRONSCALE_HYDRA_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_17_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RookieMistakeIntent):
        return _execute_rookie_mistake(sink, intent)
    if isinstance(intent, IronscaleHydraPreventAndCounterIntent):
        return _execute_ironscale_hydra(sink, intent)
    raise TypeError(f"Unsupported p2_b7_17 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_17_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_17_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == ROOKIE_MISTAKE_OP:
            for key in ("boost_target_ref", "shrink_target_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == IRONSCALE_HYDRA_OP:
            for key in (
                "damage_source_ref",
                "recipient_ref",
                "damage_amount",
                "is_combat",
                "can_be_prevented",
                "source_is_creature",
                "source_types",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound


# === p2_b7_31_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PACK_MASTIFF_NAME = "Pack Mastiff"
PACK_MASTIFF_TEMPLATE_ID = "p2-b7-31-pack-mastiff-v1"
PACK_MASTIFF_OP = "p2_b7_31_pack_mastiff"
PACK_MASTIFF_HANDLER_ID = "choice.p2_b7_31.pack_mastiff.v1"
PACK_MASTIFF_CAPABILITY = "activated.pack_mastiff.pump_named_pack_mastiff_plus_1_0"
PACK_MASTIFF_EVENT = "p2.b7_31.pack_mastiff.resolved"
PACK_MASTIFF_STATS_KEY = "p2_b7_31_pack_mastiff_records"
PACK_MASTIFF_PUMP_KEY = "p2_b7_31_pack_mastiff_pumps"

WAKEROOT_ELEMENTAL_NAME = "Wakeroot Elemental"
WAKEROOT_ELEMENTAL_TEMPLATE_ID = "p2-b7-31-wakeroot-elemental-v1"
WAKEROOT_ELEMENTAL_OP = "p2_b7_31_wakeroot_elemental"
WAKEROOT_ELEMENTAL_HANDLER_ID = "choice.p2_b7_31.wakeroot_elemental.v1"
WAKEROOT_ELEMENTAL_CAPABILITY = (
    "activated.wakeroot_elemental.untap_animate_land_5_5_elemental_haste"
)
WAKEROOT_ELEMENTAL_EVENT = "p2.b7_31.wakeroot_elemental.resolved"
WAKEROOT_ELEMENTAL_STATS_KEY = "p2_b7_31_wakeroot_elemental_records"
WAKEROOT_ELEMENTAL_ANIMATION_KEY = "p2_b7_31_wakeroot_elemental"

P2_B7_31_OPS: frozenset[str] = frozenset(
    {
        PACK_MASTIFF_OP,
        WAKEROOT_ELEMENTAL_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------









def _card_name(card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        override = ann.get("name_override") or ann.get("copied_name")
        if isinstance(override, str) and override:
            return override
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    return str(name) if name else ""












# ---------------------------------------------------------------------------
# Pack Mastiff helpers
# ---------------------------------------------------------------------------

def is_controlled_pack_mastiff_creature(
    host_or_query: Any,
    card: Any | None,
    controller: str,
) -> bool:
    """Return True iff ``card`` is a creature on the battlefield controlled by
    ``controller`` whose name is ``Pack Mastiff`` (CR 201.2)."""
    if card is None or not controller:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    if _card_name(card) != PACK_MASTIFF_NAME:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "creature" in types


def pack_mastiff_power_bonus_this_turn(
    host_or_query: Any,
    target_ref: str,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Return total ``+X/+0`` bonus applied to ``target_ref`` by Pack Mastiff
    this turn (0 if off-battlefield or no active pumps)."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return 0
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    pumps = ann.get(PACK_MASTIFF_PUMP_KEY)
    if not isinstance(pumps, list):
        return 0
    tseq = (
        _current_turn_sequence(host_or_query)
        if turn_sequence is None
        else int(turn_sequence)
    )
    total = 0
    for entry in pumps:
        if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == tseq:
            total += int(entry.get("power_delta", 0))
    return total


# ---------------------------------------------------------------------------
# Wakeroot Elemental helpers
# ---------------------------------------------------------------------------

def is_land_controlled_by(
    host_or_query: Any,
    card: Any | None,
    controller: str,
) -> bool:
    """Return True iff ``card`` is a land on the battlefield controlled by
    ``controller`` (CR 115.1a)."""
    if card is None or not controller:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    types, _ = _card_types_and_subtypes(host_or_query, card)
    return "land" in types


def legal_controlled_land_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of all lands on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and is_land_controlled_by(host_or_query, card, controller)
    ]
    return tuple(sorted(refs))


def wakeroot_elemental_animation_active(
    host_or_query: Any,
    target_ref: str,
) -> dict[str, Any] | None:
    """Return the active Wakeroot Elemental animation rider for ``target_ref``
    if it is still on the battlefield, or None (CR 400.7)."""
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or getattr(card, "zone", None) != "battlefield":
        return None
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return None
    rider = ann.get(WAKEROOT_ELEMENTAL_ANIMATION_KEY)
    if not isinstance(rider, Mapping):
        return None
    return dict(rider)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PackMastiffPumpIntent:
    controller: str
    source_ref: str
    power_delta: int = 1
    toughness_delta: int = 0
    capability: str = PACK_MASTIFF_CAPABILITY


@dataclass(frozen=True)
class WakerootElementalAnimateIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = WAKEROOT_ELEMENTAL_CAPABILITY


P2_B7_31_INTENT_TYPES = (
    PackMastiffPumpIntent,
    WakerootElementalAnimateIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_pack_mastiff_pump(
    sink: Any,
    intent: PackMastiffPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    cards = getattr(state, "cards", None) or {}
    affected_refs: list[str] = []

    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if not is_controlled_pack_mastiff_creature(sink, card, intent.controller):
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(card, "annotations", ann)
        pumps = ann.get(PACK_MASTIFF_PUMP_KEY)
        if not isinstance(pumps, list):
            pumps = []
            ann[PACK_MASTIFF_PUMP_KEY] = pumps
        pumps.append(
            {
                "source_ref": intent.source_ref,
                "controller": intent.controller,
                "turn_sequence": tseq,
                "power_delta": int(intent.power_delta),
                "toughness_delta": int(intent.toughness_delta),
                "until_end_of_turn": True,
            }
        )
        # Mirror into generic pt_modifiers list if used by downstream readers.
        pt_mods = ann.get("pt_modifiers")
        if not isinstance(pt_mods, list):
            pt_mods = []
            ann["pt_modifiers"] = pt_mods
        pt_mods.append(
            {
                "source_ref": intent.source_ref,
                "power": int(intent.power_delta),
                "toughness": int(intent.toughness_delta),
                "turn_sequence": tseq,
                "until_end_of_turn": True,
            }
        )
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            affected_refs.append(ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn_sequence": tseq,
        "power_delta": int(intent.power_delta),
        "toughness_delta": int(intent.toughness_delta),
        "until_end_of_turn": True,
        "affected_refs": affected_refs,
        "affected_count": len(affected_refs),
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, PACK_MASTIFF_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        PACK_MASTIFF_EVENT,
        f"{PACK_MASTIFF_NAME}: pumped {len(affected_refs)} Pack Mastiff(s) +{intent.power_delta}/+{intent.toughness_delta} until end of turn",
        details,
    )
    return intent.controller, details


def _execute_wakeroot_elemental(
    sink: Any,
    intent: WakerootElementalAnimateIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tseq = _current_turn_sequence(state)
    target_card = _card_by_ref(sink, intent.target_ref)
    applied = False
    untapped = False
    reason = ""

    if target_card is None or not is_land_controlled_by(
        sink, target_card, intent.controller
    ):
        reason = "illegal_or_missing_target"
    else:
        was_tapped = bool(getattr(target_card, "tapped", False))
        if was_tapped:
            target_card.tapped = False
            untapped = True

        ann = getattr(target_card, "annotations", None)
        if not isinstance(ann, dict):
            ann = {}
            setattr(target_card, "annotations", ann)

        # Preserve existing types (still a land, CR 205.1b / 305.7), add creature & Elemental.
        added_types = list(ann.get("added_types") or [])
        for t in ("land", "creature"):
            if t not in [x.lower() for x in added_types]:
                added_types.append(t)
        ann["added_types"] = added_types

        added_subtypes = list(ann.get("added_subtypes") or [])
        if "elemental" not in [x.lower() for x in added_subtypes]:
            added_subtypes.append("elemental")
        ann["added_subtypes"] = added_subtypes

        granted_keywords = list(ann.get("granted_keywords") or [])
        if "haste" not in [x.lower() for x in granted_keywords]:
            granted_keywords.append("haste")
        ann["granted_keywords"] = granted_keywords

        ann["base_power"] = 5
        ann["base_toughness"] = 5

        rider = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "target_ref": intent.target_ref,
            "object_id": str(getattr(target_card, "object_id", "")),
            "turn_sequence": tseq,
            "until_end_of_turn": False,
            "duration": "as_long_as_on_battlefield",
            "still_a_land": True,
            "added_types": ("creature",),
            "added_subtypes": ("elemental",),
            "base_power": 5,
            "base_toughness": 5,
            "granted_keywords": ("haste",),
        }
        ann[WAKEROOT_ELEMENTAL_ANIMATION_KEY] = rider
        applied = True
        reason = "untapped_and_animated_5_5_elemental_haste"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "turn_sequence": tseq,
        "applied": applied,
        "untapped": untapped,
        "still_a_land": applied,
        "until_end_of_turn": False,
        "duration": "as_long_as_on_battlefield" if applied else None,
        "base_power": 5 if applied else None,
        "base_toughness": 5 if applied else None,
        "granted_keywords": ["haste"] if applied else [],
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, WAKEROOT_ELEMENTAL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        WAKEROOT_ELEMENTAL_EVENT,
        f"{WAKEROOT_ELEMENTAL_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_31_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PackMastiffPumpIntent):
        return _execute_pack_mastiff_pump(sink, intent)
    if isinstance(intent, WakerootElementalAnimateIntent):
        return _execute_wakeroot_elemental(sink, intent)
    raise TypeError(f"Unsupported p2_b7_31 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_31_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_31_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    if op == WAKEROOT_ELEMENTAL_OP:
        target_ref = _extract_target_ref(item, bound)
        if target_ref:
            bound["target_ref"] = target_ref

    return bound
