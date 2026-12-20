"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-69``.

Cards covered:
1. Twins of Discord — Attack trigger chooses odd or even (0 is even) prohibiting
   creatures of that mana value quality from blocking this turn; static grants
   bloodthirst 2 to each other colorless creature you control.
2. Ulalek, Fused Atrocity — Cast trigger for Eldrazi spells may pay {C}{C} to
   copy all spells you control, then copy all other activated and triggered
   abilities you control (no mana abilities, new legal targets allowed).
3. Ulamog's Nullifier — ETB may put two cards opponents own from exile into
   their owners' graveyards (processing) to counter target spell.
4. Unstable Amulet — {T}, Pay {E}{E} exiles the top card of your library; you
   may play it until you exile another card with this artifact.
5. Vile Redeemer — Cast trigger may pay {C} to create a 1/1 colorless Eldrazi
   Scion token (with "Sacrifice this token: Add {C}.") for each nontoken
   creature that died under your control this turn.
6. Wonderscape Sage — {T}, Return a land you control to its owner's hand: draw
   a card, then discard a card unless that land had a nonbasic land type as it
   last existed on the battlefield.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

# Capability IDs
CAP_TWINS_ATTACK = "trigger.attack.choose_odd_even_cant_block"
CAP_TWINS_BLOODTHIRST = "continuous.ability.other_colorless_creatures_bloodthirst_two"
CAP_ULALEK_COPY = "trigger.cast.eldrazi_pay_cc_copy_spells_and_other_abilities"
CAP_NULLIFIER_PROCESS = "trigger.etb.process_two_opponents_exile_counter_spell"
CAP_AMULET_EXILE_PLAY = "activation.energy.exile_top_play_until_next_exile"
CAP_REDEEMER_SCIONS = "trigger.cast.pay_c_create_eldrazi_scions_per_nontoken_death"
CAP_WONDERSCAPE_BOUNCE_LOOT = "activation.cost.bounce_land_draw_discard_unless_nonbasic_type"

