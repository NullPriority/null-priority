"""Authenticated single-face cast timing, lifecycle permissions, and fixed alternate prices."""

from collections.abc import Mapping

from quorune.activation_mana_cost import (
    ActivationManaCostOption,
    fixed_complex_activation_mana_options,
)
from quorune.bestow import BESTOW_CAPABILITY_ID, BESTOW_HANDLER_ID, BESTOW_RUNTIME_EVENT
from quorune.cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
    FIXED_CAST_LIFECYCLE_HANDLER_ID,
    FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
    FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
)
from quorune.compiler.casting_activation_metadata_templates import (
    static_self_zone_cast_permission_handler,
)
from quorune.compiler.counter_templates import is_intrinsically_uncounterable_spell
from quorune.compiler.oracle_source_text import without_parenthetical_reminder
from quorune.evoke import EVOKE_CAPABILITY_ID, EVOKE_HANDLER_ID, EVOKE_RUNTIME_EVENT
from quorune.flashback import FLASHBACK_HANDLER_ID, FixedManaFlashbackSpec
from quorune.overload_model import OVERLOAD_CAPABILITY, FixedManaOverloadSpec, overload_body_fingerprint
from quorune.printed_mana_cost_model import PrintedSymbol
from quorune.public_alternative_costs import (
    FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY,
    FIXED_PUBLIC_ALTERNATIVE_COST_EVENT,
    FIXED_PUBLIC_ALTERNATIVE_COST_HANDLER_ID,
)
from quorune.replacement.immutable import thaw_value
from quorune.semantic_runtime.bestow import FixedManaBestowHandler
from quorune.semantic_runtime.cast_costs import (
    EvokeCostHandler,
    FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
    FIXED_SPELL_COST_REDUCTION_EVENT,
    FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
    FixedSpellCostReductionHandler,
    SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
    SELF_SPELL_COST_REDUCTION_HANDLER_ID,
)
from quorune.semantic_runtime.cast_lifecycles import FixedCastLifecycleHandler
from quorune.semantic_runtime.cast_permissions import FLASH_CAST_PERMISSION_HANDLER_ID
from quorune.semantic_runtime.casting_activation_metadata import (
    SELF_PUBLIC_ZONE_CAST_PERMISSION_CAPABILITY,
    SELF_PUBLIC_ZONE_CAST_PERMISSION_HANDLER_ID,
    SELF_ZONE_CAST_PERMISSION_EVENT,
    SelfPublicZoneCastPermissionHandler,
)
from quorune.semantic_runtime.public_alternative_costs import FixedPublicAlternativeCostHandler
from quorune.stack_resolution_authority_model import INTRINSIC_COUNTER_PROHIBITION_TEMPLATE

from .context import COLORS, PackError


FLASH_CAPABILITY = "timing.cast.printed_flash"
FLASHBACK_CAPABILITY = "casting.flashback.fixed_mana"
ESCAPE_EXILE_CAPABILITY = "casting.additional_cost.zone_change.fixed_exile"
FLASH_DESCRIPTOR = {
    "event": "cast.permission",
    "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
    "permission": {"schema_version": 1, "scope": "this_face", "timing": "instant"},
    "schema_version": 1,
}
_MANA_KEYS = frozenset({"GENERIC", *COLORS})
_LIFECYCLE_VERSIONS = {
    "escape": 3,
    "foretell": 3,
    "plot": 3,
    "madness": 1,
    "warp": 1,
}
_LIFECYCLE_ZONE_KINDS = frozenset({"escape", "foretell", "plot"})
_ALT_CONDITIONS = frozenset({
    "always",
    "opponent_lost_life",
    "controller_cast_another_spell",
    "not_your_turn",
    "your_turn",
})
CAST_PERMISSION_HANDLERS = frozenset({
    FLASH_CAST_PERMISSION_HANDLER_ID,
    FLASHBACK_HANDLER_ID,
    SELF_PUBLIC_ZONE_CAST_PERMISSION_HANDLER_ID,
    FIXED_CAST_LIFECYCLE_HANDLER_ID,
    EVOKE_HANDLER_ID,
    BESTOW_HANDLER_ID,
    FIXED_PUBLIC_ALTERNATIVE_COST_HANDLER_ID,
})
_STRICT_HANDLERS = frozenset({
    FLASH_CAST_PERMISSION_HANDLER_ID,
    FLASHBACK_HANDLER_ID,
    SELF_PUBLIC_ZONE_CAST_PERMISSION_HANDLER_ID,
})


