from __future__ import annotations

"""Temporary printed or explicit ability grants through the continuous owner."""

from ..continuous_effect_model import ContinuousOperation,Layer
from ..continuous_effect_state import create_resolution_continuous_effect,resolution_effect_source
from ..errors import GameRuleError
from ..rules.temporary_ability_grant import (
    BACKUP_CONTEXT, BACKUP_COVERAGE, decode_temporary_ability_grant, each_color_protection_query,
    is_each_color_protection_bundle, validate_temporary_combat_draw_unblockable_child,
    validate_power_bounded_combat_draw_child,
)
from ..rules.combat_prevention_draw import CombatPreventionDrawSpec, FRAGMENT_KIND as COMBAT_PREVENTION_DRAW_FRAGMENT
from ..object_predicate import ObjectQuerySpec


def printed_backup_source_context(source,program):
    if BACKUP_COVERAGE not in program.coverage:return {}
    # Copied Backup retains its original printed ordering (CR 702.165b).
    # The compiler-pinned bundle excludes abilities subsequently gained.
    return {BACKUP_CONTEXT:True}


def _apply_coupled_temporary_bundle(host, effect, instruction, *, actor):
    from ..rules.blocked_damage_cast import represents_grant, validate_grant_resolution

    extra = {'keywords'} if represents_grant(instruction) else set()
    if extra:
        try:
            validate_grant_resolution(host, effect, instruction, actor=actor)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
    from ..continuous_effect_state import ResolutionContinuousComponent, create_resolution_continuous_effect_components
    if (set(instruction) != {'op', 'schema_version', 'card', 'power', 'toughness', 'ability_fragments', *extra}
            or type(instruction['power']) is not int or type(instruction['toughness']) is not int):
        raise GameRuleError('Coupled temporary ability fields are malformed')
    try:
        _, fragments = decode_temporary_ability_grant({'op': instruction['op'], 'schema_version': 7,
            'card': instruction['card'] or 'stale-recipient', 'keywords': [],
            'ability_fragments': instruction['ability_fragments'], 'exclude_source': False, 'printed_only': False})
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if len(fragments) != 1 or fragments[0]['kind'] not in {'granted_activated', 'granted_triggered'}:
        raise GameRuleError('Coupled temporary ability requires one independently compiled child')
    if instruction['card'] is None:
        return []
    card = host._resolve_object(actor, instruction['card'], zones={'battlefield'})
    _verify_child_programs(host, fragments)
    components = (ResolutionContinuousComponent(Layer.ABILITY, '6', (
        *(ContinuousOperation('add_ability', keyword) for keyword in instruction.get('keywords', ())),
        *(ContinuousOperation('add_ability_fragment', f) for f in fragments),
    )),
        ResolutionContinuousComponent(Layer.POWER_TOUGHNESS, '7c',
            (ContinuousOperation('modify_power_toughness', [instruction['power'], instruction['toughness']]),)))
    create_resolution_continuous_effect_components(host, source=resolution_effect_source(host, effect),
        targets=(card,), components=components)
    return [card.ref]


