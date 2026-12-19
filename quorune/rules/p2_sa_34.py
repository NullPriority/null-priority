"""Typed rules helpers for Stage A ``sa-34`` (6 newest Commander precon cards).

Residual cards wired (every already-exact node and face is preserved untouched):
- ``Hateful Eidolon`` (``front:n2``; ``front:n1`` Lifelink preserved):
  Whenever an enchanted creature dies, draw a card for each Aura you controlled that was
  attached to it.
- ``Herald of Amity`` (``front:n2``; ``front:n1`` Flying and ``front:n3`` attack +X/+X preserved):
  When this creature enters, exile the top eight cards of your library. You may cast an Aura
  spell from among them without paying its mana cost. Then put the rest on the bottom of your
  library in a random order.
- ``Inspired Skypainter // Maestro's Gift`` (``Inspired Skypainter:n2``;
  ``Inspired Skypainter:n1`` Flying and entire ``Maestro's Gift`` face preserved):
  When this creature enters and whenever one or more creature tokens you control deal combat
  damage to a player, this creature becomes prepared.
- ``Intermediate Chirography`` (``front:n4`` and ``front:n6``; reminder, ``front:n2`` ETB
  Inkling, and Class level activations/scopes preserved):
  - Level 2: Whenever you lose life for the first time each turn, put a +1/+1 counter on
    target creature you control.
  - Level 3: At the beginning of each end step, if a modified creature died under your
    control this turn, create a 2/1 white and black Inkling creature token with flying.
- ``Killian, Decisive Mentor`` (``front:n1`` and ``front:n2``):
  - Whenever an enchantment you control enters, tap up to one target creature and goad it.
  - Whenever one or more creatures that are enchanted by an Aura you control attack, draw a card.
- ``Leitmotif Composer`` (``front:n2`` and ``front:n3``; ``front:n1`` combat damage draw preserved):
  - Whenever you cast an instant or sorcery spell with mana value 5 or greater, create a token
    that's a copy of this creature.
  - ``{2}{U}``: Creatures named Leitmotif Composer can't be blocked this turn.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Hateful Eidolon",
    "Herald of Amity",
    "Inspired Skypainter",
    "Intermediate Chirography",
    "Killian, Decisive Mentor",
    "Leitmotif Composer",
)

ALREADY_EXACT_FACES: tuple[str, ...] = ("Maestro's Gift",)

HATEFUL_EIDOLON_CAPABILITY = "trigger.dies.enchanted_creature_draw_per_controlled_aura"
HERALD_OF_AMITY_CAPABILITY = (
    "trigger.etb.exile_top_eight_may_cast_aura_free_rest_bottom_random"
)
INSPIRED_SKYPAINTER_CAPABILITY = "trigger.etb_and_token_combat_damage.become_prepared"
INTERMEDIATE_CHIROGRAPHY_L2_CAPABILITY = (
    "trigger.first_life_loss_each_turn.put_plus_one_counter_target_creature"
)
INTERMEDIATE_CHIROGRAPHY_L3_CAPABILITY = (
    "trigger.end_step.if_modified_creature_died_create_inkling"
)
KILLIAN_ETB_CAPABILITY = "trigger.enchantment_enters.tap_up_to_one_and_goad"
KILLIAN_ATTACK_CAPABILITY = "trigger.attack.enchanted_by_controlled_aura_draw_card"
LEITMOTIF_CAST_CAPABILITY = (
    "trigger.spell_cast.instant_or_sorcery_mv5_create_self_copy_token"
)
LEITMOTIF_UNBLOCKABLE_CAPABILITY = (
    "activated.creatures_named_self_cant_be_blocked_this_turn"
)


# ---------------------------------------------------------------------------
# Hateful Eidolon
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HatefulEidolonTriggerResult:
    triggered: bool
    draw_count: int
    dying_creature_id: str
    reason: str


def resolve_hateful_eidolon_dies_trigger(
    *,
    controller: str,
    dying_creature_id: str,
    attached_auras_lki: Sequence[Mapping[str, Any]],
) -> HatefulEidolonTriggerResult:
    """Resolve Hateful Eidolon's dies trigger using last-known information (CR 603.10a).

    - Triggers whenever any enchanted creature dies (including Hateful Eidolon itself if it
      dies simultaneously while enchanted).
    - Counts Auras controlled by ``controller`` attached to the creature immediately before
      it died, including Auras destroyed at the same time.
    """
    if not attached_auras_lki:
        return HatefulEidolonTriggerResult(
            triggered=False,
            draw_count=0,
            dying_creature_id=dying_creature_id,
            reason="creature_not_enchanted",
        )
    controlled_count = sum(
        1
        for aura in attached_auras_lki
        if aura.get("is_aura", True) and aura.get("controller") == controller
    )
    return HatefulEidolonTriggerResult(
        triggered=True,
        draw_count=controlled_count,
        dying_creature_id=dying_creature_id,
        reason="enchanted_creature_died",
    )


# ---------------------------------------------------------------------------
# Herald of Amity
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HeraldOfAmityEtbResult:
    exiled_ids: tuple[str, ...]
    cast_aura_id: str | None
    chosen_x: int | None
    bottom_library_ids: tuple[str, ...]
    ignores_timing_restrictions: bool
    allows_alternative_cost: bool
    requires_mandatory_additional_costs: bool
    reason: str


def resolve_herald_of_amity_etb_trigger(
    *,
    top_cards: Sequence[Mapping[str, Any]],
    chosen_aura_id: str | None = None,
    chosen_alternative_cost: bool = False,
    chosen_x: int = 0,
    mandatory_additional_costs_paid: bool = True,
) -> HeraldOfAmityEtbResult:
    """Resolve Herald of Amity's ETB trigger (CR 118.9, 118.9d, 608.2g).

    - Exiles up to the top 8 cards of the controller's library.
    - May cast one Aura spell from among them without paying its mana cost while this
      ability resolves (ignoring card-type timing restrictions).
    - If the chosen Aura has {X}, X must be 0.
    - Alternative costs cannot be used; mandatory additional costs must be paid.
    - The rest are put on the bottom of the library in a random order (caller shuffles).
    """
    exiled = list(top_cards[:8])
    exiled_ids = tuple(str(card["id"]) for card in exiled)
    if chosen_aura_id is None:
        return HeraldOfAmityEtbResult(
            exiled_ids=exiled_ids,
            cast_aura_id=None,
            chosen_x=None,
            bottom_library_ids=exiled_ids,
            ignores_timing_restrictions=True,
            allows_alternative_cost=False,
            requires_mandatory_additional_costs=True,
            reason="declined_to_cast",
        )
    if chosen_alternative_cost:
        raise ValueError(
            "Cannot choose an alternative cost when casting without paying mana cost"
        )
    target = next((c for c in exiled if str(c["id"]) == chosen_aura_id), None)
    if target is None:
        raise ValueError(f"Chosen card {chosen_aura_id!r} was not among the exiled cards")
    if not target.get("is_aura", False):
        raise ValueError(f"Chosen card {chosen_aura_id!r} is not an Aura card")
    if target.get("has_x_in_cost", False) and chosen_x != 0:
        raise ValueError("X must be 0 when casting a spell without paying its mana cost")
    if not mandatory_additional_costs_paid:
        raise ValueError(
            "Mandatory additional costs must be paid even when casting without paying mana cost"
        )
    remaining = tuple(cid for cid in exiled_ids if cid != chosen_aura_id)
    return HeraldOfAmityEtbResult(
        exiled_ids=exiled_ids,
        cast_aura_id=chosen_aura_id,
        chosen_x=0 if target.get("has_x_in_cost", False) else None,
        bottom_library_ids=remaining,
        ignores_timing_restrictions=True,
        allows_alternative_cost=False,
        requires_mandatory_additional_costs=True,
        reason="cast_aura_without_paying_mana_cost",
    )


# ---------------------------------------------------------------------------
# Inspired Skypainter // Maestro's Gift
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PrepareTriggerResult:
    triggered: bool
    is_prepared: bool
    prepare_spell_copiable: bool
    reason: str


def resolve_inspired_skypainter_prepare_trigger(
    *,
    event: str,
    has_prepare_spell: bool,
    controller: str,
    token_damage_events: Sequence[Mapping[str, Any]] = (),
    already_prepared: bool = False,
) -> PrepareTriggerResult:
    """Resolve Inspired Skypainter's prepare trigger.

    - Triggers when this creature enters or whenever one or more creature tokens you control
      deal combat damage to a player (once per damaged player per combat damage event).
    - A creature without a prepare spell cannot become prepared.
    - Being prepared is not a copiable value.
    """
    if event == "etb":
        did_trigger = True
    elif event == "combat_damage_player":
        did_trigger = any(
            ev.get("controller") == controller
            and ev.get("is_creature_token", False)
            and int(ev.get("damage", 0)) > 0
            for ev in token_damage_events
        )
    else:
        did_trigger = False

    if not did_trigger:
        return PrepareTriggerResult(
            triggered=False,
            is_prepared=already_prepared,
            prepare_spell_copiable=False,
            reason="condition_not_met",
        )
    if not has_prepare_spell:
        return PrepareTriggerResult(
            triggered=True,
            is_prepared=False,
            prepare_spell_copiable=False,
            reason="no_prepare_spell",
        )
    return PrepareTriggerResult(
        triggered=True,
        is_prepared=True,
        prepare_spell_copiable=False,
        reason="became_prepared",
    )


# ---------------------------------------------------------------------------
# Intermediate Chirography
# ---------------------------------------------------------------------------


def is_modified_creature(
    *,
    controller: str,
    attachments: Sequence[Mapping[str, Any]] = (),
    counters: Mapping[str, int] | None = None,
) -> bool:
    """Return True if a creature is modified (CR 700.9).

    - Any Equipment attached to it counts regardless of the Equipment's controller.
    - An Aura counts only if controlled by ``controller``.
    - Any counter of any kind counts regardless of who placed it.
    """
    if counters and any(int(count) > 0 for count in counters.values()):
        return True
    for att in attachments:
        kind = str(att.get("kind", "")).casefold()
        if kind == "equipment":
            return True
        if kind == "aura" and att.get("controller") == controller:
            return True
    return False


@dataclass(frozen=True, slots=True)
class IntermediateChirographyL2Result:
    triggered: bool
    counters_added: int
    target_creature_id: str | None
    reason: str


def resolve_intermediate_chirography_level2_trigger(
    *,
    has_level_2: bool,
    life_lost_this_turn_before_event: bool,
    amount_lost: int,
    target_creature_id: str | None,
) -> IntermediateChirographyL2Result:
    """Resolve Intermediate Chirography's Level 2 trigger.

    Triggers just once for the first life-loss event each turn regardless of amount lost.
    If the controller already lost life before the Class gained Level 2, it does not trigger
    again that turn.
    """
    if not has_level_2:
        return IntermediateChirographyL2Result(
            triggered=False,
            counters_added=0,
            target_creature_id=None,
            reason="level_2_not_active",
        )
    if amount_lost <= 0:
        return IntermediateChirographyL2Result(
            triggered=False,
            counters_added=0,
            target_creature_id=None,
            reason="no_life_lost",
        )
    if life_lost_this_turn_before_event:
        return IntermediateChirographyL2Result(
            triggered=False,
            counters_added=0,
            target_creature_id=None,
            reason="already_lost_life_this_turn",
        )
    if target_creature_id is None:
        return IntermediateChirographyL2Result(
            triggered=False,
            counters_added=0,
            target_creature_id=None,
            reason="no_target_creature",
        )
    return IntermediateChirographyL2Result(
        triggered=True,
        counters_added=1,
        target_creature_id=target_creature_id,
        reason="put_plus_one_counter",
    )


@dataclass(frozen=True, slots=True)
class IntermediateChirographyL3Result:
    triggered: bool
    create_inkling_token: bool
    token_power: int
    token_toughness: int
    token_colors: tuple[str, ...]
    token_keywords: tuple[str, ...]
    reason: str


def resolve_intermediate_chirography_level3_trigger(
    *,
    has_level_3: bool,
    modified_creature_died_under_your_control_this_turn: bool,
) -> IntermediateChirographyL3Result:
    """Resolve Intermediate Chirography's Level 3 intervening-if end-step trigger (CR 603.4).

    Checked as each end step begins; if no modified creature died under your control
    before the end step began, it does not trigger at all.
    """
    if not has_level_3:
        return IntermediateChirographyL3Result(
            triggered=False,
            create_inkling_token=False,
            token_power=0,
            token_toughness=0,
            token_colors=(),
            token_keywords=(),
            reason="level_3_not_active",
        )
    if not modified_creature_died_under_your_control_this_turn:
        return IntermediateChirographyL3Result(
            triggered=False,
            create_inkling_token=False,
            token_power=0,
            token_toughness=0,
            token_colors=(),
            token_keywords=(),
            reason="no_modified_creature_died",
        )
    return IntermediateChirographyL3Result(
        triggered=True,
        create_inkling_token=True,
        token_power=2,
        token_toughness=1,
        token_colors=("W", "B"),
        token_keywords=("flying",),
        reason="created_inkling_token",
    )


# ---------------------------------------------------------------------------
# Killian, Decisive Mentor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KillianEtbResult:
    triggered: bool
    tapped_creature_id: str | None
    goaded_creature_id: str | None
    goaded_by: str | None
    goad_is_ability: bool
    reason: str


def resolve_killian_enchantment_etb_trigger(
    *,
    controller: str,
    entering_permanent_controller: str,
    is_enchantment: bool,
    target_creature_id: str | None = None,
) -> KillianEtbResult:
    """Resolve Killian's enchantment-ETB trigger (CR 701.15 goad).

    - May target up to one creature (``target_creature_id=None`` is legal).
    - Taps and goads the target until your next turn.
    - Being goaded is not an ability the creature has.
    """
    if not is_enchantment or entering_permanent_controller != controller:
        return KillianEtbResult(
            triggered=False,
            tapped_creature_id=None,
            goaded_creature_id=None,
            goaded_by=None,
            goad_is_ability=False,
            reason="not_controlled_enchantment",
        )
    if target_creature_id is None:
        return KillianEtbResult(
            triggered=True,
            tapped_creature_id=None,
            goaded_creature_id=None,
            goaded_by=None,
            goad_is_ability=False,
            reason="no_target_chosen",
        )
    return KillianEtbResult(
        triggered=True,
        tapped_creature_id=target_creature_id,
        goaded_creature_id=target_creature_id,
        goaded_by=controller,
        goad_is_ability=False,
        reason="tapped_and_goaded",
    )


@dataclass(frozen=True, slots=True)
class KillianAttackResult:
    triggered: bool
    draw_count: int
    reason: str


def resolve_killian_attack_trigger(
    *,
    controller: str,
    attacking_creatures: Sequence[Mapping[str, Any]],
) -> KillianAttackResult:
    """Resolve Killian's attack trigger (one card regardless of how many enchanted creatures attack)."""
    any_enchanted_by_controlled_aura = any(
        any(
            att.get("is_aura", True) and att.get("controller") == controller
            for att in creature.get("attached_auras", ())
        )
        for creature in attacking_creatures
    )
    if not any_enchanted_by_controlled_aura:
        return KillianAttackResult(
            triggered=False,
            draw_count=0,
            reason="no_aura_enchanted_attacker",
        )
    return KillianAttackResult(
        triggered=True,
        draw_count=1,
        reason="drew_card",
    )


