"""Rules helpers for the five residual Stage A ``sa-77`` Commander precon cards.

Cards covered:
1. C.A.M.P. — Fortify {3} attaches this Fortification to a target land you control
   (sorcery speed). Whenever the fortified land is tapped for mana, put a +1/+1
   counter on target creature you control; if that creature shares a color with
   the mana produced, create a Junk token.
2. Cait, Cage Brawler — When Cait attacks, you and defending player each draw a
   card, then discard a card; put two +1/+1 counters on Cait if you discarded a
   card with mana value greater than or equal to the defending player's discarded
   card (and you actually discarded a card).
3. Cass, Hand of Vengeance — Whenever Cass or another creature you control dies,
   if it was enchanted or equipped immediately before dying, return any number of
   Aura cards that were attached to it from your graveyard to the battlefield
   attached to target creature (skipping illegal attachments), then attach any
   number of Equipment that were attached to it to that creature.
4. Colonel Autumn — Whenever a creature you control exploits a creature (while
   Colonel Autumn is on the battlefield as the exploit ability resolves), put a
   +1/+1 counter on each creature you control.
5. Contaminated Drink — Draw X cards, then you get ceil(X / 2) rad counters.
   Includes a helper for the inherent rad counter precombat main phase trigger.

Note: ``Commander Sofia Daguerre`` is already 100% ``exact`` (2/2 nodes) under
the default capability registry and is intentionally skipped from registration.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

# Capability IDs
CAP_CAMP_MANA_TRIGGER = "trigger.fortified_land_mana.counter_and_color_match_junk"
CAP_CAMP_FORTIFY = "attachment.fortify.fixed_mana"
CAP_CAIT_ATTACK = "trigger.attack.shared_loot_greatest_mv_counters"
CAP_CASS_DIES = "trigger.dies.enchanted_or_equipped_reattach_auras_equipment"
CAP_COLONEL_AUTUMN_EXPLOIT = "trigger.exploit.plus1_counter_each_creature_controlled"
CAP_CONTAMINATED_DRINK = "spell.draw_x_half_x_rad_counters_rounded_up"

CAMP_MANA_TRIGGER_DEPS = (
    CAP_CAMP_MANA_TRIGGER,
    "counter.producer.fixed_permanent_set_effect",
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)
CAMP_FORTIFY_DEPS = (
    CAP_CAMP_FORTIFY,
    "attachment.action.fixed_source",
    "target.revalidate_resolution",
)
CAIT_ATTACK_DEPS = (
    CAP_CAIT_ATTACK,
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
CASS_DIES_DEPS = (
    CAP_CASS_DIES,
    "attachment.action.controlled_aura_or_equipment",
    "attachment.action.controlled_set_to_target",
    "zone.return.own_graveyard_choice",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)
COLONEL_AUTUMN_EXPLOIT_DEPS = (
    CAP_COLONEL_AUTUMN_EXPLOIT,
    "trigger.keyword.exploit.creature_sacrifice",
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
CONTAMINATED_DRINK_DEPS = (
    CAP_CONTAMINATED_DRINK,
    "variant.rad.inherent_resolution",
)

WUBRG_COLORS: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})


def _norm_colors(colors: Iterable[str]) -> frozenset[str]:
    return frozenset(c.upper() for c in colors if c and c.upper() in WUBRG_COLORS)


def make_junk_token_spec(controller: str) -> dict[str, Any]:
    """Return a canonical Junk artifact token descriptor."""
    return {
        "name": "Junk",
        "controller": controller,
        "types": ("Artifact",),
        "subtypes": ("Junk",),
        "is_token": True,
        "ability": (
            "{T}, Sacrifice this token: Exile the top card of your library. "
            "You may play that card this turn. Activate only as a sorcery."
        ),
    }


# ---------------------------------------------------------------------------
# 1. C.A.M.P.
# ---------------------------------------------------------------------------


def resolve_camp_fortified_land_mana_trigger(
    *,
    controller: str,
    target_creature: Mapping[str, Any] | None,
    produced_mana_colors: Iterable[str],
) -> dict[str, Any]:
    """Resolve C.A.M.P.'s fortified-land mana trigger (CR 105.1, 111.10, 301.6, 608.2b).

    If ``target_creature`` is missing, no longer on the battlefield, or not
    controlled by ``controller`` at resolution, the ability fizzles and creates
    no Junk token. If the fortified land produced multiple colors of mana, a
    Junk token is created as long as the creature shares at least one color.
    """
    if (
        target_creature is None
        or not target_creature.get("on_battlefield", True)
        or target_creature.get("controller") != controller
    ):
        return {
            "resolved": False,
            "counters_added": 0,
            "created_junk": False,
            "tokens": (),
        }

    creature_colors = _norm_colors(target_creature.get("colors", ()))
    mana_colors = _norm_colors(produced_mana_colors)
    shares_color = bool(creature_colors & mana_colors)
    tokens = (make_junk_token_spec(controller),) if shares_color else ()
    return {
        "resolved": True,
        "target_id": target_creature.get("id"),
        "counters_added": 1,
        "shares_color": shares_color,
        "created_junk": shares_color,
        "tokens": tokens,
    }


def resolve_camp_fortify_activate(
    *,
    controller: str,
    source_id: str,
    target_land: Mapping[str, Any] | None,
    mana_paid_generic: int,
    is_sorcery_timing: bool,
) -> dict[str, Any]:
    """Resolve C.A.M.P.'s Fortify {3} activated ability (CR 301.6, 701.3a, 702.67a)."""
    if not is_sorcery_timing:
        raise ValueError("Fortify may only be activated as a sorcery")
    if mana_paid_generic < 3:
        raise ValueError("Fortify {3} requires paying at least 3 generic mana")
    if (
        target_land is None
        or not target_land.get("on_battlefield", True)
        or target_land.get("controller") != controller
        or "land" not in {str(t).casefold() for t in target_land.get("types", ())}
    ):
        return {"resolved": False, "source_id": source_id, "attached_to": None}
    return {
        "resolved": True,
        "source_id": source_id,
        "attached_to": target_land.get("id"),
    }


