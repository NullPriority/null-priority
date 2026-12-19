"""Shared-mechanic owners for the ``p2-b27-morph-disguise`` family.

Cards covered (6):
- Trail of Mystery ({1}{G} Enchantment) — reuses ``quorune.rules.turned_face_up_pump``
- Yedora, Grave Gardener ({4}{G} Legendary Creature — Treefolk Druid, 5/5)
- Hooded Hydra ({X}{G}{G} Creature — Snake Hydra, 0/0) — reuses ``quorune.morph``
- Ghastly Conscription ({5}{B}{B} Sorcery) — reuses ``quorune.manifest``
- Component Pouch ({3} Artifact)
- Clay Golem ({4} Artifact Creature — Golem, 4/4) — aligns with ``quorune.permanent_designations``

No forbidden/locked files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..manifest import MANIFEST_CAPABILITY, manifest_characteristics
from ..morph import (
    MORPH_CAPABILITY_ID,
    MORPH_CAST_METHOD,
    face_down_characteristics,
)
from ..util import stable_json_bytes
from .turned_face_up_pump import (
    TURNED_FACE_UP_PUMP_CAPABILITIES,
    TURNED_FACE_UP_PUMP_FIELD,
    TURNED_FACE_UP_PUMP_MECHANIC,
    bind_turned_face_up_pump,
    turned_face_up_pump_effect,
    turned_face_up_pump_node_capabilities,
    validate_turned_face_up_pump,
)

FAMILY_ID = "p2-b27-morph-disguise"

FAMILY_CARDS: tuple[str, ...] = (
    "Trail of Mystery",
    "Yedora, Grave Gardener",
    "Hooded Hydra",
    "Ghastly Conscription",
    "Component Pouch",
    "Clay Golem",
)

REUSED_OWNERS: dict[str, tuple[str, ...]] = {
    "Trail of Mystery": TURNED_FACE_UP_PUMP_CAPABILITIES,
    "Yedora, Grave Gardener": (MORPH_CAPABILITY_ID,),
    "Hooded Hydra": (MORPH_CAPABILITY_ID,),
    "Ghastly Conscription": (MANIFEST_CAPABILITY,),
    "Component Pouch": ("random.die.single_d20_draw",),
    "Clay Golem": ("permanent_designations.monstrosity_x",),
}

VALID_MANA_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")
BASIC_LAND_SUPERTYPE = "Basic"
BASIC_LAND_TYPES: frozenset[str] = frozenset({"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"})


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _resolve_die_roll(
    sides: int,
    natural_roll: int,
    *,
    modifier: int = 0,
    extra_rolls: Sequence[int] = (),
) -> dict[str, Any]:
    """Resolve a die roll (CR 706) with optional extra rolls (ignore lowest) and modifier.

    Per 2021-07-23 rulings:
    - Extra dice from effects like Pixie Guide / Barbarian Class ignore the lowest roll;
      the ignored rolls are discarded and only the kept natural roll is modified.
    - Anything referencing the "result" uses ``adjusted_result`` (after modifiers).
    """
    if type(sides) is not int or sides < 2:
        raise ValueError("sides must be an integer >= 2")
    if type(modifier) is not int:
        raise ValueError("modifier must be an int")
    candidates = [natural_roll, *extra_rolls]
    for roll in candidates:
        if type(roll) is not int or not (1 <= roll <= sides):
            raise ValueError(f"die roll {roll!r} out of bounds for d{sides}")
    kept_natural = max(candidates)
    adjusted = kept_natural + modifier
    return {
        "sides": sides,
        "natural_rolls_considered": tuple(candidates),
        "kept_natural": kept_natural,
        "modifier": modifier,
        "adjusted_result": adjusted,
    }


def _is_basic_land(card: Mapping[str, Any]) -> bool:
    type_line = str(card.get("type_line", ""))
    supertypes = {str(s) for s in card.get("supertypes", ())}
    card_types = {str(t) for t in card.get("card_types", ())}
    if "Basic" in supertypes and "Land" in card_types:
        return True
    parts = type_line.split()
    return "Basic" in parts and "Land" in parts


# ---------------------------------------------------------------------------
# Trail of Mystery ({1}{G} Enchantment)
# ---------------------------------------------------------------------------


def trail_of_mystery_turn_up_pump_spec() -> dict[str, Any]:
    """Return the canonical +2/+2 turned-face-up pump effect from ``turned_face_up_pump``."""
    return turned_face_up_pump_effect(2, 2)


def trail_of_mystery_etb_search_decision(
    *,
    source_controller: str,
    entering_controller: str,
    face_down: bool,
    is_creature: bool,
    library_cards: Sequence[Mapping[str, Any]],
    may_search: bool = True,
    chosen_basic_ref: str | None = None,
) -> dict[str, Any]:
    """Resolve Trail of Mystery's first trigger when a face-down creature enters.

    Oracle: "Whenever a face-down creature you control enters, you may search your
    library for a basic land card, reveal it, put it into your hand, then shuffle."
    """
    triggered = (
        source_controller == entering_controller
        and bool(face_down)
        and bool(is_creature)
    )
    if not triggered or not may_search:
        return {
            "triggered": triggered,
            "searched": False,
            "found_ref": None,
            "revealed": False,
            "shuffled": False,
            "reason": "not_triggered" if not triggered else "declined",
        }

    legal_basics = [c for c in library_cards if _is_basic_land(c)]
    legal_refs = [str(c.get("ref") or c.get("object_id") or "") for c in legal_basics]

    if chosen_basic_ref is not None:
        if chosen_basic_ref not in legal_refs:
            raise ValueError(f"chosen_basic_ref {chosen_basic_ref!r} is not a basic land in library")
        found_ref: str | None = chosen_basic_ref
    else:
        found_ref = None

    return {
        "triggered": True,
        "searched": True,
        "found_ref": found_ref,
        "revealed": found_ref is not None,
        "destination": "hand" if found_ref is not None else None,
        "shuffled": True,
        "legal_basic_refs": tuple(legal_refs),
    }


# ---------------------------------------------------------------------------
# Yedora, Grave Gardener ({4}{G} Legendary Creature — Treefolk Druid, 5/5)
# ---------------------------------------------------------------------------


def yedora_face_down_forest_characteristics() -> dict[str, Any]:
    """Return Yedora's face-down Forest land characteristics (2021-04-16 ruling).

    No name, no colors, only type Land, only subtype Forest, only ability "{T}: Add {G}."
    """
    return {
        "name": "",
        "mana_cost": "",
        "mana_value": 0,
        "supertypes": [],
        "card_types": ["Land"],
        "subtypes": ["Forest"],
        "colors": [],
        "abilities": ["{T}: Add {G}."],
        "power": None,
        "toughness": None,
        "face_down": True,
        "forest_land_overlay": True,
    }


def yedora_death_trigger_eligible(
    *,
    yedora_object_id: str,
    yedora_controller: str,
    dying_object_id: str,
    dying_controller: str,
    is_token: bool,
    is_creature: bool,
    from_zone: str = "battlefield",
    to_zone: str = "graveyard",
) -> bool:
    """Return True iff Yedora triggers for the given death event."""
    if dying_object_id == yedora_object_id:
        return False
    if is_token or not is_creature:
        return False
    if dying_controller != yedora_controller:
        return False
    if str(from_zone).strip().casefold() != "battlefield":
        return False
    if str(to_zone).strip().casefold() != "graveyard":
        return False
    return True


def resolve_yedora_return(
    *,
    yedora_object_id: str,
    yedora_controller: str,
    dying_card: Mapping[str, Any],
    may_return: bool = True,
    from_zone: str = "battlefield",
    to_zone: str = "graveyard",
) -> dict[str, Any]:
    """Resolve Yedora's trigger returning a nontoken creature face down as a Forest."""
    eligible = yedora_death_trigger_eligible(
        yedora_object_id=yedora_object_id,
        yedora_controller=yedora_controller,
        dying_object_id=str(dying_card.get("object_id", "")),
        dying_controller=str(dying_card.get("controller", "")),
        is_token=bool(dying_card.get("is_token", False)),
        is_creature=bool(dying_card.get("is_creature", False)),
        from_zone=from_zone,
        to_zone=to_zone,
    )
    if not eligible or not may_return:
        return {
            "triggered": eligible,
            "returned": False,
            "reason": "not_eligible" if not eligible else "declined",
        }
    owner = str(dying_card.get("owner") or dying_card.get("controller") or yedora_controller)
    morph_cost = dying_card.get("morph_cost")
    return {
        "triggered": True,
        "returned": True,
        "object_id": str(dying_card.get("object_id", "")),
        "controller": owner,
        "owner": owner,
        "zone": "battlefield",
        "face_down": True,
        "characteristics": yedora_face_down_forest_characteristics(),
        "has_morph": bool(morph_cost),
        "morph_cost": morph_cost,
        "printed_name": dying_card.get("name"),
        "printed_types": tuple(dying_card.get("card_types", ("Creature",))),
    }


