"""Optional private nonland hand exile with the shared external Plot lifecycle."""
from dataclasses import dataclass
from ..native_rules import native
native_optional_plot_hand_text = native.native_optional_plot_hand_text
native_plot_hand_eligible = native.native_plot_hand_eligible
native_port_c10_plot_effect = native.native_port_c10_plot_effect
native_port_c10_plot_node = native.native_port_c10_plot_node
native_port_c10_plot_parent = native.native_port_c10_plot_parent
native_port_c10_plot_intent = native.native_port_c10_plot_intent
native_port_c10_plot_live_item = native.native_port_c10_plot_live_item
native_port_c10_plot_live_card = native.native_port_c10_plot_live_card
native_port_c10_plot_did_exile = native.native_port_c10_plot_did_exile
native_port_c10_plot_template = native.native_port_c10_plot_template
from ..errors import GameRuleError
from ..replacement.immutable import freeze_value

CAPABILITY='casting.lifecycle.optional_hand_plot_mana_value_three'
MECHANIC='optional-hand-nonland-plot-three'
OPERATION='optional_hand_nonland_plot_three'
DEPENDENCIES=(CAPABILITY,'casting.lifecycle.fixed_public','casting.lifecycle.fixed_zone_cast',
    'zone.change.destination_replacement','trigger.placement.apnap')


def effect():return native_port_c10_plot_effect()
def template(text):
    if not native_optional_plot_hand_text(' '.join(text.split())):return None
    return native_port_c10_plot_template()


def node_capabilities(*,effects,target_schema,mechanic_ids):
    return DEPENDENCIES if native_port_c10_plot_node(effects,target_schema,mechanic_ids) else ()


def runtime_dependencies(program):
    state=native_port_c10_plot_parent(program)
    if state==0:return ()
    if state<0:
        raise ValueError('Optional hand Plot needs its original untargeted self-entry trigger')
    return DEPENDENCIES


@dataclass(frozen=True,slots=True)
class OptionalHandPlotIntent:
    actor:str
    stack_ref:str
    ref:str
    logical_object_id:str
    replacement_selections:tuple=()
    def __post_init__(self):
        if not native_port_c10_plot_intent(self.identity()):
            raise ValueError('Hand Plot needs its original private card and resolving source')
        selections=freeze_value(self.replacement_selections,field='hand Plot replacements')
        if not isinstance(selections,tuple):raise ValueError('Hand Plot replacements must be a sequence')
        object.__setattr__(self,'replacement_selections',selections)
    def identity(self):return {'actor':self.actor,'stack_ref':self.stack_ref,'ref':self.ref,'logical_object_id':self.logical_object_id}


def decode_intent(value):
    if not native_port_c10_plot_intent(value):
        raise ValueError('Hand Plot replacement identity has closed fields')
    return OptionalHandPlotIntent(**value).identity()


def execute(host,intent):
    from ..cast_lifecycles import externally_plotted_cast_spec
    from ..public_quantity_reductions import public_mana_value
    from ..zone_object_state import mark_fixed_zone_cast_designation
    from ..zone_transitions import ZoneTransitionOwner
    item=next((entry for entry in host.state.stack if entry.ref==intent.stack_ref),None)
    program=host.semantics.get(item.semantic_key) if item is not None else None
    if (not native_port_c10_plot_live_item(item,intent.actor) or program is None
            or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or not set(DEPENDENCIES)<=set(program.capability_dependencies)):
        raise GameRuleError('Hand Plot lost its original trusted entry trigger')
    card=next((c for c in host.state.cards.values() if c.ref==intent.ref),None)
    if not native_port_c10_plot_live_card(card,intent.actor,intent.logical_object_id):
        raise GameRuleError('The private hand incarnation changed before exile')
    data=host._effective_card_data(card);types,_,_=host._type_parts(str(data.get('type_line') or ''))
    value=public_mana_value(data)
    if not native_plot_hand_eligible(sorted(types),float(value),card.is_card_object):
        raise GameRuleError('The selected card is not an eligible nonland card')
    prior=card.logical_object_id
    ZoneTransitionOwner(host).move_card(card.object_id,'exile',reason='Plot from hand',semantic_events=True,
        replacement_selections=intent.replacement_selections)
    current=host.state.cards.get(card.object_id)
    if native_port_c10_plot_did_exile(current,prior):
        mark_fixed_zone_cast_designation(current,spec=externally_plotted_cast_spec(),
            turn_sequence=host.state.turn_sequence,viewers=host.seats)
    return None
