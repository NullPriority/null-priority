from __future__ import annotations

"""Compile explicit token abilities into source-pinned typed programs."""

import copy
from dataclasses import replace
from . import regex_working_set as re
from typing import Any, Callable, Mapping, Sequence

from ..ability_fragments import ability_fragment_to_dict, canonical_ability_fragments
from ..declaration_fragments import DeclarationRestrictionTemplate,DeclarationRequirementTemplate
from ..characteristic_evaluation import type_parts
from ..fixed_token_production import TYPED_TOKEN_ABILITY_MECHANIC_ID
from ..rules.capabilities import (
    CapabilityRegistry,
    capability_dependencies_for_node,
)
from ..semantic_runtime.ability_fragments import fragments_from_descriptors
from .closed_static_nodes import closed_static_or_replacement_node
from .dependency_gate import dependency_gate
from .ir_model import OracleNode, SourceSpan


CompileInner = Callable[..., OracleNode | None]
TriggerNode = Callable[..., OracleNode | None]
EffectTemplate = Callable[..., tuple[Any, ...]]
GrantEffectTemplates = Callable[..., tuple[Any, Any]]

_QUOTED = re.compile(r'"(?P<ability>[^"]+)"')
_COPY_DEATH_DRAW_GRANT = re.compile(
    r"(?P<creation>[^:\n]+:\s*Create a token that's a copy of another target creature you control\.) "
    r'It gains haste and "(?P<ability>When this token dies, draw a card\.)" '
    r'(?P<cleanup>Sacrifice it at the beginning of the next end step\. Activate only as a sorcery\.)',
    re.IGNORECASE,
)
_POSTPOSED = re.compile(
    r'\.\s+(?:It|They)\s+(?:has|have)\s+"[^"]+"\.?',
    re.IGNORECASE,
)
_AND_QUOTED = re.compile(r',?\s+and\s+"[^"]+"', re.IGNORECASE)
_WITH_QUOTED = re.compile(r'\s+with\s+"[^"]+"', re.IGNORECASE)
_NESTED_TOKEN_DEATH = re.compile(
    r"(?P<body>When this token dies, create [^'.]+ tokens? with [^'.]+)"
    r" and '(?P<activation>\{[WUBRGC]\}: [^']+)'",
    re.IGNORECASE,
)
_ABILITY_WORD = re.compile(r"^[A-Za-z][A-Za-z ']+\s+[—-]\s+(?P<body>.+)$")
_PERMANENT_CARD_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
_SPELL_CARD_TYPES = frozenset({"instant", "sorcery"})
_CREATURE_TOKEN_WITHOUT_STATS = re.compile(
    r"(\bcreate (?:a|an|[1-9]\d*|one|two|three|four|five|six|seven|eight|nine|ten)(?: tapped)? )"
    r"(?=(?:white|blue|black|red|green|colorless)\b[^.\n]*\bcreature tokens?\b)",
    re.IGNORECASE,
)


def _fixed_token_keyword_shell(text: str) -> tuple[str, tuple[str, ...]] | None:
    """Retain one intrinsic Firebending instance through the typed child owner."""
    from .keyword_event_effect_nodes import fixed_keyword_event_effect_spec

    match = re.search(
        r"(?P<separator>\bwith|\band|,)\s+(?P<keyword>[A-Za-z]+ [1-9]\d*)\.?$",
        text, re.IGNORECASE,
    )
    if match is None:
        return None
    spec = fixed_keyword_event_effect_spec(match["keyword"])
    prefix = text[:match.start()].rstrip(", ")
    if (spec is None or spec.keyword != "firebending"
            or re.search(r"\bcreate\b.+\btokens?\b", prefix, re.IGNORECASE) is None):
        return None
    return prefix + ".", (match["keyword"],)


_VEHICLE_TOKEN = re.compile(
    r"Create (?:a|one) (?P<power>[0-9]+)/(?P<toughness>[0-9]+) colorless Vehicle artifact token"
    r"(?: named (?P<name>[A-Z][A-Za-z0-9' -]*?))? with (?P<flying>flying and )?"
    r"crew (?P<crew>0|[1-9][0-9]*)\.$",
    re.IGNORECASE,
)
_NAMED_ARTIFACT_LEAVE_DAMAGE = re.compile(
    r'Create a colorless artifact token named (?P<name>[A-Z][A-Za-z\' -]*?) with '
    r'"(?P<ability>When this token leaves the battlefield, it deals [1-9][0-9]* damage to any target\.)"\.?$',
    re.IGNORECASE,
)


def _token_definition_shell(outer, abilities, printed_definition, result, grant_effect_templates, compile_effect):
    def with_token_definition(fallback):
        def compile_definition(body, **fields):
            if body.strip().casefold() == printed_definition.casefold():
                return result
            return fallback(body, **fields)
        return compile_definition

    def with_grants(*scope):
        source, trigger = grant_effect_templates(*scope)
        return with_token_definition(source), with_token_definition(trigger)

    return (outer + printed_definition, abilities), with_grants, with_token_definition(compile_effect)


