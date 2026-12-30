"""Lower source-bound ordinary priority activations and fixed casting reductions."""

from quorune.characteristic_evaluation import type_parts
from quorune.object_predicate import ObjectQuerySpec
from quorune.cycling_abilities import CYCLING_HANDLER_ID, OrdinaryCyclingAbilitySpec

from quorune.semantic_runtime.cast_costs import FixedSpellCostReductionHandler

from .context import COLORS, PackError
from .predicates import lower_object_predicate
from . import activation_extensions, costs, library, quantities, targets
ZERO = dict.fromkeys(("GENERIC", *COLORS), 0)
CATALOG = "activation.catalog.pinned.v1"
FIXED = "ability.activated.mana.fixed-output.v1"
IDENTITY = "ability.activated.mana.commander-identity.v1"
EQUIP = "attachment.equip.fixed_mana"
REDUCTION = "modification.cast-cost.fixed-query.v1"

COMMON_COST = {
    "complex_symbols": [],
    "discard_source": False,
    "exile_source": False,
    "untap_source": False,
    "life_payment": 0,
    "energy_payment": 0,
    "loyalty_delta": None,
    "choices": [],
    "uncompiled_costs": [],
}

CATALOG_DEFAULTS = {
    **COMMON_COST,
    "activation_conditions": [],
    "activation_limit": None,
    "crew_threshold": None,
    "dynamic_mana_output": None,
    "generic_reduction_per_legendary_creature": 0,
    "library_search_types": [],
    "mana_spend_restriction": None,
    "schema_version": 1,
    "zones": ["battlefield"],
}

SOURCE_FIELDS = ("ability_id", "line_index", "oracle_line", "cost_text", "effect_text")

EQUIP_TARGET = {"categories": ["permanent"], "controller": "you", "count": 1,
                "creature": True, "zones": ["battlefield"]}


def _vector(raw, symbols, maximum):
    if not isinstance(raw, dict) or set(raw) != set(symbols):
        raise PackError("Expected a complete typed mana vector")
    if any(type(quantity) is not int or not 0 <= quantity <= maximum for quantity in raw.values()):
        raise PackError("Mana vector contains an invalid quantity")
    return raw


def _activated(cost, result, *, timing="priority", restriction=None, access=None, requirements=None):
    payload = {"timing": timing, "cost": cost, "result": result}
    if restriction is not None:
        payload["spend_restriction"] = restriction
    if access is not None:
        payload["access"] = access
    if requirements:
        payload["requirements"] = requirements
    return {"kind": "activated", "activation": payload}


def _cost(mana, *, tap_source, sacrifice_source):
    return {"mana": {"generic": mana["GENERIC"], "colored": [mana[color] for color in COLORS]},
            "tap_source": tap_source, "sacrifice_source": sacrifice_source}


def _mana(output):
    return {"kind": "mana", "value": output}


def fixed_one(color):
    if color not in COLORS:
        raise PackError("Intrinsic mana output has an unknown color")
    bundle = [int(symbol == color) for symbol in COLORS]
    return _activated(_cost(ZERO, tap_source=True, sacrifice_source=False),
                      _mana({"kind": "fixed_bundle", "value": bundle}))


def _metadata(context, ability, raw):
    meta = {field: raw.get(field) for field in SOURCE_FIELDS}
    suffix = meta["ability_id"]
    identity = ability.ability_id == f"ability:{suffix}" or (
        raw.get("builtin_semantic_key") == "builtin:equip"
        and ability.ability_id == f"ability:catalog:front:{suffix}"
    )
    face = context.current_face
    if (not identity and context.schema_version >= 4 and context.record.layout == "modal_dfc"
            and face is not None and context.is_current_face(ability)
            and type(suffix) is str and suffix.startswith("ab")
            and suffix[2:].isascii() and suffix[2:].isdigit()):
        # The stock compiler qualifies a colliding activation slot by its face.
        qualified = f"ability:{suffix}:face:{face.face_id}"
        identity = (ability.ability_id == qualified
                    and ability.key == f"{context.record.oracle_id}:{qualified}"
                    and raw.get("builtin_semantic_key") == ability.key)
    if (type(meta["ability_id"]) is not str or not meta["ability_id"]
            or not identity
            or type(meta["line_index"]) is not int or meta["line_index"] < 0
            or any(type(meta[field]) is not str for field in ("oracle_line", "cost_text", "effect_text"))):
        raise PackError("Activation catalog does not name the bound source ability")
    return meta