# ---------------------------------------------------------------------------
# 2. Cait, Cage Brawler
# ---------------------------------------------------------------------------


def _card_mana_value(card: Mapping[str, Any] | None) -> int | None:
    """Return the mana value of a card (treating {X} as 0, CR 202.3e)."""
    if card is None:
        return None
    if "mana_value" in card:
        return max(0, int(card["mana_value"]))
    return 0


def resolve_cait_cage_brawler_attack_trigger(
    *,
    you_drawn: int,
    defending_drawn: int,
    you_discarded: Mapping[str, Any] | None,
    defending_discarded: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Resolve Cait, Cage Brawler's attack trigger (CR 121.1, 122.1a, 202.3e, 701.8a, 701.9a).

    If you did not discard a card (for example, empty hand and draw prevented),
    Cait receives 0 +1/+1 counters regardless of whether the defending player
    discarded a card or its mana value.
    """
    your_mv = _card_mana_value(you_discarded)
    defending_mv = _card_mana_value(defending_discarded)
    if your_mv is None:
        counters = 0
    elif defending_mv is None:
        counters = 2
    else:
        counters = 2 if your_mv >= defending_mv else 0
    return {
        "you_drawn": int(you_drawn),
        "defending_drawn": int(defending_drawn),
        "your_discard_mv": your_mv,
        "defending_discard_mv": defending_mv,
        "counters_added": counters,
    }


# ---------------------------------------------------------------------------
# 3. Cass, Hand of Vengeance
# ---------------------------------------------------------------------------


def cass_should_trigger(
    *,
    dying_creature_controller: str,
    cass_controller: str,
    was_enchanted: bool,
    was_equipped: bool,
) -> bool:
    """Intervening-if check for Cass, Hand of Vengeance (CR 603.4, 603.10a)."""
    return dying_creature_controller == cass_controller and (was_enchanted or was_equipped)


def resolve_cass_hand_of_vengeance_dies_trigger(
    *,
    controller: str,
    target_creature: Mapping[str, Any] | None,
    attached_auras_in_graveyard: Sequence[Mapping[str, Any]],
    selected_aura_ids: Iterable[str],
    attached_equipment: Sequence[Mapping[str, Any]],
    selected_equipment_ids: Iterable[str],
) -> dict[str, Any]:
    """Resolve Cass's dies trigger (CR 301.5d, 303.4f, 608.2b, 701.3a).

    Auras that cannot legally be attached to ``target_creature`` (for example,
    due to protection or illegal enchant restriction) are excluded and remain
    in the graveyard.
    """
    if target_creature is None or not target_creature.get("on_battlefield", True):
        return {
            "resolved": False,
            "returned_auras": (),
            "rejected_auras": (),
            "attached_equipment": (),
        }

    selected_auras = {str(x) for x in selected_aura_ids}
    selected_equip = {str(x) for x in selected_equipment_ids}
    target_protections = _norm_colors(target_creature.get("protection_colors", ()))

    returned_auras: list[str] = []
    rejected_auras: list[str] = []
    for aura in attached_auras_in_graveyard:
        aid = str(aura["id"])
        if aid not in selected_auras:
            continue
        if aura.get("owner", controller) != controller:
            rejected_auras.append(aid)
            continue
        aura_colors = _norm_colors(aura.get("colors", ()))
        can_attach = bool(aura.get("can_attach", True)) and not (aura_colors & target_protections)
        if can_attach:
            returned_auras.append(aid)
        else:
            rejected_auras.append(aid)

    reattached_equipment: list[str] = []
    for equip in attached_equipment:
        eid = str(equip["id"])
        if eid not in selected_equip:
            continue
        if not equip.get("on_battlefield", True):
            continue
        if equip.get("controller", controller) != controller:
            continue
        reattached_equipment.append(eid)

    return {
        "resolved": True,
        "target_id": target_creature.get("id"),
        "returned_auras": tuple(returned_auras),
        "rejected_auras": tuple(rejected_auras),
        "attached_equipment": tuple(reattached_equipment),
    }


# ---------------------------------------------------------------------------
# 4. Colonel Autumn
# ---------------------------------------------------------------------------


def colonel_autumn_should_trigger(
    *,
    colonel_on_battlefield: bool,
    colonel_controller: str,
    exploiting_controller: str,
    sacrificed_creature_id: str | None,
) -> bool:
    """Return True iff Colonel Autumn's exploit trigger should fire (CR 702.110a-b).

    A creature with exploit "exploits a creature" only when a creature is
    actually sacrificed as the exploit ability resolves. Colonel Autumn must
    still be on the battlefield when that happens.
    """
    return (
        colonel_on_battlefield
        and colonel_controller == exploiting_controller
        and sacrificed_creature_id is not None
    )


def resolve_colonel_autumn_exploit_trigger(
    *,
    controller: str,
    creatures: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Put a +1/+1 counter on each creature controlled by ``controller`` (CR 122.1a)."""
    buffed: list[str] = []
    for creature in creatures:
        if creature.get("on_battlefield", True) and creature.get("controller") == controller:
            buffed.append(str(creature["id"]))
    return {
        "controller": controller,
        "buffed_ids": tuple(buffed),
        "counters_per_creature": 1,
    }


# ---------------------------------------------------------------------------
# 5. Contaminated Drink
# ---------------------------------------------------------------------------


def resolve_contaminated_drink(*, x_value: int) -> dict[str, Any]:
    """Resolve Contaminated Drink: draw X cards, get ceil(X / 2) rad counters (CR 107.1a, 107.3a, 729.1)."""
    x = int(x_value)
    if x < 0:
        raise ValueError("X cannot be negative")
    rad_counters = (x + 1) // 2
    return {
        "x": x,
        "cards_drawn": x,
        "rad_counters_gained": rad_counters,
    }


def resolve_rad_counter_trigger(
    *,
    rad_counters: int,
    library_top_to_bottom: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve the inherent rad counter precombat main phase trigger (CR 729.1).

    Mills cards equal to ``rad_counters`` (or all remaining cards if fewer),
    all at once; loses 1 life and removes 1 rad counter for each nonland card
    milled this way.
    """
    count = max(0, int(rad_counters))
    milled = tuple(library_top_to_bottom[:count])
    nonland_milled = sum(
        1
        for card in milled
        if "land" not in {str(t).casefold() for t in card.get("types", ())}
    )
    return {
        "milled_count": len(milled),
        "nonland_milled": nonland_milled,
        "life_lost": nonland_milled,
        "rad_counters_removed": nonland_milled,
        "rad_counters_remaining": count - nonland_milled,
        "triggers_nonland_mill_once": nonland_milled >= 1,
    }


__all__ = [
    "CAMP_FORTIFY_DEPS",
    "CAMP_MANA_TRIGGER_DEPS",
    "CAIT_ATTACK_DEPS",
    "CAP_CAIT_ATTACK",
    "CAP_CAMP_FORTIFY",
    "CAP_CAMP_MANA_TRIGGER",
    "CAP_CASS_DIES",
    "CAP_COLONEL_AUTUMN_EXPLOIT",
    "CAP_CONTAMINATED_DRINK",
    "CASS_DIES_DEPS",
    "COLONEL_AUTUMN_EXPLOIT_DEPS",
    "CONTAMINATED_DRINK_DEPS",
    "WUBRG_COLORS",
    "cass_should_trigger",
    "colonel_autumn_should_trigger",
    "make_junk_token_spec",
    "resolve_cait_cage_brawler_attack_trigger",
    "resolve_camp_fortified_land_mana_trigger",
    "resolve_camp_fortify_activate",
    "resolve_cass_hand_of_vengeance_dies_trigger",
    "resolve_colonel_autumn_exploit_trigger",
    "resolve_contaminated_drink",
    "resolve_rad_counter_trigger",
]
