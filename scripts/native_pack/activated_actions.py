"""Lower source-bound ordinary priority activations and fixed casting reductions."""

from quorune.characteristic_evaluation import type_parts
from quorune.combat_entry_activations import ENCORE_ABILITY_HANDLER_ID
from quorune.crew import CREW_HANDLER_ID
from quorune.cycling_abilities import CYCLING_HANDLER_ID, OrdinaryCyclingAbilitySpec
from quorune.fixed_mana_abilities_modes import FIXED_MANA_RESULT_HANDLER_ID
from quorune.object_predicate import ObjectQuerySpec
from quorune.public_quantity_mana_abilities import PUBLIC_QUANTITY_MANA_HANDLER_ID
from quorune.semantic_runtime.cast_costs import FixedSpellCostReductionHandler
from quorune.semantic_runtime.graveyard_copy_keyword import GRAVEYARD_COPY_KEYWORD_HANDLER
from quorune.unearth import UNEARTH_ABILITY_HANDLER_ID

from .context import COLORS, PackError
from .predicates import lower_object_predicate
from . import activation_extensions, costs, library, quantities, targets

ZERO = dict.fromkeys(("GENERIC", *COLORS), 0)
CATALOG = "activation.catalog.pinned.v1"
FIXED = "ability.activated.mana.fixed-output.v1"
FIXED_RESULT = FIXED_MANA_RESULT_HANDLER_ID
PUBLIC_QUANTITY = PUBLIC_QUANTITY_MANA_HANDLER_ID
IDENTITY = "ability.activated.mana.commander-identity.v1"
EQUIP = activation_extensions.EQUIP_CAPABILITY
REDUCTION = "modification.cast-cost.fixed_query.v1"

COMMON_COST = activation_extensions.COMMON_ACTIVATION_COST_DEFAULTS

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
EQUIP_TARGET = activation_extensions.EQUIP_TARGET_SCHEMA
_ACTIVATION_BOOL_FLAGS = ("tap_source", "sacrifice_source", "mana_ability", "sorcery_speed")


def _catalog_envelope(ability_payload):
    return {"handler_id": CATALOG, "schema_version": 1, "event": "activate", "ability": ability_payload}


def _expected_catalog(meta, mana, *, flags=None, **overrides):
    expected = {**CATALOG_DEFAULTS, **meta, "mana": mana}
    if flags is not None:
        expected.update(flags)
    expected.update(overrides)
    return expected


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


def _cost(
    mana,
    *,
    tap_source,
    sacrifice_source,
    life_payment=0,
    crew_power=None,
    loyalty_delta=None,
):
    payload = {
        "mana": {"generic": mana["GENERIC"], "colored": [mana[color] for color in COLORS]},
        "tap_source": tap_source,
        "sacrifice_source": sacrifice_source,
    }
    if life_payment:
        payload["life_payment"] = life_payment
    if crew_power is not None:
        payload["crew_power"] = crew_power
    if loyalty_delta is not None:
        payload["loyalty_delta"] = loyalty_delta
    return payload


def _mana_wire(mana_wire, *, tap_source, sacrifice_source, life_payment=0):
    payload = {
        "mana": mana_wire,
        "tap_source": tap_source,
        "sacrifice_source": sacrifice_source,
    }
    if life_payment:
        payload["life_payment"] = life_payment
    return payload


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
    if (not identity and context.schema_version >= 6 and face is not None
            and context.is_current_face(ability)
            and isinstance(ability.ability_id, str)
            and ability.ability_id.startswith(f"ability:granted:{face.face_id}:")
            and activation_extensions.GRANTED_EQUIP_CAPABILITIES <= set(ability.capability_dependencies)):
        identity = True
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


