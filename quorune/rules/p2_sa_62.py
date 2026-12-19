"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-62``.

Cards covered:
1. Tamiyo, Field Researcher — +1 delayed combat-damage draw trigger (up to two
   target creatures, persists if Tamiyo leaves, triggers once per creature) and
   -7 draw 3 + Omniscience emblem (hand only, X=0, no other alternative costs).
2. Tenuous Truce — Enchanted opponent end-step mutual draw and mutual attack
   Aura sacrifice trigger.
3. Zinnia, Valley's Voice — +X/+0 for other controlled creatures with base power 1
   and granting offspring {2} to creature spells you cast.
4. Aether Refinery — Multiplicative {E} doubling replacement effect and {T} gain
   {E} then optionally pay 1+ {E} for an X/X black Aetherborn token.
5. Aetherstorm Roc — Attack trigger with optional {E}{E} payment for a +1/+1
   counter and tapping up to one target creature defending player controls.
6. Aggressive Biomancy — Create X token copies of target controlled creature
   except they have an ETB optional fight trigger.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Capability IDs
CAP_TAMIYO_COMBAT_DRAW = "activation.loyalty.delayed_combat_damage_draw"
CAP_TAMIYO_OMNISCIENCE_EMBLEM = "activation.loyalty.draw_three_omniscience_emblem"
CAP_TENUOUS_TRUCE_END_STEP = "trigger.end_step.enchanted_opponent_mutual_draw"
CAP_TENUOUS_TRUCE_SACRIFICE = "trigger.attack.mutual_aura_sacrifice"
CAP_ZINNIA_BASE_POWER_PUMP = "continuous.pt.plus_x_other_base_power_one"
CAP_ZINNIA_OFFSPRING_GRANT = "continuous.cast_grant.creature_spells_offspring_two"
CAP_AETHER_REFINERY_DOUBLE_ENERGY = "replacement.counter.double_energy_received"
CAP_AETHER_REFINERY_TOKEN = "activation.energy.gain_and_pay_x_aetherborn_token"
CAP_AETHERSTORM_ROC_ATTACK = "trigger.attack.pay_two_energy_counter_and_tap"
CAP_AGGRESSIVE_BIOMANCY = "spell.copy.x_tokens_with_etb_fight"

