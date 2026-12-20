"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-336`` (``p2-b7-36``).

Cards covered:
1. Burning-Tree Shaman (Creature — Centaur Shaman, ``{1}{R}{G}``, 3/4)
   - ``Whenever a player activates an ability that isn't a mana ability, this
     creature deals 1 damage to that player.``

2. Jagged Poppet (Creature — Ogre Warrior, ``{1}{B}{R}``, 3/4)
   - ``Whenever this creature is dealt damage, discard that many cards.``
   - ``Hellbent — Whenever this creature deals combat damage to a player, if you
     have no cards in hand, that player discards cards equal to the damage.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BURNING_TREE_SHAMAN_NAME = "Burning-Tree Shaman"
BURNING_TREE_SHAMAN_TEMPLATE_ID = "p2-b7-36-burning-tree-shaman-v1"
BURNING_TREE_SHAMAN_OP = "p2_b7_36_burning_tree_shaman"
BURNING_TREE_SHAMAN_HANDLER_ID = "choice.p2_b7_36.burning_tree_shaman.v1"
BURNING_TREE_SHAMAN_CAPABILITY = "trigger.burning_tree_shaman.non_mana_ability_damage"
BURNING_TREE_SHAMAN_EVENT = "p2.b7_36.burning_tree_shaman.resolved"
BURNING_TREE_SHAMAN_STATS_KEY = "p2_b7_36_burning_tree_shaman_records"

JAGGED_POPPET_NAME = "Jagged Poppet"
JAGGED_POPPET_DEALT_DAMAGE_TEMPLATE_ID = "p2-b7-36-jagged-poppet-dealt-damage-v1"
JAGGED_POPPET_DEALT_DAMAGE_OP = "p2_b7_36_jagged_poppet_dealt_damage"
JAGGED_POPPET_DEALT_DAMAGE_HANDLER_ID = "choice.p2_b7_36.jagged_poppet_dealt_damage.v1"
JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY = "trigger.jagged_poppet.dealt_damage_discard"
JAGGED_POPPET_DEALT_DAMAGE_EVENT = "p2.b7_36.jagged_poppet.dealt_damage.resolved"
JAGGED_POPPET_DEALT_DAMAGE_STATS_KEY = "p2_b7_36_jagged_poppet_dealt_damage_records"

JAGGED_POPPET_HELLBENT_TEMPLATE_ID = "p2-b7-36-jagged-poppet-hellbent-v1"
JAGGED_POPPET_HELLBENT_OP = "p2_b7_36_jagged_poppet_hellbent"
JAGGED_POPPET_HELLBENT_HANDLER_ID = "choice.p2_b7_36.jagged_poppet_hellbent.v1"
JAGGED_POPPET_HELLBENT_CAPABILITY = "trigger.jagged_poppet.hellbent_combat_damage_discard"
JAGGED_POPPET_HELLBENT_EVENT = "p2.b7_36.jagged_poppet.hellbent.resolved"
JAGGED_POPPET_HELLBENT_STATS_KEY = "p2_b7_36_jagged_poppet_hellbent_records"

