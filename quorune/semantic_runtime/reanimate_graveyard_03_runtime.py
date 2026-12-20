"""Consolidated P2 Stage B runtime module: reanimate_graveyard_03_runtime.

Bundles: p2_b7_16_runtime, p2_b7_32_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.die_roll_occurrence import FixedDieRollOccurrence, plan_fixed_die_roll
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_game_seed_93ed2d1b as _game_seed
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_stats_dict_c290c436 as _ensure_stats_dict
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from .semantic_runtime_helpers_02 import shared_draw_one_card_dcb33937 as _draw_one_card
from .semantic_runtime_helpers_03 import shared_card_types_and_subtypes_4639e64a as _card_types_and_subtypes
from .semantic_runtime_helpers_01 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones


# === p2_b7_16_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WIZARDS_SPELLBOOK_NAME = "Wizard's Spellbook"
WIZARDS_SPELLBOOK_TEMPLATE_ID = "p2-b7-16-wizards-spellbook-v1"
WIZARDS_SPELLBOOK_OP = "p2_b7_16_wizards_spellbook"
WIZARDS_SPELLBOOK_HANDLER_ID = "choice.p2_b7_16.wizards_spellbook.v1"
WIZARDS_SPELLBOOK_CAPABILITY = "activated.wizards_spellbook.exile_graveyard_d20_copy_cast"
WIZARDS_SPELLBOOK_EVENT = "p2.b7_16.wizards_spellbook.resolved"
WIZARDS_SPELLBOOK_STATS_KEY = "p2_b7_16_wizards_spellbook_records"
WIZARDS_SPELLBOOK_EXILED_KEY = "p2_b7_16_wizards_spellbook_exiled"
WIZARDS_SPELLBOOK_COPIES_KEY = "p2_b7_16_wizards_spellbook_copies"
WIZARDS_SPELLBOOK_BRANCH_NORMAL = "copy_that_card_normal_cost"
WIZARDS_SPELLBOOK_BRANCH_PAY_1 = "copy_that_card_pay_1"
WIZARDS_SPELLBOOK_BRANCH_ALL_FREE = "copy_all_exiled_free"
_SPELLBOOK_LEGAL_TYPES: frozenset[str] = frozenset({"instant", "sorcery"})

OBLIVIONS_HUNGER_NAME = "Oblivion's Hunger"
OBLIVIONS_HUNGER_TEMPLATE_ID = "p2-b7-16-oblivions-hunger-v1"
OBLIVIONS_HUNGER_OP = "p2_b7_16_oblivions_hunger"
OBLIVIONS_HUNGER_HANDLER_ID = "choice.p2_b7_16.oblivions_hunger.v1"
OBLIVIONS_HUNGER_CAPABILITY = (
    "spell.oblivions_hunger.target_creature_indestructible_plus1_draw"
)
OBLIVIONS_HUNGER_EVENT = "p2.b7_16.oblivions_hunger.resolved"
OBLIVIONS_HUNGER_STATS_KEY = "p2_b7_16_oblivions_hunger_records"

P2_B7_16_OPS: frozenset[str] = frozenset(
    {
        WIZARDS_SPELLBOOK_OP,
        OBLIVIONS_HUNGER_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------













def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    types_found: set[str] = set()
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        types_found.update(t.lower() for t in types)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        added_types = ann.get("added_types")
        if isinstance(added_types, (list, tuple, set, frozenset)):
            types_found.update(
                str(t).strip().lower() for t in added_types if str(t).strip()
            )
    return frozenset(types_found)










def _move_card_to_exile(sink: Any, card: Any, *, exiling_controller: str) -> None:
    """Exile ``card`` from its current zone, preserving ``exiling_controller``."""
    oid = str(getattr(card, "object_id", ""))
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid,
            "exile",
            exiling_controller=exiling_controller,
        )
        return

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    owner = str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")
    old_zone = str(getattr(card, "zone", "") or "")
    owner_state = players.get(owner)
    if owner_state is not None and old_zone:
        src_zone = owner_state.zones.get(old_zone)
        if isinstance(src_zone, list) and oid in src_zone:
            src_zone.remove(oid)
    exile_owner = players.get(owner) or players.get(exiling_controller)
    if exile_owner is not None:
        exile_zone = exile_owner.zones.setdefault("exile", [])
        if oid not in exile_zone:
            exile_zone.append(oid)
    card.zone = "exile"
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        ann["exiled_by_controller"] = exiling_controller


def _pay_generic_one_mana(pstate: Any) -> bool:
    """Spend ``{1}`` from ``pstate.mana_pool`` if tracked; prefer ``'C'``."""
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    if int(pool.get("C", 0) or 0) > 0:
        pool["C"] = int(pool["C"]) - 1
        return True
    for color in ("W", "U", "B", "R", "G"):
        if int(pool.get(color, 0) or 0) > 0:
            pool[color] = int(pool[color]) - 1
            return True
    return False


# ---------------------------------------------------------------------------
# Wizard's Spellbook helpers
# ---------------------------------------------------------------------------

def wizards_spellbook_roll(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    stack_ref: str = "",
) -> FixedDieRollOccurrence:
    """Deterministically roll a single d20 for Wizard's Spellbook."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    seed = _game_seed(host_or_query)
    instruction_key = (
        f"p2_b7_16:wizards_spellbook:{source_ref}:{turn_seq}:{stack_ref}"
    )
    return plan_fixed_die_roll(
        20,
        seed=seed,
        instruction_key=instruction_key,
        seat=actor,
        rolls=1,
        ignore_lowest=0,
    )


