"""Rules support for the ``sa-43`` Commander precon card family.

Covers the 6 cards with baseline compiler residuals:
1. Vraska, Betrayal's Sting (Compleated, -2 Treasure overwrite, -9 poison difference;
   preserves exact front:n2 ``0:`` draw/lose life/proliferate node)
2. Depthshaker Titan (ETB animate any number of noncreature artifacts to 3/3 with
   delayed end-step sacrifice + static artifact creatures gain melee, trample, haste)
3. Eumidian Hatchery (mana ability {T}, Pay 1 life: Add {B} + hatchling counter;
   dies trigger creating 1/1 black Insect tokens with flying per hatchling counter)
4. Eumidian Wastewaker (attack trigger: controller then defending player each discard
   a card or sacrifice a permanent, draw per land card put into graveyard this way;
   preserves exact front:n2 Encore {6}{B}{B} node)
5. Evendo Brushrazer (nontoken sacrifice trigger exiling top of library + static
   permission to play exiled cards during your turn if you sacrificed a nontoken
   permanent this turn; preserves exact front:n3 mana ability node)
6. Exploration Broodship (static once-per-your-turn cast a permanent spell from
   your graveyard by sacrificing a land as an additional cost; preserves exact
   front:n1 Station, front:n2 3+ land play, front:station-symbol-scope, front:n3 8+ Flying)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_ID = "sa-43"

FAMILY_CARDS: tuple[dict[str, str], ...] = (
    {
        "name": "Vraska, Betrayal's Sting",
        "oracle_id": "05d09c55-f551-4cb4-a8d2-4811dccc848d",
    },
    {
        "name": "Depthshaker Titan",
        "oracle_id": "23bf0648-7097-41df-a539-1d36ac42cf9c",
    },
    {
        "name": "Eumidian Hatchery",
        "oracle_id": "5b6d933e-2830-4f5a-b244-a421aa9615dc",
    },
    {
        "name": "Eumidian Wastewaker",
        "oracle_id": "72a570a2-0a22-4680-ac88-a1724faf17de",
    },
    {
        "name": "Evendo Brushrazer",
        "oracle_id": "795bc0b0-4b0a-49d6-ac8e-a52a10a93be8",
    },
    {
        "name": "Exploration Broodship",
        "oracle_id": "8a83ecee-092b-456c-803f-a9aaa17c4da9",
    },
)

VRASKA_CAPABILITY = "planeswalker.vraska_betrayals_sting.compleated_treasure_poison"
DEPTHSHAKER_CAPABILITY = "trigger.etb.animate_noncreature_artifacts_end_step_sac_lord"
EUMIDIAN_HATCHERY_CAPABILITY = "land.mana.pay_life_hatchling_counter_dies_insect_tokens"
EUMIDIAN_WASTEWAKER_CAPABILITY = "trigger.attack.discard_or_sac_draw_per_land_card"
EVENDO_BRUSHRAZER_CAPABILITY = "trigger.sacrifice_nontoken.linked_exile_play_permission"
EXPLORATION_BROODSHIP_CAPABILITY = "static.graveyard.once_per_turn_permanent_cast_sac_land"

VRASKA_BASE_LOYALTY = 6
VRASKA_MANA_VALUE = 6
COMPLEATED_LOYALTY_REDUCTION = 2
TREASURE_MANA_ABILITY = '{T}, Sacrifice this artifact: Add one mana of any color.'
VRASKA_POISON_TARGET_TOTAL = 9

DEPTHSHAKER_ANIMATED_POWER = 3
DEPTHSHAKER_ANIMATED_TOUGHNESS = 3
DEPTHSHAKER_GRANTED_KEYWORDS: tuple[str, ...] = ("melee", "trample", "haste")

EUMIDIAN_HATCHERY_COUNTER = "hatchling"
EUMIDIAN_HATCHERY_TOKEN_SPEC: Mapping[str, Any] = {
    "name": "Insect",
    "power": 1,
    "toughness": 1,
    "colors": ("B",),
    "types": ("Creature",),
    "subtypes": ("Insect",),
    "keywords": ("flying",),
}

_NON_PERMANENT_TYPES = frozenset({"instant", "sorcery", "land", "conspiracy", "phenomenon", "plane", "scheme", "vanguard"})


def _normalize_tokens(items: Iterable[str]) -> frozenset[str]:
    return frozenset(
        item.strip().casefold()
        for item in items
        if isinstance(item, str) and item.strip()
    )


# ---------------------------------------------------------------------------
# 1. Vraska, Betrayal's Sting
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CompleatedEntryResult:
    """Result of resolving Vraska's compleated entry loyalty counter count."""

    mana_value: int
    base_loyalty: int
    phyrexian_life_symbols_paid: int
    other_life_paid: int
    compleated_reduction: int
    loyalty_after_compleated: int
    final_loyalty: int


