"""Dedicated CR-accurate rules helpers for the ``sa-29`` Commander precon family.

Covers the 5 residual cards from ``sa-29`` (``Villainous Hideout`` is already
``exact`` in ``compile_oracle_card`` and is intentionally left untouched):

1. ``The Spear of Bashenga`` (``e7a0b370-913d-4e96-8fb4-5df168405073``)
2. ``Tri-Sentinel, Act of Vengeance`` (``d9cc9fc9-522e-4598-9a09-c95824d77acd``)
3. ``Typhoid Mary, Fractured`` (``867b3923-692c-4444-a071-518a290e43d8``)
4. ``Ultimate Nullification`` (``2fe0ebf5-52ed-4e92-9b93-81e9ae564439``)
5. ``Vision, Synthezoid Avenger`` (``2f4360f6-9ac7-499f-b0a5-769550ea15ba``)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import random
from typing import Any

from ..errors import GameRuleError

CAPABILITY_SPEAR_OF_BASHENGA = "trigger.equipment.monarch_etb_and_attack_destroy"
CAPABILITY_TRI_SENTINEL = "trigger.etb.each_opponent_up_to_one_creature_damage"
CAPABILITY_TYPHOID_MARY = "trigger.attack.modal_random_or_choose_if_discarded"
CAPABILITY_ULTIMATE_NULLIFICATION = "spell.additional_cost.legendary_sacrifice_exile_creatures_graveyards_bottom"
CAPABILITY_VISION_SYNTHEZOID_AVENGER = "trigger.spell_cast.off_turn_modal_counter_or_phase_out"

FAMILY_CARDS: tuple[str, ...] = (
    "The Spear of Bashenga",
    "Tri-Sentinel, Act of Vengeance",
    "Typhoid Mary, Fractured",
    "Ultimate Nullification",
    "Vision, Synthezoid Avenger",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Villainous Hideout",)

TYPHOID_MARY_MODES: tuple[str, ...] = ("mary", "typhoid_mary", "bloody_mary")
VISION_MODES: tuple[str, ...] = ("plus_one_counter", "phase_out")


def _type_tokens(type_line: str) -> frozenset[str]:
    return frozenset(
        tok.strip().casefold()
        for tok in type_line.replace("—", " ").replace("-", " ").split()
        if tok.strip()
    )


def _is_creature(permanent: Mapping[str, Any]) -> bool:
    return "creature" in _type_tokens(str(permanent.get("type_line", "")))


def _is_land(permanent: Mapping[str, Any]) -> bool:
    return "land" in _type_tokens(str(permanent.get("type_line", "")))


def _is_legendary(permanent: Mapping[str, Any]) -> bool:
    return "legendary" in _type_tokens(str(permanent.get("type_line", "")))


# ---------------------------------------------------------------------------
# The Spear of Bashenga (CR 301.5, 508.1, 603.2, 603.4, 701.7, 724.1-724.4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SpearEtbResult:
    triggered: bool
    new_monarch: str | None


def spear_of_bashenga_etb(
    *,
    controller_seat: str,
    current_monarch: str | None,
) -> SpearEtbResult:
    """Intervening-if ETB: become the monarch only if there is no monarch."""
    if not controller_seat:
        raise GameRuleError("The Spear of Bashenga ETB requires a non-empty controller_seat")
    if current_monarch is not None:
        return SpearEtbResult(triggered=False, new_monarch=current_monarch)
    return SpearEtbResult(triggered=True, new_monarch=controller_seat)


@dataclass(frozen=True, slots=True)
class SpearAttackResult:
    triggered: bool
    destroyed_id: str | None
    indestructible_survived: bool


def validate_spear_attack_target(
    target: Mapping[str, Any],
    *,
    monarch_seat: str,
) -> None:
    """Validate target for 'target tapped nonland permanent that player controls'."""
    if target.get("controller") != monarch_seat:
        raise GameRuleError("The Spear of Bashenga target must be controlled by the monarch")
    if not target.get("tapped", False):
        raise GameRuleError("The Spear of Bashenga target must be tapped")
    if _is_land(target):
        raise GameRuleError("The Spear of Bashenga target must be a nonland permanent")
    if target.get("zone", "battlefield") != "battlefield":
        raise GameRuleError("The Spear of Bashenga target must be a permanent on the battlefield")


def resolve_spear_of_bashenga_attack(
    *,
    is_equipped: bool,
    defending_player: str,
    current_monarch: str | None,
    target: Mapping[str, Any] | None = None,
) -> SpearAttackResult:
    """Resolve 'Whenever equipped creature attacks the monarch, destroy target tapped nonland permanent that player controls.'"""
    if not is_equipped or current_monarch is None or defending_player != current_monarch:
        return SpearAttackResult(triggered=False, destroyed_id=None, indestructible_survived=False)
    if target is None:
        raise GameRuleError("The Spear of Bashenga attack trigger requires a target permanent")
    validate_spear_attack_target(target, monarch_seat=current_monarch)
    keywords = {str(k).casefold() for k in target.get("keywords", ())}
    if "indestructible" in keywords or target.get("indestructible", False):
        return SpearAttackResult(
            triggered=True,
            destroyed_id=None,
            indestructible_survived=True,
        )
    return SpearAttackResult(
        triggered=True,
        destroyed_id=str(target["id"]),
        indestructible_survived=False,
    )


# ---------------------------------------------------------------------------
# Tri-Sentinel, Act of Vengeance (CR 115.1a, 120.3, 603.2, 603.3, 608.2b)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TriSentinelEtbResult:
    damage_events: tuple[tuple[str, str, int], ...]
    skipped_illegal_targets: tuple[str, ...]


def validate_tri_sentinel_targets(
    targets_by_opponent: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    opponents: Sequence[str],
) -> None:
    """Validate up-to-one target creature controlled by each opponent."""
    opponent_set = set(opponents)
    for opp_seat, chosen in targets_by_opponent.items():
        if opp_seat not in opponent_set:
            raise GameRuleError(f"Tri-Sentinel target seat {opp_seat!r} is not an opponent")
        if len(chosen) > 1:
            raise GameRuleError(
                f"Tri-Sentinel allows at most one target creature for opponent {opp_seat!r}"
            )
        for perm in chosen:
            if perm.get("controller") != opp_seat:
                raise GameRuleError(
                    f"Tri-Sentinel target for opponent {opp_seat!r} must be controlled by that player"
                )
            if not _is_creature(perm):
                raise GameRuleError("Tri-Sentinel can only target creatures")


def resolve_tri_sentinel_etb(
    *,
    source_id: str,
    opponents: Sequence[str],
    targets_by_opponent: Mapping[str, Sequence[Mapping[str, Any]]],
    legal_ids_on_resolution: Iterable[str] | None = None,
) -> TriSentinelEtbResult:
    """Deal 3 damage to up to one target creature each opponent controls (CR 608.2b partial resolution)."""
    validate_tri_sentinel_targets(targets_by_opponent, opponents=opponents)
    legal_set = None if legal_ids_on_resolution is None else set(legal_ids_on_resolution)
    damage_events: list[tuple[str, str, int]] = []
    skipped: list[str] = []
    for opp_seat in opponents:
        for perm in targets_by_opponent.get(opp_seat, ()):
            tid = str(perm["id"])
            if legal_set is not None and tid not in legal_set:
                skipped.append(tid)
                continue
            damage_events.append((source_id, tid, 3))
    return TriSentinelEtbResult(
        damage_events=tuple(damage_events),
        skipped_illegal_targets=tuple(skipped),
    )


# ---------------------------------------------------------------------------
# Typhoid Mary, Fractured (CR 119.3, 121.1, 508.1, 603.2, 603.3, 700.2, 700.2a)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TyphoidMaryAttackResult:
    mode: str
    chosen_at_random: bool
    treasures_created: int
    cards_drawn: int
    opponent_life_loss: dict[str, int]
    controller_life_gain: int


def resolve_typhoid_mary_attack(
    *,
    discarded_card_this_turn: bool,
    opponent_seats: Sequence[str],
    chosen_mode: str | None = None,
    rng_seed: int | None = None,
) -> TyphoidMaryAttackResult:
    """Resolve Typhoid Mary's modal attack trigger (random unless controller discarded a card this turn)."""
    if discarded_card_this_turn:
        if chosen_mode is None or chosen_mode not in TYPHOID_MARY_MODES:
            raise GameRuleError(
                f"Typhoid Mary requires a valid chosen_mode in {TYPHOID_MARY_MODES!r} after discarding"
            )
        selected = chosen_mode
        was_random = False
    else:
        if chosen_mode is not None:
            raise GameRuleError(
                "Cannot manually choose Typhoid Mary mode without discarding a card this turn"
            )
        rng = random.Random(rng_seed)
        selected = rng.choice(TYPHOID_MARY_MODES)
        was_random = True

    if selected == "mary":
        return TyphoidMaryAttackResult(
            mode=selected,
            chosen_at_random=was_random,
            treasures_created=1,
            cards_drawn=0,
            opponent_life_loss={},
            controller_life_gain=0,
        )
    if selected == "typhoid_mary":
        return TyphoidMaryAttackResult(
            mode=selected,
            chosen_at_random=was_random,
            treasures_created=0,
            cards_drawn=1,
            opponent_life_loss={},
            controller_life_gain=0,
        )
    return TyphoidMaryAttackResult(
        mode=selected,
        chosen_at_random=was_random,
        treasures_created=0,
        cards_drawn=0,
        opponent_life_loss={seat: 2 for seat in opponent_seats},
        controller_life_gain=2,
    )