def _fixed_modes(modes):
    if type(modes) is not list or not modes:
        raise PackError("Fixed mana provider has no declared output modes")
    bundles = []
    for mode in modes:
        if not isinstance(mode, dict) or set(mode) != {"bundle"}:
            raise PackError("A mana mode carries an unported restriction or result")
        raw = _vector(mode["bundle"], COLORS, 2**32 - 1)
        bundle = [raw[color] for color in COLORS]
        if not any(bundle) or bundle in bundles:
            raise PackError("Fixed mana modes must be positive and distinct")
        bundles.append(bundle)
    if len(bundles) == 1:
        return {"kind": "fixed_bundle", "value": bundles[0]}
    if any(sum(bundle) != 1 for bundle in bundles):
        raise PackError("Alternative multi-unit bundles require a different funding closure")
    colors = [name for index, name in enumerate(COLORS.values()) if any(bundle[index] for bundle in bundles)]
    return {"kind": "one_from", "value": {"kind": "fixed_colors", "value": colors}}


def _mana_result(ability, descriptor, raw, meta, mana):
    authority = set(ability.capability_dependencies)
    tag = descriptor.get("handler_id")
    expected = {"handler_id": tag, "schema_version": 1, "event": "activate"}
    body = {**meta, "mana_cost": mana, "tap_source": True, "sacrifice_source": False, "life_payment": 0}
    if tag == FIXED:
        raw_modes = raw.get("fixed_mana_outputs")
        output = _fixed_modes(raw_modes)
        restriction = raw.get("mana_spend_restriction")
        expected["ability"] = {**body, "modes": raw_modes}
        if restriction is not None:
            expected["ability"]["spend_restriction"] = restriction
        if (descriptor != expected or raw.get("color_set_mana_output") is not None
                       or "mana.activated.fixed_output" not in authority):
            raise PackError("Fixed output and activation catalog must agree")
        return _mana(output)
    if tag == IDENTITY:
        if raw.get("mana_spend_restriction") is not None:
            raise PackError("Commander identity has no supported combined spending restriction")
        expected["ability"] = {**body, "relation": "commander_identity", "selection": "choose_one", "query": None}
        if (descriptor != expected or raw.get("color_set_mana_output") != expected["ability"]
                or raw.get("fixed_mana_outputs") != []
                or not {"mana.activated.color_set", "mana.activated.commander_identity"} <= authority):
            raise PackError("Commander identity and activation catalog must agree")
        return _mana({"kind": "one_from", "value": {"kind": "commander_identity"}})
    raise PackError("The mana source has no admitted native output authority")


def _canonical_equip(context, ability, descriptor, expected, raw, mana):
    if raw["builtin_semantic_key"] != "builtin:equip":
        return False
    if context.current_face is None:
        raise PackError("Equipment activation requires the verified source face")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    authorization = [
        sibling for sibling in context.program.abilities
        if sibling is not ability and sibling.trust_level == "trusted"
        and sibling.active_zone == "battlefield"
        and context.is_current_face(sibling)
        and (sibling.provenance.get("source_span") or {}).get("line") == raw["line_index"] + 1
        and sibling.provenance.get("template_id") == "printed-keyword-list-v1"
        and EQUIP in sibling.capability_dependencies
        and set(sibling.coverage) == {"generated_oracle_ir", "activated_ability", "equip"}
        and not sibling.handlers and not sibling.effects
        and sibling.target_schema is None and sibling.cost_schema is None
    ]
    return (
        "artifact" in types and "equipment" in subtypes and len(authorization) == 1
        and
        descriptor == {"handler_id": CATALOG, "schema_version": 1, "event": "activate", "ability": expected}
        and raw["builtin_semantic_key"] == "builtin:equip"
        and raw["target_schema"] == EQUIP_TARGET
        and raw["sorcery_speed"] is True
        and not raw["tap_source"] and not raw["sacrifice_source"]
        and (context.schema_version >= 4 or any(mana.values()))
        and ability.cost_schema is None and ability.target_schema is None and not ability.effects
    )