def _mana_result(ability, descriptor, raw, meta, mana, *, schema_version=1, life_payment=0):
    authority = set(ability.capability_dependencies)
    tag = descriptor.get("handler_id")
    if tag == FIXED_RESULT:
        raw_modes, self_damage = activation_extensions.mana_self_damage_result(
            ability, descriptor, raw, meta, mana, schema_version=schema_version,
        )
        return _mana(_fixed_modes(raw_modes)), self_damage
    expected = {"handler_id": tag, "schema_version": 1, "event": "activate"}
    body = {**meta, "mana_cost": mana, "tap_source": True, "sacrifice_source": False, "life_payment": life_payment}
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
        return _mana(output), None
    if tag == IDENTITY:
        if raw.get("mana_spend_restriction") is not None:
            raise PackError("Commander identity has no supported combined spending restriction")
        expected["ability"] = {**body, "relation": "commander_identity", "selection": "choose_one", "query": None}
        if (descriptor != expected or raw.get("color_set_mana_output") != expected["ability"]
                or raw.get("fixed_mana_outputs") != []
                or not {"mana.activated.color_set", "mana.activated.commander_identity"} <= authority):
            raise PackError("Commander identity and activation catalog must agree")
        return _mana({"kind": "one_from", "value": {"kind": "commander_identity"}}), None
    raise PackError("The mana source has no admitted native output authority")


