"""Pure Stage A rules helpers for P2 Batch 1 Worker ``p2-w06`` (bundle ``p2-b1-12``).

Cards covered:
1. Marcus, Mutant Mayor (``c9db8f36-2c72-403e-b2b7-7cdfba5feaa4``)
2. Rampaging Yao Guai (``d37e8f75-c7cb-4270-bb2f-0125e972ed15``)
3. Mirko, Obsessive Theorist (``1692f19e-4906-4808-965f-5f0284004f55``)
4. Nelly Borca, Impulsive Accuser (``7ef5b2b6-86da-4e4a-9456-dcbb878936c4``)
5. Brimaz, King of Oreskos (``49471b65-be9d-4ded-b2e5-dfc81b306b54``)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .p2_common import (
    is_artifact_or_enchantment_type_line,
    is_creature,
    mana_value_from_cost,
    non_empty_str,
    require_nonneg_int,
    state_replay_hash,
)

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

MARCUS_NAME = "Marcus, Mutant Mayor"
MARCUS_ORACLE_ID = "c9db8f36-2c72-403e-b2b7-7cdfba5feaa4"
MARCUS_TEMPLATE_ID = "p2-b1-w06-marcus-combat-damage-counter-or-draw-v1"
MARCUS_CAPABILITY = "trigger.combat_damage.controlled_creature_draw_if_counter_else_add"

YAO_GUAI_NAME = "Rampaging Yao Guai"
YAO_GUAI_ORACLE_ID = "d37e8f75-c7cb-4270-bb2f-0125e972ed15"
YAO_GUAI_TEMPLATE_ID = "p2-b1-w06-yao-guai-etb-destroy-total-mv-x-v1"
YAO_GUAI_CAPABILITY = "trigger.etb.destroy_artifacts_enchantments_total_mv_x"

MIRKO_NAME = "Mirko, Obsessive Theorist"
MIRKO_ORACLE_ID = "1692f19e-4906-4808-965f-5f0284004f55"
MIRKO_TEMPLATE_ID = "p2-b1-w06-mirko-end-step-reanimate-finality-v1"
MIRKO_CAPABILITY = "trigger.end_step.optional_reanimate_power_lt_source_finality"

NELLY_NAME = "Nelly Borca, Impulsive Accuser"
NELLY_ORACLE_ID = "7ef5b2b6-86da-4e4a-9456-dcbb878936c4"
NELLY_ATTACK_TEMPLATE_ID = "p2-b1-w06-nelly-attack-suspect-goad-all-v1"
NELLY_ATTACK_CAPABILITY = "trigger.attack.suspect_target_then_goad_all_suspected"
NELLY_DAMAGE_TEMPLATE_ID = "p2-b1-w06-nelly-opponent-combat-damage-both-draw-v1"
NELLY_DAMAGE_CAPABILITY = "trigger.combat_damage.opponent_vs_opponent_batch_both_draw"

BRIMAZ_NAME = "Brimaz, King of Oreskos"
BRIMAZ_ORACLE_ID = "49471b65-be9d-4ded-b2e5-dfc81b306b54"
BRIMAZ_BLOCK_TEMPLATE_ID = "p2-b1-w06-brimaz-block-cat-soldier-token-v1"
BRIMAZ_BLOCK_CAPABILITY = "trigger.block.create_blocking_cat_soldier_token"

P2_B1_W06_CAPABILITIES: tuple[str, ...] = (
    MARCUS_CAPABILITY,
    YAO_GUAI_CAPABILITY,
    MIRKO_CAPABILITY,
    NELLY_ATTACK_CAPABILITY,
    NELLY_DAMAGE_CAPABILITY,
    BRIMAZ_BLOCK_CAPABILITY,
)

P2_B1_W06_ORACLE_IDS: dict[str, str] = {
    MARCUS_NAME: MARCUS_ORACLE_ID,
    YAO_GUAI_NAME: YAO_GUAI_ORACLE_ID,
    MIRKO_NAME: MIRKO_ORACLE_ID,
    NELLY_NAME: NELLY_ORACLE_ID,
    BRIMAZ_NAME: BRIMAZ_ORACLE_ID,
}

# ---------------------------------------------------------------------------
# 1. Marcus, Mutant Mayor
# ---------------------------------------------------------------------------


def resolve_marcus_combat_damage_trigger(
    *,
    controller: str,
    creature_ref: str,
    creature_on_battlefield: bool,
    counter_count: int,
) -> dict[str, Any]:
    """Resolve Marcus, Mutant Mayor's combat-damage trigger.

    "Whenever a creature you control deals combat damage to a player, draw a
    card if that creature has a +1/+1 counter on it. If it doesn't, put a
    +1/+1 counter on it."

    Uses the creature's ``+1/+1`` counter count (or last known information per
    CR 608.2h if it left the battlefield before resolution) to decide between
    drawing a card or adding a counter. Counter placement is a no-op if the
    creature is no longer on the battlefield.
    """
    player = non_empty_str(controller, "controller")
    ref = non_empty_str(creature_ref, "creature_ref")
    count = require_nonneg_int(counter_count, "counter_count")
    if count > 0:
        result = {
            "action": "draw",
            "player": player,
            "draw_count": 1,
            "creature_ref": ref,
            "counters_added": 0,
        }
    elif creature_on_battlefield:
        result = {
            "action": "put_counter",
            "player": player,
            "draw_count": 0,
            "creature_ref": ref,
            "counter": "+1/+1",
            "counters_added": 1,
        }
    else:
        result = {
            "action": "noop_left_battlefield",
            "player": player,
            "draw_count": 0,
            "creature_ref": ref,
            "counters_added": 0,
        }
    result["replay_hash"] = state_replay_hash(result)
    return result


# ---------------------------------------------------------------------------
# 2. Rampaging Yao Guai
# ---------------------------------------------------------------------------


def permanent_mana_value(permanent: Mapping[str, Any]) -> int:
    """Compute a permanent's mana value per Scryfall 2024-03-08 rulings.

    - ``{X}`` in a permanent's mana cost counts as 0.
    - Tokens or permanents without a mana cost have mana value 0.
    """
    if permanent.get("mana_cost"):
        return mana_value_from_cost(str(permanent["mana_cost"]), hybrid_max=True)
    raw_mv = permanent.get("mana_value")
    if type(raw_mv) is int and raw_mv >= 0:
        return raw_mv
    return 0


def validate_yao_guai_targets(
    targets: Sequence[Mapping[str, Any]],
    *,
    cast_x: int,
) -> tuple[bool, int, str | None]:
    """Validate 0+ distinct artifact/enchantment targets with total MV <= X."""
    x_val = require_nonneg_int(cast_x, "cast_x")
    seen_ids: set[str] = set()
    total_mv = 0
    for target in targets:
        obj_id = target.get("object_id")
        if type(obj_id) is not str or not obj_id.strip():
            return False, total_mv, "target missing object_id"
        if obj_id in seen_ids:
            return False, total_mv, f"duplicate target {obj_id!r}"
        seen_ids.add(obj_id)
        if not is_artifact_or_enchantment_type_line(str(target.get("type_line", ""))):
            return False, total_mv, f"target {obj_id!r} is not an artifact or enchantment"
        total_mv += permanent_mana_value(target)
    if total_mv > x_val:
        return False, total_mv, f"total mana value {total_mv} exceeds X={x_val}"
    return True, total_mv, None


def resolve_yao_guai_etb(
    targets: Sequence[Mapping[str, Any]],
    *,
    cast_x: int,
) -> dict[str, Any]:
    """Resolve Rampaging Yao Guai's ETB destruction trigger."""
    ok, total_mv, error = validate_yao_guai_targets(targets, cast_x=cast_x)
    if not ok:
        raise ValueError(f"Invalid Rampaging Yao Guai targets: {error}")
    destroyed = tuple(str(t["object_id"]) for t in targets if not t.get("indestructible", False))
    result = {
        "cast_x": cast_x,
        "total_mana_value": total_mv,
        "targeted_ids": tuple(str(t["object_id"]) for t in targets),
        "destroyed_ids": destroyed,
    }
    result["replay_hash"] = state_replay_hash(result)
    return result


