"""A single spell target supplies both the energy price and the paid result."""

from collections.abc import Mapping

from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_CAPABILITY, FIXED_EFFECT_PAYMENT_MECHANIC
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.energy_payment import ENERGY_PAYMENT_CAPABILITY
from ..semantic_runtime.resolved_energy_cost import energy_alternative_cost
from ..util import stable_json
from .model import (
    ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError, automatic_preparation, requested_preparation,
)

CONTROL = "gain_control"
RETURN = "reanimate"
OWNERS = {
    CONTROL: "spell.energy.gain_four_pay_mv_gain_control",
    RETURN: "spell.energy.jolted_awake_get_two_pay_mv_reanimate",
}
VERSION = 64
FIELD = "target_value_energy"
TEMPLATES = {kind: f"energy-target-mana-value-{kind}-v1" for kind in OWNERS}


def instruction(kind, actor="$controller"):
    return {"op": "offer_optional_mana_payment", "schema_version": VERSION, "player": actor, FIELD: kind}


def spell_parts(kind):
    """Derive the sole target schema from the actual independently owned result."""
    from ..compiler.counter_placement_templates import fixed_player_counter_placement_effect_template
    from ..compiler.fixed_control_templates import fixed_control_effect_template
    from ..compiler.reanimation_templates import fixed_target_reanimation_effect_template

    if kind == CONTROL:
        result = fixed_control_effect_template("Gain control of target artifact or creature.")
        gain = fixed_player_counter_placement_effect_template("You get {E}{E}{E}{E}.")
    elif kind == RETURN:
        result = fixed_target_reanimation_effect_template(
            "Return up to one target artifact or creature card from your graveyard to the battlefield."
        )
        gain = fixed_player_counter_placement_effect_template("You get {E}{E}.")
    else:
        raise ValueError("Unknown target-value energy result")
    if result is None or gain is None:
        raise ValueError("Missing the target-value energy producers")
    _, effects, schema, result_mechanics = result.compiled()
    mechanics = tuple(dict.fromkeys((
        "fixed-effect-clause-sequence", *gain.mechanics, FIXED_EFFECT_PAYMENT_MECHANIC, *result_mechanics,
    )))
    return (TEMPLATES[kind], (*gain.effects, instruction(kind)), schema, mechanics), effects


def marks(effect):
    if not isinstance(effect, Mapping):
        return False
    if FIELD in effect:
        return True
    if effect.get("op") != "offer_optional_mana_payment" or effect.get("schema_version") != VERSION:
        return False
    # Version 64 also predates these spells on action-based creature payments.
    # Keep unclaimed or incomplete energy offers on the validating path.
    from .optional_creature_payments import payment_owner

    return payment_owner(effect.get("action")) is None


def requirements(effects, schema, mechanics):
    from ..rules.control_capability_shapes import fixed_control_node_capabilities
    from ..rules.fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY
    from ..rules.node_capability_shapes import fixed_player_counter_placement_node_capabilities
    from ..rules.reanimation_capability_shapes import fixed_target_reanimation_node_capabilities

    if len(effects) != 2 or not marks(effects[1]):
        return ()
    kind = effects[1].get(FIELD)
    if type(kind) is not str or kind not in OWNERS:
        return ()
    (_, expected, target, required), result = spell_parts(kind)
    if (not isinstance(schema, Mapping) or not set(required) <= set(mechanics)
            or stable_json(thaw_value(tuple(effects))) != stable_json(thaw_value(expected))
            or stable_json(thaw_value(schema)) != stable_json(thaw_value(target))):
        return ()
    gain = fixed_player_counter_placement_node_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=required,
    )
    owner = fixed_control_node_capabilities if kind == CONTROL else fixed_target_reanimation_node_capabilities
    paid = owner(effects=result, target_schema=target, mechanic_ids=required)
    if not gain or not paid:
        return ()
    return tuple(dict.fromkeys((
        OWNERS[kind], FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY, FIXED_EFFECT_PAYMENT_CAPABILITY,
        ENERGY_PAYMENT_CAPABILITY, "target.revalidate_resolution", *gain, *paid,
    )))


def runtime_dependencies(program):
    from ..rules.effect_shape_walkers import nested_effects

    template = (getattr(program, "provenance", None) or {}).get("template_id")
    declared = set(getattr(program, "capability_dependencies", ()))
    specialized = declared.intersection(OWNERS.values())
    if not (specialized or template in TEMPLATES.values()
            or any(marks(e) for e in nested_effects((program.effects, getattr(program, "handlers", ()))))):
        return ()
    deps = requirements(program.effects, program.target_schema, program.coverage)
    if (not deps or specialized != {deps[0]} or not set(deps) <= declared
            or template != TEMPLATES[program.effects[1][FIELD]]
            or program.event != "resolve" or program.active_zone != "stack"
            or program.destination != "graveyard" or not program.ability_id.startswith("spell:")
            or program.event_condition is not None or program.cost_schema is not None
            or program.trigger_limit is not None or program.handlers):
        raise ValueError("Target-dependent energy requires the complete resolving spell")
    return deps


