"""Typed rules helpers for Stage A ``sa-31`` (6 newest Commander precon cards).

Residual cards wired:
- ``Frontline Heroism`` (``front:n2`` residual; ``front:n1`` ETB token already exact):
  Whenever you cast a spell that targets only a single creature you control, create a 1/1
  red Soldier creature token with haste, then copy that spell. The copy targets that token.
- ``Goblin Negotiation`` (``front:n1`` residual):
  Deals X damage to target creature. Create a number of 1/1 red Goblin creature tokens equal
  to the amount of excess damage dealt to that creature this way.
- ``Redcap Gutter-Dweller`` (``front:n3`` residual; ``front:n1`` Menace and ``front:n2`` ETB Rats already exact):
  At the beginning of your upkeep, you may sacrifice another creature. If you do, put a +1/+1
  counter on this creature and exile the top card of your library. You may play that card this turn.
- ``Rundvelt Hordemaster`` (``front:n2`` residual; ``front:n1`` Goblin anthem already exact):
  Whenever this creature or another Goblin you control dies, exile the top card of your library.
  If it's a Goblin creature card, you may cast that card until the end of your next turn.
- ``Sazacap's Brew`` (``front:n1``, ``front:n2``, ``front:n3`` residuals):
  Gift a tapped Fish; additional cost discard a card; target player draws two cards, and if the
  gift was promised, target creature you control gets +2/+0 until end of turn.
- ``Armored Skyhunter`` (``front:n2`` residual; ``front:n1`` Flying already exact):
  Whenever this creature attacks, look at the top six cards of your library. You may put an Aura
  or Equipment card from among them onto the battlefield. If an Equipment is put onto the
  battlefield this way, you may attach it to a creature you control. Put the rest on the bottom
  of your library in a random order.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Frontline Heroism",
    "Goblin Negotiation",
    "Redcap Gutter-Dweller",
    "Rundvelt Hordemaster",
    "Sazacap's Brew",
    "Armored Skyhunter",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ()

FRONTLINE_HEROISM_CAPABILITY = (
    "trigger.cast_spell_single_controlled_creature.create_soldier_haste_copy_spell"
)
GOBLIN_NEGOTIATION_CAPABILITY = (
    "spell.x_damage_target_creature.excess_damage_goblin_tokens"
)
REDCAP_GUTTER_DWELLER_CAPABILITY = (
    "trigger.upkeep.may_sacrifice_other_creature_counter_and_impulse_play"
)
RUNDVELT_HORDEMASTER_CAPABILITY = (
    "trigger.goblin_dies.exile_top_goblin_creature_cast_next_turn"
)
SAZACAPS_BREW_GIFT_CAPABILITY = "spell.additional_cost.gift_tapped_fish"
SAZACAPS_BREW_DISCARD_CAPABILITY = "spell.additional_cost.discard_card"
SAZACAPS_BREW_EFFECT_CAPABILITY = "spell.draw_two_and_gift_pump_two_zero"
ARMORED_SKYHUNTER_CAPABILITY = (
    "trigger.attack.look_top_six_aura_or_equipment_bf_attach"
)


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def _parse_type_line(card: Mapping[str, Any]) -> tuple[frozenset[str], frozenset[str]]:
    type_line = str(card.get("type_line") or "")
    parts = type_line.replace("-", "—").split("—", 1)
    primary = _normalize_tokens(parts[0].split())
    subtypes = _normalize_tokens(parts[1].split()) if len(parts) > 1 else frozenset()
    return primary, subtypes


# ---------------------------------------------------------------------------
# Frontline Heroism
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FrontlineHeroismResult:
    triggered: bool
    token_id: str | None
    token_characteristics: Mapping[str, Any] | None
    copied_spell: Mapping[str, Any] | None
    copy_targets: tuple[str, ...]
    copy_is_cast: bool
    copy_counts_as_token_created: bool
    resolves_before_original: bool


def frontline_heroism_triggers_for_spell(
    *,
    targets: Sequence[str],
    controlled_creature_ids: Iterable[str],
    is_cast: bool = True,
) -> bool:
    """Return True iff the spell triggers Frontline Heroism (CR 603.2, 707.10).

    Ruling 24119: A copy created on the stack is not cast and won't trigger.
    Ruling 24123: Multiple targets that all point to the same controlled creature DO trigger.
    """
    if not is_cast or not targets:
        return False
    unique_targets = set(targets)
    if len(unique_targets) != 1:
        return False
    only_target = next(iter(unique_targets))
    return only_target in set(controlled_creature_ids)


def resolve_frontline_heroism_trigger(
    *,
    controller: str,
    spell: Mapping[str, Any],
    controlled_creature_ids: Iterable[str],
    token_id: str,
    is_cast: bool = True,
    spell_is_permanent: bool = False,
) -> FrontlineHeroismResult:
    """Resolve Frontline Heroism's cast trigger creating a haste Soldier and copying the spell."""
    raw_targets = tuple(str(t) for t in spell.get("targets", ()))
    if not frontline_heroism_triggers_for_spell(
        targets=raw_targets,
        controlled_creature_ids=controlled_creature_ids,
        is_cast=is_cast,
    ):
        return FrontlineHeroismResult(
            triggered=False,
            token_id=None,
            token_characteristics=None,
            copied_spell=None,
            copy_targets=(),
            copy_is_cast=False,
            copy_counts_as_token_created=False,
            resolves_before_original=True,
        )

    copy_targets = tuple(token_id for _ in raw_targets)
    copied_spell = {
        "controller": controller,
        "name": spell.get("name"),
        "targets": copy_targets,
        "modes": tuple(spell.get("modes", ())),
        "x_value": spell.get("x_value"),
        "paid_additional_costs": tuple(spell.get("paid_additional_costs", ())),
        "can_pay_additional_costs": False,
        "enters_as_token": bool(spell_is_permanent),
    }
    token_info = {
        "id": token_id,
        "controller": controller,
        "power": 1,
        "toughness": 1,
        "colors": ("red",),
        "types": ("creature",),
        "subtypes": ("soldier",),
        "keywords": ("haste",),
    }
    return FrontlineHeroismResult(
        triggered=True,
        token_id=token_id,
        token_characteristics=token_info,
        copied_spell=copied_spell,
        copy_targets=copy_targets,
        copy_is_cast=False,
        copy_counts_as_token_created=False,
        resolves_before_original=True,
    )


