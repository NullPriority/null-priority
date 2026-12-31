"""Controlled creature connive triggers use the committed event and original recipients."""
from ..native_rules import native
native_controlled_creature_connive_payment = native.native_controlled_creature_connive_payment
from .dependency_validators import require_exact_trigger_effects

CAPABILITY='trigger.event.controlled_creature_connive_optional_token'
TEMPLATE='controlled-creature-connive-optional-robot-token-v1'
DEPENDENCIES=(CAPABILITY,'hand.connive.fixed_count','effect.choice.optional_fixed_mana_payment',
              'token.creation.fixed_definition','trigger.effect.fixed_event','trigger.placement.apnap')


VILLAIN_CAPABILITY = "trigger.connive.controlled_creature_counters_each_villain"
VILLAIN_TEMPLATE = "controlled-creature-connive-counter-each-villain-v1"
VILLAIN_DEPENDENCIES = (
    VILLAIN_CAPABILITY, "hand.connive.fixed_count", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "counter.producer.fixed_permanent_set_effect",
)


PLAN_CAPABILITY = "trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast"
PLAN_TEMPLATE = "controlled-creature-connive-counter-object-and-source-v1"
PLAN_DEPENDENCIES = (
    PLAN_CAPABILITY, "hand.connive.fixed_count", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "counter.producer.fixed_effect", "counter.producer.fixed_event_object", "counter.producer.fixed_event_trigger",
    "counter.placement.quantity_replacement", "resolution.effect_sequence.fixed_clauses",
)


def plan_counter_effects():
    from ..event_counter_reference import EVENT_COUNTER_OBJECT

    return (
        {"op": "place_counters", "card": EVENT_COUNTER_OBJECT, "counter": "+1/+1", "amount": 1, "source": "$source"},
        {"op": "place_counters", "card": "$source.zone_object", "counter": "plan", "amount": 1, "source": "$source"},
    )


def villain_counter_effect():
    from ..counter_placement_sets import controlled_counter_subtype_subjects

    # The creature restriction belongs only to the event. A Kindred permanent
    # with the Villain subtype is also a recipient at resolution.
    return {"op": "place_counters_on_set", "source": "$source",
            "set": controlled_counter_subtype_subjects("villain").to_dict(),
            "counter": "+1/+1", "amount": 1}


def condition():return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
                              {'field':'conniver_is_creature','op':'eq','value':True}]}


def payment_template():
    from ..compiler.optional_payment_templates import fixed_optional_mana_payment_template
    from ..compiler.token_templates import fixed_token_creation_effect_template
    def compile_token(body):
        token=fixed_token_creation_effect_template(body)
        return token.compiled() if token is not None else (None,(),None,())
    value=fixed_optional_mana_payment_template('You may pay {1}. If you do, create a 2/2 colorless Robot Villain artifact creature token.',compile_effect=compile_token)
    if value is None:raise ValueError('The standard optional mana token result is unavailable')
    return value.compiled()


def runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    declared = set(getattr(program, "capability_dependencies", ()))
    template = (getattr(program, "provenance", None) or {}).get("template_id")
    if PLAN_CAPABILITY in declared or template == PLAN_TEMPLATE:
        require_exact_trigger_effects(
            program, "permanent.connives", condition(), plan_counter_effects(),
            "A plan requires the original creature connive and two independent counter placements",
        )
        if (template != PLAN_TEMPLATE or {CAPABILITY, VILLAIN_CAPABILITY} & declared
                or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)
                or program.event_condition["all"][1]["value"] is not True
                or any(type(effect["amount"]) is not int for effect in program.effects)):
            raise ValueError("The creature and plan placements require one complete ungrouped connive")
        return PLAN_DEPENDENCIES
    if not ({CAPABILITY, VILLAIN_CAPABILITY} & declared or program.event == "permanent.connives"
            or template == VILLAIN_TEMPLATE or contains_nested_key(program.event_condition, "conniver_is_creature")):
        return ()
    if (VILLAIN_CAPABILITY in declared or template == VILLAIN_TEMPLATE
            or any(effect.get("op") == "place_counters_on_set" for effect in program.effects)):
        from ..replacement.immutable import thaw_value
        from ..util import stable_json

        expected = villain_counter_effect()
        require_exact_trigger_effects(
            program, "permanent.connives", condition(), (expected,),
            "Connive counters require a controlled creature and the entire untargeted Villain set",
        )
        if (CAPABILITY in declared or template != VILLAIN_TEMPLATE
                or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)
                or stable_json(thaw_value(program.event_condition)) != stable_json(condition())
                or stable_json(thaw_value(program.effects[0])) != stable_json(expected)):
            raise ValueError("A mandatory Villain placement cannot be grouped, paid or retargeted")
        return VILLAIN_DEPENDENCIES
    _,effects,target,_=payment_template()
    require_exact_trigger_effects(
        program, 'permanent.connives', condition(), effects,
        'Controlled-creature connive payment requires its exact original event and result',
        target_schema=target,
    )
    return DEPENDENCIES