# ---------------------------------------------------------------------------
# 3. Mirko, Obsessive Theorist
# ---------------------------------------------------------------------------


def validate_mirko_end_step_target(
    candidate: Mapping[str, Any],
    *,
    controller: str,
    mirko_power: int,
) -> tuple[bool, str | None]:
    """Check whether ``candidate`` is a legal Mirko end-step reanimation target."""
    if candidate.get("owner") != controller:
        return False, "card not in controller's graveyard"
    if candidate.get("zone") != "graveyard":
        return False, "card is not in graveyard"
    if not is_creature(candidate):
        return False, "card is not a creature card"
    raw_power = candidate.get("power")
    if type(raw_power) is not int:
        return False, "card power is not an integer"
    if raw_power >= mirko_power:
        return False, f"power {raw_power} is not strictly less than Mirko's power {mirko_power}"
    return True, None


def resolve_mirko_end_step(
    *,
    controller: str,
    mirko_power: int,
    candidate: Mapping[str, Any] | None,
    accepted: bool,
) -> dict[str, Any]:
    """Resolve Mirko's optional end-step reanimation with a finality counter."""
    player = non_empty_str(controller, "controller")
    if not accepted or candidate is None:
        result = {"action": "declined", "player": player, "returned_id": None, "counter": None}
        result["replay_hash"] = state_replay_hash(result)
        return result
    ok, error = validate_mirko_end_step_target(
        candidate, controller=player, mirko_power=mirko_power
    )
    if not ok:
        raise ValueError(f"Invalid Mirko target: {error}")
    result = {
        "action": "return_to_battlefield",
        "player": player,
        "returned_id": str(candidate["object_id"]),
        "counter": "finality",
        "counters_added": 1,
    }
    result["replay_hash"] = state_replay_hash(result)
    return result


