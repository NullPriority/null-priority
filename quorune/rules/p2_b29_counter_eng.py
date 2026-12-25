"""Shared rule helpers for the P2 ``p2-b29-counter-eng`` counter/engine family.

Covers:
- Arixmethes, Slumbering Isle (slumber counters, land-not-creature layer-4 replacement, cast trigger, {G}{U} mana)
- Bespoke Battlewagon (energy engine, summoning-sickness gating, self-Vehicle animation, Crew 4)
- Empowered Autogenerator (ETB tapped, increment-then-add mana ability)
- Fractal Harness (X Fractal token ETB + attach, attack double +1/+1 counters via added delta, Equip {2})
- Gavel of the Righteous (beginning-of-combat charge counter, total-counter +1/+1 & double-strike threshold, Equip choice)
- Hamletback Goliath (other-creature ETB optional +1/+1 counters equal to entering/LKI power)

Reuses existing owners where available:
- ``quorune.rules.crew_capability_shapes`` for Bespoke Battlewagon's self-Vehicle animation contract.
- ``source_total_counters_at_least`` (threshold 4) semantics for Gavel of the Righteous's double-strike grant.

No forbidden engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from .crew_capability_shapes import (
    SELF_VEHICLE_ANIMATION_MECHANIC,
    self_vehicle_animation_effect,
)
from .dependency_validators import require_int
from .p2_common import require_nonneg_int

FAMILY_ID = "p2-b29-counter-eng"

MANA_COLORS = ("W", "U", "B", "R", "G")
MANA_ORDER = ("W", "U", "B", "R", "G", "C")

GAVEL_DOUBLE_STRIKE_THRESHOLD = 4
GAVEL_DOUBLE_STRIKE_CONDITION_KIND = "source_total_counters_at_least"

FRACTAL_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Fractal",
    "characteristics": {
        "type_line": "Token Creature — Fractal",
        "power": "0",
        "toughness": "0",
        "colors": ["G", "U"],
        "keywords": [],
    },
}


@dataclass(frozen=True, slots=True)
class CounterEngineCardSpec:
    name: str
    oracle_id: str
    mana_cost: str
    mana_value: int
    type_line: str
    role: str
    counter_kind: str | None
    power: int | None = None
    toughness: int | None = None
    existing_owner_note: str | None = None


P2_B29_COUNTER_ENG_CARDS: dict[str, CounterEngineCardSpec] = {
    "Arixmethes, Slumbering Isle": CounterEngineCardSpec(
        name="Arixmethes, Slumbering Isle",
        oracle_id="caeb39ee-f0bb-4305-9e8b-b30ba0a74c78",
        mana_cost="{2}{G}{U}",
        mana_value=4,
        type_line="Legendary Creature — Kraken",
        role="slumber_counter_land_creature",
        counter_kind="slumber",
        power=12,
        toughness=12,
        existing_owner_note="CR 205.1a land replacement stays outside fixed_setting_modifier_node add_types invariant.",
    ),
    "Bespoke Battlewagon": CounterEngineCardSpec(
        name="Bespoke Battlewagon",
        oracle_id="cdfcfd2b-966a-4e03-8ed5-4fa7fab423d0",
        mana_cost="{3}{U}",
        mana_value=4,
        type_line="Artifact — Vehicle",
        role="energy_vehicle_engine",
        counter_kind="energy",
        power=5,
        toughness=6,
        existing_owner_note="Compiles exact via self-vehicle-animation-v1 / crew_capability_shapes.",
    ),
    "Empowered Autogenerator": CounterEngineCardSpec(
        name="Empowered Autogenerator",
        oracle_id="6832f9e2-294a-44a2-8af9-eb16ccfdfc36",
        mana_cost="{4}",
        mana_value=4,
        type_line="Artifact",
        role="charge_counter_ramp_mana_ability",
        counter_kind="charge",
    ),
    "Fractal Harness": CounterEngineCardSpec(
        name="Fractal Harness",
        oracle_id="09342fd7-3dad-431e-8b87-de8a9287e757",
        mana_cost="{X}{2}{G}",
        mana_value=3,
        type_line="Artifact — Equipment",
        role="x_token_equipment_counter_doubler",
        counter_kind="+1/+1",
    ),
    "Gavel of the Righteous": CounterEngineCardSpec(
        name="Gavel of the Righteous",
        oracle_id="204a5616-9f19-4d4c-aeb0-d1ec486b9ace",
        mana_cost="{2}",
        mana_value=2,
        type_line="Artifact — Equipment",
        role="total_counter_scaling_equipment",
        counter_kind="charge",
        existing_owner_note="Static double-strike threshold reuses source_total_counters_at_least (amount=4).",
    ),
    "Hamletback Goliath": CounterEngineCardSpec(
        name="Hamletback Goliath",
        oracle_id="ae45b04e-c52d-45e1-a752-0b76f64d7c8d",
        mana_cost="{6}{R}",
        mana_value=7,
        type_line="Creature — Giant Warrior",
        role="other_creature_etb_power_counters",
        counter_kind="+1/+1",
        power=6,
        toughness=6,
    ),
}


def _require_nonneg_int(value: object, label: str) -> int:
    return require_nonneg_int(value, label, error_cls=GameRuleError, noun="a nonnegative integer")


def _require_int(value: object, label: str) -> int:
    return require_int(value, label, error_cls=GameRuleError)


def _empty_pool() -> dict[str, int]:
    return {symbol: 0 for symbol in MANA_ORDER}


def _total_counters(counters: Mapping[str, int]) -> int:
    total = 0
    for kind, raw in counters.items():
        if not isinstance(kind, str) or not kind.strip():
            raise GameRuleError("Counter kind must be a non-empty string")
        total += _require_nonneg_int(raw, f"Counter count for {kind!r}")
    return total


# ---------------------------------------------------------------------------
# Arixmethes, Slumbering Isle ({2}{G}{U}, 12/12 Legendary Creature — Kraken)
# ---------------------------------------------------------------------------


def arixmethes_enter_state() -> dict[str, Any]:
    """Return initial battlefield state for Arixmethes entering tapped with 5 slumber counters."""
    return {
        "tapped": True,
        "counters": {"slumber": 5},
        "supertypes": ("Legendary",),
        "types": ("Land",),
        "subtypes": (),
        "colors": ("G", "U"),
        "mana_value": 4,
        "can_be_played_as_land": False,
        "replacement_sees_types": ("Creature",),
        "etb_triggers_see_types": ("Land",),
    }


def arixmethes_effective_characteristics(
    slumber_counters: int,
    *,
    extra_types: Iterable[str] = (),
) -> dict[str, Any]:
    """Compute Arixmethes's layer-4 characteristics (CR 205.1a, ruling 2020-08-07).

    While Arixmethes has a slumber counter, it is a Land (not a Creature), and
    that type-setting effect overwrites earlier effects that granted additional
    types (such as Phyrexian Metamorph making a copy an Artifact). Colors,
    supertype Legendary, and mana value 4 are preserved in both states.
    """
    _require_nonneg_int(slumber_counters, "Slumber counters")
    if slumber_counters > 0:
        return {
            "is_land": True,
            "is_creature": False,
            "supertypes": ("Legendary",),
            "types": ("Land",),
            "subtypes": (),
            "colors": ("G", "U"),
            "mana_value": 4,
            "power": None,
            "toughness": None,
            "overwrites_earlier_extra_types": tuple(extra_types),
        }
    base_types = ["Creature"]
    for t in extra_types:
        norm = str(t).strip()
        if norm and norm not in base_types:
            base_types.append(norm)
    return {
        "is_land": False,
        "is_creature": True,
        "supertypes": ("Legendary",),
        "types": tuple(base_types),
        "subtypes": ("Kraken",),
        "colors": ("G", "U"),
        "mana_value": 4,
        "power": 12,
        "toughness": 12,
        "overwrites_earlier_extra_types": (),
    }


def arixmethes_cast_trigger(
    slumber_counters: int,
    *,
    controller_is_caster: bool,
    choose_remove: bool,
    spell_countered: bool = False,
) -> dict[str, Any]:
    """Resolve ``Whenever you cast a spell, you may remove a slumber counter from Arixmethes.``

    Per ruling (2020-08-07): resolves before the triggering spell and even if
    that spell is countered.
    """
    _require_nonneg_int(slumber_counters, "Slumber counters")
    triggered = bool(controller_is_caster)
    removed = 1 if (triggered and choose_remove and slumber_counters > 0) else 0
    remaining = slumber_counters - removed
    return {
        "triggered": triggered,
        "resolves_before_spell": triggered,
        "unaffected_by_counter": bool(spell_countered) and triggered,
        "removed": removed,
        "remaining_slumber_counters": remaining,
        "is_creature_now": remaining == 0,
    }


def arixmethes_tap_for_mana(
    *,
    tapped: bool,
    slumber_counters: int,
    has_summoning_sickness: bool = False,
    has_haste: bool = False,
) -> dict[str, Any]:
    """Resolve ``{T}: Add {G}{U}.`` with summoning-sickness gating when it is a creature."""
    _require_nonneg_int(slumber_counters, "Slumber counters")
    if tapped:
        raise GameRuleError("Arixmethes is already tapped")
    is_creature = slumber_counters == 0
    if is_creature and has_summoning_sickness and not has_haste:
        raise GameRuleError("Arixmethes is a creature with summoning sickness")
    pool = _empty_pool()
    pool["G"] = 1
    pool["U"] = 1
    return {
        "tapped": True,
        "mana_pool": pool,
        "is_mana_ability": True,
        "uses_stack": False,
    }


def arixmethes_can_attack(
    *,
    slumber_counters: int,
    controlled_since_turn_began: bool,
    has_haste: bool = False,
    tapped: bool = False,
) -> bool:
    """Return True if Arixmethes can be declared as an attacker (ruling 2020-08-07)."""
    _require_nonneg_int(slumber_counters, "Slumber counters")
    if slumber_counters > 0 or tapped:
        return False
    return bool(controlled_since_turn_began or has_haste)


# ---------------------------------------------------------------------------
# Bespoke Battlewagon ({3}{U}, 5/6 Artifact — Vehicle, Crew 4)
# ---------------------------------------------------------------------------


def bespoke_battlewagon_animation_contract() -> dict[str, Any]:
    """Return the existing shared-owner contract for Bespoke Battlewagon's animation ability."""
    return {
        "mechanic_id": SELF_VEHICLE_ANIMATION_MECHANIC,
        "effect": self_vehicle_animation_effect(),
        "template_id": "self-vehicle-animation-v1",
    }


