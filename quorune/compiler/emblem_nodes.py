from __future__ import annotations

"""Source-spanned creation of independently closed command-zone abilities."""

from dataclasses import replace
from . import regex_working_set as re
from ..native_rules import native

from ..emblem_program_model import CompiledEmblemSpec, EmblemAbilityProgram, EMBLEM_CHILD_COVERAGE, EMBLEM_PROGRAM_CAPABILITY
from ..emblem_program_model import EMBLEM_LAND_MANA_CAPABILITY, EMBLEM_LAND_MANA_COVERAGE, EMBLEM_THEN_LAND_SEARCH_MECHANIC
from ..received_damage_model import is_command_fixed_damage_remainder
from .dependency_gate import explicit_capabilities_gate, dependency_gate
from .generated_program_identity import generated_ability_id
from .runtime_templates import StaticRuntimeTemplate, static_runtime_template
from .turn_cast_grants import command_graveyard_cast_grant_handler
from .static_runtime_nodes import runtime_handler_node
from .fixed_counter_trigger_nodes import fixed_typed_event_effect_trigger_node
from .ir_model import OracleNode


def _emblem_child(body, *, node_id, span, registry, profile, effects, trusted_mechanics):
    residuals = []
    from ..semantic_runtime.command_storm_grants import (
        COMMAND_STORM_CAPABILITY, COMMAND_STORM_COVERAGE, COMMAND_STORM_EVENT, command_storm_descriptor,
    )

    command_storm = native.parse_command_storm_grant(" ".join(body.casefold().split()))
    command_cast = command_graveyard_cast_grant_handler(body)
    command_step = _command_emblem_step_template(body)
    if command_storm:
        template = StaticRuntimeTemplate(
            compiled=("command-controlled-spell-storm-v1", command_storm_descriptor(), COMMAND_STORM_CAPABILITY),
            kind="static_ability", event=COMMAND_STORM_EVENT, runtime_coverage=(COMMAND_STORM_COVERAGE,),
            dependency_reason="A command Storm grant requires its exact spell-type and command authority",
        )
    elif command_step is not None:
        template = command_step
    elif command_cast is None:
        template = static_runtime_template(body, source_name='Emblem', source_damageable=False, source_permanent=False)
    else:
        template = StaticRuntimeTemplate(
            compiled=command_cast, kind='static_ability', event=command_cast[1]['event'],
            dependency_reason='The command graveyard grant requires its exact casting authority',
        )
    if template is not None and (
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
        from .tyvar_elf_emblem import child as elf_emblem_child
        child = elf_emblem_child(body,node_id=node_id,span=span,registry=registry,profile=profile)
        if child is None and " ".join(body.strip().casefold().split()) == (
            "whenever a creature dies, return it to the battlefield under your control at the beginning of the next end step."
        ):
            from ..rules.liliana_heretical_healer import (
                LILIANA_EMBLEM_MECHANIC,
                LILIANA_EMBLEM_TEMPLATE,
                liliana_emblem_child_effect,
                liliana_emblem_dependencies,
                liliana_emblem_event_condition,
            )
            child = OracleNode(
                node_id=node_id, kind="granted_triggered_ability", text=body, span=span,
                active_zone="command", event="creature.dies",
                event_condition=liliana_emblem_event_condition(),
                lowerable=True, exact=True,
                template_id=LILIANA_EMBLEM_TEMPLATE, effects=(liliana_emblem_child_effect(),),
                mechanics=(LILIANA_EMBLEM_MECHANIC, "cr-603-handling-triggered-abilities"),
                runtime_coverage=(EMBLEM_CHILD_COVERAGE,),
                capability_dependencies=liliana_emblem_dependencies(),
            )
        child = child or _cast_target_control_emblem_child(body, node_id=node_id, span=span, registry=registry, profile=profile)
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
    gate = explicit_capabilities_gate((*child.capability_dependencies, EMBLEM_PROGRAM_CAPABILITY),
        capability_registry=registry, capability_profile=profile)
    if gate.blockers or gate.closure is None:
        return None
    return replace(child, **gate.node_capabilities(closure_is_not_none=True))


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
        **gate.node_capabilities(closure_is_not_none=True),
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
        **gate.node_capabilities(closure_is_not_none=True),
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
        **gate.node_capabilities(closure_is_not_none=True),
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
                **gate.node_capabilities(closure_is_not_none=True)),
        granted,
    )


def _sacrifice_power_emblem_child(body, *, record, face_id, node_id, span, registry, profile):
    from ..rules.sacrifice_power_emblem import child as sacrifice_power_child

    ability_id = generated_ability_id(
        kind="granted_activated_ability", face_id=face_id, line=span.line,
        static_declaration=False, node_id=node_id,
    )
    semantic_key = f"{record.oracle_id}:{ability_id}" if ability_id is not None else None
    return sacrifice_power_child(
        body, node_id=node_id, span=span, registry=registry, profile=profile,
        semantic_key=semantic_key,
    )


