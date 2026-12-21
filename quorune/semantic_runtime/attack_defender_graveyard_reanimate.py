"""Semantic runtime handler for attack-triggered reanimation from the defending
player's graveyard (Rakshasa Debaser).

CR references:
- CR 115.1d: Triggered ability targets chosen when placed on stack.
- CR 400.7: Object leaving and re-entering a zone becomes a new object.
- CR 508.1 / 508.4: Creature attacking a planeswalker has that planeswalker's
  controller as defending player; creatures put onto the battlefield during
  combat do not enter attacking and cannot attack that combat even with haste.
- CR 603.2 / 608.2b / 608.2h: Trigger timing and target revalidation on
  resolution.
- CR 800.4a: Owner remains the defending player when controlled by attacker.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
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

RAKSHASA_DEBASER_NAME = "Rakshasa Debaser"
RAKSHASA_DEBASER_ORACLE_ID = "db286eef-f0df-4f7c-8e06-957447166950"
ATTACK_DEFENDER_GY_REANIMATE_TEMPLATE_ID = "attack-defender-graveyard-reanimate-v1"
ATTACK_DEFENDER_GY_REANIMATE_OP = "attack_defender_graveyard_reanimate"
ATTACK_DEFENDER_GY_REANIMATE_HANDLER_ID = "choice.attack_defender_graveyard_reanimate.v1"
ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY = (
    "trigger.attack.target_defending_graveyard_creature_reanimate"
)
ATTACK_DEFENDER_GY_REANIMATE_EVENT = "attack_defender_graveyard_reanimate.resolved"
ATTACK_DEFENDER_GY_REANIMATE_STATS_KEY = "attack_defender_graveyard_reanimate_records"

ATTACK_DEFENDER_GY_REANIMATE_OPS: frozenset[str] = frozenset(
    {
        ATTACK_DEFENDER_GY_REANIMATE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AttackDefenderGraveyardReanimateIntent:
    """Intent to put target creature card from defending player's graveyard onto
    the battlefield under ``controller``'s control (CR 400.7, 508.4, 608.2b).
    """

    controller: str
    source_ref: str
    defending_player: str = ""
    target_card_ref: str = ""
    target_zone_change_counter: int | None = None
    had_target: bool = True
    target_illegal: bool = False
    turn_sequence: int | None = None
    combat_id: str = ""


ATTACK_DEFENDER_GY_REANIMATE_INTENT_TYPES: tuple[type[Any], ...] = (
    AttackDefenderGraveyardReanimateIntent,
)


# ---------------------------------------------------------------------------
# Shared helpers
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


def _card_zcc(card: Any) -> int | None:
    value = getattr(card, "zone_change_counter", None)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _current_turn_sequence(host_or_query: Any, fallback: int | None = None) -> int:
    if isinstance(fallback, int) and not isinstance(fallback, bool):
        return fallback
    state = _resolve_state(host_or_query)
    if state is None:
        return 0
    for attr in ("turn_sequence", "turn_number"):
        value = getattr(state, attr, None)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return 0


def _current_combat_id(host_or_query: Any, fallback: str = "") -> str:
    if fallback:
        return str(fallback)
    state = _resolve_state(host_or_query)
    if state is None:
        return "combat-0"
    turn_seq = _current_turn_sequence(host_or_query)
    phase = str(getattr(state, "phase", "") or "combat")
    combat_index = getattr(state, "combat_index", None)
    if isinstance(combat_index, int) and not isinstance(combat_index, bool):
        return f"t{turn_seq}-c{combat_index}"
    return f"t{turn_seq}-{phase}"


def _active_seat_order(host_or_query: Any) -> tuple[str, ...]:
    active = getattr(host_or_query, "active_seats", None)
    if active:
        return tuple(str(seat) for seat in active if seat)
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", {}) or {}
    order = getattr(state, "turn_order", ()) or tuple(players.keys())
    seats: list[str] = []
    for seat in order:
        player = players.get(seat)
        if player is None:
            continue
        if bool(getattr(player, "eliminated", False)) or bool(
            getattr(player, "has_lost", False)
        ):
            continue
        if getattr(player, "in_game", True) is False:
            continue
        seats.append(str(seat))
    return tuple(seats)


def legal_opponent_seats(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return active seats other than ``controller`` in turn order."""
    return tuple(
        seat for seat in _active_seat_order(host_or_query) if seat and seat != controller
    )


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


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` has card type creature (and is not a token)."""
    if card is None:
        return False
    if bool(getattr(card, "is_token", False)):
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def _ensure_zone_list(player_state: Any, zone: str) -> list[str]:
    zones = getattr(player_state, "zones", None)
    if isinstance(zones, dict):
        bucket = zones.setdefault(zone, [])
        if isinstance(bucket, list):
            return bucket
    bucket = getattr(player_state, zone, None)
    if isinstance(bucket, list):
        return bucket
    return []


def _ensure_battlefield_placement(state: Any, controller: str, ref: str) -> None:
    players = getattr(state, "players", {}) or {}
    ctrl_pstate = players.get(controller)
    if ctrl_pstate is not None:
        bf = _ensure_zone_list(ctrl_pstate, "battlefield")
        if ref not in bf:
            bf.append(ref)


# ---------------------------------------------------------------------------
# Target legality helpers
# ---------------------------------------------------------------------------


def is_legal_defender_graveyard_creature_target(
    host_or_query: Any,
    *,
    controller: str,
    defending_player: str,
    target_ref: str,
    expected_zone_change_counter: int | None = None,
) -> bool:
    """Return True iff ``target_ref`` is a legal target creature card in
    ``defending_player``'s graveyard (CR 115.1d, CR 400.7, CR 608.2b).
    """
    if not controller or not defending_player or not target_ref:
        return False
    if defending_player == controller:
        return False
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return False
    if str(getattr(card, "zone", "") or "") != "graveyard":
        return False
    if _card_owner(card) != defending_player:
        return False
    if not is_creature_card(host_or_query, card):
        return False
    if expected_zone_change_counter is not None:
        current_zcc = _card_zcc(card)
        if current_zcc is not None and current_zcc != expected_zone_change_counter:
            return False
    return True


def legal_defender_graveyard_creature_targets(
    host_or_query: Any,
    *,
    controller: str,
    defending_player: str,
) -> tuple[str, ...]:
    """Return sorted refs of legal creature cards in ``defending_player``'s
    graveyard.
    """
    if not controller or not defending_player or defending_player == controller:
        return ()
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        ref = _card_ref(card)
        if not ref:
            continue
        if is_legal_defender_graveyard_creature_target(
            host_or_query,
            controller=controller,
            defending_player=defending_player,
            target_ref=ref,
        ):
            refs.append(ref)
    return tuple(sorted(refs))


def card_zone_change_counter(host_or_query: Any, target_ref: str) -> int | None:
    """Return current ``zone_change_counter`` for ``target_ref`` if present."""
    if not target_ref:
        return None
    card = _card_by_ref(host_or_query, target_ref)
    if card is None:
        return None
    return _card_zcc(card)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def _execute_attack_defender_graveyard_reanimate(
    host: Any,
    intent: AttackDefenderGraveyardReanimateIntent,
) -> dict[str, Any]:
    turn_seq = _current_turn_sequence(host, intent.turn_sequence)
    combat_id = _current_combat_id(host, intent.combat_id)
    records = _ensure_stats_list(host, ATTACK_DEFENDER_GY_REANIMATE_STATS_KEY)

    if not intent.had_target or intent.target_illegal or not intent.target_card_ref:
        record = {
            "op": ATTACK_DEFENDER_GY_REANIMATE_OP,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "defending_player": intent.defending_player,
            "target_card_ref": intent.target_card_ref,
            "resolved": False,
            "reanimated": False,
            "enters_attacking": False,
            "can_attack_this_combat": False,
            "reason": "target_illegal",
            "turn_sequence": turn_seq,
            "combat_id": combat_id,
        }
        records.append(record)
        _log_event(
            host,
            intent.controller,
            ATTACK_DEFENDER_GY_REANIMATE_EVENT,
            f"{RAKSHASA_DEBASER_NAME} trigger fizzled (illegal target).",
            record,
        )
        return record

    if not is_legal_defender_graveyard_creature_target(
        host,
        controller=intent.controller,
        defending_player=intent.defending_player,
        target_ref=intent.target_card_ref,
        expected_zone_change_counter=intent.target_zone_change_counter,
    ):
        record = {
            "op": ATTACK_DEFENDER_GY_REANIMATE_OP,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "defending_player": intent.defending_player,
            "target_card_ref": intent.target_card_ref,
            "resolved": False,
            "reanimated": False,
            "enters_attacking": False,
            "can_attack_this_combat": False,
            "reason": "target_no_longer_legal",
            "turn_sequence": turn_seq,
            "combat_id": combat_id,
        }
        records.append(record)
        _log_event(
            host,
            intent.controller,
            ATTACK_DEFENDER_GY_REANIMATE_EVENT,
            f"{RAKSHASA_DEBASER_NAME} trigger fizzled (target no longer legal).",
            record,
        )
        return record

    card = _card_by_ref(host, intent.target_card_ref)
    state = _resolve_state(host)
    if card is None or state is None:
        record = {
            "op": ATTACK_DEFENDER_GY_REANIMATE_OP,
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "defending_player": intent.defending_player,
            "target_card_ref": intent.target_card_ref,
            "resolved": False,
            "reanimated": False,
            "enters_attacking": False,
            "can_attack_this_combat": False,
            "reason": "missing_state_or_card",
            "turn_sequence": turn_seq,
            "combat_id": combat_id,
        }
        records.append(record)
        return record

    owner = _card_owner(card)
    oid = str(getattr(card, "object_id", "") or _card_ref(card))
    ref = _card_ref(card)

    _remove_from_all_zones(state, oid)
    _ensure_battlefield_placement(state, intent.controller, ref)

    card.zone = "battlefield"
    card.controller = intent.controller
    card.tapped = False
    if hasattr(card, "zone_change_counter"):
        current_zcc = getattr(card, "zone_change_counter", 0)
        if isinstance(current_zcc, int) and not isinstance(current_zcc, bool):
            card.zone_change_counter = current_zcc + 1
    if hasattr(card, "summoning_sick"):
        card.summoning_sick = True
    if hasattr(card, "entered_battlefield_turn_sequence"):
        card.entered_battlefield_turn_sequence = turn_seq

    # Ruling 2020-11-10: creatures put onto the battlefield by this ability
    # cannot attack that combat, even if they have haste.
    record = {
        "op": ATTACK_DEFENDER_GY_REANIMATE_OP,
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "defending_player": intent.defending_player,
        "owner": owner,
        "target_card_ref": ref,
        "resolved": True,
        "reanimated": True,
        "enters_attacking": False,
        "can_attack_this_combat": False,
        "reason": "reanimated_under_controller",
        "turn_sequence": turn_seq,
        "combat_id": combat_id,
    }
    records.append(record)
    _log_event(
        host,
        intent.controller,
        ATTACK_DEFENDER_GY_REANIMATE_EVENT,
        (
            f"{RAKSHASA_DEBASER_NAME} put {ref} from {owner}'s graveyard onto "
            f"the battlefield under {intent.controller}'s control."
        ),
        record,
    )
    return record


# ---------------------------------------------------------------------------
# Dispatcher & effect binding
# ---------------------------------------------------------------------------


def execute_attack_defender_graveyard_reanimate_intent(
    host: Any,
    intent: Any,
) -> dict[str, Any]:
    if isinstance(intent, AttackDefenderGraveyardReanimateIntent):
        return _execute_attack_defender_graveyard_reanimate(host, intent)
    raise SemanticNodeError(
        f"Unsupported attack_defender_graveyard_reanimate intent: {type(intent).__name__}"
    )


def bind_attack_defender_graveyard_reanimate_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in ATTACK_DEFENDER_GY_REANIMATE_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")

    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    item_targets = getattr(item, "targets", None) or ()

    if isinstance(item_ctx, Mapping):
        for key in (
            "defending_player",
            "target_card_ref",
            "target_zone_change_counter",
            "had_target",
            "target_illegal",
            "turn_sequence",
            "combat_id",
        ):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]
        # Ruling 2020-11-10: If a creature is attacking a planeswalker,
        # that planeswalker's controller is the defending player.
        if not bound.get("defending_player"):
            pw_controller = item_ctx.get("attacked_planeswalker_controller")
            if pw_controller:
                bound["defending_player"] = str(pw_controller)

    if "target_card_ref" not in bound and item_targets:
        bound["target_card_ref"] = str(item_targets[0])

    if bound.get("target_card_ref") and "target_zone_change_counter" not in bound:
        zcc = card_zone_change_counter(host, str(bound["target_card_ref"]))
        if zcc is not None:
            bound["target_zone_change_counter"] = zcc

    return bound


__all__: Sequence[str] = (
    "ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY",
    "ATTACK_DEFENDER_GY_REANIMATE_EVENT",
    "ATTACK_DEFENDER_GY_REANIMATE_HANDLER_ID",
    "ATTACK_DEFENDER_GY_REANIMATE_INTENT_TYPES",
    "ATTACK_DEFENDER_GY_REANIMATE_OP",
    "ATTACK_DEFENDER_GY_REANIMATE_OPS",
    "ATTACK_DEFENDER_GY_REANIMATE_STATS_KEY",
    "ATTACK_DEFENDER_GY_REANIMATE_TEMPLATE_ID",
    "AttackDefenderGraveyardReanimateIntent",
    "RAKSHASA_DEBASER_NAME",
    "RAKSHASA_DEBASER_ORACLE_ID",
    "bind_attack_defender_graveyard_reanimate_effect",
    "card_zone_change_counter",
    "execute_attack_defender_graveyard_reanimate_intent",
    "is_creature_card",
    "is_legal_defender_graveyard_creature_target",
    "legal_defender_graveyard_creature_targets",
    "legal_opponent_seats",
)