def checked_mana_vector(price, *, allow_zero=False, label="Native mana price"):
    """Validate and normalize one bounded ordinary mana vector to wire shape."""
    if (not isinstance(price, Mapping) or set(price) != _MANA_KEYS
            or any(type(value) is not int or not 0 <= value <= 65535 for value in price.values())
            or (not allow_zero and not any(price.values()))):
        qualifier = "nonnegative" if allow_zero else "positive"
        raise PackError(f"{label} requires one {qualifier} bounded ordinary mana vector")
    return {"generic": price["GENERIC"], "colored": [price[color] for color in COLORS]}


def validate_complex_symbols(complex_symbols, *, label="Native complex mana price"):
    """Validate and preserve exact canonical CR 107.4 non-ordinary mana symbols.

    Hybrid (``G/W``), twobrid (``2/R``, ``C/G``), Phyrexian (``U/P``, ``W/U/P``),
    snow (``S``), and ``X`` symbols are returned verbatim in source order without
    ever flattening them to generic mana.
    """
    if not isinstance(complex_symbols, (list, tuple)):
        raise PackError(f"{label} requires a sequence of printed mana symbols")
    preserved = []
    for raw_symbol in complex_symbols:
        if type(raw_symbol) is not str or not raw_symbol or not raw_symbol.isascii():
            raise PackError(f"{label} contains a malformed complex mana symbol {raw_symbol!r}")
        token = raw_symbol.upper()
        try:
            symbol = PrintedSymbol(token)
        except ValueError as error:
            raise PackError(f"{label} contains an invalid printed mana symbol {raw_symbol!r}") from error
        if symbol.token in COLORS or symbol.token.isdigit():
            raise PackError(f"{label} mixes ordinary symbol {raw_symbol!r} into complex_symbols")
        preserved.append(symbol.token)
    return preserved


def expand_complex_mana_options(
    fixed_mana,
    complex_symbols,
    *,
    allow_snow=True,
    label="Native complex mana price",
):
    """Expand fixed hybrid/twobrid/Phyrexian/snow symbols to distinct wire options.

    Returns ``(preserved_symbols, options)`` where each option matches Rust
    ``ActivationPriceOption``: ``{"id": ordinal, "mana": ..., "life": ..., "snow": ...}``.
    Returns ``options=[]`` when ``complex_symbols`` is empty or contains ``"X"``.
    """
    preserved = validate_complex_symbols(complex_symbols, label=label)
    if not preserved or "X" in preserved:
        return preserved, []
    try:
        parsed = fixed_complex_activation_mana_options(fixed_mana, preserved)
    except (TypeError, ValueError) as error:
        raise PackError(f"{label} could not expand complex mana symbols") from error
    if not parsed:
        raise PackError(f"{label} exceeds closed complex mana option expansion bounds")
    seen = set()
    lowered = []
    for ordinal, option in enumerate(parsed):
        if not allow_snow and option.snow_payment != 0:
            raise PackError(f"{label} snow payment options are not admitted natively")
        req = dict(option.requirements)
        mana = checked_mana_vector(req, allow_zero=True, label=label)
        if type(option.life_payment) is not int or not 0 <= option.life_payment <= 2**32 - 1:
            raise PackError(f"{label} life payment is out of bounds")
        if type(option.snow_payment) is not int or not 0 <= option.snow_payment <= 65535:
            raise PackError(f"{label} snow payment is out of bounds")
        key = (mana["generic"], tuple(mana["colored"]), option.life_payment, option.snow_payment)
        if (mana["generic"] == 0 and not any(mana["colored"])
                and option.life_payment == 0 and option.snow_payment == 0) or key in seen:
            raise PackError(f"{label} options must be nonzero and distinct")
        seen.add(key)
        lowered.append({
            "id": ordinal,
            "mana": mana,
            "life": option.life_payment,
            "snow": option.snow_payment,
        })
    return preserved, lowered


