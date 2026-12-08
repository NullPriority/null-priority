"""Owned legendary graveyard play until cleanup from a paid activated source."""
from collections.abc import Mapping
from _quorune_rules_native import native_fixed_activation_profile, native_legendary_graveyard_play_text, native_turn_result_fields
from ..activation_cost_choice import CostChoice
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap,thaw_value
from .owned_graveyard_turn_play import LEGENDARY_INCARNATIONS_VERSION, OPERATION

CAPABILITY='casting.permission.owned_legendary_graveyard_until_cleanup'
MECHANIC='owned-legendary-graveyard-turn-play'
FIELD='owned_legendary_graveyard_turn_play_v1'
DEPENDENCIES=(CAPABILITY,'activation.selected_zone_change.fixed','zone.change.destination_replacement')


def cost_choice():return CostChoice(kind='exile_one_from_graveyard',count=2,zone='graveyard',
    predicate=FrozenMap(ObjectQuerySpec(zones=('graveyard',),owner='$actor',known_to_actor=True,
        supertypes_all=('legendary',)).to_dict()))


def is_ability(ability):
    return native_legendary_graveyard_play_text(' '.join(ability.cost_text.split()),' '.join(ability.effect_text.split()))


def valid_ability(ability):
    return is_ability(ability) and native_fixed_activation_profile(
        ability, (cost_choice(),), (), ("compiled_cost",),
        ("mana_ability", "sorcery_speed", "complex_symbols", "activation_conditions", "tap_source",
         "untap_source", "sacrifice_source", "exile_source", "discard_source", "life_payment", "energy_payment",
         "random_discard_payment", "mana_cost_options", "waterbend", "power_up", "forecast", "reconfigure",
         "boast", "mill_library_cost", "granting_attachment_payment", "source_counter_placement_cost"),
        ("activation_limit", "loyalty_delta", "target_schema", "crew_threshold", "saddle_threshold"),
    )


def effect():return {'op':OPERATION,'schema_version':LEGENDARY_INCARNATIONS_VERSION,'player':'$controller'}


def validate_effect(value,*,actor='$controller'):
    if (not isinstance(value,Mapping) or type(value.get('schema_version')) is not int
            or FrozenMap(value)!=FrozenMap({**effect(),'player':actor})):
        raise ValueError('Legendary graveyard play requires its exact controller instruction')


def valid_cost(cost):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed
    if not isinstance(cost,Mapping):return False
    value = dict(thaw_value(cost))
    if (value.get('text','').casefold()!='exile two legendary cards from your graveyard'
            or value.get('choices')!=[cost_choice().compact()]):return False
    value.update(text='{T}',tap_source=True,choices=[])
    return plain_tap_activation_price_is_closed(value)


def node_capabilities(effects,target_schema,active_zone,cost_schema):
    if (native_turn_result_fields(effects, target_schema, (effect(),), None)
            and active_zone=='battlefield' and valid_cost(cost_schema)):
        return DEPENDENCIES
    return ()


def template(ability):
    if not valid_ability(ability):return None
    return 'owned-legendary-graveyard-turn-play-v1',(effect(),),None,(MECHANIC,)


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(
        effect.get('op') == OPERATION and effect.get('schema_version') == LEGENDARY_INCARNATIONS_VERSION
        for effect in program.effects
    ):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    if ((program.event,program.active_zone)!=('activate','battlefield') or len(program.handlers)!=1
            or program.event_condition is not None or program.trigger_limit is not None or program.provenance.get('granted_only')):
        raise ValueError('Legendary graveyard play requires its original activation')
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    required=node_capabilities(program.effects,program.target_schema,program.active_zone,program.cost_schema)
    if (not required or not valid_ability(ability) or ability.builtin_semantic_key!=program.key
            or program.ability_id!=f'ability:{ability.ability_id}'
            or FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema)):
        raise ValueError('Legendary graveyard play lost its exact selection price')
    return required


def grant(host,value,*,actor,reason):
    source=ResolutionEffectSource.from_effect(value)
    item=next((entry for entry in host.state.stack if entry.ref==source.stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    expected={**effect(),'player':actor}
    if (item is None or item.kind not in {'activated_ability','activated_ability_copy'} or item.controller!=actor
            or item.context.get('currently_resolving') is not True or item.targets or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies) or source.object_id!=item.source_object_id
            or {k:v for k,v in thaw_value(value).items() if k not in {'reason','_runtime_source'}}!=expected):
        raise GameRuleError('Legendary graveyard play lost its admitted resolving activation')
    identities=[]
    for object_id in host.state.players[actor].zones['graveyard']:
        card=host.state.cards.get(object_id)
        if card is None or card.zone!='graveyard' or card.owner!=actor or not card.is_card_object or card.face_down:
            raise GameRuleError('The original owned graveyard changed before the grant')
        data=host._effective_card_data(card)
        if 'legendary' in host._type_parts(str(data.get('type_line') or ''))[2]:
            identities.append(card.logical_object_id)
    if len(identities)!=len(set(identities)) or any(type(value) is not str or not value for value in identities):
        raise GameRuleError('The legendary graveyard grant requires distinct current incarnations')
    row={'schema_version':1,'controller':actor,'turn_sequence':host.state.turn_sequence,
         'program_key':program.key,'source':source.to_dict(),'identities':identities}
    host.state.players[actor].stats.setdefault(FIELD,[]).append(row)
    host._log(actor,'permission.play','Legendary cards in the graveyard may be played this turn.',
        {'player':actor,'reason':reason},importance=2,changed_players=[actor])
    return None


def permitted(host,seat,card):
    player=host.state.players.get(seat)
    if player is None or not player.in_game or card.owner!=seat or card.zone!='graveyard' or not card.is_card_object or card.face_down:
        return False
    entries=player.stats.get(FIELD,())
    if not isinstance(entries,(tuple,list)):return False
    for row in entries:
        if (not isinstance(row,Mapping) or set(row)!={'schema_version','controller','turn_sequence','program_key','source','identities'}
                or type(row['schema_version']) is not int or row['schema_version']!=1 or row['controller']!=seat
                or type(row['turn_sequence']) is not int or row['turn_sequence']!=host.state.turn_sequence):continue
        identities=row['identities']
        if (not isinstance(identities,(tuple,list)) or any(type(value) is not str or not value for value in identities)
                or len(identities)!=len(set(identities)) or card.logical_object_id not in identities):continue
        try:ResolutionEffectSource.from_effect({'_runtime_source':row['source']})
        except (TypeError,ValueError,KeyError):continue
        program=host.semantics.get(row['program_key'])
        if program is not None and host.semantic_program_is_current_trusted(program):
            try:required=runtime_dependencies(program)
            except (TypeError,ValueError,KeyError):continue
            if required and set(required)<=set(program.capability_dependencies):return True
    return False
