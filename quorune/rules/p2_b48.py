"""Shared-mechanic helpers for the ``p2-b48`` batch.

Cards covered:
- Wreck and Rebuild (modal artifact/enchantment destruction or mill 5 + optional tapped land return, Flashback {3}{R}{G})
- Xyris, the Writhing Storm (Flying, opponent extra-draw 1/1 green Snake trigger, combat-damage mutual draw with ruling edge cases)
- Yuffie, Materia Hunter (Ninjutsu {1}{R}, ETB noncreature artifact theft while controlled + optional Equipment attach)
- Yuna, Grand Summoner (Grand Summon mana ability granting +2/+2 counters to next creature cast, counter-transfer death trigger)
- Zimone's Hypothesis (non-targeting optional +1/+1 counter, odd/even choice on resolution, bounce matching creatures)
- Court Hussar (Vigilance, ETB look 3 pick 1 rest bottom any order, ETB sacrifice unless {W} was spent to cast it)
- Prison Term (Enchant creature, attack/block/all-activated-ability lock, opponent creature ETB optional Aura move)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b48"

FAMILY_CARDS = (
    "Wreck and Rebuild",
    "Xyris, the Writhing Storm",
    "Yuffie, Materia Hunter",
    "Yuna, Grand Summoner",
    "Zimone's Hypothesis",
    "Court Hussar",
    "Prison Term",
)

VALID_MANA_COLORS = ("W", "U", "B", "R", "G")


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _require_non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _card_types(obj: Mapping[str, Any]) -> set[str]:
    raw_types = obj.get("types")
    if isinstance(raw_types, (list, tuple, set, frozenset)):
        return {str(t).strip().casefold() for t in raw_types if str(t).strip()}
    type_line = str(obj.get("type_line", ""))
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return {tok.strip().casefold() for tok in left.split() if tok.strip()}


def _has_keyword(obj: Mapping[str, Any], keyword: str) -> bool:
    needle = keyword.strip().casefold()
    raw = obj.get("keywords", ())
    if isinstance(raw, (list, tuple, set, frozenset)):
        return any(str(k).strip().casefold() == needle for k in raw)
    return False


# ---------------------------------------------------------------------------
# 1. Wreck and Rebuild ({1}{R}{G} Sorcery)
# ---------------------------------------------------------------------------

WRECK_AND_REBUILD_MANA_COST = "{1}{R}{G}"
WRECK_AND_REBUILD_MANA_VALUE = 3
WRECK_AND_REBUILD_FLASHBACK_COST = "{3}{R}{G}"
WRECK_AND_REBUILD_MODES = ("destroy_artifact_or_enchantment", "mill_five_return_land")


def can_cast_wreck_and_rebuild_flashback(
    *,
    zone: str,
    is_active_player: bool,
    is_main_phase: bool,
    stack_empty: bool,
    has_sorcery_flash: bool = False,
) -> bool:
    """Check whether Wreck and Rebuild may be cast with Flashback (CR 702.34a).

    Flashback follows normal timing rules (sorcery timing unless granted flash)
    and works regardless of how the card entered the graveyard.
    """
    if str(zone).strip().casefold() != "graveyard":
        return False
    if has_sorcery_flash:
        return True
    return bool(is_active_player and is_main_phase and stack_empty)


def wreck_and_rebuild_total_cost(
    *,
    use_flashback: bool,
    cost_increases: int = 0,
    cost_reductions: int = 0,
) -> dict[str, Any]:
    """Compute base cost and generic adjustment for Wreck and Rebuild.

    Per ruling (2023-10-13): start with mana cost or alternative (flashback)
    cost, add increases, subtract reductions. Mana value stays 3.
    """
    if cost_increases < 0 or cost_reductions < 0:
        raise ValueError("cost_increases and cost_reductions must be non-negative")
    base_cost = WRECK_AND_REBUILD_FLASHBACK_COST if use_flashback else WRECK_AND_REBUILD_MANA_COST
    base_generic = 3 if use_flashback else 1
    generic = max(0, base_generic + cost_increases - cost_reductions)
    return {
        "base_cost": base_cost,
        "use_flashback": bool(use_flashback),
        "generic_cost": generic,
        "colored_cost": "{R}{G}",
        "total_cost": f"{{{generic}}}{{R}}{{G}}" if generic else "{R}{G}",
        "mana_value": WRECK_AND_REBUILD_MANA_VALUE,
    }


def wreck_and_rebuild_leave_stack_zone(
    *,
    use_flashback: bool,
    leave_reason: str = "resolved",
) -> str:
    """Return destination zone when Wreck and Rebuild leaves the stack.

    Per ruling (2023-10-13): a spell cast via flashback is always exiled when
    it leaves the stack (resolved, countered, fizzled, etc.).
    """
    _require_non_empty_str(leave_reason, "leave_reason")
    return "exile" if use_flashback else "graveyard"


def is_valid_wreck_and_rebuild_target(obj: Mapping[str, Any] | None) -> bool:
    """Return True if ``obj`` is a legal target artifact or enchantment."""
    if not isinstance(obj, Mapping):
        return False
    if str(obj.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return False
    if obj.get("shroud") or obj.get("hexproof") or obj.get("protected"):
        return False
    types = _card_types(obj)
    return "artifact" in types or "enchantment" in types


def resolve_wreck_and_rebuild(
    *,
    source_ref: str,
    caster_seat: str,
    mode: str,
    use_flashback: bool = False,
    target_permanent: Mapping[str, Any] | None = None,
    library: Sequence[Mapping[str, Any]] = (),
    graveyard: Sequence[Mapping[str, Any]] = (),
    chosen_land_ref: str | None = None,
) -> dict[str, Any]:
    """Resolve Wreck and Rebuild for the chosen mode."""
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(caster_seat, "caster_seat")
    if mode not in WRECK_AND_REBUILD_MODES:
        raise ValueError(f"Unsupported mode {mode!r}; expected one of {WRECK_AND_REBUILD_MODES}")

    result: dict[str, Any] = {
        "source_ref": source_ref,
        "caster_seat": caster_seat,
        "mode": mode,
        "use_flashback": bool(use_flashback),
        "destination_zone": wreck_and_rebuild_leave_stack_zone(use_flashback=use_flashback),
    }

    if mode == "destroy_artifact_or_enchantment":
        if not is_valid_wreck_and_rebuild_target(target_permanent):
            result["fizzled"] = True
            result["destroyed_ref"] = None
            return result
        assert target_permanent is not None
        indestructible = bool(target_permanent.get("indestructible")) or _has_keyword(
            target_permanent, "indestructible"
        )
        result["fizzled"] = False
        result["target_ref"] = target_permanent.get("ref")
        result["destroyed_ref"] = None if indestructible else target_permanent.get("ref")
        result["prevented_by_indestructible"] = indestructible
        return result

    # mode == "mill_five_return_land"
    mill_count = min(5, len(library))
    milled = [dict(card) for card in library[:mill_count]]
    remaining_library = [dict(card) for card in library[mill_count:]]
    updated_graveyard = [dict(card) for card in graveyard] + milled

    returned_land: dict[str, Any] | None = None
    if chosen_land_ref is not None:
        match_idx = None
        for idx, card in enumerate(updated_graveyard):
            if card.get("ref") == chosen_land_ref:
                match_idx = idx
                break
        if match_idx is None:
            raise ValueError(f"chosen_land_ref {chosen_land_ref!r} is not in graveyard after milling")
        candidate = updated_graveyard[match_idx]
        if "land" not in _card_types(candidate):
            raise ValueError(f"chosen_land_ref {chosen_land_ref!r} is not a land card")
        returned_land = updated_graveyard.pop(match_idx)
        returned_land["zone"] = "battlefield"
        returned_land["tapped"] = True
        returned_land["controller"] = caster_seat

    result.update(
        {
            "fizzled": False,
            "milled_refs": [c.get("ref") for c in milled],
            "remaining_library": remaining_library,
            "graveyard": updated_graveyard,
            "returned_land": returned_land,
        }
    )
    return result


# ---------------------------------------------------------------------------
# 2. Xyris, the Writhing Storm ({2}{G}{U}{R} Legendary Creature — Snake Leviathan)
# ---------------------------------------------------------------------------

XYRIS_SNAKE_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Snake",
    "characteristics": {
        "type_line": "Token Creature — Snake",
        "power": "1",
        "toughness": "1",
        "colors": ["G"],
        "keywords": [],
    },
}


def should_xyris_trigger_on_draw(
    *,
    xyris_controller: str,
    drawing_player: str,
    is_actual_draw: bool,
    is_drawing_players_draw_step: bool,
    draws_already_in_this_draw_step: int,
) -> bool:
    """Return True if Xyris triggers for a single card draw event.

    Per ruling (2020-04-17): putting a card into hand without "draw" does not
    trigger Xyris. Only the opponent's first draw in each of their own draw
    steps is exempt.
    """
    _require_non_empty_str(xyris_controller, "xyris_controller")
    _require_non_empty_str(drawing_player, "drawing_player")
    if draws_already_in_this_draw_step < 0:
        raise ValueError("draws_already_in_this_draw_step must be non-negative")
    if not is_actual_draw:
        return False
    if drawing_player == xyris_controller:
        return False
    if is_drawing_players_draw_step and draws_already_in_this_draw_step == 0:
        return False
    return True


def resolve_xyris_combat_damage_trigger(
    *,
    source_ref: str,
    xyris_controller: str,
    damaged_player: str,
    damage: int,
    controller_library_size: int,
    damaged_player_library_size: int,
    damaged_player_life_after_damage: int,
    other_players_remaining: int = 0,
    xyris_still_on_battlefield: bool = True,
    is_damaged_players_draw_step: bool = False,
    damaged_player_draws_in_draw_step: int = 0,
) -> dict[str, Any]:
    """Resolve Xyris's combat damage to player trigger with all 2020-04-17 rulings.

    - If combat damage reduces the damaged player to 0 or less life, that player
      loses before Xyris's ability resolves; if no other players remain, Xyris's
      controller wins immediately without drawing cards.
    - If both players attempt to draw more cards than are in their libraries,
      both lose simultaneously (game is a draw if no other players remain).
    - While Xyris remains on the battlefield, each card drawn by the opponent
      creates a 1/1 green Snake token (unless it is the opponent's first draw
      in their own draw step).
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(xyris_controller, "xyris_controller")
    _require_non_empty_str(damaged_player, "damaged_player")
    if damaged_player == xyris_controller:
        raise ValueError("damaged_player must be another player")
    if damage < 0:
        raise ValueError("damage must be non-negative")
    if controller_library_size < 0 or damaged_player_library_size < 0:
        raise ValueError("library sizes must be non-negative")
    if other_players_remaining < 0:
        raise ValueError("other_players_remaining must be non-negative")

    if damage == 0:
        return {
            "source_ref": source_ref,
            "triggered": False,
            "controller_draws": 0,
            "opponent_draws": 0,
            "snake_tokens_created": 0,
            "losing_players": [],
            "game_result": "ongoing",
        }

    # SBA check: lethal combat damage before draw trigger resolves.
    if damaged_player_life_after_damage <= 0:
        game_result = "controller_wins" if other_players_remaining == 0 else "ongoing"
        return {
            "source_ref": source_ref,
            "triggered": True,
            "resolved": False,
            "reason": "damaged_player_lost_before_draw",
            "controller_draws": 0,
            "opponent_draws": 0,
            "snake_tokens_created": 0,
            "losing_players": [damaged_player],
            "game_result": game_result,
        }

    controller_decked = damage > controller_library_size
    opponent_decked = damage > damaged_player_library_size
    losing_players: list[str] = []
    if controller_decked:
        losing_players.append(xyris_controller)
    if opponent_decked:
        losing_players.append(damaged_player)

    controller_draws = min(damage, controller_library_size)
    opponent_draws = min(damage, damaged_player_library_size)

    snake_tokens = 0
    if xyris_still_on_battlefield:
        seen_in_draw_step = damaged_player_draws_in_draw_step
        for _ in range(opponent_draws):
            if should_xyris_trigger_on_draw(
                xyris_controller=xyris_controller,
                drawing_player=damaged_player,
                is_actual_draw=True,
                is_drawing_players_draw_step=is_damaged_players_draw_step,
                draws_already_in_this_draw_step=seen_in_draw_step,
            ):
                snake_tokens += 1
            if is_damaged_players_draw_step:
                seen_in_draw_step += 1

    if controller_decked and opponent_decked:
        game_result = "draw" if other_players_remaining == 0 else "ongoing"
    elif opponent_decked:
        game_result = "controller_wins" if other_players_remaining == 0 else "ongoing"
    elif controller_decked:
        game_result = "controller_loses"
    else:
        game_result = "ongoing"

    return {
        "source_ref": source_ref,
        "triggered": True,
        "resolved": True,
        "controller_draws": controller_draws,
        "opponent_draws": opponent_draws,
        "snake_tokens_created": snake_tokens,
        "token": dict(XYRIS_SNAKE_TOKEN_DEFINITION),
        "losing_players": losing_players,
        "game_result": game_result,
    }