def turn_up_yedora_forest(
    permanent: Mapping[str, Any],
    *,
    paid_morph_cost: bool = False,
) -> dict[str, Any]:
    """Turn a Yedora-created face-down Forest face up, expiring the Forest overlay.

    Per 2021-04-16 rulings:
    - If the card has morph, you can pay its morph cost to turn it face up.
    - When turned face up, the Forest land effect expires and printed characteristics return.
    """
    if not permanent.get("face_down"):
        raise ValueError("permanent is not face down")
    if paid_morph_cost and not permanent.get("has_morph"):
        raise ValueError("face-down permanent does not have morph")
    return {
        "object_id": permanent.get("object_id"),
        "face_down": False,
        "forest_land_overlay": False,
        "restored_name": permanent.get("printed_name"),
        "restored_types": tuple(permanent.get("printed_types", ())),
        "method": "morph" if paid_morph_cost else "other_effect",
    }


# ---------------------------------------------------------------------------
# Hooded Hydra ({X}{G}{G} Creature — Snake Hydra, 0/0)
# ---------------------------------------------------------------------------

HOODED_HYDRA_MORPH_COST = "{3}{G}{G}"
HOODED_HYDRA_FACE_DOWN_CAST_COST = "{3}"
HOODED_HYDRA_TURN_UP_COUNTERS = 5
HOODED_HYDRA_SNAKE_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Snake",
    "characteristics": {
        "type_line": "Token Creature — Snake",
        "power": "1",
        "toughness": "1",
        "colors": ["G"],
        "keywords": [],
    },
}


