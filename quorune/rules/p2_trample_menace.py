"""P2 shared-mechanic family ``p2-trample-men`` (Trample & Menace aggro).

Covers the 7 family cards with CR-accurate, deterministic, pure/host-friendly
helpers and closed typed specs (no locked-file edits required):

Trample cards (4):
- ``Crimson Honor Guard``
- ``Moldgraf Monstrosity``
- ``Umaro, Raging Yeti``
- ``Abaddon the Despoiler``

Menace cards (3):
- ``Kari Zev, Skyship Raider``
- ``Vincent, Vengeful Atoner``
- ``Anikthea, Hand of Erebos``

Integration hook specs for locked files are exposed in ``HOOK_SPECS`` so the
coordinator can wire live runtime dispatch without mutating forbidden files here.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
import random
from typing import Any


FAMILY_ID = "p2-trample-men"

TRAMPLE_CARDS: tuple[str, ...] = (
    "Crimson Honor Guard",
    "Moldgraf Monstrosity",
    "Umaro, Raging Yeti",
    "Abaddon the Despoiler",
)

MENACE_CARDS: tuple[str, ...] = (
    "Kari Zev, Skyship Raider",
    "Vincent, Vengeful Atoner",
    "Anikthea, Hand of Erebos",
)

FAMILY_CARDS: tuple[str, ...] = TRAMPLE_CARDS + MENACE_CARDS

CAPABILITY_TRAMPLE = "combat.damage.assignment.trample"
CAPABILITY_MENACE = "combat.block.menace"
CAPABILITY_CASCADE = "trigger.keyword.cascade"

CAPABILITY_MANIFEST: dict[str, tuple[str, ...]] = {
    "Crimson Honor Guard": (
        CAPABILITY_TRAMPLE,
        "trigger.step.end_step_each_player",
        "state_query.commander.control_check",
    ),
    "Moldgraf Monstrosity": (
        CAPABILITY_TRAMPLE,
        "trigger.dies.self_exile_then_return_random_creatures",
        "zone.return.random_own_graveyard_creature_branch",
    ),
    "Umaro, Raging Yeti": (
        CAPABILITY_TRAMPLE,
        "trigger.step.beginning_of_combat_controller",
        "choice.modal.choose_one_at_random",
    ),
    "Abaddon the Despoiler": (
        CAPABILITY_TRAMPLE,
        CAPABILITY_CASCADE,
        "continuous.ability.conditional_stack_cascade",
    ),
    "Kari Zev, Skyship Raider": (
        CAPABILITY_MENACE,
        "combat.keyword.first_strike",
        "token.creation.fixed_attacking_definition",
        "trigger.delayed.exile_at_end_of_combat",
    ),
    "Vincent, Vengeful Atoner": (
        CAPABILITY_MENACE,
        "trigger.event.controlled_combat_damage_player_batch",
        "counter.producer.self_plus_one_counter",
        "damage.result.commander_combat_other_opponents",
    ),
    "Anikthea, Hand of Erebos": (
        CAPABILITY_MENACE,
        "continuous.keyword.other_enchantment_creatures_menace",
        "token.copy.graveyard_enchantment_3_3_black_zombie",
    ),
}

HOOK_SPECS: tuple[dict[str, Any], ...] = (
    {
        "card": "Crimson Honor Guard",
        "phase": "end_step",
        "helper": "resolve_crimson_honor_guard_end_step",
        "rules": ("513.1", "603.4", "903.3"),
    },
    {
        "card": "Moldgraf Monstrosity",
        "phase": "dies_trigger",
        "helper": "resolve_moldgraf_monstrosity_dies",
        "rules": ("400.7", "603.10a", "700.4"),
    },
    {
        "card": "Umaro, Raging Yeti",
        "phase": "beginning_of_combat",
        "helper": "choose_umaro_mode_at_random / resolve_umaro_mode",
        "rules": ("507.1", "603.3c", "700.2a"),
    },
    {
        "card": "Abaddon the Despoiler",
        "phase": "spell_cast_announcement",
        "helper": "abaddon_grants_cascade",
        "rules": ("601.2i", "702.85a", "702.85c"),
    },
    {
        "card": "Kari Zev, Skyship Raider",
        "phase": "declare_attackers / end_of_combat",
        "helper": "create_ragavan_token_spec / exile_ragavan_at_end_of_combat",
        "rules": ("508.4", "511.2", "603.7"),
    },
    {
        "card": "Vincent, Vengeful Atoner",
        "phase": "combat_damage",
        "helper": "count_vincent_counter_triggers / resolve_vincent_chaos_trigger",
        "rules": ("510.2", "603.2c", "603.4"),
    },
    {
        "card": "Anikthea, Hand of Erebos",
        "phase": "layer6_static / etb_or_attack_trigger",
        "helper": "anikthea_grants_menace / build_anikthea_token_copy",
        "rules": ("613.1f", "707.9b", "707.9d"),
    },
)


def _norm_words(values: Iterable[str]) -> frozenset[str]:
    return frozenset(
        str(item).strip().casefold()
        for item in values
        if isinstance(item, str) and item.strip()
    )


def _parse_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Split a Magic type line into (supertypes, card_types, subtypes) lowercased."""
    if not isinstance(type_line, str):
        return frozenset(), frozenset(), frozenset()
    parts = type_line.replace("-", "—", 1).split("—", 1) if "—" in type_line else [type_line]
    left_tokens = _norm_words(parts[0].split())
    supertypes = left_tokens & frozenset({"basic", "legendary", "ongoing", "snow", "world"})
    card_types = left_tokens - supertypes
    subtypes = _norm_words(parts[1].split()) if len(parts) > 1 else frozenset()
    return supertypes, card_types, subtypes


