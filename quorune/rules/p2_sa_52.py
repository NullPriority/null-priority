"""Typed rule helpers and ruling invariants for Stage A wave ``sa-52``.

Cards covered:
1. Gate to the Afterlife (``5a682ec5-78e6-4238-b5c2-e94b7a8f8066``)
2. God-Pharaoh's Gift (``9f2d2fda-f098-4375-8fe9-63f929e3928c``)
3. Lost Monarch of Ifnir (``626a979f-bed7-4cb1-9ab7-c3f2bbe37781``)
4. Nissa, Worldsoul Speaker (``00037840-6089-42ec-8c5c-281f9f474504``)
5. On Wings of Gold (``3b6f608d-f27d-44cd-b0a1-0e1e1aa1c98a``)
6. Peema Aether-Seer (``4a00f56e-e558-4239-bc75-fb0af7639042``)
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

GATE_TO_THE_AFTERLIFE_NAME = "Gate to the Afterlife"
GOD_PHARAOHS_GIFT_NAME = "God-Pharaoh's Gift"
LOST_MONARCH_OF_IFNIR_NAME = "Lost Monarch of Ifnir"
NISSA_WORLDSOUL_SPEAKER_NAME = "Nissa, Worldsoul Speaker"
ON_WINGS_OF_GOLD_NAME = "On Wings of Gold"
PEEMA_AETHER_SEER_NAME = "Peema Aether-Seer"

PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
GATE_MIN_CREATURE_CARDS = 6
NISSA_ENERGY_ALT_COST = 8
LOST_MONARCH_AFFLICT = 3
LOST_MONARCH_MILL_COUNT = 3
PEEMA_BLOCK_ENERGY_COST = 3


def _norm_tokens(values: Iterable[str]) -> frozenset[str]:
    return frozenset(v.strip().casefold() for v in values if isinstance(v, str) and v.strip())


def _is_creature_card(card: Mapping[str, Any]) -> bool:
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return "creature" in _norm_tokens(left.split())


def _is_permanent_type_line(type_line: str) -> bool:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return bool(_norm_tokens(left.split()) & PERMANENT_TYPES)


# ---------------------------------------------------------------------------
# 1. Gate to the Afterlife
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GateSearchResult:
    """Result of resolving Gate to the Afterlife's activated search ability."""

    found_card_id: str | None
    source_zone: str | None
    put_onto_battlefield: bool
    library_shuffled: bool


def can_activate_gate_to_the_afterlife(graveyard_cards: Sequence[Mapping[str, Any]]) -> bool:
    """CR 602.5b: Activate only if there are six or more creature cards in your graveyard."""
    creature_count = sum(1 for card in graveyard_cards if _is_creature_card(card))
    return creature_count >= GATE_MIN_CREATURE_CARDS


def resolve_gate_to_the_afterlife_search(
    *,
    graveyard: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    library: Sequence[Mapping[str, Any]],
    search_library: bool = True,
    preferred_zone: str | None = None,
    shuffle_fn: Callable[[], None] | None = None,
) -> GateSearchResult:
    """Search graveyard, hand, and/or library for God-Pharaoh's Gift.

    CR 701.23: Shuffles the library if and only if the library was searched.
    """
    if not can_activate_gate_to_the_afterlife(graveyard):
        raise ValueError("Gate to the Afterlife requires six or more creature cards in your graveyard")

    zone_map: dict[str, Sequence[Mapping[str, Any]]] = {
        "graveyard": graveyard,
        "hand": hand,
    }
    if search_library:
        zone_map["library"] = library

    ordered_zones: list[str] = []
    if preferred_zone is not None:
        if preferred_zone not in zone_map:
            raise ValueError(f"Zone {preferred_zone!r} was not searched")
        ordered_zones.append(preferred_zone)
    for z in ("graveyard", "hand", "library"):
        if z in zone_map and z not in ordered_zones:
            ordered_zones.append(z)

    found_id: str | None = None
    found_zone: str | None = None
    for z in ordered_zones:
        for card in zone_map[z]:
            if str(card.get("name") or "") == GOD_PHARAOHS_GIFT_NAME:
                found_id = str(card.get("id") or card.get("object_id") or "")
                found_zone = z
                break
        if found_id is not None:
            break

    shuffled = False
    if search_library:
        if shuffle_fn is not None:
            shuffle_fn()
        shuffled = True

    return GateSearchResult(
        found_card_id=found_id,
        source_zone=found_zone,
        put_onto_battlefield=found_id is not None,
        library_shuffled=shuffled,
    )


