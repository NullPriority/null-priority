"""Typed Stage A ``sa-05`` rule helpers for 6 newest ``2026-11-13 TRC`` Commander cards.

Cards:
1. Hugh, First of Many — static replicate {2}{U} grant for artifact spells you cast.
2. Janice Rand, Essential Aide — commander ETB/attack trigger: +1/+1 counter + reveal until land tapped.
3. Jean-Luc Picard, Luminary — historic MV>=3 ETB draw + Seek out (2nd draw) counters on creature/Spacecraft.
4. Join the Collective — destroy all creatures, create X 1/1 colorless Borg artifact creature tokens.
5. Julian Bashir, Frontier Doctor — attack trigger: reanimate creature card with MV <= power (LKI supported).
6. K't'inga-Class Battle Cruiser — Spacecraft ETB/attack trigger: 1 or 2 target Klingons/Warriors gain flying EOT.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import random
from typing import Any

# Canonical card names
HUGH_NAME = "Hugh, First of Many"
JANICE_RAND_NAME = "Janice Rand, Essential Aide"
JEAN_LUC_PICARD_NAME = "Jean-Luc Picard, Luminary"
JOIN_THE_COLLECTIVE_NAME = "Join the Collective"
JULIAN_BASHIR_NAME = "Julian Bashir, Frontier Doctor"
KTINGA_NAME = "K't'inga-Class Battle Cruiser"

# Capability IDs (one per residual node across the 6 cards)
CAPABILITY_HUGH_REPLICATE_GRANT = "continuous.ability.grant_artifact_spells_replicate_2u"
CAPABILITY_JANICE_COMMANDER_RAMP = (
    "trigger.commander_etb_or_attack.plus_one_counter_reveal_land_tapped"
)
CAPABILITY_PICARD_HISTORIC_DRAW = "trigger.historic_etb_mv_ge_3.draw_card"
CAPABILITY_PICARD_SEEK_OUT_COUNTERS = (
    "trigger.seek_out.plus_one_counter_and_two_charge_counters_spacecraft"
)
CAPABILITY_JOIN_COLLECTIVE_SWEEP = (
    "spell.destroy.all_creatures_create_borg_tokens_per_nonartifact_destroyed"
)
CAPABILITY_BASHIR_ATTACK_REANIMATE = "trigger.attack.reanimate_creature_mv_le_source_power"
CAPABILITY_KTINGA_FLYING_GRANT = (
    "trigger.etb_or_attack.target_klingon_or_warrior_gain_flying_eot"
)

# Trusted base dependencies (verified in quorune/rules/capability-registry.json)
HUGH_DEPS = (
    CAPABILITY_HUGH_REPLICATE_GRANT,
    "casting.additional_cost.replicate_fixed_mana",
)
JANICE_RAND_DEPS = (
    CAPABILITY_JANICE_COMMANDER_RAMP,
    "format.commander.designated_construction",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
PICARD_HISTORIC_DEPS = (
    CAPABILITY_PICARD_HISTORIC_DRAW,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
PICARD_SEEK_OUT_DEPS = (
    CAPABILITY_PICARD_SEEK_OUT_COUNTERS,
    "trigger.event.active_player_second_draw_or_cast",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
JOIN_THE_COLLECTIVE_DEPS = (
    CAPABILITY_JOIN_COLLECTIVE_SWEEP,
    "permanent.destroy.effect",
)
JULIAN_BASHIR_DEPS = (
    CAPABILITY_BASHIR_ATTACK_REANIMATE,
    "trigger.backup.attack_reanimate_nonland_mv_le_power",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.reanimate.fixed_target",
)
KTINGA_DEPS = (
    CAPABILITY_KTINGA_FLYING_GRANT,
    "combat.block.flying",
    "continuous.characteristics.station_symbols",
    "counter.producer.station",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

HUGH_REPLICATE_COST = "{2}{U}"
BORG_TOKEN_SPEC: dict[str, Any] = {
    "name": "Borg",
    "power": 1,
    "toughness": 1,
    "colors": (),
    "supertypes": (),
    "types": ("Artifact", "Creature"),
    "subtypes": ("Borg",),
}


class P2SA05Error(ValueError):
    """Raised when a Stage A ``sa-05`` rule invariant is violated."""


@dataclass(frozen=True, slots=True)
class ReplicateCopyPlan:
    """Resolved replicate copy stack entries for an artifact spell cast under Hugh."""

    source_spell_ref: str
    controller: str
    replicate_cost: str
    times_paid: int
    copy_refs: tuple[str, ...]

    def counter_individual_spell(self, target_ref: str) -> tuple[str, ...]:
        """Countering the original or one copy leaves every other spell/copy on the stack."""
        all_items = (self.source_spell_ref, *self.copy_refs)
        if target_ref not in all_items:
            raise P2SA05Error(f"Spell ref {target_ref!r} is not on the stack")
        return tuple(ref for ref in all_items if ref != target_ref)


def plan_hugh_replicate_copies(
    *,
    source_spell_ref: str,
    controller: str,
    is_artifact_spell: bool,
    times_paid: int,
) -> ReplicateCopyPlan:
    """Compute replicate {2}{U} copy stack items granted by Hugh, First of Many."""
    if not source_spell_ref or not controller:
        raise P2SA05Error("source_spell_ref and controller must be non-empty")
    if times_paid < 0:
        raise P2SA05Error("times_paid cannot be negative")
    if not is_artifact_spell:
        return ReplicateCopyPlan(
            source_spell_ref=source_spell_ref,
            controller=controller,
            replicate_cost=HUGH_REPLICATE_COST,
            times_paid=0,
            copy_refs=(),
        )
    copies = tuple(f"{source_spell_ref}:replicate-copy:{idx}" for idx in range(1, times_paid + 1))
    return ReplicateCopyPlan(
        source_spell_ref=source_spell_ref,
        controller=controller,
        replicate_cost=HUGH_REPLICATE_COST,
        times_paid=times_paid,
        copy_refs=copies,
    )


def _split_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    if "—" in type_line:
        left, right = type_line.split("—", 1)
    elif "-" in type_line:
        left, right = type_line.split("-", 1)
    else:
        left, right = type_line, ""
    left_tokens = frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())
    right_tokens = frozenset(tok.strip().casefold() for tok in right.split() if tok.strip())
    return left_tokens, right_tokens


def is_historic_object(type_line: str) -> bool:
    """Return True iff the object is legendary, an artifact, or a Saga (never double-counted)."""
    left, right = _split_type_line(type_line)
    return "legendary" in left or "artifact" in left or "saga" in right


def mana_value_x_is_zero(mana_cost: str | None) -> int:
    """Compute mana value from a mana cost string with {X} treated as 0 (CR 202.3e)."""
    if not mana_cost:
        return 0
    total = 0
    idx = 0
    while idx < len(mana_cost):
        if mana_cost[idx] != "{":
            idx += 1
            continue
        end = mana_cost.find("}", idx + 1)
        if end == -1:
            break
        symbol = mana_cost[idx + 1 : end].strip().upper()
        idx = end + 1
        if not symbol or symbol in {"X", "Y", "Z"}:
            continue
        if symbol.isdigit():
            total += int(symbol)
        elif "/" in symbol:
            parts = symbol.split("/")
            numeric = [int(p) for p in parts if p.isdigit()]
            total += max(numeric) if numeric else 1
        else:
            total += 1
    return total


@dataclass(frozen=True, slots=True)
class JaniceRandTriggerResult:
    """Outcome of Janice Rand's commander ETB/attack trigger."""

    triggered: bool
    counter_target_ref: str | None
    land_to_battlefield_tapped: str | None
    revealed_refs: tuple[str, ...]
    bottom_library_random_order: tuple[str, ...]