# ---------------------------------------------------------------------------
# Ultimate Nullification (CR 118.8, 601.2b, 601.2h, 608.2, 608.2c, 608.2n)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UltimateNullificationResult:
    sacrificed_id: str
    exiled_creature_ids: tuple[str, ...]
    exiled_graveyard_card_ids: tuple[str, ...]
    owner_library_bottom_id: str
    destination_owner: str


def validate_ultimate_nullification_additional_cost(
    sacrificed: Mapping[str, Any],
    *,
    caster_seat: str,
) -> None:
    """Validate 'As an additional cost to cast this spell, sacrifice a legendary creature.'"""
    if sacrificed.get("controller") != caster_seat:
        raise GameRuleError("Ultimate Nullification additional cost requires sacrificing a permanent you control")
    if sacrificed.get("zone", "battlefield") != "battlefield":
        raise GameRuleError("Ultimate Nullification additional cost permanent must be on the battlefield")
    if not (_is_legendary(sacrificed) and _is_creature(sacrificed)):
        raise GameRuleError("Ultimate Nullification additional cost requires sacrificing a legendary creature")


def resolve_ultimate_nullification(
    *,
    spell_id: str,
    spell_owner: str,
    caster_seat: str,
    sacrificed: Mapping[str, Any],
    battlefield_permanents: Sequence[Mapping[str, Any]],
    graveyards_by_seat: Mapping[str, Sequence[Mapping[str, Any]]],
    seat_order: Sequence[str] | None = None,
) -> UltimateNullificationResult:
    """Exile all creatures and graveyards, then put Ultimate Nullification on the bottom of its owner's library."""
    validate_ultimate_nullification_additional_cost(sacrificed, caster_seat=caster_seat)
    sac_id = str(sacrificed["id"])
    exiled_creatures = tuple(
        str(perm["id"])
        for perm in battlefield_permanents
        if str(perm["id"]) != sac_id and _is_creature(perm)
    )
    seats = tuple(seat_order) if seat_order is not None else tuple(sorted(graveyards_by_seat))
    exiled_gy: list[str] = []
    for seat in seats:
        for card in graveyards_by_seat.get(seat, ()):
            exiled_gy.append(str(card["id"]))
    return UltimateNullificationResult(
        sacrificed_id=sac_id,
        exiled_creature_ids=exiled_creatures,
        exiled_graveyard_card_ids=tuple(exiled_gy),
        owner_library_bottom_id=spell_id,
        destination_owner=spell_owner,
    )


