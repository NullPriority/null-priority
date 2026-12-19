"""Rules helpers for the Stage A ``sa-64`` Commander precon cards.

Cards covered (Corrupted Crossroads is already exact and intentionally skipped):
1. Dark Depths — activated ability removes an ice counter; state trigger sacrifices
   it at 0 ice counters and, if sacrificed, creates Marit Lage (20/20 legendary
   black Avatar creature token with flying and indestructible).
2. Desert Warfare — delayed end-step return trigger for sacrificed Deserts or
   Desert cards put into your graveyard from hand or library; beginning-of-combat
   intervening-if trigger creating Sand Warrior tokens with haste.
3. Disa the Restless — Lhurgoyf permanent card graveyard return trigger from
   anywhere other than the battlefield; combat damage trigger creating one
   Tarmogoyf token per player dealt combat damage.
4. Exterminator Magmarch — cast trigger copying a single-target instant or
   sorcery spell aimed at one opponent's nonland permanent onto another
   opponent's legal nonland permanent.
5. Filigree Racer — attack reflexive trigger paying {E}{E} to grant jump-start
   until end of turn to a target instant or sorcery card in your graveyard.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Capability IDs
CAP_DARK_DEPTHS_REMOVE_COUNTER = "activation.source_counter_removal.dark_depths_ice_counter"
CAP_DARK_DEPTHS_STATE_TRIGGER = "trigger.state.dark_depths_marit_lage"
CAP_DESERT_WARFARE_RETURN = "trigger.delayed.desert_warfare_return_desert"
CAP_DESERT_WARFARE_TOKENS = "trigger.combat.desert_warfare_sand_warriors"
CAP_DISA_LHURGOYF_RETURN = "trigger.zone.disa_lhurgoyf_non_battlefield_return"
CAP_DISA_TARMOGOYF_TOKEN = "trigger.combat_damage.disa_tarmogoyf_token"
CAP_MAGMARCH_COPY_SPELL = "trigger.cast.exterminator_magmarch_copy_spell"
CAP_FILIGREE_RACER_JUMP_START = "trigger.attack.filigree_racer_pay_energy_jump_start"

DARK_DEPTHS_REMOVE_COUNTER_DEPS = (
    CAP_DARK_DEPTHS_REMOVE_COUNTER,
    "activation.source_counter_removal.fixed",
)
DARK_DEPTHS_STATE_TRIGGER_DEPS = (
    CAP_DARK_DEPTHS_STATE_TRIGGER,
    "token.creation.fixed_definition",
    "combat.block.flying",
    "permanent.indestructible.ordinary",
    "trigger.placement.apnap",
)
DESERT_WARFARE_RETURN_DEPS = (
    CAP_DESERT_WARFARE_RETURN,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.return.fixed_event_battlefield",
)
DESERT_WARFARE_TOKENS_DEPS = (
    CAP_DESERT_WARFARE_TOKENS,
    "token.creation.fixed_definition",
    "combat.attack.haste",
    "trigger.placement.apnap",
)
DISA_LHURGOYF_RETURN_DEPS = (
    CAP_DISA_LHURGOYF_RETURN,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.return.fixed_event_battlefield",
)
DISA_TARMOGOYF_TOKEN_DEPS = (
    CAP_DISA_TARMOGOYF_TOKEN,
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
MAGMARCH_COPY_SPELL_DEPS = (
    CAP_MAGMARCH_COPY_SPELL,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
FILIGREE_RACER_JUMP_START_DEPS = (
    CAP_FILIGREE_RACER_JUMP_START,
    "activation.energy.fixed_payment",
    "counter.producer.fixed_player_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

TARMOGOYF_CARD_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "instant", "kindred", "land", "planeswalker", "sorcery"}
)


# ---------------------------------------------------------------------------
# 1. Dark Depths
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DarkDepthsMaritLageSpec:
    """Definition of the legendary 20/20 Marit Lage token created by Dark Depths."""

    controller: str
    name: str = "Marit Lage"
    power: int = 20
    toughness: int = 20
    supertypes: tuple[str, ...] = ("legendary",)
    colors: tuple[str, ...] = ("B",)
    types: tuple[str, ...] = ("creature",)
    subtypes: tuple[str, ...] = ("Avatar",)
    keywords: tuple[str, ...] = ("flying", "indestructible")
    is_token: bool = True


def resolve_dark_depths_remove_ice_counter(ice_counters: int) -> int:
    """Remove one ice counter from Dark Depths, clamped at zero."""
    if ice_counters < 0:
        raise ValueError("ice_counters must be non-negative")
    return max(0, ice_counters - 1)


def dark_depths_should_state_trigger(
    *,
    on_battlefield: bool,
    ice_counters: int,
    ability_on_stack: bool,
) -> bool:
    """Return True when Dark Depths's CR 603.8 state trigger should be placed on the stack."""
    return on_battlefield and ice_counters == 0 and not ability_on_stack