def should_janice_rand_trigger(
    *,
    is_commander: bool,
    controller: str,
    ability_controller: str,
) -> bool:
    """Any commander you control triggers Janice Rand (not only your own commander)."""
    return bool(is_commander and controller == ability_controller)


def resolve_janice_rand_trigger(
    *,
    commander_ref: str,
    is_commander: bool,
    controller: str,
    ability_controller: str,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    rng_seed: int = 0,
) -> JaniceRandTriggerResult:
    """Put a +1/+1 counter on the commander, reveal until land (ETB tapped), randomize rest."""
    if not should_janice_rand_trigger(
        is_commander=is_commander,
        controller=controller,
        ability_controller=ability_controller,
    ):
        return JaniceRandTriggerResult(
            triggered=False,
            counter_target_ref=None,
            land_to_battlefield_tapped=None,
            revealed_refs=(),
            bottom_library_random_order=(),
        )
    revealed: list[str] = []
    nonlands: list[str] = []
    land_ref: str | None = None
    for entry in library_top_to_bottom:
        ref = str(entry["ref"])
        revealed.append(ref)
        left, _ = _split_type_line(str(entry.get("type_line", "")))
        if "land" in left:
            land_ref = ref
            break
        nonlands.append(ref)
    rng = random.Random(rng_seed)
    rng.shuffle(nonlands)
    return JaniceRandTriggerResult(
        triggered=True,
        counter_target_ref=commander_ref,
        land_to_battlefield_tapped=land_ref,
        revealed_refs=tuple(revealed),
        bottom_library_random_order=tuple(nonlands),
    )


