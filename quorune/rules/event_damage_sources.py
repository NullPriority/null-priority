from __future__ import annotations

"""Read-only dealer preparation; canonical trigger/zone/damage owners keep mutation."""

from collections.abc import Mapping
from dataclasses import replace
from .condition_schema_common import opponent_player_target_schema
from .damage_capability_shapes import damageable_target_schema
from ..native_rules import native
combat_dealer_toughness_condition = native.native_combat_dealer_condition
combat_dealer_toughness_effect = native.native_combat_dealer_effect
native_combat_dealer_is_live = native.native_combat_dealer_is_live
native_combat_dealer_life_instruction = native.native_combat_dealer_life_instruction
native_combat_dealer_matches_condition = native.native_combat_dealer_matches_condition
native_combat_dealer_matches_effect = native.native_combat_dealer_matches_effect
native_combat_dealer_occurrence = native.native_combat_dealer_occurrence
native_is_combat_dealer_creature = native.native_is_combat_dealer_creature
native_equipped_attack_assignment = native.native_equipped_attack_assignment
native_equipped_attack_damage_instruction = native.native_equipped_attack_damage_instruction
native_equipped_attacker_damage_closed = native.native_equipped_attacker_damage_closed
native_equipped_attacker_damage_effect = native.native_equipped_attacker_damage_effect
native_live_equipped_attack_scope = native.native_live_equipped_attack_scope
from ..event_damage_source_model import (EventDamageSourceReference, EventDamageSourceInformation,
    EVENT_DAMAGE_SOURCE_KIND, EVENT_DAMAGE_SOURCE_CONTEXT, EVENT_DAMAGE_SOURCE_CAPABILITY)
from ..event_counter_reference import event_object_identity
from ..received_damage_model import RECEIVED_DAMAGE_CAPABILITY, RECEIVED_DAMAGE_EVENT
from ..replacement.immutable import FrozenMap, thaw_value
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from ..creature_subtypes import canonical_creature_subtype
from ..soulbond_model import SOULBOND_CAPABILITY, SOULBOND_PARTNER_LOGICAL_ID
from ..life_gain_permission import (
    DEALT_DAMAGE_LIFE_GAIN_PROHIBITION_CAPABILITY, DEALT_DAMAGE_LIFE_GAIN_PROHIBITION_FIELD,
    has_dealt_damage_life_gain_prohibition,
)

TARGETED_RECEIVING_LIFE_PROHIBITION_BINDING = "fixed-counter-targeted-receiving-life-prohibition-v1"
_TARGETED_RECEIVING_LIFE_PROHIBITION_TEMPLATE = TARGETED_RECEIVING_LIFE_PROHIBITION_BINDING.replace(
    "fixed-counter-", "fixed-typed-effect-", 1,
)
TARGETED_RECEIVING_DAMAGE_BINDING = "fixed-counter-targeted-receiving-damage-v1"
TARGETED_RECEIVING_DAMAGE_RESULT = "targeted-receiving-damage-v1"
_TARGETED_RECEIVING_TEMPLATE = TARGETED_RECEIVING_DAMAGE_BINDING.replace("fixed-counter-", "fixed-typed-effect-", 1)
PAIRED_RECEIVING_DAMAGE_BINDING = "fixed-counter-paired-receiving-damage-v1"
PAIRED_RECEIVING_DAMAGE_RESULT = "paired-receiving-damage-v1"
_PAIRED_RECEIVING_TEMPLATE = PAIRED_RECEIVING_DAMAGE_BINDING.replace("fixed-counter-", "fixed-typed-effect-", 1)
COMMANDER_COMBAT_DAMAGE_RESULT = "commander-combat-damage-other-opponents-v1"
COMMANDER_COMBAT_DAMAGE_BINDING = "fixed-counter-" + COMMANDER_COMBAT_DAMAGE_RESULT
_COMMANDER_COMBAT_DAMAGE_TEMPLATE = "fixed-typed-effect-" + COMMANDER_COMBAT_DAMAGE_RESULT
COMMANDER_COMBAT_DAMAGE_CAPABILITY = "damage.result.commander_combat_other_opponents"
ATTACHED_COMBAT_DAMAGE_RESULT = "enchanted-creature-combat-damage-other-opponents-v1"
ATTACHED_COMBAT_DAMAGE_BINDING = "fixed-counter-" + ATTACHED_COMBAT_DAMAGE_RESULT
_ATTACHED_COMBAT_DAMAGE_TEMPLATE = "fixed-typed-effect-" + ATTACHED_COMBAT_DAMAGE_RESULT
ATTACHED_COMBAT_DAMAGE_CAPABILITY = "damage.result.enchanted_creature_combat_other_opponents"
_ATTACHED_COMBAT_DEALER = "enchanted_combat_dealer"
SELF_COMBAT_DAMAGE_RESULT = "source-combat-damage-other-opponents-v1"
SELF_COMBAT_DAMAGE_BINDING = "fixed-counter-" + SELF_COMBAT_DAMAGE_RESULT
_SELF_COMBAT_DAMAGE_TEMPLATE = "fixed-typed-effect-" + SELF_COMBAT_DAMAGE_RESULT
SELF_COMBAT_DAMAGE_CAPABILITY = "damage.result.source_combat_other_opponents"
_SELF_COMBAT_DEALER = "original_self_combat_dealer"
_ATTACHMENT_REFERENCE_CAPABILITY = "attachment.reference.current_or_lki"
COMMANDER_DAMAGE_EXCLUSION = "exclude_original_damaged_player"
BOUND_COMMANDER_DAMAGE_EXCLUSION = "_original_damaged_player"
_OTHER_DAMAGEABLE = "damageable_other_than_source"
_OPERATIONS = frozenset({'damage', 'damage_each_opponent', 'damage_fixed_set'})
GOADED_ATTACK_DAMAGE_CAPABILITY = "damage.result.goaded_declared_attacker_to_controller"
GOADED_ATTACK_FIELD = "declared_attacker_is_goaded"
GOADED_ATTACK_VARIANT = "public_attack_goaded_creature"
GOADED_ATTACK_SCOPE = "goaded_attack_event_damage"
_GOAD_CONTROLLER = {"kind": "event_dealer_controller", "schema_version": 1}


