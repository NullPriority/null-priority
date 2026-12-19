"""Typed, rulings-faithful helpers for Stage A ``sa-66`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Jolted Awake** (``{W}``, Sorcery):
  ``Cycling {2}`` (``front:n2``) is already compiled ``exact=True`` by baseline.
  Spell effect: ``Choose up to one target artifact or creature card in your graveyard.
  You get {E}{E} (two energy counters). Then you may pay an amount of {E} equal to that
  card's mana value. If you do, return it from your graveyard to the battlefield.``
- **Kozilek's Return** (``{2}{R}``, Instant):
  ``Devoid`` (``front:n1:devoid``) and the 2-damage sweep (``front:n2``) are already
  compiled ``exact=True`` by baseline.
  Graveyard trigger: ``Whenever you cast an Eldrazi creature spell with mana value 7 or
  greater, you may exile this card from your graveyard. If you do, this card deals 5
  damage to each creature.``
- **Localized Destruction** (``{3}{W}{W}``, Sorcery):
  ``Destroy all creatures.`` (``front:n2``) is already compiled ``exact=True`` by baseline.
  Spell effect: ``You get {E} (an energy counter), then you may pay one or more {E}. If
  you do, each creature you control with power equal to the amount of {E} paid this way
  gains indestructible until end of turn.``
- **March from Velis Vel** (``{2}{U}``, Sorcery):
  ``Flashback {4}{U}`` (``front:n2``) is already compiled ``exact=True`` by baseline.
  Spell effect: ``Choose a nonbasic land type. Each land you control of that type becomes
  a copy of target creature you control until end of turn and gains haste until end of
  turn.``
- **Mutated Cultist** (``{2}{B}``, 1/3 Creature — Eldrazi Horror):
  ``Devoid`` (``front:n1:devoid``) and ``Deathtouch`` (``front:n3``) are already compiled
  ``exact=True`` by baseline.
  Cast trigger: ``When you cast this spell, remove all counters from up to one target
  permanent or opponent. The next spell you cast this turn costs {1} less to cast for
  each counter removed this way.``
- **Omo, Queen of Vesuva** (``{2}{G/U}``, 1/5 Legendary Creature — Shapeshifter Noble):
  Trigger: ``Whenever Omo enters or attacks, put an everything counter on each of up to
  one target land and up to one target creature.``
  Static 1: ``Each land with an everything counter on it is every land type in addition
  to its other types.``
  Static 2: ``Each nonland creature with an everything counter on it is every creature
  type.``

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-66"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Jolted Awake",
    "Kozilek's Return",
    "Localized Destruction",
    "March from Velis Vel",
    "Mutated Cultist",
    "Omo, Queen of Vesuva",
)

CAPABILITY_JOLTED_AWAKE = "spell.energy.jolted_awake_get_two_pay_mv_reanimate"
CAPABILITY_KOZILEKS_RETURN = "trigger.graveyard.eldrazi_mv7_exile_deal_5_each_creature"
CAPABILITY_LOCALIZED_DESTRUCTION = (
    "spell.energy.localized_destruction_pay_power_indestructible"
)
CAPABILITY_MARCH_FROM_VELIS_VEL = (
    "spell.copy.nonbasic_land_type_becomes_creature_copy_haste"
)
CAPABILITY_MUTATED_CULTIST = "trigger.cast.remove_all_counters_reduce_next_spell_cost"
CAPABILITY_OMO_TRIGGER = "trigger.etb_or_attack.everything_counter_land_and_creature"
CAPABILITY_OMO_LAND_STATIC = "static.everything_counter.lands_are_every_land_type"
CAPABILITY_OMO_CREATURE_STATIC = (
    "static.everything_counter.nonland_creatures_are_every_creature_type"
)

BASIC_LAND_TYPES: frozenset[str] = frozenset(
    {"plains", "island", "swamp", "mountain", "forest"}
)
EVERYTHING_COUNTER_KIND = "everything"
JOLTED_AWAKE_ENERGY_GAIN = 2
KOZILEKS_RETURN_MIN_MV = 7
KOZILEKS_RETURN_DAMAGE = 5
LOCALIZED_DESTRUCTION_ENERGY_GAIN = 1


def _norm_set(values: Iterable[str]) -> frozenset[str]:
    return frozenset(
        item.strip().casefold()
        for item in values
        if isinstance(item, str) and item.strip()
    )


# ---------------------------------------------------------------------------
# 1. Jolted Awake
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class JoltedAwakeResolution:
    """Result of resolving Jolted Awake's spell ability."""

    fizzled: bool
    energy_after: int
    energy_paid: int
    returned_card_id: str | None