P2_B7_36_OPS: frozenset[str] = frozenset(
    {
        BURNING_TREE_SHAMAN_OP,
        JAGGED_POPPET_DEALT_DAMAGE_OP,
        JAGGED_POPPET_HELLBENT_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

from .p2_runtime_helpers_1 import shared_resolve_state_87928090 as _resolve_state


from .p2_runtime_helpers_2 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence


from .p2_runtime_helpers_2 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .p2_runtime_helpers_1 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list


from .p2_runtime_helpers_3 import shared_log_event_1bf4bccd as _log_event


from .p2_runtime_helpers_1 import shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones


def _coerce_non_negative_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, str) and value.strip().isdigit():
        return max(0, int(value.strip()))
    return default


def player_hand_cards(host_or_query: Any, seat: str) -> list[Any]:
    """Return card instances currently in ``seat``'s hand in zone order."""
    if not seat:
        return []
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    cards = getattr(state, "cards", None) or {}
    zones = getattr(pstate, "zones", None) or {}
    hand_ids = list(zones.get("hand") or ())
    result: list[Any] = []
    seen_oids: set[str] = set()
    for oid in hand_ids:
        card = cards.get(oid)
        if card is not None and getattr(card, "zone", None) == "hand":
            result.append(card)
            seen_oids.add(str(oid))
    for oid, card in cards.items():
        if str(oid) in seen_oids:
            continue
        if getattr(card, "zone", None) == "hand" and str(getattr(card, "owner", "") or "") == seat:
            result.append(card)
    return result


def player_hand_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of cards currently in ``seat``'s hand."""
    return tuple(
        str(getattr(card, "ref", "") or "")
        for card in player_hand_cards(host_or_query, seat)
        if getattr(card, "ref", None)
    )


def is_hellbent(host_or_query: Any, seat: str) -> bool:
    """Return True iff ``seat`` has no cards in hand (Hellbent)."""
    return len(player_hand_cards(host_or_query, seat)) == 0


def is_non_mana_ability_activation(
    data: Mapping[str, Any] | None = None,
    *,
    is_mana_ability: bool | None = None,
) -> bool:
    """Return True iff the activated ability is not a mana ability (CR 605.1a)."""
    if is_mana_ability is not None:
        return not bool(is_mana_ability)
    if not isinstance(data, Mapping):
        return True
    if "is_mana_ability" in data:
        return not bool(data["is_mana_ability"])
    if "mana_ability" in data:
        return not bool(data["mana_ability"])
    ability_kind = str(data.get("ability_kind") or "").strip().lower()
    if ability_kind == "mana":
        return False
    return True


def _discard_cards(
    sink: Any,
    seat: str,
    discard_refs: tuple[str, ...],
) -> list[str]:
    """Move ``discard_refs`` from ``seat``'s hand to graveyard (CR 701.8a)."""
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    discarded: list[str] = []
    use_zto = callable(getattr(sink, "active_seats", None))
    for ref in discard_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "hand":
            continue
        if str(getattr(card, "owner", "") or "") != seat:
            continue
        oid = str(card.object_id)
        if use_zto:
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(oid, "graveyard")
        else:
            _remove_from_all_zones(state, oid)
            pstate.zones.setdefault("graveyard", []).append(oid)
            card.zone = "graveyard"
            card.controller = seat
        discarded.append(ref)
    return discarded


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BurningTreeShamanDamageIntent:
    controller: str
    source_ref: str
    activating_player: str
    is_mana_ability: bool = False
    damage_amount: int = 1
    capability: str = BURNING_TREE_SHAMAN_CAPABILITY


@dataclass(frozen=True)
class JaggedPoppetDealtDamageDiscardIntent:
    controller: str
    source_ref: str
    damage_amount: int
    discard_refs: tuple[str, ...] = ()
    capability: str = JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY

    def __post_init__(self) -> None:
        if self.damage_amount < 0:
            raise SemanticNodeError(
                f"{JAGGED_POPPET_NAME} damage_amount must be non-negative, got {self.damage_amount!r}"
            )


@dataclass(frozen=True)
class JaggedPoppetHellbentDiscardIntent:
    controller: str
    source_ref: str
    damaged_player: str
    damage_amount: int
    discard_refs: tuple[str, ...] = ()
    is_combat_damage: bool = True
    capability: str = JAGGED_POPPET_HELLBENT_CAPABILITY

    def __post_init__(self) -> None:
        if self.damage_amount < 0:
            raise SemanticNodeError(
                f"{JAGGED_POPPET_NAME} damage_amount must be non-negative, got {self.damage_amount!r}"
            )


P2_B7_36_INTENT_TYPES = (
    BurningTreeShamanDamageIntent,
    JaggedPoppetDealtDamageDiscardIntent,
    JaggedPoppetHellbentDiscardIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_burning_tree_shaman(
    sink: Any,
    intent: BurningTreeShamanDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    applied = False
    damage_dealt = 0
    reason = ""
    target_seat = intent.activating_player

    if intent.is_mana_ability:
        reason = "mana_ability_ignored"
    elif not target_seat:
        reason = "missing_activating_player"
    else:
        target_pstate = (getattr(state, "players", None) or {}).get(target_seat)
        if target_pstate is None:
            reason = "unknown_activating_player"
        else:
            amount = max(0, int(intent.damage_amount))
            target_pstate.life = int(getattr(target_pstate, "life", 0)) - amount
            applied = amount > 0
            damage_dealt = amount
            reason = "dealt_damage_to_activating_player"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "activating_player": target_seat,
        "is_mana_ability": bool(intent.is_mana_ability),
        "damage_dealt": damage_dealt,
        "applied": applied,
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, BURNING_TREE_SHAMAN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        BURNING_TREE_SHAMAN_EVENT,
        f"{BURNING_TREE_SHAMAN_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_jagged_poppet_dealt_damage(
    sink: Any,
    intent: JaggedPoppetDealtDamageDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    discarded: list[str] = []
    reason = ""

    if intent.damage_amount <= 0:
        reason = "no_damage"
    elif not intent.controller:
        reason = "missing_controller"
    else:
        available = player_hand_refs(sink, intent.controller)
        if not available:
            reason = "hand_empty"
        else:
            requested = tuple(intent.discard_refs)
            if not requested and len(available) <= intent.damage_amount:
                requested = available
            discarded = _discard_cards(sink, intent.controller, requested)
            reason = "discarded_cards" if discarded else "no_cards_discarded"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "damage_amount": int(intent.damage_amount),
        "discarded_refs": list(discarded),
        "discard_count": len(discarded),
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, JAGGED_POPPET_DEALT_DAMAGE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        JAGGED_POPPET_DEALT_DAMAGE_EVENT,
        f"{JAGGED_POPPET_NAME}: {reason}",
        details,
    )
    return intent.controller, details


def _execute_jagged_poppet_hellbent(
    sink: Any,
    intent: JaggedPoppetHellbentDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    discarded: list[str] = []
    hellbent_met = is_hellbent(sink, intent.controller)
    reason = ""

    if not intent.is_combat_damage:
        reason = "not_combat_damage"
    elif not intent.damaged_player:
        reason = "missing_damaged_player"
    elif intent.damage_amount <= 0:
        reason = "no_damage"
    elif not hellbent_met:
        # Intervening-if rechecked on resolution (CR 603.4).
        reason = "hellbent_not_met"
    else:
        available = player_hand_refs(sink, intent.damaged_player)
        if not available:
            reason = "target_hand_empty"
        else:
            requested = tuple(intent.discard_refs)
            if not requested and len(available) <= intent.damage_amount:
                requested = available
            discarded = _discard_cards(sink, intent.damaged_player, requested)
            reason = "target_discarded_cards" if discarded else "no_cards_discarded"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "damaged_player": intent.damaged_player,
        "damage_amount": int(intent.damage_amount),
        "is_combat_damage": bool(intent.is_combat_damage),
        "hellbent_met": hellbent_met,
        "discarded_refs": list(discarded),
        "discard_count": len(discarded),
        "reason": reason,
    }
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, JAGGED_POPPET_HELLBENT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        JAGGED_POPPET_HELLBENT_EVENT,
        f"{JAGGED_POPPET_NAME} (Hellbent): {reason}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_36_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BurningTreeShamanDamageIntent):
        return _execute_burning_tree_shaman(sink, intent)
    if isinstance(intent, JaggedPoppetDealtDamageDiscardIntent):
        return _execute_jagged_poppet_dealt_damage(sink, intent)
    if isinstance(intent, JaggedPoppetHellbentDiscardIntent):
        return _execute_jagged_poppet_hellbent(sink, intent)
    raise TypeError(f"Unsupported p2_b7_36 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_36_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_36_OPS:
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
        if op == BURNING_TREE_SHAMAN_OP:
            for key in ("activating_player", "is_mana_ability", "mana_ability", "ability_kind"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == JAGGED_POPPET_DEALT_DAMAGE_OP:
            if "damage_amount" not in bound and "damage_amount" in item_ctx:
                bound["damage_amount"] = item_ctx["damage_amount"]
            elif "damage_amount" not in bound and "amount" in item_ctx:
                bound["damage_amount"] = item_ctx["amount"]
        elif op == JAGGED_POPPET_HELLBENT_OP:
            for key in ("damaged_player", "is_combat_damage"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
            if "damage_amount" not in bound and "damage_amount" in item_ctx:
                bound["damage_amount"] = item_ctx["damage_amount"]
            elif "damage_amount" not in bound and "amount" in item_ctx:
                bound["damage_amount"] = item_ctx["amount"]

    if op == BURNING_TREE_SHAMAN_OP:
        bound["is_mana_ability"] = not is_non_mana_ability_activation(bound)
    elif op == JAGGED_POPPET_DEALT_DAMAGE_OP:
        bound["damage_amount"] = _coerce_non_negative_int(bound.get("damage_amount", 0))
    elif op == JAGGED_POPPET_HELLBENT_OP:
        bound["damage_amount"] = _coerce_non_negative_int(bound.get("damage_amount", 0))
        if "is_combat_damage" in bound:
            bound["is_combat_damage"] = bool(bound["is_combat_damage"])

    return bound
