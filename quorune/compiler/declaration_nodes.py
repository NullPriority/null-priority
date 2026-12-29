from __future__ import annotations

"""Typed Oracle-IR lowering for combat declaration static abilities."""

from . import regex_working_set as re
from dataclasses import replace
from typing import Any, Mapping

from ..ability_fragments import (
    ActivationProhibitionSpec,
    ability_fragment_to_dict,
)
from ..declaration_costs import normalized_oracle_line, parse_declaration_cost_line
from ..declaration_fragments import (
    DECLARATION_COMPONENT_CAPABILITY_ID,
    DeclarationCostTemplate,
    DeclarationRequirementTemplate,
    DeclarationRestrictionTemplate,
)
from ..continuous_conditions import FixedPublicStateConditionSpec
from ..declaration_requirements import parse_declaration_requirement_line
from ..declaration_restrictions import parse_declaration_restriction_line
from ..rules.capabilities import CapabilityRegistry
from ..semantic_runtime.ability_fragments import (
    DECLARATION_COST_FRAGMENT_HANDLER_ID,
    DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID,
    DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID,
    DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID,
)
from .gated_node import build_gated_static_node
from .ir_model import append_residual, OracleNode, OracleResidual, SourceSpan
from .continuous_templates import (
    _ATTACHED_SUBJECT,
    _TRAILING_REMINDER,
    attached_fixed_characteristics_handler,
    fixed_power_toughness_anthem_handler,
    fixed_query_keyword_grant_handler,
)
from .public_state_queries import fixed_characteristic_battlefield_query_subject
from .conditional_declaration_grants import conditional_characteristic_declaration_grant
from .bound_declaration_rules import power_maximum_blockers_handler
from .descriptor_template_common import descriptor_envelope


DeclarationTemplate = (
    DeclarationCostTemplate
    | DeclarationRequirementTemplate
    | DeclarationRestrictionTemplate
)
PUBLIC_STATE_DECLARATION_CAPABILITY_ID = (
    "combat.declaration.public_state_conditions"
)


def _typed_declaration_dependencies(templates):
    from ..city_blessing_model import CITYS_BLESSING_CAPABILITY
    from ..crime_model import crime_fact_dependencies
    from ..continuous_conditions import FixedPublicStateConditionKind
    from ..battlefield_mana_value_query import even_mana_value_blocker_dependencies

    from ..declaration_fragments import DEFENDING_PLAYER_RAD_BLOCK_CAPABILITY, DEFENDING_PLAYER_RAD_BLOCK_TEMPLATE
    required={DECLARATION_COMPONENT_CAPABILITY_ID}
    for template in templates:
        required.update(even_mana_value_blocker_dependencies(template))
        if isinstance(template, DeclarationCostTemplate) and template.capability_id is not None:
            required.add(template.capability_id)
        if template.template_id == DEFENDING_PLAYER_RAD_BLOCK_TEMPLATE:
            required.add(DEFENDING_PLAYER_RAD_BLOCK_CAPABILITY)
        condition=getattr(template,'condition',None)
        if not isinstance(condition,FixedPublicStateConditionSpec):continue
        required.add(PUBLIC_STATE_DECLARATION_CAPABILITY_ID)
        required.update(crime_fact_dependencies(condition.to_dict()))
        if any(leaf.kind is FixedPublicStateConditionKind.CONTROLLER_HAS_CITYS_BLESSING for leaf in condition.leaf_conditions()):
            required.add(CITYS_BLESSING_CAPABILITY)
    return tuple(sorted(required))


