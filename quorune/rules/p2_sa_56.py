"""Typed, rulings-faithful helpers for Stage A ``sa-56`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Disorienting Choice** (``{3}{G}``, Sorcery):
  For each opponent, choose up to one target artifact or enchantment that player
  controls. For each permanent chosen this way, its controller may exile it. Then
  if one or more of the chosen permanents are still on the battlefield, you search
  your library for up to that many land cards, put them onto the battlefield tapped,
  then shuffle.
- **Experimental Lab // Staff Room** (``{3}{G} // {2}{G}``, Enchantment — Room):
  - *Experimental Lab*: When you unlock this door, manifest dread, then put two
    +1/+1 counters and a trample counter on that creature.
  - *Staff Room*: Whenever a creature you control deals combat damage to a player,
    turn that creature face up or put a +1/+1 counter on it.
- **Fear of Burning Alive** (``{4}{R}{R}``, 4/4 Enchantment Creature — Nightmare):
  ETB 4 damage to each opponent (already compiled ``exact=True`` by baseline).
  *Delirium* — Whenever a source you control deals noncombat damage to an opponent,
  if there are four or more card types among cards in your graveyard, this creature
  deals that amount of damage to target creature that player controls.
- **Glitch Interpreter** (``{2}{U}``, 2/3 Creature — Human Wizard):
  When this creature enters, if you control no face-down permanents, return this
  creature to its owner's hand and manifest dread.
  Combat damage draw trigger (already compiled ``exact=True`` by baseline).
- **Into the Pit** (``{2}{B}``, Enchantment):
  Look at top card of library any time (already compiled ``exact=True`` by baseline).
  You may cast spells from the top of your library by sacrificing a nonland permanent
  in addition to paying their other costs.
- **Kefnet the Mindful** (``{2}{U}``, 5/5 Legendary Creature — God):
  ``Flying, indestructible`` and attack/block restriction (both already compiled
  ``exact=True`` by baseline).
  ``{3}{U}: Draw a card, then you may return a land you control to its owner's hand.``

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-56"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Disorienting Choice",
    "Experimental Lab // Staff Room",
    "Fear of Burning Alive",
    "Glitch Interpreter",
    "Into the Pit",
    "Kefnet the Mindful",
)

# Face names registered with P2_FACE_HANDLERS (split card exposes both faces).
FAMILY_FACE_NAMES: tuple[str, ...] = (
    "Disorienting Choice",
    "Experimental Lab",
    "Staff Room",
    "Fear of Burning Alive",
    "Glitch Interpreter",
    "Into the Pit",
    "Kefnet the Mindful",
)

# Fragment capability IDs (one per residual node wired in p2_wire_sa_56.py).
CAPABILITY_DISORIENTING_CHOICE = "spell.opponents_may_exile_chosen_artifacts_or_enchantments_ramp"
CAPABILITY_EXPERIMENTAL_LAB = "trigger.unlock_door.manifest_dread_put_two_plus_one_and_trample"
CAPABILITY_STAFF_ROOM = "trigger.combat_damage.turn_face_up_or_plus_one_counter"
CAPABILITY_FEAR_OF_BURNING_ALIVE = "trigger.delirium.noncombat_damage_to_opponent_creature_damage"
CAPABILITY_GLITCH_INTERPRETER = "trigger.etb.no_face_down_return_self_and_manifest_dread"
CAPABILITY_INTO_THE_PIT = "static.cast_top_of_library_sacrifice_nonland_additional_cost"
CAPABILITY_KEFNET_ACTIVATED = "activated.draw_card_then_may_return_land_to_hand"

CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "conspiracy",
        "creature",
        "dungeon",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "phenomenon",
        "plane",
        "planeswalker",
        "scheme",
        "sorcery",
        "vanguard",
    }
)


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        item.strip().casefold()
        for item in raw
        if isinstance(item, str) and item.strip()
    )


def _primary_types(type_line: str) -> frozenset[str]:
    left = str(type_line or "").split("—", 1)[0].split(" - ", 1)[0]
    return _normalize_tokens(left.split())


def _is_land(type_line: str) -> bool:
    return "land" in _primary_types(type_line)


def _is_artifact_or_enchantment(type_line: str) -> bool:
    primary = _primary_types(type_line)
    return bool(primary & {"artifact", "enchantment"})


def _card_id(card: Mapping[str, Any]) -> str:
    return str(card.get("object_id") or card.get("card_id") or "")


# ---------------------------------------------------------------------------
# 1. Disorienting Choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DisorientingChoiceResolution:
    decision_order: tuple[str, ...]
    exiled_simultaneously: tuple[str, ...]
    remaining_on_battlefield: tuple[str, ...]
    max_lands_to_search: int
    lands_put_tapped: tuple[str, ...]
    shuffled_library: bool


def resolve_disorienting_choice(
    *,
    opponent_order: Sequence[str],
    chosen_targets: Mapping[str, Mapping[str, Any] | None],
    exile_decisions: Mapping[str, bool],
    searched_lands: Sequence[Mapping[str, Any]] = (),
) -> DisorientingChoiceResolution:
    """Resolve Disorienting Choice (CR 101.4, CR 608.2b, ruling 2024-09-20).

    - Opponents in turn order who control a chosen target decide whether to exile
      it, knowing earlier opponents' choices.
    - All permanents whose controllers chose to exile them are exiled simultaneously.
    - If one or more chosen permanents remain on the battlefield, controller may
      search their library for up to that many land cards, put them onto the
      battlefield tapped, then shuffle.
    """
    decision_order: list[str] = []
    exiled: list[str] = []
    remaining: list[str] = []

    for opponent in opponent_order:
        target = chosen_targets.get(opponent)
        if target is None:
            continue
        tid = _card_id(target)
        if not tid:
            raise GameRuleError("Disorienting Choice chosen target requires object_id")
        if not _is_artifact_or_enchantment(str(target.get("type_line") or "")):
            raise GameRuleError(
                f"Disorienting Choice can only target an artifact or enchantment, got {target.get('type_line')!r}"
            )
        decision_order.append(opponent)
        if bool(exile_decisions.get(opponent, False)):
            exiled.append(tid)
        else:
            remaining.append(tid)

    max_lands = len(remaining)
    if max_lands == 0:
        if searched_lands:
            raise GameRuleError(
                "Disorienting Choice cannot search for lands when no chosen permanents remain"
            )
        return DisorientingChoiceResolution(
            decision_order=tuple(decision_order),
            exiled_simultaneously=tuple(exiled),
            remaining_on_battlefield=(),
            max_lands_to_search=0,
            lands_put_tapped=(),
            shuffled_library=False,
        )

    if len(searched_lands) > max_lands:
        raise GameRuleError(
            f"Disorienting Choice can search for at most {max_lands} land cards, got {len(searched_lands)}"
        )
    chosen_land_ids: list[str] = []
    seen_lands: set[str] = set()
    for land in searched_lands:
        lid = _card_id(land)
        if not lid:
            raise GameRuleError("Disorienting Choice searched land requires object_id")
        if not _is_land(str(land.get("type_line") or "")):
            raise GameRuleError(f"Disorienting Choice cannot put nonland card {lid!r} onto the battlefield")
        if lid in seen_lands:
            raise GameRuleError(f"Disorienting Choice duplicate searched land: {lid!r}")
        seen_lands.add(lid)
        chosen_land_ids.append(lid)

    return DisorientingChoiceResolution(
        decision_order=tuple(decision_order),
        exiled_simultaneously=tuple(exiled),
        remaining_on_battlefield=tuple(remaining),
        max_lands_to_search=max_lands,
        lands_put_tapped=tuple(chosen_land_ids),
        shuffled_library=True,
    )


# ---------------------------------------------------------------------------
# 2. Manifest Dread (shared by Experimental Lab & Glitch Interpreter)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ManifestDreadResult:
    triggered_manifest_dread: bool
    manifested_card_id: str | None
    graveyard_card_id: str | None
    is_face_down_2_2_colorless: bool


def manifest_dread(
    library_top_cards: Sequence[Mapping[str, Any]],
    *,
    choose_index: int = 0,
) -> ManifestDreadResult:
    """Resolve manifest dread (CR 701.62, rulings 2024-09-20).

    - 0 cards in library: nothing is moved, but ``triggered_manifest_dread`` is True.
    - 1 card in library: that card is put onto the battlefield face down (cannot be
      put into the graveyard instead).
    - 2+ cards in library: look at top 2, manifest the chosen index (0 or 1), and
      put the other into the graveyard.
    """
    if not library_top_cards:
        return ManifestDreadResult(
            triggered_manifest_dread=True,
            manifested_card_id=None,
            graveyard_card_id=None,
            is_face_down_2_2_colorless=False,
        )
    if len(library_top_cards) == 1:
        only_id = _card_id(library_top_cards[0])
        return ManifestDreadResult(
            triggered_manifest_dread=True,
            manifested_card_id=only_id,
            graveyard_card_id=None,
            is_face_down_2_2_colorless=True,
        )
    if choose_index not in (0, 1):
        raise GameRuleError(f"manifest dread choose_index must be 0 or 1, got {choose_index!r}")
    top_two = (library_top_cards[0], library_top_cards[1])
    manifested = _card_id(top_two[choose_index])
    graveyard = _card_id(top_two[1 - choose_index])
    return ManifestDreadResult(
        triggered_manifest_dread=True,
        manifested_card_id=manifested,
        graveyard_card_id=graveyard,
        is_face_down_2_2_colorless=True,
    )


# ---------------------------------------------------------------------------
# 3. Experimental Lab // Staff Room
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ExperimentalLabResolution:
    manifest: ManifestDreadResult
    plus_one_counters_added: int
    trample_counters_added: int
    target_creature_id: str | None


def resolve_experimental_lab_trigger(
    library_top_cards: Sequence[Mapping[str, Any]],
    *,
    choose_index: int = 0,
) -> ExperimentalLabResolution:
    """Resolve Experimental Lab's unlock trigger (CR 701.62, CR 709.5e)."""
    result = manifest_dread(library_top_cards, choose_index=choose_index)
    if result.manifested_card_id is None:
        return ExperimentalLabResolution(
            manifest=result,
            plus_one_counters_added=0,
            trample_counters_added=0,
            target_creature_id=None,
        )
    return ExperimentalLabResolution(
        manifest=result,
        plus_one_counters_added=2,
        trample_counters_added=1,
        target_creature_id=result.manifested_card_id,
    )


