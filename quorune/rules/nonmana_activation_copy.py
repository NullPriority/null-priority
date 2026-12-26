"""Closed occurrence, resolution payment and copy source for a nonmana activation."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .nonmana_activation_copy_model import (
    ACTIVATION_COPY_CONTEXT, ABILITY_ACTIVATION_COPY_CAPABILITY, ABILITY_ACTIVATION_COPY_EVENT,
    ActivationCopySource, COPY_SOURCE_VERSION, PAYMENT_VERSION, TRIGGER_COPY_SOURCE_VERSION,
)
from ..fixed_effect_payment import FixedEffectPaymentSpec
from ..native_rules import native
from ..replacement.immutable import FrozenMap, immutable_fingerprint, thaw_value
from .effect_shape_walkers import nested_effects

OPERATION = "offer_optional_mana_payment"
PAYMENT = FixedEffectPaymentSpec("mana", requirements={"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0})
ATTACHED_ACTIVATION_COPY_CAPABILITY = "stack.copy.attached_nonmana_activation"
ATTACHED_ACTIVATION_COPY_FIELD = "equipped_creature_nonmana_activation"
ATTACHED_ACTIVATION_COPY_MECHANIC = "copy-equipped-creature-nonmana-activation"
PAID_EQUIPPED_TEMPLATE = "fixed-paid-equipped-nonmana-activation-copy-v1"
PAID_EQUIPPED_CAPABILITY = "equipment.battlemages_bracers.paid_copy_nonmana_activation"
PAID_EQUIPPED_SCOPE = "equipped_activation_payment_scope"
EQUIPPED_PAYMENT = FixedEffectPaymentSpec("mana", requirements={**PAYMENT.requirements, "GENERIC": 1})
PAID_EQUIPPED_DEPENDENCIES = (
    PAID_EQUIPPED_CAPABILITY, ATTACHED_ACTIVATION_COPY_CAPABILITY, *EQUIPPED_PAYMENT.capabilities,
    "stack.copy.fixed_qualified_target", "target.revalidate_resolution",
)
QUALIFIED_NONMANA_ACTIVATION_CAPABILITY = "trigger.event.artifact_or_creature_nonmana_activation"
QUALIFIED_NONMANA_TEMPLATE = "fixed-artifact-or-creature-nonmana-activation-pump-v1"
OPPOSING_NONMANA_DRAW_CAPABILITY = "trigger.event.opponent_creature_or_land_nonmana_activation_draw"
OPPOSING_NONMANA_DRAW_VARIANT = "opponent_activates_creature_or_land_nonmana_ability"
OPPOSING_NONMANA_DAMAGE_CAPABILITY = "trigger.event.opponent_public_permanent_nonmana_activation_damage"
OPPOSING_NONMANA_DAMAGE_VARIANT = "opponent_activates_artifact_creature_or_land_nonmana_ability"
OPPOSING_NONMANA_DAMAGE_TEMPLATE = "fixed-opponent-battlefield-nonmana-activation-damage-v1"
OPPOSING_NONMANA_DAMAGE_DEPENDENCIES = (
    "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "damage.source.stack_current_or_lki", "damage.amount.positive", "damage.result.player_life",
)
OPPOSING_NONMANA_DRAW_TEMPLATE = "fixed-opponent-creature-or-land-nonmana-activation-optional-draw-v1"


def _nonmana_source_condition(relation, *, artifact_or_creature, creature_or_land):
    return {"all": [
        {"field": "player", "op": relation, "value": "$source.controller"},
        {"field": "source_types", "op": "contains_any", "value": native.native_observed_nonmana_source_types(
            None, artifact_or_creature, creature_or_land,
        )},
    ]}


def qualified_nonmana_activation_condition():
    return _nonmana_source_condition("eq", artifact_or_creature=True, creature_or_land=False)


def qualified_nonmana_activation_pump():
    return {"op": "modify_stats_until_end_of_turn", "card": "$source.zone_object", "power": 1, "toughness": 1}


def opposing_nonmana_draw_condition():
    return _nonmana_source_condition("ne", artifact_or_creature=False, creature_or_land=True)


def opposing_nonmana_draw_effect():
    return {"op": "offer_optional_effect", "player": "$controller",
            "effects": [{"op": "draw", "player": "$controller", "count": 1, "private": True}]}


def opposing_nonmana_damage_condition():
    return _nonmana_source_condition("ne", artifact_or_creature=True, creature_or_land=True)


def opposing_nonmana_damage_effect(amount=2):
    return {"op": "damage", "source": "$source", "target": "$context.player", "amount": amount}


def observes_qualified_nonmana_activation(host):
    from .event_subscriptions import event_has_capability_subscriber

    return event_has_capability_subscriber(
        host, ABILITY_ACTIVATION_COPY_EVENT, QUALIFIED_NONMANA_ACTIVATION_CAPABILITY,
    )


def observes_opposing_nonmana_draw(host):
    from .event_subscriptions import event_has_capability_subscriber

    return event_has_capability_subscriber(host, ABILITY_ACTIVATION_COPY_EVENT, OPPOSING_NONMANA_DRAW_CAPABILITY)


def observes_opposing_nonmana_damage(host):
    from .event_subscriptions import event_has_capability_subscriber

    return event_has_capability_subscriber(host, ABILITY_ACTIVATION_COPY_EVENT, OPPOSING_NONMANA_DAMAGE_CAPABILITY)


def _opposing_nonmana_damage_dependencies(program, condition):
    effects = thaw_value(program.effects)
    amount = effects[0].get("amount") if len(effects) == 1 and isinstance(effects[0], Mapping) else None
    if ((program.event, program.active_zone) != (ABILITY_ACTIVATION_COPY_EVENT, "battlefield")
            or condition != opposing_nonmana_damage_condition()
            or program.target_schema is not None or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or type(amount) is not int or amount not in (1, 2)
            or effects != [opposing_nonmana_damage_effect(amount)]):
        raise ValueError("An opposing activation damage trigger needs its original event actor and fixed damage")
    return (OPPOSING_NONMANA_DAMAGE_CAPABILITY, *OPPOSING_NONMANA_DAMAGE_DEPENDENCIES)


def _opposing_nonmana_draw_dependencies(program, condition):
    effects = thaw_value(program.effects)
    if ((program.event, program.active_zone) != (ABILITY_ACTIVATION_COPY_EVENT, "battlefield")
            or condition != opposing_nonmana_draw_condition()
            or program.target_schema is not None or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or effects != [opposing_nonmana_draw_effect()]
            or type(effects[0]["effects"][0]["count"]) is not int or effects[0]["effects"][0]["private"] is not True):
        raise ValueError("An opposing activation observer requires its current ability and exact optional private draw")
    return (OPPOSING_NONMANA_DRAW_CAPABILITY, "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event", "trigger.placement.apnap", "effect.choice.optional_fixed",
            "zone.draw.library_to_hand")


def _qualified_nonmana_activation_dependencies(program, condition):
    effects = tuple(thaw_value(program.effects))
    if ((program.event, program.active_zone) != (ABILITY_ACTIVATION_COPY_EVENT, "battlefield")
            or condition != qualified_nonmana_activation_condition()
            or program.target_schema is not None or program.handlers
            or program.cost_schema is not None or program.trigger_limit is not None
            or effects != (qualified_nonmana_activation_pump(),)
            or any(type(effects[0][field]) is not int for field in ("power", "toughness"))):
        raise ValueError("A qualified activation observer requires its exact untargeted source pump")
    return (QUALIFIED_NONMANA_ACTIVATION_CAPABILITY, "trigger.event.normalized_public_action",
            "trigger.effect.fixed_event", "trigger.placement.apnap")


def marks_activation_copy_payment(effect):
    # Entrant-X has its own reflexive program on the same v19 operation.
    return (effect.get("op") == OPERATION and effect.get("schema_version") == PAYMENT_VERSION
            and "reflexive_program" not in effect)


def nonmana_activation_condition():
    return {"field": "player", "op": "eq", "value": "$source.controller"}


def attached_activation_condition():
    return {"field": ATTACHED_ACTIVATION_COPY_FIELD, "op": "truthy", "value": True}


def attached_activation_copy_effect():
    return {"op": "copy_stack_item", "stack": "$context.stack",
            "copy_source": "$context." + ACTIVATION_COPY_CONTEXT}


def uses_attached_activation_copy(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "copy_stack_item"
            and effect.get("copy_source") == "$context." + ACTIVATION_COPY_CONTEXT)


def paid_equipped_copy_payment(*, actor="$controller", target="$context.stack",
                               source="$context." + ACTIVATION_COPY_CONTEXT,
                               scope="$context." + PAID_EQUIPPED_SCOPE):
    return {
        **nonmana_activation_copy_payment(actor=actor, target=target, source=source),
        PAID_EQUIPPED_SCOPE: scope,
        "payment": EQUIPPED_PAYMENT.to_dict(), "cost": dict(EQUIPPED_PAYMENT.requirements),
    }


def equipped_copy_scope(program_key, original):
    """Pin the issuing program and the committed activation before either permanent can leave."""
    if original.kind != "activated_ability" or not program_key:
        raise ValueError("The equipped copy requires an original activated ability and observer")
    return {
        "program": program_key, "event_id": original.stack_id, "stack": original.ref,
        "controller": original.controller, "source": original.source_object_id,
        "ability": original.semantic_key, "modes": list(original.modes), "x": original.x_value,
    }


def validate_equipped_copy_payment(effect, **binding):
    expected = paid_equipped_copy_payment(**binding)
    if immutable_fingerprint(effect) != immutable_fingerprint(expected):
        raise ValueError("The equipped copy requires its exact controller, one-mana price and retained ability")


def attached_activation_copy_node_dependencies(effects, target_schema, mechanics):
    from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC

    if any(PAID_EQUIPPED_SCOPE in e for e in effects):
        if ATTACHED_ACTIVATION_COPY_MECHANIC not in mechanics or FIXED_EFFECT_PAYMENT_MECHANIC not in mechanics:
            return ()
        return nonmana_activation_copy_node_dependencies(effects, target_schema)
    if (target_schema is None and thaw_value(effects) == [attached_activation_copy_effect()]
            and ATTACHED_ACTIVATION_COPY_MECHANIC in mechanics):
        return (ATTACHED_ACTIVATION_COPY_CAPABILITY,)
    return ()


def _committed_activation(host, context):
    original = next((item for item in host.state.stack if item.ref == context.get("stack")), None)
    if (original is None or original.kind != "activated_ability" or original.stack_id != context.get("event_id")
            or original.controller != context.get("player")):
        raise ValueError("An activation copy lost its committed stack object")
    return original


def equipped_activation_condition_holds(host, condition, context, equipment):
    from ..attachments import attached_object_identity
    from ..characteristic_evaluation import type_parts

    if thaw_value(condition) != attached_activation_condition() or condition.get("value") is not True:
        raise ValueError("Equipped activation copying requires its original committed condition")
    original = _committed_activation(host, context)
    equipped = attached_object_identity(host.state.cards, equipment)
    if (equipped is None or equipped.object_id != original.source_object_id
            or equipped.logical_object_id != original.context.get("source_logical_object_id")):
        return False
    creature = host.state.cards[equipped.object_id]
    return ("equipment" in type_parts(host._effective_card_data(equipment)["type_line"])[1]
            and "creature" in type_parts(host._effective_card_data(creature)["type_line"])[0])


def nonmana_activation_copy_payment(*, actor="$controller", target="$context.stack",
                                    source="$context." + ACTIVATION_COPY_CONTEXT):
    return {"op": OPERATION, "schema_version": PAYMENT_VERSION, "player": actor,
            "payment": PAYMENT.to_dict(), "cost": dict(PAYMENT.requirements),
            "effects": [{"op": "copy_stack_item", "stack": target, ACTIVATION_COPY_CONTEXT: source}]}


def validate_nonmana_activation_payment(effect, *, actor="$controller", target="$context.stack",
                                       source="$context." + ACTIVATION_COPY_CONTEXT):
    expected = nonmana_activation_copy_payment(actor=actor, target=target, source=source)
    if (type(effect.get("schema_version")) is not int or not isinstance(effect.get("cost"), Mapping)
            or any(type(value) is not int for value in effect["cost"].values())
            or thaw_value(FrozenMap(effect)) != expected
            or FixedEffectPaymentSpec.from_dict(effect["payment"]) != PAYMENT):
        raise ValueError("Activation copy payment lost its original controller, mana price or stack ability")


def nonmana_activation_copy_node_dependencies(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    try:
        if PAID_EQUIPPED_SCOPE in effects[0]:
            validate_equipped_copy_payment(effects[0])
            return PAID_EQUIPPED_DEPENDENCIES
        validate_nonmana_activation_payment(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return (*PAYMENT.capabilities, ABILITY_ACTIVATION_COPY_CAPABILITY)


def nonmana_activation_copy_runtime_dependencies(program, subscriptions):
    nested = subscriptions is not None and subscriptions.subscription_for(ABILITY_ACTIVATION_COPY_EVENT) is not None
    instructions = tuple(nested_effects((program.effects, program.handlers)))
    condition = thaw_value(program.event_condition)
    if (condition == opposing_nonmana_damage_condition()
            or OPPOSING_NONMANA_DAMAGE_CAPABILITY in program.capability_dependencies):
        return _opposing_nonmana_damage_dependencies(program, condition)
    if (condition == opposing_nonmana_draw_condition()
            or OPPOSING_NONMANA_DRAW_CAPABILITY in program.capability_dependencies):
        return _opposing_nonmana_draw_dependencies(program, condition)
    if (condition == qualified_nonmana_activation_condition()
            or QUALIFIED_NONMANA_ACTIVATION_CAPABILITY in program.capability_dependencies):
        return _qualified_nonmana_activation_dependencies(program, condition)
    paid_equipped = any(PAID_EQUIPPED_SCOPE in effect for effect in instructions)
    provenance = getattr(program, "provenance", {}) or {}
    if (paid_equipped or PAID_EQUIPPED_CAPABILITY in program.capability_dependencies
            or provenance.get("template_id") == PAID_EQUIPPED_TEMPLATE):
        if (not paid_equipped or provenance.get("template_id") != PAID_EQUIPPED_TEMPLATE
                or "components" in provenance or nested
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or "triggered_ability" not in program.coverage):
            raise ValueError("The paid equipped copy must be its own nonmana activation observer")
    attached = (paid_equipped or any(uses_attached_activation_copy(effect) for effect in instructions)
                or isinstance(condition, Mapping) and condition.get("field") == ATTACHED_ACTIVATION_COPY_FIELD
                or ATTACHED_ACTIVATION_COPY_MECHANIC in program.coverage)
    marked = any(marks_activation_copy_payment(effect) or ACTIVATION_COPY_CONTEXT in effect for effect in instructions)
    if program.event != ABILITY_ACTIVATION_COPY_EVENT and not nested and not marked and not attached:
        return ()
    required = (attached_activation_copy_node_dependencies(program.effects, program.target_schema, program.coverage)
                if attached else nonmana_activation_copy_node_dependencies(program.effects, program.target_schema))
    expected = attached_activation_condition() if attached else nonmana_activation_condition()
    if (program.event != ABILITY_ACTIVATION_COPY_EVENT or program.active_zone != "battlefield"
            or condition != expected
            or attached and (condition.get("value") is not True or "intervening_condition" in program.coverage)
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None or not required):
        raise ValueError("Activation copying requires the complete original nonmana observer and result")
    return (*required, "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap")


def publish_nonmana_activation_copy_occurrence(host, item, *, source_types=()):
    from .event_subscriptions import event_has_capability_subscriber

    if source_types or any(event_has_capability_subscriber(host, ABILITY_ACTIVATION_COPY_EVENT, capability) for capability in (
        ABILITY_ACTIVATION_COPY_CAPABILITY, ATTACHED_ACTIVATION_COPY_CAPABILITY,
    )):
        context = {"event_id": item.stack_id, "player": item.controller, "stack": item.ref}
        if source_types:
            context["source_types"] = list(source_types)
        host._dispatch_semantic_event(
            ABILITY_ACTIVATION_COPY_EVENT, context,
            sources=host._semantic_event_sources(zones={"battlefield"}),
        )


def capture_activation_copy_source(host, item, *, departed=False, schema_version=COPY_SOURCE_VERSION):
    from .activation.resolution import is_builtin_activation_semantic

    program = host.semantics.get(item.semantic_key)
    builtin = is_builtin_activation_semantic(item.semantic_key)
    if schema_version == TRIGGER_COPY_SOURCE_VERSION:
        from .attack_trigger_copy import builtin_attack_source_identity

        builtin = builtin_attack_source_identity(item) is not None
    if not (builtin or program is not None and host.semantic_program_is_current_trusted(program)):
        raise ValueError("The original ability has no trusted resolution")
    from ..selection.copy_targets import announced_copy_context

    raw = item.to_dict()
    raw["context"] = announced_copy_context(raw["context"])
    return ActivationCopySource(raw, host._stack_target_schema(item, program), departed=departed,
                                schema_version=schema_version)


def retained_nonmana_activation_context(host, program, event, context):
    if not any(marks_activation_copy_payment(effect) or uses_attached_activation_copy(effect)
               for effect in program.effects):
        return {}
    if event != ABILITY_ACTIVATION_COPY_EVENT:
        raise ValueError("An activation copy must retain its actual activation occurrence")
    original = _committed_activation(host, context)
    receipt = {ACTIVATION_COPY_CONTEXT: capture_activation_copy_source(host, original).to_dict()}
    if any(PAID_EQUIPPED_SCOPE in effect for effect in program.effects):
        nonmana_activation_copy_runtime_dependencies(program, None)
        receipt[PAID_EQUIPPED_SCOPE] = equipped_copy_scope(program.key, original)
    return receipt
