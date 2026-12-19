"""Shared-mechanic rules helpers for the p2-haste-atk family.

Covers:
  - Territorial Hellkite (random opponent selection, last-combat memory, tap fallback, attack requirement rulings)
  - Chaos Dragon (attacks each combat if able, per-player d20 roll, tie-aware opponent/planeswalker prohibition)
  - Cloud, Ex-SOLDIER (legal Equipment attachment check, equipped-attacker draw count, power >= 7 Treasure creation)
  - Garna, the Bloodflame (other-controlled-creatures haste grant, turn-history graveyard creature return incl. self)
  - Hostility (spell-damage-to-opponent prevention + 3/1 haste Elemental Shaman tokens, graveyard->shuffle trigger)
  - Lightning Runner (attack +2 {E}, optional pay 8 {E}, untap all controlled creatures, extra combat phase)
  - Skullbriar, the Walking Grave (+1/+1 on combat damage to player, counter retention across non-hand/library zones)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..combat_constraints import DeclarationRequirement
from ..counter_names import normalized_counter_name
from ..extra_combat_model import ExtraCombatUntap, extra_combat_effect
from ..haste import HASTE_KEYWORD
from .random_selection import choose_random_integer, roll_fixed_die

__all__ = [
    "P2_HASTE_ATK_FAMILY",
    "P2_HASTE_ATK_CARDS",
    "ELEMENTAL_SHAMAN_TOKEN_SPEC",
    "TREASURE_TOKEN_SPEC",
    "LIGHTNING_RUNNER_ENERGY_GAIN",
    "LIGHTNING_RUNNER_ENERGY_COST",
    "SKULLBRIAR_NON_RETAINING_ZONES",
    "HellkiteCombatChoice",
    "HellkiteAttackLegality",
    "ChaosDragonRollResult",
    "CloudAttackResolution",
    "GarnaReturnCandidate",
    "HostilityPreventionResult",
    "HostilityShuffleResult",
    "LightningRunnerResolution",
    "SkullbriarZoneMoveResult",
    "choose_territorial_hellkite_opponent",
    "hellkite_attack_requirement",
    "validate_hellkite_attack_choice",
    "resolve_chaos_dragon_d20_roll",
    "chaos_dragon_can_attack_recipient",
    "chaos_dragon_attack_constraints",
    "validate_equipment_attach_to_creature",
    "count_equipped_attacking_creatures",
    "resolve_cloud_attack_trigger",
    "garna_grants_haste",
    "select_garna_return_cards",
    "evaluate_hostility_damage_prevention",
    "evaluate_hostility_graveyard_shuffle",
    "resolve_lightning_runner_attack_trigger",
    "lightning_runner_extra_combat_effect",
    "resolve_skullbriar_combat_damage",
    "resolve_skullbriar_zone_change_counters",
    "skullbriar_effective_pt",
]

P2_HASTE_ATK_FAMILY = "p2-haste-atk"

P2_HASTE_ATK_CARDS: frozenset[str] = frozenset({
    "Territorial Hellkite",
    "Chaos Dragon",
    "Cloud, Ex-SOLDIER",
    "Garna, the Bloodflame",
    "Hostility",
    "Lightning Runner",
    "Skullbriar, the Walking Grave",
})

LIGHTNING_RUNNER_ENERGY_GAIN = 2
LIGHTNING_RUNNER_ENERGY_COST = 8
CLOUD_TREASURE_POWER_THRESHOLD = 7
CLOUD_TREASURE_COUNT = 2
CHAOS_DRAGON_DIE_SIDES = 20

SKULLBRIAR_NON_RETAINING_ZONES: frozenset[str] = frozenset({"hand", "library"})

ELEMENTAL_SHAMAN_TOKEN_SPEC: dict[str, Any] = {
    "name": "Elemental Shaman",
    "types": ("Creature",),
    "subtypes": ("Elemental", "Shaman"),
    "colors": ("R",),
    "power": 3,
    "toughness": 1,
    "keywords": (HASTE_KEYWORD,),
}

TREASURE_TOKEN_SPEC: dict[str, Any] = {
    "name": "Treasure",
    "types": ("Artifact",),
    "subtypes": ("Treasure",),
    "colors": (),
    "keywords": (),
    "activated_ability": "{T}, Sacrifice this artifact: Add one mana of any color.",
}


def _require_nonempty_str(value: object, label: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _require_nonneg_int(value: object, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    return value


def _require_bool(value: object, label: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"{label} must be a bool")
    return value


# ---------------------------------------------------------------------------
# 1. Territorial Hellkite
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HellkiteCombatChoice:
    """Result of Territorial Hellkite's beginning-of-combat trigger."""

    controller: str
    eligible_opponents: tuple[str, ...]
    chosen_opponent: str | None
    tap_self: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "eligible_opponents": list(self.eligible_opponents),
            "chosen_opponent": self.chosen_opponent,
            "tap_self": self.tap_self,
        }


