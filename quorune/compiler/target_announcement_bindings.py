from __future__ import annotations

"""Closed source and controlled-creature target occurrence subscriptions."""

from . import regex_working_set as re
from _quorune_rules_native import (
    native_target_announcing_player_damage_text, native_target_occurrence_text, native_target_tax_text,
)

from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from ..rules.stack_controller_payment_shapes import (
    controlled_sliver_opponent_target_announcement_condition,
    source_opponent_target_announcement_condition_is_closed,
    target_announcement_payment_condition_is_closed,
)
from ..rules.target_announcements import (
    PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY, PROTECTED_TARGET_ANNOUNCEMENT_EVENT,
    TARGET_ANNOUNCEMENT_CAPABILITY, TARGET_ANNOUNCEMENT_EVENT, protected_target_announcement_condition,
)
from .fixed_public_event_trigger_bindings import _spec


def target_announcing_player_damage_node(*, node_id, line, material_line, span, capability_registry,
                                          capability_profile, residuals):
    if not native_target_announcing_player_damage_text(" ".join(material_line.split())):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.target_announcements import (
        TARGET_ANNOUNCING_PLAYER_DAMAGE_DEPENDENCIES, controlled_dragon_opponent_target_condition,
        target_announcing_player_damage_effect,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    gate = explicit_capabilities_gate(TARGET_ANNOUNCING_PLAYER_DAMAGE_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The controlled Dragon trigger requires the sealed opposing target announcement and fixed damage",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=TARGET_ANNOUNCEMENT_EVENT, event_condition=controlled_dragon_opponent_target_condition(),
        effects=(target_announcing_player_damage_effect(),), lowerable=True, exact=not blocked, residual_ids=blocked,
        mechanics=("cr-120-damage", "cr-603-handling-triggered-abilities", "trigger-event-normalized-target-announcement"),
        template_id="controlled-dragon-target-announcing-player-damage-v1", runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)


def target_announcement_result(binding, body: str, *, card_name: str) -> str:
    if binding.variant in {'source_target_announcement', 'heroic_source_targeted'}:
        body = re.sub(r'\bon it\b', 'on ' + card_name, body, flags=re.I)
        body = re.sub(r'^it ', card_name + ' ', body, flags=re.I)
    return body


def target_announcement_source_sacrifice(binding, body: str, *, card_name: str):
    if binding.variant not in {'source_target_announcement', 'enchanted_creature_target_announcement'} or not re.fullmatch(
        r'sacrifice (?:it|this (?:creature|artifact|enchantment|aura|permanent)|' +
        SourceReferenceSpec(card_name).regex_pattern + r')\.?', body, re.I,
    ):
        return None
    from ..source_maintenance import SourceMaintenanceSpec, SOURCE_MAINTENANCE_MECHANIC
    from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
    return ('fixed-targeted-source-sacrifice-v1', (SourceMaintenanceSpec().effect(),), None,
        (SOURCE_MAINTENANCE_MECHANIC, FIXED_EFFECT_PAYMENT_MECHANIC))


def target_announcement_bound_result(binding, body: str, *, card_name: str):
    from .phase_occurrence_templates import spell_target_occurrence_phase_out_result
    from ..rules.airbend_target_announcement import (
        FIXED_OPTIONAL_EFFECT_MECHANIC,
        TARGET_ANNOUNCEMENT_AIRBEND_MECHANIC,
        TARGET_ANNOUNCEMENT_AIRBEND_TEMPLATE,
        TARGET_ANNOUNCEMENT_AIRBEND_VARIANT,
        target_announcement_optional_airbend_effect,
    )

    if binding.variant == TARGET_ANNOUNCEMENT_AIRBEND_VARIANT and body == binding.body:
        return (
            TARGET_ANNOUNCEMENT_AIRBEND_TEMPLATE,
            (target_announcement_optional_airbend_effect(),),
            None,
            (
                FIXED_OPTIONAL_EFFECT_MECHANIC,
                TARGET_ANNOUNCEMENT_AIRBEND_MECHANIC,
                "trigger-event-normalized-target-announcement",
            ),
        )
    if phase_out := spell_target_occurrence_phase_out_result(binding, body):
        return phase_out
    if binding.variant == 'enchanted_creature_target_announcement':
        from ..attachment_references import AttachmentReferenceKind
        from .attached_destruction import attached_destruction_template
        if re.fullmatch(r"destroy (?:that creature|it)\.", body, re.I):
            attached = attached_destruction_template(
                "Destroy enchanted creature.",
                source_attachment_relation=AttachmentReferenceKind.ENCHANTED,
            )
            if attached is not None:
                return attached.compiled()
        if re.fullmatch(r"exile (?:that creature|it)\.", body, re.I):
            from .exile_templates import attached_exile_effect_template
            exiled = attached_exile_effect_template(
                "Exile enchanted creature.",
                source_attachment_relation=AttachmentReferenceKind.ENCHANTED,
            )
            if exiled is not None:
                return exiled.compiled()
    protected = binding.event.value == PROTECTED_TARGET_ANNOUNCEMENT_EVENT
    if (binding.variant in {'source_target_announcement', 'public_target_announcement'}
            and native_target_tax_text(body, re) == (1 if protected else 2)
            and target_announcement_payment_condition_is_closed(binding.public_condition, protected=protected)):
        from ..rules.stack_controller_payment_cost import (
            STACK_CONTROLLER_PAYMENT_MECHANIC, target_announcement_counter_payment_effect,
        )
        return (
            'protected-target-counter-unless-pay-v2' if protected else 'target-announcement-counter-unless-pay-v1',
            (target_announcement_counter_payment_effect(protected=protected),),
            None,
            ('counter', STACK_CONTROLLER_PAYMENT_MECHANIC),
        )
    if (
        binding.variant == 'source_target_announcement'
        and binding.active_zone == 'battlefield'
        and source_opponent_target_announcement_condition_is_closed(binding.public_condition)
    ):
        loss = re.fullmatch(r'that player loses ([1-9]\d*) life\.?', body.strip(), re.I)
        if loss is not None:
            amount = int(loss[1])
            if 1 <= amount <= 10:
                from ..rules.stack_controller_life_loss import (
                    TEMPLATE as LOSS_TEMPLATE,
                    stack_controller_life_loss_effect,
                )
                return (
                    LOSS_TEMPLATE,
                    (stack_controller_life_loss_effect(amount),),
                    None,
                    ('cr-119-life',),
                )
    return target_announcement_source_sacrifice(binding, body, card_name=card_name)


def _target_announcement_spec(body, *, condition, source_targeted=False):
    return _spec(
        TARGET_ANNOUNCEMENT_EVENT, 'source_target_announcement' if source_targeted else 'public_target_announcement', body,
        'fixed-counter-target-announcement-trigger-v1', 'trigger-event-normalized-target-announcement',
        condition=condition, capabilities=(TARGET_ANNOUNCEMENT_CAPABILITY,),
    )


def target_announcement_binding_spec(material_line: str, *, card_name: str | None = None):
    if ' becomes the target of a ' not in material_line.casefold():
        return None
    if re.fullmatch(
        r"Whenever another creature you control becomes the target of a spell or ability, you may airbend that creature\.?",
        material_line.strip(),
        re.I,
    ):
        from ..rules.airbend_target_announcement import (
            TARGET_ANNOUNCEMENT_AIRBEND_TEMPLATE,
            TARGET_ANNOUNCEMENT_AIRBEND_VARIANT,
            another_controlled_creature_target_condition,
        )
        return _spec(
            TARGET_ANNOUNCEMENT_EVENT,
            TARGET_ANNOUNCEMENT_AIRBEND_VARIANT,
            "you may airbend that creature.",
            TARGET_ANNOUNCEMENT_AIRBEND_TEMPLATE,
            "trigger-event-normalized-target-announcement",
            condition=another_controlled_creature_target_condition(),
            capabilities=(TARGET_ANNOUNCEMENT_CAPABILITY,),
        )
    enchanted = re.fullmatch(
        r"(?:When|Whenever) enchanted creature becomes the target of a (?P<kind>spell or ability|spell|ability), (?P<body>.+)",
        material_line, re.I,
    )
    if enchanted is not None:
        attach_cond = {'field': 'source_attachment_target_ref', 'op': 'eq', 'value': '$context.card'}
        kind_key = enchanted['kind'].casefold()
        if kind_key == 'spell':
            cond = {'all': [attach_cond, {'field': 'stack_kind', 'op': 'in', 'value': ['spell', 'spell_copy']}]}
        elif kind_key == 'ability':
            cond = {'all': [attach_cond, {'field': 'stack_kind', 'op': 'in', 'value': ['activated_ability', 'triggered_ability']}]}
        else:
            cond = attach_cond
        return _spec(
            TARGET_ANNOUNCEMENT_EVENT, 'enchanted_creature_target_announcement', enchanted['body'],
            'fixed-counter-target-announcement-trigger-v1', 'trigger-event-normalized-target-announcement',
            condition=cond,
            capabilities=(TARGET_ANNOUNCEMENT_CAPABILITY, 'attachment.reference.current_or_lki'),
        )
    match = native_target_occurrence_text(material_line, re)
    if match is None:
        return None
    subject = match['subject'].casefold()
    if subject == 'you or a permanent you control':
        if (match['kind'].casefold() != 'spell or ability' or not match['opponent']
                or native_target_tax_text(match['body'], re) != 1):
            return None
        return _spec(PROTECTED_TARGET_ANNOUNCEMENT_EVENT, 'public_target_announcement', match['body'],
                     'fixed-counter-protected-target-announcement-v2', 'trigger-event-normalized-target-announcement',
                     condition=protected_target_announcement_condition(),
                     capabilities=(TARGET_ANNOUNCEMENT_CAPABILITY, PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY))
    if subject == 'a sliver creature you control':
        if (match['kind'].casefold() != 'spell or ability' or not match['opponent']
                or native_target_tax_text(match['body'], re) != 2):
            return None
        return _target_announcement_spec(
            match['body'], condition=controlled_sliver_opponent_target_announcement_condition(),
        )
    conditions = []
    source_targeted = False
    if source_self_permanent_type(subject) is not None or card_name and SourceReferenceSpec(card_name).matches(match['subject']):
        source_targeted = True
        conditions.append({'field': 'card', 'op': 'eq', 'value': '$source.ref'})
    elif subject == 'a permanent you control':
        # This event contains only current battlefield objects, never players or cards in other zones.
        conditions.append({'field': 'controller', 'op': 'eq', 'value': '$source.controller'})
    elif subject in {'a creature you control', 'a creature or planeswalker you control'}:
        conditions.extend((
            {'field': 'controller', 'op': 'eq', 'value': '$source.controller'},
            {'field': 'types', 'op': 'contains_any', 'value': ['creature', 'planeswalker'] if 'planeswalker' in subject else ['creature']},
        ))
    else:
        return None
    if not source_targeted and re.search(r'\b(?:it|its|that creature|that permanent)\b', match['body'], re.I):
        return None
    kinds = {'spell': ['spell', 'spell_copy'], 'ability': ['activated_ability', 'triggered_ability']}
    if match['kind'].casefold() in kinds:
        conditions.append({'field': 'stack_kind', 'op': 'in', 'value': kinds[match['kind'].casefold()]})
    if match['opponent']:
        conditions.append({'field': 'stack_controller', 'op': 'ne', 'value': '$source.controller'})
    if match['own']:
        if not source_targeted:
            return None
        conditions.append({'field': 'stack_controller', 'op': 'eq', 'value': '$source.controller'})
    return _target_announcement_spec(
        match['body'], condition={'all': conditions}, source_targeted=source_targeted,
    )
