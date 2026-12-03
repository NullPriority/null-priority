from __future__ import annotations

"""Source-spanned creation of independently closed command-zone abilities."""

from dataclasses import replace
from . import regex_working_set as re

from ..emblem_program_model import CompiledEmblemSpec, EmblemAbilityProgram, EMBLEM_CHILD_COVERAGE, EMBLEM_PROGRAM_CAPABILITY
from ..emblem_program_model import (
    EMBLEM_LAND_MANA_CAPABILITY, EMBLEM_LAND_MANA_COVERAGE, EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY,
    EMBLEM_THEN_LAND_SEARCH_MECHANIC, is_exact_permanent_recovery_for_emblem,
)
from ..received_damage_model import is_command_fixed_damage_remainder
from .dependency_gate import explicit_capabilities_gate, dependency_gate
from .generated_program_identity import generated_ability_id
from .runtime_templates import StaticRuntimeTemplate, static_runtime_template
from .turn_cast_grants import command_graveyard_cast_grant_handler
from .static_runtime_nodes import runtime_handler_node
from .fixed_counter_trigger_nodes import fixed_typed_event_effect_trigger_node
from .ir_model import OracleNode


def _emblem_child(body, *, node_id, span, registry, profile, effects, trusted_mechanics, command_hand_size=False):
    residuals = []
    command_cast = command_graveyard_cast_grant_handler(body)
    command_step = _command_emblem_step_template(body)
    if command_step is not None:
        template = command_step
    elif command_cast is None:
        template = static_runtime_template(body, source_name='Emblem', source_damageable=False, source_permanent=False)
    else:
        template = StaticRuntimeTemplate(
            compiled=command_cast, kind='static_ability', event=command_cast[1]['event'],
            dependency_reason='The command graveyard grant requires its exact casting authority',
        )
    if command_hand_size:
        from .maximum_hand_size_nodes import no_maximum_hand_size_node

        child = no_maximum_hand_size_node(
            node_id=node_id, line=body, material_line=" ".join(body.split()), span=span,
            capability_registry=registry, capability_profile=profile, residuals=residuals,
        )
        if child is not None:
            child = replace(child, kind="granted_static_ability", active_zone="command",
                            runtime_coverage=(*child.runtime_coverage, EMBLEM_CHILD_COVERAGE))
    elif template is not None and (
        template.kind == 'static_ability' and (
            template.event == 'characteristics.evaluate' or command_cast is not None or command_step is not None
        )
        or template.kind == 'prevention_effect' and is_command_fixed_damage_remainder(template.compiled[1])
    ):
        child = runtime_handler_node(node_id=node_id, line=body, span=span, compiled=template.compiled,
            kind='granted_static_ability', event=template.event, active_zone='command',
            runtime_coverage=(*template.runtime_coverage, EMBLEM_CHILD_COVERAGE), mechanics=template.mechanics,
            dependency_reason=template.dependency_reason, capability_registry=registry,
            capability_profile=profile, residuals=residuals)
    else:
        child = _cast_target_control_emblem_child(body, node_id=node_id, span=span, registry=registry, profile=profile)
        child = child or _artifact_graveyard_emblem_child(body, node_id=node_id, span=span, registry=registry, profile=profile)
        child = child or _artifact_animation_emblem_child(body, node_id=node_id, span=span, registry=registry, profile=profile)
        child = child or fixed_typed_event_effect_trigger_node(node_id=node_id, line=body, material_line=body,
            span=span, card_name='Emblem', effect_template=effects, trusted_mechanics=trusted_mechanics,
            capability_registry=registry, capability_profile=profile, residuals=residuals)
        if child is not None:
            child = replace(child, kind='granted_triggered_ability', active_zone='command',
                runtime_coverage=(*child.runtime_coverage, EMBLEM_CHILD_COVERAGE))
    if child is None or not child.exact or residuals:
        return None
    def battlefield_reference(value):
        if isinstance(value, dict):
            return any(battlefield_reference(v) for v in value.values())
        if isinstance(value, (list, tuple)):
            return any(battlefield_reference(v) for v in value)
        return value == '$source.zone_object'
    if battlefield_reference(child.effects):
        return None
    if command_hand_size:
        from ..maximum_hand_size import no_maximum_hand_size_handler_descriptor

        if (child.event != "characteristics.evaluate" or child.effects
                or tuple(child.handlers) != (no_maximum_hand_size_handler_descriptor(),)):
            return None
    gate = explicit_capabilities_gate((*child.capability_dependencies, EMBLEM_PROGRAM_CAPABILITY,
        *((EMBLEM_RECOVERY_HAND_SIZE_CAPABILITY,) if command_hand_size else ())),
        capability_registry=registry, capability_profile=profile)
    if gate.blockers or gate.closure is None:
        return None
    return replace(child, capability_dependencies=gate.capabilities,
        capability_closure=gate.closure.reachable, capability_profile=gate.closure.profile,
        capability_fingerprint=gate.closure.fingerprint)


