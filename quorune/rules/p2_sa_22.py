"""Typed rules helpers for Stage A ``sa-22`` (6 newest Commander precon cards).

Cards covered with residual baseline IR (wired via ``quorune.compiler.p2_wire_sa_22``):
- Glorious Purpose (front:n1 connive trigger; front:n2 sixth plan counter sacrifice & exile 4 free cast)
- Hawkeye, Avenging Archer (front:n2 dies-if-damaged-by-Hawkeye draw trigger; front:n1 Reach & front:n3 ping preserved)
- Heart-Shaped Herb (front:n2 activated sac self, optional sac creature, return w/ 3 +1/+1 counters & become monarch; front:n1 prevention preserved)
- Helmut Zemo, Mastermind (front:n1 attack trigger GY cast MV<=power, exile rider, +1/+1 counter)
- Hercules, Olympian Hero (front:n1 attack +1/+1 & indestructible; front:n2 first damage each turn +N +1/+1 counters)
- Human Torch (front:n1 BoC noncreature cast -> flying, double strike, haste; front:n2 attack pay {R}{G}{W}{U} -> splash combat damage)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "sa-22"

RESIDUAL_CARDS: tuple[str, ...] = (
    "Glorious Purpose",
    "Hawkeye, Avenging Archer",
    "Heart-Shaped Herb",
    "Helmut Zemo, Mastermind",
    "Hercules, Olympian Hero",
    "Human Torch",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ()

FAMILY_CARDS: tuple[str, ...] = tuple(sorted((*RESIDUAL_CARDS, *ALREADY_EXACT_CARDS)))


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _non_negative_int(value: Any, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _normalize_types(raw_types: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw_types
        if isinstance(token, str) and token.strip()
    )


# ---------------------------------------------------------------------------
# 1. Glorious Purpose ({1}{U}) — Enchantment — Plan
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GloriousPurposeResult:
    plan_counters: int
    creature_plus_one_delta: int
    sacrificed: bool
    exiled_cards: tuple[str, ...]
    cast_free_cards: tuple[str, ...]
    cards_to_hand: tuple[str, ...]
    triggered_sixth: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_counters": self.plan_counters,
            "creature_plus_one_delta": self.creature_plus_one_delta,
            "sacrificed": self.sacrificed,
            "exiled_cards": list(self.exiled_cards),
            "cast_free_cards": list(self.cast_free_cards),
            "cards_to_hand": list(self.cards_to_hand),
            "triggered_sixth": self.triggered_sixth,
        }


def resolve_glorious_purpose_connive(
    *,
    current_plan_counters: int,
    creature_controller: str,
    enchantment_controller: str,
    library_top: Sequence[str] = (),
    cast_indices: Iterable[int] = (),
    sacrifice_succeeded: bool = True,
) -> GloriousPurposeResult:
    """Resolve Glorious Purpose's connive trigger and optional sixth-counter trigger (CR 701.50, 603.12).

    When a creature you control connives, put a +1/+1 counter on that creature and a
    plan counter on Glorious Purpose. Only when the *sixth* plan counter is put on it
    (i.e. transitioning from <6 to >=6 crossing 6) does the reflexive-style sacrifice
    trigger fire: if sacrificed, exile the top four cards of your library, cast any
    number of spells from among them without paying their mana costs, and put the
    rest into your hand.
    """
    _non_negative_int(current_plan_counters, "current_plan_counters")
    _non_empty_str(creature_controller, "creature_controller")
    _non_empty_str(enchantment_controller, "enchantment_controller")
    if creature_controller != enchantment_controller:
        return GloriousPurposeResult(
            plan_counters=current_plan_counters,
            creature_plus_one_delta=0,
            sacrificed=False,
            exiled_cards=(),
            cast_free_cards=(),
            cards_to_hand=(),
            triggered_sixth=False,
        )
    new_plan = current_plan_counters + 1
    crossed_sixth = current_plan_counters < 6 and new_plan == 6
    if not crossed_sixth:
        return GloriousPurposeResult(
            plan_counters=new_plan,
            creature_plus_one_delta=1,
            sacrificed=False,
            exiled_cards=(),
            cast_free_cards=(),
            cards_to_hand=(),
            triggered_sixth=False,
        )
    if not sacrifice_succeeded:
        return GloriousPurposeResult(
            plan_counters=new_plan,
            creature_plus_one_delta=1,
            sacrificed=False,
            exiled_cards=(),
            cast_free_cards=(),
            cards_to_hand=(),
            triggered_sixth=True,
        )
    exiled = tuple(library_top[:4])
    chosen_set = {idx for idx in cast_indices if isinstance(idx, int) and 0 <= idx < len(exiled)}
    cast_free = tuple(exiled[idx] for idx in range(len(exiled)) if idx in chosen_set)
    to_hand = tuple(exiled[idx] for idx in range(len(exiled)) if idx not in chosen_set)
    return GloriousPurposeResult(
        plan_counters=new_plan,
        creature_plus_one_delta=1,
        sacrificed=True,
        exiled_cards=exiled,
        cast_free_cards=cast_free,
        cards_to_hand=to_hand,
        triggered_sixth=True,
    )


# ---------------------------------------------------------------------------
# 2. Hawkeye, Avenging Archer ({2}{U}{R}) — Legendary Creature
# ---------------------------------------------------------------------------


def should_hawkeye_draw_on_death(
    *,
    hawkeye_controller: str,
    dying_creature_controller: str,
    dying_creature_id: str,
    damaged_by_hawkeye_this_turn: Iterable[str],
    is_creature: bool = True,
) -> bool:
    """Return True iff Hawkeye's dies trigger fires and draws a card (CR 603.4, 700.4).

    Triggers whenever a creature an opponent controls dies, if Hawkeye dealt damage
    to it this turn (intervening-if checked both when triggering and on resolution).
    """
    _non_empty_str(hawkeye_controller, "hawkeye_controller")
    _non_empty_str(dying_creature_controller, "dying_creature_controller")
    _non_empty_str(dying_creature_id, "dying_creature_id")
    if not is_creature:
        return False
    if dying_creature_controller == hawkeye_controller:
        return False
    damaged_ids = {str(cid) for cid in damaged_by_hawkeye_this_turn}
    return dying_creature_id in damaged_ids


def resolve_hawkeye_death_trigger(
    *,
    hawkeye_controller: str,
    dying_creature_controller: str,
    dying_creature_id: str,
    damaged_by_hawkeye_this_turn: Iterable[str],
    is_creature: bool = True,
) -> dict[str, Any]:
    """Resolve Hawkeye, Avenging Archer's death-draw trigger."""
    draws = 1 if should_hawkeye_draw_on_death(
        hawkeye_controller=hawkeye_controller,
        dying_creature_controller=dying_creature_controller,
        dying_creature_id=dying_creature_id,
        damaged_by_hawkeye_this_turn=damaged_by_hawkeye_this_turn,
        is_creature=is_creature,
    ) else 0
    return {
        "triggered": bool(draws),
        "controller": hawkeye_controller,
        "draws": draws,
        "dying_creature_id": dying_creature_id,
    }


