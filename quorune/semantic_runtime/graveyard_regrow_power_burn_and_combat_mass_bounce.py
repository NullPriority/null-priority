"""Semantic runtime handlers for Morgue Burst (return target creature card from
your graveyard to your hand, then deal damage to any target equal to the power
of the card returned this way as it last existed in your graveyard) and Restore
the Peace (return each creature on the battlefield that dealt damage this turn
to its owner's hand).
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

MORGUE_BURST_NAME = "Morgue Burst"
MORGUE_BURST_ORACLE_ID = "ee3b72ac-35b6-45d0-bb50-5a5899b291b1"
MORGUE_BURST_TEMPLATE_ID = "morgue-burst-regrow-power-burn-v1"
MORGUE_BURST_OP = "morgue_burst_regrow_creature_deal_power_damage"
MORGUE_BURST_HANDLER_ID = "choice.graveyard_regrow_power_burn.morgue_burst.v1"
MORGUE_BURST_CAPABILITY = "spell.regrow_creature_deal_power_damage_any_target"
MORGUE_BURST_EVENT = "graveyard_regrow_power_burn.morgue_burst.resolved"
MORGUE_BURST_STATS_KEY = "morgue_burst_records"

RESTORE_THE_PEACE_NAME = "Restore the Peace"
RESTORE_THE_PEACE_ORACLE_ID = "aeca0661-8b71-4085-81e9-bb0884fc9831"
RESTORE_THE_PEACE_TEMPLATE_ID = "restore-the-peace-combat-mass-bounce-v1"
RESTORE_THE_PEACE_OP = "restore_the_peace_bounce_damage_dealers"
RESTORE_THE_PEACE_HANDLER_ID = "choice.combat_mass_bounce.restore_the_peace.v1"
RESTORE_THE_PEACE_CAPABILITY = (
    "spell.return_each_creature_that_dealt_damage_this_turn"
)
RESTORE_THE_PEACE_EVENT = "combat_mass_bounce.restore_the_peace.resolved"
RESTORE_THE_PEACE_STATS_KEY = "restore_the_peace_records"

GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_OPS: frozenset[str] = frozenset(
    {
        MORGUE_BURST_OP,
        RESTORE_THE_PEACE_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MorgueBurstIntent:
    """Intent for Morgue Burst: return target creature card from controller's
    graveyard to hand, then deal damage to any target equal to the power of
    the card as it last existed in the graveyard.
    """

    controller: str
    source_ref: str
    creature_ref: str = ""
    damage_target_ref: str = ""


@dataclass(frozen=True)
class RestoreThePeaceIntent:
    """Intent for Restore the Peace: return each creature on the battlefield
    that dealt damage this turn to its owner's hand.
    """

    controller: str
    source_ref: str


GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_INTENT_TYPES: tuple[
    type[Any], ...
] = (
    MorgueBurstIntent,
    RestoreThePeaceIntent,
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _subtypes, _supertypes = type_parts(tl)
    return frozenset(t.casefold() for t in types)


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff card has the Creature card type."""
    return "creature" in _card_types(host_or_query, card)


def is_planeswalker_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff card has the Planeswalker card type."""
    return "planeswalker" in _card_types(host_or_query, card)


def is_battle_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff card has the Battle card type."""
    return "battle" in _card_types(host_or_query, card)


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


def _parse_power_value(raw: Any) -> int:
    if raw is None or isinstance(raw, bool):
        return 0
    if isinstance(raw, (int, float)):
        return int(raw)
    text = str(raw).strip()
    if not text:
        return 0
    try:
        return int(text)
    except ValueError:
        return 0


def last_known_graveyard_power(host_or_query: Any, card: Any) -> int:
    """Return the creature card's power as it last existed in the graveyard.

    Per Morgue Burst ruling (2013-04-15) and CR 608.2h / CR 120.3, read the
    last-known power before moving the card to hand and clamp negative damage
    amounts to 0.
    """
    if card is None:
        return 0

    eff_fn = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            data = eff_fn(card)
            if isinstance(data, Mapping) and "power" in data and data["power"] is not None:
                return max(0, _parse_power_value(data["power"]))
        except Exception:
            pass

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("last_known_power", "power"):
            if key in ann and ann[key] is not None:
                return max(0, _parse_power_value(ann[key]))

    direct = getattr(card, "power", None)
    if direct is not None:
        return max(0, _parse_power_value(direct))

    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is None:
            continue
        oid = getattr(card, "oracle_id", None)
        if oid and hasattr(db, "by_oracle_id"):
            try:
                rec = db.by_oracle_id(oid)
                if rec is not None and getattr(rec, "power", None) is not None:
                    return max(0, _parse_power_value(rec.power))
            except Exception:
                pass
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(db, "lookup"):
            try:
                rec = db.lookup(name)
                if rec is not None and getattr(rec, "power", None) is not None:
                    return max(0, _parse_power_value(rec.power))
            except Exception:
                pass
    return 0


