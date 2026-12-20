"""Semantic runtime handlers for Floodtide Serpent (attack declaration cost
requiring its controller to return an enchantment they control to its owner's
hand each combat) and Anthousa, Setessan Hero (Heroic trigger that turns up to
three target lands you control into 2/2 Warrior creatures that are still lands
until end of turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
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

FLOODTIDE_SERPENT_NAME = "Floodtide Serpent"
FLOODTIDE_SERPENT_ORACLE_ID = "1031bc78-7eca-44aa-9ea8-47fa67b4ce62"
FLOODTIDE_SERPENT_TEMPLATE_ID = "floodtide-serpent-attack-bounce-enchantment-v1"
FLOODTIDE_SERPENT_OP = "floodtide_serpent_attack_cost"
FLOODTIDE_SERPENT_HANDLER_ID = "choice.attack_bounce_cost.floodtide_serpent.v1"
FLOODTIDE_SERPENT_CAPABILITY = (
    "static.attack_cost.return_controlled_enchantment_to_hand"
)
FLOODTIDE_SERPENT_EVENT = "attack_bounce_cost.floodtide_serpent.resolved"
FLOODTIDE_SERPENT_STATS_KEY = "floodtide_serpent_attack_costs"
FLOODTIDE_SERPENT_PAID_KEY = "floodtide_serpent_attack_cost_paid"

ANTHOUSA_NAME = "Anthousa, Setessan Hero"
ANTHOUSA_ORACLE_ID = "141f952b-9e9f-48c5-9c88-b1504dfa73bc"
ANTHOUSA_TEMPLATE_ID = "anthousa-heroic-animate-lands-v1"
ANTHOUSA_OP = "anthousa_heroic_animate_lands"
ANTHOUSA_HANDLER_ID = "choice.heroic_land_animation.anthousa.v1"
ANTHOUSA_CAPABILITY = (
    "trigger.heroic_animate_up_to_three_controlled_lands"
)
ANTHOUSA_EVENT = "heroic_land_animation.anthousa.resolved"
ANTHOUSA_STATS_KEY = "anthousa_heroic_records"
ANTHOUSA_ANIMATION_KEY = "anthousa_animated_eot"
ANTHOUSA_TRIGGERED_SPELLS_KEY = "anthousa_heroic_triggered_spells"
ANTHOUSA_MAX_TARGETS = 3

ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_OPS: frozenset[str] = frozenset(
    {
        FLOODTIDE_SERPENT_OP,
        ANTHOUSA_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FloodtideSerpentAttackCostIntent:
    """Intent for Floodtide Serpent: as attackers are declared each combat,
    return an enchantment you control to its owner's hand to allow attacking,
    or decline so Floodtide Serpent cannot attack this combat.
    """

    controller: str
    source_ref: str
    enchantment_ref: str = ""
    declined: bool = False
    turn_sequence: int | None = None
    combat_index: int | None = None


@dataclass(frozen=True)
class AnthousaHeroicIntent:
    """Intent for Anthousa, Setessan Hero: when Heroic triggers (once per cast
    spell that targets Anthousa), up to three target lands you control each
    become 2/2 Warrior creatures until end of turn while remaining lands.
    """

    controller: str
    source_ref: str
    target_refs: tuple[str, ...] = ()
    spell_ref: str = ""
    turn_sequence: int | None = None
    is_copy: bool = False
    targets_changed: bool = False


ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_INTENT_TYPES: tuple[type[Any], ...] = (
    FloodtideSerpentAttackCostIntent,
    AnthousaHeroicIntent,
)


# ---------------------------------------------------------------------------
# Shared state helpers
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


def _current_turn_sequence(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = _resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


def _current_combat_index(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = _resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("combat_index", "combat_number", "combat_phase_index"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            return val
    return 1


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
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
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(str(s).casefold() for s in (ann.get("supertypes") or ()) if s)
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def _is_phased_out(card: Any) -> bool:
    return bool(getattr(card, "phased_out", False))


def _has_shroud(host_or_query: Any, card: Any) -> bool:
    kws = getattr(card, "keywords", None)
    if isinstance(kws, (list, tuple, set, frozenset)):
        if any(str(k).casefold() == "shroud" for k in kws):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("shroud")):
            return True
        ann_kws = ann.get("keywords") or ()
        if any(str(k).casefold() == "shroud" for k in ann_kws):
            return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None) or ()
        if any(str(k).casefold() == "shroud" for k in rec_kws):
            return True
    return False


def _remove_from_zone_list(host_or_query: Any, seat: str, zone_attr: str, card_ref: str) -> None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return
    lst = getattr(pstate, zone_attr, None)
    if isinstance(lst, list) and card_ref in lst:
        lst.remove(card_ref)


def _append_to_zone_list(host_or_query: Any, seat: str, zone_attr: str, card_ref: str) -> None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return
    lst = getattr(pstate, zone_attr, None)
    if isinstance(lst, list) and card_ref not in lst:
        lst.append(card_ref)


# ---------------------------------------------------------------------------
# Floodtide Serpent helpers
# ---------------------------------------------------------------------------


def is_controlled_enchantment_on_battlefield(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    """Return True iff ``card`` is an enchantment on the battlefield controlled
    by ``controller`` and not phased out.
    """
    if card is None or not controller:
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    if _card_controller(card) != controller:
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "enchantment" in types


def controlled_enchantment_refs_for(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return deterministic refs of all enchantments currently controlled by
    ``controller`` on the battlefield (excluding phased-out permanents).
    """
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if is_controlled_enchantment_on_battlefield(host_or_query, card, controller):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(refs))


