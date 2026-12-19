"""Typed rules helpers for Stage A ``sa-42`` (6 newest Commander precon cards).

Cards wired (all 6 have residual nodes; already-``exact`` nodes are preserved untouched):
- ``Jegantha, the Wellspring``:
  1. ``front:n1``: Companion — no card in starting deck has more than one of the same mana
     symbol in its mana cost (CR 702.139a; 2020-06-01 special-action errata).
  2. ``front:n2``: ``{T}: Add {W}{U}{B}{R}{G}.`` Mana can't be spent to pay generic mana costs
     (including ``{X}`` and the generic component of hybrid symbols like ``{2/W}``).
- ``Necroskitter``:
  - ``front:n1`` (Wither) preserved untouched.
  - ``front:n2``: Whenever a creature an opponent controls with a ``-1/-1`` counter on it dies,
    you may return that card to the battlefield under your control (with no ``-1/-1`` counters).
- ``Puca's Covenant``:
  - ``front:n1``: Whenever a creature you control with a counter on it dies, you may return another
    target permanent card with MV <= number of counters on that creature from your graveyard to
    your hand. Do this only once each turn (``{X}`` = 0 in graveyard).
- ``Slithermuse``:
  - ``front:n2:evoke`` (Evoke ``{3}{U}``) preserved untouched.
  - ``front:n1``: When this creature leaves the battlefield, choose an opponent. If that player has
    more cards in hand than you, draw cards equal to the difference (locked in at resolution).
- ``Subterfuge``:
  - ``front:n2`` (Encore ``{7}{U}{U}``) preserved untouched.
  - ``front:n1``: When this creature enters, target creature gains flying and
    ``"Whenever this creature deals combat damage to a player, draw that many cards"``
    until end of turn.
- ``The Reaper, King No More``:
  - ``front:n1`` (ETB ``-1/-1`` counters on up to two target creatures) preserved untouched.
  - ``front:n2``: Whenever a creature an opponent controls with a ``-1/-1`` counter on it dies,
    you may put that card onto the battlefield under your control. Do this only once each turn.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Jegantha, the Wellspring",
    "Necroskitter",
    "Puca's Covenant",
    "Slithermuse",
    "Subterfuge",
    "The Reaper, King No More",
)

JEGANTHA_COMPANION_CAPABILITY = "setup.commander.companion_unique_mana_symbols"
JEGANTHA_MANA_CAPABILITY = "mana.activated.wubrg_no_generic_spend"
NECROSKITTER_CAPABILITY = "trigger.dies.opponent_minus_one_counter_reanimate"
PUCAS_COVENANT_CAPABILITY = "trigger.dies.controlled_with_counter_return_permanent_mv_le"
SLITHERMUSE_CAPABILITY = "trigger.ltb.choose_opponent_draw_hand_difference"
SUBTERFUGE_CAPABILITY = "trigger.etb.grant_flying_and_combat_damage_draw_eot"
REAPER_CAPABILITY = "trigger.dies.opponent_minus_one_counter_reanimate_once_per_turn"

_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
_NON_GENERIC_SINGLE = frozenset({"C", "W", "U", "B", "R", "G"})
_PERMANENT_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


def _extract_mana_symbols(mana_cost: str) -> tuple[str, ...]:
    return tuple(token.strip().upper() for token in _SYMBOL_RE.findall(mana_cost or ""))


def _is_permanent_type_line(type_line: str) -> bool:
    left = (type_line or "").split("—", 1)[0].split("-", 1)[0]
    tokens = {tok.strip().casefold() for tok in left.split() if tok.strip()}
    return bool(tokens & _PERMANENT_TYPES)


# ---------------------------------------------------------------------------
# Jegantha, the Wellspring
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class JeganthaCompanionCheckResult:
    legal: bool
    offending_card: str | None
    duplicate_symbol: str | None
    reason: str


def jegantha_companion_deck_legal(
    deck_cards: Sequence[Mapping[str, Any]],
) -> JeganthaCompanionCheckResult:
    """Validate Jegantha's companion deck-building restriction (CR 702.139a).

    Compares the exact mana symbols in each card's mana cost (case-insensitive).
    If any single card repeats a symbol (e.g. ``{X}{X}{R}`` or ``{R/G}{R/G}``),
    the deck is illegal for Jegantha as companion.
    """
    for card in deck_cards:
        name = str(card.get("name") or "")
        symbols = _extract_mana_symbols(str(card.get("mana_cost") or ""))
        seen: set[str] = set()
        for sym in symbols:
            if sym in seen:
                return JeganthaCompanionCheckResult(
                    legal=False,
                    offending_card=name,
                    duplicate_symbol=f"{{{sym}}}",
                    reason="duplicate_mana_symbol",
                )
            seen.add(sym)
    return JeganthaCompanionCheckResult(
        legal=True,
        offending_card=None,
        duplicate_symbol=None,
        reason="ok",
    )


def jegantha_companion_special_action_legal(
    *,
    is_main_phase: bool,
    is_active_player: bool,
    stack_empty: bool,
    already_taken: bool,
    in_sideboard: bool,
    can_pay_generic_3: bool,
) -> bool:
    """Return True if putting Jegantha from sideboard to hand is legal (2020-06-01 errata)."""
    return bool(
        is_main_phase
        and is_active_player
        and stack_empty
        and not already_taken
        and in_sideboard
        and can_pay_generic_3
    )


def jegantha_mana_output() -> tuple[str, ...]:
    """Return the fixed five-color mana output of Jegantha's ``{T}`` ability."""
    return ("W", "U", "B", "R", "G")