@dataclass(frozen=True, slots=True)
class HellkiteAttackLegality:
    """Evaluation of an attack declaration under Territorial Hellkite's rulings."""

    is_legal: bool
    must_attack_chosen_player: bool
    reason: str


def choose_territorial_hellkite_opponent(
    *,
    controller: str,
    active_opponents: Sequence[str],
    attacked_last_combat: Iterable[str],
    seed: Any,
    instruction_key: str,
) -> HellkiteCombatChoice:
    """Choose an opponent at random that this creature didn't attack last combat.

    CR / 2017-08-25 rulings:
      - Opponents who can't be attacked are still eligible for random selection.
      - If this creature didn't attack during controller's last combat, any active
        opponent may be chosen.
      - If no eligible opponent exists, tap this creature instead.
    """
    _require_nonempty_str(controller, "controller")
    _require_nonempty_str(instruction_key, "instruction_key")
    last_attacked = frozenset(attacked_last_combat)
    seen: set[str] = set()
    eligible_list: list[str] = []
    for opp in active_opponents:
        _require_nonempty_str(opp, "opponent")
        if opp == controller or opp in seen:
            continue
        seen.add(opp)
        if opp not in last_attacked:
            eligible_list.append(opp)
    eligible = tuple(sorted(eligible_list))
    if not eligible:
        return HellkiteCombatChoice(
            controller=controller,
            eligible_opponents=(),
            chosen_opponent=None,
            tap_self=True,
        )
    if len(eligible) == 1:
        chosen = eligible[0]
    else:
        idx = choose_random_integer(
            0,
            len(eligible) - 1,
            seed=seed,
            instruction_key=instruction_key,
            seat=controller,
        )
        chosen = eligible[idx]
    return HellkiteCombatChoice(
        controller=controller,
        eligible_opponents=eligible,
        chosen_opponent=chosen,
        tap_self=False,
    )


def hellkite_attack_requirement(
    attacker_id: str,
    choice: HellkiteCombatChoice,
    *,
    player_option_prefix: str = "player:",
) -> DeclarationRequirement | None:
    """Build a CR 508.1d attack requirement targeting the chosen player directly.

    Per 2017-08-25 ruling: Territorial Hellkite must attack the chosen player,
    not a planeswalker that player controls.
    """
    _require_nonempty_str(attacker_id, "attacker_id")
    if choice.chosen_opponent is None or choice.tap_self:
        return None
    return DeclarationRequirement(
        requirement_id=f"territorial-hellkite:{attacker_id}",
        kind="choose_option",
        variable=attacker_id,
        option=f"{player_option_prefix}{choice.chosen_opponent}",
        label=f"Must attack {choice.chosen_opponent} if able",
    )