def closed_carrier(ability, handler_ids, *, event=None, active_zone="all", capabilities=()):
    """Return the unique handler descriptor on a closed, trusted, side-effect-free ability."""
    wanted = {handler_ids} if isinstance(handler_ids, str) else set(handler_ids)
    rows = [row for row in ability.handlers if row.get("handler_id") in wanted]
    if not rows:
        return None
    if (len(rows) != 1 or len(ability.handlers) != 1
            or (event is not None and ability.event != event)
            or (active_zone is not None and ability.active_zone != active_zone)
            or ability.trust_level != "trusted" or ability.requires_arbiter
            or ability.effects or ability.target_schema is not None
            or ability.cost_schema is not None or ability.event_condition is not None
            or ability.destination is not None or ability.trigger_limit is not None):
        raise PackError(f"Handler {sorted(wanted)!r} requires a single closed trusted carrier")
    if capabilities and not set(capabilities) <= set(ability.capability_dependencies):
        raise PackError(f"Handler {sorted(wanted)!r} lacks required capabilities {sorted(capabilities)!r}")
    return rows[0]


def _verify_front_source_line(context, ability, line, oracle_line, label):
    face = context.current_face
    if (face is None or face.face_id != "front" or not context.is_current_face(ability)
            or context.record.layout != "normal" or context.record.faces):
        raise PackError(f"{label} requires a single normal verified front face")
    oracle_lines = face.oracle_text.splitlines()
    if (type(line) is not int or not 1 <= line <= len(oracle_lines)
            or oracle_lines[line - 1] != oracle_line
            or (ability.provenance.get("source_span") or {}).get("line") != line
            or ability.ability_id != f"static:front:n{line}"):
        raise PackError(f"{label} does not match its verified printed source line")


def lower(context, ability):
    """Return one source-verified permission or defer unrelated components."""
    if context.schema_version < 5:
        return None
    if (context.schema_version >= 6
            and ability.provenance.get("template_id") == INTRINSIC_COUNTER_PROHIBITION_TEMPLATE):
        return _intrinsic_counter_prohibition(context, ability)
    rows = [row for row in ability.handlers if row.get("handler_id") in CAST_PERMISSION_HANDLERS]
    if not rows:
        return None
    raw = rows[0]
    handler_id = raw["handler_id"]
    if handler_id in _STRICT_HANDLERS:
        descriptor = closed_carrier(ability, _STRICT_HANDLERS, active_zone=None)
        if context.current_face is None or context.current_face.face_id != "front":
            raise PackError("Native cast permission requires a single closed face-local authority")
        if handler_id == FLASH_CAST_PERMISSION_HANDLER_ID:
            return _printed_flash(context, ability, descriptor)
        if handler_id == SELF_PUBLIC_ZONE_CAST_PERMISSION_HANDLER_ID:
            return _self_public_cast(context, ability, descriptor)
        return _fixed_flashback(context, ability, descriptor)

    if context.schema_version < 6 or len(rows) != 1:
        return None
    if handler_id == FIXED_CAST_LIFECYCLE_HANDLER_ID:
        return lower_fixed_lifecycle(context, ability, raw)
    if handler_id == EVOKE_HANDLER_ID:
        return _evoke_permission(context, ability, raw)
    if handler_id == BESTOW_HANDLER_ID:
        return _bestow_permission(context, ability, raw)
    if handler_id == FIXED_PUBLIC_ALTERNATIVE_COST_HANDLER_ID:
        return _alternative_fixed_mana(context, ability, raw)
    return None


