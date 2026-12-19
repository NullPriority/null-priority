"""Typed rules helpers for Stage A ``sa-80`` (Fallout Commander precon cards).

Cards covered with residual baseline IR (wired via ``quorune.compiler.p2_wire_sa_80``):
- Hancock, Ghoulish Mayor (front:n1 static +X/+X to other Zombies/Mutants per counter on Hancock)
- Harold and Bob, First Numens (front:n2 dies trigger returning as Aura enchanting Forest you control)
- HELIOS One (front:n3 sorcery-speed {3}, {T}, Pay X {E}, Sacrifice: destroy target nonland permanent MV X)
- Ian the Reckless (front:n1 attack trigger if modified, optional power damage to you and any target)
- Infesting Radroach (front:n3 combat damage rad counters; front:n4 graveyard mill return to hand)
- Jason Bright, Glowing Prophet (front:n1 Zombie/Mutant dies with power != base power, draw a card)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import re
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "sa-80"

RESIDUAL_CARDS: tuple[str, ...] = (
    "HELIOS One",
    "Hancock, Ghoulish Mayor",
    "Harold and Bob, First Numens",
    "Ian the Reckless",
    "Infesting Radroach",
    "Jason Bright, Glowing Prophet",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ()

FAMILY_CARDS: tuple[str, ...] = tuple(sorted((*RESIDUAL_CARDS, *ALREADY_EXACT_CARDS)))

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
_VALID_COLORS: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _non_negative_int(value: Any, field: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{field} must be a non-negative int")
    return value


def _int_value(value: Any, field: str) -> int:
    if type(value) is not int:
        raise ValueError(f"{field} must be an int")
    return value


def _has_zombie_or_mutant(subtypes: Iterable[str]) -> bool:
    normalized = {s.strip().casefold() for s in subtypes if isinstance(s, str)}
    return "zombie" in normalized or "mutant" in normalized


# ---------------------------------------------------------------------------
# 1. Hancock, Ghoulish Mayor ({2}{B})
# ---------------------------------------------------------------------------


def hancock_counter_count(counters: Mapping[str, int]) -> int:
    """Return the total number of counters of all kinds on Hancock."""
    total = 0
    for kind, amount in counters.items():
        _non_empty_str(kind, "counter kind")
        total += _non_negative_int(amount, f"counters[{kind!r}]")
    return total


@dataclass(frozen=True, slots=True)
class HancockStaticBonusResult:
    bonus_per_creature: int
    bonuses_by_id: dict[str, tuple[int, int]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "bonus_per_creature": self.bonus_per_creature,
            "bonuses_by_id": {k: list(v) for k, v in self.bonuses_by_id.items()},
        }


def apply_hancock_static_bonus(
    creatures: Sequence[Mapping[str, Any]],
    *,
    hancock_id: str,
    hancock_controller: str,
    hancock_counters: Mapping[str, int],
) -> HancockStaticBonusResult:
    """Compute +X/+X bonuses from Hancock's static ability (CR 613.4c).

    Per Scryfall ruling (2024-03-08): a creature that is both a Zombie and a Mutant
    gets +X/+X only once. Hancock itself is excluded ("Each other creature").
    """
    _non_empty_str(hancock_id, "hancock_id")
    _non_empty_str(hancock_controller, "hancock_controller")
    x = hancock_counter_count(hancock_counters)
    bonuses: dict[str, tuple[int, int]] = {}
    for creature in creatures:
        cid = _non_empty_str(creature.get("id"), "creature.id")
        if cid == hancock_id:
            continue
        if creature.get("controller") != hancock_controller:
            continue
        subtypes = creature.get("subtypes", ())
        if _has_zombie_or_mutant(subtypes):
            bonuses[cid] = (x, x)
    return HancockStaticBonusResult(bonus_per_creature=x, bonuses_by_id=bonuses)


# ---------------------------------------------------------------------------
# 2. Harold and Bob, First Numens ({2}{G})
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HaroldAndBobReturnResult:
    returned: bool
    reason: str
    enchanted_forest_id: str | None
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    abilities_lost: bool
    granted_enchant_ability: str | None
    granted_mana_ability: str | None
    controller: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "returned": self.returned,
            "reason": self.reason,
            "enchanted_forest_id": self.enchanted_forest_id,
            "types": list(self.types),
            "subtypes": list(self.subtypes),
            "abilities_lost": self.abilities_lost,
            "granted_enchant_ability": self.granted_enchant_ability,
            "granted_mana_ability": self.granted_mana_ability,
            "controller": self.controller,
        }


def resolve_harold_and_bob_dies(
    *,
    was_creature: bool,
    is_token: bool,
    controller: str,
    forest_candidates: Sequence[Mapping[str, Any]],
    chosen_forest_id: str | None = None,
) -> HaroldAndBobReturnResult:
    """Resolve Harold and Bob, First Numens's dies trigger (CR 303.4f, 603.6c).

    Per Scryfall rulings (2024-03-08):
    - Only triggers if it was a creature when it died.
    - A token copy cannot return from the graveyard.
    - If you control no legal Forest to enchant, it remains in its owner's graveyard.
    - The player who controlled it returns it and chooses a Forest they control.
    - It returns as an Aura enchantment with no other types/subtypes and loses all other
      abilities (retaining name, colors, and supertypes).
    """
    _non_empty_str(controller, "controller")
    if not was_creature:
        return HaroldAndBobReturnResult(
            False, "not_a_creature", None, (), (), False, None, None, controller
        )
    if is_token:
        return HaroldAndBobReturnResult(
            False, "token_cannot_return", None, (), (), False, None, None, controller
        )

    legal_forests: list[str] = []
    for perm in forest_candidates:
        pid = _non_empty_str(perm.get("id"), "forest.id")
        if perm.get("controller") != controller:
            continue
        subtypes = {s.strip().casefold() for s in perm.get("subtypes", ()) if isinstance(s, str)}
        if "forest" in subtypes:
            legal_forests.append(pid)

    if not legal_forests:
        return HaroldAndBobReturnResult(
            False, "no_legal_forest", None, (), (), False, None, None, controller
        )

    target_id = chosen_forest_id if chosen_forest_id is not None else legal_forests[0]
    if target_id not in legal_forests:
        raise ValueError(f"chosen_forest_id {target_id!r} is not a Forest controlled by {controller!r}")

    return HaroldAndBobReturnResult(
        returned=True,
        reason="returned_as_aura",
        enchanted_forest_id=target_id,
        types=("Enchantment",),
        subtypes=("Aura",),
        abilities_lost=True,
        granted_enchant_ability="Enchant Forest you control",
        granted_mana_ability="{T}: Add three mana of any one color. You get two rad counters.",
        controller=controller,
    )


@dataclass(frozen=True, slots=True)
class HaroldAndBobManaResult:
    color: str
    mana_added: int
    rad_counters_before: int
    rad_counters_after: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "color": self.color,
            "mana_added": self.mana_added,
            "rad_counters_before": self.rad_counters_before,
            "rad_counters_after": self.rad_counters_after,
        }


def resolve_harold_and_bob_enchanted_forest_mana(
    *,
    color: str,
    controller_rad_counters: int,
) -> HaroldAndBobManaResult:
    """Resolve the mana ability granted by Harold and Bob to its enchanted Forest."""
    normalized = color.strip().upper()
    if normalized not in _VALID_COLORS:
        raise ValueError(f"color must be one of {sorted(_VALID_COLORS)}")
    before = _non_negative_int(controller_rad_counters, "controller_rad_counters")
    return HaroldAndBobManaResult(
        color=normalized,
        mana_added=3,
        rad_counters_before=before,
        rad_counters_after=before + 2,
    )


# ---------------------------------------------------------------------------
# 3. HELIOS One (Land)
# ---------------------------------------------------------------------------


def permanent_mana_value(permanent: Mapping[str, Any]) -> int:
    """Compute a permanent's mana value on the battlefield (CR 202.3, 202.3e).

    Per Scryfall rulings (2024-03-08):
    - A token without a mana cost normally has mana value 0.
    - If a permanent has ``{X}`` in its mana cost, X is 0 when determining its mana value.
    """
    mana_cost = permanent.get("mana_cost")
    if isinstance(mana_cost, str):
        if not mana_cost.strip():
            return 0
        total = 0
        for sym in _MANA_SYMBOL_RE.findall(mana_cost):
            token = sym.strip().upper()
            if token in {"X", "Y", "Z"}:
                continue
            if token.isdigit():
                total += int(token)
            elif "/" in token:
                parts = [p.strip() for p in token.split("/")]
                numeric = [int(p) for p in parts if p.isdigit()]
                total += max(numeric) if numeric else 1
            else:
                total += 1
        return total
    if mana_cost is None and permanent.get("is_token"):
        return 0
    mv = permanent.get("mana_value")
    if type(mv) is int and mv >= 0:
        return mv
    raise ValueError("permanent must provide mana_cost, non-negative mana_value, or is_token=True")


@dataclass(frozen=True, slots=True)
class HeliosOneDestroyResult:
    energy_before: int
    energy_paid: int
    energy_after: int
    source_sacrificed: bool
    target_id: str
    target_destroyed: bool
    target_mana_value: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "energy_before": self.energy_before,
            "energy_paid": self.energy_paid,
            "energy_after": self.energy_after,
            "source_sacrificed": self.source_sacrificed,
            "target_id": self.target_id,
            "target_destroyed": self.target_destroyed,
            "target_mana_value": self.target_mana_value,
        }


def resolve_helios_one_destroy(
    *,
    controller_energy: int,
    announced_x: int,
    target_permanent: Mapping[str, Any],
    is_sorcery_timing: bool,
) -> HeliosOneDestroyResult:
    """Resolve HELIOS One's third activated ability (CR 202.3e, 602.5d, 701.7a)."""
    if not is_sorcery_timing:
        raise ValueError("HELIOS One's third ability can only be activated as a sorcery")
    energy = _non_negative_int(controller_energy, "controller_energy")
    x = _non_negative_int(announced_x, "announced_x")
    if x > energy:
        raise ValueError("cannot pay more energy counters than you have")
    types = {t.strip().casefold() for t in target_permanent.get("types", ()) if isinstance(t, str)}
    if "land" in types:
        raise ValueError("target must be a nonland permanent")
    mv = permanent_mana_value(target_permanent)
    if mv != x:
        raise ValueError(f"target mana value {mv} does not equal X={x}")
    tid = _non_empty_str(target_permanent.get("id"), "target_permanent.id")
    return HeliosOneDestroyResult(
        energy_before=energy,
        energy_paid=x,
        energy_after=energy - x,
        source_sacrificed=True,
        target_id=tid,
        target_destroyed=True,
        target_mana_value=mv,
    )