def resolve_jolted_awake(
    *,
    starting_energy: int,
    target_card_id: str | None,
    target_is_legal: bool,
    target_card_types: Iterable[str],
    target_mana_value: int | None,
    pay_energy: bool,
) -> JoltedAwakeResolution:
    """Resolve Jolted Awake per CR 608.2b, 118.12, 122.1, and 202.3e.

    - If a target was chosen and is no longer legal, the spell fizzles: no ``{E}`` is
      gained and nothing can be paid or returned.
    - If no target was chosen (``target_card_id is None``), the controller still gets
      ``{E}{E}`` and cannot pay to return anything.
    - ``target_mana_value`` treats ``{X}`` in a graveyard card's mana cost as ``0``.
    - If ``pay_energy`` is True and the controller has enough ``{E}``, pays that exact
      amount and returns the card from graveyard to battlefield.
    """
    if starting_energy < 0:
        raise GameRuleError("Energy counter total cannot be negative.")
    if target_card_id is not None:
        norm_types = _norm_set(target_card_types)
        if not target_is_legal or not (norm_types & {"artifact", "creature"}):
            return JoltedAwakeResolution(
                fizzled=True,
                energy_after=starting_energy,
                energy_paid=0,
                returned_card_id=None,
            )
    energy_after = starting_energy + JOLTED_AWAKE_ENERGY_GAIN
    if target_card_id is None:
        return JoltedAwakeResolution(
            fizzled=False,
            energy_after=energy_after,
            energy_paid=0,
            returned_card_id=None,
        )
    if target_mana_value is None or target_mana_value < 0:
        raise GameRuleError("Target card mana value must be a non-negative integer.")
    if pay_energy and energy_after >= target_mana_value:
        return JoltedAwakeResolution(
            fizzled=False,
            energy_after=energy_after - target_mana_value,
            energy_paid=target_mana_value,
            returned_card_id=target_card_id,
        )
    return JoltedAwakeResolution(
        fizzled=False,
        energy_after=energy_after,
        energy_paid=0,
        returned_card_id=None,
    )


# ---------------------------------------------------------------------------
# 2. Kozilek's Return (graveyard trigger)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KozileksReturnTriggerResult:
    """Result of resolving Kozilek's Return's graveyard triggered ability."""

    exiled: bool
    source_zone_after: str
    damage_to_each_creature: int
    is_spell_cast: bool


def should_trigger_kozileks_return(
    *,
    source_zone: str,
    caster: str,
    source_controller: str,
    spell_types: Iterable[str],
    spell_subtypes: Iterable[str],
    spell_mana_value: int,
) -> bool:
    """Return True iff Kozilek's Return's graveyard ability triggers."""
    if source_zone.strip().casefold() != "graveyard":
        return False
    if caster != source_controller:
        return False
    types = _norm_set(spell_types)
    subtypes = _norm_set(spell_subtypes)
    return (
        "creature" in types
        and "eldrazi" in subtypes
        and spell_mana_value >= KOZILEKS_RETURN_MIN_MV
    )


def resolve_kozileks_return_trigger(
    *,
    source_in_graveyard: bool,
    exile_card: bool,
) -> KozileksReturnTriggerResult:
    """Resolve Kozilek's Return's optional graveyard exile damage trigger.

    Per Scryfall rulings (2016-01-22), exiling Kozilek's Return is not casting a spell
    and resolves before the triggering Eldrazi creature spell resolves.
    """
    if not source_in_graveyard or not exile_card:
        return KozileksReturnTriggerResult(
            exiled=False,
            source_zone_after="graveyard" if source_in_graveyard else "other",
            damage_to_each_creature=0,
            is_spell_cast=False,
        )
    return KozileksReturnTriggerResult(
        exiled=True,
        source_zone_after="exile",
        damage_to_each_creature=KOZILEKS_RETURN_DAMAGE,
        is_spell_cast=False,
    )