def _check_battlewagon_tap_allowed(
    *,
    tapped: bool,
    is_creature: bool,
    has_summoning_sickness: bool,
    has_haste: bool,
) -> None:
    if tapped:
        raise GameRuleError("Bespoke Battlewagon is already tapped")
    # Ruling 2024-06-07: summoning sickness applies only while it is a creature.
    if is_creature and has_summoning_sickness and not has_haste:
        raise GameRuleError("Bespoke Battlewagon is a creature with summoning sickness")


def bespoke_battlewagon_gain_energy(
    current_energy: int,
    *,
    tapped: bool = False,
    is_creature: bool = False,
    has_summoning_sickness: bool = False,
    has_haste: bool = False,
) -> dict[str, Any]:
    """Resolve ``{T}: You get {E}{E}.``."""
    _require_nonneg_int(current_energy, "Current energy")
    _check_battlewagon_tap_allowed(
        tapped=tapped,
        is_creature=is_creature,
        has_summoning_sickness=has_summoning_sickness,
        has_haste=has_haste,
    )
    return {"tapped": True, "energy": current_energy + 2}


def bespoke_battlewagon_tap_creature(
    current_energy: int,
    *,
    target_is_creature: bool,
    tapped: bool = False,
    is_creature: bool = False,
    has_summoning_sickness: bool = False,
    has_haste: bool = False,
) -> dict[str, Any]:
    """Resolve ``{T}, Pay {E}{E}: Tap target creature.``."""
    _require_nonneg_int(current_energy, "Current energy")
    _check_battlewagon_tap_allowed(
        tapped=tapped,
        is_creature=is_creature,
        has_summoning_sickness=has_summoning_sickness,
        has_haste=has_haste,
    )
    if current_energy < 2:
        raise GameRuleError("Requires 2 energy counters")
    if not target_is_creature:
        raise GameRuleError("Target must be a creature")
    return {"tapped": True, "energy": current_energy - 2, "target_tapped": True}