def _opponent_draw_loss_emblem_child(body, *, node_id, span, registry, profile):
    from ..emblem_program_model import (
        OPPONENT_DRAW_LOSS_CHILD_CAPABILITIES, opponent_draw_loss_emblem_child_effect,
    )

    gate = explicit_capabilities_gate(
        (*OPPONENT_DRAW_LOSS_CHILD_CAPABILITIES, EMBLEM_PROGRAM_CAPABILITY),
        capability_registry=registry, capability_profile=profile,
    )
    if gate.blockers or gate.closure is None:
        return None
    return OracleNode(
        node_id=node_id, kind="granted_triggered_ability", text=body, span=span,
        active_zone="command", event="card.drawn", lowerable=True, exact=True,
        template_id="command-opponent-draw-loss-v1", effects=(opponent_draw_loss_emblem_child_effect(),),
        runtime_coverage=(EMBLEM_CHILD_COVERAGE,),
        **gate.node_capabilities(closure_is_not_none=True),
    )


def _each_opponent_upkeep_damage_emblem_child(body, *, node_id, span, registry, profile):
    from ..emblem_program_model import (
        EACH_OPPONENT_UPKEEP_DAMAGE_CHILD_CAPABILITIES, each_opponent_upkeep_damage_emblem_child_effect,
    )
    from .fixed_counter_trigger_nodes import fixed_counter_trigger_binding

    normalized = " ".join(body.casefold().replace("’", "'").split())
    if normalized != "at the beginning of your upkeep, this emblem deals 1 damage to you.":
        return None
    binding = fixed_counter_trigger_binding(body, card_name="Emblem")
    if binding is None or (binding.event.value, binding.variant) != ("step.begin", "your upkeep"):
        return None
    gate = explicit_capabilities_gate(
        (*EACH_OPPONENT_UPKEEP_DAMAGE_CHILD_CAPABILITIES, EMBLEM_PROGRAM_CAPABILITY),
        capability_registry=registry, capability_profile=profile,
    )
    if gate.blockers or gate.closure is None:
        return None
    return OracleNode(
        node_id=node_id, kind="granted_triggered_ability", text=body, span=span,
        active_zone="command", event="step.begin", event_condition=binding.event_condition,
        lowerable=True, exact=True,
        template_id="command-opponent-upkeep-damage-1-v1",
        effects=(each_opponent_upkeep_damage_emblem_child_effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-120-damage", *binding.event_mechanics),
        runtime_coverage=(EMBLEM_CHILD_COVERAGE,),
        **gate.node_capabilities(closure_is_not_none=True),
    )


def _emblem_effect_compiler(source_effects):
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

    return emblem_effect


def _emblem_ability_references(*, record, face_id, line, children):
    return tuple(EmblemAbilityProgram(
        semantic_key=record.oracle_id + ':' + generated_ability_id(
            kind=child.kind, face_id=face_id, line=line,
            static_declaration=child.event != 'activate' and bool(child.handlers),
            node_id=child.node_id,
        ),
        kind='activated' if child.event == 'activate' else ('static' if child.handlers else 'triggered'),
        event=child.event, text=child.text,
        capabilities=tuple(sorted(child.capability_dependencies)),
    ) for child in children)


def compiled_emblem_nodes(*, record, face_id, node_id, line, material_line, span, source_name,
                         effect_template, keywords, printed_card_types, source_attachment_relation,
                         trusted_mechanics, capability_registry, capability_profile,
                         compile_inner, trigger_node, grant_effect_templates):
    match = re.search(
        r'(?:(?P<targeted>Target opponent gets)|(?P<each_opponent>Each opponent gets)|You get) '
        r'an emblem with (?P<quote>"[^"]+"(?: and "[^"]+")?)(?:\.?(?: (?P<following>Search .+))?)$',
        material_line,
    )
    if match is None or capability_registry is None:
        return None
    instruction = match.group(0)
    targeted = match["targeted"] is not None
    each_opponent = match["each_opponent"] is not None
    if targeted and not native.OutcomeTemplates.target_opponent_draw_loss_emblem_text(" ".join(instruction.split())):
        return None
    if each_opponent and match["following"] is not None:
        return None
    following = match["following"]
    if following is not None:
        from .library_search_templates import any_number_tapped_land_type_search_template

        continuation = any_number_tapped_land_type_search_template(following)
        if continuation is None:
            return None
    bodies = re.findall(r'"([^\"]+)"', match['quote'])
    source_effects, _ = grant_effect_templates(False, (), None)
    emblem_effect = _emblem_effect_compiler(source_effects)
    children = []
    granted_abilities = []
    for slot, body in enumerate(bodies, 1):
        child_id = f"{node_id}:emblem-ability:{slot}"
        if targeted:
            child = _opponent_draw_loss_emblem_child(body, node_id=child_id, span=span,
                                                     registry=capability_registry, profile=capability_profile)
            if child is None:
                return None
        elif each_opponent:
            if len(bodies) != 1:
                return None
            child = _each_opponent_upkeep_damage_emblem_child(body, node_id=child_id, span=span,
                                                             registry=capability_registry, profile=capability_profile)
            if child is None:
                return None
        elif _EMBLEM_LAND_MANA.fullmatch(body):
            result = _emblem_land_mana_nodes(
                body, record=record, face_id=face_id, node_id=child_id, slot=slot, span=span,
                registry=capability_registry, profile=capability_profile, trusted_mechanics=trusted_mechanics,
                compile_inner=compile_inner, grant_effect_templates=grant_effect_templates,
            )
            if result is None:
                return None
            child, granted = result
            granted_abilities.append(granted)
        elif (child := _sacrifice_power_emblem_child(
            body, record=record, face_id=face_id, node_id=child_id, span=span,
            registry=capability_registry, profile=capability_profile,
        )) is not None:
            pass
        else:
            child = _emblem_child(body, node_id=child_id, span=span,
                registry=capability_registry, profile=capability_profile, effects=emblem_effect,
                trusted_mechanics=trusted_mechanics)
            if child is None:
                return None
        children.append(child)
    references = _emblem_ability_references(record=record, face_id=face_id, line=span.line, children=children)
    spec = CompiledEmblemSpec(record.oracle_id, references)
    compiled = ('create-compiled-emblem-v1', ({'op': 'create_compiled_emblem', 'controller': '$controller',
        'emblem': spec.to_dict()},), None, ())
    if targeted:
        from ..emblem_program_model import OPPONENT_DRAW_LOSS_EMBLEM_FIELD, opponent_draw_loss_emblem_target_schema

        effect = {**compiled[1][0], "controller": "$target.0", OPPONENT_DRAW_LOSS_EMBLEM_FIELD: 1}
        compiled = ("loyalty-target-opponent-draw-loss-emblem-v1", (effect,),
                    opponent_draw_loss_emblem_target_schema(), ("cr-115-targets",))
    elif each_opponent:
        from ..emblem_program_model import EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD

        effect = {**compiled[1][0], "controller": "$each_opponent", EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD: 1}
        compiled = ("loyalty-each-opponent-upkeep-damage-emblem-v1", (effect,), None, ())
    if following is not None:
        compiled = ("emblem-then-tapped-land-type-search-v1", (*compiled[1], *continuation[1]), None,
                    (EMBLEM_THEN_LAND_SEARCH_MECHANIC, *continuation[3]))
    draw_prefix = None
    draw_then_emblem = None
    from ..semantic_runtime.command_storm_grants import COMMAND_STORM_CAPABILITY

    if following is None and any(COMMAND_STORM_CAPABILITY in child.capability_dependencies for child in children):
        from .draw_templates import fixed_draw_effect_template
        from ..emblem_program_model import DRAW_THEN_EMBLEM_MECHANIC

        prefix = material_line[:match.start()].rsplit(":", 1)[-1].strip()
        draw = fixed_draw_effect_template(prefix) if prefix else None
        if draw is not None and draw[2] is None and len(draw[1]) == 1 and native.fixed_controller_draw_before_emblem(draw[1][0]):
            draw_prefix = " ".join(prefix.split())
            draw_then_emblem = ("draw-then-compiled-emblem-v1", (*draw[1], *compiled[1]), None,
                                (DRAW_THEN_EMBLEM_MECHANIC, *draw[3]))
    quoted_instruction = " ".join(instruction.split()).rstrip(". ")
    bare_instruction = " ".join(instruction.replace(match["quote"], "").split()).rstrip(". ")
    quote_shell = re.sub(r'"[^"]+"', "", instruction)
    shell_instruction = " ".join(quote_shell.split()).rstrip(". ")
    def outer_effect(original):
        def compile_body(text, **kwargs):
            normalized = " ".join(text.split()).rstrip(". ")
            articles = {quoted_instruction, bare_instruction, shell_instruction}
            if draw_then_emblem is not None and normalized in {f"{draw_prefix} {article}" for article in articles}:
                return draw_then_emblem
            if normalized in articles:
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
        if targeted and (parent.event != "activate" or (parent.cost or {}).get("loyalty_delta") != -8):
            return None
        if each_opponent and (parent.event != "activate" or (parent.cost or {}).get("loyalty_delta") != 2):
            return None
        if following is not None:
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
        closed.append(replace(parent, **gate.node_capabilities(closure_is_not_none=True)))
    return (*closed, *children, *granted_abilities)
