"""Closed projection of one target-derived recipient onto an existing result."""
from collections.abc import Mapping
from copy import deepcopy

from ..target_controller_information import (
    TARGET_CONTROLLER_INFORMATION_KIND, TARGET_CONTROLLER_INFORMATION_CAPABILITY, TARGET_CONTROLLER_INFORMATION_MECHANIC,
    TARGET_OWNER_INFORMATION_KIND, TARGET_OWNER_INFORMATION_CAPABILITY, TARGET_OWNER_INFORMATION_MECHANIC,
    controller_reference_index, owner_reference_index, target_controller_reference,
)

_KINDS = {TARGET_CONTROLLER_INFORMATION_KIND,TARGET_OWNER_INFORMATION_KIND}
_PLAYER_SCHEMA = {'zones':['player'],'categories':['player'],'count':1,'player_relation':'any'}
_COUNTER_SCHEMA = {'zones':['player'],'categories':['player'],'count':1}
_PREFIX_OPS = {'destroy','exile_permanent','bounce','move','exile_public_graveyard_card'}
TARGET_SACRIFICE_POWER_FIELD = "target_sacrifice_power_version"
TARGET_SACRIFICE_POWER_CAPABILITY = "resolution.effect_program.target_sacrifice_power_tokens"


def contains_target_recipient_information(effect):
    if not isinstance(effect,Mapping):return False
    values = [effect.get('player'),effect.get('target'),effect.get('controller')]
    players = effect.get('players')
    if isinstance(players,(list,tuple)):values.extend(players)
    return any(isinstance(value,Mapping) and value.get('kind') in _KINDS for value in values)


def target_owner_shuffle_schema():
    from ..compiler.direct_target import direct_permanent_target_spec

    return direct_permanent_target_spec("target nonland permanent").to_target_schema()


def uses_target_owner_shuffle(effect):
    return isinstance(effect, Mapping) and effect.get("op") == "shuffle_into_library" and effect.get("card") == "$target.0"


def _opposing_owner_shuffle(effect, schema):
    """This one opposing target is valid only for a standalone activation."""
    from ..compiler.direct_target import DirectPermanentTargetSpec
    from ..replacement.immutable import thaw_value

    if not uses_target_owner_shuffle(effect) or set(effect) != {"op", "card"}:
        return False
    try:
        target = DirectPermanentTargetSpec.from_target_schema(thaw_value(schema))
    except (TypeError, ValueError):
        return False
    return target == DirectPermanentTargetSpec(types_any=("creature", "planeswalker"), controller_relation="opponent")


def _shuffle_draw_target(schema):
    from ..replacement.immutable import thaw_value

    return (isinstance(schema, Mapping) and type(schema.get("count")) is int
            and thaw_value(schema) == target_owner_shuffle_schema())


def target_recipient_prefix_is_closed(effect,schema,relation):
    if uses_target_owner_shuffle(effect):
        return (relation == "owner" and set(effect) == {"op", "card"}
                and (_shuffle_draw_target(schema) or _opposing_owner_shuffle(effect, schema)))
    if (not isinstance(effect,Mapping) or effect.get('op') not in _PREFIX_OPS
            or effect.get('card') != '$target.0' or not isinstance(schema,Mapping)
            or type(schema.get('count')) is not int or schema['count'] != 1 or schema.get('up_to')):return False
    if effect['op']=='move' and effect.get('destination')!='library':return False
    if relation=='controller':return schema.get('zones')==['battlefield'] and schema.get('categories')==['permanent']
    if relation!='owner':return False
    return ((schema.get('zones')==['battlefield'] and schema.get('categories')==['permanent'])
        or effect['op']=='exile_public_graveyard_card' and schema.get('zones')==['graveyard'] and schema.get('categories')==['card'])