def wizards_spellbook_branch(result: int) -> str:
    """Return the branch name for Wizard's Spellbook's d20 roll table."""
    if type(result) is not int or not (1 <= result <= 20):
        raise SemanticNodeError(
            f"{WIZARDS_SPELLBOOK_NAME} d20 roll must be an int in 1..20, got {result!r}"
        )
    if result <= 9:
        return WIZARDS_SPELLBOOK_BRANCH_NORMAL
    if result <= 19:
        return WIZARDS_SPELLBOOK_BRANCH_PAY_1
    return WIZARDS_SPELLBOOK_BRANCH_ALL_FREE


def wizards_spellbook_alt_cost(branch: str) -> str:
    """Return the cast cost mode corresponding to a Spellbook branch."""
    if branch == WIZARDS_SPELLBOOK_BRANCH_NORMAL:
        return "normal"
    if branch == WIZARDS_SPELLBOOK_BRANCH_PAY_1:
        return "pay_1"
    if branch == WIZARDS_SPELLBOOK_BRANCH_ALL_FREE:
        return "free"
    raise SemanticNodeError(f"Unknown {WIZARDS_SPELLBOOK_NAME} branch: {branch!r}")


def wizards_spellbook_is_legal_target(host_or_query: Any, card: Any | None) -> bool:
    """Return True iff ``card`` is an instant or sorcery card in a graveyard."""
    if card is None:
        return False
    if getattr(card, "zone", None) != "graveyard":
        return False
    return bool(_card_types(host_or_query, card) & _SPELLBOOK_LEGAL_TYPES)


def wizards_spellbook_exiled_refs(
    host_or_query: Any,
    controller: str,
    source_ref: str,
) -> tuple[str, ...]:
    """Return refs of cards linked as exiled with ``source_ref`` (CR 607.2a)."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    mapping = stats.get(WIZARDS_SPELLBOOK_EXILED_KEY)
    if not isinstance(mapping, Mapping):
        return ()
    raw = mapping.get(source_ref)
    if not isinstance(raw, list):
        return ()
    return tuple(str(r) for r in raw if r)


def wizards_spellbook_record_exiled(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    card_ref: str,
) -> tuple[str, ...]:
    """Record ``card_ref`` as exiled with ``source_ref`` on ``PlayerState.stats``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None or not card_ref:
        return ()
    mapping = _ensure_stats_dict(pstate, WIZARDS_SPELLBOOK_EXILED_KEY)
    refs = mapping.get(source_ref)
    if not isinstance(refs, list):
        refs = []
        mapping[source_ref] = refs
    if card_ref not in refs:
        refs.append(card_ref)
    return tuple(refs)


def wizards_spellbook_legal_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all instant/sorcery cards currently in any graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return tuple(
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and wizards_spellbook_is_legal_target(host_or_query, card)
    )


# ---------------------------------------------------------------------------
# Oblivion's Hunger helpers
# ---------------------------------------------------------------------------

def creature_plus_one_counter_count(card: Any) -> int:
    """Return the number of ``+1/+1`` counters on ``card``."""
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        val = counters.get("+1/+1", 0)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 0