def fixed_declaration_fragment_sequence(
    text: str,
    *,
    card_name: str = "",
) -> tuple[
    DeclarationRequirementTemplate | DeclarationRestrictionTemplate, ...
]:
    """Parse one exact static declaration fragment or closed conjunction."""

    requirement = parse_declaration_requirement_line(text, card_name=card_name)
    if requirement is not None:
        return (requirement,)
    restriction = parse_declaration_restriction_line(text, card_name=card_name)
    if restriction.exact and restriction.template is not None:
        return (restriction.template,)

    normalized = normalized_oracle_line(text, card_name=card_name)
    component_lines: tuple[str, ...] = ()
    from ..native_rules import native
    native_nonspirit_block_clause = native.native_nonspirit_block_clause
    if native_nonspirit_block_clause(normalized):
        component_lines = (
            "This creature can't block non-Spirit creatures.",
            "This creature can't be blocked by non-Spirit creatures.",
        )
    elif normalized == "this creature can't block and can't be blocked.":
        component_lines = (
            "This creature can't block.",
            "This creature can't be blocked.",
        )
    elif normalized == (
        "this creature can't block or be blocked by creatures with power 2 "
        "or greater."
    ):
        component_lines = (
            "This creature can't block creatures with power 2 or greater.",
            "This creature can't be blocked by creatures with power 2 or greater.",
        )
    elif normalized == (
        "creatures you control with power or toughness 1 or less can't be "
        "blocked."
    ):
        component_lines = (
            "Creatures you control with power 1 or less can't be blocked.",
            "Creatures you control with toughness 1 or less can't be blocked.",
        )
    elif normalized == "this creature attacks or blocks each combat if able.":
        component_lines = (
            "This creature attacks each combat if able.",
            "This creature blocks each combat if able.",
        )
    if not component_lines:
        return ()

    fragments: list[
        DeclarationRequirementTemplate | DeclarationRestrictionTemplate
    ] = []
    for component in component_lines:
        requirement = parse_declaration_requirement_line(component)
        if requirement is not None:
            fragments.append(requirement)
            continue
        restriction = parse_declaration_restriction_line(component)
        if not restriction.exact or restriction.template is None:
            return ()
        fragments.append(restriction.template)
    return tuple(fragments)


def _declaration_fragment_handler_id(template: DeclarationTemplate) -> str:
    if isinstance(template, DeclarationCostTemplate):
        return DECLARATION_COST_FRAGMENT_HANDLER_ID
    if isinstance(template, DeclarationRequirementTemplate):
        return DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID
    return DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID


def _typed_declaration_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    template: DeclarationTemplate,
    handler_id: str,
    residuals: list[OracleResidual],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    dependency_reason: str,
    cost: dict[str, Any] | None = None,
) -> OracleNode:
    dependencies = template.mechanics
    return build_gated_static_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=_typed_declaration_dependencies((template,)),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason=dependency_reason,
        event="combat.declaration",
        template_id=template.template_id,
        cost=cost,
        handlers=(
            descriptor_envelope(
                handler_id,
                "combat.declaration",
                fragment=ability_fragment_to_dict(template),
            ),
        ),
        mechanics=dependencies,
        closure_is_not_none=True,
        exact_uses_blockers=True,
    )


def _typed_declaration_fragment_sequence_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    templates: tuple[
        DeclarationRequirementTemplate | DeclarationRestrictionTemplate, ...
    ],
    residuals: list[OracleResidual],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> OracleNode:
    return build_gated_static_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=_typed_declaration_dependencies(templates),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason=(
            "declaration fragment composition depends on untrusted "
            "mechanic or capability contracts"
        ),
        event="combat.declaration",
        template_id="intrinsic-compound-declaration-fragments-v1",
        handlers=tuple(
            descriptor_envelope(
                _declaration_fragment_handler_id(template),
                "combat.declaration",
                fragment=ability_fragment_to_dict(template),
            )
            for template in templates
        ),
        mechanics=tuple(
            sorted(
                {
                    mechanic
                    for template in templates
                    for mechanic in template.mechanics
                }
            )
        ),
        closure_is_not_none=True,
        exact_uses_blockers=True,
    )