def validate_hellkite_attack_choice(
    choice: HellkiteCombatChoice,
    *,
    declared_player: str | None,
    declared_is_planeswalker: bool = False,
    can_attack_chosen_player: bool = True,
    cost_to_attack_chosen_player: bool = False,
    cost_to_attack_at_all: bool = False,
) -> HellkiteAttackLegality:
    """Validate whether a declaration respects Territorial Hellkite's rulings.

    Rulings (2017-08-25):
      - If unable to attack the chosen player, free to attack anyone/planeswalker or not attack.
      - If there is a cost specifically to attack the chosen player, free to attack anyone/planeswalker or not attack.
      - If there is a cost to attack at all, must attack the chosen player (not a planeswalker) or not attack.
      - Otherwise must attack the chosen player directly (not a planeswalker they control).
    """
    _require_bool(declared_is_planeswalker, "declared_is_planeswalker")
    _require_bool(can_attack_chosen_player, "can_attack_chosen_player")
    _require_bool(cost_to_attack_chosen_player, "cost_to_attack_chosen_player")
    _require_bool(cost_to_attack_at_all, "cost_to_attack_at_all")

    if choice.chosen_opponent is None or choice.tap_self:
        return HellkiteAttackLegality(True, False, "no opponent chosen; no attack requirement")

    if not can_attack_chosen_player or cost_to_attack_chosen_player:
        return HellkiteAttackLegality(
            True,
            False,
            "cannot attack chosen player freely; free to attack any target or not attack",
        )

    if declared_player is None:
        if cost_to_attack_at_all:
            return HellkiteAttackLegality(
                True,
                False,
                "cost to attack at all allows choosing not to attack",
            )
        return HellkiteAttackLegality(
            False,
            True,
            f"must attack {choice.chosen_opponent} if able",
        )

    if declared_player == choice.chosen_opponent and not declared_is_planeswalker:
        return HellkiteAttackLegality(True, True, "attacks chosen player directly")

    if cost_to_attack_at_all:
        return HellkiteAttackLegality(
            False,
            True,
            f"with a cost to attack at all, must attack {choice.chosen_opponent} directly or not attack",
        )

    if declared_player == choice.chosen_opponent and declared_is_planeswalker:
        return HellkiteAttackLegality(
            False,
            True,
            f"must attack {choice.chosen_opponent} directly, not a planeswalker they control",
        )

    return HellkiteAttackLegality(
        False,
        True,
        f"must attack {choice.chosen_opponent} if able",
    )


# ---------------------------------------------------------------------------
# 2. Chaos Dragon
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChaosDragonRollResult:
    """Result of Chaos Dragon's beginning-of-combat d20 roll."""

    controller: str
    rolls: tuple[tuple[str, int], ...]
    highest: int
    prohibited_players: tuple[str, ...]

    @property
    def has_restriction(self) -> bool:
        return bool(self.prohibited_players)

    def roll_for(self, player: str) -> int:
        for seat, value in self.rolls:
            if seat == player:
                return value
        raise KeyError(player)

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "rolls": {seat: value for seat, value in self.rolls},
            "highest": self.highest,
            "prohibited_players": list(self.prohibited_players),
        }


def resolve_chaos_dragon_d20_roll(
    *,
    controller: str,
    active_players: Sequence[str],
    seed: Any,
    instruction_key: str,
    roll_overrides: Mapping[str, int] | None = None,
) -> ChaosDragonRollResult:
    """Each player rolls a d20; opponents tied for or holding the highest cannot be attacked.

    Uses `roll_overrides` (e.g., after Pixie Guide / Barbarian Class / modifiers) when
    supplied by a die-roll replacement pipeline, falling back to `roll_fixed_die(20, ...)`.
    CR / 2021-07-23 rulings:
      - Controller also rolls a d20.
      - If controller strictly beats every opponent, no restriction applies.
      - If one or more opponents tie for (or solely hold) the highest result, Chaos Dragon
        can't attack those opponents or planeswalkers they control this combat.
    """
    _require_nonempty_str(controller, "controller")
    _require_nonempty_str(instruction_key, "instruction_key")
    unique_players = tuple(sorted(set(active_players)))
    if not unique_players or controller not in unique_players:
        raise ValueError("active_players must include controller")
    for seat in unique_players:
        _require_nonempty_str(seat, "player")

    rolls_list: list[tuple[str, int]] = []
    for seat in unique_players:
        if roll_overrides is not None and seat in roll_overrides:
            value = roll_overrides[seat]
            if type(value) is not int or value < 1:
                raise ValueError("die roll result must be a positive integer")
        else:
            value = roll_fixed_die(
                CHAOS_DRAGON_DIE_SIDES,
                seed=seed,
                instruction_key=instruction_key,
                seat=seat,
            )
        rolls_list.append((seat, value))
    rolls = tuple(rolls_list)
    highest = max(value for _, value in rolls)
    prohibited = tuple(
        sorted(seat for seat, value in rolls if seat != controller and value == highest)
    )
    return ChaosDragonRollResult(
        controller=controller,
        rolls=rolls,
        highest=highest,
        prohibited_players=prohibited,
    )


