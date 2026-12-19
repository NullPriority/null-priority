"""Typed rules helpers for Stage A ``sa-14`` (6 newest Commander precon cards).

Cards covered:
- ``Fatehold Charm`` (modal instant: draw + Empower Jace 2 / bounce spell or creature / +1/+2 anthem)
- ``Ginger, Queen of Sweets`` (monarch upkeep trigger creating a Gingerbrute token)
- ``Jace, Multiverse Architect`` (combat tax protecting Jaces / +1 draw 2 bottom 1 / -3 polymorph)
- ``Jhoira, Weatherlight Corsair`` (ETB/attack: target opponent reveals until historic permanent, steal + lose life = MV)
- ``Mass Polymorph`` (exile all creatures you control, reveal that many creature cards, put onto battlefield simultaneously, shuffle rest)
- ``Nissa, Leyline Tamer`` (Landfall: draw; if first resolution this turn, reveal until creature card to battlefield, rest bottom random)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import random
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Fatehold Charm",
    "Ginger, Queen of Sweets",
    "Jace, Multiverse Architect",
    "Jhoira, Weatherlight Corsair",
    "Mass Polymorph",
    "Nissa, Leyline Tamer",
)

FATEHOLD_CHARM_CAPABILITY = "spell.modal.fatehold_charm_draw_empower_bounce_pump"
GINGER_QUEEN_CAPABILITY = "trigger.upkeep.monarch_create_gingerbrute_token"
JACE_ARCHITECT_CAPABILITY = "planeswalker.jace_multiverse_architect_tax_draw_polymorph"
JHOIRA_CORSAIR_CAPABILITY = (
    "trigger.etb_or_attack.opponent_reveal_historic_steal_life_loss"
)
MASS_POLYMORPH_CAPABILITY = (
    "spell.polymorph.exile_all_creatures_reveal_same_count_shuffle"
)
NISSA_LEYLINE_CAPABILITY = (
    "trigger.landfall.draw_first_time_reveal_creature_to_battlefield"
)

_PERMANENT_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)

JACE_TOKEN_SPEC: dict[str, Any] = {
    "name": "Jace",
    "type_line": "Token Planeswalker — Jace",
    "colors": ("U",),
    "is_token": True,
    "starting_loyalty": 0,
    "abilities": (
        "[−1]: Surveil 1.",
        "[−3]: Draw a card.",
    ),
}

GINGERBRUTE_TOKEN_SPEC: dict[str, Any] = {
    "name": "Gingerbrute",
    "mana_cost": "{1}",
    "mana_value": 1,
    "power": 1,
    "toughness": 1,
    "type_line": "Token Artifact Creature — Food Golem",
    "colors": (),
    "is_token": True,
    "keywords": ("haste",),
    "abilities": (
        "{1}: This token can't be blocked this turn except by creatures with haste.",
        "{2}, {T}, Sacrifice this token: You gain 3 life.",
    ),
}


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _card_supertypes_and_types(card: Mapping[str, Any]) -> frozenset[str]:
    raw = card.get("card_types")
    if isinstance(raw, (list, tuple, set, frozenset)):
        types = set(_normalize_tokens(raw))
    else:
        type_line = str(card.get("type_line") or "")
        left = type_line.split("—", 1)[0].split("-", 1)[0]
        types = set(_normalize_tokens(left.split()))
    supers = card.get("supertypes")
    if isinstance(supers, (list, tuple, set, frozenset)):
        types.update(_normalize_tokens(supers))
    return frozenset(types)


def _card_subtypes(card: Mapping[str, Any]) -> frozenset[str]:
    raw = card.get("subtypes")
    if isinstance(raw, (list, tuple, set, frozenset)):
        return _normalize_tokens(raw)
    type_line = str(card.get("type_line") or "")
    for sep in ("—", "-"):
        if sep in type_line:
            return _normalize_tokens(type_line.split(sep, 1)[1].split())
    return frozenset()


def _is_creature_card(card: Mapping[str, Any]) -> bool:
    return "creature" in _card_supertypes_and_types(card)


def _is_creature_or_planeswalker_card(card: Mapping[str, Any]) -> bool:
    types = _card_supertypes_and_types(card)
    return bool(types & {"creature", "planeswalker"})


def is_jace_planeswalker_token(permanent: Mapping[str, Any]) -> bool:
    """Return True if ``permanent`` is a Jace planeswalker token (CR empower Jace)."""
    if not permanent.get("is_token"):
        return False
    types = _card_supertypes_and_types(permanent)
    subtypes = _card_subtypes(permanent)
    return "planeswalker" in types and "jace" in subtypes


def is_historic_permanent_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is a historic permanent card (artifact, legendary, or Saga)."""
    types = _card_supertypes_and_types(card)
    if not (types & _PERMANENT_TYPES):
        return False
    subtypes = _card_subtypes(card)
    return "artifact" in types or "legendary" in types or "saga" in subtypes


