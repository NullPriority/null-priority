from __future__ import annotations

"""Source-spanned copy additions over independently admitted child nodes."""

from dataclasses import replace
from . import regex_working_set as re
from ..ability_fragments import ability_fragment_to_dict
from ..semantic_runtime.ability_fragments import fragments_from_descriptors
from .attached_granted_ability_nodes import attached_granted_ability_plan
from .entry_copy_templates import entry_copy_node,entry_copy_spec


def _controlled_enchantment_upkeep_return(spec, quoted):
    from ..object_predicate import ObjectQuerySpec
    from .linked_exile_return_templates import canonical_optional_enchantment_return

    upkeep = "at the beginning of your upkeep, "
    return (spec.selection == ObjectQuerySpec(zones=("battlefield",), types_all=("enchantment",), controller="$controller")
            and quoted.casefold().startswith(upkeep)
            and canonical_optional_enchantment_return(quoted[len(upkeep):]) is not None)


def _conditional_vanishing_copy_nodes(*, record, face_id, node_id, line, material_line, span,
        source_name, capability_registry, capability_profile):
    match = re.fullmatch(
        r"(?P<shell>.+), except it has vanishing 3 if that creature doesn['’]t have vanishing\.?",
        " ".join(material_line.split()), re.I,
    )
    if match is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..fixed_keyword_entry_counters import FixedKeywordEntryCounterSpec
    from ..token_copy_recipes import TokenCopyExceptionSpec
    from .vanishing_nodes import vanishing_lifecycle_nodes

    base = entry_copy_spec(match["shell"] + ".", source_name=source_name)
    if base is None or base.schema_version != 1 or base.exception != TokenCopyExceptionSpec():
        return None

    residuals = []
    keyword = "Vanishing 3"
    lifecycle = vanishing_lifecycle_nodes(node_id=node_id, line=keyword, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if residuals:
        return None
    children, fragments = [], [ability_fragment_to_dict(FixedKeywordEntryCounterSpec("vanishing", 3))]
    for index, inner in enumerate(lifecycle, 1):
        child_id = f"{node_id}:quoted-ability:{index}"
        plan = attached_granted_ability_plan(node=inner, quoted_text=keyword, oracle_id=record.oracle_id,
            face_id=face_id, source_line=span.line, card_name="Copied creature", keywords=("Vanishing",), node_id=child_id)
        if plan is None:
            return None
        fragments.append(plan.fragment)
        children.append(replace(inner, node_id=child_id, kind=plan.node_kind,
            runtime_coverage=tuple(value for value in inner.runtime_coverage if value != CURRENT_ABILITY_FRAGMENT_COVERAGE)))
    try:
        spec = replace(base, schema_version=11, exception=TokenCopyExceptionSpec(
            schema_version=5, add_keywords=("Vanishing",), add_ability_fragments=tuple(fragments)))
    except ValueError:
        return None
    owner = entry_copy_node(node_id=node_id, line=line, material_line=material_line, span=span,
        source_name=source_name, capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, spec=spec)
    if owner is None or not owner.exact or residuals:
        return None
    return (owner, *children)


def _face_status_copy_nodes(*, record, face_id, node_id, line, material_line, span,
        source_name, capability_registry, capability_profile):
    match = re.fullmatch(
        r'As (?P<source>[^,]+?) enters or is turned face up, you may choose another creature on the battlefield\. '
        r'If you do, until this creature is turned face down, it becomes a copy of that creature, '
        r'except it has "At the beginning of your upkeep, you may turn this creature face down\.?"\.?',
        " ".join(material_line.split()), re.I,
    )
    if match is None:
        return None
    from ..entry_copy import EntryCopySpec, FACE_UP_OR_ENTRY_COPY_CAPABILITY, FACE_UP_OR_ENTRY_COPY_QUERY
    from ..replacement.face_status_copy import (
        UPKEEP_REFACING_MECHANIC, UPKEEP_REFACING_TEMPLATE, upkeep_refacing_condition, upkeep_refacing_effect,
    )
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
    from ..token_copy_recipes import TokenCopyExceptionSpec
    from .ir_model import OracleNode
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_CAPABILITY, FIXED_OPTIONAL_EFFECT_MECHANIC

    if not (source_self_permanent_type(match["source"]) == "creature"
            or SourceReferenceSpec(source_name).matches(match["source"])):
        return None
    child_id = f"{node_id}:quoted-ability:1"
    deps = (FIXED_OPTIONAL_EFFECT_CAPABILITY, FACE_UP_OR_ENTRY_COPY_CAPABILITY)
    closure = capability_registry.closure(deps, profile=capability_profile)
    if not closure.trusted or closure.blockers:
        return None
    label = "Optional upkeep refacing"
    child = OracleNode(
        node_id=child_id, kind="triggered_ability", text=label, span=span,
        active_zone="battlefield", event="step.begin", event_condition=upkeep_refacing_condition(),
        lowerable=True, exact=True, template_id=UPKEEP_REFACING_TEMPLATE,
        effects=(upkeep_refacing_effect(),), mechanics=(FIXED_OPTIONAL_EFFECT_MECHANIC, UPKEEP_REFACING_MECHANIC),
        capability_dependencies=deps, capability_closure=closure.reachable,
        capability_profile=closure.profile, capability_fingerprint=closure.fingerprint,
    )
    plan = attached_granted_ability_plan(node=child,quoted_text=label,oracle_id=record.oracle_id,face_id=face_id,
        source_line=span.line,card_name="Copied creature",keywords=(),node_id=child_id)
    if plan is None:
        return None
    spec = EntryCopySpec(FACE_UP_OR_ENTRY_COPY_QUERY,schema_version=12,
                         exception=TokenCopyExceptionSpec(add_ability_fragments=(plan.fragment,)))
    residuals = []
    parent = entry_copy_node(node_id=node_id,line=line,material_line=material_line,span=span,
        source_name=source_name,capability_registry=capability_registry,capability_profile=capability_profile,
        residuals=residuals,spec=spec)
    if parent is None or not parent.exact or residuals:
        return None
    return parent,replace(child,kind=plan.node_kind)


def _retained_legend_partner_copy(*, record, face_id, node_id, line, material_line, span, source_name,
                                  capability_registry, capability_profile, material_line_for):
    from ..commander_pairing import CommanderPairingKind, pairing_kind_for_material_line
    from ..entry_copy import EntryCopySpec, RETAINED_LEGEND_PARTNER_COPY_QUERY
    from ..rules.source_references import SourceReferenceSpec
    from ..token_copy_recipes import (
        RETAINED_LEGEND_PARTNER_VERSION, TokenCopyExceptionSpec, retained_legend_rule_fragment,
    )
    from .legend_rule_templates import legend_rule_exemption_spec

    match = re.fullmatch(
        r"You may have (?P<source>.+?) enter as a copy of another creature you control, "
        r"except it has (?P<retained>.+?)['’]s other abilities\.?",
        " ".join(material_line.split()), re.I,
    )
    if match is None or face_id != 'front' or record.layout != 'normal' or record.faces:
        return None
    source = SourceReferenceSpec(source_name)
    if not source.matches(match["source"]) or not source.matches(match["retained"]):
        return None
    printed = tuple(material_line_for(text) for text in record.oracle_text.splitlines() if text.strip())
    if len(printed) != 3 or printed[0] != material_line:
        return None
    legend = legend_rule_exemption_spec(printed[1])
    if legend != retained_legend_rule_fragment() or pairing_kind_for_material_line(printed[2]) != CommanderPairingKind.PARTNER:
        return None
    exception = TokenCopyExceptionSpec(
        schema_version=RETAINED_LEGEND_PARTNER_VERSION, add_keywords=("Partner",),
        add_ability_fragments=(ability_fragment_to_dict(legend),),
    )
    spec = EntryCopySpec(RETAINED_LEGEND_PARTNER_COPY_QUERY, exception)
    return entry_copy_node(node_id=node_id, line=line, material_line=material_line, span=span,
                           source_name=source_name, capability_registry=capability_registry,
                           capability_profile=capability_profile, residuals=[], spec=spec)


def _named_legendary_return_copy_nodes(
    *, record, face_id, node_id, line, material_line, span, source_name, trusted_mechanics,
    capability_registry, capability_profile, compile_inner, effect_template, trigger_effect_template, material_line_for,
):
    from ..delayed_object_model import delayed_source_owner_hand_effect
    from ..entry_copy import EntryCopySpec, NAMED_LEGENDARY_ENTRY_COPY_QUERY, NAMED_LEGENDARY_ENTRY_COPY_VERSION
    from ..rules.source_references import SourceReferenceSpec
    from ..token_copy_recipes import NAMED_LEGENDARY_RETURN_COPY_VERSION, TokenCopyExceptionSpec

    match = re.fullmatch(
        r'(?:You may have )(?P<source>.+?) enter as a copy of any creature on the battlefield, '
        r'except its name is (?P<name>.+?), it[\'’]s legendary in addition to its other types, '
        r'and it has "(?P<ability>[^"]+)"\.?',
        " ".join(material_line.split()), re.I,
    )
    if (match is None or not SourceReferenceSpec(source_name).matches(match["source"])
            or match["name"] != source_name):
        return None
    from .ir_model import SourceSpan

    quoted = match["ability"]
    child_start = line.find(quoted)
    if child_start < 0:
        return None
    child_span = SourceSpan(span.start + child_start, span.start + child_start + len(quoted), span.line)
    child_id = f"{node_id}:copy-ability"
    residuals = []
    inner = compile_inner(
        node_id=child_id, line=quoted, material_line=material_line_for(quoted), span=child_span,
        card_name=source_name, type_line="Creature", keywords=(), trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        effect_template=effect_template, trigger_effect_template=trigger_effect_template,
    )
    if (inner is None or not inner.exact or residuals or inner.target_schema is not None
            or inner.effects != (delayed_source_owner_hand_effect(),)):
        return None
    plan = attached_granted_ability_plan(
        node=inner, quoted_text=quoted, oracle_id=record.oracle_id, face_id=face_id, source_line=span.line,
        card_name=source_name, keywords=(), node_id=child_id,
    )
    if plan is None:
        return None
    exception = TokenCopyExceptionSpec(
        schema_version=NAMED_LEGENDARY_RETURN_COPY_VERSION, name=source_name, add_supertypes=("legendary",),
        add_ability_fragments=(plan.fragment,),
    )
    spec = EntryCopySpec(NAMED_LEGENDARY_ENTRY_COPY_QUERY, exception, NAMED_LEGENDARY_ENTRY_COPY_VERSION)
    outer = entry_copy_node(
        node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals, spec=spec,
    )
    if outer is None or not outer.exact or residuals:
        return None
    dependencies = tuple(sorted(set((*outer.capability_dependencies, *inner.capability_dependencies))))
    closure = capability_registry.closure(dependencies, profile=capability_profile)
    if not closure.trusted or closure.blockers:
        return None
    return (replace(outer, capability_dependencies=dependencies, capability_closure=closure.reachable,
                    capability_profile=closure.profile, capability_fingerprint=closure.fingerprint),
            replace(inner, node_id=child_id, kind=plan.node_kind))


def _distinct_land_definition_copy(*, node_id, line, material_line, span, source_name,
                                   capability_registry, capability_profile):
    """CR 707.9a. The copied values gain a definition, never a snapshot of the land count."""
    from .oracle_source_text import without_ability_word_label
    from .query_characteristic_templates import query_power_toughness_definition_handler
    from ..entry_copy import DISTINCT_LAND_COPY_DEPENDENCIES

    text = without_ability_word_label(" ".join(material_line.replace("’", "'").split()))
    match = re.fullmatch(
        r'(?P<shell>You may have .+? enter as a copy of any creature on the battlefield, '
        r"except it isn't legendary) and it has \"(?P<definition>This creature's power and toughness "
        r'are each equal to the number of differently named lands you control\.)"\.?',
        text or "", re.I,
    )
    if not match:
        return None
    spec = entry_copy_spec(match["shell"], source_name=source_name)
    definition = query_power_toughness_definition_handler(match["definition"], source_name=source_name)
    if spec is None or definition is None:
        return None
    _, descriptor, required = definition
    spec = replace(spec, exception=replace(spec.exception, add_ability_fragments=(descriptor["fragment"],)))
    residuals = []
    node = entry_copy_node(
        node_id=node_id, line=line, material_line=match["shell"], span=span, source_name=source_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals, spec=spec,
    )
    if node is None or not node.exact or residuals:
        return None
    dependencies = tuple(sorted({*node.capability_dependencies, *required, *DISTINCT_LAND_COPY_DEPENDENCIES}))
    closure = capability_registry.closure(dependencies, profile=capability_profile)
    if not closure.trusted or closure.blockers:
        return None
    return (replace(node, template_id="entry-copy-nonlegendary-distinct-land-definition-v1",
                    capability_dependencies=dependencies, capability_closure=closure.reachable,
                    capability_profile=closure.profile, capability_fingerprint=closure.fingerprint),)


def entry_copy_ability_nodes(*,record,face_id,node_id,line,material_line,span,
        source_name,trusted_mechanics,capability_registry,capability_profile,
        compile_inner,effect_template,trigger_effect_template,material_line_for,keyword_node_compiler):
    if capability_registry is None:return None
    if "differently named lands" in material_line.casefold():
        copied_definition = _distinct_land_definition_copy(
            node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
        if copied_definition is not None:
            return copied_definition
    if "legendary in addition to its other types" in material_line.casefold():
        named = _named_legendary_return_copy_nodes(
            record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line, span=span,
            source_name=source_name, trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
            capability_profile=capability_profile, compile_inner=compile_inner, effect_template=effect_template,
            trigger_effect_template=trigger_effect_template, material_line_for=material_line_for,
        )
        if named is not None:
            return named
    if material_line.casefold().rstrip(".").endswith(" other abilities"):
        retained = _retained_legend_partner_copy(
            record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line, span=span,
            source_name=source_name, capability_registry=capability_registry, capability_profile=capability_profile,
            material_line_for=material_line_for,
        )
        if retained is not None and retained.exact:
            return (retained,)
    if "doesn't copy" in material_line.casefold().replace("’", "'"):
        from .color_retaining_copy import retained_color_copy_nodes

        retained = retained_color_copy_nodes(record=record, face_id=face_id, node_id=node_id, line=line,
            material_line=material_line, span=span, source_name=source_name,
            capability_registry=capability_registry, capability_profile=capability_profile)
        if retained is not None:
            return retained
    if "enters or is turned face up" in material_line.casefold():
        status_copy = _face_status_copy_nodes(record=record,face_id=face_id,node_id=node_id,line=line,
            material_line=material_line,span=span,source_name=source_name,capability_registry=capability_registry,
            capability_profile=capability_profile)
        if status_copy is not None:
            return status_copy
    if "if that creature" in material_line.casefold():
        conditional = _conditional_vanishing_copy_nodes(record=record, face_id=face_id, node_id=node_id,
            line=line, material_line=material_line, span=span, source_name=source_name,
            capability_registry=capability_registry, capability_profile=capability_profile)
        if conditional is not None:
            return conditional
    match=re.fullmatch(r'(?P<shell>You may have .+? enter as a copy of .+?), except '
        r'(?:(?P<exception>[^\"]+?) and )?it has "(?P<ability>[^\"]+)"\.?',material_line,re.I)
    keyword_match=None
    if match is None:
        keyword_match=re.fullmatch(r'(?P<shell>You may have .+? enter as a copy of .+?), except '
            r'(?:(?P<exception>.+?)(?:, and|,| and) )?(?:it has|has) (?P<ability>haste and dethrone|myriad|changeling)\.?',material_line,re.I)
        match=keyword_match
    crew_shell=None
    if match is None:
        crew_shell=re.fullmatch(r"(?P<shell>You may have .+? enter as a copy of .+?), except it's a Vehicle artifact with crew 3 and it loses all other card types\.?",material_line,re.I)
        if crew_shell is None:return None
    quoted='Crew 3' if crew_shell else match['ability']
    if source_name.casefold() in quoted.casefold():return None
    shell=crew_shell['shell']+", except it's a Vehicle artifact and it loses all other card types" if crew_shell else match['shell']+(', except '+match['exception'] if match['exception'] else '')
    shell=re.sub(r"it isn't legendary, is an artifact in addition to its other types$","it isn't legendary and it's an artifact in addition to its other types",shell,flags=re.I)
    spec=entry_copy_spec(shell,source_name=source_name)
    if spec is None:return None
    enchantment = _controlled_enchantment_upkeep_return(spec, quoted)
    if spec.selection.types_all!=('creature',) and not enchantment:return None
    residuals=[];child_id=node_id+':copy-ability';children=[];fragments=[];added_keywords=()
    if keyword_match or crew_shell:
        added_keywords=('Haste',) if quoted.casefold()=='haste and dethrone' else ()
        keyword='Crew 3' if crew_shell else 'Dethrone' if added_keywords else 'Changeling' if quoted.casefold()=='changeling' else 'Myriad'
        compiled=keyword_node_compiler(record=record,face_id=face_id,node_id=child_id,line=keyword,
            material_line=keyword,card_name='Copied creature',effect_template=effect_template,span=span,
            keywords=('Crew',) if crew_shell else (keyword,),printed_card_types=('artifact',) if crew_shell else ('creature',),printed_subtypes=(),saga_chapters=(),printed_power='0',
            trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
        if not compiled or residuals or any(not inner.exact for inner in compiled):return None
        for inner in compiled:
            if crew_shell:
                plan=attached_granted_ability_plan(node=inner,quoted_text=keyword,oracle_id=record.oracle_id,face_id=face_id,source_line=span.line,card_name='Copied creature',keywords=('Crew',),node_id=child_id)
                if plan is None:return None
                fragments.append(plan.fragment);children.append(replace(inner,node_id=child_id,kind=plan.node_kind))
                continue
            static=fragments_from_descriptors(inner.handlers)
            if static:fragments.extend(ability_fragment_to_dict(value) for value in static)
            elif inner.kind=='triggered_ability':
                plan=attached_granted_ability_plan(node=inner,quoted_text=keyword,oracle_id=record.oracle_id,face_id=face_id,
                    source_line=span.line,card_name='Copied creature',keywords=(keyword,),node_id=child_id)
                if plan is None:return None
                from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
                fragments.append(plan.fragment);children.append(replace(inner,node_id=child_id,kind=plan.node_kind,
                    runtime_coverage=tuple(v for v in inner.runtime_coverage if v!=CURRENT_ABILITY_FRAGMENT_COVERAGE)))
            else:return None
    else:
        copied_name = "Copied enchantment" if enchantment else "Copied creature"
        copied_type = "Enchantment" if enchantment else "Artifact" if spec.exception.card_types == ("artifact",) else "Creature"
        inner=compile_inner(node_id=child_id,line=quoted,material_line=material_line_for(quoted),
            span=span,card_name=copied_name,type_line=copied_type,keywords=(),
            trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,
            capability_profile=capability_profile,residuals=residuals,
            effect_template=effect_template,trigger_effect_template=trigger_effect_template)
        if inner is None or not inner.exact or residuals:return None
        plan=attached_granted_ability_plan(node=inner,quoted_text=quoted,oracle_id=record.oracle_id,
            face_id=face_id,source_line=span.line,card_name=copied_name,keywords=(),node_id=child_id)
        if plan is None:return None
        fragments.append(plan.fragment);children.append(replace(inner,node_id=child_id,kind=plan.node_kind,text=quoted,span=span,residual_ids=()))
        compiled=(inner,)
    outer=entry_copy_node(node_id=node_id,line=line,material_line=shell,span=span,
        source_name=source_name,capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if outer is None or not outer.exact or residuals:return None
    copied=replace(spec,exception=replace(spec.exception,add_ability_fragments=tuple(fragments),
        add_keywords=tuple(dict.fromkeys((*spec.exception.add_keywords,*added_keywords)))))
    handlers=tuple({**dict(handler),'copy':copied.to_dict()} for handler in outer.handlers)
    from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
    dependencies=tuple(sorted(set(outer.capability_dependencies)|{value for inner in compiled for value in inner.capability_dependencies}
        |{value for keyword in added_keywords for value in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]}))
    closure=capability_registry.closure(dependencies,profile=capability_profile)
    if not closure.trusted or closure.blockers:return None
    return (replace(outer,template_id='intrinsic-entry-copiable-ability-v1',handlers=handlers,
        capability_dependencies=dependencies,capability_closure=closure.reachable,
        capability_profile=closure.profile,capability_fingerprint=closure.fingerprint),*children)
