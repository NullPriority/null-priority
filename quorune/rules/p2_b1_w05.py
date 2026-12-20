"""Stage A rules helpers for bundle ``p2-b1-11`` (worker ``p2-w05``).

Cards covered:
- Shaun, Father of Synths
- The Motherlode, Excavator
- Duskana, the Rage Mother
- Hot Pursuit
- Veiled Ascension
- Admiral Brass, Unsinkable

Reuses canonical helpers from ``quorune.rules.p2_common``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .p2_common import (
    apnap_order,
    card_subtypes,
    has_subtype,
    is_creature,
    is_land,
    non_empty_str,
    primary_types,
    require_nonneg_int,
    state_replay_hash,
)

FAMILY_ID = "p2-b1-11"
FAMILY_CARDS: tuple[str, ...] = (
    "Shaun, Father of Synths",
    "The Motherlode, Excavator",
    "Duskana, the Rage Mother",
    "Hot Pursuit",
    "Veiled Ascension",
    "Admiral Brass, Unsinkable",
)

__all__ = [
    "FAMILY_CARDS",
    "FAMILY_ID",
    "apply_hot_pursuit_etb",
    "build_admiral_brass_reanimation_spec",
    "build_shaun_synth_token",
    "cloak_face_down_profile",
    "count_duskana_draw",
    "count_nonbasic_lands_controlled",
    "hot_pursuit_combat_condition_met",
    "is_base_2_2_creature",
    "is_valid_admiral_brass_target",
    "is_valid_shaun_copy_target",
    "resolve_duskana_attack_pump",
    "resolve_motherlode_attack_payment",
    "resolve_motherlode_etb_energy",
    "select_face_down_creatures_controlled",
    "select_hot_pursuit_theft_targets",
    "select_synth_tokens_to_exile",
    "should_enter_with_flying_counter",
    "state_replay_hash",
    # Stage B real runtime wiring exports (p2-sb-06)
    "ADMIRAL_BRASS_CAPABILITY",
    "ADMIRAL_BRASS_HANDLER_ID",
    "ADMIRAL_BRASS_NAME",
    "ADMIRAL_BRASS_OP",
    "ADMIRAL_BRASS_ORACLE_ID",
    "ADMIRAL_BRASS_RUNTIME_DEPS",
    "ADMIRAL_BRASS_TEMPLATE_ID",
    "MOTHERLODE_ATTACK_CAPABILITY",
    "MOTHERLODE_ATTACK_HANDLER_ID",
    "MOTHERLODE_ATTACK_OP",
    "MOTHERLODE_ATTACK_RUNTIME_DEPS",
    "MOTHERLODE_ATTACK_TEMPLATE_ID",
    "MOTHERLODE_ETB_CAPABILITY",
    "MOTHERLODE_ETB_HANDLER_ID",
    "MOTHERLODE_ETB_OP",
    "MOTHERLODE_ETB_RUNTIME_DEPS",
    "MOTHERLODE_ETB_TEMPLATE_ID",
    "MOTHERLODE_NAME",
    "MOTHERLODE_ORACLE_ID",
    "MOTHERLODE_REFLEXIVE_RESOLVE_HANDLER_ID",
    "MOTHERLODE_REFLEXIVE_RESOLVE_OP",
    "MOTHERLODE_REFLEXIVE_TARGET_HANDLER_ID",
    "MOTHERLODE_REFLEXIVE_TARGET_OP",
    "P2_SB_06_ORACLE_IDS",
    "SHAUN_ATTACK_CAPABILITY",
    "SHAUN_ATTACK_DEST_HANDLER_ID",
    "SHAUN_ATTACK_DEST_OP",
    "SHAUN_ATTACK_HANDLER_ID",
    "SHAUN_ATTACK_OP",
    "SHAUN_ATTACK_RUNTIME_DEPS",
    "SHAUN_ATTACK_TEMPLATE_ID",
    "SHAUN_LTB_CAPABILITY",
    "SHAUN_LTB_HANDLER_ID",
    "SHAUN_LTB_OP",
    "SHAUN_LTB_RUNTIME_DEPS",
    "SHAUN_LTB_TEMPLATE_ID",
    "SHAUN_NAME",
    "SHAUN_ORACLE_ID",
    "bind_admiral_brass_reanimate",
    "bind_motherlode_attack_reflexive",
    "bind_motherlode_etb_energy",
    "bind_motherlode_reflexive_resolve",
    "bind_shaun_attack_copy",
    "bind_shaun_ltb_exile_synths",
]


def _is_basic_land(perm: Mapping[str, Any]) -> bool:
    return is_land(perm) and "basic" in primary_types(perm)


def is_valid_shaun_copy_target(
    permanent: Mapping[str, Any],
    *,
    controller: str,
    shaun_id: str,
) -> bool:
    """Validate Shaun, Father of Synths' attack-trigger copy target."""
    non_empty_str(controller, "controller")
    non_empty_str(shaun_id, "shaun_id")
    if permanent.get("object_id") == shaun_id:
        return False
    if permanent.get("controller") != controller:
        return False
    if not permanent.get("attacking"):
        return False
    if not is_creature(permanent):
        return False
    return "legendary" in primary_types(permanent)


