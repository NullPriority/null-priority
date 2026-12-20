"""Semantic runtime handlers for Pull from the Deep (return up to one target
instant card and up to one target sorcery card from your graveyard to your hand,
then exile Pull from the Deep) and Starfall (deal 3 damage to target creature;
if that creature is an enchantment, deal 3 damage to that creature's controller).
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
    shared_in_graveyard_4c762151 as _in_graveyard,
    shared_is_targetable_by_3d89c6d0 as _is_targetable_by,
    shared_on_battlefield_19a2d8a1 as _on_battlefield,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PULL_FROM_THE_DEEP_NAME = "Pull from the Deep"
PULL_FROM_THE_DEEP_ORACLE_ID = "1c0a72dc-4756-4d60-b6b4-4c2c69699efd"
PULL_FROM_THE_DEEP_TEMPLATE_ID = "pull-from-the-deep-spell-regrow-exile-v1"
PULL_FROM_THE_DEEP_OP = "pull_from_the_deep_regrow_spells_exile"
PULL_FROM_THE_DEEP_HANDLER_ID = (
    "choice.spell_regrow_exile.pull_from_the_deep.v1"
)
PULL_FROM_THE_DEEP_CAPABILITY = (
    "spell.return_up_to_one_instant_and_sorcery_self_exile"
)
PULL_FROM_THE_DEEP_EVENT = "spell_regrow_exile.pull_from_the_deep.resolved"
PULL_FROM_THE_DEEP_STATS_KEY = "pull_from_the_deep_records"

STARFALL_NAME = "Starfall"
STARFALL_ORACLE_ID = "b2c840a7-24b4-4ae3-a13f-ed524e18d488"
STARFALL_TEMPLATE_ID = "starfall-enchantment-burn-v1"
STARFALL_OP = "starfall_damage_creature_and_enchantment_controller"
STARFALL_HANDLER_ID = "choice.enchantment_burn.starfall.v1"
STARFALL_CAPABILITY = "spell.damage_target_creature_bonus_if_enchantment"
STARFALL_EVENT = "enchantment_burn.starfall.resolved"
STARFALL_STATS_KEY = "starfall_records"
STARFALL_DAMAGE_AMOUNT = 3

SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_OPS: frozenset[str] = frozenset(
    {
        PULL_FROM_THE_DEEP_OP,
        STARFALL_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PullFromTheDeepIntent:
    """Intent for Pull from the Deep: return up to one target instant card and
    up to one target sorcery card from your graveyard to your hand, then exile
    Pull from the Deep.
    """

    controller: str
    source_ref: str
    instant_ref: str = ""
    sorcery_ref: str = ""


@dataclass(frozen=True)
class StarfallIntent:
    """Intent for Starfall: deal 3 damage to target creature; if that creature
    is an enchantment, deal 3 damage to that creature's controller.
    """

    controller: str
    source_ref: str
    target_ref: str = ""


SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_INTENT_TYPES: tuple[type[Any], ...] = (
    PullFromTheDeepIntent,
    StarfallIntent,
)


# ---------------------------------------------------------------------------
# Shared card-type & zone helpers
# ---------------------------------------------------------------------------


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(t.casefold() for t in types)


def is_instant_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff card has the Instant card type."""
    return "instant" in _card_types(host_or_query, card)


def is_sorcery_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff card has the Sorcery card type."""
    return "sorcery" in _card_types(host_or_query, card)


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff card has the Creature card type."""
    return "creature" in _card_types(host_or_query, card)