def _fixed_result_shape(effect,schema):
    if not isinstance(effect,Mapping):return False
    op=effect.get('op')
    if op=='give_control':
        from ..recipient_control_model import validate_recipient_control_effect
        try:validate_recipient_control_effect(effect)
        except (TypeError,ValueError):return False
        return (effect['schema_version']==1 and schema==_PLAYER_SCHEMA and effect['controller']=='$target.0'
            and effect['card']=='$source.zone_object' and effect['source']=='$source')
    if op in {'draw','life','lose_life','create_token'}:
        field={'draw':'count','life':'delta','lose_life':'amount','create_token':'quantity'}[op]
        recipient='controller' if op=='create_token' else 'player'
        return schema is None and effect.get(recipient)=='$controller' and type(effect.get(field)) is int
    if op == 'manifest_card':
        return (schema is None and effect.get("mode") in {"top", "dread"}
                and effect == {"op": "manifest_card", "player": "$controller", "mode": effect["mode"]})
    if op=='choose_cards_apnap':
        return (schema==_PLAYER_SCHEMA and effect.get('players')==['$target.0']
            and effect.get('target')=='$target.0' and type(effect.get('count')) is int)
    if op=='place_player_counters':
        return schema==_COUNTER_SCHEMA and effect.get('target')=='$target.0' and type(effect.get('amount')) is int
    return False


def bind_fixed_recipient_result(effect,schema,recipient):
    if not _fixed_result_shape(effect,schema):return None
    bound=deepcopy(dict(effect))
    if bound['op'] == 'manifest_card' and recipient.get('kind') != TARGET_CONTROLLER_INFORMATION_KIND:
        return None
    if bound['op']=='choose_cards_apnap':
        bound['players']=[dict(recipient)];bound.pop('target')
    elif bound['op']=='give_control':
        if recipient.get('kind')!=TARGET_CONTROLLER_INFORMATION_KIND:return None
        bound.update(schema_version=2,controller=dict(recipient))
    else:
        field='controller' if bound['op']=='create_token' else 'target' if bound['op']=='place_player_counters' else 'player'
        bound[field]=dict(recipient)
    return bound


def _restored_result(result):
    if not isinstance(result,Mapping):return None
    restored=deepcopy(dict(result));op=result.get('op')
    if op=='choose_cards_apnap':
        players=result.get('players')
        if not isinstance(players,(list,tuple)) or len(players)!=1 or 'target' in result:return None
        reference=players[0];restored['players']=['$target.0'];restored['target']='$target.0';schema=_PLAYER_SCHEMA
    elif op=='place_player_counters':
        reference=result.get('target');restored['target']='$target.0';schema=_COUNTER_SCHEMA
    elif op=='give_control':
        from ..recipient_control_model import validate_recipient_control_effect
        try:validate_recipient_control_effect(result)
        except (TypeError,ValueError):return None
        if result['schema_version']!=2:return None
        reference=result['controller'];restored.update(schema_version=1,controller='$target.0');schema=_PLAYER_SCHEMA
    else:
        field='controller' if op=='create_token' else 'player'
        reference=result.get(field);restored[field]='$controller';schema=None
    if not _fixed_result_shape(restored,schema) or not isinstance(reference,Mapping):return None
    kind=reference.get('kind')
    try:
        index=(controller_reference_index(reference) if kind==TARGET_CONTROLLER_INFORMATION_KIND else
            owner_reference_index(reference) if kind==TARGET_OWNER_INFORMATION_KIND else -1)
    except ValueError:return None
    if index!=0:return None
    relation='controller' if kind==TARGET_CONTROLLER_INFORMATION_KIND else 'owner'
    return restored,schema,relation