# ---------------------------------------------------------------------------
# Shared Trample & Menace Combat Helpers (CR 702.19, CR 702.111)
# ---------------------------------------------------------------------------


def has_keyword(keywords: Iterable[str], keyword: str) -> bool:
    """Return True if *keyword* is present (case-insensitive)."""
    target = keyword.strip().casefold()
    return any(isinstance(kw, str) and kw.strip().casefold() == target for kw in keywords)


def has_trample(keywords: Iterable[str]) -> bool:
    return has_keyword(keywords, "trample")


def has_menace(keywords: Iterable[str]) -> bool:
    return has_keyword(keywords, "menace")


def is_legal_menace_block(blocker_count: int, *, has_menace_kw: bool = True) -> bool:
    """CR 702.111b: a creature with menace can't be blocked except by 2+ creatures."""
    if type(blocker_count) is not int or blocker_count < 0:
        raise ValueError("blocker_count must be a non-negative integer")
    if not has_menace_kw:
        return True
    return blocker_count == 0 or blocker_count >= 2


@dataclass(frozen=True, slots=True)
class BlockerCombatState:
    """Snapshot of a blocking creature for damage assignment."""

    ref: str
    toughness: int
    marked_damage: int = 0

    def __post_init__(self) -> None:
        if type(self.ref) is not str or not self.ref:
            raise ValueError("BlockerCombatState requires a non-empty ref")
        if type(self.toughness) is not int:
            raise ValueError("BlockerCombatState requires integer toughness")
        if type(self.marked_damage) is not int or self.marked_damage < 0:
            raise ValueError("BlockerCombatState requires non-negative marked_damage")

    def lethal_damage(self, *, source_has_deathtouch: bool = False) -> int:
        if source_has_deathtouch:
            return 1
        return max(0, self.toughness - self.marked_damage)


@dataclass(frozen=True, slots=True)
class TrampleDamageAssignment:
    """Result of assigning combat damage for an attacking creature."""

    blocker_damage: tuple[tuple[str, int], ...]
    excess_to_defender: int

    def total_assigned(self) -> int:
        return sum(amount for _, amount in self.blocker_damage) + self.excess_to_defender


