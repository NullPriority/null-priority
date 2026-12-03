from __future__ import annotations

"""Read-only dealer preparation; canonical trigger/zone/damage owners keep mutation."""

from collections.abc import Mapping
from dataclasses import replace
from ..event_damage_source_model import (EventDamageSourceReference, EventDamageSourceInformation,
    EVENT_DAMAGE_SOURCE_KIND, EVENT_DAMAGE_SOURCE_CONTEXT, EVENT_DAMAGE_SOURCE_CAPABILITY)
from ..event_counter_reference import event_object_identity
from ..received_damage_model import RECEIVED_DAMAGE_CAPABILITY, RECEIVED_DAMAGE_EVENT
from ..replacement.immutable import thaw_value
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
SOURCE_COMBAT_DAMAGE_RESULT = "source-combat-damage-other-opponents-v1"
_SOURCE_COMBAT_DAMAGE_TEMPLATE = "fixed-typed-effect-source-combat-damage-opponent-trigger-v1"
_SOURCE_COMBAT_DEALER = "source_combat_dealer"
_ATTACHED_COMBAT_DEALER = "enchanted_combat_dealer"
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


COMBAT_DEALER_TOUGHNESS_FIELD = "combat_dealer_toughness_life"
COMBAT_DEALER_TOUGHNESS_RESULT = "controlled-combat-dealer-toughness-life-v1"
COMBAT_DEALER_TOUGHNESS_BINDING = "fixed-counter-" + COMBAT_DEALER_TOUGHNESS_RESULT
_COMBAT_DEALER_TOUGHNESS_TEMPLATE = "fixed-typed-effect-" + COMBAT_DEALER_TOUGHNESS_RESULT


def combat_dealer_toughness_condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_zone", "op": "eq", "value": "battlefield"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
    ]}


def combat_dealer_toughness_effect():
    return {"op": "life", "player": "$controller", COMBAT_DEALER_TOUGHNESS_FIELD: 1}


def _combat_dealer_toughness_capabilities(effects, target_schema, mechanic_ids):
    if (target_schema is not None or len(effects) != 1 or "cr-119-life" not in mechanic_ids
            or type(effects[0].get(COMBAT_DEALER_TOUGHNESS_FIELD)) is not int
            or thaw_value(effects[0]) != combat_dealer_toughness_effect()):
        return ()
    return (EVENT_DAMAGE_SOURCE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "life.change.effect",
            "trigger.event.normalized_damage",
            "trigger.effect.fixed_event", "trigger.placement.apnap")


def _combat_dealer_toughness_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = _combat_dealer_toughness_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or thaw_value(program.event_condition) != combat_dealer_toughness_condition()
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Life from a combat dealer needs its exact controlled creature and player occurrence")
    return required


def _combat_dealer_toughness(host, card, *, characteristics=None):
    from ..object_query import exact_numeric_characteristic

    data = host._effective_card_data(card) if characteristics is None else characteristics
    types, _subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
    return exact_numeric_characteristic(card, data, "toughness") if "creature" in types else 0


def _combat_dealer_toughness_context(host, program, event, context):
    _combat_dealer_toughness_program_dependencies(program)
    # The shared attached-dealer lookup already requires an exact battlefield creature.
    info = event_damage_source_information(host, EventDamageSourceReference("damage.dealt"), event, context,
                                           enchanted=True)
    card = host.state.cards[info.source_snapshot.object_id]
    info = replace(info, schema_version=2, dealer_toughness=_combat_dealer_toughness(host, card))
    return {EVENT_DAMAGE_SOURCE_CONTEXT: info.to_dict()}