def gate_triggers_on_simultaneous_death(
    departed_creatures: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> int:
    """Ruling 2017-04-18: triggers for nontoken creatures you control dying simultaneously."""
    return sum(
        1
        for c in departed_creatures
        if c.get("controller") == controller
        and not bool(c.get("is_token", False))
        and _is_creature_card(c)
    )


# ---------------------------------------------------------------------------
# 2. God-Pharaoh's Gift
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GodPharaohsGiftTokenSpec:
    """Copiable and temporary characteristics of a God-Pharaoh's Gift token (CR 707.9)."""

    did_exile: bool
    exiled_card_id: str | None
    name: str | None = None
    power: int | None = None
    toughness: int | None = None
    colors: tuple[str, ...] = ()
    types: tuple[str, ...] = ()
    subtypes: tuple[str, ...] = ()
    mana_cost: str | None = None
    mana_value: int | None = None
    etb_abilities: tuple[str, ...] = ()
    temporary_abilities_eot: tuple[str, ...] = ()


def resolve_god_pharaohs_gift_trigger(
    graveyard: Sequence[Mapping[str, Any]],
    *,
    chosen_card_id: str | None,
) -> GodPharaohsGiftTokenSpec:
    """Resolve begin-of-combat non-targeted exile + 4/4 black Zombie token copy with haste.

    Rulings 2017-07-14:
    - Does not target; choice is made on resolution.
    - Copies printed values only, except power/toughness=4/4, color=black (replacing
      other colors), subtype=Zombie (replacing other creature subtypes).
    - Preserves mana cost and mana value (unlike eternalize).
    - Copies printed ETB / as-enters / enters-with abilities.
    - Gains haste until end of turn as a non-copiable temporary ability grant.
    """
    if chosen_card_id is None:
        return GodPharaohsGiftTokenSpec(did_exile=False, exiled_card_id=None)

    match: Mapping[str, Any] | None = None
    for card in graveyard:
        cid = str(card.get("id") or card.get("object_id") or "")
        if cid == chosen_card_id:
            match = card
            break
    if match is None:
        raise ValueError(f"Chosen card {chosen_card_id!r} is not in the graveyard")
    if not _is_creature_card(match):
        raise ValueError(f"Chosen card {chosen_card_id!r} is not a creature card")

    raw_types = str(match.get("type_line") or "")
    left = raw_types.split("—", 1)[0].split("-", 1)[0]
    card_types = tuple(sorted(_norm_tokens(left.split())))
    mana_cost = str(match.get("mana_cost")) if match.get("mana_cost") is not None else None
    mana_value = int(match["mana_value"]) if match.get("mana_value") is not None else 0
    etb_raw = match.get("etb_abilities") or ()

    return GodPharaohsGiftTokenSpec(
        did_exile=True,
        exiled_card_id=chosen_card_id,
        name=str(match.get("name") or ""),
        power=4,
        toughness=4,
        colors=("B",),
        types=card_types,
        subtypes=("Zombie",),
        mana_cost=mana_cost,
        mana_value=mana_value,
        etb_abilities=tuple(str(a) for a in etb_raw),
        temporary_abilities_eot=("haste",),
    )


# ---------------------------------------------------------------------------
# 3. Lost Monarch of Ifnir
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LostMonarchSecondMainResult:
    """Result of Lost Monarch of Ifnir's intervening-if second main trigger."""

    triggered: bool
    milled_card_ids: tuple[str, ...]
    returned_card_id: str | None


def zombie_afflict_amount(
    *,
    is_source: bool,
    is_zombie: bool,
    same_controller: bool,
    source_on_battlefield: bool,
) -> int:
    """Return afflict value granted by Lost Monarch of Ifnir (self or other controlled Zombies)."""
    if is_source:
        return LOST_MONARCH_AFFLICT
    if source_on_battlefield and same_controller and is_zombie:
        return LOST_MONARCH_AFFLICT
    return 0


def can_trigger_lost_monarch_second_main(
    *,
    zombie_dealt_combat_damage_to_player_this_turn: bool,
) -> bool:
    """CR 603.4: Intervening-if condition for Lost Monarch of Ifnir's second main trigger."""
    return bool(zombie_dealt_combat_damage_to_player_this_turn)


def resolve_lost_monarch_second_main(
    library: Sequence[Mapping[str, Any]],
    graveyard: Sequence[Mapping[str, Any]],
    *,
    zombie_dealt_combat_damage_to_player_this_turn: bool,
    return_card_id: str | None = None,
) -> LostMonarchSecondMainResult:
    """Mill three cards, then optionally return a creature card from your graveyard to hand."""
    if not can_trigger_lost_monarch_second_main(
        zombie_dealt_combat_damage_to_player_this_turn=zombie_dealt_combat_damage_to_player_this_turn,
    ):
        return LostMonarchSecondMainResult(triggered=False, milled_card_ids=(), returned_card_id=None)

    milled = list(library[:LOST_MONARCH_MILL_COUNT])
    milled_ids = tuple(str(c.get("id") or c.get("object_id") or "") for c in milled)
    available_gy = list(graveyard) + milled

    returned: str | None = None
    if return_card_id is not None:
        match = next(
            (c for c in available_gy if str(c.get("id") or c.get("object_id") or "") == return_card_id),
            None,
        )
        if match is None:
            raise ValueError(f"Card {return_card_id!r} is not in your graveyard after milling")
        if not _is_creature_card(match):
            raise ValueError(f"Card {return_card_id!r} is not a creature card")
        returned = return_card_id

    return LostMonarchSecondMainResult(
        triggered=True,
        milled_card_ids=milled_ids,
        returned_card_id=returned,
    )


# ---------------------------------------------------------------------------
# 4. Nissa, Worldsoul Speaker
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NissaEnergyCastResult:
    """Result of evaluating Nissa's eight-{E} alternative cost (CR 118.9)."""

    allowed: bool
    paid_alternative_cost: bool
    energy_spent: int
    energy_remaining: int
    reason: str | None = None


def nissa_energy_alt_cost_payment(
    energy_counters: int,
    *,
    type_line: str,
    same_controller: bool,
    choose_energy_alt_cost: bool,
) -> NissaEnergyCastResult:
    """Evaluate paying eight {E} instead of the mana cost for permanent spells you cast."""
    if energy_counters < 0:
        raise ValueError("Energy counters cannot be negative")
    if not choose_energy_alt_cost:
        return NissaEnergyCastResult(
            allowed=True,
            paid_alternative_cost=False,
            energy_spent=0,
            energy_remaining=energy_counters,
        )
    if not same_controller:
        return NissaEnergyCastResult(
            allowed=False,
            paid_alternative_cost=False,
            energy_spent=0,
            energy_remaining=energy_counters,
            reason="opponent_spell",
        )
    if not _is_permanent_type_line(type_line):
        return NissaEnergyCastResult(
            allowed=False,
            paid_alternative_cost=False,
            energy_spent=0,
            energy_remaining=energy_counters,
            reason="non_permanent_spell",
        )
    if energy_counters < NISSA_ENERGY_ALT_COST:
        return NissaEnergyCastResult(
            allowed=False,
            paid_alternative_cost=False,
            energy_spent=0,
            energy_remaining=energy_counters,
            reason="insufficient_energy",
        )
    return NissaEnergyCastResult(
        allowed=True,
        paid_alternative_cost=True,
        energy_spent=NISSA_ENERGY_ALT_COST,
        energy_remaining=energy_counters - NISSA_ENERGY_ALT_COST,
    )


# ---------------------------------------------------------------------------
# 5. On Wings of Gold
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnthemBuff:
    """Continuous stat/keyword buff from On Wings of Gold (CR 613.1f / 613.4c)."""

    power_bonus: int
    toughness_bonus: int
    granted_keywords: tuple[str, ...]


def on_wings_of_gold_buff(
    *,
    type_line: str,
    is_token: bool,
    same_controller: bool,
) -> AnthemBuff:
    """Creatures you control that are Zombies and/or tokens get +1/+1 and have flying.

    A creature that is both a Zombie and a token receives the bonus only once.
    """
    if not same_controller:
        return AnthemBuff(0, 0, ())
    parts = type_line.split("—", 1) if "—" in type_line else type_line.split("-", 1)
    primary = _norm_tokens(parts[0].split())
    if "creature" not in primary:
        return AnthemBuff(0, 0, ())
    subtypes = _norm_tokens(parts[1].split()) if len(parts) > 1 else frozenset()
    if "zombie" in subtypes or is_token:
        return AnthemBuff(1, 1, ("flying",))
    return AnthemBuff(0, 0, ())


def on_wings_of_gold_token_count_for_gy_leave(left_cards: Sequence[Mapping[str, Any]]) -> int:
    """Whenever one or more cards leave your graveyard, create one 1/1 white Zombie token."""
    return 1 if len(left_cards) >= 1 else 0


# ---------------------------------------------------------------------------
# 6. Peema Aether-Seer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PeemaBlockRequirementResult:
    """Result of Peema Aether-Seer's '{E}{E}{E}: Target creature blocks this turn if able.'"""

    must_block: bool
    energy_spent: int
    blocker_controller_chooses_attacker: bool
    reason: str | None = None


def peema_aether_seer_etb_energy(controlled_creatures: Sequence[Mapping[str, Any]]) -> int:
    """Ruling 2017-02-09: gain {E} equal to greatest power among controlled creatures (min 0)."""
    if not controlled_creatures:
        return 0
    greatest = max(int(c.get("power", 0)) for c in controlled_creatures)
    return max(0, greatest)


def peema_aether_seer_block_requirement(
    energy_counters: int,
    *,
    target_is_tapped: bool,
    cant_block: bool,
    has_blocking_cost: bool,
    pay_blocking_cost: bool = False,
    defender_has_attackers: bool,
) -> PeemaBlockRequirementResult:
    """Rulings 2017-02-09: evaluate forced-block requirement and energy payment."""
    if energy_counters < PEEMA_BLOCK_ENERGY_COST:
        return PeemaBlockRequirementResult(
            must_block=False,
            energy_spent=0,
            blocker_controller_chooses_attacker=False,
            reason="insufficient_energy",
        )
    if target_is_tapped:
        return PeemaBlockRequirementResult(
            must_block=False,
            energy_spent=PEEMA_BLOCK_ENERGY_COST,
            blocker_controller_chooses_attacker=False,
            reason="target_tapped",
        )
    if cant_block:
        return PeemaBlockRequirementResult(
            must_block=False,
            energy_spent=PEEMA_BLOCK_ENERGY_COST,
            blocker_controller_chooses_attacker=False,
            reason="cant_block",
        )
    if not defender_has_attackers:
        return PeemaBlockRequirementResult(
            must_block=False,
            energy_spent=PEEMA_BLOCK_ENERGY_COST,
            blocker_controller_chooses_attacker=False,
            reason="no_attackers",
        )
    if has_blocking_cost and not pay_blocking_cost:
        return PeemaBlockRequirementResult(
            must_block=False,
            energy_spent=PEEMA_BLOCK_ENERGY_COST,
            blocker_controller_chooses_attacker=False,
            reason="blocking_cost_unpaid",
        )
    return PeemaBlockRequirementResult(
        must_block=True,
        energy_spent=PEEMA_BLOCK_ENERGY_COST,
        blocker_controller_chooses_attacker=True,
    )


__all__ = [
    "AnthemBuff",
    "GATE_MIN_CREATURE_CARDS",
    "GATE_TO_THE_AFTERLIFE_NAME",
    "GOD_PHARAOHS_GIFT_NAME",
    "GateSearchResult",
    "GodPharaohsGiftTokenSpec",
    "LOST_MONARCH_AFFLICT",
    "LOST_MONARCH_MILL_COUNT",
    "LOST_MONARCH_OF_IFNIR_NAME",
    "LostMonarchSecondMainResult",
    "NISSA_ENERGY_ALT_COST",
    "NISSA_WORLDSOUL_SPEAKER_NAME",
    "NissaEnergyCastResult",
    "ON_WINGS_OF_GOLD_NAME",
    "PEEMA_AETHER_SEER_NAME",
    "PEEMA_BLOCK_ENERGY_COST",
    "PeemaBlockRequirementResult",
    "can_activate_gate_to_the_afterlife",
    "can_trigger_lost_monarch_second_main",
    "gate_triggers_on_simultaneous_death",
    "nissa_energy_alt_cost_payment",
    "on_wings_of_gold_buff",
    "on_wings_of_gold_token_count_for_gy_leave",
    "peema_aether_seer_block_requirement",
    "peema_aether_seer_etb_energy",
    "resolve_gate_to_the_afterlife_search",
    "resolve_god_pharaohs_gift_trigger",
    "resolve_lost_monarch_second_main",
    "zombie_afflict_amount",
]
