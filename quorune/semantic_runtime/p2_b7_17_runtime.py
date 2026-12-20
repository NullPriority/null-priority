"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-317`` (``p2-b7-17``).

Cards covered:
1. Rookie Mistake (Instant)
   - ``Until end of turn, target creature gets +0/+2 and another target
     creature gets -2/-0.``

2. Ironscale Hydra (Creature — Hydra)
   - ``If a creature would deal combat damage to this creature, prevent that
     damage and put a +1/+1 counter on this creature.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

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

from .p2_runtime_helpers_1 import shared_resolve_state_87928090 as _resolve_state


from .p2_runtime_helpers_2 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence


from .p2_runtime_helpers_2 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .p2_runtime_helpers_1 import shared_card_record_for_1d70c5ca as _card_record_for


from .p2_runtime_helpers_2 import shared_card_type_line_e0a3a392 as _card_type_line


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


from .p2_runtime_helpers_1 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list


from .p2_runtime_helpers_3 import shared_log_event_1bf4bccd as _log_event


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