def bind_combat_dealer_toughness_life(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not _combat_dealer_toughness_program_dependencies(program)
            or effect not in program.effects or item.targets or item.kind not in {"triggered_ability", "triggered_ability_copy"}):
        raise ValueError("Life from a combat dealer lost its original untargeted trigger")
    context = item.context
    # The stack source is the observer. The damage receipt carries the dealer incarnation.
    info = _information(context, EventDamageSourceReference("damage.dealt"))
    snapshot = info.source_snapshot
    if (info.schema_version != 2 or context.get("combat") is not True or context.get("target_kind") != "player"
            or context.get("source_zone") != "battlefield" or "creature" not in (context.get("source_types") or ())
            or item.kind == "triggered_ability" and context.get("source_controller") != item.controller):
        raise ValueError("Life from a combat dealer requires the sealed positive combat occurrence")
    card = host.state.cards.get(snapshot.object_id)
    if (card is not None and card.zone == "battlefield" and not card.phased_out
            and card.logical_object_id == snapshot.logical_object_id):
        toughness = _combat_dealer_toughness(host, card)
    else:
        toughness = info.dealer_toughness
    return {"op": "life", "player": item.controller, "delta": toughness} if toughness > 0 else None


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


def source_combat_damage_condition():
    return {"all": [
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "target", "op": "ne", "value": "$source.controller"},
        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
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


def source_combat_damage_effect():
    return {**commander_combat_damage_effect(), _SOURCE_COMBAT_DEALER: True}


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


def _other_opponents_combat_damage_effect(enchanted, *, source_scoped=False):
    if source_scoped:
        return source_combat_damage_effect()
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
    return {"zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1}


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
    return {
        "zones": ["player", "battlefield"],
        "categories": ["player", "permanent"],
        "predicate": "damageable",
        "count": 1,
    }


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
    if any(isinstance(effect, Mapping) and COMBAT_DEALER_TOUGHNESS_FIELD in effect for effect in effects):
        return _combat_dealer_toughness_capabilities(effects, target_schema, mechanic_ids)
    if len(effects) != 1 or not isinstance(effects[0], Mapping) or not isinstance(effects[0].get('source'), Mapping):
        return ()
    effect = effects[0]
    try:
        reference = EventDamageSourceReference.from_dict(effect['source'])
        if reference.event == "damage.dealt":
            if _SOURCE_COMBAT_DEALER in effect:
                if (effect[_SOURCE_COMBAT_DEALER] is not True
                        or effect.get(COMMANDER_DAMAGE_EXCLUSION) is not True
                        or thaw_value(effect) != source_combat_damage_effect()):
                    return ()
                return _dealt_combat_damage_capabilities(target_schema, mechanic_ids)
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


def event_damage_source_runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    from .qualified_entry_effects import entry_subtype_damage_program_dependencies

    if (contains_nested_key((program.effects, program.handlers), COMBAT_DEALER_TOUGHNESS_FIELD)
            or str(getattr(program, "provenance", {}).get("template_id", "")) == _COMBAT_DEALER_TOUGHNESS_TEMPLATE):
        return _combat_dealer_toughness_program_dependencies(program)
    leaves = tuple(event_damage_leaves(program.effects))
    if (GOADED_ATTACK_DAMAGE_CAPABILITY in program.capability_dependencies
            or any(leaf.get("target") == _GOAD_CONTROLLER for leaf in leaves)
            or thaw_value(program.event_condition) == goaded_attack_condition()):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or thaw_value(program.event_condition) != goaded_attack_condition()
                or program.event_condition.get("value") is not True
                or len(program.effects) != 1 or program.cost_schema is not None or program.handlers
                or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Goaded damage needs its original declared attacker and controller")
        required = _goaded_damage_capabilities(program.effects[0], program.target_schema)
        if not required:
            raise ValueError("Goaded damage requires its original fixed result")
        return required
    raw_template = str(getattr(program, "provenance", {}).get("template_id", ""))
    templates = raw_template.split("+")
    enchanted = (_ATTACHED_COMBAT_DAMAGE_TEMPLATE in templates
                 or contains_nested_key(program.effects, _ATTACHED_COMBAT_DEALER)
                 or ATTACHED_COMBAT_DAMAGE_CAPABILITY in program.capability_dependencies)
    source_scoped = contains_nested_key(program.effects, _SOURCE_COMBAT_DEALER)
    if (source_scoped or enchanted or _COMMANDER_COMBAT_DAMAGE_TEMPLATE in templates
            or contains_nested_key(program.effects, COMMANDER_DAMAGE_EXCLUSION)
            or contains_nested_key(program.effects, BOUND_COMMANDER_DAMAGE_EXCLUSION)
            or any(leaf["source"]["event"] == "damage.dealt" for leaf in leaves)):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        if source_scoped:
            condition = source_combat_damage_condition()
            event = "damage.dealt.self"
        else:
            condition = attached_combat_damage_condition() if enchanted else commander_combat_damage_condition()
            event = "damage.dealt"
        if ((source_scoped and (
                enchanted or _SOURCE_COMBAT_DAMAGE_TEMPLATE not in templates
                or COMMANDER_COMBAT_DAMAGE_CAPABILITY in program.capability_dependencies))
                or thaw_value(program.effects) != [
                    _other_opponents_combat_damage_effect(enchanted, source_scoped=source_scoped)]
                or (program.event, program.active_zone) != (event, "battlefield")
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
        _SOURCE_COMBAT_DAMAGE_TEMPLATE: EVENT_DAMAGE_SOURCE_CAPABILITY,
    }.get(str(program.provenance.get("template_id", "")))
    if capability is None:
        return False
    if capability == EVENT_DAMAGE_SOURCE_CAPABILITY and (
        len(program.effects) != 1 or program.effects[0].get(_SOURCE_COMBAT_DEALER) is not True
    ):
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


def event_damage_source_context(host, program, event, context, *, ability_source=None):
    leaves = tuple(event_damage_leaves(program.effects))
    if not leaves:
        if any(COMBAT_DEALER_TOUGHNESS_FIELD in effect for effect in program.effects):
            return _combat_dealer_toughness_context(host, program, event, context)
        return {}
    event_damage_source_runtime_dependencies(program)
    reference = EventDamageSourceReference.from_dict(leaves[0]['source'])
    source_scoped = leaves[0].get(_SOURCE_COMBAT_DEALER) is True
    info = event_damage_source_information(
        host, reference, event, context, enchanted=leaves[0].get(_ATTACHED_COMBAT_DEALER) is True,
        source_scoped=source_scoped,
    )
    retained = {EVENT_DAMAGE_SOURCE_CONTEXT: info.to_dict()}
    if source_scoped:
        snapshot = info.source_snapshot
        _information({**context, "event": event, **retained}, reference)
        if (ability_source is None or ability_source.object_id != snapshot.object_id
                or ability_source.logical_object_id != snapshot.logical_object_id
                or ability_source.ref != snapshot.ref or context.get("source") != snapshot.ref
                or ability_source.controller == info.damaged_player):
            raise ValueError("Source-combat result requires its own dealer incarnation and qualifying victim")
        retained[_SOURCE_COMBAT_DEALER] = True
    if GOADED_ATTACK_DAMAGE_CAPABILITY in program.capability_dependencies:
        retained[GOADED_ATTACK_SCOPE] = True
    return retained


def event_damage_source_information(host, reference, event, context, *, enchanted=False, source_scoped=False):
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
        dealer_matches = source_scoped or ("creature" in (context.get("source_types") or ()) if enchanted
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
    if _SOURCE_COMBAT_DEALER in effect:
        if (effect[_SOURCE_COMBAT_DEALER] is not True or item.context.get(_SOURCE_COMBAT_DEALER) is not True
                or item.source_object_id != snapshot.object_id
                or item.context.get("source_logical_object_id") != snapshot.logical_object_id
                or item.context.get("combat") is not True or item.context.get("source") != snapshot.ref):
            raise ValueError("Source-combat result lost its original dealer authority")
    elif _SOURCE_COMBAT_DEALER in item.context:
        raise ValueError("Source-combat dealer authority cannot be used by another result")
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
        source_scoped = effect.get(_SOURCE_COMBAT_DEALER) is True
        if (effect.get(COMMANDER_DAMAGE_EXCLUSION) is not True
                or thaw_value(effect) != _other_opponents_combat_damage_effect(enchanted, source_scoped=source_scoped)):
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
        if (phase_out and (not isinstance(raw, Mapping) or raw.get("event") != "damage.dealt")
                and context.get(GOADED_ATTACK_SCOPE) is not True):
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
            else:
                info = replace(info, source_snapshot=_public_source_snapshot(host, card))
            updates[item['ref']] = info.to_dict()
    return updates