# ---------------------------------------------------------------------------
# 3. Heart-Shaped Herb ({4}) — Artifact
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HeartShapedHerbResult:
    artifact_sacrificed: bool
    sacrificed_creature_id: str | None
    returned_to_battlefield: bool
    returned_under_controller: str | None
    plus_one_counters_added: int
    new_monarch: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_sacrificed": self.artifact_sacrificed,
            "sacrificed_creature_id": self.sacrificed_creature_id,
            "returned_to_battlefield": self.returned_to_battlefield,
            "returned_under_controller": self.returned_under_controller,
            "plus_one_counters_added": self.plus_one_counters_added,
            "new_monarch": self.new_monarch,
        }


def resolve_heart_shaped_herb_activation(
    *,
    activator: str,
    chosen_creature_id: str | None,
    chosen_creature_owner: str | None = None,
    chosen_creature_is_token: bool = False,
    sacrifice_succeeded: bool = True,
) -> HeartShapedHerbResult:
    """Resolve Heart-Shaped Herb's activated ability (CR 602.2, 614.1c, 726.1-726.3).

    Cost already pays ``{2}, {T}, Sacrifice this artifact``. On resolution you may
    sacrifice a creature. If you do, return that card to the battlefield under its
    *owner's* control with three +1/+1 counters on it and you become the monarch.
    If no creature is sacrificed, neither the return nor becoming the monarch happens.
    A token sacrificed cannot be returned from the graveyard (CR 111.8), though the
    activator still becomes the monarch because "if you do" checks the sacrifice.
    """
    _non_empty_str(activator, "activator")
    if chosen_creature_id is None or not sacrifice_succeeded:
        return HeartShapedHerbResult(
            artifact_sacrificed=True,
            sacrificed_creature_id=None,
            returned_to_battlefield=False,
            returned_under_controller=None,
            plus_one_counters_added=0,
            new_monarch=None,
        )
    _non_empty_str(chosen_creature_id, "chosen_creature_id")
    owner = _non_empty_str(chosen_creature_owner or activator, "chosen_creature_owner")
    if chosen_creature_is_token:
        return HeartShapedHerbResult(
            artifact_sacrificed=True,
            sacrificed_creature_id=chosen_creature_id,
            returned_to_battlefield=False,
            returned_under_controller=None,
            plus_one_counters_added=0,
            new_monarch=activator,
        )
    return HeartShapedHerbResult(
        artifact_sacrificed=True,
        sacrificed_creature_id=chosen_creature_id,
        returned_to_battlefield=True,
        returned_under_controller=owner,
        plus_one_counters_added=3,
        new_monarch=activator,
    )


