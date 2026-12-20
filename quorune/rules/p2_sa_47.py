"""Typed rules runtime helpers for Stage A ``sa-47`` Commander precon cards.

Cards covered (5 residual cards wired; Canopy Gargantuan is already exact):
1. Betor, Ancestor's Voice — End-step +1/+1 counters from life gained this turn + reanimate from life lost this turn.
2. Colfenor's Urn — Linked toughness>=4 graveyard exile trigger + end-step sacrifice/return at 3+ exiled cards.
3. Diviner of Mist — Attack mill 4 + free graveyard instant/sorcery cast (MV<=4) with exile replacement rider.
4. Eshki, Temur's Roar — Cast-creature-spell trigger: +1/+1 counter, draw at power>=4, damage to each opponent at power>=6.
5. Expel the Interlopers — Choose an integer in [0, 10] inclusive; destroy all creatures with power >= chosen number.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

BETOR_CAPABILITY = "trigger.end_step.life_gained_counters_life_lost_reanimate"
COLFENORS_URN_CAPABILITY = "artifact.linked_death_exile_three_end_step_sacrifice_return"
DIVINER_OF_MIST_CAPABILITY = "trigger.attack.mill_four_free_graveyard_instant_sorcery_exile"
ESHKI_CAPABILITY = "trigger.cast_creature.counter_power_threshold_draw_and_damage"
EXPEL_INTERLOPERS_CAPABILITY = "spell.destroy.choose_number_zero_to_ten_power_threshold"

BETOR_DEPS = (
    BETOR_CAPABILITY,
    "counter.producer.fixed_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.reanimate.fixed_target_set",
)
COLFENORS_URN_DEPS = (
    COLFENORS_URN_CAPABILITY,
    "permanent.sacrifice.fixed_source",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
DIVINER_OF_MIST_DEPS = (
    DIVINER_OF_MIST_CAPABILITY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
ESHKI_DEPS = (
    ESHKI_CAPABILITY,
    "counter.producer.fixed_effect",
    "trigger.event.normalized_public_action",
    "trigger.event.spell_cast_creature_target",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)
EXPEL_INTERLOPERS_DEPS = (EXPEL_INTERLOPERS_CAPABILITY,)


@dataclass(frozen=True, slots=True)
class BetorEndStepResult:
    counter_target_id: str | None
    plus_one_counters_added: int
    reanimated_card_id: str | None


def resolve_betor_end_step(
    *,
    life_gained_this_turn: int,
    life_lost_this_turn: int,
    target_creature_id: str | None = None,
    target_creature_is_other: bool = True,
    target_creature_controlled: bool = True,
    graveyard_target: Mapping[str, Any] | None = None,
) -> BetorEndStepResult:
    """Resolve Betor, Ancestor's Voice's end-step triggered ability."""
    gained = max(0, int(life_gained_this_turn))
    lost = max(0, int(life_lost_this_turn))

    counter_target: str | None = None
    counters = 0
    if target_creature_id is not None:
        if not target_creature_is_other:
            raise ValueError("Betor cannot target itself for +1/+1 counters")
        if not target_creature_controlled:
            raise ValueError("Betor counter target must be a creature you control")
        counter_target = str(target_creature_id)
        counters = gained

    reanimated_id: str | None = None
    if graveyard_target is not None:
        card_types = {str(t).casefold() for t in graveyard_target.get("types", ())}
        if "creature" not in card_types:
            raise ValueError("Betor graveyard target must be a creature card")
        mana_value = int(graveyard_target["mana_value"])
        if mana_value > lost:
            raise ValueError(
                f"Betor graveyard target mana value {mana_value} exceeds life lost this turn ({lost})"
            )
        reanimated_id = str(graveyard_target["card_id"])

    return BetorEndStepResult(
        counter_target_id=counter_target,
        plus_one_counters_added=counters,
        reanimated_card_id=reanimated_id,
    )


@dataclass(frozen=True, slots=True)
class ColfenorsUrnState:
    source_controller: str
    exiled_card_ids: tuple[str, ...] = ()
    source_on_battlefield: bool = True


@dataclass(frozen=True, slots=True)
class ColfenorsUrnDeathResult:
    state: ColfenorsUrnState
    triggered: bool
    exiled: bool
    token_ceased_to_exist: bool


@dataclass(frozen=True, slots=True)
class ColfenorsUrnEndStepResult:
    state: ColfenorsUrnState
    triggered: bool
    sacrificed: bool
    returned_card_ids: tuple[str, ...]


def handle_colfenors_urn_death_trigger(
    state: ColfenorsUrnState,
    *,
    card_id: str,
    graveyard_owner: str,
    toughness: int,
    is_token: bool = False,
    player_chooses_exile: bool = True,
) -> ColfenorsUrnDeathResult:
    """Resolve Colfenor's Urn's first ability when a creature dies.

    Per Scryfall ruling 46183 (2007-10-01): a token creature with toughness 4 or greater
    triggers the ability, but ceases to exist before Colfenor's Urn can exile it.
    """
    if graveyard_owner != state.source_controller or int(toughness) < 4:
        return ColfenorsUrnDeathResult(
            state=state,
            triggered=False,
            exiled=False,
            token_ceased_to_exist=False,
        )
    if is_token:
        return ColfenorsUrnDeathResult(
            state=state,
            triggered=True,
            exiled=False,
            token_ceased_to_exist=True,
        )
    if not player_chooses_exile:
        return ColfenorsUrnDeathResult(
            state=state,
            triggered=True,
            exiled=False,
            token_ceased_to_exist=False,
        )
    new_exiled = state.exiled_card_ids + (str(card_id),)
    return ColfenorsUrnDeathResult(
        state=ColfenorsUrnState(
            source_controller=state.source_controller,
            exiled_card_ids=new_exiled,
            source_on_battlefield=state.source_on_battlefield,
        ),
        triggered=True,
        exiled=True,
        token_ceased_to_exist=False,
    )


def resolve_colfenors_urn_end_step(
    state: ColfenorsUrnState,
    *,
    trigger_controller: str,
    sacrifice_succeeded: bool = True,
) -> ColfenorsUrnEndStepResult:
    """Resolve Colfenor's Urn's end-step linked return ability.

    Per Scryfall ruling 46185 (2007-10-01): checks cumulative cards exiled with this
    artifact over the entire game (3 or more).
    Per Scryfall ruling 46184 (2007-10-01): forces sacrifice; if the Urn is not sacrificed
    (for example, it left the battlefield or changed controllers), exiled cards are not returned.
    """
    if len(state.exiled_card_ids) < 3:
        return ColfenorsUrnEndStepResult(
            state=state,
            triggered=False,
            sacrificed=False,
            returned_card_ids=(),
        )
    can_sacrifice = (
        state.source_on_battlefield
        and state.source_controller == trigger_controller
        and sacrifice_succeeded
    )
    if not can_sacrifice:
        return ColfenorsUrnEndStepResult(
            state=state,
            triggered=True,
            sacrificed=False,
            returned_card_ids=(),
        )
    returned = state.exiled_card_ids
    new_state = ColfenorsUrnState(
        source_controller=state.source_controller,
        exiled_card_ids=(),
        source_on_battlefield=False,
    )
    return ColfenorsUrnEndStepResult(
        state=new_state,
        triggered=True,
        sacrificed=True,
        returned_card_ids=returned,
    )


@dataclass(frozen=True, slots=True)
class DivinerAttackResult:
    milled_card_ids: tuple[str, ...]
    remaining_library_ids: tuple[str, ...]
    cast_card_id: str | None
    cast_without_paying: bool
    exile_if_put_into_graveyard: bool


def resolve_diviner_of_mist_attack(
    library: Sequence[Mapping[str, Any]],
    graveyard: Sequence[Mapping[str, Any]],
    *,
    chosen_card_id: str | None = None,
) -> DivinerAttackResult:
    """Resolve Diviner of Mist's attack trigger: mill 4, optional free graveyard cast (MV <= 4)."""
    milled = tuple(library[:4])
    remaining = tuple(library[4:])
    available = {str(card["card_id"]): card for card in (*graveyard, *milled)}

    if chosen_card_id is None:
        return DivinerAttackResult(
            milled_card_ids=tuple(str(c["card_id"]) for c in milled),
            remaining_library_ids=tuple(str(c["card_id"]) for c in remaining),
            cast_card_id=None,
            cast_without_paying=False,
            exile_if_put_into_graveyard=False,
        )

    card = available.get(str(chosen_card_id))
    if card is None:
        raise ValueError(f"Chosen card {chosen_card_id!r} is not in graveyard after milling")
    card_types = {str(t).casefold() for t in card.get("types", ())}
    if not (card_types & {"instant", "sorcery"}):
        raise ValueError("Diviner of Mist can only cast an instant or sorcery spell")
    mana_value = int(card["mana_value"])
    if mana_value > 4:
        raise ValueError(
            f"Diviner of Mist requires mana value 4 or less, got {mana_value}"
        )
    return DivinerAttackResult(
        milled_card_ids=tuple(str(c["card_id"]) for c in milled),
        remaining_library_ids=tuple(str(c["card_id"]) for c in remaining),
        cast_card_id=str(chosen_card_id),
        cast_without_paying=True,
        exile_if_put_into_graveyard=True,
    )