# ---------------------------------------------------------------------------
# Vision, Synthezoid Avenger (CR 122.1a, 603.2, 603.4, 700.2, 702.26a-b)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VisionTriggerResult:
    triggered: bool
    mode: str | None
    plus_one_counters_added: int
    phased_out_ids: tuple[str, ...]
    phases_in_on_turn_of: str | None


def resolve_vision_spell_cast_trigger(
    *,
    vision_id: str,
    vision_controller: str,
    caster_seat: str,
    active_turn_seat: str,
    chosen_mode: str | None = None,
    attached_ids: Sequence[str] = (),
) -> VisionTriggerResult:
    """Resolve 'Whenever a player casts a spell, if it isn't that player's turn, choose one —'."""
    if caster_seat == active_turn_seat:
        return VisionTriggerResult(
            triggered=False,
            mode=None,
            plus_one_counters_added=0,
            phased_out_ids=(),
            phases_in_on_turn_of=None,
        )
    if chosen_mode not in VISION_MODES:
        raise GameRuleError(
            f"Vision, Synthezoid Avenger requires chosen_mode in {VISION_MODES!r}"
        )
    if chosen_mode == "plus_one_counter":
        return VisionTriggerResult(
            triggered=True,
            mode=chosen_mode,
            plus_one_counters_added=1,
            phased_out_ids=(),
            phases_in_on_turn_of=None,
        )
    # CR 702.26a-b: Vision phases out along with everything attached to him until controller's next turn.
    return VisionTriggerResult(
        triggered=True,
        mode=chosen_mode,
        plus_one_counters_added=0,
        phased_out_ids=(vision_id, *tuple(str(aid) for aid in attached_ids)),
        phases_in_on_turn_of=vision_controller,
    )


__all__ = [
    "ALREADY_EXACT_CARDS",
    "CAPABILITY_SPEAR_OF_BASHENGA",
    "CAPABILITY_TRI_SENTINEL",
    "CAPABILITY_TYPHOID_MARY",
    "CAPABILITY_ULTIMATE_NULLIFICATION",
    "CAPABILITY_VISION_SYNTHEZOID_AVENGER",
    "FAMILY_CARDS",
    "SpearAttackResult",
    "SpearEtbResult",
    "TYPHOID_MARY_MODES",
    "TriSentinelEtbResult",
    "TyphoidMaryAttackResult",
    "UltimateNullificationResult",
    "VISION_MODES",
    "VisionTriggerResult",
    "resolve_spear_of_bashenga_attack",
    "resolve_tri_sentinel_etb",
    "resolve_typhoid_mary_attack",
    "resolve_ultimate_nullification",
    "resolve_vision_spell_cast_trigger",
    "spear_of_bashenga_etb",
    "validate_spear_attack_target",
    "validate_tri_sentinel_targets",
    "validate_ultimate_nullification_additional_cost",
]