def jegantha_mana_can_pay_symbol(
    symbol: str,
    *,
    hybrid_choice: str | None = None,
) -> bool:
    """Return True if mana produced by Jegantha can pay ``symbol``.

    Per Scryfall rulings (2020-04-17, 2023-04-14):
    - Generic mana costs (``{1}``, ``{2}``, ``{X}``, etc.) are disallowed.
    - ``{C}``, ``{W}``, ``{U}``, ``{B}``, ``{R}``, and ``{G}`` are not generic costs.
    - Hybrid costs like ``{2/W}`` may be paid only when choosing the colored component.
    """
    cleaned = symbol.strip().strip("{}").upper()
    if not cleaned:
        raise ValueError("Mana symbol must be non-empty")
    if "/" in cleaned:
        parts = [p.strip() for p in cleaned.split("/") if p.strip()]
        if hybrid_choice is None:
            return all(p in _NON_GENERIC_SINGLE for p in parts)
        choice = hybrid_choice.strip().strip("{}").upper()
        if choice not in parts:
            raise ValueError(f"hybrid_choice {hybrid_choice!r} is not part of {{{cleaned}}}")
        return choice in _NON_GENERIC_SINGLE
    return cleaned in _NON_GENERIC_SINGLE


# ---------------------------------------------------------------------------
# Necroskitter & The Reaper, King No More
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MinusOneCounterReanimateResult:
    triggered: bool
    returned_to_battlefield: bool
    new_controller: str | None
    owner: str | None
    returned_minus_one_counters: int
    consumed_once_per_turn: bool
    reason: str