TWINS_ATTACK_DEPS = (
    CAP_TWINS_ATTACK,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "combat.block.bounded_as_though",
)
TWINS_BLOODTHIRST_DEPS = (
    CAP_TWINS_BLOODTHIRST,
    "continuous.ability.fixed_query_keyword_grant",
    "counter.producer.fixed_permanent_set_effect",
)
ULALEK_COPY_DEPS = (
    CAP_ULALEK_COPY,
    "stack.copy.announced_controlled_abilities",
    "stack.copy.additional_spell_copy",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
NULLIFIER_PROCESS_DEPS = (
    CAP_NULLIFIER_PROCESS,
    "stack.counter.effect",
    "zone.move.fixed_public_set",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
AMULET_EXILE_PLAY_DEPS = (
    CAP_AMULET_EXILE_PLAY,
    "activation.energy.fixed_payment",
    "activation.resolution.controller_top_exile",
)
REDEEMER_SCIONS_DEPS = (
    CAP_REDEEMER_SCIONS,
    "token.creation.fixed_definition",
    "zone.turn_history.permanent_death",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
WONDERSCAPE_BOUNCE_LOOT_DEPS = (
    CAP_WONDERSCAPE_BOUNCE_LOOT,
    "zone.draw.library_to_hand",
    "zone.discard.fixed_subset_draw",
    "zone.move.fixed_public_set",
)

ELDRAZI_SCION_ABILITY_TEXT = "Sacrifice this token: Add {C}."
BASIC_LAND_TYPES = frozenset({"Plains", "Island", "Swamp", "Mountain", "Forest"})


# ---------------------------------------------------------------------------
# 1. Twins of Discord
# ---------------------------------------------------------------------------


def effective_creature_mana_value(
    mana_value: int,
    *,
    has_x_in_cost: bool = False,
    is_token_noncopy: bool = False,
    is_face_down: bool = False,
) -> int:
    """Compute a creature's battlefield mana value per Twins of Discord rulings.

    - Non-copy tokens have mana value 0.
    - Face-down creatures have mana value 0.
    - {X} in the mana cost counts as 0 on the battlefield.
    """
    if is_token_noncopy or is_face_down:
        return 0
    value = int(mana_value)
    if value < 0:
        raise ValueError("mana_value cannot be negative")
    if has_x_in_cost:
        return value
    return value


def resolve_twins_of_discord_attack_trigger(
    choice: str,
    creatures: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Twins of Discord's attack trigger ('odd' or 'even', 0 is even)."""
    normalized = str(choice).strip().casefold()
    if normalized not in ("odd", "even"):
        raise ValueError(f"Twins of Discord choice must be 'odd' or 'even', got {choice!r}")
    want_odd = normalized == "odd"
    cant_block_ids: list[str] = []
    for creature in creatures:
        mv = effective_creature_mana_value(
            int(creature.get("mana_value", 0)),
            has_x_in_cost=bool(creature.get("has_x_in_cost", False)),
            is_token_noncopy=bool(creature.get("is_token_noncopy", False)),
            is_face_down=bool(creature.get("is_face_down", False)),
        )
        is_odd = (mv % 2) == 1
        if is_odd == want_odd:
            cant_block_ids.append(str(creature["object_id"]))
    return {
        "choice": normalized,
        "cant_block_ids": tuple(cant_block_ids),
        "duration": "until_end_of_turn",
    }


def apply_twins_of_discord_bloodthirst_layer(
    source_id: str,
    controller: str,
    creature: Mapping[str, Any],
    *,
    opponent_dealt_damage_this_turn: bool,
    existing_bloodthirst: int = 0,
) -> dict[str, Any]:
    """Apply Twins of Discord's static bloodthirst 2 grant.

    Applies only to each *other* colorless creature you control. Multiple
    instances of bloodthirst are cumulative.
    """
    is_other = str(creature.get("object_id")) != str(source_id)
    same_controller = str(creature.get("controller")) == str(controller)
    colors = tuple(creature.get("colors", ()))
    is_colorless = len(colors) == 0
    is_creature = bool(creature.get("is_creature", False))
    granted = 2 if (is_other and same_controller and is_colorless and is_creature) else 0
    total_bloodthirst = int(existing_bloodthirst) + granted
    counters_on_entry = total_bloodthirst if opponent_dealt_damage_this_turn else 0
    return {
        "granted_bloodthirst": granted,
        "total_bloodthirst": total_bloodthirst,
        "plus_one_counters_on_entry": counters_on_entry,
    }


# ---------------------------------------------------------------------------
# 2. Ulalek, Fused Atrocity
# ---------------------------------------------------------------------------


def ulalek_should_trigger(
    source_on_battlefield: bool,
    spell: Mapping[str, Any],
    controller: str,
    source_id: str,
) -> bool:
    """Return True iff Ulalek's cast trigger fires for ``spell``.

    Ulalek must be on the battlefield; casting Ulalek itself does not trigger.
    """
    if not source_on_battlefield:
        return False
    if str(spell.get("object_id")) == str(source_id):
        return False
    if str(spell.get("controller")) != str(controller):
        return False
    subtypes = {str(s) for s in spell.get("subtypes", ())}
    return "Eldrazi" in subtypes


def resolve_ulalek_copy_stack(
    controller: str,
    stack_objects: Sequence[Mapping[str, Any]],
    *,
    ulalek_trigger_id: str,
    pay_cc: bool,
) -> dict[str, Any]:
    """Resolve Ulalek's trigger: pay {C}{C}, copy all spells then other abilities.

    Mana abilities can't be copied; Ulalek's own resolving trigger is excluded.
    Copies are not cast/activated, preserve X/modes/divisions/additional-cost
    effects, allow choosing new legal targets, and permanent-spell copies are
    not considered 'created' tokens when entering.
    """
    if not pay_cc:
        return {
            "paid": False,
            "spell_copies": (),
            "ability_copies": (),
        }
    spell_copies: list[dict[str, Any]] = []
    ability_copies: list[dict[str, Any]] = []
    for obj in stack_objects:
        if str(obj.get("controller")) != str(controller):
            continue
        obj_id = str(obj["object_id"])
        kind = str(obj.get("kind"))
        if kind == "spell":
            spell_copies.append(
                {
                    "copy_of": obj_id,
                    "controller": controller,
                    "kind": "spell_copy",
                    "was_cast": False,
                    "token_counts_as_created": False,
                    "preserve_x": True,
                    "preserve_modes": True,
                    "preserve_damage_division": True,
                    "preserve_additional_costs_paid": True,
                    "may_choose_new_legal_targets": True,
                }
            )
        elif kind in ("activated_ability", "triggered_ability"):
            if obj_id == str(ulalek_trigger_id):
                continue
            if bool(obj.get("is_mana_ability", False)):
                continue
            ability_copies.append(
                {
                    "copy_of": obj_id,
                    "controller": controller,
                    "kind": "ability_copy",
                    "was_activated": False,
                    "preserve_x": True,
                    "preserve_modes": True,
                    "preserve_damage_division": True,
                    "may_choose_new_legal_targets": True,
                }
            )
    return {
        "paid": True,
        "spell_copies": tuple(spell_copies),
        "ability_copies": tuple(ability_copies),
    }


# ---------------------------------------------------------------------------
# 3. Ulamog's Nullifier
# ---------------------------------------------------------------------------


def resolve_ulamogs_nullifier_etb(
    controller: str,
    selected_exiled_cards: Sequence[Mapping[str, Any]],
    *,
    target_spell_id: str | None,
    accept_cost: bool,
    graveyard_to_exile_replacement: bool = False,
) -> dict[str, Any]:
    """Resolve Ulamog's Nullifier ETB processor trigger.

    Requires two distinct exiled cards owned by opponents (may be owned by
    different opponents). Even if a replacement redirects graveyard -> exile,
    two distinct cards may still be processed (each becomes a new object in
    exile) and the target spell is countered.
    """
    if not accept_cost:
        return {
            "processed_ids": (),
            "countered_spell_id": None,
            "stayed_in_exile_as_new_object": False,
        }
    if len(selected_exiled_cards) != 2:
        return {
            "processed_ids": (),
            "countered_spell_id": None,
            "stayed_in_exile_as_new_object": False,
        }
    seen_ids: set[str] = set()
    processed: list[str] = []
    for card in selected_exiled_cards:
        cid = str(card["object_id"])
        if cid in seen_ids:
            raise ValueError("Cannot process the same exiled card twice for Ulamog's Nullifier")
        if str(card.get("zone")) != "exile":
            raise ValueError(f"Card {cid} is not in exile")
        if str(card.get("owner")) == str(controller):
            raise ValueError("Ulamog's Nullifier can only process cards opponents own")
        seen_ids.add(cid)
        processed.append(cid)
    return {
        "processed_ids": tuple(processed),
        "countered_spell_id": str(target_spell_id) if target_spell_id is not None else None,
        "stayed_in_exile_as_new_object": bool(graveyard_to_exile_replacement),
    }


# ---------------------------------------------------------------------------
# 4. Unstable Amulet
# ---------------------------------------------------------------------------


def resolve_unstable_amulet_activation(
    controller: str,
    energy_available: int,
    library_top_card_id: str | None,
    *,
    previous_exiled_card_id: str | None = None,
    source_on_battlefield: bool = True,
    tapped: bool = False,
) -> dict[str, Any]:
    """Resolve Unstable Amulet's {T}, Pay {E}{E} impulse-exile ability."""
    if not source_on_battlefield or tapped:
        raise ValueError("Unstable Amulet must be untapped on the battlefield to activate")
    if int(energy_available) < 2:
        raise ValueError("Unstable Amulet requires at least 2 energy counters")
    return {
        "controller": str(controller),
        "energy_spent": 2,
        "energy_remaining": int(energy_available) - 2,
        "exiled_card_id": str(library_top_card_id) if library_top_card_id is not None else None,
        "revoked_play_card_id": (
            str(previous_exiled_card_id) if previous_exiled_card_id is not None else None
        ),
        "persists_after_source_leaves": True,
        "follows_normal_timing_and_costs": True,
    }


def can_play_unstable_amulet_exiled_card(
    card_id: str,
    linked_exiled_card_id: str | None,
    *,
    is_still_exiled: bool,
) -> bool:
    """Return True iff ``card_id`` may still be played via Unstable Amulet."""
    if not is_still_exiled or linked_exiled_card_id is None:
        return False
    return str(card_id) == str(linked_exiled_card_id)


# ---------------------------------------------------------------------------
# 5. Vile Redeemer
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EldraziScionTokenSpec:
    """Definition of a 1/1 colorless Eldrazi Scion token from Vile Redeemer."""

    controller: str
    power: int = 1
    toughness: int = 1
    colors: tuple[str, ...] = ()
    types: tuple[str, ...] = ("creature",)
    subtypes: tuple[str, ...] = ("Eldrazi", "Scion")
    activated_ability_text: str = ELDRAZI_SCION_ABILITY_TEXT
    is_token: bool = True


def count_vile_redeemer_deaths(
    controller: str,
    death_events: Sequence[Mapping[str, Any]],
) -> int:
    """Count nontoken creatures that actually died under ``controller``'s control.

    Excludes tokens and creatures redirected away from the graveyard by a
    replacement effect. Includes creatures owned by other players that died
    under ``controller``'s control even if later moved out of the graveyard.
    """
    total = 0
    for ev in death_events:
        if str(ev.get("controller_at_death")) != str(controller):
            continue
        if not bool(ev.get("is_creature", False)):
            continue
        if bool(ev.get("is_token", False)):
            continue
        if not bool(ev.get("went_to_graveyard", False)):
            continue
        total += 1
    return total


def resolve_vile_redeemer_cast_trigger(
    controller: str,
    death_events: Sequence[Mapping[str, Any]],
    *,
    pay_c: bool,
) -> dict[str, Any]:
    """Resolve Vile Redeemer's cast trigger."""
    if not pay_c:
        return {"paid": False, "tokens": ()}
    count = count_vile_redeemer_deaths(controller, death_events)
    tokens = tuple(EldraziScionTokenSpec(controller=str(controller)) for _ in range(count))
    return {"paid": True, "tokens": tokens}


# ---------------------------------------------------------------------------
# 6. Wonderscape Sage
# ---------------------------------------------------------------------------


def land_has_nonbasic_land_type(last_known_land_subtypes: Sequence[str]) -> bool:
    """Return True iff the returned land had any nonbasic land type on the battlefield.

    Checks last-known subtypes on the battlefield (NOT whether the land card
    itself is nonbasic). E.g. a Forest with Omo's everything counter has
    nonbasic land types, and a Copy Land copying Urza's Cave has Urza's and Cave.
    """
    return any(str(st) not in BASIC_LAND_TYPES for st in last_known_land_subtypes if str(st))


def resolve_wonderscape_sage_activation(
    controller: str,
    returned_land: Mapping[str, Any],
    *,
    tapped: bool = False,
) -> dict[str, Any]:
    """Resolve Wonderscape Sage's {T}, bounce-land activation."""
    if tapped:
        raise ValueError("Wonderscape Sage must be untapped to activate")
    if str(returned_land.get("controller")) != str(controller):
        raise ValueError("Returned land must be controlled by the activating player")
    subtypes = tuple(returned_land.get("last_known_land_subtypes", ()))
    has_nonbasic_type = land_has_nonbasic_land_type(subtypes)
    return {
        "controller": str(controller),
        "returned_land_id": str(returned_land["object_id"]),
        "draw_count": 1,
        "discard_count": 0 if has_nonbasic_type else 1,
        "had_nonbasic_land_type": has_nonbasic_type,
    }


__all__ = [
    "AMULET_EXILE_PLAY_DEPS",
    "BASIC_LAND_TYPES",
    "CAP_AMULET_EXILE_PLAY",
    "CAP_NULLIFIER_PROCESS",
    "CAP_REDEEMER_SCIONS",
    "CAP_TWINS_ATTACK",
    "CAP_TWINS_BLOODTHIRST",
    "CAP_ULALEK_COPY",
    "CAP_WONDERSCAPE_BOUNCE_LOOT",
    "ELDRAZI_SCION_ABILITY_TEXT",
    "EldraziScionTokenSpec",
    "NULLIFIER_PROCESS_DEPS",
    "REDEEMER_SCIONS_DEPS",
    "TWINS_ATTACK_DEPS",
    "TWINS_BLOODTHIRST_DEPS",
    "ULALEK_COPY_DEPS",
    "WONDERSCAPE_BOUNCE_LOOT_DEPS",
    "apply_twins_of_discord_bloodthirst_layer",
    "can_play_unstable_amulet_exiled_card",
    "count_vile_redeemer_deaths",
    "effective_creature_mana_value",
    "land_has_nonbasic_land_type",
    "resolve_twins_of_discord_attack_trigger",
    "resolve_ulalek_copy_stack",
    "resolve_ulamogs_nullifier_etb",
    "resolve_unstable_amulet_activation",
    "resolve_vile_redeemer_cast_trigger",
    "resolve_wonderscape_sage_activation",
    "ulalek_should_trigger",
]
