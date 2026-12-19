"""Typed, rulings-faithful helpers for Stage A ``sa-58`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Ursine Monstrosity** (``{2}{G}``, 3/3 Creature — Bear Mutant):
  ``Trample`` (already compiled ``exact=True`` by baseline).
  At the beginning of combat on your turn, mill a card and choose an opponent at
  random. This creature attacks that player this combat if able. Until end of turn,
  this creature gains indestructible and gets +1/+1 for each card type among cards
  in your graveyard.
- **Winter, Cynical Opportunist** (``{2}{B}{G}``, 2/5 Legendary Creature — Human Warlock):
  ``Deathtouch`` (already compiled ``exact=True`` by baseline).
  ``Whenever Winter attacks, mill three cards.`` (already compiled ``exact=True`` by baseline).
  ``Delirium — At the beginning of your end step, you may exile any number of cards
  from your graveyard with four or more card types among them. If you do, put a
  permanent card from among them onto the battlefield with a finality counter on it.``
- **Wrenn and Seven** (``{3}{G}{G}``, Loyalty 5 Legendary Planeswalker — Wrenn):
  ``+1``, ``0``, and ``−3`` loyalty abilities (already compiled ``exact=True`` by baseline).
  ``−8: Return all permanent cards from your graveyard to your hand. You get an emblem
  with "You have no maximum hand size."``
- **Zimone, Mystery Unraveler** (``{2}{G}{U}``, 3/3 Legendary Creature — Human Wizard):
  ``Landfall — Whenever a land you control enters, manifest dread if this is the first
  time this ability has resolved this turn. Otherwise, you may turn a permanent you
  control face up.``
- **Arthur, Marigold Knight** (``{2}{U}{R}{W}``, 4/5 Legendary Creature — Mouse Knight):
  ``Haste`` (already compiled ``exact=True`` by baseline).
  Whenever Arthur and at least one other creature attack, look at the top six cards of
  your library. You may put a creature card from among them onto the battlefield tapped
  and attacking. Put the rest on the bottom of your library in a random order. Return
  that creature to its owner's hand at end of combat.
- **Bello, Bard of the Brambles** (``{1}{R}{G}``, 3/3 Legendary Creature — Raccoon Bard):
  During your turn, each non-Equipment artifact and non-Aura enchantment you control
  with mana value 4 or greater is a 4/4 Elemental creature in addition to its other
  types and has indestructible, haste, and "Whenever this creature deals combat damage
  to a player, draw a card."

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-58"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Ursine Monstrosity",
    "Winter, Cynical Opportunist",
    "Wrenn and Seven",
    "Zimone, Mystery Unraveler",
    "Arthur, Marigold Knight",
    "Bello, Bard of the Brambles",
)

# Fragment capability IDs (one per residual node wired in p2_wire_sa_58.py).
CAPABILITY_URSINE_MONSTROSITY_COMBAT = (
    "trigger.combat_begin.mill_random_opponent_must_attack_indestructible_type_pump"
)
CAPABILITY_WINTER_DELIRIUM_REANIMATE = (
    "trigger.end_step.delirium_exile_four_types_reanimate_finality"
)
CAPABILITY_WRENN_SEVEN_ULTIMATE = (
    "activated.loyalty.return_all_permanents_graveyard_no_max_hand_emblem"
)
CAPABILITY_ZIMONE_LANDFALL = (
    "trigger.landfall.first_manifest_dread_else_turn_face_up"
)
CAPABILITY_ARTHUR_ATTACK_LOOK = (
    "trigger.attack.with_another_look_six_creature_attacking_bounce_eoc"
)
CAPABILITY_BELLO_ANIMATE_STATIC = (
    "static.your_turn_non_equip_artifact_non_aura_enchantment_mv4_elemental_4_4"
)

# Official Magic card types (CR 205.2a / 300.1; supertypes and subtypes excluded).
CARD_TYPES: frozenset[str] = frozenset(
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
PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
WRENN_EMBLEM_TEXT = "You have no maximum hand size."
BELLO_COMBAT_DRAW_TEXT = "Whenever this creature deals combat damage to a player, draw a card."


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        item.strip().casefold()
        for item in raw
        if isinstance(item, str) and item.strip()
    )


def _split_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    """Split a Magic type line into ``(primary_types, subtypes)`` lowercased sets."""
    text = str(type_line or "")
    if "—" in text:
        left, right = text.split("—", 1)
    elif " - " in text:
        left, right = text.split(" - ", 1)
    else:
        left, right = text, ""
    return _normalize_tokens(left.split()), _normalize_tokens(right.split())


def extract_card_types(type_line: str) -> frozenset[str]:
    """Return only official card types (excludes supertypes and subtypes)."""
    primary, _ = _split_type_line(type_line)
    return primary & CARD_TYPES


def distinct_card_types_in_cards(type_lines: Sequence[str]) -> frozenset[str]:
    """Return the union of official card types across a sequence of type lines."""
    found: set[str] = set()
    for line in type_lines:
        found.update(extract_card_types(line))
    return frozenset(found)


def is_permanent_type_line(type_line: str) -> bool:
    """Return True iff the type line includes a permanent card type."""
    return bool(extract_card_types(type_line) & PERMANENT_TYPES)


# ---------------------------------------------------------------------------
# Ursine Monstrosity
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UrsineCombatTriggerResult:
    """Resolution summary for Ursine Monstrosity's beginning-of-combat trigger."""

    milled_card_id: str | None
    chosen_opponent: str | None
    must_attack_player_only: bool
    power_toughness_bonus: int
    granted_indestructible: bool
    card_types_counted: tuple[str, ...]
    combat_phase_index: int