def is_enchantment_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff card has the Enchantment card type."""
    return "enchantment" in _card_types(host_or_query, card)


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, Sequence) and not isinstance(cards, (str, bytes)):
        return list(cards)
    return []


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _player_state(host_or_query: Any, seat: str) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _is_card_in_player_graveyard(
    host_or_query: Any,
    card: Any,
    owner: str,
) -> bool:
    if card is None or not owner:
        return False
    if _card_owner(card) != owner:
        return False
    return _in_graveyard(card)


def legal_pull_from_the_deep_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return (instant_refs, sorcery_refs) legally targetable in controller's graveyard."""
    instants: list[str] = []
    sorceries: list[str] = []
    for card in _iter_state_cards(host_or_query):
        ref = _card_ref(card)
        if not ref:
            continue
        if not _is_card_in_player_graveyard(host_or_query, card, controller):
            continue
        if is_instant_card(host_or_query, card):
            instants.append(ref)
        if is_sorcery_card(host_or_query, card):
            sorceries.append(ref)
    return (tuple(sorted(dict.fromkeys(instants))), tuple(sorted(dict.fromkeys(sorceries))))


def legal_starfall_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of targetable creatures on the battlefield."""
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        ref = _card_ref(card)
        if not ref:
            continue
        if getattr(card, "phased_out", False):
            continue
        if not _on_battlefield(card):
            continue
        if not is_creature_card(host_or_query, card):
            continue
        if hasattr(host_or_query, "_combat_keywords"):
            if not _is_targetable_by(host_or_query, card, controller):
                continue
        refs.append(ref)
    return tuple(sorted(dict.fromkeys(refs)))


def _player_zone_list(player: Any, zone_name: str) -> list[str] | None:
    zones = getattr(player, "zones", None)
    if isinstance(zones, Mapping):
        zone = zones.get(zone_name)
        if isinstance(zone, list):
            return zone
    attr = getattr(player, zone_name, None)
    if isinstance(attr, list):
        return attr
    return None


def _move_graveyard_card_to_hand(
    host_or_query: Any,
    card: Any,
    controller: str,
) -> bool:
    """Move a card from controller's graveyard to controller's hand."""
    state = _resolve_state(host_or_query)
    if state is None or card is None:
        return False
    ref = _card_ref(card)
    if not ref:
        return False
    _remove_from_all_zones(state, ref)
    player = _player_state(host_or_query, controller)
    if player is not None:
        hand = _player_zone_list(player, "hand")
        if hand is not None and ref not in hand:
            hand.append(ref)
    if hasattr(card, "zone"):
        card.zone = "hand"
    if hasattr(card, "controller"):
        card.controller = controller
    if hasattr(card, "tapped"):
        card.tapped = False
    if hasattr(card, "marked_damage"):
        card.marked_damage = 0
    return True


def _exile_spell_source(
    host_or_query: Any,
    source_ref: str,
    controller: str,
) -> bool:
    """Exile the resolving spell itself (CR 608.2n override)."""
    state = _resolve_state(host_or_query)
    if state is None or not source_ref:
        return False
    card = _card_by_ref(host_or_query, source_ref)
    owner = _card_owner(card) if card is not None else controller
    _remove_from_all_zones(state, source_ref)
    stack = getattr(state, "stack", None)
    if isinstance(stack, list):
        state.stack = [
            entry
            for entry in stack
            if str(getattr(entry, "ref", "") or getattr(entry, "source_ref", "") or "")
            != source_ref
        ]
    player = _player_state(host_or_query, owner or controller)
    if player is not None:
        exile = _player_zone_list(player, "exile")
        if exile is not None and source_ref not in exile:
            exile.append(source_ref)
    if card is not None and hasattr(card, "zone"):
        card.zone = "exile"
    return True


# ---------------------------------------------------------------------------
# Runtime execution
# ---------------------------------------------------------------------------


def execute_pull_from_the_deep(
    host_or_query: Any,
    intent: PullFromTheDeepIntent,
) -> dict[str, Any]:
    """Execute Pull from the Deep intent (CR 115.1a, 400.7, 404.1, 406.1, 608.2b, 608.2n)."""
    state = _resolve_state(host_or_query)
    if state is None:
        raise SemanticNodeError(f"{PULL_FROM_THE_DEEP_NAME}: missing GameState")

    controller = intent.controller
    source_ref = intent.source_ref
    instant_ref = intent.instant_ref.strip()
    sorcery_ref = intent.sorcery_ref.strip()

    if instant_ref and sorcery_ref and instant_ref == sorcery_ref:
        raise SemanticNodeError(
            f"{PULL_FROM_THE_DEEP_NAME}: cannot target the same card twice ({instant_ref!r})"
        )

    chosen_targets: list[tuple[str, str]] = []
    if instant_ref:
        chosen_targets.append(("instant", instant_ref))
    if sorcery_ref:
        chosen_targets.append(("sorcery", sorcery_ref))

    legal_targets: list[tuple[str, str, Any]] = []
    for required_type, ref in chosen_targets:
        card = _card_by_ref(host_or_query, ref)
        if card is None:
            continue
        if not _is_card_in_player_graveyard(host_or_query, card, controller):
            continue
        if required_type == "instant" and not is_instant_card(host_or_query, card):
            continue
        if required_type == "sorcery" and not is_sorcery_card(host_or_query, card):
            continue
        legal_targets.append((required_type, ref, card))

    # CR 608.2b: If at least one target was chosen and all of them became
    # illegal before resolution, the spell fizzles and is NOT exiled.
    if chosen_targets and not legal_targets:
        record: dict[str, Any] = {
            "controller": controller,
            "source_ref": source_ref,
            "returned_refs": (),
            "exiled_self": False,
            "fizzled": True,
        }
        pstate = _player_state(host_or_query, controller)
        if pstate is not None:
            _ensure_stats_list(pstate, PULL_FROM_THE_DEEP_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            controller,
            PULL_FROM_THE_DEEP_EVENT,
            f"{PULL_FROM_THE_DEEP_NAME} fizzled (all chosen targets illegal)",
            record,
        )
        return record

    returned_refs: list[str] = []
    for _required_type, ref, card in legal_targets:
        if _move_graveyard_card_to_hand(host_or_query, card, controller):
            returned_refs.append(ref)

    exiled_self = _exile_spell_source(host_or_query, source_ref, controller)

    record = {
        "controller": controller,
        "source_ref": source_ref,
        "returned_refs": tuple(returned_refs),
        "exiled_self": exiled_self,
        "fizzled": False,
    }
    pstate = _player_state(host_or_query, controller)
    if pstate is not None:
        _ensure_stats_list(pstate, PULL_FROM_THE_DEEP_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        controller,
        PULL_FROM_THE_DEEP_EVENT,
        f"{PULL_FROM_THE_DEEP_NAME} returned {len(returned_refs)} card(s) to hand and exiled itself",
        record,
    )
    return record


def execute_starfall(
    host_or_query: Any,
    intent: StarfallIntent,
) -> dict[str, Any]:
    """Execute Starfall intent (CR 115.1a, 120.3a, 120.3e, 300.2, 608.2b)."""
    state = _resolve_state(host_or_query)
    if state is None:
        raise SemanticNodeError(f"{STARFALL_NAME}: missing GameState")

    controller = intent.controller
    source_ref = intent.source_ref
    target_ref = intent.target_ref.strip()

    target_card = _card_by_ref(host_or_query, target_ref) if target_ref else None
    is_legal = (
        target_card is not None
        and not getattr(target_card, "phased_out", False)
        and _on_battlefield(target_card)
        and is_creature_card(host_or_query, target_card)
    )
    if not is_legal:
        record: dict[str, Any] = {
            "controller": controller,
            "source_ref": source_ref,
            "target_ref": target_ref,
            "target_controller": "",
            "is_enchantment": False,
            "creature_damage": 0,
            "controller_damage": 0,
            "fizzled": True,
        }
        pstate = _player_state(host_or_query, controller)
        if pstate is not None:
            _ensure_stats_list(pstate, STARFALL_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            controller,
            STARFALL_EVENT,
            f"{STARFALL_NAME} fizzled (target creature illegal or missing)",
            record,
        )
        return record

    target_controller = _card_controller(target_card)
    if hasattr(target_card, "marked_damage"):
        target_card.marked_damage = int(getattr(target_card, "marked_damage", 0) or 0) + STARFALL_DAMAGE_AMOUNT

    creature_is_enchantment = is_enchantment_card(host_or_query, target_card)
    controller_damage = 0
    if creature_is_enchantment:
        controller_damage = STARFALL_DAMAGE_AMOUNT
        target_player = _player_state(host_or_query, target_controller)
        if target_player is not None and hasattr(target_player, "life"):
            target_player.life = int(getattr(target_player, "life", 0)) - controller_damage

    record = {
        "controller": controller,
        "source_ref": source_ref,
        "target_ref": target_ref,
        "target_controller": target_controller,
        "is_enchantment": creature_is_enchantment,
        "creature_damage": STARFALL_DAMAGE_AMOUNT,
        "controller_damage": controller_damage,
        "fizzled": False,
    }
    pstate = _player_state(host_or_query, controller)
    if pstate is not None:
        _ensure_stats_list(pstate, STARFALL_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        controller,
        STARFALL_EVENT,
        (
            f"{STARFALL_NAME} dealt {STARFALL_DAMAGE_AMOUNT} damage to {target_ref}"
            + (
                f" and {controller_damage} damage to {target_controller}"
                if controller_damage
                else ""
            )
        ),
        record,
    )
    return record


def execute_spell_regrow_exile_and_enchantment_burn_intent(
    host_or_query: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch execution for Pull from the Deep or Starfall intents."""
    if isinstance(intent, PullFromTheDeepIntent):
        return execute_pull_from_the_deep(host_or_query, intent)
    if isinstance(intent, StarfallIntent):
        return execute_starfall(host_or_query, intent)
    raise SemanticNodeError(
        f"Unsupported spell_regrow_exile_and_enchantment_burn intent: {type(intent).__name__}"
    )


