"""Self-entry energy choices with the original cast receipt and live counters."""
from ..continuous_effect_model import ContinuousObjectIdentity
from ..discover_model import NONLAND_SCAN_OPERATION, NONLAND_SCAN_CAPABILITY
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_CAPABILITY
from ..reflexive_trigger_model import (QueueReflexiveTriggerIntent, ReflexiveTriggerProgram,
                                       REFLEXIVE_PAYMENT_CAPABILITY)
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.energy_payment import ENERGY_PAYMENT_CAPABILITY
from ..semantic_runtime.resolved_energy_cost import positive_energy_choice
from .model import (AutoContinue, OptionalVariableManaChoice, SemanticChoiceCompletion,
                    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest)
from .model import automatic_preparation, requested_preparation

SCAN = "trigger.entry.energy_nonland_cast"
PULSE = "trigger.entry.energy_reflexive_damage"
PREFIX = "you get {e}{e} (two energy counters). then "
TAILS = {
    "if you cast it from your hand, exile cards from the top of your library until you exile a nonland card. "
    "you may cast that card by paying an amount of {e} equal to its mana value rather than paying its mana cost.": SCAN,
    "you may pay one or more {e}. when you do, this creature deals that much damage to each other creature.": PULSE,
}


def instruction(mode, player="$controller"):
    return {"op": "offer_optional_mana_payment", "schema_version": 61, "player": player,
            "energy_result": mode}


def requirements(effects, schema):
    if len(effects) != 2 or schema is not None:
        return ()
    gain, offer = effects
    mode = offer.get("energy_result")
    if (mode not in (SCAN, PULSE) or offer != instruction(mode)
            or type(offer["schema_version"]) is not int or type(gain.get("amount")) is not int
            or gain != {"op": "place_player_counters", "subjects": "controller", "counter": "energy",
                        "amount": 2, "source": "$source"}):
        return ()
    child = ((NONLAND_SCAN_CAPABILITY,) if mode == SCAN else (
        REFLEXIVE_PAYMENT_CAPABILITY, "damage.amount.positive", "damage.batch.fixed_set",
        "damage.source.stack_current_or_lki", "trigger.placement.apnap"))
    from ..rules.fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY
    return (mode, ENERGY_PAYMENT_CAPABILITY, FIXED_EFFECT_PAYMENT_CAPABILITY,
            FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY,
            "counter.producer.fixed_player_effect", *child)


def authorized(host, item, mode):
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise ValueError("Missing energy entry program")
    deps = requirements(program.effects, program.target_schema)
    if (not deps or deps[0] != mode or not set(deps) <= set(program.capability_dependencies)
            or program.event != "permanent.enter.self" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.handlers or program.cost_schema is not None
            or item.context.get("event") != "permanent.enter"):
        raise ValueError("Unbound energy entry result")
    if mode == PULSE:
        return True
    from ..rules.entry_cast_information import source_entry_cast_value
    return source_entry_cast_value(host, item.context, controller=item.controller, origin="hand",
        source=ContinuousObjectIdentity(item.source_object_id, item.context["card_object_identity"]))


def bind(host, item, effect):
    if "energy_result" not in effect:
        return effect
    mode = effect["energy_result"]
    if effect != instruction(mode, item.controller):
        raise ValueError("Changed entry instruction")
    return {**effect, "_energy_enabled": authorized(host, item, mode)}


class EnergyChoice(OptionalVariableManaChoice):
    def choice_schema(self):
        fields = super().choice_schema()
        fields["pay"]["label"] = "Pay energy"
        fields["x"]["label"] = "Energy to pay"
        return fields


def prepare(effect, context):
    actor = context.actor
    mode = effect.get("energy_result")
    enabled = effect.get("_energy_enabled")
    if (actor != context.stack_controller or actor not in context.query.active_seats
            or mode not in (SCAN, PULSE) or type(enabled) is not bool
            or effect != {**instruction(mode, actor), "_energy_enabled": enabled}):
        raise SemanticChoiceError("Changed energy entry choice")
    if mode == SCAN:
        scan = FrozenMap({"op": NONLAND_SCAN_OPERATION, "schema_version": 1, "player": actor})
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="Check original hand cast.",
            prepend_effects=(scan,) if enabled else (),
        )
    balance = context.query.player_counter(actor, "energy")
    if not enabled or not balance:
        return automatic_preparation(continuation_effect=FrozenMap(effect), reason="No payable energy.")
    return requested_preparation(
        prompt="Pay one or more energy to deal that much damage to each other creature?",
        choice=EnergyChoice(balance),
        public_context=FrozenMap({"stack": context.stack_ref}),
        continuation_effect=FrozenMap(effect),
    )


def child(amount):
    from ..compiler.damage_templates import FixedMassDamageEffectTemplate, FixedDamageSetSpec, _permanent_group
    if type(amount) is not int or amount <= 0:
        raise ValueError("Missing positive energy receipt")
    group = _permanent_group(types_all=("creature",), exclude_source=True)
    _, effects, schema, mechanics = FixedMassDamageEffectTemplate(
        amount, FixedDamageSetSpec((group,)), source_kind="creature").compiled()
    return ReflexiveTriggerProgram(effects, schema, mechanics)


def complete(continuation, response, query):
    actor = continuation.semantic_frame.controller
    amount = response.get("x", 0)
    if (actor not in query.active_seats or type(response.get("pay")) is not bool
            or type(amount) is not int or continuation.effect != {**instruction(PULSE, actor), "_energy_enabled": True}):
        raise SemanticChoiceError("Malformed energy response")
    if not response["pay"]:
        if amount:
            raise SemanticChoiceError("Cannot decline with payment")
        return SemanticChoiceCompletion()
    try:
        payment = positive_energy_choice(actor, query.player_counter(actor, "energy"), amount, "Entry damage")
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return SemanticChoiceCompletion(intents=(payment, QueueReflexiveTriggerIntent(
        controller=actor, parent_stack_ref=continuation.stack_ref,
        program=FrozenMap(child(amount).to_dict()), paid_energy=amount)))


def scan_price(host, item, actor, option):
    from ..semantic_runtime.resolved_energy_cost import energy_alternative_cost
    program = host.semantics.get(item.semantic_key)
    if program is None or SCAN not in program.capability_dependencies:
        return ()
    if item.controller != actor or not authorized(host, item, SCAN):
        raise ValueError("Not a hand-cast entry")
    # The one-shot cast owner quotes even integral face values as floats.
    value = option["mana_value"]
    if type(value) is float and value.is_integer():
        value = int(value)
    return energy_alternative_cost(actor, host.state.players[actor].energy, value, "Exile cast")
