"""Typed, rulings-faithful helpers for Stage A ``sa-63`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Angelic Aberration** (``{5}{W}``, 4/4 Creature — Eldrazi Angel):
  Devoid and ``Flying, vigilance`` are already compiled ``exact=True``.
  ETB trigger: ``When this creature enters, sacrifice any number of creatures each
  with base power or toughness 1 or less. Create that many 4/4 colorless Eldrazi
  Angel creature tokens with flying and vigilance.``
- **Aurora Shifter** (``{1}{U}``, 1/3 Creature — Shapeshifter):
  Combat-damage energy trigger is already compiled ``exact=True``.
  Beginning-of-combat trigger: ``At the beginning of combat on your turn, you may
  pay {E}{E}. When you do, this creature becomes a copy of another target creature
  you control, except it has this ability and "Whenever this creature deals combat
  damage to a player, you get that many {E}."``
- **Benthic Anomaly** (``{6}{U}``, 7/8 Creature — Eldrazi Serpent):
  Devoid is already compiled ``exact=True``.
  Cast trigger: ``When you cast this spell, for each opponent, choose a creature
  that player controls. Create a token that's a copy of one of those creatures,
  except its power is equal to the total power of those creatures, its toughness is
  equal to the total toughness of those creatures, and it's a colorless Eldrazi
  creature.``
- **Bismuth Mindrender** (``{3}{B}``, 4/3 Creature — Eldrazi):
  Devoid and ``Menace`` are already compiled ``exact=True``.
  Combat-damage trigger: ``Whenever this creature deals combat damage to a player,
  that player exiles cards from the top of their library until they exile a nonland
  card. You may cast that card by paying life equal to the spell's mana value rather
  than paying its mana cost.``
- **Blaster Hulk** (``{6}{R}{R}``, 8/8 Artifact Creature — Pirate):
  ``Haste`` is already compiled ``exact=True``.
  Static: ``This spell costs {1} less to cast for each {E} (energy counter) you've
  paid or lost this turn.``
  Attack trigger: ``Whenever this creature attacks, you get {E}{E}, then you may pay
  eight {E}. When you do, this creature deals 8 damage divided as you choose among
  up to eight targets.``
- **Coram, the Undertaker** (``{1}{B}{R}{G}``, 0/5 Legendary Creature — Human Warrior):
  Attack mill trigger is already compiled ``exact=True``.
  Static 1: ``Coram gets +X/+0, where X is the greatest power among creature cards
  in all graveyards.``
  Static 2: ``During each of your turns, you may play a land and cast a spell from
  among cards in graveyards that were put there from libraries this turn.``

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-63"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Angelic Aberration",
    "Aurora Shifter",
    "Benthic Anomaly",
    "Bismuth Mindrender",
    "Blaster Hulk",
    "Coram, the Undertaker",
)

CAPABILITY_ANGELIC_ABERRATION_ETB = (
    "trigger.etb.sacrifice_base_pt_lte_one_create_eldrazi_angel_tokens"
)
CAPABILITY_AURORA_SHIFTER_COPY = (
    "trigger.begin_combat.pay_two_energy_reflexive_copy_retaining_energy_abilities"
)
CAPABILITY_BENTHIC_ANOMALY_CAST = (
    "trigger.cast.each_opponent_creature_total_pt_colorless_eldrazi_copy_token"
)
CAPABILITY_BISMUTH_MINDRENDER_HIT = (
    "trigger.combat_damage.exile_until_nonland_free_cast_pay_life_mv"
)
CAPABILITY_BLASTER_HULK_COST = (
    "static.cost_reduction.generic_per_energy_paid_or_lost_this_turn"
)
CAPABILITY_BLASTER_HULK_ATTACK = (
    "trigger.attack.gain_two_energy_reflexive_pay_eight_divided_eight_damage"
)
CAPABILITY_CORAM_PT = (
    "static.power_toughness.greatest_power_in_all_graveyards"
)
CAPABILITY_CORAM_PERMISSION = (
    "static.permission.play_land_and_cast_spell_from_graveyards_milled_this_turn"
)

AURORA_ENERGY_COST = 2
BLASTER_ENERGY_GAIN = 2
BLASTER_ENERGY_COST = 8
BLASTER_DAMAGE_TOTAL = 8
BLASTER_MAX_TARGETS = 8
BLASTER_BASE_GENERIC_COST = 6
BLASTER_COLORED_COST = "{R}{R}"

AURORA_BEGIN_COMBAT_ABILITY = (
    'At the beginning of combat on your turn, you may pay {E}{E}. When you do, '
    'this creature becomes a copy of another target creature you control, except '
    'it has this ability and "Whenever this creature deals combat damage to a '
    'player, you get that many {E}."'
)
AURORA_COMBAT_ENERGY_ABILITY = (
    "Whenever this creature deals combat damage to a player, you get that many {E}."
)


# ---------------------------------------------------------------------------
# 1. Angelic Aberration
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AberrationCreature:
    """Creature snapshot for Angelic Aberration's base P/T sacrifice check."""

    ref: str
    controller: str
    base_power: int
    base_toughness: int
    bonus_power: int = 0
    bonus_toughness: int = 0
    is_creature: bool = True