def bind_spell_regrow_exile_and_enchantment_burn_effect(
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> Any:
    """Bind a wire-spec effect mapping into a Pull from the Deep or Starfall intent."""
    op = str(effect.get("op") or "").strip()
    controller = str(
        effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
    if op == PULL_FROM_THE_DEEP_OP:
        return PullFromTheDeepIntent(
            controller=controller,
            source_ref=source_ref,
            instant_ref=str(effect.get("instant_ref") or "").strip(),
            sorcery_ref=str(effect.get("sorcery_ref") or "").strip(),
        )
    if op == STARFALL_OP:
        return StarfallIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=str(effect.get("target_ref") or "").strip(),
        )
    raise SemanticNodeError(
        f"Unsupported spell_regrow_exile_and_enchantment_burn op: {op!r}"
    )


__all__ = (
    "PULL_FROM_THE_DEEP_CAPABILITY",
    "PULL_FROM_THE_DEEP_EVENT",
    "PULL_FROM_THE_DEEP_HANDLER_ID",
    "PULL_FROM_THE_DEEP_NAME",
    "PULL_FROM_THE_DEEP_OP",
    "PULL_FROM_THE_DEEP_ORACLE_ID",
    "PULL_FROM_THE_DEEP_STATS_KEY",
    "PULL_FROM_THE_DEEP_TEMPLATE_ID",
    "SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_INTENT_TYPES",
    "SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_OPS",
    "STARFALL_CAPABILITY",
    "STARFALL_DAMAGE_AMOUNT",
    "STARFALL_EVENT",
    "STARFALL_HANDLER_ID",
    "STARFALL_NAME",
    "STARFALL_OP",
    "STARFALL_ORACLE_ID",
    "STARFALL_STATS_KEY",
    "STARFALL_TEMPLATE_ID",
    "PullFromTheDeepIntent",
    "StarfallIntent",
    "bind_spell_regrow_exile_and_enchantment_burn_effect",
    "execute_pull_from_the_deep",
    "execute_spell_regrow_exile_and_enchantment_burn_intent",
    "execute_starfall",
    "is_creature_card",
    "is_enchantment_card",
    "is_instant_card",
    "is_sorcery_card",
    "legal_pull_from_the_deep_targets",
    "legal_starfall_targets",
)
