"""Rules models and pure resolvers for Stage A ``sa-15`` cards.

Cards covered (6 total; 1 already exact, 5 residual wired via ``p2_wire_sa_15``):
- ``Omnath, Locus of the Void`` (already exact; preserved untouched)
- ``Plan for All Outcomes`` (ETB owner top/bottom choice + first noncreature spell empower Jace 1)
- ``Proteus Staff`` (sorcery-speed bottom + controller reveal-until-creature onto battlefield)
- ``Venser, Fervent Forger`` (Flash preserved exact + modal ETB: copy opponent spell twice OR two hasty copy tokens sacrificed at next end step)
- ``Exchange of Words`` (ETB exchange text boxes of two target creatures while Exchange remains on battlefield)
- ``Extinction Event`` (choose odd/even during resolution; exile each creature with matching mana value)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

P2_SA_15_ALREADY_EXACT_CARDS: tuple[str, ...] = ("Omnath, Locus of the Void",)

P2_SA_15_WIRED_CARDS: tuple[str, ...] = (
    "Plan for All Outcomes",
    "Proteus Staff",
    "Venser, Fervent Forger",
    "Exchange of Words",
    "Extinction Event",
)

P2_SA_15_ALL_CARDS: tuple[str, ...] = P2_SA_15_ALREADY_EXACT_CARDS + P2_SA_15_WIRED_CARDS

P2_SA_15_ORACLE_IDS: dict[str, str] = {
    "Omnath, Locus of the Void": "579225b5-50e2-4891-8871-0bf6dbc07e33",
    "Plan for All Outcomes": "7fd2cac5-cd29-4a47-9e89-9c6be39a0b67",
    "Proteus Staff": "97024e8e-dfde-4769-bc27-c3d6fad19e7c",
    "Venser, Fervent Forger": "9b1ae6d8-0cf3-4a67-9241-37f4bc5ddbdd",
    "Exchange of Words": "a55ef412-257b-4ecd-9440-4545521be938",
    "Extinction Event": "0a11a3a8-ee5f-4caf-bf84-c8248e07c825",
}


# ---------------------------------------------------------------------------
# Shared lightweight snapshot types
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PermanentRef:
    """Minimal immutable representation of a permanent for sa-15 resolvers."""

    object_id: str
    controller: str
    owner: str
    name: str
    types: frozenset[str] = frozenset()
    is_token: bool = False
    mana_cost_symbols: tuple[str, ...] = ()
    mana_value: int | None = None
    rules_text: str = ""
    granted_abilities: tuple[str, ...] = ()
    sticker_abilities: tuple[str, ...] = ()
    counters: Mapping[str, int] = field(default_factory=dict)
    tapped: bool = False
    attached_ids: tuple[str, ...] = ()
    copy_of_name: str | None = None
    copy_of_mana_value: int | None = None
    copy_of_types: frozenset[str] | None = None
    copy_of_rules_text: str | None = None


# ---------------------------------------------------------------------------
# 1. Plan for All Outcomes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class JaceTokenState:
    """A Jace planeswalker token controlled by a player (CR 701.71)."""

    object_id: str
    controller: str
    loyalty: int = 0
    is_token: bool = True
    name: str = "Jace"
    subtypes: frozenset[str] = frozenset({"Jace"})
    types: frozenset[str] = frozenset({"Planeswalker"})
    colors: frozenset[str] = frozenset({"U"})
    abilities: tuple[str, ...] = ("[−1]: Surveil 1", "[−3]: Draw a card.")


@dataclass(frozen=True, slots=True)
class PlanLibraryMoveResult:
    """Outcome of Plan for All Outcomes' ETB trigger."""

    moved: bool
    object_id: str | None
    owner: str | None
    destination: Literal["top", "bottom"] | None
    reason: str