def _random_order(
    cards: Sequence[Mapping[str, Any]],
    *,
    rng: random.Random | None,
) -> tuple[str, ...]:
    ids = [str(c["object_id"]) for c in cards]
    if rng is not None and len(ids) > 1:
        rng.shuffle(ids)
    return tuple(ids)


# ---------------------------------------------------------------------------
# Fatehold Charm & Empower Jace
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EmpowerJaceResult:
    created_token: bool
    target_token_id: str | None
    loyalty_added: int
    token_spec: dict[str, Any] | None


def resolve_empower_jace(
    battlefield: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    amount: int,
    chosen_token_id: str | None = None,
    new_token_id: str = "jace-token-new",
) -> EmpowerJaceResult:
    """Resolve ``Empower Jace N``.

    - If you control one or more Jace planeswalker tokens, you cannot create a
      new one; you must choose an existing Jace planeswalker token (even one
      created by a copy effect) and put N loyalty counters on it.
    - Nontoken Jace planeswalkers are never eligible.
    - If you control no Jace planeswalker token, create a blue Jace
      planeswalker token with 0 loyalty, ``[−1]: Surveil 1``, and
      ``[−3]: Draw a card``, then put N loyalty counters on it.
    """
    if amount < 0:
        raise ValueError("Empower Jace amount must be non-negative")
    eligible = [
        p
        for p in battlefield
        if p.get("controller") == controller and is_jace_planeswalker_token(p)
    ]
    if eligible:
        eligible_ids = {str(p["object_id"]) for p in eligible}
        if chosen_token_id is not None:
            if chosen_token_id not in eligible_ids:
                raise ValueError(
                    f"Chosen permanent {chosen_token_id!r} is not a Jace planeswalker token you control"
                )
            selected = chosen_token_id
        else:
            selected = str(eligible[0]["object_id"])
        return EmpowerJaceResult(
            created_token=False,
            target_token_id=selected,
            loyalty_added=amount,
            token_spec=None,
        )
    spec = dict(JACE_TOKEN_SPEC)
    spec["object_id"] = new_token_id
    spec["controller"] = controller
    spec["loyalty"] = amount
    return EmpowerJaceResult(
        created_token=True,
        target_token_id=new_token_id,
        loyalty_added=amount,
        token_spec=spec,
    )


@dataclass(frozen=True, slots=True)
class FateholdCharmResult:
    mode: int
    fizzled: bool
    cards_drawn: int = 0
    empower: EmpowerJaceResult | None = None
    bounced_object_id: str | None = None
    pump_power: int = 0
    pump_toughness: int = 0
    pumped_ids: tuple[str, ...] = ()