def bind(host, item, effect, *, resuming_actor=None):
    """Rebuild the quote from the same revalidated object before accepting a reply."""
    if not marks(effect):
        return effect
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not runtime_dependencies(program) or not item.context.get("targets_revalidated")):
        raise ValueError("Unbound target-value energy choice")
    actor = item.controller
    kind = program.effects[1][FIELD]
    refs = [ref for ref in item.targets if ref is not None]
    if len(refs) > 1 or (not refs and kind != RETURN):
        raise ValueError("Expected the originally selected energy target")
    target = None
    if refs:
        snapshot = host._target_snapshot(refs[0])
        card = host.state.cards.get(snapshot.get("object_id"))
        if (card is None or card.zone != ("battlefield" if kind == CONTROL else "graveyard")
                or card.phased_out or (kind == RETURN and card.owner != actor)):
            raise ValueError("Energy target is no longer in its original zone")
        target = (card.ref, card.logical_object_id)
    source = host.state.cards.get(item.card_object_id or item.source_object_id or "")
    bound = {**instruction(kind, actor), "_subject": target,
             "_source": source.ref if source is not None else item.ref}
    if resuming_actor is None:
        if effect != instruction(kind, actor) or type(effect.get("schema_version")) is not int:
            raise ValueError("Changed energy result")
        return bound
    original = {k: v for k, v in effect.items() if k not in ("_amount", "_balance")}
    if actor != resuming_actor or stable_json(thaw_value(original)) != stable_json(thaw_value(bound)):
        raise ValueError("Changed energy payer or target")
    return effect


def _price(effect, actor, query):
    kind = effect.get(FIELD)
    if (type(kind) is not str or actor not in query.active_seats or effect.get("player") != actor or kind not in OWNERS
            or effect.get("op") != "offer_optional_mana_payment" or effect.get("schema_version") != VERSION):
        raise SemanticChoiceError("Invalid target energy offer")
    subject = effect["_subject"]
    if subject is None and kind == RETURN:
        return None
    if not subject or len(subject) != 2:
        raise SemanticChoiceError("Missing energy target")
    row = query.object(subject[0], zones=("battlefield",) if kind == CONTROL else ("graveyard",))
    if (row is None or row.logical_object_id != subject[1] or row.phased_out
            or not {"artifact", "creature"}.intersection(t.casefold() for t in row.types)
            or (kind == RETURN and row.owner != actor)):
        raise SemanticChoiceError("Energy target changed during resolution")
    value = row.mana_value
    if type(value) is float and value.is_integer():
        value = int(value)
    if type(value) is not int or value < 0:
        raise SemanticChoiceError("Energy requires a nonnegative integral mana value")
    return value


def prepare(effect, context):
    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("Only the resolving controller may pay energy")
    amount = _price(effect, actor, context.query)
    balance = context.query.player_counter(actor, "energy")
    if amount is None or amount > balance:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect), reason="No selected target or insufficient energy.",
        )
    return requested_preparation(
        prompt=f"Pay {amount} energy for the chosen target?",
        choice=ScalarChoice("pay", (True, False)),
        public_context=FrozenMap({"stack": context.stack_ref, "energy_cost": amount, "payable": True}),
        continuation_effect=FrozenMap({**effect, "_amount": amount, "_balance": balance}),
    )


def paid_effects(effect, actor):
    _, (result,) = spell_parts(effect[FIELD])
    bound = {**result, "card": effect["_subject"][0], "controller": actor}
    if effect[FIELD] == CONTROL:
        bound["source"] = effect["_source"]
    return (FrozenMap(bound),)


def complete(continuation, response, query):
    actor = continuation.semantic_frame.controller
    effect = continuation.effect
    amount = _price(effect, actor, query)
    balance = query.player_counter(actor, "energy")
    if (set(response) - {"pay", "action", "action_id", "choice_schema"}
            or type(response.get("pay")) is not bool or continuation.remaining
            or amount is None or type(effect.get("_amount")) is not int or amount != effect["_amount"]
            or type(effect.get("_balance")) is not int or balance != effect["_balance"] or amount > balance):
        raise SemanticChoiceError("Stale or malformed energy payment")
    if not response["pay"]:
        return SemanticChoiceCompletion()
    try:
        debit = energy_alternative_cost(actor, balance, amount, "Chosen target's mana value")
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    # A zero-cost acceptance has no debit but still executes the paid result.
    return SemanticChoiceCompletion(intents=debit, prepend_effects=paid_effects(effect, actor))