def legal_morgue_burst_creature_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of creature cards in controller's graveyard."""
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        ref = _card_ref(card)
        if not ref:
            continue
        if not _is_card_in_player_graveyard(host_or_query, card, controller):
            continue
        if not is_creature_card(host_or_query, card):
            continue
        refs.append(ref)
    return tuple(sorted(dict.fromkeys(refs)))


def legal_morgue_burst_damage_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted legal 'any target' tokens (player seats + targetable
    creatures, planeswalkers, and battles on the battlefield).
    """
    state = _resolve_state(host_or_query)
    if state is None:
        return ()

    tokens: list[str] = []
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        for seat in sorted(players.keys()):
            if seat:
                tokens.append(str(seat))

    for card in _iter_state_cards(host_or_query):
        ref = _card_ref(card)
        if not ref:
            continue
        if getattr(card, "phased_out", False):
            continue
        if not _on_battlefield(card):
            continue
        if not (
            is_creature_card(host_or_query, card)
            or is_planeswalker_card(host_or_query, card)
            or is_battle_card(host_or_query, card)
        ):
            continue
        if hasattr(host_or_query, "_combat_keywords"):
            if not _is_targetable_by(host_or_query, card, controller):
                continue
        tokens.append(ref)

    return tuple(dict.fromkeys(tokens))


def creature_dealt_damage_this_turn(
    host_or_query: Any,
    card: Any,
) -> bool:
    """Return True if the creature card dealt positive damage this turn."""
    if card is None:
        return False
    if bool(getattr(card, "dealt_damage_this_turn", False)):
        return True
    if _parse_power_value(getattr(card, "damage_dealt_this_turn", 0)) > 0:
        return True

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("dealt_damage_this_turn", False)):
            return True
        if _parse_power_value(ann.get("damage_dealt_this_turn", 0)) > 0:
            return True

    state = _resolve_state(host_or_query)
    if state is None:
        return False
    ref = _card_ref(card)
    oid = str(getattr(card, "object_id", "") or "")
    identities = {tok for tok in (ref, oid) if tok}
    if not identities:
        return False

    for attr in (
        "creatures_dealt_damage_this_turn",
        "damage_dealers_this_turn",
        "turn_damage_dealers",
        "damage_dealt_this_turn_refs",
    ):
        coll = getattr(state, attr, None)
        if isinstance(coll, (set, frozenset, list, tuple)):
            if any(str(item) in identities for item in coll):
                return True
        elif isinstance(coll, Mapping):
            if any(k in coll and coll[k] for k in identities):
                return True

    return False


def qualifying_restore_the_peace_creatures(
    host_or_query: Any,
) -> tuple[Any, ...]:
    """Return battlefield phased-in creatures that dealt damage this turn,
    ordered deterministically by ref.
    """
    matched: list[tuple[str, Any]] = []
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
        if not creature_dealt_damage_this_turn(host_or_query, card):
            continue
        matched.append((ref, card))
    matched.sort(key=lambda pair: pair[0])
    return tuple(card for _ref, card in matched)


def _move_card_to_player_hand(
    host_or_query: Any,
    card: Any,
    destination_owner: str,
) -> bool:
    """Move a card to destination_owner's hand and reset battlefield state."""
    state = _resolve_state(host_or_query)
    if state is None or card is None or not destination_owner:
        return False
    ref = _card_ref(card)
    if not ref:
        return False
    _remove_from_all_zones(state, ref)
    player = _player_state(host_or_query, destination_owner)
    if player is not None:
        hand = _player_zone_list(player, "hand")
        if hand is not None and ref not in hand:
            hand.append(ref)
    if hasattr(card, "zone"):
        card.zone = "hand"
    if hasattr(card, "controller"):
        card.controller = destination_owner
    if hasattr(card, "tapped"):
        card.tapped = False
    if hasattr(card, "marked_damage"):
        card.marked_damage = 0
    if hasattr(card, "dealt_damage_this_turn"):
        card.dealt_damage_this_turn = False
    if hasattr(card, "damage_dealt_this_turn"):
        card.damage_dealt_this_turn = 0
    return True