def apply_finality_counter_replacement(
    *,
    from_zone: str,
    to_zone: str,
    finality_counters: int,
    has_abilities: bool = True,
) -> str:
    """Apply the CR 122.1h finality counter replacement effect.

    Per Scryfall 2024-02-02 rulings:
    - Multiple finality counters are redundant.
    - Works on any permanent, not only creatures.
    - Only replaces moving from battlefield to graveyard (other destinations unchanged).
    - Still applies even if the permanent has lost all abilities.
    """
    del has_abilities  # Explicitly ignored: finality counters are not abilities.
    count = require_nonneg_int(finality_counters, "finality_counters")
    if from_zone == "battlefield" and to_zone == "graveyard" and count > 0:
        return "exile"
    return to_zone


# ---------------------------------------------------------------------------
# 4. Nelly Borca, Impulsive Accuser
# ---------------------------------------------------------------------------


def resolve_nelly_attack_trigger(
    *,
    controller: str,
    target_id: str,
    creatures: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Resolve Nelly Borca's attack trigger.

    "Whenever Nelly Borca attacks, suspect target creature. Then goad all
    suspected creatures. (A suspected creature has menace and can't block.)"

    Per Scryfall 2024-02-02 rulings:
    - You can target a creature that is already suspected.
    - Suspecting an already-suspected creature is a no-op (designation unchanged).
    - Suspected is non-copiable and persists even if abilities are removed.
    """
    player = non_empty_str(controller, "controller")
    target = non_empty_str(target_id, "target_id")
    by_id = {str(c["object_id"]): c for c in creatures}
    if target not in by_id:
        raise ValueError(f"Target creature {target!r} not found")
    was_already_suspected = bool(by_id[target].get("suspected", False))
    by_id[target]["suspected"] = True
    goaded_ids: list[str] = []
    for c in creatures:
        if c.get("suspected"):
            c.setdefault("goaded_by", [])
            if player not in c["goaded_by"]:
                c["goaded_by"].append(player)
            goaded_ids.append(str(c["object_id"]))
    result = {
        "controller": player,
        "target_id": target,
        "was_already_suspected": was_already_suspected,
        "goaded_ids": tuple(goaded_ids),
    }
    result["replay_hash"] = state_replay_hash(result)
    return result


def resolve_nelly_opponent_combat_damage_trigger(
    *,
    nelly_controller: str,
    attacking_controller: str,
    damaged_players: Sequence[str],
) -> dict[str, Any]:
    """Resolve Nelly Borca's opponent-vs-opponent combat damage trigger.

    Triggers once per attacking opponent whose creatures deal combat damage to
    one or more of Nelly's controller's opponents. Both players draw 1 card.
    """
    you = non_empty_str(nelly_controller, "nelly_controller")
    attacker = non_empty_str(attacking_controller, "attacking_controller")
    if attacker == you:
        return {"triggered": False, "draws": {}}
    valid_targets = [p for p in damaged_players if p != you]
    if not valid_targets:
        return {"triggered": False, "draws": {}}
    result = {
        "triggered": True,
        "draws": {you: 1, attacker: 1},
        "attacking_controller": attacker,
        "damaged_opponent_count": len(set(valid_targets)),
    }
    result["replay_hash"] = state_replay_hash(result)
    return result


# ---------------------------------------------------------------------------
# 5. Brimaz, King of Oreskos (block trigger only; attack trigger already exists)
# ---------------------------------------------------------------------------


def resolve_brimaz_block_trigger(
    *,
    controller: str,
    blocked_attacker_ids: Sequence[str],
) -> dict[str, Any]:
    """Resolve Brimaz's block trigger(s).

    Per Scryfall 2014-02-01 rulings:
    - If Brimaz somehow blocks two or more creatures, triggers once per creature.
    - Created tokens enter blocking that creature and do NOT fire "whenever a
      creature blocks" triggers.
    """
    player = non_empty_str(controller, "controller")
    tokens: list[dict[str, Any]] = []
    for idx, attacker_id in enumerate(blocked_attacker_ids, start=1):
        aid = non_empty_str(attacker_id, "attacker_id")
        tokens.append(
            {
                "token_index": idx,
                "name": "Cat Soldier Token",
                "controller": player,
                "type_line": "Token Creature — Cat Soldier",
                "colors": ["W"],
                "power": "1",
                "toughness": "1",
                "keywords": ["Vigilance"],
                "blocking_attacker_id": aid,
                "fires_blocks_trigger": False,
            }
        )
    result = {
        "controller": player,
        "trigger_count": len(tokens),
        "tokens": tuple(tokens),
    }
    result["replay_hash"] = state_replay_hash(result)
    return result


# ---------------------------------------------------------------------------
# Stage B Real Runtime Wiring constants & occurrence binders
# ---------------------------------------------------------------------------

BRIMAZ_BLOCK_OP = "p2_b1_w06_brimaz_block_cat_soldier_token"
BRIMAZ_BLOCK_HANDLER_ID = "trigger.p2-b1-w06.brimaz-block-cat-soldier-token.v1"
BRIMAZ_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)

YAO_GUAI_ETB_OP = "p2_b1_w06_yao_guai_etb_destroy_total_mv_x"
YAO_GUAI_ETB_HANDLER_ID = "choice.p2-b1-w06.yao-guai-etb-destroy-total-mv-x.v1"
YAO_GUAI_RUNTIME_DEPS: tuple[str, ...] = (
    "permanent.destroy.effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

MIRKO_END_STEP_OP = "p2_b1_w06_mirko_end_step_reanimate_finality"
MIRKO_END_STEP_HANDLER_ID = "choice.p2-b1-w06.mirko-end-step-reanimate-finality.v1"
MIRKO_LKI_POWER_CONTEXT = "p2_b1_w06_mirko_lki_power"
MIRKO_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.rule.finality",
    "zone.reanimate.entry_counters",
    "trigger.placement.apnap",
)


def _live_or_captured_source_power(host: Any, item: Any) -> int | None:
    """Read Mirko's effective battlefield power, falling back to LKI (CR 608.2h)."""
    source_id = item.source_object_id or ""
    source = host.state.cards.get(source_id)
    expected_logical = item.context.get("source_logical_object_id")
    if (
        source is not None
        and source.zone == "battlefield"
        and not source.phased_out
        and (expected_logical is None or source.logical_object_id == expected_logical)
    ):
        power = host._numeric_stat(source.object_id, "power")
        if type(power) is int:
            return power
    captured = item.context.get(MIRKO_LKI_POWER_CONTEXT)
    if type(captured) is int:
        return captured
    return None


def capture_mirko_lki_power(host: Any, source: Any, program: Any, source_characteristics: Any = None) -> dict[str, Any]:
    """Capture Mirko's power snapshot when the end-step trigger is created."""
    if not any(
        isinstance(effect, Mapping) and effect.get("op") == MIRKO_END_STEP_OP
        for effect in program.effects
    ):
        return {}
    power: int | None = None
    if source is not None and source.zone == "battlefield" and not source.phased_out:
        raw = host._numeric_stat(source.object_id, "power")
        if type(raw) is int:
            power = raw
    if power is None and isinstance(source_characteristics, Mapping):
        raw_char = source_characteristics.get("power")
        if type(raw_char) is int:
            power = raw_char
        elif isinstance(raw_char, str):
            try:
                power = int(raw_char)
            except ValueError:
                power = None
    return {MIRKO_LKI_POWER_CONTEXT: power} if type(power) is int else {}


def bind_brimaz_block_token(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Brimaz's resolving block trigger to the specific blocked attacker."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Brimaz block token requires a resolving triggered ability")
    if item.context.get("event") != "creature.blocks":
        raise ValueError("Brimaz block token requires a creature.blocks occurrence")
    blocked_attacker = item.context.get("blocked_attacker")
    if blocked_attacker is not None and (not isinstance(blocked_attacker, str) or not blocked_attacker.strip()):
        raise ValueError("Brimaz blocked_attacker reference is malformed")
    bound = dict(raw_effect)
    bound["_blocked_attacker_ref"] = blocked_attacker.strip() if isinstance(blocked_attacker, str) else None
    bound["_controller"] = item.controller
    return bound


def bind_yao_guai_etb_destroy(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Rampaging Yao Guai's ETB destroy trigger to its sealed cast X value."""
    from ..ravenous_model import ENTRY_X_FIELD, EntryXInformation

    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Rampaging Yao Guai ETB trigger requires a resolving triggered ability")
    raw_entry_x = item.context.get(ENTRY_X_FIELD)
    if raw_entry_x is not None:
        info = EntryXInformation.from_dict(raw_entry_x)
        if item.source_object_id is not None and info.object_id != item.source_object_id:
            raise ValueError("Rampaging Yao Guai entry X identity mismatch")
        cast_x = info.amount
    else:
        cast_x = 0
    return {
        "op": YAO_GUAI_ETB_OP,
        "p2_b1_w06_version": 1,
        "player": item.controller,
        "cast_x": cast_x,
        "target_types": list(raw_effect.get("target_types") or ("artifact", "enchantment")),
    }


def bind_mirko_end_step_reanimate(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Mirko's end-step reanimate trigger to Mirko's live or last-known power."""
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Mirko end-step trigger requires a resolving triggered ability")
    mirko_power = _live_or_captured_source_power(host, item)
    if mirko_power is None:
        raise ValueError("Mirko end-step trigger requires Mirko's current or last-known power")
    return {
        "op": MIRKO_END_STEP_OP,
        "p2_b1_w06_version": 1,
        "player": item.controller,
        "mirko_power": mirko_power,
        "optional": bool(raw_effect.get("optional", True)),
        "counter": str(raw_effect.get("counter") or "finality"),
    }


__all__ = [
    "BRIMAZ_BLOCK_CAPABILITY",
    "BRIMAZ_BLOCK_HANDLER_ID",
    "BRIMAZ_BLOCK_OP",
    "BRIMAZ_BLOCK_TEMPLATE_ID",
    "BRIMAZ_NAME",
    "BRIMAZ_ORACLE_ID",
    "BRIMAZ_RUNTIME_DEPS",
    "MARCUS_CAPABILITY",
    "MARCUS_NAME",
    "MARCUS_ORACLE_ID",
    "MARCUS_TEMPLATE_ID",
    "MIRKO_CAPABILITY",
    "MIRKO_END_STEP_HANDLER_ID",
    "MIRKO_END_STEP_OP",
    "MIRKO_LKI_POWER_CONTEXT",
    "MIRKO_NAME",
    "MIRKO_ORACLE_ID",
    "MIRKO_RUNTIME_DEPS",
    "MIRKO_TEMPLATE_ID",
    "NELLY_ATTACK_CAPABILITY",
    "NELLY_ATTACK_TEMPLATE_ID",
    "NELLY_DAMAGE_CAPABILITY",
    "NELLY_DAMAGE_TEMPLATE_ID",
    "NELLY_NAME",
    "NELLY_ORACLE_ID",
    "P2_B1_W06_CAPABILITIES",
    "P2_B1_W06_ORACLE_IDS",
    "YAO_GUAI_CAPABILITY",
    "YAO_GUAI_ETB_HANDLER_ID",
    "YAO_GUAI_ETB_OP",
    "YAO_GUAI_NAME",
    "YAO_GUAI_ORACLE_ID",
    "YAO_GUAI_RUNTIME_DEPS",
    "YAO_GUAI_TEMPLATE_ID",
    "apply_finality_counter_replacement",
    "bind_brimaz_block_token",
    "bind_mirko_end_step_reanimate",
    "bind_yao_guai_etb_destroy",
    "capture_mirko_lki_power",
    "permanent_mana_value",
    "resolve_brimaz_block_trigger",
    "resolve_marcus_combat_damage_trigger",
    "resolve_mirko_end_step",
    "resolve_nelly_attack_trigger",
    "resolve_nelly_opponent_combat_damage_trigger",
    "resolve_yao_guai_etb",
    "validate_mirko_end_step_target",
    "validate_yao_guai_targets",
]