def resolve_plan_etb_owner_library_choice(
    *,
    source_id: str,
    target: PermanentRef | None,
    owner_choice: Literal["top", "bottom"] = "top",
    target_still_legal: bool = True,
) -> PlanLibraryMoveResult:
    """Resolve: 'the owner of up to one other target nonland permanent puts it on
    their choice of the top or bottom of their library.'"""
    if target is None:
        return PlanLibraryMoveResult(
            moved=False, object_id=None, owner=None, destination=None, reason="no_target_chosen"
        )
    if not target_still_legal:
        return PlanLibraryMoveResult(
            moved=False,
            object_id=target.object_id,
            owner=target.owner,
            destination=None,
            reason="target_illegal",
        )
    if target.object_id == source_id:
        return PlanLibraryMoveResult(
            moved=False,
            object_id=target.object_id,
            owner=target.owner,
            destination=None,
            reason="cannot_target_self",
        )
    if "land" in {t.casefold() for t in target.types}:
        return PlanLibraryMoveResult(
            moved=False,
            object_id=target.object_id,
            owner=target.owner,
            destination=None,
            reason="land_not_legal_target",
        )
    if owner_choice not in ("top", "bottom"):
        raise ValueError(f"owner_choice must be 'top' or 'bottom', got {owner_choice!r}")
    return PlanLibraryMoveResult(
        moved=True,
        object_id=target.object_id,
        owner=target.owner,
        destination=owner_choice,
        reason="ok",
    )


def should_trigger_plan_first_noncreature(
    *,
    caster: str,
    controller: str,
    spell_types: Sequence[str],
    noncreature_spells_cast_by_controller_this_turn_including_current: int,
    source_on_battlefield_before_cast: bool,
) -> bool:
    """Per Scryfall ruling (2026-08-21): the turn you cast Plan for All Outcomes,
    its second ability won't trigger because you already cast a noncreature spell
    before it entered the battlefield."""
    if caster != controller:
        return False
    if not source_on_battlefield_before_cast:
        return False
    lowered = {t.casefold() for t in spell_types}
    if "creature" in lowered:
        return False
    return noncreature_spells_cast_by_controller_this_turn_including_current == 1


@dataclass(frozen=True, slots=True)
class EmpowerJaceResult:
    """Result of executing ``empower Jace N`` (CR 701.71)."""

    created_new_token: bool
    chosen_token_id: str
    new_loyalty: int
    tokens: tuple[JaceTokenState, ...]
    resolves_before_triggering_spell: bool = True
    resolves_if_triggering_spell_countered: bool = True


def resolve_empower_jace(
    *,
    controller: str,
    amount: int,
    existing_jace_permanents: Sequence[JaceTokenState],
    chosen_token_id: str | None = None,
    new_token_id: str = "jace-token-1",
) -> EmpowerJaceResult:
    """Resolve ``empower Jace N`` per CR 701.71 and Scryfall rulings:
    - Nontoken Jace planeswalkers are IGNORED.
    - Copy tokens that are Jace planeswalker tokens DO qualify.
    - If controller already controls one or more Jace planeswalker tokens,
      MUST choose one of them (cannot create a new one).
    - Otherwise create a 0-loyalty blue Jace planeswalker token with
      ``[−1]: Surveil 1`` and ``[−3]: Draw a card.`` and put N loyalty counters on it.
    """
    if amount < 0:
        raise ValueError(f"empower Jace amount must be non-negative, got {amount}")
    eligible = [
        tok
        for tok in existing_jace_permanents
        if tok.controller == controller
        and tok.is_token
        and "jace" in {s.casefold() for s in tok.subtypes}
        and "planeswalker" in {t.casefold() for t in tok.types}
    ]
    if eligible:
        selected = eligible[0]
        if chosen_token_id is not None:
            matched = [tok for tok in eligible if tok.object_id == chosen_token_id]
            if not matched:
                raise ValueError(f"chosen_token_id {chosen_token_id!r} is not an eligible Jace token")
            selected = matched[0]
        updated_loyalty = selected.loyalty + amount
        updated_list = tuple(
            JaceTokenState(
                object_id=tok.object_id,
                controller=tok.controller,
                loyalty=updated_loyalty if tok.object_id == selected.object_id else tok.loyalty,
                is_token=tok.is_token,
                name=tok.name,
                subtypes=tok.subtypes,
                types=tok.types,
                colors=tok.colors,
                abilities=tok.abilities,
            )
            for tok in existing_jace_permanents
        )
        return EmpowerJaceResult(
            created_new_token=False,
            chosen_token_id=selected.object_id,
            new_loyalty=updated_loyalty,
            tokens=updated_list,
        )
    created = JaceTokenState(object_id=new_token_id, controller=controller, loyalty=amount)
    return EmpowerJaceResult(
        created_new_token=True,
        chosen_token_id=created.object_id,
        new_loyalty=amount,
        tokens=tuple(existing_jace_permanents) + (created,),
    )