# ---------------------------------------------------------------------------
# 4. Helmut Zemo, Mastermind ({2}{U}) — Legendary Creature
# ---------------------------------------------------------------------------


def is_helmut_zemo_legal_target(
    card: Mapping[str, Any],
    *,
    helmut_power: int,
) -> bool:
    """Return True iff ``card`` is an instant or sorcery with MV <= Helmut Zemo's power."""
    _non_negative_int(helmut_power, "helmut_power")
    raw_types = card.get("card_types")
    if raw_types is None:
        type_line = str(card.get("type_line") or "")
        left = type_line.split("—", 1)[0].split("-", 1)[0]
        types = _normalize_types(left.split())
    else:
        types = _normalize_types(raw_types)
    if not (types & {"instant", "sorcery"}):
        return False
    mv = card.get("mana_value")
    if not isinstance(mv, int) or isinstance(mv, bool) or mv < 0:
        return False
    return mv <= helmut_power


def resolve_helmut_zemo_attack(
    *,
    helmut_power: int,
    target_card: Mapping[str, Any] | None,
    choose_to_cast: bool,
) -> dict[str, Any]:
    """Resolve Helmut Zemo, Mastermind's attack trigger (CR 603.12, 614.1a, 614.6).

    Target must be an instant or sorcery card in your graveyard with mana value <= power.
    If cast this way, it carries an exile replacement rider (if it would be put into
    your graveyard, exile it instead) and Helmut Zemo gets a +1/+1 counter.
    """
    _non_negative_int(helmut_power, "helmut_power")
    if target_card is None or not choose_to_cast:
        return {
            "cast": False,
            "target_card_id": None,
            "exile_instead_rider": False,
            "helmut_plus_one_delta": 0,
        }
    if not is_helmut_zemo_legal_target(target_card, helmut_power=helmut_power):
        raise ValueError("Target card is not a legal instant/sorcery with MV <= Helmut Zemo's power")
    return {
        "cast": True,
        "target_card_id": target_card.get("card_id"),
        "exile_instead_rider": True,
        "helmut_plus_one_delta": 1,
    }


# ---------------------------------------------------------------------------
# 5. Hercules, Olympian Hero ({3}{W}{W}) — Legendary Creature
# ---------------------------------------------------------------------------