def _cycling(context, ability):
    if (context.schema_version < 4 or ability.active_zone != "hand"
            or ability.event_condition is not None or ability.trigger_limit is not None
            or ability.destination is not None or len(ability.handlers) != 2
            or ability.target_schema is not None
            or list(ability.effects) != [{"op": "draw", "count": 1, "player": "$controller", "private": True}]
            or not {"activation.cycling.hand", "zone.draw.library_to_hand"} <= set(ability.capability_dependencies)):
        raise PackError("Only fixed ordinary Cycling from the payer's hand is supported")
    by_id = {row.get("handler_id"): row for row in ability.handlers}
    if set(by_id) != {CYCLING_HANDLER_ID, CATALOG}:
        raise PackError("Cycling requires its source and pinned ability catalog")
    descriptor, catalog = by_id[CYCLING_HANDLER_ID], by_id[CATALOG]
    try:
        spec = OrdinaryCyclingAbilitySpec.from_dict(descriptor.get("ability"))
    except (TypeError, ValueError) as error:
        raise PackError("Invalid ordinary Cycling source operand") from error
    encoded = spec.to_dict()
    if set(encoded) != {"ability_id", "line_index", "oracle_line", "cost_text", "mana_cost"}:
        raise PackError("Cycling operand adds an unsupported price or access clause")
    if descriptor != {"handler_id": CYCLING_HANDLER_ID, "schema_version": 1, "event": "activate", "ability": encoded}:
        raise PackError("Cycling descriptor has a changed authority envelope")
    mana = _vector(encoded["mana_cost"], ZERO, 2**16 - 1)
    raw = catalog.get("ability", {})
    meta = _metadata(context, ability, raw)
    expected = {
        **CATALOG_DEFAULTS, **meta, "zones": ["hand"], "discard_source": True, "mana": mana,
        "builtin_semantic_key": ability.key, "tap_source": False, "sacrifice_source": False,
        "mana_ability": False, "sorcery_speed": False, "fixed_mana_outputs": [],
        "color_set_mana_output": None, "target_schema": None,
    }
    expected_cost = {
        **COMMON_COST, "discard_source": True, "mana": mana, "tap_source": False,
        "sacrifice_source": False, "text": meta["cost_text"], "source_counter_removal_cost": None,
    }
    if (not any(mana.values()) or any(meta[key] != encoded[key] for key in ("ability_id", "line_index", "oracle_line", "cost_text"))
            or ability.cost_schema != expected_cost
            or catalog != {"handler_id": CATALOG, "schema_version": 1, "event": "activate", "ability": expected}):
        raise PackError("Cycling's exact hand discard and fixed mana catalog disagree")
    result = _activated(_cost(mana, tap_source=False, sacrifice_source=False), {"kind": "stack"})
    result["activation"]["access"] = "cycling_hand"
    return result


def verified_cycling_shadow(context, shell):
    """A structural catalog duplicate corroborates, never emits, the real activation."""
    if (context.schema_version < 4 or shell.event != "activate" or shell.active_zone != "hand"
            or shell.effects or shell.cost_schema is not None or shell.target_schema is not None
            or shell.capability_dependencies or len(shell.handlers) != 1):
        return None
    row, = shell.handlers
    alias = row.get("ability", {})
    if row.get("handler_id") != CATALOG or alias.get("builtin_semantic_key") is not None:
        return None
    candidates = []
    for ability in context.program.abilities:
        if ability is shell or ability.active_zone != "hand":
            continue
        for handler in ability.handlers:
            if handler.get("handler_id") == CATALOG and handler.get("ability", {}).get("ability_id") == alias.get("ability_id"):
                candidates.append((ability, handler))
    if len(candidates) != 1:
        return None
    ability, expected = candidates[0]
    _cycling(context, ability)
    price = expected["ability"]["cost_text"]
    shadow_price = f"{price}, Discard this card"
    carrier = {
        **expected["ability"],
        "builtin_semantic_key": None,
        "cost_text": shadow_price,
        "oracle_line": f"{shadow_price}: Draw a card.",
    }
    return ability.key if row == {**expected, "ability": carrier} else None


def object_costs(context, ability):
    if context.schema_version < 5 or ability.event != "activate":
        return None
    rows = [handler["ability"] for handler in ability.handlers if handler.get("handler_id") == CATALOG]
    if len(rows) != 1:
        raise PackError("Selected activation costs require the unique pinned catalog")
    return activation_extensions.selected_goblin_payment(
        ability, rows[0].get("choices"), schema_version=context.schema_version,
    )