def assign_trample_damage(
    attacker_power: int,
    blockers: Sequence[BlockerCombatState],
    *,
    has_trample_kw: bool = True,
    has_deathtouch_kw: bool = False,
) -> TrampleDamageAssignment:
    """Assign optimal lethal-then-trample damage per CR 702.19b.

    - If unblocked: all positive power goes to the defending player/permanent.
    - If blocked without trample: all power must be assigned to blockers.
    - If blocked with trample: assign lethal to each blocker in order (1 with
      deathtouch, else ``max(0, toughness - marked_damage)``), then remaining
      power rolls over as ``excess_to_defender``.
    """
    if type(attacker_power) is not int:
        raise ValueError("attacker_power must be an integer")
    remaining = max(0, attacker_power)
    if not blockers:
        return TrampleDamageAssignment(blocker_damage=(), excess_to_defender=remaining)

    assignments: list[tuple[str, int]] = []
    for idx, blocker in enumerate(blockers):
        is_last = idx == len(blockers) - 1
        if has_trample_kw:
            lethal = blocker.lethal_damage(source_has_deathtouch=has_deathtouch_kw)
            dealt = min(remaining, lethal)
        elif is_last:
            dealt = remaining
        else:
            lethal = blocker.lethal_damage(source_has_deathtouch=has_deathtouch_kw)
            dealt = min(remaining, lethal)
        assignments.append((blocker.ref, dealt))
        remaining -= dealt

    excess = remaining if has_trample_kw else 0
    return TrampleDamageAssignment(blocker_damage=tuple(assignments), excess_to_defender=excess)


# ---------------------------------------------------------------------------
# 1. Crimson Honor Guard
# ---------------------------------------------------------------------------

CRIMSON_HONOR_GUARD_NAME = "Crimson Honor Guard"
CRIMSON_HONOR_GUARD_DAMAGE = 4


@dataclass(frozen=True, slots=True)
class CrimsonHonorGuardResult:
    target_seat: str
    controlled_a_commander: bool
    damage_dealt: int
    source_name: str = CRIMSON_HONOR_GUARD_NAME


def player_controls_commander(permanents: Iterable[Mapping[str, Any]], seat: str) -> bool:
    """Return True if *seat* currently controls at least one commander permanent."""
    if type(seat) is not str or not seat:
        raise ValueError("seat must be a non-empty string")
    for perm in permanents:
        if perm.get("zone", "battlefield") != "battlefield":
            continue
        if perm.get("controller") == seat and bool(perm.get("is_commander", False)):
            return True
    return False


def resolve_crimson_honor_guard_end_step(
    end_step_seat: str,
    permanents: Iterable[Mapping[str, Any]],
) -> CrimsonHonorGuardResult:
    """Resolve Crimson Honor Guard's end-step trigger on *end_step_seat*'s turn.

    The "unless they control a commander" clause is checked at resolution time
    (not an intervening-if), using current battlefield control.
    """
    controls_cmdr = player_controls_commander(permanents, end_step_seat)
    damage = 0 if controls_cmdr else CRIMSON_HONOR_GUARD_DAMAGE
    return CrimsonHonorGuardResult(
        target_seat=end_step_seat,
        controlled_a_commander=controls_cmdr,
        damage_dealt=damage,
    )


# ---------------------------------------------------------------------------
# 2. Moldgraf Monstrosity
# ---------------------------------------------------------------------------

MOLDGRAF_MONSTROSITY_NAME = "Moldgraf Monstrosity"
MOLDGRAF_RETURN_COUNT = 2


@dataclass(frozen=True, slots=True)
class MoldgrafMonstrosityResult:
    source_ref: str
    exiled_self: bool
    returned_refs: tuple[str, ...]


def resolve_moldgraf_monstrosity_dies(
    source_ref: str,
    graveyard_cards: Sequence[Mapping[str, Any]],
    *,
    rng: random.Random | None = None,
    choose_indices: Callable[[int, int], Sequence[int]] | None = None,
) -> MoldgrafMonstrosityResult:
    """Resolve Moldgraf Monstrosity's dies trigger.

    1. Exile Moldgraf Monstrosity if it is still in the graveyard (so it can
       never be chosen by its own random return).
    2. Even if it already left the graveyard, return up to two creature cards
       at random from the controller's graveyard to the battlefield.
    """
    if type(source_ref) is not str or not source_ref:
        raise ValueError("source_ref must be a non-empty string")
    exiled_self = any(card.get("ref") == source_ref for card in graveyard_cards)
    eligible: list[str] = []
    for card in graveyard_cards:
        ref = card.get("ref")
        if ref == source_ref or type(ref) is not str or not ref:
            continue
        _, card_types, _ = _parse_type_line(str(card.get("type_line", "")))
        if "creature" in card_types:
            eligible.append(ref)

    pick_count = min(MOLDGRAF_RETURN_COUNT, len(eligible))
    if pick_count == 0:
        return MoldgrafMonstrosityResult(source_ref=source_ref, exiled_self=exiled_self, returned_refs=())

    if choose_indices is not None:
        raw_indices = list(choose_indices(len(eligible), pick_count))
        if len(raw_indices) != pick_count or len(set(raw_indices)) != pick_count:
            raise ValueError("choose_indices must return pick_count distinct indices")
        if any(type(i) is not int or not 0 <= i < len(eligible) for i in raw_indices):
            raise ValueError("choose_indices returned an out-of-range index")
        picked = tuple(eligible[i] for i in raw_indices)
    else:
        generator = rng if rng is not None else random.Random(0)
        picked = tuple(generator.sample(eligible, pick_count))

    return MoldgrafMonstrosityResult(
        source_ref=source_ref,
        exiled_self=exiled_self,
        returned_refs=picked,
    )