def _command_emblem_step_template(body):
    from ..semantic_runtime.command_step_emblems import (
        DRAW_CAPABILITY, DRAW_EVENT, DRAW_TEMPLATE, UNTAP_CAPABILITY, UNTAP_EVENT, UNTAP_TEMPLATE,
        command_emblem_draw_descriptor, command_emblem_untap_descriptor,
    )

    text = " ".join(body.casefold().replace("’", "'").split()).removesuffix(".")
    if text == "untap all permanents you control during each opponent's untap step":
        event, template, descriptor, capabilities = (
            UNTAP_EVENT, UNTAP_TEMPLATE, command_emblem_untap_descriptor(),
            (UNTAP_CAPABILITY, "untap.step.static_participation"),
        )
    elif text == "you draw a card during each opponent's draw step":
        event, template, descriptor, capabilities = (
            DRAW_EVENT, DRAW_TEMPLATE, command_emblem_draw_descriptor(),
            (DRAW_CAPABILITY, "zone.draw.library_to_hand"),
        )
    else:
        return None
    return StaticRuntimeTemplate(
        compiled=(template, descriptor, capabilities), kind="static_ability", event=event,
        dependency_reason="The command emblem needs its closed actual turn-step participation",
    )


def _cast_target_control_emblem_child(body, *, node_id, span, registry, profile):
    from ..rules.emblem_cast_target_control import (
        DEPENDENCIES, emblem_cast_target_control_condition, emblem_cast_target_control_effect,
    )

    if " ".join(body.split()).casefold() != (
        "whenever you cast a spell that targets one or more permanents, gain control of those permanents."
    ):
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=registry, capability_profile=profile)
    if gate.blockers or gate.closure is None:
        return None
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=body, span=span, active_zone="command",
        event="spell.cast", event_condition=emblem_cast_target_control_condition(), lowerable=True, exact=True,
        template_id="emblem-original-cast-permanent-control-v1", effects=(emblem_cast_target_control_effect(),),
        capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable,
        capability_profile=gate.closure.profile, capability_fingerprint=gate.closure.fingerprint,
    )


def _artifact_graveyard_emblem_child(body, *, node_id, span, registry, profile):
    from ..delayed_object_model import (
        ARTIFACT_GRAVEYARD_RETURN_DEPENDENCIES, ARTIFACT_GRAVEYARD_RETURN_EVENT, DELAYED_OBJECT_MECHANIC,
        artifact_graveyard_return_condition, artifact_graveyard_return_effect,
    )

    if " ".join(body.split()).casefold() != (
        "whenever an artifact is put into your graveyard from the battlefield, "
        "return that card to the battlefield at the beginning of the next end step."
    ):
        return None
    gate = explicit_capabilities_gate(ARTIFACT_GRAVEYARD_RETURN_DEPENDENCIES,
        capability_registry=registry, capability_profile=profile)
    if gate.blockers or gate.closure is None:
        return None
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=body, span=span, active_zone="command",
        event=ARTIFACT_GRAVEYARD_RETURN_EVENT, event_condition=artifact_graveyard_return_condition(),
        lowerable=True, exact=True, template_id="emblem-original-artifact-delayed-return-v1",
        effects=(artifact_graveyard_return_effect(),), mechanics=(DELAYED_OBJECT_MECHANIC,),
        capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable,
        capability_profile=gate.closure.profile, capability_fingerprint=gate.closure.fingerprint,
    )


def _artifact_animation_emblem_child(body, *, node_id, span, registry, profile):
    from ..rules.conditional_artifact_results import COMBAT_CAPABILITIES, COMBAT_MECHANICS, combat_artifact_animation_result
    from .fixed_counter_trigger_nodes import fixed_counter_trigger_binding

    binding = fixed_counter_trigger_binding(body, card_name="Emblem")
    if binding is None or (binding.event.value, binding.variant) != ("step.begin", "combat on your turn"):
        return None
    result = combat_artifact_animation_result(binding.body)
    if result is None:
        return None
    effects, target_schema = result
    gate = explicit_capabilities_gate((*COMBAT_CAPABILITIES, *binding.explicit_capabilities),
                                      capability_registry=registry, capability_profile=profile)
    if gate.blockers or gate.closure is None:
        return None
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=body, span=span, active_zone="command",
        event=binding.event.value, event_condition=binding.event_condition, lowerable=True, exact=True,
        template_id="emblem-combat-counters-then-artifact-animation-v1", effects=effects, target_schema=target_schema,
        mechanics=("cr-603-handling-triggered-abilities", *binding.event_mechanics, *COMBAT_MECHANICS),
        capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable,
        capability_profile=gate.closure.profile, capability_fingerprint=gate.closure.fingerprint,
    )