@dataclass(frozen=True, slots=True)
class EldraziAngelToken:
    """4/4 colorless Eldrazi Angel creature token with flying and vigilance."""

    controller: str
    name: str = "Eldrazi Angel"
    power: int = 4
    toughness: int = 4
    colors: frozenset[str] = frozenset()
    card_types: frozenset[str] = frozenset({"creature"})
    subtypes: frozenset[str] = frozenset({"eldrazi", "angel"})
    keywords: frozenset[str] = frozenset({"flying", "vigilance"})


@dataclass(frozen=True, slots=True)
class AngelicAberrationResult:
    sacrificed_refs: tuple[str, ...]
    created_tokens: tuple[EldraziAngelToken, ...]


def is_angelic_aberration_sacrifice_eligible(
    creature: AberrationCreature,
    *,
    controller: str,
) -> bool:
    """Return True if *creature* is controlled by *controller* and has base P or T <= 1.

    Per Scryfall rulings (2024-06-07), non-setting bonuses (counters, anthems,
    pump spells) are NOT included when determining base power or toughness;
    printed P/T, token P/T, Layer 7b set P/T, and CDAs are already reflected
    in ``base_power`` / ``base_toughness``.
    """
    if not creature.is_creature or creature.controller != controller:
        return False
    return creature.base_power <= 1 or creature.base_toughness <= 1


def resolve_angelic_aberration_etb(
    *,
    controller: str,
    creatures: Sequence[AberrationCreature],
    chosen_refs: Sequence[str],
) -> AngelicAberrationResult:
    """Resolve Angelic Aberration's ETB sacrifice-and-create-tokens trigger."""
    by_ref = {c.ref: c for c in creatures}
    seen: set[str] = set()
    sacrificed: list[str] = []
    for ref in chosen_refs:
        if ref in seen:
            raise GameRuleError(f"Duplicate sacrifice choice for Angelic Aberration: {ref}")
        seen.add(ref)
        creature = by_ref.get(ref)
        if creature is None:
            raise GameRuleError(f"Unknown creature ref for Angelic Aberration: {ref}")
        if not is_angelic_aberration_sacrifice_eligible(creature, controller=controller):
            raise GameRuleError(
                f"Creature {ref} is not eligible (must be controlled with base P or T <= 1)"
            )
        sacrificed.append(ref)
    tokens = tuple(EldraziAngelToken(controller=controller) for _ in sacrificed)
    return AngelicAberrationResult(
        sacrificed_refs=tuple(sacrificed),
        created_tokens=tokens,
    )


# ---------------------------------------------------------------------------
# 2. Aurora Shifter
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CopiableCreature:
    """Copiable values of a creature permanent (CR 707.2)."""

    ref: str
    name: str
    controller: str
    mana_cost: str
    supertypes: frozenset[str]
    card_types: frozenset[str]
    subtypes: frozenset[str]
    colors: frozenset[str]
    power: int
    toughness: int
    keywords: frozenset[str] = frozenset()
    abilities: tuple[str, ...] = ()
    is_token: bool = False
    is_tapped: bool = False
    counters: Mapping[str, int] = None  # type: ignore[assignment]
    attached_refs: tuple[str, ...] = ()
    copy_override: CopiableCreature | None = None

    def effective_copiable(self) -> CopiableCreature:
        """Follow copy layers to the underlying copiable object (CR 707.3)."""
        current = self
        seen: set[str] = set()
        while current.copy_override is not None and current.ref not in seen:
            seen.add(current.ref)
            current = current.copy_override
        return current