def hooded_hydra_face_down_characteristics() -> dict[str, Any]:
    """Return canonical face-down 2/2 colorless morph characteristics."""
    return dict(face_down_characteristics(MORPH_CAST_METHOD))


def hooded_hydra_etb_counters(announced_x: int) -> int:
    """Return the number of +1/+1 counters Hooded Hydra enters with."""
    if type(announced_x) is not int or announced_x < 0:
        raise ValueError("announced_x must be a non-negative integer")
    return announced_x


def hooded_hydra_turn_up_replacement(
    current_plus_one_counters: int,
    *,
    via_morph: bool = True,
) -> dict[str, Any]:
    """Apply Hooded Hydra's replacement ability when turned face up (2014-09-20 ruling).

    Adds five +1/+1 counters as a replacement effect (does NOT use the stack),
    whether turned face up via morph cost or by another effect.
    """
    if type(current_plus_one_counters) is not int or current_plus_one_counters < 0:
        raise ValueError("current_plus_one_counters must be a non-negative integer")
    return {
        "face_down": False,
        "uses_stack": False,
        "is_replacement": True,
        "via_morph": bool(via_morph),
        "counters_added": HOODED_HYDRA_TURN_UP_COUNTERS,
        "total_plus_one_counters": current_plus_one_counters + HOODED_HYDRA_TURN_UP_COUNTERS,
    }


