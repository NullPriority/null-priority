"""Lower exact additional casting operands and the first fixed priced mana input."""

from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.casting_additional_costs import (
    AdditionalCostError,
    DISCARD_ONE_COST,
    FixedSacrificeAdditionalCost,
    FixedZoneChangeAdditionalCost,
    SACRIFICE_COST_KIND,
    ZONE_CHANGE_COST_KIND,
)

from .context import COLORS, PackError
from .predicates import lower_object_predicate

SACRIFICE = "casting.additional_cost.fixed_sacrifice"
DISCARD = "casting.additional_cost.zone_change.fixed_discard"


def _sacrifice(descriptor):
    spec = FixedSacrificeAdditionalCost.from_descriptor(descriptor)
    if spec.to_descriptor() != descriptor or spec.predicate.types_any != ("creature",):
        raise PackError("Native sacrifice price requires one controlled creature")
    # The stock predicate has exact $actor and known-to-actor qualification.
    # Use the admitted public payer-controlled domain after checking both.
    predicate = lower_object_predicate(
        ObjectQuerySpec(types_any=("creature",)).to_dict(),
        zones=["battlefield"],
        controller="context_controller",
    )
    return {"kind": "sacrifice", "predicate": predicate}


def _discard(descriptor):
    spec = FixedZoneChangeAdditionalCost.from_descriptor(descriptor)
    if (spec.to_descriptor() != descriptor or spec.schema_version != 1 or spec.count != 1
            or spec.operation != DISCARD_ONE_COST
            or spec.predicate != ObjectQuerySpec(zones=("hand",), owner="$actor", known_to_actor=True)):
        raise PackError("Native discard price requires one other card in the payer's hand")
    return {"kind": "discard"}


def lower_spell(context, ability):
    """Return the closed supplemental price without consuming any result."""
    schema = ability.cost_schema
    if schema is None:
        return None
    if (context.schema_version != 3 or ability.event != "resolve" or ability.active_zone != "stack"
            or ability.trust_level != "trusted" or ability.requires_arbiter
            or not isinstance(schema, dict) or set(schema) != {"additional_costs"}):
        raise PackError("Unsupported additional spell price envelope")
    rows = schema["additional_costs"]
    if type(rows) is not list or len(rows) != 1 or not isinstance(rows[0], dict):
        raise PackError("Native additional prices require one exact object operand")
    descriptor, = rows
    kind = descriptor.get("kind")
    capabilities = ability.capability_dependencies
    try:
        if kind == SACRIFICE_COST_KIND and SACRIFICE in capabilities:
            payment = _sacrifice(descriptor)
        elif kind == ZONE_CHANGE_COST_KIND and DISCARD in capabilities:
            payment = _discard(descriptor)
        else:
            raise PackError("Additional price lacks its admitted kind and capability")
    except AdditionalCostError as error:
        raise PackError(str(error)) from error
    return {"objects": [payment]}


def check_priced_mana_input(mana, *, tap_source, sacrifice_source, output):
    """Guard the nonzero-input case after exact V2 catalog/output validation.

    The caller supplies its already checked ordinary vector and normalized
    ManaOutput. This does not reparse the activation or create another price.
    """
    if (isinstance(mana, dict) and set(mana) == {"GENERIC", *COLORS}
            and all(type(value) is int for value in mana.values())
            and mana["GENERIC"] == 1 and all(mana[color] == 0 for color in COLORS)
            and tap_source is True and sacrifice_source is False
            and isinstance(output, dict) and set(output) == {"kind", "value"}
            and output["kind"] == "fixed_bundle"):
        bundle = output["value"]
        if (type(bundle) is list and len(bundle) == len(COLORS)
                and all(type(quantity) is int and quantity >= 0 for quantity in bundle)
                and sum(bundle) == 2):
            return
    raise PackError("Priced mana requires one generic plus tap and one simultaneous fixed two-unit output")