# ---------------------------------------------------------------------------
# 3. Yuffie, Materia Hunter ({2}{R} Legendary Creature — Human Ninja)
# ---------------------------------------------------------------------------

YUFFIE_NINJUTSU_COST = "{1}{R}"
VALID_NINJUTSU_STEPS = frozenset(
    {
        "declare_blockers",
        "first_strike_combat_damage",
        "combat_damage",
        "end_of_combat",
    }
)


def can_activate_yuffie_ninjutsu(
    *,
    zone: str,
    combat_step: str,
    attacker_is_unblocked: bool,
    attacker_controller: str,
    activating_player: str,
) -> bool:
    """Return True if Yuffie's Ninjutsu {1}{R} may be activated."""
    if str(zone).strip().casefold() != "hand":
        return False
    if str(combat_step).strip().casefold() not in VALID_NINJUTSU_STEPS:
        return False
    if not attacker_is_unblocked:
        return False
    return attacker_controller == activating_player


def resolve_yuffie_ninjutsu(
    *,
    yuffie_ref: str,
    activating_player: str,
    still_in_hand: bool,
    returned_attacker_ref: str,
    attacking_target_ref: str,
    combat_step: str,
) -> dict[str, Any]:
    """Resolve Yuffie's Ninjutsu activation.

    Per rulings (2025-06-06):
    - If Yuffie leaves hand before resolution, it does not enter at all.
    - Yuffie enters tapped and attacking the same player/planeswalker/battle
      the returned creature was attacking, and was not declared as an attacker.
    - If activated in the first-strike combat damage step, Yuffie deals combat
      damage during the regular combat damage step.
    """
    _require_non_empty_str(yuffie_ref, "yuffie_ref")
    _require_non_empty_str(activating_player, "activating_player")
    _require_non_empty_str(returned_attacker_ref, "returned_attacker_ref")
    _require_non_empty_str(attacking_target_ref, "attacking_target_ref")
    step = str(combat_step).strip().casefold()

    if not still_in_hand:
        return {
            "yuffie_ref": yuffie_ref,
            "entered": False,
            "reason": "left_hand_before_resolution",
            "returned_attacker_ref": returned_attacker_ref,
        }

    deals_regular_combat_damage = step in {"declare_blockers", "first_strike_combat_damage"}
    return {
        "yuffie_ref": yuffie_ref,
        "entered": True,
        "controller": activating_player,
        "returned_attacker_ref": returned_attacker_ref,
        "attacking_target_ref": attacking_target_ref,
        "tapped": True,
        "attacking": True,
        "declared_as_attacker": False,
        "deals_regular_combat_damage": deals_regular_combat_damage,
    }