def hooded_hydra_dies_snake_tokens(
    *,
    source_ref: str,
    controller: str,
    plus_one_counters_lki: int,
) -> dict[str, Any]:
    """Return the Snake token-creation payload when Hooded Hydra dies."""
    if type(plus_one_counters_lki) is not int or plus_one_counters_lki < 0:
        raise ValueError("plus_one_counters_lki must be a non-negative integer")
    return {
        "source_ref": source_ref,
        "controller": controller,
        "quantity": plus_one_counters_lki,
        "token": dict(HOODED_HYDRA_SNAKE_TOKEN_DEFINITION),
    }


# ---------------------------------------------------------------------------
# Ghastly Conscription ({5}{B}{B} Sorcery)
# ---------------------------------------------------------------------------


def resolve_ghastly_conscription(
    *,
    caster_seat: str,
    target_player: str,
    graveyard_cards: Sequence[Mapping[str, Any]],
    rng_seed: int,
) -> dict[str, Any]:
    """Exile all creature cards from target player's graveyard, shuffle, and manifest.

    Uses ``rng_seed`` for deterministic replay-safe shuffling. Preserves each card's
    owner while placing the manifested 2/2 permanents under ``caster_seat``'s control.
    """
    creatures = [c for c in graveyard_cards if bool(c.get("is_creature", False))]
    noncreatures = [c for c in graveyard_cards if not bool(c.get("is_creature", False))]

    rng = random.Random(rng_seed)
    exiled_pile = list(creatures)
    rng.shuffle(exiled_pile)

    manifested: list[dict[str, Any]] = []
    for idx, card in enumerate(exiled_pile):
        manifested.append({
            "slot": idx,
            "object_id": str(card.get("object_id", f"card-{idx}")),
            "owner": str(card.get("owner", target_player)),
            "controller": caster_seat,
            "zone": "battlefield",
            "face_down": True,
            "manifested": True,
            "has_abilities": True,
            "printed_name": card.get("name"),
            "printed_mana_cost": card.get("mana_cost", ""),
            "printed_is_creature": True,
            "morph_cost": card.get("morph_cost"),
            "characteristics": dict(manifest_characteristics()),
        })

    return {
        "caster_seat": caster_seat,
        "target_player": target_player,
        "exiled_count": len(exiled_pile),
        "remaining_in_graveyard": tuple(str(c.get("object_id", "")) for c in noncreatures),
        "manifested": tuple(manifested),
        "rng_seed": rng_seed,
        "capability": MANIFEST_CAPABILITY,
    }


def project_ghastly_conscription_for_viewer(
    manifested_permanent: Mapping[str, Any],
    viewer_seat: str,
) -> dict[str, Any]:
    """Project a manifested permanent respecting CR 708.5 hidden-information rules.

    The controller may look at their face-down permanent at any time.
    Opponents see only a nameless colorless 2/2 creature with no printed identity.
    """
    controller = str(manifested_permanent.get("controller", ""))
    base: dict[str, Any] = {
        "slot": manifested_permanent.get("slot"),
        "controller": controller,
        "owner": manifested_permanent.get("owner"),
        "face_down": True,
        "manifested": True,
        "characteristics": dict(manifest_characteristics()),
    }
    if viewer_seat == controller:
        base["printed_name"] = manifested_permanent.get("printed_name")
        base["printed_mana_cost"] = manifested_permanent.get("printed_mana_cost")
        base["printed_is_creature"] = bool(manifested_permanent.get("printed_is_creature", False))
        base["morph_cost"] = manifested_permanent.get("morph_cost")
        base["can_inspect"] = True
    else:
        base["can_inspect"] = False
    return base