def should_picard_historic_trigger(
    *,
    is_other_permanent: bool,
    controller: str,
    ability_controller: str,
    type_line: str,
    mana_cost: str | None = None,
    mana_value: int | None = None,
) -> bool:
    """Return True if another historic permanent you control with MV >= 3 enters (triggers once)."""
    if not is_other_permanent or controller != ability_controller:
        return False
    if not is_historic_object(type_line):
        return False
    mv = mana_value if mana_value is not None else mana_value_x_is_zero(mana_cost)
    return mv >= 3


def should_seek_out_trigger(
    *,
    draws_this_turn_by_controller: int,
    controls_source_on_second_draw: bool,
    controlled_source_on_first_draw: bool = False,
) -> bool:
    """Seek out triggers on the controller's 2nd draw even if source arrived after the 1st draw."""
    _ = controlled_source_on_first_draw  # Explicitly irrelevant per official ruling.
    return bool(controls_source_on_second_draw and draws_this_turn_by_controller == 2)


@dataclass(frozen=True, slots=True)
class PicardSeekOutCountersResult:
    """Counter placements for Jean-Luc Picard's Seek out trigger."""

    triggered: bool
    plus_one_target_ref: str | None
    charge_counter_spacecraft_ref: str | None
    charge_counters_added: int


def resolve_picard_seek_out(
    *,
    draws_this_turn_by_controller: int,
    controls_source_on_second_draw: bool,
    source_ref: str,
    other_creature_target_ref: str | None = None,
    spacecraft_target_ref: str | None = None,
    spacecraft_type_line: str = "",
) -> PicardSeekOutCountersResult:
    """Put a +1/+1 counter on up to one other creature and two charge counters on up to one Spacecraft."""
    if not should_seek_out_trigger(
        draws_this_turn_by_controller=draws_this_turn_by_controller,
        controls_source_on_second_draw=controls_source_on_second_draw,
    ):
        return PicardSeekOutCountersResult(
            triggered=False,
            plus_one_target_ref=None,
            charge_counter_spacecraft_ref=None,
            charge_counters_added=0,
        )
    if other_creature_target_ref is not None and other_creature_target_ref == source_ref:
        raise P2SA05Error("Jean-Luc Picard's Seek out must target another creature")
    valid_spacecraft: str | None = None
    charge_added = 0
    if spacecraft_target_ref is not None:
        _, right = _split_type_line(spacecraft_type_line)
        if "spacecraft" not in right:
            raise P2SA05Error("Charge counter target must be a Spacecraft")
        valid_spacecraft = spacecraft_target_ref
        charge_added = 2
    return PicardSeekOutCountersResult(
        triggered=True,
        plus_one_target_ref=other_creature_target_ref,
        charge_counter_spacecraft_ref=valid_spacecraft,
        charge_counters_added=charge_added,
    )


@dataclass(frozen=True, slots=True)
class JoinTheCollectiveResult:
    """Resolution summary for Join the Collective."""

    destroyed_refs: tuple[str, ...]
    nonartifact_destroyed_count: int
    tokens_created: tuple[dict[str, Any], ...]


def resolve_join_the_collective(
    creatures: Sequence[Mapping[str, Any]],
) -> JoinTheCollectiveResult:
    """Destroy all destructible creatures and create X 1/1 colorless Borg artifact creature tokens.

    Official rulings:
    - Creatures not destroyed (e.g., indestructible) do NOT count toward X.
    - Nonartifact creatures destroyed this way DO count toward X even if redirected
      to a zone other than a graveyard (e.g., exile or command zone).
    """
    destroyed: list[str] = []
    nonartifact_destroyed = 0
    for creature in creatures:
        ref = str(creature["ref"])
        left, _ = _split_type_line(str(creature.get("type_line", "")))
        if "creature" not in left:
            continue
        if bool(creature.get("indestructible", False)) or bool(
            creature.get("regeneration_shield", False)
        ):
            continue
        destroyed.append(ref)
        if "artifact" not in left:
            nonartifact_destroyed += 1
    tokens = tuple(dict(BORG_TOKEN_SPEC) for _ in range(nonartifact_destroyed))
    return JoinTheCollectiveResult(
        destroyed_refs=tuple(destroyed),
        nonartifact_destroyed_count=nonartifact_destroyed,
        tokens_created=tokens,
    )


@dataclass(frozen=True, slots=True)
class JulianBashirReanimateResult:
    """Resolution summary for Julian Bashir's attack trigger."""

    resolved: bool
    reanimated_ref: str | None
    checked_power: int
    target_mana_value: int
    used_last_known_information: bool


