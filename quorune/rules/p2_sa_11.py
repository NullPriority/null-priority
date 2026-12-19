"""Typed rules helpers for Stage A ``sa-11`` (6 newest Commander precon cards).

Cards covered:
- ``U.S.S. Farragut, Bold Explorer`` (Landfall: optional creature from hand with haste, delayed end-step bottom + reflexive draw)
- ``U.S.S. Prometheus, Prototype`` (already ``exact`` in baseline compiler; untouched)
- ``U.S.S. Stargazer, Here and There`` (Picard Maneuver attack trigger: tapped and attacking 4/3 Spacecraft Illusion token with flying, exiled at end of combat)
- ``Unification`` (Saga chapters I & II residual; chapter III already exact)
- ``Võx, Child of the Collective`` (ETB / first main phase: next artifact creature spell and next Spacecraft spell gain undaunted)
- ``World at War`` (extra combat + main after second main phase, delayed combat-begin untap of all creatures that attacked this turn; Rebound already exact)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "U.S.S. Farragut, Bold Explorer",
    "U.S.S. Prometheus, Prototype",
    "U.S.S. Stargazer, Here and There",
    "Unification",
    "Võx, Child of the Collective",
    "World at War",
)

WIRED_CARDS: tuple[str, ...] = (
    "U.S.S. Farragut, Bold Explorer",
    "U.S.S. Stargazer, Here and There",
    "Unification",
    "Võx, Child of the Collective",
    "World at War",
)

USS_FARRAGUT_CAPABILITY = (
    "trigger.landfall.optional_hand_creature_haste_delayed_bottom_draw"
)
USS_STARGAZER_CAPABILITY = (
    "trigger.attack.create_tapped_attacking_spacecraft_illusion_exile_eoc"
)
UNIFICATION_CH1_CAPABILITY = (
    "saga.chapter.target_owner_draws_two_then_shuffles_into_library"
)
UNIFICATION_CH2_CAPABILITY = (
    "saga.chapter.optional_put_spacecraft_from_hand_or_graveyard"
)
VOX_CAPABILITY = (
    "trigger.etb_or_main.grant_undaunted_next_artifact_creature_and_spacecraft"
)
WORLD_AT_WAR_CAPABILITY = (
    "spell.extra_combat_and_main_after_second_main_delayed_untap_attackers"
)


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    card_types = card.get("card_types")
    if isinstance(card_types, (list, tuple, set, frozenset)):
        return _normalize_tokens(card_types)
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_tokens(left.split())


def _card_subtypes(card: Mapping[str, Any]) -> frozenset[str]:
    subtypes = card.get("subtypes")
    if isinstance(subtypes, (list, tuple, set, frozenset)):
        return _normalize_tokens(subtypes)
    type_line = str(card.get("type_line") or "")
    for sep in ("—", "-"):
        if sep in type_line:
            return _normalize_tokens(type_line.split(sep, 1)[1].split())
    return frozenset()


def is_creature_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has the creature card type."""
    return "creature" in _card_types(card)


def is_artifact_creature_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has both artifact and creature card types."""
    types = _card_types(card)
    return "artifact" in types and "creature" in types


def is_spacecraft_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has the Spacecraft subtype."""
    return "spacecraft" in _card_subtypes(card)


# ---------------------------------------------------------------------------
# U.S.S. Farragut, Bold Explorer
# ---------------------------------------------------------------------------


def landfall_triggers_on_event(
    event_kind: str,
    *,
    controller: str,
    land_controller: str,
) -> bool:
    """Return True when a land entering under ``controller`` fires Landfall.

    Scryfall ruling (2026-10-07): Landfall triggers whenever a land enters under
    your control for any reason, and does NOT trigger when an existing permanent
    merely becomes a land.
    """
    return event_kind == "land.enter" and controller == land_controller


@dataclass(frozen=True, slots=True)
class FarragutLandfallResult:
    put_onto_battlefield_id: str | None
    granted_haste: bool
    delayed_end_step_incarnation_id: str | None


def resolve_uss_farragut_landfall(
    hand: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    chosen_card_id: str | None = None,
    incarnation_id: str | None = None,
) -> FarragutLandfallResult:
    """Resolve U.S.S. Farragut's Landfall trigger.

    You may put a creature card from your hand onto the battlefield. It gains
    haste. At the beginning of the next end step, put it on the bottom of your
    library. When you do, draw a card.
    """
    if chosen_card_id is None:
        return FarragutLandfallResult(
            put_onto_battlefield_id=None,
            granted_haste=False,
            delayed_end_step_incarnation_id=None,
        )
    chosen = next((c for c in hand if c.get("object_id") == chosen_card_id), None)
    if chosen is None:
        raise ValueError(f"Chosen card {chosen_card_id!r} is not in hand")
    if chosen.get("owner") != controller:
        raise ValueError("Chosen card must be from your own hand")
    if not is_creature_card(chosen):
        raise ValueError("Chosen card must be a creature card")
    bound_incarnation = incarnation_id or f"bf:{chosen_card_id}"
    return FarragutLandfallResult(
        put_onto_battlefield_id=str(chosen_card_id),
        granted_haste=True,
        delayed_end_step_incarnation_id=bound_incarnation,
    )