def can_turn_up_manifested_card(manifested_permanent: Mapping[str, Any]) -> dict[str, Any]:
    """Check whether a manifested permanent can be turned face up (2014-11-24 ruling).

    - Creature cards may ALWAYS be turned face up for their printed mana cost,
      even if they lost abilities while face down.
    - Cards with morph may also be turned face up for their morph cost.
    - Noncreature cards cannot turn up via manifest (if forced, they reveal and stay face down).
    """
    if not manifested_permanent.get("face_down") or not manifested_permanent.get("manifested"):
        return {"can_turn_up": False, "methods": (), "reveal_only": False}
    methods: list[str] = []
    is_creature = bool(manifested_permanent.get("printed_is_creature", False))
    if is_creature:
        methods.append("mana_cost")
    if manifested_permanent.get("morph_cost") and manifested_permanent.get("has_abilities", True):
        methods.append("morph")
    return {
        "can_turn_up": bool(methods),
        "methods": tuple(methods),
        "reveal_only": not is_creature and not methods,
    }


# ---------------------------------------------------------------------------
# Component Pouch ({3} Artifact)
# ---------------------------------------------------------------------------


def resolve_component_pouch_mana(
    *,
    source_ref: str,
    tapped: bool,
    component_counters: int,
    chosen_colors: Sequence[str],
) -> dict[str, Any]:
    """Resolve '{T}, Remove a component counter: Add two mana of different colors.'"""
    if tapped:
        raise ValueError("Component Pouch is already tapped")
    if type(component_counters) is not int or component_counters < 1:
        raise ValueError("Component Pouch requires at least 1 component counter")
    if len(chosen_colors) != 2:
        raise ValueError("must choose exactly two mana colors")
    c1, c2 = str(chosen_colors[0]), str(chosen_colors[1])
    if c1 not in VALID_MANA_COLORS or c2 not in VALID_MANA_COLORS:
        raise ValueError(f"invalid mana colors: {chosen_colors!r}")
    if c1 == c2:
        raise ValueError("the two mana colors must be different")
    return {
        "source_ref": source_ref,
        "tapped": True,
        "component_counters_after": component_counters - 1,
        "mana_added": (c1, c2),
    }


def resolve_component_pouch_roll(
    *,
    source_ref: str,
    tapped: bool,
    component_counters: int,
    natural_roll: int,
    modifier: int = 0,
    extra_rolls: Sequence[int] = (),
) -> dict[str, Any]:
    """Resolve Component Pouch's '{T}: Roll a d20.' results table.

    1—9  | Put a component counter on this artifact.
    10—20 | Put two component counters on this artifact.
    """
    if tapped:
        raise ValueError("Component Pouch is already tapped")
    if type(component_counters) is not int or component_counters < 0:
        raise ValueError("component_counters must be a non-negative integer")
    roll_info = _resolve_die_roll(20, natural_roll, modifier=modifier, extra_rolls=extra_rolls)
    result = roll_info["adjusted_result"]
    if result >= 10:
        added = 2
    elif result >= 1:
        added = 1
    else:
        added = 0
    return {
        "source_ref": source_ref,
        "tapped": True,
        "roll": roll_info,
        "counters_added": added,
        "component_counters_after": component_counters + added,
    }


# ---------------------------------------------------------------------------
# Clay Golem ({4} Artifact Creature — Golem, 4/4)
# ---------------------------------------------------------------------------


def activate_clay_golem_monstrosity(
    *,
    source_ref: str,
    mana_paid: int,
    natural_roll: int,
    modifier: int = 0,
    extra_rolls: Sequence[int] = (),
    already_monstrous: bool = False,
) -> dict[str, Any]:
    """Activate Clay Golem's '{6}, Roll a d8: Monstrosity X, where X is the result.'

    Per 2021-07-23 rulings:
    - Rolling the d8 is part of the activation cost.
    - May be activated even if Clay Golem is already monstrous (still rolls the die).
    """
    if type(mana_paid) is not int or mana_paid < 6:
        raise ValueError("Clay Golem monstrosity activation requires {6}")
    roll_info = _resolve_die_roll(8, natural_roll, modifier=modifier, extra_rolls=extra_rolls)
    rolled_x = max(0, roll_info["adjusted_result"])
    return {
        "source_ref": source_ref,
        "mana_paid": mana_paid,
        "roll": roll_info,
        "rolled_x": rolled_x,
        "activated_while_monstrous": bool(already_monstrous),
        "die_rolled_as_cost": True,
    }


