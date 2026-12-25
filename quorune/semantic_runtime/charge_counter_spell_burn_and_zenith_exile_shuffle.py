"""Semantic runtime handlers for Sphinx-Bone Wand (whenever you cast an instant
or sorcery spell, optionally put a charge counter on it and deal damage equal
to its charge counters to any target) and Red Sun's Zenith (deal X damage to any
target, exile creatures dealt damage this way if they would die this turn, and
shuffle it into its owner's library).
"""
from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..counter_state import ensure_card_counters_dict as _ensure_counters_dict
from ..counter_state import remove_planeswalker_loyalty_unprevented as _apply_damage_to_planeswalker
from .context import SemanticNodeError, shared_bind_controller_source
from .query_effect_amounts import resolve_x_value as _resolve_x_value
from .card_type_queries import card_type_parts_resolved as shared_card_type_parts_resolved
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_is_in_game_player_22edccac as _is_in_game_player,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .zone_move_intent import remove_from_all_player_zones as _remove_from_all_zones
from .semantic_runtime_helpers_02 import (
    shared_card_by_object_id_or_ref_8f7d3371 as _card_by_oid_or_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence,
)
from ..object_query import is_battlefield_creature


def _card_ref_of(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _player_state(state: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _game_seed(host: Any) -> Any:
    config = getattr(host, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    state = getattr(host, "state", None)
    if state is not None:
        cfg = getattr(state, "config", None)
        if cfg is not None and getattr(cfg, "seed", None) is not None:
            return cfg.seed
        seed = getattr(state, "seed", None)
        if seed is not None:
            return seed
    return 0

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SPHINX_BONE_WAND_NAME = "Sphinx-Bone Wand"
SPHINX_BONE_WAND_ORACLE_ID = "4b9e529c-4fbd-4944-828d-7fbc8f26c991"
SPHINX_BONE_WAND_TEMPLATE_ID = "sphinx-bone-wand-charge-counter-burn-v1"
SPHINX_BONE_WAND_OP = "sphinx_bone_wand_charge_counter_burn"
SPHINX_BONE_WAND_HANDLER_ID = "choice.charge_counter_spell_burn.sphinx_bone_wand.v1"
SPHINX_BONE_WAND_CAPABILITY = (
    "trigger.cast_instant_sorcery_optional_charge_counter_damage"
)
SPHINX_BONE_WAND_EVENT = "charge_counter_spell_burn.sphinx_bone_wand.resolved"
SPHINX_BONE_WAND_STATS_KEY = "sphinx_bone_wand_records"
CHARGE_COUNTER_NAME = "charge"

RED_SUNS_ZENITH_NAME = "Red Sun's Zenith"
RED_SUNS_ZENITH_ORACLE_ID = "82e61db8-4625-488f-8a5f-66ace9bbf34a"
RED_SUNS_ZENITH_TEMPLATE_ID = "red-suns-zenith-damage-exile-shuffle-v1"
RED_SUNS_ZENITH_OP = "red_suns_zenith_damage_exile_shuffle"
RED_SUNS_ZENITH_HANDLER_ID = "choice.zenith_exile_shuffle.red_suns_zenith.v1"
RED_SUNS_ZENITH_CAPABILITY = "spell.x_damage_any_target_die_exile_shuffle_self"
RED_SUNS_ZENITH_EVENT = "zenith_exile_shuffle.red_suns_zenith.resolved"
RED_SUNS_ZENITH_EXILE_EVENT = "zenith_exile_shuffle.red_suns_zenith.exiled_on_death"
RED_SUNS_ZENITH_STATS_KEY = "red_suns_zenith_records"
RED_SUNS_ZENITH_EXILE_MARKS_KEY = "red_suns_zenith_exile_marks"

CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_OPS: frozenset[str] = frozenset(
    {
        SPHINX_BONE_WAND_OP,
        RED_SUNS_ZENITH_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SphinxBoneWandIntent:
    """Intent for Sphinx-Bone Wand's triggered ability: on resolution, if the
    target is legal and the controller chose to put a charge counter on the
    wand while it is still on the battlefield, add one charge counter and deal
    damage equal to its total charge counters to that target.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    put_counter: bool = False
    had_target: bool = True
    target_illegal: bool = False


@dataclass(frozen=True)
class RedSunsZenithIntent:
    """Intent for Red Sun's Zenith: deal X damage to any target; if a creature
    is dealt damage this way, mark it to be exiled instead of dying this turn;
    and shuffle Red Sun's Zenith into its owner's library. If the spell does
    not resolve (illegal target), none of these effects occur and it goes to
    its owner's graveyard.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    x_value: int = 0
    had_target: bool = True
    target_illegal: bool = False
    turn_sequence: int | None = None


CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_INTENT_TYPES: tuple[type[Any], ...] = (
    SphinxBoneWandIntent,
    RedSunsZenithIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, zone, target, and damage helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) if state is not None else None
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    if state is not None:
        objs = getattr(state, "objects", None)
        if isinstance(objs, Mapping):
            return list(objs.values())
        if isinstance(objs, (list, tuple)):
            return list(objs)
    return []


def _card_oid_of(card: Any) -> str:
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _card_type_parts(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    return shared_card_type_parts_resolved(host_or_query, card, steps=("type_line_fn", "card"), type_parts_fn=type_parts, type_line_fn=_card_type_line, normalize="none")


def _is_on_battlefield_active(card: Any) -> bool:
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "").lower() != "battlefield":
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    return True


def is_instant_or_sorcery_item(host_or_query: Any, item: Any) -> bool:
    """Return True if ``item`` represents an instant or sorcery spell."""
    if item is None:
        return False
    if str(getattr(item, "kind", "") or "spell").lower() not in ("spell", ""):
        return False
    tl = str(getattr(item, "type_line", "") or "")
    if not tl:
        card_oid = str(getattr(item, "card_object_id", "") or "")
        if card_oid:
            card = _card_by_oid_or_ref(host_or_query, card_oid)
            if card is not None:
                tl = _card_type_line(host_or_query, card)
    if not tl:
        ctx = getattr(item, "context", None)
        if isinstance(ctx, Mapping):
            tl = str(ctx.get("type_line") or ctx.get("spell_type_line") or "")
    types, _, _ = type_parts(tl)
    return "instant" in types or "sorcery" in types


def should_trigger_sphinx_bone_wand(
    host_or_query: Any,
    wand_card: Any,
    spell_item: Any,
) -> bool:
    """Return True if casting ``spell_item`` triggers ``wand_card``."""
    if not _is_on_battlefield_active(wand_card):
        return False
    wand_controller = _card_controller(wand_card)
    spell_controller = str(getattr(spell_item, "controller", "") or "")
    if not wand_controller or spell_controller != wand_controller:
        return False
    return is_instant_or_sorcery_item(host_or_query, spell_item)


def _is_legal_damage_permanent(host_or_query: Any, card: Any) -> bool:
    if not _is_on_battlefield_active(card):
        return False
    types, _, _ = _card_type_parts(host_or_query, card)
    return bool(types.intersection({"creature", "planeswalker", "battle"}))


def _is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    return is_battlefield_creature(host_or_query, card, check_phased_out=True, type_parts_fn=_card_type_parts)


def legal_any_target_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return deterministic sorted tuple of legal 'any target' refs:
    in-game players plus creatures, planeswalkers, and battles on battlefield.
    """
    refs: list[str] = []
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        for seat in sorted(players.keys()):
            if _is_in_game_player(state, str(seat)):
                refs.append(str(seat))
    perm_refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if _is_legal_damage_permanent(host_or_query, card):
            ref = _card_ref_of(card)
            if isinstance(ref, str) and ref:
                perm_refs.append(ref)
    refs.extend(sorted(set(perm_refs)))
    return tuple(refs)


def is_legal_any_target(host_or_query: Any, target_ref: str) -> bool:
    """Return True if ``target_ref`` is currently a legal 'any target'."""
    if not target_ref:
        return False
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    if _is_in_game_player(state, target_ref):
        return True
    card = _card_by_oid_or_ref(host_or_query, target_ref)
    return _is_legal_damage_permanent(host_or_query, card)


def charge_counter_count(card: Any) -> int:
    """Return the non-negative count of charge counters on ``card``."""
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    raw = counters.get(CHARGE_COUNTER_NAME, 0)
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return 0


def _apply_damage_to_target(
    host_or_query: Any,
    target_ref: str,
    amount: int,
) -> tuple[str, Any]:
    """Deal ``amount`` damage to ``target_ref``.

    Returns ``(target_kind, target_obj)`` where ``target_kind`` is one of
    ``"player"``, ``"creature"``, ``"planeswalker"``, ``"battle"``, or
    ``"invalid"``.
    """
    state = _resolve_state(host_or_query)
    if state is None or not target_ref:
        return "invalid", None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and target_ref in players:
        pstate = players[target_ref]
        if not _is_in_game_player(state, target_ref):
            return "invalid", None
        if amount > 0:
            pstate.life = int(getattr(pstate, "life", 0)) - amount
        return "player", pstate
    card = _card_by_oid_or_ref(host_or_query, target_ref)
    if not _is_legal_damage_permanent(host_or_query, card):
        return "invalid", None
    types, _, _ = _card_type_parts(host_or_query, card)
    if "creature" in types:
        if amount > 0:
            card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + amount
        return "creature", card
    if "planeswalker" in types:
        if amount > 0:
            _apply_damage_to_planeswalker(card, amount)
        return "planeswalker", card
    if "battle" in types:
        if amount > 0:
            counters = _ensure_counters_dict(card)
            current = int(counters.get("defense", 0) or 0)
            counters["defense"] = max(0, current - amount)
        return "battle", card
    return "invalid", None


def _move_card_to_owner_zone(
    state: Any,
    card: Any,
    zone_name: str,
) -> str:
    """Move ``card`` to its owner's ``zone_name`` and return owner seat."""
    owner = _card_owner(card)
    oid = _card_oid_of(card)
    if oid:
        _remove_from_all_zones(state, oid)
    pstate = _player_state(state, owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            dest = zones.setdefault(zone_name, [])
            if oid and oid not in dest:
                dest.append(oid)
    card.zone = zone_name
    if owner:
        card.controller = owner
    return owner


def _shuffle_owner_library(
    sink: Any,
    state: Any,
    owner_seat: str,
    source_ref: str,
    salt: int,
) -> list[str]:
    pstate = _player_state(state, owner_seat)
    if pstate is None:
        return []
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return []
    library = zones.setdefault("library", [])
    if not isinstance(library, list):
        return []
    if len(library) > 1:
        base_seed = _game_seed(sink)
        rng = random.Random(f"{base_seed}:{owner_seat}:{source_ref}:{salt}")
        rng.shuffle(library)
    return list(library)


def _iter_all_exile_marks(state: Any) -> list[dict[str, Any]]:
    marks: list[dict[str, Any]] = []
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return marks
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if isinstance(stats, Mapping):
            entries = stats.get(RED_SUNS_ZENITH_EXILE_MARKS_KEY)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, Mapping):
                        marks.append(dict(entry))
    return marks


def has_red_suns_zenith_exile_mark(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``card`` is marked by Red Sun's Zenith to be exiled
    instead of dying during ``turn_sequence`` (defaults to current turn).
    """
    state = _resolve_state(host_or_query)
    if state is None or card is None:
        return False
    turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    ref = _card_ref_of(card)
    oid = _card_oid_of(card)
    for mark in _iter_all_exile_marks(state):
        if mark.get("turn_sequence") != turn:
            continue
        if (ref and mark.get("target_ref") == ref) or (
            oid and mark.get("target_object_id") == oid
        ):
            return True
    return False


def resolve_red_suns_zenith_death_replacement(
    sink: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """If ``card`` would die this turn and carries a Red Sun's Zenith mark,
    exile it instead and return True. Otherwise return False.
    """
    state = _resolve_state(sink)
    if state is None or card is None:
        return False
    if not has_red_suns_zenith_exile_mark(sink, card, turn_sequence=turn_sequence):
        return False
    owner = _move_card_to_owner_zone(state, card, "exile")
    actor = _card_controller(card) or owner
    _log_event(
        sink,
        actor,
        RED_SUNS_ZENITH_EXILE_EVENT,
        f"{getattr(card, 'printed_name', '') or _card_ref_of(card)} exiled instead of dying (Red Sun's Zenith).",
        {
            "card_ref": _card_ref_of(card),
            "object_id": _card_oid_of(card),
            "owner": owner,
            "turn_sequence": (
                _current_turn_sequence(sink) if turn_sequence is None else turn_sequence
            ),
        },
    )
    return True


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_sphinx_bone_wand_intent(sink: Any, intent: SphinxBoneWandIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("No GameState available for Sphinx-Bone Wand.")
    pstate = _player_state(state, intent.controller)
    records = _ensure_stats_list(pstate, SPHINX_BONE_WAND_STATS_KEY) if pstate is not None else []

    wand = _card_by_oid_or_ref(sink, intent.source_ref) if intent.source_ref else None
    wand_on_bf = _is_on_battlefield_active(wand)
    target_legal = (
        not intent.target_illegal
        and intent.had_target
        and is_legal_any_target(sink, intent.target_ref)
    )

    counter_added = False
    damage_dealt = 0
    total_counters = charge_counter_count(wand) if wand_on_bf else 0
    target_kind = "invalid"
    reason = "resolved"

    if not intent.had_target or intent.target_illegal or not target_legal:
        # Ruling 3: illegal target -> ability doesn't resolve; no counter, no damage.
        reason = "illegal_target"
    elif not intent.put_counter:
        # Controller declined the "may".
        reason = "declined"
    elif not wand_on_bf or wand is None:
        # Ruling 2: wand left the battlefield -> can't put counter -> no damage.
        reason = "source_left_battlefield"
    else:
        counters = _ensure_counters_dict(wand)
        total_counters = charge_counter_count(wand) + 1
        counters[CHARGE_COUNTER_NAME] = total_counters
        counter_added = True
        target_kind, _ = _apply_damage_to_target(sink, intent.target_ref, total_counters)
        damage_dealt = total_counters if target_kind != "invalid" else 0

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "put_counter": intent.put_counter,
        "counter_added": counter_added,
        "charge_counters": total_counters,
        "damage_dealt": damage_dealt,
        "reason": reason,
    }
    if pstate is not None:
        records.append(record)
    _log_event(
        sink,
        intent.controller,
        SPHINX_BONE_WAND_EVENT,
        (
            f"{SPHINX_BONE_WAND_NAME}: "
            + (
                f"added charge counter ({total_counters}) and dealt {damage_dealt} damage to {intent.target_ref}."
                if counter_added
                else f"no counter placed ({reason})."
            )
        ),
        record,
    )
    return record


def _execute_red_suns_zenith_intent(sink: Any, intent: RedSunsZenithIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("No GameState available for Red Sun's Zenith.")
    pstate = _player_state(state, intent.controller)
    records = _ensure_stats_list(pstate, RED_SUNS_ZENITH_STATS_KEY) if pstate is not None else []
    turn_seq = (
        _current_turn_sequence(sink) if intent.turn_sequence is None else intent.turn_sequence
    )
    x_value = max(0, int(intent.x_value))

    spell_card = _card_by_oid_or_ref(sink, intent.source_ref) if intent.source_ref else None
    target_legal = (
        not intent.target_illegal
        and intent.had_target
        and is_legal_any_target(sink, intent.target_ref)
    )

    damage_dealt = 0
    target_kind = "invalid"
    exile_mark_added = False
    destination = "none"
    owner_seat = _card_owner(spell_card) if spell_card is not None else intent.controller
    shuffled_library: list[str] = []
    reason = "resolved"

    if not intent.had_target or intent.target_illegal or not target_legal:
        # Ruling 1: doesn't resolve -> no effects, goes to owner's graveyard (not library).
        reason = "illegal_target"
        if spell_card is not None:
            owner_seat = _move_card_to_owner_zone(state, spell_card, "graveyard")
            destination = "graveyard"
    else:
        target_kind, target_obj = _apply_damage_to_target(sink, intent.target_ref, x_value)
        damage_dealt = x_value if target_kind != "invalid" else 0
        if target_kind == "creature" and damage_dealt > 0 and target_obj is not None:
            exile_marks = (
                _ensure_stats_list(pstate, RED_SUNS_ZENITH_EXILE_MARKS_KEY)
                if pstate is not None
                else []
            )
            mark = {
                "target_ref": _card_ref_of(target_obj),
                "target_object_id": _card_oid_of(target_obj),
                "turn_sequence": turn_seq,
                "source_ref": intent.source_ref,
                "damage_dealt": damage_dealt,
            }
            if pstate is not None:
                exile_marks.append(mark)
            exile_mark_added = True

        # Shuffle Red Sun's Zenith into its owner's library.
        if spell_card is not None:
            owner_seat = _move_card_to_owner_zone(state, spell_card, "library")
            destination = "library"
            shuffled_library = _shuffle_owner_library(
                sink, state, owner_seat, intent.source_ref, len(records)
            )

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "owner": owner_seat,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "x_value": x_value,
        "damage_dealt": damage_dealt,
        "exile_mark_added": exile_mark_added,
        "destination": destination,
        "library_size_after": len(shuffled_library),
        "turn_sequence": turn_seq,
        "reason": reason,
    }
    if pstate is not None:
        records.append(record)
    _log_event(
        sink,
        intent.controller,
        RED_SUNS_ZENITH_EVENT,
        (
            f"{RED_SUNS_ZENITH_NAME}: "
            + (
                f"dealt {damage_dealt} damage to {intent.target_ref}, shuffled into {owner_seat}'s library."
                if reason == "resolved"
                else f"fizzled ({reason}), moved to {owner_seat}'s graveyard."
            )
        ),
        record,
    )
    return record


def execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch Sphinx-Bone Wand or Red Sun's Zenith intents."""
    if isinstance(intent, SphinxBoneWandIntent):
        return _execute_sphinx_bone_wand_intent(sink, intent)
    if isinstance(intent, RedSunsZenithIntent):
        return _execute_red_suns_zenith_intent(sink, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for charge_counter_spell_burn_and_zenith_exile_shuffle: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_charge_counter_spell_burn_and_zenith_exile_shuffle_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    bound = shared_bind_controller_source(raw_effect, controller, source_ref)

    item_ctx = getattr(item, "context", None)
    if op == SPHINX_BONE_WAND_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("target_ref", "put_counter", "had_target", "target_illegal"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    elif op == RED_SUNS_ZENITH_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("target_ref", "x_value", "had_target", "target_illegal", "turn_sequence"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
        if "x_value" not in bound:
            resolved_x = _resolve_x_value(bound, item)
            if resolved_x is not None:
                bound["x_value"] = max(0, int(resolved_x))
        if "turn_sequence" not in bound:
            bound["turn_sequence"] = _current_turn_sequence(host)
    return bound


__all__: Sequence[str] = (
    "CHARGE_COUNTER_NAME",
    "CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_INTENT_TYPES",
    "CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_OPS",
    "RED_SUNS_ZENITH_CAPABILITY",
    "RED_SUNS_ZENITH_EVENT",
    "RED_SUNS_ZENITH_EXILE_EVENT",
    "RED_SUNS_ZENITH_EXILE_MARKS_KEY",
    "RED_SUNS_ZENITH_HANDLER_ID",
    "RED_SUNS_ZENITH_NAME",
    "RED_SUNS_ZENITH_OP",
    "RED_SUNS_ZENITH_ORACLE_ID",
    "RED_SUNS_ZENITH_STATS_KEY",
    "RED_SUNS_ZENITH_TEMPLATE_ID",
    "RedSunsZenithIntent",
    "SPHINX_BONE_WAND_CAPABILITY",
    "SPHINX_BONE_WAND_EVENT",
    "SPHINX_BONE_WAND_HANDLER_ID",
    "SPHINX_BONE_WAND_NAME",
    "SPHINX_BONE_WAND_OP",
    "SPHINX_BONE_WAND_ORACLE_ID",
    "SPHINX_BONE_WAND_STATS_KEY",
    "SPHINX_BONE_WAND_TEMPLATE_ID",
    "SphinxBoneWandIntent",
    "bind_charge_counter_spell_burn_and_zenith_exile_shuffle_effect",
    "charge_counter_count",
    "execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent",
    "has_red_suns_zenith_exile_mark",
    "is_instant_or_sorcery_item",
    "is_legal_any_target",
    "legal_any_target_refs",
    "resolve_red_suns_zenith_death_replacement",
    "should_trigger_sphinx_bone_wand",
)