def build_shaun_synth_token(
    source_permanent: Mapping[str, Any],
    *,
    controller: str,
    attacking_target: str,
) -> dict[str, Any]:
    """Build the copiable token profile created by Shaun, Father of Synths.

    Per Scryfall rulings (2024-03-08):
    - Attacking target (player, planeswalker, or battle) is chosen independently.
    - Copies copiable values only (ignores counters, attachments, tapped state,
      and non-copy modifications).
    - Removes ``legendary`` supertype; adds ``artifact``, ``creature``, and
      subtype ``synth``.
    - Does not trigger "whenever a creature attacks" (never declared attacking).
    - Any ``{X}`` in mana cost is treated as 0.
    """
    non_empty_str(controller, "controller")
    non_empty_str(attacking_target, "attacking_target")
    copiable = source_permanent.get("copiable_values")
    base = copiable if isinstance(copiable, Mapping) else source_permanent

    types_out = (set(primary_types(base)) - {"legendary"}) | {"artifact", "creature"}
    subtypes_out = set(card_subtypes(base)) | {"synth"}

    return {
        "name": base.get("name"),
        "controller": controller,
        "is_token": True,
        "tapped": True,
        "attacking": True,
        "attacking_target": attacking_target,
        "declared_attacker": False,
        "mana_cost": base.get("mana_cost", ""),
        "x_value": 0,
        "primary_types": tuple(sorted(types_out)),
        "subtypes": tuple(sorted(subtypes_out)),
        "power": base.get("power"),
        "toughness": base.get("toughness"),
    }


def select_synth_tokens_to_exile(
    permanents: Iterable[Mapping[str, Any]],
    *,
    controller: str,
) -> tuple[str, ...]:
    """Return object IDs of ALL Synth tokens controlled by ``controller``."""
    non_empty_str(controller, "controller")
    return tuple(
        str(perm["object_id"])
        for perm in permanents
        if perm.get("controller") == controller
        and bool(perm.get("is_token"))
        and has_subtype(perm, "synth")
    )


def count_nonbasic_lands_controlled(
    permanents: Iterable[Mapping[str, Any]],
    *,
    controller: str,
) -> int:
    """Count nonbasic lands controlled by ``controller``."""
    non_empty_str(controller, "controller")
    return sum(
        1
        for perm in permanents
        if perm.get("controller") == controller
        and is_land(perm)
        and not _is_basic_land(perm)
    )