def resolve_ursine_combat_trigger(
    *,
    library_top_card_id: str | None,
    chosen_opponent: str | None,
    graveyard_type_lines: Sequence[str],
    combat_phase_index: int = 1,
) -> UrsineCombatTriggerResult:
    """Resolve Ursine Monstrosity's beginning-of-combat ability.

    Rulings honored:
    - If you can't mill a card, you still follow the rest of the instructions.
    - Must attack the chosen player if able, NOT a planeswalker they control or a
      battle they protect.
    - Supertypes (Legendary, Basic, Snow) and subtypes (Horror, Room) are excluded
      from the card-type count.
    - Each combat phase triggers independently and ignores choices from earlier phases.
    """
    if combat_phase_index < 1:
        raise GameRuleError("combat_phase_index must be >= 1")
    types = distinct_card_types_in_cards(graveyard_type_lines)
    bonus = len(types)
    return UrsineCombatTriggerResult(
        milled_card_id=library_top_card_id,
        chosen_opponent=chosen_opponent,
        must_attack_player_only=chosen_opponent is not None,
        power_toughness_bonus=bonus,
        granted_indestructible=True,
        card_types_counted=tuple(sorted(types)),
        combat_phase_index=combat_phase_index,
    )


def ursine_must_attack_player(
    *,
    chosen_opponent: str | None,
    is_tapped: bool,
    cant_attack: bool,
    has_summoning_sickness_without_haste: bool,
    has_attack_cost: bool,
) -> str | None:
    """Return the player Ursine Monstrosity is forced to attack, or ``None`` if unconstrained.

    Ruling: If tapped, barred from attacking, summoning sick without haste, or if
    attacking the chosen player requires paying a cost, it is not forced to attack
    that player (and if it can still attack normally, controller chooses freely).
    """
    if (
        chosen_opponent is None
        or is_tapped
        or cant_attack
        or has_summoning_sickness_without_haste
        or has_attack_cost
    ):
        return None
    return chosen_opponent


# ---------------------------------------------------------------------------
# Winter, Cynical Opportunist
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WinterDeliriumResult:
    """Resolution summary for Winter, Cynical Opportunist's delirium end-step trigger."""

    exiled_card_ids: tuple[str, ...]
    returned_card_id: str | None
    finality_counter_added: bool
    card_types_exiled: tuple[str, ...]