def lower(context, ability):
    """Return the kind of a checked activation. Common lowering owns its effect order."""
    if ability.event != "activate":
        return None
    if ability.active_zone == "hand" and context.schema_version >= 4:
        return _cycling(context, ability)
    graveyard = context.schema_version >= 5 and ability.active_zone == "graveyard"
    if (not graveyard and ability.active_zone != "battlefield" or ability.destination is not None
            or ability.trigger_limit is not None or ability.event_condition is not None):
        raise PackError("Activation requires the ordinary battlefield window")
    catalogs = [handler for handler in ability.handlers if handler.get("handler_id") == CATALOG]
    if len(catalogs) != 1:
        raise PackError("Activation must have a unique pinned catalog entry")
    catalog = catalogs[0]
    raw = catalog.get("ability")
    if not isinstance(raw, dict):
        raise PackError("Malformed activation catalog operands")
    meta = _metadata(context, ability, raw)
    mana = _vector(raw.get("mana"), ZERO, 2**16 - 1)
    names = ("tap_source", "sacrifice_source", "mana_ability", "sorcery_speed")
    if any(type(raw.get(name)) is not bool for name in names):
        raise PackError("Activation catalog flags must be booleans")
    expected = {**CATALOG_DEFAULTS, **meta, "mana": mana,
                "target_schema": raw.get("target_schema"), "builtin_semantic_key": raw.get("builtin_semantic_key"),
                "fixed_mana_outputs": raw.get("fixed_mana_outputs"),
                "color_set_mana_output": raw.get("color_set_mana_output"),
                "mana_spend_restriction": raw.get("mana_spend_restriction"),
                **{name: raw[name] for name in names}}
    authorities = [handler for handler in ability.handlers if handler is not catalog]
    access, supplemental, chosen_output = None, None, None
    requirements = {}
    if context.schema_version >= 5:
        if graveyard:
            if len(authorities) != 1:
                raise PackError("Graveyard activation requires its unique self-return authority")
            access = activation_extensions.own_graveyard_return(ability, authorities[0], raw)
            expected["zones"] = ["graveyard"]
        supplemental = object_costs(context, ability)
        if supplemental is not None:
            expected["choices"] = raw["choices"]
        counter = activation_extensions.source_counter(ability, raw.get("source_counter_removal_cost"))
        if counter is not None:
            requirements["source_counter"] = counter
            expected["source_counter_removal_cost"] = raw["source_counter_removal_cost"]
        conditions = raw.get("activation_conditions")
        if conditions != []:
            if not isinstance(conditions, list) or len(conditions) != 1:
                raise PackError("Activation needs one exact shared public condition")
            requirements["condition"] = quantities.lower_activation_condition(
                conditions[0], schema_version=context.schema_version,
            )
            expected["activation_conditions"] = conditions
        if raw.get("dynamic_mana_output") is not None:
            if not raw["mana_ability"] or len(authorities) != 1:
                raise PackError("Dynamic mana needs one exact activated production authority")
            chosen_output = activation_extensions.source_chosen_color(ability, authorities[0], raw)
            expected["dynamic_mana_output"] = raw["dynamic_mana_output"]
        if (requirements or supplemental is not None) and (graveyard or raw["mana_ability"]):
            raise PackError("This activation's checked conditions or selected prices require a battlefield stack ability")
    search = raw.get("library_search_types")
    if search != []:
        if (context.schema_version < 4 or search != ["basic land"]
                or raw["mana_ability"] or raw["sorcery_speed"]
                or (context.schema_version < 5 and not raw["tap_source"]) or not raw["sacrifice_source"]
                or ability.target_schema is not None or len(ability.effects) != 1
                or library.lower(context, ability.effects[0], []) is None):
            raise PackError("The activation's exact typed basic-land search body was not corroborated")
        expected["library_search_types"] = search
    expected_handler = {"handler_id": CATALOG, "schema_version": 1, "event": "activate", "ability": expected}
    if catalog != expected_handler:
        raise PackError("Activation catalog retains an unported condition, payment or handler field")
    cost = _cost(mana, tap_source=raw["tap_source"], sacrifice_source=raw["sacrifice_source"])
    restriction = raw["mana_spend_restriction"]
    if restriction is not None and (
        context.schema_version < 4 or restriction != "creature_spell_only" or not raw["mana_ability"]
        or "mana.activated.restricted_fixed_output" not in ability.capability_dependencies
    ):
        raise PackError("Mana restriction lacks its exact V4 creature-only producer proof")

    if _canonical_equip(context, ability, catalog, expected, raw, mana):
        if len(ability.handlers) != 1 or requirements or supplemental is not None:
            raise PackError("Equip source carries an unported activation handler")
        return _activated(cost, {"kind": "stack"}, timing="sorcery")

    expected_cost = {**COMMON_COST, "mana": mana, "tap_source": raw["tap_source"],
                     "sacrifice_source": raw["sacrifice_source"], "text": meta["cost_text"],
                     "source_counter_removal_cost": raw.get("source_counter_removal_cost")}
    if supplemental is not None:
        expected_cost["choices"] = ability.cost_schema["choices"]
    if (raw.get("builtin_semantic_key") != ability.key or ability.cost_schema != expected_cost
            or ability.target_schema != raw["target_schema"] or raw["sorcery_speed"]):
        raise PackError("Activation price, targets or timing differ from source declarations")
    if raw["mana_ability"]:
        if (len(authorities) != 1 or not raw["tap_source"] or raw["sacrifice_source"]
                or ability.effects or ability.target_schema is not None):
            raise PackError("The admitted mana source requires a closed tap price and no result rider")
        result = chosen_output or _mana_result(ability, authorities[0], raw, meta, mana)
        if any(mana.values()):
            if context.schema_version < 3:
                raise PackError("Priced mana requires the current native bundle version")
            costs.check_priced_mana_input(
                mana, tap_source=raw["tap_source"], sacrifice_source=raw["sacrifice_source"],
                output=result["value"],
            )
        if restriction is not None and (any(mana.values()) or result != _mana({
            "kind": "one_from", "value": {"kind": "fixed_colors", "value": list(COLORS.values())[:5]},
        })):
            raise PackError("Restricted tap requires a wholly fixed five-color output domain")
        return _activated(cost, result, restriction=restriction)
    if access is not None:
        return _activated(cost, {"kind": "stack"}, access=access)
    if (len(ability.handlers) != 1 or raw["fixed_mana_outputs"] != [] or raw["color_set_mana_output"] is not None
            or (not raw["tap_source"] and not raw["sacrifice_source"] and not any(mana.values())
                and supplemental is None and "source_counter" not in requirements)
            or not ability.effects):
        raise PackError("Ordinary activation requires an admitted paid price and ordered result")
    return _activated(cost, {"kind": "stack"}, requirements=requirements)