def _intrinsic_counter_prohibition(context, ability):
    face = context.current_face
    span = ability.provenance.get("source_span") or {}
    start, end, line = span.get("start"), span.get("end"), span.get("line")
    if (face is None or face.face_id != "front" or context.record.layout != "normal"
            or context.record.faces or not context.is_current_face(ability)
            or type(start) is not int or type(end) is not int or type(line) is not int
            or not 0 <= start < end <= len(face.oracle_text)
            or line != face.oracle_text.count("\n", 0, start) + 1
            or ability.ability_id != f"static:front:n{line}"
            or ability.key != f"{context.record.oracle_id}:{ability.ability_id}"
            or ability.event != "continuous" or ability.active_zone != "stack"
            or ability.trust_level != "trusted" or ability.requires_arbiter
            or ability.effects or ability.handlers or ability.target_schema is not None
            or ability.cost_schema is not None or ability.event_condition is not None
            or ability.destination is not None or ability.trigger_limit is not None
            or set(ability.capability_dependencies) != {"stack.counter.prohibition.intrinsic"}
            or set(ability.coverage) != {"generated_oracle_ir", "activated_ability", "counter"}):
        raise PackError("Intrinsic counter prohibition requires its exact face-local stack declaration")
    text = face.oracle_text
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", start)
    line_end = len(text) if line_end < 0 else line_end
    if (start != line_start or end != line_end
            or not is_intrinsically_uncounterable_spell(without_parenthetical_reminder(text[start:end]))):
        raise PackError("Intrinsic counter prohibition does not match the complete printed line")
    return {"kind": "cast_permission", "permission": {"kind": "cannot_be_countered"}}


def _printed_flash(context, ability, descriptor):
    span = ability.provenance.get("source_span") or {}
    start, end, line = span.get("start"), span.get("end"), span.get("line")
    text = context.current_face.oracle_text
    if (type(line) is not int or line <= 0 or type(start) is not int or type(end) is not int
            or not 0 <= start < end <= len(text)
            or without_parenthetical_reminder(text[start:end]).casefold() != "flash"
            or ability.ability_id != f"static:front:n{line}:flash"
            or ability.event != "cast.permission" or ability.active_zone != "playable"
            or ability.provenance.get("template_id") != "printed-flash-cast-permission-v1"
            or set(ability.capability_dependencies) != {FLASH_CAPABILITY}
            or descriptor != FLASH_DESCRIPTOR):
        raise PackError("Printed Flash timing does not match the stock single-face source row")
    return {"kind": "cast_permission", "permission": {"kind": "printed_flash"}}


def _fixed_flashback(context, ability, descriptor):
    if (ability.event != "cast.cost" or ability.active_zone != "all"
            or ability.provenance.get("template_id") != "ordinary-fixed-mana-flashback-v1"
            or set(ability.capability_dependencies) != {FLASHBACK_CAPABILITY}
            or set(descriptor) != {"event", "handler_id", "schema_version", "flashback",
                                   "requires_complete_card_program"}
            or descriptor["event"] != "cast.cost" or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != 1
            or descriptor["requires_complete_card_program"] is not True):
        raise PackError("Flashback requires the trusted fixed-mana cast-cost carrier")
    try:
        proof = FixedManaFlashbackSpec.from_dict(descriptor["flashback"])
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error

    line = proof.line_index + 1
    oracle_lines = context.current_face.oracle_text.splitlines()
    price = proof.to_dict()["mana_cost"]
    mana = checked_mana_vector(price, allow_zero=True, label="Flashback")
    if (proof.to_dict() != descriptor["flashback"] or proof.life_payment is not None
            or proof.owned_commander_reduction
            or line > len(oracle_lines) or oracle_lines[line - 1] != proof.oracle_line
            or (ability.provenance.get("source_span") or {}).get("line") != line
            or ability.ability_id != f"static:front:n{line}"):
        raise PackError("Flashback is outside the bound fixed-mana-only source line")
    return {
        "kind": "cast_permission",
        "permission": {"kind": "flashback", "mana": mana},
    }