def resolve_fatehold_charm(
    *,
    mode: int,
    controller: str,
    battlefield: Sequence[Mapping[str, Any]] = (),
    target_object_id: str | None = None,
    target_is_legal: bool = True,
    chosen_jace_token_id: str | None = None,
) -> FateholdCharmResult:
    """Resolve ``Fatehold Charm`` for ``mode`` in ``{1, 2, 3}``."""
    if mode == 1:
        empower = resolve_empower_jace(
            battlefield,
            controller=controller,
            amount=2,
            chosen_token_id=chosen_jace_token_id,
        )
        return FateholdCharmResult(
            mode=1,
            fizzled=False,
            cards_drawn=1,
            empower=empower,
        )
    if mode == 2:
        if not target_object_id or not target_is_legal:
            return FateholdCharmResult(mode=2, fizzled=True)
        return FateholdCharmResult(
            mode=2,
            fizzled=False,
            bounced_object_id=target_object_id,
        )
    if mode == 3:
        pumped = tuple(
            str(p["object_id"])
            for p in battlefield
            if p.get("controller") == controller and _is_creature_card(p)
        )
        return FateholdCharmResult(
            mode=3,
            fizzled=False,
            pump_power=1,
            pump_toughness=2,
            pumped_ids=pumped,
        )
    raise ValueError(f"Fatehold Charm mode must be 1, 2, or 3; got {mode!r}")


# ---------------------------------------------------------------------------
# Ginger, Queen of Sweets
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GingerUpkeepResult:
    triggered: bool
    resolved: bool
    created_token: dict[str, Any] | None


def resolve_ginger_upkeep_trigger(
    *,
    controller: str,
    monarch_at_trigger: str | None,
    monarch_at_resolution: str | None,
    token_id: str = "gingerbrute-token-1",
) -> GingerUpkeepResult:
    """Resolve Ginger, Queen of Sweets' intervening-if upkeep trigger.

    Triggers at the beginning of each upkeep only if ``controller`` is the
    monarch, and creates a Gingerbrute token on resolution only if
    ``controller`` is still the monarch.
    """
    if monarch_at_trigger != controller:
        return GingerUpkeepResult(triggered=False, resolved=False, created_token=None)
    if monarch_at_resolution != controller:
        return GingerUpkeepResult(triggered=True, resolved=False, created_token=None)
    spec = dict(GINGERBRUTE_TOKEN_SPEC)
    spec["object_id"] = token_id
    spec["controller"] = controller
    return GingerUpkeepResult(triggered=True, resolved=True, created_token=spec)


# ---------------------------------------------------------------------------
# Jace, Multiverse Architect
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class JaceCombatTaxResult:
    opponent: str
    paid_two: bool
    cant_attack_jaces: bool


def resolve_jace_combat_tax(
    *,
    opponent: str,
    controller: str,
    pays_two: bool,
) -> JaceCombatTaxResult:
    """Resolve Jace's beginning-of-combat trigger on each opponent's turn."""
    if opponent == controller:
        raise ValueError("Jace combat trigger only fires on an opponent's turn")
    return JaceCombatTaxResult(
        opponent=opponent,
        paid_two=bool(pays_two),
        cant_attack_jaces=not bool(pays_two),
    )


@dataclass(frozen=True, slots=True)
class JacePlusOneResult:
    drawn_ids: tuple[str, ...]
    bottomed_id: str | None
    remaining_library_ids: tuple[str, ...]


def resolve_jace_plus_one(
    library_top_first: Sequence[Mapping[str, Any]],
    hand: Sequence[Mapping[str, Any]],
    *,
    bottom_card_id: str | None = None,
) -> JacePlusOneResult:
    """Resolve Jace's ``+1``: draw two cards, then put a card from hand on bottom."""
    drawn_cards = list(library_top_first[:2])
    remaining = list(library_top_first[2:])
    drawn_ids = tuple(str(c["object_id"]) for c in drawn_cards)
    available_hand = list(hand) + drawn_cards
    if not available_hand:
        return JacePlusOneResult(
            drawn_ids=drawn_ids,
            bottomed_id=None,
            remaining_library_ids=tuple(str(c["object_id"]) for c in remaining),
        )
    if bottom_card_id is not None:
        chosen = next(
            (c for c in available_hand if str(c["object_id"]) == bottom_card_id),
            None,
        )
        if chosen is None:
            raise ValueError(
                f"Card {bottom_card_id!r} is not in hand after drawing"
            )
    else:
        chosen = available_hand[-1]
    remaining.append(chosen)
    return JacePlusOneResult(
        drawn_ids=drawn_ids,
        bottomed_id=str(chosen["object_id"]),
        remaining_library_ids=tuple(str(c["object_id"]) for c in remaining),
    )


