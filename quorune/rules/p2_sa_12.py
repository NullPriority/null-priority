"""Typed rules helpers for Stage A ``sa-12`` (4 residual newest Commander cards).

Cards covered with residual nodes:
- ``Goddric, Cloaked Reveler`` (``front:n2`` Celebration static ability; ``front:n1`` Haste preserved)
- ``Kalitas, Traitor of Ghet`` (``front:n2`` opponent nontoken dies replacement; ``front:n1`` Lifelink & ``front:n3`` activated ability preserved)
- ``Pugnacious Hammerskull`` (``front:n1`` attack trigger putting a stun counter if no other Dinosaur at declaration)
- ``Sarkhan, Dragon Ascendant`` (``front:n1`` ETB behold Dragon -> Treasure; ``front:n2`` Dragon ETB -> +1/+1 counter, Dragon type, flying)

Already-``exact`` cards left untouched by this wave:
- ``Cemetery Recruitment`` (``fixed-graveyard-return-subtype-draw-v1``)
- ``Defy Death`` (``fixed-reanimation-subtype-counters-v1``)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from .p2_common import has_subtype, is_creature

FAMILY_CARDS: tuple[str, ...] = (
    "Cemetery Recruitment",
    "Defy Death",
    "Goddric, Cloaked Reveler",
    "Kalitas, Traitor of Ghet",
    "Pugnacious Hammerskull",
    "Sarkhan, Dragon Ascendant",
)

WIRED_CARDS: tuple[str, ...] = (
    "Goddric, Cloaked Reveler",
    "Kalitas, Traitor of Ghet",
    "Pugnacious Hammerskull",
    "Sarkhan, Dragon Ascendant",
)

GODDRIC_CAPABILITY = "static.celebration.become_dragon_4_4_flying_firebreathing"
KALITAS_CAPABILITY = "replacement.dies.opponent_nontoken_exile_create_zombie"
PUGNACIOUS_HAMMERSKULL_CAPABILITY = (
    "trigger.attack.intervening_if_no_other_dinosaur_stun_counter"
)
SARKHAN_BEHOLD_CAPABILITY = "trigger.etb.optional_behold_dragon_create_treasure"
SARKHAN_DRAGON_ETB_CAPABILITY = (
    "trigger.etb.controlled_dragon_counter_become_dragon_flying"
)

GODDRIC_FIREBREATHING_ABILITY = (
    "{R}: Dragons you control get +1/+0 until end of turn."
)


# ---------------------------------------------------------------------------
# Goddric, Cloaked Reveler
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GoddricCharacteristics:
    celebration_active: bool
    creature_types: tuple[str, ...]
    base_power: int
    base_toughness: int
    has_flying: bool
    has_haste: bool
    has_firebreathing: bool


def goddric_celebration_active(nonland_permanents_entered_this_turn: int) -> bool:
    """Return True if Celebration is active (2+ nonland permanents entered this turn).

    Per Scryfall rulings 17104 and 17105, Celebration only cares whether two or
    more nonland permanents entered under your control this turn; it does not
    scale beyond two and does not require those permanents to remain.
    """
    return nonland_permanents_entered_this_turn >= 2


def evaluate_goddric_characteristics(
    *,
    nonland_permanents_entered_this_turn: int,
    abilities_removed: bool = False,
) -> GoddricCharacteristics:
    """Evaluate Goddric's characteristics in layer order (CR 613).

    Per Scryfall ruling 17102, if an effect causes Goddric to lose all abilities
    during a turn in which Celebration is already active, he remains a Dragon
    with base power and toughness 4/4 (layers 4 and 7b apply before layer 6
    ability removal), while flying, haste, and the firebreathing ability are lost.
    """
    active = goddric_celebration_active(nonland_permanents_entered_this_turn)
    if active:
        return GoddricCharacteristics(
            celebration_active=True,
            creature_types=("Dragon",),
            base_power=4,
            base_toughness=4,
            has_flying=not abilities_removed,
            has_haste=not abilities_removed,
            has_firebreathing=not abilities_removed,
        )
    return GoddricCharacteristics(
        celebration_active=False,
        creature_types=("Human", "Noble"),
        base_power=3,
        base_toughness=3,
        has_flying=False,
        has_haste=not abilities_removed,
        has_firebreathing=False,
    )


def resolve_goddric_firebreathing(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> tuple[str, ...]:
    """Return object IDs of Dragons you control that get +1/+0 until end of turn.

    Per Scryfall ruling 17107, Goddric's activated ability locks in only Dragons
    you control at the time it resolves; Dragons entering later are unaffected.
    """
    affected = [
        str(card["object_id"])
        for card in battlefield
        if card.get("controller") == controller
        and has_subtype(card, "Dragon")
    ]
    return tuple(affected)


# ---------------------------------------------------------------------------
# Kalitas, Traitor of Ghet
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KalitasDeathEventResult:
    exiled_ids: tuple[str, ...]
    graveyard_ids: tuple[str, ...]
    dies_triggered_ids: tuple[str, ...]
    created_zombie_tokens: int


def kalitas_can_sacrifice_for_ability(
    kalitas_object_id: str,
    candidate: Mapping[str, Any],
    *,
    controller: str,
) -> bool:
    """Return True if ``candidate`` can be sacrificed for Kalitas's activated ability.

    Per Scryfall ruling 71328, Kalitas itself can never be sacrificed to pay for
    ``{2}{B}, Sacrifice another Vampire or Zombie:``, even if it becomes a Zombie.
    """
    if str(candidate.get("object_id")) == kalitas_object_id:
        return False
    if candidate.get("controller") != controller:
        return False
    return has_subtype(candidate, "Vampire") or has_subtype(candidate, "Zombie")


def apply_kalitas_death_replacement(
    dying_objects: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    kalitas_on_battlefield_before_event: bool = True,
) -> KalitasDeathEventResult:
    """Apply Kalitas's replacement effect to a simultaneous batch of dying objects.

    Rules modeled (Scryfall rulings 71326, 71327, 71329):
    - Nontoken creatures an opponent controls are exiled instead of dying, do
      not trigger ``dies`` triggers, and each creates a 2/2 black Zombie token
      under ``controller``.
    - Tokens an opponent controls still go to their owner's graveyard and
      trigger ``dies`` triggers; they are not replaced.
    - If Kalitas dies simultaneously with opponent nontoken creatures, its
      replacement effect still applies to them (``kalitas_on_battlefield_before_event=True``).
    """
    exiled_ids: list[str] = []
    graveyard_ids: list[str] = []
    dies_triggered_ids: list[str] = []
    created_zombies = 0

    for obj in dying_objects:
        oid = str(obj["object_id"])
        is_token = bool(obj.get("is_token", False))
        is_opponent_creature = (
            obj.get("controller") != controller and is_creature(obj)
        )
        if (
            kalitas_on_battlefield_before_event
            and is_opponent_creature
            and not is_token
        ):
            exiled_ids.append(oid)
            created_zombies += 1
        else:
            graveyard_ids.append(oid)
            dies_triggered_ids.append(oid)

    return KalitasDeathEventResult(
        exiled_ids=tuple(exiled_ids),
        graveyard_ids=tuple(graveyard_ids),
        dies_triggered_ids=tuple(dies_triggered_ids),
        created_zombie_tokens=created_zombies,
    )


# ---------------------------------------------------------------------------
# Pugnacious Hammerskull
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PugnaciousHammerskullResult:
    triggered: bool
    stun_counters_added: int


def resolve_pugnacious_hammerskull_attack_trigger(
    *,
    declared_with_other_dinosaur: bool,
    controls_other_dinosaur_at_resolution: bool,
) -> PugnaciousHammerskullResult:
    """Resolve Pugnacious Hammerskull's attack trigger.

    Per Scryfall ruling 69179, the trigger condition is checked only when
    Pugnacious Hammerskull is declared as an attacker. Whether you control
    another Dinosaur at resolution does not prevent placing the stun counter.
    """
    _ = controls_other_dinosaur_at_resolution
    if declared_with_other_dinosaur:
        return PugnaciousHammerskullResult(triggered=False, stun_counters_added=0)
    return PugnaciousHammerskullResult(triggered=True, stun_counters_added=1)


# ---------------------------------------------------------------------------
# Sarkhan, Dragon Ascendant
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SarkhanBeholdResult:
    beheld: bool
    chosen_id: str | None
    treasures_created: int


@dataclass(frozen=True, slots=True)
class SarkhanDragonEtbResult:
    triggered: bool
    plus_one_counters_added: int
    added_subtypes: tuple[str, ...]
    granted_keywords: tuple[str, ...]


def behold_dragon_candidates(
    battlefield: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> tuple[str, ...]:
    """Return eligible Dragon object IDs to behold (battlefield or hand).

    Rules modeled (Scryfall rulings 35927 and 35929):
    - Only objects with the ``Dragon`` subtype qualify (cards that merely
      mention Dragons are excluded).
    - A Dragon card in hand that is already revealed may still be revealed
      again to behold a Dragon.
    """
    candidates: list[str] = []
    for perm in battlefield:
        if perm.get("controller") == controller and has_subtype(perm, "Dragon"):
            candidates.append(str(perm["object_id"]))
    for card in hand:
        if card.get("owner", controller) == controller and has_subtype(card, "Dragon"):
            candidates.append(str(card["object_id"]))
    return tuple(candidates)


def resolve_sarkhan_etb_trigger(
    battlefield: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    chosen_id: str | None,
) -> SarkhanBeholdResult:
    """Resolve Sarkhan's ETB behold-a-Dragon trigger.

    Per Scryfall ruling 35928, once a Dragon is beheld, the Treasure token is
    created regardless of what happens to that permanent or card afterwards.
    """
    if chosen_id is None:
        return SarkhanBeholdResult(beheld=False, chosen_id=None, treasures_created=0)
    eligible = set(behold_dragon_candidates(battlefield, hand, controller=controller))
    if chosen_id not in eligible:
        raise ValueError(f"Object {chosen_id!r} is not an eligible Dragon to behold")
    return SarkhanBeholdResult(beheld=True, chosen_id=chosen_id, treasures_created=1)


def resolve_sarkhan_dragon_etb_trigger(
    entering_object: Mapping[str, Any],
    *,
    controller: str,
) -> SarkhanDragonEtbResult:
    """Resolve Sarkhan's 'Whenever a Dragon you control enters' trigger."""
    if entering_object.get("controller") != controller or not has_subtype(entering_object, "Dragon"):
        return SarkhanDragonEtbResult(
            triggered=False,
            plus_one_counters_added=0,
            added_subtypes=(),
            granted_keywords=(),
        )
    return SarkhanDragonEtbResult(
        triggered=True,
        plus_one_counters_added=1,
        added_subtypes=("Dragon",),
        granted_keywords=("flying",),
    )