def bespoke_battlewagon_draw(
    current_energy: int,
    *,
    tapped: bool = False,
    is_creature: bool = False,
    has_summoning_sickness: bool = False,
    has_haste: bool = False,
) -> dict[str, Any]:
    """Resolve ``{T}, Pay {E}{E}{E}: Draw a card.``."""
    _require_nonneg_int(current_energy, "Current energy")
    _check_battlewagon_tap_allowed(
        tapped=tapped,
        is_creature=is_creature,
        has_summoning_sickness=has_summoning_sickness,
        has_haste=has_haste,
    )
    if current_energy < 3:
        raise GameRuleError("Requires 3 energy counters")
    return {"tapped": True, "energy": current_energy - 3, "cards_drawn": 1}


def bespoke_battlewagon_animate_energy(current_energy: int) -> dict[str, Any]:
    """Resolve ``Pay {E}{E}{E}{E}: This Vehicle becomes an artifact creature until end of turn.``."""
    _require_nonneg_int(current_energy, "Current energy")
    if current_energy < 4:
        raise GameRuleError("Requires 4 energy counters")
    return {
        "energy": current_energy - 4,
        "types_eot": ("Artifact", "Creature"),
        "power": 5,
        "toughness": 6,
        "animation_effect": self_vehicle_animation_effect(),
    }