@dataclass(frozen=True, slots=True)
class JaceMinusThreeResult:
    exiled_id: str
    entered_id: str | None
    revealed_ids: tuple[str, ...]
    bottomed_ids: tuple[str, ...]


def resolve_jace_minus_three(
    battlefield: Sequence[Mapping[str, Any]],
    library_top_first: Sequence[Mapping[str, Any]],
    *,
    source_id: str,
    controller: str,
    target_id: str,
    rng: random.Random | None = None,
) -> JaceMinusThreeResult:
    """Resolve Jace's ``−3`` loyalty ability."""
    target = next((p for p in battlefield if str(p.get("object_id")) == target_id), None)
    if target is None:
        raise ValueError(f"Target {target_id!r} is not on the battlefield")
    if target_id == source_id:
        raise ValueError("Jace −3 must target another permanent you control")
    if target.get("controller") != controller or not _is_creature_or_planeswalker_card(target):
        raise ValueError(
            "Jace −3 target must be another creature or planeswalker you control"
        )
    revealed: list[Mapping[str, Any]] = []
    hit: Mapping[str, Any] | None = None
    for card in library_top_first:
        revealed.append(card)
        if _is_creature_or_planeswalker_card(card):
            hit = card
            break
    rest = [c for c in revealed if c is not hit]
    return JaceMinusThreeResult(
        exiled_id=target_id,
        entered_id=str(hit["object_id"]) if hit is not None else None,
        revealed_ids=tuple(str(c["object_id"]) for c in revealed),
        bottomed_ids=_random_order(rest, rng=rng),
    )


# ---------------------------------------------------------------------------
# Jhoira, Weatherlight Corsair
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class JhoiraTriggerResult:
    target_opponent: str
    entered_id: str | None
    life_lost: int
    revealed_ids: tuple[str, ...]
    bottomed_ids: tuple[str, ...]


def resolve_jhoira_trigger(
    opponent_library_top_first: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    target_opponent: str,
    rng: random.Random | None = None,
) -> JhoiraTriggerResult:
    """Resolve Jhoira, Weatherlight Corsair's enters-or-attacks trigger."""
    if target_opponent == controller:
        raise ValueError("Jhoira must target an opponent")
    revealed: list[Mapping[str, Any]] = []
    hit: Mapping[str, Any] | None = None
    for card in opponent_library_top_first:
        revealed.append(card)
        if is_historic_permanent_card(card):
            hit = card
            break
    rest = [c for c in revealed if c is not hit]
    life_lost = int(hit.get("mana_value", 0) or 0) if hit is not None else 0
    return JhoiraTriggerResult(
        target_opponent=target_opponent,
        entered_id=str(hit["object_id"]) if hit is not None else None,
        life_lost=life_lost,
        revealed_ids=tuple(str(c["object_id"]) for c in revealed),
        bottomed_ids=_random_order(rest, rng=rng),
    )


# ---------------------------------------------------------------------------
# Mass Polymorph
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MassPolymorphResult:
    exiled_ids: tuple[str, ...]
    entered_simultaneously_ids: tuple[str, ...]
    revealed_ids: tuple[str, ...]
    shuffled_back_ids: tuple[str, ...]
    deferred_etb_triggers: bool


