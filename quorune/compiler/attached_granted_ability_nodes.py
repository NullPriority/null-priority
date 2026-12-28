from __future__ import annotations

from dataclasses import dataclass, replace
from . import regex_working_set as re
from typing import Any, Callable, Mapping, Sequence

from ..attachment_references import AttachmentReferenceKind
from ..abilities import ActivatedAbility, parse_activated_abilities
from ..ability_fragments import (
    GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION,
    GrantedActivatedAbilitySpec,
    GrantedTriggeredAbilitySpec,
    ability_fragment_to_dict,
)
from ..created_token_counter_model import (
    ATTACHMENT_COUNT_COUNTER_CAPABILITY, ATTACHMENT_COUNT_COUNTER_VERSION,
    CREATE_THEN_COUNTER, uses_attachment_count_counters, validate_created_token_counter,
)
from ..fixed_mana_abilities import compile_fixed_activated_mana_ability
from ..mana_restrictions import valid_mana_spend_restriction
from ..granted_activation_model import (
    GRANTED_SOURCE_COUNTER_CAPABILITY, GRANTED_SPORE_COUNTER_COST,
    GRANTED_LOYALTY_VERSION, granted_loyalty_capability,
    GRANTING_ATTACHMENT_PAYMENT_CAPABILITY, GRANTING_ATTACHMENT_PAYMENT_FIELD,
    GRANTING_ATTACHMENT_REFLEXIVE_CAPABILITY, GRANTING_ATTACHMENT_SACRIFICE_REF,
    GrantingAttachmentPayment, GrantingAttachmentPaymentKind, RESTRICTED_MANA_GRANT_CAPABILITY,
)
from ..carddb import CardRecord
from ..rules.capabilities import CapabilityRegistry
from ..rules.activation_counter_cost import SourceCounterRemovalCost
from ..util import normalize_card_name
from .continuous_templates import (
    attached_quoted_ability_handler,
    attached_quoted_ability_text,
    fixed_query_quoted_ability_handler,
    fixed_query_quoted_ability_text,
)
from .conditional_granted_ability_templates import (
    conditional_quoted_ability_text,
    conditional_quoted_ability_handler,
)
from .public_query_effect_amounts import (
    _source_characteristic_amount_base,
)
from .granted_program_bounds import granted_effect_values_are_closed
from .granted_static_costs import compile_static_cost_or_ordinary_inner
from .granted_characteristic_nodes import granted_characteristic_reference_is_closed
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual
from .static_runtime_nodes import runtime_handler_node