def lower_v1(context, ability):
    """Emit the legacy fixed tap-for-one carrier after the shared exact binding."""
    kind = lower(context, ability)
    if kind is None:
        return None
    result = kind["activation"]["result"]
    if (result["kind"] == "mana" and result["value"]["kind"] == "fixed_bundle"
            and not any(ability.cost_schema["mana"].values())):
        bundle = result["value"]["value"]
        if sum(bundle) == 1:
            index = bundle.index(1)
            return {"kind": "mana", "output": list(COLORS.values())[index]}
    raise PackError("Legacy native packs require a single fixed tap-for-one output")


def equip_payload(context, ability):
    """Only canonical Equip has its full target and effect sealed in the pinned catalog."""
    if len(ability.handlers) != 1:
        return None
    raw = ability.handlers[0].get("ability", {})
    if raw.get("builtin_semantic_key") != "builtin:equip":
        return None
    kind = lower(context, ability)
    if kind["activation"]["timing"] != "sorcery":
        raise PackError("Unsupported Equip activation carrier")
    return targets.lower(context, EQUIP_TARGET), [{"op": "attach_source", "target": 0}]


def lower_cast_cost(context, ability):
    if context.schema_version >= 3:
        term = quantities.lower_public_count_reduction(ability, schema_version=context.schema_version)
        if term is not None:
            return {"kind": "cast_cost", "modifier": {
                "predicate": lower_object_predicate(ObjectQuerySpec().to_dict(), zones=["stack"]),
                "generic_reduction": term["generic_per"],
                "quantity": term["quantity"], "applies_to_self": True,
            }}
    if ability.event != "cast.cost.modify" or not any(
        handler.get("handler_id") == REDUCTION for handler in ability.handlers
    ):
        return None
    if (len(ability.handlers) != 1 or ability.active_zone != "battlefield" or ability.effects
            or ability.target_schema is not None or ability.cost_schema is not None
            or ability.event_condition is not None or ability.trigger_limit is not None
            or ability.destination is not None):
        raise PackError("Cast-cost reduction must have its exact static source scope")
    descriptor = ability.handlers[0]
    if (type(descriptor.get("schema_version")) is not int or descriptor["schema_version"] != 3
            or "casting.cost.modifier.fixed_query" not in ability.capability_dependencies):
        raise PackError("unsupported cast reduction handler or capability")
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
    (query,) = typed.predicates_any
    power = typed.minimum_spell_power
    if typed.schema_version == 4:
        if (type(power) is not int or not 0 <= power < 2**31
                or query != ObjectQuerySpec(types_all=("creature",))
                or "casting.cost.modifier.minimum_spell_power" not in ability.capability_dependencies):
            raise PackError("unsupported fixed power-based cast reduction operands")
    elif typed.schema_version != 2 or context.schema_version < 5 or power is not None:
        raise PackError("unsupported fixed cast reduction modifier version")
    predicate = lower_object_predicate(
        query.to_dict(), zones=["stack"], power=None if power is None else {"at_least": power},
        schema_version=context.schema_version,
    )
    return {"kind": "cast_cost", "modifier": {"predicate": predicate, "generic_reduction": -adjustment}}