# ---------------------------------------------------------------------------
# 4. Ian the Reckless ({1}{R})
# ---------------------------------------------------------------------------


def is_creature_modified(
    *,
    equipment_count: int,
    controlled_aura_count: int,
    total_counter_count: int,
) -> bool:
    """Return True if a creature is modified (CR 700.9).

    Equipment attached to it, Auras *you control* attached to it, and counters on it
    are modifications. Opponent-controlled Auras do NOT count.
    """
    eq = _non_negative_int(equipment_count, "equipment_count")
    auras = _non_negative_int(controlled_aura_count, "controlled_aura_count")
    counters = _non_negative_int(total_counter_count, "total_counter_count")
    return (eq + auras + counters) > 0


@dataclass(frozen=True, slots=True)
class IanTheRecklessAttackResult:
    triggered: bool
    resolved: bool
    used_lki: bool
    damage_to_controller: int
    damage_to_target: int
    controller_id: str
    target_id: str | None
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "triggered": self.triggered,
            "resolved": self.resolved,
            "used_lki": self.used_lki,
            "damage_to_controller": self.damage_to_controller,
            "damage_to_target": self.damage_to_target,
            "controller_id": self.controller_id,
            "target_id": self.target_id,
            "reason": self.reason,
        }


def resolve_ian_the_reckless_attack(
    *,
    is_modified_on_attack: bool,
    is_modified_on_resolve_or_lki: bool,
    left_battlefield: bool,
    power_or_lki_power: int,
    choose_to_deal: bool,
    controller_id: str,
    target_id: str,
) -> IanTheRecklessAttackResult:
    """Resolve Ian the Reckless's attack trigger (CR 603.4, 608.2h, 700.9).

    Per Scryfall rulings (2024-03-08):
    - If not modified when attacking, the ability won't trigger at all.
    - If not modified on resolution (or when last on the battlefield), it won't resolve.
    - If it left the battlefield before resolution while modified, use its last known power.
    """
    _non_empty_str(controller_id, "controller_id")
    _non_empty_str(target_id, "target_id")
    power = _int_value(power_or_lki_power, "power_or_lki_power")
    if not is_modified_on_attack:
        return IanTheRecklessAttackResult(
            False, False, False, 0, 0, controller_id, None, "not_modified_on_attack"
        )
    if not is_modified_on_resolve_or_lki:
        return IanTheRecklessAttackResult(
            True, False, left_battlefield, 0, 0, controller_id, None, "not_modified_on_resolve"
        )
    if not choose_to_deal:
        return IanTheRecklessAttackResult(
            True, True, left_battlefield, 0, 0, controller_id, target_id, "declined_optional_damage"
        )
    dealt = max(0, power)
    return IanTheRecklessAttackResult(
        True,
        True,
        left_battlefield,
        dealt,
        dealt,
        controller_id,
        target_id,
        "damage_dealt",
    )