def oblivions_hunger_is_legal_target(
    host_or_query: Any,
    controller: str,
    card: Any | None,
) -> bool:
    """Return True iff ``card`` is a creature on the battlefield controlled by ``controller``."""
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if str(getattr(card, "controller", "") or "") != controller:
        return False
    return "creature" in _card_types(host_or_query, card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WizardsSpellbookIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    d20_roll: int | None = None
    cast_copy_refs: tuple[str, ...] = ()
    target_legal: bool = True
    capability: str = WIZARDS_SPELLBOOK_CAPABILITY

    def __post_init__(self) -> None:
        if self.d20_roll is not None and (
            type(self.d20_roll) is not int or not (1 <= self.d20_roll <= 20)
        ):
            raise SemanticNodeError(
                f"{WIZARDS_SPELLBOOK_NAME} d20_roll must be an int in 1..20, got {self.d20_roll!r}"
            )


@dataclass(frozen=True)
class OblivionsHungerIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    capability: str = OBLIVIONS_HUNGER_CAPABILITY


P2_B7_16_INTENT_TYPES = (
    WizardsSpellbookIntent,
    OblivionsHungerIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_wizards_spellbook(
    sink: Any,
    intent: WizardsSpellbookIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)

    if not intent.target_legal or not intent.target_ref:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "exiled_ref": "",
            "d20_roll": None,
            "branch": "",
            "alt_cost": "",
            "copied_refs": [],
            "cast_refs": [],
            "mana_paid_count": 0,
            "reason": "target_illegal",
        }
        if pstate is not None:
            _ensure_stats_list(pstate, WIZARDS_SPELLBOOK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            WIZARDS_SPELLBOOK_EVENT,
            f"{WIZARDS_SPELLBOOK_NAME}: target illegal",
            details,
        )
        return intent.controller, details

    target_card = _card_by_ref(sink, intent.target_ref)
    if not wizards_spellbook_is_legal_target(sink, target_card):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "exiled_ref": "",
            "d20_roll": None,
            "branch": "",
            "alt_cost": "",
            "copied_refs": [],
            "cast_refs": [],
            "mana_paid_count": 0,
            "reason": "target_illegal_on_resolution",
        }
        if pstate is not None:
            _ensure_stats_list(pstate, WIZARDS_SPELLBOOK_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            WIZARDS_SPELLBOOK_EVENT,
            f"{WIZARDS_SPELLBOOK_NAME}: target no longer legal on resolution",
            details,
        )
        return intent.controller, details

    # Exile target instant/sorcery card from graveyard and link it to this artifact.
    _move_card_to_exile(sink, target_card, exiling_controller=intent.controller)
    all_exiled = wizards_spellbook_record_exiled(
        sink,
        intent.controller,
        intent.source_ref,
        intent.target_ref,
    )

    if intent.d20_roll is None:
        occ = wizards_spellbook_roll(
            sink,
            actor=intent.controller,
            source_ref=intent.source_ref,
            stack_ref=intent.target_ref,
        )
        d20_roll = int(occ.results[0])
    else:
        d20_roll = intent.d20_roll

    branch = wizards_spellbook_branch(d20_roll)
    alt_cost = wizards_spellbook_alt_cost(branch)

    if branch == WIZARDS_SPELLBOOK_BRANCH_ALL_FREE:
        copied_refs = list(all_exiled)
    else:
        copied_refs = [intent.target_ref]

    copied_set = set(copied_refs)
    cast_refs: list[str] = []
    mana_paid_count = 0
    seen_cast: set[str] = set()
    for ref in intent.cast_copy_refs:
        if ref not in copied_set or ref in seen_cast:
            continue
        seen_cast.add(ref)
        if alt_cost == "pay_1" and pstate is not None:
            pool = getattr(pstate, "mana_pool", None)
            if isinstance(pool, dict):
                if not _pay_generic_one_mana(pstate):
                    continue
                mana_paid_count += 1
        cast_refs.append(ref)

    if pstate is not None:
        copy_records = _ensure_stats_list(pstate, WIZARDS_SPELLBOOK_COPIES_KEY)
        for ref in cast_refs:
            copy_records.append(
                {
                    "source_ref": intent.source_ref,
                    "copied_ref": ref,
                    "controller": intent.controller,
                    "alt_cost": alt_cost,
                    "d20_roll": d20_roll,
                    "turn_sequence": _current_turn_sequence(state),
                }
            )

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "exiled_ref": intent.target_ref,
        "d20_roll": d20_roll,
        "branch": branch,
        "alt_cost": alt_cost,
        "copied_refs": copied_refs,
        "cast_refs": cast_refs,
        "mana_paid_count": mana_paid_count,
        "reason": f"{branch}_cast_{len(cast_refs)}" if cast_refs else f"{branch}_declined",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, WIZARDS_SPELLBOOK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        WIZARDS_SPELLBOOK_EVENT,
        f"{WIZARDS_SPELLBOOK_NAME}: rolled {d20_roll} ({branch}), cast {len(cast_refs)} copy/copies",
        details,
    )
    return intent.controller, details