def resolve_mass_polymorph(
    battlefield: Sequence[Mapping[str, Any]],
    library_top_first: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    rng: random.Random | None = None,
) -> MassPolymorphResult:
    """Resolve ``Mass Polymorph``.

    Exiles all creatures ``controller`` controls (they remain exiled for the
    rest of the game), reveals cards until that many creature cards are
    revealed (or the library is empty), puts all revealed creature cards onto
    the battlefield simultaneously, and shuffles the rest into the library.
    Any ETB triggers wait until Mass Polymorph finishes resolving.
    """
    exiled = [
        str(p["object_id"])
        for p in battlefield
        if p.get("controller") == controller and _is_creature_card(p)
    ]
    needed = len(exiled)
    revealed: list[Mapping[str, Any]] = []
    hits: list[Mapping[str, Any]] = []
    rest: list[Mapping[str, Any]] = []
    if needed > 0:
        for card in library_top_first:
            revealed.append(card)
            if _is_creature_card(card):
                hits.append(card)
                if len(hits) == needed:
                    break
            else:
                rest.append(card)
    shuffled_ids = _random_order(rest, rng=rng)
    return MassPolymorphResult(
        exiled_ids=tuple(exiled),
        entered_simultaneously_ids=tuple(str(c["object_id"]) for c in hits),
        revealed_ids=tuple(str(c["object_id"]) for c in revealed),
        shuffled_back_ids=shuffled_ids,
        deferred_etb_triggers=bool(hits),
    )


# ---------------------------------------------------------------------------
# Nissa, Leyline Tamer
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NissaLandfallResult:
    cards_drawn: int
    first_resolution_this_turn: bool
    entered_id: str | None
    revealed_ids: tuple[str, ...]
    bottomed_ids: tuple[str, ...]


def resolve_nissa_landfall(
    library_top_first: Sequence[Mapping[str, Any]],
    *,
    resolutions_so_far_this_turn: int,
    rng: random.Random | None = None,
) -> NissaLandfallResult:
    """Resolve Nissa, Leyline Tamer's Landfall trigger.

    Always draws a card. Only if ``resolutions_so_far_this_turn == 0`` (the
    first time this ability has resolved this turn) does it reveal cards until
    a creature card is revealed, put that card onto the battlefield, and put
    the rest on the bottom in a random order.
    """
    is_first = resolutions_so_far_this_turn == 0
    if not is_first:
        return NissaLandfallResult(
            cards_drawn=1,
            first_resolution_this_turn=False,
            entered_id=None,
            revealed_ids=(),
            bottomed_ids=(),
        )
    # Draw happens before the reveal clause.
    after_draw = list(library_top_first[1:])
    revealed: list[Mapping[str, Any]] = []
    hit: Mapping[str, Any] | None = None
    for card in after_draw:
        revealed.append(card)
        if _is_creature_card(card):
            hit = card
            break
    rest = [c for c in revealed if c is not hit]
    return NissaLandfallResult(
        cards_drawn=1,
        first_resolution_this_turn=True,
        entered_id=str(hit["object_id"]) if hit is not None else None,
        revealed_ids=tuple(str(c["object_id"]) for c in revealed),
        bottomed_ids=_random_order(rest, rng=rng),
    )


__all__ = [
    "FAMILY_CARDS",
    "FATEHOLD_CHARM_CAPABILITY",
    "GINGERBRUTE_TOKEN_SPEC",
    "GINGER_QUEEN_CAPABILITY",
    "JACE_ARCHITECT_CAPABILITY",
    "JACE_TOKEN_SPEC",
    "JHOIRA_CORSAIR_CAPABILITY",
    "MASS_POLYMORPH_CAPABILITY",
    "NISSA_LEYLINE_CAPABILITY",
    "EmpowerJaceResult",
    "FateholdCharmResult",
    "GingerUpkeepResult",
    "JaceCombatTaxResult",
    "JaceMinusThreeResult",
    "JacePlusOneResult",
    "JhoiraTriggerResult",
    "MassPolymorphResult",
    "NissaLandfallResult",
    "is_historic_permanent_card",
    "is_jace_planeswalker_token",
    "resolve_empower_jace",
    "resolve_fatehold_charm",
    "resolve_ginger_upkeep_trigger",
    "resolve_jace_combat_tax",
    "resolve_jace_minus_three",
    "resolve_jace_plus_one",
    "resolve_jhoira_trigger",
    "resolve_mass_polymorph",
    "resolve_nissa_landfall",
]