def chaos_dragon_can_attack_recipient(
    result: ChaosDragonRollResult,
    *,
    defending_player: str,
    is_planeswalker: bool = False,
) -> bool:
    """Whether Chaos Dragon may legally attack `defending_player` or a planeswalker they control."""
    _require_nonempty_str(defending_player, "defending_player")
    _require_bool(is_planeswalker, "is_planeswalker")
    if defending_player == result.controller:
        return False
    return defending_player not in result.prohibited_players


def chaos_dragon_attack_constraints(
    attacker_id: str,
    result: ChaosDragonRollResult,
    candidate_recipients: Sequence[tuple[str, str]],
) -> tuple[tuple[str, ...], DeclarationRequirement | None]:
    """Filter legal attack options and build Chaos Dragon's 'attacks each combat if able' requirement.

    `candidate_recipients` is a sequence of `(option_id, defending_player)` tuples.
    """
    _require_nonempty_str(attacker_id, "attacker_id")
    legal_options = tuple(
        opt_id
        for opt_id, defender in candidate_recipients
        if chaos_dragon_can_attack_recipient(result, defending_player=defender)
    )
    if not legal_options:
        return (), None
    req = DeclarationRequirement(
        requirement_id=f"chaos-dragon:{attacker_id}",
        kind="choose_option_in",
        variable=attacker_id,
        options=legal_options,
        label="Attacks each combat if able",
    )
    return legal_options, req


# ---------------------------------------------------------------------------
# 3. Cloud, Ex-SOLDIER
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CloudAttackResolution:
    """Result of Cloud, Ex-SOLDIER's attack trigger."""

    controller: str
    equipped_attacking_count: int
    draw_count: int
    cloud_power: int
    treasure_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "equipped_attacking_count": self.equipped_attacking_count,
            "draw_count": self.draw_count,
            "cloud_power": self.cloud_power,
            "treasure_count": self.treasure_count,
        }


def validate_equipment_attach_to_creature(
    *,
    controller: str,
    equipment_id: str | None,
    equipment_controller: str | None = None,
    is_equipment: bool = False,
    can_legally_attach: bool = False,
) -> bool:
    """Validate Cloud's 'attach up to one target Equipment you control to it' choice.

    Ruling (2025-06-06): You can't choose an Equipment that can't legally be attached to Cloud.
    Returning False indicates an illegal target; `equipment_id=None` is legal ('up to one').
    """
    _require_nonempty_str(controller, "controller")
    if equipment_id is None:
        return True
    _require_nonempty_str(equipment_id, "equipment_id")
    if not is_equipment:
        return False
    if equipment_controller != controller:
        return False
    return bool(can_legally_attach)


def count_equipped_attacking_creatures(
    creatures: Iterable[Mapping[str, Any]],
    *,
    controller: str,
) -> int:
    """Count attacking creatures controlled by `controller` that are currently equipped."""
    _require_nonempty_str(controller, "controller")
    count = 0
    for creature in creatures:
        if (
            creature.get("controller") == controller
            and creature.get("is_creature", True) is True
            and creature.get("attacking") is True
            and creature.get("equipped") is True
            and not creature.get("phased_out", False)
        ):
            count += 1
    return count


def resolve_cloud_attack_trigger(
    *,
    controller: str,
    cloud_power: int,
    creatures: Iterable[Mapping[str, Any]],
) -> CloudAttackResolution:
    """Resolve Cloud, Ex-SOLDIER's attack trigger at resolution time.

    Draws one card per equipped attacking creature controlled by `controller`.
    Then if Cloud's power is 7 or greater, creates two Treasure tokens.
    """
    _require_nonempty_str(controller, "controller")
    if type(cloud_power) is not int:
        raise ValueError("cloud_power must be an integer")
    equipped_attackers = count_equipped_attacking_creatures(creatures, controller=controller)
    treasures = CLOUD_TREASURE_COUNT if cloud_power >= CLOUD_TREASURE_POWER_THRESHOLD else 0
    return CloudAttackResolution(
        controller=controller,
        equipped_attacking_count=equipped_attackers,
        draw_count=equipped_attackers,
        cloud_power=cloud_power,
        treasure_count=treasures,
    )