def _apply_damage_to_any_target(
    host_or_query: Any,
    target_ref: str,
    amount: int,
) -> tuple[bool, int, str]:
    """Apply `amount` damage to a legal player or permanent target.

    Returns `(target_was_legal, damage_dealt, target_kind)`.
    """
    if not target_ref:
        return (False, 0, "")

    player = _player_state(host_or_query, target_ref)
    if player is not None:
        if amount > 0 and hasattr(player, "life"):
            player.life = int(getattr(player, "life", 0)) - amount
        return (True, amount, "player")

    target_card = _card_by_ref(host_or_query, target_ref)
    if target_card is None:
        return (False, 0, "")
    if getattr(target_card, "phased_out", False) or not _on_battlefield(target_card):
        return (False, 0, "")

    if is_creature_card(host_or_query, target_card):
        if amount > 0 and hasattr(target_card, "marked_damage"):
            target_card.marked_damage = (
                int(getattr(target_card, "marked_damage", 0) or 0) + amount
            )
        return (True, amount, "creature")

    if is_planeswalker_card(host_or_query, target_card):
        if amount > 0 and hasattr(target_card, "loyalty"):
            target_card.loyalty = max(
                0, int(getattr(target_card, "loyalty", 0) or 0) - amount
            )
        return (True, amount, "planeswalker")

    if is_battle_card(host_or_query, target_card):
        if amount > 0 and hasattr(target_card, "defense"):
            target_card.defense = max(
                0, int(getattr(target_card, "defense", 0) or 0) - amount
            )
        return (True, amount, "battle")

    return (False, 0, "")


# ---------------------------------------------------------------------------
# Runtime execution
# ---------------------------------------------------------------------------


def execute_morgue_burst(
    host_or_query: Any,
    intent: MorgueBurstIntent,
) -> dict[str, Any]:
    """Execute Morgue Burst intent (CR 115.1a, 120.3a, 120.3e, 404.1, 608.2b, 608.2h).

    Enforces both Scryfall rulings (2013-04-15):
    - Uses the creature card's power as it last existed in the graveyard.
    - If the creature card is an illegal target on resolution, it is not
      returned to hand and NO damage is dealt to the second target.
    """
    state = _resolve_state(host_or_query)
    if state is None:
        raise SemanticNodeError(f"{MORGUE_BURST_NAME}: missing GameState")

    controller = intent.controller
    source_ref = intent.source_ref
    creature_ref = intent.creature_ref.strip()
    damage_target_ref = intent.damage_target_ref.strip()

    creature_card = _card_by_ref(host_or_query, creature_ref) if creature_ref else None
    creature_legal = (
        creature_card is not None
        and _is_card_in_player_graveyard(host_or_query, creature_card, controller)
        and is_creature_card(host_or_query, creature_card)
    )

    if not creature_legal:
        record: dict[str, Any] = {
            "controller": controller,
            "source_ref": source_ref,
            "creature_ref": creature_ref,
            "damage_target_ref": damage_target_ref,
            "damage_target_kind": "",
            "returned": False,
            "last_known_power": 0,
            "damage_dealt": 0,
            "damage_target_illegal": False,
            "fizzled": True,
        }
        pstate = _player_state(host_or_query, controller)
        if pstate is not None:
            _ensure_stats_list(pstate, MORGUE_BURST_STATS_KEY).append(record)
        _log_event(
            host_or_query,
            controller,
            MORGUE_BURST_EVENT,
            f"{MORGUE_BURST_NAME}: creature target illegal on resolution; no card returned and no damage dealt",
            record,
        )
        return record

    # Snapshot last-known power in graveyard BEFORE moving to hand (CR 608.2h).
    power_snapshot = last_known_graveyard_power(host_or_query, creature_card)
    returned = _move_card_to_player_hand(host_or_query, creature_card, controller)

    damage_dealt = 0
    damage_target_kind = ""
    damage_target_illegal = False
    if returned:
        target_legal, dealt, kind = _apply_damage_to_any_target(
            host_or_query, damage_target_ref, power_snapshot
        )
        damage_target_kind = kind
        if target_legal:
            damage_dealt = dealt
        else:
            damage_target_illegal = bool(damage_target_ref)

    record = {
        "controller": controller,
        "source_ref": source_ref,
        "creature_ref": creature_ref,
        "damage_target_ref": damage_target_ref,
        "damage_target_kind": damage_target_kind,
        "returned": returned,
        "last_known_power": power_snapshot,
        "damage_dealt": damage_dealt,
        "damage_target_illegal": damage_target_illegal,
        "fizzled": False,
    }
    pstate = _player_state(host_or_query, controller)
    if pstate is not None:
        _ensure_stats_list(pstate, MORGUE_BURST_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        controller,
        MORGUE_BURST_EVENT,
        (
            f"{MORGUE_BURST_NAME} returned {creature_ref} to {controller}'s hand "
            f"and dealt {damage_dealt} damage to {damage_target_ref or 'no legal target'}"
        ),
        record,
    )
    return record