GRANTED_ACTIVATED_ABILITY_KIND = "granted_activated_ability"
GRANTED_MANA_ABILITY_KIND = "granted_mana_ability"
GRANTED_TRIGGERED_ABILITY_KIND = "granted_triggered_ability"
GRANTED_STATIC_ABILITY_KIND = 'granted_static_ability'
GRANTED_ABILITY_KINDS = frozenset(
    {
        GRANTED_ACTIVATED_ABILITY_KIND,
        GRANTED_MANA_ABILITY_KIND,
        GRANTED_TRIGGERED_ABILITY_KIND,
        GRANTED_STATIC_ABILITY_KIND,
    }
)
_EXTERNAL_ATTACHMENT_REFERENCE = re.compile(
    r"\b(?:this|that) (?:Aura|Equipment|Fortification)\b"
    r"|\b(?:enchanted|equipped|fortified)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class AttachedGrantedAbilityPlan:
    """One exact inner program and its layer-6 typed grant fragment."""

    node_kind: str
    ability_id: str
    semantic_key: str
    fragment: Mapping[str, Any]
    capability_dependencies: tuple[str, ...] = ()


def attached_granted_program_ability_id(
    *,
    kind: str,
    face_id: str,
    line: int,
    node_id: str | None = None,
) -> str | None:
    token_slot = ""
    emblem_match = re.search(r':emblem-ability:([1-9][0-9]*)$', str(node_id or ''))
    if emblem_match is not None:
        token_slot = ':emblem:' + emblem_match[1]
    token_match = re.search(
        r"(?P<slots>(?::token-ability:[1-9][0-9]*)+)$",
        str(node_id or ""),
    )
    if token_match is not None:
        slots = token_match["slots"].split(":token-ability:")[1:]
        token_slot = ":token:" + ".".join(slots)
    quote_match = re.search(r':quoted-ability:(?P<slot>[1-9][0-9]*)(?::granted)?$',str(node_id or ''))
    if quote_match is not None:
        token_slot = f":quote:{quote_match.group('slot')}"
    if kind in {
        GRANTED_ACTIVATED_ABILITY_KIND,
        GRANTED_MANA_ABILITY_KIND,
    }:
        return f"ability:granted:{face_id}:n{line}{token_slot}"
    if kind == GRANTED_TRIGGERED_ABILITY_KIND:
        return f"trigger:{face_id}:n{line}:granted{token_slot}"
    if kind == GRANTED_STATIC_ABILITY_KIND:
        return f'static:granted:{face_id}:n{line}{token_slot}'
    return None


def _closed_granted_activation(
    ability: ActivatedAbility,
    *,
    source_counter_removal_cost: SourceCounterRemovalCost | None = None,
    allow_loyalty: bool = False,
) -> bool:
    """Keep grants inside the shared closed granted-activation schema."""

    from ..granted_activation_model import normalize_granted_cost_choices
    try:
        normalize_granted_cost_choices(tuple(choice.to_dict() for choice in ability.choices))
    except ValueError:
        return False
    return bool(
        ability.zones == ("battlefield",)
        and ability.compiled_cost
        and not ability.complex_symbols
        and not ability.discard_source
        and not ability.exile_source
        and ability.energy_payment == 0
        and ability.random_discard_payment == 0
        and (ability.loyalty_delta is None or allow_loyalty and ability.loyalty_delta in (-12, -3, -1, 0, 1))
        and ability.source_counter_removal_cost == source_counter_removal_cost
        and not ability.uncompiled_costs
        and ability.generic_reduction_per_legendary_creature == 0
        and (ability.crew_threshold is None or type(ability.crew_threshold) is int and ability.crew_threshold>=0)
        and ability.color_set_mana_output is None
        and ability.activation_limit is None
        and not ability.library_search_types
        and not ability.activation_conditions
        and ability.dynamic_mana_output is None
        and (ability.mana_spend_restriction is None or (
            valid_mana_spend_restriction(ability.mana_spend_restriction)
            and ability.mana_spend_restriction != 'legendary_spell_uncounterable'))
    )


def attached_granted_ability_plan(
    *,
    node: Any,
    quoted_text: str,
    oracle_id: str,
    face_id: str,
    source_line: int,
    card_name: str,
    keywords: Sequence[str],
    node_id: str | None = None,
    display_text: str | None = None,
    allow_static_cost: bool = False,
    granting_attachment_payment: GrantingAttachmentPayment | None = None,
    printed_cost_text: str | None = None,
    source_counter_removal_cost: SourceCounterRemovalCost | None = None,
    allow_loyalty: bool = False,
) -> AttachedGrantedAbilityPlan | None:
    """Build one closed typed grant from an independently exact inner node."""

    if (
        not node.exact
        or node.residual_ids
        or not granted_effect_values_are_closed(node.effects)
    ):
        return None
    if allow_static_cost and node.event == 'cast.cost.modify':
        from .granted_static_costs import static_cost_granted_plan
        return static_cost_granted_plan(node=node, oracle_id=oracle_id, face_id=face_id,
            source_line=source_line, node_id=node_id)
    if allow_static_cost and node.event == 'characteristics.evaluate':
        from .granted_characteristic_nodes import characteristic_granted_plan
        return characteristic_granted_plan(node=node, oracle_id=oracle_id, face_id=face_id,
            source_line=source_line, node_id=node_id)
    if node.kind in {"activated_ability", "mana_ability"}:
        abilities = parse_activated_abilities(
            card_name=card_name,
            oracle_text=quoted_text,
            keywords=keywords,
        )
        if len(abilities) != 1 or not _closed_granted_activation(
            abilities[0], source_counter_removal_cost=source_counter_removal_cost, allow_loyalty=allow_loyalty,
        ):
            return None
        ability = abilities[0]
        if granting_attachment_payment is not None and (not ability.tap_source or ability.mana_ability
                or ability.sorcery_speed or not printed_cost_text):
            return None
        fixed_mana = (
            compile_fixed_activated_mana_ability(ability)
            if ability.mana_ability
            else None
        )
        if ability.mana_ability and fixed_mana is None:
            return None
        node_kind = (
            GRANTED_MANA_ABILITY_KIND
            if ability.mana_ability
            else GRANTED_ACTIVATED_ABILITY_KIND
        )
        ability_id = attached_granted_program_ability_id(
            kind=node_kind,
            face_id=face_id,
            line=source_line,
            node_id=node_id,
        )
        if ability_id is None:
            return None
        semantic_key = f"{oracle_id}:{ability_id}"
        extended_cost = bool(
            ability.untap_source
            or ability.sacrifice_source
            or ability.life_payment
            or ability.choices
            or ability.mana_spend_restriction is not None
        )
        restricted_grant = ability.mana_spend_restriction not in {None, 'nonartifact_spell_prohibited'}
        fragment = ability_fragment_to_dict(
            GrantedActivatedAbilitySpec(
                ability_id=ability_id,
                semantic_key=semantic_key,
                cost_text=printed_cost_text or ability.cost_text,
                effect_text=ability.effect_text,
                mana=tuple(ability.mana.items()),
                tap_source=ability.tap_source,
                sorcery_speed=ability.sorcery_speed,
                mana_ability=ability.mana_ability,
                fixed_mana_outputs=tuple(
                    tuple(mode.bundle.items())
                    for mode in (
                        fixed_mana.modes if fixed_mana is not None else ()
                    )
                ),
                untap_source=ability.untap_source,
                sacrifice_source=ability.sacrifice_source,
                life_payment=ability.life_payment,
                choices=tuple(choice.to_dict() for choice in ability.choices),
                mana_spend_restriction=ability.mana_spend_restriction,
                crew_threshold=ability.crew_threshold,
                granting_attachment_payment=granting_attachment_payment,
                source_counter_removal_cost=(source_counter_removal_cost.to_dict()
                    if source_counter_removal_cost is not None else None),
                loyalty_delta=ability.loyalty_delta,
                schema_version=(GRANTED_LOYALTY_VERSION if ability.loyalty_delta is not None else
                                6 if source_counter_removal_cost is not None else
                                5 if granting_attachment_payment is not None else 4 if restricted_grant
                                else 3 if ability.crew_threshold is not None else 2 if extended_cost else 1),
            )
        )
        return AttachedGrantedAbilityPlan(
            node_kind=node_kind,
            ability_id=ability_id,
            semantic_key=semantic_key,
            fragment=fragment,
            capability_dependencies=(
                *((RESTRICTED_MANA_GRANT_CAPABILITY,) if restricted_grant else ()),
                *((GRANTING_ATTACHMENT_PAYMENT_CAPABILITY,) if granting_attachment_payment is not None else ()),
                *((GRANTED_SOURCE_COUNTER_CAPABILITY,) if source_counter_removal_cost is not None else ()),
                *((granted_loyalty_capability(ability.loyalty_delta),) if ability.loyalty_delta is not None else ()),
            ),
        )
    return _triggered_attachment_grant_plan(
        node=node, quoted_text=quoted_text, oracle_id=oracle_id, face_id=face_id,
        source_line=source_line, node_id=node_id, display_text=display_text,
        granting_attachment_payment=granting_attachment_payment,
    )


def _triggered_attachment_grant_plan(
    *, node, quoted_text, oracle_id, face_id, source_line, node_id, display_text,
    granting_attachment_payment,
) -> AttachedGrantedAbilityPlan | None:
    if node.kind != "triggered_ability" or not node.event:
        return None
    attachment_count = len(node.effects) == 1 and uses_attachment_count_counters(node.effects[0])
    if attachment_count and (node.event != "creature.attacks" or granting_attachment_payment is not None):
        return None
    if granting_attachment_payment is not None and (
        node.event != 'creature.attacks'
        or granting_attachment_payment.kind is not GrantingAttachmentPaymentKind.SACRIFICE
    ):
        return None
    node_kind = GRANTED_TRIGGERED_ABILITY_KIND
    ability_id = attached_granted_program_ability_id(
        kind=node_kind,
        face_id=face_id,
        line=source_line,
        node_id=node_id,
    )
    if ability_id is None:
        return None
    semantic_key = f"{oracle_id}:{ability_id}"
    return AttachedGrantedAbilityPlan(
        node_kind=node_kind,
        ability_id=ability_id,
        semantic_key=semantic_key,
        fragment=ability_fragment_to_dict(
            GrantedTriggeredAbilitySpec(
                ability_id=ability_id,
                semantic_key=semantic_key,
                event=node.event,
                label=display_text or quoted_text,
                schema_version=(GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION if attachment_count
                                else 3 if granting_attachment_payment is not None else 1),
                granting_attachment_payment=granting_attachment_payment,
            )
        ),
        capability_dependencies=((ATTACHMENT_COUNT_COUNTER_CAPABILITY,) if attachment_count
                                 else (GRANTING_ATTACHMENT_REFLEXIVE_CAPABILITY,)
                                 if granting_attachment_payment is not None else ()),
    )


def _bind_granted_characteristic_amount(inner, capability_registry, capability_profile):
    source_characteristics = _source_characteristic_amount_base(inner.effects)
    if source_characteristics is not None and inner.target_schema is None:
        from ..rules.capabilities import capability_dependencies_for_node
        template_id, effects, target_schema, mechanics = source_characteristics.compiled()
        mechanics = tuple(dict.fromkeys((*inner.mechanics, *mechanics)))
        dependencies = tuple(sorted(set(inner.capability_dependencies) | set(capability_dependencies_for_node(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            cost_schema=inner.cost,
        ))))
        if not dependencies or capability_registry is None:
            return None
        closure = capability_registry.closure(dependencies, profile=capability_profile)
        if not closure.trusted:
            return None
        inner = replace(
            inner, template_id=template_id, effects=effects, target_schema=target_schema,
            mechanics=mechanics, capability_dependencies=dependencies,
            capability_closure=closure.reachable, capability_profile=closure.profile,
            capability_fingerprint=closure.fingerprint,
        )
    return inner


def _compile_granted_ability_pair(
    *,
    record: CardRecord,
    face_id: str,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    quoted: str,
    compile_shell: Callable[
        [Mapping[str, Any], tuple[str, ...]],
        tuple[str, Mapping[str, Any] | tuple[Mapping[str, Any], ...], tuple[str, ...]] | None,
    ],
    runtime_coverage: str,
    dependency_reason: str,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    compile_inner: Callable[..., OracleNode | None],
    effect_template: Any,
    trigger_effect_template: Any,
    material_line_for: Callable[[str], str],
    compiled_quote: str | None = None,
    granting_attachment_payment: GrantingAttachmentPayment | None = None,
    source_counter_removal_cost: SourceCounterRemovalCost | None = None,
    attachment_count: bool = False,
    allow_loyalty: bool = False,
    precompiled_inner: OracleNode | None = None,
) -> tuple[OracleNode, OracleNode] | None:
    """Compile one accepted grant shell and one independent inner ability."""

    inner_residuals: list[OracleResidual] = []
    inner_text = compiled_quote or quoted
    inner = precompiled_inner or compile_static_cost_or_ordinary_inner(compile_inner,
        node_id=f"{node_id}:granted",
        line=inner_text,
        material_line=material_line_for(inner_text),
        span=span,
        card_name="Granted creature",
        type_line="Creature — Fixture",
        keywords=(),
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=inner_residuals,
        effect_template=effect_template,
        trigger_effect_template=trigger_effect_template,
    )
    if inner is None or not inner.exact or inner_residuals:
        # A recognized fixed query still depends on its quoted ability. Keep
        # its dependency failures when the outer grant cannot be constructed.
        if runtime_coverage == "fixed_query_typed_ability_grant":
            for issue in inner_residuals:
                if issue.kind == "dependency_contract" and issue.blockers:
                    append_residual(residuals, kind=issue.kind, text=line, span=span,
                                    reason=issue.reason, blockers=issue.blockers)
        return None
    if attachment_count:
        if (inner.event != 'creature.attacks' or inner.target_schema is not None
                or len(inner.effects) != 1 or inner.effects[0].get('op') != CREATE_THEN_COUNTER):
            return None
        effect = {**inner.effects[0], 'schema_version': ATTACHMENT_COUNT_COUNTER_VERSION, 'amount': 0}
        validate_created_token_counter(effect)
        inner = replace(inner, effects=(effect,))
    inner = _bind_granted_characteristic_amount(inner, capability_registry, capability_profile)
    if inner is None:
        return None
    printed_cost_text = None
    if granting_attachment_payment is not None:
        if inner.kind == 'triggered_ability':
            from ..rules.reflexive_payment_shapes import reflexive_payment_parts
            if len(inner.effects) != 1:
                return None
            effect, = inner.effects
            try:
                payment, _ = reflexive_payment_parts(effect)
            except (TypeError, ValueError, KeyError):
                return None
            if payment.kind != 'source_sacrifice' or payment.source_ref != '$source.zone_object':
                return None
            payment = replace(payment, source_ref=GRANTING_ATTACHMENT_SACRIFICE_REF)
            inner = replace(inner, effects=({**effect, 'payment': payment.to_dict()},))
        else:
            printed_cost_text = quoted.partition(':')[0].strip()
    plan = attached_granted_ability_plan(
        node=inner,
        quoted_text=inner_text,
        display_text=quoted if inner.kind == 'triggered_ability' else None,
        oracle_id=record.oracle_id,
        face_id=face_id,
        source_line=span.line,
        node_id=node_id if ':quoted-ability:' in node_id else None,
        card_name="Granted creature",
        keywords=(),
        allow_static_cost=True,
        granting_attachment_payment=granting_attachment_payment,
        printed_cost_text=printed_cost_text,
        source_counter_removal_cost=source_counter_removal_cost,
        allow_loyalty=allow_loyalty,
    )
    if plan is None:
        return None
    if printed_cost_text is not None:
        if inner.cost is None or plan.node_kind != GRANTED_ACTIVATED_ABILITY_KIND:
            return None
        inner = replace(inner, cost={**inner.cost, 'text': printed_cost_text,
                                     GRANTING_ATTACHMENT_PAYMENT_FIELD: granting_attachment_payment.to_dict()})
    from .granted_static_costs import bind_granted_plan_dependencies
    inner = bind_granted_plan_dependencies(inner, plan, capability_registry, capability_profile)
    if inner is None:
        return None
    from .granted_trigger_providers import quoted_trigger_provider_contract
    fragment, coverage = quoted_trigger_provider_contract(plan.fragment, inner, runtime_coverage)
    compiled = compile_shell(fragment, tuple(inner.capability_dependencies))
    if compiled is None:
        return None
    from ..continuous_conditions import GRAVEYARD_QUERY_GRANT_HANDLER_ID,GRAVEYARD_CONDITIONAL_GRANT_HANDLER_ID
    first_handler = compiled[1][0] if isinstance(compiled[1], tuple) else compiled[1]
    outer = runtime_handler_node(
        node_id=node_id,
        line=line,
        span=span,
        compiled=compiled,
        kind="static_ability",
        event="characteristics.evaluate",
        active_zone='graveyard' if first_handler.get('handler_id') in {
            GRAVEYARD_QUERY_GRANT_HANDLER_ID,GRAVEYARD_CONDITIONAL_GRANT_HANDLER_ID} else 'battlefield',
        runtime_coverage=(runtime_coverage,),
        dependency_reason=dependency_reason,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
    )
    granted = replace(
        inner,
        node_id=f"{node_id}:granted",
        kind=plan.node_kind,
        text=quoted,
        active_zone="battlefield",
        runtime_coverage=coverage,
        residual_ids=(),
    )
    return outer, granted


def _granting_equipment_payment_quote(quoted: str, source_name: str) -> tuple[str, GrantingAttachmentPayment] | None:
    cost, colon, body = quoted.partition(':')
    if not colon or not body.strip():
        return None
    match = re.fullmatch(r'(?P<fixed>(?:(?:\{(?:[WUBRGC]|[0-9]+)\})+, )?\{T\}), '
                         r'(?P<kind>Unattach|Sacrifice) (?P<equipment>.+)', cost.strip(), re.I)
    if match is None or match['equipment'].casefold() not in {source_name.casefold(), 'this equipment'}:
        return None
    kind = GrantingAttachmentPaymentKind(match['kind'].casefold())
    return f"{match['fixed']}: {body.strip()}", GrantingAttachmentPayment(kind)


def _granting_equipment_attack_payment_quote(
    quoted: str, source_name: str,
) -> tuple[str, GrantingAttachmentPayment] | None:
    match = re.fullmatch(
        r"Whenever this creature attacks, you may sacrifice (?P<payer>[^.]+)\. "
        r"When you do, this creature deals (?P<amount>[1-9][0-9]*) damage to any target\.?",
        quoted, re.I,
    )
    if match is None or normalize_card_name(match['payer']) not in {
        normalize_card_name(source_name), 'this equipment',
    }:
        return None
    # Compile the ordinary attack, cost and consequence before rebinding the cost object.
    normalized = (
        'Whenever this creature attacks, you may sacrifice this creature. '
        f"When you do, this creature deals {match['amount']} damage to any target."
    )
    return normalized, GrantingAttachmentPayment(GrantingAttachmentPaymentKind.SACRIFICE)


def _granting_aura_attachment_count_quote(quoted: str, source_name: str) -> str | None:
    match = re.fullmatch(
        r"(Whenever this creature attacks, create a 1/1 green Squirrel creature token\. )"
        r"Put a \+1/\+1 counter on that token for each Aura and Equipment attached to "
        r"this creature other than (?P<provider>[^.]+)\.?",
        ' '.join(quoted.split()), re.I,
    )
    if match is None or normalize_card_name(match['provider']) != normalize_card_name(source_name):
        return None
    return match[1] + 'Put a +1/+1 counter on it.'


def compile_attached_granted_ability_nodes(
    *,
    record: CardRecord,
    face_id: str,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    source_name: str,
    source_attachment_relation: AttachmentReferenceKind | None,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    compile_inner: Callable[..., OracleNode | None],
    effect_template: Any,
    trigger_effect_template: Any,
    material_line_for: Callable[[str], str],
) -> tuple[OracleNode, OracleNode] | None:
    """Compile one accepted attached shell and one independent inner ability."""

    from .soulbond_templates import paired_quoted_text, paired_quoted_handler
    paired = paired_quoted_text(material_line, source_name=source_name)
    if paired is None and source_attachment_relation not in {
        AttachmentReferenceKind.ENCHANTED,
        AttachmentReferenceKind.EQUIPPED,
    }:
        return None
    quoted = paired or attached_quoted_ability_text(
        material_line,
        source_name=source_name,
    )
    if quoted is None:
        return None
    extra_dependencies = ()
    if (source_attachment_relation is AttachmentReferenceKind.EQUIPPED
            and material_line.startswith('Equipped creature gets +2/+2 and has "')
            and quoted == (
                "Whenever this creature attacks, look at the top five cards of your library. "
                "You may put a Klingon or Warrior creature card from among them onto the battlefield. "
                "Put the rest on the bottom of your library in a random order."
            )):
        from ..rules.p2_sa_10 import SWORD_OF_KAHLESS_CAPABILITY

        extra_dependencies = (SWORD_OF_KAHLESS_CAPABILITY,)
    payment_quote = None
    if paired is None and source_attachment_relation is AttachmentReferenceKind.EQUIPPED:
        payment_quote = (_granting_equipment_payment_quote(quoted, source_name)
                         or _granting_equipment_attack_payment_quote(quoted, source_name))
    compiled_quote, payment = payment_quote if payment_quote is not None else (quoted, None)
    attachment_count_quote = None
    if paired is None and source_attachment_relation is AttachmentReferenceKind.ENCHANTED:
        attachment_count_quote = _granting_aura_attachment_count_quote(quoted, source_name)
        if attachment_count_quote is not None:
            compiled_quote = attachment_count_quote
    if _EXTERNAL_ATTACHMENT_REFERENCE.search(compiled_quote) and not granted_characteristic_reference_is_closed(compiled_quote):
        return None
    normalized_name = source_name.casefold().strip()
    if normalized_name and normalized_name in compiled_quote.casefold():
        return None
    inner = None
    if (source_attachment_relation is AttachmentReferenceKind.EQUIPPED
            and material_line == f'Equipped creature has "{quoted}"'
            and quoted == (
                "Whenever this creature attacks, draw X cards, then you may put up to X land cards "
                "from your hand onto the battlefield tapped, where X is the number of other creatures "
                "you control with a Communicator attached to them."
            )):
        from ..rules.communicator_attack import MECHANICS, TEMPLATE, attack_dependencies, attack_effects
        from .dependency_gate import explicit_capabilities_gate

        gate = explicit_capabilities_gate(attack_dependencies(), capability_registry=capability_registry,
                                          capability_profile=capability_profile)
        if gate.blocked_residuals(residuals, text=line, span=span,
                                  reason="The equipped attack requires its entire draw and land-entry sequence"):
            return None
        inner = OracleNode(
            node_id=f"{node_id}:granted", kind="triggered_ability", text=quoted, span=span,
            active_zone="battlefield", event="creature.attacks", lowerable=True, exact=True,
            template_id=TEMPLATE, effects=attack_effects(), mechanics=MECHANICS,
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            **gate.node_capabilities(),
        )
    return _compile_granted_ability_pair(
        precompiled_inner=inner,
        record=record,
        face_id=face_id,
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        quoted=quoted,
        compiled_quote=compiled_quote,
        granting_attachment_payment=payment,
        attachment_count=attachment_count_quote is not None,
        compile_shell=lambda fragment, fragment_capabilities: (
            (paired_quoted_handler if paired is not None else attached_quoted_ability_handler)(
                material_line,
                fragment=fragment,
                fragment_capabilities=(*fragment_capabilities, *extra_dependencies),
                source_name=source_name,
            )
        ),
        runtime_coverage="attached_typed_ability_grant",
        dependency_reason=(
            "attached typed ability grant lacks trusted outer or inner "
            "capability closure"
        ),
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        compile_inner=compile_inner,
        effect_template=effect_template,
        trigger_effect_template=trigger_effect_template,
        material_line_for=material_line_for,
    )


def compile_fixed_query_granted_ability_nodes(
    *,
    record: CardRecord,
    face_id: str,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    source_name: str,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    compile_inner: Callable[..., OracleNode | None],
    effect_template: Any,
    trigger_effect_template: Any,
    material_line_for: Callable[[str], str],
) -> tuple[OracleNode, OracleNode] | None:
    """Compile a typed ability granted to one closed live query."""

    from .graveyard_unearth_grants import compile_graveyard_unearth_nodes
    graveyard = compile_graveyard_unearth_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line,
        span=span, capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
    if graveyard is not None:
        return graveyard
    from .graveyard_encore_grants import compile_graveyard_encore_nodes
    graveyard_encore = compile_graveyard_encore_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line,
        span=span, capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
    if graveyard_encore is not None:
        return graveyard_encore
    from .hand_ninjutsu_grants import compile_hand_ninjutsu_nodes
    hand = compile_hand_ninjutsu_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line,
        span=span, capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
    if hand is not None:
        return hand
    from .hand_warp_grants import compile_hand_warp_nodes
    hand_warp = compile_hand_warp_nodes(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
    if hand_warp is not None:
        return hand_warp
    from .granted_keyword_activation_nodes import compile_granted_keyword_activation_nodes
    activation_grant = compile_granted_keyword_activation_nodes(record=record, face_id=face_id,
        node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, effect_template=effect_template,
        trigger_effect_template=trigger_effect_template, material_line_for=material_line_for)
    if activation_grant is not None:
        return activation_grant
    from .granted_keyword_event_nodes import compile_granted_keyword_event_nodes
    keyword_grant = compile_granted_keyword_event_nodes(record=record, face_id=face_id,
        node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, effect_template=effect_template,
        trigger_effect_template=trigger_effect_template, material_line_for=material_line_for)
    if keyword_grant is not None:
        return keyword_grant
    quoted = fixed_query_quoted_ability_text(material_line)
    if quoted is None or (_EXTERNAL_ATTACHMENT_REFERENCE.search(quoted) and not granted_characteristic_reference_is_closed(quoted)):
        return None
    normalized_name = source_name.casefold().strip()
    if normalized_name and normalized_name in quoted.casefold():
        return None
    spore_grant = (
        'creatures you control have "remove two spore counters from this creature: '
        'create a 1/1 green saproling creature token."'
    )
    material = ' '.join(material_line.casefold().split()).removesuffix('.')
    source_counter_removal_cost = (
        SourceCounterRemovalCost.from_dict(GRANTED_SPORE_COUNTER_COST) if material == spore_grant else None
    )
    return _compile_granted_ability_pair(
        record=record,
        face_id=face_id,
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        quoted=quoted,
        compile_shell=lambda fragment, fragment_capabilities: (
            fixed_query_quoted_ability_handler(
                material_line,
                fragment=fragment,
                fragment_capabilities=fragment_capabilities,
            )
        ),
        runtime_coverage="fixed_query_typed_ability_grant",
        dependency_reason=(
            "fixed query typed ability grant lacks trusted outer or inner "
            "capability closure"
        ),
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        compile_inner=compile_inner,
        effect_template=effect_template,
        trigger_effect_template=trigger_effect_template,
        material_line_for=material_line_for,
        source_counter_removal_cost=source_counter_removal_cost,
    )


def _ordinary_granted_inner(compile_inner, trigger_node):
    """Use the same ordinary-source fallback as a standalone ability."""
    def compile_complete(**arguments):
        result = compile_inner(**arguments)
        if result is not None or arguments['residuals']:
            return result
        trigger_arguments = {key:value for key,value in arguments.items()
            if key not in {'type_line','keywords','trigger_effect_template'}}
        trigger_arguments['effect_template'] = arguments.get('trigger_effect_template') or arguments['effect_template']
        return trigger_node(**trigger_arguments)
    return compile_complete


def _source_bound_cost_nodes(*, record, node_id, line, material_line, span,
        source_name, effect_template, trusted_mechanics, capability_registry,
        capability_profile, residuals):
    """Route complete source cost and cost-result families before ordinary nodes."""
    from .reconfigure_nodes import reconfigure_nodes
    reconfigure = reconfigure_nodes(record=record, node_id=node_id, line=line,
        material_line=material_line, span=span, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
    if reconfigure is not None:
        return reconfigure
    from .multikicker_results import multikicker_result_node
    counted = multikicker_result_node(record=record, node_id=node_id, line=line,
        material_line=material_line, span=span, effect_template=effect_template,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
    if counted is not None:
        return (counted,)
    from .mana_color_result_nodes import mana_color_result_node
    spent = mana_color_result_node(record=record, node_id=node_id, line=line,
        material_line=material_line, span=span, effect_template=effect_template,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
    if spent is not None:
        return (spent,)
    from .conditional_flash_nodes import conditional_self_flash_nodes
    flash = conditional_self_flash_nodes(node_id=node_id, line=line, material_line=material_line,
        span=span, source_name=source_name, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        commander_target_scope=("aura" in record.type_line.casefold().split()
            and any(text.strip().casefold() == "enchant creature" for text in record.oracle_text.splitlines())))
    if flash is not None:
        return flash
    from .self_cast_restriction_nodes import self_cast_restriction_nodes
    return self_cast_restriction_nodes(node_id=node_id, line=line, material_line=material_line,
        span=span, source_name=source_name, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)


def _cast_linked_permanent_nodes(
    *, record, face_id, node_id, line, material_line, span, printed_card_types,
    trusted_mechanics, capability_registry, capability_profile, residuals,
):
    """Lower a permanent's cast-linked printed abilities before generic grants."""
    from .demonstrate_nodes import battlefield_demonstrate_grant_nodes
    from .ripple_nodes import battlefield_ripple_grant_nodes

    demonstrate = battlefield_demonstrate_grant_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, span=span,
        printed_card_types=printed_card_types, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if demonstrate is not None:
        return demonstrate

    ripple = battlefield_ripple_grant_nodes(record=record, face_id=face_id, node_id=node_id, line=line,
        span=span, printed_card_types=printed_card_types, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
    if ripple is not None:
        return ripple

    from .kicked_artifact_entry import kicked_artifact_entry_node

    kicked_artifact = kicked_artifact_entry_node(record=record, face_id=face_id, node_id=node_id, line=line,
        material_line=material_line, span=span, printed_card_types=printed_card_types, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if kicked_artifact is not None:
        return (kicked_artifact,)

    return None


def _composed_source_trigger_nodes(*, printed_card_types, **scope):
    from .activation_and_death_nodes import activation_or_death_node
    from .experience_results import experience_attack_node
    from .hideaway_nodes import concealed_linked_cast_node, hideaway_upkeep_mill_play_node

    if trigger := concealed_linked_cast_node(**scope):
        return (trigger,)
    if trigger := hideaway_upkeep_mill_play_node(**scope):
        return (trigger,)
    if trigger := activation_or_death_node(**scope):
        return (trigger,)

    experience = experience_attack_node(**scope)
    if experience is not None:
        return (experience,)
    from .persistent_self_copy_trigger import copy_trigger_node

    copy_trigger = copy_trigger_node(printed_card_types=printed_card_types, **scope)
    return (copy_trigger,) if copy_trigger is not None else None


def _closed_attachment_restraint_nodes(*, source_attachment_relation, node_id, line, material_line, span,
                                       source_name, capability_registry, capability_profile, residuals):
    """Recognize the attached counter and untap restraints before ordinary keywords."""
    from .attached_untap_restraints import attached_counter_prohibition_nodes, attached_untap_restraint_node
    attached_rules = attached_counter_prohibition_nodes(
        source_attachment_relation=source_attachment_relation, node_id=node_id, line=line,
        material_line=material_line, span=span, source_name=source_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if attached_rules is not None:
        return attached_rules
    restraint=attached_untap_restraint_node(node_id=node_id,line=line,material_line=material_line,span=span,
        source_name=source_name,capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if restraint is not None:return (restraint,)
    return None


def _source_and_enchanted_creature_count_nodes(*, node_id, line, material_line, span, source_name,
                                               printed_card_types, capability_registry, capability_profile, residuals):
    from ..native_rules import native
    from .qualified_attached_settings import attached_characteristics_handler
    from .query_characteristic_templates import query_self_characteristics_handler
    from .static_runtime_nodes import runtime_handler_node

    if "creature" not in printed_card_types:
        return None
    material = " ".join(material_line.split())
    if native.AbilityFragmentModels.is_controlled_creature_and_aura_dual_recipient_modifier(material):
        quantities = ("creature you control", "Aura you control")
        identity = "creature-and-aura-counts"
    elif native.AbilityFragmentModels.is_graveyard_creature_dual_recipient_modifier(material):
        quantities = ("creature card in all graveyards",)
        identity = "graveyard-creature-count"
    else:
        return None
    source = tuple(query_self_characteristics_handler(
        f"This creature gets +1/+1 for each {quantity}.", source_name=source_name,
    ) for quantity in quantities)
    attached = tuple(attached_characteristics_handler(
        f"Enchanted creature gets +1/+1 for each {quantity}.", source_name=source_name,
    ) for quantity in quantities)
    if any(component is None for component in (*source, *attached)):
        return None
    nodes = []
    for suffix, event, components in (("self", "continuous", source), ("attached", "characteristics.evaluate", attached)):
        nodes.append(runtime_handler_node(
            node_id=f"{node_id}:{suffix}-{identity}", line=line, span=span,
            compiled=(f"continuous-{suffix}-{identity}-v1",
                      tuple(component[1] for component in components),
                      tuple(sorted({dependency for component in components for dependency in component[2]}))),
            kind="static_ability", event=event, dependency_reason="Each recipient requires the original live characteristic quantity",
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        ))
    return tuple(nodes)


def _mana_value_cost_and_protection_nodes(*, node_id, line, material_line, span, source_name,
                                          printed_card_types, capability_registry, capability_profile, residuals):
    from ..native_rules import native
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .cast_cost_modifier_templates import static_fixed_spell_cost_reduction_handler
    from .static_cast_rule_templates import minimum_mana_value_uncounterable_handler
    from .static_runtime_nodes import runtime_handler_node

    if "creature" not in printed_card_types or not native.native_cast_value_five_reduction_and_protection(
        " ".join(material_line.split())
    ):
        return None
    reduction = static_fixed_spell_cost_reduction_handler(
        "Spells you cast with mana value 5 or greater cost {1} less to cast.", source_name=source_name,
    )
    if reduction is None:
        return None
    protection = minimum_mana_value_uncounterable_handler()
    return tuple(runtime_handler_node(
        node_id=f"{node_id}:{name}", line=line, span=span, compiled=compiled, kind="static_ability",
        event=compiled[1]["event"], runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason="The two high-mana-value clauses require their original cast and counter authorities",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ) for name, compiled in (("mana-value-cost", reduction), ("mana-value-cast-protection", protection)))


def _enlightened_angel_protection_nodes(*, record, face_id, node_id, line, material_line, span, source_name,
                                        capability_registry, capability_profile, residuals):
    from ..native_rules import native
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..static_component_scope import GRANTED_STATIC_CHARACTERISTIC_CAPABILITY
    from ..rules.match_outcome_restrictions import MATCH_OUTCOME_RESTRICTION_TEMPLATE, compile_match_outcome_component
    from .granted_characteristic_nodes import characteristic_granted_plan
    from .static_runtime_nodes import runtime_handler_node
    from .temporary_quoted_ability_nodes import _temporary_grant_outer_node
    from .activated_costs import activated_ability_cost, activated_ability_cost_capabilities, parse_compiled_activation_line
    from ..rules.granted_match_protection import (
        OUTCOME_RULE_TEXT, TEMPLATE, GrantedMatchProtection, angel_target, enlightened_counter_effect, protection_price_matches,
    )

    if not native.AbilityFragmentModels.is_exiled_artifact_angel_match_protection(" ".join(material_line.split())):
        return None
    abilities, timing = parse_compiled_activation_line(line, card_name=source_name, keywords=record.keywords)
    if len(abilities) != 1 or timing is not None or not protection_price_matches(abilities[0]):
        return None
    child_id = f"{node_id}:granted"
    outcome = compile_match_outcome_component(OUTCOME_RULE_TEXT)
    child = runtime_handler_node(
        node_id=child_id, line=OUTCOME_RULE_TEXT, span=span, kind="static_ability", event="characteristics.evaluate",
        compiled=(MATCH_OUTCOME_RESTRICTION_TEMPLATE, outcome.descriptor(),
                  (*outcome.dependencies, GRANTED_STATIC_CHARACTERISTIC_CAPABILITY)),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        dependency_reason="The permanent grant requires its current static outcome owner",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if child is None or not child.exact:
        return None
    plan = characteristic_granted_plan(node=child, oracle_id=record.oracle_id, face_id=face_id,
                                       source_line=span.line, node_id=child_id)
    if plan is None:
        return None
    ability = abilities[0]
    spec = GrantedMatchProtection(plan.semantic_key)
    outer = _temporary_grant_outer_node(
        node_id=node_id, line=line, span=span, paid=True, template=TEMPLATE,
        cost=activated_ability_cost(ability), effects=(enlightened_counter_effect(), spec.effect()),
        schema=angel_target(), mechanics=("cr-122-counters", "cr-115-targets", "cr-611-continuous-effects"),
        dependencies=(*spec.capability_dependencies, *activated_ability_cost_capabilities(ability)),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    return outer, replace(child, kind=plan.node_kind)


def compile_early_material_nodes(
    *,
    record: CardRecord,
    face_id: str,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    source_name: str,
    effect_template: Any,
    keywords: Sequence[str],
    printed_card_types: tuple[str, ...],
    printed_subtypes: tuple[str, ...],
    saga_chapters: tuple[int, ...],
    printed_power: str | None,
    source_attachment_relation: AttachmentReferenceKind | None,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    keyword_node_compiler: Callable[..., Sequence[OracleNode]],
    compile_inner: Callable[..., OracleNode | None],
    trigger_node: Callable[..., OracleNode | None],
    grant_effect_templates: Callable[..., tuple[Any, Any]],
    material_line_for: Callable[[str], str],
) -> tuple[OracleNode, ...] | None:
    from .deck_copy_limits import DECK_COPY_LIMIT_PREFIX, printed_deck_copy_limit_node
    from .shared_cast_attack_results import split_zone_trigger_nodes

    outcome_nodes = _enlightened_angel_protection_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line, span=span,
        source_name=source_name, capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
    )
    if outcome_nodes is not None:
        return outcome_nodes

    price_protection = _mana_value_cost_and_protection_nodes(
        node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
        printed_card_types=printed_card_types, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if price_protection is not None:
        return price_protection

    count_nodes = _source_and_enchanted_creature_count_nodes(
        node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
        printed_card_types=printed_card_types, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if count_nodes is not None:
        return count_nodes

    cast_linked = _cast_linked_permanent_nodes(record=record, face_id=face_id, node_id=node_id, line=line,
        material_line=material_line, span=span, printed_card_types=printed_card_types, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if cast_linked is not None:
        return cast_linked

    from .eminence_event_sources import trigger_node as dual_zone_event

    views = dual_zone_event(
        node_id=node_id, line=line, span=span, source_name=source_name, printed_card_types=printed_card_types,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if views is not None:
        return views

    split_zone = split_zone_trigger_nodes(
        node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
        printed_card_types=printed_card_types, effect_template=effect_template, trigger_node=trigger_node,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    if split_zone is not None:
        return split_zone
    from .cycling_nodes import cycling_x_token_node

    cycling_x = cycling_x_token_node(
        record=record, node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if cycling_x is not None:
        return (cycling_x,)
    composed_triggers = _composed_source_trigger_nodes(node_id=node_id, line=line, material_line=material_line,
        printed_card_types=printed_card_types, source_name=source_name, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if composed_triggers is not None:
        return composed_triggers
    from .designated_construction import PREFIX, designated_construction_node
    if line.startswith(PREFIX):
        construction = designated_construction_node(
            record=record, node_id=node_id, line=line, span=span, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals)
        if construction is not None:
            return (construction,)
    if material_line.casefold().startswith(DECK_COPY_LIMIT_PREFIX):
        deck_limit = printed_deck_copy_limit_node(record=record, node_id=node_id, line=line,
            material_line=material_line, span=span, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals)
        if deck_limit is not None:
            return (deck_limit,)
    from .emblem_nodes import compiled_emblem_nodes
    emblem = compiled_emblem_nodes(record=record, face_id=face_id, node_id=node_id, line=line,
        material_line=material_line, span=span, source_name=source_name, effect_template=effect_template,
        keywords=keywords, printed_card_types=printed_card_types, source_attachment_relation=source_attachment_relation,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, compile_inner=compile_inner,
        trigger_node=trigger_node, grant_effect_templates=grant_effect_templates)
    if emblem is not None:
        return emblem
    from .enchanted_player_statics import enchanted_player_static_node
    player_scoped=enchanted_player_static_node(node_id=node_id,line=line,material_line=material_line,span=span,
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if player_scoped is not None:return (player_scoped,)
    source_cost = _source_bound_cost_nodes(record=record, node_id=node_id, line=line,
        material_line=material_line, span=span, source_name=source_name, effect_template=effect_template,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals)
    if source_cost is not None:
        return source_cost
    from .role_token_nodes import role_token_nodes
    role = role_token_nodes(record=record, face_id=face_id, node_id=node_id, line=line,
        material_line=material_line, span=span, source_name=source_name, effect_template=effect_template,
        keywords=keywords, printed_card_types=printed_card_types, source_attachment_relation=source_attachment_relation,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, compile_inner=compile_inner, trigger_node=trigger_node,
        grant_effect_templates=grant_effect_templates)
    if role is not None:
        return role
    from .exile_spell_copy_grant_nodes import typed_token_or_exile_copy_nodes

    from .exert_nodes import exert_attack_nodes
    exerted=exert_attack_nodes(record=record,face_id=face_id,node_id=node_id,line=line,
        material_line=material_line,span=span,source_name=source_name,
        effect_template=grant_effect_templates(True,printed_card_types,source_attachment_relation)[1],
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if exerted is not None:
        return exerted

    from .max_speed_nodes import max_speed_nodes
    max_result=max_speed_nodes(record=record,face_id=face_id,node_id=node_id,line=line,material_line=material_line,span=span,source_name=source_name,keywords=keywords,printed_card_types=printed_card_types,
        trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals,compile_inner=compile_inner,
        effect_template=effect_template,trigger_effect_template=grant_effect_templates(True,printed_card_types,source_attachment_relation)[1],material_line_for=material_line_for)
    if max_result is not None:return max_result
    return _compile_early_token_and_keyword_nodes(
        typed_token_or_exile_copy_nodes=typed_token_or_exile_copy_nodes, record=record,
        face_id=face_id, node_id=node_id, line=line, material_line=material_line, span=span,
        source_name=source_name, effect_template=effect_template, keywords=keywords,
        printed_card_types=printed_card_types, printed_subtypes=printed_subtypes, saga_chapters=saga_chapters,
        printed_power=printed_power, source_attachment_relation=source_attachment_relation,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, compile_inner=compile_inner, trigger_node=trigger_node,
        grant_effect_templates=grant_effect_templates, residuals=residuals,
        keyword_node_compiler=keyword_node_compiler, material_line_for=material_line_for,
    )


def _compile_early_token_and_keyword_nodes(*, typed_token_or_exile_copy_nodes, record, face_id, node_id, line, material_line, span,
        source_name, effect_template, keywords, printed_card_types, printed_subtypes, saga_chapters,
        printed_power, source_attachment_relation, trusted_mechanics, capability_registry,
        capability_profile, compile_inner, trigger_node, grant_effect_templates, residuals,
        keyword_node_compiler, material_line_for):
    from .typed_token_ability_nodes import ordinal_empower_nodes

    ordinal = ordinal_empower_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, span=span, residuals=residuals,
        compile_inner=compile_inner, trigger_node=trigger_node, grant_effect_templates=grant_effect_templates,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if ordinal is not None:
        return ordinal
    typed_token_nodes = typed_token_or_exile_copy_nodes(
        record=record,
        face_id=face_id,
        node_id=node_id,
        line=line,
        material_line=material_line,
        span=span,
        source_name=source_name,
        effect_template=effect_template,
        keywords=keywords,
        printed_card_types=printed_card_types,
        source_attachment_relation=source_attachment_relation,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        compile_inner=compile_inner,
        trigger_node=trigger_node,
        grant_effect_templates=grant_effect_templates,
    )
    if typed_token_nodes is not None:
        return typed_token_nodes
    if (restraints := _closed_attachment_restraint_nodes(
        source_attachment_relation=source_attachment_relation, node_id=node_id, line=line,
        material_line=material_line, span=span, source_name=source_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )) is not None:
        return restraints
    keyword_nodes = keyword_node_compiler(
        record=record, face_id=face_id,
        node_id=node_id, line=line, material_line=material_line,
        card_name=source_name, effect_template=effect_template,
        span=span, keywords=keywords,
        printed_card_types=printed_card_types, printed_subtypes=printed_subtypes,
        saga_chapters=saga_chapters, printed_power=printed_power,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if keyword_nodes:
        return tuple(keyword_nodes)
    granted_effect, granted_trigger_effect = grant_effect_templates(
        True, ("creature",), None
    )
    compile_inner = _ordinary_granted_inner(compile_inner, trigger_node)
    return _compile_quoted_grant_forms(record=record,face_id=face_id,node_id=node_id,line=line,
        material_line=material_line,span=span,source_name=source_name,printed_card_types=printed_card_types,
        source_attachment_relation=source_attachment_relation,trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals,
        compile_inner=compile_inner,trigger_node=trigger_node,keyword_node_compiler=keyword_node_compiler,
        effect_template=granted_effect,trigger_effect_template=granted_trigger_effect,material_line_for=material_line_for)


def _compile_quoted_grant_forms(*,record,face_id,node_id,line,material_line,span,source_name,
        printed_card_types,source_attachment_relation,trusted_mechanics,capability_registry,
        capability_profile,residuals,compile_inner,trigger_node,keyword_node_compiler,
        effect_template,trigger_effect_template,material_line_for):
    """Route complete quoted children after ordinary keywords and source costs."""
    if source_attachment_relation is AttachmentReferenceKind.EQUIPPED and "planeswalker" in printed_card_types:
        from .equipped_planeswalker_nodes import equipped_planeswalker_nodes
        planeswalker = equipped_planeswalker_nodes(
            record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line, span=span,
            source_name=source_name, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
        )
        if planeswalker is not None:
            return planeswalker
    from .source_subtype_progression import source_subtype_progression_nodes
    progression = source_subtype_progression_nodes(record=record, face_id=face_id, node_id=node_id, line=line,
        material_line=material_line, span=span, source_name=source_name, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        compile_inner=compile_inner, trigger_node=trigger_node, effect_template=effect_template,
        trigger_effect_template=trigger_effect_template, material_line_for=material_line_for)
    if progression is not None:
        return progression
    from .entry_copy_ability_nodes import entry_copy_ability_nodes
    copied = entry_copy_ability_nodes(record=record,face_id=face_id,node_id=node_id,line=line,
        material_line=material_line,span=span,source_name=source_name,trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,capability_profile=capability_profile,compile_inner=compile_inner,
        effect_template=effect_template,trigger_effect_template=trigger_effect_template,material_line_for=material_line_for,keyword_node_compiler=keyword_node_compiler)
    if copied is not None:return copied
    from .grantor_damage_redirection import grantor_damage_redirection_nodes
    grantor = grantor_damage_redirection_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line, material_line=material_line, span=span,
        printed_card_types=printed_card_types, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if grantor is not None:
        return grantor
    from .blocked_damage_grant_nodes import composed_temporary_ability_nodes
    temporary = composed_temporary_ability_nodes(record=record, face_id=face_id,
        node_id=node_id, line=line, material_line=material_line, span=span,
        source_name=source_name, printed_card_types=printed_card_types,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, compile_inner=compile_inner,
        effect_template=effect_template, trigger_effect_template=trigger_effect_template,
        trigger_node=trigger_node, material_line_for=material_line_for)
    if temporary is not None:
        return temporary
    from .composite_grant_nodes import composite_granted_ability_nodes
    composite=composite_granted_ability_nodes(record=record,face_id=face_id,node_id=node_id,
        line=line,material_line=material_line,span=span,source_name=source_name,
        trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,
        capability_profile=capability_profile,residuals=residuals,compile_inner=compile_inner,
        effect_template=effect_template,trigger_effect_template=trigger_effect_template,material_line_for=material_line_for)
    if composite is not None:return composite
    quoted = conditional_quoted_ability_text(material_line, source_name=source_name)
    if quoted is not None and (not _EXTERNAL_ATTACHMENT_REFERENCE.search(quoted) or granted_characteristic_reference_is_closed(quoted)):
        conditional = _compile_granted_ability_pair(
            record=record, face_id=face_id, node_id=node_id, line=line,
            material_line=material_line, span=span, quoted=quoted,
            compile_shell=lambda fragment, fragment_capabilities: conditional_quoted_ability_handler(
                material_line, source_name=source_name, fragment=fragment,
                fragment_capabilities=fragment_capabilities),
            runtime_coverage="conditional_typed_ability_grant",
            dependency_reason="conditional typed grant requires outer and inner capability closure",
            trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
            compile_inner=compile_inner, effect_template=effect_template,
            trigger_effect_template=trigger_effect_template, material_line_for=material_line_for,
        )
        if conditional is not None:
            return conditional
    fixed_query_grant = compile_fixed_query_granted_ability_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line,
        material_line=material_line, span=span, source_name=source_name,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        compile_inner=compile_inner,
        effect_template=effect_template,
        trigger_effect_template=trigger_effect_template,
        material_line_for=material_line_for,
    )
    if fixed_query_grant is not None:
        return fixed_query_grant
    return compile_attached_granted_ability_nodes(
        record=record, face_id=face_id, node_id=node_id, line=line,
        material_line=material_line, span=span, source_name=source_name,
        source_attachment_relation=source_attachment_relation,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        compile_inner=compile_inner,
        effect_template=effect_template,
        trigger_effect_template=trigger_effect_template,
        material_line_for=material_line_for,
    )


__all__ = [
    "AttachedGrantedAbilityPlan",
    "GRANTED_ABILITY_KINDS",
    "GRANTED_ACTIVATED_ABILITY_KIND",
    "GRANTED_MANA_ABILITY_KIND",
    "GRANTED_TRIGGERED_ABILITY_KIND",
    "GRANTED_STATIC_ABILITY_KIND",
    "attached_granted_ability_plan",
    "attached_granted_program_ability_id",
    "compile_attached_granted_ability_nodes",
    "compile_fixed_query_granted_ability_nodes",
    "compile_early_material_nodes",
]