def is_valid_yuffie_artifact_target(obj: Mapping[str, Any] | None) -> bool:
    """Return True if ``obj`` is a legal target noncreature artifact."""
    if not isinstance(obj, Mapping):
        return False
    if str(obj.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return False
    if obj.get("shroud") or obj.get("hexproof") or obj.get("protected"):
        return False
    types = _card_types(obj)
    return "artifact" in types and "creature" not in types


def can_attach_equipment_to_yuffie(
    equipment: Mapping[str, Any],
    *,
    yuffie_controller: str,
    yuffie_protected_from: Iterable[str] = (),
) -> bool:
    """Return True if ``equipment`` can legally be attached to Yuffie."""
    if str(equipment.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return False
    if equipment.get("controller") != yuffie_controller:
        return False
    subtypes = {str(s).strip().casefold() for s in equipment.get("subtypes", ())}
    type_line = str(equipment.get("type_line", "")).casefold()
    if "equipment" not in subtypes and "equipment" not in type_line:
        return False
    if "creature" in _card_types(equipment) and not equipment.get("has_reconfigure"):
        return False
    protected = {str(p).strip().casefold() for p in yuffie_protected_from}
    eq_colors = {str(c).strip().casefold() for c in equipment.get("colors", ())}
    if "artifacts" in protected or "equipment" in protected or bool(protected & eq_colors):
        return False
    return True


def resolve_yuffie_etb(
    *,
    yuffie_ref: str,
    yuffie_controller: str,
    yuffie_on_battlefield: bool,
    yuffie_current_controller: str | None,
    target_artifact: Mapping[str, Any] | None,
    chosen_equipment: Mapping[str, Any] | None = None,
    yuffie_protected_from: Iterable[str] = (),
) -> dict[str, Any]:
    """Resolve Yuffie's ETB trigger.

    Per rulings (2025-06-06):
    - If target noncreature artifact is illegal on resolution, the entire
      ability fizzles and no Equipment is attached.
    - If you lost control of Yuffie or it left the battlefield before
      resolution, you do not gain control of the artifact.
    """
    _require_non_empty_str(yuffie_ref, "yuffie_ref")
    _require_non_empty_str(yuffie_controller, "yuffie_controller")

    if not is_valid_yuffie_artifact_target(target_artifact):
        return {
            "yuffie_ref": yuffie_ref,
            "fizzled": True,
            "gained_control_ref": None,
            "attached_equipment_ref": None,
        }
    assert target_artifact is not None

    still_controls_yuffie = (
        yuffie_on_battlefield and yuffie_current_controller == yuffie_controller
    )
    gained_control_ref = target_artifact.get("ref") if still_controls_yuffie else None

    effective_equipment = chosen_equipment
    if (
        effective_equipment is not None
        and gained_control_ref is not None
        and effective_equipment.get("ref") == gained_control_ref
    ):
        effective_equipment = dict(effective_equipment)
        effective_equipment["controller"] = yuffie_controller

    attached_equipment_ref: str | None = None
    if (
        yuffie_on_battlefield
        and effective_equipment is not None
        and can_attach_equipment_to_yuffie(
            effective_equipment,
            yuffie_controller=yuffie_controller,
            yuffie_protected_from=yuffie_protected_from,
        )
    ):
        attached_equipment_ref = str(effective_equipment.get("ref"))

    return {
        "yuffie_ref": yuffie_ref,
        "fizzled": False,
        "gained_control_ref": gained_control_ref,
        "control_duration_source_ref": yuffie_ref if gained_control_ref is not None else None,
        "attached_equipment_ref": attached_equipment_ref,
    }


def yuffie_control_effect_active(
    *,
    original_controller: str,
    yuffie_on_battlefield: bool,
    yuffie_current_controller: str | None,
) -> bool:
    """Return True while Yuffie's artifact-control duration remains active."""
    return bool(yuffie_on_battlefield and yuffie_current_controller == original_controller)


# ---------------------------------------------------------------------------
# 4. Yuna, Grand Summoner ({1}{G}{W}{U} Legendary Creature — Human Cleric)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class YunaPendingCreatureBuff:
    """Pending Grand Summon delayed counter bonus for next creature cast."""

    controller: str
    bonus_counters: int = 2

    def __post_init__(self) -> None:
        _require_non_empty_str(self.controller, "controller")
        if self.bonus_counters < 0:
            raise ValueError("bonus_counters must be non-negative")


def activate_yuna_grand_summon(
    *,
    controller: str,
    chosen_color: str,
    is_tapped: bool,
    has_summoning_sickness: bool,
    has_haste: bool = False,
    existing_pending_bonus: int = 0,
) -> dict[str, Any]:
    """Activate Yuna's Grand Summon mana ability."""
    _require_non_empty_str(controller, "controller")
    color = str(chosen_color).strip().upper()
    if color not in VALID_MANA_COLORS:
        raise ValueError(f"chosen_color must be one of {VALID_MANA_COLORS}")
    if is_tapped:
        raise ValueError("Yuna is already tapped")
    if has_summoning_sickness and not has_haste:
        raise ValueError("Yuna has summoning sickness")
    if existing_pending_bonus < 0:
        raise ValueError("existing_pending_bonus must be non-negative")

    return {
        "controller": controller,
        "mana_added": {color: 1},
        "tapped": True,
        "pending_creature_counters": existing_pending_bonus + 2,
    }


def consume_yuna_creature_cast_bonus(
    *,
    spell_types: Iterable[str],
    pending_creature_counters: int,
) -> tuple[int, int]:
    """Consume Yuna's pending bonus when casting a spell.

    Returns ``(counters_added_to_creature, remaining_pending_counters)``.
    Noncreature spells do not consume the delayed bonus.
    """
    if pending_creature_counters < 0:
        raise ValueError("pending_creature_counters must be non-negative")
    normalized = {str(t).strip().casefold() for t in spell_types}
    if "creature" in normalized and pending_creature_counters > 0:
        return (pending_creature_counters, 0)
    return (0, pending_creature_counters)


def resolve_yuna_death_trigger(
    *,
    yuna_ref: str,
    yuna_controller: str,
    dying_permanent: Mapping[str, Any],
    target_creature: Mapping[str, Any] | None,
    put_counters: bool = True,
) -> dict[str, Any]:
    """Resolve Yuna's counter-transfer death trigger.

    Per ruling (2025-06-06): counts ALL counters that were on the permanent,
    not just +1/+1 counters.
    """
    _require_non_empty_str(yuna_ref, "yuna_ref")
    _require_non_empty_str(yuna_controller, "yuna_controller")

    if dying_permanent.get("ref") == yuna_ref:
        return {"triggered": False, "reason": "self_not_another_permanent", "counters_added": 0}
    if dying_permanent.get("controller") != yuna_controller:
        return {"triggered": False, "reason": "not_controlled_by_yuna_controller", "counters_added": 0}
    if str(dying_permanent.get("from_zone", "")).strip().casefold() != "battlefield":
        return {"triggered": False, "reason": "not_from_battlefield", "counters_added": 0}
    if str(dying_permanent.get("to_zone", "")).strip().casefold() != "graveyard":
        return {"triggered": False, "reason": "not_to_graveyard", "counters_added": 0}

    counters_map = dying_permanent.get("counters", {})
    if not isinstance(counters_map, Mapping):
        raise ValueError("dying_permanent['counters'] must be a mapping")
    total_counters = sum(max(0, int(v)) for v in counters_map.values())
    if total_counters <= 0:
        return {"triggered": False, "reason": "no_counters", "counters_added": 0}

    if not put_counters:
        return {
            "triggered": True,
            "declined": True,
            "counters_added": 0,
            "target_ref": target_creature.get("ref") if isinstance(target_creature, Mapping) else None,
        }

    if (
        not isinstance(target_creature, Mapping)
        or str(target_creature.get("zone", "battlefield")).strip().casefold() != "battlefield"
        or "creature" not in _card_types(target_creature)
        or target_creature.get("shroud")
        or target_creature.get("hexproof")
        or target_creature.get("protected")
    ):
        return {
            "triggered": True,
            "fizzled": True,
            "counters_added": 0,
            "target_ref": None,
        }

    return {
        "triggered": True,
        "fizzled": False,
        "declined": False,
        "target_ref": target_creature.get("ref"),
        "counters_added": total_counters,
        "counter_type": "+1/+1",
    }


# ---------------------------------------------------------------------------
# 5. Zimone's Hypothesis ({3}{U}{U} Instant)
# ---------------------------------------------------------------------------


def power_matches_parity(power: int, parity: str) -> bool:
    """Return True if ``power`` matches ``'odd'`` or ``'even'`` (0 is even)."""
    choice = str(parity).strip().casefold()
    if choice == "even":
        return power % 2 == 0
    if choice == "odd":
        return power % 2 != 0
    raise ValueError(f"parity must be 'odd' or 'even', got {parity!r}")


def resolve_zimones_hypothesis(
    *,
    source_ref: str,
    creatures: Sequence[Mapping[str, Any]],
    chosen_parity: str,
    counter_creature_ref: str | None = None,
) -> dict[str, Any]:
    """Resolve Zimone's Hypothesis.

    Does not target: even creatures with hexproof/shroud can receive the
    optional +1/+1 counter. The counter is applied BEFORE checking power
    parity for returning creatures to their owners' hands. Per ruling
    (2024-09-20), no player receives priority between choosing parity and
    bouncing matching creatures.
    """
    _require_non_empty_str(source_ref, "source_ref")
    parity = str(chosen_parity).strip().casefold()
    if parity not in ("odd", "even"):
        raise ValueError(f"chosen_parity must be 'odd' or 'even', got {chosen_parity!r}")

    counter_applied_to: str | None = None
    bounced: list[dict[str, Any]] = []
    remaining: list[dict[str, Any]] = []

    for creature in creatures:
        ref = creature.get("ref")
        power = int(creature.get("power", 0))
        if counter_creature_ref is not None and ref == counter_creature_ref:
            power += 1
            counter_applied_to = str(ref)
        entry = dict(creature)
        entry["effective_power"] = power
        if power_matches_parity(power, parity):
            entry["zone"] = "hand"
            entry["destination_owner"] = creature.get("owner", creature.get("controller"))
            bounced.append(entry)
        else:
            remaining.append(entry)

    return {
        "source_ref": source_ref,
        "chosen_parity": parity,
        "priority_window_after_choice": False,
        "counter_applied_to": counter_applied_to,
        "bounced_refs": [c.get("ref") for c in bounced],
        "bounced": bounced,
        "remaining_refs": [c.get("ref") for c in remaining],
    }


# ---------------------------------------------------------------------------
# 6. Court Hussar ({2}{U} Creature — Vedalken Knight)
# ---------------------------------------------------------------------------


def resolve_court_hussar_look_etb(
    *,
    source_ref: str,
    library: Sequence[Mapping[str, Any]],
    hand_choice_ref: str | None = None,
    bottom_order_refs: Sequence[str] = (),
) -> dict[str, Any]:
    """Resolve Court Hussar's top-3 look ETB trigger."""
    _require_non_empty_str(source_ref, "source_ref")
    look_count = min(3, len(library))
    looked = [dict(card) for card in library[:look_count]]
    rest_library = [dict(card) for card in library[look_count:]]

    if not looked:
        return {
            "source_ref": source_ref,
            "looked_refs": [],
            "put_into_hand": None,
            "bottom_refs": [],
            "library": [],
        }

    looked_by_ref = {str(card.get("ref")): card for card in looked}
    if hand_choice_ref is None:
        selected_ref = str(looked[0].get("ref"))
    else:
        if hand_choice_ref not in looked_by_ref:
            raise ValueError(f"hand_choice_ref {hand_choice_ref!r} not in looked cards")
        selected_ref = hand_choice_ref

    to_hand = looked_by_ref[selected_ref]
    remaining_looked = [card for card in looked if str(card.get("ref")) != selected_ref]

    if bottom_order_refs:
        expected_refs = {str(card.get("ref")) for card in remaining_looked}
        if len(bottom_order_refs) != len(expected_refs) or set(bottom_order_refs) != expected_refs:
            raise ValueError("bottom_order_refs must be a permutation of the unchosen looked cards")
        ordered_bottom = [looked_by_ref[r] for r in bottom_order_refs]
    else:
        ordered_bottom = remaining_looked

    return {
        "source_ref": source_ref,
        "looked_refs": [card.get("ref") for card in looked],
        "put_into_hand": to_hand,
        "bottom_refs": [card.get("ref") for card in ordered_bottom],
        "library": rest_library + ordered_bottom,
    }


def resolve_court_hussar_sacrifice_etb(
    *,
    source_ref: str,
    was_cast: bool,
    white_mana_spent: int,
) -> dict[str, Any]:
    """Resolve Court Hussar's 'sacrifice unless {W} was spent to cast it' ETB.

    Per ruling (2006-05-01): if Court Hussar entered without being cast as a
    spell, white mana could not have been spent to cast it, so it is sacrificed.
    """
    _require_non_empty_str(source_ref, "source_ref")
    if white_mana_spent < 0:
        raise ValueError("white_mana_spent must be non-negative")
    kept = bool(was_cast and white_mana_spent >= 1)
    return {
        "source_ref": source_ref,
        "sacrificed": not kept,
        "kept": kept,
    }


# ---------------------------------------------------------------------------
# 7. Prison Term ({1}{W}{W} Enchantment — Aura)
# ---------------------------------------------------------------------------


def prison_term_restrictions(enchanted_creature_ref: str) -> dict[str, Any]:
    """Return static restrictions Prison Term imposes on its enchanted creature.

    Per ruling (2016-06-08): activated abilities (those containing a colon)
    cannot be activated — including mana abilities. Triggered and static
    abilities are unaffected.
    """
    _require_non_empty_str(enchanted_creature_ref, "enchanted_creature_ref")
    return {
        "enchanted_creature_ref": enchanted_creature_ref,
        "can_attack": False,
        "can_block": False,
        "can_activate_abilities": False,
        "can_activate_mana_abilities": False,
        "triggered_abilities_work": True,
        "static_abilities_work": True,
    }


def can_activate_ability_under_prison_term(
    *,
    is_enchanted_by_prison_term: bool,
    ability_text: str,
    is_activated_ability: bool | None = None,
) -> bool:
    """Return False if Prison Term prevents activating the described ability."""
    if not is_enchanted_by_prison_term:
        return True
    activated = (":" in ability_text) if is_activated_ability is None else bool(is_activated_ability)
    return not activated


def resolve_prison_term_etb_move(
    *,
    aura_ref: str,
    aura_controller: str,
    aura_on_battlefield: bool,
    current_enchanted_ref: str | None,
    entering_permanent: Mapping[str, Any],
    move_aura: bool = True,
) -> dict[str, Any]:
    """Resolve Prison Term's optional Aura-attachment trigger.

    Per ruling (2008-05-01): only works if Prison Term is already on the
    battlefield. Because it does not target, it can attach to creatures with
    hexproof or shroud (CR 303.4f), though protection from white/enchantments
    still prevents attachment.
    """
    _require_non_empty_str(aura_ref, "aura_ref")
    _require_non_empty_str(aura_controller, "aura_controller")

    if not aura_on_battlefield:
        return {
            "aura_ref": aura_ref,
            "triggered": False,
            "moved": False,
            "enchanted_ref": current_enchanted_ref,
            "reason": "aura_not_on_battlefield",
        }

    if "creature" not in _card_types(entering_permanent):
        return {
            "aura_ref": aura_ref,
            "triggered": False,
            "moved": False,
            "enchanted_ref": current_enchanted_ref,
            "reason": "not_a_creature",
        }

    if entering_permanent.get("controller") == aura_controller:
        return {
            "aura_ref": aura_ref,
            "triggered": False,
            "moved": False,
            "enchanted_ref": current_enchanted_ref,
            "reason": "not_opponent_creature",
        }

    if not move_aura:
        return {
            "aura_ref": aura_ref,
            "triggered": True,
            "moved": False,
            "enchanted_ref": current_enchanted_ref,
            "reason": "declined",
        }

    if str(entering_permanent.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return {
            "aura_ref": aura_ref,
            "triggered": True,
            "moved": False,
            "enchanted_ref": current_enchanted_ref,
            "reason": "creature_left_battlefield",
        }

    protected = {str(p).strip().casefold() for p in entering_permanent.get("protected_from", ())}
    if protected & {"white", "w", "enchantments", "auras", "everything"}:
        return {
            "aura_ref": aura_ref,
            "triggered": True,
            "moved": False,
            "enchanted_ref": current_enchanted_ref,
            "reason": "illegal_attachment_protection",
        }

    new_ref = entering_permanent.get("ref")
    return {
        "aura_ref": aura_ref,
        "triggered": True,
        "moved": True,
        "previous_enchanted_ref": current_enchanted_ref,
        "enchanted_ref": new_ref,
    }


__all__ = [
    "FAMILY_CARDS",
    "FAMILY_ID",
    "VALID_MANA_COLORS",
    "VALID_NINJUTSU_STEPS",
    "WRECK_AND_REBUILD_FLASHBACK_COST",
    "WRECK_AND_REBUILD_MANA_COST",
    "WRECK_AND_REBUILD_MANA_VALUE",
    "WRECK_AND_REBUILD_MODES",
    "XYRIS_SNAKE_TOKEN_DEFINITION",
    "YUFFIE_NINJUTSU_COST",
    "YunaPendingCreatureBuff",
    "activate_yuna_grand_summon",
    "can_activate_ability_under_prison_term",
    "can_activate_yuffie_ninjutsu",
    "can_attach_equipment_to_yuffie",
    "can_cast_wreck_and_rebuild_flashback",
    "consume_yuna_creature_cast_bonus",
    "is_valid_wreck_and_rebuild_target",
    "is_valid_yuffie_artifact_target",
    "power_matches_parity",
    "prison_term_restrictions",
    "resolve_court_hussar_look_etb",
    "resolve_court_hussar_sacrifice_etb",
    "resolve_prison_term_etb_move",
    "resolve_wreck_and_rebuild",
    "resolve_xyris_combat_damage_trigger",
    "resolve_yuffie_etb",
    "resolve_yuffie_ninjutsu",
    "resolve_yuna_death_trigger",
    "resolve_zimones_hypothesis",
    "should_xyris_trigger_on_draw",
    "state_replay_hash",
    "wreck_and_rebuild_leave_stack_zone",
    "wreck_and_rebuild_total_cost",
    "yuffie_control_effect_active",
]