def _execute_oblivions_hunger(
    sink: Any,
    intent: OblivionsHungerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None

    if not oblivions_hunger_is_legal_target(sink, intent.controller, target_card):
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "gained_indestructible": False,
            "has_plus_one_counter": False,
            "drew_card": False,
            "reason": "target_illegal",
        }
        if pstate is not None:
            _ensure_stats_list(pstate, OBLIVIONS_HUNGER_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            OBLIVIONS_HUNGER_EVENT,
            f"{OBLIVIONS_HUNGER_NAME}: target illegal",
            details,
        )
        return intent.controller, details

    # Grant indestructible until end of turn.
    ann = getattr(target_card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(target_card, "annotations", ann)
    eot_keywords = ann.setdefault("eot_keywords", [])
    if isinstance(eot_keywords, list) and "indestructible" not in eot_keywords:
        eot_keywords.append("indestructible")
    ann["indestructible_until_eot"] = True
    ann["indestructible_turn_sequence"] = _current_turn_sequence(state)

    has_counter = creature_plus_one_counter_count(target_card) > 0
    drew_card = False
    if has_counter:
        drew_card = _draw_one_card(sink, intent.controller)

    if drew_card:
        reason = "indestructible_and_drew_card"
    elif has_counter:
        reason = "indestructible_library_empty"
    else:
        reason = "indestructible_no_counter"

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "gained_indestructible": True,
        "has_plus_one_counter": has_counter,
        "drew_card": drew_card,
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, OBLIVIONS_HUNGER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        OBLIVIONS_HUNGER_EVENT,
        f"{OBLIVIONS_HUNGER_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_16_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WizardsSpellbookIntent):
        return _execute_wizards_spellbook(sink, intent)
    if isinstance(intent, OblivionsHungerIntent):
        return _execute_oblivions_hunger(sink, intent)
    raise TypeError(f"Unsupported p2_b7_16 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_16_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_16_OPS:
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
        if op == WIZARDS_SPELLBOOK_OP:
            for key in ("target_ref", "target_card_ref", "d20_roll_override"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
            if "target_ref" not in bound and "target_card_ref" in bound:
                bound["target_ref"] = bound["target_card_ref"]
        elif op == OBLIVIONS_HUNGER_OP:
            for key in ("target_ref", "target_creature_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
            if "target_ref" not in bound and "target_creature_ref" in bound:
                bound["target_ref"] = bound["target_creature_ref"]

    return bound


# === p2_b7_32_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRUESOME_MENAGERIE_NAME = "Gruesome Menagerie"
GRUESOME_MENAGERIE_TEMPLATE_ID = "p2-b7-32-gruesome-menagerie-v1"
GRUESOME_MENAGERIE_OP = "p2_b7_32_gruesome_menagerie"
GRUESOME_MENAGERIE_HANDLER_ID = "choice.p2_b7_32.gruesome_menagerie.v1"
GRUESOME_MENAGERIE_CAPABILITY = "spell.gruesome_menagerie.reanimate_mv_1_2_3_creatures"
GRUESOME_MENAGERIE_EVENT = "p2.b7_32.gruesome_menagerie.resolved"
GRUESOME_MENAGERIE_STATS_KEY = "p2_b7_32_gruesome_menagerie_records"
GRUESOME_MENAGERIE_MANA_VALUES: tuple[int, ...] = (1, 2, 3)

ENGULF_THE_SHORE_NAME = "Engulf the Shore"
ENGULF_THE_SHORE_TEMPLATE_ID = "p2-b7-32-engulf-the-shore-v1"
ENGULF_THE_SHORE_OP = "p2_b7_32_engulf_the_shore"
ENGULF_THE_SHORE_HANDLER_ID = "choice.p2_b7_32.engulf_the_shore.v1"
ENGULF_THE_SHORE_CAPABILITY = "spell.engulf_the_shore.bounce_creatures_toughness_lte_islands"
ENGULF_THE_SHORE_EVENT = "p2.b7_32.engulf_the_shore.resolved"
ENGULF_THE_SHORE_STATS_KEY = "p2_b7_32_engulf_the_shore_records"

P2_B7_32_OPS: frozenset[str] = frozenset(
    {
        GRUESOME_MENAGERIE_OP,
        ENGULF_THE_SHORE_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------













def _card_mana_value(host_or_query: Any, card: Any) -> int | None:
    if card is None:
        return None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and "mana_value" in ann:
        mv = ann.get("mana_value")
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return int(mv)
    mv_attr = getattr(card, "mana_value", None)
    if isinstance(mv_attr, (int, float)) and not isinstance(mv_attr, bool):
        return int(mv_attr)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return int(rec_mv)
    return None


def _parse_int_stat(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def _card_toughness(host_or_query: Any, card: Any) -> int | None:
    if card is None:
        return None
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("effective_toughness", "toughness"):
            parsed = _parse_int_stat(ann.get(key))
            if parsed is not None:
                return parsed
        base = _parse_int_stat(ann.get("base_toughness"))
    else:
        base = None

    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            base = _parse_int_stat(getattr(rec, "toughness", None))
    if base is None:
        return None

    modifier = 0
    if isinstance(ann, Mapping):
        mod = _parse_int_stat(ann.get("toughness_modifier"))
        if mod is not None:
            modifier += mod
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        modifier += int(counters.get("+1/+1", 0) or 0)
        modifier -= int(counters.get("-1/-1", 0) or 0)
        modifier += int(counters.get("+0/+1", 0) or 0)
        modifier -= int(counters.get("-0/-1", 0) or 0)
        modifier += int(counters.get("+1/+2", 0) or 0) * 2
        modifier -= int(counters.get("-0/-2", 0) or 0) * 2
    return base + modifier








# ---------------------------------------------------------------------------
# Gruesome Menagerie helpers
# ---------------------------------------------------------------------------

def gruesome_menagerie_candidates(
    host_or_query: Any,
    controller: str,
    mana_value: int,
    *,
    excluded_refs: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """Return legal creature card refs in ``controller``'s graveyard with ``mana_value``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    graveyard = (getattr(pstate, "zones", None) or {}).get("graveyard") or ()
    cards = getattr(state, "cards", None) or {}
    excluded = set(excluded_refs)
    refs: list[str] = []
    for oid in graveyard:
        card = cards.get(oid)
        if card is None or getattr(card, "zone", None) != "graveyard":
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in excluded:
            continue
        types, _ = _card_types_and_subtypes(host_or_query, card)
        if "creature" not in types:
            continue
        mv = _card_mana_value(host_or_query, card)
        if mv == int(mana_value):
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Engulf the Shore helpers
# ---------------------------------------------------------------------------

def count_controlled_islands(host_or_query: Any, controller: str) -> int:
    """Return the number of Islands on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        _, subtypes = _card_types_and_subtypes(host_or_query, card)
        if "island" in subtypes:
            count += 1
    return count


def engulf_the_shore_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[int, tuple[str, ...]]:
    """Return ``(island_count, creature_refs_to_bounce)`` for Engulf the Shore."""
    island_count = count_controlled_islands(host_or_query, controller)
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        types, _ = _card_types_and_subtypes(host_or_query, card)
        if "creature" not in types:
            continue
        toughness = _card_toughness(host_or_query, card)
        if toughness is not None and toughness <= island_count:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return island_count, tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GruesomeMenagerieIntent:
    controller: str
    source_ref: str
    chosen_refs: tuple[str, ...] = ()
    capability: str = GRUESOME_MENAGERIE_CAPABILITY


@dataclass(frozen=True)
class EngulfTheShoreIntent:
    controller: str
    source_ref: str
    capability: str = ENGULF_THE_SHORE_CAPABILITY


P2_B7_32_INTENT_TYPES = (
    GruesomeMenagerieIntent,
    EngulfTheShoreIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_gruesome_menagerie(
    sink: Any,
    intent: GruesomeMenagerieIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    returned_refs: list[str] = []
    returned_oids: list[str] = []
    skipped_refs: list[str] = []

    if pstate is not None:
        seen_oids: set[str] = set()
        for ref in intent.chosen_refs:
            card = _card_by_ref(sink, ref)
            if card is None or getattr(card, "zone", None) != "graveyard":
                skipped_refs.append(ref)
                continue
            if str(getattr(card, "owner", "") or "") != intent.controller:
                skipped_refs.append(ref)
                continue
            types, _ = _card_types_and_subtypes(sink, card)
            if "creature" not in types:
                skipped_refs.append(ref)
                continue
            oid = str(card.object_id)
            if oid in seen_oids:
                continue
            seen_oids.add(oid)
            returned_oids.append(oid)
            returned_refs.append(ref)

        if returned_oids:
            if callable(getattr(sink, "active_seats", None)):
                from ..zone_transitions import ZoneTransitionOwner

                ZoneTransitionOwner(sink).move_cards_simultaneously(
                    [(oid, "battlefield") for oid in returned_oids],
                    reason="gruesome_menagerie_return_to_battlefield",
                    destination_controllers={oid: intent.controller for oid in returned_oids},
                )
            else:
                cards = getattr(state, "cards", None) or {}
                bf = pstate.zones.setdefault("battlefield", [])
                for oid in returned_oids:
                    _remove_from_all_zones(state, oid)
                    bf.append(oid)
                    card = cards.get(oid)
                    if card is not None:
                        card.zone = "battlefield"
                        card.controller = intent.controller

    reason = (
        f"returned_{len(returned_refs)}_cards"
        if returned_refs
        else "no_eligible_creatures_chosen"
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "chosen_refs": list(intent.chosen_refs),
        "returned_refs": returned_refs,
        "skipped_refs": skipped_refs,
        "returned_count": len(returned_refs),
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, GRUESOME_MENAGERIE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GRUESOME_MENAGERIE_EVENT,
        f"{GRUESOME_MENAGERIE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_engulf_the_shore(
    sink: Any,
    intent: EngulfTheShoreIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    island_count, bounce_refs = engulf_the_shore_targets(sink, intent.controller)
    bounced_oids: list[str] = []
    bounced_refs: list[str] = []
    bounced_owners: dict[str, str] = {}

    for ref in bounce_refs:
        card = _card_by_ref(sink, ref)
        if card is None or getattr(card, "zone", None) != "battlefield":
            continue
        oid = str(card.object_id)
        owner = str(getattr(card, "owner", "") or "")
        owner_state = (getattr(state, "players", None) or {}).get(owner)
        if owner_state is None:
            continue
        bounced_oids.append(oid)
        bounced_refs.append(ref)
        bounced_owners[ref] = owner

    if bounced_oids:
        if callable(getattr(sink, "active_seats", None)):
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_cards_simultaneously(
                [(oid, "hand") for oid in bounced_oids],
                reason="engulf_the_shore_return_to_hand",
            )
        else:
            cards = getattr(state, "cards", None) or {}
            players = getattr(state, "players", None) or {}
            for oid in bounced_oids:
                card = cards.get(oid)
                if card is None:
                    continue
                owner = str(getattr(card, "owner", "") or "")
                owner_state = players.get(owner)
                if owner_state is None:
                    continue
                _remove_from_all_zones(state, oid)
                owner_state.zones.setdefault("hand", []).append(oid)
                card.zone = "hand"
                card.controller = owner
                if isinstance(getattr(card, "annotations", None), dict):
                    card.annotations.pop("attacking", None)

    reason = (
        f"bounced_{len(bounced_refs)}_creatures"
        if bounced_refs
        else "no_creatures_matched"
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "island_count": island_count,
        "bounced_refs": bounced_refs,
        "bounced_owners": bounced_owners,
        "bounced_count": len(bounced_refs),
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ENGULF_THE_SHORE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ENGULF_THE_SHORE_EVENT,
        f"{ENGULF_THE_SHORE_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_32_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GruesomeMenagerieIntent):
        return _execute_gruesome_menagerie(sink, intent)
    if isinstance(intent, EngulfTheShoreIntent):
        return _execute_engulf_the_shore(sink, intent)
    raise TypeError(f"Unsupported p2_b7_32 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_32_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    if op == GRUESOME_MENAGERIE_OP:
        bound.setdefault("mv_step", 1)
        chosen = bound.get("chosen_refs")
        if chosen is None:
            bound["chosen_refs"] = ()
        elif not isinstance(chosen, tuple):
            bound["chosen_refs"] = tuple(str(r) for r in chosen if r)
    return bound