def resolve_motherlode_etb_energy(
    permanents: Iterable[Mapping[str, Any]],
    *,
    controller: str,
    target_opponent: str,
) -> int:
    """Return the energy counters gained by The Motherlode's ETB trigger."""
    non_empty_str(controller, "controller")
    non_empty_str(target_opponent, "target_opponent")
    if target_opponent == controller:
        raise ValueError("target_opponent must be an opponent, not controller")
    return count_nonbasic_lands_controlled(permanents, controller=target_opponent)


def resolve_motherlode_attack_payment(
    *,
    available_energy: int,
    pay_energy: bool,
    target_land: Mapping[str, Any] | None,
    defending_player: str,
) -> dict[str, Any]:
    """Resolve The Motherlode's optional ``{E}{E}{E}{E}`` payment and reflexive trigger.

    Per Scryfall rulings (2024-03-08):
    - You can pay ``{E}{E}{E}{E}`` at most once (cannot multiply effect).
    - Target nonbasic land is chosen only when the reflexive trigger is put on
      the stack after payment.
    - If the target nonbasic land is illegal on resolution, the reflexive
      trigger does not resolve and non-flying creatures can still block.
    """
    require_nonneg_int(available_energy, "available_energy")
    non_empty_str(defending_player, "defending_player")
    if not pay_energy or available_energy < 4:
        return {
            "energy_paid": 0,
            "remaining_energy": available_energy,
            "reflexive_triggered": False,
            "resolved": False,
            "destroyed_land_id": None,
            "non_flying_cant_block": False,
        }

    energy_paid = 4
    remaining = available_energy - energy_paid
    legal_target = (
        target_land is not None
        and target_land.get("controller") == defending_player
        and is_land(target_land)
        and not _is_basic_land(target_land)
        and bool(target_land.get("legal_target", True))
    )
    if not legal_target:
        return {
            "energy_paid": energy_paid,
            "remaining_energy": remaining,
            "reflexive_triggered": True,
            "resolved": False,
            "destroyed_land_id": None,
            "non_flying_cant_block": False,
        }
    return {
        "energy_paid": energy_paid,
        "remaining_energy": remaining,
        "reflexive_triggered": True,
        "resolved": True,
        "destroyed_land_id": str(target_land["object_id"]),
        "non_flying_cant_block": True,
    }


def is_base_2_2_creature(permanent: Mapping[str, Any]) -> bool:
    """Return True iff ``permanent`` is a creature with base P/T 2/2.

    Uses ``base_power`` / ``base_toughness`` when provided (reflecting CDAs and
    layer 7b P/T-setting effects, excluding counters and +X/+Y modifiers);
    otherwise falls back to ``power`` / ``toughness``.
    """
    if not is_creature(permanent):
        return False
    base_p = permanent.get("base_power", permanent.get("power"))
    base_t = permanent.get("base_toughness", permanent.get("toughness"))
    return type(base_p) is int and type(base_t) is int and base_p == 2 and base_t == 2


def count_duskana_draw(
    permanents: Iterable[Mapping[str, Any]],
    *,
    controller: str,
) -> int:
    """Return the number of cards drawn by Duskana's ETB trigger."""
    non_empty_str(controller, "controller")
    return sum(
        1
        for perm in permanents
        if perm.get("controller") == controller and is_base_2_2_creature(perm)
    )


def resolve_duskana_attack_pump(
    attacker: Mapping[str, Any],
    *,
    controller: str,
) -> dict[str, Any]:
    """Return the +3/+3 until-EOT modification if Duskana triggers."""
    non_empty_str(controller, "controller")
    triggers = (
        attacker.get("controller") == controller
        and bool(attacker.get("attacking"))
        and is_base_2_2_creature(attacker)
    )
    if not triggers:
        return {"triggered": False, "power_bonus": 0, "toughness_bonus": 0, "duration": None}
    return {
        "triggered": True,
        "power_bonus": 3,
        "toughness_bonus": 3,
        "duration": "until_end_of_turn",
    }