# ---------------------------------------------------------------------------
# 3. Localized Destruction
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LocalizedDestructionEnergyResult:
    """Result of the energy portion of Localized Destruction before board wipe."""

    energy_after: int
    energy_paid: int
    indestructible_creature_ids: tuple[str, ...]


def resolve_localized_destruction_energy(
    *,
    starting_energy: int,
    pay_amount: int,
    controlled_creatures: Mapping[str, int],
) -> LocalizedDestructionEnergyResult:
    """Resolve Localized Destruction's energy gain, optional payment, and indestructible grant.

    - Controller always gains 1 ``{E}``.
    - ``pay_amount == 0`` means declining to pay.
    - Paying ``pay_amount >= 1`` requires ``pay_amount <= starting_energy + 1``.
    - Each creature you control with power exactly equal to ``pay_amount`` gains
      indestructible until end of turn.
    """
    if starting_energy < 0:
        raise GameRuleError("Energy counter total cannot be negative.")
    if pay_amount < 0:
        raise GameRuleError("Energy payment cannot be negative.")
    energy_after_gain = starting_energy + LOCALIZED_DESTRUCTION_ENERGY_GAIN
    if pay_amount > energy_after_gain:
        raise GameRuleError("Cannot pay more energy counters than available.")
    if pay_amount == 0:
        return LocalizedDestructionEnergyResult(
            energy_after=energy_after_gain,
            energy_paid=0,
            indestructible_creature_ids=(),
        )
    granted = tuple(
        sorted(
            creature_id
            for creature_id, power in controlled_creatures.items()
            if power == pay_amount
        )
    )
    return LocalizedDestructionEnergyResult(
        energy_after=energy_after_gain - pay_amount,
        energy_paid=pay_amount,
        indestructible_creature_ids=granted,
    )


# ---------------------------------------------------------------------------
# 4. March from Velis Vel
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MarchCopyAssignment:
    """Copy and haste assignment created by March from Velis Vel."""

    chosen_nonbasic_land_type: str
    target_creature_id: str
    copiable_name: str
    copiable_mana_cost: str
    affected_land_ids: tuple[str, ...]
    granted_keyword: str
    duration: str
    triggers_etb: bool


def resolve_march_from_velis_vel(
    *,
    chosen_land_type: str,
    controlled_lands_by_subtypes: Mapping[str, Iterable[str]],
    target_creature_id: str,
    target_copiable_name: str,
    target_copiable_mana_cost: str,
) -> MarchCopyAssignment:
    """Resolve March from Velis Vel per CR 205.3i, 611.2b, 702.10a, 707.2, 707.3.

    - ``chosen_land_type`` must be a nonbasic land type (rejects Plains/Island/Swamp/
      Mountain/Forest).
    - Lands become copies of the target creature's copiable values (never copying tapped
      status, counters, or attachments) and gain haste until end of turn.
    - Because the lands were already on the battlefield, no ETB triggers occur.
    """
    normalized_choice = chosen_land_type.strip().casefold()
    if not normalized_choice or normalized_choice in BASIC_LAND_TYPES:
        raise GameRuleError(
            f"March from Velis Vel requires a nonbasic land type, got {chosen_land_type!r}."
        )
    affected = tuple(
        sorted(
            land_id
            for land_id, subtypes in controlled_lands_by_subtypes.items()
            if normalized_choice in _norm_set(subtypes)
        )
    )
    return MarchCopyAssignment(
        chosen_nonbasic_land_type=normalized_choice,
        target_creature_id=target_creature_id,
        copiable_name=target_copiable_name,
        copiable_mana_cost=target_copiable_mana_cost,
        affected_land_ids=affected,
        granted_keyword="haste",
        duration="until_end_of_turn",
        triggers_etb=False,
    )


# ---------------------------------------------------------------------------
# 5. Mutated Cultist
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MutatedCultistTriggerResult:
    """Result of resolving Mutated Cultist's cast trigger."""

    target_id: str | None
    removed_counters: dict[str, int]
    total_removed: int
    next_spell_generic_reduction: int


