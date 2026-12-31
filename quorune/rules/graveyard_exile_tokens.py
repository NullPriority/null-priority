"""Bind the exact announced target and commit its canonical token result."""

from collections.abc import Mapping

from ..errors import GameRuleError
from ..graveyard_exile_token_model import (
    ANNOUNCED_COPY_SET_CAPABILITY,
    COMMITTED_COMBAT_COPY_VERSION, GRAVEYARD_EXILE_TOKEN_BASE_DEPENDENCIES,
    GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY, GRAVEYARD_EXILE_COPY_TOKEN_FIELD,
    GRAVEYARD_EXILE_TOKEN_OPERATION,
    GraveyardExileCopyTokenSpec, graveyard_exile_token_result,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import CommittedQuantityFollowup, fixed_followup_capabilities
from .effect_shape_walkers import nested_effect_operations
from .graveyard_exile_branches import commit_classified_graveyard_exile, graveyard_exile_branch_target_schema


DESERT_COPY_CAPABILITY = "activated.sorcery.exile_mv_x_creature_create_zombie_copy"


def _validate_paid_desert_copy(program):
    from ..activation_x import validate_desert_copy_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from .announced_graveyard_copy import is_announced_graveyard_token_copy_program

    if (not is_announced_graveyard_token_copy_program(program)
            or (program.event, program.active_zone) != ("activate", "battlefield")
            or len(program.handlers) != 1 or program.trigger_limit is not None or program.event_condition is not None):
        raise ValueError("The activated copy requires its owned graveyard target and exact catalog")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    validate_desert_copy_cost(ability)
    cost = program.cost_schema or {}
    if (ability.builtin_semantic_key != program.key or ability.target_schema != FrozenMap(program.target_schema)
            or cost.get("text") != ability.cost_text or cost.get("tap_source") is not True
            or type(cost.get("announced_x_symbols")) is not int or cost["announced_x_symbols"] != 1
            or thaw_value(cost.get("choices")) != [choice.compact() for choice in ability.choices]
            or dict(cost.get("mana") or {}) != dict(ability.mana)
            or any(cost.get(k) for k in ("untap_source", "discard_source", "sacrifice_source", "exile_source",
                                         "life_payment", "energy_payment", "complex_symbols", "uncompiled_costs",
                                         "public_activation", "announced_x_minimum", "mana_cost_options"))):
        raise ValueError("The activated copy lost its paid Desert price or printed target")


def _is_graveyard_exile_token(effect) -> bool:
    return isinstance(effect, Mapping) and effect.get('op') == GRAVEYARD_EXILE_TOKEN_OPERATION


def graveyard_exile_token_payload_dependencies(effect) -> tuple[str, ...]:
    if not _is_graveyard_exile_token(effect):
        return ()
    spec = graveyard_exile_token_result(effect.get("result"))
    if isinstance(spec, GraveyardExileCopyTokenSpec) and spec.announced_set:
        from ..target_cardinality import ANNOUNCED_TARGET_SET_CAPABILITY

        if thaw_value(effect) != spec.effect():
            raise ValueError("Graveyard copy set requires the entire announced target set")
        return (*GRAVEYARD_EXILE_TOKEN_BASE_DEPENDENCIES, ANNOUNCED_COPY_SET_CAPABILITY,
                ANNOUNCED_TARGET_SET_CAPABILITY, "zone.change.destination_replacement",
                "token.creation.fixed_copy", "token.creation.quantity_replacement")
    if set(effect) != {'op', 'card', 'result'} or effect['card'] != '$target.0':
        raise ValueError('Graveyard exile token requires exactly one direct card target')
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
            if spec.announced_set:
                from ..target_cardinality import AnnouncedTargetCardinality

                count = AnnouncedTargetCardinality.from_dict(target_schema.get("count_parameter"))
                if count != AnnouncedTargetCardinality() or thaw_value(target_schema) != graveyard_exile_copy_token_target_schema(spec):
                    return ()
                return dependencies
            from .announced_graveyard_copy import owned_graveyard_creature_target_schema
            if (spec == GraveyardExileCopyTokenSpec() and type(target_schema.get("count")) is int
                    and thaw_value(target_schema) == owned_graveyard_creature_target_schema()):
                from ..activation_x import ANNOUNCED_ACTIVATION_X_CAPABILITY

                return (*dependencies, DESERT_COPY_CAPABILITY, ANNOUNCED_ACTIVATION_X_CAPABILITY,
                        "activation.selected_zone_change.fixed", "zone.change.destination_replacement",
                        "token.creation.quantity_replacement")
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
    declared_set = ANNOUNCED_COPY_SET_CAPABILITY in getattr(program, "capability_dependencies", ())
    declared_desert = DESERT_COPY_CAPABILITY in getattr(program, "capability_dependencies", ())
    if GRAVEYARD_EXILE_TOKEN_OPERATION not in nested_effect_operations((program.effects, program.handlers)):
        if declared_desert:
            raise ValueError("The Desert price requires the linked exile and token result")
        if declared_set:
            raise ValueError("Graveyard copy set capability requires its committed exile instruction")
        return ()
    dependencies = graveyard_exile_token_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    if not dependencies or GRAVEYARD_EXILE_TOKEN_OPERATION in nested_effect_operations(program.handlers):
        raise ValueError('Graveyard exile token needs its one direct instruction and exact target schema')
    if declared_desert and DESERT_COPY_CAPABILITY not in dependencies:
        raise ValueError("A paid Desert copy may only exile the controller's own creature card")
    if DESERT_COPY_CAPABILITY in dependencies:
        _validate_paid_desert_copy(program)
    if declared_set and ANNOUNCED_COPY_SET_CAPABILITY not in dependencies:
        raise ValueError("Graveyard copy set capability cannot authorize a different token recipe")
    if ANNOUNCED_COPY_SET_CAPABILITY in dependencies:
        if not is_closed_announced_graveyard_copy_spell(program):
            raise ValueError("Graveyard copy set requires its complete announced resolving spell")
    elif GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY in dependencies:
        spec = graveyard_exile_token_result(program.effects[0]["result"])
        if spec.requires_committed_exile:
            if not is_closed_committed_combat_copy(program):
                raise ValueError("Committed graveyard exile copy requires its original combat trigger")
        elif program.event != "activate" or program.active_zone != "battlefield" or len(program.handlers) != 1:
            raise ValueError("Graveyard exile copy token requires its exact battlefield activation")
    return dependencies


def is_closed_announced_graveyard_copy_spell(program) -> bool:
    from ..compiler.announced_target_sets import ANNOUNCED_TARGET_SET_MECHANIC
    from .spell_closure_common import is_unconditional_direct_spell_program

    if (len(program.effects) != 1 or not _is_graveyard_exile_token(program.effects[0])
            or not is_unconditional_direct_spell_program(program) or program.trigger_limit is not None
            or ANNOUNCED_TARGET_SET_MECHANIC not in program.coverage):
        return False
    dependencies = graveyard_exile_token_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    return ANNOUNCED_COPY_SET_CAPABILITY in dependencies and set(dependencies) <= set(program.capability_dependencies)


def is_closed_graveyard_exile_token_activation(program) -> bool:
    if program.event != 'activate' or len(program.handlers) != 1:
        return False
    dependencies = graveyard_exile_token_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    if (not dependencies or ANNOUNCED_COPY_SET_CAPABILITY in dependencies
            or not set(dependencies) <= set(program.capability_dependencies)):
        return False
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    try:
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if DESERT_COPY_CAPABILITY in dependencies:
            _validate_paid_desert_copy(program)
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
        if recipe.announced_set:
            return _commit_announced_copy_set(host, intent, recipe)
        return _commit_graveyard_exile_copy_token(host, intent, recipe)
    facts = commit_classified_graveyard_exile(host, intent, requires_committed_exile=recipe.requires_committed_exile)
    creates = recipe.should_create(exile_committed=facts.committed, creature_card=facts.creature_card)
    return CommittedQuantityFollowup((recipe.token_effect,) if creates else ())


_COPY_REFERENCE = "graveyard_exile_token_copy_reference"


def graveyard_exile_copy_token_target_schema(spec=GraveyardExileCopyTokenSpec()):
    from .graveyard_card_targets import PublicGraveyardCardTargetKind, PublicGraveyardCardTargetSpec

    if spec.announced_set:
        from ..target_cardinality import AnnouncedTargetCardinality
        from .graveyard_card_targets import GraveyardCardTargetKind, OwnGraveyardCardTargetSpec

        schema = OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.CREATURE_CARD).to_target_schema()
        del schema["count"]
        schema["count_parameter"] = AnnouncedTargetCardinality().to_dict()
        return schema
    schema = PublicGraveyardCardTargetSpec(PublicGraveyardCardTargetKind.CREATURE_CARD, owner_relation="any").to_target_schema()
    if spec.requires_committed_exile:
        schema["up_to"] = schema.pop("count")
    return schema