# ---------------------------------------------------------------------------
# 3. Umaro, Raging Yeti
# ---------------------------------------------------------------------------

UMARO_NAME = "Umaro, Raging Yeti"
UMARO_POWER_BUFF = 3
UMARO_DRAW_COUNT = 4
UMARO_BURN_DAMAGE = 5


class UmaroMode(StrEnum):
    PUMP_TRAMPLE = "pump_trample"
    WHEEL = "wheel"
    BURN = "burn"


UMARO_MODES: tuple[UmaroMode, ...] = (
    UmaroMode.PUMP_TRAMPLE,
    UmaroMode.WHEEL,
    UmaroMode.BURN,
)


def choose_umaro_mode_at_random(
    *,
    rng: random.Random | None = None,
    choose_index: Callable[[int], int] | None = None,
    burn_has_legal_target: bool = True,
) -> UmaroMode:
    """Choose one of Umaro's eligible modes uniformly at random (CR 700.2a).

    Per Scryfall ruling (2025-06-06), if there is no legal target for the last
    mode (burn), that mode can't be chosen; the first two modes are always
    eligible.
    """
    eligible_modes = (
        UMARO_MODES
        if burn_has_legal_target
        else (UmaroMode.PUMP_TRAMPLE, UmaroMode.WHEEL)
    )
    if choose_index is not None:
        idx = choose_index(len(eligible_modes))
        if type(idx) is not int or not 0 <= idx < len(eligible_modes):
            raise ValueError("choose_index returned an out-of-range mode index")
        return eligible_modes[idx]
    generator = rng if rng is not None else random.Random(0)
    return generator.choice(eligible_modes)


@dataclass(frozen=True, slots=True)
class UmaroResolutionResult:
    mode: UmaroMode
    controller: str
    buffed_creature_refs: tuple[str, ...] = ()
    power_delta: int = 0
    toughness_delta: int = 0
    granted_keywords: tuple[str, ...] = ()
    discarded_hand_refs: tuple[str, ...] = ()
    draw_count: int = 0
    damage_target_ref: str | None = None
    damage_dealt: int = 0


def resolve_umaro_mode(
    mode: UmaroMode,
    *,
    source_ref: str,
    controller: str,
    battlefield_permanents: Sequence[Mapping[str, Any]] = (),
    hand_cards: Sequence[Mapping[str, Any]] = (),
    burn_target_ref: str | None = None,
) -> UmaroResolutionResult:
    """Resolve the randomly selected mode of Umaro, Raging Yeti."""
    if mode is UmaroMode.PUMP_TRAMPLE:
        buffed: list[str] = []
        for perm in battlefield_permanents:
            if perm.get("zone", "battlefield") != "battlefield":
                continue
            if perm.get("controller") != controller:
                continue
            ref = perm.get("ref")
            if ref == source_ref or type(ref) is not str or not ref:
                continue
            _, card_types, _ = _parse_type_line(str(perm.get("type_line", "")))
            if "creature" in card_types:
                buffed.append(ref)
        return UmaroResolutionResult(
            mode=mode,
            controller=controller,
            buffed_creature_refs=tuple(buffed),
            power_delta=UMARO_POWER_BUFF,
            toughness_delta=0,
            granted_keywords=("trample",),
        )

    if mode is UmaroMode.WHEEL:
        discarded = tuple(
            str(card["ref"]) for card in hand_cards if isinstance(card.get("ref"), str) and card["ref"]
        )
        return UmaroResolutionResult(
            mode=mode,
            controller=controller,
            discarded_hand_refs=discarded,
            draw_count=UMARO_DRAW_COUNT,
        )

    if mode is UmaroMode.BURN:
        if type(burn_target_ref) is not str or not burn_target_ref:
            raise ValueError("Umaro burn mode requires a valid non-empty burn_target_ref")
        return UmaroResolutionResult(
            mode=mode,
            controller=controller,
            damage_target_ref=burn_target_ref,
            damage_dealt=UMARO_BURN_DAMAGE,
        )

    raise ValueError(f"Unsupported Umaro mode: {mode!r}")