def _combat_key(host_or_query: Any, turn_sequence: int | None, combat_index: int | None) -> tuple[int, int]:
    return (
        _current_turn_sequence(host_or_query, turn_sequence),
        _current_combat_index(host_or_query, combat_index),
    )


def has_paid_floodtide_attack_cost(
    host_or_query: Any,
    serpent_ref: str,
    *,
    turn_sequence: int | None = None,
    combat_index: int | None = None,
) -> bool:
    """Return True iff Floodtide Serpent's attack bounce cost has already been
    paid for this specific ``(turn_sequence, combat_index)``.

    Honors Ruling 2014-02-01: the cost must be paid during each combat in
    which you attack with Floodtide Serpent.
    """
    if not serpent_ref:
        return False
    target_key = list(_combat_key(host_or_query, turn_sequence, combat_index))
    serpent = _card_by_ref(host_or_query, serpent_ref)
    if serpent is not None:
        ann = getattr(serpent, "annotations", None)
        if isinstance(ann, Mapping):
            paid_records = ann.get(FLOODTIDE_SERPENT_PAID_KEY)
            if isinstance(paid_records, list):
                for entry in paid_records:
                    if isinstance(entry, Mapping) and [entry.get("turn_sequence"), entry.get("combat_index")] == target_key:
                        return True
    return False


def can_declare_floodtide_serpent_attack(
    host_or_query: Any,
    serpent_ref: str,
    controller: str,
    *,
    turn_sequence: int | None = None,
    combat_index: int | None = None,
) -> bool:
    """Return True iff Floodtide Serpent can legally be declared as an attacker
    this combat (either the cost has already been paid for this combat, or
    ``controller`` controls at least one enchantment that can be bounced).
    """
    if has_paid_floodtide_attack_cost(
        host_or_query,
        serpent_ref,
        turn_sequence=turn_sequence,
        combat_index=combat_index,
    ):
        return True
    return bool(controlled_enchantment_refs_for(host_or_query, controller))


# ---------------------------------------------------------------------------
# Anthousa, Setessan Hero helpers
# ---------------------------------------------------------------------------