def apply_diviner_cast_graveyard_replacement(
    *,
    exile_if_put_into_graveyard: bool,
    destination_zone: str,
) -> str:
    """Redirect a Diviner-cast spell from graveyard to exile; leave other destinations unchanged."""
    dest = destination_zone.casefold()
    if exile_if_put_into_graveyard and dest == "graveyard":
        return "exile"
    return dest


@dataclass(frozen=True, slots=True)
class EshkiTriggerResult:
    counters_added: int
    new_eshki_power: int
    cards_drawn: int
    damage_per_opponent: dict[str, int]


def resolve_eshki_cast_creature(
    *,
    eshki_power: int,
    spell_power: int,
    opponent_ids: Sequence[str],
) -> EshkiTriggerResult:
    """Resolve Eshki, Temur's Roar's cast-creature-spell trigger."""
    new_power = int(eshki_power) + 1
    sp = int(spell_power)
    cards_drawn = 1 if sp >= 4 else 0
    damage = (
        {str(opp): new_power for opp in opponent_ids}
        if sp >= 6
        else {}
    )
    return EshkiTriggerResult(
        counters_added=1,
        new_eshki_power=new_power,
        cards_drawn=cards_drawn,
        damage_per_opponent=damage,
    )


def resolve_expel_the_interlopers(
    creatures: Sequence[Mapping[str, Any]],
    *,
    chosen_number: int,
) -> tuple[str, ...]:
    """Destroy all creatures with power >= chosen_number (integer in [0, 10] inclusive).

    Per Scryfall ruling 36697 (2023-09-01): the numbers you may choose include 0 and 10.
    """
    if type(chosen_number) is not int or not (0 <= chosen_number <= 10):
        raise ValueError(
            f"Expel the Interlopers requires an integer between 0 and 10 inclusive, got {chosen_number!r}"
        )
    return tuple(
        str(creature["card_id"])
        for creature in creatures
        if int(creature["power"]) >= chosen_number
    )


__all__ = [
    "BETOR_CAPABILITY",
    "BETOR_DEPS",
    "BetorEndStepResult",
    "COLFENORS_URN_CAPABILITY",
    "COLFENORS_URN_DEPS",
    "ColfenorsUrnDeathResult",
    "ColfenorsUrnEndStepResult",
    "ColfenorsUrnState",
    "DIVINER_OF_MIST_CAPABILITY",
    "DIVINER_OF_MIST_DEPS",
    "DivinerAttackResult",
    "ESHKI_CAPABILITY",
    "ESHKI_DEPS",
    "EXPEL_INTERLOPERS_CAPABILITY",
    "EXPEL_INTERLOPERS_DEPS",
    "EshkiTriggerResult",
    "apply_diviner_cast_graveyard_replacement",
    "handle_colfenors_urn_death_trigger",
    "resolve_betor_end_step",
    "resolve_colfenors_urn_end_step",
    "resolve_diviner_of_mist_attack",
    "resolve_eshki_cast_creature",
    "resolve_expel_the_interlopers",
]
