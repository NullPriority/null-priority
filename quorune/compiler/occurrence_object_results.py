from __future__ import annotations

"""Results on one sealed permanent occurrence incarnation."""

from . import regex_working_set as re
from ..damage_recipient_model import DAMAGE_PERMANENT_OBJECT, DAMAGE_PERMANENT_VARIANT
from ..event_counter_reference import BLOCK_COUNTERPART_OBJECT
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_MECHANIC, CREATURE_POWER_DAMAGE_OPERATION,
    OCCURRENCE_POWER_DAMAGE_LKI, OCCURRENCE_POWER_DAMAGE_SOURCE, OCCURRENCE_POWER_DAMAGE_VERSION,
)
from ..received_damage_model import RECEIVED_DAMAGE_EVENT, RECEIVED_COMBAT_DAMAGE_EVENT
from .received_damage_bindings import RECEIVED_PERMANENT_VARIANTS

OCCURRENCE_OBJECT='$event.permanent_object'
_OCCURRENCE_POWER_DAMAGE = re.compile(r"(?:It|That creature) deals damage equal to its power to (?P<target>[^.]+)\.", re.I)


def occurrence_power_damage_body(body):
    from ..creature_power_damage_model import occurrence_power_opponent_damage_effect
    from ..rules.source_power_opponent_damage import SOURCE_POWER_OPPONENT_DAMAGE_MECHANIC
    from .damage_templates import source_pronoun_damage_effect_template

    match = _OCCURRENCE_POWER_DAMAGE.fullmatch(body)
    if match is None:
        return None
    if match["target"].casefold() == "each opponent":
        return (
            "occurrence-creature-power-opponent-damage-v1",
            (occurrence_power_opponent_damage_effect(),),
            None,
            (CREATURE_POWER_DAMAGE_MECHANIC, SOURCE_POWER_OPPONENT_DAMAGE_MECHANIC, "cr-120-damage"),
        )
    target = source_pronoun_damage_effect_template(f"It deals 1 damage to {match['target']}.")
    if target is None or target.target_schema is None:
        return None
    instruction = {
        "op": CREATURE_POWER_DAMAGE_OPERATION, "schema_version": OCCURRENCE_POWER_DAMAGE_VERSION,
        "kind": "bite", "source": OCCURRENCE_POWER_DAMAGE_SOURCE, "source_lki": OCCURRENCE_POWER_DAMAGE_LKI,
        "target": "$target.0", "target_must_be_creature": target.target_schema.get("types_any") == ["creature"],
    }
    return ("occurrence-creature-power-damage-v1", (instruction,), target.target_schema,
            (*target.mechanics, CREATURE_POWER_DAMAGE_MECHANIC))


def occurrence_power_damage_result(binding, body):
    from ..native_rules import native
    native_equipped_attacker_damage_text = native.native_equipped_attacker_damage_text
    from ..rules.event_damage_sources import (
        EQUIPPED_ATTACK_POWER_CONDITION, EQUIPPED_ATTACK_POWER_RESULT, equipped_attack_power_effect,
    )
    from ..rules.creature_power_damage_capability_shapes import occurrence_power_damage_event_is_closed

    if ((binding.event.value, binding.variant, binding.active_zone) == ("creature.attacks", "equipped_creature_attacks", "battlefield")
            and binding.event_condition == EQUIPPED_ATTACK_POWER_CONDITION
            and binding.body == body and native_equipped_attacker_damage_text(body)):
        return (EQUIPPED_ATTACK_POWER_RESULT, (equipped_attack_power_effect(),), None, ("cr-120-damage",)), True

    if occurrence_power_damage_event_is_closed(binding.event.value, binding.active_zone):
        compiled = occurrence_power_damage_body(body)
        if compiled is not None:
            return compiled, True
    return None