# ---------------------------------------------------------------------------
# 2. Proteus Staff
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LibraryCardRef:
    object_id: str
    name: str
    owner: str
    types: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ProteusStaffResult:
    resolved: bool
    reason: str
    put_on_battlefield: LibraryCardRef | None
    bottom_ordered: tuple[LibraryCardRef, ...]
    revealed: tuple[LibraryCardRef, ...]
    remaining_library_top_to_bottom: tuple[LibraryCardRef, ...]


def can_activate_proteus_staff(
    *,
    is_controller_main_phase: bool,
    stack_empty: bool,
    source_tapped: bool,
    available_generic: int,
    available_blue: int,
) -> bool:
    """Proteus Staff: ``{2}{U}, {T}: ... Activate only as a sorcery.``"""
    if not is_controller_main_phase or not stack_empty:
        return False
    if source_tapped:
        return False
    if available_blue < 1:
        return False
    return available_generic + (available_blue - 1) >= 2


def resolve_proteus_staff(
    *,
    target: LibraryCardRef | None,
    target_controller: str,
    owner_library_top_to_bottom: Sequence[LibraryCardRef],
    controller_library_top_to_bottom: Sequence[LibraryCardRef] | None = None,
    target_still_legal: bool = True,
    bottom_order_indices: Sequence[int] | None = None,
) -> ProteusStaffResult:
    """Resolve Proteus Staff:
    1. Put target creature on the bottom of its owner's library.
    2. That creature's controller reveals cards from the top of their library
       until they reveal a creature card.
    3. Put that creature card onto the battlefield and the rest on the bottom
       of their library in any order.
    """
    if target is None or not target_still_legal:
        return ProteusStaffResult(
            resolved=False,
            reason="target_illegal",
            put_on_battlefield=None,
            bottom_ordered=(),
            revealed=(),
            remaining_library_top_to_bottom=tuple(owner_library_top_to_bottom),
        )
    if "creature" not in {t.casefold() for t in target.types}:
        return ProteusStaffResult(
            resolved=False,
            reason="target_not_creature",
            put_on_battlefield=None,
            bottom_ordered=(),
            revealed=(),
            remaining_library_top_to_bottom=tuple(owner_library_top_to_bottom),
        )

    owner_is_controller = target.owner == target_controller
    owner_lib_after_bottom = list(owner_library_top_to_bottom) + [target]
    reveal_lib = (
        owner_lib_after_bottom
        if (owner_is_controller or controller_library_top_to_bottom is None)
        else list(controller_library_top_to_bottom)
    )

    revealed: list[LibraryCardRef] = []
    hit: LibraryCardRef | None = None
    rest_start = len(reveal_lib)
    for idx, card in enumerate(reveal_lib):
        revealed.append(card)
        if "creature" in {t.casefold() for t in card.types}:
            hit = card
            rest_start = idx + 1
            break

    non_hits = [c for c in revealed if hit is None or c.object_id != hit.object_id]
    if bottom_order_indices is not None:
        if sorted(bottom_order_indices) != list(range(len(non_hits))):
            raise ValueError("bottom_order_indices must be a permutation of revealed non-hit cards")
        ordered_bottom = tuple(non_hits[i] for i in bottom_order_indices)
    else:
        ordered_bottom = tuple(non_hits)

    remaining = tuple(reveal_lib[rest_start:]) + ordered_bottom
    return ProteusStaffResult(
        resolved=True,
        reason="ok" if hit is not None else "no_creature_in_library",
        put_on_battlefield=hit,
        bottom_ordered=ordered_bottom,
        revealed=tuple(revealed),
        remaining_library_top_to_bottom=remaining,
    )