COMBAT_DEALER_TOUGHNESS_FIELD = 'combat_dealer_toughness_life'
COMBAT_DEALER_TOUGHNESS_RESULT = 'controlled-combat-dealer-toughness-life-v1'
COMBAT_DEALER_TOUGHNESS_BINDING = 'fixed-counter-' + COMBAT_DEALER_TOUGHNESS_RESULT
_COMBAT_DEALER_TOUGHNESS_TEMPLATE = 'fixed-typed-effect-' + COMBAT_DEALER_TOUGHNESS_RESULT


def _combat_dealer_toughness_capabilities(effects, target_schema, mechanic_ids):
    if (target_schema is not None or len(effects) != 1 or 'cr-119-life' not in mechanic_ids
            or not native_combat_dealer_matches_effect(thaw_value(effects[0]))):
        return ()
    return (EVENT_DAMAGE_SOURCE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, 'life.change.effect',
            'trigger.event.normalized_damage', 'trigger.effect.fixed_event', 'trigger.placement.apnap')


def _combat_dealer_toughness_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = _combat_dealer_toughness_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ('damage.dealt', 'battlefield')
            or not native_combat_dealer_matches_condition(thaw_value(program.event_condition), True)
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or 'one_or_more_event_batch' in program.coverage):
        raise ValueError('Life from a combat dealer needs its exact controlled creature and player occurrence')
    return required


def _combat_dealer_toughness(host, card, *, characteristics=None):
    from ..object_query import exact_numeric_characteristic

    data = host._effective_card_data(card) if characteristics is None else characteristics
    types, _subtypes, _supertypes = host._type_parts(str(data.get('type_line') or ''))
    return exact_numeric_characteristic(card, data, 'toughness') if native_is_combat_dealer_creature(types) else 0


def _combat_dealer_toughness_context(host, program, event, context):
    _combat_dealer_toughness_program_dependencies(program)
    info = event_damage_source_information(
        host, EventDamageSourceReference('damage.dealt'), event, context, enchanted=True,
    )
    creature = host.state.cards[info.source_snapshot.object_id]
    info = replace(info, schema_version=2, dealer_toughness=_combat_dealer_toughness(host, creature))
    return {EVENT_DAMAGE_SOURCE_CONTEXT: info.to_dict()}


def bind_combat_dealer_toughness_life(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(_combat_dealer_toughness_program_dependencies(program)) <= set(program.capability_dependencies)
            or effect not in program.effects or item.targets or item.context.get('currently_resolving') is not True):
        raise ValueError('Life from a combat dealer lost its original untargeted trigger')
    context = item.context
    info = _information(context, EventDamageSourceReference('damage.dealt'))
    if not native_combat_dealer_occurrence(dict(context), item.controller, item.kind, info.schema_version):
        raise ValueError('Life from a combat dealer requires the sealed positive combat occurrence')
    snapshot = info.source_snapshot
    dealer = host.state.cards.get(snapshot.object_id)
    toughness = info.dealer_toughness
    if dealer is not None and native_combat_dealer_is_live(
        dealer.zone, dealer.phased_out, dealer.logical_object_id, snapshot.logical_object_id,
    ):
        toughness = _combat_dealer_toughness(host, dealer)
    return native_combat_dealer_life_instruction(item.controller, toughness)


EQUIPPED_ATTACK_POWER_FIELD = "equipped_attack_power_damage"
EQUIPPED_ATTACK_POWER_CAPABILITY = "damage.result.equipped_attacker_power_to_defender"
EQUIPPED_ATTACK_POWER_RESULT = "equipped-attacker-power-to-actual-defender-v1"
EQUIPPED_ATTACK_POWER_CONDITION = {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}


def _equipped_attack_reference():
    from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec

    return AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature").to_dict()


LEGENDARY_ATTACK_TOKEN_CAPABILITY = "token.creation.conditional_equipped_legendary_attacking"
LEGENDARY_ATTACK_TOKEN_FIELD = "equipped_legendary_attack_token_version"
LEGENDARY_ATTACK_TOKEN_TEMPLATE = "equipped-attack-legendary-spirit-results-v1"


def _attack_spirit_definition():
    from ..compiler.token_templates import fixed_token_creation_effect_template

    return fixed_token_creation_effect_template("Create two tapped 1/1 white Spirit creature tokens with flying.")


def legendary_attack_token_effect():
    from .attacking_token_results import ATTACKING_TOKEN_OPERATION

    ordinary = _attack_spirit_definition().effect
    return {
        "op": ATTACKING_TOKEN_OPERATION, "player": "$controller", "quantity": ordinary["quantity"],
        "name": ordinary["name"], "characteristics": ordinary["characteristics"], "tapped": True,
        "token_entry_version": 1, LEGENDARY_ATTACK_TOKEN_FIELD: 1,
        "original_attacker": _equipped_attack_reference(),
    }


def legendary_attack_token_payload_dependencies(effect):
    from .attacking_token_results import attacking_token_result_closure

    if (FrozenMap(effect) != FrozenMap(legendary_attack_token_effect())
            or type(effect[LEGENDARY_ATTACK_TOKEN_FIELD]) is not int):
        raise ValueError("Equipped attack tokens require the original fixed Spirit definition")
    base = {key: value for key, value in effect.items() if key not in {LEGENDARY_ATTACK_TOKEN_FIELD, "original_attacker"}}
    required, mechanics = attacking_token_result_closure(base)
    return ((*required, LEGENDARY_ATTACK_TOKEN_CAPABILITY, EVENT_DAMAGE_SOURCE_CAPABILITY,
             _ATTACHMENT_REFERENCE_CAPABILITY, "trigger.event.normalized_public_action",
             "trigger.effect.fixed_event", "trigger.placement.apnap"), mechanics)


def legendary_attack_token_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(program.event_condition) != EQUIPPED_ATTACK_POWER_CONDITION
            or program.handlers or program.cost_schema is not None or program.target_schema is not None
            or program.trigger_limit is not None or len(program.effects) != 1
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Legendary Spirit attacks require the original equipped creature occurrence")
    return legendary_attack_token_payload_dependencies(program.effects[0])[0]