# ---------------------------------------------------------------------------
# Goblin Negotiation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GoblinNegotiationResult:
    damage_dealt: int
    lethal_damage_needed: int
    excess_damage: int
    goblin_tokens_created: int


def resolve_goblin_negotiation(
    *,
    damage_x: int,
    target_toughness: int,
    already_marked_damage: int = 0,
    source_has_deathtouch: bool = False,
    target_legal: bool = True,
) -> GoblinNegotiationResult:
    """Resolve Goblin Negotiation excess damage and Goblin token creation (CR 120.4a).

    Ruling 38406: If the source has deathtouch, 1 damage is lethal.
    Ruling 38407: Damage already marked on the creature reduces remaining lethal damage.
    """
    if damage_x < 0:
        raise ValueError(f"damage_x must be non-negative, got {damage_x}")
    if not target_legal:
        return GoblinNegotiationResult(
            damage_dealt=0,
            lethal_damage_needed=0,
            excess_damage=0,
            goblin_tokens_created=0,
        )
    if source_has_deathtouch:
        lethal_needed = 0 if already_marked_damage >= 1 else 1
    else:
        lethal_needed = max(0, target_toughness - max(0, already_marked_damage))
    excess = max(0, damage_x - lethal_needed)
    return GoblinNegotiationResult(
        damage_dealt=damage_x,
        lethal_damage_needed=lethal_needed,
        excess_damage=excess,
        goblin_tokens_created=excess,
    )


# ---------------------------------------------------------------------------
# Redcap Gutter-Dweller
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RedcapUpkeepResult:
    sacrificed_creature_id: str | None
    counter_placed: bool
    exiled_card_id: str | None
    play_permission_this_turn: bool
    follows_normal_costs_and_timing: bool
    remaining_library_ids: tuple[str, ...]