def _self_public_cast(context, ability, descriptor):
    span = ability.provenance.get("source_span") or {}
    start, end, line = span.get("start"), span.get("end"), span.get("line")
    text = context.current_face.oracle_text
    if (type(line) is not int or line <= 0 or type(start) is not int or type(end) is not int
            or not 0 <= start < end <= len(text) or ability.ability_id != f"static:front:n{line}"
            or ability.event != SELF_ZONE_CAST_PERMISSION_EVENT or ability.active_zone != "all"
            or ability.provenance.get("template_id") != "self-public-zone-cast-v1"
            or set(ability.capability_dependencies) != {SELF_PUBLIC_ZONE_CAST_PERMISSION_CAPABILITY}):
        raise PackError("Public-zone cast permission must bind its exact source and face")
    try:
        SelfPublicZoneCastPermissionHandler().validate(descriptor)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    verified = static_self_zone_cast_permission_handler(without_parenthetical_reminder(text[start:end]))
    if verified != ("self-public-zone-cast-v1", descriptor, SELF_PUBLIC_ZONE_CAST_PERMISSION_CAPABILITY):
        raise PackError("Public-zone cast permission does not match its source line")
    return {"kind": "cast_permission", "permission": {
        "kind": "printed_public_zones", "zones": descriptor["source_zones"],
    }}


def lower_fixed_lifecycle(context, ability, descriptor):
    """Validate and lower one closed fixed-mana lifecycle (Escape/Foretell/Plot/Madness/Warp)."""
    lifecycle = descriptor.get("lifecycle")
    if not isinstance(lifecycle, Mapping):
        return None
    kind = lifecycle.get("kind")
    expected_version = _LIFECYCLE_VERSIONS.get(kind)
    if expected_version is None or lifecycle.get("schema_version") != expected_version:
        return None
    if lifecycle.get("mana_cost") is None or lifecycle.get("additional_costs"):
        return None
    required_caps = [FIXED_CAST_LIFECYCLE_CAPABILITY_ID]
    if kind in _LIFECYCLE_ZONE_KINDS:
        required_caps.append(FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID)
    if kind == "escape":
        required_caps.append(ESCAPE_EXILE_CAPABILITY)
    checked = closed_carrier(
        ability,
        FIXED_CAST_LIFECYCLE_HANDLER_ID,
        event=FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
        capabilities=required_caps,
    )
    try:
        proof = FixedCastLifecycleHandler().validate(checked)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    if proof.mana_cost is None or proof.additional_costs or proof.counter_count is not None:
        raise PackError(f"Native {kind} requires fixed ordinary mana only")
    _verify_front_source_line(context, ability, proof.line_index + 1, proof.oracle_line, f"Native {kind}")
    if kind == "escape":
        if type(proof.exile_count) is not int or not 1 <= proof.exile_count <= 65535:
            raise PackError("Native Escape requires a positive bounded graveyard exile count")
        mana = checked_mana_vector(thaw_value(proof.mana_cost), allow_zero=False, label="Native Escape")
        return {
            "kind": "cast_permission",
            "permission": {"kind": "escape", "mana": mana, "exile_other_count": proof.exile_count},
        }
    if proof.exile_count is not None:
        raise PackError(f"Native {kind} cannot carry a graveyard exile count")
    mana = checked_mana_vector(thaw_value(proof.mana_cost), allow_zero=True, label=f"Native {kind}")
    return {"kind": "cast_permission", "permission": {"kind": kind, "mana": mana}}