def resolve_necroskitter_dies_trigger(
    *,
    controller: str,
    last_known_controller: str,
    minus_one_counters: int,
    is_token: bool,
    owner: str,
    accepted: bool,
) -> MinusOneCounterReanimateResult:
    """Resolve Necroskitter's dies trigger (CR 122.1a, 400.7, 603.10a).

    - Triggers if an opponent controlled the creature when it left the battlefield
      and it had at least one ``-1/-1`` counter on it (owner/graveyard irrelevant).
    - If accepted and not a token, returns the card under ``controller``'s control
      with zero ``-1/-1`` counters.
    """
    if not controller or not last_known_controller:
        raise ValueError("controller and last_known_controller must be non-empty")
    if last_known_controller == controller:
        return MinusOneCounterReanimateResult(
            triggered=False,
            returned_to_battlefield=False,
            new_controller=None,
            owner=owner,
            returned_minus_one_counters=0,
            consumed_once_per_turn=False,
            reason="controlled_by_trigger_controller",
        )
    if minus_one_counters < 1:
        return MinusOneCounterReanimateResult(
            triggered=False,
            returned_to_battlefield=False,
            new_controller=None,
            owner=owner,
            returned_minus_one_counters=0,
            consumed_once_per_turn=False,
            reason="no_minus_one_counter",
        )
    if not accepted:
        return MinusOneCounterReanimateResult(
            triggered=True,
            returned_to_battlefield=False,
            new_controller=None,
            owner=owner,
            returned_minus_one_counters=0,
            consumed_once_per_turn=False,
            reason="declined",
        )
    if is_token:
        return MinusOneCounterReanimateResult(
            triggered=True,
            returned_to_battlefield=False,
            new_controller=None,
            owner=owner,
            returned_minus_one_counters=0,
            consumed_once_per_turn=False,
            reason="token_cannot_return",
        )
    return MinusOneCounterReanimateResult(
        triggered=True,
        returned_to_battlefield=True,
        new_controller=controller,
        owner=owner,
        returned_minus_one_counters=0,
        consumed_once_per_turn=False,
        reason="returned",
    )


def resolve_reaper_dies_trigger(
    *,
    controller: str,
    last_known_controller: str,
    minus_one_counters: int,
    is_token: bool,
    owner: str,
    accepted: bool,
    already_used_this_turn: bool,
) -> MinusOneCounterReanimateResult:
    """Resolve The Reaper, King No More's once-per-turn dies trigger."""
    if already_used_this_turn:
        return MinusOneCounterReanimateResult(
            triggered=True,
            returned_to_battlefield=False,
            new_controller=None,
            owner=owner,
            returned_minus_one_counters=0,
            consumed_once_per_turn=False,
            reason="once_per_turn_already_used",
        )
    base = resolve_necroskitter_dies_trigger(
        controller=controller,
        last_known_controller=last_known_controller,
        minus_one_counters=minus_one_counters,
        is_token=is_token,
        owner=owner,
        accepted=accepted,
    )
    if base.returned_to_battlefield:
        return MinusOneCounterReanimateResult(
            triggered=True,
            returned_to_battlefield=True,
            new_controller=base.new_controller,
            owner=base.owner,
            returned_minus_one_counters=0,
            consumed_once_per_turn=True,
            reason="returned",
        )
    return base


# ---------------------------------------------------------------------------
# Puca's Covenant
# ---------------------------------------------------------------------------


def permanent_card_mana_value_in_graveyard(mana_cost: str) -> int:
    """Compute mana value of a card in a graveyard with ``{X}`` = 0 (CR 202.3e)."""
    total = 0
    for sym in _extract_mana_symbols(mana_cost):
        if sym == "X":
            continue
        if sym.isdigit():
            total += int(sym)
            continue
        if "/" in sym:
            parts = sym.split("/")
            nums = [int(p) for p in parts if p.isdigit()]
            total += max(nums) if nums else 1
            continue
        total += 1
    return total


@dataclass(frozen=True, slots=True)
class PucasCovenantResult:
    triggered: bool
    returned_card_id: str | None
    destination_zone: str | None
    consumed_once_per_turn: bool
    reason: str