def is_legal_anthousa_land_target(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    """Return True iff ``card`` is a legal target for Anthousa's heroic trigger:
    a land on the battlefield controlled by ``controller``, not phased out, and
    without shroud.
    """
    if card is None or not controller:
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    if _card_controller(card) != controller:
        return False
    if _has_shroud(host_or_query, card):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "land" in types


def legal_anthousa_land_refs_for(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return deterministic refs of all legal land targets controlled by
    ``controller`` on the battlefield.
    """
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if is_legal_anthousa_land_target(host_or_query, card, controller):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(sorted(refs))


def heroic_spell_triggers_anthousa(
    *,
    source_ref: str,
    source_controller: str,
    spell_controller: str,
    targets: Sequence[str],
    spell_ref: str = "",
    is_copy: bool = False,
    targets_changed: bool = False,
    seen_spell_refs: Sequence[str] | frozenset[str] = (),
) -> bool:
    """Return True iff casting ``spell_ref`` triggers Anthousa's Heroic ability.

    Honors Rulings 2013-09-15:
    - Only triggers when YOU cast a spell that targets Anthousa.
    - Triggers only once per spell even if it targets Anthousa multiple times.
    - Does NOT trigger when a copy of a spell is created on the stack.
    - Does NOT trigger when a spell's targets are changed to include Anthousa.
    """
    if not source_ref or not source_controller:
        return False
    if spell_controller != source_controller:
        return False
    if is_copy or targets_changed:
        return False
    if spell_ref and spell_ref in seen_spell_refs:
        return False
    return source_ref in tuple(targets)


def heroic_resolves_before_triggering_spell() -> bool:
    """Heroic abilities trigger when the spell is cast and are placed on the
    stack above that spell, so they always resolve before the spell (CR 603.3,
    Ruling 2013-09-15).
    """
    return True


def is_land_animated_by_anthousa(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``card`` is currently animated as a 2/2 Warrior creature
    land by an Anthousa, Setessan Hero resolution that occurred this turn.
    """
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    record = ann.get(ANTHOUSA_ANIMATION_KEY)
    if not isinstance(record, Mapping):
        return False
    cur_turn = _current_turn_sequence(host_or_query, turn_sequence)
    return int(record.get("turn_sequence") or 0) == cur_turn


def anthousa_animated_land_characteristics(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return effective characteristics overlay for a land animated by
    Anthousa this turn (2/2 Warrior Creature that is still a Land), or None.
    """
    if not is_land_animated_by_anthousa(
        host_or_query, card, turn_sequence=turn_sequence
    ):
        return None
    base_types, base_subtypes, base_supertypes = _card_type_parts(host_or_query, card)
    return {
        "power": 2,
        "toughness": 2,
        "types": tuple(sorted(base_types | {"creature", "land"})),
        "subtypes": tuple(sorted(base_subtypes | {"warrior"})),
        "supertypes": tuple(sorted(base_supertypes)),
        "still_land": True,
    }


def can_anthousa_land_attack_or_tap(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff an animated land can attack or activate {T} abilities.

    Honors Ruling 2013-09-15 (CR 302.6): if a land hasn't been under your
    control continuously since your last turn began and becomes a creature,
    it can't attack and its activated abilities that include {T} can't be
    activated (including tapping for mana).
    """
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    if bool(getattr(card, "summoning_sick", False)):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("summoning_sick")) or bool(ann.get("entered_this_turn")):
            return False
        if "controlled_since_turn_start" in ann:
            return bool(ann.get("controlled_since_turn_start"))
        entered_turn = ann.get("entered_turn")
        cur_turn = _current_turn_sequence(host_or_query, turn_sequence)
        if isinstance(entered_turn, int) and not isinstance(entered_turn, bool):
            return entered_turn < cur_turn
    return True


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def execute_attack_bounce_cost_and_heroic_land_animation_intent(
    host_or_query: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, FloodtideSerpentAttackCostIntent):
        return _execute_floodtide_serpent_attack_cost(host_or_query, intent)
    if isinstance(intent, AnthousaHeroicIntent):
        return _execute_anthousa_heroic(host_or_query, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for attack_bounce_cost_and_heroic_land_animation: "
        f"{type(intent).__name__}"
    )


def _execute_floodtide_serpent_attack_cost(
    host_or_query: Any,
    intent: FloodtideSerpentAttackCostIntent,
) -> dict[str, Any]:
    controller = str(intent.controller or "")
    source_ref = str(intent.source_ref or "")
    if not controller:
        raise SemanticNodeError(f"{FLOODTIDE_SERPENT_NAME}: missing controller")
    turn_seq, combat_idx = _combat_key(
        host_or_query, intent.turn_sequence, intent.combat_index
    )

    if intent.declined or not intent.enchantment_ref:
        record = {
            "controller": controller,
            "source_ref": source_ref,
            "turn_sequence": turn_seq,
            "combat_index": combat_idx,
            "returned_ref": "",
            "owner": "",
            "attack_allowed": False,
            "declined": True,
        }
        _ensure_stats_list(host_or_query, FLOODTIDE_SERPENT_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            controller,
            FLOODTIDE_SERPENT_EVENT,
            f"{FLOODTIDE_SERPENT_NAME} cannot attack (no enchantment returned)",
            record,
        )
        return record

    ench_ref = str(intent.enchantment_ref)
    ench = _card_by_ref(host_or_query, ench_ref)
    if not is_controlled_enchantment_on_battlefield(host_or_query, ench, controller):
        raise SemanticNodeError(
            f"{FLOODTIDE_SERPENT_NAME}: {ench_ref!r} is not an enchantment "
            f"controlled by {controller!r} on the battlefield"
        )

    owner = _card_owner(ench) or controller
    ench.zone = "hand"
    if hasattr(ench, "tapped"):
        ench.tapped = False
    _remove_from_zone_list(host_or_query, controller, "battlefield", ench_ref)
    _append_to_zone_list(host_or_query, owner, "hand", ench_ref)

    serpent = _card_by_ref(host_or_query, source_ref) if source_ref else None
    if serpent is not None:
        ann = getattr(serpent, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann or {})
            serpent.annotations = ann
        paid_list = ann.get(FLOODTIDE_SERPENT_PAID_KEY)
        if not isinstance(paid_list, list):
            paid_list = []
            ann[FLOODTIDE_SERPENT_PAID_KEY] = paid_list
        paid_list.append(
            {
                "turn_sequence": turn_seq,
                "combat_index": combat_idx,
                "returned_ref": ench_ref,
                "owner": owner,
            }
        )

    record = {
        "controller": controller,
        "source_ref": source_ref,
        "turn_sequence": turn_seq,
        "combat_index": combat_idx,
        "returned_ref": ench_ref,
        "owner": owner,
        "attack_allowed": True,
        "declined": False,
    }
    _ensure_stats_list(host_or_query, FLOODTIDE_SERPENT_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        controller,
        FLOODTIDE_SERPENT_EVENT,
        f"{FLOODTIDE_SERPENT_NAME} returned {ench_ref} to {owner}'s hand to attack",
        record,
    )
    return record


def _execute_anthousa_heroic(
    host_or_query: Any,
    intent: AnthousaHeroicIntent,
) -> dict[str, Any]:
    controller = str(intent.controller or "")
    source_ref = str(intent.source_ref or "")
    spell_ref = str(intent.spell_ref or "")
    if not controller:
        raise SemanticNodeError(f"{ANTHOUSA_NAME}: missing controller")
    turn_seq = _current_turn_sequence(host_or_query, intent.turn_sequence)

    if intent.is_copy or intent.targets_changed:
        record = {
            "controller": controller,
            "source_ref": source_ref,
            "spell_ref": spell_ref,
            "turn_sequence": turn_seq,
            "triggered": False,
            "deduplicated": False,
            "animated_refs": (),
            "reason": "copy" if intent.is_copy else "targets_changed",
        }
        _ensure_stats_list(host_or_query, ANTHOUSA_STATS_KEY).append(record)
        return record

    if spell_ref:
        seen_list = _ensure_stats_list(host_or_query, ANTHOUSA_TRIGGERED_SPELLS_KEY)
        if spell_ref in seen_list:
            record = {
                "controller": controller,
                "source_ref": source_ref,
                "spell_ref": spell_ref,
                "turn_sequence": turn_seq,
                "triggered": False,
                "deduplicated": True,
                "animated_refs": (),
                "reason": "already_triggered_for_spell",
            }
            _ensure_stats_list(host_or_query, ANTHOUSA_STATS_KEY).append(record)
            return record
        seen_list.append(spell_ref)

    dedup_targets = tuple(dict.fromkeys(str(r) for r in intent.target_refs if r))
    if len(dedup_targets) > ANTHOUSA_MAX_TARGETS:
        raise SemanticNodeError(
            f"{ANTHOUSA_NAME}: may target at most {ANTHOUSA_MAX_TARGETS} lands, "
            f"got {len(dedup_targets)}"
        )

    animated_refs: list[str] = []
    skipped_refs: list[str] = []
    for ref in dedup_targets:
        card = _card_by_ref(host_or_query, ref)
        if not is_legal_anthousa_land_target(host_or_query, card, controller):
            skipped_refs.append(ref)
            continue
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            ann = dict(ann or {})
            card.annotations = ann
        ann[ANTHOUSA_ANIMATION_KEY] = {
            "turn_sequence": turn_seq,
            "source_ref": source_ref,
            "controller": controller,
            "power": 2,
            "toughness": 2,
            "add_types": ("creature",),
            "add_subtypes": ("warrior",),
            "still_land": True,
        }
        animated_refs.append(ref)

    record = {
        "controller": controller,
        "source_ref": source_ref,
        "spell_ref": spell_ref,
        "turn_sequence": turn_seq,
        "triggered": True,
        "deduplicated": False,
        "animated_refs": tuple(animated_refs),
        "skipped_refs": tuple(skipped_refs),
        "resolves_before_spell": True,
    }
    _ensure_stats_list(host_or_query, ANTHOUSA_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        controller,
        ANTHOUSA_EVENT,
        f"{ANTHOUSA_NAME} animated {len(animated_refs)} land(s) as 2/2 Warrior creatures until end of turn",
        record,
    )
    return record