# ---------------------------------------------------------------------------
# 5. Infesting Radroach ({2}{B})
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RadroachCombatDamageResult:
    damaged_player: str
    rad_counters_added: int
    triggered: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "damaged_player": self.damaged_player,
            "rad_counters_added": self.rad_counters_added,
            "triggered": self.triggered,
        }


def resolve_radroach_combat_damage(
    *,
    damaged_player: str,
    damage_dealt: int,
) -> RadroachCombatDamageResult:
    """Resolve Infesting Radroach's combat damage trigger (CR 510.2, 725.1)."""
    _non_empty_str(damaged_player, "damaged_player")
    dmg = _non_negative_int(damage_dealt, "damage_dealt")
    return RadroachCombatDamageResult(
        damaged_player=damaged_player,
        rad_counters_added=dmg,
        triggered=dmg > 0,
    )


def should_radroach_graveyard_trigger(
    *,
    opponent_milled_cards: Sequence[Mapping[str, Any]],
    radroach_in_graveyard: bool,
    radroach_milled_in_same_batch: bool = False,
) -> bool:
    """Return True if Infesting Radroach triggers from an opponent's mill batch.

    Per Scryfall rulings (2024-03-08):
    - Cards milled all at once trigger once as long as at least one nonland card was milled.
    - If Infesting Radroach is milled at the same time an opponent mills a nonland card,
      Infesting Radroach's ability WILL trigger.
    """
    if not (radroach_in_graveyard or radroach_milled_in_same_batch):
        return False
    for card in opponent_milled_cards:
        types = {t.strip().casefold() for t in card.get("types", ()) if isinstance(t, str)}
        if "land" not in types:
            return True
    return False


