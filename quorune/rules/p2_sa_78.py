"""Rules helpers for the five non-exact Commander precon cards in Stage A ``sa-78``.

Cards covered (``Duchess, Wayward Tavernkeep`` is already exact on both nodes
and is intentionally skipped):
1. Craig Boone, Novac Guard — attack trigger with two or more creatures puts
   two quest counters on Craig Boone, then a reflexive triggered ability fires
   once for every two quest counters placed this way (using LKI quest counters
   if Craig Boone left the battlefield) dealing that much damage to up to one
   target creature unless its controller redirects the damage to themselves.
2. Curie, Emergent Intelligence — combat damage to a player draws cards equal
   to base power (CDA / base-setting effects included, additive modifiers
   excluded, LKI supported); activated ability exiles another nontoken
   artifact creature you control and copies its copiable values (X = 0, no
   counters/tapped/Auras/non-copy effects) plus the draw triggered ability.
3. Desdemona, Freedom's Edge — attack trigger grants escape until end of turn
   to a target creature card in your graveyard that is an artifact or has mana
   value 3 or less; escape cost is its mana cost plus exile two other cards
   from your graveyard (cards discarded/sacrificed for additional costs may be
   exiled for escape, normal timing rules, enters battlefield normally).
4. Diamond City — {T}: move a shield counter from this land onto target
   creature, activatable only if two or more creatures entered the battlefield
   under your control this turn (shield counter is not a keyword counter and
   does not prevent sacrifice or regeneration semantics).
5. Dogmeat, Ever Loyal — ETB trigger mills five cards, then returns an Aura
   or Equipment card from your graveyard to your hand (need not be one of the
   milled cards).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

# Capability IDs
CAP_CRAIG_BOONE_ATTACK = "trigger.attack.two_or_more_quest_counters_reflexive_damage"
CAP_CURIE_DRAW = "trigger.combat_damage.player_draw_base_power"
CAP_CURIE_COPY = "activation.exile_nontoken_artifact_creature_become_copy_with_draw"
CAP_DESDEMONA_ESCAPE = "trigger.attack.grant_graveyard_creature_escape_two"
CAP_DIAMOND_CITY_MOVE = "activation.move_shield_counter_two_creatures_entered_this_turn"
CAP_DOGMEAT_ETB = "trigger.etb.mill_five_then_return_aura_or_equipment_to_hand"

CRAIG_BOONE_ATTACK_DEPS = (
    CAP_CRAIG_BOONE_ATTACK,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "counter.producer.fixed_effect",
    "trigger.reflexive.fixed_action_result",
)
CURIE_DRAW_DEPS = (
    CAP_CURIE_DRAW,
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "continuous.resolution.derived_base_power_toughness",
)
CURIE_COPY_DEPS = (
    CAP_CURIE_COPY,
    "copy.card.retained_snapshot",
    "permanent.exile.effect",
)
DESDEMONA_ESCAPE_DEPS = (
    CAP_DESDEMONA_ESCAPE,
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
    "casting.lifecycle.source_granted_escape",
)
DIAMOND_CITY_MOVE_DEPS = (
    CAP_DIAMOND_CITY_MOVE,
    "counter.producer.fixed_movement",
)
DOGMEAT_ETB_DEPS = (
    CAP_DOGMEAT_ETB,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.mill.fixed",
    "zone.return.own_graveyard_choice",
)

CURIE_GRANTED_TRIGGER_TEXT = (
    'Whenever this creature deals combat damage to a player, '
    'draw cards equal to its base power.'
)


# ---------------------------------------------------------------------------
# 1. Craig Boone, Novac Guard
# ---------------------------------------------------------------------------


def resolve_craig_boone_attack_and_reflexive(
    *,
    attacking_creature_count: int,
    counters_before: int,
    counters_placed: int | None = None,
    source_on_battlefield: bool = True,
    lki_quest_counters: int | None = None,
    target_creature: str | None = None,
    controller_redirects_to_self: bool = False,
    target_controller: str | None = None,
) -> dict[str, Any]:
    """Resolve Craig Boone's attack trigger and its reflexive triggered ability.

    Per Scryfall rulings:
    - The target is NOT chosen when the main attack trigger fires; it is chosen
      when each reflexive triggered ability goes on the stack.
    - If more than two quest counters are placed (e.g. Doubling Season), the
      reflexive ability triggers once for every two quest counters placed.
    - If Craig Boone left the battlefield before a reflexive trigger resolves,
      use ``lki_quest_counters`` as its last known quest counter count.
    """
    if attacking_creature_count < 2:
        return {
            "triggered": False,
            "counters_placed": 0,
            "counters_after": max(0, int(counters_before)),
            "reflexive_triggers": 0,
            "damage_amount": 0,
            "damage_recipient": None,
            "damage_kind": None,
        }

    placed = 2 if counters_placed is None else max(0, int(counters_placed))
    counters_after = max(0, int(counters_before)) + placed
    reflexive_triggers = placed // 2

    if source_on_battlefield:
        damage_amount = counters_after
    else:
        damage_amount = max(0, int(lki_quest_counters if lki_quest_counters is not None else counters_after))

    if reflexive_triggers == 0 or not target_creature:
        recipient = None
        damage_kind = None
    elif controller_redirects_to_self:
        recipient = target_controller
        damage_kind = "player"
    else:
        recipient = target_creature
        damage_kind = "creature"

    return {
        "triggered": True,
        "counters_placed": placed,
        "counters_after": counters_after,
        "reflexive_triggers": reflexive_triggers,
        "target_chosen_on_reflexive_stack": True,
        "damage_amount": damage_amount,
        "damage_recipient": recipient,
        "damage_kind": damage_kind,
    }


# ---------------------------------------------------------------------------
# 2. Curie, Emergent Intelligence
# ---------------------------------------------------------------------------


def resolve_curie_combat_damage_draw(
    *,
    base_power: int,
    power_setting_override: int | None = None,
    additive_power_bonus: int = 0,
    source_on_battlefield: bool = True,
    lki_base_power: int | None = None,
) -> dict[str, Any]:
    """Compute cards drawn by Curie's combat-damage trigger.

    Base power accounts for printed power, CDAs (``*`` power), and effects that
    set power to a specific value (``power_setting_override``), while ignoring
    additive power modifiers like +1/+1 counters or Giant Growth. Uses
    ``lki_base_power`` if Curie left the battlefield before resolution.
    """
    _ = additive_power_bonus  # Intentionally excluded from base power.
    if not source_on_battlefield:
        raw = lki_base_power if lki_base_power is not None else (
            power_setting_override if power_setting_override is not None else base_power
        )
    elif power_setting_override is not None:
        raw = power_setting_override
    else:
        raw = base_power
    draw_count = max(0, int(raw))
    return {
        "draw_count": draw_count,
        "used_lki": not source_on_battlefield,
    }


def resolve_curie_become_copy(
    *,
    source_id: str,
    exiled_permanent: Mapping[str, Any],
    controller_id: str,
) -> dict[str, Any]:
    """Validate the exile cost and produce Curie's new copiable characteristics.

    Exiles another nontoken artifact creature you control. Copies the exiled
    creature's copiable values (or whatever it was copying when last on the
    battlefield), sets X in mana cost to 0, ignores non-copy state (tapped,
    counters, Auras, non-copy P/T/type/color effects), and adds the combat
    damage draw trigger.
    """
    exiled_id = str(exiled_permanent.get("id", ""))
    if exiled_id == source_id:
        return {"ok": False, "reason": "cannot exile self"}
    if exiled_permanent.get("controller") != controller_id:
        return {"ok": False, "reason": "must control exiled creature"}
    if exiled_permanent.get("is_token"):
        return {"ok": False, "reason": "cannot exile a token"}
    types = {str(t).casefold() for t in exiled_permanent.get("types", ())}
    if "artifact" not in types or "creature" not in types:
        return {"ok": False, "reason": "must be an artifact creature"}

    base = exiled_permanent.get("copying") or exiled_permanent
    copiable_name = str(base.get("name", ""))
    copiable_power = int(base.get("base_power", base.get("power", 0)))
    copiable_toughness = int(base.get("base_toughness", base.get("toughness", 0)))
    copiable_types = tuple(base.get("types", ()))
    copiable_mana_cost = str(base.get("mana_cost", ""))
    mana_value = int(base.get("mana_value_x_zero", base.get("mana_value", 0)))
    granted_abilities = tuple(base.get("abilities", ())) + (CURIE_GRANTED_TRIGGER_TEXT,)

    return {
        "ok": True,
        "exiled_id": exiled_id,
        "name": copiable_name,
        "base_power": copiable_power,
        "base_toughness": copiable_toughness,
        "types": copiable_types,
        "mana_cost": copiable_mana_cost,
        "x_in_mana_cost": 0,
        "mana_value": mana_value,
        "abilities": granted_abilities,
        "copies_tapped_state": False,
        "copies_counters": False,
        "copies_auras": False,
        "copies_non_copy_effects": False,
    }


# ---------------------------------------------------------------------------
# 3. Desdemona, Freedom's Edge
# ---------------------------------------------------------------------------


def resolve_desdemona_grant_escape(
    *,
    target_card: Mapping[str, Any],
    other_graveyard_cards: Sequence[str],
    additional_cost_exiled_cards: Sequence[str] = (),
    chosen_alternative_cost: str | None = None,
    timing_is_legal: bool = True,
) -> dict[str, Any]:
    """Validate and describe the escape permission granted by Desdemona.

    Target must be a creature card in the controller's graveyard that is either
    an artifact or has mana value 3 or less. Escape cost is its mana cost plus
    exiling two other cards from the graveyard (cards discarded or sacrificed
    to pay additional costs of casting the spell may count toward the two).
    Escaped permanents enter the battlefield and go to the graveyard if they die
    later. Cannot be combined with another alternative cost.
    """
    types = {str(t).casefold() for t in target_card.get("types", ())}
    if "creature" not in types:
        return {"ok": False, "reason": "target must be a creature card"}
    mana_value = int(target_card.get("mana_value", 0))
    if "artifact" not in types and mana_value > 3:
        return {"ok": False, "reason": "must be an artifact or have mana value 3 or less"}

    if chosen_alternative_cost is not None and chosen_alternative_cost != "escape":
        return {"ok": False, "reason": "cannot apply multiple alternative costs"}

    available_exile = list(dict.fromkeys([*other_graveyard_cards, *additional_cost_exiled_cards]))
    target_id = str(target_card.get("id", ""))
    available_exile = [cid for cid in available_exile if cid != target_id]
    can_pay_exile = len(available_exile) >= 2

    return {
        "ok": True,
        "target_id": target_id,
        "escape_mana_cost": str(target_card.get("mana_cost", "")),
        "escape_exile_count": 2,
        "can_pay_exile_cost": can_pay_exile,
        "duration": "until_end_of_turn",
        "mana_value_unchanged": mana_value,
        "timing_is_legal": bool(timing_is_legal),
        "returns_to_graveyard_on_death": True,
        "allows_optional_additional_costs": True,
        "requires_mandatory_additional_costs": True,
    }


# ---------------------------------------------------------------------------
# 4. Diamond City
# ---------------------------------------------------------------------------


def resolve_diamond_city_move_shield_counter(
    *,
    creatures_entered_this_turn: int,
    source_shield_counters: int,
    target_shield_counters: int,
    target_is_creature: bool = True,
) -> dict[str, Any]:
    """Activate Diamond City's shield-counter movement ability.

    Activatable only if two or more creatures entered the battlefield under
    your control this turn. Shield counters are not keyword counters and do not
    prevent sacrifice or count as regeneration.
    """
    if creatures_entered_this_turn < 2:
        return {"ok": False, "reason": "fewer than two creatures entered under your control this turn"}
    if not target_is_creature:
        return {"ok": False, "reason": "target must be a creature"}
    if source_shield_counters < 1:
        return {"ok": False, "reason": "no shield counter on source to move"}

    return {
        "ok": True,
        "moved": 1,
        "source_shield_counters_after": source_shield_counters - 1,
        "target_shield_counters_after": target_shield_counters + 1,
        "is_keyword_counter": False,
        "prevents_sacrifice": False,
        "is_regeneration": False,
    }


# ---------------------------------------------------------------------------
# 5. Dogmeat, Ever Loyal
# ---------------------------------------------------------------------------


def resolve_dogmeat_etb_mill_return(
    *,
    library: Sequence[str],
    graveyard: Sequence[Mapping[str, Any]],
    chosen_return_id: str | None = None,
) -> dict[str, Any]:
    """Resolve Dogmeat's ETB trigger: mill five, then return an Aura or Equipment.

    Per Scryfall rulings, the returned card does NOT need to be among the five
    cards milled by this ability.
    """
    mill_count = min(5, len(library))
    milled_ids = list(library[:mill_count])
    remaining_library = list(library[mill_count:])

    eligible_return_ids: list[str] = []
    for entry in graveyard:
        subtypes = {str(s).casefold() for s in entry.get("subtypes", ())}
        if "aura" in subtypes or "equipment" in subtypes:
            eligible_return_ids.append(str(entry.get("id", "")))

    returned_id: str | None = None
    if chosen_return_id is not None and chosen_return_id in eligible_return_ids:
        returned_id = chosen_return_id

    return {
        "milled_ids": milled_ids,
        "remaining_library": remaining_library,
        "eligible_return_ids": eligible_return_ids,
        "returned_id": returned_id,
        "must_be_from_milled": False,
    }


__all__ = [
    "CAP_CRAIG_BOONE_ATTACK",
    "CAP_CURIE_COPY",
    "CAP_CURIE_DRAW",
    "CAP_DESDEMONA_ESCAPE",
    "CAP_DIAMOND_CITY_MOVE",
    "CAP_DOGMEAT_ETB",
    "CRAIG_BOONE_ATTACK_DEPS",
    "CURIE_COPY_DEPS",
    "CURIE_DRAW_DEPS",
    "CURIE_GRANTED_TRIGGER_TEXT",
    "DESDEMONA_ESCAPE_DEPS",
    "DIAMOND_CITY_MOVE_DEPS",
    "DOGMEAT_ETB_DEPS",
    "resolve_craig_boone_attack_and_reflexive",
    "resolve_curie_become_copy",
    "resolve_curie_combat_damage_draw",
    "resolve_desdemona_grant_escape",
    "resolve_diamond_city_move_shield_counter",
    "resolve_dogmeat_etb_mill_return",
]
