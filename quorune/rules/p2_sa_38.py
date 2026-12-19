"""Shared-mechanic helpers for the ``sa-38`` Commander precon batch.

Cards covered (oracle texts and rulings verified against ``candidate287``):
- **Coin of Mastery** (``d78518ee-df79-48d1-b9d5-4f968b441899``, ``{4}`` Artifact):
  Residual ``front:n1``: Each creature you control enters with an additional
  +1/+1 counter on it for each mana from an artifact source spent to cast it.
  (Preserves ``front:n2`` Treasure activation exact.)
- **Dimension X Pizzasaur** (``29a9aff7-184c-459d-8002-e0287d978764``, ``{3}{B}`` 2/1 Artifact Creature — Food Alien Mutant):
  Residual ``front:n1``: ETB puts two +1/+1 counters on target creature; reflexive
  trigger (CR 603.12) destroys up to one target creature with mana value <= the
  number of counters among permanents you control. Food is an artifact subtype,
  never a creature subtype. (Preserves ``front:n2`` life drain activation exact.)
- **Electric Seaweed** (``a4374baa-a846-4b34-afbf-6bb7feb4648c``, ``{2}{R}{R}`` 0/4 Creature — Plant Wall):
  Residual ``front:n2``: ETB sets up an until-end-of-turn delayed trigger that
  deals 1 damage to each non-Wall creature whenever another creature dies.
  (Preserves ``front:n1`` Defender/haste and ``front:n3`` tap-ping exact.)
- **Fast Forward** (``c92f78c4-c8ec-4bdb-85f4-3a206b709f0f``, ``{4}{R}`` Sorcery):
  Residual ``front:n1``: Costs {1} less to cast for each opponent you attacked
  this turn (mana value remains 5; cost increases apply before reductions).
  (Preserves ``front:n2`` goad all opponents' creatures exact.)
- **Foot Chopper** (``1eed017a-342a-47a8-9395-890ef0bd1eb2``, ``{1}{B}`` Artifact — Equipment):
  Residual ``front:n3``: Whenever equipped creature deals combat damage to a
  player, you may sacrifice it. If you do, draw cards equal to its power as it
  last existed on the battlefield. (Preserves ``front:n1``, ``front:n2``, ``front:n4`` exact.)
- **Here Comes a New Hero!** (``c4fb12cb-05e1-4df2-b62e-3391621a601b``, ``{X}{2}{U}`` Sorcery):
  Residual ``front:n1``: Target player draws X cards. Create a token that's a
  copy of up to one target creature with mana value X or less ({X} in copied
  creature's mana cost is 0 for both targeting and copying; copies printed or
  underlying copiable characteristics without counters/tapped/non-copy effects).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "sa-38"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Coin of Mastery",
    "Dimension X Pizzasaur",
    "Electric Seaweed",
    "Fast Forward",
    "Foot Chopper",
    "Here Comes a New Hero!",
)

FAMILY_ORACLE_IDS: dict[str, str] = {
    "Coin of Mastery": "d78518ee-df79-48d1-b9d5-4f968b441899",
    "Dimension X Pizzasaur": "29a9aff7-184c-459d-8002-e0287d978764",
    "Electric Seaweed": "a4374baa-a846-4b34-afbf-6bb7feb4648c",
    "Fast Forward": "c92f78c4-c8ec-4bdb-85f4-3a206b709f0f",
    "Foot Chopper": "1eed017a-342a-47a8-9395-890ef0bd1eb2",
    "Here Comes a New Hero!": "c4fb12cb-05e1-4df2-b62e-3391621a601b",
}

CAPABILITY_COIN_OF_MASTERY_ARTIFACT_MANA_COUNTERS = (
    "replacement.entry.creature_artifact_mana_plus_one_counters"
)
CAPABILITY_PIZZASAUR_REFLEXIVE_DESTROY = (
    "trigger.etb.counters_reflexive_destroy_mv_le_total_counters"
)
CAPABILITY_ELECTRIC_SEAWEED_DELAYED_DIES_DAMAGE = (
    "trigger.etb.delayed_dies_damage_non_wall_creatures"
)
CAPABILITY_FAST_FORWARD_OPPONENTS_ATTACKED_REDUCTION = (
    "casting.cost.self_reduction_per_opponent_attacked_this_turn"
)
CAPABILITY_FOOT_CHOPPER_SABOTEUR_SAC_DRAW = (
    "trigger.combat_damage.equipped_optional_sacrifice_draw_last_power"
)
CAPABILITY_HERO_DRAW_X_AND_COPY_TOKEN = (
    "spell.draw_x_and_copy_token_mv_le_x"
)

_MANA_TOKEN_RE = re.compile(r"\{([^}]+)\}")


def _extract_primary_types(type_line: str) -> frozenset[str]:
    left = str(type_line).split("\u2014", 1)[0].split(" - ", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def _extract_subtypes(type_line: str) -> frozenset[str]:
    if "\u2014" in str(type_line):
        right = str(type_line).split("\u2014", 1)[1]
    elif " - " in str(type_line):
        right = str(type_line).split(" - ", 1)[1]
    else:
        return frozenset()
    return frozenset(tok.strip().casefold() for tok in right.split() if tok.strip())


# ---------------------------------------------------------------------------
# Coin of Mastery
# ---------------------------------------------------------------------------

def coin_of_mastery_extra_counters(
    *,
    controller: str,
    entry_controller: str,
    is_creature: bool,
    was_cast: bool,
    mana_payments: Sequence[Mapping[str, Any]],
) -> int:
    """Count additional +1/+1 counters from artifact-source mana spent to cast a creature."""
    if not isinstance(controller, str) or not controller:
        raise GameRuleError("Coin of Mastery requires a non-empty controller seat")
    if not isinstance(entry_controller, str) or not entry_controller:
        raise GameRuleError("Coin of Mastery requires a non-empty entry_controller seat")
    if not is_creature or not was_cast or entry_controller != controller:
        return 0
    total = 0
    for payment in mana_payments:
        if not isinstance(payment, Mapping):
            raise GameRuleError("Coin of Mastery mana_payments entries must be mappings")
        amount = payment.get("amount", 1)
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            raise GameRuleError(f"Coin of Mastery payment amount must be a non-negative int, got {amount!r}")
        source_types = _extract_primary_types(str(payment.get("source_type_line", "")))
        if payment.get("from_artifact_source") is True or "artifact" in source_types:
            total += amount
    return total


def apply_coin_of_mastery_entry_counters(
    card_state: dict[str, Any],
    *,
    controller: str,
    entry_controller: str,
    mana_payments: Sequence[Mapping[str, Any]],
    was_cast: bool = True,
) -> int:
    """Mutate ``card_state['counters']['+1/+1']`` with Coin of Mastery's entry counters."""
    is_creature = "creature" in _extract_primary_types(str(card_state.get("type_line", "")))
    extra = coin_of_mastery_extra_counters(
        controller=controller,
        entry_controller=entry_controller,
        is_creature=is_creature,
        was_cast=was_cast,
        mana_payments=mana_payments,
    )
    if extra > 0:
        counters = card_state.setdefault("counters", {})
        counters["+1/+1"] = int(counters.get("+1/+1", 0)) + extra
    return extra