def apply_hot_pursuit_etb(
    target_creature: Mapping[str, Any],
    *,
    controller: str,
    source_on_battlefield: bool,
) -> dict[str, Any]:
    """Resolve Hot Pursuit's ETB trigger.

    Per Scryfall rulings (2024-02-02):
    - If Hot Pursuit leaves the battlefield before the ETB resolves, the target
      still becomes suspected, but is not goaded at all.
    """
    non_empty_str(controller, "controller")
    if target_creature.get("controller") == controller or not is_creature(target_creature):
        raise ValueError("Hot Pursuit target must be a creature an opponent controls")
    return {
        "target_id": str(target_creature["object_id"]),
        "suspected": True,
        "goaded_by_controller": bool(source_on_battlefield),
    }


def hot_pursuit_combat_condition_met(players_lost: int) -> bool:
    """Return True iff two or more players have lost the game."""
    require_nonneg_int(players_lost, "players_lost")
    return players_lost >= 2


def select_hot_pursuit_theft_targets(
    permanents: Iterable[Mapping[str, Any]],
    *,
    players_lost: int,
    seats: Sequence[str] = (),
    active_seat: str | None = None,
) -> tuple[str, ...]:
    """Return object IDs of all goaded and/or suspected creatures to steal."""
    if not hot_pursuit_combat_condition_met(players_lost):
        return ()
    if seats and active_seat is not None:
        _ = apnap_order(seats, active_seat)
    return tuple(
        str(perm["object_id"])
        for perm in permanents
        if is_creature(perm) and (bool(perm.get("goaded")) or bool(perm.get("suspected")))
    )


def select_face_down_creatures_controlled(
    permanents: Iterable[Mapping[str, Any]],
    *,
    controller: str,
) -> tuple[str, ...]:
    """Return object IDs of face-down creatures controlled by ``controller``."""
    non_empty_str(controller, "controller")
    return tuple(
        str(perm["object_id"])
        for perm in permanents
        if perm.get("controller") == controller
        and is_creature(perm)
        and bool(perm.get("face_down"))
    )


def should_enter_with_flying_counter(
    entering_permanent: Mapping[str, Any],
    *,
    controller: str,
) -> bool:
    """Return True iff Veiled Ascension adds a flying counter on entry."""
    non_empty_str(controller, "controller")
    return (
        entering_permanent.get("controller") == controller
        and is_creature(entering_permanent)
        and bool(entering_permanent.get("face_down"))
    )


def cloak_face_down_profile() -> dict[str, Any]:
    """Return the canonical characteristics of a cloaked permanent (CR 701.58a)."""
    return {
        "face_down": True,
        "name": None,
        "mana_cost": "",
        "mana_value": 0,
        "colors": (),
        "primary_types": ("creature",),
        "subtypes": (),
        "power": 2,
        "toughness": 2,
        "keywords": ("ward {2}",),
    }


def is_valid_admiral_brass_target(
    card: Mapping[str, Any],
    *,
    controller: str,
) -> bool:
    """Validate Admiral Brass, Unsinkable's graveyard Pirate target."""
    non_empty_str(controller, "controller")
    return (
        card.get("zone") == "graveyard"
        and card.get("owner") == controller
        and is_creature(card)
        and has_subtype(card, "pirate")
    )


def build_admiral_brass_reanimation_spec(
    card: Mapping[str, Any],
    *,
    controller: str,
) -> dict[str, Any]:
    """Build the reanimation specification for Admiral Brass, Unsinkable."""
    if not is_valid_admiral_brass_target(card, controller=controller):
        raise ValueError("Target must be a Pirate creature card in controller's graveyard")
    return {
        "card_id": str(card["object_id"]),
        "controller": controller,
        "destination": "battlefield",
        "counters": {"finality": 1},
        "finality_is_keyword_counter": False,
        "base_power": 4,
        "base_toughness": 4,
        "overwrites_prior_pt_setting": True,
        "grant_haste": "until_end_of_turn",
    }


