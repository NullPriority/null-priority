"""Runtime helpers for CR 702.29a Cycling grants and ``{0}`` alternative costs.

Covers:
- ``New Perspectives``: "As long as you have seven or more cards in hand, you may
  pay {0} rather than pay cycling costs."
- ``Gavi, Nest Warden``: "You may pay {0} rather than pay the cycling cost of the
  first card you cycle each turn."
- ``Jo Grant``: "Each historic card in your hand has cycling {2}{W}."
- ``Rhet-Tomb Mystic``: delegates directly to
  ``quorune.rules.p2_sa_53.rhet_tomb_mystic_grants_cycling`` so there is a single
  source of truth and zero duplicate P2 registration.

Per CR 118.9 / 702.29a, paying ``{0}`` replaces the cycling cost (including
nonmana or sacrifice cycling costs such as ``Edge of Autumn``'s "Sacrifice a land"),
while discarding the card itself remains part of activating the cycling ability.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import mana_cost_to_vector
from .p2_sa_53 import RHET_TOMB_CYCLING_COST, rhet_tomb_mystic_grants_cycling

NEW_PERSPECTIVES_NAME = "New Perspectives"
GAVI_NAME = "Gavi, Nest Warden"
JO_GRANT_NAME = "Jo Grant"
RHET_TOMB_NAME = "Rhet-Tomb Mystic"

JO_GRANT_CYCLING_COST = "{2}{W}"
ZERO_CYCLING_COST = "{0}"
NEW_PERSPECTIVES_MIN_HAND_SIZE = 7


def _type_tokens(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    """Split a type line into casefolded (types/supertypes, subtypes)."""
    if not isinstance(type_line, str):
        raise GameRuleError("type_line must be a string")
    if "—" in type_line:
        left, right = type_line.split("—", 1)
    elif "-" in type_line:
        left, right = type_line.split("-", 1)
    else:
        left, right = type_line, ""
    main = frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())
    subs = frozenset(tok.strip().casefold() for tok in right.split() if tok.strip())
    return main, subs


def is_historic_card(type_line: str) -> bool:
    """CR 700.6: A card is historic if it has the legendary supertype, artifact type, or Saga subtype."""
    main, subs = _type_tokens(type_line)
    return "artifact" in main or "legendary" in main or "saga" in subs


def jo_grant_grants_cycling(
    type_line: str,
    *,
    in_hand: bool,
    same_controller: bool,
    on_battlefield: bool = True,
) -> str | None:
    """Return ``"{2}{W}"`` if Jo Grant grants cycling to the given card."""
    if not on_battlefield or not in_hand or not same_controller:
        return None
    if not is_historic_card(type_line):
        return None
    return JO_GRANT_CYCLING_COST


def cycling_grant_cost(
    grantor_name: str,
    type_line: str,
    *,
    in_hand: bool,
    same_controller: bool,
    on_battlefield: bool = True,
) -> str | None:
    """Return the granted cycling mana cost for supported cycling grantors, else ``None``."""
    if not on_battlefield:
        return None
    if grantor_name == JO_GRANT_NAME:
        return jo_grant_grants_cycling(
            type_line,
            in_hand=in_hand,
            same_controller=same_controller,
            on_battlefield=on_battlefield,
        )
    if grantor_name == RHET_TOMB_NAME:
        return rhet_tomb_mystic_grants_cycling(
            type_line,
            in_hand=in_hand,
            same_controller=same_controller,
        )
    return None


@dataclass(frozen=True, slots=True)
class GrantedCyclingSpec:
    """Typed layer-6 cycling ability granted to a card in a player's hand."""

    grantor_name: str
    cost_text: str
    mana_cost: FrozenMap

    def __post_init__(self) -> None:
        if self.grantor_name not in {JO_GRANT_NAME, RHET_TOMB_NAME}:
            raise GameRuleError(f"Unsupported cycling grantor: {self.grantor_name!r}")
        expected, complex_symbols = mana_cost_to_vector(self.cost_text)
        if complex_symbols:
            raise GameRuleError("Granted cycling cost must be fixed ordinary mana")
        frozen = self.mana_cost if isinstance(self.mana_cost, FrozenMap) else FrozenMap(self.mana_cost)
        if thaw_value(frozen) != expected:
            raise GameRuleError("Granted cycling mana vector does not match its cost text")
        object.__setattr__(self, "mana_cost", frozen)

    def to_activated_ability(
        self,
        *,
        ability_id: str = "granted:cycling:1",
        line_index: int = 0,
    ) -> Any:
        from ..abilities import ActivatedAbility

        return ActivatedAbility(
            ability_id=ability_id,
            line_index=line_index,
            oracle_line=f"Cycling {self.cost_text} ({self.cost_text}, Discard this card: Draw a card.)",
            cost_text=self.cost_text,
            effect_text="Draw a card.",
            zones=("hand",),
            mana=thaw_value(self.mana_cost),
            discard_source=True,
        )