# ---------------------------------------------------------------------------
# 3. Venser, Fervent Forger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StackSpellRef:
    object_id: str
    controller: str
    name: str
    types: frozenset[str]
    targets: tuple[str, ...] = ()
    modal_modes: tuple[str, ...] = ()
    x_value: int | None = None
    paid_additional_costs: tuple[str, ...] = ()
    damage_division: tuple[int, ...] = ()
    counter_distribution: tuple[int, ...] = ()
    is_copy: bool = False


@dataclass(frozen=True, slots=True)
class SpellCopyResult:
    resolved: bool
    reason: str
    copies: tuple[StackSpellRef, ...]
    triggers_cast_abilities: bool = False


def resolve_venser_mode_copy_spell(
    *,
    venser_controller: str,
    target_spell: StackSpellRef | None,
    new_targets_per_copy: Sequence[Sequence[str | None]] = (),
    legal_target_ids: frozenset[str] = frozenset(),
    target_still_legal: bool = True,
) -> SpellCopyResult:
    """Mode 1: Copy target instant or sorcery spell an opponent controls twice.
    Per Scryfall rulings (2026-08-21):
    - Copies are created on stack (NOT cast).
    - Keeps same mode(s), same X value, paid additional costs, and division/distribution.
    - May choose new targets per slot; if a new target is illegal/None, keeps original target.
    """
    if target_spell is None or not target_still_legal:
        return SpellCopyResult(resolved=False, reason="target_illegal", copies=())
    if target_spell.controller == venser_controller:
        return SpellCopyResult(resolved=False, reason="must_be_opponent_spell", copies=())
    lowered = {t.casefold() for t in target_spell.types}
    if not (lowered & {"instant", "sorcery"}):
        return SpellCopyResult(resolved=False, reason="must_be_instant_or_sorcery", copies=())

    copies: list[StackSpellRef] = []
    for copy_idx in range(2):
        chosen = list(target_spell.targets)
        if copy_idx < len(new_targets_per_copy):
            overrides = new_targets_per_copy[copy_idx]
            for slot_idx in range(min(len(chosen), len(overrides))):
                candidate = overrides[slot_idx]
                if candidate is not None and candidate in legal_target_ids:
                    chosen[slot_idx] = candidate
        copies.append(
            StackSpellRef(
                object_id=f"{target_spell.object_id}:copy:{copy_idx + 1}",
                controller=venser_controller,
                name=target_spell.name,
                types=target_spell.types,
                targets=tuple(chosen),
                modal_modes=target_spell.modal_modes,
                x_value=target_spell.x_value,
                paid_additional_costs=target_spell.paid_additional_costs,
                damage_division=target_spell.damage_division,
                counter_distribution=target_spell.counter_distribution,
                is_copy=True,
            )
        )
    return SpellCopyResult(
        resolved=True,
        reason="ok",
        copies=tuple(copies),
        triggers_cast_abilities=False,
    )


@dataclass(frozen=True, slots=True)
class VenserTokenCopy:
    object_id: str
    controller: str
    name: str
    types: frozenset[str]
    rules_text: str
    mana_value: int
    has_haste: bool = True
    sacrifice_at_next_end_step: bool = True
    is_token: bool = True
    tapped: bool = False
    counters: Mapping[str, int] = field(default_factory=dict)
    attached_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TokenCopyBatchResult:
    resolved: bool
    reason: str
    tokens: tuple[VenserTokenCopy, ...]
    tokens_see_each_other_etb: bool = True
    delayed_sacrifice_trigger_step: str = "next_end_step"