def resolve_vraska_compleated_entry(
    *,
    phyrexian_life_symbols_paid: int,
    other_life_paid: int = 0,
    base_loyalty: int = VRASKA_BASE_LOYALTY,
    replacement_delta: int = 0,
    replacement_multiplier: int = 1,
) -> CompleatedEntryResult:
    """Compute loyalty counters as Vraska enters under CR 702.150 (Compleated).

    Only life paid for a Phyrexian mana symbol while casting the spell reduces
    starting loyalty by 2 per symbol. Other life payments (e.g. paying life for
    a tax or alternate source) do not trigger compleated. Mana value is always 6.
    Other loyalty replacement effects apply normally (e.g. Vorinclex, Doubling Season).
    """
    if phyrexian_life_symbols_paid < 0:
        raise ValueError("phyrexian_life_symbols_paid must be non-negative")
    if other_life_paid < 0:
        raise ValueError("other_life_paid must be non-negative")
    if replacement_multiplier < 0:
        raise ValueError("replacement_multiplier must be non-negative")
    reduction = COMPLEATED_LOYALTY_REDUCTION * phyrexian_life_symbols_paid
    after_compleated = max(0, base_loyalty - reduction)
    final = max(0, (after_compleated + replacement_delta) * replacement_multiplier)
    return CompleatedEntryResult(
        mana_value=VRASKA_MANA_VALUE,
        base_loyalty=base_loyalty,
        phyrexian_life_symbols_paid=phyrexian_life_symbols_paid,
        other_life_paid=other_life_paid,
        compleated_reduction=reduction,
        loyalty_after_compleated=after_compleated,
        final_loyalty=final,
    )


@dataclass(frozen=True, slots=True)
class TreasureOverwriteResult:
    """Layer 4/6 result of Vraska's -2 loyalty ability on a target creature."""

    target_id: str
    supertypes: tuple[str, ...]
    card_types: tuple[str, ...]
    subtypes: tuple[str, ...]
    abilities: tuple[str, ...]
    lost_all_other_types: bool
    lost_all_other_abilities: bool


def resolve_vraska_treasure_overwrite(
    *,
    target_id: str,
    target_supertypes: Iterable[str] = (),
    is_creature: bool = True,
) -> TreasureOverwriteResult:
    """Apply Vraska's -2 overwrite to a target creature.

    Retains supertypes (e.g. Legendary, Snow); removes all other card types,
    subtypes, and abilities; becomes only a Treasure artifact with the Treasure
    mana ability.
    """
    if not target_id:
        raise ValueError("target_id must be non-empty")
    if not is_creature:
        raise ValueError("Vraska's -2 ability requires a creature target")
    kept_supertypes = tuple(
        sorted({s.strip() for s in target_supertypes if isinstance(s, str) and s.strip()})
    )
    return TreasureOverwriteResult(
        target_id=target_id,
        supertypes=kept_supertypes,
        card_types=("Artifact",),
        subtypes=("Treasure",),
        abilities=(TREASURE_MANA_ABILITY,),
        lost_all_other_types=True,
        lost_all_other_abilities=True,
    )


@dataclass(frozen=True, slots=True)
class PoisonDifferenceResult:
    """Result of Vraska's -9 loyalty ability on a target player."""

    target_player: str
    initial_poison: int
    raw_difference: int
    poison_added: int
    final_poison: int


def resolve_vraska_poison_difference(
    *,
    target_player: str,
    current_poison: int,
    max_poison_per_event: int | None = None,
) -> PoisonDifferenceResult:
    """Compute poison counters added by Vraska's -9 ability.

    Calculates ``max(0, 9 - current_poison)`` first, then applies any replacement
    effect cap (such as Melira, the Living Cure limiting the player to 1 poison
    counter per event).
    """
    if not target_player:
        raise ValueError("target_player must be non-empty")
    if current_poison < 0:
        raise ValueError("current_poison must be non-negative")
    if max_poison_per_event is not None and max_poison_per_event < 0:
        raise ValueError("max_poison_per_event must be non-negative")
    raw_diff = max(0, VRASKA_POISON_TARGET_TOTAL - current_poison)
    if raw_diff == 0:
        added = 0
    elif max_poison_per_event is not None:
        added = min(raw_diff, max_poison_per_event)
    else:
        added = raw_diff
    return PoisonDifferenceResult(
        target_player=target_player,
        initial_poison=current_poison,
        raw_difference=raw_diff,
        poison_added=added,
        final_poison=current_poison + added,
    )


