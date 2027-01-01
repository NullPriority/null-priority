from __future__ import annotations

"""Compose an independently closed casting price, payment keywords and result."""

from dataclasses import replace
from .ir_model import OracleFaceIR,append_residual
from .spell_additional_cost_nodes import typed_additional_cost_spell_node
from .dependency_gate import dependency_gate
from ..flashback import FLASHBACK_MECHANIC_ID, compile_fixed_mana_flashback
from ..rules.tap_additional_cost import PAYMENT_COMPOSITION_MECHANIC


def _has_fixed_discard_with_mana_flashback(rows):
    if len(rows) != 3 or " ".join(rows[0][1].split()).casefold() != (
        "as an additional cost to cast this spell, discard a card."
    ):
        return False
    line, material, span = rows[-1]
    flashback = compile_fixed_mana_flashback(
        material_line=material, oracle_line=line, line_index=span.line - 1,
    )
    return flashback is not None and flashback.life_payment is None


def _sacrifice_flashback_face(
    *, record, face_id, face_name, oracle_text, material_rows, effect_template,
    trusted_mechanics, capability_registry, capability_profile, residuals,
):
    from ..native_rules import native
    from .flashback_nodes import ordinary_fixed_mana_flashback_keyword_node

    if len(material_rows) != 3 or not native.native_sacrifice_with_mana_flashback_price(material_rows[0][1]):
        return None

    line, material, span = material_rows[-1]
    spec = compile_fixed_mana_flashback(material_line=material, oracle_line=line, line_index=span.line - 1)
    if spec is None or spec.life_payment is not None:
        return None

    spell = typed_additional_cost_spell_node(
        node_id=f"{face_id}:n1", rows=material_rows[:2],
        card_name=face_name or record.name, effect_template=effect_template,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if spell is None:
        return None
    flashback = ordinary_fixed_mana_flashback_keyword_node(
        node_id=f"{face_id}:n2", line=line, material_line=material, span=span,
        mechanics=(FLASHBACK_MECHANIC_ID,), capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    return OracleFaceIR(
        face_id=face_id, face_name=face_name, oracle_text=oracle_text,
        nodes=(spell, flashback), residuals=tuple(residuals),
    )


def _aftermath_additional_cost_face(
    *, record, face_id, face_name, oracle_text, material_rows, effect_template,
    trusted_mechanics, capability_registry, capability_profile, residuals,
):
    """Compose the selected back face's existing cast authority and price."""
    from ..cast_lifecycles import FixedCastLifecycleKind, compile_fixed_cast_lifecycle
    from .cast_lifecycle_nodes import fixed_cast_lifecycle_keyword_node
    from .spell_additional_cost_templates import fixed_sacrifice_additional_cost_template

    if (
        record.layout != "split"
        or len(record.faces) != 2
        or face_id != record.faces[1].get("name")
        or len(material_rows) != 3
    ):
        return None

    line, material, span = material_rows[0]
    lifecycle = compile_fixed_cast_lifecycle(
        material_line=material, oracle_line=line, line_index=span.line - 1,
    )
    if lifecycle is None or lifecycle.kind is not FixedCastLifecycleKind.AFTERMATH:
        return None
    rows = material_rows[1:]
    price = fixed_sacrifice_additional_cost_template(rows[0][1])
    if price is None:
        return None

    pending = list(residuals)
    scope = dict(capability_registry=capability_registry, capability_profile=capability_profile)
    spell = typed_additional_cost_spell_node(
        node_id=f"{face_id}:n{rows[0][2].line}", rows=rows,
        card_name=face_name or record.name, effect_template=effect_template,
        trusted_mechanics=trusted_mechanics, residuals=pending, **scope,
    )
    if spell is None or not spell.exact or spell.cost != price.cost_schema:
        return None
    keyword = fixed_cast_lifecycle_keyword_node(
        record=record, face_id=face_id, node_id=f"{face_id}:n{span.line}", line=line,
        material_line=material, span=span, mechanics=("aftermath",), residuals=pending, **scope,
    )
    if keyword is None or not keyword.exact:
        return None
    return OracleFaceIR(
        face_id=face_id, face_name=face_name, oracle_text=oracle_text,
        nodes=(keyword, spell), residuals=tuple(pending),
    )


def _sacrifice_rider_face(
    *, record, face_id, face_name, oracle_text, material_rows, effect_template,
    trusted_mechanics, capability_registry, capability_profile, residuals,
):
    """Keep a mandatory sacrifice with its result and an independently owned sibling."""
    if len(material_rows) != 3:
        return None
    from .spell_additional_cost_templates import fixed_sacrifice_additional_cost_template

    buyback = material_rows[0][1].casefold().startswith("buyback {")
    rows = material_rows[1:] if buyback else material_rows[:2]
    price = fixed_sacrifice_additional_cost_template(rows[0][1])
    subject = "creature" if buyback else "land"
    if price is None or price.permanent_types != (subject,):
        return None
    line, material, span = material_rows[0] if buyback else material_rows[-1]

    # A declined composition must not leave residuals in the ordinary face compiler.
    pending = list(residuals)
    scope = dict(capability_registry=capability_registry, capability_profile=capability_profile)
    spell = typed_additional_cost_spell_node(
        node_id=f"{face_id}:n{2 if buyback else 1}", rows=rows, card_name=face_name or record.name,
        effect_template=effect_template, trusted_mechanics=trusted_mechanics, residuals=pending, **scope,
    )
    if spell is None or spell.cost != price.cost_schema or spell.target_schema is not None or len(spell.effects) != 1:
        return None
    result, = spell.effects
    if buyback:
        from ..scalar_effect_amount_model import PAID_SACRIFICE_STAT_MECHANIC
        from .cast_lifecycle_nodes import fixed_cast_lifecycle_keyword_node

        if (result.get("op") != "life" or result.get("player") != "$controller"
                or PAID_SACRIFICE_STAT_MECHANIC not in spell.mechanics):
            return None
        keyword = fixed_cast_lifecycle_keyword_node(
            record=record, face_id=face_id, node_id=f"{face_id}:n1", line=line, material_line=material,
            span=span, mechanics=("buyback",), residuals=pending, **scope,
        )
        if keyword is None:
            return None
        nodes = (keyword, spell)
    else:
        from .delayed_draw_templates import fixed_next_turn_upkeep_draw_effect_template
        from .gated_node import build_gated_spell_node
        from .library_search_templates import FIXED_LIBRARY_SEARCH_MECHANIC_ID

        draw = fixed_next_turn_upkeep_draw_effect_template(material)
        if (draw is None or FIXED_LIBRARY_SEARCH_MECHANIC_ID not in spell.mechanics
                or result.get("selector") != {"types": ["land"], "supertypes": ["basic"]}
                or result.get("count") != {"minimum": 1, "maximum": 1}):
            return None
        template, effects, targets, mechanics = draw.compiled()
        gate = dependency_gate(
            mechanics=mechanics, effects=effects, target_schema=targets, trusted_mechanics=trusted_mechanics, **scope,
        )
        delayed = build_gated_spell_node(
            node_id=f"{face_id}:n2", line=line, span=span, template_id=template,
            effects=effects, mechanics=mechanics, target_schema=targets, residuals=pending, gate=gate,
            reason="The delayed draw needs its next-turn upkeep and draw capabilities", **scope,
        )
        nodes = (spell, delayed)
    return OracleFaceIR(
        face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=nodes, residuals=tuple(pending),
    )


def compile_additional_cost_payment_face(*,record,face_id,face_name,oracle_text,material_rows,
        effect_template,trusted_mechanics,capability_registry,capability_profile,residuals):
    from .gift_card_spells import compile_gift_card_face

    gift = compile_gift_card_face(
        record=record, face_id=face_id, face_name=face_name, oracle_text=oracle_text,
        material_rows=material_rows, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
    )
    if gift is not None:
        return gift
    from .keyword_nodes import ordinary_convoke_keyword_node
    from .casting_payment_keyword_nodes import ordinary_improvise_keyword_node,ordinary_delve_keyword_node
    lowerers={'convoke':ordinary_convoke_keyword_node,'improvise':ordinary_improvise_keyword_node,'delve':ordinary_delve_keyword_node}
    fixed_discard_flashback = _has_fixed_discard_with_mana_flashback(material_rows)
    if fixed_discard_flashback:
        payments, remaining = material_rows[-1:], material_rows[:-1]
    else:
        payments = [row for row in material_rows if row[1].strip().rstrip('.').casefold() in lowerers]
        remaining = [row for row in material_rows if row not in payments]
    if not payments:
        return _sacrifice_flashback_face(
            record=record, face_id=face_id, face_name=face_name, oracle_text=oracle_text,
            material_rows=material_rows, effect_template=effect_template,
            trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
        )
    if not remaining or not remaining[0][1].casefold().startswith('as an additional cost to cast this spell,'):return None
    node=typed_additional_cost_spell_node(node_id=f'{face_id}:cost',rows=remaining,card_name=face_name or record.name,
        effect_template=effect_template,trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,
        capability_profile=capability_profile,residuals=residuals)
    if node is None:return None
    if fixed_discard_flashback:
        from .flashback_nodes import ordinary_fixed_mana_flashback_keyword_node

        line, material, span = payments[0]
        keyword = ordinary_fixed_mana_flashback_keyword_node(
            node_id=f"{face_id}:flashback", line=line, material_line=material, span=span,
            mechanics=(FLASHBACK_MECHANIC_ID,), capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
        )
        return OracleFaceIR(
            face_id=face_id, face_name=face_name, oracle_text=oracle_text,
            nodes=(node, keyword), residuals=tuple(residuals),
        )
    mechanics=(*node.mechanics,PAYMENT_COMPOSITION_MECHANIC)
    gate=dependency_gate(mechanics=mechanics,effects=node.effects,target_schema=node.target_schema,cost_schema=node.cost,
        trusted_mechanics=trusted_mechanics,capability_registry=capability_registry,capability_profile=capability_profile)
    added=[]
    from ..rules.casting_additional_cost_groups import announced_additional_cost_dependencies
    if announced_additional_cost_dependencies(node.cost):
        added.append(append_residual(residuals,kind='spell_payment_composition',text=oracle_text[node.span.start:node.span.end],span=node.span,
            reason='Declared-X additional prices with payment keywords need a shared dependent payment plan',blockers=('declared-X payment-keyword composition',)))
    if gate.blockers:
        added.append(append_residual(residuals,kind='dependency_contract',text=oracle_text[node.span.start:node.span.end],span=node.span,
            reason='Additional price and payment-keyword composition requires its producer and result capabilities',blockers=gate.blockers))
    if {'convoke','improvise'}<={row[1].strip().rstrip('.').casefold() for row in payments}:
        added.append(append_residual(residuals,kind='spell_payment_composition',text=oracle_text[node.span.start:node.span.end],span=node.span,
            reason='Concurrent Convoke and Improvise need a shared mixed tap-payment plan',blockers=('concurrent tap-payment mechanisms',)))
    node=replace(node,text=oracle_text[node.span.start:node.span.end],mechanics=mechanics,
        exact=node.exact and not added,residual_ids=(*node.residual_ids,*added),**gate.node_capabilities())
    nodes=[node]
    for index,(line,material,span) in enumerate(payments,1):
        mechanic=material.strip().rstrip('.').casefold()
        nodes.append(lowerers[mechanic](node_id=f'{face_id}:payment:{index}',line=line,material_line=material,span=span,
            mechanics=(mechanic,),capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals))
    return OracleFaceIR(face_id=face_id,face_name=face_name,oracle_text=oracle_text,nodes=tuple(sorted(nodes,key=lambda n:n.span.start)),residuals=tuple(residuals))


def compile_typed_additional_cost_face(
    *, record, face_id, face_name, type_line, keywords, oracle_text, material_rows,
    effect_template, compile_inner, trigger_node, grant_effect_templates,
    trusted_mechanics, capability_registry, capability_profile, residuals,
):
    """Assemble the represented casting price and its independently closed result."""
    from .creature_sacrifice_credit import compile_sacrifice_credit_with_token

    context = {
        "effect_template": effect_template, "trusted_mechanics": trusted_mechanics,
        "capability_registry": capability_registry, "capability_profile": capability_profile,
        "residuals": residuals,
    }
    face = {
        "record": record, "face_id": face_id, "face_name": face_name,
        "oracle_text": oracle_text, "material_rows": material_rows,
    }
    aftermath = _aftermath_additional_cost_face(**face, **context)
    if aftermath is not None:
        return aftermath
    priced_token = compile_sacrifice_credit_with_token(
        **face, **context, type_line=type_line, keywords=keywords, compile_inner=compile_inner,
        trigger_node=trigger_node, grant_effect_templates=grant_effect_templates,
    )
    if priced_token is not None:
        return priced_token
    composed = compile_additional_cost_payment_face(**face, **context)
    if composed is not None:
        return composed
    if priced := _sacrifice_rider_face(**face, **context):
        return priced
    from .spell_additional_cost_nodes import paid_sacrifice_token_ability_nodes

    token_nodes = paid_sacrifice_token_ability_nodes(
        record=record, face_id=face_id, rows=material_rows, card_name=face_name or record.name,
        effect_template=effect_template, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile,
        compile_inner=compile_inner, trigger_node=trigger_node, grant_effect_templates=grant_effect_templates,
    )
    if token_nodes is not None:
        return OracleFaceIR(
            face_id=face_id, face_name=face_name, oracle_text=oracle_text,
            nodes=token_nodes, residuals=tuple(residuals),
        )
    node = typed_additional_cost_spell_node(
        node_id=f"{face_id}:n1", rows=material_rows, card_name=face_name or record.name, **context,
    )
    if node is None:
        return None
    return OracleFaceIR(
        face_id=face_id, face_name=face_name, oracle_text=oracle_text,
        nodes=(node,), residuals=tuple(residuals),
    )