# ---------------------------------------------------------------------------
# 4. Abaddon the Despoiler
# ---------------------------------------------------------------------------

ABADDON_NAME = "Abaddon the Despoiler"


def abaddon_life_lost_total(
    controller: str,
    life_lost_by_seat: Mapping[str, int],
) -> int:
    """Return total life lost this turn by all opponents of *controller*.

    Counts cumulative life lost (not net life change), so life gain never
    reduces ``X``.
    """
    if type(controller) is not str or not controller:
        raise ValueError("controller must be a non-empty string")
    total = 0
    for seat, amount in life_lost_by_seat.items():
        if seat == controller:
            continue
        if type(amount) is not int or amount < 0:
            raise ValueError(f"life_lost_by_seat[{seat!r}] must be a non-negative integer")
        total += amount
    return total


def abaddon_grants_cascade(
    *,
    abaddon_controller: str,
    active_seat: str,
    spell_controller: str,
    spell_origin: str,
    spell_mana_value: int,
    life_lost_by_seat: Mapping[str, int],
) -> bool:
    """Return True if Abaddon grants Cascade to the spell being cast.

    Requires:
    - During Abaddon's controller's turn (``active_seat == abaddon_controller``)
    - Cast by Abaddon's controller (``spell_controller == abaddon_controller``)
    - Cast from hand (``spell_origin == "hand"``)
    - ``spell_mana_value <= X`` where ``X`` is total opponent life lost this turn.
    """
    if type(spell_mana_value) is not int or spell_mana_value < 0:
        raise ValueError("spell_mana_value must be a non-negative integer")
    if active_seat != abaddon_controller:
        return False
    if spell_controller != abaddon_controller:
        return False
    if str(spell_origin).strip().casefold() != "hand":
        return False
    threshold = abaddon_life_lost_total(abaddon_controller, life_lost_by_seat)
    return spell_mana_value <= threshold


# ---------------------------------------------------------------------------
# 5. Kari Zev, Skyship Raider
# ---------------------------------------------------------------------------

KARI_ZEV_NAME = "Kari Zev, Skyship Raider"
RAGAVAN_TOKEN_NAME = "Ragavan"


@dataclass(frozen=True, slots=True)
class RagavanTokenSpec:
    token_ref: str
    controller: str
    attacking_target_ref: str
    name: str = RAGAVAN_TOKEN_NAME
    supertypes: tuple[str, ...] = ("Legendary",)
    types: tuple[str, ...] = ("Creature",)
    subtypes: tuple[str, ...] = ("Monkey",)
    colors: tuple[str, ...] = ("R",)
    power: int = 2
    toughness: int = 1
    tapped: bool = True
    attacking: bool = True
    entered_attacking: bool = True
    triggers_attack_abilities: bool = False
    exile_at_end_of_combat: bool = True


def create_ragavan_token_spec(
    *,
    token_ref: str,
    controller: str,
    attacking_target_ref: str,
) -> RagavanTokenSpec:
    """Create the tapped-and-attacking Ragavan token spec for Kari Zev (CR 508.4)."""
    for label, val in (
        ("token_ref", token_ref),
        ("controller", controller),
        ("attacking_target_ref", attacking_target_ref),
    ):
        if type(val) is not str or not val:
            raise ValueError(f"create_ragavan_token_spec requires non-empty {label}")
    return RagavanTokenSpec(
        token_ref=token_ref,
        controller=controller,
        attacking_target_ref=attacking_target_ref,
    )