def resolve_winter_delirium(
    *,
    selected_exile_cards: Sequence[tuple[str, str]],
    chosen_permanent_card_id: str | None,
) -> WinterDeliriumResult:
    """Resolve Winter's delirium end-step ability.

    Each element of ``selected_exile_cards`` is ``(card_id, type_line)``.
    If fewer than 4 distinct card types exist among them, raises ``GameRuleError``.
    If ``chosen_permanent_card_id`` is given, it must be among the exiled cards and
    must be a permanent card; it enters the battlefield with a finality counter.
    """
    if not selected_exile_cards:
        return WinterDeliriumResult(
            exiled_card_ids=(),
            returned_card_id=None,
            finality_counter_added=False,
            card_types_exiled=(),
        )
    exiled_map = {card_id: type_line for card_id, type_line in selected_exile_cards}
    types = distinct_card_types_in_cards(tuple(exiled_map.values()))
    if len(types) < 4:
        raise GameRuleError(
            f"Winter delirium requires 4+ card types among exiled cards, got {len(types)}"
        )
    if chosen_permanent_card_id is not None:
        if chosen_permanent_card_id not in exiled_map:
            raise GameRuleError("Winter must put a permanent card from among the exiled cards")
        if not is_permanent_type_line(exiled_map[chosen_permanent_card_id]):
            raise GameRuleError("Winter can only return a permanent card onto the battlefield")
    return WinterDeliriumResult(
        exiled_card_ids=tuple(card_id for card_id, _ in selected_exile_cards),
        returned_card_id=chosen_permanent_card_id,
        finality_counter_added=chosen_permanent_card_id is not None,
        card_types_exiled=tuple(sorted(types)),
    )


def finality_counter_destination(
    *,
    from_zone: str,
    to_zone: str,
    finality_counter_count: int,
    has_abilities: bool = True,
) -> str:
    """Apply the finality counter replacement rule (CR 122.1h).

    Rulings honored:
    - If a permanent with a finality counter would go to a graveyard from the
      battlefield, exile it instead (even if it has lost all abilities).
    - Multiple finality counters are redundant.
    - Moving to zones other than the graveyard (e.g., hand) is unaffected.
    """
    del has_abilities  # Finality counter replacement is a counter rule, not an ability.
    if finality_counter_count >= 1 and from_zone == "battlefield" and to_zone == "graveyard":
        return "exile"
    return to_zone


# ---------------------------------------------------------------------------
# Wrenn and Seven
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WrennSevenUltimateResult:
    """Resolution summary for Wrenn and Seven's ``−8`` loyalty ability."""

    returned_card_ids: tuple[str, ...]
    emblem_text: str
    no_maximum_hand_size: bool


def resolve_wrenn_seven_ultimate(
    graveyard_cards: Sequence[tuple[str, str]],
) -> WrennSevenUltimateResult:
    """Return all permanent cards from graveyard to hand and grant the emblem."""
    returned = tuple(
        card_id for card_id, type_line in graveyard_cards if is_permanent_type_line(type_line)
    )
    return WrennSevenUltimateResult(
        returned_card_ids=returned,
        emblem_text=WRENN_EMBLEM_TEXT,
        no_maximum_hand_size=True,
    )


# ---------------------------------------------------------------------------
# Zimone, Mystery Unraveler
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ZimoneLandfallResult:
    """Resolution summary for Zimone, Mystery Unraveler's landfall trigger."""

    action: str  # "manifest_dread" | "turn_face_up" | "decline_turn_face_up"
    manifested_card_id: str | None
    milled_card_id: str | None
    turned_face_up_card_id: str | None
    revealed_only_not_turned_face_up: bool
    manifest_dread_event_fired: bool


def can_turn_manifested_face_up(
    *,
    is_creature_card: bool,
    source_kind: str,
    lost_abilities: bool,
) -> bool:
    """Return True if a face-down permanent can be turned face up via its method.

    Rulings honored:
    - A manifested creature card may still be turned face up for its mana cost even
      if it loses its abilities while face down.
    - A face-down permanent using morph/disguise cannot be turned face up via that
      ability if it has lost its abilities.
    """
    kind = source_kind.casefold()
    if kind in {"manifest", "manifest_dread"}:
        return is_creature_card
    if kind in {"morph", "disguise"}:
        return not lost_abilities
    return is_creature_card and not lost_abilities