def _vehicle_token_shell(match, text, grant_effect_templates, compile_effect):
    from ..fixed_token_production import fixed_ordinary_token_name
    from ..rules.token_creation_capability_shapes import FIXED_VEHICLE_TOKEN_MECHANIC

    keywords = ["Flying"] if match["flying"] else []
    definition = {
        "op": "create_token", "controller": "$controller", "quantity": 1,
        "name": match["name"] or fixed_ordinary_token_name(("Vehicle",)),
        "characteristics": {
            "type_line": "Token Artifact — Vehicle", "colors": [],
            "power": match["power"], "toughness": match["toughness"], "keywords": keywords,
            **({"literal_token_name_version": 1} if match["name"] else {}),
        },
    }
    mechanics = ("cr-111-tokens", FIXED_VEHICLE_TOKEN_MECHANIC,
                 *(("fixed-named-token",) if match["name"] else ()), *(value.casefold() for value in keywords))
    return _token_definition_shell(
        text[:match.start()], ("Crew " + match["crew"],), "Create a colorless Vehicle artifact token.",
        ("fixed-vehicle-token-v1", (definition,), None, mechanics), grant_effect_templates, compile_effect,
    )


def _named_artifact_token_shell(match, text, grant_effect_templates, compile_effect):
    definition = {
        "op": "create_token", "controller": "$controller", "quantity": 1, "name": match["name"],
        "characteristics": {"type_line": "Token Artifact", "colors": [], "keywords": [], "literal_token_name_version": 1},
    }
    return _token_definition_shell(
        text[:match.start()], (match["ability"],), f"Create a colorless artifact token named {match['name']}.",
        ("fixed-named-departure-artifact-token-v1", (definition,), None, ("cr-111-tokens", "fixed-named-token")),
        grant_effect_templates, compile_effect,
    )


def _token_ability_shell(text: str) -> tuple[str, tuple[str, ...]] | None:
    """Separate explicit token abilities from a completely represented shell."""

    normalized = text.strip()
    matches = tuple(_QUOTED.finditer(normalized))
    if not matches:
        return _fixed_token_keyword_shell(normalized)
    if len(matches) > 2:
        return None
    prefix = normalized[: matches[0].start()]
    if (
        re.search(r"\bcreates?\b", prefix, re.IGNORECASE) is None
        or re.search(r"\btokens?\b", prefix, re.IGNORECASE) is None
    ):
        return None
    shell = _POSTPOSED.sub(".", normalized)
    shell = _AND_QUOTED.sub("", shell)
    shell = re.sub(r' except (?:(?:it|the token) has|(?:it|the token) gains) "[^\"]+"', "", shell, flags=re.I)
    shell = _WITH_QUOTED.sub("", shell)
    shell = re.sub(r"\s+\.", ".", shell).strip()
    if shell == normalized or '"' in shell:
        return None
    return shell, tuple(match.group("ability") for match in matches)


def _source_descriptor(type_line: str) -> str:
    lowered = type_line.casefold()
    if "creature" in lowered:
        return "this creature"
    if "artifact" in lowered:
        return "this artifact"
    if "enchantment" in lowered:
        return "this enchantment"
    return "this permanent"


def _compile_token_ability_text(text: str, *, type_line: str) -> str:
    return re.sub(
        r"\bthis token\b",
        _source_descriptor(type_line),
        text,
        flags=re.IGNORECASE,
    )


