from __future__ import annotations

"""Source-pinned predefined Aura Role definitions and closed attached entry."""

from dataclasses import replace
from . import regex_working_set as re
from typing import Any

from ..ability_fragments import StaticComponentSpec, ability_fragment_to_dict
from ..carddb import CardRecord
from ..enchant_spec import SimpleEnchantSpec
from .direct_target import direct_permanent_target_spec
from .generated_program_identity import generated_ability_id

ROLE_TOKEN_CAPABILITY = 'token.creation.predefined_role'
ROLE_TOKEN_MECHANIC = 'predefined-role-token'
ROLE_DEFINITIONS = {
    'Cursed': ('Enchanted creature has base power and toughness 1/1.',),
    'Monster': ('Enchanted creature gets +1/+1 and has trample.',),
    'Royal': ('Enchanted creature gets +1/+1 and has ward {1}.',),
    'Sorcerer': ('Enchanted creature gets +1/+1 and has "Whenever this creature attacks, scry 1."',),
    'Virtuous': ('Enchanted creature gets +1/+1 for each enchantment you control.',),
    'Wicked': ('Enchanted creature gets +1/+1.',
        'When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.'),
    'Young Hero': ('Enchanted creature has "Whenever this creature attacks, if its toughness is 3 or less, put a +1/+1 counter on it."',),
}
_CREATION = re.compile(
    r'Create a (?P<role>Cursed|Monster|Royal|Sorcerer|Virtuous|Wicked|Young Hero) Role token '
    r'attached to (?P<subject>(?:up to one )?(?:another |other )?target creature(?: you control| an opponent controls)?|it)\.', re.I)


def role_creation_parts(text: str):
    match = _CREATION.fullmatch(text.strip())
    if match is None:
        return None
    role = next(name for name in ROLE_DEFINITIONS if name.casefold() == match['role'].casefold())
    subject = match['subject']
    if subject.casefold() == 'it':
        return role, '$source.zone_object', None
    optional = subject.casefold().startswith('up to one ')
    target_subject = subject[len('up to one '):] if optional else subject
    if target_subject.casefold().startswith('other target '):
        if not optional:
            return None
        target_subject = 'another ' + target_subject[len('other '):]
    direct = direct_permanent_target_spec(target_subject)
    if direct is None:
        return None
    schema = direct.to_target_schema()
    if optional:
        schema.pop('count', None)
        schema.update(min=0, max=1)
    return role, '$target.0', schema