def _canonical_equip(context, ability, descriptor, expected, raw, mana):
    if raw["builtin_semantic_key"] != "builtin:equip":
        return False
    if context.current_face is None:
        raise PackError("Equipment activation requires the verified source face")
    if (context.schema_version >= 6
            and isinstance(raw.get("target_schema"), dict)
            and raw["target_schema"].get("supertypes_any") == ["legendary"]):
        # Validate against the verified restricted-Equip carrier; still fails
        # closed on any mismatch (e.g. Blackblade Reforged ab2).
        activation_extensions.restricted_equip_requirement(context, ability, raw, mana)
        return (
            descriptor == {"handler_id": CATALOG, "schema_version": 1, "event": "activate", "ability": expected}
            and raw["sorcery_speed"] is True
            and not raw["tap_source"] and not raw["sacrifice_source"]
            and ability.cost_schema is None and ability.target_schema is None and not ability.effects
        )
    types, subtypes, _ = type_parts(context.current_face.type_line)
    authorization = activation_extensions._equip_keyword_authorization(context, ability, raw, EQUIP)
    return (
        "artifact" in types and "equipment" in subtypes and len(authorization) == 1
        and
        descriptor == _catalog_envelope(expected)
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
    expected = _expected_catalog(
        meta, mana, zones=["hand"], discard_source=True,
        builtin_semantic_key=ability.key, tap_source=False, sacrifice_source=False,
        mana_ability=False, sorcery_speed=False, fixed_mana_outputs=[],
        color_set_mana_output=None, target_schema=None,
    )
    expected_cost = activation_extensions.expected_cost_schema(
        mana, meta["cost_text"], discard_source=True,
    )
    if (not any(mana.values()) or any(meta[key] != encoded[key] for key in ("ability_id", "line_index", "oracle_line", "cost_text"))
            or ability.cost_schema != expected_cost
            or catalog != _catalog_envelope(expected)):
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
    return activation_extensions.selected_object_payment(
        ability, rows[0].get("choices"), schema_version=context.schema_version,
    )


def _resolve_activation_requirements(context, ability, raw, authorities, expected, *, graveyard, mana):
    """Collect checked V5/V6 activation requirements, supplemental costs, and dynamic outputs."""
    access, supplemental, chosen_output = None, None, None
    requirements = {}
    if context.schema_version < 5:
        return access, supplemental, chosen_output, requirements

    if graveyard:
        if len(authorities) != 1:
            raise PackError("Graveyard activation requires its unique self-return authority")
        access = activation_extensions.own_graveyard_return(ability, authorities[0], raw)
        expected["zones"] = ["graveyard"]

    supplemental = object_costs(context, ability)
    if supplemental is not None:
        expected["choices"] = raw["choices"]

    counter = activation_extensions.source_counter(
        ability, raw.get("source_counter_removal_cost"), schema_version=context.schema_version,
    )
    if counter is not None:
        requirements["source_counter"] = counter
        expected["source_counter_removal_cost"] = raw["source_counter_removal_cost"]

    condition = activation_extensions.activation_condition(
        ability, raw.get("activation_conditions"), schema_version=context.schema_version,
    )
    if condition is not None:
        requirements["condition"] = condition
        expected["activation_conditions"] = raw["activation_conditions"]

    limit = activation_extensions.activation_limit(
        ability, raw.get("activation_limit"), schema_version=context.schema_version,
    )
    if limit is not None:
        requirements["limit"] = limit
        expected["activation_limit"] = raw["activation_limit"]

    raw_options = raw.get("mana_cost_options")
    if raw_options:
        options = activation_extensions.price_options(
            ability, raw_options, mana=mana,
            complex_symbols=raw.get("complex_symbols"),
            schema_version=context.schema_version,
        )
        requirements["price_options"] = options
        expected["mana_cost_options"] = raw_options
        expected["complex_symbols"] = raw["complex_symbols"]

    if raw.get("dynamic_mana_output") is not None:
        if not raw["mana_ability"] or len(authorities) != 1:
            raise PackError("Dynamic mana needs one exact activated production authority")
        if (context.schema_version >= 6
                and authorities[0].get("handler_id") == PUBLIC_QUANTITY):
            chosen_output = activation_extensions.public_quantity_mana(
                ability, authorities[0], raw, meta, mana, schema_version=context.schema_version,
            )
        else:
            chosen_output = activation_extensions.source_chosen_color(ability, authorities[0], raw)
        expected["dynamic_mana_output"] = raw["dynamic_mana_output"]

    if (requirements or supplemental is not None) and (graveyard or raw["mana_ability"]):
        raise PackError("This activation's checked conditions or selected prices require a battlefield stack ability")
    return access, supplemental, chosen_output, requirements


def _validate_mana_activation(
    context, ability, authorities, raw, meta, mana, restriction, chosen_output, *, life_payment=0,
):
    if (len(authorities) != 1 or not raw["tap_source"] or raw["sacrifice_source"]
            or ability.effects or ability.target_schema is not None):
        raise PackError("The admitted mana source requires a closed tap price and no result rider")
    if chosen_output is not None:
        result, self_damage = chosen_output, None
    else:
        result, self_damage = _mana_result(
            ability, authorities[0], raw, meta, mana,
            schema_version=context.schema_version, life_payment=life_payment,
        )
    is_dynamic_quantity = (
        context.schema_version >= 6
        and result.get("kind") == "mana"
        and isinstance(result.get("value"), dict)
        and result["value"].get("kind") == "quantity"
    )
    if any(mana.values()) and not is_dynamic_quantity:
        if context.schema_version < 3:
            raise PackError("Priced mana requires the current native bundle version")
        costs.check_priced_mana_input(
            mana, tap_source=raw["tap_source"], sacrifice_source=raw["sacrifice_source"],
            output=result["value"],
        )
    if restriction is not None and not is_dynamic_quantity and (any(mana.values()) or result != _mana({
        "kind": "one_from", "value": {"kind": "fixed_colors", "value": list(COLORS.values())[:5]},
    })):
        raise PackError("Restricted tap requires a wholly fixed five-color output domain")
    return result, self_damage


def _try_non_battlefield_access(context, ability):
    """Handle closed hand (Cycling/Channel) and graveyard (Unearth/Encore/Embalm/Eternalize)."""
    handlers = ability.handlers
    if ability.active_zone == "hand" and context.schema_version >= 4:
        handler_ids = {row.get("handler_id") for row in handlers}
        if CYCLING_HANDLER_ID in handler_ids or context.schema_version < 6:
            return _cycling(context, ability)
        catalogs = [row for row in handlers if row.get("handler_id") == CATALOG]
        if len(catalogs) == 1 and len(handlers) == 1 and isinstance(catalogs[0].get("ability"), dict):
            raw = catalogs[0]["ability"]
            meta = _metadata(context, ability, raw)
            mana = _vector(raw.get("mana"), ZERO, 2**16 - 1)
            if any(type(raw.get(name)) is not bool for name in _ACTIVATION_BOOL_FLAGS):
                raise PackError("Activation catalog flags must be booleans")
            flags = {name: raw[name] for name in _ACTIVATION_BOOL_FLAGS}
            expected = _expected_catalog(
                meta, mana, flags=flags, zones=["hand"], discard_source=True,
                target_schema=raw.get("target_schema"),
                builtin_semantic_key=raw.get("builtin_semantic_key"),
                fixed_mana_outputs=raw.get("fixed_mana_outputs"),
                color_set_mana_output=raw.get("color_set_mana_output"),
                mana_spend_restriction=raw.get("mana_spend_restriction"),
            )
            if catalogs[0] != _catalog_envelope(expected):
                raise PackError("Channel activation catalog retains an unported field")
            access = activation_extensions.channel_hand_activation(
                ability, raw, meta, mana, schema_version=context.schema_version,
            )
            return _activated(
                _cost(mana, tap_source=False, sacrifice_source=False),
                {"kind": "stack"},
                access=access,
            )
        return _cycling(context, ability)

    if ability.active_zone == "graveyard" and context.schema_version >= 6:
        catalogs = [row for row in handlers if row.get("handler_id") == CATALOG]
        authorities = [row for row in handlers if row.get("handler_id") != CATALOG]
        handler_ids = {row.get("handler_id") for row in authorities}
        if UNEARTH_ABILITY_HANDLER_ID in handler_ids and not catalogs:
            access, timing, mana_wire = activation_extensions.unearth_activation(
                ability, authorities, schema_version=context.schema_version,
            )
            return _activated(
                _mana_wire(mana_wire, tap_source=False, sacrifice_source=False),
                {"kind": "stack"},
                timing=timing,
                access=access,
            )
        if ENCORE_ABILITY_HANDLER_ID in handler_ids and not catalogs:
            access, timing, mana_wire = activation_extensions.encore_activation(
                ability, authorities, schema_version=context.schema_version,
            )
            return _activated(
                _mana_wire(mana_wire, tap_source=False, sacrifice_source=False),
                {"kind": "stack"},
                timing=timing,
                access=access,
            )
        if GRAVEYARD_COPY_KEYWORD_HANDLER in handler_ids and len(catalogs) == 1:
            raw = catalogs[0].get("ability")
            if not isinstance(raw, dict):
                raise PackError("Malformed graveyard copy activation catalog operands")
            meta = _metadata(context, ability, raw)
            mana = _vector(raw.get("mana"), ZERO, 2**16 - 1)
            if any(type(raw.get(name)) is not bool for name in _ACTIVATION_BOOL_FLAGS):
                raise PackError("Activation catalog flags must be booleans")
            flags = {name: raw[name] for name in _ACTIVATION_BOOL_FLAGS}
            expected = _expected_catalog(
                meta, mana, flags=flags, zones=["graveyard"], exile_source=True,
                target_schema=raw.get("target_schema"),
                builtin_semantic_key=raw.get("builtin_semantic_key"),
                fixed_mana_outputs=raw.get("fixed_mana_outputs"),
                color_set_mana_output=raw.get("color_set_mana_output"),
                mana_spend_restriction=raw.get("mana_spend_restriction"),
            )
            if catalogs[0] != _catalog_envelope(expected):
                raise PackError("Embalm/Eternalize catalog retains an unported field")
            access, timing = activation_extensions.graveyard_copy_activation(
                ability, raw, authorities, schema_version=context.schema_version,
            )
            return _activated(
                _cost(mana, tap_source=False, sacrifice_source=False),
                {"kind": "stack"},
                timing=timing,
                access=access,
            )
    return None


def lower(context, ability):
    """Return the kind of a checked activation. Common lowering owns its effect order."""
    if ability.event != "activate":
        return None
    if non_bf := _try_non_battlefield_access(context, ability):
        return non_bf
    graveyard = context.schema_version >= 5 and ability.active_zone == "graveyard"
    if (not graveyard and ability.active_zone != "battlefield" or ability.destination is not None
            or ability.trigger_limit is not None or ability.event_condition is not None):
        raise PackError("Activation requires the ordinary battlefield window")
    catalogs = [handler for handler in ability.handlers if handler.get("handler_id") == CATALOG]
    authorities = [handler for handler in ability.handlers if handler.get("handler_id") != CATALOG]
    if (not catalogs and context.schema_version >= 6 and len(authorities) == 1
            and authorities[0].get("handler_id") == CREW_HANDLER_ID):
        # Standalone Crew ability without pinned catalog wrapper.
        threshold, crew_reqs = activation_extensions.crew_activation(
            context, ability,
            {"crew_threshold": authorities[0].get("ability", {}).get("threshold"),
             "tap_source": False, "sacrifice_source": False, "mana_ability": False,
             "sorcery_speed": False, "life_payment": 0, "loyalty_delta": None, "target_schema": None},
            {field: authorities[0].get("ability", {}).get(field)
             for field in ("ability_id", "line_index", "oracle_line")},
            ZERO, authorities,
        )
        return _activated(
            _cost(ZERO, tap_source=False, sacrifice_source=False, crew_power=threshold),
            {"kind": "stack"},
            requirements=crew_reqs,
        )
    if len(catalogs) != 1:
        raise PackError("Activation must have a unique pinned catalog entry")
    catalog = catalogs[0]
    raw = catalog.get("ability")
    if not isinstance(raw, dict):
        raise PackError("Malformed activation catalog operands")
    meta = _metadata(context, ability, raw)
    mana = _vector(raw.get("mana"), ZERO, 2**16 - 1)
    if any(type(raw.get(name)) is not bool for name in _ACTIVATION_BOOL_FLAGS):
        raise PackError("Activation catalog flags must be booleans")
    flags = {name: raw[name] for name in _ACTIVATION_BOOL_FLAGS}
    expected = _expected_catalog(
        meta, mana, flags=flags,
        target_schema=raw.get("target_schema"),
        builtin_semantic_key=raw.get("builtin_semantic_key"),
        fixed_mana_outputs=raw.get("fixed_mana_outputs"),
        color_set_mana_output=raw.get("color_set_mana_output"),
        mana_spend_restriction=raw.get("mana_spend_restriction"),
    )
    authorities = [handler for handler in ability.handlers if handler is not catalog]
    if (context.schema_version >= 6
            and activation_extensions.RECONFIGURE_CAPABILITY in ability.capability_dependencies):
        reconfig_req = activation_extensions.reconfigure_activation(context, ability, raw, meta, mana)
        expected_reconfig = {**expected, "reconfigure": True} if raw.get("reconfigure") is True else expected
        if authorities or catalog != _catalog_envelope(expected_reconfig):
            raise PackError("Reconfigure activation catalog retains an unported field or handler")
        cost = _cost(mana, tap_source=raw["tap_source"], sacrifice_source=raw["sacrifice_source"])
        return _activated(cost, {"kind": "stack"}, timing="sorcery", requirements=reconfig_req)

    if (context.schema_version >= 6
            and len(authorities) == 1
            and authorities[0].get("handler_id") == CREW_HANDLER_ID):
        threshold, crew_reqs = activation_extensions.crew_activation(
            context, ability, raw, meta, mana, authorities,
        )
        expected["crew_threshold"] = threshold
        if "limit" in crew_reqs:
            expected["activation_limit"] = raw.get("activation_limit")
        if catalog != _catalog_envelope(expected):
            raise PackError("Crew activation catalog retains an unported field")
        return _activated(
            _cost(mana, tap_source=False, sacrifice_source=False, crew_power=threshold),
            {"kind": "stack"},
            requirements=crew_reqs,
        )

    life_payment = activation_extensions.checked_life_payment(
        raw.get("life_payment", 0), ability=ability, schema_version=context.schema_version,
    )
    if life_payment:
        expected["life_payment"] = life_payment

    loyalty_delta = None
    if context.schema_version >= 6 and raw.get("loyalty_delta") is not None:
        loyalty_delta = activation_extensions.loyalty_activation(
            ability, raw, schema_version=context.schema_version,
        )
        expected["loyalty_delta"] = loyalty_delta

    access, supplemental, chosen_output, requirements = _resolve_activation_requirements(
        context, ability, raw, authorities, expected, graveyard=graveyard, mana=mana,
    )
    search = raw.get("library_search_types")
    if search != []:
        if (context.schema_version < 4 or search != ["basic land"]
                or raw["mana_ability"] or raw["sorcery_speed"]
                or (context.schema_version < 5 and not raw["tap_source"]) or not raw["sacrifice_source"]
                or ability.target_schema is not None or len(ability.effects) != 1
                or library.lower(context, ability.effects[0], []) is None):
            raise PackError("The activation's exact typed basic-land search body was not corroborated")
        expected["library_search_types"] = search
    if catalog != _catalog_envelope(expected):
        raise PackError("Activation catalog retains an unported condition, payment or handler field")
    cost = _cost(
        mana,
        tap_source=raw["tap_source"],
        sacrifice_source=raw["sacrifice_source"],
        life_payment=life_payment,
        loyalty_delta=loyalty_delta,
    )
    restriction = raw["mana_spend_restriction"]
    if restriction is not None and (
        context.schema_version < 4 or restriction != "creature_spell_only" or not raw["mana_ability"]
        or "mana.activated.restricted_fixed_output" not in ability.capability_dependencies
    ):
        raise PackError("Mana restriction lacks its exact V4 creature-only producer proof")

    if _canonical_equip(context, ability, catalog, expected, raw, mana):
        if len(ability.handlers) != 1 or requirements or supplemental is not None or life_payment or loyalty_delta is not None:
            raise PackError("Equip source carries an unported activation handler")
        return _activated(cost, {"kind": "stack"}, timing="sorcery")

    if (context.schema_version >= 6
            and context.current_face is not None
            and isinstance(ability.ability_id, str)
            and ability.ability_id.startswith(f"ability:granted:{context.current_face.face_id}:")
            and activation_extensions.GRANTED_EQUIP_CAPABILITIES <= set(ability.capability_dependencies)):
        if len(ability.handlers) != 1 or requirements or supplemental is not None or life_payment or loyalty_delta is not None:
            raise PackError("Granted Equip source carries an unported activation handler or requirement")
        granted_req = activation_extensions.granted_equip_activation(context, ability, raw, meta, mana)
        return _activated(cost, {"kind": "stack"}, timing="sorcery", requirements=granted_req)

    has_price_options = "price_options" in requirements
    expected_cost = activation_extensions.expected_cost_schema(
        mana, meta["cost_text"],
        tap_source=raw["tap_source"],
        sacrifice_source=raw["sacrifice_source"],
        life_payment=life_payment,
        loyalty_delta=loyalty_delta,
        source_counter_removal_cost=raw.get("source_counter_removal_cost"),
        choices=ability.cost_schema["choices"] if supplemental is not None else None,
        complex_symbols=raw.get("complex_symbols") if has_price_options else None,
        mana_cost_options=raw.get("mana_cost_options") if has_price_options else None,
        activation_limit=requirements.get("limit"),
    )
    if (raw.get("builtin_semantic_key") != ability.key or ability.cost_schema != expected_cost
            or ability.target_schema != raw["target_schema"]
            or (raw["sorcery_speed"] and loyalty_delta is None)):
        raise PackError("Activation price, targets or timing differ from source declarations")
    if raw["mana_ability"]:
        result, self_damage = _validate_mana_activation(
            context, ability, authorities, raw, meta, mana, restriction, chosen_output,
            life_payment=life_payment,
        )
        mana_requirements = {"mana_self_damage": self_damage} if self_damage is not None else None
        return _activated(cost, result, restriction=restriction, requirements=mana_requirements)
    if access is not None:
        return _activated(cost, {"kind": "stack"}, access=access)
    if loyalty_delta is not None:
        if len(ability.handlers) != 1 or raw["fixed_mana_outputs"] != [] or raw["color_set_mana_output"] is not None:
            raise PackError("Loyalty activation carries an unported handler or mana output")
        return _activated(cost, {"kind": "stack"}, timing="sorcery", requirements=requirements)
    if (len(ability.handlers) != 1 or raw["fixed_mana_outputs"] != [] or raw["color_set_mana_output"] is not None
            or (not raw["tap_source"] and not raw["sacrifice_source"] and not any(mana.values())
                and not life_payment and supplemental is None and "source_counter" not in requirements
                and not has_price_options)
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