def resolve_julian_bashir_attack_reanimate(
    *,
    target_ref: str,
    target_type_line: str,
    target_mana_cost: str | None = None,
    target_mana_value: int | None = None,
    bashir_current_power: int | None,
    bashir_last_known_power: int,
) -> JulianBashirReanimateResult:
    """Reanimate target creature card if MV <= Bashir's power at resolution (or LKI power).

    Official rulings:
    - If target's MV > Bashir's power at resolution, the ability does not resolve (no effect).
    - If Bashir is no longer on the battlefield, use his power as he last existed there.
    - {X} in the graveyard card's mana cost is 0.
    """
    left, _ = _split_type_line(target_type_line)
    if "creature" not in left:
        raise P2SA05Error("Julian Bashir target must be a creature card")
    used_lki = bashir_current_power is None
    power = bashir_last_known_power if used_lki else bashir_current_power
    mv = target_mana_value if target_mana_value is not None else mana_value_x_is_zero(target_mana_cost)
    if mv > power:
        return JulianBashirReanimateResult(
            resolved=False,
            reanimated_ref=None,
            checked_power=power,
            target_mana_value=mv,
            used_last_known_information=used_lki,
        )
    return JulianBashirReanimateResult(
        resolved=True,
        reanimated_ref=target_ref,
        checked_power=power,
        target_mana_value=mv,
        used_last_known_information=used_lki,
    )


def compute_station_charge_counters_added(tapped_creature_power: int) -> int:
    """Station adds charge counters equal to the tapped creature's power (negative adds 0)."""
    return max(0, int(tapped_creature_power))


def ktinga_is_flying_creature(charge_counters: int) -> bool:
    """K't'inga-Class Battle Cruiser is a 5/5 artifact creature with flying at 4+ charge counters."""
    return int(charge_counters) >= 4


def is_klingon_or_warrior(type_line: str) -> bool:
    """Return True if a permanent has subtype Klingon or Warrior."""
    _, right = _split_type_line(type_line)
    return "klingon" in right or "warrior" in right


def resolve_ktinga_flying_grant(
    targets: Iterable[Mapping[str, Any]],
    *,
    ability_controller: str,
) -> tuple[str, ...]:
    """Validate 1 or 2 target Klingons and/or Warriors you control and grant flying EOT."""
    target_list = list(targets)
    if not (1 <= len(target_list) <= 2):
        raise P2SA05Error("K't'inga-Class Battle Cruiser requires 1 or 2 targets")
    granted: list[str] = []
    seen: set[str] = set()
    for target in target_list:
        ref = str(target["ref"])
        if ref in seen:
            raise P2SA05Error(f"Duplicate target ref {ref!r}")
        seen.add(ref)
        if str(target.get("controller", "")) != ability_controller:
            raise P2SA05Error(f"Target {ref!r} is not controlled by {ability_controller!r}")
        if not is_klingon_or_warrior(str(target.get("type_line", ""))):
            raise P2SA05Error(f"Target {ref!r} is not a Klingon or Warrior")
        granted.append(ref)
    return tuple(granted)


__all__ = [
    "BORG_TOKEN_SPEC",
    "CAPABILITY_BASHIR_ATTACK_REANIMATE",
    "CAPABILITY_HUGH_REPLICATE_GRANT",
    "CAPABILITY_JANICE_COMMANDER_RAMP",
    "CAPABILITY_JOIN_COLLECTIVE_SWEEP",
    "CAPABILITY_KTINGA_FLYING_GRANT",
    "CAPABILITY_PICARD_HISTORIC_DRAW",
    "CAPABILITY_PICARD_SEEK_OUT_COUNTERS",
    "HUGH_DEPS",
    "HUGH_NAME",
    "HUGH_REPLICATE_COST",
    "JANICE_RAND_DEPS",
    "JANICE_RAND_NAME",
    "JEAN_LUC_PICARD_NAME",
    "JOIN_THE_COLLECTIVE_DEPS",
    "JOIN_THE_COLLECTIVE_NAME",
    "JULIAN_BASHIR_DEPS",
    "JULIAN_BASHIR_NAME",
    "JaniceRandTriggerResult",
    "JoinTheCollectiveResult",
    "JulianBashirReanimateResult",
    "KTINGA_DEPS",
    "KTINGA_NAME",
    "P2SA05Error",
    "PICARD_HISTORIC_DEPS",
    "PICARD_SEEK_OUT_DEPS",
    "PicardSeekOutCountersResult",
    "ReplicateCopyPlan",
    "compute_station_charge_counters_added",
    "is_historic_object",
    "is_klingon_or_warrior",
    "ktinga_is_flying_creature",
    "mana_value_x_is_zero",
    "plan_hugh_replicate_copies",
    "resolve_janice_rand_trigger",
    "resolve_join_the_collective",
    "resolve_julian_bashir_attack_reanimate",
    "resolve_ktinga_flying_grant",
    "resolve_picard_seek_out",
    "should_janice_rand_trigger",
    "should_picard_historic_trigger",
    "should_seek_out_trigger",
]