def bind_legendary_equipped_attack_tokens(host, item, effect):
    from .stack_damage_sources import _public_source_snapshot

    context = item.context
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(legendary_attack_token_program_dependencies(program)) <= set(program.capability_dependencies)
            or FrozenMap(effect) != FrozenMap(program.effects[0]) or item.targets
            or context.get("currently_resolving") is not True
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}):
        raise ValueError("Legendary Spirit attacks require their original trusted resolving ability")
    snapshot = _information(context, EventDamageSourceReference("creature.attacks")).source_snapshot
    attachment, _, _ = _equipped_attack_facts(context, snapshot)
    if (attachment.source.object_id != item.source_object_id
            or attachment.source.logical_object_id != context.get("source_logical_object_id")):
        raise ValueError("Legendary Spirit attacks lost their original Equipment")
    card = host.state.cards.get(snapshot.object_id)
    if (card is not None and card.zone == "battlefield" and not card.phased_out
            and card.logical_object_id == snapshot.logical_object_id):
        snapshot = _public_source_snapshot(host, card)
    if "legendary" not in snapshot.supertypes:
        return {**_attack_spirit_definition().effect, "controller": item.controller}
    return {**{key: value for key, value in effect.items()
               if key not in {LEGENDARY_ATTACK_TOKEN_FIELD, "original_attacker"}}, "player": item.controller}


def equipped_attack_power_effect():
    return native_equipped_attacker_damage_effect(_equipped_attack_reference())


def _equipped_attack_power_capabilities(effects, target_schema, mechanics):
    if (target_schema is not None or len(effects) != 1 or "cr-120-damage" not in mechanics
            or not native_equipped_attacker_damage_closed(thaw_value(effects[0]), _equipped_attack_reference())):
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    ordinary = fixed_damage_node_capabilities(
        effects=({"op": "damage", "source": "$source", "target": "$controller", "amount": 1},),
        target_schema=None, mechanic_ids=("cr-120-damage",),
    )
    return (*ordinary, EQUIPPED_ATTACK_POWER_CAPABILITY, EVENT_DAMAGE_SOURCE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY,
            _ATTACHMENT_REFERENCE_CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
            "trigger.placement.apnap") if ordinary else ()


def _equipped_attack_power_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    dependencies = _equipped_attack_power_capabilities(program.effects, program.target_schema, program.coverage)
    if (not dependencies or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(program.event_condition) != EQUIPPED_ATTACK_POWER_CONDITION
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or "one_or_more_event_batch" in program.coverage):
        raise ValueError("Equipped attack power requires the original untargeted Equipment attack trigger")
    return dependencies


def _equipped_attack_facts(context, attacker):
    from ..attack_transition_model import AttackTransitionEvent
    from ..attachment_references import SourceAttachmentSnapshot

    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    attachment = SourceAttachmentSnapshot.from_dict(context.get("source_attachment_snapshot"))
    original_recipient = native_equipped_attack_assignment(transition, context, attachment, attacker)
    return attachment, transition, original_recipient


def _read_live_equipped_attacker(host, card, transition, *, characteristics=None):
    from ..attack_transition_model import AttackRecipient, AttackRecipientKind
    from ..object_query import exact_numeric_characteristic

    data = host._effective_card_data(card) if characteristics is None else characteristics
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    power = exact_numeric_characteristic(card, data, "power") if native_is_combat_dealer_creature(types) else 0
    if host.state.phase != "combat" or host.state.turn_sequence != transition.turn_sequence or "creature" not in types:
        return power, None
    combat = host.state.combat
    current = native_live_equipped_attack_scope(combat.attackers.get(card.object_id),
                                               combat.attack_target_context.get(card.object_id, {}))
    if current is None:
        return power, None
    kind, reference, defender, logical = current
    return power, AttackRecipient(AttackRecipientKind(kind), reference, defender, logical)


def _equipped_attack_power_context(host, program, event, context):
    _equipped_attack_power_program_dependencies(program)
    info = event_damage_source_information(host, EventDamageSourceReference("creature.attacks"), event, context)
    _, _, defender = _equipped_attack_facts(context, info.source_snapshot)
    card = host.state.cards[info.source_snapshot.object_id]
    from ..object_query import exact_numeric_characteristic

    power = exact_numeric_characteristic(card, host._effective_card_data(card), "power")
    return {EVENT_DAMAGE_SOURCE_CONTEXT: replace(info, schema_version=3, dealer_power=power,
                                                attack_recipient=defender).to_dict()}


def _equipped_attack_recipient_ref(host, recipient):
    if recipient is None or recipient.defending_player not in host.active_seats:
        return None
    if recipient.kind.value == "player":
        return recipient.reference
    if recipient.kind.value != "planeswalker":
        return None
    card = host.state.cards.get(recipient.logical_object_id.rpartition("@")[0])
    if (card is None or card.ref != recipient.reference or card.logical_object_id != recipient.logical_object_id
            or card.zone != "battlefield" or card.phased_out):
        return None
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return card.ref if "planeswalker" in types else None


def bind_equipped_attack_power_damage(host, item, effect):
    from .stack_damage_sources import _public_source_snapshot

    context = item.context
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(_equipped_attack_power_program_dependencies(program)) <= set(program.capability_dependencies)
            or thaw_value(program.effects[0]) != effect or item.targets or context.get("currently_resolving") is not True
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or (item.kind == "triggered_ability_copy" and (type(context.get("copied_from_stack")) is not str
                                                          or not context["copied_from_stack"]))):
        raise ValueError("Equipped attack damage requires its original trusted resolving ability")
    info = _information(context, EventDamageSourceReference("creature.attacks"))
    source = info.source_snapshot
    attachment, transition, _ = _equipped_attack_facts(context, source)
    if (info.schema_version != 3 or attachment.source.object_id != item.source_object_id
            or attachment.source.logical_object_id != context.get("source_logical_object_id")):
        raise ValueError("Equipped attack damage has a different original Equipment or attacker")
    attacker = host.state.cards.get(source.object_id)
    power, recipient = info.dealer_power, info.attack_recipient
    if attacker is not None and native_combat_dealer_is_live(
        attacker.zone, attacker.phased_out, attacker.logical_object_id, source.logical_object_id,
    ):
        characteristic = host._effective_card_data(attacker)
        power, recipient = _read_live_equipped_attacker(host, attacker, transition, characteristics=characteristic)
        source = _public_source_snapshot(host, attacker, characteristics=characteristic)
    return native_equipped_attack_damage_instruction(
        power, source.to_dict(), source.ref, _equipped_attack_recipient_ref(host, recipient),
    )