@dataclass(frozen=True, slots=True)
class RadroachGraveyardReturnResult:
    triggered: bool
    returned_to_hand: bool
    destination_zone: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "triggered": self.triggered,
            "returned_to_hand": self.returned_to_hand,
            "destination_zone": self.destination_zone,
        }


def resolve_radroach_graveyard_return(
    *,
    triggered: bool,
    choose_to_return: bool,
) -> RadroachGraveyardReturnResult:
    """Resolve Infesting Radroach's optional graveyard-to-hand return."""
    if not triggered:
        return RadroachGraveyardReturnResult(False, False, "graveyard")
    if not choose_to_return:
        return RadroachGraveyardReturnResult(True, False, "graveyard")
    return RadroachGraveyardReturnResult(True, True, "hand")


# ---------------------------------------------------------------------------
# 6. Jason Bright, Glowing Prophet ({2}{U})
# ---------------------------------------------------------------------------


def effective_base_power(
    *,
    printed_power: int | None,
    cda_power: int | None = None,
    base_setting_power: int | None = None,
) -> int:
    """Determine a creature's base power (CR 208.4, 613.4b).

    Per Scryfall rulings (2024-03-08):
    - Characteristic-defining abilities (``*``) determine base power.
    - Effects that set power to a specific value override base power.
    - Effects that modify power without setting it (e.g. +1/+1 counters) do NOT change base power.
    """
    if base_setting_power is not None:
        return _int_value(base_setting_power, "base_setting_power")
    if cda_power is not None:
        return _int_value(cda_power, "cda_power")
    if printed_power is not None:
        return _int_value(printed_power, "printed_power")
    raise ValueError("one of printed_power, cda_power, or base_setting_power must be provided")