def resolve_venser_mode_copy_permanent(
    *,
    venser_controller: str,
    target_permanent: PermanentRef | None,
    target_still_legal: bool = True,
) -> TokenCopyBatchResult:
    """Mode 2: Create two tokens that are copies of target permanent an opponent controls.
    They gain haste. At the beginning of the next end step, sacrifice them.
    Per Scryfall rulings (2026-08-21):
    - Copies printed characteristics (or copiable values if target is copying another object).
    - Does NOT copy tapped state, counters, attached Auras/Equipment, or non-copy effects.
    - Tokens with {X} in mana cost treat X as 0.
    - Both tokens see each other enter the battlefield.
    """
    if target_permanent is None or not target_still_legal:
        return TokenCopyBatchResult(resolved=False, reason="target_illegal", tokens=())
    if target_permanent.controller == venser_controller:
        return TokenCopyBatchResult(resolved=False, reason="must_be_opponent_permanent", tokens=())

    copied_name = target_permanent.copy_of_name or target_permanent.name
    copied_types = (
        target_permanent.copy_of_types
        if target_permanent.copy_of_types is not None
        else target_permanent.types
    )
    copied_text = (
        target_permanent.copy_of_rules_text
        if target_permanent.copy_of_rules_text is not None
        else target_permanent.rules_text
    )
    if target_permanent.copy_of_mana_value is not None:
        copied_mv = target_permanent.copy_of_mana_value
    elif target_permanent.mana_value is not None:
        copied_mv = target_permanent.mana_value
    else:
        copied_mv = mana_value_from_symbols(target_permanent.mana_cost_symbols, is_token=target_permanent.is_token)

    tokens = tuple(
        VenserTokenCopy(
            object_id=f"{target_permanent.object_id}:venser_token:{idx + 1}",
            controller=venser_controller,
            name=copied_name,
            types=copied_types,
            rules_text=copied_text,
            mana_value=copied_mv,
        )
        for idx in range(2)
    )
    return TokenCopyBatchResult(
        resolved=True,
        reason="ok",
        tokens=tokens,
        tokens_see_each_other_etb=True,
        delayed_sacrifice_trigger_step="next_end_step",
    )


# ---------------------------------------------------------------------------
# 4. Exchange of Words
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TextBoxExchangeState:
    """Active Layer 3 text-changing effect created by Exchange of Words (CR 612.1)."""

    source_id: str
    creature_a_id: str
    creature_b_id: str
    snapshot_a_rules_text: str
    snapshot_b_rules_text: str
    active: bool = True


def create_exchange_of_words_state(
    *,
    source_id: str,
    source_on_battlefield: bool,
    creature_a: PermanentRef | None,
    creature_b: PermanentRef | None,
    target_a_legal: bool = True,
    target_b_legal: bool = True,
) -> TextBoxExchangeState | None:
    """Per Scryfall rulings (2022-10-07):
    - If Exchange of Words leaves before ETB resolves, text boxes are never exchanged.
    - If either target becomes illegal before ETB resolves, text boxes are never exchanged.
    """
    if not source_on_battlefield:
        return None
    if creature_a is None or creature_b is None:
        return None
    if not target_a_legal or not target_b_legal:
        return None
    if creature_a.object_id == creature_b.object_id:
        return None
    return TextBoxExchangeState(
        source_id=source_id,
        creature_a_id=creature_a.object_id,
        creature_b_id=creature_b.object_id,
        snapshot_a_rules_text=creature_a.rules_text,
        snapshot_b_rules_text=creature_b.rules_text,
        active=True,
    )