def resolve_zimone_landfall(
    *,
    resolutions_this_turn_so_far: int,
    library_top_cards: Sequence[str] = (),
    chosen_manifest_card_id: str | None = None,
    chosen_face_up_card_id: str | None = None,
    chosen_face_up_is_creature_or_able: bool = True,
    accept_turn_face_up: bool = True,
) -> ZimoneLandfallResult:
    """Resolve Zimone's landfall trigger.

    Rulings honored:
    - First resolution this turn manifests dread; subsequent resolutions optionally
      turn a permanent you control face up.
    - Library with 1 card: put that single card onto the battlefield face down (cannot
      choose to put it into graveyard).
    - Library with 0 cards: nothing moved, yet ``manifest_dread`` event still fires.
    - If a permanent cannot turn face up (e.g. instant/sorcery), it is revealed only
      and remains face down (``turned_face_up_card_id=None``).
    """
    if resolutions_this_turn_so_far == 0:
        top = tuple(library_top_cards[:2])
        if not top:
            return ZimoneLandfallResult(
                action="manifest_dread",
                manifested_card_id=None,
                milled_card_id=None,
                turned_face_up_card_id=None,
                revealed_only_not_turned_face_up=False,
                manifest_dread_event_fired=True,
            )
        if len(top) == 1:
            return ZimoneLandfallResult(
                action="manifest_dread",
                manifested_card_id=top[0],
                milled_card_id=None,
                turned_face_up_card_id=None,
                revealed_only_not_turned_face_up=False,
                manifest_dread_event_fired=True,
            )
        pick = chosen_manifest_card_id if chosen_manifest_card_id in top else top[0]
        other = top[1] if pick == top[0] else top[0]
        return ZimoneLandfallResult(
            action="manifest_dread",
            manifested_card_id=pick,
            milled_card_id=other,
            turned_face_up_card_id=None,
            revealed_only_not_turned_face_up=False,
            manifest_dread_event_fired=True,
        )

    if not accept_turn_face_up or chosen_face_up_card_id is None:
        return ZimoneLandfallResult(
            action="decline_turn_face_up",
            manifested_card_id=None,
            milled_card_id=None,
            turned_face_up_card_id=None,
            revealed_only_not_turned_face_up=False,
            manifest_dread_event_fired=False,
        )
    if not chosen_face_up_is_creature_or_able:
        return ZimoneLandfallResult(
            action="turn_face_up",
            manifested_card_id=None,
            milled_card_id=None,
            turned_face_up_card_id=None,
            revealed_only_not_turned_face_up=True,
            manifest_dread_event_fired=False,
        )
    return ZimoneLandfallResult(
        action="turn_face_up",
        manifested_card_id=None,
        milled_card_id=None,
        turned_face_up_card_id=chosen_face_up_card_id,
        revealed_only_not_turned_face_up=False,
        manifest_dread_event_fired=False,
    )


def should_trigger_landfall(*, entered_battlefield_as_land: bool) -> bool:
    """Ruling: Becoming a land while already on the battlefield does NOT trigger landfall."""
    return bool(entered_battlefield_as_land)


# ---------------------------------------------------------------------------
# Arthur, Marigold Knight
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ArthurAttackResult:
    """Resolution summary for Arthur, Marigold Knight's attack trigger."""

    triggered: bool
    entered_card_id: str | None
    bottomed_card_ids: tuple[str, ...]
    entered_tapped_and_attacking: bool
    fires_attack_triggers: bool
    chosen_defender: str | None
    return_to_owners_hand_at_eoc: bool