_COPY_SET_RECEIPT = "committed_graveyard_copy_set"


def _commit_announced_copy_set(host, intent, recipe):
    """Keep exile and creation as separate resumable instructions (CR 608.2c)."""
    from ..token_creation import token_copy_snapshot
    from ..zone_transitions import ZoneTransitionOwner

    item = host.state.stack[-1] if host.state.stack else None
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.ref != intent.stack_ref or item.controller != intent.actor
            or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or (item.x_value is not None and type(item.x_value) is not int)
            or (item.x_value or 0) != len(item.targets)
            or tuple(ref for ref in item.targets if ref is not None) != intent.announced_refs
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_announced_graveyard_copy_spell(program) or thaw_value(program.effects[0]) != recipe.effect()):
        raise GameRuleError("Graveyard copy set lost its resolving spell or revalidated target slots")
    if intent.create_from_receipt:
        _create_committed_copies(host, item, intent, recipe)
        del item.context[_COPY_SET_RECEIPT]
        return CommittedQuantityFollowup(())
    if _COPY_SET_RECEIPT in item.context:
        raise GameRuleError("Graveyard copy set has already committed its exile instruction")
    selected = {}
    for ref in intent.announced_refs:
        original = item.context.get("target_snapshots", {}).get(ref)
        card = host._resolve_object(intent.actor, ref, zones={"graveyard"})
        if (not isinstance(original, Mapping) or original.get("zone") != "graveyard"
                or original.get("object_id") != card.object_id or card.object_id in selected
                or type(original.get("zone_change_counter")) is not int
                or original["zone_change_counter"] != card.zone_change_counter or card.owner != intent.actor
                or not card.is_card_object or card.face_down or "creature" not in host._public_object_query_result(card).types):
            raise GameRuleError("Graveyard copy set requires distinct announced creature card incarnations")
        selected[card.object_id] = (ref, card.zone_change_counter)
    if not selected:
        return CommittedQuantityFollowup(())
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((oid, "exile") for oid in selected), reason=intent.reason, log=True,
        exiling_controllers=dict.fromkeys(selected, intent.actor), replacement_selections=intent.replacement_selections,
    )
    # Only face-up new objects from this movement count. A later visit to exile
    # cannot supply a model, even when it has the same card ref (CR 400.7j).
    receipt = []
    for card in moved:
        if card.object_id not in selected or card.zone != "exile":
            continue
        ref, prior = selected[card.object_id]
        if card.face_down or card.zone_change_counter != prior + 1:
            continue
        receipt.append({"ref": ref, "object_id": card.object_id, "arrival": card.logical_object_id,
                        "snapshot": token_copy_snapshot(host, card)})
    if not receipt:
        return CommittedQuantityFollowup(())
    item.context[_COPY_SET_RECEIPT] = receipt
    return CommittedQuantityFollowup((FrozenMap(recipe.followup_effect()),))


