from __future__ import annotations

from .rdup_5_common import is_closed_typed_program

"""Strict capability closure for source attachment instructions."""

from typing import Any, Iterable, Mapping, Sequence

from .attachment_actions import (
    CREATE_AND_ATTACH,
    CREATE_AND_OFFER_ENTRY_AURA,
    ENTRY_ATTACHMENT_VERSION,
    FIXED_SOURCE_ATTACHMENT_CAPABILITY,
    FOR_MIRRODIN_CAPABILITY,
    LIVING_WEAPON_CAPABILITY,
    JOB_SELECT_CAPABILITY,
    ENTRY_ATTACHMENT_EVENTS,
    TARGETED_EQUIPMENT_CAPABILITY,
    TARGETED_EQUIPMENT_RECIPIENT,
    CONTROLLED_ATTACHMENT_PAIR_CAPABILITY,
    uses_controlled_attachment_pair,
    is_targeted_equipment_attachment,
    validate_targeted_equipment_attachment,
    validate_created_entry_aura_attachment,
    validate_created_token_attachment,
    entry_attachment_capabilities,
)
from ..creature_subtypes import canonical_creature_subtype
from ..event_counter_reference import EVENT_ENTRY_OBJECT
from .reconfigure import RECONFIGURE_CAPABILITY

EQUIPPED_UPKEEP_PAYMENT = "trigger.upkeep.pay_energy_untap_equipped_keyword_counter"
PAY_ENERGY_TO_UNTAP = "p2_b1_17_t45_upkeep_pay_energy"
EQUIPPED_UPKEEP_DEPENDENCIES = (
    "activation.energy.fixed_payment",
    "counter.producer.fixed_effect",
    "counter.characteristic.keyword",
    "counter.placement.quantity_replacement",
    "permanent.untap.effect",
    "trigger.placement.apnap",
    "attachment.reference.current_or_lki",
    "object.reference.source_attachment_information",
)