@dataclass(frozen=True, slots=True)
class FarragutEndStepResult:
    moved_to_bottom_id: str | None
    reflexive_draw_count: int


def resolve_uss_farragut_delayed_end_step(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    incarnation_id: str,
) -> FarragutEndStepResult:
    """Resolve the delayed next-end-step trigger and reflexive draw.

    Only if the matching battlefield incarnation is actually put on the bottom
    of its owner's library does the reflexive "When you do, draw a card." fire.
    """
    target = next(
        (c for c in battlefield if c.get("incarnation_id") == incarnation_id),
        None,
    )
    if target is None:
        return FarragutEndStepResult(moved_to_bottom_id=None, reflexive_draw_count=0)
    return FarragutEndStepResult(
        moved_to_bottom_id=str(target["object_id"]),
        reflexive_draw_count=1,
    )


# ---------------------------------------------------------------------------
# U.S.S. Stargazer, Here and There
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StargazerTokenSpec:
    token_id: str
    controller: str
    defender: str
    power: int = 4
    toughness: int = 3
    colors: tuple[str, ...] = ()
    types: tuple[str, ...] = ("artifact", "creature")
    subtypes: tuple[str, ...] = ("spacecraft", "illusion")
    keywords: tuple[str, ...] = ("flying",)
    tapped: bool = True
    attacking: bool = True
    exile_at_end_of_combat: bool = True


def resolve_uss_stargazer_attack_trigger(
    *,
    controller: str,
    defender: str,
    token_id: str = "stargazer-illusion-1",
) -> StargazerTokenSpec:
    """Create the tapped and attacking 4/3 colorless Spacecraft Illusion token."""
    return StargazerTokenSpec(
        token_id=token_id,
        controller=controller,
        defender=defender,
    )


def resolve_uss_stargazer_end_of_combat(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    token_id: str,
) -> str | None:
    """Return the token id to exile at end of combat if it is still present."""
    for perm in battlefield:
        if perm.get("object_id") == token_id:
            return str(token_id)
    return None


# ---------------------------------------------------------------------------
# Unification (Chapters I and II; Chapter III is already exact)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UnificationChapter1Result:
    owner: str | None
    cards_drawn: int
    shuffled_creature_id: str | None


def resolve_unification_chapter_1(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    target_id: str | None = None,
    target_legal: bool = True,
) -> UnificationChapter1Result:
    """Resolve Unification chapter I.

    Scryfall ruling (2026-10-07): If you don't choose a target for the first
    chapter ability, that ability has no effect and no one draws any cards.
    If the chosen target becomes illegal before resolution, nothing happens.
    """
    if target_id is None or not target_legal:
        return UnificationChapter1Result(
            owner=None,
            cards_drawn=0,
            shuffled_creature_id=None,
        )
    creature = next((c for c in battlefield if c.get("object_id") == target_id), None)
    if creature is None or not is_creature_card(creature):
        return UnificationChapter1Result(
            owner=None,
            cards_drawn=0,
            shuffled_creature_id=None,
        )
    owner = creature.get("owner")
    return UnificationChapter1Result(
        owner=str(owner) if owner is not None else None,
        cards_drawn=2,
        shuffled_creature_id=str(target_id),
    )


@dataclass(frozen=True, slots=True)
class UnificationChapter2Result:
    put_onto_battlefield_id: str | None
    source_zone: str | None


def resolve_unification_chapter_2(
    hand: Sequence[Mapping[str, Any]],
    graveyard: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    chosen_card_id: str | None = None,
    source_zone: str | None = None,
) -> UnificationChapter2Result:
    """Resolve Unification chapter II.

    You may put a Spacecraft card from your hand or graveyard onto the battlefield.
    """
    if chosen_card_id is None:
        return UnificationChapter2Result(put_onto_battlefield_id=None, source_zone=None)
    if source_zone == "hand":
        zone_cards = hand
    elif source_zone == "graveyard":
        zone_cards = graveyard
    else:
        raise ValueError(f"source_zone must be 'hand' or 'graveyard', got {source_zone!r}")
    chosen = next((c for c in zone_cards if c.get("object_id") == chosen_card_id), None)
    if chosen is None:
        raise ValueError(f"Chosen card {chosen_card_id!r} not found in {source_zone}")
    if chosen.get("owner") != controller:
        raise ValueError(f"Chosen card must be from your own {source_zone}")
    if not is_spacecraft_card(chosen):
        raise ValueError("Chosen card must be a Spacecraft card")
    return UnificationChapter2Result(
        put_onto_battlefield_id=str(chosen_card_id),
        source_zone=source_zone,
    )