TAMIYO_COMBAT_DRAW_DEPS = (
    CAP_TAMIYO_COMBAT_DRAW,
    "zone.draw.library_to_hand",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
TAMIYO_EMBLEM_DEPS = (
    CAP_TAMIYO_OMNISCIENCE_EMBLEM,
    "zone.draw.library_to_hand",
    "activation.loyalty.draw_then_command_emblem",
)
TENUOUS_TRUCE_END_STEP_DEPS = (
    CAP_TENUOUS_TRUCE_END_STEP,
    "zone.draw.library_to_hand",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
TENUOUS_TRUCE_SACRIFICE_DEPS = (
    CAP_TENUOUS_TRUCE_SACRIFICE,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
ZINNIA_BASE_POWER_PUMP_DEPS = (
    CAP_ZINNIA_BASE_POWER_PUMP,
    "continuous.ability.fixed_query_keyword_grant",
)
ZINNIA_OFFSPRING_GRANT_DEPS = (
    CAP_ZINNIA_OFFSPRING_GRANT,
    "token.creation.fixed_definition",
    "continuous.ability.fixed_query_keyword_grant",
)
AETHER_REFINERY_DOUBLE_ENERGY_DEPS = (
    CAP_AETHER_REFINERY_DOUBLE_ENERGY,
    "counter.producer.fixed_permanent_set_effect",
)
AETHER_REFINERY_TOKEN_DEPS = (
    CAP_AETHER_REFINERY_TOKEN,
    "activation.energy.fixed_payment",
    "token.creation.fixed_definition",
)
AETHERSTORM_ROC_ATTACK_DEPS = (
    CAP_AETHERSTORM_ROC_ATTACK,
    "activation.energy.fixed_payment",
    "counter.producer.fixed_permanent_set_effect",
    "activation.selected_tap.fixed",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
AGGRESSIVE_BIOMANCY_DEPS = (
    CAP_AGGRESSIVE_BIOMANCY,
    "token.creation.fixed_definition",
    "token.creation.fixed_opponent_fights",
)

NON_COPIABLE_KEYS = frozenset(
    {"counters", "tapped", "attachments", "non_copy_effects", "summoning_sick", "damage"}
)
AGGRESSIVE_BIOMANCY_FIGHT_TEXT = (
    "When this token enters, it fights up to one target creature you don't control."
)


def _copy_copiable_characteristics(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Return only copiable values, stripping non-copy battlefield state."""
    base = raw.get("copied_values")
    source = base if isinstance(base, Mapping) else raw
    copied = {k: v for k, v in source.items() if k not in NON_COPIABLE_KEYS and k != "copied_values"}
    if copied.get("has_x_in_mana_cost"):
        copied["mana_cost_x_value"] = 0
    return copied


# ---------------------------------------------------------------------------
# 1. Tamiyo, Field Researcher
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TamiyoCombatDrawTrigger:
    """Delayed trigger created by Tamiyo's +1 loyalty ability."""

    controller: str
    target_creature_ids: tuple[str, ...]
    active: bool = True


def create_tamiyo_combat_draw_trigger(
    controller: str,
    target_creature_ids: Sequence[str],
) -> TamiyoCombatDrawTrigger:
    """Create Tamiyo's +1 delayed trigger for up to two target creatures."""
    unique_targets = tuple(dict.fromkeys(target_creature_ids))
    if len(unique_targets) > 2:
        raise ValueError("Tamiyo's +1 ability can target at most two creatures")
    return TamiyoCombatDrawTrigger(controller=controller, target_creature_ids=unique_targets)


def resolve_tamiyo_combat_damage_events(
    trigger: TamiyoCombatDrawTrigger,
    damage_events: Sequence[Mapping[str, Any]],
    *,
    is_controller_next_turn_started: bool = False,
    tamiyo_on_battlefield: bool = True,
) -> dict[str, Any]:
    """Resolve combat damage events against Tamiyo's delayed draw trigger.

    Per Scryfall rulings (2025-01-24):
    - Applies to targeted creatures regardless of controller; Tamiyo's controller draws.
    - Persists even if Tamiyo has left the battlefield.
    - Triggers once per targeted creature that deals combat damage.
    """
    _ = tamiyo_on_battlefield  # Explicitly does not depend on Tamiyo remaining in play.
    if not trigger.active or is_controller_next_turn_started:
        return {"draws": 0, "drawer": trigger.controller, "expired": True, "triggered_by": ()}
    target_set = set(trigger.target_creature_ids)
    triggered_by = tuple(
        str(ev["source_id"])
        for ev in damage_events
        if ev.get("is_combat_damage", True)
        and int(ev.get("amount", 0)) > 0
        and ev.get("source_id") in target_set
    )
    return {
        "draws": len(triggered_by),
        "drawer": trigger.controller,
        "expired": False,
        "triggered_by": triggered_by,
    }


@dataclass(frozen=True, slots=True)
class TamiyoEmblemState:
    """Emblem created by Tamiyo's -7 loyalty ability."""

    controller: str
    text: str = "You may cast spells from your hand without paying their mana costs."


def resolve_tamiyo_ultimate(controller: str) -> dict[str, Any]:
    """Resolve Tamiyo's -7: draw 3 cards and get the free-cast emblem."""
    return {
        "drawer": controller,
        "draw_count": 3,
        "emblem": TamiyoEmblemState(controller=controller),
    }


def evaluate_tamiyo_emblem_cast(
    emblem: TamiyoEmblemState,
    *,
    caster: str,
    zone: str,
    has_x_in_mana_cost: bool = False,
    chosen_x: int = 0,
    chosen_alternative_cost: str | None = None,
    mandatory_additional_costs_paid: bool = True,
    optional_additional_costs_paid: bool = False,
) -> dict[str, Any]:
    """Validate casting a spell with Tamiyo's emblem (CR 118.9 / 2025-01-24 rulings)."""
    if caster != emblem.controller:
        return {"allowed": False, "reason": "wrong_controller"}
    if zone != "hand":
        return {"allowed": False, "reason": "not_in_hand"}
    if chosen_alternative_cost is not None:
        return {"allowed": False, "reason": "cannot_combine_alternative_costs"}
    if has_x_in_mana_cost and chosen_x != 0:
        return {"allowed": False, "reason": "x_must_be_zero"}
    if not mandatory_additional_costs_paid:
        return {"allowed": False, "reason": "mandatory_additional_costs_unpaid"}
    return {
        "allowed": True,
        "mana_cost_paid": "{0}",
        "effective_x": 0 if has_x_in_mana_cost else None,
        "optional_additional_costs_paid": optional_additional_costs_paid,
    }


# ---------------------------------------------------------------------------
# 2. Tenuous Truce
# ---------------------------------------------------------------------------


def resolve_tenuous_truce_end_step(
    controller: str,
    enchanted_opponent: str,
    *,
    active_player: str,
) -> dict[str, int]:
    """At the beginning of enchanted opponent's end step, both players draw a card."""
    if active_player != enchanted_opponent:
        return {}
    return {controller: 1, enchanted_opponent: 1}


def tenuous_truce_should_sacrifice(
    controller: str,
    enchanted_opponent: str,
    *,
    attacker: str,
    defending_player: str | None = None,
    defending_planeswalker_controller: str | None = None,
) -> bool:
    """Return True if an attack declaration triggers Tenuous Truce's sacrifice."""
    attacked = defending_planeswalker_controller or defending_player
    if attacked is None:
        return False
    return (attacker == controller and attacked == enchanted_opponent) or (
        attacker == enchanted_opponent and attacked == controller
    )


# ---------------------------------------------------------------------------
# 3. Zinnia, Valley's Voice
# ---------------------------------------------------------------------------


def _effective_base_power(creature: Mapping[str, Any]) -> int:
    """Compute a creature's base power per CR 613.4b / 2024-07-26 rulings."""
    if creature.get("base_power_override") is not None:
        return int(creature["base_power_override"])
    if creature.get("cda_power") is not None:
        return int(creature["cda_power"])
    return int(creature.get("printed_power", creature.get("power", 0)))


def compute_zinnia_power_bonus(
    zinnia_object_id: str,
    controller: str,
    battlefield_creatures: Sequence[Mapping[str, Any]],
) -> int:
    """Return X where Zinnia gets +X/+0 for other creatures with base power 1."""
    return sum(
        1
        for creature in battlefield_creatures
        if creature.get("controller") == controller
        and creature.get("object_id") != zinnia_object_id
        and _effective_base_power(creature) == 1
    )


def evaluate_zinnia_offspring_cast(
    *,
    is_creature_spell: bool,
    offspring_payments: int,
) -> dict[str, Any]:
    """Validate optional offspring {2} payment while casting a creature spell."""
    if not is_creature_spell:
        return {"has_offspring": False, "offspring_paid": False, "additional_cost": None}
    if offspring_payments not in (0, 1):
        raise ValueError("Offspring cost may be paid at most once per spell")
    paid = offspring_payments == 1
    return {
        "has_offspring": True,
        "offspring_paid": paid,
        "additional_cost": "{2}" if paid else None,
    }


def resolve_zinnia_offspring_token(
    *,
    controller: str,
    offspring_paid: bool,
    spell_countered: bool,
    has_offspring_on_entry: bool,
    copiable_values: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Create the 1/1 token copy from offspring when all CR 702.175 conditions hold."""
    if not offspring_paid or spell_countered or not has_offspring_on_entry:
        return None
    token = _copy_copiable_characteristics(copiable_values)
    token["controller"] = controller
    token["power"] = 1
    token["toughness"] = 1
    token["is_token"] = True
    token["is_cast"] = False
    return token


# ---------------------------------------------------------------------------
# 4. Aether Refinery
# ---------------------------------------------------------------------------


def apply_aether_refinery_energy_replacement(amount: int, refinery_count: int) -> int:
    """Double energy counters received for each Aether Refinery controlled."""
    if amount <= 0 or refinery_count <= 0:
        return max(0, amount)
    return amount * (2 ** refinery_count)


def resolve_aether_refinery_activation(
    controller: str,
    *,
    current_energy: int,
    refinery_count: int,
    energy_to_pay: int,
) -> dict[str, Any]:
    """Resolve {T}: get {E}, then optionally pay 1+ {E} for an X/X Aetherborn."""
    gained = apply_aether_refinery_energy_replacement(1, refinery_count)
    available = current_energy + gained
    if energy_to_pay < 0 or energy_to_pay > available:
        raise ValueError("Cannot pay more energy than available or a negative amount")
    token: dict[str, Any] | None = None
    if energy_to_pay >= 1:
        token = {
            "controller": controller,
            "name": "Aetherborn",
            "types": ("Creature",),
            "subtypes": ("Aetherborn",),
            "colors": ("B",),
            "power": energy_to_pay,
            "toughness": energy_to_pay,
            "is_token": True,
        }
    return {
        "energy_gained": gained,
        "energy_paid": energy_to_pay,
        "energy_after": available - energy_to_pay,
        "token": token,
    }


# ---------------------------------------------------------------------------
# 5. Aetherstorm Roc
# ---------------------------------------------------------------------------


def resolve_aetherstorm_roc_attack(
    *,
    current_energy: int,
    pay_energy: bool,
    defending_player: str,
    target_creature_id: str | None = None,
    target_controller: str | None = None,
    target_is_legal: bool = True,
) -> dict[str, Any]:
    """Resolve Aetherstorm Roc's attack trigger per 2016-09-20 & 2024-06-07 rulings."""
    if target_creature_id is not None:
        if target_controller is not None and target_controller != defending_player:
            raise ValueError("Target creature must be controlled by the defending player")
        if not target_is_legal:
            return {
                "fizzled": True,
                "paid_energy": False,
                "energy_after": current_energy,
                "plus_one_counters_added": 0,
                "tapped_target_id": None,
            }
    can_pay = pay_energy and current_energy >= 2
    if not can_pay:
        return {
            "fizzled": False,
            "paid_energy": False,
            "energy_after": current_energy,
            "plus_one_counters_added": 0,
            "tapped_target_id": None,
        }
    return {
        "fizzled": False,
        "paid_energy": True,
        "energy_after": current_energy - 2,
        "plus_one_counters_added": 1,
        "tapped_target_id": target_creature_id,
    }


# ---------------------------------------------------------------------------
# 6. Aggressive Biomancy
# ---------------------------------------------------------------------------


def resolve_aggressive_biomancy(
    *,
    x_value: int,
    controller: str,
    target_is_legal: bool,
    copiable_values: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    """Create X token copies with the granted ETB fight triggered ability."""
    if x_value < 0:
        raise ValueError("X cannot be negative")
    if not target_is_legal or x_value == 0:
        return ()
    tokens: list[dict[str, Any]] = []
    for _ in range(x_value):
        tok = _copy_copiable_characteristics(copiable_values)
        tok["controller"] = controller
        tok["is_token"] = True
        tok["is_cast"] = False
        existing = tuple(tok.get("triggered_abilities", ()))
        tok["triggered_abilities"] = (*existing, AGGRESSIVE_BIOMANCY_FIGHT_TEXT)
        tokens.append(tok)
    return tuple(tokens)


def resolve_biomancy_token_etb_fight(
    *,
    token_id: str,
    token_controller: str,
    fight_target_id: str | None = None,
    fight_target_controller: str | None = None,
) -> dict[str, Any]:
    """Resolve the optional ETB fight trigger on a token made by Aggressive Biomancy."""
    if fight_target_id is None:
        return {"token_id": token_id, "fought": False, "target_id": None}
    if fight_target_controller == token_controller:
        raise ValueError("Aggressive Biomancy token can only fight a creature you don't control")
    return {"token_id": token_id, "fought": True, "target_id": fight_target_id}


__all__ = [
    "AETHERSTORM_ROC_ATTACK_DEPS",
    "AETHER_REFINERY_DOUBLE_ENERGY_DEPS",
    "AETHER_REFINERY_TOKEN_DEPS",
    "AGGRESSIVE_BIOMANCY_DEPS",
    "AGGRESSIVE_BIOMANCY_FIGHT_TEXT",
    "CAP_AETHERSTORM_ROC_ATTACK",
    "CAP_AETHER_REFINERY_DOUBLE_ENERGY",
    "CAP_AETHER_REFINERY_TOKEN",
    "CAP_AGGRESSIVE_BIOMANCY",
    "CAP_TAMIYO_COMBAT_DRAW",
    "CAP_TAMIYO_OMNISCIENCE_EMBLEM",
    "CAP_TENUOUS_TRUCE_END_STEP",
    "CAP_TENUOUS_TRUCE_SACRIFICE",
    "CAP_ZINNIA_BASE_POWER_PUMP",
    "CAP_ZINNIA_OFFSPRING_GRANT",
    "TAMIYO_COMBAT_DRAW_DEPS",
    "TAMIYO_EMBLEM_DEPS",
    "TENUOUS_TRUCE_END_STEP_DEPS",
    "TENUOUS_TRUCE_SACRIFICE_DEPS",
    "TamiyoCombatDrawTrigger",
    "TamiyoEmblemState",
    "ZINNIA_BASE_POWER_PUMP_DEPS",
    "ZINNIA_OFFSPRING_GRANT_DEPS",
    "apply_aether_refinery_energy_replacement",
    "compute_zinnia_power_bonus",
    "create_tamiyo_combat_draw_trigger",
    "evaluate_tamiyo_emblem_cast",
    "evaluate_zinnia_offspring_cast",
    "resolve_aether_refinery_activation",
    "resolve_aetherstorm_roc_attack",
    "resolve_aggressive_biomancy",
    "resolve_biomancy_token_etb_fight",
    "resolve_tamiyo_combat_damage_events",
    "resolve_tamiyo_ultimate",
    "resolve_tenuous_truce_end_step",
    "resolve_zinnia_offspring_token",
    "tenuous_truce_should_sacrifice",
]
