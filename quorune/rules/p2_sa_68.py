"""Typed, rulings-faithful helpers for Stage A ``sa-68`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Trenchpost** (Land — Locus):
  Already compiled ``exact=True`` by the baseline compiler (``{T}: Add {C}.`` and
  ``{3}, {T}: Target player mills a card for each Locus you control.``). NOT
  registered in ``p2_wire_sa_68.py`` and left untouched.
- **Sphinx of the Revelation** (``{3}{W}{U}``, 4/5 Artifact Creature — Sphinx):
  Keywords (``front:n1``, ``Flying, lifelink``) are already compiled ``exact=True``.
  Trigger: ``Whenever you gain life, you get that many {E} (energy counters).``
  (Per 2024-06-07 ruling: each creature with lifelink dealing combat damage causes
  a separate life-gaining event and separate trigger; energy counters are player
  counters, not mana, and do not empty as steps/phases/turns end.)
  Activated: ``{W}{U}{U}, {T}, Pay X {E}: Draw X cards.``
  (Per 2024-06-07 ruling: you can't pay more energy counters than you have.)
- **Sunken Palace** (Land — Cave):
  ``This land enters tapped.`` (``front:n1``) and ``{T}: Add {U}.`` (``front:n2``)
  are already compiled ``exact=True``.
  Activated: ``{1}{U}, {T}, Exile seven cards from your graveyard: Add {U}. When you
  spend this mana to cast a spell or activate an ability, copy that spell or ability.
  You may choose new targets for the copy. (Mana abilities can't be copied.)``
  (Per 2024-06-07 rulings: delayed trigger creates a copy on the stack that is not
  cast or activated; resolves before the original; fires even if the original is
  countered before the trigger resolves; X, modes, damage/counter divisions, and
  additional/alternative cost effects are preserved; targets may be changed only to
  legal targets; mana abilities can't be copied.)
- **Tarmogoyf Nest** (``{2}{G}``, Kindred Enchantment — Lhurgoyf Aura):
  ``Enchant land`` (``front:n1``) is already compiled ``exact=True``.
  Static: ``Enchanted land has "{1}{G}, {T}: Create a Tarmogoyf token."``
  (Per 2024-06-07 rulings: kindred is a card type and is counted among card types in
  all graveyards; token is a copy of Tarmogoyf: ``{1}{G}`` green Lhurgoyf creature
  with power equal to card types among cards in all graveyards and toughness equal
  to that number plus 1.)
- **Tempt with Mayhem** (``{1}{R}{R}``, Instant):
  Spell: ``Tempting offer — Choose target instant or sorcery spell. Each opponent may
  copy that spell and may choose new targets for the copy they control. You copy that
  spell once plus an additional time for each opponent who copied the spell this way.
  You may choose new targets for the copies you control.``
  (Per 2024-06-07 rulings: cannot target itself; opponents decide in turn order
  starting with the next opponent in turn order or the active player if that player
  is an opponent; controller copies at least once plus once per opponent who copied;
  controller's copies resolve first, then opponents' copies in reverse creation order;
  copies are not cast; X, modes, divisions, and paid cost effects are preserved.)
- **Titans' Vanguard** (``{3}{R}{G}``, 5/5 Creature — Eldrazi):
  ``Devoid`` (``front:n1:devoid``) and ``Trample`` (``front:n3``) are already compiled
  ``exact=True``.
  Trigger: ``When you cast this spell and whenever this creature attacks, put a +1/+1
  counter on each colorless creature you control.``
  (Per 2024-06-07 rulings: devoid works in all zones and makes the object purely
  colorless unless another effect gives it a color; cast trigger resolves while
  Titans' Vanguard is still on the stack, so it does not receive a +1/+1 counter
  from its own cast trigger, and resolves even if countered.)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-68"
SCHEMA_VERSION = 1

# Cards wired by p2_wire_sa_68.py (Trenchpost is already exact and excluded).
FAMILY_CARDS: tuple[str, ...] = (
    "Sphinx of the Revelation",
    "Sunken Palace",
    "Tarmogoyf Nest",
    "Tempt with Mayhem",
    "Titans' Vanguard",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Trenchpost",)

CAPABILITY_SPHINX_TRIGGER = "trigger.life_gain.get_that_many_energy_counters"
CAPABILITY_SPHINX_ACTIVATE = "activation.energy.pay_x_draw_x_cards"
CAPABILITY_SUNKEN_PALACE = (
    "activation.mana.exile_seven_graveyard_copy_spell_or_ability_on_spend"
)
CAPABILITY_TARMOGOYF_NEST = "static.aura.grant_create_tarmogoyf_token_ability"
CAPABILITY_TEMPT_WITH_MAYHEM = (
    "spell.tempting_offer.copy_target_instant_or_sorcery"
)
CAPABILITY_TITANS_VANGUARD = (
    "trigger.cast_or_attack.colorless_creatures_plus_one_counter"
)

SUNKEN_PALACE_EXILE_COST = 7
TARMOGOYF_CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }
)


@dataclass(frozen=True)
class EnergyLifeGainEvent:
    """One discrete life-gaining event (e.g., each lifelink creature's hit)."""

    player_id: str
    amount: int


@dataclass(frozen=True)
class SphinxEnergyResult:
    player_id: str
    energy_before: int
    energy_gained: int
    energy_after: int
    trigger_count: int


def resolve_sphinx_life_gain_triggers(
    *,
    player_id: str,
    starting_energy: int,
    life_gain_events: Sequence[EnergyLifeGainEvent],
) -> SphinxEnergyResult:
    """Resolve one energy trigger per discrete life-gaining event (CR 119.9 / 122.1d)."""
    if starting_energy < 0:
        raise GameRuleError("Starting energy cannot be negative.")
    gained = 0
    triggers = 0
    for event in life_gain_events:
        if event.player_id != player_id:
            continue
        if event.amount < 0:
            raise GameRuleError("Life gain amount cannot be negative.")
        if event.amount == 0:
            continue
        gained += event.amount
        triggers += 1
    return SphinxEnergyResult(
        player_id=player_id,
        energy_before=starting_energy,
        energy_gained=gained,
        energy_after=starting_energy + gained,
        trigger_count=triggers,
    )


@dataclass(frozen=True)
class SphinxDrawResult:
    player_id: str
    x_paid: int
    energy_after: int
    cards_drawn: int


def resolve_sphinx_pay_energy_draw(
    *,
    player_id: str,
    current_energy: int,
    x: int,
    mana_paid: bool,
    source_tapped: bool,
) -> SphinxDrawResult:
    """Validate and resolve ``{W}{U}{U}, {T}, Pay X {E}: Draw X cards.``."""
    if x < 0:
        raise GameRuleError("X must be non-negative.")
    if not mana_paid:
        raise GameRuleError("Mana cost {W}{U}{U} must be paid.")
    if not source_tapped:
        raise GameRuleError("Source must be tapped as part of activation cost.")
    if x > current_energy:
        raise GameRuleError(
            f"Cannot pay {x} energy counters with only {current_energy} available."
        )
    return SphinxDrawResult(
        player_id=player_id,
        x_paid=x,
        energy_after=current_energy - x,
        cards_drawn=x,
    )


@dataclass(frozen=True)
class StackObjectSnapshot:
    """Immutable snapshot of a spell or ability on the stack for copying (CR 707.10)."""

    object_id: str
    controller_id: str
    kind: str  # "spell" | "activated_ability" | "triggered_ability" | "mana_ability"
    card_types: frozenset[str] = frozenset()
    is_mana_ability: bool = False
    x_value: int | None = None
    modes: tuple[int, ...] = ()
    targets: tuple[str, ...] = ()
    damage_division: tuple[int, ...] = ()
    additional_costs_paid: tuple[str, ...] = ()
    countered: bool = False


@dataclass(frozen=True)
class StackCopyRecord:
    source_object_id: str
    controller_id: str
    is_cast: bool
    x_value: int | None
    modes: tuple[int, ...]
    targets: tuple[str, ...]
    damage_division: tuple[int, ...]
    additional_costs_paid: tuple[str, ...]
    becomes_token_on_resolve: bool


def _copy_stack_object(
    original: StackObjectSnapshot,
    *,
    copy_controller_id: str,
    new_targets: Sequence[str] | None,
    legal_targets: Iterable[str] | None,
) -> StackCopyRecord:
    if new_targets is None:
        chosen_targets = original.targets
    else:
        if len(new_targets) != len(original.targets):
            raise GameRuleError("Target count must match the original spell or ability.")
        legal_set = set(legal_targets) if legal_targets is not None else None
        resolved: list[str] = []
        for old_t, new_t in zip(original.targets, new_targets):
            if legal_set is not None and new_t not in legal_set:
                resolved.append(old_t)
            else:
                resolved.append(new_t)
        chosen_targets = tuple(resolved)
    becomes_token = (
        original.kind == "spell"
        and "instant" not in original.card_types
        and "sorcery" not in original.card_types
    )
    return StackCopyRecord(
        source_object_id=original.object_id,
        controller_id=copy_controller_id,
        is_cast=False,
        x_value=original.x_value,
        modes=original.modes,
        targets=chosen_targets,
        damage_division=original.damage_division,
        additional_costs_paid=original.additional_costs_paid,
        becomes_token_on_resolve=becomes_token,
    )


@dataclass(frozen=True)
class SunkenPalaceManaActivation:
    controller_id: str
    exiled_card_ids: tuple[str, ...]
    mana_added: str = "{U}"
    delayed_copy_armed: bool = True


def activate_sunken_palace_copy_mana(
    *,
    controller_id: str,
    graveyard_card_ids: Sequence[str],
    exiled_card_ids: Sequence[str],
    mana_paid: bool,
    source_tapped: bool,
) -> SunkenPalaceManaActivation:
    """Validate activation of Sunken Palace's third ability (CR 605.1a / 603.7)."""
    if not mana_paid:
        raise GameRuleError("Mana cost {1}{U} must be paid.")
    if not source_tapped:
        raise GameRuleError("Sunken Palace must be tapped to activate this ability.")
    if len(exiled_card_ids) != SUNKEN_PALACE_EXILE_COST:
        raise GameRuleError(
            f"Must exile exactly {SUNKEN_PALACE_EXILE_COST} cards from your graveyard."
        )
    if len(set(exiled_card_ids)) != SUNKEN_PALACE_EXILE_COST:
        raise GameRuleError("Exiled graveyard cards must be distinct.")
    gy_set = set(graveyard_card_ids)
    for cid in exiled_card_ids:
        if cid not in gy_set:
            raise GameRuleError(f"Card {cid!r} is not in controller's graveyard.")
    return SunkenPalaceManaActivation(
        controller_id=controller_id,
        exiled_card_ids=tuple(exiled_card_ids),
    )


def resolve_sunken_palace_delayed_copy(
    *,
    activation: SunkenPalaceManaActivation,
    target_object: StackObjectSnapshot,
    new_targets: Sequence[str] | None = None,
    legal_targets: Iterable[str] | None = None,
) -> StackCopyRecord | None:
    """Resolve Sunken Palace's delayed trigger when the mana is spent.

    Mana abilities cannot be copied. Copies still resolve even if the original
    spell or ability was countered before the delayed trigger resolves.
    """
    if not activation.delayed_copy_armed:
        return None
    if target_object.is_mana_ability or target_object.kind == "mana_ability":
        return None
    return _copy_stack_object(
        target_object,
        copy_controller_id=activation.controller_id,
        new_targets=new_targets,
        legal_targets=legal_targets,
    )


@dataclass(frozen=True)
class TarmogoyfTokenSpec:
    name: str
    mana_cost: str
    colors: frozenset[str]
    card_types: frozenset[str]
    subtypes: frozenset[str]
    power: int
    toughness: int


def count_graveyard_card_types(
    graveyard_cards_types: Sequence[Iterable[str]],
) -> int:
    """Count distinct recognized card types across all graveyards (includes kindred)."""
    seen: set[str] = set()
    for card_types in graveyard_cards_types:
        for ct in card_types:
            norm = ct.strip().casefold()
            if norm in TARMOGOYF_CARD_TYPES:
                seen.add(norm)
    return len(seen)


def compute_tarmogoyf_token_spec(
    graveyard_cards_types: Sequence[Iterable[str]],
) -> TarmogoyfTokenSpec:
    """Build the current Tarmogoyf token characteristics (CR 111.3 / 300.1)."""
    n_types = count_graveyard_card_types(graveyard_cards_types)
    return TarmogoyfTokenSpec(
        name="Tarmogoyf",
        mana_cost="{1}{G}",
        colors=frozenset({"G"}),
        card_types=frozenset({"creature"}),
        subtypes=frozenset({"lhurgoyf"}),
        power=n_types,
        toughness=n_types + 1,
    )


def enchanted_land_granted_ability_text() -> str:
    return '{1}{G}, {T}: Create a Tarmogoyf token.'


@dataclass(frozen=True)
class TemptWithMayhemResult:
    target_spell_id: str
    controller_id: str
    opponents_who_copied: tuple[str, ...]
    controller_copy_count: int
    stack_copies_bottom_to_top: tuple[StackCopyRecord, ...]
    resolution_order: tuple[StackCopyRecord, ...]


def resolve_tempt_with_mayhem(
    *,
    tempt_spell_id: str,
    controller_id: str,
    target_spell: StackObjectSnapshot,
    opponent_order: Sequence[str],
    opponent_choices: Mapping[str, bool],
    opponent_new_targets: Mapping[str, Sequence[str]] | None = None,
    controller_new_targets: Sequence[Sequence[str]] | None = None,
    legal_targets: Iterable[str] | None = None,
) -> TemptWithMayhemResult:
    """Resolve Tempt with Mayhem per CR 707.10 and official 2024-06-07 rulings.

    - Cannot target itself.
    - Target must be an instant or sorcery spell.
    - Opponents decide in turn order (starting with next opponent in turn order
      or the active player if that player is an opponent).
    - Controller copies once plus once per opponent who copied.
    - Controller's copies go on the stack last, so they resolve first, followed
      by opponents' copies in reverse creation order.
    """
    if target_spell.object_id == tempt_spell_id:
        raise GameRuleError("Tempt with Mayhem cannot target itself.")
    if target_spell.kind != "spell":
        raise GameRuleError("Tempt with Mayhem must target a spell.")
    if not ({"instant", "sorcery"} & {t.casefold() for t in target_spell.card_types}):
        raise GameRuleError("Tempt with Mayhem must target an instant or sorcery spell.")

    stack_bottom_to_top: list[StackCopyRecord] = []
    opponents_copied: list[str] = []
    for opp_id in opponent_order:
        if opp_id == controller_id:
            continue
        if opponent_choices.get(opp_id, False):
            opponents_copied.append(opp_id)
            opp_targets = (
                opponent_new_targets.get(opp_id) if opponent_new_targets else None
            )
            stack_bottom_to_top.append(
                _copy_stack_object(
                    target_spell,
                    copy_controller_id=opp_id,
                    new_targets=opp_targets,
                    legal_targets=legal_targets,
                )
            )

    controller_copies = 1 + len(opponents_copied)
    for idx in range(controller_copies):
        ctrl_targets = None
        if controller_new_targets is not None and idx < len(controller_new_targets):
            ctrl_targets = controller_new_targets[idx]
        stack_bottom_to_top.append(
            _copy_stack_object(
                target_spell,
                copy_controller_id=controller_id,
                new_targets=ctrl_targets,
                legal_targets=legal_targets,
            )
        )

    bottom_to_top = tuple(stack_bottom_to_top)
    return TemptWithMayhemResult(
        target_spell_id=target_spell.object_id,
        controller_id=controller_id,
        opponents_who_copied=tuple(opponents_copied),
        controller_copy_count=controller_copies,
        stack_copies_bottom_to_top=bottom_to_top,
        resolution_order=tuple(reversed(bottom_to_top)),
    )


@dataclass(frozen=True)
class CreatureSnapshot:
    object_id: str
    controller_id: str
    is_creature: bool
    has_devoid: bool
    printed_colors: frozenset[str] = frozenset()
    granted_colors: frozenset[str] | None = None
    zone: str = "battlefield"
    plus_one_counters: int = 0


def is_effective_colorless(creature: CreatureSnapshot) -> bool:
    """Devoid works in all zones; granting a color overrides devoid (CR 702.114a)."""
    if creature.granted_colors is not None:
        return len(creature.granted_colors) == 0
    if creature.has_devoid:
        return True
    return len(creature.printed_colors) == 0


def resolve_titans_vanguard_trigger(
    *,
    controller_id: str,
    event_kind: str,  # "cast" | "attack"
    source_object_id: str,
    permanents: Sequence[CreatureSnapshot],
) -> dict[str, int]:
    """Put a +1/+1 counter on each colorless creature you control.

    On ``cast``, Titans' Vanguard itself is still on the stack and does NOT
    receive a +1/+1 counter (and the trigger resolves even if countered).
    """
    if event_kind not in {"cast", "attack"}:
        raise GameRuleError(f"Unsupported Titans' Vanguard trigger event: {event_kind!r}")
    updated: dict[str, int] = {}
    for perm in permanents:
        if perm.controller_id != controller_id:
            continue
        if not perm.is_creature:
            continue
        if perm.zone != "battlefield":
            continue
        if event_kind == "cast" and perm.object_id == source_object_id:
            continue
        if is_effective_colorless(perm):
            updated[perm.object_id] = perm.plus_one_counters + 1
    return updated


__all__ = [
    "ALREADY_EXACT_CARDS",
    "CAPABILITY_SPHINX_ACTIVATE",
    "CAPABILITY_SPHINX_TRIGGER",
    "CAPABILITY_SUNKEN_PALACE",
    "CAPABILITY_TARMOGOYF_NEST",
    "CAPABILITY_TEMPT_WITH_MAYHEM",
    "CAPABILITY_TITANS_VANGUARD",
    "CreatureSnapshot",
    "EnergyLifeGainEvent",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "SCHEMA_VERSION",
    "SUNKEN_PALACE_EXILE_COST",
    "SphinxDrawResult",
    "SphinxEnergyResult",
    "StackCopyRecord",
    "StackObjectSnapshot",
    "SunkenPalaceManaActivation",
    "TARMOGOYF_CARD_TYPES",
    "TarmogoyfTokenSpec",
    "TemptWithMayhemResult",
    "activate_sunken_palace_copy_mana",
    "compute_tarmogoyf_token_spec",
    "count_graveyard_card_types",
    "enchanted_land_granted_ability_text",
    "is_effective_colorless",
    "resolve_sphinx_life_gain_triggers",
    "resolve_sphinx_pay_energy_draw",
    "resolve_sunken_palace_delayed_copy",
    "resolve_tempt_with_mayhem",
    "resolve_titans_vanguard_trigger",
]
