"""Typed rules helpers for Stage A ``sa-25`` (6 newest Commander precon cards).

Residual cards wired:
- ``M'Baku, Jabari Chieftain``:
  1. End-step intervening-if trigger: if there is no monarch, target opponent becomes the monarch.
  2. Attack intervening-if trigger: whenever a creature attacks an opponent who is the monarch,
     that creature gets +1/+1 and gains trample until end of turn.
- ``Mister Fantastic``:
  Activated ability ``{R}{G}{W}{U}, {T}``: copy target triggered ability you control twice;
  you may choose new targets for the copies.
- ``Molecule Man``:
  Static ability: nonland cards in your hand have miracle ``{0}``.
- ``Moonstone, Harsh Mistress``:
  Discard trigger: may exile that card from your graveyard; if you do, play it until the end of
  your next turn.
- ``N'Yami-Class Mother Ship``:
  Combat damage to player trigger: look at top card of library; if it's a permanent card, may put
  it onto the battlefield; otherwise put it into your hand.

Already-``exact`` card (left untouched, no handler registered):
- ``Nakia, Wakandan Operative``
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "M'Baku, Jabari Chieftain",
    "Mister Fantastic",
    "Molecule Man",
    "Moonstone, Harsh Mistress",
    "N'Yami-Class Mother Ship",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Nakia, Wakandan Operative",)

MBAKU_END_STEP_CAPABILITY = (
    "trigger.end_step.if_no_monarch_target_opponent_becomes_monarch"
)
MBAKU_ATTACK_MONARCH_CAPABILITY = (
    "trigger.attack_opponent.if_monarch_pump_plus1_trample"
)
MISTER_FANTASTIC_CAPABILITY = "activated.copy_target_triggered_ability_twice"
MOLECULE_MAN_CAPABILITY = "static.hand_nonland_cards_have_miracle_zero"
MOONSTONE_CAPABILITY = (
    "trigger.discard.may_exile_from_graveyard_play_until_next_turn"
)
NYAMI_MOTHER_SHIP_CAPABILITY = (
    "trigger.combat_damage_player.look_top_permanent_to_bf_or_hand"
)

_PERMANENT_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


def _normalize_types(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_types(card: Mapping[str, Any]) -> frozenset[str]:
    card_types = card.get("card_types")
    if isinstance(card_types, (list, tuple, set, frozenset)):
        return _normalize_types(card_types)
    type_line = str(card.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_types(left.split())


def is_permanent_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has at least one permanent card type (CR 110.4a)."""
    return bool(_card_types(card) & _PERMANENT_TYPES)


# ---------------------------------------------------------------------------
# M'Baku, Jabari Chieftain
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MBakuEndStepResult:
    triggered: bool
    new_monarch: str | None
    reason: str


def resolve_mbaku_end_step_trigger(
    *,
    current_monarch: str | None,
    controller: str,
    target_opponent: str | None,
    legal_opponents: Sequence[str],
) -> MBakuEndStepResult:
    """Resolve M'Baku's end-step intervening-if monarch trigger (CR 603.4, 726.1-726.4).

    Triggers and resolves only if there is currently no monarch. The target must be
    a legal opponent (not ``controller``).
    """
    if current_monarch is not None:
        return MBakuEndStepResult(
            triggered=False,
            new_monarch=current_monarch,
            reason="monarch_already_exists",
        )
    if target_opponent is None:
        return MBakuEndStepResult(
            triggered=False,
            new_monarch=None,
            reason="no_target_opponent",
        )
    if target_opponent == controller or target_opponent not in legal_opponents:
        raise ValueError(
            f"Target {target_opponent!r} is not a legal opponent of {controller!r}"
        )
    return MBakuEndStepResult(
        triggered=True,
        new_monarch=target_opponent,
        reason="opponent_became_monarch",
    )


@dataclass(frozen=True, slots=True)
class MBakuAttackPumpResult:
    triggered: bool
    attacking_creature_id: str | None
    power_delta: int
    toughness_delta: int
    granted_keywords: tuple[str, ...]
    duration: str


def resolve_mbaku_attack_trigger(
    *,
    controller: str,
    defending_player: str,
    current_monarch: str | None,
    attacking_creature_id: str,
) -> MBakuAttackPumpResult:
    """Resolve M'Baku's attack-the-monarch intervening-if trigger (CR 508.1, 603.4, 726.1).

    Applies when *any* creature (including another opponent's creature) attacks one
    of M'Baku's controller's opponents who is currently the monarch.
    """
    if (
        not attacking_creature_id
        or defending_player == controller
        or current_monarch is None
        or defending_player != current_monarch
    ):
        return MBakuAttackPumpResult(
            triggered=False,
            attacking_creature_id=None,
            power_delta=0,
            toughness_delta=0,
            granted_keywords=(),
            duration="none",
        )
    return MBakuAttackPumpResult(
        triggered=True,
        attacking_creature_id=attacking_creature_id,
        power_delta=1,
        toughness_delta=1,
        granted_keywords=("trample",),
        duration="until_end_of_turn",
    )


# ---------------------------------------------------------------------------
# Mister Fantastic
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CopiedTriggeredAbility:
    source_ability_id: str
    controller: str
    targets: tuple[str, ...]
    copy_index: int


@dataclass(frozen=True, slots=True)
class MisterFantasticCopyResult:
    copied_count: int
    copies: tuple[CopiedTriggeredAbility, ...]


