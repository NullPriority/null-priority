"""Semantic runtime handlers for Predatory Rampage (creatures you control get
+3/+3 until end of turn; each creature your opponents control blocks this turn
if able) and Public Execution (destroy target creature an opponent controls;
each other creature that player controls gets -2/-0 until end of turn).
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

PREDATORY_RAMPAGE_NAME = "Predatory Rampage"
PREDATORY_RAMPAGE_ORACLE_ID = "ee6d271c-0728-4080-85bb-a6af05f8b213"
PREDATORY_RAMPAGE_TEMPLATE_ID = "predatory-rampage-team-pump-and-must-block-v1"
PREDATORY_RAMPAGE_OP = "predatory_rampage_team_pump_and_must_block"
PREDATORY_RAMPAGE_HANDLER_ID = "choice.team_pump_must_block.predatory_rampage.v1"
PREDATORY_RAMPAGE_CAPABILITY = "spell.team_pump_three_opponents_must_block"
PREDATORY_RAMPAGE_EVENT = "team_pump_must_block.predatory_rampage.resolved"
PREDATORY_RAMPAGE_STATS_KEY = "predatory_rampage_records"
PREDATORY_RAMPAGE_PUMP_KEY = "predatory_rampage_pump_eot"
PREDATORY_RAMPAGE_MUST_BLOCK_KEY = "predatory_rampage_must_block_turns"
PREDATORY_RAMPAGE_PUMP_POWER = 3
PREDATORY_RAMPAGE_PUMP_TOUGHNESS = 3

PUBLIC_EXECUTION_NAME = "Public Execution"
PUBLIC_EXECUTION_ORACLE_ID = "6125f993-970c-469a-b557-23d4dc6684f4"
PUBLIC_EXECUTION_TEMPLATE_ID = "public-execution-destroy-and-shrink-others-v1"
PUBLIC_EXECUTION_OP = "public_execution_destroy_and_shrink_others"
PUBLIC_EXECUTION_HANDLER_ID = "choice.destroy_shrink_others.public_execution.v1"
PUBLIC_EXECUTION_CAPABILITY = "spell.destroy_target_opponent_creature_shrink_others"
PUBLIC_EXECUTION_EVENT = "destroy_shrink_others.public_execution.resolved"
PUBLIC_EXECUTION_STATS_KEY = "public_execution_records"
PUBLIC_EXECUTION_SHRINK_KEY = "public_execution_shrink_eot"
PUBLIC_EXECUTION_SHRINK_POWER = -2
PUBLIC_EXECUTION_SHRINK_TOUGHNESS = 0

TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_OPS: frozenset[str] = frozenset(
    {
        PREDATORY_RAMPAGE_OP,
        PUBLIC_EXECUTION_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PredatoryRampageIntent:
    """Intent for Predatory Rampage: locked-in creatures controlled by the
    caster get +3/+3 until end of turn, and a turn-wide requirement forces
    each creature opponents control to block this turn if able.
    """

    controller: str
    source_ref: str
    turn_sequence: int | None = None


@dataclass(frozen=True)
class PublicExecutionIntent:
    """Intent for Public Execution: destroy target creature an opponent
    controls, and each other creature that player controls as it resolves gets
    -2/-0 until end of turn.
    """

    controller: str
    source_ref: str
    target_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False
    turn_sequence: int | None = None


TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_INTENT_TYPES: tuple[type[Any], ...] = (
    PredatoryRampageIntent,
    PublicExecutionIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, zone, and turn helpers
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


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if _is_phased_out(card):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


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


def _ensure_card_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        card.annotations = ann
    return ann


def _ensure_player_stats(pstate: Any) -> dict[str, Any]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats) if isinstance(stats, Mapping) else {}
        pstate.stats = stats
    return stats


def _card_has_keyword(card: Any, keyword: str) -> bool:
    kw = keyword.casefold()
    for attr in ("keywords", "granted_keywords"):
        vals = getattr(card, attr, None)
        if isinstance(vals, (list, tuple, set, frozenset)):
            if any(str(v).casefold() == kw for v in vals):
                return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get(kw)):
            return True
        vals = ann.get("keywords")
        if isinstance(vals, (list, tuple, set, frozenset)):
            if any(str(v).casefold() == kw for v in vals):
                return True
    return False


def _creature_is_targetable_by(card: Any, controller: str) -> bool:
    if _card_has_keyword(card, "shroud"):
        return False
    if _card_controller(card) != controller and _card_has_keyword(card, "hexproof"):
        return False
    return True


def _player_in_game(host_or_query: Any, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return False
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    if not bool(getattr(pstate, "in_game", True)):
        return False
    if bool(getattr(pstate, "eliminated", False)):
        return False
    active_seats = getattr(host_or_query, "active_seats", None)
    if active_seats is not None and seat not in {str(s) for s in active_seats}:
        return False
    return True


def _opponent_seats(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    raw_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()) if str(s))
    if not raw_order:
        raw_order = tuple(str(s) for s in players.keys() if str(s))
    if controller and controller in raw_order:
        idx = raw_order.index(controller)
        ordered = raw_order[idx:] + raw_order[:idx]
    else:
        ordered = raw_order
    return tuple(
        seat for seat in ordered if seat != controller and _player_in_game(host_or_query, seat)
    )


def _move_card_to_graveyard(state: Any, card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = "graveyard"
    owner = _card_owner(card)
    pstate = (getattr(state, "players", None) or {}).get(owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            gy_zone = zones.get("graveyard")
            if isinstance(gy_zone, list) and oid and oid not in gy_zone:
                gy_zone.append(oid)
        gy_attr = getattr(pstate, "graveyard", None)
        if isinstance(gy_attr, list) and oid and oid not in gy_attr:
            gy_attr.append(oid)
    global_gy = getattr(state, "graveyard", None)
    if isinstance(global_gy, list) and oid and oid not in global_gy:
        global_gy.append(oid)


def controlled_creature_refs_for(
    host_or_query: Any,
    controller: str,
    *,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of phased-in creatures currently controlled by
    ``controller`` on the battlefield.
    """
    if not controller:
        return ()
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen or (exclude_ref and ref == exclude_ref):
            continue
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        if _card_controller(card) != controller:
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