def role_definition_children(*, role: str, face_id: str, node_id: str, line: str,
        span: Any, capability_registry: Any, capability_profile: str,
        record: CardRecord | None = None, oracle_id: str | None = None):
    oracle_id = record.oracle_id if record is not None else oracle_id
    if oracle_id is None:
        return None
    from ..oracle_ir import compile_oracle_card
    from ..semantic_runtime.ability_fragments import fragments_from_descriptors
    from .attached_granted_ability_nodes import attached_granted_ability_plan
    text = '\n'.join(ROLE_DEFINITIONS[role])
    token = CardRecord(oracle_id=oracle_id, name='Created Role', mana_cost='', mana_value=0,
        type_line='Token Enchantment — Aura Role', oracle_text=text, power=None, toughness=None,
        loyalty=None, defense=None, colors=(), color_identity=(), keywords=(), produced_mana=(),
        layout='normal', released_at=record.released_at if record is not None else '',
        legalities=record.legalities if record is not None else {}, faces=(), raw={})
    ir = compile_oracle_card(token, capability_registry=capability_registry, capability_profile=capability_profile)
    if ir.status != 'exact':
        return None
    fragments = [ability_fragment_to_dict(SimpleEnchantSpec('creature'))]
    children = []
    for index, child in enumerate(n for f in ir.faces for n in f.nodes):
        child_id = f'{node_id}:role-static:{index + 1}'
        if child.kind == 'granted_triggered_ability':
            # The parent grant fragment is rewritten after all child IDs are known.
            child_id = f'{node_id}:token-ability:{index + 1}'
            child = replace(child, node_id=child_id, span=span)
            children.append(child)
            continue
        if child.kind == 'triggered_ability':
            child_id = f'{node_id}:token-ability:{index + 1}'
            plan = attached_granted_ability_plan(node=child, quoted_text=child.text,
                oracle_id=oracle_id, face_id=face_id, source_line=span.line,
                card_name='Created Role', keywords=(), node_id=child_id)
            if plan is None:
                return None
            fragments.append(plan.fragment)
            children.append(replace(child, node_id=child_id, kind=plan.node_kind, text=line, span=span))
            continue
        if not child.handlers:
            return None
        child = replace(child, node_id=child_id, kind='granted_static_ability', text=line, span=span)
        ability_id = generated_ability_id(kind=child.kind, face_id=face_id, line=span.line,
            static_declaration=True, node_id=child_id)
        fragments.append(ability_fragment_to_dict(StaticComponentSpec(f'{oracle_id}:{ability_id}')))
        children.append(child)
    aliases = {}
    for old, child in zip((n for f in ir.faces for n in f.nodes), children, strict=True):
        old_id = generated_ability_id(kind=old.kind, face_id=ir.faces[0].face_id, line=old.span.line,
            static_declaration=bool(old.handlers), node_id=old.node_id)
        new_id = generated_ability_id(kind=child.kind, face_id=face_id, line=span.line,
            static_declaration=bool(child.handlers), node_id=child.node_id)
        aliases[f'{oracle_id}:{old_id}'] = f'{oracle_id}:{new_id}'
        aliases[old_id] = new_id
    def rewrite(value):
        if isinstance(value, dict):
            return {key: rewrite(child) for key, child in value.items()}
        if isinstance(value, (list, tuple)):
            return [rewrite(child) for child in value]
        if isinstance(value, str) and value in aliases:
            return aliases[value]
        return value
    result = []
    for child in children:
        handlers = [rewrite(dict(d)) for d in child.handlers]
        for descriptor in handlers:
            modifier = descriptor.get('modifier', {})
            grants = modifier.get('add_ability_fragments', [])
            for grant in tuple(grants):
                if grant.get('kind') == 'granted_triggered':
                    grants.append(ability_fragment_to_dict(StaticComponentSpec(grant['value']['semantic_key'])))
        result.append(replace(child, text=line, handlers=tuple(handlers)))
    return fragments, tuple(result)


def compiled_role_creation(role, target_ref, target_schema, fragments):
    effect = {'op': 'create_role_token', 'controller': '$controller', 'name': role, 'quantity': 1,
        'aura_target_ref': target_ref, 'characteristics': {'type_line': 'Token Enchantment — Aura Role',
            'colors': [], 'ability_fragments': fragments}}
    mechanics = (ROLE_TOKEN_MECHANIC, 'cr-111-tokens')
    if target_schema is not None:
        mechanics = (*mechanics, 'cr-115-targets')
    return ('create-predefined-role-v1', (effect,), target_schema, mechanics)


