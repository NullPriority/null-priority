"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-72``.

Cards covered:
1. Finale of Promise — Cast up to one target instant and/or up to one target
   sorcery card (MV <= X) from your graveyard without paying mana costs; exile
   instead of graveyard; if X >= 10, copy each cast spell twice on the stack.
2. Forger's Foundry — {T}: Add {U} with a delayed trigger allowing you to exile
   an instant/sorcery spell (MV <= 3) spent with that mana instead of graveyard;
   {3}{U}{U}, {T}: Sorcery-speed free-cast any number of linked exiled cards.
3. Gonti, Canny Acquisitor — Foreign spells you cast cost {1} less; combat damage
   trigger looks at and exiles the top card of each damaged player's library face
   down with indefinite play permission and mana of any type.
4. Graywater's Fixer — While on the battlefield, each outlaw creature card in
   your graveyard has encore {X} where X is its mana value.
5. Hazezon, Shaper of Sand — Preserves Desertwalk; lets you play Desert lands
   from your graveyard (normal timing/land-play limits, no graveyard abilities);
   whenever a Desert you control enters, creates two 1/1 RGW Sand Warriors.
6. Heartless Conscription — Exiles all creatures (granting play permission with
   mana of any type while exiled, following normal timing/costs) and exiles
   itself on resolution.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

# Capability IDs
CAP_FINALE_OF_PROMISE = "spell.cast_graveyard_instant_sorcery_mv_x_exile_copy"
CAP_FORGERS_FOUNDRY = "artifact.mana_exile_low_mv_spell_and_linked_free_cast"
CAP_GONTI_CANNY_ACQUISITOR = "creature.foreign_spell_discount_and_combat_exile_play"
CAP_GRAYWATERS_FIXER = "static.graveyard_outlaw_creatures_gain_encore_mv"
CAP_HAZEZON_SHAPER_OF_SAND = "creature.graveyard_desert_play_and_etb_tokens"
CAP_HEARTLESS_CONSCRIPTION = "spell.exile_all_creatures_play_any_mana_exile_self"