def execute_restore_the_peace(
    host_or_query: Any,
    intent: RestoreThePeaceIntent,
) -> dict[str, Any]:
    """Execute Restore the Peace intent (CR 400.7, 510.2, 701.1).

    Enforces both Scryfall rulings (2013-04-15):
    - Only creatures currently on the battlefield are returned to their owners'
      hands; creatures that dealt damage and then died/left the battlefield are
      left alone.
    - Damage already dealt this turn is not modified or prevented.
    """
    state = _resolve_state(host_or_query)
    if state is None:
        raise SemanticNodeError(f"{RESTORE_THE_PEACE_NAME}: missing GameState")

    controller = intent.controller
    source_ref = intent.source_ref

    qualifying = qualifying_restore_the_peace_creatures(host_or_query)
    returned_refs: list[str] = []
    returned_by_owner: dict[str, list[str]] = {}
    for card in qualifying:
        ref = _card_ref(card)
        owner = _card_owner(card)
        if _move_card_to_player_hand(host_or_query, card, owner):
            returned_refs.append(ref)
            returned_by_owner.setdefault(owner, []).append(ref)

    record: dict[str, Any] = {
        "controller": controller,
        "source_ref": source_ref,
        "returned_refs": tuple(returned_refs),
        "returned_by_owner": {
            seat: tuple(refs) for seat, refs in sorted(returned_by_owner.items())
        },
        "returned_count": len(returned_refs),
    }
    pstate = _player_state(host_or_query, controller)
    if pstate is not None:
        _ensure_stats_list(pstate, RESTORE_THE_PEACE_STATS_KEY).append(record)
    _log_event(
        host_or_query,
        controller,
        RESTORE_THE_PEACE_EVENT,
        f"{RESTORE_THE_PEACE_NAME} returned {len(returned_refs)} creature(s) that dealt damage this turn",
        record,
    )
    return record


def execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent(
    host_or_query: Any,
    intent: Any,
) -> dict[str, Any]:
    """Dispatch execution for Morgue Burst or Restore the Peace intents."""
    if isinstance(intent, MorgueBurstIntent):
        return execute_morgue_burst(host_or_query, intent)
    if isinstance(intent, RestoreThePeaceIntent):
        return execute_restore_the_peace(host_or_query, intent)
    raise SemanticNodeError(
        "Unsupported graveyard_regrow_power_burn_and_combat_mass_bounce intent: "
        f"{type(intent).__name__}"
    )


def bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect(
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
) -> Any:
    """Bind a wire-spec effect mapping into a Morgue Burst or Restore the Peace intent."""
    op = str(effect.get("op") or "").strip()
    controller = str(
        effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
    if op == MORGUE_BURST_OP:
        return MorgueBurstIntent(
            controller=controller,
            source_ref=source_ref,
            creature_ref=str(effect.get("creature_ref") or "").strip(),
            damage_target_ref=str(effect.get("damage_target_ref") or "").strip(),
        )
    if op == RESTORE_THE_PEACE_OP:
        return RestoreThePeaceIntent(
            controller=controller,
            source_ref=source_ref,
        )
    raise SemanticNodeError(
        f"Unsupported graveyard_regrow_power_burn_and_combat_mass_bounce op: {op!r}"
    )


__all__ = (
    "GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_INTENT_TYPES",
    "GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_OPS",
    "MORGUE_BURST_CAPABILITY",
    "MORGUE_BURST_EVENT",
    "MORGUE_BURST_HANDLER_ID",
    "MORGUE_BURST_NAME",
    "MORGUE_BURST_OP",
    "MORGUE_BURST_ORACLE_ID",
    "MORGUE_BURST_STATS_KEY",
    "MORGUE_BURST_TEMPLATE_ID",
    "RESTORE_THE_PEACE_CAPABILITY",
    "RESTORE_THE_PEACE_EVENT",
    "RESTORE_THE_PEACE_HANDLER_ID",
    "RESTORE_THE_PEACE_NAME",
    "RESTORE_THE_PEACE_OP",
    "RESTORE_THE_PEACE_ORACLE_ID",
    "RESTORE_THE_PEACE_STATS_KEY",
    "RESTORE_THE_PEACE_TEMPLATE_ID",
    "MorgueBurstIntent",
    "RestoreThePeaceIntent",
    "bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect",
    "creature_dealt_damage_this_turn",
    "execute_graveyard_regrow_power_burn_and_combat_mass_bounce_intent",
    "execute_morgue_burst",
    "execute_restore_the_peace",
    "is_battle_card",
    "is_creature_card",
    "is_planeswalker_card",
    "last_known_graveyard_power",
    "legal_morgue_burst_creature_targets",
    "legal_morgue_burst_damage_targets",
    "qualifying_restore_the_peace_creatures",
)