def entry_destroy_mill_result(body):
    """Compose the two clauses of a mandatory self-entry result, in print order."""
    text = " ".join(body.split()).casefold()
    if text != "destroy up to one target creature and target player mills three cards.":
        return None
    from ..rules.closed_effect_program_shapes import (
        CLOSED_EFFECT_PROGRAM_MECHANIC, ENTRY_DESTROY_MILL_TEMPLATE, grouped_entry_destroy_mill_dependencies,
    )
    from ..target_clause_binding import scope_clause_effect
    from .fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
    from .mill_templates import fixed_mill_effect_template
    from .program_composition import _composed_target_schema

    first, second = text.split(" and ", 1)
    destroy = fixed_homogeneous_target_set_effect_template(first + ".")
    mill = fixed_mill_effect_template(second)
    if destroy is None or mill is None:
        return None
    _, (removal,), creature, removal_mechanics = destroy.compiled()
    _, (milling,), player, mill_mechanics = mill.compiled()
    schema = _composed_target_schema((creature, player))
    effects = (scope_clause_effect(removal, 0), scope_clause_effect(milling, 1))
    if not grouped_entry_destroy_mill_dependencies(effects, schema):
        return None
    mechanics = tuple(dict.fromkeys((CLOSED_EFFECT_PROGRAM_MECHANIC, *removal_mechanics, *mill_mechanics)))
    return ENTRY_DESTROY_MILL_TEMPLATE, effects, schema, mechanics


def entry_permanent_result(binding, body):
    from ..rules.entry_explore import TEMPLATE as ENTRY_EXPLORE_TEMPLATE, entry_explore_condition, entry_explore_effect

    if ((binding.event.value, binding.active_zone) == ("permanent.enter.self", "battlefield")
            and binding.event_condition is None and body == binding.body
            and (result := entry_destroy_mill_result(body))):
        return result, True

    if ((binding.event.value, binding.active_zone) == ("creature.enter", "battlefield")
            and binding.event_condition == entry_explore_condition() and body.casefold() == "it explores."):
        return (ENTRY_EXPLORE_TEMPLATE, (entry_explore_effect(),), None, ("explore",)), True
    from ..rules.paid_entrant_artifact_copy import TEMPLATE, VARIANT, payment_effect
    from .optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC

    if (binding.variant == VARIANT and re.fullmatch(
        r"you may pay \{2\}\. if you do, create a token that['’]s a copy of it\. "
        r"if the token isn['’]t a creature, it becomes a 2/2 robot villain creature in addition to its other types\.",
        body, re.I,
    )):
        return (TEMPLATE, (payment_effect(),), None, (
            FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC, "cr-111-tokens", "cr-707-copying-objects",
        )), True
    from .attacking_token_results import attacking_entry_copy_result

    if copy := attacking_entry_copy_result(binding, body):
        return copy, True
    from .fixed_control_templates import entry_control_exchange_result_template

    exchange = entry_control_exchange_result_template(binding, body)
    if exchange is not None:
        return exchange, False
    from ..rules.entry_permanent_results import (
        ENTRY_ANIMATION_OPERATION, ENTRY_DESTROY_OPERATION, ENTRY_PERMANENT_RESULT_MECHANIC,
        TAPPED_ENTRY_UNTAP_OPERATION, entry_permanent_result_binding, entry_permanent_result_effect,
    )
    from ..saddle import SADDLE_OPERATION

    operation = {
        "it becomes an artifact creature until end of turn.": ENTRY_ANIMATION_OPERATION,
        "it becomes saddled until end of turn.": SADDLE_OPERATION,
        "untap it.": TAPPED_ENTRY_UNTAP_OPERATION,
        "destroy it.": ENTRY_DESTROY_OPERATION,
    }.get(body.casefold())
    if operation is None or not entry_permanent_result_binding(binding.event.value, binding.event_condition, operation):
        return None
    return ('fixed-entry-permanent-result-v1', (entry_permanent_result_effect(operation),), None,
        (ENTRY_PERMANENT_RESULT_MECHANIC,)), True


def entry_aura_reattachment_binding(material_line):
    from ..native_rules import native
    from ..rules.attachment_actions import ENTRY_AURA_REATTACHMENT_TEMPLATE, ENTRY_AURA_REATTACHMENT_VARIANT
    from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec

    body = native.native_entry_aura_reattachment_body(" ".join(material_line.split()))
    if body is None:
        return None
    return FixedPublicEventBindingSpec(event="creature.enter", variant=ENTRY_AURA_REATTACHMENT_VARIANT,
        body=body, template_id=ENTRY_AURA_REATTACHMENT_TEMPLATE, mechanic="trigger-event-normalized-zone-change")