def effective_rules_text_after_exchange(
    state: TextBoxExchangeState | None,
    creature: PermanentRef,
    *,
    exchange_source_on_battlefield: bool,
    exchange_source_has_abilities: bool = True,  # noqa: ARG001 - intentionally ignored per ruling
) -> tuple[str, tuple[str, ...]]:
    """Return ``(effective_rules_text, sticker_and_granted_abilities)``.
    Per Scryfall rulings (2022-10-07):
    - Ability stickers and granted abilities are NOT part of rules text exchanged.
    - Even if Exchange of Words loses its abilities, the effect persists until it leaves.
    - Once exchanged, either creature leaving does NOT end the exchange for the other.
    """
    unexchanged_extras = creature.sticker_abilities + creature.granted_abilities
    if state is None or not state.active or not exchange_source_on_battlefield:
        return (creature.rules_text, unexchanged_extras)
    if creature.object_id == state.creature_a_id:
        return (state.snapshot_b_rules_text, unexchanged_extras)
    if creature.object_id == state.creature_b_id:
        return (state.snapshot_a_rules_text, unexchanged_extras)
    return (creature.rules_text, unexchanged_extras)


# ---------------------------------------------------------------------------
# 5. Extinction Event
# ---------------------------------------------------------------------------


def mana_value_from_symbols(symbols: Sequence[str], *, is_token: bool = False, is_copy: bool = False) -> int:
    """Compute mana value on battlefield:
    - Non-copy token has mana value 0 (even).
    - ``X`` on the battlefield is considered 0.
    """
    if is_token and not is_copy:
        return 0
    total = 0
    for raw in symbols:
        sym = raw.strip().strip("{}").upper()
        if not sym or sym == "X":
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = [p for p in sym.split("/") if p]
            if any(p.isdigit() for p in parts):
                total += max(int(p) for p in parts if p.isdigit())
            else:
                total += 1
        else:
            total += 1
    return total


@dataclass(frozen=True, slots=True)
class ExtinctionEventResult:
    chosen_parity: Literal["odd", "even"]
    exiled_ids: tuple[str, ...]
    surviving_ids: tuple[str, ...]
    priority_window_between_choice_and_exile: bool = False


def resolve_extinction_event(
    *,
    chosen_parity: Literal["odd", "even"],
    creatures: Sequence[PermanentRef],
) -> ExtinctionEventResult:
    """Resolve Extinction Event:
    - Choose odd or even while resolving (no priority window before exiling).
    - Zero is even.
    - Non-copy tokens have mana value 0; ``{X}`` on battlefield is 0.
    """
    if chosen_parity not in ("odd", "even"):
        raise ValueError(f"chosen_parity must be 'odd' or 'even', got {chosen_parity!r}")
    want_remainder = 1 if chosen_parity == "odd" else 0
    exiled: list[str] = []
    surviving: list[str] = []
    for creature in creatures:
        if "creature" not in {t.casefold() for t in creature.types}:
            continue
        if creature.mana_value is not None:
            mv = creature.mana_value
        else:
            mv = mana_value_from_symbols(
                creature.mana_cost_symbols,
                is_token=creature.is_token,
                is_copy=creature.copy_of_name is not None,
            )
        if mv % 2 == want_remainder:
            exiled.append(creature.object_id)
        else:
            surviving.append(creature.object_id)
    return ExtinctionEventResult(
        chosen_parity=chosen_parity,
        exiled_ids=tuple(exiled),
        surviving_ids=tuple(surviving),
    )


__all__ = [
    "EmpowerJaceResult",
    "ExtinctionEventResult",
    "JaceTokenState",
    "LibraryCardRef",
    "P2_SA_15_ALL_CARDS",
    "P2_SA_15_ALREADY_EXACT_CARDS",
    "P2_SA_15_ORACLE_IDS",
    "P2_SA_15_WIRED_CARDS",
    "PermanentRef",
    "PlanLibraryMoveResult",
    "ProteusStaffResult",
    "SpellCopyResult",
    "StackSpellRef",
    "TextBoxExchangeState",
    "TokenCopyBatchResult",
    "VenserTokenCopy",
    "can_activate_proteus_staff",
    "create_exchange_of_words_state",
    "effective_rules_text_after_exchange",
    "mana_value_from_symbols",
    "resolve_empower_jace",
    "resolve_extinction_event",
    "resolve_plan_etb_owner_library_choice",
    "resolve_proteus_staff",
    "resolve_venser_mode_copy_permanent",
    "resolve_venser_mode_copy_spell",
    "should_trigger_plan_first_noncreature",
]