def _created_token_effects(value: Any) -> tuple[Mapping[str, Any], ...]:
    found: list[Mapping[str, Any]] = []
    if isinstance(value, Mapping):
        if value.get("op") == "create_token":
            found.append(value)
        for child in value.values():
            found.extend(_created_token_effects(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            found.extend(_created_token_effects(child))
    return tuple(found)


def _with_token_fragments(
    value: Any,
    *,
    fragments: Sequence[Mapping[str, Any]],
    query_defined_stats: bool = False,
    post_entry_copy_grant: bool = False,
) -> tuple[Any, int]:
    if isinstance(value, Mapping):
        result = {str(key): copy.deepcopy(child) for key, child in value.items()}
        if result.get("op") == "create_token":
            if "copy_spec" in result:
                recipe = result["copy_spec"]
                if post_entry_copy_grant:
                    from ..token_copy_recipes import POST_ENTRY_COPY_GRANT_VERSION, TokenCopyRecipeSpec

                    grant, = canonical_ability_fragments(fragments)
                    result["copy_spec"] = replace(
                        TokenCopyRecipeSpec.from_dict(recipe), schema_version=POST_ENTRY_COPY_GRANT_VERSION,
                        post_entry_grant=grant,
                    ).to_dict()
                else:
                    recipe["exception"]["add_ability_fragments"] = [
                        copy.deepcopy(dict(fragment)) for fragment in fragments
                    ]
                return result, 1
            characteristics = dict(result.get("characteristics") or {})
            if query_defined_stats:
                characteristics.update(power="*", toughness="*")
            characteristics["ability_fragments"] = [
                *copy.deepcopy(list(characteristics.get("ability_fragments") or ())),
                *(copy.deepcopy(dict(fragment)) for fragment in fragments),
            ]
            result["characteristics"] = characteristics
            return result, 1
        changed = 0
        for key, child in tuple(result.items()):
            result[key], count = _with_token_fragments(
                child, fragments=fragments, query_defined_stats=query_defined_stats,
                post_entry_copy_grant=post_entry_copy_grant,
            )
            changed += count
        return result, changed
    if isinstance(value, (list, tuple)):
        result = []
        changed = 0
        for child in value:
            updated, count = _with_token_fragments(
                child, fragments=fragments, query_defined_stats=query_defined_stats,
                post_entry_copy_grant=post_entry_copy_grant,
            )
            result.append(updated)
            changed += count
        return (tuple(result) if isinstance(value, tuple) else result), changed
    return copy.deepcopy(value), 0


def _spell_outer_node(
    *,
    node_id: str,
    line: str,
    shell: str,
    span: SourceSpan,
    source_name: str,
    effect_template: EffectTemplate,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry,
    capability_profile: str,
) -> OracleNode | None:
    ability_word = _ABILITY_WORD.fullmatch(shell)
    body = ability_word.group("body") if ability_word is not None else shell
    template, effects, target_schema, mechanics = effect_template(
        body, card_name=source_name
    )
    if template is None:
        return None
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=target_schema,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if gate.blockers or gate.closure is None:
        return None
    return OracleNode(
        node_id=node_id,
        kind="spell_ability",
        text=line,
        span=span,
        active_zone="stack",
        event="resolve",
        lowerable=True,
        exact=True,
        template_id=template,
        effects=effects,
        target_schema=target_schema,
        mechanics=mechanics,
        **gate.node_capabilities(closure_is_not_none=True),
    )


def _outer_nodes(
    *,
    node_id: str,
    line: str,
    shell: str,
    span: SourceSpan,
    source_name: str,
    printed_card_types: tuple[str, ...],
    keywords: Sequence[str],
    source_attachment_relation: Any,
    effect_template: EffectTemplate,
    compile_inner: CompileInner,
    trigger_node: TriggerNode,
    grant_effect_templates: GrantEffectTemplates,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry,
    capability_profile: str,
    saga_chapter_body: bool = False,
) -> tuple[OracleNode, ...] | None:
    if saga_chapter_body or set(printed_card_types).intersection(_SPELL_CARD_TYPES):
        node = _spell_outer_node(
            node_id=node_id,
            line=line,
            shell=shell,
            span=span,
            source_name=source_name,
            effect_template=effect_template,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        return (node,) if node is not None else None
    residuals: list[Any] = []
    source_effect, source_trigger_effect = grant_effect_templates(
        True,
        tuple(printed_card_types),
        source_attachment_relation,
    )
    node = compile_inner(
        node_id=node_id,
        line=shell,
        material_line=shell,
        span=span,
        card_name=source_name,
        type_line=" ".join(value.title() for value in printed_card_types),
        keywords=keywords,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        effect_template=source_effect,
        trigger_effect_template=source_trigger_effect,
    )
    if node is None:
        node = trigger_node(
            node_id=node_id,
            line=shell,
            material_line=shell,
            span=span,
            card_name=source_name,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            effect_template=source_trigger_effect,
        )
    return (
        (replace(node, text=line, span=span),)
        if node is not None and node.exact and not residuals
        else None
    )


def _inner_node(
    *,
    node_id: str,
    quoted: str,
    token_type_line: str,
    token_keywords: tuple[str, ...],
    span: SourceSpan,
    compile_inner: CompileInner,
    trigger_node: TriggerNode,
    grant_effect_templates: GrantEffectTemplates,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry,
    capability_profile: str,
    copy_recipe: bool = False,
    token_source_name: str = "Created Token",
) -> tuple[OracleNode, str] | None:
    compiled_text = _compile_token_ability_text(
        quoted, type_line=token_type_line
    )
    residuals: list[Any] = []
    token_types = tuple(sorted(type_parts(token_type_line)[0]))
    effect_template, trigger_effect_template = grant_effect_templates(
        True, token_types, None
    )
    cleanup = (_copiable_cleanup_child(node_id=node_id, text=compiled_text, span=span,
        source_name=token_source_name, capability_registry=capability_registry, capability_profile=capability_profile)
        if copy_recipe else None)
    if cleanup is not None:
        return cleanup, compiled_text
    if token_type_line == "Token Artifact — Vehicle" and re.fullmatch(r"Crew (?:0|[1-9][0-9]*)", quoted):
        from .crew_nodes import ordinary_crew_keyword_node

        node = ordinary_crew_keyword_node(
            node_id=node_id, line=quoted, material_line=quoted, span=span, mechanics=("crew",),
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        )
        return (node, quoted) if node is not None and node.exact and not residuals else None
    from .keyword_event_effect_nodes import fixed_keyword_event_effect_spec
    from .granted_keyword_event_nodes import _keyword_inner_node
    keyword = fixed_keyword_event_effect_spec(compiled_text)
    node = (_keyword_inner_node(keyword, node_id=node_id, line=compiled_text,
        material_line=compiled_text, span=span, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
        if keyword is not None and keyword.keyword == "firebending" else None)
    if node is None:
        node = compile_inner(
            node_id=node_id,
            line=compiled_text,
            material_line=compiled_text,
            span=span,
            card_name=token_source_name,
            type_line=token_type_line,
            keywords=token_keywords,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            effect_template=effect_template,
            trigger_effect_template=trigger_effect_template,
        )
    if node is None:
        node = trigger_node(
            node_id=node_id,
            line=compiled_text,
            material_line=compiled_text,
            span=span,
            card_name=token_source_name,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
            effect_template=trigger_effect_template,
        )
    if node is None:
        static_residuals: list[Any] = []
        node = closed_static_or_replacement_node(
            node_id=node_id,
            line=quoted,
            material_line=compiled_text,
            span=span,
            source_name=token_source_name,
            card_types=frozenset(token_types),
            permanent_card_types=_PERMANENT_CARD_TYPES,
            source_is_class=False,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=static_residuals,
        )
        residuals.extend(static_residuals)
    if node is None or not node.exact or residuals:
        return None
    return node, compiled_text


def _copiable_cleanup_child(*, node_id: str, text: str, span: SourceSpan, source_name: str,
                           capability_registry: CapabilityRegistry, capability_profile: str) -> OracleNode | None:
    """Keep a copied recurring ability distinct from delayed aftercare."""
    from .fixed_counter_trigger_nodes import fixed_counter_trigger_binding
    binding = fixed_counter_trigger_binding(text, card_name=source_name)
    if binding is None or binding.event.value != "step.begin":
        return None
    move = re.fullmatch(r"(?P<verb>sacrifice|exile) this (?:creature|permanent)\.?", binding.body, re.I)
    if move is None:
        return None
    sacrifice = move["verb"].casefold() == "sacrifice"
    effect = {"op":"move_if_in_zone", "card":"$source.zone_object", "from":"battlefield",
        "destination":"graveyard" if sacrifice else "exile",
        **({"transition_kind":"sacrifice", "required_controller":"$controller"} if sacrifice else {})}
    dependencies = ("token.creation.fixed_copy", "trigger.placement.apnap", *binding.public_capabilities)
    closure = capability_registry.closure(dependencies, profile=capability_profile)
    if not closure.trusted or closure.blockers:
        return None
    return OracleNode(node_id=node_id, kind="triggered_ability", text=text, span=span,
        active_zone=binding.active_zone, event=binding.event.value, event_condition=binding.event_condition,
        lowerable=True, exact=True, template_id="copiable-token-cleanup-trigger-v1", effects=(effect,),
        mechanics=("cr-603-handling-triggered-abilities", "fixed-token-copy", *binding.event_mechanics),
        capability_dependencies=tuple(sorted(dependencies)),
        capability_closure=closure.reachable, capability_profile=closure.profile, capability_fingerprint=closure.fingerprint)


def _token_fragments_and_children(
    *,
    quoted_abilities: tuple[str, ...],
    characteristics: Mapping[str, Any],
    oracle_id: str,
    face_id: str,
    node_id: str,
    span: SourceSpan,
    compile_inner: CompileInner,
    trigger_node: TriggerNode,
    grant_effect_templates: GrantEffectTemplates,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry,
    capability_profile: str,
    copy_recipe: bool = False,
    literal_source_name: str | None = None,
    post_entry_copy_grant: bool = False,
    allow_loyalty: bool = False,
) -> tuple[list[Mapping[str, Any]], list[OracleNode], list[str]] | None:
    from .attached_granted_ability_nodes import attached_granted_ability_plan
    from .granted_static_costs import bind_granted_plan_dependencies

    token_type_line = str(characteristics.get("type_line") or "")
    if not token_type_line.startswith("Token "):
        return None
    token_keywords = tuple(
        str(value) for value in characteristics.get("keywords", ())
    )
    fragments: list[Mapping[str, Any]] = []
    children: list[OracleNode] = []
    direct_mechanics: list[str] = []
    for slot, quoted in enumerate(quoted_abilities, 1):
        child_id = f"{node_id}:token-ability:{slot}"
        nested = _NESTED_TOKEN_DEATH.fullmatch(quoted.strip()) if not copy_recipe else None
        child_inputs = dict(
            node_id=child_id,
            quoted=nested["body"] + "." if nested is not None else quoted,
            token_type_line=token_type_line,
            token_keywords=token_keywords,
            span=span,
            compile_inner=compile_inner,
            trigger_node=trigger_node,
            grant_effect_templates=grant_effect_templates,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            copy_recipe=copy_recipe,
        )
        token_source_name = "Created Token"
        if post_entry_copy_grant:
            # "Dies" checks any battlefield-to-graveyard occurrence, including
            # when the target was a creature only through a noncopiable effect.
            child_inputs["quoted"] = "When Created Token is put into a graveyard from the battlefield, draw a card."
        compiled = _inner_node(**child_inputs)
        # Keep already represented child programs stable before trying the
        # token definition's printed name through the same source-reference owner.
        if (compiled is None and not copy_recipe and type(literal_source_name) is str
                and literal_source_name and literal_source_name != token_source_name):
            token_source_name = literal_source_name
            compiled = _inner_node(**child_inputs, token_source_name=token_source_name)
        if compiled is None:
            return None
        inner, compiled_text = compiled
        descendants: list[OracleNode] = []
        if nested is not None:
            nested_program = _decorate_nested_token_death(
                inner, activation=nested["activation"], oracle_id=oracle_id, face_id=face_id,
                span=span, compile_inner=compile_inner, trigger_node=trigger_node,
                grant_effect_templates=grant_effect_templates, trusted_mechanics=trusted_mechanics,
                capability_registry=capability_registry, capability_profile=capability_profile,
            )
            if nested_program is None:
                return None
            inner, descendants = nested_program
        if inner.kind == "static_ability":
            static_fragments = fragments_from_descriptors(inner.handlers)
            if not static_fragments:
                return None
            fragments.extend(
                ability_fragment_to_dict(fragment)
                for fragment in static_fragments
            )
            direct_mechanics.extend(inner.mechanics)
            if any(isinstance(fragment,(DeclarationRestrictionTemplate,DeclarationRequirementTemplate)) for fragment in static_fragments):
                direct_mechanics.append('fixed-token-declaration-fragment')
            continue
        plan = attached_granted_ability_plan(
            node=inner,
            quoted_text=compiled_text,
            oracle_id=oracle_id,
            face_id=face_id,
            source_line=span.line,
            card_name=token_source_name,
            keywords=token_keywords,
            node_id=child_id,
            display_text=quoted,
            allow_loyalty=allow_loyalty,
        )
        if plan is None:
            return None
        inner = bind_granted_plan_dependencies(inner, plan, capability_registry, capability_profile)
        if inner is None:
            return None
        fragments.append(plan.fragment)
        children.append(
            replace(
                inner,
                node_id=child_id,
                kind=plan.node_kind,
                text=quoted,
                span=span,
                residual_ids=(),
            )
        )
        children.extend(descendants)
    return fragments, children, direct_mechanics


def _decorate_outer_nodes(
    *,
    outer_nodes: tuple[OracleNode, ...],
    fragments: Sequence[Mapping[str, Any]],
    direct_mechanics: Sequence[str],
    capability_registry: CapabilityRegistry,
    capability_profile: str,
    query_defined_stats: bool = False,
    post_entry_copy_grant: bool = False,
) -> tuple[OracleNode, ...] | None:
    # These intrinsic restrictions already have a closed fixed-definition
    # representation. Keep its legacy capability shape when adding no child
    # program or broader static fragment.
    intrinsic_declarations = bool(fragments) and all(
        isinstance(fragment, DeclarationRestrictionTemplate)
        and fragment.template_id in {
            "intrinsic-block-prohibition-v1", "intrinsic-unblockable-v1"
        }
        for fragment in canonical_ability_fragments(fragments)
    )
    mechanics = tuple(
        dict.fromkeys(
            (
                *(mechanic for node in outer_nodes for mechanic in node.mechanics),
                *(() if intrinsic_declarations else (TYPED_TOKEN_ABILITY_MECHANIC_ID,)),
                *direct_mechanics,
            )
        )
    )
    result: list[OracleNode] = []
    changed = 0
    for outer in outer_nodes:
        try:
            effects, count = _with_token_fragments(
                outer.effects, fragments=fragments, query_defined_stats=query_defined_stats,
                post_entry_copy_grant=post_entry_copy_grant,
            )
        except ValueError:
            return None
        changed += count
        if not count:
            result.append(outer)
            continue
        dependencies = capability_dependencies_for_node(
            effects=effects,
            target_schema=outer.target_schema,
            mechanic_ids=mechanics,
            cost_schema=outer.cost,
        )
        if not dependencies:
            return None
        # Decorating the created token refines the body, not the subscription.
        # Retain explicit container/event owners already proven by the shell.
        from ..rules.token_creation_capability_shapes import FIXED_VEHICLE_TOKEN_MECHANIC, token_definition_payload_dependencies

        owned_vehicle = {
            dependency for effect in _created_token_effects(effects)
            for dependency in token_definition_payload_dependencies(effect, mechanics)
        } if FIXED_VEHICLE_TOKEN_MECHANIC in mechanics else set()
        dependencies = tuple(sorted(set(dependencies) | set(outer.capability_dependencies) | owned_vehicle))
        closure = capability_registry.closure(
            dependencies, profile=capability_profile
        )
        if not closure.trusted or closure.blockers:
            return None
        result.append(
            replace(
                outer,
                effects=effects,
                mechanics=mechanics,
                capability_dependencies=dependencies,
                capability_closure=closure.reachable,
                capability_profile=closure.profile,
                capability_fingerprint=closure.fingerprint,
            )
        )
    return tuple(result) if changed == 1 else None


def _decorate_nested_token_death(
    node: OracleNode,
    *,
    activation: str,
    oracle_id: str,
    face_id: str,
    span: SourceSpan,
    compile_inner: CompileInner,
    trigger_node: TriggerNode,
    grant_effect_templates: GrantEffectTemplates,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry,
    capability_profile: str,
) -> tuple[OracleNode, list[OracleNode]] | None:
    """Bind the second token's activation to its own exact creation result."""
    if node.event != "creature.dies.self" or node.target_schema is not None or len(node.effects) != 1:
        return None
    effect, = node.effects
    characteristics = effect.get("characteristics")
    if effect.get("op") != "create_token" or "copy_spec" in effect or not isinstance(characteristics, Mapping):
        return None
    compiled = _token_fragments_and_children(
        quoted_abilities=(activation,), characteristics=characteristics,
        oracle_id=oracle_id, face_id=face_id, node_id=node.node_id, span=span,
        compile_inner=compile_inner, trigger_node=trigger_node,
        grant_effect_templates=grant_effect_templates, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile,
        literal_source_name=effect.get("name"),
    )
    if compiled is None:
        return None
    fragments, descendants, mechanics = compiled
    if len(descendants) != 1 or descendants[0].kind != "granted_activated_ability":
        return None
    decorated = _decorate_outer_nodes(
        outer_nodes=(node,), fragments=fragments, direct_mechanics=mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    return (decorated[0], descendants) if decorated is not None else None



def empower_jace_children(
    *, record, face_id, node_id, span, compile_inner, trigger_node, grant_effect_templates,
    trusted_mechanics, capability_registry, capability_profile,
):
    """Lower both intrinsic loyalty abilities at the source of the keyword action."""
    from ..rules.token_creation_reflexive import empower_jace_token_characteristics

    if capability_registry is None:
        return None
    return _token_fragments_and_children(
        quoted_abilities=("−1: Surveil 1.", "−3: Draw a card."),
        characteristics=empower_jace_token_characteristics(),
        oracle_id=record.oracle_id, face_id=face_id, node_id=node_id, span=span,
        compile_inner=compile_inner, trigger_node=trigger_node, grant_effect_templates=grant_effect_templates,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, allow_loyalty=True,
    )


def ordinal_empower_nodes(
    *, record, face_id, node_id, line, span, residuals, compile_inner, trigger_node,
    grant_effect_templates, trusted_mechanics, capability_registry, capability_profile,
):
    """Compile the exact first-noncreature cast trigger and two token loyalty children."""
    if not line.startswith("Whenever you cast your first noncreature spell each turn, "):
        return None
    from .spell_cast_predicates import fixed_spell_cast_binding_spec
    from .dependency_gate import explicit_capabilities_gate
    from .gated_node import build_gated_triggered_node
    from ..rules.token_creation_reflexive import (
        EMPOWER_JACE_MECHANIC, empower_jace_effect, ordinal_empower_dependencies, ordinal_empower_subject,
    )

    text = record.oracle_text or ""
    lines = text.splitlines()
    clause, _, reminder = line.partition(" (")
    binding = fixed_spell_cast_binding_spec(clause)
    if (face_id != "front" or node_id != f"{face_id}:n2" or record.layout != "normal"
            or record.mana_cost != "{3}{U}" or record.type_line != "Enchantment"
            or tuple(record.colors) != ("U",) or len(lines) != 2 or lines[1] != line
            or (span.start, span.end, span.line) != (len(lines[0]) + 1, len(text), 2)
            or binding is None or binding.subject != ordinal_empower_subject()
            or binding.body != "empower Jace 1."
            or reminder != (
                "Put a loyalty counter on a Jace token you control. If you don't control one, "
                'first create a blue Jace planeswalker token with "[−1]: Surveil 1" and "[−3]: Draw a card.")'
            )):
        return None
    required = set(ordinal_empower_dependencies())
    gate = explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    children = ()
    effects = ()
    if not gate.blockers:
        compiled = empower_jace_children(
            record=record, face_id=face_id, node_id=node_id, span=span,
            compile_inner=compile_inner, trigger_node=trigger_node, grant_effect_templates=grant_effect_templates,
            trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        if compiled is None:
            return None
        fragments, children, _ = compiled
        if len(children) != 2:
            return None
        required.update(cap for child in children for cap in child.capability_dependencies)
        gate = explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
        if not gate.blockers:
            effects = (empower_jace_effect(fragments, amount=1),)
    outer = build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals, gate=gate,
        lowerable=not gate.blockers, event="spell.cast", event_condition=binding.subject.event_condition,
        reason="Empower requires qualified cast history, amount one and both loyalty abilities",
        template_id="first-noncreature-cast-empower-one-v1", effects=effects,
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast", EMPOWER_JACE_MECHANIC),
    )
    return (outer,) if gate.blockers else (outer, *children)


def _empower_jace_token_nodes(
    *, record, face_id, node_id, line, material_line, span, source_name, compile_inner, trigger_node,
    grant_effect_templates, trusted_mechanics, capability_registry, capability_profile,
):
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.token_creation_reflexive import (
        EMPOWER_JACE_LEGACY_AMOUNT, EMPOWER_JACE_MECHANIC, empower_jace_dependencies, empower_jace_effect,
    )

    if capability_registry is None:
        return None
    # Ignore a trailing reminder only. A material suffix must stay residual.
    shell = re.sub(r" \([^()]*\)$", "", material_line)
    match = re.fullmatch(r"When (?P<source>.+) enters, empower Jace (?P<n>0|[1-9][0-9]*)\.", shell, re.IGNORECASE)
    if match is None or not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    compiled = empower_jace_children(
        record=record, face_id=face_id, node_id=node_id, span=span,
        compile_inner=compile_inner, trigger_node=trigger_node, grant_effect_templates=grant_effect_templates,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if compiled is None:
        return None
    fragments, children, _ = compiled
    try:
        amount = int(match["n"])
    except ValueError:
        return None
    dependencies = set(empower_jace_dependencies(amount))
    # The new ordinal authority cannot authorize arbitrary nonlegacy ETB amounts.
    if amount != EMPOWER_JACE_LEGACY_AMOUNT:
        return None
    dependencies.update(cap for child in children for cap in child.capability_dependencies)
    closure = capability_registry.closure(dependencies, profile=capability_profile)
    if not closure.trusted or closure.blockers:
        return None
    outer = OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="permanent.enter.self", lowerable=True, exact=True,
        template_id="empower-jace-two-v1" if amount == EMPOWER_JACE_LEGACY_AMOUNT else "empower-jace-fixed-v2",
        effects=(empower_jace_effect(fragments, amount=amount),),
        mechanics=("cr-603-handling-triggered-abilities", EMPOWER_JACE_MECHANIC),
        runtime_coverage=("current_ability_fragment_required",),
        capability_dependencies=tuple(sorted(dependencies)), capability_closure=closure.reachable,
        capability_profile=closure.profile, capability_fingerprint=closure.fingerprint,
    )
    return (outer, *children)


def _restore_token_stats(shell, quoted_abilities):
    shell, missing_stats = _CREATURE_TOKEN_WITHOUT_STATS.subn(r"\g<1>0/0 ", shell, count=1)
    if not missing_stats and len(quoted_abilities) == 1:
        from ..native_rules import native
        native_legendary_live_token_shell = native.native_legendary_live_token_shell
        named_shell = native_legendary_live_token_shell(shell, quoted_abilities[0])
        if named_shell is not None:
            shell, missing_stats = named_shell, 1
    return shell, missing_stats


def typed_token_ability_nodes(
    *,
    record: Any,
    face_id: str,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    source_name: str,
    effect_template: EffectTemplate,
    keywords: Sequence[str],
    printed_card_types: tuple[str, ...],
    source_attachment_relation: Any,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    compile_inner: CompileInner,
    trigger_node: TriggerNode,
    grant_effect_templates: GrantEffectTemplates,
    compile_spell_shell: Callable[[str], tuple[OracleNode, ...] | None] | None = None,
    saga_chapter_body: bool = False,
) -> tuple[OracleNode, ...] | None:
    """Compile one closed token shell plus independently exact abilities."""

    empower = _empower_jace_token_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line,
        span=span, source_name=source_name, compile_inner=compile_inner, trigger_node=trigger_node,
        grant_effect_templates=grant_effect_templates, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if empower is not None:
        return empower
    from .linked_death_token_copy import linked_death_token_copy_nodes

    linked_death = linked_death_token_copy_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line, span=span,
        source_name=source_name, registry=capability_registry, profile=capability_profile,
    )
    if linked_death is not None:
        return linked_death
    from .olivia_crimson_bride import olivia_crimson_bride_nodes

    olivia = olivia_crimson_bride_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line, span=span,
        source_name=source_name, registry=capability_registry, profile=capability_profile,
    )
    if olivia is not None:
        return olivia
    from .named_equipment_token_templates import named_equipment_ability_shell, equipment_token_children
    equipment_shell = named_equipment_ability_shell(material_line)
    post_entry = _COPY_DEATH_DRAW_GRANT.fullmatch(material_line)
    vehicle = _VEHICLE_TOKEN.search(material_line)
    named_artifact = _NAMED_ARTIFACT_LEAVE_DAMAGE.search(material_line)
    if post_entry is not None:
        parsed = (post_entry["creation"] + " It gains haste. " + post_entry["cleanup"], (post_entry["ability"],))
    elif vehicle is not None:
        parsed, grant_effect_templates, effect_template = _vehicle_token_shell(
            vehicle, material_line, grant_effect_templates, effect_template,
        )
    elif named_artifact is not None:
        parsed, grant_effect_templates, effect_template = _named_artifact_token_shell(
            named_artifact, material_line, grant_effect_templates, effect_template,
        )
    else:
        parsed = equipment_shell[:2] if equipment_shell is not None else _token_ability_shell(material_line)
    if parsed is None or capability_registry is None:
        return None
    shell, quoted_abilities = parsed
    if (
        not record.faces and "{X}" in record.mana_cost
        and _SPELL_CARD_TYPES.intersection(printed_card_types) and re.search(r"\bX\b", shell)
    ):
        from .declared_effect_amounts import declared_spell_effect_compiler

        effect_template = declared_spell_effect_compiler(
            record, is_spell=True, oracle_text=record.oracle_text, compile_effect=effect_template,
        )
        if material_line.rstrip().endswith('."') and not shell.endswith("."):
            shell += "."
    # Reuse the fixed creature parser for color, subtype and keyword spelling.
    # The temporary pair is replaced only after both intrinsic stats are proven.
    shell, missing_stats = _restore_token_stats(shell, quoted_abilities)
    outer_nodes = compile_spell_shell(shell) if compile_spell_shell is not None else _outer_nodes(
        node_id=node_id,
        line=line,
        shell=shell,
        span=span,
        source_name=source_name,
        printed_card_types=printed_card_types,
        keywords=keywords,
        source_attachment_relation=source_attachment_relation,
        effect_template=effect_template,
        compile_inner=compile_inner,
        trigger_node=trigger_node,
        grant_effect_templates=grant_effect_templates,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        saga_chapter_body=saga_chapter_body,
    )
    if outer_nodes is None:
        return None
    created = tuple(
        effect
        for outer in outer_nodes
        for effect in _created_token_effects(outer.effects)
    )
    if len(created) != 1:
        return None
    characteristics = created[0].get("characteristics")
    if "copy_spec" in created[0]:
        # Only abilities inside the copy exception become copiable. Separate
        # ability grants need their own duration-aware result owner.
        copy_exception = material_line.split(", except ", 1)
        if post_entry is None and (len(copy_exception) != 2 or any(match.start() < material_line.index(", except ")
            for match in _QUOTED.finditer(material_line)) or re.search(r"\. (?:It|They|That token|Those tokens) (?:has|have|gains?) ", copy_exception[1], re.I)):
            return None
        # Token child compilation assumes a creature. Keep wider copy domains
        # residual rather than assigning that type to an arbitrary permanent.
        subject = re.search(r"(?:copy|copies) of ([^,.]+)", shell, re.I)
        if subject is None or re.search(r"\bcreature\b", subject[1], re.I) is None:
            return None
        characteristics = {"type_line": "Token Creature", "keywords": []}
    if not isinstance(characteristics, Mapping):
        return None
    compiled = equipment_token_children(
        record=record, characteristics=characteristics, name=created[0]['name'],
        quoted=quoted_abilities, equip_cost=equipment_shell[2], face_id=face_id,
        node_id=node_id, span=span, capability_registry=capability_registry,
        capability_profile=capability_profile,
    ) if equipment_shell is not None else _token_fragments_and_children(
        quoted_abilities=quoted_abilities,
        characteristics=characteristics,
        oracle_id=record.oracle_id,
        face_id=face_id,
        node_id=node_id,
        span=span,
        compile_inner=compile_inner,
        trigger_node=trigger_node,
        grant_effect_templates=grant_effect_templates,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        copy_recipe="copy_spec" in created[0],
        literal_source_name=created[0].get("name"),
        post_entry_copy_grant=post_entry is not None,
    )
    if compiled is None:
        return None
    return _finalize_quoted_token_nodes(capability_profile, capability_registry, compiled, created, missing_stats, outer_nodes, post_entry)


def _finalize_quoted_token_nodes(capability_profile, capability_registry, compiled, created, missing_stats, outer_nodes, post_entry):
    fragments, children, direct_mechanics = compiled
    if missing_stats:
        from ..rules.token_creation_capability_shapes import query_defined_token_stat_dependencies

        if "copy_spec" in created[0]:
            return None
        try:
            query_defined_token_stat_dependencies(
                {"power": "*", "toughness": "*", "ability_fragments": list(fragments)}
            )
        except ValueError:
            return None
    decorated = _decorate_outer_nodes(
        outer_nodes=outer_nodes,
        query_defined_stats=bool(missing_stats),
        fragments=fragments,
        direct_mechanics=direct_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        post_entry_copy_grant=post_entry is not None,
    )
    return (*decorated, *children) if decorated is not None else None


__all__ = ["typed_token_ability_nodes"]