def resolve_hercules_attack(*, current_plus_one_counters: int) -> dict[str, Any]:
    """Resolve Hercules's attack trigger: +1/+1 counter and indestructible until EOT."""
    _non_negative_int(current_plus_one_counters, "current_plus_one_counters")
    return {
        "plus_one_counters": current_plus_one_counters + 1,
        "gains_indestructible_until_eot": True,
    }


def resolve_hercules_damage_trigger(
    *,
    damage_amount: int,
    current_plus_one_counters: int,
    already_dealt_damage_this_turn: bool,
    survived_damage: bool = True,
) -> dict[str, Any]:
    """Resolve Hercules's first-damage-each-turn trigger (CR 120.3e, 603.2, 704.5g).

    Only fires the first time Hercules is dealt damage each turn, and per reminder
    text he must survive the damage (still on the battlefield when the trigger resolves)
    to receive the counters.
    """
    _non_negative_int(damage_amount, "damage_amount")
    _non_negative_int(current_plus_one_counters, "current_plus_one_counters")
    if damage_amount == 0 or already_dealt_damage_this_turn:
        return {
            "triggered": False,
            "plus_one_counters": current_plus_one_counters,
            "counters_added": 0,
            "dealt_damage_this_turn": already_dealt_damage_this_turn or damage_amount > 0,
        }
    if not survived_damage:
        return {
            "triggered": True,
            "plus_one_counters": current_plus_one_counters,
            "counters_added": 0,
            "dealt_damage_this_turn": True,
        }
    return {
        "triggered": True,
        "plus_one_counters": current_plus_one_counters + damage_amount,
        "counters_added": damage_amount,
        "dealt_damage_this_turn": True,
    }


# ---------------------------------------------------------------------------
# 6. Human Torch ({3}{R}) — Legendary Creature
# ---------------------------------------------------------------------------

HUMAN_TORCH_GRANTED_KEYWORDS: tuple[str, ...] = ("flying", "double strike", "haste")


def resolve_human_torch_beginning_of_combat(
    *,
    cast_noncreature_spell_this_turn: bool,
) -> dict[str, Any]:
    """Resolve Human Torch's beginning-of-combat intervening-if trigger (CR 507.1, 603.4)."""
    if not cast_noncreature_spell_this_turn:
        return {
            "triggered": False,
            "granted_keywords_until_eot": (),
        }
    return {
        "triggered": True,
        "granted_keywords_until_eot": HUMAN_TORCH_GRANTED_KEYWORDS,
    }


def resolve_human_torch_combat_damage_splash(
    *,
    paid_rgwu: bool,
    damaged_opponent: str,
    combat_damage: int,
    opponents: Sequence[str],
) -> dict[str, int]:
    """Compute delayed-trigger splash damage dealt to each other opponent (CR 603.7, 510.2).

    If ``{R}{G}{W}{U}`` was paid when Human Torch attacked, until end of turn whenever
    he deals combat damage to an opponent, he deals that much noncombat damage to each
    other opponent.
    """
    _non_empty_str(damaged_opponent, "damaged_opponent")
    _non_negative_int(combat_damage, "combat_damage")
    if not paid_rgwu or combat_damage == 0:
        return {}
    return {
        opp: combat_damage
        for opp in opponents
        if opp != damaged_opponent
    }


__all__ = [
    "ALREADY_EXACT_CARDS",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "HUMAN_TORCH_GRANTED_KEYWORDS",
    "RESIDUAL_CARDS",
    "GloriousPurposeResult",
    "HeartShapedHerbResult",
    "is_helmut_zemo_legal_target",
    "resolve_glorious_purpose_connive",
    "resolve_hawkeye_death_trigger",
    "resolve_heart_shaped_herb_activation",
    "resolve_helmut_zemo_attack",
    "resolve_hercules_attack",
    "resolve_hercules_damage_trigger",
    "resolve_human_torch_beginning_of_combat",
    "resolve_human_torch_combat_damage_splash",
    "should_hawkeye_draw_on_death",
    "state_replay_hash",
]