_EMBLEM_LAND_MANA = re.compile(
    r"(?P<subject>(?:Plains|Islands|Swamps|Mountains|Forests) you control have) "
    r"['’](?P<ability>\{T\}: Add (?P<symbol>\{[WUBRGC]\})(?P=symbol){0,3}\.)['’]", re.I,
)


def _emblem_land_mana_nodes(body, *, record, face_id, node_id, slot, span, registry, profile,
                            trusted_mechanics, compile_inner, grant_effect_templates):
    match = _EMBLEM_LAND_MANA.fullmatch(body)
    if match is None:
        return None
    from .attached_granted_ability_nodes import compile_fixed_query_granted_ability_nodes

    # The printed inner quote is single-quoted inside the emblem's outer quote.
    grant_text = f'{match["subject"]} "{match["ability"]}"'
    effects, trigger_effects = grant_effect_templates(True, ("land",), None)
    residuals = []
    result = compile_fixed_query_granted_ability_nodes(
        record=record, face_id=face_id, node_id=f"{node_id}:quoted-ability:{slot}", line=body,
        material_line=grant_text, span=span, source_name="Emblem", trusted_mechanics=trusted_mechanics,
        capability_registry=registry, capability_profile=profile, residuals=residuals,
        compile_inner=compile_inner, effect_template=effects, trigger_effect_template=trigger_effects,
        material_line_for=lambda text: text,
    )
    if result is None or residuals:
        return None
    command, granted = result
    if not command.exact or not granted.exact or granted.kind != "granted_mana_ability":
        return None
    gate = explicit_capabilities_gate((*command.capability_dependencies, EMBLEM_PROGRAM_CAPABILITY,
                                       EMBLEM_LAND_MANA_CAPABILITY),
                                       capability_registry=registry, capability_profile=profile)
    if gate.blockers or gate.closure is None:
        return None
    return (
        replace(command, node_id=node_id, kind="granted_static_ability", active_zone="command",
                runtime_coverage=(*command.runtime_coverage, EMBLEM_CHILD_COVERAGE, EMBLEM_LAND_MANA_COVERAGE),
                capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable,
                capability_profile=gate.closure.profile, capability_fingerprint=gate.closure.fingerprint),
        granted,
    )


def _emblem_permanent_recovery_prefix(prefix, quoted_bodies):
    from .public_zone_move_templates import public_zone_move_effect_template

    if len(quoted_bodies) != 1 or " ".join(quoted_bodies[0].casefold().split()).rstrip(".") != "you have no maximum hand size":
        return None
    priced = re.fullmatch(r"[-−][1-9][0-9]*:\s+(?P<body>.+\.)", prefix.strip(), re.IGNORECASE)
    if priced is None:
        return None
    body = priced["body"]
    return_clause = public_zone_move_effect_template(body)
    if return_clause is None:
        return None
    _, effects, target_schema, mechanics = return_clause.compiled()
    if target_schema is not None or len(effects) != 1 or not is_exact_permanent_recovery_for_emblem(effects[0]):
        return None
    return body, effects, mechanics