# ---------------------------------------------------------------------------
# Võx, Child of the Collective
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VoxUndauntedGrant:
    artifact_creature_available: bool = True
    spacecraft_available: bool = True


@dataclass(frozen=True, slots=True)
class VoxSpellCostResult:
    total_generic_cost: int
    mana_value: int
    undaunted_applied: bool
    undaunted_reduction: int
    remaining_grant: VoxUndauntedGrant
    consumed_slots: tuple[str, ...]


def vox_triggers_on_event(
    event_kind: str,
    *,
    controller: str,
    active_player: str,
    main_phase_number: int = 1,
) -> bool:
    """Return True when Võx triggers (ETB or beginning of your first main phase)."""
    if event_kind == "permanent.enter":
        return True
    if event_kind == "phase.main.begin":
        return controller == active_player and main_phase_number == 1
    return False


def apply_vox_undaunted_to_spell(
    grant: VoxUndauntedGrant,
    spell_card: Mapping[str, Any],
    *,
    opponent_count: int,
    base_generic_cost: int,
    mana_value: int,
    cost_increases: int = 0,
    other_reductions: int = 0,
) -> VoxSpellCostResult:
    """Apply Võx's undaunted grant to the next artifact creature and Spacecraft spell.

    Scryfall ruling (2026-10-07): Total cost = base/alternative cost + increases
    - reductions (clamped at 0). Mana value is determined only by printed mana cost
    and is unaffected by cost reductions.
    """
    consumed: list[str] = []
    art_avail = grant.artifact_creature_available
    spc_avail = grant.spacecraft_available
    if art_avail and is_artifact_creature_card(spell_card):
        art_avail = False
        consumed.append("artifact_creature")
    if spc_avail and is_spacecraft_card(spell_card):
        spc_avail = False
        consumed.append("spacecraft")
    undaunted_applied = bool(consumed)
    reduction = max(0, int(opponent_count)) if undaunted_applied else 0
    total_generic = max(
        0,
        int(base_generic_cost)
        + int(cost_increases)
        - int(other_reductions)
        - reduction,
    )
    return VoxSpellCostResult(
        total_generic_cost=total_generic,
        mana_value=int(mana_value),
        undaunted_applied=undaunted_applied,
        undaunted_reduction=reduction,
        remaining_grant=VoxUndauntedGrant(
            artifact_creature_available=art_avail,
            spacecraft_available=spc_avail,
        ),
        consumed_slots=tuple(consumed),
    )


# ---------------------------------------------------------------------------
# World at War
# ---------------------------------------------------------------------------

BASE_TURN_PHASES: tuple[str, ...] = (
    "beginning",
    "precombat_main",
    "combat",
    "postcombat_main",
    "ending",
)


@dataclass(frozen=True, slots=True)
class WorldAtWarPhaseResult:
    phases: tuple[str, ...]
    inserted: bool


def insert_world_at_war_phases(
    phases: Sequence[str],
    *,
    current_phase_index: int,
) -> WorldAtWarPhaseResult:
    """Insert an extra combat + main phase after the original postcombat main phase.

    Scryfall ruling (2010-06-15):
    - If World at War resolves before the first postcombat main phase ends, it
      inserts ``("combat", "postcombat_main")`` right after ``"postcombat_main"``.
      Multiple casts are cumulative and insert before the newest extra combat.
    - If cast after the first postcombat main phase has ended, it creates NO new
      phases (though rebound still works if cast from hand).
    """
    try:
        postcombat_idx = list(phases).index("postcombat_main")
    except ValueError:
        return WorldAtWarPhaseResult(phases=tuple(phases), inserted=False)
    if current_phase_index > postcombat_idx:
        return WorldAtWarPhaseResult(phases=tuple(phases), inserted=False)
    before = tuple(phases[: postcombat_idx + 1])
    after = tuple(phases[postcombat_idx + 1 :])
    return WorldAtWarPhaseResult(
        phases=before + ("extra_combat", "extra_main") + after,
        inserted=True,
    )


def resolve_world_at_war_combat_begin_untap(
    creatures: Sequence[Mapping[str, Any]],
    *,
    attacked_this_turn_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return ids of all creatures to untap at the beginning of the extra combat.

    Scryfall ruling (2010-06-15): Untap happens when the new combat phase begins
    (not when World at War resolves), and untaps ALL creatures that attacked this
    turn regardless of which combat phase they attacked in or who controls them.
    """
    attacked = set(attacked_this_turn_ids)
    return tuple(
        str(c["object_id"])
        for c in creatures
        if c.get("object_id") in attacked
    )