def resolve_arthur_attack_trigger(
    *,
    attacking_with_another_creature: bool,
    top_six_cards: Sequence[tuple[str, str]],
    chosen_creature_card_id: str | None,
    chosen_defender: str | None = None,
) -> ArthurAttackResult:
    """Resolve Arthur, Marigold Knight's attack trigger.

    Rulings honored:
    - Triggers only when Arthur AND at least one other creature are declared attacking.
    - The creature put onto the battlefield enters tapped and attacking, so it was
      never declared as an attacker (attack triggers do NOT fire for it).
    - Controller chooses any player, planeswalker, or battle for it to attack,
      independent of what Arthur is attacking.
    - Remaining cards go to the bottom of the library in a random order.
    - That creature returns to its owner's hand at end of combat.
    """
    if not attacking_with_another_creature:
        return ArthurAttackResult(
            triggered=False,
            entered_card_id=None,
            bottomed_card_ids=(),
            entered_tapped_and_attacking=False,
            fires_attack_triggers=False,
            chosen_defender=None,
            return_to_owners_hand_at_eoc=False,
        )
    window = tuple(top_six_cards[:6])
    by_id = {card_id: type_line for card_id, type_line in window}
    if chosen_creature_card_id is not None:
        if chosen_creature_card_id not in by_id:
            raise GameRuleError("Arthur must choose a creature card from the top six cards")
        if "creature" not in extract_card_types(by_id[chosen_creature_card_id]):
            raise GameRuleError("Arthur can only put a creature card onto the battlefield")
    bottomed = tuple(card_id for card_id, _ in window if card_id != chosen_creature_card_id)
    return ArthurAttackResult(
        triggered=True,
        entered_card_id=chosen_creature_card_id,
        bottomed_card_ids=bottomed,
        entered_tapped_and_attacking=chosen_creature_card_id is not None,
        fires_attack_triggers=False,
        chosen_defender=chosen_defender if chosen_creature_card_id is not None else None,
        return_to_owners_hand_at_eoc=chosen_creature_card_id is not None,
    )


# ---------------------------------------------------------------------------
# Bello, Bard of the Brambles
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BelloAnimationProfile:
    """Layer characteristics applied by Bello during controller's turn."""

    applies: bool
    power: int | None
    toughness: int | None
    added_types: tuple[str, ...]
    granted_keywords: tuple[str, ...]
    granted_triggered_ability: str | None


def bello_animation_applies(
    *,
    is_controllers_turn: bool,
    controlled_by_bello_controller: bool,
    type_line: str,
    mana_value: int | float,
    bello_lost_abilities: bool = False,
) -> bool:
    """Return True if Bello's static continuous effect animates the permanent.

    Ruling: Even if an effect causes Bello to lose all abilities during your turn,
    the layer-4/6/7b effect already begun continues to apply to qualifying permanents.
    """
    del bello_lost_abilities
    if not (is_controllers_turn and controlled_by_bello_controller):
        return False
    if mana_value < 4:
        return False
    primary, subtypes = _split_type_line(type_line)
    qualifying_artifact = "artifact" in primary and "equipment" not in subtypes
    qualifying_enchantment = "enchantment" in primary and "aura" not in subtypes
    return qualifying_artifact or qualifying_enchantment


def bello_animation_profile(
    *,
    is_controllers_turn: bool,
    controlled_by_bello_controller: bool,
    type_line: str,
    mana_value: int | float,
    bello_lost_abilities: bool = False,
) -> BelloAnimationProfile:
    """Return the exact continuous animation profile for a permanent under Bello."""
    if not bello_animation_applies(
        is_controllers_turn=is_controllers_turn,
        controlled_by_bello_controller=controlled_by_bello_controller,
        type_line=type_line,
        mana_value=mana_value,
        bello_lost_abilities=bello_lost_abilities,
    ):
        return BelloAnimationProfile(
            applies=False,
            power=None,
            toughness=None,
            added_types=(),
            granted_keywords=(),
            granted_triggered_ability=None,
        )
    return BelloAnimationProfile(
        applies=True,
        power=4,
        toughness=4,
        added_types=("creature", "elemental"),
        granted_keywords=("indestructible", "haste"),
        granted_triggered_ability=BELLO_COMBAT_DRAW_TEXT,
    )


def bello_attachment_cleanup_on_opponent_upkeep(
    *,
    is_controllers_turn: bool,
    attached_equipment_ids: Sequence[str] = (),
    attached_aura_can_enchant_noncreature: Mapping[str, bool] | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(unattached_equipment_ids, illegal_aura_ids_to_graveyard)``.

    Rulings honored:
    - Equipment attached to an animated noncreature permanent becomes unattached
      during the next upkeep that isn't yours (SBA 704.5n).
    - Auras that can no longer legally enchant the permanent are put into their
      owners' graveyards (SBA 704.5m).
    """
    if is_controllers_turn:
        return ((), ())
    unattached = tuple(attached_equipment_ids)
    illegal_auras = tuple(
        aura_id
        for aura_id, valid in (attached_aura_can_enchant_noncreature or {}).items()
        if not valid
    )
    return (unattached, illegal_auras)