def resolve_clay_golem_monstrosity(
    *,
    source_ref: str,
    rolled_x: int,
    on_battlefield: bool,
    is_monstrous: bool,
    current_plus_one_counters: int,
    previous_monstrous_value: int | None = None,
) -> dict[str, Any]:
    """Resolve Clay Golem's monstrosity ability on the stack (CR 701.37).

    If not on the battlefield or already monstrous, nothing happens and Berserk
    does NOT trigger.
    """
    if type(rolled_x) is not int or rolled_x < 0:
        raise ValueError("rolled_x must be a non-negative integer")
    if type(current_plus_one_counters) is not int or current_plus_one_counters < 0:
        raise ValueError("current_plus_one_counters must be a non-negative integer")
    if not on_battlefield or is_monstrous:
        return {
            "source_ref": source_ref,
            "became_monstrous": False,
            "is_monstrous": bool(is_monstrous),
            "monstrous_value": previous_monstrous_value,
            "counters_added": 0,
            "total_plus_one_counters": current_plus_one_counters,
            "berserk_triggered": False,
        }
    return {
        "source_ref": source_ref,
        "became_monstrous": True,
        "is_monstrous": True,
        "monstrous_value": rolled_x,
        "counters_added": rolled_x,
        "total_plus_one_counters": current_plus_one_counters + rolled_x,
        "berserk_triggered": True,
    }


def resolve_clay_golem_berserk(
    *,
    target_ref: str,
    target_on_battlefield: bool,
    target_indestructible: bool = False,
) -> dict[str, Any]:
    """Resolve Clay Golem's 'Berserk — When this creature becomes monstrous, destroy target permanent.'"""
    if not target_on_battlefield:
        return {"target_ref": target_ref, "destroyed": False, "reason": "illegal_target"}
    if target_indestructible:
        return {"target_ref": target_ref, "destroyed": False, "reason": "indestructible"}
    return {"target_ref": target_ref, "destroyed": True, "reason": None}


__all__ = [
    "FAMILY_CARDS",
    "FAMILY_ID",
    "HOODED_HYDRA_FACE_DOWN_CAST_COST",
    "HOODED_HYDRA_MORPH_COST",
    "HOODED_HYDRA_SNAKE_TOKEN_DEFINITION",
    "HOODED_HYDRA_TURN_UP_COUNTERS",
    "REUSED_OWNERS",
    "TURNED_FACE_UP_PUMP_CAPABILITIES",
    "TURNED_FACE_UP_PUMP_FIELD",
    "TURNED_FACE_UP_PUMP_MECHANIC",
    "VALID_MANA_COLORS",
    "activate_clay_golem_monstrosity",
    "bind_turned_face_up_pump",
    "can_turn_up_manifested_card",
    "hooded_hydra_dies_snake_tokens",
    "hooded_hydra_etb_counters",
    "hooded_hydra_face_down_characteristics",
    "hooded_hydra_turn_up_replacement",
    "project_ghastly_conscription_for_viewer",
    "resolve_clay_golem_berserk",
    "resolve_clay_golem_monstrosity",
    "resolve_component_pouch_mana",
    "resolve_component_pouch_roll",
    "resolve_ghastly_conscription",
    "resolve_yedora_return",
    "state_replay_hash",
    "trail_of_mystery_etb_search_decision",
    "trail_of_mystery_turn_up_pump_spec",
    "turn_up_yedora_forest",
    "turned_face_up_pump_effect",
    "turned_face_up_pump_node_capabilities",
    "validate_turned_face_up_pump",
    "yedora_death_trigger_eligible",
    "yedora_face_down_forest_characteristics",
]
