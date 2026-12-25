"""One revalidated spell, nonland permanent, or graveyard card moves by its owner's choice."""
from ..native_rules import native
native_closed_turn_result = native.native_closed_turn_result
native_owner_library_mixed_text = native.native_owner_library_mixed_text
native_owner_library_mixed_target = native.native_owner_library_mixed_target
native_turn_result_fields = native.native_turn_result_fields
from ..replacement.immutable import FrozenMap
from .rdup_5_common import is_closed_native_program
CAPABILITY='zone.move.mixed_public_owner_library_position'
MECHANIC='mixed-owner-library-position'
PREDICATE='spell_nonland_permanent_or_graveyard_card'
OPERATION='mixed_target_owner_library_position'
MOVE_FIELD='mixed_owner_library_position_version'
TEMPLATE='mixed-target-owner-library-edge-v1'
ENTRY_TEMPLATE = "entry-optional-spell-owner-library-edge-v1"
ENTRY_ITEM_KINDS = {"triggered_ability", "triggered_ability_copy"}
DEPENDENCIES=(CAPABILITY,'target.revalidate_resolution','zone.change.destination_replacement','zone.single_owner_move.fixed_destination')
ENTRY_DEPENDENCIES = (*DEPENDENCIES, "trigger.event.normalized_zone_change",
                      "trigger.effect.fixed_event", "trigger.placement.apnap")

def target_schema():return {'zones':['stack','battlefield','graveyard'],'categories':['spell','permanent','card'],
    'predicate':PREDICATE,'source_exclusion':True,'count':1}
def entry_target_schema():
    return {"zones": ["stack"], "categories": ["spell"], "types_any": ["creature", "planeswalker"],
            "source_exclusion": True, "up_to": 1}

def effect():return {'op':OPERATION,'schema_version':1,'target':'$target.0'}
def template(text):
    if not native_owner_library_mixed_text(' '.join(text.split())):return None
    return TEMPLATE,(effect(),),target_schema(),(MECHANIC,'cr-115-targets')
def node_dependencies(effects,schema,mechanics):
    if MECHANIC not in mechanics or not native_turn_result_fields(effects, schema, (effect(),), target_schema()):
        return ()
    return DEPENDENCIES

def entry_trigger_node(*, node_id, line, material_line, span, card_name, capability_registry,
                       capability_profile, residuals):
    from ..native_rules import native
    native_entry_spell_owner_library_text = native.native_entry_spell_owner_library_text

    if not native_entry_spell_owner_library_text(" ".join(material_line.split())):
        return None
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode, append_residual

    gate = explicit_capabilities_gate(ENTRY_DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Source entry requires one optional spell and that spell owner's library-edge choice",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter.self", effects=(effect(),), target_schema=entry_target_schema(),
        template_id=ENTRY_TEMPLATE, lowerable=True, exact=not blocked, residual_ids=blocked,
        mechanics=("cr-603-handling-triggered-abilities", MECHANIC, "cr-115-targets"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )

def runtime_dependencies(program):
    if not any(e.get('op')==OPERATION for e in program.effects):return ()
    if native_closed_turn_result(program, ("trigger:", "permanent.enter.self", "battlefield"),
            ((effect(),), entry_target_schema(), None), (MECHANIC,), ENTRY_TEMPLATE):
        return ENTRY_DEPENDENCIES
    if native_closed_turn_result(program, ("spell:", "resolve", "stack"),
            ((effect(),), target_schema(), None), (MECHANIC,), None):
        return DEPENDENCIES
    raise ValueError("Owner library choice requires its exact original resolving target")

def has_choice_source(item, program):
    return bool(
        (item.kind in {"spell", "spell_copy"} and program.ability_id.startswith("spell:"))
        or (item.kind in ENTRY_ITEM_KINDS and program.ability_id.startswith("trigger:"))
    )

def bind(host,item,raw):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (FrozenMap(raw) != FrozenMap(effect()) or item.context.get("currently_resolving") is not True
        or item.context.get("targets_revalidated") is not True or program is None
        or not has_choice_source(item, program) or not host.semantic_program_is_current_trusted(program)
        or not runtime_dependencies(program)):
        raise ValueError("Owner choice lost its original revalidated target")
    if not item.targets and item.kind in ENTRY_ITEM_KINDS:
        return None
    if len(item.targets) != 1:
        raise ValueError("Owner library choice requires exactly one selected object")
    ref=item.targets[0]
    if ref is None:return None
    stack=next((entry for entry in host.state.stack if entry.ref==ref and entry.kind in {'spell','spell_copy'}),None)
    card=host.state.cards.get(stack.card_object_id or '') if stack is not None else next((c for c in host.state.cards.values() if c.ref==ref),None)
    if card is None or card.owner not in host.active_seats:return None
    zone=card.zone;types,_,_=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
    category='spell' if stack is not None else 'permanent' if zone=='battlefield' else 'card'
    if item.kind in ENTRY_ITEM_KINDS:
        from ..target_source import stack_targeting_source

        if stack is None or not {"creature", "planeswalker"}.intersection(
            stack_targeting_source(host, stack).card_types or (),
        ):
            raise ValueError("Owner library choice lost its creature or planeswalker spell")
    if not native_owner_library_mixed_target(zone,category,'land' in types) or card.phased_out:
        raise ValueError('The original target no longer meets its mixed public role')
    return {'op':OPERATION,'schema_version':1,'player':card.owner,'target':ref,'card':card.ref,'object_id':card.object_id,
        'logical_object_id':card.logical_object_id,'zone':zone,'stack_ref':stack.ref if stack is not None else None,'controller':item.controller}

def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)