def target_recipient_result_node_capabilities(*,effects,target_schema,mechanic_ids):
    from ..compiler.target_recipient_results import TARGET_RECIPIENT_RESULT_CAPABILITY,TARGET_RECIPIENT_RESULT_MECHANIC
    from ..compiler.bound_effect_programs import BOUND_EFFECT_PROGRAM_CAPABILITY,BOUND_EFFECT_PROGRAM_MECHANIC
    from ..compiler.closed_effect_programs import CLOSED_EFFECT_PROGRAM_MECHANIC
    from .fixed_effect_clause_shapes import closed_effect_component_capabilities
    mechanics=set(mechanic_ids)
    if (len(effects)!=2 or not {TARGET_RECIPIENT_RESULT_MECHANIC,BOUND_EFFECT_PROGRAM_MECHANIC,CLOSED_EFFECT_PROGRAM_MECHANIC}<=mechanics):return ()
    projected=_restored_result(effects[1])
    if projected is None:return ()
    restored,schema,relation=projected
    if uses_target_owner_shuffle(effects[0]) and (
        not _shuffle_draw_target(target_schema) or restored.get("op") != "draw" or restored.get("count") != 2
    ):
        return ()
    information=(TARGET_CONTROLLER_INFORMATION_CAPABILITY,TARGET_CONTROLLER_INFORMATION_MECHANIC) if relation=='controller' else (
        TARGET_OWNER_INFORMATION_CAPABILITY,TARGET_OWNER_INFORMATION_MECHANIC)
    if information[1] not in mechanics or not target_recipient_prefix_is_closed(effects[0],target_schema,relation):return ()
    prefix=closed_effect_component_capabilities(effects[:1],target_schema=target_schema,mechanics=mechanics)
    if restored.get("op") == "manifest_card":
        from ..compiler.direct_target import direct_permanent_target_spec
        from ..replacement.immutable import thaw_value
        from .manifest_shapes import manifest_node_capabilities

        if (relation != "controller"
                or thaw_value(target_schema) != direct_permanent_target_spec("target creature").to_target_schema()):
            return ()
        if restored["mode"] == "dread":
            from ..compiler.destruction_templates import TargetedDestructionEffectTemplate

            ordinary_destroy = TargetedDestructionEffectTemplate(direct_permanent_target_spec("target creature"))
            if effects[0] != ordinary_destroy.effects[0]:
                return ()
        elif effects[0] != {"op": "exile_permanent", "card": "$target.0"}:
            return ()
        result = manifest_node_capabilities(effects=(restored,), target_schema=schema, mechanics=mechanics)
    else:
        result = closed_effect_component_capabilities((restored,), target_schema=schema, mechanics=mechanics)
    if not prefix or not result:return ()
    return tuple(sorted({TARGET_RECIPIENT_RESULT_CAPABILITY,BOUND_EFFECT_PROGRAM_CAPABILITY,
        'resolution.effect_program.closed_components',information[0],*prefix,*result}))


def target_sacrifice_power_effect():
    return {"op": "sacrifice", "card": "$target.0", TARGET_SACRIFICE_POWER_FIELD: 1}


def target_sacrifice_power_node_capabilities(*, effects, target_schema, cost_schema=None):
    if (cost_schema is not None or len(effects) != 2
            or not all(isinstance(effect, Mapping) for effect in effects)):
        return ()
    first, second = effects
    if first != target_sacrifice_power_effect() or type(first.get(TARGET_SACRIFICE_POWER_FIELD)) is not int:
        return ()
    from ..compiler.bound_effect_programs import BOUND_EFFECT_PROGRAM_CAPABILITY
    from .closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_CAPABILITY
    from ..compiler.direct_target import direct_permanent_target_spec
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities, token_creation_component_mechanics

    if (not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or target_schema != direct_permanent_target_spec("target creature").to_target_schema()
            or set(second) != {"op", "controller", "quantity", "name", "characteristics"}
            or second["op"] != "create_token" or second["controller"] != target_controller_reference()):
        return ()
    try:
        quantity = ScalarEffectAmountSpec.from_dict(second["quantity"])
        if controller_reference_index(second["controller"]) != 0:
            return ()
    except (TypeError, ValueError):
        return ()
    if quantity != ScalarEffectAmountSpec(ScalarAmountOrigin.TARGET, characteristic="power"):
        return ()
    if (not isinstance(second["characteristics"], Mapping)
            or not str(second["characteristics"].get("type_line", "")).startswith("Token Creature")):
        return ()
    fixed = ({**second, "controller": "$controller", "quantity": 1},)
    mechanics = token_creation_component_mechanics(fixed, ())
    tokens = fixed_token_creation_node_capabilities(effects=fixed, target_schema=None, mechanic_ids=mechanics)
    if not tokens:
        return ()
    from ..compiler.target_recipient_results import TARGET_RECIPIENT_RESULT_CAPABILITY

    return tuple(sorted({TARGET_SACRIFICE_POWER_CAPABILITY, TARGET_RECIPIENT_RESULT_CAPABILITY,
        TARGET_CONTROLLER_INFORMATION_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, BOUND_EFFECT_PROGRAM_CAPABILITY,
        CLOSED_EFFECT_PROGRAM_CAPABILITY, "target.revalidate_resolution", "zone.change.destination_replacement", *tokens}))


