"""Lower exact additional casting operands and the first fixed priced mana input."""

from quorune.kicker import KICKER_CAPABILITY_ID, KICKER_COST_HANDLER_ID
from quorune.object_predicate import ObjectQuerySpec
from quorune.semantic_runtime.kicker import FixedManaKickerHandler
from quorune.util import mana_cost_to_vector
from quorune.rules.casting_additional_costs import (
    AdditionalCostError,
    DISCARD_ONE_COST,
    FixedSacrificeAdditionalCost,
    FixedZoneChangeAdditionalCost,
    SACRIFICE_COST_KIND,
    ZONE_CHANGE_COST_KIND,
)

from .context import COLORS, PackError
from .cast_permissions import overload_price
from .predicates import lower_object_predicate

SACRIFICE = "casting.additional_cost.fixed_sacrifice"
DISCARD = "casting.additional_cost.zone_change.fixed_discard"


def read_printed_price(raw: str | None) -> tuple[dict[str, int], list[str]]:
    """Read one verified printed face, retaining every valid complex symbol."""
    try:
        return mana_cost_to_vector("" if raw is None else raw, printed=True)
    except ValueError as error:
        raise PackError(f"malformed printed mana price {raw!r}: {error}") from error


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


def ordinary_kicker(context, ability):
    """Validate one attached-to-the-card cast price carrier at the owning stock seam."""
    if context.schema_version < 4 or ability.event != "cast.cost" or ability.active_zone != "all":
        return None
    descriptors = [row for row in ability.handlers if row.get("handler_id") == KICKER_COST_HANDLER_ID]
    if not descriptors:
        return None
    if (len(ability.handlers) != 1 or len(descriptors) != 1 or ability.trust_level != "trusted"
            or ability.requires_arbiter or ability.effects or ability.target_schema is not None
            or ability.cost_schema is not None or ability.event_condition is not None
            or ability.destination is not None or ability.trigger_limit is not None
            or KICKER_CAPABILITY_ID not in ability.capability_dependencies):
        raise PackError("The optional native kicker has an unported carrier or companion clause")
    try:
        spec = FixedManaKickerHandler().validate(descriptors[0])
    except ValueError as error:
        raise PackError(str(error)) from error
    price = spec.to_dict()["mana_cost"]
    if spec.schema_version != 1 or not any(price.values()) or any(value > 65535 for value in price.values()):
        raise PackError("Native kicker requires one positive fixed ordinary mana price")
    return {"generic": price["GENERIC"], "colored": [price[c] for c in COLORS]}


def printed_x_units(context, ability, complex_symbols):
    """Authorize the stock printed-vector residual only with the paired known amount binding."""
    if "X" not in complex_symbols:
        return 0
    if (context.schema_version < 4 or complex_symbols != ["X"]
            or ability.event != "resolve" or ability.active_zone != "stack"
            or "quantity_expression.declared_effect_amount" not in ability.capability_dependencies
            or "count_parameter" in (ability.target_schema or {})):
        raise PackError("Printed X lacks a closed native amount and fixed target shape")
    return 1


def _separate_fixed_resolution(context, ability):
    """Keep a trusted resolving body separate from an unfinished triggered clause."""
    face = context.current_face
    if (face is None or ability.cost_schema is not None or ability.trust_level != "trusted"
            or ability.requires_arbiter
            or "quantity_expression.declared_effect_amount" in ability.capability_dependencies
            or "count_parameter" in (ability.target_schema or {})):
        return False
    body = ability.provenance.get("source_span") or {}
    start, end, line = body.get("start"), body.get("end"), body.get("line")
    if (type(start) is not int or type(end) is not int or type(line) is not int
            or not 0 <= start < end <= len(face.oracle_text)):
        return False
    for residual in context.program.residuals:
        if (residual.get("kind") != "trigger_effect" or residual.get("material") is not True
                or residual.get("face_id") != face.face_id):
            continue
        span = residual.get("span") or {}
        sibling_start, sibling_end, sibling_line = span.get("start"), span.get("end"), span.get("line")
        if (type(sibling_start) is int and type(sibling_end) is int and type(sibling_line) is int
                and 0 <= sibling_start < sibling_end <= start and 0 < sibling_line < line):
            return True
    return False


def lower_spell(context, ability):
    """Return the supplemental price of the actual trusted stack program."""
    schema = ability.cost_schema
    price = {}
    if context.schema_version >= 4:
        if ability.event != "resolve" or ability.active_zone != "stack":
            raise PackError("Declared price requires the exact stack spell program")
        face = context.current_face
        if face is None or not context.is_current_face(ability):
            raise PackError("Declared price requires the verified source face")
        _, complex_symbols = read_printed_price(face.mana_cost)
        kickers = [
            term for source in context.program.abilities
            if context.is_current_face(source)
            if (term := ordinary_kicker(context, source)) is not None
        ]
        if not kickers and complex_symbols == ["X"] and _separate_fixed_resolution(context, ability):
            # X amount operands and whole-card admission still require a declared price.
            return None
        units = printed_x_units(context, ability, complex_symbols)
        if len(kickers) > 1 or units and kickers:
            raise PackError("The native price admits one fixed kicker or one printed X")
        if units:
            price["x_units"] = units
        if kickers:
            price["kicker"] = kickers[0]
    if schema is None:
        return price or None
    if context.schema_version >= 5 and isinstance(schema, dict) and "overload" in schema:
        overload_price(context, ability)
        if price:
            raise PackError("The admitted Overload shape carries only its correlated alternate price")
        return None
    if (context.schema_version < 3 or ability.event != "resolve" or ability.active_zone != "stack"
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
    return {**price, "objects": [payment]}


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