def resolve_dark_depths_state_trigger(
    *,
    controller: str,
    on_battlefield: bool,
) -> DarkDepthsMaritLageSpec | None:
    """Sacrifice Dark Depths and create Marit Lage only if it is still on the battlefield."""
    if not controller:
        raise ValueError("controller must be non-empty")
    if not on_battlefield:
        return None
    return DarkDepthsMaritLageSpec(controller=controller)


# ---------------------------------------------------------------------------
# 2. Desert Warfare
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SandWarriorTokenSpec:
    """Definition of one 1/1 red, green, and white Sand Warrior token with haste."""

    controller: str
    power: int = 1
    toughness: int = 1
    colors: tuple[str, ...] = ("R", "G", "W")
    types: tuple[str, ...] = ("creature",)
    subtypes: tuple[str, ...] = ("Sand", "Warrior")
    keywords: tuple[str, ...] = ("haste",)
    is_token: bool = True


def desert_warfare_watches_event(
    *,
    warfare_on_battlefield: bool,
    controller: str,
    event_player: str,
    is_desert: bool,
    is_card: bool,
    from_zone: str,
    to_zone: str,
    was_sacrificed: bool,
) -> bool:
    """Check whether Desert Warfare creates a delayed end-step return trigger."""
    if not warfare_on_battlefield or event_player != controller or not is_desert:
        return False
    if to_zone != "graveyard":
        return False
    if was_sacrificed:
        return is_card
    return is_card and from_zone in {"hand", "library"}


def resolve_desert_warfare_delayed_return(
    *,
    card_id: str,
    current_zone: str,
    owner: str,
    controller: str,
) -> dict[str, str] | None:
    """Return the tracked Desert to the battlefield only if it is still in your graveyard."""
    if owner != controller or current_zone != "graveyard":
        return None
    return {
        "card_id": card_id,
        "from_zone": "graveyard",
        "to_zone": "battlefield",
        "controller": controller,
    }


def resolve_desert_warfare_combat_tokens(
    *,
    controller: str,
    is_your_turn: bool,
    desert_count: int,
) -> tuple[SandWarriorTokenSpec, ...]:
    """Create Sand Warrior tokens equal to Deserts controlled if count >= 5."""
    if not is_your_turn or desert_count < 5:
        return ()
    return tuple(SandWarriorTokenSpec(controller=controller) for _ in range(desert_count))


# ---------------------------------------------------------------------------
# 3. Disa the Restless
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TarmogoyfTokenSpec:
    """Token copy of Tarmogoyf with characteristic-defining */1+* stats."""

    controller: str
    name: str = "Tarmogoyf"
    mana_cost: str = "{1}{G}"
    colors: tuple[str, ...] = ("G",)
    types: tuple[str, ...] = ("creature",)
    subtypes: tuple[str, ...] = ("Lhurgoyf",)
    power: int = 0
    toughness: int = 1
    is_token: bool = True


def disa_should_return_lhurgoyf(
    *,
    controller: str,
    graveyard_owner: str,
    subtypes: Iterable[str],
    is_permanent_card: bool,
    from_zone: str,
) -> bool:
    """Return True when Disa puts a Lhurgoyf permanent card onto the battlefield."""
    if graveyard_owner != controller or not is_permanent_card:
        return False
    if from_zone == "battlefield":
        return False
    return "Lhurgoyf" in {s.strip() for s in subtypes}


def resolve_disa_combat_damage_tokens(
    *,
    controller: str,
    damaged_players: Sequence[str],
    graveyard_card_types: Iterable[str],
) -> tuple[TarmogoyfTokenSpec, ...]:
    """Create one Tarmogoyf token per distinct player dealt combat damage."""
    unique_players = tuple(dict.fromkeys(p for p in damaged_players if p))
    type_count = len({t.strip().casefold() for t in graveyard_card_types} & TARMOGOYF_CARD_TYPES)
    return tuple(
        TarmogoyfTokenSpec(
            controller=controller,
            power=type_count,
            toughness=type_count + 1,
        )
        for _ in unique_players
    )


# ---------------------------------------------------------------------------
# 4. Exterminator Magmarch
# ---------------------------------------------------------------------------


def magmarch_can_trigger(
    *,
    controller: str,
    spell_types: Iterable[str],
    targets: Sequence[Mapping[str, Any]],
    other_opponents_legal_targets: Sequence[Mapping[str, Any]],
) -> bool:
    """Check whether Exterminator Magmarch triggers on a cast instant or sorcery."""
    types_norm = {t.strip().casefold() for t in spell_types}
    if not (types_norm & {"instant", "sorcery"}):
        return False
    if not targets:
        return False
    unique_ids = {t.get("object_id") for t in targets}
    if len(unique_ids) != 1 or None in unique_ids:
        return False
    first = targets[0]
    target_owner = first.get("controller")
    if target_owner == controller or not target_owner:
        return False
    target_types = {t.strip().casefold() for t in first.get("types", ())}
    if "land" in target_types:
        return False
    return any(
        cand.get("controller") not in {controller, target_owner}
        and "land" not in {t.strip().casefold() for t in cand.get("types", ())}
        for cand in other_opponents_legal_targets
    )


