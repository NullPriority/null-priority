"""Compile the exact command-zone Elf-cast emblem child."""
from ..native_rules import native
native_tyvar_elf_emblem = native.native_tyvar_elf_emblem
from ..rules.tyvar_elf_emblem import DEPENDENCIES,condition,effects
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode

def child(body,*,node_id,span,registry,profile):
    if not native_tyvar_elf_emblem(' '.join(body.split())):return None
    gate=explicit_capabilities_gate(DEPENDENCIES,capability_registry=registry,capability_profile=profile)
    if gate.blockers or gate.closure is None:return None
    return OracleNode(node_id=node_id,kind='triggered_ability',text=body,span=span,active_zone='command',
        event='spell.cast',event_condition=condition(),lowerable=True,exact=True,template_id='emblem-elf-spell-haste-draw-v1',
        effects=effects(), **gate.node_capabilities(closure_is_not_none=True))