def resolve_pucas_covenant_dies_trigger(
    *,
    controller: str,
    dying_card_id: str,
    dying_controller: str,
    total_counters: int,
    target_card: Mapping[str, Any] | None,
    accepted: bool,
    already_used_this_turn: bool,
) -> PucasCovenantResult:
    """Resolve Puca's Covenant's once-per-turn graveyard-to-hand dies trigger."""
    if dying_controller != controller:
        return PucasCovenantResult(
            triggered=False,
            returned_card_id=None,
            destination_zone=None,
            consumed_once_per_turn=False,
            reason="not_controlled_creature",
        )
    if total_counters < 1:
        return PucasCovenantResult(
            triggered=False,
            returned_card_id=None,
            destination_zone=None,
            consumed_once_per_turn=False,
            reason="no_counter",
        )
    if already_used_this_turn:
        return PucasCovenantResult(
            triggered=True,
            returned_card_id=None,
            destination_zone=None,
            consumed_once_per_turn=False,
            reason="once_per_turn_already_used",
        )
    if not accepted or target_card is None:
        return PucasCovenantResult(
            triggered=True,
            returned_card_id=None,
            destination_zone=None,
            consumed_once_per_turn=False,
            reason="declined_or_no_target",
        )
    target_id = str(target_card.get("id") or "")
    if target_id == dying_card_id:
        raise ValueError("Puca's Covenant must target another card (not the dying creature)")
    if str(target_card.get("zone") or "") != "graveyard":
        raise ValueError("Puca's Covenant target must be in graveyard")
    if str(target_card.get("owner") or "") != controller:
        raise ValueError("Puca's Covenant target must be in controller's graveyard")
    if not _is_permanent_type_line(str(target_card.get("type_line") or "")):
        raise ValueError("Puca's Covenant target must be a permanent card")
    mv = permanent_card_mana_value_in_graveyard(str(target_card.get("mana_cost") or ""))
    if mv > total_counters:
        raise ValueError(
            f"Target mana value {mv} exceeds counter count {total_counters}"
        )
    return PucasCovenantResult(
        triggered=True,
        returned_card_id=target_id,
        destination_zone="hand",
        consumed_once_per_turn=True,
        reason="returned_to_hand",
    )


# ---------------------------------------------------------------------------
# Slithermuse
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SlithermuseLtbResult:
    chosen_opponent: str
    cards_to_draw: int
    locked_at_resolution: bool


def resolve_slithermuse_ltb_trigger(
    *,
    controller: str,
    chosen_opponent: str,
    opponent_hand_size: int,
    controller_hand_size: int,
    legal_opponents: Iterable[str],
) -> SlithermuseLtbResult:
    """Resolve Slithermuse's LTB trigger (CR 121.1, 608.2c; 2008-04-01 ruling).

    Opponent is chosen on resolution (not targeted). Draw count is locked in as
    ``max(0, opponent_hand_size - controller_hand_size)``.
    """
    legal = set(legal_opponents)
    if chosen_opponent == controller or chosen_opponent not in legal:
        raise ValueError(
            f"{chosen_opponent!r} is not a legal opponent of {controller!r}"
        )
    diff = max(0, int(opponent_hand_size) - int(controller_hand_size))
    return SlithermuseLtbResult(
        chosen_opponent=chosen_opponent,
        cards_to_draw=diff,
        locked_at_resolution=True,
    )


# ---------------------------------------------------------------------------
# Subterfuge
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SubterfugeEtbGrantResult:
    target_creature_id: str
    granted_keywords: tuple[str, ...]
    granted_combat_damage_draw: bool
    duration: str


def resolve_subterfuge_etb_trigger(
    *,
    target_creature_id: str,
    target_zone: str,
) -> SubterfugeEtbGrantResult:
    """Resolve Subterfuge's ETB grant until end of turn (CR 613.1f, 702.9a)."""
    if not target_creature_id:
        raise ValueError("Subterfuge ETB requires a target creature id")
    if target_zone != "battlefield":
        raise ValueError(f"Subterfuge target must be on battlefield, got {target_zone!r}")
    return SubterfugeEtbGrantResult(
        target_creature_id=target_creature_id,
        granted_keywords=("flying",),
        granted_combat_damage_draw=True,
        duration="until_end_of_turn",
    )


def resolve_subterfuge_combat_damage_draw(
    *,
    granted_active: bool,
    combat_damage_to_player: int,
) -> int:
    """Return number of cards drawn from Subterfuge's granted combat-damage trigger."""
    if not granted_active or combat_damage_to_player <= 0:
        return 0
    return int(combat_damage_to_player)