def goaded_attack_condition():
    return {"field": GOADED_ATTACK_FIELD, "op": "eq", "value": True}


def declared_attacker_is_goaded(host, condition, context):
    from ..semantic_runtime.combat_metadata import active_goading_players

    if condition != goaded_attack_condition() or condition.get("value") is not True:
        raise ValueError("The goad query requires a declared attacker")
    identity = event_object_identity("creature.attacks", context)
    card = host.state.cards.get(identity["logical_object_id"].rpartition("@")[0])
    if (card is None or card.ref != identity["reference"] or card.logical_object_id != identity["logical_object_id"]
            or card.zone != "battlefield" or card.phased_out):
        return False
    return bool(active_goading_players(host, card))


def goaded_attack_damage_effect():
    return {"op": "damage", "source": EventDamageSourceReference("creature.attacks").to_dict(),
            "target": dict(_GOAD_CONTROLLER), "amount": 1}


def _goaded_damage_capabilities(effect, target_schema):
    target = effect.get("target")
    if (target_schema is not None or not isinstance(target, Mapping)
            or type(target.get("schema_version")) is not int or type(effect.get("amount")) is not int
            or thaw_value(effect) != goaded_attack_damage_effect()):
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    projected = {**effect, "source": "$source", "target": "$controller"}
    normal = fixed_damage_node_capabilities(
        effects=(projected,), target_schema=None, mechanic_ids=("cr-120-damage",),
    )
    return (*normal, EVENT_DAMAGE_SOURCE_CAPABILITY, GOADED_ATTACK_DAMAGE_CAPABILITY,
            "combat.goad.fixed_instruction", "trigger.event.normalized_public_action",
            "trigger.placement.apnap") if normal else ()


def commander_combat_damage_condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_is_commander", "op": "eq", "value": True},
        {"field": "source_zone", "op": "eq", "value": "battlefield"},
        {"field": "combat", "op": "eq", "value": True},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "target", "op": "ne", "value": "$source.controller"},
    ]}


def attached_combat_damage_condition():
    return {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
        {"field": "source_zone", "op": "eq", "value": "battlefield"},
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
        {"field": "combat", "op": "eq", "value": True},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "target", "op": "ne", "value": "$source.controller"},
    ]}


def self_combat_damage_condition():
    return {"all": [
        {"field": "source", "op": "eq", "value": "$source.ref"},
        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
        {"field": "source_zone", "op": "eq", "value": "battlefield"},
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
        {"field": "combat", "op": "eq", "value": True},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "target", "op": "ne", "value": "$source.controller"},
    ]}


def commander_combat_damage_effect():
    return {
        "op": "damage_each_opponent",
        "source": EventDamageSourceReference("damage.dealt").to_dict(),
        "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict(),
        COMMANDER_DAMAGE_EXCLUSION: True,
    }


def attached_combat_damage_effect():
    return {**commander_combat_damage_effect(), _ATTACHED_COMBAT_DEALER: True}


def self_combat_damage_effect():
    return {**commander_combat_damage_effect(), _SELF_COMBAT_DEALER: True}


def _dealt_combat_damage_capabilities(target_schema, mechanic_ids):
    if target_schema is not None:
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    base = fixed_damage_node_capabilities(
        effects=({"op": "damage_each_opponent", "source": "$source", "amount": 1},),
        target_schema=None, mechanic_ids=mechanic_ids,
    )
    return (*base, EVENT_DAMAGE_SOURCE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY) if base else ()


def _commander_combat_damage_capabilities(effect, target_schema, mechanic_ids):
    if (effect.get(COMMANDER_DAMAGE_EXCLUSION) is not True
            or thaw_value(effect) != commander_combat_damage_effect()):
        return ()
    base = _dealt_combat_damage_capabilities(target_schema, mechanic_ids)
    return (*base, COMMANDER_COMBAT_DAMAGE_CAPABILITY) if base else ()


def _attached_combat_damage_capabilities(effect, target_schema, mechanic_ids):
    if (effect.get(_ATTACHED_COMBAT_DEALER) is not True
            or effect.get(COMMANDER_DAMAGE_EXCLUSION) is not True
            or thaw_value(effect) != attached_combat_damage_effect()):
        return ()
    base = _dealt_combat_damage_capabilities(target_schema, mechanic_ids)
    return (*base, _ATTACHMENT_REFERENCE_CAPABILITY, ATTACHED_COMBAT_DAMAGE_CAPABILITY) if base else ()


def _self_combat_damage_capabilities(effect, target_schema, mechanic_ids):
    if (effect.get(_SELF_COMBAT_DEALER) is not True or effect.get(COMMANDER_DAMAGE_EXCLUSION) is not True
            or thaw_value(effect) != self_combat_damage_effect()):
        return ()
    base = _dealt_combat_damage_capabilities(target_schema, mechanic_ids)
    return (*base, SELF_COMBAT_DAMAGE_CAPABILITY) if base else ()


def _other_opponents_combat_damage_effect(enchanted, self_creature):
    if self_creature:
        return self_combat_damage_effect()
    return attached_combat_damage_effect() if enchanted else commander_combat_damage_effect()


def paired_receiving_damage_condition():
    identity = "target_logical_object_id"
    return {"all": [
        {"field": "target_kind", "op": "eq", "value": "permanent"},
        {"any": [
            {"field": identity, "op": "eq", "value": "$source.logical_object_id"},
            {"field": identity, "op": "eq", "value": SOULBOND_PARTNER_LOGICAL_ID},
        ]},
    ]}


def paired_receiving_damage_effect():
    return {**targeted_receiving_damage_effect(), "source": "$source"}


def paired_receiving_damage_target():
    return opponent_player_target_schema()