def compiled_emblem_nodes(*, record, face_id, node_id, line, material_line, span, source_name,
                         effect_template, keywords, printed_card_types, source_attachment_relation,
                         trusted_mechanics, capability_registry, capability_profile,
                         compile_inner, trigger_node, grant_effect_templates):
    match = re.search(r'You get an emblem with (?P<quote>"[^"]+"(?: and "[^"]+")?)'
                      r'(?:\.?(?: (?P<following>Search .+))?)$', material_line)
    if match is None or capability_registry is None:
        return None
    instruction = match.group(0)
    following = match["following"]
    if following is not None:
        from .library_search_templates import any_number_tapped_land_type_search_template

        continuation = any_number_tapped_land_type_search_template(following)
        if continuation is None:
            return None
    bodies = re.findall(r'"([^\"]+)"', match['quote'])
    recovery = _emblem_permanent_recovery_prefix(material_line[:match.start()], bodies) if following is None else None
    if recovery is not None:
        instruction = recovery[0] + " " + instruction
    source_effects, _ = grant_effect_templates(False, (), None)
    def emblem_atomic_effect(text, **kwargs):
        from .damage_templates import source_pronoun_damage_effect_template
        damage = re.fullmatch(r'This emblem deals (?P<body>.+)', text, re.I)
        if damage is not None:
            leaf = source_pronoun_damage_effect_template('It deals ' + damage['body'])
            if leaf is not None:
                return leaf.compiled()
        return source_effects(text, **kwargs)
    def emblem_effect(text, **kwargs):
        from .fixed_effect_clause_sequences import fixed_effect_clause_sequence_template
        joined = re.fullmatch(r'(?P<damage>This emblem deals [^.]+?) and you (?P<draw>draw [^.]+)\.', text.strip(), re.I)
        if joined is not None:
            sequence = fixed_effect_clause_sequence_template(
                joined['damage'] + '. ' + joined['draw'].capitalize() + '.',
                compile_clause=lambda clause: emblem_atomic_effect(clause, **kwargs))
            if sequence is not None:
                return sequence.compiled()
        return emblem_atomic_effect(text, **kwargs)
    children = []
    granted_abilities = []
    for slot, body in enumerate(bodies, 1):
        child_id = f"{node_id}:emblem-ability:{slot}"
        if _EMBLEM_LAND_MANA.fullmatch(body):
            result = _emblem_land_mana_nodes(
                body, record=record, face_id=face_id, node_id=child_id, slot=slot, span=span,
                registry=capability_registry, profile=capability_profile, trusted_mechanics=trusted_mechanics,
                compile_inner=compile_inner, grant_effect_templates=grant_effect_templates,
            )
            if result is None:
                return None
            child, granted = result
            granted_abilities.append(granted)
        else:
            child = _emblem_child(body, node_id=child_id, span=span,
                registry=capability_registry, profile=capability_profile, effects=emblem_effect,
                trusted_mechanics=trusted_mechanics, command_hand_size=recovery is not None)
            if child is None:
                return None
        children.append(child)
    references = tuple(EmblemAbilityProgram(
        semantic_key=record.oracle_id + ':' + generated_ability_id(kind=child.kind, face_id=face_id,
            line=span.line, static_declaration=bool(child.handlers), node_id=child.node_id),
        kind='static' if child.handlers else 'triggered', event=child.event, text=child.text,
        capabilities=tuple(sorted(child.capability_dependencies))) for child in children)
    spec = CompiledEmblemSpec(record.oracle_id, references)
    compiled = ('create-compiled-emblem-v1', ({'op': 'create_compiled_emblem', 'controller': '$controller',
        'emblem': spec.to_dict()},), None, ())
    if recovery is not None:
        from ..rules.fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC

        compiled = ("recover-permanents-then-hand-size-emblem-v1", (*recovery[1], *compiled[1]), None,
                    (FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC, *recovery[2]))
    if following is not None:
        compiled = ("emblem-then-tapped-land-type-search-v1", (*compiled[1], *continuation[1]), None,
                    (EMBLEM_THEN_LAND_SEARCH_MECHANIC, *continuation[3]))
    quoted_instruction = " ".join(instruction.split()).rstrip(". ")
    bare_instruction = " ".join(instruction.replace(match["quote"], "").split()).rstrip(". ")
    quote_shell = re.sub(r'"[^"]+"', "", instruction)
    shell_instruction = " ".join(quote_shell.split()).rstrip(". ")
    def outer_effect(original):
        def compile_body(text, **kwargs):
            normalized = " ".join(text.split()).rstrip(". ")
            if normalized in {quoted_instruction, bare_instruction, shell_instruction}:
                return compiled
            return original(text, **kwargs)
        return compile_body
    def outer_templates(*args):
        first, second = grant_effect_templates(*args)
        return outer_effect(first), outer_effect(second)
    from .typed_token_ability_nodes import _outer_nodes
    parents = _outer_nodes(node_id=node_id, line=line, shell=material_line, span=span,
        source_name=source_name, printed_card_types=printed_card_types, keywords=keywords,
        source_attachment_relation=source_attachment_relation, effect_template=outer_effect(effect_template),
        compile_inner=compile_inner, trigger_node=trigger_node, grant_effect_templates=outer_templates,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile)
    if parents is None:
        return None
    closed = []
    for parent in parents:
        if following is not None or recovery is not None:
            cost = (parent.cost or {}).get("loyalty_delta")
            if parent.event != "activate" or type(cost) is not int or cost >= 0:
                return None
        gate = dependency_gate(mechanics=parent.mechanics, effects=parent.effects,
            target_schema=parent.target_schema, cost_schema=parent.cost,
            trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
            capability_profile=capability_profile,
            explicit_capabilities=(*parent.capability_dependencies, *spec.capabilities))
        if gate.blockers or gate.closure is None:
            return None
        closed.append(replace(parent, capability_dependencies=gate.capabilities,
            capability_closure=gate.closure.reachable, capability_profile=gate.closure.profile,
            capability_fingerprint=gate.closure.fingerprint))
    return (*closed, *children, *granted_abilities)