def resolve_mister_fantastic_copy_ability(
    *,
    controller: str,
    target_ability: Mapping[str, Any],
    new_targets_list: Sequence[Sequence[str] | None] = (None, None),
) -> MisterFantasticCopyResult:
    """Resolve Mister Fantastic's ``{R}{G}{W}{U}, {T}`` ability (CR 707.10, 707.10c, 707.10d).

    Copies target triggered ability controlled by ``controller`` exactly twice.
    Each copy may independently choose new targets; passing ``None`` retains the
    original ability's targets.
    """
    ability_kind = str(target_ability.get("kind") or "").casefold()
    if ability_kind != "triggered_ability":
        raise ValueError(
            f"Mister Fantastic can only copy a triggered ability, got {ability_kind!r}"
        )
    ability_controller = str(target_ability.get("controller") or "")
    if ability_controller != controller:
        raise ValueError(
            f"Target triggered ability is controlled by {ability_controller!r}, not {controller!r}"
        )
    if len(new_targets_list) != 2:
        raise ValueError("new_targets_list must contain exactly 2 entries (one per copy)")

    ability_id = str(target_ability.get("ability_id") or "")
    original_targets = tuple(str(t) for t in (target_ability.get("targets") or ()))
    copies: list[CopiedTriggeredAbility] = []
    for idx, chosen in enumerate(new_targets_list, start=1):
        targets = (
            original_targets
            if chosen is None
            else tuple(str(t) for t in chosen)
        )
        copies.append(
            CopiedTriggeredAbility(
                source_ability_id=ability_id,
                controller=controller,
                targets=targets,
                copy_index=idx,
            )
        )
    return MisterFantasticCopyResult(copied_count=2, copies=tuple(copies))


# ---------------------------------------------------------------------------
# Molecule Man
# ---------------------------------------------------------------------------


def molecule_man_grants_miracle(
    card: Mapping[str, Any],
    *,
    controller: str,
    owner: str,
    zone: str,
) -> bool:
    """Return True if Molecule Man grants miracle {0} to ``card`` (CR 613.1f, 702.94a)."""
    if owner != controller or zone.casefold() != "hand":
        return False
    return "land" not in _card_types(card)


def molecule_man_miracle_cost(
    card: Mapping[str, Any],
    *,
    controller: str,
    owner: str,
    zone: str,
    cards_drawn_this_turn: int,
) -> str | None:
    """Return ``"{0}"`` if ``card`` can be cast for its granted miracle cost (CR 702.94a-b)."""
    if not molecule_man_grants_miracle(card, controller=controller, owner=owner, zone=zone):
        return None
    if cards_drawn_this_turn != 1:
        return None
    return "{0}"


# ---------------------------------------------------------------------------
# Moonstone, Harsh Mistress
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MoonstoneDiscardResult:
    exiled_card_id: str | None
    play_permission_granted: bool
    permission_owner: str | None
    remaining_controller_end_steps: int


def resolve_moonstone_discard_trigger(
    *,
    controller: str,
    discarded_card_id: str,
    graveyard_ids: Sequence[str],
    choose_exile: bool,
    active_player: str,
) -> MoonstoneDiscardResult:
    """Resolve Moonstone's discard trigger (CR 406.1, 608.2c, 701.9a).

    May exile the discarded card only if it is still in the controller's graveyard.
    If exiled, grants permission to *play* it (lands and spells) until the end of
    ``controller``'s next turn (2 of ``controller``'s end steps if triggered on
    ``controller``'s own turn, or 1 if triggered on an opponent's turn).
    """
    if not choose_exile or discarded_card_id not in graveyard_ids:
        return MoonstoneDiscardResult(
            exiled_card_id=None,
            play_permission_granted=False,
            permission_owner=None,
            remaining_controller_end_steps=0,
        )
    remaining = 2 if active_player == controller else 1
    return MoonstoneDiscardResult(
        exiled_card_id=discarded_card_id,
        play_permission_granted=True,
        permission_owner=controller,
        remaining_controller_end_steps=remaining,
    )


# ---------------------------------------------------------------------------
# N'Yami-Class Mother Ship
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NYamiCombatDamageResult:
    looked_card_id: str | None
    destination: str
    remaining_library_ids: tuple[str, ...]


def resolve_nyami_combat_damage_trigger(
    *,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    put_onto_battlefield: bool,
) -> NYamiCombatDamageResult:
    """Resolve N'Yami-Class Mother Ship's combat damage trigger (CR 110.4a, 401.3, 608.2c).

    Looks at the top card of the library. If it's a permanent card and the
    controller chooses to put it onto the battlefield, it enters the battlefield.
    Otherwise (nonpermanent card or declined), it goes to the controller's hand.
    """
    if not library_top_to_bottom:
        return NYamiCombatDamageResult(
            looked_card_id=None,
            destination="none",
            remaining_library_ids=(),
        )
    top = library_top_to_bottom[0]
    card_id = str(top.get("object_id") or "")
    rest = tuple(str(c.get("object_id") or "") for c in library_top_to_bottom[1:])
    if is_permanent_card(top) and put_onto_battlefield:
        destination = "battlefield"
    else:
        destination = "hand"
    return NYamiCombatDamageResult(
        looked_card_id=card_id,
        destination=destination,
        remaining_library_ids=rest,
    )