# ---------------------------------------------------------------------------
# Dimension X Pizzasaur
# ---------------------------------------------------------------------------

def is_food_artifact(type_line: str) -> bool:
    """Return True iff the permanent is an artifact with the Food artifact subtype.

    Per Scryfall rulings, Food is an artifact type, never a creature type, and
    any Food artifact (not just Food tokens) counts.
    """
    return "artifact" in _extract_primary_types(type_line) and "food" in _extract_subtypes(type_line)


def pizzasaur_total_counters_among_controlled(
    permanents: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> int:
    """Sum all counters of every kind among permanents controlled by ``controller``."""
    if not isinstance(controller, str) or not controller:
        raise GameRuleError("Dimension X Pizzasaur requires a non-empty controller seat")
    total = 0
    for perm in permanents:
        if perm.get("controller") != controller:
            continue
        counters = perm.get("counters", {})
        if not isinstance(counters, Mapping):
            continue
        for count in counters.values():
            if isinstance(count, int) and not isinstance(count, bool) and count > 0:
                total += count
    return total


def pizzasaur_resolve_etb_counters(
    target_creature: dict[str, Any] | None,
    *,
    counter_amount: int = 2,
) -> dict[str, Any]:
    """Resolve Pizzasaur's ETB counter placement and signal its reflexive trigger.

    The second target is NOT chosen when the ETB triggers; it is chosen only
    when the reflexive trigger goes on the stack after counters are placed.
    """
    if target_creature is None:
        return {"counters_placed": 0, "reflexive_triggered": False, "target_chosen_now": False}
    if "creature" not in _extract_primary_types(str(target_creature.get("type_line", ""))):
        raise GameRuleError("Dimension X Pizzasaur ETB target must be a creature")
    counters = target_creature.setdefault("counters", {})
    counters["+1/+1"] = int(counters.get("+1/+1", 0)) + counter_amount
    return {
        "counters_placed": counter_amount,
        "reflexive_triggered": True,
        "target_chosen_now": False,
    }


def pizzasaur_validate_reflexive_target(
    target_creature: Mapping[str, Any] | None,
    *,
    permanents: Sequence[Mapping[str, Any]],
    controller: str,
) -> bool:
    """Validate the optional target for Pizzasaur's reflexive destroy trigger."""
    if target_creature is None:
        return True
    if "creature" not in _extract_primary_types(str(target_creature.get("type_line", ""))):
        raise GameRuleError("Dimension X Pizzasaur reflexive target must be a creature")
    mv = hero_effective_mana_value(
        str(target_creature.get("mana_cost", "") or ""),
        printed_mv=target_creature.get("mana_value"),
    )
    max_mv = pizzasaur_total_counters_among_controlled(permanents, controller=controller)
    if mv > max_mv:
        raise GameRuleError(
            f"Target creature mana value {mv} exceeds total counters {max_mv} among permanents you control"
        )
    return True


def pizzasaur_resolve_reflexive_destroy(
    target_creature: dict[str, Any] | None,
    *,
    permanents: Sequence[Mapping[str, Any]],
    controller: str,
) -> dict[str, Any]:
    """Resolve Pizzasaur's reflexive trigger destroying up to one legal target creature."""
    pizzasaur_validate_reflexive_target(target_creature, permanents=permanents, controller=controller)
    if target_creature is None:
        return {"destroyed": False, "target_id": None}
    keywords = {str(k).casefold() for k in target_creature.get("keywords", ())}
    if "indestructible" in keywords:
        return {"destroyed": False, "target_id": target_creature.get("object_id"), "reason": "indestructible"}
    target_creature["zone"] = "graveyard"
    return {"destroyed": True, "target_id": target_creature.get("object_id")}


# ---------------------------------------------------------------------------
# Electric Seaweed
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ElectricSeaweedDelayedWatcher:
    """Until-end-of-turn delayed triggered ability watcher from Electric Seaweed."""

    source_id: str
    controller: str
    turn_number: int


def electric_seaweed_create_delayed_trigger(
    source_id: str,
    *,
    controller: str,
    turn_number: int,
) -> ElectricSeaweedDelayedWatcher:
    if not source_id or not controller:
        raise GameRuleError("Electric Seaweed watcher requires non-empty source_id and controller")
    if isinstance(turn_number, bool) or not isinstance(turn_number, int) or turn_number < 1:
        raise GameRuleError("Electric Seaweed watcher requires positive integer turn_number")
    return ElectricSeaweedDelayedWatcher(source_id=source_id, controller=controller, turn_number=turn_number)


def electric_seaweed_should_fire_delayed_trigger(
    watcher: ElectricSeaweedDelayedWatcher,
    *,
    dying_creature_id: str,
    current_turn: int,
) -> bool:
    """Fire only during the same turn when a different creature dies."""
    if current_turn != watcher.turn_number:
        return False
    return bool(dying_creature_id) and dying_creature_id != watcher.source_id


def electric_seaweed_non_wall_damage_targets(
    creatures: Sequence[Mapping[str, Any]],
) -> tuple[dict[str, Any], ...]:
    """Return 1-damage target payloads for every non-Wall creature on the battlefield."""
    hits: list[dict[str, Any]] = []
    for creature in creatures:
        if creature.get("zone", "battlefield") != "battlefield":
            continue
        type_line = str(creature.get("type_line", ""))
        if "creature" not in _extract_primary_types(type_line):
            continue
        if "wall" in _extract_subtypes(type_line):
            continue
        hits.append({"object_id": creature.get("object_id"), "damage": 1})
    return tuple(hits)


# ---------------------------------------------------------------------------
# Fast Forward
# ---------------------------------------------------------------------------

def fast_forward_generic_cost_reduction(opponents_attacked_this_turn: Iterable[str]) -> int:
    """Return {1} cost reduction per distinct opponent attacked this turn."""
    distinct: set[str] = set()
    for seat in opponents_attacked_this_turn:
        if not isinstance(seat, str) or not seat.strip():
            raise GameRuleError(f"Opponent seat id must be a non-empty string, got {seat!r}")
        distinct.add(seat.strip())
    return len(distinct)


def fast_forward_total_cost(
    *,
    base_generic: int = 4,
    colored_mana: str = "R",
    cost_increases: int = 0,
    opponents_attacked_this_turn: Iterable[str] = (),
) -> dict[str, Any]:
    """Compute Fast Forward's total cost (CR 601.2f: increases then reductions).

    The spell's mana value remains 5 regardless of total cost paid.
    """
    if cost_increases < 0:
        raise GameRuleError("cost_increases must be non-negative")
    reduction = fast_forward_generic_cost_reduction(opponents_attacked_this_turn)
    generic_to_pay = max(0, base_generic + cost_increases - reduction)
    mana_cost_str = (f"{{{generic_to_pay}}}" if generic_to_pay > 0 else "") + "".join(
        f"{{{ch}}}" for ch in colored_mana
    )
    return {
        "generic": generic_to_pay,
        "colored": colored_mana,
        "mana_cost": mana_cost_str,
        "reduction": reduction,
        "mana_value": base_generic + len(colored_mana),
    }


def fast_forward_goaded_targets(
    creatures: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> tuple[str, ...]:
    """Return object_ids of all creatures opponents control that Fast Forward goads."""
    return tuple(
        str(c["object_id"])
        for c in creatures
        if c.get("zone", "battlefield") == "battlefield"
        and c.get("controller") != controller
        and "creature" in _extract_primary_types(str(c.get("type_line", "")))
    )


# ---------------------------------------------------------------------------
# Foot Chopper
# ---------------------------------------------------------------------------

def foot_chopper_should_trigger(
    *,
    equipped_creature_id: str | None,
    damage_source_id: str,
    recipient_is_player: bool,
    is_combat_damage: bool,
) -> bool:
    """Trigger only when the equipped creature deals combat damage to a player."""
    return bool(
        equipped_creature_id
        and damage_source_id == equipped_creature_id
        and recipient_is_player
        and is_combat_damage
    )


def foot_chopper_resolve_saboteur(
    equipped_creature: dict[str, Any],
    *,
    choose_sacrifice: bool,
) -> dict[str, Any]:
    """Resolve Foot Chopper's optional sacrifice-and-draw using last-known power."""
    if not choose_sacrifice:
        return {"sacrificed": False, "cards_to_draw": 0, "last_known_power": None}
    if equipped_creature.get("zone", "battlefield") != "battlefield":
        raise GameRuleError("Foot Chopper can only sacrifice an equipped creature on the battlefield")
    raw_power = equipped_creature.get("power", 0)
    last_known_power = int(raw_power) if isinstance(raw_power, int) and not isinstance(raw_power, bool) else 0
    equipped_creature["zone"] = "graveyard"
    return {
        "sacrificed": True,
        "cards_to_draw": max(0, last_known_power),
        "last_known_power": last_known_power,
    }


# ---------------------------------------------------------------------------
# Here Comes a New Hero!
# ---------------------------------------------------------------------------

def hero_effective_mana_value(mana_cost: str, *, printed_mv: int | None = None) -> int:
    """Compute mana value on the battlefield where ``{X}`` counts as 0 (CR 202.3e)."""
    if printed_mv is not None and not mana_cost:
        return max(0, int(printed_mv))
    tokens = _MANA_TOKEN_RE.findall(str(mana_cost or ""))
    if not tokens:
        return max(0, int(printed_mv)) if printed_mv is not None else 0
    total = 0
    for tok in tokens:
        upper = tok.upper()
        if upper == "X" or upper == "Y" or upper == "Z":
            continue
        if upper.isdigit():
            total += int(upper)
        elif "/" in upper:
            parts = upper.split("/")
            nums = [int(p) for p in parts if p.isdigit()]
            total += max(nums) if nums else 1
        else:
            total += 1
    return total


def hero_validate_copy_target(
    target_creature: Mapping[str, Any] | None,
    *,
    x_value: int,
) -> bool:
    """Validate optional target creature with mana value <= X (X in target cost is 0)."""
    if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
        raise GameRuleError(f"Here Comes a New Hero! requires non-negative int X, got {x_value!r}")
    if target_creature is None:
        return True
    if "creature" not in _extract_primary_types(str(target_creature.get("type_line", ""))):
        raise GameRuleError("Here Comes a New Hero! copy target must be a creature")
    mv = hero_effective_mana_value(
        str(target_creature.get("mana_cost", "") or ""),
        printed_mv=target_creature.get("mana_value"),
    )
    if mv > x_value:
        raise GameRuleError(f"Target creature mana value {mv} exceeds X={x_value}")
    return True


def hero_build_copy_token_spec(
    target_creature: Mapping[str, Any],
    *,
    controller: str,
    token_id: str,
) -> dict[str, Any]:
    """Build copiable characteristics for the token created by Here Comes a New Hero!.

    Copies the target's printed/copiable characteristics (or original token
    characteristics / underlying copy object), omitting tapped status, counters,
    attachments, and non-copy continuous effects.
    """
    source = target_creature.get("copiable_characteristics")
    base: Mapping[str, Any] = source if isinstance(source, Mapping) else target_creature
    mana_cost = str(base.get("mana_cost", "") or "")
    return {
        "object_id": token_id,
        "is_token": True,
        "controller": controller,
        "name": base.get("name"),
        "mana_cost": mana_cost,
        "mana_value": hero_effective_mana_value(mana_cost, printed_mv=base.get("mana_value")),
        "type_line": base.get("type_line", ""),
        "oracle_text": base.get("oracle_text", ""),
        "power": base.get("power"),
        "toughness": base.get("toughness"),
        "colors": list(base.get("colors", ())),
        "keywords": list(base.get("keywords", ())),
        "tapped": False,
        "counters": {},
        "attachments": [],
    }


def resolve_here_comes_a_new_hero(
    *,
    target_player: str,
    x_value: int,
    controller: str,
    target_creature: Mapping[str, Any] | None = None,
    token_id: str = "hero-copy-token-1",
) -> dict[str, Any]:
    """Resolve Here Comes a New Hero! (draw X, optionally create a copy token)."""
    if not target_player or not controller:
        raise GameRuleError("Here Comes a New Hero! requires non-empty target_player and controller")
    hero_validate_copy_target(target_creature, x_value=x_value)
    token = (
        hero_build_copy_token_spec(target_creature, controller=controller, token_id=token_id)
        if target_creature is not None
        else None
    )
    return {
        "target_player": target_player,
        "cards_drawn": x_value,
        "token_created": token,
    }


__all__ = [
    "CAPABILITY_COIN_OF_MASTERY_ARTIFACT_MANA_COUNTERS",
    "CAPABILITY_ELECTRIC_SEAWEED_DELAYED_DIES_DAMAGE",
    "CAPABILITY_FAST_FORWARD_OPPONENTS_ATTACKED_REDUCTION",
    "CAPABILITY_FOOT_CHOPPER_SABOTEUR_SAC_DRAW",
    "CAPABILITY_HERO_DRAW_X_AND_COPY_TOKEN",
    "CAPABILITY_PIZZASAUR_REFLEXIVE_DESTROY",
    "ElectricSeaweedDelayedWatcher",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "FAMILY_ORACLE_IDS",
    "SCHEMA_VERSION",
    "apply_coin_of_mastery_entry_counters",
    "coin_of_mastery_extra_counters",
    "electric_seaweed_create_delayed_trigger",
    "electric_seaweed_non_wall_damage_targets",
    "electric_seaweed_should_fire_delayed_trigger",
    "fast_forward_generic_cost_reduction",
    "fast_forward_goaded_targets",
    "fast_forward_total_cost",
    "foot_chopper_resolve_saboteur",
    "foot_chopper_should_trigger",
    "hero_build_copy_token_spec",
    "hero_effective_mana_value",
    "hero_validate_copy_target",
    "is_food_artifact",
    "pizzasaur_resolve_etb_counters",
    "pizzasaur_resolve_reflexive_destroy",
    "pizzasaur_total_counters_among_controlled",
    "pizzasaur_validate_reflexive_target",
    "resolve_here_comes_a_new_hero",
]
