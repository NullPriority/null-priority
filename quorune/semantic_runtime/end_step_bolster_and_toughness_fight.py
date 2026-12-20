"""Semantic runtime handlers for end-step bolster scaled by tapped creatures
(Dragonscale General) and mutual toughness-based damage (Grim Contest).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_counters_dict_dac18e34 as _ensure_counters_dict,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DRAGONSCALE_GENERAL_NAME = "Dragonscale General"
DRAGONSCALE_GENERAL_ORACLE_ID = "9fc6e1db-cf09-4b8c-be4f-bb02ffe7a188"
DRAGONSCALE_GENERAL_TEMPLATE_ID = "dragonscale-general-end-step-bolster-tapped-count-v1"
DRAGONSCALE_GENERAL_OP = "dragonscale_general_end_step_bolster"
DRAGONSCALE_GENERAL_HANDLER_ID = "choice.end_step_bolster.dragonscale_general.v1"
DRAGONSCALE_GENERAL_CAPABILITY = "trigger.end_step.bolster_tapped_creatures"
DRAGONSCALE_GENERAL_EVENT = "end_step_bolster.dragonscale_general.resolved"
DRAGONSCALE_GENERAL_STATS_KEY = "dragonscale_general_records"

GRIM_CONTEST_NAME = "Grim Contest"
GRIM_CONTEST_ORACLE_ID = "3b78f940-f840-4d4d-a09b-147202963367"
GRIM_CONTEST_TEMPLATE_ID = "grim-contest-toughness-mutual-damage-v1"
GRIM_CONTEST_OP = "grim_contest_toughness_mutual_damage"
GRIM_CONTEST_HANDLER_ID = "choice.toughness_fight.grim_contest.v1"
GRIM_CONTEST_CAPABILITY = "spell.mutual_damage.equal_to_toughness"
GRIM_CONTEST_EVENT = "toughness_fight.grim_contest.resolved"
GRIM_CONTEST_STATS_KEY = "grim_contest_records"

TEMPORARY_PT_MODIFIERS_KEY = "temporary_pt_modifiers"
BOLSTER_COUNTER_NAME = "+1/+1"

END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_OPS: frozenset[str] = frozenset(
    {
        DRAGONSCALE_GENERAL_OP,
        GRIM_CONTEST_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DragonscaleGeneralEndStepBolsterIntent:
    """Intent for Dragonscale General's end step trigger: bolster X, where X
    is the number of tapped creatures the controller controls as the ability
    resolves.
    """

    controller: str
    source_ref: str = ""
    chosen_creature_ref: str = ""


@dataclass(frozen=True)
class GrimContestToughnessFightIntent:
    """Intent for Grim Contest: target creature you control and target creature
    an opponent controls each deal damage equal to its toughness to the other.
    If either target is illegal at resolution, neither deals or is dealt damage.
    """

    controller: str
    source_ref: str = ""
    controlled_creature_ref: str = ""
    opponent_creature_ref: str = ""
    had_targets: bool = False
    fizzled: bool = False


END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_INTENT_TYPES: tuple[type[Any], ...] = (
    DragonscaleGeneralEndStepBolsterIntent,
    GrimContestToughnessFightIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, tapped-state, and toughness helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_type_line_and_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(x).casefold() for x in supertypes),
            frozenset(str(x).casefold() for x in types),
            frozenset(str(x).casefold() for x in subtypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types_raw = ann.get("types") or ()
        subtypes_raw = ann.get("subtypes") or ()
        supertypes_raw = ann.get("supertypes") or ()
        return (
            frozenset(str(x).casefold() for x in supertypes_raw),
            frozenset(str(x).casefold() for x in types_raw),
            frozenset(str(x).casefold() for x in subtypes_raw),
        )
    return frozenset(), frozenset(), frozenset()


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    _supertypes, types, _subtypes = _card_type_line_and_parts(host_or_query, card)
    return "creature" in types


def is_tapped(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "tapped", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "tapped" in ann:
        return bool(ann.get("tapped"))
    return False


def controlled_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield controlled by ``controller``."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        if _card_controller(card) != controller:
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


def opponent_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield controlled by an opponent."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        ctrl = _card_controller(card)
        if not ctrl or ctrl == controller:
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


def tapped_controlled_creature_count(host_or_query: Any, controller: str) -> int:
    """Count tapped creatures currently controlled by ``controller``."""
    count = 0
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        if _card_controller(card) != controller:
            continue
        seen.add(ref)
        if is_tapped(card):
            count += 1
    return count


def _parse_int_or_none(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _temporary_toughness_delta(card: Any, *, turn_sequence: int | None = None) -> int:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return 0
    mods = ann.get(TEMPORARY_PT_MODIFIERS_KEY)
    if not isinstance(mods, list):
        return 0
    total = 0
    for entry in mods:
        if not isinstance(entry, Mapping):
            continue
        if turn_sequence is not None and entry.get("turn_sequence") != turn_sequence:
            continue
        parsed = _parse_int_or_none(entry.get("toughness_delta", 0))
        if parsed is not None:
            total += parsed
    return total


def _counter_toughness_delta(card: Any) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    plus = _parse_int_or_none(counters.get("+1/+1", 0)) or 0
    minus = _parse_int_or_none(counters.get("-1/-1", 0)) or 0
    return plus - minus


def creature_toughness(host_or_query: Any, card: Any) -> int:
    """Compute effective toughness for a creature on the battlefield."""
    if card is None:
        return 0
    on_battlefield = str(getattr(card, "zone", "") or "") == "battlefield"

    if on_battlefield:
        eff_fn = getattr(host_or_query, "effective_toughness", None)
        if callable(eff_fn):
            try:
                parsed = _parse_int_or_none(eff_fn(card))
                if parsed is not None:
                    return parsed
            except Exception:
                pass
        eff_pt_fn = getattr(host_or_query, "effective_pt", None)
        if callable(eff_pt_fn):
            try:
                pt = eff_pt_fn(card)
                if isinstance(pt, (tuple, list)) and len(pt) == 2:
                    parsed = _parse_int_or_none(pt[1])
                    if parsed is not None:
                        return parsed
            except Exception:
                pass

    base: int | None = None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("effective_toughness", "toughness", "printed_toughness"):
            if key in ann:
                parsed = _parse_int_or_none(ann.get(key))
                if parsed is not None:
                    base = parsed
                    break

    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            parsed = _parse_int_or_none(getattr(rec, "toughness", None))
            if parsed is not None:
                base = parsed

    if base is None:
        parsed = _parse_int_or_none(getattr(card, "toughness", None))
        if parsed is not None:
            base = parsed

    total = base if base is not None else 0
    if on_battlefield:
        state = _resolve_state(host_or_query)
        turn_seq = _parse_int_or_none(getattr(state, "turn_sequence", None)) if state is not None else None
        total += _counter_toughness_delta(card)
        total += _temporary_toughness_delta(card, turn_sequence=turn_seq)
    return total


def least_toughness_controlled_creature_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[int | None, tuple[str, ...]]:
    """Return ``(min_toughness, sorted_refs)`` among all creatures controlled by
    ``controller`` (tapped or untapped). If none exist, returns ``(None, ())``.
    """
    creatures: list[tuple[str, int]] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        if _card_controller(card) != controller:
            continue
        seen.add(ref)
        creatures.append((ref, creature_toughness(host_or_query, card)))

    if not creatures:
        return None, ()

    min_tough = min(t for _ref, t in creatures)
    least_refs = tuple(sorted(ref for ref, t in creatures if t == min_tough))
    return min_tough, least_refs


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_dragonscale_general(
    sink: Any,
    intent: DragonscaleGeneralEndStepBolsterIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    bolster_amount = tapped_controlled_creature_count(sink, intent.controller)
    min_tough, least_refs = least_toughness_controlled_creature_refs(sink, intent.controller)

    chosen_ref = str(intent.chosen_creature_ref or "")
    applied_ref = ""
    counters_placed = 0
    choice_unavailable = False

    if bolster_amount > 0 and least_refs:
        if chosen_ref and chosen_ref in least_refs:
            applied_ref = chosen_ref
        elif not chosen_ref and len(least_refs) == 1:
            applied_ref = least_refs[0]
        else:
            choice_unavailable = True

        if applied_ref:
            target_card = _card_by_ref(sink, applied_ref)
            if target_card is not None and is_creature_on_battlefield(sink, target_card):
                counters = _ensure_counters_dict(target_card)
                counters[BOLSTER_COUNTER_NAME] = int(counters.get(BOLSTER_COUNTER_NAME, 0)) + int(bolster_amount)
                counters_placed = int(bolster_amount)
            else:
                applied_ref = ""
                choice_unavailable = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "bolster_amount": bolster_amount,
        "min_toughness": min_tough,
        "least_toughness_refs": list(least_refs),
        "chosen_creature_ref": chosen_ref,
        "applied_creature_ref": applied_ref,
        "counters_placed": counters_placed,
        "choice_unavailable": choice_unavailable,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, DRAGONSCALE_GENERAL_STATS_KEY).append(dict(details))
    if counters_placed > 0:
        summary = (
            f"{DRAGONSCALE_GENERAL_NAME}: bolstered {bolster_amount} "
            f"onto {applied_ref} (least toughness {min_tough})"
        )
    else:
        summary = (
            f"{DRAGONSCALE_GENERAL_NAME}: bolstered {bolster_amount} "
            f"(no counters placed; creatures={len(least_refs)})"
        )
    _log_event(
        sink,
        intent.controller,
        DRAGONSCALE_GENERAL_EVENT,
        summary,
        details,
    )
    return intent.controller, details


def _execute_grim_contest(
    sink: Any,
    intent: GrimContestToughnessFightIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    declared_ctrl = str(intent.controlled_creature_ref or "")
    declared_opp = str(intent.opponent_creature_ref or "")
    had_targets = bool(intent.had_targets or declared_ctrl or declared_opp)

    ctrl_card = _card_by_ref(sink, declared_ctrl) if declared_ctrl else None
    ctrl_legal = (
        ctrl_card is not None
        and is_creature_on_battlefield(sink, ctrl_card)
        and _card_controller(ctrl_card) == intent.controller
    )
    opp_card = _card_by_ref(sink, declared_opp) if declared_opp else None
    opp_ctrl = _card_controller(opp_card) if opp_card is not None else ""
    opp_legal = (
        opp_card is not None
        and is_creature_on_battlefield(sink, opp_card)
        and bool(opp_ctrl)
        and opp_ctrl != intent.controller
    )

    # Scryfall ruling 2014-11-24 / CR 608.2b: if either target is illegal
    # at resolution, neither creature deals or is dealt damage.
    fizzled = bool(intent.fizzled or not ctrl_legal or not opp_legal)
    controlled_damage_dealt = 0
    opponent_damage_dealt = 0

    if not fizzled and ctrl_card is not None and opp_card is not None:
        ctrl_tough = creature_toughness(sink, ctrl_card)
        opp_tough = creature_toughness(sink, opp_card)
        controlled_damage_dealt = max(0, int(ctrl_tough))
        opponent_damage_dealt = max(0, int(opp_tough))

        # Simultaneous damage application.
        opp_current = int(getattr(opp_card, "marked_damage", 0) or 0)
        ctrl_current = int(getattr(ctrl_card, "marked_damage", 0) or 0)
        opp_card.marked_damage = opp_current + controlled_damage_dealt
        ctrl_card.marked_damage = ctrl_current + opponent_damage_dealt

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controlled_creature_ref": declared_ctrl,
        "opponent_creature_ref": declared_opp,
        "had_targets": had_targets,
        "controlled_legal": ctrl_legal,
        "opponent_legal": opp_legal,
        "fizzled": fizzled,
        "controlled_damage_dealt": controlled_damage_dealt,
        "opponent_damage_dealt": opponent_damage_dealt,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, GRIM_CONTEST_STATS_KEY).append(dict(details))
    if fizzled:
        summary = (
            f"{GRIM_CONTEST_NAME}: no damage dealt "
            f"(controlled_legal={ctrl_legal}, opponent_legal={opp_legal})"
        )
    else:
        summary = (
            f"{GRIM_CONTEST_NAME}: {declared_ctrl} dealt {controlled_damage_dealt} to {declared_opp}; "
            f"{declared_opp} dealt {opponent_damage_dealt} to {declared_ctrl}"
        )
    _log_event(
        sink,
        intent.controller,
        GRIM_CONTEST_EVENT,
        summary,
        details,
    )
    return intent.controller, details


def execute_end_step_bolster_and_toughness_fight_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DragonscaleGeneralEndStepBolsterIntent):
        return _execute_dragonscale_general(sink, intent)
    if isinstance(intent, GrimContestToughnessFightIntent):
        return _execute_grim_contest(sink, intent)
    raise TypeError(
        "Unsupported end_step_bolster_and_toughness_fight intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_end_step_bolster_and_toughness_fight_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == GRIM_CONTEST_OP and isinstance(item_ctx, Mapping):
        for key in (
            "controlled_creature_ref",
            "opponent_creature_ref",
            "had_targets",
            "targets_explicit",
        ):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]
    elif op == DRAGONSCALE_GENERAL_OP and isinstance(item_ctx, Mapping):
        if "chosen_creature_ref" not in bound and "chosen_creature_ref" in item_ctx:
            bound["chosen_creature_ref"] = item_ctx["chosen_creature_ref"]
    return bound


__all__: Sequence[str] = (
    "BOLSTER_COUNTER_NAME",
    "DRAGONSCALE_GENERAL_CAPABILITY",
    "DRAGONSCALE_GENERAL_EVENT",
    "DRAGONSCALE_GENERAL_HANDLER_ID",
    "DRAGONSCALE_GENERAL_NAME",
    "DRAGONSCALE_GENERAL_OP",
    "DRAGONSCALE_GENERAL_ORACLE_ID",
    "DRAGONSCALE_GENERAL_STATS_KEY",
    "DRAGONSCALE_GENERAL_TEMPLATE_ID",
    "DragonscaleGeneralEndStepBolsterIntent",
    "END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_INTENT_TYPES",
    "END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_OPS",
    "GRIM_CONTEST_CAPABILITY",
    "GRIM_CONTEST_EVENT",
    "GRIM_CONTEST_HANDLER_ID",
    "GRIM_CONTEST_NAME",
    "GRIM_CONTEST_OP",
    "GRIM_CONTEST_ORACLE_ID",
    "GRIM_CONTEST_STATS_KEY",
    "GRIM_CONTEST_TEMPLATE_ID",
    "GrimContestToughnessFightIntent",
    "TEMPORARY_PT_MODIFIERS_KEY",
    "bind_end_step_bolster_and_toughness_fight_effect",
    "controlled_creature_refs",
    "creature_toughness",
    "execute_end_step_bolster_and_toughness_fight_intent",
    "is_creature_on_battlefield",
    "is_tapped",
    "least_toughness_controlled_creature_refs",
    "opponent_creature_refs",
    "tapped_controlled_creature_count",
)