__all__ = [
    "FAMILY_CARDS",
    "GODDRIC_CAPABILITY",
    "GODDRIC_FIREBREATHING_ABILITY",
    "GoddricCharacteristics",
    "KALITAS_CAPABILITY",
    "KalitasDeathEventResult",
    "PUGNACIOUS_HAMMERSKULL_CAPABILITY",
    "PugnaciousHammerskullResult",
    "SARKHAN_BEHOLD_CAPABILITY",
    "SARKHAN_DRAGON_ETB_CAPABILITY",
    "SarkhanBeholdResult",
    "SarkhanDragonEtbResult",
    "WIRED_CARDS",
    "apply_kalitas_death_replacement",
    "behold_dragon_candidates",
    "evaluate_goddric_characteristics",
    "goddric_celebration_active",
    "has_subtype",
    "is_creature",
    "kalitas_can_sacrifice_for_ability",
    "resolve_goddric_firebreathing",
    "resolve_pugnacious_hammerskull_attack_trigger",
    "resolve_sarkhan_dragon_etb_trigger",
    "resolve_sarkhan_etb_trigger",
]

# CR 701 Behold and CR 611.2c locked source characteristics.
BEHOLD_TEMPLATE = "optional-behold-subtype-treasure-v1"
FORM_TEMPLATE = "controlled-subtype-entry-counter-form-v1"
FORM_FIELD = "entry_subtype_form_version"
ENTRY_CAPS = ("trigger.event.normalized_zone_change", "trigger.placement.apnap")
FORM_CAPS = (*ENTRY_CAPS, SARKHAN_DRAGON_ETB_CAPABILITY, "counter.producer.fixed_effect",
             "counter.producer.fixed_event_trigger", "combat.block.flying",
             "continuous.resolution.fixed_source_characteristics_until_end_of_turn")