def _declaration_cost_static_node(
    *,
    node_id: str,
    line: str,
    card_name: str,
    material: str,
    span: SourceSpan,
    residuals: list[OracleResidual],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> OracleNode | None:
    cost_parse = parse_declaration_cost_line(material, card_name=card_name)
    if not cost_parse.recognized:
        return None
    template = cost_parse.template
    if cost_parse.exact and template is not None:
        return _typed_declaration_node(
            node_id=node_id,
            line=line,
            span=span,
            template=template,
            handler_id=DECLARATION_COST_FRAGMENT_HANDLER_ID,
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependency_reason=(
                "declaration cost depends on untrusted mechanic or "
                "capability contracts"
            ),
            cost={
                "kind": "declaration_mana",
                "declarations": list(template.declarations),
                "scope": template.scope,
                "mana": dict(template.mana),
                "printed": template.printed_cost,
                "source_condition": template.source_condition,
                "includes_planeswalkers": template.includes_planeswalkers,
                **({"mana_calculation": template.mana_calculation} if template.mana_calculation else {}),
                **({'phyrexian_life': template.phyrexian_life} if template.phyrexian_life is not None else {}),
            },
        )
    residual_id = append_residual(
        residuals,
        kind="declaration_cost",
        text=line,
        span=span,
        reason=cost_parse.reason or "declaration cost grammar is unresolved",
        blockers=(
            "nonmana declaration costs",
            "variable and alternative mana declaration costs",
            "conditional declaration-cost grammar",
        ),
    )
    return OracleNode(
        node_id=node_id,
        kind="static_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="continuous",
        lowerable=False,
        exact=False,
        mechanics=cost_parse.declarations,
        residual_ids=(residual_id,),
    )


def _declaration_restriction_static_node(
    *,
    node_id: str,
    line: str,
    card_name: str,
    material: str,
    span: SourceSpan,
    residuals: list[OracleResidual],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
) -> OracleNode | None:
    restriction_parse = parse_declaration_restriction_line(
        material, card_name=card_name
    )
    if not restriction_parse.recognized:
        return None
    template = restriction_parse.template
    if restriction_parse.exact and template is not None:
        return _typed_declaration_node(
            node_id=node_id,
            line=line,
            span=span,
            template=template,
            handler_id=DECLARATION_RESTRICTION_FRAGMENT_HANDLER_ID,
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependency_reason=(
                "declaration restriction depends on untrusted mechanic or "
                "capability contracts"
            ),
        )
    dependencies = tuple(
        mechanic
        for declaration, mechanic in (
            ("attack", "cr-508-declare-attackers-step"),
            ("block", "cr-509-declare-blockers-step"),
        )
        if declaration in restriction_parse.declarations
    )
    residual_id = append_residual(
        residuals,
        kind="declaration_restriction",
        text=line,
        span=span,
        reason=(
            restriction_parse.reason
            or "declaration restriction grammar is unresolved"
        ),
        blockers=(
            "conditional declaration predicates",
            "temporary declaration restrictions",
            "broader evasion and group constraints",
        ),
    )
    return OracleNode(
        node_id=node_id,
        kind="static_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="continuous",
        lowerable=False,
        exact=False,
        mechanics=dependencies,
        residual_ids=(residual_id,),
    )


def declaration_static_node(
    *,
    node_id: str,
    line: str,
    card_name: str,
    span: SourceSpan,
    residuals: list[OracleResidual],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    material_line: str | None = None,
) -> OracleNode | None:
    """Compile one bounded declaration line or return ``None``."""

    material = line if material_line is None else material_line
    from ..rules.opponent_must_attack_requirement import opponent_must_attack_node

    must_attack_node = opponent_must_attack_node(
        node_id=node_id,
        line=line,
        material_line=material,
        span=span,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    if must_attack_node is not None:
        return must_attack_node
    from ..rules.wars_toll_attack_rule import wars_toll_attack_node

    wars_toll_node = wars_toll_attack_node(
        node_id=node_id,
        line=line,
        material_line=material,
        span=span,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    if wars_toll_node is not None:
        return wars_toll_node
    fragments = fixed_declaration_fragment_sequence(material, card_name=card_name)
    if len(fragments) > 1:
        return _typed_declaration_fragment_sequence_node(
            node_id=node_id,
            line=line,
            span=span,
            templates=fragments,
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )

    requirement = parse_declaration_requirement_line(material, card_name=card_name)
    if requirement is not None:
        return _typed_declaration_node(
            node_id=node_id,
            line=line,
            span=span,
            template=requirement,
            handler_id=DECLARATION_REQUIREMENT_FRAGMENT_HANDLER_ID,
            residuals=residuals,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            dependency_reason=(
                "declaration requirement depends on untrusted mechanic or "
                "capability contracts"
            ),
        )

    cost_node = _declaration_cost_static_node(
        node_id=node_id,
        line=line,
        card_name=card_name,
        material=material,
        span=span,
        residuals=residuals,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if cost_node is not None:
        return cost_node
    return _declaration_restriction_static_node(
        node_id=node_id,
        line=line,
        card_name=card_name,
        material=material,
        span=span,
        residuals=residuals,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


DeclarationGrantFragment = (
    DeclarationRequirementTemplate | DeclarationRestrictionTemplate
)


_ATTACHED_RESTRAINT_COMPOSITION = re.compile(
    r"^(?P<subject>Enchanted (?:creature|permanent|artifact)) can't "
    r"(?P<declarations>attack or block|block), and its activated abilities "
    r"can't be activated(?P<nonmana> unless they're mana abilities)?\.?$",
    re.IGNORECASE,
)


def _attached_activation_rule(*, nonmana=False):
    rule = ActivationProhibitionSpec("nonmana" if nonmana else "all", schema_version=2, relation="attached")
    return descriptor_envelope(
        "ability.static.attached-activation-rule.v1",
        "characteristics.evaluate",
        fragment=ability_fragment_to_dict(rule),
    )


def _attached_stat_activation_prohibition(text, *, source_name):
    match = re.fullmatch(
        r"(?P<stats>Enchanted creature gets -[0-9]+/-[0-9]+), and its activated abilities can['’]t be activated\.?",
        text.strip(), re.I,
    )
    if match is None:
        return None
    stats = attached_fixed_characteristics_handler(match["stats"] + ".", source_name=source_name)
    if stats is None:
        return None
    _, modifier, capabilities = stats
    return (
        "static-attached-stat-activation-prohibition-v1",
        (modifier, _attached_activation_rule()),
        (*capabilities, "activation.restriction.attached_static_rule"),
    )


def _attached_restraint_composition(
    text: str,
    *,
    source_name: str,
) -> tuple[str, tuple[Mapping[str, Any], ...], tuple[str, ...]] | None:
    match = _ATTACHED_RESTRAINT_COMPOSITION.fullmatch(text)
    if match is None:
        return None
    subject = match["subject"]
    if subject.casefold() == "enchanted artifact":
        if match["nonmana"] or match["declarations"].casefold() != "attack or block":
            return None
        # Enchant artifact owns attachment legality. Both rules follow that same permanent.
        subject = "Enchanted permanent"
    declaration = parse_declaration_restriction_line(
        f"{subject} can't {match.group('declarations')}.",
        card_name=source_name,
    )
    if not declaration.exact or declaration.template is None:
        return None
    return (
        'static-attached-restraint-rules-v2',
        (descriptor_envelope(
            DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID,
            'characteristics.evaluate',
            fragment=ability_fragment_to_dict(declaration.template),
        ),
         _attached_activation_rule(nonmana=bool(match.group('nonmana')))),
        (DECLARATION_COMPONENT_CAPABILITY_ID,'activation.restriction.attached_static_rule'),
    )


def _declaration_grant_fragments(
    text: str,
    *,
    source_name: str,
) -> tuple[DeclarationGrantFragment, ...]:
    return fixed_declaration_fragment_sequence(text, card_name=source_name)


def _self_declaration_rule(text: str) -> str:
    normalized = text.strip().rstrip(".")
    normalized = re.sub(
        r"^attack each",
        "attacks each",
        normalized,
        flags=re.IGNORECASE,
    )
    normalized = re.sub(
        r"^block each",
        "blocks each",
        normalized,
        flags=re.IGNORECASE,
    )
    return f"This creature {normalized}."


def _declaration_grant_target(
    text: str,
    *,
    source_name: str,
) -> tuple[str, str, tuple[DeclarationGrantFragment, ...]] | None:
    words = text.strip().rstrip(".").split()
    for split in range(1, len(words)):
        subject = " ".join(words[:split])
        rest = " ".join(words[split:])
        attached = subject.casefold() in {
            "enchanted creature",
            "equipped creature",
        }
        inner = (
            f"This creature {rest}."
            if attached
            else _self_declaration_rule(rest)
        )
        fragments = _declaration_grant_fragments(
            inner,
            source_name=source_name,
        )
        if not fragments:
            continue
        if attached:
            return "attached", subject, fragments
        if fixed_characteristic_battlefield_query_subject(subject) is not None:
            return "query", subject, fragments
    return None


def _append_attached_declaration_fragments(
    compiled: tuple[str, Mapping[str, Any], tuple[str, ...]],
    fragments: tuple[DeclarationGrantFragment, ...],
) -> tuple[
    str,
    Mapping[str, Any] | tuple[Mapping[str, Any], ...],
    tuple[str, ...],
]:
    _template_id, raw_handler, raw_capabilities = compiled
    handler = dict(raw_handler)
    modifier = {
        key: list(value) if isinstance(value, list) else value
        for key, value in dict(handler["modifier"]).items()
    }
    source_fragment_inputs = tuple(
        fragment
        for fragment in fragments
        if isinstance(fragment, DeclarationRestrictionTemplate)
    )
    source_fragments = tuple(
        replace(
            fragment,
            scope=(
                "attached"
                if fragment.scope == "self"
                else "attached_option"
                if fragment.scope == "source_option"
                else fragment.scope
            ),
        )
        for fragment in source_fragment_inputs
    )
    target_fragments=tuple(fragment for fragment in fragments if fragment not in source_fragment_inputs)
    bound=None
    if target_fragments:
        from .bound_declaration_rules import bound_rule_handler
        from ..object_predicate import ObjectQuerySpec
        bound=bound_rule_handler(scope='attached',query=ObjectQuerySpec(zones=('battlefield',),
            types_all=tuple(handler['condition']['types_all'])),rules=target_fragments)
        if bound is None:return None
    handler["modifier"] = modifier
    handlers: tuple[Mapping[str, Any], ...] = (
        handler,
        *((bound[1],) if bound is not None else ()),
        *(
            descriptor_envelope(
                DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID,
                "characteristics.evaluate",
                fragment=ability_fragment_to_dict(fragment),
            )
            for fragment in source_fragments
        ),
    )
    return (
        "static-attached-characteristics-bound-rules-v1",
        handlers if len(handlers) > 1 else handler,
        tuple(
            sorted(
                {
                    *raw_capabilities,
                    DECLARATION_COMPONENT_CAPABILITY_ID,
                    *(bound[2] if bound is not None else ()),
                }
            )
        ),
    )


def _direct_declaration_grant(
    text: str,
    *,
    source_name: str,
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    target = _declaration_grant_target(text, source_name=source_name)
    if target is None:
        return None
    relation, subject, fragments = target
    if any(
        isinstance(fragment, DeclarationRestrictionTemplate)
        and fragment.option_relation == "source_controller"
        for fragment in fragments
    ):
        return None
    if relation == "attached":
        owned=fixed_declaration_fragment_sequence(text,card_name=source_name)
        if owned and all(isinstance(f,DeclarationRestrictionTemplate) and f.scope in {'attached','attached_option'} for f in owned):
            handlers=tuple(descriptor_envelope(
                DECLARATION_RESTRICTION_COMPONENT_HANDLER_ID,
                'characteristics.evaluate',
                fragment=ability_fragment_to_dict(fragment),
            ) for fragment in owned)
            return ('static-attached-declaration-rule-v1',handlers,
                tuple(sorted({DECLARATION_COMPONENT_CAPABILITY_ID,
                    *((PUBLIC_STATE_DECLARATION_CAPABILITY_ID,) if any(f.condition is not None for f in owned) else ())})))
        from .bound_declaration_rules import bound_rule_handler
        from ..object_predicate import ObjectQuerySpec
        return bound_rule_handler(scope='attached',query=ObjectQuerySpec(zones=('battlefield',),types_all=('creature',)),rules=fragments)
    parsed = fixed_characteristic_battlefield_query_subject(subject)
    assert parsed is not None
    target_controller, predicate, exclude_source = parsed
    from .bound_declaration_rules import bound_rule_handler
    return bound_rule_handler(scope='fixed_query',query=predicate,rules=fragments,
        controller=target_controller,exclude_source=exclude_source)


def _attached_subtype_restriction(text, *, source_name):
    """Keep the restriction on the Aura beside its layer 4 subtype setting."""
    if not text.casefold().startswith("enchanted creature "):
        return None
    match = re.fullmatch(
        r"Enchanted creature (?:"
        r"(?P<simple>is (?:a|an) [A-Za-z]+) and (?P<both>can['’]t attack or block)|"
        r"(?P<base>is (?:a|an) [A-Za-z]+ with base power and toughness \d+/\d+)\. "
        r"It (?P<attack>can['’]t attack) and (?P<loss>loses all abilities)|"
        r"(?P<delta>gets -\d+/-\d+), (?P<block>can['’]t block), and (?P<subtype>is (?:a|an) [A-Za-z]+)"
        r")\.", text, re.I,
    )
    if match is None:
        return None
    from .fixed_characteristic_settings import SETTING_HANDLER, fixed_characteristic_setting_handler

    setting = " and ".join(match[key] for key in ("simple", "base", "loss", "delta", "subtype") if match[key])
    characteristics = fixed_characteristic_setting_handler(f"Enchanted creature {setting}.", source_name=source_name)
    if characteristics is None or characteristics[1].get("handler_id") != SETTING_HANDLER:
        return None
    operations = characteristics[1]["modifier"]["type_operations"]
    if [(op["op"], op["field"]) for op in operations] != [
        ("remove_types", "subtypes"), ("add_types", "subtypes"),
    ]:
        return None
    restriction = match["both"] or match["attack"] or match["block"]
    fragments = fixed_declaration_fragment_sequence(f"Enchanted creature {restriction}.", card_name=source_name)
    if (len(fragments) != 1 or not isinstance(fragments[0], DeclarationRestrictionTemplate)
            or fragments[0].scope != "attached"):
        return None
    return _append_attached_declaration_fragments(characteristics, fragments)


def _attached_characteristic_declaration_grant(
    text: str,
    *,
    source_name: str,
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    subject_match = re.match(
        rf"^(?P<subject>{_ATTACHED_SUBJECT}) (?P<body>.+)$",
        text,
        re.IGNORECASE,
    )
    if subject_match is None:
        return None
    subject = subject_match.group("subject")
    body = subject_match.group("body").rstrip(".")
    separators = tuple(re.finditer(r",?\s+and\s+", body, re.IGNORECASE))
    for separator in reversed(separators):
        characteristic_body = body[: separator.start()].rstrip(", ")
        rule_body = body[separator.end() :]
        fragments = _declaration_grant_fragments(
            _self_declaration_rule(rule_body),
            source_name=source_name,
        )
        if not fragments:
            continue
        characteristic_body = re.sub(
            r"^(gets [+-]\d+/[+-]\d+), has ",
            r"\1 and has ",
            characteristic_body,
            flags=re.IGNORECASE,
        )
        if re.fullmatch(r"can['\u2019]t be blocked", rule_body, re.IGNORECASE):
            characteristic_body = re.sub(
                r"^(has .+?), (is .+ in addition to its other types)$",
                r"\1 and \2",
                characteristic_body,
                flags=re.IGNORECASE,
            )
        characteristics = attached_fixed_characteristics_handler(
            f"{subject} {characteristic_body}.",
            source_name=source_name,
        )
        if characteristics is not None:
            return _append_attached_declaration_fragments(
                characteristics,
                fragments,
            )
    return None


def _attached_reverse_declaration_grant(
    text: str,
    *,
    source_name: str,
) -> tuple[str, Mapping[str, Any], tuple[str, ...]] | None:
    match = re.fullmatch(
        r"(?P<subject>(?:Enchanted|Equipped) creature) "
        r"(?P<rule>can't be blocked) and has (?P<keyword>[A-Za-z -]+)\.?",
        text,
        re.IGNORECASE,
    )
    if match is None:
        return None
    fragments = _declaration_grant_fragments(
        _self_declaration_rule(match.group("rule")),
        source_name=source_name,
    )
    characteristics = attached_fixed_characteristics_handler(
        f"{match.group('subject')} has {match.group('keyword')}.",
        source_name=source_name,
    )
    if not fragments or characteristics is None:
        return None
    return _append_attached_declaration_fragments(
        characteristics,
        fragments,
    )


def _query_characteristic_declaration_grant(
    text: str,
    *,
    source_name: str,
) -> tuple[str, tuple[Mapping[str, Any], ...], tuple[str, ...]] | None:
    """Both continuous effects must select exactly the same current recipients."""
    separators = tuple(re.finditer(r",?\s+and\s+", text, re.IGNORECASE))
    for separator in reversed(separators):
        characteristic_text = text[: separator.start()].rstrip(", ")
        rule_body = text[separator.end() :].rstrip(".")
        subject_match = re.fullmatch(
            r"(?P<subject>.+?) (?:ha(?:ve|s) .+|(?P<anthem>get [+-]\d+/[+-]\d+))",
            characteristic_text,
            re.IGNORECASE,
        )
        if subject_match is None:
            continue
        parsed = fixed_characteristic_battlefield_query_subject(subject_match["subject"])
        if parsed is None:
            continue
        if subject_match["anthem"]:
            if parsed[0] != "source_controller" or not re.fullmatch(
                r"can['’]t be blocked (?:except )?by creatures with defender", rule_body, re.IGNORECASE,
            ):
                continue
            characteristic = fixed_power_toughness_anthem_handler(
                characteristic_text + ".", source_name=source_name,
            )
            template = "static-query-anthem-bound-rules-v1"
        else:
            characteristic = fixed_query_keyword_grant_handler(characteristic_text + ".")
            template = "static-query-keywords-bound-rules-v1"
        if characteristic is None or characteristic[1]["condition"] != {
            "target_controller": parsed[0],
            "predicate": parsed[1].to_dict(),
            "exclude_source": parsed[2],
        }:
            continue
        fragments = _declaration_grant_fragments(
            _self_declaration_rule(rule_body),
            source_name=source_name,
        )
        if not fragments:
            continue
        from .bound_declaration_rules import bound_rule_handler
        rule = bound_rule_handler(
            scope="fixed_query", query=parsed[1], rules=fragments,
            controller=parsed[0], exclude_source=parsed[2],
        )
        if rule is None:
            continue
        required = characteristic[2]
        if isinstance(required, str):
            required = (required,)
        return template, (characteristic[1], rule[1]), tuple(sorted({*required, *rule[2]}))
    return None


def fixed_static_declaration_grant_handler(
    oracle_line: str,
    *,
    source_name: str = "source",
) -> tuple[str, Mapping[str, Any] | tuple[Mapping[str, Any], ...], tuple[str, ...]] | None:
    """Grant exact declaration fragments to an attached or queried set."""

    text = _TRAILING_REMINDER.sub("", oracle_line.strip()).strip()
    return (
        conditional_characteristic_declaration_grant(text, source_name=source_name)
        or power_maximum_blockers_handler(text)
        or _attached_restraint_composition(text, source_name=source_name)
        or _attached_stat_activation_prohibition(text, source_name=source_name)
        or _attached_subtype_restriction(text, source_name=source_name)
        or _direct_declaration_grant(text, source_name=source_name)
        or _attached_reverse_declaration_grant(
            text,
            source_name=source_name,
        )
        or _attached_characteristic_declaration_grant(
            text,
            source_name=source_name,
        )
        or _query_characteristic_declaration_grant(text, source_name=source_name)
    )


__all__ = [
    "declaration_static_node",
    "fixed_declaration_fragment_sequence",
    "fixed_static_declaration_grant_handler",
]