@dataclass(frozen=True, slots=True)
class AuroraShifterResult:
    paid_energy: int
    remaining_energy: int
    reflexive_triggered: bool
    resolved: bool
    new_copiable_values: Mapping[str, Any] | None
    etb_triggers_fired: bool = False


def resolve_aurora_shifter_trigger(
    *,
    source_ref: str,
    controller: str,
    available_energy: int,
    pay_energy: bool,
    target: CopiableCreature | None,
    target_still_legal: bool = True,
) -> AuroraShifterResult:
    """Resolve Aurora Shifter's beginning-of-combat trigger and reflexive copy.

    Per Scryfall rulings (2024-06-07):
    - Player may pay {E}{E} once (cannot pay more than available, cannot multiply).
    - Paying {E}{E} puts a reflexive trigger on the stack targeting another creature
      you control.
    - Becoming a copy uses copiable values only (no tapped state, counters, or
      attachments; X in mana cost is 0) and retains both Aurora Shifter abilities.
    - Does NOT trigger ETB abilities.
    """
    if available_energy < 0:
        raise GameRuleError("Energy count cannot be negative")
    if not pay_energy:
        return AuroraShifterResult(
            paid_energy=0,
            remaining_energy=available_energy,
            reflexive_triggered=False,
            resolved=False,
            new_copiable_values=None,
            etb_triggers_fired=False,
        )
    if available_energy < AURORA_ENERGY_COST:
        raise GameRuleError("Insufficient energy counters to pay {E}{E}")
    remaining = available_energy - AURORA_ENERGY_COST
    if target is None or not target_still_legal:
        return AuroraShifterResult(
            paid_energy=AURORA_ENERGY_COST,
            remaining_energy=remaining,
            reflexive_triggered=True,
            resolved=False,
            new_copiable_values=None,
            etb_triggers_fired=False,
        )
    if target.ref == source_ref:
        raise GameRuleError("Aurora Shifter must target another creature you control")
    if target.controller != controller:
        raise GameRuleError("Aurora Shifter must target a creature you control")
    base = target.effective_copiable()
    retained = tuple(
        dict.fromkeys(
            (*base.abilities, AURORA_BEGIN_COMBAT_ABILITY, AURORA_COMBAT_ENERGY_ABILITY)
        )
    )
    copiable = {
        "name": base.name,
        "mana_cost": base.mana_cost,
        "x_value": 0 if "X" in base.mana_cost else None,
        "supertypes": base.supertypes,
        "card_types": base.card_types,
        "subtypes": base.subtypes,
        "colors": base.colors,
        "power": base.power,
        "toughness": base.toughness,
        "keywords": base.keywords,
        "abilities": retained,
        "is_tapped": False,
        "counters": {},
        "attached_refs": (),
    }
    return AuroraShifterResult(
        paid_energy=AURORA_ENERGY_COST,
        remaining_energy=remaining,
        reflexive_triggered=True,
        resolved=True,
        new_copiable_values=copiable,
        etb_triggers_fired=False,
    )


# ---------------------------------------------------------------------------
# 3. Benthic Anomaly
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BenthicAnomalyResult:
    created_token: Mapping[str, Any] | None
    chosen_refs: tuple[str, ...]
    total_power: int
    total_toughness: int
    resolved_after_source_countered: bool