from ..colored_hand_reveal_model import OptionalBeholdTreasure


def form_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "subtypes", "op": "contains_any", "value": ["dragon"]},
    ]}


def form_effects():
    from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION
    return (
        {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
         "amount": 1, "source": "$source"},
        {"op": CHARACTERISTIC_OPERATION, "card": "$source.zone_object", FORM_FIELD: 1},
    )


def entry_form_dependencies(program):
    from ..replacement.immutable import FrozenMap
    if not any(FORM_FIELD in effect for effect in program.effects):
        if SARKHAN_DRAGON_ETB_CAPABILITY in program.capability_dependencies:
            raise ValueError("Missing source form instruction")
        return ()
    if (program.event != "permanent.enter" or program.active_zone != "battlefield"
            or program.provenance.get("template_id") != FORM_TEMPLATE
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(form_condition())
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, form_effects()))
            or type(program.effects[0]["amount"]) is not int or type(program.effects[1][FORM_FIELD]) is not int):
        raise ValueError("Subtype entry requires one counter then the original temporary form")
    return FORM_CAPS


def apply_entry_form(host, effect, *, actor, reason):
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
    )
    from ..errors import GameRuleError
    frame = ResolutionEffectSource.from_effect(effect)
    data = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
    if (type(data.get(FORM_FIELD)) is not int or data != {**form_effects()[1], "card": data.get("card")}):
        raise GameRuleError("Invalid subtype entry form")
    source = host.state.cards.get(frame.object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != frame.logical_object_id or source.ref != data["card"]):
        return ()
    components = (
        ResolutionContinuousComponent(Layer.TYPE, "4", (
            ContinuousOperation("add_types", ("Dragon",), field="subtypes"),)),
        ResolutionContinuousComponent(Layer.ABILITY, "6", (ContinuousOperation("add_ability", "Flying"),)),
    )
    return create_resolution_continuous_effect_components(
        host, source=frame, targets=(source,), components=components,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