def equipped_trigger_dependencies(program):
    """Bind an equipment trigger to its occurrence, attachment history and exact result."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
    from ..rad_counter_model import ARM_CAST_RAD, CAST_RAD_DEPENDENCIES, EQUIPPED_CAST_RAD, GRANT_CAST_RAD
    from ..replacement.immutable import thaw_value
    from ..util import stable_json
    from .effect_shape_walkers import nested_effects

    attack = EQUIPPED_CAST_RAD in program.capability_dependencies
    upkeep = EQUIPPED_UPKEEP_PAYMENT in program.capability_dependencies
    if not attack and not upkeep and not any(
        effect.get("op") in (ARM_CAST_RAD, GRANT_CAST_RAD, PAY_ENERGY_TO_UNTAP)
        for effect in nested_effects(program.effects)
    ):
        return ()
    operation = program.effects[0].get("op") if program.effects else None
    if operation == ARM_CAST_RAD:
        event = "creature.attacks"
        condition = {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}
        required = (EQUIPPED_CAST_RAD, *CAST_RAD_DEPENDENCIES)
        reference = AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature")
        expected = {"op": ARM_CAST_RAD, "p2_b1_17_version": 1, "rad_amount": 2, "equipped": reference.to_dict()}
    elif operation == PAY_ENERGY_TO_UNTAP:
        event = "step.begin"
        condition = {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "upkeep"},
        ]}
        required = (EQUIPPED_UPKEEP_PAYMENT, *EQUIPPED_UPKEEP_DEPENDENCIES)
        reference = AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature", schema_version=2)
        expected = {"op": PAY_ENERGY_TO_UNTAP, "p2_b1_17_version": 1, "equipped": reference.to_dict()}
    else:
        raise ValueError("Detached equipment result or delayed grant")
    if (program.event != event or program.active_zone != "battlefield"
            or not program.ability_id.startswith("trigger:")
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)
            or stable_json(thaw_value(program.event_condition)) != stable_json(condition)
            or stable_json(thaw_value(program.effects)) != stable_json([expected])
            or (attack and operation != ARM_CAST_RAD) or (upkeep and operation != PAY_ENERGY_TO_UNTAP)):
        raise ValueError("Equipment trigger requires its original occurrence, cost and result")
    return required


_EQUIPMENT_SET_BODY = "You may attach any number of target Equipment to it."


def attachment_action_covered_mechanics(
    supplied: Iterable[str],
) -> tuple[str, ...]:
    """Return only mechanics backed by the supplied attachment capabilities."""

    capabilities = frozenset(supplied)
    mechanics: list[str] = []
    if capabilities.intersection(
        {"attachment.aura.simple_object", "attachment.aura.typed_restriction"}
    ):
        mechanics.append("enchant")
    if FIXED_SOURCE_ATTACHMENT_CAPABILITY in capabilities:
        mechanics.append("cr-701-3-attach")
    if LIVING_WEAPON_CAPABILITY in capabilities:
        mechanics.append("living weapon")
    if FOR_MIRRODIN_CAPABILITY in capabilities:
        mechanics.append("for mirrodin!")
    if JOB_SELECT_CAPABILITY in capabilities:
        mechanics.append("job select")
    if RECONFIGURE_CAPABILITY in capabilities:
        mechanics.append('reconfigure')
    return tuple(mechanics)


def _attachment_target_role(group, *, index):
    from ..compiler.direct_target import DirectPermanentTargetSpec

    if not isinstance(group, Mapping) or group.get("id") != f"target_{index}":
        return None
    schema = {key: value for key, value in group.items() if key != "id"}
    if "up_to" in schema:
        if "count" in schema or type(schema["up_to"]) is not int or schema.pop("up_to") != 1:
            return None
        schema["count"] = 1
    if type(schema.get("count")) is not int or schema["count"] != 1:
        return None
    try:
        spec = DirectPermanentTargetSpec.from_target_schema(schema)
    except (TypeError, ValueError):
        return None
    return spec if spec.to_target_schema() == schema else None


def controlled_attachment_pair_target_schema():
    from ..compiler.direct_target import DirectPermanentTargetSpec

    return {"groups": [
        {"id": "target_0", **DirectPermanentTargetSpec(
            subtypes_any=("aura", "equipment"), controller_relation="you",
        ).to_target_schema()},
        {"id": "target_1", **DirectPermanentTargetSpec(
            types_any=("creature",), controller_relation="you",
        ).to_target_schema()},
    ]}


def controlled_attachment_pair_activation_matches(ability):
    from ..compiler.activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed

    return (
        ability.zones == ("battlefield",) and not ability.mana_ability and ability.sorcery_speed
        and not ability.activation_conditions and ability.activation_limit is None
        and plain_tap_activation_price_is_closed(activated_ability_cost(ability))
    )


def targeted_equipment_attachment_node_capabilities(*, effects, target_schema, mechanic_ids):
    from ..compiler.direct_target import DirectPermanentTargetSpec
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    if (len(effects) != 1 or "cr-701-3-attach" not in mechanic_ids
        or not isinstance(target_schema, Mapping) or set(target_schema) != {"groups"}):
        return ()
    effect = effects[0]
    try:
        validate_targeted_equipment_attachment(effect)
    except (TypeError, ValueError):
        return ()
    groups = target_schema["groups"]
    selects_recipient = effect["target"] == TARGETED_EQUIPMENT_RECIPIENT
    if not isinstance(groups, (list, tuple)) or len(groups) != (2 if selects_recipient else 1):
        return ()
    attachment = _attachment_target_role(groups[0], index=0)
    if uses_controlled_attachment_pair(effect):
        roles = (attachment, _attachment_target_role(groups[1], index=1))
        if None in roles or target_schema != controlled_attachment_pair_target_schema():
            return ()
        ambient = {cap for role in roles for cap in direct_target_predicate_capabilities(role.to_target_schema())}
        return tuple(sorted({CONTROLLED_ATTACHMENT_PAIR_CAPABILITY, FIXED_SOURCE_ATTACHMENT_CAPABILITY,
                             "attachment.aura.simple_object", "attachment.aura.typed_restriction",
                             "target.revalidate_resolution", *ambient}))
    if attachment is None or attachment != DirectPermanentTargetSpec(
        subtypes_any=("equipment",), controller_relation=attachment.controller_relation,
    ):
        return ()
    roles = [attachment]
    if selects_recipient:
        recipient = _attachment_target_role(groups[1], index=1)
        if recipient is None or recipient != DirectPermanentTargetSpec(
            types_any=recipient.types_any, subtypes_any=recipient.subtypes_any,
            controller_relation=recipient.controller_relation,
        ):
            return ()
        subtype = recipient.subtypes_any
        if (recipient.types_any not in {(), ("creature",)}
            or not (recipient.types_any or subtype)
            or subtype and (len(subtype) != 1 or canonical_creature_subtype(subtype[0]) is None)):
            return ()
        roles.append(recipient)
    ambient = {capability for role in roles for capability in direct_target_predicate_capabilities(role.to_target_schema())}
    return tuple(sorted({TARGETED_EQUIPMENT_CAPABILITY, FIXED_SOURCE_ATTACHMENT_CAPABILITY,
                         "target.revalidate_resolution", *ambient}))


def targeted_equipment_attachment_runtime_dependencies(program):
    from .kicked_artifact_entry import has_kicked_artifact_entry_limit, project_kicked_artifact_entry_program

    if has_kicked_artifact_entry_limit(program.target_schema):
        return project_kicked_artifact_entry_program(program)[1]

    def uses(value):
        if isinstance(value, Mapping):
            return is_targeted_equipment_attachment(value) or any(uses(child) for child in value.values())
        return isinstance(value, (list, tuple)) and any(uses(child) for child in value)

    if not uses(program.effects):
        return ()
    from .attachment_actions import EQUIPMENT_SET_VERSION, TARGETED_EQUIPMENT_VERSION
    if any(child.get(TARGETED_EQUIPMENT_VERSION) == EQUIPMENT_SET_VERSION
           for parent in program.effects for child in parent.get("effects", ()) if isinstance(child, Mapping)):
        from ..compiler.fixed_public_multi_event_bindings import _source_pair_spec
        from ..replacement.immutable import thaw_value
        binding = _source_pair_spec(pair="enters or attacks", body=_EQUIPMENT_SET_BODY)
        required = equipment_set_dependencies(effects=program.effects, target_schema=program.target_schema,
                                              mechanic_ids=program.coverage)
        if (not required or program.event != binding.event or program.active_zone != "battlefield"
                or thaw_value(program.event_condition) != thaw_value(binding.condition)):
            raise ValueError("Equipment set requires the original self entry and attack events")
        return required
    if len(program.effects) != 1:
        raise ValueError("Targeted Equipment requires its own exact attachment instruction")
    effect, = program.effects
    schema, mechanics = program.target_schema, program.coverage
    inherited = ()
    if effect.get("op") == "offer_optional_mana_payment" and effect.get("schema_version") == 4:
        from ..replacement.immutable import thaw_value
        from .reflexive_payment_shapes import reflexive_payment_parts, reflexive_payment_runtime_dependencies

        inherited = reflexive_payment_runtime_dependencies(program)
        _, child = reflexive_payment_parts(effect)
        if not inherited or len(child.effects) != 1:
            raise ValueError("Targeted Equipment requires an independently owned reflexive child")
        effect = thaw_value(child.effects[0])
        schema, mechanics = thaw_value(child.target_schema), child.mechanic_ids
    optional = effect.get("op") == "offer_optional_effect"
    if optional:
        children = effect.get("effects")
        if (set(effect) != {"op", "player", "effects"} or effect["player"] != "$controller"
            or not isinstance(children, (list, tuple)) or len(children) != 1
            or not isinstance(children[0], Mapping)):
            raise ValueError("Optional targeted Equipment requires one closed controller instruction")
        effect, = children
    required = targeted_equipment_attachment_node_capabilities(
        effects=(effect,), target_schema=schema, mechanic_ids=mechanics,
    )
    if not required:
        raise ValueError("Targeted Equipment requires independently closed attachment and recipient roles")
    if uses_controlled_attachment_pair(effect):
        from ..compiler.activated_costs import activated_ability_cost
        from ..replacement.immutable import thaw_value
        from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        if (optional or inherited or (program.event, program.active_zone) != ("activate", "battlefield")
                or len(program.handlers) != 1 or program.event_condition is not None
                or program.provenance.get("granted_only") is True
                or tuple(program.effects) != (effect,)):
            raise ValueError("Controlled attachment requires its original ordinary activation")
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
        if (not controlled_attachment_pair_activation_matches(ability)
                or ability.builtin_semantic_key != program.key
                or activated_ability_cost(ability) != thaw_value(program.cost_schema)
                or thaw_value(ability.target_schema) != thaw_value(program.target_schema)):
            raise ValueError("Controlled attachment requires its exact sorcery-speed tap and target catalog")
    if effect["target"] == EVENT_ENTRY_OBJECT and program.event not in ENTRY_ATTACHMENT_EVENTS:
        raise ValueError("Equipment attachment to an entrant requires its normalized entry event")
    if effect["target"] != TARGETED_EQUIPMENT_RECIPIENT and program.active_zone != "battlefield":
        raise ValueError("Bound Equipment recipients require their battlefield source program")
    return tuple(sorted({*required, *inherited, *(("effect.choice.optional_fixed",) if optional else ())}))


def equipment_set_dependencies(*, effects, target_schema, mechanic_ids):
    from ..replacement.immutable import thaw_value
    from ..compiler.fixed_attachment_templates import optional_equipment_set_schema
    from .attachment_actions import EQUIPMENT_SET_CAPABILITY, equipment_set_effect
    expected = {"op": "offer_optional_effect", "player": "$controller", "effects": [equipment_set_effect()]}
    if (len(effects) != 1 or thaw_value(effects[0]) != expected
            or not {"any-number-target-set", "cr-701-3-attach", "cr-115-targets"} <= set(mechanic_ids)
            or not target_schema or thaw_value(target_schema) != optional_equipment_set_schema(
                _EQUIPMENT_SET_BODY)):
        return ()
    return (EQUIPMENT_SET_CAPABILITY, TARGETED_EQUIPMENT_CAPABILITY, FIXED_SOURCE_ATTACHMENT_CAPABILITY,
            "effect.choice.optional_fixed", "target.revalidate_resolution", "target.cardinality.any_number")



def is_closed_targeted_equipment_attachment_program(program) -> bool:
    return is_closed_typed_program(targeted_equipment_attachment_runtime_dependencies, program)


def is_restricted_source_equipment_recipient(spec) -> bool:
    """Admit the printed controller-relative legendary or subtype-qualified creature role."""
    from ..compiler.direct_target import DirectPermanentTargetSpec

    legendary_creature = DirectPermanentTargetSpec(
        types_any=("creature",), supertypes_any=("legendary",), controller_relation="you",
    )
    return spec == legendary_creature or (
        (spec.types_any == ("creature",) or spec.types_all == ("creature",))
        and bool(spec.subtypes_any or spec.subtypes_none)
        and spec == DirectPermanentTargetSpec(
            types_any=spec.types_any,
            types_all=spec.types_all,
            subtypes_any=spec.subtypes_any,
            subtypes_none=spec.subtypes_none,
            controller_relation="you",
        )
    )


def fixed_attachment_action_node_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if 'reconfigure' in mechanics:
        return reconfigure_node_capabilities(effects=effects, target_schema=target_schema)
    if "cr-701-3-attach" not in mechanics or len(effects) != 1:
        return ()
    effect = effects[0]
    if is_targeted_equipment_attachment(effect):
        return targeted_equipment_attachment_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if ENTRY_ATTACHMENT_VERSION in effect:
        try:
            return entry_attachment_capabilities(effect, target_schema)
        except (TypeError, ValueError):
            return ()
    if effect.get("op") == CREATE_AND_OFFER_ENTRY_AURA:
        if target_schema is not None:
            return ()
        try:
            return validate_created_entry_aura_attachment(effect)
        except (TypeError, ValueError):
            return ()
    if effect.get("op") == CREATE_AND_ATTACH:
        if target_schema is not None:
            return ()
        try:
            return validate_created_token_attachment(effect)
        except (TypeError, ValueError):
            return ()
    if not isinstance(target_schema, Mapping):
        return ()
    if (
        set(effect) != {"op", "attachment_kind", "source", "target"}
        or effect.get("op") != "attach"
        or effect.get("attachment_kind") not in {"aura", "equipment"}
        or effect.get("source") != "$source.zone_object"
        or effect.get("target") != "$target.0"
    ):
        return ()
    if effect.get("attachment_kind") == "equipment" and "controller_relation" in target_schema:
        from ..compiler.direct_target import DirectPermanentTargetSpec
        from .permanent_predicate_capability_shapes import (
            direct_permanent_target_schema_is_closed,
            direct_target_predicate_capabilities,
        )

        if not direct_permanent_target_schema_is_closed(target_schema):
            return ()
        try:
            spec = DirectPermanentTargetSpec.from_target_schema(target_schema)
        except (TypeError, ValueError):
            return ()
        opponent = DirectPermanentTargetSpec(types_any=("creature",), controller_relation="opponent")
        if spec != opponent and not is_restricted_source_equipment_recipient(spec):
            return ()
        return (
            FIXED_SOURCE_ATTACHMENT_CAPABILITY,
            "target.revalidate_resolution",
            *direct_target_predicate_capabilities(target_schema),
        )
    allowed_schema = {
        "zones",
        "categories",
        "controller",
        "creature",
        "count",
        "predicate",
    }
    if (
        set(target_schema) - allowed_schema
        or target_schema.get("zones") != ["battlefield"]
        or target_schema.get("categories") != ["permanent"]
        or target_schema.get("creature") is not True
        or type(target_schema.get("count")) is not int
        or target_schema.get("count") != 1
        or target_schema.get("controller") not in {None, "you"}
        or target_schema.get("predicate")
        not in {None, "not_source_attachment"}
    ):
        return ()
    if effect.get("attachment_kind") == "equipment" and (
        target_schema.get("controller") != "you"
        or target_schema.get("predicate") is not None
    ):
        return ()
    return (
        FIXED_SOURCE_ATTACHMENT_CAPABILITY,
        "target.revalidate_resolution",
    )


def is_closed_sacrifice_aura_activation(program) -> bool:
    """Match the paid, once-per-turn Aura move to its source activation catalog."""
    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or len(program.effects) != 1 or program.effects[0].get("attachment_kind") != "aura"
            or len(program.handlers) != 1 or program.event_condition is not None
            or program.provenance.get("granted_only") or not program.cost_schema):
        return False
    from ..compiler.activated_costs import activated_ability_cost
    from ..replacement.immutable import thaw_value
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    try:
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    except (KeyError, TypeError, ValueError):
        return False
    if (ability.zones != ("battlefield",) or ability.mana_ability or not ability.sorcery_speed
            or ability.activation_limit != "once_per_turn" or ability.activation_conditions
            or ability.builtin_semantic_key != program.key or ability.uncompiled_costs
            or ability.cost_text != "Sacrifice another permanent" or len(ability.choices) != 1
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)
            or thaw_value(ability.target_schema) != thaw_value(program.target_schema)):
        return False
    choice, = ability.choices
    if (choice.kind != "sacrifice_one" or choice.count != 1 or not choice.another
            or choice.zone != "battlefield" or choice.card_type is not None):
        return False
    required = fixed_attachment_action_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return (FIXED_SOURCE_ATTACHMENT_CAPABILITY in required
            and {*required, "activation.selected_zone_change.fixed", "activation.usage.once_per_turn"}
            <= set(program.capability_dependencies))


def is_closed_fixed_source_equipment_activation_program(program) -> bool:
    if (
        program.event != "activate"
        or program.active_zone != "battlefield"
        or not isinstance(program.cost_schema, Mapping)
        or not program.cost_schema
        or program.cost_schema.get("uncompiled_costs")
        or len(program.effects) != 1
        or program.effects[0].get("attachment_kind") != "equipment"
    ):
        return False
    required = fixed_attachment_action_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    return FIXED_SOURCE_ATTACHMENT_CAPABILITY in required and set(required).issubset(program.capability_dependencies)


def reconfigure_node_capabilities(*, effects, target_schema):
    if len(effects) != 1:
        return ()
    effect = effects[0]
    attach = {'op':'attach', 'attachment_kind':'equipment',
        'source':'$source.zone_object', 'target':'$target.0'}
    schema = {'zones':['battlefield'], 'categories':['permanent'], 'controller':'you',
        'creature':True, 'count':1, 'source_exclusion':True}
    if (dict(effect) == attach and target_schema == schema and type(target_schema.get('count')) is int
            or dict(effect) == {'op':'unattach', 'source':'$source.zone_object'} and target_schema is None):
        return (RECONFIGURE_CAPABILITY,)
    return ()


__all__ = [
    "attachment_action_covered_mechanics",
    "fixed_attachment_action_node_capabilities",
    "is_closed_fixed_source_equipment_activation_program",
]