def granted_cycling_spec(
    grantor_name: str,
    type_line: str,
    *,
    in_hand: bool,
    same_controller: bool,
    on_battlefield: bool = True,
) -> GrantedCyclingSpec | None:
    """Build a ``GrantedCyclingSpec`` when ``grantor_name`` grants cycling to ``type_line``."""
    cost = cycling_grant_cost(
        grantor_name,
        type_line,
        in_hand=in_hand,
        same_controller=same_controller,
        on_battlefield=on_battlefield,
    )
    if cost is None:
        return None
    mana, complex_symbols = mana_cost_to_vector(cost)
    if complex_symbols:
        raise GameRuleError("Granted cycling cost must be fixed ordinary mana")
    return GrantedCyclingSpec(
        grantor_name=grantor_name,
        cost_text=cost,
        mana_cost=FrozenMap(mana),
    )


def new_perspectives_zero_cycling_allowed(
    hand_size: int,
    *,
    on_battlefield: bool = True,
) -> bool:
    """Return True when New Perspectives allows paying ``{0}`` rather than cycling costs."""
    if type(hand_size) is not int or hand_size < 0:
        raise GameRuleError("hand_size must be a nonnegative integer")
    return bool(on_battlefield) and hand_size >= NEW_PERSPECTIVES_MIN_HAND_SIZE


def gavi_zero_cycling_allowed(
    cards_cycled_this_turn: int,
    *,
    on_battlefield: bool = True,
) -> bool:
    """Return True when Gavi, Nest Warden allows paying ``{0}`` for this turn's first cycle."""
    if type(cards_cycled_this_turn) is not int or cards_cycled_this_turn < 0:
        raise GameRuleError("cards_cycled_this_turn must be a nonnegative integer")
    return bool(on_battlefield) and cards_cycled_this_turn == 0


def can_pay_zero_cycling_cost(
    *,
    new_perspectives_on_battlefield: bool = False,
    hand_size: int | None = None,
    gavi_on_battlefield: bool = False,
    cards_cycled_this_turn: int = 0,
) -> bool:
    """Return True if any active alternative-cost source permits cycling for ``{0}``."""
    np_ok = (
        hand_size is not None
        and new_perspectives_zero_cycling_allowed(
            hand_size,
            on_battlefield=new_perspectives_on_battlefield,
        )
    )
    gavi_ok = gavi_zero_cycling_allowed(
        cards_cycled_this_turn,
        on_battlefield=gavi_on_battlefield,
    )
    return np_ok or gavi_ok


def resolve_effective_cycling_cost(
    printed_or_granted_cost: str,
    *,
    use_alt_zero: bool,
    new_perspectives_on_battlefield: bool = False,
    hand_size: int | None = None,
    gavi_on_battlefield: bool = False,
    cards_cycled_this_turn: int = 0,
) -> str:
    """Return the effective cycling cost string after optional ``{0}`` alternative cost."""
    if not isinstance(printed_or_granted_cost, str) or not printed_or_granted_cost.strip():
        raise GameRuleError("Cycling cost must be a non-empty string")
    if not use_alt_zero:
        return printed_or_granted_cost
    if not can_pay_zero_cycling_cost(
        new_perspectives_on_battlefield=new_perspectives_on_battlefield,
        hand_size=hand_size,
        gavi_on_battlefield=gavi_on_battlefield,
        cards_cycled_this_turn=cards_cycled_this_turn,
    ):
        raise GameRuleError("No active effect allows paying {0} for this cycling cost")
    return ZERO_CYCLING_COST


def effective_cycling_activation(
    ability: Any,
    *,
    use_alt_zero: bool,
    allow_zero: bool,
) -> Any:
    """Apply an optional ``{0}`` alternative cycling cost to an ``ActivatedAbility``.

    Replaces mana, hybrid options, life payment, and nonmana sacrifice choices
    (e.g., ``Edge of Autumn``'s "Sacrifice a land") while keeping
    ``discard_source=True`` and ``zones=("hand",)``.
    """
    if not getattr(ability, "discard_source", False) or getattr(ability, "zones", ()) != ("hand",):
        raise GameRuleError("Alternative {0} cycling cost applies only to hand cycling activations")
    if not use_alt_zero:
        return ability
    if not allow_zero:
        raise GameRuleError("Alternative {0} cycling cost is not currently permitted")
    zero_mana, _ = mana_cost_to_vector(ZERO_CYCLING_COST)
    return replace(
        ability,
        cost_text=ZERO_CYCLING_COST,
        mana=zero_mana,
        mana_cost_options=(),
        life_payment=0,
        choices=(),
    )


__all__ = [
    "GAVI_NAME",
    "GrantedCyclingSpec",
    "JO_GRANT_CYCLING_COST",
    "JO_GRANT_NAME",
    "NEW_PERSPECTIVES_MIN_HAND_SIZE",
    "NEW_PERSPECTIVES_NAME",
    "RHET_TOMB_CYCLING_COST",
    "RHET_TOMB_NAME",
    "ZERO_CYCLING_COST",
    "can_pay_zero_cycling_cost",
    "cycling_grant_cost",
    "effective_cycling_activation",
    "gavi_zero_cycling_allowed",
    "granted_cycling_spec",
    "is_historic_card",
    "jo_grant_grants_cycling",
    "new_perspectives_zero_cycling_allowed",
    "resolve_effective_cycling_cost",
]