def resolve_redcap_gutter_dweller_upkeep(
    *,
    source_id: str,
    source_on_battlefield: bool,
    sacrifice_creature_id: str | None,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
) -> RedcapUpkeepResult:
    """Resolve Redcap Gutter-Dweller's upkeep sacrifice/counter/impulse trigger (CR 603.2, 608.2c).

    Ruling 54830: If Redcap left the battlefield after triggering, you may still sacrifice
    another creature and exile the top card even though no +1/+1 counter is placed on Redcap.
    Ruling 54831: Normal costs and timing rules apply to playing the exiled card.
    """
    lib_ids = tuple(str(c["object_id"]) for c in library_top_to_bottom)
    if sacrifice_creature_id is None:
        return RedcapUpkeepResult(
            sacrificed_creature_id=None,
            counter_placed=False,
            exiled_card_id=None,
            play_permission_this_turn=False,
            follows_normal_costs_and_timing=True,
            remaining_library_ids=lib_ids,
        )
    if sacrifice_creature_id == source_id:
        raise ValueError("Redcap Gutter-Dweller must sacrifice another creature, not itself")

    exiled_id = lib_ids[0] if lib_ids else None
    remaining = lib_ids[1:] if lib_ids else ()
    return RedcapUpkeepResult(
        sacrificed_creature_id=sacrifice_creature_id,
        counter_placed=bool(source_on_battlefield),
        exiled_card_id=exiled_id,
        play_permission_this_turn=exiled_id is not None,
        follows_normal_costs_and_timing=True,
        remaining_library_ids=remaining,
    )


# ---------------------------------------------------------------------------
# Rundvelt Hordemaster
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RundveltDeathResult:
    triggering_object_id: str
    exiled_card_id: str | None
    is_goblin_creature_card: bool
    cast_permission_granted: bool
    remaining_controller_end_steps: int


def is_goblin_creature_card(card: Mapping[str, Any]) -> bool:
    """Return True iff ``card`` has both card type Creature and subtype Goblin."""
    primary, subtypes = _parse_type_line(card)
    return "creature" in primary and "goblin" in subtypes


def resolve_rundvelt_hordemaster_deaths(
    *,
    controller: str,
    died_permanents: Sequence[Mapping[str, Any]],
    source_id: str,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    active_player: str,
) -> tuple[RundveltDeathResult, ...]:
    """Resolve Rundvelt Hordemaster death triggers (CR 603.10a).

    Ruling 9535: If Rundvelt Hordemaster and one or more other Goblins you control die
    at the same time, its ability triggers once for each of them.
    """
    qualifying = [
        perm
        for perm in died_permanents
        if perm.get("controller") == controller
        and (perm.get("object_id") == source_id or is_goblin_creature_card(perm) or "goblin" in _parse_type_line(perm)[1])
    ]
    end_steps = 2 if active_player == controller else 1
    results: list[RundveltDeathResult] = []
    library = list(library_top_to_bottom)
    for perm in qualifying:
        top = library.pop(0) if library else None
        if top is None:
            results.append(
                RundveltDeathResult(
                    triggering_object_id=str(perm["object_id"]),
                    exiled_card_id=None,
                    is_goblin_creature_card=False,
                    cast_permission_granted=False,
                    remaining_controller_end_steps=0,
                )
            )
            continue
        ok = is_goblin_creature_card(top)
        results.append(
            RundveltDeathResult(
                triggering_object_id=str(perm["object_id"]),
                exiled_card_id=str(top["object_id"]),
                is_goblin_creature_card=ok,
                cast_permission_granted=ok,
                remaining_controller_end_steps=end_steps if ok else 0,
            )
        )
    return tuple(results)


# ---------------------------------------------------------------------------
# Sazacap's Brew
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SazacapsBrewResult:
    resolved: bool
    gift_promised: bool
    gift_recipient: str | None
    gift_token_before_other_effects: bool
    gift_token_characteristics: Mapping[str, Any] | None
    draw_player: str | None
    cards_drawn: int
    pumped_creature_id: str | None
    power_delta: int
    toughness_delta: int