def _create_committed_copies(host, item, intent, recipe):
    """Apply one exception per public snapshot, then replace and enter the entire batch."""
    from ..copied_token_aura_entry import copied_aura_token_selections, clear_copied_aura_token_selections
    from ..token_copy_runtime import _recipe_snapshot
    from ..token_creation import _create_token_specs, _token_specification_inputs

    receipt = item.context.get(_COPY_SET_RECEIPT)
    if not isinstance(receipt, (list, tuple)) or not receipt:
        raise GameRuleError("Graveyard copy set has no committed exiles")
    tokens, sources = [], {}
    seen, types, subtypes = set(), set(), set()
    exception = recipe.recipe().exception
    for entry in receipt:
        ref = entry["ref"]
        original = item.context["target_snapshots"].get(ref)
        if (ref not in intent.announced_refs or ref in seen or not isinstance(original, Mapping)
                or original.get("object_id") != entry["object_id"] or original.get("zone") != "graveyard"
                or entry["arrival"] != f"{entry['object_id']}@{original['zone_change_counter'] + 1}"
                or entry["snapshot"]["annotations"]["copied_from"] != entry["object_id"]):
            raise GameRuleError("Graveyard copy receipt has a missing or repeated incarnation")
        seen.add(ref)
        snapshot = _recipe_snapshot(host, entry["snapshot"], exception)
        if snapshot is None:
            continue
        specs, model_types, model_subtypes, model_sources = _token_specification_inputs(
            host, intent.actor, name="", quantity=1, tapped=False, attacking=None, attacking_groups=(),
            battle_protector=None, copy_of=ref, copy_source_zone="exile", copy_snapshot=snapshot,
            characteristics=None, temporary_keywords=(), aura_target_ref=None,
        )
        if specs:
            tokens.extend(specs)
            types.update(model_types)
            subtypes.update(model_subtypes)
            sources.update((source.object_id, source) for source in model_sources)
    if tokens:
        _create_token_specs(
            host, intent.actor, token_specs=tuple(tokens), created_types=types, created_subtypes=subtypes,
            replacement_sources=tuple(sources.values()), base_name="", base_quantity=len(tokens), reason=intent.reason,
            replacement_selections=intent.replacement_selections, copied_aura_selections=copied_aura_token_selections(item),
        )
        clear_copied_aura_token_selections(item)


def _copy_token_target_snapshot(host, item, actor, ref, recipe):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    kind = "triggered_ability" if recipe.requires_committed_exile else "activated_ability"
    closed = is_closed_committed_combat_copy if recipe.requires_committed_exile else is_closed_graveyard_exile_token_activation
    if (item is None or item.controller != actor or item.kind not in {kind, kind + "_copy"}
            or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (ref,) or program is None or not host.semantic_program_is_current_trusted(program)
            or not closed(program) or thaw_value(program.effects[0]) != recipe.effect()):
        raise GameRuleError("Graveyard exile copy needs its revalidated original target")
    if DESERT_COPY_CAPABILITY in program.capability_dependencies:
        from .announced_graveyard_copy import announced_graveyard_copy_target_schema

        override = item.context.get("target_schema_override")
        if (type(item.x_value) is not int or item.x_value < 0 or not isinstance(override, Mapping)
                or type(override.get("mana_value")) is not int
                or thaw_value(override) != announced_graveyard_copy_target_schema(item.x_value)):
            raise GameRuleError("The graveyard copy lost its announced target value")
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
    if recipe.announced_set:
        raise GameRuleError("Set-based graveyard copying cannot use a single-card receipt")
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