# ---------------------------------------------------------------------------
# 4. Garna, the Bloodflame
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GarnaReturnCandidate:
    """Snapshot of a card in a player's graveyard when Garna's ETB resolves."""

    card_id: str
    owner: str
    is_creature: bool
    is_token: bool
    zone: str
    entered_graveyard_turn: int | None


def garna_grants_haste(
    *,
    source_object_id: str,
    source_controller: str,
    candidate_object_id: str,
    candidate_controller: str,
    candidate_is_creature: bool,
    candidate_on_battlefield: bool = True,
) -> bool:
    """Static ability: 'Other creatures you control have haste.'"""
    _require_nonempty_str(source_object_id, "source_object_id")
    _require_nonempty_str(source_controller, "source_controller")
    _require_nonempty_str(candidate_object_id, "candidate_object_id")
    _require_nonempty_str(candidate_controller, "candidate_controller")
    return (
        candidate_on_battlefield
        and candidate_is_creature
        and candidate_controller == source_controller
        and candidate_object_id != source_object_id
    )


def select_garna_return_cards(
    cards: Iterable[GarnaReturnCandidate],
    *,
    owner: str,
    current_turn: int,
) -> tuple[str, ...]:
    """Select all creature cards in `owner`'s graveyard put there from anywhere this turn.

    Ruling (2018-12-07): Evaluated as Garna's triggered ability resolves. If Garna
    itself is in the graveyard from this turn (e.g. legend rule), it is returned too.
    """
    _require_nonempty_str(owner, "owner")
    _require_nonneg_int(current_turn, "current_turn")
    matched = [
        c.card_id
        for c in cards
        if c.zone == "graveyard"
        and c.owner == owner
        and c.is_creature
        and not c.is_token
        and c.entered_graveyard_turn == current_turn
    ]
    return tuple(sorted(set(matched)))


# ---------------------------------------------------------------------------
# 5. Hostility
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HostilityPreventionResult:
    """Result of Hostility's damage prevention replacement effect."""

    applies: bool
    prevented_amount: int
    remaining_damage: int
    tokens_to_create: int
    token_spec: Mapping[str, Any] | None


@dataclass(frozen=True, slots=True)
class HostilityShuffleResult:
    """Trigger/resolution outcome for Hostility's graveyard-to-library ability."""

    triggered: bool
    move_card_to_library: bool
    shuffle_library: bool
    reason: str


def evaluate_hostility_damage_prevention(
    *,
    hostility_controller: str,
    source_controller: str,
    is_spell: bool,
    recipient_player: str | None,
    damage_amount: int,
    damage_preventable: bool = True,
) -> HostilityPreventionResult:
    """Prevent spell damage you control would deal to an opponent; create 3/1 haste tokens.

    Only applies when:
      - source is a spell (not combat damage or an ability),
      - controlled by `hostility_controller`,
      - recipient is an opponent player (not a creature/planeswalker/battle or self),
      - damage_amount > 0, and
      - damage is preventable (CR 615.12).
    """
    _require_nonempty_str(hostility_controller, "hostility_controller")
    _require_nonempty_str(source_controller, "source_controller")
    _require_nonneg_int(damage_amount, "damage_amount")
    _require_bool(is_spell, "is_spell")
    _require_bool(damage_preventable, "damage_preventable")

    is_opponent_player = recipient_player is not None and recipient_player != hostility_controller
    applies = (
        is_spell
        and source_controller == hostility_controller
        and is_opponent_player
        and damage_amount > 0
        and damage_preventable
    )
    if not applies:
        return HostilityPreventionResult(
            applies=False,
            prevented_amount=0,
            remaining_damage=damage_amount,
            tokens_to_create=0,
            token_spec=None,
        )
    return HostilityPreventionResult(
        applies=True,
        prevented_amount=damage_amount,
        remaining_damage=0,
        tokens_to_create=damage_amount,
        token_spec=dict(ELEMENTAL_SHAMAN_TOKEN_SPEC),
    )