FINALE_OF_PROMISE_DEPS = (
    CAP_FINALE_OF_PROMISE,
    "copy.card.retained_snapshot",
    "zone.return.own_graveyard_choice",
)
FORGERS_FOUNDRY_DEPS = (
    CAP_FORGERS_FOUNDRY,
    "activation.mana_cost.fixed_complex",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
GONTI_CANNY_ACQUISITOR_DEPS = (
    CAP_GONTI_CANNY_ACQUISITOR,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
GRAYWATERS_FIXER_DEPS = (
    CAP_GRAYWATERS_FIXER,
    "activation.graveyard_copy_keyword.fixed_mana",
    "token.creation.fixed_definition",
)
HAZEZON_SHAPER_OF_SAND_DEPS = (
    CAP_HAZEZON_SHAPER_OF_SAND,
    "land.play.from_own_graveyard",
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
HEARTLESS_CONSCRIPTION_DEPS = (
    CAP_HEARTLESS_CONSCRIPTION,
    "trigger.event.normalized_zone_change",
)

OUTLAW_CREATURE_TYPES: frozenset[str] = frozenset(
    {"Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"}
)


def _types_lower(card: Mapping[str, Any]) -> set[str]:
    return {str(t).casefold() for t in card.get("types", ())}


def _subtypes_lower(card: Mapping[str, Any]) -> set[str]:
    return {str(t).casefold() for t in card.get("subtypes", ())}


# ---------------------------------------------------------------------------
# 1. Finale of Promise
# ---------------------------------------------------------------------------


def resolve_finale_of_promise(
    *,
    x_value: int,
    instant_target: Mapping[str, Any] | None = None,
    sorcery_target: Mapping[str, Any] | None = None,
    cast_order: Sequence[str] = ("instant", "sorcery"),
    copy_order: Sequence[str] | None = None,
    additional_costs_paid: Mapping[str, Sequence[str]] | None = None,
    alternative_cost_requested: bool = False,
) -> dict[str, Any]:
    """Resolve Finale of Promise (CR 107.3a, 107.3b, 118.9, 608.2g, 614.1a, 707.10).

    Casts up to one target instant and/or up to one target sorcery (MV <= X)
    from your graveyard without paying their mana costs. Each spell cast this
    way is exiled instead of put into your graveyard. If X >= 10, copies each
    cast spell twice on the stack (not cast; no cast triggers).
    """
    x = int(x_value)
    if x < 0:
        raise ValueError("x_value must be non-negative")
    if alternative_cost_requested:
        raise ValueError("Cannot pay alternative costs when casting without paying mana cost")

    targets_by_slot: dict[str, Mapping[str, Any]] = {}
    if instant_target is not None:
        if "instant" not in _types_lower(instant_target):
            raise ValueError("instant_target must have card type Instant")
        if int(instant_target.get("mana_value", 0)) > x:
            raise ValueError("instant_target mana value exceeds X")
        targets_by_slot["instant"] = instant_target
    if sorcery_target is not None:
        if "sorcery" not in _types_lower(sorcery_target):
            raise ValueError("sorcery_target must have card type Sorcery")
        if int(sorcery_target.get("mana_value", 0)) > x:
            raise ValueError("sorcery_target mana value exceeds X")
        targets_by_slot["sorcery"] = sorcery_target

    paid_map = additional_costs_paid or {}
    cast_spells: list[dict[str, Any]] = []
    seen_card_ids: set[str] = set()
    skipped_already_cast: list[str] = []

    for slot in cast_order:
        card = targets_by_slot.get(slot)
        if card is None:
            continue
        card_id = str(card["id"])
        if card_id in seen_card_ids:
            # Split card targeted as both instant and sorcery can only be cast once.
            skipped_already_cast.append(card_id)
            continue
        seen_card_ids.add(card_id)

        paid = list(paid_map.get(card_id, ()))
        mandatory = card.get("mandatory_additional_cost")
        if mandatory and mandatory not in paid:
            raise ValueError(f"Mandatory additional cost {mandatory!r} must be paid for {card_id!r}")

        cast_spells.append(
            {
                "id": card_id,
                "name": str(card.get("name", card_id)),
                "slot": slot,
                "is_cast": True,
                "triggers_cast_abilities": True,
                "without_paying_mana_cost": True,
                "chosen_x": 0 if card.get("has_x_in_mana_cost") else None,
                "additional_costs_paid": paid,
                "modal_choices": list(card.get("modal_choices", ())),
                "damage_division": dict(card.get("damage_division", {})),
                "exile_instead_of_graveyard": True,
                "can_choose_new_targets": False,
            }
        )

    copies: list[dict[str, Any]] = []
    if x >= 10:
        ordered_sources = list(cast_spells)
        if copy_order is not None:
            by_id = {sp["id"]: sp for sp in cast_spells}
            ordered_sources = [by_id[str(cid)] for cid in copy_order if str(cid) in by_id]
        for sp in ordered_sources:
            for copy_idx in (1, 2):
                copies.append(
                    {
                        "source_id": sp["id"],
                        "name": sp["name"],
                        "copy_index": copy_idx,
                        "is_cast": False,
                        "triggers_cast_abilities": False,
                        "can_pay_additional_costs": False,
                        "copied_additional_costs_paid": list(sp["additional_costs_paid"]),
                        "modal_choices": list(sp["modal_choices"]),
                        "damage_division_locked": bool(sp["damage_division"]),
                        "can_choose_new_targets": True,
                    }
                )

    # Stack order: bottom = first cast, top = last copy (copies resolve before originals).
    stack_top_to_bottom = [c for c in reversed(copies)] + [s for s in reversed(cast_spells)]
    return {
        "x_value": x,
        "cast_spells": cast_spells,
        "skipped_already_cast": skipped_already_cast,
        "copies": copies,
        "stack_top_to_bottom": stack_top_to_bottom,
    }


# ---------------------------------------------------------------------------
# 2. Forger's Foundry
# ---------------------------------------------------------------------------


def resolve_forgers_foundry_mana_spend(
    *,
    source_id: str,
    source_still_on_battlefield: bool,
    spell: Mapping[str, Any],
    chosen_x: int = 0,
    choose_exile: bool = True,
) -> dict[str, Any]:
    """Resolve Forger's Foundry's delayed trigger when its {U} mana is spent (CR 603.7, 605.3b)."""
    if not source_id:
        raise ValueError("source_id must be a non-empty string")
    x = max(0, int(chosen_x))
    types = _types_lower(spell)
    is_instant_or_sorcery = "instant" in types or "sorcery" in types
    base_mv = int(spell.get("base_mana_value", spell.get("mana_value", 0)))
    effective_mv = base_mv + (x if spell.get("has_x_in_mana_cost") else 0)
    delayed_triggered = is_instant_or_sorcery and effective_mv <= 3
    exiled = bool(delayed_triggered and choose_exile)
    return {
        "source_id": source_id,
        "source_still_on_battlefield": bool(source_still_on_battlefield),
        "can_spend_on_anything": True,
        "spell_id": str(spell["id"]),
        "effective_mana_value": effective_mv,
        "delayed_triggered": delayed_triggered,
        "exiled_linked": exiled,
        "linked_source_id": source_id if exiled else None,
        "destination": "exile" if exiled else "graveyard",
    }


def resolve_forgers_foundry_free_cast(
    *,
    source_id: str,
    exiled_cards: Sequence[Mapping[str, Any]],
    chosen_ids: Sequence[str],
    is_sorcery_speed: bool = True,
    additional_costs_paid: Mapping[str, Sequence[str]] | None = None,
    alternative_cost_requested: bool = False,
    timing_restrictions_met: Mapping[str, bool] | None = None,
) -> dict[str, Any]:
    """Resolve Forger's Foundry's {3}{U}{U}, {T} ability (CR 107.3b, 118.9, 602.5d, 607.2a)."""
    if not is_sorcery_speed:
        raise ValueError("Forger's Foundry's second ability can only be activated as a sorcery")
    if alternative_cost_requested:
        raise ValueError("Cannot pay alternative costs when casting without paying mana cost")

    linked = {
        str(c["id"]): c
        for c in exiled_cards
        if c.get("linked_source_id") == source_id
    }
    paid_map = additional_costs_paid or {}
    restriction_map = timing_restrictions_met or {}

    cast_sequence: list[dict[str, Any]] = []
    remaining: list[str] = []
    for raw_id in chosen_ids:
        cid = str(raw_id)
        if cid not in linked:
            raise ValueError(f"Card {cid!r} is not exiled with {source_id!r}")
        card = linked[cid]
        if not restriction_map.get(cid, True):
            raise ValueError(f"Non-type timing restriction not met for {cid!r}")
        paid = list(paid_map.get(cid, ()))
        mandatory = card.get("mandatory_additional_cost")
        if mandatory and mandatory not in paid:
            raise ValueError(f"Mandatory additional cost {mandatory!r} must be paid for {cid!r}")
        cast_sequence.append(
            {
                "id": cid,
                "name": str(card.get("name", cid)),
                "without_paying_mana_cost": True,
                "chosen_x": 0 if card.get("has_x_in_mana_cost") else None,
                "ignores_type_timing": True,
                "additional_costs_paid": paid,
            }
        )

    cast_ids = {c["id"] for c in cast_sequence}
    for cid in linked:
        if cid not in cast_ids:
            remaining.append(cid)

    return {
        "source_id": source_id,
        "cast_sequence": cast_sequence,
        "stack_top_to_bottom": list(reversed(cast_sequence)),
        "remaining_exiled_ids": remaining,
    }


# ---------------------------------------------------------------------------
# 3. Gonti, Canny Acquisitor
# ---------------------------------------------------------------------------


def gonti_spell_cost_reduction(
    *,
    controller: str,
    spell_owner: str,
    generic_cost: int,
) -> dict[str, Any]:
    """Compute Gonti's static {1} cost reduction for spells you cast but don't own (CR 601.2f)."""
    base = max(0, int(generic_cost))
    applies = bool(controller and spell_owner and controller != spell_owner)
    reduction = 1 if applies and base > 0 else 0
    return {
        "applies": applies,
        "reduction": reduction,
        "resulting_generic_cost": base - reduction,
    }


def resolve_gonti_combat_damage_exile(
    *,
    controller: str,
    damaged_player: str,
    library_top_cards: Sequence[Mapping[str, Any]],
    existing_exile: Sequence[Mapping[str, Any]] = (),
    controller_left_game: bool = False,
    play_card_id: str | None = None,
    is_main_phase: bool = True,
    stack_empty: bool = True,
    land_plays_remaining: int = 1,
) -> dict[str, Any]:
    """Resolve Gonti's combat damage trigger and exile play permissions (CR 406.3, 510.3a, 800.4a)."""
    exile = [dict(c) for c in existing_exile]
    exiled_now: dict[str, Any] | None = None
    if library_top_cards:
        top = dict(library_top_cards[0])
        exiled_now = {
            "id": str(top["id"]),
            "name": str(top.get("name", top["id"])),
            "owner": damaged_player,
            "types": list(top.get("types", ())),
            "face_down": True,
            "permission_owner": controller,
            "may_look": [controller] if not controller_left_game else [],
            "may_play": not controller_left_game,
            "mana_of_any_type": True,
            "requires_full_cost": True,
        }
        exile.append(exiled_now)

    if controller_left_game:
        for entry in exile:
            if entry.get("permission_owner") == controller:
                entry["face_down"] = True
                entry["may_look"] = []
                entry["may_play"] = False

    played: dict[str, Any] | None = None
    if play_card_id is not None:
        target = next((c for c in exile if c["id"] == str(play_card_id)), None)
        if target is None:
            raise ValueError(f"Exiled card {play_card_id!r} not found")
        if controller_left_game or not target.get("may_play"):
            raise ValueError("Cannot play exiled card after permission owner left the game")
        types = _types_lower(target)
        is_land = "land" in types
        if is_land:
            if not (is_main_phase and stack_empty and land_plays_remaining > 0):
                raise ValueError("Exiled land can only be played with normal land timing")
        elif "instant" not in types and not (is_main_phase and stack_empty):
            raise ValueError("Non-instant exiled spell requires sorcery timing")
        played = {
            "id": target["id"],
            "name": target["name"],
            "played_by": controller,
            "is_land": is_land,
            "paid_full_cost": True,
            "mana_of_any_type": not is_land,
            "left_exile": True,
        }
        exile = [c for c in exile if c["id"] != target["id"]]

    return {
        "damaged_player": damaged_player,
        "exiled_now": exiled_now,
        "exile": exile,
        "played": played,
    }


# ---------------------------------------------------------------------------
# 4. Graywater's Fixer
# ---------------------------------------------------------------------------


def is_outlaw_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has at least one outlaw creature subtype (CR 700.12)."""
    subtypes = {str(s) for s in card.get("subtypes", ())}
    return bool(subtypes & OUTLAW_CREATURE_TYPES)


def graywaters_fixer_encore_cost(
    *,
    card: Mapping[str, Any],
    source_on_battlefield: bool = True,
    source_id: str | None = None,
) -> dict[str, Any]:
    """Compute whether Graywater's Fixer grants encore {X} to a graveyard card (CR 702.141a)."""
    if not source_on_battlefield:
        return {"has_encore": False, "encore_cost": None}
    if source_id is not None and str(card.get("id")) == str(source_id):
        return {"has_encore": False, "encore_cost": None}
    is_creature = "creature" in _types_lower(card)
    if not (is_creature and is_outlaw_card(card)):
        return {"has_encore": False, "encore_cost": None}
    # {X} in mana cost is 0 when determining mana value in the graveyard.
    mv = int(card.get("mana_value", 0))
    return {"has_encore": True, "encore_cost": mv}


def resolve_graywaters_fixer_encore_activation(
    *,
    controller: str,
    card: Mapping[str, Any],
    active_opponents: Sequence[str],
    is_sorcery_speed: bool = True,
    source_on_battlefield: bool = True,
    source_id: str | None = None,
    token_controllers_at_end_step: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Resolve activating encore granted by Graywater's Fixer (CR 702.141a, 800.4a)."""
    if not is_sorcery_speed:
        raise ValueError("Encore can only be activated as a sorcery")
    info = graywaters_fixer_encore_cost(
        card=card,
        source_on_battlefield=source_on_battlefield,
        source_id=source_id,
    )
    if not info["has_encore"]:
        raise ValueError("Card does not have encore from Graywater's Fixer")

    cid = str(card["id"])
    ctrl_map = token_controllers_at_end_step or {}
    tokens: list[dict[str, Any]] = []
    sacrificed_at_end_step: list[str] = []
    retained_at_end_step: list[str] = []

    for opp in active_opponents:
        token_id = f"{cid}-encore-token-{opp}"
        end_ctrl = ctrl_map.get(token_id, controller)
        tokens.append(
            {
                "id": token_id,
                "name": str(card.get("name", cid)),
                "controller": controller,
                "is_token": True,
                "has_haste": True,
                "must_attack_opponent": opp,
                "copies_printed_characteristics_only": True,
                "forced_to_pay_attack_cost": False,
            }
        )
        if end_ctrl == controller:
            sacrificed_at_end_step.append(token_id)
        else:
            retained_at_end_step.append(token_id)

    return {
        "exiled_as_cost": cid,
        "encore_cost_paid": info["encore_cost"],
        "tokens": tokens,
        "sacrificed_at_end_step": sacrificed_at_end_step,
        "retained_at_end_step": retained_at_end_step,
    }


# ---------------------------------------------------------------------------
# 5. Hazezon, Shaper of Sand
# ---------------------------------------------------------------------------


def hazezon_can_play_from_graveyard(
    *,
    card: Mapping[str, Any],
    is_main_phase: bool,
    stack_empty: bool,
    has_priority: bool,
    land_plays_remaining: int,
    is_activating_ability: bool = False,
) -> dict[str, Any]:
    """Check whether Hazezon allows playing a Desert land card from graveyard (CR 305.1, 305.2a)."""
    if is_activating_ability:
        return {"allowed": False, "reason": "graveyard_abilities_not_granted"}
    is_desert_land = "land" in _types_lower(card) and "desert" in _subtypes_lower(card)
    if not is_desert_land:
        return {"allowed": False, "reason": "not_desert_land"}
    if not (is_main_phase and stack_empty and has_priority):
        return {"allowed": False, "reason": "normal_land_timing_required"}
    if int(land_plays_remaining) <= 0:
        return {"allowed": False, "reason": "no_land_plays_remaining"}
    return {"allowed": True, "reason": "desert_land_from_graveyard"}


def resolve_hazezon_desert_enters(
    *,
    controller: str,
    entering_permanent: Mapping[str, Any],
) -> dict[str, Any]:
    """Resolve Hazezon's triggered ability when a Desert you control enters (CR 111.10, 603.2)."""
    triggered = (
        entering_permanent.get("controller") == controller
        and "desert" in _subtypes_lower(entering_permanent)
    )
    tokens: list[dict[str, Any]] = []
    if triggered:
        for idx in (1, 2):
            tokens.append(
                {
                    "id": f"sand-warrior-{idx}",
                    "name": "Sand Warrior",
                    "controller": controller,
                    "is_token": True,
                    "power": 1,
                    "toughness": 1,
                    "colors": ("R", "G", "W"),
                    "types": ("Creature",),
                    "subtypes": ("Sand", "Warrior"),
                }
            )
    return {"triggered": triggered, "tokens": tokens}


# ---------------------------------------------------------------------------
# 6. Heartless Conscription
# ---------------------------------------------------------------------------


def resolve_heartless_conscription(
    *,
    controller: str,
    battlefield_permanents: Iterable[Mapping[str, Any]],
    spell_id: str = "heartless-conscription",
) -> dict[str, Any]:
    """Resolve Heartless Conscription (CR 305.1, 406.5, 601.3, 608.2h, 608.3)."""
    exiled_cards: list[dict[str, Any]] = []
    remaining_permanents: list[dict[str, Any]] = []
    ceasing_tokens: list[str] = []

    for perm in battlefield_permanents:
        if "creature" in _types_lower(perm):
            if perm.get("is_token"):
                ceasing_tokens.append(str(perm["id"]))
                continue
            is_land = "land" in _types_lower(perm)
            exiled_cards.append(
                {
                    "id": str(perm["id"]),
                    "name": str(perm.get("name", perm["id"])),
                    "owner": perm.get("owner"),
                    "types": list(perm.get("types", ())),
                    "is_land": is_land,
                    "permission_owner": controller,
                    "may_play": True,
                    "mana_of_any_type": not is_land,
                    "requires_full_cost": True,
                    "normal_timing_rules": True,
                }
            )
        else:
            remaining_permanents.append(dict(perm))

    return {
        "controller": controller,
        "spell_id": spell_id,
        "self_destination": "exile",
        "exiled_cards": exiled_cards,
        "ceasing_tokens": ceasing_tokens,
        "remaining_permanents": remaining_permanents,
    }


__all__ = [
    "CAP_FINALE_OF_PROMISE",
    "CAP_FORGERS_FOUNDRY",
    "CAP_GONTI_CANNY_ACQUISITOR",
    "CAP_GRAYWATERS_FIXER",
    "CAP_HAZEZON_SHAPER_OF_SAND",
    "CAP_HEARTLESS_CONSCRIPTION",
    "FINALE_OF_PROMISE_DEPS",
    "FORGERS_FOUNDRY_DEPS",
    "GONTI_CANNY_ACQUISITOR_DEPS",
    "GRAYWATERS_FIXER_DEPS",
    "HAZEZON_SHAPER_OF_SAND_DEPS",
    "HEARTLESS_CONSCRIPTION_DEPS",
    "OUTLAW_CREATURE_TYPES",
    "gonti_spell_cost_reduction",
    "graywaters_fixer_encore_cost",
    "hazezon_can_play_from_graveyard",
    "is_outlaw_card",
    "resolve_finale_of_promise",
    "resolve_forgers_foundry_free_cast",
    "resolve_forgers_foundry_mana_spend",
    "resolve_gonti_combat_damage_exile",
    "resolve_graywaters_fixer_encore_activation",
    "resolve_hazezon_desert_enters",
    "resolve_heartless_conscription",
]
