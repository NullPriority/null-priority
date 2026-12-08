"""Damage a mixed target, then its player discards and sacrifices in order."""
from _quorune_rules_native import native_damage_discard_sacrifice_source
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .source_references import SourceReferenceSpec

CAPABILITY = 'resolution.damage.target_player_or_planeswalker_discard_sacrifice'
OPERATION = 'damage_target_player_or_planeswalker_discard_sacrifice'
MECHANIC = 'damage-mixed-target-discard-sacrifice'
DEPENDENCIES = (CAPABILITY, 'target.revalidate_resolution', 'damage.source.stack_current_or_lki', 'damage.amount.positive',
    'damage.result.multitype_permanent', 'damage.result.player_life',
    'choice.affected_player.fixed_discard', 'choice.affected_player.fixed_sacrifice',
    'zone.change.destination_replacement')


def target_schema():
    return {'zones':['player','battlefield'], 'categories':['player','permanent'],
            'predicate':'player_or_planeswalker', 'count':1}


def effect():
    return {'op':OPERATION, 'schema_version':1, 'player':'$controller', 'target':'$target.0', 'source':'$source'}


def template(text, *, source_name):
    subject = native_damage_discard_sacrifice_source(' '.join(text.split()))
    if subject is None or not SourceReferenceSpec(source_name).matches(subject):
        return None
    return 'damage-mixed-target-discard-sacrifice-v1', (effect(),), target_schema(), (MECHANIC,'cr-115-targets')


def node_capabilities(effects, schema, mechanics, cost):
    from collections.abc import Mapping
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed

    if (MECHANIC not in mechanics or len(effects) != 1
            or FrozenMap(effects[0]) != FrozenMap(effect())
            or FrozenMap(schema or {}) != FrozenMap(target_schema())
            or not isinstance(cost, Mapping) or cost.get("tap_source") is not False
            or type(cost.get("loyalty_delta")) is not int or cost["loyalty_delta"] != -9
            or cost.get("text") not in ("-9", "−9")):
        return ()
    normalized = {**thaw_value(cost), "loyalty_delta": None, "tap_source": True, "text": "{T}"}
    return DEPENDENCIES if plain_tap_activation_price_is_closed(normalized) else ()


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(e.get('op')==OPERATION for e in program.effects):
        return ()
    required=node_capabilities(program.effects,program.target_schema,program.coverage,program.cost_schema)
    if (not required or (program.event,program.active_zone)!=('activate','battlefield')
            or not program.ability_id.startswith('ability:') or program.cost_schema is None
            or program.event_condition is not None or program.trigger_limit is not None or len(program.handlers)!=1):
        raise ValueError('The mixed-target sequence requires its original activated ability')
    from .linked_loyalty_exile_shapes import has_plain_loyalty_catalog
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if ability.loyalty_delta is None or not has_plain_loyalty_catalog(program, require_semantic_key=True):
        raise ValueError('The mixed-target result lost its exact paid loyalty ability')
    return required


def bind(host,item,raw):
    if raw.get('op')!=OPERATION:return raw
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {'activated_ability','activated_ability_copy'} or item.context.get('currently_resolving') is not True
            or item.context.get('targets_revalidated') is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies) or FrozenMap(raw)!=FrozenMap(effect())
            or len(item.targets)!=1 or item.targets[0] is None):
        raise ValueError('The mixed-target sequence lost its trusted legal target')
    target=item.targets[0]
    if target in host.state.players:
        recipient=target
    else:
        card=host._resolve_object(item.controller,target,zones={'battlefield'})
        data=host._effective_card_data(card)
        if 'planeswalker' not in host._type_parts(str(data.get('type_line') or ''))[0]:
            raise ValueError('The legal permanent target must be a planeswalker')
        recipient=data.get('controller',card.controller)
    if recipient not in host.active_seats:
        raise ValueError('The affected target player is no longer active')
    from .stack_damage_sources import bound_stack_damage_source
    source=bound_stack_damage_source(host,{'op':'damage','source':'$source'},item)
    if not source:raise ValueError('The original ability damage source is unavailable')
    return {**raw,**source,'player':item.controller,'target':target,'recipient':recipient}


def discard(actor,recipient):
    return {'op':'choose_cards_apnap','actor':actor,'players':[recipient],'zone':'hand',
        'predicate':ObjectQuerySpec(zones=('hand',)).to_dict(),'count':7,'then':'discard','hidden':True,
        'prompt':'Choose the required cards to discard.'}


def sacrifice(actor,recipient):
    return {'op':'choose_cards_apnap','actor':actor,'players':[recipient],'zone':'battlefield',
        'predicate':ObjectQuerySpec(zones=('battlefield',)).to_dict(),'count':7,'then':'sacrifice',
        'prompt':'Choose the required permanents to sacrifice.'}


def is_closed(program):
    try:required=runtime_dependencies(program)
    except (TypeError,ValueError,KeyError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