def _evoke_permission(context, ability, descriptor):
    raw_evoke = descriptor.get("evoke")
    if (not isinstance(raw_evoke, Mapping) or raw_evoke.get("schema_version") != 1
            or not isinstance(raw_evoke.get("mana_variants"), list)
            or len(raw_evoke["mana_variants"]) != 1):
        return None
    checked = closed_carrier(
        ability,
        EVOKE_HANDLER_ID,
        event=EVOKE_RUNTIME_EVENT,
        capabilities=(EVOKE_CAPABILITY_ID,),
    )
    try:
        proof = EvokeCostHandler().validate(checked)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    if len(proof.mana_variants) != 1:
        raise PackError("Native Evoke requires one fixed non-hybrid mana cost")
    _verify_front_source_line(context, ability, proof.line_index + 1, proof.oracle_line, "Native Evoke")
    mana = checked_mana_vector(thaw_value(proof.mana_variants[0]), allow_zero=True, label="Native Evoke")
    return {"kind": "cast_permission", "permission": {"kind": "evoke", "mana": mana}}


def _bestow_permission(context, ability, descriptor):
    raw_bestow = descriptor.get("bestow")
    if not isinstance(raw_bestow, Mapping) or raw_bestow.get("schema_version") != 1:
        return None
    checked = closed_carrier(
        ability,
        BESTOW_HANDLER_ID,
        event=BESTOW_RUNTIME_EVENT,
        capabilities=(BESTOW_CAPABILITY_ID,),
    )
    try:
        proof = FixedManaBestowHandler().validate(checked)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    _verify_front_source_line(context, ability, proof.line_index + 1, proof.oracle_line, "Native Bestow")
    mana = checked_mana_vector(thaw_value(proof.mana_cost), allow_zero=True, label="Native Bestow")
    return {"kind": "cast_permission", "permission": {"kind": "bestow", "mana": mana}}


def _alternative_fixed_mana(context, ability, descriptor):
    raw_alt = descriptor.get("alternative_cost")
    if not isinstance(raw_alt, Mapping):
        return None
    raw_cond = raw_alt.get("condition")
    if (raw_alt.get("kind") not in {"spectacle", "plain"}
            or raw_alt.get("additional_costs") != []
            or raw_alt.get("cost_text") is None
            or not isinstance(raw_cond, Mapping)
            or raw_cond.get("schema_version") != 1
            or raw_cond.get("kind") not in _ALT_CONDITIONS):
        return None
    checked = closed_carrier(
        ability,
        FIXED_PUBLIC_ALTERNATIVE_COST_HANDLER_ID,
        event=FIXED_PUBLIC_ALTERNATIVE_COST_EVENT,
        capabilities=(FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY,),
    )
    try:
        proof = FixedPublicAlternativeCostHandler().validate(checked)
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    if proof.additional_costs or proof.cost_text is None:
        raise PackError("Native alternative cast cost requires fixed ordinary mana only")
    _verify_front_source_line(
        context, ability, proof.line_index + 1, proof.oracle_line, f"Native {proof.kind.value}",
    )
    mana = checked_mana_vector(dict(proof.mana_requirements), allow_zero=True, label=f"Native {proof.kind.value}")
    if proof.kind.value == "spectacle":
        return {"kind": "cast_permission", "permission": {"kind": "spectacle", "mana": mana}}
    return {
        "kind": "cast_permission",
        "permission": {
            "kind": "alternative_fixed_mana",
            "mana": mana,
            "condition": proof.condition.kind.value,
        },
    }