def legal_opponent_creature_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of targetable creatures controlled by opponents."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        card_ctrl = _card_controller(card)
        if not card_ctrl or card_ctrl == controller:
            continue
        if not _creature_is_targetable_by(card, controller):
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


def is_legal_public_execution_target(
    host_or_query: Any,
    controller: str,
    target_ref: str,
) -> bool:
    if not target_ref:
        return False
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or not is_creature_on_battlefield(host_or_query, card):
        return False
    card_ctrl = _card_controller(card)
    if not card_ctrl or card_ctrl == controller:
        return False
    return _creature_is_targetable_by(card, controller)


# ---------------------------------------------------------------------------
# Predatory Rampage query helpers (rulings 1-5)
# ---------------------------------------------------------------------------


def predatory_rampage_pump_for_turn(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Return ``(power_bonus, toughness_bonus)`` from Predatory Rampage for
    ``card`` on the given turn. Only creatures locked in as Predatory Rampage
    resolved have entries (Ruling 2012-07-01, CR 611.2c).
    """
    if card is None:
        return (0, 0)
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return (0, 0)
    by_turn = ann.get(PREDATORY_RAMPAGE_PUMP_KEY)
    if not isinstance(by_turn, Mapping):
        return (0, 0)
    turn_key = str(_current_turn_sequence(host_or_query, turn_sequence))
    entry = by_turn.get(turn_key)
    if not isinstance(entry, Mapping):
        return (0, 0)
    return (int(entry.get("power", 0) or 0), int(entry.get("toughness", 0) or 0))


def is_under_predatory_rampage_must_block(
    host_or_query: Any,
    seat: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``seat`` is an opponent of a player who resolved
    Predatory Rampage on the given turn. Applies dynamically to any creature
    ``seat`` controls during declare blockers (Ruling 2012-07-01).
    """
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return False
    turn_key = str(_current_turn_sequence(host_or_query, turn_sequence))
    players = getattr(state, "players", None) or {}
    for caster_seat, pstate in players.items():
        if str(caster_seat) == seat:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        by_turn = stats.get(PREDATORY_RAMPAGE_MUST_BLOCK_KEY)
        if isinstance(by_turn, Mapping) and bool(by_turn.get(turn_key)):
            return True
    return False


def predatory_rampage_forces_attack(
    host_or_query: Any = None,
    creature_ref: str | None = None,
) -> bool:
    """Ruling 2012-07-01: Predatory Rampage doesn't force any creature to attack."""
    del host_or_query, creature_ref
    return False


def opponent_chooses_blocker_assignment() -> bool:
    """Ruling 2012-07-01: The opponent still chooses which attacking creature
    each creature they control blocks.
    """
    return True


def _creature_cant_block(card: Any) -> bool:
    if bool(getattr(card, "cant_block", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("cant_block")):
        return True
    return False


def creature_must_block_this_turn(
    host_or_query: Any,
    creature_ref: str,
    turn_sequence: int | None = None,
    *,
    has_attackers: bool = True,
    blocking_cost_required: bool = False,
) -> bool:
    """Return True iff ``creature_ref`` must block this turn if able under
    Predatory Rampage (Rulings 2012-07-01 and 2023-07-28, CR 509.1b-d).
    """
    if not has_attackers or blocking_cost_required:
        return False
    card = _card_by_ref(host_or_query, creature_ref)
    if card is None or not is_creature_on_battlefield(host_or_query, card):
        return False
    ctrl = _card_controller(card)
    if not is_under_predatory_rampage_must_block(host_or_query, ctrl, turn_sequence=turn_sequence):
        return False
    if bool(getattr(card, "tapped", False)):
        return False
    if _creature_cant_block(card):
        return False
    return True


def validate_block_declaration(
    host_or_query: Any,
    seat: str,
    assignments: Mapping[str, str | None],
    *,
    attacking_refs: Sequence[str] = (),
    turn_sequence: int | None = None,
    blocking_cost_refs: Sequence[str] = (),
) -> dict[str, Any]:
    """Validate an opponent's proposed blocker assignments under Predatory Rampage.

    - Ruling 1 (2012-07-01): Any attacker in ``attacking_refs`` may be chosen.
    - Ruling 4 (2012-07-01): Newly entered / gained-control creatures are included.
    - Ruling 5 (2023-07-28): Tapped, ``cant_block``, cost-gated, or no-attacker
      creatures are not required to block.
    """
    attackers = {str(a) for a in attacking_refs if str(a)}
    cost_gated = {str(r) for r in blocking_cost_refs if str(r)}
    has_attackers = bool(attackers)
    violations: list[dict[str, str]] = []
    required_refs: list[str] = []

    for ref in controlled_creature_refs_for(host_or_query, seat):
        must = creature_must_block_this_turn(
            host_or_query,
            ref,
            turn_sequence=turn_sequence,
            has_attackers=has_attackers,
            blocking_cost_required=(ref in cost_gated),
        )
        chosen_attacker = assignments.get(ref)
        if chosen_attacker is not None and str(chosen_attacker) not in attackers:
            violations.append(
                {
                    "blocker_ref": ref,
                    "reason": "illegal_attacker_ref",
                }
            )
            continue
        if must:
            required_refs.append(ref)
            if not chosen_attacker:
                violations.append(
                    {
                        "blocker_ref": ref,
                        "reason": "must_block_if_able",
                    }
                )

    return {
        "valid": not violations,
        "seat": seat,
        "required_blocker_refs": required_refs,
        "violations": violations,
        "opponent_chooses_attacker": True,
        "forces_attack": False,
    }


# ---------------------------------------------------------------------------
# Public Execution query helpers
# ---------------------------------------------------------------------------


def public_execution_shrink_for_turn(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Return ``(power_delta, toughness_delta)`` from Public Execution for
    ``card`` on the given turn (Ruling 2012-07-01, CR 611.2c).
    """
    if card is None:
        return (0, 0)
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return (0, 0)
    by_turn = ann.get(PUBLIC_EXECUTION_SHRINK_KEY)
    if not isinstance(by_turn, Mapping):
        return (0, 0)
    turn_key = str(_current_turn_sequence(host_or_query, turn_sequence))
    entry = by_turn.get(turn_key)
    if not isinstance(entry, Mapping):
        return (0, 0)
    return (int(entry.get("power", 0) or 0), int(entry.get("toughness", 0) or 0))


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_predatory_rampage(
    sink: Any,
    intent: PredatoryRampageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    turn_key = str(turn_seq)

    # Ruling 3 (2012-07-01, CR 611.2c): lock in only creatures controlled by
    # the caster when Predatory Rampage resolves for the +3/+3 bonus.
    pumped_refs = list(controlled_creature_refs_for(sink, intent.controller))
    for ref_s in pumped_refs:
        card = _card_by_ref(sink, ref_s)
        if card is None:
            continue
        ann = _ensure_card_annotations(card)
        by_turn = dict(ann.get(PREDATORY_RAMPAGE_PUMP_KEY) or {})
        prev = by_turn.get(turn_key) if isinstance(by_turn.get(turn_key), Mapping) else {}
        by_turn[turn_key] = {
            "power": int(prev.get("power", 0) or 0) + PREDATORY_RAMPAGE_PUMP_POWER,
            "toughness": int(prev.get("toughness", 0) or 0) + PREDATORY_RAMPAGE_PUMP_TOUGHNESS,
        }
        ann[PREDATORY_RAMPAGE_PUMP_KEY] = by_turn

    # Ruling 4 (2012-07-01): record turn-wide must-block requirement dynamically
    # on caster's PlayerState.stats (affects opponents' creatures even if they
    # enter or change control later this turn).
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        stats = _ensure_player_stats(ctrl_state)
        by_turn_req = dict(stats.get(PREDATORY_RAMPAGE_MUST_BLOCK_KEY) or {})
        by_turn_req[turn_key] = True
        stats[PREDATORY_RAMPAGE_MUST_BLOCK_KEY] = by_turn_req

    affected_opponents = list(_opponent_seats(sink, intent.controller))
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn_sequence": turn_seq,
        "pumped_refs": pumped_refs,
        "pump_power": PREDATORY_RAMPAGE_PUMP_POWER,
        "pump_toughness": PREDATORY_RAMPAGE_PUMP_TOUGHNESS,
        "must_block_active": True,
        "affected_opponents": affected_opponents,
        "forces_attack": False,
        "opponent_chooses_blocker_assignment": True,
    }
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, PREDATORY_RAMPAGE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        PREDATORY_RAMPAGE_EVENT,
        (
            f"{PREDATORY_RAMPAGE_NAME}: {len(pumped_refs)} creature(s) got +3/+3 until end of turn; "
            "each creature opponents control blocks this turn if able"
        ),
        details,
    )
    return intent.controller, details


def _execute_public_execution(
    sink: Any,
    intent: PublicExecutionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    turn_key = str(turn_seq)
    target_ref = str(intent.target_ref or "")

    legal = (
        not intent.target_illegal
        and bool(intent.had_target)
        and is_legal_public_execution_target(sink, intent.controller, target_ref)
    )
    fizzled = not legal
    target_controller = ""
    destroyed = False
    indestructible = False
    regenerated = False
    shrunk_refs: list[str] = []

    if not fizzled:
        target_card = _card_by_ref(sink, target_ref)
        target_controller = _card_controller(target_card)

        # Ruling 2 (2012-07-01, CR 611.2c): lock in the other creatures
        # controlled by that player as Public Execution resolves.
        shrunk_refs = list(
            controlled_creature_refs_for(
                sink,
                target_controller,
                exclude_ref=target_ref,
            )
        )

        # Attempt destruction (Ruling 3 2013-07-01: indestructible or
        # regeneration prevents destruction, but others still get -2/-0).
        if _card_has_keyword(target_card, "indestructible"):
            indestructible = True
        else:
            ann = _ensure_card_annotations(target_card)
            shield = ann.get("regeneration_shield")
            if isinstance(shield, int) and not isinstance(shield, bool) and shield > 0:
                ann["regeneration_shield"] = shield - 1
                target_card.tapped = True
                if hasattr(target_card, "marked_damage"):
                    target_card.marked_damage = 0
                regenerated = True
            elif bool(ann.get("regenerates")):
                ann["regenerates"] = False
                target_card.tapped = True
                if hasattr(target_card, "marked_damage"):
                    target_card.marked_damage = 0
                regenerated = True
            else:
                _move_card_to_graveyard(state, target_card)
                destroyed = True

        # Apply -2/-0 until end of turn to each other locked-in creature.
        for ref_s in shrunk_refs:
            other = _card_by_ref(sink, ref_s)
            if other is None:
                continue
            other_ann = _ensure_card_annotations(other)
            by_turn = dict(other_ann.get(PUBLIC_EXECUTION_SHRINK_KEY) or {})
            prev = by_turn.get(turn_key) if isinstance(by_turn.get(turn_key), Mapping) else {}
            by_turn[turn_key] = {
                "power": int(prev.get("power", 0) or 0) + PUBLIC_EXECUTION_SHRINK_POWER,
                "toughness": int(prev.get("toughness", 0) or 0) + PUBLIC_EXECUTION_SHRINK_TOUGHNESS,
            }
            other_ann[PUBLIC_EXECUTION_SHRINK_KEY] = by_turn

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "target_ref": target_ref,
        "target_controller": target_controller,
        "turn_sequence": turn_seq,
        "fizzled": fizzled,
        "destroyed": destroyed,
        "indestructible": indestructible,
        "regenerated": regenerated,
        "shrunk_refs": shrunk_refs,
        "shrink_power": PUBLIC_EXECUTION_SHRINK_POWER,
        "shrink_toughness": PUBLIC_EXECUTION_SHRINK_TOUGHNESS,
    }
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, PUBLIC_EXECUTION_STATS_KEY).append(dict(details))
    if fizzled:
        summary = f"{PUBLIC_EXECUTION_NAME}: fizzled (illegal target); no creature got -2/-0"
    elif destroyed:
        summary = (
            f"{PUBLIC_EXECUTION_NAME}: destroyed {target_ref}; "
            f"{len(shrunk_refs)} other creature(s) got -2/-0 until end of turn"
        )
    elif indestructible:
        summary = (
            f"{PUBLIC_EXECUTION_NAME}: {target_ref} is indestructible; "
            f"{len(shrunk_refs)} other creature(s) still got -2/-0 until end of turn"
        )
    else:
        summary = (
            f"{PUBLIC_EXECUTION_NAME}: {target_ref} regenerated; "
            f"{len(shrunk_refs)} other creature(s) still got -2/-0 until end of turn"
        )
    _log_event(sink, intent.controller, PUBLIC_EXECUTION_EVENT, summary, details)
    return intent.controller, details


def execute_team_pump_must_block_and_destroy_shrink_others_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PredatoryRampageIntent):
        return _execute_predatory_rampage(sink, intent)
    if isinstance(intent, PublicExecutionIntent):
        return _execute_public_execution(sink, intent)
    raise TypeError(
        "Unsupported team_pump_must_block_and_destroy_shrink_others intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_team_pump_must_block_and_destroy_shrink_others_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    del host
    op = raw_effect.get("op")
    if op not in TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == PREDATORY_RAMPAGE_OP:
        if isinstance(item_ctx, Mapping) and "turn_sequence" not in bound and "turn_sequence" in item_ctx:
            bound["turn_sequence"] = item_ctx["turn_sequence"]
    elif op == PUBLIC_EXECUTION_OP:
        if isinstance(item_ctx, Mapping):
            for key in ("target_ref", "had_target", "target_illegal", "turn_sequence"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    return bound


__all__: Sequence[str] = (
    "PREDATORY_RAMPAGE_CAPABILITY",
    "PREDATORY_RAMPAGE_EVENT",
    "PREDATORY_RAMPAGE_HANDLER_ID",
    "PREDATORY_RAMPAGE_MUST_BLOCK_KEY",
    "PREDATORY_RAMPAGE_NAME",
    "PREDATORY_RAMPAGE_OP",
    "PREDATORY_RAMPAGE_ORACLE_ID",
    "PREDATORY_RAMPAGE_PUMP_KEY",
    "PREDATORY_RAMPAGE_PUMP_POWER",
    "PREDATORY_RAMPAGE_PUMP_TOUGHNESS",
    "PREDATORY_RAMPAGE_STATS_KEY",
    "PREDATORY_RAMPAGE_TEMPLATE_ID",
    "PUBLIC_EXECUTION_CAPABILITY",
    "PUBLIC_EXECUTION_EVENT",
    "PUBLIC_EXECUTION_HANDLER_ID",
    "PUBLIC_EXECUTION_NAME",
    "PUBLIC_EXECUTION_OP",
    "PUBLIC_EXECUTION_ORACLE_ID",
    "PUBLIC_EXECUTION_SHRINK_KEY",
    "PUBLIC_EXECUTION_SHRINK_POWER",
    "PUBLIC_EXECUTION_SHRINK_TOUGHNESS",
    "PUBLIC_EXECUTION_STATS_KEY",
    "PUBLIC_EXECUTION_TEMPLATE_ID",
    "PredatoryRampageIntent",
    "PublicExecutionIntent",
    "TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_INTENT_TYPES",
    "TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_OPS",
    "bind_team_pump_must_block_and_destroy_shrink_others_effect",
    "controlled_creature_refs_for",
    "creature_must_block_this_turn",
    "execute_team_pump_must_block_and_destroy_shrink_others_intent",
    "is_creature_on_battlefield",
    "is_legal_public_execution_target",
    "is_under_predatory_rampage_must_block",
    "legal_opponent_creature_refs",
    "opponent_chooses_blocker_assignment",
    "predatory_rampage_forces_attack",
    "predatory_rampage_pump_for_turn",
    "public_execution_shrink_for_turn",
    "validate_block_declaration",
)
