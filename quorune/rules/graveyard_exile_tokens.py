"""Bind the exact announced target and commit its canonical token result."""

from collections.abc import Mapping

from ..errors import GameRuleError
from ..graveyard_exile_token_model import (
    COMMITTED_COMBAT_COPY_VERSION, GRAVEYARD_EXILE_TOKEN_BASE_DEPENDENCIES,
    GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY, GRAVEYARD_EXILE_COPY_TOKEN_FIELD,
    GRAVEYARD_EXILE_TOKEN_OPERATION,
    GraveyardExileCopyTokenSpec, graveyard_exile_token_result,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import CommittedQuantityFollowup, fixed_followup_capabilities
from .effect_shape_walkers import nested_effect_operations
from .graveyard_exile_branches import commit_classified_graveyard_exile, graveyard_exile_branch_target_schema


def _is_graveyard_exile_token(effect) -> bool:
    return isinstance(effect, Mapping) and effect.get('op') == GRAVEYARD_EXILE_TOKEN_OPERATION


def graveyard_exile_token_payload_dependencies(effect) -> tuple[str, ...]:
    if not _is_graveyard_exile_token(effect):
        return ()
    if set(effect) != {'op', 'card', 'result'} or effect['card'] != '$target.0':
        raise ValueError('Graveyard exile token requires exactly one direct card target')
    spec = graveyard_exile_token_result(effect["result"])
    if isinstance(spec, GraveyardExileCopyTokenSpec):
        dependencies = (*GRAVEYARD_EXILE_TOKEN_BASE_DEPENDENCIES,
                        GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY, "token.creation.fixed_copy")
        if spec.requires_committed_exile:
            return (*dependencies, "trigger.effect.fixed_event", "trigger.placement.apnap",
                    "zone.change.destination_replacement")
        return dependencies
    token_dependencies = fixed_followup_capabilities(spec.token_effect, allow_typed_token_ability=True)
    return (*GRAVEYARD_EXILE_TOKEN_BASE_DEPENDENCIES, *token_dependencies)


def graveyard_exile_token_node_capabilities(*, effects, target_schema, **kwargs) -> tuple[str, ...]:
    if len(effects) != 1 or not _is_graveyard_exile_token(effects[0]) or not isinstance(target_schema, Mapping):
        return ()
    try:
        dependencies = graveyard_exile_token_payload_dependencies(effects[0])
        spec = graveyard_exile_token_result(effects[0]["result"])
        if isinstance(spec, GraveyardExileCopyTokenSpec):
            schemas = (graveyard_exile_copy_token_target_schema(spec),)
        else:
            schemas = (
                graveyard_exile_branch_target_schema(owner_relation='any'),
                graveyard_exile_branch_target_schema(owner_relation='opponent'),
            )
        decoded = thaw_value(target_schema)
        return dependencies if any(
            type(target_schema.get("up_to" if "up_to" in schema else "count")) is int and decoded == schema
            for schema in schemas
        ) else ()
    except (TypeError, ValueError):
        return ()


def graveyard_exile_token_runtime_dependencies(program) -> tuple[str, ...]:
    if GRAVEYARD_EXILE_TOKEN_OPERATION not in nested_effect_operations((program.effects, program.handlers)):
        return ()
    dependencies = graveyard_exile_token_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    if not dependencies or GRAVEYARD_EXILE_TOKEN_OPERATION in nested_effect_operations(program.handlers):
        raise ValueError('Graveyard exile token needs its one direct instruction and exact target schema')
    if GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY in dependencies:
        spec = graveyard_exile_token_result(program.effects[0]["result"])
        if spec.requires_committed_exile:
            if not is_closed_committed_combat_copy(program):
                raise ValueError("Committed graveyard exile copy requires its original combat trigger")
        elif program.event != "activate" or program.active_zone != "battlefield" or len(program.handlers) != 1:
            raise ValueError("Graveyard exile copy token requires its exact battlefield activation")
    return dependencies


def is_closed_graveyard_exile_token_activation(program) -> bool:
    if program.event != 'activate' or len(program.handlers) != 1:
        return False
    dependencies = graveyard_exile_token_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    if not dependencies or not set(dependencies) <= set(program.capability_dependencies):
        return False
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    try:
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    except (TypeError, ValueError, KeyError):
        return False
    return ability.builtin_semantic_key == program.key and ability.target_schema == FrozenMap(program.target_schema)


def is_closed_committed_combat_copy(program) -> bool:
    spec = GraveyardExileCopyTokenSpec(COMMITTED_COMBAT_COPY_VERSION)
    if (program.event, program.active_zone) != ("step.begin", "battlefield") or program.handlers:
        return False
    condition = {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "beginning_combat"},
    ]}
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if (CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(spec.effect())
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition)
            or program.cost_schema is not None or program.trigger_limit is not None):
        return False
    dependencies = graveyard_exile_token_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    return bool(dependencies) and set(dependencies) <= set(program.capability_dependencies)