def evaluate_hostility_graveyard_shuffle(
    *,
    entered_graveyard: bool,
    has_ability_in_graveyard: bool = True,
    still_in_graveyard_at_resolution: bool = True,
    zone_change_counter_matches: bool = True,
) -> HostilityShuffleResult:
    """Evaluate Hostility's 'put into a graveyard from anywhere, shuffle into library' trigger.

    Rulings (2007-10-01):
      - Triggers from any zone (not strictly leaves-the-battlefield).
      - Does NOT trigger if replaced before hitting graveyard (`entered_graveyard=False`).
      - Does NOT trigger if ability is lost in the graveyard (e.g. Yixlid Jailer).
      - Still triggers if ability was lost only on the battlefield (e.g. Lignify).
      - If removed from graveyard before resolution, it stays in its new zone, while
        its owner still shuffles their library.
    """
    _require_bool(entered_graveyard, "entered_graveyard")
    _require_bool(has_ability_in_graveyard, "has_ability_in_graveyard")
    _require_bool(still_in_graveyard_at_resolution, "still_in_graveyard_at_resolution")
    _require_bool(zone_change_counter_matches, "zone_change_counter_matches")

    if not entered_graveyard:
        return HostilityShuffleResult(
            triggered=False,
            move_card_to_library=False,
            shuffle_library=False,
            reason="did not enter graveyard (replaced)",
        )
    if not has_ability_in_graveyard:
        return HostilityShuffleResult(
            triggered=False,
            move_card_to_library=False,
            shuffle_library=False,
            reason="lost ability in graveyard",
        )
    move = still_in_graveyard_at_resolution and zone_change_counter_matches
    return HostilityShuffleResult(
        triggered=True,
        move_card_to_library=move,
        shuffle_library=True,
        reason=(
            "moved Hostility to library and shuffled"
            if move
            else "Hostility left graveyard before resolution; owner still shuffles library"
        ),
    )


# ---------------------------------------------------------------------------
# 6. Lightning Runner
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LightningRunnerResolution:
    """Result of Lightning Runner's attack trigger."""

    controller: str
    energy_before: int
    energy_after_gain: int
    paid_energy: bool
    energy_final: int
    untap_creature_ids: tuple[str, ...]
    extra_combat_phases_added: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "energy_before": self.energy_before,
            "energy_after_gain": self.energy_after_gain,
            "paid_energy": self.paid_energy,
            "energy_final": self.energy_final,
            "untap_creature_ids": list(self.untap_creature_ids),
            "extra_combat_phases_added": self.extra_combat_phases_added,
        }


def resolve_lightning_runner_attack_trigger(
    *,
    controller: str,
    current_energy: int,
    pay_energy: bool,
    controlled_creature_ids: Iterable[str],
) -> LightningRunnerResolution:
    """Resolve Lightning Runner: gain {E}{E}, then optionally pay 8 {E} for untap + extra combat.

    Rulings (2017-02-09 / 2024-06-07):
      - Can't pay more energy than you have.
      - Can't pay 8 {E} multiple times per trigger resolution.
      - Untaps ALL creatures you control, including non-attacking ones.
    """
    _require_nonempty_str(controller, "controller")
    _require_nonneg_int(current_energy, "current_energy")
    _require_bool(pay_energy, "pay_energy")

    after_gain = current_energy + LIGHTNING_RUNNER_ENERGY_GAIN
    if pay_energy:
        if after_gain < LIGHTNING_RUNNER_ENERGY_COST:
            raise ValueError(
                f"Cannot pay {LIGHTNING_RUNNER_ENERGY_COST} energy with only {after_gain} available"
            )
        untap_ids = tuple(sorted(set(controlled_creature_ids)))
        return LightningRunnerResolution(
            controller=controller,
            energy_before=current_energy,
            energy_after_gain=after_gain,
            paid_energy=True,
            energy_final=after_gain - LIGHTNING_RUNNER_ENERGY_COST,
            untap_creature_ids=untap_ids,
            extra_combat_phases_added=1,
        )
    return LightningRunnerResolution(
        controller=controller,
        energy_before=current_energy,
        energy_after_gain=after_gain,
        paid_energy=False,
        energy_final=after_gain,
        untap_creature_ids=(),
        extra_combat_phases_added=0,
    )