@dataclass(frozen=True, slots=True)
class JasonBrightDiesResult:
    triggered: bool
    cards_drawn: int
    current_power: int
    base_power: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "triggered": self.triggered,
            "cards_drawn": self.cards_drawn,
            "current_power": self.current_power,
            "base_power": self.base_power,
            "reason": self.reason,
        }


def resolve_jason_bright_dies(
    *,
    controller: str,
    creature_controller: str,
    subtypes: Iterable[str],
    current_power: int,
    base_power: int,
) -> JasonBrightDiesResult:
    """Resolve Jason Bright, Glowing Prophet's dies trigger (CR 208.4, 603.10a, 613.4)."""
    _non_empty_str(controller, "controller")
    _non_empty_str(creature_controller, "creature_controller")
    cur = _int_value(current_power, "current_power")
    base = _int_value(base_power, "base_power")
    if creature_controller != controller:
        return JasonBrightDiesResult(False, 0, cur, base, "not_controlled_by_you")
    if not _has_zombie_or_mutant(subtypes):
        return JasonBrightDiesResult(False, 0, cur, base, "not_zombie_or_mutant")
    if cur == base:
        return JasonBrightDiesResult(False, 0, cur, base, "power_equals_base_power")
    return JasonBrightDiesResult(True, 1, cur, base, "power_differs_from_base_power")


__all__ = [
    "ALREADY_EXACT_CARDS",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "RESIDUAL_CARDS",
    "HancockStaticBonusResult",
    "HaroldAndBobManaResult",
    "HaroldAndBobReturnResult",
    "HeliosOneDestroyResult",
    "IanTheRecklessAttackResult",
    "JasonBrightDiesResult",
    "RadroachCombatDamageResult",
    "RadroachGraveyardReturnResult",
    "apply_hancock_static_bonus",
    "effective_base_power",
    "hancock_counter_count",
    "is_creature_modified",
    "permanent_mana_value",
    "resolve_harold_and_bob_dies",
    "resolve_harold_and_bob_enchanted_forest_mana",
    "resolve_helios_one_destroy",
    "resolve_ian_the_reckless_attack",
    "resolve_jason_bright_dies",
    "resolve_radroach_combat_damage",
    "resolve_radroach_graveyard_return",
    "should_radroach_graveyard_trigger",
    "state_replay_hash",
]