def entry_aura_attachment_result(binding, body):
    from ..rules.attachment_actions import (
        ENTRY_AURA_REATTACHMENT_VARIANT, ENTRY_AURA_REATTACHMENT_TEMPLATE, entry_aura_reattachment_effect,
    )
    if binding.variant == ENTRY_AURA_REATTACHMENT_VARIANT and body == binding.body:
        from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

        return FixedOptionalEffectTemplate(
            ENTRY_AURA_REATTACHMENT_TEMPLATE, (entry_aura_reattachment_effect(),), None,
            (FIXED_OPTIONAL_EFFECT_MECHANIC, "cr-701-3-attach"),
        ).compiled(), True
    from ..event_counter_reference import EVENT_ENTRY_OBJECT
    from ..rules.attachment_actions import (
        CREATE_AND_OFFER_ENTRY_AURA,
        controlled_enchantment_entry,
        validate_created_entry_aura_attachment,
    )
    from .token_templates import fixed_token_creation_effect_template

    if not controlled_enchantment_entry(binding.event.value, binding.active_zone, binding.event_condition):
        return None
    match = re.fullmatch(
        r"(?P<creation>Create [^.]+)\. If that enchantment is an Aura, you may attach it to the token\.",
        body, re.I,
    )
    if match is None:
        return None
    token = fixed_token_creation_effect_template(match["creation"])
    if token is None or token.target_schema is not None:
        return None
    effect = {
        "op": CREATE_AND_OFFER_ENTRY_AURA, "schema_version": 1, "controller": "$controller",
        "aura": EVENT_ENTRY_OBJECT, "token": dict(token.effect), "token_mechanics": list(token.mechanics),
    }
    try:
        validate_created_entry_aura_attachment(effect)
    except ValueError:
        return None
    return ("create-token-then-optional-entry-aura-attachment-v1", (effect,), None, ("cr-701-3-attach",)), True


def entry_equipment_attachment_result(binding, body, *, card_name, effect_template):
    from ..rules.attachment_actions import (
        ENTRY_ATTACHMENT_EVENTS, controlled_equipment_entry, entering_equipment_attachment_effect,
        entering_equipment_target_schema, entry_equipment_attachment_effect,
    )
    from ..event_counter_reference import EVENT_ENTRY_OBJECT
    from .fixed_attachment_templates import targeted_equipment_attachment_template
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

    if binding.event.value not in ENTRY_ATTACHMENT_EVENTS or binding.active_zone != "battlefield":
        return None
    if controlled_equipment_entry(binding.event.value, binding.active_zone, binding.event_condition) and re.fullmatch(
        r"You may attach (?:it|that Equipment) to target creature you control\.", body, re.I,
    ):
        return FixedOptionalEffectTemplate(
            "optional-entering-equipment-attachment-v1", (entering_equipment_attachment_effect(),),
            entering_equipment_target_schema(), (FIXED_OPTIONAL_EFFECT_MECHANIC, "cr-701-3-attach"),
        ).compiled(), True
    targeted = re.fullmatch(r"(?P<optional>you may )?(?P<instruction>attach .+ to (?:it|that creature)\.)", body, re.I)
    if targeted is not None:
        result = targeted_equipment_attachment_template(
            targeted["instruction"], card_name=card_name, source_is_permanent=True, entry_recipient=True,
        )
        if result is not None and result[1][0]["target"] == EVENT_ENTRY_OBJECT:
            if targeted["optional"]:
                template, effects, schema, mechanics = result
                result = FixedOptionalEffectTemplate(
                    template, effects, schema, (FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics),
                ).compiled()
            return result, True
    match = re.fullmatch(r"(?P<optional>you may )?attach this Equipment to (?:it|that creature)\.", body, re.I)
    if match is None:
        return None
    targeted = effect_template("Attach this Equipment to target creature you control.", card_name=card_name)
    if targeted[1] != ({"op": "attach", "attachment_kind": "equipment",
                        "source": "$source.zone_object", "target": "$target.0"},):
        return None
    template = "fixed-entry-equipment-attachment-v1"
    effects = (entry_equipment_attachment_effect(),)
    mechanics = ("cr-701-3-attach",)
    if match["optional"]:
        compiled = FixedOptionalEffectTemplate(template, effects, None, (FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics))
        return compiled.compiled(), True
    return (template, effects, None, mechanics), True