# ---------------------------------------------------------------------------
# Stage B Real Runtime Wiring constants & occurrence binders (p2-sb-06)
# ---------------------------------------------------------------------------

SHAUN_ORACLE_ID = "0bd11d6c-b707-4b37-b49c-a3274b2a5a81"
SHAUN_NAME = "Shaun, Father of Synths"
SHAUN_ATTACK_OP = "p2_b1_w05_shaun_attack_copy_synth"
SHAUN_ATTACK_HANDLER_ID = "choice.p2-b1-w05.shaun-attack-copy-synth.v1"
SHAUN_ATTACK_DEST_OP = "p2_b1_w05_shaun_attack_copy_synth_dest"
SHAUN_ATTACK_DEST_HANDLER_ID = "choice.p2-b1-w05.shaun-attack-copy-synth-dest.v1"
SHAUN_ATTACK_TEMPLATE_ID = "p2-b1-w05-shaun-attack-copy-synth-v1"
SHAUN_ATTACK_CAPABILITY = "trigger.attack.shaun_synth_token_copy"
SHAUN_ATTACK_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "token.creation.fixed_copy",
    "token.creation.fixed_attacking_definition",
)

SHAUN_LTB_OP = "p2_b1_w05_shaun_ltb_exile_synths"
SHAUN_LTB_HANDLER_ID = "trigger.p2-b1-w05.shaun-ltb-exile-synths.v1"
SHAUN_LTB_TEMPLATE_ID = "p2-b1-w05-shaun-ltb-exile-synths-v1"
SHAUN_LTB_CAPABILITY = "trigger.ltb.exile_all_controlled_synth_tokens"
SHAUN_LTB_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

MOTHERLODE_ORACLE_ID = "5ae50388-7e36-4a83-a618-0148944c5099"
MOTHERLODE_NAME = "The Motherlode, Excavator"
MOTHERLODE_ETB_OP = "p2_b1_w05_motherlode_etb_energy"
MOTHERLODE_ETB_HANDLER_ID = "choice.p2-b1-w05.motherlode-etb-energy.v1"
MOTHERLODE_ETB_TEMPLATE_ID = "p2-b1-w05-motherlode-etb-energy-v1"
MOTHERLODE_ETB_CAPABILITY = "trigger.etb.energy_per_target_opponent_nonbasic_land"
MOTHERLODE_ETB_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

MOTHERLODE_ATTACK_OP = "p2_b1_w05_motherlode_attack_reflexive"
MOTHERLODE_ATTACK_HANDLER_ID = "choice.p2-b1-w05.motherlode-attack-reflexive.v1"
MOTHERLODE_REFLEXIVE_TARGET_OP = "p2_b1_w05_motherlode_reflexive_target"
MOTHERLODE_REFLEXIVE_TARGET_HANDLER_ID = "choice.p2-b1-w05.motherlode-reflexive-target.v1"
MOTHERLODE_REFLEXIVE_RESOLVE_OP = "p2_b1_w05_motherlode_reflexive_resolve"
MOTHERLODE_REFLEXIVE_RESOLVE_HANDLER_ID = "trigger.p2-b1-w05.motherlode-reflexive-resolve.v1"
MOTHERLODE_ATTACK_TEMPLATE_ID = "p2-b1-w05-motherlode-attack-reflexive-v1"
MOTHERLODE_ATTACK_CAPABILITY = "trigger.attack.motherlode_reflexive_energy_destroy_land"
MOTHERLODE_ATTACK_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
    "cost.energy.fixed_resolution_payment",
)

ADMIRAL_BRASS_ORACLE_ID = "4df179b4-7c6b-4e63-9d7d-62f4df377989"
ADMIRAL_BRASS_NAME = "Admiral Brass, Unsinkable"
ADMIRAL_BRASS_OP = "p2_b1_w05_admiral_brass_reanimate_pirate"
ADMIRAL_BRASS_HANDLER_ID = "choice.p2-b1-w05.admiral-brass-reanimate-pirate.v1"
ADMIRAL_BRASS_TEMPLATE_ID = "p2-b1-w05-admiral-brass-reanimate-pirate-v1"
ADMIRAL_BRASS_CAPABILITY = "trigger.combat.admiral_brass_reanimate_pirate_finality"
ADMIRAL_BRASS_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "counter.rule.finality",
    "zone.reanimate.entry_counters",
)