def _target_sacrifice_power_dependencies(program):
    from .effect_shape_walkers import nested_effects

    handlers = getattr(program, "handlers", ())
    if not any(TARGET_SACRIFICE_POWER_FIELD in effect for effect in nested_effects((program.effects, handlers))):
        return ()
    required = target_sacrifice_power_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, cost_schema=program.cost_schema,
    )
    if not required or program.event != "resolve" or program.handlers or not program.ability_id.startswith("spell:"):
        raise ValueError("Target sacrifice power requires an ordinary spell with one exact creature and its token result")
    return required


def target_characteristic_token_node_capabilities(**shape):
    from .target_destruction_mana_value_tokens import target_destruction_mana_token_node_capabilities

    return (target_sacrifice_power_node_capabilities(**shape)
            or target_destruction_mana_token_node_capabilities(**shape))


def uses_target_recipient_manifest(effect):
    return (effect.get("op") == "manifest_card" and isinstance(effect.get("player"), Mapping))


def target_recipient_result_runtime_dependencies(program):
    """A new producer keeps its recipient contract even if annotations are removed."""
    from ..target_permanent_shuffle_reveal_model import WARP_MECHANIC, WARP_OPERATION
    from .effect_shape_walkers import nested_effects

    handlers = getattr(program, "handlers", ())
    if WARP_MECHANIC in program.coverage or any(
        effect.get("op") == WARP_OPERATION for effect in nested_effects((program.effects, handlers))
    ):
        from .library_result_capability_shapes import (
            is_closed_target_permanent_shuffle_reveal_program,
            target_permanent_shuffle_reveal_node_capabilities,
        )

        if not is_closed_target_permanent_shuffle_reveal_program(program):
            raise ValueError("Target-owner shuffle and reveal requires its complete ordinary spell recipe")
        return target_permanent_shuffle_reveal_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )

    from .controlled_artifact_token_result import controlled_artifact_result_program_dependencies
    from .target_destruction_mana_value_tokens import target_destruction_mana_token_program_dependencies

    if controlled_result := controlled_artifact_result_program_dependencies(program):
        return controlled_result
    if mana_tokens := target_destruction_mana_token_program_dependencies(program):
        return mana_tokens
    if sacrifice := _target_sacrifice_power_dependencies(program):
        return sacrifice
    from ..compiler.target_recipient_results import TARGET_RECIPIENT_RESULT_TEMPLATE

    shuffle = any(uses_target_owner_shuffle(effect) for effect in nested_effects((program.effects, handlers)))
    if shuffle and len(program.effects) == 1:
        from .public_zone_move_capability_shapes import (
            artifact_enchantment_owner_shuffle_is_closed, face_up_exile_owner_shuffle_is_closed,
            fixed_owner_zone_move_node_capabilities,
        )

        from .public_zone_move_capability_shapes import creature_owner_shuffle_is_closed
        if (creature_owner_shuffle_is_closed(program.effects[0], program.target_schema)
                or _opposing_owner_shuffle(program.effects[0], program.target_schema)):
            from ..compiler.activated_costs import activated_ability_cost, activated_ability_cost_capabilities
            from ..replacement.immutable import thaw_value
            from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
            from ..util import stable_json

            if ((program.event, program.active_zone) != ("activate", "battlefield")
                    or program.cost_schema is None or program.event_condition is not None
                    or program.trigger_limit is not None or len(handlers) != 1
                    or program.provenance.get("template_id") == TARGET_RECIPIENT_RESULT_TEMPLATE):
                raise ValueError("Owner shuffle requires a paid battlefield activation")
            ability = ActivatedAbilityCatalogHandler().validate(handlers[0])
            required = fixed_owner_zone_move_node_capabilities(
                effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
            )
            if (not required or ability.mana_ability or not ability.compiled_cost
                    or ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
                    or program.ability_id != f"ability:{ability.ability_id}"
                    or thaw_value(ability.target_schema) != thaw_value(program.target_schema)
                    or stable_json(activated_ability_cost(ability)) != stable_json(thaw_value(program.cost_schema))):
                raise ValueError("Owner shuffle requires its original nonmana activation, price and target")
            return tuple(sorted({*required, *activated_ability_cost_capabilities(ability)}))
        if artifact_enchantment_owner_shuffle_is_closed(program.effects[0], program.target_schema):
            if ((program.event, program.active_zone) != ("resolve", "stack")
                    or program.cost_schema is not None or program.event_condition is not None or handlers
                    or program.trigger_limit is not None or not program.ability_id.startswith("spell:")
                    or program.provenance.get("template_id") == TARGET_RECIPIENT_RESULT_TEMPLATE):
                raise ValueError("Standalone owner shuffle requires a single ordinary spell result")
            required = fixed_owner_zone_move_node_capabilities(
                effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
            )
            if not required:
                raise ValueError("Standalone owner shuffle requires the original permanent target")
            return required
        if face_up_exile_owner_shuffle_is_closed(program.effects[0], program.target_schema):
            if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
                    or program.cost_schema is not None or program.event_condition is not None or handlers):
                raise ValueError("Face-up exile shuffle requires its original source-entry ability")
            required = fixed_owner_zone_move_node_capabilities(
                effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
            )
            if not required:
                raise ValueError("Face-up exile shuffle requires its exact target and owner shuffle")
            return required
    if shuffle and (
        (program.event, program.active_zone) != ("resolve", "stack")
        or program.cost_schema is not None or handlers or not program.ability_id.startswith("spell:")
    ):
        raise ValueError("Target-owner shuffle and draw requires its complete spell resolution")
    manifest = any(uses_target_recipient_manifest(effect) for effect in nested_effects((program.effects, handlers)))
    if manifest and (
        (program.event, program.active_zone) != ("resolve", "stack")
        or program.cost_schema is not None or program.event_condition is not None or handlers
        or not program.ability_id.startswith("spell:") or len(program.effects) != 2
        or not uses_target_recipient_manifest(program.effects[-1])
    ):
        raise ValueError("Target-controller Manifest requires the original complete creature-removal spell resolution")
    if not (shuffle or manifest) and getattr(program,'provenance',{}).get('template_id')!=TARGET_RECIPIENT_RESULT_TEMPLATE:return ()
    from ..compiler.public_query_effect_amounts import public_query_amount_shape_context
    projected=public_query_amount_shape_context(program.effects,set(program.coverage),target_schema=program.target_schema)
    if projected is None:raise ValueError('Target-recipient production lost its closed amount recipe')
    effects,mechanics=projected
    required=target_recipient_result_node_capabilities(effects=effects,target_schema=program.target_schema,mechanic_ids=mechanics)
    if not required:raise ValueError('Target-recipient production lost its complete target and recipient recipe')
    return required