def exile_ragavan_at_end_of_combat(
    tracked_token_ref: str,
    battlefield_tokens: Sequence[Mapping[str, Any]],
) -> tuple[bool, tuple[dict[str, Any], ...]]:
    """Exile only the specific tracked Ragavan token at end of combat (CR 511.2)."""
    exiled = False
    remaining: list[dict[str, Any]] = []
    for tok in battlefield_tokens:
        if tok.get("ref") == tracked_token_ref and not exiled:
            exiled = True
            continue
        remaining.append(dict(tok))
    return exiled, tuple(remaining)


# ---------------------------------------------------------------------------
# 6. Vincent, Vengeful Atoner
# ---------------------------------------------------------------------------

VINCENT_NAME = "Vincent, Vengeful Atoner"
VINCENT_CHAOS_POWER_THRESHOLD = 7


def count_vincent_counter_triggers(
    controller: str,
    combat_damage_events: Iterable[Mapping[str, Any]],
) -> int:
    """Return how many +1/+1 counter triggers Vincent generates from a combat step.

    "Whenever one or more creatures you control deal combat damage to a player"
    batches per damaged player seat: multiple creatures hitting the same player
    simultaneously yield 1 trigger; hitting 2 distinct players yields 2 triggers.
    """
    damaged_players: set[str] = set()
    for event in combat_damage_events:
        if event.get("source_controller") != controller:
            continue
        if not event.get("is_combat_damage", True):
            continue
        if not event.get("source_is_creature", True):
            continue
        amount = event.get("amount", 0)
        if type(amount) is not int or amount <= 0:
            continue
        target_player = event.get("damaged_player")
        if type(target_player) is str and target_player:
            damaged_players.add(target_player)
    return len(damaged_players)


@dataclass(frozen=True, slots=True)
class VincentChaosResult:
    triggered: bool
    power_at_resolution: int
    damage_per_other_opponent: int
    damage_by_opponent: tuple[tuple[str, int], ...]


def resolve_vincent_chaos_trigger(
    *,
    controller: str,
    damaged_opponent: str,
    combat_damage_amount: int,
    vincent_power_at_resolution: int,
    all_seats: Sequence[str],
) -> VincentChaosResult:
    """Resolve Vincent's Chaos trigger (CR 603.4 trailing ``if`` check).

    Power >= 7 is checked at resolution time (not trigger time), so a +1/+1
    counter placed on Vincent by his first ability resolving earlier in the
    stack can push him over the threshold to enable Chaos!
    """
    if type(combat_damage_amount) is not int or combat_damage_amount <= 0:
        raise ValueError("combat_damage_amount must be a positive integer")
    if type(vincent_power_at_resolution) is not int:
        raise ValueError("vincent_power_at_resolution must be an integer")
    if vincent_power_at_resolution < VINCENT_CHAOS_POWER_THRESHOLD:
        return VincentChaosResult(
            triggered=False,
            power_at_resolution=vincent_power_at_resolution,
            damage_per_other_opponent=0,
            damage_by_opponent=(),
        )
    other_opponents = tuple(
        seat for seat in all_seats if seat != controller and seat != damaged_opponent
    )
    return VincentChaosResult(
        triggered=True,
        power_at_resolution=vincent_power_at_resolution,
        damage_per_other_opponent=combat_damage_amount,
        damage_by_opponent=tuple((seat, combat_damage_amount) for seat in other_opponents),
    )


# ---------------------------------------------------------------------------
# 7. Anikthea, Hand of Erebos
# ---------------------------------------------------------------------------

ANIKTHEA_NAME = "Anikthea, Hand of Erebos"


def anikthea_grants_menace(
    *,
    anikthea_ref: str,
    anikthea_controller: str,
    candidate_permanent: Mapping[str, Any],
) -> bool:
    """Return True if Anikthea grants menace to *candidate_permanent* (Layer 6).

    Applies to *other* enchantment creatures controlled by Anikthea's controller.
    """
    if candidate_permanent.get("zone", "battlefield") != "battlefield":
        return False
    if candidate_permanent.get("ref") == anikthea_ref:
        return False
    if candidate_permanent.get("controller") != anikthea_controller:
        return False
    _, card_types, _ = _parse_type_line(str(candidate_permanent.get("type_line", "")))
    return "enchantment" in card_types and "creature" in card_types