P2_SB_06_ORACLE_IDS: tuple[str, ...] = (
    SHAUN_ORACLE_ID,
    MOTHERLODE_ORACLE_ID,
    ADMIRAL_BRASS_ORACLE_ID,
)


def bind_shaun_attack_copy(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Shaun, Father of Synths' resolving player-attack trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Shaun attack trigger requires a resolving triggered ability")
    if item.context.get("event") not in ("player.attacks", "creature.attacks"):
        raise ValueError("Shaun attack trigger requires a player.attacks occurrence")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["stack_ref"] = item.ref
    bound["source_object_id"] = item.source_object_id or ""
    bound["source_logical_object_id"] = str(item.context.get("source_logical_object_id") or "")
    return bound


def bind_shaun_ltb_exile_synths(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Shaun, Father of Synths' resolving LTB trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Shaun LTB trigger requires a resolving triggered ability")
    if item.context.get("event") not in ("permanent.leave.self", "permanent.leave"):
        raise ValueError("Shaun LTB trigger requires a permanent.leave.self occurrence")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    return bound


def bind_motherlode_etb_energy(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind The Motherlode, Excavator's resolving ETB trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Motherlode ETB trigger requires a resolving triggered ability")
    if item.context.get("event") not in ("permanent.enter.self", "permanent.enter"):
        raise ValueError("The Motherlode ETB trigger requires a permanent.enter.self occurrence")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["stack_ref"] = item.ref
    return bound


def bind_motherlode_attack_reflexive(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind The Motherlode, Excavator's resolving self-attack trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Motherlode attack trigger requires a resolving triggered ability")
    if item.context.get("event") != "creature.attacks":
        raise ValueError("The Motherlode attack trigger requires a creature.attacks occurrence")
    defending_player = item.context.get("defending_player")
    if not isinstance(defending_player, str) or not defending_player.strip():
        raise ValueError("The Motherlode attack trigger requires a defending_player")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["defending_player"] = defending_player.strip()
    bound["energy_cost"] = int(raw_effect.get("energy_cost", 4))
    bound["stack_ref"] = item.ref
    bound["source_object_id"] = item.source_object_id or ""
    bound["source_logical_object_id"] = str(item.context.get("source_logical_object_id") or "")
    return bound


def bind_motherlode_reflexive_resolve(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind The Motherlode's resolving CR 603.12 reflexive trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Motherlode reflexive trigger requires a resolving triggered ability")
    if item.context.get("event") != "trigger.reflexive":
        raise ValueError("The Motherlode reflexive trigger requires a trigger.reflexive occurrence")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["stack_ref"] = item.ref
    return bound


def bind_admiral_brass_reanimate(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Admiral Brass, Unsinkable's resolving beginning-of-combat trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Admiral Brass combat trigger requires a resolving triggered ability")
    if item.context.get("event") != "step.begin":
        raise ValueError("Admiral Brass combat trigger requires a step.begin occurrence")
    return {
        "op": ADMIRAL_BRASS_OP,
        "p2_b1_w05_version": 1,
        "player": item.controller,
        "stack_ref": item.ref,
        "optional": bool(raw_effect.get("optional", True)),
        "subtype": str(raw_effect.get("subtype") or "pirate"),
        "counter_kind": str(raw_effect.get("counter_kind") or "finality"),
        "base_power": int(raw_effect.get("base_power", 4)),
        "base_toughness": int(raw_effect.get("base_toughness", 4)),
        "grant_haste": str(raw_effect.get("grant_haste") or "until_end_of_turn"),
    }