def commit_graveyard_exile_token(host, intent) -> CommittedQuantityFollowup:
    from ..semantic_runtime.graveyard_exile_token_intent import GraveyardExileTokenIntent

    if not isinstance(intent, GraveyardExileTokenIntent):
        raise GameRuleError('Graveyard exile token requires a typed intent')
    recipe = intent.result
    if isinstance(recipe, GraveyardExileCopyTokenSpec):
        return _commit_graveyard_exile_copy_token(host, intent, recipe)
    facts = commit_classified_graveyard_exile(host, intent, requires_committed_exile=recipe.requires_committed_exile)
    creates = recipe.should_create(exile_committed=facts.committed, creature_card=facts.creature_card)
    return CommittedQuantityFollowup((recipe.token_effect,) if creates else ())


_COPY_REFERENCE = "graveyard_exile_token_copy_reference"


def graveyard_exile_copy_token_target_schema(spec=GraveyardExileCopyTokenSpec()):
    from .graveyard_card_targets import PublicGraveyardCardTargetKind, PublicGraveyardCardTargetSpec

    schema = PublicGraveyardCardTargetSpec(PublicGraveyardCardTargetKind.CREATURE_CARD, owner_relation="any").to_target_schema()
    if spec.requires_committed_exile:
        schema["up_to"] = schema.pop("count")
    return schema


def _copy_token_target_snapshot(host, item, actor, ref, recipe):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    kind = "triggered_ability" if recipe.requires_committed_exile else "activated_ability"
    closed = is_closed_committed_combat_copy if recipe.requires_committed_exile else is_closed_graveyard_exile_token_activation
    if (item is None or item.controller != actor or item.kind not in {kind, kind + "_copy"}
            or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (ref,) or program is None or not host.semantic_program_is_current_trusted(program)
            or not closed(program) or thaw_value(program.effects[0]) != recipe.effect()):
        raise GameRuleError("Graveyard exile copy needs its revalidated original target")
    snapshot = item.context.get("target_snapshots", {}).get(ref)
    if (not isinstance(snapshot, Mapping) or snapshot.get("zone") != "graveyard"
            or not isinstance(snapshot.get("object_id"), str) or type(snapshot.get("zone_change_counter")) is not int):
        raise GameRuleError("Graveyard exile copy lost its announced public target")
    return snapshot


def _commit_graveyard_exile_copy_token(host, intent, recipe):
    from ..token_creation import token_copy_snapshot
    from .graveyard_exile_branches import commit_graveyard_exile_card_types

    item = host.state.stack[-1] if host.state.stack else None
    selected = _copy_token_target_snapshot(host, item, intent.actor, intent.object_ref, recipe)
    card = host._resolve_object(intent.actor, intent.object_ref, zones={"graveyard"})
    if (not card.is_card_object or card.face_down or card.object_id != selected["object_id"]
            or card.zone_change_counter != selected["zone_change_counter"]
            or "creature" not in host._public_object_query_result(card).types):
        raise GameRuleError("Graveyard exile copy requires the current announced physical creature card")
    reference = {"object_id": card.object_id, "logical_object_id": card.logical_object_id,
                 "ref": card.ref, "zone": "graveyard", "snapshot": token_copy_snapshot(host, card)}
    if recipe.requires_committed_exile:
        facts = commit_classified_graveyard_exile(host, intent, requires_committed_exile=True)
        if not facts.committed:
            return CommittedQuantityFollowup(())
    else:
        commit_graveyard_exile_card_types(host, intent)
    item.context[_COPY_REFERENCE] = reference
    return CommittedQuantityFollowup((FrozenMap(recipe.followup_effect()),))


def graveyard_exile_token_copy_reference(host, item, effect, *, actor, bound_reference):
    if GRAVEYARD_EXILE_COPY_TOKEN_FIELD not in effect:
        return bound_reference
    try:
        recipe = GraveyardExileCopyTokenSpec(effect[GRAVEYARD_EXILE_COPY_TOKEN_FIELD])
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    expected = {**recipe.followup_effect(), "controller": actor}
    payload = {key: value for key, value in effect.items() if key not in {"_runtime_source", "_replacement_selections", "reason"}}
    if (bound_reference is not None or type(payload.get("quantity")) is not int or thaw_value(payload) != expected):
        raise GameRuleError("Graveyard exile copy lost its closed token follow-up")
    reference = item.context.get(_COPY_REFERENCE)
    if not isinstance(reference, Mapping) or set(reference) != {"object_id", "logical_object_id", "ref", "zone", "snapshot"}:
        raise GameRuleError("Graveyard exile copy has no committed source snapshot")
    selected = _copy_token_target_snapshot(host, item, actor, reference["ref"], recipe)
    if (reference["zone"] != "graveyard" or reference["object_id"] != selected["object_id"]
            or reference["logical_object_id"] != f"{selected['object_id']}@{selected['zone_change_counter']}"):
        raise GameRuleError("Graveyard exile copy snapshot belongs to another incarnation")
    return reference
