"""One own-graveyard target and an optional payment at resolution."""
from collections.abc import Mapping

from ..replacement.immutable import thaw_value
from .event_optional_draw_shapes import controller_end_step_condition
from .graveyard_card_targets import GraveyardCardTargetKind, OwnGraveyardCardTargetSpec


CAPABILITY = "zone.reanimate.shared_type_sacrifice_departure"
MECHANIC = "shared-type-sacrifice-return"
BODY = (
    "choose target permanent card in your graveyard. you may sacrifice a permanent that shares "
    "a card type with the chosen card. if you do, return the chosen card from your graveyard "
    'to the battlefield and it gains "if this permanent would leave the battlefield, exile it '
    'instead of putting it anywhere else."'
)


def shared_return_offer(actor="$controller", ref="$target.0"):
    return {"op": "offer_optional_mana_payment", "player": actor, "schema_version": 1,
            "shared_type_return": ref}


def target_schema_for_return():
    return OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.PERMANENT_CARD).to_target_schema()


def shared_return_dependencies(*, effects, target_schema, cost_schema=None, **kwargs):
    if (cost_schema is not None or len(effects) != 1 or not isinstance(effects[0], Mapping)
            or type(effects[0].get("schema_version")) is not int
            or thaw_value(effects[0]) != shared_return_offer() or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != target_schema_for_return()):
        return ()
    from ..fixed_effect_payment import FixedEffectPaymentSpec
    from ..object_predicate import ObjectQuerySpec

    payment = FixedEffectPaymentSpec("sacrifice", predicate=ObjectQuerySpec(
        zones=("battlefield",), controller="$controller"))
    return tuple(sorted({CAPABILITY, *payment.capabilities, "trigger.effect.fixed_event",
                         "trigger.placement.apnap", "zone.reanimate.fixed_target",
                         "target.revalidate_resolution", "zone.change.destination_replacement"}))


def _marked(value):
    if isinstance(value, Mapping):
        return ("shared_type_return" in value or "paid_shared_type_identity" in value
                or any(_marked(child) for child in value.values()))
    return isinstance(value, (list, tuple)) and any(_marked(child) for child in value)


def shared_return_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not _marked((program.effects, program.handlers, program.cost_schema, program.target_schema))):
        return ()
    required = shared_return_dependencies(effects=program.effects, target_schema=program.target_schema,
                                          cost_schema=program.cost_schema)
    if (not required or program.handlers or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != controller_end_step_condition()):
        raise ValueError("A shared-type payment requires its complete targeted controller end-step trigger")
    return required


def closed_shared_return(program):
    try:
        required = shared_return_program_dependencies(program)
    except (AttributeError, TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def shared_return_binding(binding, body):
    if (" ".join(body.split()).casefold() != BODY or binding.body != body
            or (binding.event.value, binding.active_zone, binding.variant)
            != ("step.begin", "battlefield", "your end step")
            or thaw_value(binding.event_condition) != controller_end_step_condition()):
        return None
    return ((MECHANIC + "-v1", (shared_return_offer(),), target_schema_for_return(),
             (MECHANIC, "cr-115-targets", "fixed-optional-mana-payment")), False)