def paired_receiving_damage_capabilities(effects, target_schema, mechanic_ids):
    if (
        thaw_value(tuple(effects)) != [paired_receiving_damage_effect()]
        or thaw_value(target_schema) != paired_receiving_damage_target()
    ):
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    projected = {**paired_receiving_damage_effect(), "amount": 1}
    base = fixed_damage_node_capabilities(effects=(projected,), target_schema=target_schema, mechanic_ids=mechanic_ids)
    if not base:
        return ()
    return tuple(sorted({
        *base, SOULBOND_CAPABILITY, RECEIVED_DAMAGE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "target.revalidate_resolution",
    }))


def targeted_receiving_damage_condition(excluded_subtype):
    if excluded_subtype is None:
        qualifier = (
            {"field": "target", "op": "eq", "value": "$source.ref"},
            {"field": "target_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
        )
    else:
        qualifier = (
            {"field": "target_controller", "op": "eq", "value": "$source.controller"},
            {"field": "target_subtypes", "op": "contains_any", "value": [excluded_subtype]},
        )
    return {"all": [{"field": "target_kind", "op": "eq", "value": "permanent"}, *qualifier]}


def targeted_receiving_damage_effect():
    return {
        "op": "damage",
        "source": EventDamageSourceReference(RECEIVED_DAMAGE_EVENT).to_dict(),
        "target": "$target.0",
        "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict(),
    }


def controlled_permanent_receiving_damage_condition():
    return {"all": [
        {"field": "target_kind", "op": "eq", "value": "permanent"},
        {"field": "target_controller", "op": "eq", "value": "$source.controller"},
    ]}


def targeted_receiving_life_prohibition_effect():
    return {**targeted_receiving_damage_effect(), DEALT_DAMAGE_LIFE_GAIN_PROHIBITION_FIELD: 1}


def _targeted_receiving_result(scope, prohibit_life):
    if prohibit_life:
        if scope != ("source", None):
            raise ValueError("A dealt-damage life prohibition requires the original source and any other target")
        return targeted_receiving_life_prohibition_effect()
    return targeted_receiving_damage_effect()


def _damageable_target_schema():
    return damageable_target_schema()


def controlled_permanent_receiving_damage_result():
    effect = {**targeted_receiving_damage_effect(), "source": "$source"}
    return (effect,), _damageable_target_schema()


def targeted_receiving_damage_target(excluded_subtype):
    schema = _damageable_target_schema()
    if excluded_subtype is None:
        schema["predicate"] = _OTHER_DAMAGEABLE
    else:
        schema["subtypes_none"] = [excluded_subtype]
    return schema


def _targeted_receiving_target_scope(target_schema):
    """Distinguish an original-incarnation exclusion from one subtype exclusion."""
    schema = thaw_value(target_schema)
    if not isinstance(schema, Mapping) or type(schema.get("count")) is not int:
        return None
    if schema == targeted_receiving_damage_target(None):
        return ("source", None)
    subtypes = schema.get("subtypes_none")
    if isinstance(subtypes, list) and len(subtypes) == 1 and type(subtypes[0]) is str:
        subtype = canonical_creature_subtype(subtypes[0])
        if subtype is not None and schema == targeted_receiving_damage_target(subtype):
            return ("subtype", subtype)
    return None


def _permanent_received_condition(condition):
    if not isinstance(condition, Mapping):
        return False
    if condition.get('field') == 'target_kind' and condition.get('op') == 'eq' and condition.get('value') == 'permanent':
        return True
    return any(_permanent_received_condition(child) for child in condition.get('all', ()))


def event_damage_leaves(value):
    if isinstance(value, Mapping):
        source = value.get('source')
        if isinstance(source, Mapping) and (value.get('op') in _OPERATIONS or source.get('kind') == EVENT_DAMAGE_SOURCE_KIND):
            if value.get('op') not in _OPERATIONS:
                raise ValueError('Event damage source belongs to a damage instruction')
            EventDamageSourceReference.from_dict(source)
            yield value
        for child in value.values():
            yield from event_damage_leaves(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from event_damage_leaves(child)


def event_damage_source_node_capabilities(*, effects, target_schema, mechanic_ids):
    from .declared_attacks_damage import node_capabilities as attack_recipient_damage_capabilities

    if required := attack_recipient_damage_capabilities(effects, target_schema, mechanic_ids):
        return required
    if any(isinstance(effect, Mapping) and EQUIPPED_ATTACK_POWER_FIELD in effect for effect in effects):
        return _equipped_attack_power_capabilities(effects, target_schema, mechanic_ids)
    if any(isinstance(effect, Mapping) and COMBAT_DEALER_TOUGHNESS_FIELD in effect for effect in effects):
        return _combat_dealer_toughness_capabilities(effects, target_schema, mechanic_ids)
    if len(effects) != 1 or not isinstance(effects[0], Mapping) or not isinstance(effects[0].get('source'), Mapping):
        return ()
    effect = effects[0]
    try:
        reference = EventDamageSourceReference.from_dict(effect['source'])
        if reference.event == "damage.dealt":
            if _SELF_COMBAT_DEALER in effect:
                return _self_combat_damage_capabilities(effect, target_schema, mechanic_ids)
            capabilities = (_attached_combat_damage_capabilities if _ATTACHED_COMBAT_DEALER in effect
                            else _commander_combat_damage_capabilities)
            return capabilities(effect, target_schema, mechanic_ids)
        if effect.get("target") == _GOAD_CONTROLLER:
            return _goaded_damage_capabilities(effect, target_schema)
        if effect.get('op') not in _OPERATIONS:
            return ()
        prohibit_life = has_dealt_damage_life_gain_prohibition(effect)
        amount = effect.get('amount')
        if isinstance(amount, Mapping):
            from .qualified_entry_effects import entry_subtype_damage_capabilities
            if entry := entry_subtype_damage_capabilities(effect, target_schema):
                return entry
            scalar = ScalarEffectAmountSpec.from_dict(amount)
            if scalar.origin is not ScalarAmountOrigin.EVENT_AMOUNT or reference.event not in {'damage.received', 'combat.damage.received'}:
                return ()
            amount = 1
        if type(amount) is not int or amount <= 0:
            return ()
    except (TypeError, ValueError):
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    scope = _targeted_receiving_target_scope(target_schema)
    if scope is not None or prohibit_life:
        try:
            if thaw_value(effect) != _targeted_receiving_result(scope, prohibit_life):
                return ()
        except ValueError:
            return ()
        target_schema = _damageable_target_schema()
    projected = {key: value for key, value in effect.items() if key != DEALT_DAMAGE_LIFE_GAIN_PROHIBITION_FIELD}
    projected.update(source='$source', amount=amount)
    base = fixed_damage_node_capabilities(effects=(projected,), target_schema=target_schema, mechanic_ids=mechanic_ids)
    if not base:
        return ()
    receiving = (
        RECEIVED_DAMAGE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "target.revalidate_resolution",
    ) if scope is not None else ()
    permission = (DEALT_DAMAGE_LIFE_GAIN_PROHIBITION_CAPABILITY, "life.change.effect") if prohibit_life else ()
    return tuple(sorted({*base, EVENT_DAMAGE_SOURCE_CAPABILITY, *receiving, *permission}))


def _validate_targeted_receiving_damage_program(program, effects, condition, target_schema):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if (
        thaw_value(program.effects) != thaw_value(effects)
        or program.event != RECEIVED_DAMAGE_EVENT or program.active_zone != "battlefield"
        or program.cost_schema is not None or program.handlers
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or thaw_value(program.event_condition) != condition
        or thaw_value(program.target_schema) != target_schema
    ):
        raise ValueError("Targeted receiving damage requires its original recipient, dealer, amount, and target")


def _controlled_permanent_receiving_damage_dependencies(program):
    from .damage_capability_shapes import fixed_damage_node_capabilities

    effects, target_schema = controlled_permanent_receiving_damage_result()
    _validate_targeted_receiving_damage_program(
        program, effects, controlled_permanent_receiving_damage_condition(), target_schema,
    )
    ordinary_damage = fixed_damage_node_capabilities(
        effects=({**effects[0], "amount": 1},), target_schema=target_schema,
        mechanic_ids=("cr-115-targets", "cr-120-damage"),
    )
    return (*ordinary_damage, RECEIVED_DAMAGE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY)


def _goaded_attack_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(program.event_condition) != goaded_attack_condition()
            or program.event_condition.get("value") is not True
            or len(program.effects) != 1 or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Goaded damage needs its original declared attacker and controller")
    from .temporary_declaration_restrictions import ATTACK_TEMPLATE, controlled_goad_dependencies
    if program.provenance.get("template_id") == ATTACK_TEMPLATE and GOADED_ATTACK_DAMAGE_CAPABILITY not in program.capability_dependencies:
        return controlled_goad_dependencies(program)
    required = _goaded_damage_capabilities(program.effects[0], program.target_schema)
    if not required:
        raise ValueError("Goaded damage requires its original fixed result")
    return required


def event_damage_source_runtime_dependencies(program):
    from .declared_attacks_damage import program_dependencies as attack_recipient_damage_dependencies

    if required := attack_recipient_damage_dependencies(program):
        return required
    from .effect_shape_walkers import contains_nested_key
    from .qualified_entry_effects import entry_subtype_damage_program_dependencies

    if (LEGENDARY_ATTACK_TOKEN_CAPABILITY in program.capability_dependencies
            or contains_nested_key((program.effects, program.handlers), LEGENDARY_ATTACK_TOKEN_FIELD)):
        return legendary_attack_token_program_dependencies(program)
    if (EQUIPPED_ATTACK_POWER_CAPABILITY in program.capability_dependencies
            or contains_nested_key((program.effects, program.handlers), EQUIPPED_ATTACK_POWER_FIELD)):
        return _equipped_attack_power_program_dependencies(program)
    if (contains_nested_key((program.effects, program.handlers), COMBAT_DEALER_TOUGHNESS_FIELD)
            or getattr(program, 'provenance', {}).get('template_id') == _COMBAT_DEALER_TOUGHNESS_TEMPLATE):
        return _combat_dealer_toughness_program_dependencies(program)

    leaves = tuple(event_damage_leaves(program.effects))
    if (GOADED_ATTACK_DAMAGE_CAPABILITY in program.capability_dependencies
            or any(leaf.get("target") == _GOAD_CONTROLLER for leaf in leaves)
            or thaw_value(program.event_condition) == goaded_attack_condition()):
        return _goaded_attack_dependencies(program)
    raw_template = str(getattr(program, "provenance", {}).get("template_id", ""))
    templates = raw_template.split("+")
    enchanted = (_ATTACHED_COMBAT_DAMAGE_TEMPLATE in templates
                 or contains_nested_key(program.effects, _ATTACHED_COMBAT_DEALER)
                 or ATTACHED_COMBAT_DAMAGE_CAPABILITY in program.capability_dependencies)
    self_creature = (_SELF_COMBAT_DAMAGE_TEMPLATE in templates
                     or contains_nested_key(program.effects, _SELF_COMBAT_DEALER)
                     or SELF_COMBAT_DAMAGE_CAPABILITY in program.capability_dependencies)
    if (enchanted or self_creature or _COMMANDER_COMBAT_DAMAGE_TEMPLATE in templates
            or contains_nested_key(program.effects, COMMANDER_DAMAGE_EXCLUSION)
            or contains_nested_key(program.effects, BOUND_COMMANDER_DAMAGE_EXCLUSION)
            or any(leaf["source"]["event"] == "damage.dealt" for leaf in leaves)):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        condition = attached_combat_damage_condition() if enchanted else commander_combat_damage_condition()
        if self_creature:
            condition = self_combat_damage_condition()
        if ((enchanted and self_creature)
                or thaw_value(program.effects) != [_other_opponents_combat_damage_effect(enchanted, self_creature)]
                or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
                or thaw_value(program.event_condition) != condition
                or program.target_schema is not None or program.cost_schema is not None
                or program.handlers or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Other-opponent damage requires the original dealer, damaged player and committed amount")
        required = event_damage_source_node_capabilities(
            effects=leaves, target_schema=None, mechanic_ids=("cr-120-damage",),
        )
        if not required:
            raise ValueError("Other-opponent damage requires its closed damage instruction")
        return required
    prohibit_life = _TARGETED_RECEIVING_LIFE_PROHIBITION_TEMPLATE in templates
    if not prohibit_life and contains_nested_key(program.effects, DEALT_DAMAGE_LIFE_GAIN_PROHIBITION_FIELD):
        raise ValueError("A dealt-damage life prohibition requires its closed receiving trigger")
    if _PAIRED_RECEIVING_TEMPLATE in templates or (
        thaw_value(program.event_condition) == paired_receiving_damage_condition()
    ):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        required = paired_receiving_damage_capabilities(program.effects, program.target_schema, program.coverage)
        if (
            not required or program.event != RECEIVED_DAMAGE_EVENT or program.active_zone != "battlefield"
            or thaw_value(program.event_condition) != paired_receiving_damage_condition()
            or program.cost_schema is not None or program.handlers
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        ):
            raise ValueError("Paired receiving damage requires its original source, pair and opponent target")
        return required
    targeted_template = prohibit_life or _TARGETED_RECEIVING_TEMPLATE in templates
    if not leaves:
        entry_subtype_damage_program_dependencies(program, leaves)
        if prohibit_life:
            raise ValueError("A dealt-damage life prohibition requires its original event dealer")
        return _controlled_permanent_receiving_damage_dependencies(program) if targeted_template else ()
    scope = _targeted_receiving_target_scope(program.target_schema)
    if targeted_template or scope is not None:
        if scope is None:
            raise ValueError("A receiving event dealer requires its closed target exclusion")
        _validate_targeted_receiving_damage_program(
            program, (_targeted_receiving_result(scope, prohibit_life),),
            targeted_receiving_damage_condition(scope[1]), targeted_receiving_damage_target(scope[1]),
        )
    if len(leaves) != 1 or program.active_zone != 'battlefield':
        raise ValueError('Event dealer requires one battlefield-triggered damage instruction')
    effect = leaves[0];reference = EventDamageSourceReference.from_dict(effect['source'])
    if program.event != reference.event or 'event_subscriptions' in (program.event_condition or {}):
        raise ValueError('Event dealer and its unique normalized subscription must agree')
    if reference.event in {'damage.received', 'combat.damage.received'} and not _permanent_received_condition(program.event_condition):
        raise ValueError('A receiving dealer requires the permanent-recipient subscription')
    required = event_damage_source_node_capabilities(effects=(effect,), target_schema=program.target_schema,
        mechanic_ids=('cr-120-damage', *(('cr-115-targets',) if program.target_schema is not None else ())))
    if not required:
        raise ValueError('Event dealer damage result is outside its closed owner')
    return (*required, *entry_subtype_damage_program_dependencies(program, leaves))


def is_closed_combat_damage_other_opponents_program(program):
    capability = {
        _COMMANDER_COMBAT_DAMAGE_TEMPLATE: COMMANDER_COMBAT_DAMAGE_CAPABILITY,
        _ATTACHED_COMBAT_DAMAGE_TEMPLATE: ATTACHED_COMBAT_DAMAGE_CAPABILITY,
        _SELF_COMBAT_DAMAGE_TEMPLATE: SELF_COMBAT_DAMAGE_CAPABILITY,
    }.get(str(program.provenance.get("template_id", "")))
    if capability is None:
        return False
    try:
        required = set(event_damage_source_runtime_dependencies(program))
    except (TypeError, ValueError):
        return False
    return capability in required and required.issubset(program.capability_dependencies)


def _information(context, reference):
    info = EventDamageSourceInformation.from_dict(context.get(EVENT_DAMAGE_SOURCE_CONTEXT))
    if context.get('event') != reference.event or info.event != reference.event:
        raise ValueError('Event damage source lost its proved occurrence')
    if (info.received_amount is not None and (context.get('event_id') != info.event_id
            or type(context.get('amount')) is not int or context['amount'] != info.received_amount)):
        raise ValueError('Event damage source lost its sealed received amount or transaction')
    if info.dealt_amount is not None:
        snapshot = info.source_snapshot
        if (context.get("event_id") != info.event_id
                or type(context.get("amount")) is not int or context["amount"] != info.dealt_amount
                or context.get("target") != info.damaged_player or context.get("player") != info.damaged_player
                or context.get("card") != snapshot.ref or context.get("source_object_id") != snapshot.object_id
                or context.get("source_identity_key") != f"{snapshot.logical_object_id}|battlefield"):
            raise ValueError("Event damage dealer lost its sealed incarnation, amount, player or transaction")
        return info
    identity = event_object_identity(reference.event, context)
    if (info.source_snapshot.ref != identity['reference']
            or info.source_snapshot.logical_object_id != identity['logical_object_id']):
        raise ValueError('Event damage source information names another incarnation')
    return info


def event_damage_source_context(host, program, event, context):
    if any(effect.get("amount") == "original_attacker_power" for effect in program.effects):
        from .turn_retained_resolution_mana import ATTACKER_POWER, program_dependencies
        from ..attack_transition_model import AttackTransitionEvent

        if ATTACKER_POWER not in program_dependencies(program):
            raise ValueError("Original attacker mana lost its trigger")
        info = event_damage_source_information(host, EventDamageSourceReference("creature.attacks"), event, context)
        snapshot = info.source_snapshot
        transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
        if snapshot.logical_object_id != context.get("source_logical_object_id"):
            if context.get("source_attachment_snapshot") is None:
                raise ValueError("Original attacker is neither source nor equipped creature")
            _equipped_attack_facts(context, snapshot)
        power, recipient = _read_live_equipped_attacker(host, host.state.cards[snapshot.object_id], transition)
        return {EVENT_DAMAGE_SOURCE_CONTEXT: replace(info, schema_version=3, dealer_power=power,
                                                    attack_recipient=recipient).to_dict(),
                "original_attacker_mana": True}
    leaves = tuple(event_damage_leaves(program.effects))
    if not leaves:
        if any(LEGENDARY_ATTACK_TOKEN_FIELD in effect for effect in program.effects):
            legendary_attack_token_program_dependencies(program)
            info = event_damage_source_information(host, EventDamageSourceReference("creature.attacks"), event, context)
            _equipped_attack_facts(context, info.source_snapshot)
            return {EVENT_DAMAGE_SOURCE_CONTEXT: info.to_dict(), LEGENDARY_ATTACK_TOKEN_FIELD: 1}
        if any(EQUIPPED_ATTACK_POWER_FIELD in effect for effect in program.effects):
            return _equipped_attack_power_context(host, program, event, context)
        if any(COMBAT_DEALER_TOUGHNESS_FIELD in effect for effect in program.effects):
            return _combat_dealer_toughness_context(host, program, event, context)
        return {}
    event_damage_source_runtime_dependencies(program)
    reference = EventDamageSourceReference.from_dict(leaves[0]['source'])
    info = event_damage_source_information(
        host, reference, event, context,
        enchanted=leaves[0].get(_ATTACHED_COMBAT_DEALER) is True,
        self_creature=leaves[0].get(_SELF_COMBAT_DEALER) is True,
    )
    retained = {EVENT_DAMAGE_SOURCE_CONTEXT: info.to_dict()}
    if GOADED_ATTACK_DAMAGE_CAPABILITY in program.capability_dependencies:
        retained[GOADED_ATTACK_SCOPE] = True
    return retained


def event_damage_source_information(host, reference, event, context, *, enchanted=False, self_creature=False):
    """Seal the already authorized occurrence's exact live battlefield source."""
    if event != reference.event:
        raise ValueError('Event damage source was queued by another event')
    identity = event_object_identity(event, context)
    object_id = identity['logical_object_id'].rpartition('@')[0]
    card = host.state.cards.get(object_id)
    if (card is None or card.ref != identity['reference'] or card.logical_object_id != identity['logical_object_id']
            or card.zone != 'battlefield' or card.phased_out):
        raise ValueError('Event damage dealer is unavailable at its occurrence')
    from .stack_damage_sources import _public_source_snapshot
    if event == "damage.dealt":
        player = context.get("player")
        dealer_matches = ("creature" in (context.get("source_types") or ()) if enchanted or self_creature
                          else context.get("source_is_commander") is True)
        if (context.get("target_kind") != "player" or player not in host.active_seats
                or context.get("target") != player or context.get("combat") is not True or not dealer_matches):
            raise ValueError("Event damage dealer requires its committed combat damage to a player")
        return EventDamageSourceInformation(event, _public_source_snapshot(host, card),
            event_id=context.get("event_id"), dealt_amount=context.get("amount"), damaged_player=player)
    received = event in {'damage.received', 'combat.damage.received'}
    return EventDamageSourceInformation(event, _public_source_snapshot(host, card),
        event_id=context.get('event_id') if received else None,
        received_amount=context.get('amount') if received else None)


def bind_event_damage_source(host, effect, item):
    if not isinstance(effect.get('source'), Mapping):
        return {}
    reference = EventDamageSourceReference.from_dict(effect['source'])
    info = _information(item.context, reference);snapshot = info.source_snapshot
    card = host.state.cards.get(snapshot.object_id)
    if (card is not None and card.logical_object_id == snapshot.logical_object_id
            and card.zone == 'battlefield' and not card.phased_out):
        from .stack_damage_sources import _public_source_snapshot
        snapshot = _public_source_snapshot(host, card)
    bound = {'source': snapshot.ref, 'source_snapshot': snapshot.to_dict()}
    if effect.get("target") == _GOAD_CONTROLLER:
        if item.context.get(GOADED_ATTACK_SCOPE) is not True or thaw_value(effect) != goaded_attack_damage_effect():
            raise ValueError("The controller damage requires its original goaded attack result")
        bound["target"] = snapshot.controller
    if reference.event == "damage.dealt":
        enchanted = effect.get(_ATTACHED_COMBAT_DEALER) is True
        self_creature = effect.get(_SELF_COMBAT_DEALER) is True
        if (effect.get(COMMANDER_DAMAGE_EXCLUSION) is not True
                or thaw_value(effect) != _other_opponents_combat_damage_effect(enchanted, self_creature)):
            raise ValueError("Original opponent exclusion requires the exact damage result")
        bound.update(amount=info.dealt_amount, **{BOUND_COMMANDER_DAMAGE_EXCLUSION: info.damaged_player})
    return bound


def event_damage_departure_updates(host, frames, departing, *, phase_out=False):
    from .stack_damage_sources import _public_source_snapshot
    updates = {}
    for item in frames:
        context = item.get('context', {})
        if EVENT_DAMAGE_SOURCE_CONTEXT not in context:
            continue
        raw = context[EVENT_DAMAGE_SOURCE_CONTEXT]
        if (phase_out and (not isinstance(raw, Mapping)
                or raw.get("event") != "damage.dealt" and raw.get("schema_version") != 3)
                and context.get(GOADED_ATTACK_SCOPE) is not True
                and context.get(LEGENDARY_ATTACK_TOKEN_FIELD) != 1):
            continue
        info = EventDamageSourceInformation.from_dict(raw)
        _information(context, EventDamageSourceReference(info.event))
        snapshot = info.source_snapshot
        card = departing.get((snapshot.object_id, snapshot.logical_object_id))
        if card is not None:
            if info.schema_version == 2:
                characteristics = host._effective_card_data(card)
                updated = _public_source_snapshot(host, card, characteristics=characteristics)
                info = replace(info, source_snapshot=updated,
                               dealer_toughness=_combat_dealer_toughness(host, card, characteristics=characteristics))
            elif info.schema_version == 3:
                if context.get("original_attacker_mana") is True:
                    from ..attack_transition_model import AttackTransitionEvent

                    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
                else:
                    _, transition, _ = _equipped_attack_facts(context, snapshot)
                characteristics = host._effective_card_data(card)
                updated = _public_source_snapshot(host, card, characteristics=characteristics)
                power, recipient = _read_live_equipped_attacker(host, card, transition, characteristics=characteristics)
                info = replace(info, source_snapshot=updated, dealer_power=power, attack_recipient=recipient)
            else:
                info = replace(info, source_snapshot=_public_source_snapshot(host, card))
            updates[item['ref']] = info.to_dict()
    return updates