# ---------------------------------------------------------------------------
# Leitmotif Composer
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LeitmotifCastTriggerResult:
    triggered: bool
    creates_copy_token: bool
    copies_source_current_copiable_values: bool
    resolves_if_spell_countered: bool
    reason: str


def resolve_leitmotif_composer_cast_trigger(
    *,
    spell_types: Iterable[str],
    base_mana_value: int,
    x_value: int = 0,
    x_count: int = 0,
    spell_countered: bool = False,
) -> LeitmotifCastTriggerResult:
    """Resolve Leitmotif Composer's cast trigger (CR 202.3e, 707.2).

    - Triggers when you cast an instant or sorcery spell with mana value 5 or greater.
    - On the stack, {X} contributes the chosen value of X per X symbol to mana value;
      alternative/additional costs and cost reductions/increases are ignored.
    - Resolves even if the triggering spell is countered.
    - Copies the current copiable values of Leitmotif Composer at resolution time.
    """
    normalized_types = {str(t).strip().casefold() for t in spell_types}
    if not (normalized_types & {"instant", "sorcery"}):
        return LeitmotifCastTriggerResult(
            triggered=False,
            creates_copy_token=False,
            copies_source_current_copiable_values=True,
            resolves_if_spell_countered=True,
            reason="not_instant_or_sorcery",
        )
    effective_mv = int(base_mana_value) + int(x_value) * int(x_count)
    if effective_mv < 5:
        return LeitmotifCastTriggerResult(
            triggered=False,
            creates_copy_token=False,
            copies_source_current_copiable_values=True,
            resolves_if_spell_countered=True,
            reason="mana_value_under_5",
        )
    return LeitmotifCastTriggerResult(
        triggered=True,
        creates_copy_token=True,
        copies_source_current_copiable_values=True,
        resolves_if_spell_countered=True,
        reason="created_copy_token_despite_counter" if spell_countered else "created_copy_token",
    )


def resolve_leitmotif_composer_unblockable_activation(
    *,
    creatures: Sequence[Mapping[str, Any]],
    target_name: str = "Leitmotif Composer",
) -> tuple[str, ...]:
    """Return IDs of creatures named ``Leitmotif Composer`` made unblockable this turn."""
    return tuple(
        str(creature["id"])
        for creature in creatures
        if creature.get("name") == target_name
    )
