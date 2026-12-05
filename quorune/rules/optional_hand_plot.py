"""Optional private nonland hand exile with the shared external Plot lifecycle."""
from collections.abc import Mapping
from dataclasses import dataclass
from _quorune_rules_native import native_optional_plot_hand_text,native_plot_hand_eligible
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap,freeze_value

CAPABILITY='casting.lifecycle.optional_hand_plot_mana_value_three'
MECHANIC='optional-hand-nonland-plot-three'
OPERATION='optional_hand_nonland_plot_three'
DEPENDENCIES=(CAPABILITY,'casting.lifecycle.fixed_public','casting.lifecycle.fixed_zone_cast',
    'zone.change.destination_replacement','trigger.placement.apnap')


def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}
def template(text):
    if not native_optional_plot_hand_text(' '.join(text.split())):return None
    return 'optional-hand-nonland-plot-three-v1',(effect(),),None,(MECHANIC,)


def node_capabilities(*,effects,target_schema,mechanic_ids):
    if target_schema is None and MECHANIC in mechanic_ids and len(effects)==1 and FrozenMap(effects[0])==FrozenMap(effect()):
        return DEPENDENCIES
    return ()


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(e.get('op')==OPERATION for e in program.effects):return ()
    required=node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    if (not required or (program.event,program.active_zone)!=('permanent.enter.self','battlefield')
            or not program.ability_id.startswith('trigger:') or program.event_condition is not None
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError('Optional hand Plot needs its original untargeted self-entry trigger')
    return required


@dataclass(frozen=True,slots=True)
class OptionalHandPlotIntent:
    actor:str
    stack_ref:str
    ref:str
    logical_object_id:str
    replacement_selections:tuple=()
    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.actor,self.stack_ref,self.ref,self.logical_object_id)):
            raise ValueError('Hand Plot needs its original private card and resolving source')
        selections=freeze_value(self.replacement_selections,field='hand Plot replacements')
        if not isinstance(selections,tuple):raise ValueError('Hand Plot replacements must be a sequence')
        object.__setattr__(self,'replacement_selections',selections)
    def identity(self):return {'actor':self.actor,'stack_ref':self.stack_ref,'ref':self.ref,'logical_object_id':self.logical_object_id}


def decode_intent(value):
    if not isinstance(value,Mapping) or set(value)!={'actor','stack_ref','ref','logical_object_id'}:
        raise ValueError('Hand Plot replacement identity has closed fields')
    return OptionalHandPlotIntent(**value).identity()


def execute(host,intent):
    from ..cast_lifecycles import externally_plotted_cast_spec
    from ..public_quantity_reductions import public_mana_value
    from ..zone_object_state import mark_fixed_zone_cast_designation
    from ..zone_transitions import ZoneTransitionOwner
    item=next((entry for entry in host.state.stack if entry.ref==intent.stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {'triggered_ability','triggered_ability_copy'} or item.controller!=intent.actor
            or item.context.get('currently_resolving') is not True or item.targets or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('Hand Plot lost its original trusted entry trigger')
    card=next((c for c in host.state.cards.values() if c.ref==intent.ref),None)
    if card is None or card.zone!='hand' or card.owner!=intent.actor or card.logical_object_id!=intent.logical_object_id:
        raise GameRuleError('The private hand incarnation changed before exile')
    data=host._effective_card_data(card);types,_,_=host._type_parts(str(data.get('type_line') or ''))
    value=public_mana_value(data)
    if not native_plot_hand_eligible(sorted(types),float(value),card.is_card_object):
        raise GameRuleError('The selected card is not an eligible nonland card')
    prior=card.logical_object_id
    ZoneTransitionOwner(host).move_card(card.object_id,'exile',reason='Plot from hand',semantic_events=True,
        replacement_selections=intent.replacement_selections)
    current=host.state.cards.get(card.object_id)
    if current is not None and current.zone=='exile' and current.logical_object_id!=prior and current.is_card_object:
        mark_fixed_zone_cast_designation(current,spec=externally_plotted_cast_spec(),
            turn_sequence=host.state.turn_sequence,viewers=host.seats)
    return None
