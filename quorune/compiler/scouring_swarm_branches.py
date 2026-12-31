"""Bind the printed land-count alternative to the shared resolution owner."""
from ..native_rules import native
native_scouring_swarm_body = native.native_scouring_swarm_body
from ..replacement.immutable import FrozenMap
from .resolution_condition_templates import resolution_condition_template

NORMALIZED=("If there are seven or more land cards in your graveyard, create a tapped token that's a copy of this creature. "
            "Otherwise, create a tapped 1/1 black Insect creature token with flying.")

def template(binding,body,*,card_name,effect_template):
    expected={'all':[{'field':'previous_controller','op':'eq','value':'$source.controller'},
                     {'field':'types','op':'contains_any','value':['land']}]}
    if (binding.event.value!='permanent.sacrificed' or binding.active_zone!='battlefield'
        or FrozenMap(binding.event_condition or {})!=FrozenMap(expected) or body!=binding.body
        or not native_scouring_swarm_body(' '.join(body.split()))):return None
    result=resolution_condition_template(NORMALIZED,source_name=card_name,
        compile_component=lambda text:effect_template(text,card_name=card_name))
    if result is None or len(result[1])!=1:return None
    from ..resolution_conditions import CONDITIONAL_COPY_REFERENCE_SCHEMA_VERSION,validate_resolution_condition_instruction
    wrapper={**result[1][0],'schema_version':CONDITIONAL_COPY_REFERENCE_SCHEMA_VERSION}
    try:validate_resolution_condition_instruction(wrapper)
    except (TypeError,ValueError,KeyError):return None
    return result[0],(wrapper,),result[2],result[3]
