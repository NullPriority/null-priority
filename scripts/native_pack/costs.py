"""Lower exact additional casting operands and the first fixed priced mana input."""

from quorune.cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
    FIXED_CAST_LIFECYCLE_HANDLER_ID,
    FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
)
from quorune.kicker import (
    KICKED_ENTRY_CAPABILITY_ID,
    KICKED_ENTRY_HANDLER_ID,
    KICKER_CAPABILITY_ID,
    KICKER_COST_HANDLER_ID,
)
from quorune.multikicker_model import (
    MULTIKICKER_CAPABILITY,
    MULTIKICKER_COST_HANDLER,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.casting_additional_costs import (
    DISCARD_ONE_COST,
    SACRIFICE_COST_KIND,
    ZONE_CHANGE_COST_KIND,
    AdditionalCostError,
    FixedSacrificeAdditionalCost,
    FixedZoneChangeAdditionalCost,
)
from quorune.semantic_runtime.cast_lifecycles import FixedCastLifecycleHandler
from quorune.semantic_runtime.kicker import (
    FixedKickedEntryHandler,
    FixedManaKickerHandler,
)
from quorune.semantic_runtime.multikicker import FixedManaMultikickerHandler
from quorune.util import mana_cost_to_vector

from .cast_permissions import (
    ESCAPE_EXILE_CAPABILITY,
    checked_mana_vector,
    closed_carrier,
    expand_complex_mana_options,
    overload_price,
    validate_complex_symbols,
)
from .context import COLORS, PackError
from .predicates import lower_object_predicate

SACRIFICE = "casting.additional_cost.fixed_sacrifice"
DISCARD = "casting.additional_cost.zone_change.fixed_discard"
ESCAPE_EXILE = ESCAPE_EXILE_CAPABILITY
_KICKER_ENTRY_KEYWORDS = frozenset({"flying", "first strike", "haste", "trample"})


def read_printed_price(raw: str | None) -> tuple[dict[str, int], list[str]]:
    """Read one verified printed face, retaining every valid complex symbol."""
    try:
        fixed, complex_symbols = mana_cost_to_vector("" if raw is None else raw, printed=True)
    except ValueError as error:
        raise PackError(f"malformed printed mana price {raw!r}: {error}") from error
    if complex_symbols:
        complex_symbols = validate_complex_symbols(
            complex_symbols, label=f"printed mana price {raw!r}",
        )
    return fixed, complex_symbols


def lower_printed_price_options(
    fixed: dict[str, int],
    complex_symbols: list[str],
    *,
    allow_snow: bool = True,
    label: str = "Printed mana price",
) -> tuple[list[str], list[dict]]:
    """Validate and expand hybrid/twobrid/Phyrexian/snow printed symbols.

    Always preserves the exact ``complex_symbols`` list in source order without
    flattening any symbol into generic mana.
    """
    return expand_complex_mana_options(
        fixed, complex_symbols, allow_snow=allow_snow, label=label,
    )


def classify_printed_price(raw: str | None) -> dict:
    """Parse one printed mana cost into fixed wire mana plus lossless complex symbols.

    Supports ordinary mana, hybrid (``G/W``, ``W/B``), twobrid (``2/R``, ``C/G``),
    Phyrexian (``U/P``, ``G/P``, ``W/U/P``), snow (``S``), and ``X`` while never
    silently flattening complex symbols to generic mana.
    """
    fixed, complex_symbols = read_printed_price(raw)
    mana = checked_mana_vector(fixed, allow_zero=True, label=f"Printed mana price {raw!r}")
    preserved, payment_options = lower_printed_price_options(
        fixed, complex_symbols, allow_snow=True, label=f"Printed mana price {raw!r}",
    )
    return {
        "fixed": mana,
        "complex_symbols": preserved,
        "has_x": "X" in preserved,
        "has_snow": "S" in preserved,
        "has_hybrid_or_phyrexian": any("/" in symbol for symbol in preserved),
        "payment_options": payment_options,
    }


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
    descriptor = closed_carrier(
        ability, KICKER_COST_HANDLER_ID, event="cast.cost", capabilities=(KICKER_CAPABILITY_ID,),
    )
    if descriptor is None:
        return None
    try:
        spec = FixedManaKickerHandler().validate(descriptor)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    if spec.schema_version != 1:
        raise PackError("Native kicker requires schema_version 1")
    return checked_mana_vector(spec.to_dict()["mana_cost"], allow_zero=False, label="Native kicker")


def repeatable_addon(context, ability):
    """Validate one attached fixed-mana Multikicker cast-cost carrier."""
    if context.schema_version < 6 or ability.event != "cast.cost" or ability.active_zone != "all":
        return None
    descriptor = closed_carrier(
        ability, MULTIKICKER_COST_HANDLER, event="cast.cost", capabilities=(MULTIKICKER_CAPABILITY,),
    )
    if descriptor is None:
        return None
    try:
        spec = FixedManaMultikickerHandler().validate(descriptor)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    declared = spec.to_dict()
    if declared.get("schema_version") != 1:
        raise PackError("Native multikicker requires schema_version 1")
    mana = checked_mana_vector(declared["requirements"], allow_zero=False, label="Native multikicker")
    return {
        "slot": 0,
        "instance_id": spec.instance_id,
        "declared": declared,
        "mana": mana,
    }


def verified_repeatable_addons(context):
    """Return verified current-face repeatable add-ons keyed by authored instance_id."""
    if context.schema_version < 6:
        return {}
    bindings = {}
    for source in context.program.abilities:
        if not context.is_current_face(source):
            continue
        binding = repeatable_addon(context, source)
        if binding is None:
            continue
        if (context.current_face is None or context.record.layout != "normal"
                or context.record.faces):
            raise PackError("Native multikicker requires a single normal verified face")
        instance_id = binding["instance_id"]
        if instance_id in bindings or bindings:
            raise PackError("Native price admits at most one repeatable multikicker add-on")
        bindings[instance_id] = binding
    return bindings


def lower_kicker_entry(context, ability):
    """Validate one kicked self-entry +1/+1 counter replacement carrier."""
    if context.schema_version < 6 or ability.event != "zone.change" or ability.active_zone != "all":
        return None
    descriptor = closed_carrier(
        ability, KICKED_ENTRY_HANDLER_ID, event="zone.change", capabilities=(KICKED_ENTRY_CAPABILITY_ID,),
    )
    if descriptor is None:
        return None
    if context.current_face is None or not context.is_current_face(ability):
        raise PackError("Native kicked entry lacks its verified source face")
    try:
        spec = FixedKickedEntryHandler().validate(descriptor)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    if (type(spec.counter_amount) is not int or not 1 <= spec.counter_amount <= 2**31 - 1
            or (spec.keyword is not None and spec.keyword not in _KICKER_ENTRY_KEYWORDS)):
        raise PackError("Native kicked entry counter or keyword is outside the closed family")
    kickers = [
        term for source in context.program.abilities
        if context.is_current_face(source)
        if (term := ordinary_kicker(context, source)) is not None
    ]
    if len(kickers) != 1:
        raise PackError("Native kicked entry requires one unique ordinary kicker carrier on the same face")
    return {
        "kind": "kicked_entry",
        "counter_amount": spec.counter_amount,
        "keyword": spec.keyword,
    }


def lower_escape_lifecycle(context, ability):
    """Validate one printed Escape cast-cost carrier (alternate mana + exile N other graveyard cards)."""
    if context.schema_version < 6 or ability.event != "cast.cost" or ability.active_zone != "all":
        return None
    descriptors = [row for row in ability.handlers if row.get("handler_id") == FIXED_CAST_LIFECYCLE_HANDLER_ID]
    if not any(
        isinstance(row.get("lifecycle"), dict) and row["lifecycle"].get("kind") == "escape"
        for row in descriptors
    ):
        return None
    descriptor = closed_carrier(
        ability,
        FIXED_CAST_LIFECYCLE_HANDLER_ID,
        event="cast.cost",
        capabilities=(
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            ESCAPE_EXILE,
        ),
    )
    face = context.current_face
    if (face is None or not context.is_current_face(ability)
            or context.record.layout != "normal" or context.record.faces):
        raise PackError("Native Escape requires a single normal verified face and closed capabilities")
    try:
        spec = FixedCastLifecycleHandler().validate(descriptor)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    if (spec.schema_version != 3
            or type(spec.exile_count) is not int or not 1 <= spec.exile_count <= 65535
            or spec.mana_cost is None):
        raise PackError("Native Escape requires printed schema_version 3, positive exile count, and fixed mana")
    oracle_lines = face.oracle_text.splitlines()
    line = spec.line_index + 1
    if (line > len(oracle_lines) or oracle_lines[line - 1] != spec.oracle_line
            or (ability.provenance.get("source_span") or {}).get("line") != line
            or ability.ability_id != f"static:front:n{line}"):
        raise PackError("Native Escape does not match its verified printed source line")
    mana = checked_mana_vector(spec.to_dict()["mana_cost"], allow_zero=False, label="Native Escape")
    return {
        "kind": "escape",
        "mana": mana,
        "exile_other_cards": spec.exile_count,
        "ability_id": spec.ability_id,
    }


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
        addons = list(verified_repeatable_addons(context).values()) if context.schema_version >= 6 else []
        if not kickers and not addons and complex_symbols == ["X"] and _separate_fixed_resolution(context, ability):
            # X amount operands and whole-card admission still require a declared price.
            return None
        units = printed_x_units(context, ability, complex_symbols)
        if len(kickers) > 1 or len(addons) > 1 or units and kickers or kickers and addons:
            raise PackError("The native price admits one fixed kicker, one repeatable addon, or one printed X")
        if units:
            price["x_units"] = units
        if kickers:
            price["kicker"] = kickers[0]
        if addons:
            price["addons"] = [{"slot": addons[0]["slot"], "mana": addons[0]["mana"]}]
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
    checked = checked_mana_vector(mana, allow_zero=False, label="Priced mana")
    if (checked["generic"] == 1 and checked["colored"] == [0] * len(COLORS)
            and tap_source is True and sacrifice_source is False
            and isinstance(output, dict) and set(output) == {"kind", "value"}
            and output["kind"] == "fixed_bundle"):
        bundle = output["value"]
        if (type(bundle) is list and len(bundle) == len(COLORS)
                and all(type(quantity) is int and quantity >= 0 for quantity in bundle)
                and sum(bundle) == 2):
            return
    raise PackError("Priced mana requires one generic plus tap and one simultaneous fixed two-unit output")