@dataclass(frozen=True, slots=True)
class StaffRoomResolution:
    creature_id: str
    action: str
    turned_face_up: bool
    revealed_non_permanent_or_noncreature: bool
    plus_one_counters_added: int
    preserves_tapped_state: bool
    triggers_etb: bool


def resolve_staff_room_trigger(
    creature: Mapping[str, Any],
    *,
    prefer_turn_face_up: bool,
) -> StaffRoomResolution:
    """Resolve Staff Room's combat-damage trigger (CR 708.6, CR 708.7, rulings 2024-09-20).

    - If controller chooses to turn the creature face up and it is face down:
      - If its face-up side is a creature/permanent card, it turns face up without
        changing tapped state and without triggering ETB abilities.
      - If its face-up side is an instant or sorcery card, it is revealed and
        remains face down (no turn-face-up triggers fire).
    - Otherwise, put a +1/+1 counter on that creature.
    """
    cid = _card_id(creature)
    is_face_down = bool(creature.get("is_face_down", False))
    face_up_primary = _primary_types(str(creature.get("face_up_type_line") or creature.get("type_line") or ""))
    if prefer_turn_face_up and is_face_down:
        if bool(face_up_primary & {"instant", "sorcery"}) and not bool(
            face_up_primary & {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
        ):
            return StaffRoomResolution(
                creature_id=cid,
                action="reveal_remains_face_down",
                turned_face_up=False,
                revealed_non_permanent_or_noncreature=True,
                plus_one_counters_added=0,
                preserves_tapped_state=True,
                triggers_etb=False,
            )
        return StaffRoomResolution(
            creature_id=cid,
            action="turn_face_up",
            turned_face_up=True,
            revealed_non_permanent_or_noncreature=False,
            plus_one_counters_added=0,
            preserves_tapped_state=True,
            triggers_etb=False,
        )
    return StaffRoomResolution(
        creature_id=cid,
        action="put_plus_one_counter",
        turned_face_up=False,
        revealed_non_permanent_or_noncreature=False,
        plus_one_counters_added=1,
        preserves_tapped_state=True,
        triggers_etb=False,
    )


# ---------------------------------------------------------------------------
# 4. Fear of Burning Alive
# ---------------------------------------------------------------------------

def has_delirium(graveyard_cards: Sequence[Mapping[str, Any]]) -> bool:
    """Return True if there are four or more distinct card types in graveyard."""
    seen_types: set[str] = set()
    for card in graveyard_cards:
        primary = _primary_types(str(card.get("type_line") or ""))
        seen_types.update(primary & CARD_TYPES)
    return len(seen_types) >= 4


@dataclass(frozen=True, slots=True)
class FearOfBurningAliveTrigger:
    triggered: bool
    resolved: bool
    opponent: str
    target_creature_id: str | None
    damage_dealt: int


def resolve_fear_of_burning_alive_trigger(
    *,
    opponent: str,
    damage_amount: int,
    is_combat_damage: bool,
    source_controlled_by_you: bool,
    graveyard_on_trigger: Sequence[Mapping[str, Any]],
    graveyard_on_resolution: Sequence[Mapping[str, Any]],
    target_creature_id: str | None = None,
) -> FearOfBurningAliveTrigger:
    """Resolve Fear of Burning Alive's Delirium trigger (rulings 2024-09-20).

    - Triggers only for noncombat damage dealt by a source you control to an opponent.
    - Intervening-if checks delirium both at trigger time and on resolution.
    - Deals damage equal to the exact noncombat damage amount to target creature
      that player controls.
    """
    if is_combat_damage or not source_controlled_by_you or damage_amount <= 0:
        return FearOfBurningAliveTrigger(
            triggered=False,
            resolved=False,
            opponent=opponent,
            target_creature_id=None,
            damage_dealt=0,
        )
    if not has_delirium(graveyard_on_trigger):
        return FearOfBurningAliveTrigger(
            triggered=False,
            resolved=False,
            opponent=opponent,
            target_creature_id=None,
            damage_dealt=0,
        )
    if not has_delirium(graveyard_on_resolution):
        return FearOfBurningAliveTrigger(
            triggered=True,
            resolved=False,
            opponent=opponent,
            target_creature_id=None,
            damage_dealt=0,
        )
    return FearOfBurningAliveTrigger(
        triggered=True,
        resolved=True,
        opponent=opponent,
        target_creature_id=target_creature_id,
        damage_dealt=damage_amount if target_creature_id else 0,
    )


# ---------------------------------------------------------------------------
# 5. Glitch Interpreter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GlitchInterpreterResolution:
    triggered: bool
    resolved: bool
    returned_self_to_hand: bool
    manifest: ManifestDreadResult | None


def resolve_glitch_interpreter_trigger(
    *,
    face_down_count_on_trigger: int,
    face_down_count_on_resolution: int,
    self_on_battlefield_on_resolution: bool,
    library_top_cards: Sequence[Mapping[str, Any]],
    choose_index: int = 0,
) -> GlitchInterpreterResolution:
    """Resolve Glitch Interpreter's ETB trigger (rulings 2024-09-20).

    - Intervening-if: won't trigger if controller controls any face-down permanent
      on entry; does nothing if controller controls any on resolution.
    - If Glitch Interpreter has left the battlefield before resolution (and no
      face-down permanents are controlled), manifest dread still happens.
    """
    if face_down_count_on_trigger > 0:
        return GlitchInterpreterResolution(
            triggered=False,
            resolved=False,
            returned_self_to_hand=False,
            manifest=None,
        )
    if face_down_count_on_resolution > 0:
        return GlitchInterpreterResolution(
            triggered=True,
            resolved=False,
            returned_self_to_hand=False,
            manifest=None,
        )
    manifest = manifest_dread(library_top_cards, choose_index=choose_index)
    return GlitchInterpreterResolution(
        triggered=True,
        resolved=True,
        returned_self_to_hand=self_on_battlefield_on_resolution,
        manifest=manifest,
    )


# ---------------------------------------------------------------------------
# 6. Into the Pit
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class IntoThePitCastProposal:
    legal: bool
    reason: str
    card_id: str | None
    sacrificed_permanent_id: str | None
    cast_face_down: bool
    may_peek_next_top_during_cast: bool


def validate_into_the_pit_cast(
    top_card: Mapping[str, Any] | None,
    *,
    sacrificed_permanent: Mapping[str, Any] | None,
    controller: str,
    timing_is_legal: bool = True,
    cast_face_down_with_morph_or_disguise: bool = False,
) -> IntoThePitCastProposal:
    """Validate casting a spell from top of library via Into the Pit (rulings 2024-09-20).

    - Cannot play land cards this way.
    - Must sacrifice a nonland permanent controlled by ``controller`` as an additional cost.
    - Follows all normal timing rules and costs (including face-down morph/disguise for {3}).
    - Controller cannot look at the new top card until finished casting this spell.
    """
    if top_card is None:
        return IntoThePitCastProposal(False, "empty_library", None, None, False, False)
    cid = _card_id(top_card)
    if _is_land(str(top_card.get("type_line") or "")):
        return IntoThePitCastProposal(False, "land_cannot_be_cast", cid, None, False, False)
    if not timing_is_legal:
        return IntoThePitCastProposal(False, "illegal_timing", cid, None, False, False)
    if sacrificed_permanent is None:
        return IntoThePitCastProposal(False, "missing_sacrifice_cost", cid, None, False, False)
    sac_id = _card_id(sacrificed_permanent)
    if str(sacrificed_permanent.get("controller") or "") != controller:
        return IntoThePitCastProposal(False, "sacrifice_not_controlled", cid, sac_id, False, False)
    if _is_land(str(sacrificed_permanent.get("type_line") or "")):
        return IntoThePitCastProposal(False, "sacrifice_must_be_nonland", cid, sac_id, False, False)
    if cast_face_down_with_morph_or_disguise:
        has_face_down_cast = bool(top_card.get("has_disguise", False) or top_card.get("has_morph", False))
        if not has_face_down_cast:
            return IntoThePitCastProposal(False, "missing_morph_or_disguise", cid, sac_id, False, False)
    return IntoThePitCastProposal(
        legal=True,
        reason="ok",
        card_id=cid,
        sacrificed_permanent_id=sac_id,
        cast_face_down=cast_face_down_with_morph_or_disguise,
        may_peek_next_top_during_cast=False,
    )


# ---------------------------------------------------------------------------
# 7. Kefnet the Mindful
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KefnetActivatedResolution:
    drawn_card_id: str | None
    choice_made_after_draw: bool
    returned_land_id: str | None
    returned_to_owner: str | None


def resolve_kefnet_activated(
    *,
    drawn_card: Mapping[str, Any] | None,
    controller: str,
    chosen_land_to_return: Mapping[str, Any] | None = None,
) -> KefnetActivatedResolution:
    """Resolve Kefnet the Mindful's ``{3}{U}`` activated ability (ruling 2017-04-18).

    Draws a card first; controller decides whether and which land they control to
    return to its owner's hand only after seeing the drawn card.
    """
    drawn_id = _card_id(drawn_card) if drawn_card is not None else None
    if chosen_land_to_return is None:
        return KefnetActivatedResolution(
            drawn_card_id=drawn_id,
            choice_made_after_draw=True,
            returned_land_id=None,
            returned_to_owner=None,
        )
    if str(chosen_land_to_return.get("controller") or "") != controller:
        raise GameRuleError("Kefnet can only return a land you control")
    if not _is_land(str(chosen_land_to_return.get("type_line") or "")):
        raise GameRuleError("Kefnet can only return a land card")
    owner = str(chosen_land_to_return.get("owner") or controller)
    return KefnetActivatedResolution(
        drawn_card_id=drawn_id,
        choice_made_after_draw=True,
        returned_land_id=_card_id(chosen_land_to_return),
        returned_to_owner=owner,
    )


__all__ = [
    "CAPABILITY_DISORIENTING_CHOICE",
    "CAPABILITY_EXPERIMENTAL_LAB",
    "CAPABILITY_FEAR_OF_BURNING_ALIVE",
    "CAPABILITY_GLITCH_INTERPRETER",
    "CAPABILITY_INTO_THE_PIT",
    "CAPABILITY_KEFNET_ACTIVATED",
    "CAPABILITY_STAFF_ROOM",
    "CARD_TYPES",
    "DisorientingChoiceResolution",
    "ExperimentalLabResolution",
    "FAMILY_CARDS",
    "FAMILY_FACE_NAMES",
    "FAMILY_ID",
    "FearOfBurningAliveTrigger",
    "GlitchInterpreterResolution",
    "IntoThePitCastProposal",
    "KefnetActivatedResolution",
    "ManifestDreadResult",
    "SCHEMA_VERSION",
    "StaffRoomResolution",
    "has_delirium",
    "manifest_dread",
    "resolve_disorienting_choice",
    "resolve_experimental_lab_trigger",
    "resolve_fear_of_burning_alive_trigger",
    "resolve_glitch_interpreter_trigger",
    "resolve_kefnet_activated",
    "resolve_staff_room_trigger",
    "validate_into_the_pit_cast",
]