def lightning_runner_extra_combat_effect() -> dict[str, Any]:
    """Return Quorune's canonical extra-combat effect payload for controlled creatures."""
    return extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES)


# ---------------------------------------------------------------------------
# 7. Skullbriar, the Walking Grave
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SkullbriarZoneMoveResult:
    """Counter retention outcome when Skullbriar moves between zones."""

    origin_zone: str
    destination_zone: str
    retained_counters: tuple[tuple[str, int], ...]
    counters_retained: bool
    counts_as_placed: bool
    retains_on_future_moves: bool

    def counter_dict(self) -> dict[str, int]:
        return dict(self.retained_counters)


def resolve_skullbriar_combat_damage(
    *,
    is_combat_damage: bool,
    recipient_is_player: bool,
    damage_amount: int,
) -> int:
    """Return how many +1/+1 counters Skullbriar gets from a damage event.

    Ruling (2011-09-22): Exactly one +1/+1 counter per combat damage event to a player,
    regardless of how much damage is dealt.
    """
    _require_bool(is_combat_damage, "is_combat_damage")
    _require_bool(recipient_is_player, "recipient_is_player")
    _require_nonneg_int(damage_amount, "damage_amount")
    if is_combat_damage and recipient_is_player and damage_amount > 0:
        return 1
    return 0


def resolve_skullbriar_zone_change_counters(
    *,
    origin_zone: str,
    destination_zone: str,
    counters: Mapping[str, int],
    has_ability_in_origin_zone: bool = True,
    is_copy: bool = False,
) -> SkullbriarZoneMoveResult:
    """Evaluate Skullbriar's counter retention across a zone transition.

    Rulings (2011-09-22):
      - Retains ALL counters (not just +1/+1 counters) when moving to any zone other
        than a player's hand or library.
      - Requires Skullbriar to have the ability in the zone it is moving FROM
        (e.g., Yixlid Jailer in graveyard strips it; Humility on battlefield strips it
        only when leaving the battlefield).
      - Retained counters are NOT 'placed' (Doubling Season / Melira don't apply).
      - A copy retains counters on the move leaving the battlefield, then stops being
        a copy so `retains_on_future_moves=False`.
    """
    _require_nonempty_str(origin_zone, "origin_zone")
    _require_nonempty_str(destination_zone, "destination_zone")
    _require_bool(has_ability_in_origin_zone, "has_ability_in_origin_zone")
    _require_bool(is_copy, "is_copy")

    normalized: dict[str, int] = {}
    for raw_name, amount in counters.items():
        name = normalized_counter_name(raw_name)
        _require_nonneg_int(amount, f"counter {name!r}")
        if amount > 0:
            normalized[name] = normalized.get(name, 0) + amount

    dest = destination_zone.strip().lower()
    retained = has_ability_in_origin_zone and dest not in SKULLBRIAR_NON_RETAINING_ZONES
    retained_items = tuple(sorted(normalized.items())) if retained else ()
    retains_future = retained and not is_copy
    return SkullbriarZoneMoveResult(
        origin_zone=origin_zone.strip().lower(),
        destination_zone=dest,
        retained_counters=retained_items,
        counters_retained=retained,
        counts_as_placed=False,
        retains_on_future_moves=retains_future,
    )


def skullbriar_effective_pt(
    base_power: int,
    base_toughness: int,
    counters: Mapping[str, int],
) -> tuple[int, int]:
    """Compute Skullbriar's P/T in any zone accounting for +1/+1 and -1/-1 counters."""
    if type(base_power) is not int or type(base_toughness) is not int:
        raise ValueError("base_power and base_toughness must be integers")
    plus = 0
    minus = 0
    for raw_name, amount in counters.items():
        name = normalized_counter_name(raw_name)
        _require_nonneg_int(amount, f"counter {name!r}")
        if name == "+1/+1":
            plus += amount
        elif name == "-1/-1":
            minus += amount
    delta = plus - minus
    return base_power + delta, base_toughness + delta
