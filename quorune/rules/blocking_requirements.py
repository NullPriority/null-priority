from __future__ import annotations

"""Resolution and target binding for combat-bound block requirements."""

from collections.abc import Mapping

from ..blocking_requirement_model import (
    BLOCKING_REQUIREMENT_CAPABILITY, BLOCKING_REQUIREMENT_OPERATION, ResolvedBlockingRequirement,
)
from ..continuous_effect_model import ContinuousObjectIdentity
from ..combat_relationship_state import commit_blocking_requirement
from ..native_rules import native
from ..replacement.immutable import thaw_value
from ..tap_state import untap_permanent


PROVOKE_CAPABILITY='trigger.keyword.provoke.fixed'
ATTACK_BLOCK_REQUIREMENT_CONDITION = {"field": "controller", "op": "eq", "value": "$source.controller"}


def attack_block_requirement_result():
    effects = ({"op": BLOCKING_REQUIREMENT_OPERATION, "attacker": "$event.permanent_object",
                "blocker": "$target.0", "untap_blocker": False},)
    target = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
              "min": 0, "max": 1}
    return "declared-attacker-targeted-block-requirement-v1", effects, target, ("cr-115-targets",)


def attack_block_requirement_node_capabilities(effects, target_schema):
    _, expected_effects, expected_targets, _ = attack_block_requirement_result()
    if (tuple(thaw_value(effect) for effect in effects) != expected_effects
            or thaw_value(target_schema) != expected_targets):
        return ()
    return (BLOCKING_REQUIREMENT_CAPABILITY, "resolution.event_object.fixed_result", "target.revalidate_resolution")


def attack_block_requirement_runtime_dependencies(program):
    if not any(effect.get("op") == BLOCKING_REQUIREMENT_OPERATION for effect in program.effects):
        return ()
    required = attack_block_requirement_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(program.event_condition) != ATTACK_BLOCK_REQUIREMENT_CONDITION
            or program.cost_schema is not None or program.handlers):
        raise ValueError("A targeted blocking requirement needs the controller's sealed attack occurrence")
    return required


def resolve_blocking_requirement(host,effect,*,actor,reason):
    allowed={'op','attacker','blocker','untap_blocker','reason','_runtime_source'}
    if (set(effect)-allowed or effect.get('op')!=BLOCKING_REQUIREMENT_OPERATION
            or type(effect.get('untap_blocker')) is not bool):
        raise ValueError('Combat blocking requirement instruction is malformed')
    if effect.get('blocker') is None:return None
    blocker=host._resolve_object(actor,str(effect['blocker']),zones={'battlefield'})
    attacker_value=effect.get('attacker')
    attacker=host._resolve_object(actor,str(attacker_value),zones={'battlefield'}) if attacker_value is not None else None
    combat = host.state.combat
    if (attacker is not None and combat is not None
            and native.blocking_requirement_pair_is_current(attacker.object_id, blocker.object_id, combat.attackers)):
        requirement=ResolvedBlockingRequirement(host._next_ref('BR'),
            ContinuousObjectIdentity(attacker.object_id,attacker.logical_object_id),
            ContinuousObjectIdentity(blocker.object_id,blocker.logical_object_id))
        commit_blocking_requirement(combat,requirement=requirement)
    if effect['untap_blocker']:untap_permanent(host,blocker,actor=actor,reason=reason)
    return blocker.ref