def apply_temporary_ability_bundle(host,effect,*,actor,reason):
    instruction={k:v for k,v in effect.items() if k!='_runtime_source'}
    from ..rules.blocked_damage_cast import GRANT_VERSION
    from ..rules.experience_team_attack import FIELD as EXPERIENCE_SPAWN_GRANT

    if EXPERIENCE_SPAWN_GRANT in instruction:
        return _apply_experience_spawn_grant(host, effect, instruction, actor=actor, reason=reason)

    if instruction.get('schema_version') in {9, GRANT_VERSION}:
        return _apply_coupled_temporary_bundle(host, effect, instruction, actor=actor)
    if instruction.get('schema_version') == 8:
        from ..continuous_effect_state import matching_battlefield_objects
        from ..rules.resolution_characteristic_shapes import fixed_resolution_characteristic_set_is_closed
        if set(instruction) != {'op', 'schema_version', 'predicate', 'ability_fragments'}:
            raise GameRuleError('Temporary ability query fields are malformed')
        try:
            query = ObjectQuerySpec.from_dict(instruction['predicate'])
            if not fixed_resolution_characteristic_set_is_closed(query):
                raise ValueError('Temporary ability query is unsupported')
            _, fragments = decode_temporary_ability_grant({
                'op': instruction['op'], 'schema_version': 7, 'card': 'query-recipient', 'keywords': [],
                'ability_fragments': instruction['ability_fragments'], 'exclude_source': False, 'printed_only': False})
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        all_color_protection = query == each_color_protection_query(actor) and is_each_color_protection_bundle(fragments)
        if not all_color_protection and (len(fragments) != 1 or fragments[0]['kind'] not in {'granted_activated', 'granted_triggered'}):
            raise GameRuleError('Temporary query grant requires one closed ability bundle')
        targets = matching_battlefield_objects(host, query)
        _verify_child_programs(host, fragments)
        if targets:
            create_resolution_continuous_effect(host, source=resolution_effect_source(host, effect),
                targets=targets, layer=Layer.ABILITY, sublayer='6',
                operations=tuple(ContinuousOperation('add_ability_fragment', f) for f in fragments))
        return [card.ref for card in targets]
    stale=instruction.get('card') is None
    if stale:instruction['card']='stale-resolved-reference'
    try:
        from collections.abc import Mapping
        static = any(isinstance(f, Mapping) and f.get("kind") == "static_component"
                     for f in instruction.get("ability_fragments", ()))
        keywords,fragments=decode_temporary_ability_grant(instruction, land_form=static)
        if stale:return []
        card=host._resolve_object(actor,instruction['card'],zones={'battlefield'})
        source=resolution_effect_source(host,effect)
        if instruction['exclude_source'] and (source.object_id is None or source.logical_object_id is None):raise GameRuleError('Source-excluding ability grant requires a pinned source incarnation')
        if instruction['exclude_source'] and (source.object_id,source.logical_object_id)==(card.object_id,card.logical_object_id):return []
        if instruction['printed_only']:
            item=next((i for i in host.state.stack if i.ref==source.stack_ref),None)
            if item is None or type(item.context.get(BACKUP_CONTEXT)) is not bool:raise GameRuleError('Printed ability grant requires its locked source origin')
            if not item.context[BACKUP_CONTEXT]:return []
        if static:
            from ..rules.temporary_land_forms import TEMPLATE, validate_child
            item = next((i for i in host.state.stack if i.ref == source.stack_ref), None)
            parent = host.semantics.get(item.semantic_key) if item else None
            if (parent is None or parent.provenance.get("template_id") != TEMPLATE
                    or not host.semantic_program_is_current_trusted(parent)
                    or (source.object_id, source.logical_object_id) != (card.object_id, card.logical_object_id)
                    or parent.effects[1]["ability_fragments"][0]["value"]["semantic_key"]
                    != fragments[0]["value"]["semantic_key"]):
                raise GameRuleError("Static grant requires its resolving land animation")
            validate_child(parent, host.semantics.get)
        _verify_child_programs(host, fragments, grantor_context=(actor, source, card, instruction))
        if fragments and fragments[0]["kind"] == "granted_triggered":
            stack_item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
            activation = host.semantics.get(stack_item.semantic_key) if stack_item is not None else None
            from ..rules.temporary_ability_grant import validate_indestructible_damage_counter_child

            from ..rules.p2_sa_04 import validate_entry_control_child
            validate_entry_control_child(activation, host.semantics.get)
            validate_indestructible_damage_counter_child(activation, host.semantics.get)
            validate_temporary_combat_draw_unblockable_child(activation, host.semantics.get)
            validate_power_bounded_combat_draw_child(activation, host.semantics.get)
            from ..rules.crew_capability_shapes import validate_first_crew_draw_child

            validate_first_crew_draw_child(activation, host.semantics.get)
        if fragments and fragments[0]["kind"] == COMBAT_PREVENTION_DRAW_FRAGMENT:
            if not source.stack_ref or not any(item.ref == source.stack_ref for item in host.state.stack):
                raise GameRuleError("Combat prevention and draw requires its resolving grant")
            instance = CombatPreventionDrawSpec(2, f"{source.stack_ref}:{card.logical_object_id}")
            fragments = ({"kind": COMBAT_PREVENTION_DRAW_FRAGMENT, "value": instance.to_dict()},)
        operations=tuple([*(ContinuousOperation('add_ability',k) for k in keywords),*(ContinuousOperation('add_ability_fragment',value) for value in fragments)])
        if operations:create_resolution_continuous_effect(host,source=source,targets=(card,),layer=Layer.ABILITY,sublayer='6',operations=operations)
    except (TypeError,ValueError,KeyError) as exc:raise GameRuleError(str(exc)) from exc
    host._log(actor,'permanent.abilities','Temporary ability bundle resolved.',{'object':card.ref,'reason':reason},importance=1,changed_objects=[card.object_id])
    return [card.ref]


def _apply_experience_spawn_grant(host, effect, instruction, *, actor, reason):
    from ..continuous_effect_state import matching_battlefield_objects
    from ..rules.experience_team_attack import grant_fragment, spawn_attack_query, validate_experience_attack_child

    try:
        trigger = grant_fragment(instruction, controller=actor)
        source = resolution_effect_source(host, effect)
        item = next((candidate for candidate in host.state.stack if candidate.ref == source.stack_ref), None)
        if item is None or item.controller != actor or item.context.get("currently_resolving") is not True:
            raise ValueError("Experience spawn grant requires its original resolving activation")
        parent, child = host.semantics.get(item.semantic_key), host.semantics.get(trigger.semantic_key)
        validate_experience_attack_child(parent, child, trigger)
        if not host.semantic_program_is_current_trusted(parent) or not host.semantic_program_is_current_trusted(child):
            raise ValueError("Experience spawn grant requires its original trusted activation and attack ability")
        targets = matching_battlefield_objects(host, spawn_attack_query(actor))
        if targets:
            create_resolution_continuous_effect(
                host, source=source, targets=targets, layer=Layer.ABILITY, sublayer="6",
                operations=(ContinuousOperation("add_ability", "Indestructible"),
                            ContinuousOperation("add_ability_fragment", instruction["ability_fragments"][0])),
            )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = [card.ref for card in targets]
    if refs:
        host._log(actor, "permanent.abilities", "The named subtypes gained Indestructible and Annihilator 1.",
                  {"objects": refs, "reason": reason}, importance=1, changed_objects=[c.object_id for c in targets])
    return refs


def _verify_child_programs(host, fragments, *, grantor_context=None):
    from ..rules.grantor_damage_redirection import is_grantor_redirect_fragment
    from .grantor_damage_redirection import verify_resolving_grantor_redirect

    for fragment in fragments:
        if is_grantor_redirect_fragment(fragment):
            verify_resolving_grantor_redirect(host, fragment, grantor_context)
        if fragment['kind'] in {'granted_activated', 'granted_triggered', 'static_component'}:
            program = host.semantics.get(fragment['value']['semantic_key'])
            if program is None or not host.semantic_program_is_current_trusted(program):
                raise GameRuleError('Temporary donated ability requires a trusted child program')