def resolve_sazacaps_brew(
    *,
    caster: str,
    gift_opponent: str | None,
    legal_opponents: Sequence[str],
    target_player: str,
    target_creature_id: str | None = None,
    target_creature_controller: str | None = None,
    spell_resolved: bool = True,
    gift_count: int = 1,
) -> SazacapsBrewResult:
    """Resolve Sazacap's Brew with CR 702.174 gift rules.

    Ruling 54467: Can't pay a gift cost more than once.
    Ruling 54468: If countered or removed from the stack, no gift and no other effects occur.
    Ruling 54472: Gift (tapped 1/1 blue Fish) happens before the spell's other effects.
    Ruling 54474: Gift opponent must be a legal opponent chosen as part of the additional cost.
    """
    if gift_opponent is not None:
        if gift_count > 1:
            raise ValueError("Can't pay a gift cost more than once")
        if gift_opponent == caster or gift_opponent not in legal_opponents:
            raise ValueError(
                f"Gift opponent {gift_opponent!r} is not a legal opponent of {caster!r}"
            )
        if target_creature_id is not None and target_creature_controller != caster:
            raise ValueError("Sazacap's Brew pump target must be a creature you control")

    if not spell_resolved:
        return SazacapsBrewResult(
            resolved=False,
            gift_promised=gift_opponent is not None,
            gift_recipient=None,
            gift_token_before_other_effects=False,
            gift_token_characteristics=None,
            draw_player=None,
            cards_drawn=0,
            pumped_creature_id=None,
            power_delta=0,
            toughness_delta=0,
        )

    gift_token = (
        {
            "controller": gift_opponent,
            "power": 1,
            "toughness": 1,
            "colors": ("blue",),
            "types": ("creature",),
            "subtypes": ("fish",),
            "tapped": True,
        }
        if gift_opponent is not None
        else None
    )
    pump_active = gift_opponent is not None and target_creature_id is not None
    return SazacapsBrewResult(
        resolved=True,
        gift_promised=gift_opponent is not None,
        gift_recipient=gift_opponent,
        gift_token_before_other_effects=gift_opponent is not None,
        gift_token_characteristics=gift_token,
        draw_player=target_player,
        cards_drawn=2,
        pumped_creature_id=target_creature_id if pump_active else None,
        power_delta=2 if pump_active else 0,
        toughness_delta=0,
    )


# ---------------------------------------------------------------------------
# Armored Skyhunter
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ArmoredSkyhunterResult:
    looked_card_ids: tuple[str, ...]
    put_onto_battlefield_id: str | None
    aura_targets: bool
    attached_to_creature_id: str | None
    bottom_card_ids: tuple[str, ...]
    bottom_order_random: bool
    remaining_library_ids: tuple[str, ...]


def is_aura_or_equipment_card(card: Mapping[str, Any]) -> tuple[bool, bool]:
    """Return ``(is_aura, is_equipment)`` from ``card['type_line']``."""
    _primary, subtypes = _parse_type_line(card)
    return ("aura" in subtypes, "equipment" in subtypes)


def resolve_armored_skyhunter_attack(
    *,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
    chosen_card_id: str | None = None,
    has_legal_aura_target: bool = True,
    attach_equipment_to: str | None = None,
    controlled_creature_ids: Iterable[str] = (),
) -> ArmoredSkyhunterResult:
    """Resolve Armored Skyhunter's attack trigger (CR 301.5c, 303.4f).

    Ruling 57363: An Aura put onto the battlefield this way does not target (bypassing
    hexproof), but cannot be put onto the battlefield if it cannot legally attach to anything.
    """
    looked = tuple(library_top_to_bottom[:6])
    rest_library = tuple(str(c["object_id"]) for c in library_top_to_bottom[6:])
    looked_ids = tuple(str(c["object_id"]) for c in looked)

    if chosen_card_id is None:
        return ArmoredSkyhunterResult(
            looked_card_ids=looked_ids,
            put_onto_battlefield_id=None,
            aura_targets=False,
            attached_to_creature_id=None,
            bottom_card_ids=looked_ids,
            bottom_order_random=True,
            remaining_library_ids=rest_library + looked_ids,
        )

    chosen = next((c for c in looked if str(c["object_id"]) == chosen_card_id), None)
    if chosen is None:
        raise ValueError(f"Chosen card {chosen_card_id!r} was not among the top six cards")

    is_aura, is_equipment = is_aura_or_equipment_card(chosen)
    if not (is_aura or is_equipment):
        raise ValueError(f"Chosen card {chosen_card_id!r} is neither an Aura nor an Equipment")
    if is_aura and not has_legal_aura_target:
        raise ValueError("Aura cannot be put onto the battlefield without a legal object to enchant")

    attached_to: str | None = None
    if is_equipment and attach_equipment_to is not None:
        if attach_equipment_to not in set(controlled_creature_ids):
            raise ValueError(
                f"Equipment can only attach to a creature you control, got {attach_equipment_to!r}"
            )
        attached_to = attach_equipment_to

    bottom_ids = tuple(cid for cid in looked_ids if cid != chosen_card_id)
    return ArmoredSkyhunterResult(
        looked_card_ids=looked_ids,
        put_onto_battlefield_id=chosen_card_id,
        aura_targets=False,
        attached_to_creature_id=attached_to,
        bottom_card_ids=bottom_ids,
        bottom_order_random=True,
        remaining_library_ids=rest_library + bottom_ids,
    )