def resolve_magmarch_spell_copy(
    *,
    controller: str,
    original_spell: Mapping[str, Any],
    original_target_controller: str,
    other_opponents_legal_targets: Sequence[Mapping[str, Any]],
    chosen_target_id: str | None = None,
) -> dict[str, Any] | None:
    """Create a stack copy targeting a chosen nonland permanent of another opponent.

    Copies X, modes, and effects of additional costs already paid; is created on
    the stack (not cast), and still resolves even if the original spell was
    countered before resolution.
    """
    legal = [
        cand
        for cand in other_opponents_legal_targets
        if cand.get("controller") not in {controller, original_target_controller}
        and "land" not in {t.strip().casefold() for t in cand.get("types", ())}
        and cand.get("object_id")
    ]
    if not legal:
        return None
    if chosen_target_id is None:
        chosen = legal[0]
    else:
        chosen = next((cand for cand in legal if cand.get("object_id") == chosen_target_id), None)
        if chosen is None:
            return None
    return {
        "name": original_spell.get("name"),
        "controller": controller,
        "is_copy": True,
        "is_cast": False,
        "zone": "stack",
        "target_id": chosen["object_id"],
        "targets": (chosen["object_id"],),
        "x_value": original_spell.get("x_value"),
        "modes": tuple(original_spell.get("modes", ())),
        "additional_costs_paid": tuple(original_spell.get("additional_costs_paid", ())),
        "can_pay_additional_costs": False,
    }


# ---------------------------------------------------------------------------
# 5. Filigree Racer
# ---------------------------------------------------------------------------


def resolve_filigree_racer_attack_jump_start(
    *,
    energy_available: int,
    pay_energy: bool,
    target_card_id: str | None,
    target_types: Iterable[str],
    target_zone: str,
    target_owner: str,
    controller: str,
) -> dict[str, Any] | None:
    """Resolve Filigree Racer's attack reflexive trigger to grant jump-start."""
    if not pay_energy or energy_available < 2:
        return None
    types_norm = {t.strip().casefold() for t in target_types}
    if (
        not target_card_id
        or target_zone != "graveyard"
        or target_owner != controller
        or not (types_norm & {"instant", "sorcery"})
    ):
        return None
    return {
        "energy_paid": 2,
        "remaining_energy": energy_available - 2,
        "target_card_id": target_card_id,
        "granted_keyword": "jump-start",
        "duration": "until_end_of_turn",
    }


def jump_start_cast_requirements(
    *,
    card_types: Iterable[str],
    has_alternative_cost: bool,
) -> dict[str, Any]:
    """Return timing, additional cost, and leave-stack exile rules for jump-start."""
    types_norm = {t.strip().casefold() for t in card_types}
    timing = "instant" if "instant" in types_norm else "sorcery"
    return {
        "requires_discard_as_additional_cost": True,
        "allows_alternative_cost": has_alternative_cost,
        "timing": timing,
        "exile_on_leave_stack": True,
    }


__all__ = [
    "CAP_DARK_DEPTHS_REMOVE_COUNTER",
    "CAP_DARK_DEPTHS_STATE_TRIGGER",
    "CAP_DESERT_WARFARE_RETURN",
    "CAP_DESERT_WARFARE_TOKENS",
    "CAP_DISA_LHURGOYF_RETURN",
    "CAP_DISA_TARMOGOYF_TOKEN",
    "CAP_FILIGREE_RACER_JUMP_START",
    "CAP_MAGMARCH_COPY_SPELL",
    "DARK_DEPTHS_REMOVE_COUNTER_DEPS",
    "DARK_DEPTHS_STATE_TRIGGER_DEPS",
    "DESERT_WARFARE_RETURN_DEPS",
    "DESERT_WARFARE_TOKENS_DEPS",
    "DISA_LHURGOYF_RETURN_DEPS",
    "DISA_TARMOGOYF_TOKEN_DEPS",
    "FILIGREE_RACER_JUMP_START_DEPS",
    "MAGMARCH_COPY_SPELL_DEPS",
    "DarkDepthsMaritLageSpec",
    "SandWarriorTokenSpec",
    "TarmogoyfTokenSpec",
    "dark_depths_should_state_trigger",
    "desert_warfare_watches_event",
    "disa_should_return_lhurgoyf",
    "jump_start_cast_requirements",
    "magmarch_can_trigger",
    "resolve_dark_depths_remove_ice_counter",
    "resolve_dark_depths_state_trigger",
    "resolve_desert_warfare_combat_tokens",
    "resolve_desert_warfare_delayed_return",
    "resolve_disa_combat_damage_tokens",
    "resolve_filigree_racer_attack_jump_start",
    "resolve_magmarch_spell_copy",
]
