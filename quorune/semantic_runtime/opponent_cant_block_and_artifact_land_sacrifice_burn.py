"""Semantic runtime handlers for Mark for Death (target creature an opponent
controls blocks this turn if able; untap it; other creatures that player
controls can't block this turn) and Structural Collapse (target player
sacrifices an artifact and a land of their choice; Structural Collapse deals
2 damage to that player).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MARK_FOR_DEATH_NAME = "Mark for Death"
MARK_FOR_DEATH_ORACLE_ID = "ad2e4ab0-d990-472d-8788-3f85215da51c"
MARK_FOR_DEATH_TEMPLATE_ID = "mark-for-death-must-block-untap-others-cant-block-v1"
MARK_FOR_DEATH_OP = "mark_for_death_must_block_and_restrict_others"
MARK_FOR_DEATH_HANDLER_ID = "choice.mark_for_death.must_block_restrict_others.v1"
MARK_FOR_DEATH_CAPABILITY = "spell.force_single_blocker_untap_and_restrict_others_eot"
MARK_FOR_DEATH_EVENT = "combat_block_restriction.mark_for_death.resolved"
MARK_FOR_DEATH_FIZZLE_EVENT = "combat_block_restriction.mark_for_death.fizzled"
MARK_FOR_DEATH_STATS_KEY = "mark_for_death_block_directives"

STRUCTURAL_COLLAPSE_NAME = "Structural Collapse"
STRUCTURAL_COLLAPSE_ORACLE_ID = "de97ec82-d09d-440e-8c7d-a3f0fb552418"
STRUCTURAL_COLLAPSE_TEMPLATE_ID = "structural-collapse-sacrifice-artifact-land-burn-v1"
STRUCTURAL_COLLAPSE_OP = "structural_collapse_sacrifice_artifact_land_damage"
STRUCTURAL_COLLAPSE_HANDLER_ID = "choice.structural_collapse.sacrifice_artifact_land_burn.v1"
STRUCTURAL_COLLAPSE_CAPABILITY = "spell.target_player_sacrifice_distinct_artifact_land_and_damage"
STRUCTURAL_COLLAPSE_EVENT = "artifact_land_sacrifice_burn.structural_collapse.resolved"
STRUCTURAL_COLLAPSE_STATS_KEY = "structural_collapse_records"
STRUCTURAL_COLLAPSE_DAMAGE = 2

OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_OPS: frozenset[str] = frozenset(
    {
        MARK_FOR_DEATH_OP,
        STRUCTURAL_COLLAPSE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarkForDeathIntent:
    """Intent for Mark for Death: target creature an opponent controls blocks
    this turn if able, untap that creature, and other creatures that player
    controls can't block this turn.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    target_controller: str = ""
    turn_sequence: int | None = None


@dataclass(frozen=True)
class StructuralCollapseIntent:
    """Intent for Structural Collapse: target player sacrifices an artifact and
    a land of their choice (distinct permanents if possible even with artifact
    lands), then Structural Collapse deals 2 damage to that player.
    """

    controller: str
    source_ref: str
    target_player: str = ""
    artifact_ref: str = ""
    land_ref: str = ""
    damage_amount: int = STRUCTURAL_COLLAPSE_DAMAGE
    turn_sequence: int | None = None


OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_INTENT_TYPES: tuple[type[Any], ...] = (
    MarkForDeathIntent,
    StructuralCollapseIntent,
)


# ---------------------------------------------------------------------------
# Internal helpers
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


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _card_object_id(card: Any) -> str:
    return str(getattr(card, "object_id", "") or getattr(card, "ref", "") or "")