# ---------------------------------------------------------------------------
# 2. Depthshaker Titan
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AnimatedArtifactState:
    """Layer 4/7b animation state created by Depthshaker Titan's ETB trigger."""

    object_id: str
    controller: str
    source_ref: str
    card_types: tuple[str, ...]
    base_power: int
    base_toughness: int
    counts_as_crewed: bool
    overwritten_by_crew: bool
    overwritten_by_station: bool
    sacrifice_at_next_end_step: bool


def validate_depthshaker_targets(
    candidates: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> tuple[str, ...]:
    """Validate Depthshaker Titan ETB targets (any number of controlled noncreature artifacts)."""
    selected: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        obj_id = str(item.get("object_id") or "")
        if not obj_id or obj_id in seen:
            raise ValueError(f"Invalid or duplicate Depthshaker target: {obj_id!r}")
        if item.get("controller") != controller:
            raise ValueError(f"Depthshaker target {obj_id!r} must be controlled by {controller!r}")
        types = _normalize_tokens(item.get("types", ()))
        if "artifact" not in types:
            raise ValueError(f"Depthshaker target {obj_id!r} must be an artifact")
        if "creature" in types:
            raise ValueError(f"Depthshaker target {obj_id!r} must be a noncreature artifact")
        seen.add(obj_id)
        selected.append(obj_id)
    return tuple(selected)


def resolve_depthshaker_etb(
    *,
    controller: str,
    source_ref: str,
    targets: Sequence[Mapping[str, Any]],
) -> tuple[AnimatedArtifactState, ...]:
    """Animate validated noncreature artifacts into 3/3 artifact creatures.

    Per Scryfall rulings (2025-07-25):
    - Animating a Vehicle this way does NOT count as crewing it.
    - Base P/T is set to 3/3; crewing a Vehicle or putting station charge counters
      on a Spacecraft does not overwrite the 3/3 base P/T set by Depthshaker Titan.
    """
    valid_ids = validate_depthshaker_targets(targets, controller=controller)
    return tuple(
        AnimatedArtifactState(
            object_id=obj_id,
            controller=controller,
            source_ref=source_ref,
            card_types=("Artifact", "Creature"),
            base_power=DEPTHSHAKER_ANIMATED_POWER,
            base_toughness=DEPTHSHAKER_ANIMATED_TOUGHNESS,
            counts_as_crewed=False,
            overwritten_by_crew=False,
            overwritten_by_station=False,
            sacrifice_at_next_end_step=True,
        )
        for obj_id in valid_ids
    )


def depthshaker_static_keywords(
    *,
    permanent_controller: str,
    titan_controller: str,
    card_types: Iterable[str],
    titan_on_battlefield: bool = True,
) -> tuple[str, ...]:
    """Return keywords granted by Depthshaker Titan's static ability."""
    if not titan_on_battlefield or permanent_controller != titan_controller:
        return ()
    types = _normalize_tokens(card_types)
    if "artifact" in types and "creature" in types:
        return DEPTHSHAKER_GRANTED_KEYWORDS
    return ()


def melee_pump_amount(opponents_attacked_this_combat: int) -> int:
    """CR 702.121 melee trigger bonus (+N/+N until end of turn)."""
    if opponents_attacked_this_combat < 0:
        raise ValueError("opponents_attacked_this_combat must be non-negative")
    return opponents_attacked_this_combat


# ---------------------------------------------------------------------------
# 3. Eumidian Hatchery
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HatcheryManaResult:
    """Result of activating Eumidian Hatchery's mana ability."""

    mana_added: dict[str, int]
    life_paid: int
    hatchling_counters: int
    tapped: bool


def activate_eumidian_hatchery_mana(
    *,
    current_life: int,
    current_hatchling_counters: int,
    is_tapped: bool = False,
) -> HatcheryManaResult:
    """Resolve ``{T}, Pay 1 life: Add {B}. Put a hatchling counter on this land.``."""
    if is_tapped:
        raise ValueError("Eumidian Hatchery is already tapped")
    if current_life < 1:
        raise ValueError("Player does not have 1 life to pay")
    if current_hatchling_counters < 0:
        raise ValueError("current_hatchling_counters must be non-negative")
    return HatcheryManaResult(
        mana_added={"B": 1},
        life_paid=1,
        hatchling_counters=current_hatchling_counters + 1,
        tapped=True,
    )


def resolve_eumidian_hatchery_death_trigger(
    *,
    from_zone: str,
    to_zone: str,
    last_known_hatchling_counters: int,
) -> tuple[dict[str, Any], ...]:
    """Create one 1/1 black Insect token with flying per hatchling counter on death."""
    if from_zone != "battlefield" or to_zone != "graveyard":
        return ()
    if last_known_hatchling_counters < 0:
        raise ValueError("last_known_hatchling_counters must be non-negative")
    return tuple(dict(EUMIDIAN_HATCHERY_TOKEN_SPEC) for _ in range(last_known_hatchling_counters))


# ---------------------------------------------------------------------------
# 4. Eumidian Wastewaker
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WastewakerPlayerChoice:
    """One player's discard-or-sacrifice choice during Wastewaker's attack trigger."""

    player: str
    action: str  # "discard" or "sacrifice"
    object_id: str
    is_token: bool
    card_types_in_graveyard: tuple[str, ...]
    entered_graveyard: bool = True


@dataclass(frozen=True, slots=True)
class WastewakerTriggerResult:
    """Resolution of Eumidian Wastewaker's attack trigger."""

    order: tuple[str, ...]
    land_cards_to_graveyard: int
    cards_drawn_by_controller: int


def resolve_eumidian_wastewaker_attack_trigger(
    *,
    controller: str,
    defending_player: str,
    controller_choice: WastewakerPlayerChoice,
    defender_choice: WastewakerPlayerChoice,
    controller_hand_size: int = 1,
    defender_hand_size: int = 1,
) -> WastewakerTriggerResult:
    """Resolve Eumidian Wastewaker's attack trigger (AP-then-defender order).

    Per Scryfall rulings (2025-07-25):
    - Controller chooses discard or sacrifice first, then defending player chooses.
    - If a player has no cards in hand, they cannot choose discard and must sacrifice.
    - Draw counts ONLY actual land *cards* put into graveyards from those actions:
      land tokens and battlefield-only land effects (e.g. Ashaya) do NOT count.
    """
    if controller_choice.player != controller:
        raise ValueError("controller_choice must belong to controller")
    if defender_choice.player != defending_player:
        raise ValueError("defender_choice must belong to defending_player")
    for label, choice, hand_size in (
        ("controller", controller_choice, controller_hand_size),
        ("defender", defender_choice, defender_hand_size),
    ):
        if choice.action not in {"discard", "sacrifice"}:
            raise ValueError(f"{label} choice must be 'discard' or 'sacrifice'")
        if choice.action == "discard" and hand_size <= 0:
            raise ValueError(f"{label} has no cards in hand and must sacrifice a permanent")

    land_cards = 0
    for choice in (controller_choice, defender_choice):
        if not choice.entered_graveyard or choice.is_token:
            continue
        gy_types = _normalize_tokens(choice.card_types_in_graveyard)
        if "land" in gy_types:
            land_cards += 1
    return WastewakerTriggerResult(
        order=(controller, defending_player),
        land_cards_to_graveyard=land_cards,
        cards_drawn_by_controller=land_cards,
    )


# ---------------------------------------------------------------------------
# 5. Evendo Brushrazer
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BrushrazerLinkedExileState:
    """Per-incarnation linked exile pile for Evendo Brushrazer."""

    source_ref: str
    controller: str
    exiled_card_ids: tuple[str, ...]
    sacrificed_nontoken_this_turn: bool


def evendo_brushrazer_on_sacrifice(
    state: BrushrazerLinkedExileState,
    *,
    sacrificing_player: str,
    is_token: bool,
    top_library_card_id: str | None,
) -> BrushrazerLinkedExileState:
    """Trigger when you sacrifice a nontoken permanent: exile top card of library."""
    if sacrificing_player != state.controller or is_token:
        return state
    new_exiled = (
        (*state.exiled_card_ids, top_library_card_id)
        if top_library_card_id
        else state.exiled_card_ids
    )
    return BrushrazerLinkedExileState(
        source_ref=state.source_ref,
        controller=state.controller,
        exiled_card_ids=new_exiled,
        sacrificed_nontoken_this_turn=True,
    )


def can_play_evendo_brushrazer_exiled_card(
    state: BrushrazerLinkedExileState,
    *,
    player: str,
    card_id: str,
    card_source_ref: str,
    is_controller_turn: bool,
    is_land: bool,
    is_main_phase: bool,
    stack_empty: bool,
    has_land_play_remaining: bool = True,
    is_instant_speed: bool = False,
) -> bool:
    """Check whether a card exiled with Evendo Brushrazer may be played right now.

    Per Scryfall ruling (2025-07-25): player pays all costs and follows all normal
    timing rules (lands only during main phase with empty stack and a land play left).
    """
    if player != state.controller or not is_controller_turn:
        return False
    if not state.sacrificed_nontoken_this_turn:
        return False
    if card_source_ref != state.source_ref or card_id not in state.exiled_card_ids:
        return False
    if is_land:
        return is_main_phase and stack_empty and has_land_play_remaining
    return is_instant_speed or (is_main_phase and stack_empty)


# ---------------------------------------------------------------------------
# 6. Exploration Broodship
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BroodshipCastCheck:
    """Result of checking Exploration Broodship's once-per-turn graveyard cast."""

    allowed: bool
    reason: str
    requires_land_sacrifice: bool


def check_exploration_broodship_cast(
    *,
    caster: str,
    controller: str,
    is_controller_turn: bool,
    already_used_this_turn: bool,
    card_zone: str,
    card_types: Iterable[str],
    available_lands_to_sacrifice: int,
    is_main_phase: bool,
    stack_empty: bool,
    has_flash: bool = False,
) -> BroodshipCastCheck:
    """Validate casting a permanent spell from graveyard via Exploration Broodship.

    Static permission applies at any charge counter count (not gated on 8+).
    Per Scryfall ruling (2025-07-25): follow all timing rules and pay all costs
    including sacrificing a land as an additional cost.
    """
    if caster != controller:
        return BroodshipCastCheck(False, "only_controller_may_cast", True)
    if not is_controller_turn:
        return BroodshipCastCheck(False, "only_during_controller_turn", True)
    if already_used_this_turn:
        return BroodshipCastCheck(False, "already_used_this_turn", True)
    if card_zone != "graveyard":
        return BroodshipCastCheck(False, "must_be_in_graveyard", True)
    types = _normalize_tokens(card_types)
    if not types or ("land" in types) or bool(types & _NON_PERMANENT_TYPES):
        return BroodshipCastCheck(False, "must_be_permanent_spell", True)
    if available_lands_to_sacrifice < 1:
        return BroodshipCastCheck(False, "must_sacrifice_land", True)
    if not has_flash and not (is_main_phase and stack_empty):
        return BroodshipCastCheck(False, "timing_restriction", True)
    return BroodshipCastCheck(True, "ok", True)


__all__ = [
    "AnimatedArtifactState",
    "BroodshipCastCheck",
    "BrushrazerLinkedExileState",
    "COMPLEATED_LOYALTY_REDUCTION",
    "CompleatedEntryResult",
    "DEPTHSHAKER_ANIMATED_POWER",
    "DEPTHSHAKER_ANIMATED_TOUGHNESS",
    "DEPTHSHAKER_CAPABILITY",
    "DEPTHSHAKER_GRANTED_KEYWORDS",
    "EUMIDIAN_HATCHERY_CAPABILITY",
    "EUMIDIAN_HATCHERY_COUNTER",
    "EUMIDIAN_HATCHERY_TOKEN_SPEC",
    "EUMIDIAN_WASTEWAKER_CAPABILITY",
    "EVENDO_BRUSHRAZER_CAPABILITY",
    "EXPLORATION_BROODSHIP_CAPABILITY",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "HatcheryManaResult",
    "PoisonDifferenceResult",
    "TREASURE_MANA_ABILITY",
    "TreasureOverwriteResult",
    "VRASKA_BASE_LOYALTY",
    "VRASKA_CAPABILITY",
    "VRASKA_MANA_VALUE",
    "VRASKA_POISON_TARGET_TOTAL",
    "WastewakerPlayerChoice",
    "WastewakerTriggerResult",
    "activate_eumidian_hatchery_mana",
    "can_play_evendo_brushrazer_exiled_card",
    "check_exploration_broodship_cast",
    "depthshaker_static_keywords",
    "evendo_brushrazer_on_sacrifice",
    "melee_pump_amount",
    "resolve_depthshaker_etb",
    "resolve_eumidian_hatchery_death_trigger",
    "resolve_eumidian_wastewaker_attack_trigger",
    "resolve_vraska_compleated_entry",
    "resolve_vraska_poison_difference",
    "resolve_vraska_treasure_overwrite",
    "validate_depthshaker_targets",
]