def lower_cost_modifier(context, ability):
    """Unified entry point for self-public and fixed-query spell cost reductions."""
    if context.schema_version < 3 or ability.event != FIXED_SPELL_COST_REDUCTION_EVENT:
        return None
    if any(row.get("handler_id") == SELF_SPELL_COST_REDUCTION_HANDLER_ID for row in ability.handlers):
        from . import quantities
        from quorune.object_predicate import ObjectQuerySpec
        from .predicates import lower_object_predicate

        closed_carrier(
            ability,
            SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            event=FIXED_SPELL_COST_REDUCTION_EVENT,
            capabilities=(SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,),
        )
        term = quantities.lower_public_count_reduction(ability, schema_version=context.schema_version)
        if term is None:
            return None
        return {
            "kind": "cast_cost",
            "modifier": {
                "predicate": lower_object_predicate(ObjectQuerySpec().to_dict(), zones=["stack"]),
                "generic_reduction": term["generic_per"],
                "quantity": term["quantity"],
                "applies_to_self": True,
            },
        }
    descriptor = closed_carrier(
        ability,
        FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
        event=FIXED_SPELL_COST_REDUCTION_EVENT,
        active_zone="battlefield",
        capabilities=(FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,),
    )
    if descriptor is None or type(descriptor.get("schema_version")) is not int or descriptor["schema_version"] != 3:
        return None
    try:
        typed = FixedSpellCostReductionHandler().validate(descriptor)
    except (TypeError, ValueError) as error:
        raise PackError("invalid typed fixed spell price modifier") from error
    if (typed.to_dict() != descriptor["modifier"] or typed.affected_controller.value != "source_controller"
            or typed.ordinal.value != "any" or typed.turn_relation.value != "any"
            or typed.cast_origin_zones or typed.excluded_cast_origin_zones or typed.multiplier is not None
            or typed.minimum_mana_value is not None or typed.maximum_mana_value is not None
            or typed.spell_qualification is not None or typed.requires_x_cost
            or len(typed.predicates_any) != 1 or len(typed.mana_adjustment) != 1):
        raise PackError("fixed spell reduction has unrepresented ordinal, origin, union or price terms")
    (symbol, adjustment), = typed.mana_adjustment
    if symbol != "GENERIC" or not -65535 <= adjustment < 0:
        raise PackError("only fixed generic spell discounts are admitted")
    return {"typed": typed, "generic_reduction": -adjustment}


def overload_price(context, ability):
    """Verify the shared stock price and both actual authored spell bodies."""
    raw = ability.cost_schema
    if context.schema_version < 5 or not isinstance(raw, dict) or "overload" not in raw:
        return None
    face = context.current_face
    if (set(raw) != {"overload"} or face is None or face.face_id != "front"
            or context.record.layout != "normal" or context.record.faces):
        raise PackError("Overload needs its exact fixed single-face price envelope")
    try:
        proof = FixedManaOverloadSpec.from_dict(raw["overload"])
    except (TypeError, ValueError) as error:
        raise PackError(str(error)) from error
    normal_id = f"spell:{face.face_id}"
    alternate_id = f"{normal_id}:overload"
    matching = {candidate.ability_id: candidate for candidate in context.program.abilities
                if context.is_current_face(candidate) and candidate.ability_id in {normal_id, alternate_id}}
    if set(matching) != {normal_id, alternate_id} or ability.ability_id not in matching:
        raise PackError("Overload lost its exact normal or alternate spell source slot")
    normal, alternate = matching[normal_id], matching[alternate_id]
    for candidate in (normal, alternate):
        if (candidate.key != f"{context.record.oracle_id}:{candidate.ability_id}"
                or candidate.cost_schema != raw or candidate.event != "resolve" or candidate.active_zone != "stack"
                or candidate.destination != "graveyard" or candidate.handlers or not candidate.effects
                or candidate.trust_level != "trusted" or candidate.requires_arbiter
                or OVERLOAD_CAPABILITY not in candidate.capability_dependencies):
            raise PackError("Overload source slots have different authored price or scope")
    if (not isinstance(normal.target_schema, dict) or "modes" in normal.target_schema
            or alternate.target_schema is not None
            or overload_body_fingerprint(normal.effects, normal.target_schema) != proof.normal_fingerprint
            or overload_body_fingerprint(alternate.effects, alternate.target_schema) != proof.overloaded_fingerprint):
        raise PackError("Overload requires exact targeted and untargeted native bodies")
    return checked_mana_vector(proof.requirements, allow_zero=True, label="Overload")


def overload_mana(context, ability):
    if not ability.ability_id.endswith(":overload"):
        return None
    return overload_price(context, ability)
