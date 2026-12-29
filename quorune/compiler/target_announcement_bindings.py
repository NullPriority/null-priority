from __future__ import annotations

"""Closed source and controlled-creature target occurrence subscriptions."""

from . import regex_working_set as re
from ..native_rules import native
native_target_announcing_player_damage_text = native.native_target_announcing_player_damage_text
native_target_occurrence_text = native.native_target_occurrence_text
native_target_tax_text = native.native_target_tax_text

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


def announcing_controller_destroy_node(*, node_id, line, material_line, span, card_name,
                                       capability_registry, capability_profile, residuals):
    if "destroy target nonland permanent that player controls" not in material_line.casefold():
        return None
    from .oracle_source_text import without_ability_word_label
    from .gated_node import build_gated_triggered_node
    from ..rules.target_announcements import (
        ANNOUNCING_CONTROLLER_DESTROY_TEMPLATE, announcing_controller_destroy_dependencies,
        announcing_controller_destroy_result, source_opponent_announcement_condition,
    )

    body = without_ability_word_label(material_line)
    match = re.fullmatch(
        r"Whenever (?P<source>.+?) becomes the target of a spell or ability an opponent controls, "
        r"destroy target nonland permanent that player controls\.", body or "", re.I,
    )
    if not match or not card_name or not SourceReferenceSpec(card_name).matches(match["source"]):
        return None
    effect, schema = announcing_controller_destroy_result()
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        dependencies=announcing_controller_destroy_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile,
        event=TARGET_ANNOUNCEMENT_EVENT, event_condition=source_opponent_announcement_condition(),
        template_id=ANNOUNCING_CONTROLLER_DESTROY_TEMPLATE, effects=(effect,), target_schema=schema,
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-target-announcement",
                   "destroy", "cr-115-targets"),
        reason="Nonland destruction requires the opposing announcing controller and one current target",
    )


def target_announcing_player_damage_node(*, node_id, line, material_line, span, capability_registry,
                                          capability_profile, residuals):
    if not native_target_announcing_player_damage_text(" ".join(material_line.split())):
        return None
    from ..rules.target_announcements import (
        TARGET_ANNOUNCING_PLAYER_DAMAGE_DEPENDENCIES, controlled_dragon_opponent_target_condition,
        target_announcing_player_damage_effect,
    )
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=TARGET_ANNOUNCING_PLAYER_DAMAGE_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=TARGET_ANNOUNCEMENT_EVENT,
        reason="The controlled Dragon trigger requires the sealed opposing target announcement and fixed damage",
        template_id="controlled-dragon-target-announcing-player-damage-v1",
        effects=(target_announcing_player_damage_effect(),),
        event_condition=controlled_dragon_opponent_target_condition(),
        mechanics=("cr-120-damage", "cr-603-handling-triggered-abilities", "trigger-event-normalized-target-announcement"),
    )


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
        protected
        and binding.variant == 'public_target_announcement'
        and binding.active_zone == 'battlefield'
        and target_announcement_payment_condition_is_closed(binding.public_condition, protected=True)
    ):
        dmg = re.fullmatch(
            r'(?P<src>.+?) deals (?P<amount>[1-9]\d*) damage to that player\.?',
            body.strip(), re.I,
        )
        if dmg is not None and (
            dmg['src'].casefold() in {'this enchantment', 'this permanent'}
            or (card_name and SourceReferenceSpec(card_name).matches(dmg['src']))
        ):
            from ..rules.leyline_opening_hand_enter import PROTECTED_TARGET_DAMAGE_TEMPLATE, protected_target_damage_effect
            return (
                PROTECTED_TARGET_DAMAGE_TEMPLATE,
                (protected_target_damage_effect(int(dmg['amount'])),),
                None,
                ('cr-120-damage',),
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
    protected_dmg = re.fullmatch(
        r"Whenever you and/or at least one permanent you control becomes the target "
        r"of a spell or ability an opponent controls, (?P<source>.+?) deals (?P<amount>[1-9][0-9]*) damage to that player\.",
        material_line, re.I,
    )
    if protected_dmg is not None and (
        protected_dmg["source"].casefold() in {"this enchantment", "this permanent"}
        or (card_name and SourceReferenceSpec(card_name).matches(protected_dmg["source"]))
    ):
        return _spec(
            PROTECTED_TARGET_ANNOUNCEMENT_EVENT, 'public_target_announcement',
            f"{protected_dmg['source']} deals {protected_dmg['amount']} damage to that player.",
            'protected-target-damage-trigger-v1', 'trigger-event-normalized-target-announcement',
            condition=protected_target_announcement_condition(),
            capabilities=(
                TARGET_ANNOUNCEMENT_CAPABILITY,
                PROTECTED_TARGET_ANNOUNCEMENT_CAPABILITY,
                'damage.amount.positive',
                'damage.result.player_life',
                'damage.source.stack_current_or_lki',
            ),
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


def greatest_reveal_target_change_node(*, node_id, line, material_line, card_name, span,
                                       capability_registry, capability_profile, residuals):
    """The final name is an exclusion on the change, not the source's current identity."""
    prefix = (
        "Whenever a player chooses one or more targets, each player reveals the top card of their library. "
        "The player who reveals the card with the greatest mana value may change the target or targets. "
        "If two or more cards are tied for greatest, the target or targets remain unchanged. "
        "Changing targets this way doesn't trigger abilities of permanents named "
    )
    if not card_name or " ".join(material_line.split()) != f"{prefix}{card_name}.":
        return None
    from ..rules.stack_target_change_shapes import GREATEST_REVEAL_DEPENDENCIES, GREATEST_REVEAL_MECHANICS
    from ..stack_target_change_model import TARGET_CHOICE_EVENT, GreatestRevealTargetChange
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=GREATEST_REVEAL_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=TARGET_CHOICE_EVENT,
        reason="Changing targets after a public comparison requires the unique winner and original target rules",
        template_id="greatest-reveal-target-change-v1",
        effects=(GreatestRevealTargetChange("$context.stack", card_name).effect,),
        mechanics=GREATEST_REVEAL_MECHANICS,
    )