def _is_on_battlefield(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    return str(getattr(card, "zone", "") or "").casefold() == "battlefield"


def _card_types(host_or_query: Any, card: Any) -> set[str]:
    if card is None:
        return set()
    tp_fn = getattr(host_or_query, "_type_parts", None)
    if callable(tp_fn):
        try:
            parts = tp_fn(card)
            if isinstance(parts, tuple) and parts:
                return {str(t).casefold() for t in parts[0]}
        except Exception:
            pass
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        return set()
    types, _subtypes, _supertypes = type_parts(type_line)
    return {str(t).casefold() for t in types}


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    return "creature" in _card_types(host_or_query, card)


def _is_battlefield_artifact(host_or_query: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    return "artifact" in _card_types(host_or_query, card)


def _is_battlefield_land(host_or_query: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    return "land" in _card_types(host_or_query, card)


def _current_turn_sequence(host_or_query: Any, fallback: int | None = None) -> int | None:
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    for attr in ("turn_sequence", "turn_number", "turn"):
        raw = getattr(state, attr, None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
    return None


def _ensure_card_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = {}
        setattr(card, "annotations", ann)
    return ann


def _move_to_graveyard(state: Any, card: Any) -> None:
    object_id = _card_object_id(card)
    owner = _card_owner(card)
    if object_id:
        _remove_from_all_zones(state, object_id)
    setattr(card, "zone", "graveyard")
    setattr(card, "tapped", False)
    if hasattr(card, "marked_damage"):
        setattr(card, "marked_damage", 0)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and owner in players:
        pstate = players[owner]
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            gy = zones.setdefault("graveyard", [])
            if isinstance(gy, list) and object_id and object_id not in gy:
                gy.append(object_id)


def _player_seats(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return tuple(str(seat) for seat in players.keys())
    return ()


def _get_player_state(state: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _is_player_eliminated(pstate: Any) -> bool:
    if pstate is None:
        return True
    return bool(getattr(pstate, "lost", False) or getattr(pstate, "eliminated", False))


# ---------------------------------------------------------------------------
# Public legality & planning helpers
# ---------------------------------------------------------------------------


def legal_opponent_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield controlled by opponents of controller."""
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if not _is_battlefield_creature(host_or_query, card):
            continue
        card_ctrl = _card_controller(card)
        if not card_ctrl or card_ctrl == controller:
            continue
        ref = _card_ref(card)
        if ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def legal_target_player_seats(host_or_query: Any, controller: str = "") -> tuple[str, ...]:
    """Return seats of players currently in the game."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    seats: list[str] = []
    for seat in _player_seats(host_or_query):
        pstate = _get_player_state(state, seat)
        if not _is_player_eliminated(pstate):
            seats.append(seat)
    return tuple(seats)


def player_controlled_artifact_and_land_refs(
    host_or_query: Any,
    seat: str,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return (artifact_refs, land_refs) for permanents controlled by seat.
    Artifact lands appear in both tuples because they have both types.
    """
    artifacts: list[str] = []
    lands: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if not _is_on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        ref = _card_ref(card)
        if not ref:
            continue
        types = _card_types(host_or_query, card)
        if "artifact" in types:
            artifacts.append(ref)
        if "land" in types:
            lands.append(ref)
    return (tuple(sorted(set(artifacts))), tuple(sorted(set(lands))))


def can_pair_distinct_artifact_and_land(
    artifact_refs: Sequence[str],
    land_refs: Sequence[str],
) -> bool:
    """Return True iff there exists (a, l) with a in artifact_refs, l in land_refs, and a != l."""
    land_set = set(land_refs)
    for a in artifact_refs:
        if any(l != a for l in land_set):
            return True
    return False


def eligible_artifact_refs_for_distinct_pair(
    artifact_refs: Sequence[str],
    land_refs: Sequence[str],
) -> tuple[str, ...]:
    """Return artifact refs that still leave at least one distinct land ref."""
    land_set = set(land_refs)
    return tuple(a for a in artifact_refs if any(l != a for l in land_set))


def sacrifice_plan_for(
    artifact_refs: Sequence[str],
    land_refs: Sequence[str],
) -> str:
    """Classify the required sacrifice plan per Ruling 70306 / 70305.

    Returns one of:
    - "none": controls neither an artifact nor a land
    - "artifact_only": controls at least one artifact, no lands
    - "land_only": controls at least one land, no artifacts
    - "single_shared": controls exactly one permanent that is both an artifact
      and a land (sacrifices just that permanent)
    - "distinct_pair": at least one distinct (artifact, land) pair exists
    """
    a_set = set(artifact_refs)
    l_set = set(land_refs)
    if not a_set and not l_set:
        return "none"
    if a_set and not l_set:
        return "artifact_only"
    if l_set and not a_set:
        return "land_only"
    if can_pair_distinct_artifact_and_land(tuple(a_set), tuple(l_set)):
        return "distinct_pair"
    return "single_shared"


def is_valid_sacrifice_selection(
    artifact_ref: str,
    land_ref: str,
    artifact_refs: Sequence[str],
    land_refs: Sequence[str],
) -> bool:
    """Validate an (artifact_ref, land_ref) choice against Ruling 70306."""
    plan = sacrifice_plan_for(artifact_refs, land_refs)
    a_set = set(artifact_refs)
    l_set = set(land_refs)
    if plan == "none":
        return not artifact_ref and not land_ref
    if plan == "artifact_only":
        return artifact_ref in a_set and not land_ref
    if plan == "land_only":
        return not artifact_ref and land_ref in l_set
    if plan == "single_shared":
        only_ref = next(iter(a_set & l_set))
        return (
            (artifact_ref == only_ref and not land_ref)
            or (land_ref == only_ref and not artifact_ref)
            or (artifact_ref == only_ref and land_ref == only_ref)
        )
    # distinct_pair
    return (
        artifact_ref in a_set
        and land_ref in l_set
        and artifact_ref != land_ref
    )


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_mark_for_death(sink: Any, intent: MarkForDeathIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)

    if not intent.target_ref:
        _log_event(
            sink,
            intent.controller,
            MARK_FOR_DEATH_FIZZLE_EVENT,
            f"{MARK_FOR_DEATH_NAME}: no legal target creature.",
            {
                "source_ref": intent.source_ref,
                "target_ref": "",
                "reason": "no_target",
                "turn_sequence": turn_seq,
            },
        )
        return {"resolved": False, "reason": "no_target"}

    target_card = _card_by_ref(sink, intent.target_ref)
    target_ctrl = _card_controller(target_card) if target_card is not None else ""
    if (
        target_card is None
        or not _is_battlefield_creature(sink, target_card)
        or not target_ctrl
        or target_ctrl == intent.controller
    ):
        _log_event(
            sink,
            intent.controller,
            MARK_FOR_DEATH_FIZZLE_EVENT,
            f"{MARK_FOR_DEATH_NAME}: target creature is no longer legal on resolution.",
            {
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "reason": "illegal_target",
                "turn_sequence": turn_seq,
            },
        )
        return {"resolved": False, "reason": "illegal_target"}

    # 1. Untap that creature.
    was_tapped = bool(getattr(target_card, "tapped", False))
    setattr(target_card, "tapped", False)

    # 2. Target creature blocks this turn if able (Rulings 54705, 54706, 54707).
    target_ann = _ensure_card_annotations(target_card)
    target_ann["must_block_this_turn"] = True
    target_ann["must_block_turn"] = turn_seq
    target_ann["must_block_source"] = intent.source_ref
    target_ann["must_block_optional_costs_not_required"] = True
    target_ann["must_block_controller_chooses_attacker"] = True
    target_ann["must_block_noop_if_cant_block"] = True

    # 3. Other creatures that player controls can't block this turn (CR 101.2 / 509.1b).
    other_refs: list[str] = []
    for card in _iter_state_cards(sink):
        if not _is_battlefield_creature(sink, card):
            continue
        if _card_controller(card) != target_ctrl:
            continue
        ref = _card_ref(card)
        if not ref or ref == intent.target_ref:
            continue
        other_refs.append(ref)
        other_ann = _ensure_card_annotations(card)
        other_ann["cant_block_this_turn"] = True
        other_ann["cant_block_turn"] = turn_seq
        other_ann["cant_block_source"] = intent.source_ref
    other_refs.sort()

    record: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": intent.target_ref,
        "target_controller": target_ctrl,
        "was_tapped": was_tapped,
        "untapped": True,
        "must_block_ref": intent.target_ref,
        "other_cant_block_refs": tuple(other_refs),
        "optional_block_costs_required": False,
        "defender_chooses_attacker": True,
        "noop_if_cant_block": True,
        "turn_sequence": turn_seq,
    }

    target_pstate = _get_player_state(state, target_ctrl) if state is not None else None
    if target_pstate is not None:
        _ensure_stats_list(target_pstate, MARK_FOR_DEATH_STATS_KEY).append(dict(record))

    _log_event(
        sink,
        intent.controller,
        MARK_FOR_DEATH_EVENT,
        f"{MARK_FOR_DEATH_NAME}: {intent.target_ref} untapped and must block if able; "
        f"{len(other_refs)} other creature(s) controlled by {target_ctrl} can't block this turn.",
        record,
    )
    return record


def _execute_structural_collapse(
    sink: Any,
    intent: StructuralCollapseIntent,
) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    if state is None:
        raise SemanticNodeError(f"{STRUCTURAL_COLLAPSE_NAME}: missing game state")

    target_player = intent.target_player
    target_pstate = _get_player_state(state, target_player)
    if target_pstate is None:
        raise SemanticNodeError(
            f"{STRUCTURAL_COLLAPSE_NAME}: unknown target player {target_player!r}"
        )

    artifact_refs, land_refs = player_controlled_artifact_and_land_refs(sink, target_player)
    plan = sacrifice_plan_for(artifact_refs, land_refs)

    # Enforce Ruling 70306 strictly on execution.
    if not is_valid_sacrifice_selection(
        intent.artifact_ref,
        intent.land_ref,
        artifact_refs,
        land_refs,
    ):
        raise SemanticNodeError(
            f"{STRUCTURAL_COLLAPSE_NAME}: illegal sacrifice selection "
            f"(artifact_ref={intent.artifact_ref!r}, land_ref={intent.land_ref!r}) "
            f"for plan={plan!r}"
        )

    sacrificed_refs: list[str] = []
    chosen_order: list[str] = []
    if intent.artifact_ref:
        chosen_order.append(intent.artifact_ref)
    if intent.land_ref and intent.land_ref != intent.artifact_ref:
        chosen_order.append(intent.land_ref)

    for ref in chosen_order:
        card = _card_by_ref(sink, ref)
        if card is not None and _is_on_battlefield(card):
            _move_to_graveyard(state, card)
            sacrificed_refs.append(ref)

    damage_amount = max(0, int(intent.damage_amount))
    life_before = int(getattr(target_pstate, "life", 0))
    life_after = life_before - damage_amount
    deal_fn = getattr(sink, "deal_damage_to_player", None)
    if callable(deal_fn):
        deal_fn(target_player, damage_amount, source_ref=intent.source_ref)
        life_after = int(getattr(target_pstate, "life", life_after))
    else:
        setattr(target_pstate, "life", life_after)

    record: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_player": target_player,
        "plan": plan,
        "artifact_ref": intent.artifact_ref,
        "land_ref": intent.land_ref,
        "sacrificed_refs": tuple(sacrificed_refs),
        "damage_dealt": damage_amount,
        "life_before": life_before,
        "life_after": life_after,
        "turn_sequence": turn_seq,
    }

    _ensure_stats_list(target_pstate, STRUCTURAL_COLLAPSE_STATS_KEY).append(dict(record))

    _log_event(
        sink,
        intent.controller,
        STRUCTURAL_COLLAPSE_EVENT,
        f"{STRUCTURAL_COLLAPSE_NAME}: {target_player} sacrificed {len(sacrificed_refs)} "
        f"permanent(s) and took {damage_amount} damage.",
        record,
    )
    return record


def execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent(
    sink: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch execution for Mark for Death and Structural Collapse intents."""
    if isinstance(intent, MarkForDeathIntent):
        return _execute_mark_for_death(sink, intent)
    if isinstance(intent, StructuralCollapseIntent):
        return _execute_structural_collapse(sink, intent)
    raise SemanticNodeError(
        f"Unsupported intent type for opponent_cant_block_and_artifact_land_sacrifice_burn: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Effect binder
# ---------------------------------------------------------------------------


def bind_opponent_cant_block_and_artifact_land_sacrifice_burn_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind a compiled wire-spec effect dict onto a stack item."""
    op = str(raw_effect.get("op") or "")
    if op not in OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_OPS:
        raise SemanticNodeError(f"Unsupported op for binder: {op!r}")

    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(
        raw_effect.get("source_ref") or getattr(item, "ref", "") or ""
    )
    turn_seq = _current_turn_sequence(host, raw_effect.get("turn_sequence"))

    bound: dict[str, Any] = {
        "op": op,
        "controller": controller,
        "source_ref": source_ref,
        "turn_sequence": turn_seq,
    }

    targets = getattr(item, "targets", ()) or ()
    if op == MARK_FOR_DEATH_OP:
        target_ref = str(raw_effect.get("target_ref") or (targets[0] if targets else "") or "")
        if target_ref:
            bound["target_ref"] = target_ref
    elif op == STRUCTURAL_COLLAPSE_OP:
        target_player = str(
            raw_effect.get("target_player") or (targets[0] if targets else "") or ""
        )
        if target_player:
            bound["target_player"] = target_player
        for key in ("artifact_ref", "land_ref", "stage"):
            if key in raw_effect and raw_effect[key] is not None:
                bound[key] = str(raw_effect[key])
        bound["damage_amount"] = int(
            raw_effect.get("damage_amount", STRUCTURAL_COLLAPSE_DAMAGE)
        )
    return bound


__all__ = [
    "MARK_FOR_DEATH_CAPABILITY",
    "MARK_FOR_DEATH_EVENT",
    "MARK_FOR_DEATH_FIZZLE_EVENT",
    "MARK_FOR_DEATH_HANDLER_ID",
    "MARK_FOR_DEATH_NAME",
    "MARK_FOR_DEATH_OP",
    "MARK_FOR_DEATH_ORACLE_ID",
    "MARK_FOR_DEATH_STATS_KEY",
    "MARK_FOR_DEATH_TEMPLATE_ID",
    "OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_INTENT_TYPES",
    "OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_OPS",
    "STRUCTURAL_COLLAPSE_CAPABILITY",
    "STRUCTURAL_COLLAPSE_DAMAGE",
    "STRUCTURAL_COLLAPSE_EVENT",
    "STRUCTURAL_COLLAPSE_HANDLER_ID",
    "STRUCTURAL_COLLAPSE_NAME",
    "STRUCTURAL_COLLAPSE_OP",
    "STRUCTURAL_COLLAPSE_ORACLE_ID",
    "STRUCTURAL_COLLAPSE_STATS_KEY",
    "STRUCTURAL_COLLAPSE_TEMPLATE_ID",
    "MarkForDeathIntent",
    "StructuralCollapseIntent",
    "bind_opponent_cant_block_and_artifact_land_sacrifice_burn_effect",
    "can_pair_distinct_artifact_and_land",
    "eligible_artifact_refs_for_distinct_pair",
    "execute_opponent_cant_block_and_artifact_land_sacrifice_burn_intent",
    "is_valid_sacrifice_selection",
    "legal_opponent_creature_refs",
    "legal_target_player_seats",
    "player_controlled_artifact_and_land_refs",
    "sacrifice_plan_for",
]