def _optional_combat_dealer_blink_result(binding, body, *, card_name):
    from ..rules.occurrence_object_results import controlled_combat_dealer_condition

    if (
        (binding.event.value, binding.active_zone) != ("damage.dealt", "battlefield")
        or binding.event_condition != controlled_combat_dealer_condition()
        or " ".join(body.split()).casefold()
        != "you may exile it, then return it to the battlefield under its owner's control."
    ):
        return None
    from .linked_exile_return_templates import linked_exile_return_effect_template

    compiled = linked_exile_return_effect_template(
        "You may exile this creature, then return it to the battlefield under its owner's control.",
        card_name=card_name, source_is_permanent=True,
    )
    if compiled is None:
        return None
    _, (wrapper,), schema, mechanics = compiled
    exile, returning = wrapper["effects"]
    if schema is not None or exile.get("cards") != "$source.zone_object":
        return None
    owned = {**wrapper, "effects": [{**exile, "cards": OCCURRENCE_OBJECT}, returning]}
    return ("optional-combat-dealer-owner-return-v1", (owned,), None, mechanics), True


def _filtered_damage_destroy_result(binding, body):
    from ..rules.damage_permanent_recipients import (
        FILTERED_DAMAGE_DESTROY_TEMPLATE, FILTERED_DAMAGE_MECHANIC,
        damaged_creature_destroy_effect, enchanted_damage_condition,
    )

    enchanted = binding.event_condition == enchanted_damage_condition()
    expected = "destroy the other creature." if enchanted else "destroy that creature."
    if (binding.event.value != "damage.dealt" or binding.active_zone != "battlefield"
            or body != binding.body or body.casefold() != expected):
        return None
    return (
        FILTERED_DAMAGE_DESTROY_TEMPLATE, (damaged_creature_destroy_effect(),), None,
        ("destroy", FILTERED_DAMAGE_MECHANIC),
    ), True


def _combat_damage_recipient_result(binding, body):
    from ..native_rules import native
    from ..rules.damage_permanent_recipients import (
        DAMAGED_CREATURE_DESTROY_TEMPLATE, DAMAGED_CREATURE_EXILE_TEMPLATE,
        damaged_creature_counter_effect, damaged_creature_destroy_effect, damaged_creature_exile_effect,
        is_combat_damage_to_creature_by_subtype, is_source_combat_damage_to_creature,
    )

    if (body == binding.body and is_source_combat_damage_to_creature(binding.event_condition)
            and (counter := native.DamageEventBindings.damaged_creature_counter(body))):
        return ("combat-damaged-creature-counter-v1", (damaged_creature_counter_effect(counter),),
                None, ("cr-122-counters",)), True
    if (body == binding.body
            and re.fullmatch(r"destroy that creature\. (?:it|the creature) can['’]t be regenerated\.", " ".join(body.split()), re.I)
            and (is_source_combat_damage_to_creature(binding.event_condition)
                 or is_combat_damage_to_creature_by_subtype(binding.event_condition))):
        return (
            DAMAGED_CREATURE_DESTROY_TEMPLATE,
            (damaged_creature_destroy_effect(regeneration_prohibited=True),),
            None,
            ("destroy", "regeneration-prohibition"),
        ), True
    action = native.DestructionCompiler.combat_damaged_creature_immediate_action(body)
    if action and is_source_combat_damage_to_creature(binding.event_condition):
        if action == "destroy":
            return (DAMAGED_CREATURE_DESTROY_TEMPLATE, (damaged_creature_destroy_effect(),), None, ("destroy",)), True
        return (DAMAGED_CREATURE_EXILE_TEMPLATE, (damaged_creature_exile_effect(),), None, ("exile",)), True
    return None