def resolve_benthic_anomaly_cast_trigger(
    *,
    controller: str,
    opponents_in_order: Sequence[str],
    chosen_by_opponent: Mapping[str, CopiableCreature],
    copy_base_opponent: str | None,
    source_countered: bool = False,
) -> BenthicAnomalyResult:
    """Resolve Benthic Anomaly's cast trigger.

    Per Scryfall rulings (2024-06-07):
    - Trigger resolves independently even if Benthic Anomaly is countered.
    - For each opponent with a creature, choose one creature they control.
    - Token copies copiable values of one chosen creature, except:
      power = total power of chosen creatures, toughness = total toughness of
      chosen creatures, colorless, card types = {'creature'} (retaining
      supertypes), subtypes = {'eldrazi'}.
    - ETB abilities of the copied creature trigger normally when the token enters.
    """
    chosen_list: list[CopiableCreature] = []
    for opp in opponents_in_order:
        if opp == controller:
            raise GameRuleError(f"Controller {controller} cannot be an opponent")
        creature = chosen_by_opponent.get(opp)
        if creature is None:
            continue
        if creature.controller != opp:
            raise GameRuleError(
                f"Chosen creature {creature.ref} is not controlled by opponent {opp}"
            )
        chosen_list.append(creature)
    if not chosen_list:
        return BenthicAnomalyResult(
            created_token=None,
            chosen_refs=(),
            total_power=0,
            total_toughness=0,
            resolved_after_source_countered=source_countered,
        )
    if copy_base_opponent is None or copy_base_opponent not in chosen_by_opponent:
        raise GameRuleError("Copy base must be one of the chosen opponent creatures")
    base_creature = chosen_by_opponent[copy_base_opponent].effective_copiable()
    total_power = sum(c.power for c in chosen_list)
    total_toughness = sum(c.toughness for c in chosen_list)
    token = {
        "name": base_creature.name,
        "controller": controller,
        "mana_cost": base_creature.mana_cost,
        "x_value": 0 if "X" in base_creature.mana_cost else None,
        "supertypes": base_creature.supertypes,
        "card_types": frozenset({"creature"}),
        "subtypes": frozenset({"eldrazi"}),
        "colors": frozenset(),
        "power": total_power,
        "toughness": total_toughness,
        "keywords": base_creature.keywords,
        "abilities": base_creature.abilities,
        "is_token": True,
        "is_tapped": False,
        "counters": {},
        "attached_refs": (),
        "triggers_etb": True,
    }
    return BenthicAnomalyResult(
        created_token=token,
        chosen_refs=tuple(c.ref for c in chosen_list),
        total_power=total_power,
        total_toughness=total_toughness,
        resolved_after_source_countered=source_countered,
    )


# ---------------------------------------------------------------------------
# 4. Bismuth Mindrender
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LibraryCard:
    ref: str
    name: str
    is_land: bool
    mana_value: int
    has_x_in_cost: bool = False


@dataclass(frozen=True, slots=True)
class BismuthMindrenderResult:
    exiled_refs: tuple[str, ...]
    hit_nonland_ref: str | None
    cast_from_exile: bool
    life_paid: int
    remaining_life: int
    ignored_timing_restrictions: bool
    x_forced_zero: bool
    left_in_exile: bool


def resolve_bismuth_mindrender_trigger(
    *,
    library_top_first: Sequence[LibraryCard],
    controller_life: int,
    choose_to_cast: bool,
    using_other_alt_cost: bool = False,
) -> BismuthMindrenderResult:
    """Resolve Bismuth Mindrender's combat-damage trigger.

    Per Scryfall rulings (2024-06-07):
    - Exile cards from top of damaged player's library until a nonland card.
    - Optionally cast that card immediately (ignoring type timing restrictions)
      by paying life equal to its mana value rather than paying its mana cost.
    - Cannot combine with other alternative costs. If the spell has {X}, X is 0.
    - If not cast, the card stays in exile.
    """
    exiled: list[str] = []
    hit: LibraryCard | None = None
    for card in library_top_first:
        exiled.append(card.ref)
        if not card.is_land:
            hit = card
            break
    if hit is None:
        return BismuthMindrenderResult(
            exiled_refs=tuple(exiled),
            hit_nonland_ref=None,
            cast_from_exile=False,
            life_paid=0,
            remaining_life=controller_life,
            ignored_timing_restrictions=False,
            x_forced_zero=False,
            left_in_exile=bool(exiled),
        )
    if not choose_to_cast:
        return BismuthMindrenderResult(
            exiled_refs=tuple(exiled),
            hit_nonland_ref=hit.ref,
            cast_from_exile=False,
            life_paid=0,
            remaining_life=controller_life,
            ignored_timing_restrictions=False,
            x_forced_zero=hit.has_x_in_cost,
            left_in_exile=True,
        )
    if using_other_alt_cost:
        raise GameRuleError(
            "Cannot combine Bismuth Mindrender's alternative cost with another alternative cost"
        )
    life_cost = max(0, hit.mana_value)
    if controller_life < life_cost:
        raise GameRuleError(
            f"Insufficient life ({controller_life}) to pay mana value {life_cost}"
        )
    return BismuthMindrenderResult(
        exiled_refs=tuple(exiled),
        hit_nonland_ref=hit.ref,
        cast_from_exile=True,
        life_paid=life_cost,
        remaining_life=controller_life - life_cost,
        ignored_timing_restrictions=True,
        x_forced_zero=hit.has_x_in_cost,
        left_in_exile=False,
    )