def role_token_nodes(*, record, face_id, node_id, line, material_line, span, source_name,
        effect_template, keywords, printed_card_types, source_attachment_relation, trusted_mechanics,
        capability_registry, capability_profile, compile_inner, trigger_node, grant_effect_templates):
    if ' Role token' not in material_line or capability_registry is None:
        return None
    match = re.search(r'Create a (?:Cursed|Monster|Royal|Sorcerer|Virtuous|Wicked|Young Hero) Role token attached to [^.]+\.', material_line, re.I)
    if match is None:
        return None
    from ..native_rules import native
    native_shared_target_monster_role = native.native_shared_target_monster_role
    native_shared_target_royal_role = native.native_shared_target_royal_role
    from ..rules.role_token_shapes import SHARED_MONSTER_TARGET_TEMPLATE, SHARED_ROYAL_TARGET_TEMPLATE

    shared_target = None
    shared_target_template = None
    if set(printed_card_types).intersection({"instant", "sorcery"}):
        if shared_target := native_shared_target_royal_role(material_line):
            shared_target_template = SHARED_ROYAL_TARGET_TEMPLATE
        elif shared_target := native_shared_target_monster_role(material_line):
            shared_target_template = SHARED_MONSTER_TARGET_TEMPLATE
    parsed = role_creation_parts(shared_target[1] if shared_target else match[0])
    if parsed is None:
        return None
    role, target_ref, target_schema = parsed
    prefix = ()
    first = material_line[:match.start()].rstrip()
    if ("sorcery" in printed_card_types and match.end() == len(material_line)
            and match[0].casefold() == "create a wicked role token attached to up to one target creature you control."
            and first.casefold() in {"destroy target creature or enchantment.", "target opponent discards two cards."}):
        from .typed_token_ability_nodes import _spell_outer_node

        # Each printed target is independent. The spell composer scopes both references,
        # including the optional recipient, and keeps the Role children on their own span.
        if not line.startswith(material_line):
            return None
        required = _spell_outer_node(
            node_id=f"{node_id}:before-role", line=first, shell=first,
            span=replace(span, end=span.start + len(first)), source_name=source_name,
            effect_template=effect_template, trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
        if required is None or required.target_schema is None:
            return None
        prefix = (required,)
        line = line[match.start():]
        span = replace(span, start=span.start + match.start())
        material_line = match[0]
    compiled = role_definition_children(role=role, record=record, face_id=face_id, node_id=node_id,
        line=line, span=span, capability_registry=capability_registry, capability_profile=capability_profile)
    if compiled is None:
        return None
    fragments, children = compiled
    dependencies = {ROLE_TOKEN_CAPABILITY, *(cap for child in children for cap in child.capability_dependencies)}
    closure = capability_registry.closure(dependencies, profile=capability_profile)
    if not closure.trusted:
        return None
    role_result = compiled_role_creation(role, target_ref, target_schema, fragments)
    _, (effect,), _, _ = role_result

    def role_effect(text, **kwargs):
        from ..oracle_ir import _without_parenthetical_reminder
        material = _without_parenthetical_reminder(text).strip()
        if shared_target and (native_shared_target_royal_role(material) or native_shared_target_monster_role(material)) == shared_target:
            template, effects, grant_schema, mechanics = effect_template(shared_target[0], **kwargs)
            if template is None or len(effects) != 1 or grant_schema != target_schema:
                return None, (), None, ()
            return (shared_target_template, (*effects, effect), target_schema,
                    (*mechanics, ROLE_TOKEN_MECHANIC, 'cr-111-tokens'))
        if not shared_target and material.rstrip('.').casefold() == match[0].rstrip('.').casefold():
            return role_result
        return effect_template(material, **kwargs)
    def role_grants(*args):
        ordinary, triggered = grant_effect_templates(*args)
        def wrap(fallback):
            return lambda text, **kwargs: role_effect(text, **kwargs) if 'Role token' in text else fallback(text, **kwargs)
        return wrap(ordinary), wrap(triggered)
    from .typed_token_ability_nodes import _outer_nodes
    from .bargain_nodes import printed_bargain_spec
    bargain = printed_bargain_spec(record)
    if bargain is not None:
        from functools import partial
        compile_inner = partial(compile_inner, bargain_spec=bargain)
    def role_trigger(**kwargs):
        from functools import partial
        underlying = trigger_node.func if isinstance(trigger_node, partial) else trigger_node
        bound = dict(trigger_node.keywords or {}) if isinstance(trigger_node, partial) else {}
        bound.update(kwargs)
        bound['effect_template'] = role_grants(True, printed_card_types, source_attachment_relation)[1]
        return underlying(**bound)
    outer = _outer_nodes(node_id=node_id, line=line, shell=material_line, span=span,
        source_name=source_name, printed_card_types=printed_card_types, keywords=keywords,
        source_attachment_relation=source_attachment_relation, effect_template=role_effect,
        compile_inner=compile_inner, trigger_node=role_trigger, grant_effect_templates=role_grants,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry, capability_profile=capability_profile)
    if outer is None:
        return None
    result = []
    for node in outer:
        deps = tuple(sorted(dependencies | set(node.capability_dependencies)))
        bound = capability_registry.closure(deps, profile=capability_profile)
        if not bound.trusted:
            return None
        result.append(replace(node, capability_dependencies=deps, capability_closure=bound.reachable,
            capability_profile=bound.profile, capability_fingerprint=bound.fingerprint))
    return (*prefix, *result, *children)