def occurrence_object_result(binding,body,*,effect_template,card_name):
    from ..rules.opponent_mana_tap_lands import (
        OPPONENT_MANA_TAP_LANDS_TEMPLATE,
        OPPONENT_MANA_TAP_LANDS_VARIANT,
        opponent_mana_tap_lands_effect,
    )
    from ..rules.tap_state_capability_shapes import MANA_TAPPED_LAND_UNTAP_VARIANT, mana_tapped_land_untap_effect
    from ..triggered_mana_model import LAND_MANA_TAP_RETURN_VARIANT, land_mana_tap_return_effect

    if binding.variant == MANA_TAPPED_LAND_UNTAP_VARIANT and body == binding.body:
        return ("mana-tapped-land-untap-v1", (mana_tapped_land_untap_effect(),), None, ("tap-and-untap",)), True
    if binding.variant == OPPONENT_MANA_TAP_LANDS_VARIANT and body == binding.body:
        from .public_tap_state_set_templates import FIXED_PUBLIC_TAP_STATE_SET_MECHANIC

        return (
            OPPONENT_MANA_TAP_LANDS_TEMPLATE,
            (opponent_mana_tap_lands_effect(),),
            None,
            ("tap-and-untap", FIXED_PUBLIC_TAP_STATE_SET_MECHANIC),
        ), True
    if binding.variant == LAND_MANA_TAP_RETURN_VARIANT and body == binding.body:
        return ("land-mana-tap-return-v1", (land_mana_tap_return_effect(),), None, ("return-to-owner-hand",)), True
    if blink := _optional_combat_dealer_blink_result(binding, body, card_name=card_name):
        return blink
    from ..rules.optional_counter_capability_shapes import (
        RECIPIENT_DAMAGE_COUNTER_VARIANT, damage_source_counter_effect, opponent_damage_source_counter_effect,
    )

    if binding.variant in {"opponent_damage_optional_source_counters", RECIPIENT_DAMAGE_COUNTER_VARIANT}:
        from .damage_permanent_event_bindings import recipient_damage_source_counter_kind

        counter = recipient_damage_source_counter_kind(body)
        any_dealer = binding.variant == RECIPIENT_DAMAGE_COUNTER_VARIANT
        if counter == "+1/+1" or (any_dealer and counter == "charge"):
            effect = damage_source_counter_effect(counter) if any_dealer else opponent_damage_source_counter_effect()
            return (
                binding.template_id, (effect,), None,
                ("cr-122-counters", "fixed-public-event-source-counter", "scalar-effect-amount"),
            ), any_dealer
    from ..rules.occurrence_object_results import (
        DAMAGE_DEALER_RESULT_TEMPLATE, DAMAGE_DEALER_RESULT_VARIANTS, damage_dealer_result_effects,
    )

    if body == binding.body and binding.variant in DAMAGE_DEALER_RESULT_VARIANTS:
        mechanics = ("return-to-owner-hand",) if binding.variant == "damage_permanent_return" else ("destroy",)
        if binding.variant == "combat_damage_creature_destroy_token":
            mechanics = (*mechanics, "cr-111-tokens", "flying")
        return (DAMAGE_DEALER_RESULT_TEMPLATE, damage_dealer_result_effects(binding.variant), None, mechanics), True
    if binding.variant == DAMAGE_PERMANENT_VARIANT:
        from ..rules.damage_permanent_recipients import is_filtered_damage_to_creature

        if is_filtered_damage_to_creature(binding.event_condition):
            return _filtered_damage_destroy_result(binding, body)
        if result := _combat_damage_recipient_result(binding, body):
            return result
    if body == binding.body and binding.variant in {DAMAGE_PERMANENT_VARIANT, 'source_block_pair_counterpart'}:
        from ..native_rules import native

        action = native.DamageEventBindings.counterpart_next_untap_result(body)
        if action == 'tap_and_prohibit':
            reference = (
                DAMAGE_PERMANENT_OBJECT if binding.variant == DAMAGE_PERMANENT_VARIANT
                else BLOCK_COUNTERPART_OBJECT
            )
            return ('tap-event-creature-next-controller-untap-v1', (
                {'op': 'tap', 'card': reference},
                {'op': 'prohibit_next_untap', 'card': reference},
            ), None, ('tap-and-untap',)), False
        if action == 'prohibit' and binding.variant == 'source_block_pair_counterpart':
            return ('block-counterpart-next-controller-untap-v1', (
                {'op': 'prohibit_next_untap', 'card': BLOCK_COUNTERPART_OBJECT},
            ), None, ('tap-and-untap',)), False
    if binding.variant == 'source_block_pair_counterpart':
        if body.casefold().removesuffix('.') in {
            'destroy both creatures',
            'destroy that creature and this creature',
        }:
            return (
                'fixed-block-counterpart-destroy-both-v1',
                ({'op': 'destroy', 'card': '$source.zone_object'},
                 {'op': 'destroy', 'card': BLOCK_COUNTERPART_OBJECT}),
                None,
                ('destroy',),
            ), False
        moved=re.fullmatch(r"(?P<destroy>Destroy that creature\.)(?P<prohibit> It can['’]t be regenerated\.)?|(?P<bounce>Return that creature to its owner's hand\.)",body,re.I)
        if moved is not None:
            op='bounce' if moved['bounce'] else 'destroy'
            instruction={'op':op,'card':BLOCK_COUNTERPART_OBJECT}
            if moved['prohibit']:instruction['regeneration_prohibited']=True
            return ('fixed-block-counterpart-zone-result-v1',(instruction,),None,
                ('return-to-owner-hand',) if op=='bounce' else ('destroy',*(('regeneration-prohibition',) if moved['prohibit'] else ()))),False
        damage = re.fullmatch(r'this creature deals (?P<amount>[1-9][0-9]*) damage to that creature\.', body, re.I)
        if damage is not None:
            from .damage_templates import source_pronoun_damage_effect_template
            leaf = source_pronoun_damage_effect_template('It deals ' + damage['amount'] + ' damage to target creature.')
            if leaf is None:
                return None
            template, effects, schema, mechanics = leaf.compiled()
            return (template, ({**effects[0], 'target': BLOCK_COUNTERPART_OBJECT},), None,
                    tuple(mechanic for mechanic in mechanics if mechanic != 'cr-115-targets')), True
        from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
        if body == binding.body and body.casefold() == "that creature gets -1/-1 until end of turn.":
            from ..rules.node_capability_shapes import new_blocker_condition

            if binding.event.value != "creature.becomes_blocked_by" or binding.event_condition != new_blocker_condition():
                return None
            template, effects, _, mechanics = FixedSourceCharacteristicsTemplate(
                source_kind="block-counterpart", power=-1, toughness=-1).compiled()
            return (template, ({**effects[0], "card": BLOCK_COUNTERPART_OBJECT},), None, mechanics), True
        from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
        match = re.fullmatch(r'that creature gains (?P<keyword>[a-z ]+) until end of turn\.', body, re.I)
        keyword = match['keyword'].title() if match is not None else None
        if keyword not in FIXED_CHARACTERISTIC_KEYWORDS:
            return None
        template, effects, schema, mechanics = FixedSourceCharacteristicsTemplate(
            source_kind='block-counterpart', keywords=(keyword,)).compiled()
        return (template, ({**effects[0], 'card': BLOCK_COUNTERPART_OBJECT},), None, mechanics), True
    tap = binding.event.value in {'permanent.tap','permanent.untap'} and binding.variant in {'public_tap_state_transition','source_public_tap_state_transition'}
    receiving = binding.variant in RECEIVED_PERMANENT_VARIANTS and binding.event.value in {RECEIVED_DAMAGE_EVENT,RECEIVED_COMBAT_DAMAGE_EVENT,'permanent.tap'}
    if not tap and not receiving:return None
    if tap and re.fullmatch(r'its controller gets a poison counter\.',body,re.I):
        return ('poison-fixed-occurrence-controller-v1',({'op':'place_player_counters','subjects':'target','counter':'poison',
            'amount':1,'source':'$source','target':{'kind':'occurrence_controller_information','schema_version':1}},),
            None,('cr-122-counters',)),True
    match=re.fullmatch(r'Destroy (?:it|that permanent|that creature|that artifact|that land)\.(?P<prohibit> It can[\x27’]t be regenerated\.)?',body,re.I)
    if match is None:return None
    prohibit=bool(match['prohibit'])
    compiled=effect_template('Destroy target permanent.'+(" It can't be regenerated." if prohibit else ''),card_name=card_name)
    expected={'op':'destroy','card':'$target.0',**({'regeneration_prohibited':True} if prohibit else {})}
    if compiled[0] is None or len(compiled[1])!=1 or compiled[1][0]!=expected:return None
    return ('destroy-fixed-occurrence-object-v1',({**expected,'card':OCCURRENCE_OBJECT},),None,tuple(m for m in compiled[3] if m!='cr-115-targets')),True