# ---------------------------------------------------------------------------
# 5. Blaster Hulk
# ---------------------------------------------------------------------------


def compute_blaster_hulk_cast_cost(*, energy_paid_or_lost_this_turn: int) -> tuple[int, str]:
    """Return ``(reduced_generic, colored_cost)`` for Blaster Hulk.

    Reduces only the generic portion ``{6}`` by 1 for each ``{E}`` paid or lost
    this turn; never reduces ``{R}{R}``.
    """
    if energy_paid_or_lost_this_turn < 0:
        raise GameRuleError("Energy paid or lost this turn cannot be negative")
    reduced = max(0, BLASTER_BASE_GENERIC_COST - energy_paid_or_lost_this_turn)
    return reduced, BLASTER_COLORED_COST


@dataclass(frozen=True, slots=True)
class BlasterHulkAttackResult:
    energy_after_gain: int
    paid_energy: int
    remaining_energy: int
    reflexive_triggered: bool
    resolved: bool
    damage_dealt: Mapping[str, int]
    lost_damage: int


def resolve_blaster_hulk_attack_trigger(
    *,
    starting_energy: int,
    pay_eight: bool,
    damage_division: Mapping[str, int] = (),  # type: ignore[assignment]
    illegal_targets: Iterable[str] = (),
) -> BlasterHulkAttackResult:
    """Resolve Blaster Hulk's attack trigger and reflexive divided damage trigger.

    Per Scryfall rulings (2024-06-07):
    - Gain {E}{E} first, then may pay eight {E}.
    - Paying triggers a reflexive ability where targets (up to 8) and division
      of exactly 8 damage (at least 1 per target) are chosen.
    - If some targets become illegal on resolution, their assigned damage is lost
      (not redistributed). If all targets are illegal, the ability doesn't resolve.
    """
    if starting_energy < 0:
        raise GameRuleError("Starting energy cannot be negative")
    after_gain = starting_energy + BLASTER_ENERGY_GAIN
    if not pay_eight:
        return BlasterHulkAttackResult(
            energy_after_gain=after_gain,
            paid_energy=0,
            remaining_energy=after_gain,
            reflexive_triggered=False,
            resolved=False,
            damage_dealt={},
            lost_damage=0,
        )
    if after_gain < BLASTER_ENERGY_COST:
        raise GameRuleError("Insufficient energy counters to pay eight {E}")
    remaining = after_gain - BLASTER_ENERGY_COST
    division = dict(damage_division)
    if len(division) > BLASTER_MAX_TARGETS:
        raise GameRuleError(
            f"Blaster Hulk can divide damage among at most {BLASTER_MAX_TARGETS} targets"
        )
    if division:
        for target_ref, amount in division.items():
            if amount < 1:
                raise GameRuleError(
                    f"Each chosen target must receive at least 1 damage ({target_ref}: {amount})"
                )
        total = sum(division.values())
        if total != BLASTER_DAMAGE_TOTAL:
            raise GameRuleError(
                f"Blaster Hulk damage division must total {BLASTER_DAMAGE_TOTAL}, got {total}"
            )
    illegal = frozenset(illegal_targets)
    if division and all(ref in illegal for ref in division):
        return BlasterHulkAttackResult(
            energy_after_gain=after_gain,
            paid_energy=BLASTER_ENERGY_COST,
            remaining_energy=remaining,
            reflexive_triggered=True,
            resolved=False,
            damage_dealt={},
            lost_damage=BLASTER_DAMAGE_TOTAL,
        )
    dealt = {ref: amt for ref, amt in division.items() if ref not in illegal}
    lost = sum(amt for ref, amt in division.items() if ref in illegal)
    return BlasterHulkAttackResult(
        energy_after_gain=after_gain,
        paid_energy=BLASTER_ENERGY_COST,
        remaining_energy=remaining,
        reflexive_triggered=True,
        resolved=True,
        damage_dealt=dealt,
        lost_damage=lost,
    )


# ---------------------------------------------------------------------------
# 6. Coram, the Undertaker
# ---------------------------------------------------------------------------