def bespoke_battlewagon_crew(crew_creatures: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Validate and resolve ``Crew 4`` using untapped other creatures you control."""
    total_power = 0
    tapped_ids: list[str] = []
    for c in crew_creatures:
        if c.get("is_self", False):
            raise GameRuleError("A Vehicle cannot crew itself")
        if c.get("tapped", False):
            raise GameRuleError("Tapped creature cannot crew a Vehicle")
        if not c.get("is_creature", True):
            raise GameRuleError("Only creatures can crew a Vehicle")
        power = _require_int(c.get("power", 0), "Crew creature power")
        total_power += max(0, power)
        tapped_ids.append(str(c["id"]))
    if total_power < 4:
        raise GameRuleError(f"Crew 4 requires total power >= 4, got {total_power}")
    return {
        "crewed": True,
        "tapped_creature_ids": tuple(tapped_ids),
        "types_eot": ("Artifact", "Creature"),
        "power": 5,
        "toughness": 6,
        "total_power": total_power,
    }


# ---------------------------------------------------------------------------
# Empowered Autogenerator ({4}, Artifact)
# ---------------------------------------------------------------------------


def empowered_autogenerator_enter_state() -> dict[str, Any]:
    """Return initial battlefield state for Empowered Autogenerator entering tapped."""
    return {"tapped": True, "counters": {"charge": 0}}


def empowered_autogenerator_activate(
    current_charge_counters: int,
    chosen_color: str,
    *,
    tapped: bool = False,
) -> dict[str, Any]:
    """Resolve Empowered Autogenerator's mana ability (ruling 2019-08-23).

    Puts a charge counter on the artifact FIRST, then adds X mana of any one
    color where X is the new number of charge counters.
    """
    _require_nonneg_int(current_charge_counters, "Charge counters")
    if tapped:
        raise GameRuleError("Empowered Autogenerator is already tapped")
    color = str(chosen_color).strip().upper()
    if color not in MANA_COLORS or len(color) != 1:
        raise GameRuleError(f"Chosen color must be one of {MANA_COLORS}")
    new_count = current_charge_counters + 1
    pool = _empty_pool()
    pool[color] = new_count
    return {
        "tapped": True,
        "charge_counters": new_count,
        "mana_added": new_count,
        "mana_color": color,
        "mana_pool": pool,
        "is_mana_ability": True,
        "uses_stack": False,
    }


# ---------------------------------------------------------------------------
# Fractal Harness ({X}{2}{G}, Artifact — Equipment)
# ---------------------------------------------------------------------------


def fractal_harness_etb(
    x_value: int,
    *,
    cast: bool = True,
    external_toughness_bonus: int = 0,
) -> dict[str, Any]:
    """Resolve Fractal Harness ETB trigger creating a 0/0 Fractal token with X +1/+1 counters.

    Per ruling (2021-04-16): if not cast or X == 0, token is 0/0 and dies to SBAs
    unless an external toughness bonus keeps its toughness > 0.
    """
    _require_nonneg_int(x_value, "X value")
    _require_int(external_toughness_bonus, "External toughness bonus")
    counters_placed = x_value if cast else 0
    effective_toughness = counters_placed + external_toughness_bonus
    return {
        "token_definition": dict(FRACTAL_TOKEN_DEFINITION),
        "plus_one_counters": counters_placed,
        "attached": True,
        "effective_power": counters_placed + external_toughness_bonus if external_toughness_bonus == 0 else counters_placed,
        "effective_toughness": effective_toughness,
        "dies_to_sba": effective_toughness <= 0,
    }


def fractal_harness_double_counters(
    current_plus_one_counters: int,
    *,
    extra_counter_bonus: int = 0,
    counter_multiplier: int = 1,
) -> dict[str, Any]:
    """Resolve attack trigger doubling +1/+1 counters on equipped creature (ruling 2021-04-16).

    Doubling adds a number of +1/+1 counters equal to the current count, so
    counter-placement replacement effects modify that added delta.
    """
    _require_nonneg_int(current_plus_one_counters, "Current +1/+1 counters")
    _require_nonneg_int(extra_counter_bonus, "Extra counter bonus")
    if type(counter_multiplier) is not int or counter_multiplier < 1:
        raise GameRuleError("Counter multiplier must be a positive integer")
    base_added = current_plus_one_counters
    if base_added == 0:
        modified_added = 0
    else:
        modified_added = (base_added + extra_counter_bonus) * counter_multiplier
    return {
        "base_added": base_added,
        "added": modified_added,
        "new_total": current_plus_one_counters + modified_added,
    }


def fractal_harness_equip(
    *,
    mana_available: int,
    target_is_creature: bool,
    target_controlled_by_you: bool,
) -> dict[str, Any]:
    """Validate and resolve ``Equip {2}``."""
    _require_nonneg_int(mana_available, "Available mana")
    if mana_available < 2:
        raise GameRuleError("Equip {2} requires at least 2 mana")
    if not target_is_creature:
        raise GameRuleError("Equip target must be a creature")
    if not target_controlled_by_you:
        raise GameRuleError("Equip target must be controlled by you")
    return {"mana_spent": 2, "attached": True}


# ---------------------------------------------------------------------------
# Gavel of the Righteous ({2}, Artifact — Equipment)
# ---------------------------------------------------------------------------


def gavel_beginning_of_combat_trigger(
    counters: Mapping[str, int],
    *,
    is_your_turn: bool,
) -> dict[str, int]:
    """Put a charge counter on Gavel at the beginning of combat on your turn."""
    result = dict(counters)
    _total_counters(result)
    if is_your_turn:
        result["charge"] = result.get("charge", 0) + 1
    return result


def gavel_static_buff(counters: Mapping[str, int]) -> dict[str, Any]:
    """Compute equipped creature's bonus and double-strike grant from total counters.

    Reuses the ``source_total_counters_at_least`` (amount=4) contract from
    ``tests/test_fam_static_w4_cards.py``.
    """
    total = _total_counters(counters)
    has_double_strike = total >= GAVEL_DOUBLE_STRIKE_THRESHOLD
    return {
        "total_counters": total,
        "power_bonus": total,
        "toughness_bonus": total,
        "double_strike": has_double_strike,
        "condition_kind": GAVEL_DOUBLE_STRIKE_CONDITION_KIND,
        "condition_threshold": GAVEL_DOUBLE_STRIKE_THRESHOLD,
    }


def gavel_equip(
    counters: Mapping[str, int],
    *,
    mode: str,
    mana_available: int = 0,
    counter_kind: str | None = None,
    target_is_creature: bool = True,
    target_controlled_by_you: bool = True,
) -> dict[str, Any]:
    """Resolve ``Equip—Pay {3} or remove a counter from this Equipment.``."""
    _require_nonneg_int(mana_available, "Available mana")
    updated = dict(counters)
    _total_counters(updated)
    if not target_is_creature:
        raise GameRuleError("Equip target must be a creature")
    if not target_controlled_by_you:
        raise GameRuleError("Equip target must be controlled by you")
    if mode == "mana":
        if mana_available < 3:
            raise GameRuleError("Gavel equip mana option requires {3}")
        return {
            "mode": "mana",
            "mana_spent": 3,
            "removed_counter": None,
            "counters": updated,
            "attached": True,
        }
    if mode == "remove_counter":
        if not counter_kind or updated.get(counter_kind, 0) < 1:
            raise GameRuleError(f"No counter of kind {counter_kind!r} available to remove")
        updated[counter_kind] -= 1
        if updated[counter_kind] == 0:
            del updated[counter_kind]
        return {
            "mode": "remove_counter",
            "mana_spent": 0,
            "removed_counter": counter_kind,
            "counters": updated,
            "attached": True,
        }
    raise GameRuleError(f"Unknown Gavel equip mode: {mode!r}")


# ---------------------------------------------------------------------------
# Hamletback Goliath ({6}{R}, 6/6 Creature — Giant Warrior)
# ---------------------------------------------------------------------------


def hamletback_goliath_etb_trigger(
    current_plus_one_counters: int,
    *,
    entering_is_self: bool,
    entering_is_creature: bool,
    entering_power: int,
    choose_put: bool = True,
    left_battlefield_lki_power: int | None = None,
) -> dict[str, Any]:
    """Resolve Hamletback Goliath's other-creature ETB trigger (ruling 2012-07-01).

    Uses ``left_battlefield_lki_power`` when the entering creature has left the
    battlefield before resolution. Negative or zero power puts 0 counters.
    """
    _require_nonneg_int(current_plus_one_counters, "Current +1/+1 counters")
    _require_int(entering_power, "Entering creature power")
    if left_battlefield_lki_power is not None:
        _require_int(left_battlefield_lki_power, "LKI power")

    triggered = (not entering_is_self) and bool(entering_is_creature)
    if not triggered:
        return {
            "triggered": False,
            "used_lki": False,
            "added": 0,
            "new_total": current_plus_one_counters,
        }

    used_lki = left_battlefield_lki_power is not None
    raw_power = left_battlefield_lki_power if used_lki else entering_power
    added = max(0, raw_power) if choose_put else 0
    return {
        "triggered": True,
        "used_lki": used_lki,
        "added": added,
        "new_total": current_plus_one_counters + added,
    }