def is_legal_anikthea_graveyard_target(
    card: Mapping[str, Any],
    *,
    controller: str,
) -> bool:
    """Return True if *card* is a legal target for Anikthea's trigger.

    Must be a non-Aura enchantment card in *controller*'s graveyard.
    """
    if card.get("zone", "graveyard") != "graveyard":
        return False
    if card.get("owner") != controller:
        return False
    _, card_types, subtypes = _parse_type_line(str(card.get("type_line", "")))
    return "enchantment" in card_types and "aura" not in subtypes


def build_anikthea_token_copy(
    source_card: Mapping[str, Any],
    *,
    token_ref: str,
    controller: str,
) -> dict[str, Any]:
    """Build the 3/3 black Zombie creature token copy of a graveyard enchantment.

    Copy exceptions (CR 707.9b / 707.9d):
    - Colors become black only (``("B",)``).
    - Base P/T become 3/3.
    - Adds ``Creature`` card type and ``Zombie`` subtype in addition to other types.
    """
    if type(token_ref) is not str or not token_ref:
        raise ValueError("token_ref must be a non-empty string")
    if type(controller) is not str or not controller:
        raise ValueError("controller must be a non-empty string")
    if not is_legal_anikthea_graveyard_target(source_card, controller=controller):
        raise ValueError("source_card must be a non-Aura enchantment card in controller's graveyard")

    supertypes, card_types, subtypes = _parse_type_line(str(source_card.get("type_line", "")))
    super_out = tuple(sorted(s.title() for s in supertypes))
    types_out = tuple(sorted(t.title() for t in (card_types | {"creature"})))
    subtypes_out = tuple(sorted(st.title() for st in (subtypes | {"zombie"})))
    type_line_out = f"{' '.join((*super_out, *types_out))} — {' '.join(subtypes_out)}"

    result: dict[str, Any] = {
        "ref": token_ref,
        "name": source_card.get("name", ""),
        "controller": controller,
        "owner": controller,
        "is_token": True,
        "zone": "battlefield",
        "supertypes": super_out,
        "types": types_out,
        "subtypes": subtypes_out,
        "type_line": type_line_out,
        "colors": ("B",),
        "power": 3,
        "toughness": 3,
        "oracle_text": source_card.get("oracle_text", ""),
        "copied_from_ref": source_card.get("ref"),
        "copies_printed_characteristics_only": True,
        "x_is_zero": True,
    }
    if "mana_cost" in source_card:
        result["mana_cost"] = source_card["mana_cost"]
    return result


__all__ = [
    "FAMILY_ID",
    "TRAMPLE_CARDS",
    "MENACE_CARDS",
    "FAMILY_CARDS",
    "CAPABILITY_MANIFEST",
    "HOOK_SPECS",
    "has_keyword",
    "has_trample",
    "has_menace",
    "is_legal_menace_block",
    "BlockerCombatState",
    "TrampleDamageAssignment",
    "assign_trample_damage",
    "CRIMSON_HONOR_GUARD_NAME",
    "CRIMSON_HONOR_GUARD_DAMAGE",
    "CrimsonHonorGuardResult",
    "player_controls_commander",
    "resolve_crimson_honor_guard_end_step",
    "MOLDGRAF_MONSTROSITY_NAME",
    "MOLDGRAF_RETURN_COUNT",
    "MoldgrafMonstrosityResult",
    "resolve_moldgraf_monstrosity_dies",
    "UMARO_NAME",
    "UMARO_POWER_BUFF",
    "UMARO_DRAW_COUNT",
    "UMARO_BURN_DAMAGE",
    "UmaroMode",
    "UMARO_MODES",
    "UmaroResolutionResult",
    "choose_umaro_mode_at_random",
    "resolve_umaro_mode",
    "ABADDON_NAME",
    "abaddon_life_lost_total",
    "abaddon_grants_cascade",
    "KARI_ZEV_NAME",
    "RAGAVAN_TOKEN_NAME",
    "RagavanTokenSpec",
    "create_ragavan_token_spec",
    "exile_ragavan_at_end_of_combat",
    "VINCENT_NAME",
    "VINCENT_CHAOS_POWER_THRESHOLD",
    "count_vincent_counter_triggers",
    "VincentChaosResult",
    "resolve_vincent_chaos_trigger",
    "ANIKTHEA_NAME",
    "anikthea_grants_menace",
    "is_legal_anikthea_graveyard_target",
    "build_anikthea_token_copy",
]