def compute_coram_power(
    *,
    zone: str,
    graveyard_creature_powers: Sequence[int],
    base_power: int = 0,
) -> int:
    """Return Coram, the Undertaker's effective power.

    Per Scryfall rulings (2024-06-07):
    - First ability applies only on the battlefield; in all other zones, power is 0.
    - X is the greatest power among creature cards in ALL graveyards (0 if none).
    """
    if zone != "battlefield":
        return 0
    if not graveyard_creature_powers:
        return base_power
    greatest = max(0, max(graveyard_creature_powers))
    return base_power + greatest


@dataclass(frozen=True, slots=True)
class CoramGraveyardCard:
    ref: str
    card_types: frozenset[str]
    put_from_library_this_turn: bool
    in_graveyard: bool = True


@dataclass(frozen=True, slots=True)
class CoramPermissionState:
    coram_instance_id: str
    land_used_this_turn: bool = False
    spell_used_this_turn: bool = False


def can_play_with_coram(
    *,
    card: CoramGraveyardCard,
    is_your_turn: bool,
    state: CoramPermissionState,
    action: str,
) -> bool:
    """Check whether *card* may be played/cast using *state*'s Coram permission.

    Per Scryfall rulings (2024-06-07):
    - Only during your turn, only cards currently in a graveyard that were put
      there from a library this turn.
    - One land and one spell per turn per Coram instance; using another permission
      does not consume Coram's allowance, and a new Coram instance grants a fresh one.
    """
    if not is_your_turn or not card.in_graveyard or not card.put_from_library_this_turn:
        return False
    is_land = "land" in card.card_types
    if action == "play_land":
        return is_land and not state.land_used_this_turn
    if action == "cast_spell":
        return not is_land and not state.spell_used_this_turn
    raise GameRuleError(f"Unknown Coram action: {action}")


def consume_coram_permission(
    state: CoramPermissionState,
    *,
    action: str,
) -> CoramPermissionState:
    """Return an updated ``CoramPermissionState`` after using Coram's permission."""
    if action == "play_land":
        if state.land_used_this_turn:
            raise GameRuleError("Coram land play permission already used this turn")
        return CoramPermissionState(
            coram_instance_id=state.coram_instance_id,
            land_used_this_turn=True,
            spell_used_this_turn=state.spell_used_this_turn,
        )
    if action == "cast_spell":
        if state.spell_used_this_turn:
            raise GameRuleError("Coram spell cast permission already used this turn")
        return CoramPermissionState(
            coram_instance_id=state.coram_instance_id,
            land_used_this_turn=state.land_used_this_turn,
            spell_used_this_turn=True,
        )
    raise GameRuleError(f"Unknown Coram action: {action}")


__all__ = [
    "AURORA_BEGIN_COMBAT_ABILITY",
    "AURORA_COMBAT_ENERGY_ABILITY",
    "AURORA_ENERGY_COST",
    "BLASTER_BASE_GENERIC_COST",
    "BLASTER_COLORED_COST",
    "BLASTER_DAMAGE_TOTAL",
    "BLASTER_ENERGY_COST",
    "BLASTER_ENERGY_GAIN",
    "BLASTER_MAX_TARGETS",
    "CAPABILITY_ANGELIC_ABERRATION_ETB",
    "CAPABILITY_AURORA_SHIFTER_COPY",
    "CAPABILITY_BENTHIC_ANOMALY_CAST",
    "CAPABILITY_BISMUTH_MINDRENDER_HIT",
    "CAPABILITY_BLASTER_HULK_ATTACK",
    "CAPABILITY_BLASTER_HULK_COST",
    "CAPABILITY_CORAM_PERMISSION",
    "CAPABILITY_CORAM_PT",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "SCHEMA_VERSION",
    "AberrationCreature",
    "AngelicAberrationResult",
    "AuroraShifterResult",
    "BenthicAnomalyResult",
    "BismuthMindrenderResult",
    "BlasterHulkAttackResult",
    "CopiableCreature",
    "CoramGraveyardCard",
    "CoramPermissionState",
    "EldraziAngelToken",
    "LibraryCard",
    "can_play_with_coram",
    "compute_blaster_hulk_cast_cost",
    "compute_coram_power",
    "consume_coram_permission",
    "is_angelic_aberration_sacrifice_eligible",
    "resolve_angelic_aberration_etb",
    "resolve_aurora_shifter_trigger",
    "resolve_benthic_anomaly_cast_trigger",
    "resolve_bismuth_mindrender_trigger",
    "resolve_blaster_hulk_attack_trigger",
]