def resolve_mutated_cultist_trigger(
    *,
    source_controller: str,
    target_id: str | None,
    target_kind: str | None,
    target_counters: Mapping[str, int],
) -> MutatedCultistTriggerResult:
    """Resolve Mutated Cultist's cast trigger per CR 115.1, 122.1, and 601.2f.

    - ``target_kind`` must be ``"permanent"`` or ``"opponent"`` when targeted.
    - Cannot target the controller themselves (``target_id == source_controller`` when
      ``target_kind == "opponent"``).
    - Targeting a permanent or opponent with 0 counters is legal and yields a reduction of 0.
    - Removes all counters of every kind and grants generic cost reduction for the next
      spell cast this turn equal to the total removed.
    """
    if target_id is None:
        return MutatedCultistTriggerResult(
            target_id=None,
            removed_counters={},
            total_removed=0,
            next_spell_generic_reduction=0,
        )
    kind = (target_kind or "").strip().casefold()
    if kind not in {"permanent", "opponent"}:
        raise GameRuleError(
            "Mutated Cultist must target a permanent or an opponent."
        )
    if kind == "opponent" and target_id == source_controller:
        raise GameRuleError("Mutated Cultist cannot target its controller.")
    removed: dict[str, int] = {}
    for counter_kind, count in target_counters.items():
        if count < 0:
            raise GameRuleError("Counter count cannot be negative.")
        if count > 0:
            removed[counter_kind] = count
    total = sum(removed.values())
    return MutatedCultistTriggerResult(
        target_id=target_id,
        removed_counters=removed,
        total_removed=total,
        next_spell_generic_reduction=total,
    )


# ---------------------------------------------------------------------------
# 6. Omo, Queen of Vesuva
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OmoTriggerResult:
    """Everything counters placed by Omo's enters-or-attacks trigger."""

    counter_kind: str
    recipient_ids: tuple[str, ...]


def resolve_omo_trigger(
    *,
    target_land_id: str | None,
    target_creature_id: str | None,
) -> OmoTriggerResult:
    """Place an everything counter on up to one target land and up to one target creature."""
    recipients: list[str] = []
    if target_land_id is not None:
        recipients.append(target_land_id)
    if target_creature_id is not None and target_creature_id not in recipients:
        recipients.append(target_creature_id)
    return OmoTriggerResult(
        counter_kind=EVERYTHING_COUNTER_KIND,
        recipient_ids=tuple(recipients),
    )


def omo_grants_all_land_types(
    *,
    card_types: Iterable[str],
    counters: Mapping[str, int],
) -> bool:
    """Return True iff Omo makes this permanent every land type (basic and nonbasic)."""
    types = _norm_set(card_types)
    return "land" in types and counters.get(EVERYTHING_COUNTER_KIND, 0) > 0


def omo_grants_all_creature_types(
    *,
    card_types: Iterable[str],
    counters: Mapping[str, int],
) -> bool:
    """Return True iff Omo makes this permanent every creature type (nonland creatures only)."""
    types = _norm_set(card_types)
    return (
        "creature" in types
        and "land" not in types
        and counters.get(EVERYTHING_COUNTER_KIND, 0) > 0
    )


__all__ = [
    "BASIC_LAND_TYPES",
    "CAPABILITY_JOLTED_AWAKE",
    "CAPABILITY_KOZILEKS_RETURN",
    "CAPABILITY_LOCALIZED_DESTRUCTION",
    "CAPABILITY_MARCH_FROM_VELIS_VEL",
    "CAPABILITY_MUTATED_CULTIST",
    "CAPABILITY_OMO_CREATURE_STATIC",
    "CAPABILITY_OMO_LAND_STATIC",
    "CAPABILITY_OMO_TRIGGER",
    "EVERYTHING_COUNTER_KIND",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "JOLTED_AWAKE_ENERGY_GAIN",
    "JoltedAwakeResolution",
    "KOZILEKS_RETURN_DAMAGE",
    "KOZILEKS_RETURN_MIN_MV",
    "KozileksReturnTriggerResult",
    "LOCALIZED_DESTRUCTION_ENERGY_GAIN",
    "LocalizedDestructionEnergyResult",
    "MarchCopyAssignment",
    "MutatedCultistTriggerResult",
    "OmoTriggerResult",
    "SCHEMA_VERSION",
    "omo_grants_all_creature_types",
    "omo_grants_all_land_types",
    "resolve_jolted_awake",
    "resolve_kozileks_return_trigger",
    "resolve_localized_destruction_energy",
    "resolve_march_from_velis_vel",
    "resolve_mutated_cultist_trigger",
    "resolve_omo_trigger",
    "should_trigger_kozileks_return",
]
