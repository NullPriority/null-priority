"""Typed stock activation prerequisites and additional object obligations."""

from quorune.activation_mana_cost import (
    ActivationManaCostOption,
    fixed_complex_activation_mana_options,
)
from quorune.characteristic_evaluation import type_parts
from quorune.chosen_color_mana_abilities import ChosenColorActivatedManaAbilitySpec
from quorune.chosen_color_mana_model import CHOSEN_COLOR_MANA_HANDLER_ID
from quorune.combat_entry_activations import (
    ENCORE_ABILITY_HANDLER_ID,
    FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID,
    FixedEncoreSpec,
)
from quorune.crew import CREW_CAPABILITY_ID, CREW_HANDLER_ID, OrdinaryCrewAbilitySpec
from quorune.fixed_mana_abilities import FixedActivatedManaAbilitySpec
from quorune.fixed_mana_abilities_modes import FIXED_MANA_RESULT_HANDLER_ID
from quorune.fixed_mana_results import FIXED_MANA_RESULT_CAPABILITY
from quorune.object_predicate import ObjectQuerySpec
from quorune.public_quantity_mana_abilities import (
    PUBLIC_QUANTITY_MANA_HANDLER_ID,
    PublicQuantityActivatedManaAbilitySpec,
)
from quorune.public_quantity_mana_model import (
    ControlledCreatureThresholdManaAmount,
    ControlledLandSubtypePairManaAmount,
    PUBLIC_QUANTITY_MANA_CAPABILITY,
    PublicBoardManaAmount,
)
from quorune.rules.opponents_attacked import OpponentsAttacked
from quorune.semantic_runtime.graveyard_copy_keyword import (
    GRAVEYARD_COPY_KEYWORD_CAPABILITY,
    GRAVEYARD_COPY_KEYWORD_HANDLER,
)
from quorune.unearth import (
    OrdinaryUnearthAbilitySpec,
    UNEARTH_ABILITY_HANDLER_ID,
    UNEARTH_CAPABILITY_ID,
)

from .cast_permissions import (
    checked_mana_vector,
    expand_complex_mana_options,
    validate_complex_symbols,
)
from .context import CARD_TYPES, COLORS, PackError
from .predicates import lower_object_predicate
from . import quantities


SELF_ZONE_MOVE = "ability.activated.self-zone-move.v1"
RECONFIGURE_CAPABILITY = "attachment.reconfigure.fixed_mana"
EQUIP_CAPABILITY = "attachment.equip.fixed_mana"
RESTRICTED_EQUIP_CAPABILITY = "attachment.equip.fixed_restricted"
SELECTED_ZONE_CHANGE_CAPABILITY = "activation.selected_zone_change.fixed"
SELECTED_TAP_CAPABILITY = "activation.selected_tap.fixed"
SOURCE_COUNTER_CAPABILITY = "activation.source_counter_removal.fixed"
ONCE_PER_TURN_CAPABILITY = "activation.usage.once_per_turn"
MANA_COST_OPTIONS_CAPABILITY = "activation.mana_cost.fixed_complex"
GRANTED_EQUIP_CAPABILITIES = {
    "attachment.action.fixed_source",
    EQUIP_CAPABILITY,
    "target.revalidate_resolution",
}
EQUIP_TARGET_SCHEMA = {
    "categories": ["permanent"],
    "controller": "you",
    "count": 1,
    "creature": True,
    "zones": ["battlefield"],
}
RESTRICTED_EQUIP_TARGET_SCHEMA = {
    **EQUIP_TARGET_SCHEMA,
    "supertypes_any": ["legendary"],
}
RECONFIGURE_TARGET_SCHEMA = {
    **EQUIP_TARGET_SCHEMA,
    "source_exclusion": True,
}
ATTACH_SOURCE_EFFECT = {
    "op": "attach",
    "source": "$source.zone_object",
    "target": "$target.0",
    "attachment_kind": "equipment",
}
UNATTACH_SOURCE_EFFECT = {
    "op": "unattach",
    "source": "$source.zone_object",
}

COMMON_ACTIVATION_COST_DEFAULTS = {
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

COMMON_ATTACHMENT_CATALOG_DEFAULTS = {
    "zones": ["battlefield"],
    "sorcery_speed": True,
    "tap_source": False,
    "sacrifice_source": False,
    "mana_ability": False,
    "discard_source": False,
    "exile_source": False,
    "untap_source": False,
    "life_payment": 0,
    "energy_payment": 0,
    "loyalty_delta": None,
    "choices": [],
    "uncompiled_costs": [],
    "complex_symbols": [],
    "activation_limit": None,
    "crew_threshold": None,
    "library_search_types": [],
    "fixed_mana_outputs": [],
    "color_set_mana_output": None,
    "dynamic_mana_output": None,
    "mana_spend_restriction": None,
    "source_counter_removal_cost": None,
    "activation_conditions": [],
}

# Closed table mapping upstream counter names to native CounterKind wire values
# (rust/rules-runtime/src/game/artifacts/instruction.rs).
_NAMED_SOURCE_COUNTERS = {
    "+1/+1": "plus_one_plus_one",
    "-1/-1": "minus_one_minus_one",
    "page": "page",
    "shield": "shield",
    "stun": "stun",
    "loyalty": "loyalty",
    "lore": "lore",
    "charge": "charge",
    "fate": "fate",
    "oil": "oil",
    "time": "time",
    "finality": "finality",
    "quest": "quest",
    "age": "age",
    "verse": "verse",
    "storage": "storage",
    "ice": "ice",
    "blaze": "blaze",
    "spore": "spore",
    "level": "level",
    "defense": "defense",
}
_KEYWORD_SOURCE_COUNTERS = {
    "flying": "flying",
    "first strike": "first_strike",
    "double strike": "double_strike",
    "deathtouch": "deathtouch",
    "haste": "haste",
    "hexproof": "hexproof",
    "indestructible": "indestructible",
    "lifelink": "lifelink",
    "menace": "menace",
    "reach": "reach",
    "trample": "trample",
    "vigilance": "vigilance",
}

# Closed table mapping upstream CostChoice.kind to native SelectedCost fields.
# (operation, access, zone, payer_field, required_capability)
_SELECTED_COST_TABLE = {
    "sacrifice_one": (
        "sacrifice",
        "controlled_battlefield",
        "battlefield",
        "controller",
        SELECTED_ZONE_CHANGE_CAPABILITY,
    ),
    "discard_one": (
        "discard",
        "own_hand",
        "hand",
        "owner",
        SELECTED_ZONE_CHANGE_CAPABILITY,
    ),
    "exile_one_from_graveyard": (
        "exile",
        "own_graveyard",
        "graveyard",
        "owner",
        SELECTED_ZONE_CHANGE_CAPABILITY,
    ),
    "tap": (
        "tap",
        "controlled_battlefield",
        "battlefield",
        "controller",
        SELECTED_TAP_CAPABILITY,
    ),
}

_BASE_CHOICE_KEYS = frozenset({"kind", "count", "zone", "card_type", "another"})
_GOBLIN_QUERY = ObjectQuerySpec(
    zones=("battlefield",),
    controller="$actor",
    known_to_actor=True,
    subtypes_all=("goblin",),
).to_dict()


CREW_EFFECT = {
    "op": "add_types_until_end_of_turn",
    "card": "$source.zone_object",
    "types": ["Artifact", "Creature"],
}
_GRAVEYARD_COPY_KEYWORDS = frozenset({"embalm", "eternalize"})
_MAX_U32 = 2**32 - 1
_MIN_I32 = -(2**31)
_MAX_I32 = 2**31 - 1


def expected_cost_schema(
    mana,
    cost_text,
    *,
    tap_source=False,
    sacrifice_source=False,
    discard_source=False,
    exile_source=False,
    life_payment=0,
    loyalty_delta=None,
    source_counter_removal_cost=None,
    choices=None,
    complex_symbols=None,
    mana_cost_options=None,
    activation_limit=None,
):
    """Build the canonical closed cost_schema dict expected from ActivatedAbility."""
    schema = {
        **COMMON_ACTIVATION_COST_DEFAULTS,
        "mana": mana,
        "tap_source": tap_source,
        "sacrifice_source": sacrifice_source,
        "discard_source": discard_source,
        "exile_source": exile_source,
        "life_payment": life_payment,
        "loyalty_delta": loyalty_delta,
        "text": cost_text,
        "source_counter_removal_cost": source_counter_removal_cost,
    }
    if choices is not None:
        schema["choices"] = choices
    if complex_symbols is not None:
        schema["complex_symbols"] = complex_symbols
    if mana_cost_options is not None:
        schema["mana_cost_options"] = mana_cost_options
    if activation_limit is not None:
        schema["activation_limit"] = activation_limit
    return schema


def verified_equipment_face(context, *, required_types=("artifact",), required_subtypes=("equipment",), label):
    """Return the verified current face if its printed types/subtypes satisfy the contract."""
    if context.current_face is None:
        raise PackError(f"{label} requires a verified source face")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    if not set(required_types) <= types or not set(required_subtypes) <= subtypes:
        raise PackError(f"{label} requires the printed {'/'.join(required_types)} {'/'.join(required_subtypes)} face")
    return context.current_face


def _encode_source_counter(raw_name):
    if type(raw_name) is not str:
        return None
    normalized = raw_name.strip().casefold()
    if normalized in _NAMED_SOURCE_COUNTERS:
        return _NAMED_SOURCE_COUNTERS[normalized]
    if normalized in _KEYWORD_SOURCE_COUNTERS:
        return {"keyword": _KEYWORD_SOURCE_COUNTERS[normalized]}
    return None


def own_graveyard_return(ability, descriptor, catalog):
    """Prove the exact paid nonmana return shell; Effects owns the actual move."""
    stock_shadow = {**catalog, "builtin_semantic_key": None}
    expected = {
        "event": "activate", "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": True, "schema_version": 1,
        "move": {
            "ability": stock_shadow, "origin": "graveyard", "destination": "battlefield",
            "requires_complete_card_program": True, "schema_version": 1,
            "source_form": "card", "tapped": True,
        },
    }
    if (descriptor != expected or type(descriptor["schema_version"]) is not int
            or type(descriptor["move"]["schema_version"]) is not int
            or ability.event != "activate" or ability.active_zone != "graveyard"
            or ability.provenance.get("template_id") != "activated-self-zone-move-v1"
            or catalog["zones"] != ["graveyard"] or catalog["mana_ability"] or catalog["sorcery_speed"]
            or catalog["tap_source"] or catalog["sacrifice_source"] or catalog["discard_source"]
            or not any(catalog["mana"].values())
            or ability.target_schema is not None or catalog["target_schema"] is not None
            or len(ability.effects) != 1 or ability.effects[0].get("op") != "self_zone_move"):
        raise PackError("Other-zone activation requires the exact owned graveyard return carrier")
    return "own_graveyard"


def source_chosen_color(ability, descriptor, catalog):
    expected = {"event": "activate", "handler_id": CHOSEN_COLOR_MANA_HANDLER_ID,
                "schema_version": 1}
    if (not isinstance(descriptor, dict) or set(descriptor) != {*expected, "ability"}
            or any(descriptor[key] != value for key, value in expected.items())
            or type(descriptor["schema_version"]) is not int
            or "mana.production.source_chosen_color" not in ability.capability_dependencies):
        raise PackError("Chosen-color output has an unsupported stock authority")
    try:
        proof = ChosenColorActivatedManaAbilitySpec.from_dict(descriptor["ability"])
    except ValueError as error:
        raise PackError(str(error)) from error
    costs = proof.costs.to_dict()
    output = proof.output.to_dict()
    if (proof.to_dict() != descriptor["ability"]
            or output != {"kind": "source_chosen_color_mana", "schema_version": 1,
                          "amount": 1, "fixed_alternative": None, "restriction": None}
            or output != catalog["dynamic_mana_output"] or catalog["fixed_mana_outputs"] != []
            or catalog["color_set_mana_output"] is not None or catalog["mana_spend_restriction"] is not None
            or catalog["cost_text"] != "{T}" or not catalog["tap_source"]
            or any(catalog["mana"].values()) or catalog["sacrifice_source"] or catalog["life_payment"] != 0
            or costs["mana_cost"] != catalog["mana"]
            or any(costs[key] != catalog[key] for key in ("ability_id", "line_index", "cost_text",
                                                          "effect_text", "oracle_line", "tap_source",
                                                          "sacrifice_source", "life_payment"))):
        raise PackError("Chosen-color output falls outside the bound single-unit ordinary tap")
    # The stock decoder verifies its internal dummy mode. Actual mana must
    # come from the exact current source entry color, never from that mode.
    return {"kind": "mana", "value": {"kind": "chosen_color"}}


def source_counter(ability, catalog_receipt, *, schema_version=5):
    """Lower a closed source-counter removal cost matching Rust SourceCounterCost."""
    if catalog_receipt is None:
        return None
    if (not isinstance(catalog_receipt, dict)
            or set(catalog_receipt) != {"schema_version", "amount", "counter_name"}
            or type(catalog_receipt["schema_version"]) is not int
            or catalog_receipt["schema_version"] != 1
            or type(catalog_receipt["amount"]) is not int
            or not 1 <= catalog_receipt["amount"] <= 2**32 - 1
            or not isinstance(ability.cost_schema, dict)
            or ability.cost_schema.get("source_counter_removal_cost") != catalog_receipt
            or SOURCE_COUNTER_CAPABILITY not in ability.capability_dependencies):
        raise PackError("Source counter price lacks its exact verified removal declaration")
    counter_name = catalog_receipt["counter_name"]
    amount = catalog_receipt["amount"]
    if schema_version < 6 and (counter_name != "page" or amount != 1):
        raise PackError("Source counter price outside page/1 requires schema-v6")
    encoded = _encode_source_counter(counter_name)
    if encoded is None:
        raise PackError(f"Source counter {counter_name!r} is outside the closed native counter vocabulary")
    return {"counter": encoded, "amount": amount}


def activation_limit(ability, raw_limit, *, schema_version):
    """Lower a closed activation use limit matching Rust ActivationUseLimit."""
    if raw_limit is None:
        return None
    if (schema_version < 6
            or raw_limit != "once_per_turn"
            or ONCE_PER_TURN_CAPABILITY not in ability.capability_dependencies):
        raise PackError("Activation use limit requires schema-v6 once_per_turn capability proof")
    return "once_per_turn"


def activation_condition(ability, conditions, *, schema_version):
    """Lower one closed shared public activation condition."""
    if conditions == []:
        return None
    if not isinstance(conditions, list) or len(conditions) != 1:
        raise PackError("Activation needs one exact shared public condition")
    return quantities.lower_activation_condition(conditions[0], schema_version=schema_version)


def price_options(ability, raw_options, *, mana, complex_symbols, schema_version):
    """Lower closed fixed hybrid/Phyrexian activation price alternatives (schema-v6)."""
    if not raw_options:
        return None
    if (schema_version < 6
            or not isinstance(raw_options, list)
            or len(raw_options) > 65535
            or not isinstance(complex_symbols, list) or not complex_symbols
            or MANA_COST_OPTIONS_CAPABILITY not in ability.capability_dependencies
            or not isinstance(ability.cost_schema, dict)
            or ability.cost_schema.get("mana_cost_options") != raw_options
            or ability.cost_schema.get("complex_symbols") != complex_symbols):
        raise PackError("Activation mana cost options require schema-v6 verified complex price proof")
    preserved = validate_complex_symbols(complex_symbols, label="Activation complex mana price")
    try:
        parsed = tuple(ActivationManaCostOption.from_dict(row) for row in raw_options)
        expected = fixed_complex_activation_mana_options(mana, preserved)
    except (TypeError, ValueError) as error:
        raise PackError("Invalid activation mana cost option vector") from error
    if not expected or parsed != expected or len({opt.option_id for opt in parsed}) != len(parsed):
        raise PackError("Activation mana cost options do not match their exact complex symbol expansion")
    _, lowered = expand_complex_mana_options(
        mana, preserved, allow_snow=False, label="Activation price options",
    )
    return lowered


def checked_life_payment(raw_life, *, ability, schema_version):
    """Validate an activation's integer life payment cost against cost_schema."""
    if type(raw_life) is not int or not 0 <= raw_life <= _MAX_U32:
        raise PackError("Activation life_payment must be a bounded nonnegative integer")
    if raw_life == 0:
        return 0
    if schema_version < 6:
        raise PackError("Activation life_payment requires schema-v6")
    if (not isinstance(ability.cost_schema, dict)
            or ability.cost_schema.get("life_payment") != raw_life):
        raise PackError("Activation life_payment differs from its bound cost_schema")
    return raw_life


def mana_self_damage_result(ability, descriptor, raw, meta, mana, *, schema_version):
    """Validate a fixed mana ability that deals self-damage to its controller.

    Matches Rust ``ActivationRequirements.mana_self_damage: Option<u32>`` on
    painlands (``Yavimaya Coast``) and talismans (``Talisman of Progress``).
    """
    if (schema_version < 6
            or not isinstance(descriptor, dict)
            or descriptor.get("handler_id") != FIXED_MANA_RESULT_HANDLER_ID
            or descriptor.get("schema_version") != 2
            or descriptor.get("event") != "activate"
            or type(descriptor.get("schema_version")) is not int
            or not isinstance(descriptor.get("ability"), dict)):
        raise PackError("Mana self-damage requires schema-v6 fixed-result v2 authority")
    authority = set(ability.capability_dependencies)
    if not {FIXED_MANA_RESULT_CAPABILITY, "mana.activated.fixed_output"} <= authority:
        raise PackError("Mana self-damage lacks fixed-result or fixed-output capability proof")
    try:
        spec = FixedActivatedManaAbilitySpec.from_dict(descriptor["ability"])
    except (TypeError, ValueError) as error:
        raise PackError(f"Invalid fixed mana self-damage descriptor: {error}") from error
    result = spec.result
    if (result is None or result.schema_version != 1 or result.kind != "damage_controller"
            or type(result.amount) is not int or not 1 <= result.amount <= _MAX_U32):
        raise PackError("Fixed mana result is outside the admitted damage_controller shape")
    if (not spec.tap_source or spec.sacrifice_source or spec.life_payment != 0
            or spec.spend_restriction is not None or spec.choices or spec.activation_conditions
            or spec.activation_limit is not None or spec.source_counter_removal_cost is not None
            or spec.mana_cost_options or any(spec.mana_cost.values())
            or any(mana.values()) or raw.get("life_payment") != 0
            or raw.get("color_set_mana_output") is not None
            or raw.get("dynamic_mana_output") is not None
            or raw.get("mana_spend_restriction") is not None
            or any(getattr(spec, field) != meta[field] for field in (
                "ability_id", "line_index", "oracle_line", "cost_text", "effect_text",
            ))
            or dict(spec.mana_cost) != mana
            or raw.get("fixed_mana_outputs") != [mode.to_dict() for mode in spec.modes]):
        raise PackError("Mana self-damage descriptor and activation catalog disagree")
    return raw["fixed_mana_outputs"], result.amount


def _lower_dynamic_mana_amount(amount, *, schema_version):
    """Lower a closed PublicQuantityManaOutput amount without flattening it."""
    if isinstance(amount, ControlledLandSubtypePairManaAmount):
        return {
            "kind": "controlled_land_subtype_pair",
            "land_subtypes": list(amount.land_subtypes),
            "enhanced_amount": amount.enhanced_amount,
        }
    if isinstance(amount, ControlledCreatureThresholdManaAmount):
        return {
            "kind": "controlled_creature_threshold",
            "minimum_creatures": amount.minimum_creatures,
        }
    if isinstance(amount, PublicBoardManaAmount):
        return {
            "kind": "public_board",
            "fact": amount.fact,
            "names": list(amount.names),
        }
    if isinstance(amount, OpponentsAttacked):
        return {"kind": "opponents_attacked_this_turn"}
    raw_amount = amount.to_dict()
    if raw_amount.get("kind") == "public_query_effect_amount":
        return quantities.lower_amount(raw_amount, schema_version=schema_version)
    if raw_amount.get("kind") == "scalar_effect_amount":
        return quantities.lower_amount(raw_amount, schema_version=schema_version)
    if "query" in raw_amount:
        return quantities.lower_public_query(raw_amount, schema_version=schema_version)
    raise PackError(f"Dynamic mana amount {raw_amount.get('kind')!r} is outside the closed family")


def public_quantity_mana(ability, descriptor, raw, meta, mana, *, schema_version):
    """Validate and lower a dynamic ``ManaOutput::Quantity`` activation (schema-v6).

    Covers cards such as ``Axebane Guardian`` and ``Cabal Stronghold`` while
    keeping exact source cost (including nonzero mana like ``{3}, {T}``) and
    spend restrictions intact.
    """
    if (schema_version < 6
            or not isinstance(descriptor, dict)
            or set(descriptor) != {"handler_id", "schema_version", "event", "ability"}
            or descriptor.get("handler_id") != PUBLIC_QUANTITY_MANA_HANDLER_ID
            or type(descriptor.get("schema_version")) is not int
            or descriptor.get("schema_version") != 1
            or descriptor.get("event") != "activate"
            or not isinstance(descriptor.get("ability"), dict)):
        raise PackError("Dynamic mana quantity requires schema-v6 public-quantity v1 authority")
    try:
        spec = PublicQuantityActivatedManaAbilitySpec.from_dict(descriptor["ability"])
    except (TypeError, ValueError) as error:
        raise PackError(f"Invalid public-quantity mana descriptor: {error}") from error
    authority = set(ability.capability_dependencies)
    required_caps = {PUBLIC_QUANTITY_MANA_CAPABILITY, *spec.output.capability_dependencies}
    if not required_caps <= authority:
        raise PackError("Dynamic mana quantity lacks required capability proof")
    costs = spec.costs
    output = spec.output
    if (spec.to_dict() != descriptor["ability"]
            or output.to_dict() != raw.get("dynamic_mana_output")
            or raw.get("fixed_mana_outputs") != []
            or raw.get("color_set_mana_output") is not None
            or raw.get("mana_spend_restriction") != output.restriction
            or any(getattr(costs, field) != meta[field] for field in (
                "ability_id", "line_index", "oracle_line", "cost_text", "effect_text",
            ))
            or dict(costs.mana_cost) != mana
            or costs.tap_source != raw.get("tap_source")
            or costs.sacrifice_source != raw.get("sacrifice_source")
            or costs.life_payment != raw.get("life_payment")):
        raise PackError("Dynamic mana quantity descriptor and activation catalog disagree")
    lowered_amount = _lower_dynamic_mana_amount(output.amount, schema_version=schema_version)
    return {
        "kind": "mana",
        "value": {
            "kind": "quantity",
            "value": {
                "selection": output.selection,
                "colors": [COLORS[color] for color in output.colors],
                "amount": lowered_amount,
            },
        },
    }


def crew_activation(context, ability, raw, meta, mana, authorities):
    """Validate and lower a closed ordinary Crew activation (schema-v6)."""
    if (context.schema_version < 6
            or ability.event != "activate"
            or ability.active_zone != "battlefield"
            or len(authorities) != 1
            or CREW_CAPABILITY_ID not in ability.capability_dependencies):
        raise PackError("Crew activation requires schema-v6 battlefield authority")
    descriptor = authorities[0]
    if (not isinstance(descriptor, dict)
            or descriptor.get("handler_id") != CREW_HANDLER_ID
            or type(descriptor.get("schema_version")) is not int
            or descriptor.get("schema_version") != 1
            or descriptor.get("event") != "activate"
            or not isinstance(descriptor.get("ability"), dict)):
        raise PackError("Crew activation requires its exact crew.v1 handler descriptor")
    try:
        spec = OrdinaryCrewAbilitySpec.from_dict(descriptor["ability"])
    except (TypeError, ValueError) as error:
        raise PackError(f"Invalid Crew activation descriptor: {error}") from error
    if (spec.to_dict() != descriptor["ability"]
            or raw.get("crew_threshold") != spec.threshold
            or not 0 <= spec.threshold <= _MAX_U32
            or raw.get("tap_source") is not False
            or raw.get("sacrifice_source") is not False
            or raw.get("mana_ability") is not False
            or raw.get("sorcery_speed") is not False
            or raw.get("life_payment") != 0
            or raw.get("loyalty_delta") is not None
            or any(mana.values())
            or ability.target_schema is not None
            or raw.get("target_schema") is not None
            or list(ability.effects) != [CREW_EFFECT]
            or any(meta[field] != getattr(spec, field) for field in ("ability_id", "line_index", "oracle_line"))):
        raise PackError("Crew activation catalog, cost, or effect differs from its Crew spec")
    requirements = {}
    if spec.once_each_turn:
        if ONCE_PER_TURN_CAPABILITY not in ability.capability_dependencies:
            raise PackError("Once-per-turn Crew activation lacks usage limit capability proof")
        requirements["limit"] = "once_per_turn"
    return spec.threshold, requirements


def loyalty_activation(ability, raw, *, schema_version):
    """Validate a Planeswalker loyalty activation cost (schema-v6)."""
    delta = raw.get("loyalty_delta")
    if delta is None:
        return None
    if (schema_version < 6
            or type(delta) is not int
            or not _MIN_I32 <= delta <= _MAX_I32
            or ability.active_zone != "battlefield"
            or raw.get("zones") != ["battlefield"]
            or raw.get("sorcery_speed") is not True
            or raw.get("mana_ability") is not False
            or raw.get("tap_source") is not False
            or raw.get("sacrifice_source") is not False
            or raw.get("discard_source") is not False
            or raw.get("exile_source") is not False
            or raw.get("untap_source") is not False
            or raw.get("life_payment") != 0
            or any(raw.get("mana", {}).values())
            or not isinstance(ability.cost_schema, dict)
            or ability.cost_schema.get("loyalty_delta") != delta
            or not ability.effects):
        raise PackError("Loyalty activation requires schema-v6 sorcery-speed loyalty-only cost")
    return delta


def unearth_activation(ability, authorities, *, schema_version):
    """Validate a fixed-mana Unearth graveyard activation (schema-v6)."""
    if (schema_version < 6
            or ability.active_zone != "graveyard"
            or len(authorities) != 1
            or UNEARTH_CAPABILITY_ID not in ability.capability_dependencies):
        raise PackError("Unearth activation requires schema-v6 graveyard authority")
    descriptor = authorities[0]
    if (not isinstance(descriptor, dict)
            or descriptor.get("handler_id") != UNEARTH_ABILITY_HANDLER_ID
            or type(descriptor.get("schema_version")) is not int
            or descriptor.get("schema_version") != 1
            or descriptor.get("event") != "activate"
            or descriptor.get("requires_complete_card_program") is not True
            or not isinstance(descriptor.get("ability"), dict)):
        raise PackError("Unearth requires its closed fixed-mana v1 handler descriptor")
    try:
        spec = OrdinaryUnearthAbilitySpec.from_dict(descriptor["ability"])
    except (TypeError, ValueError) as error:
        raise PackError(f"Invalid Unearth activation descriptor: {error}") from error
    mana_dict = dict(spec.mana_cost)
    mana_wire = checked_mana_vector(mana_dict, allow_zero=False, label="Unearth")
    expected_cost = expected_cost_schema(mana_dict, spec.cost_text)
    if (spec.to_dict() != descriptor["ability"]
            or ability.cost_schema != expected_cost
            or list(ability.effects) != [{"op": "unearth", "action": "return"}]):
        raise PackError("Unearth cost or effect differs from its verified descriptor")
    return "unearth", "sorcery", mana_wire


def graveyard_copy_activation(ability, raw, authorities, *, schema_version):
    """Validate a fixed-mana Embalm or Eternalize graveyard activation (schema-v6)."""
    if (schema_version < 6
            or ability.active_zone != "graveyard"
            or len(authorities) != 1
            or GRAVEYARD_COPY_KEYWORD_CAPABILITY not in ability.capability_dependencies):
        raise PackError("Embalm/Eternalize requires schema-v6 graveyard authority")
    descriptor = authorities[0]
    keyword = descriptor.get("keyword") if isinstance(descriptor, dict) else None
    if (not isinstance(descriptor, dict)
            or descriptor.get("handler_id") != GRAVEYARD_COPY_KEYWORD_HANDLER
            or type(descriptor.get("schema_version")) is not int
            or descriptor.get("schema_version") != 1
            or descriptor.get("event") != "activate"
            or descriptor.get("requires_complete_card_program") is not True
            or keyword not in _GRAVEYARD_COPY_KEYWORDS
            or raw.get("zones") != ["graveyard"]
            or raw.get("exile_source") is not True
            or raw.get("sorcery_speed") is not True
            or raw.get("tap_source") is not False
            or raw.get("sacrifice_source") is not False
            or raw.get("discard_source") is not False
            or raw.get("mana_ability") is not False
            or not ability.effects):
        raise PackError("Embalm/Eternalize requires its closed graveyard exile-copy carrier")
    expected_cost = expected_cost_schema(raw["mana"], raw["cost_text"], exile_source=True)
    if ability.cost_schema != expected_cost or ability.target_schema is not None:
        raise PackError("Embalm/Eternalize cost or target schema differs from source declarations")
    return keyword, "sorcery"


def encore_activation(ability, authorities, *, schema_version):
    """Validate a fixed-mana Encore graveyard activation (schema-v6)."""
    if (schema_version < 6
            or ability.active_zone != "graveyard"
            or len(authorities) != 1
            or FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID not in ability.capability_dependencies):
        raise PackError("Encore activation requires schema-v6 graveyard authority")
    descriptor = authorities[0]
    if (not isinstance(descriptor, dict)
            or descriptor.get("handler_id") != ENCORE_ABILITY_HANDLER_ID
            or type(descriptor.get("schema_version")) is not int
            or descriptor.get("schema_version") != 1
            or descriptor.get("event") != "activate"
            or descriptor.get("requires_complete_card_program") is not True
            or not isinstance(descriptor.get("ability"), dict)):
        raise PackError("Encore requires its closed fixed-mana v1 handler descriptor")
    try:
        spec = FixedEncoreSpec.from_dict(descriptor["ability"])
    except (TypeError, ValueError) as error:
        raise PackError(f"Invalid Encore activation descriptor: {error}") from error
    mana_dict = dict(spec.mana_cost)
    mana_wire = checked_mana_vector(mana_dict, allow_zero=False, label="Encore")
    expected_cost = expected_cost_schema(mana_dict, spec.cost_text, exile_source=True)
    if (spec.to_dict() != descriptor["ability"]
            or ability.cost_schema != expected_cost
            or not ability.effects):
        raise PackError("Encore cost or effect differs from its verified descriptor")
    return "encore", "sorcery", mana_wire


def channel_hand_activation(ability, raw, meta, mana, *, schema_version):
    """Validate a non-cycling hand discard activation (Channel, schema-v6)."""
    if (schema_version < 6
            or ability.active_zone != "hand"
            or raw.get("zones") != ["hand"]
            or raw.get("discard_source") is not True
            or raw.get("tap_source") is not False
            or raw.get("sacrifice_source") is not False
            or raw.get("exile_source") is not False
            or raw.get("mana_ability") is not False
            or raw.get("sorcery_speed") is not False
            or raw.get("builtin_semantic_key") != ability.key
            or not any(mana.values())
            or not ability.effects):
        raise PackError("Channel hand activation requires schema-v6 hand discard and nonzero mana")
    expected_cost = expected_cost_schema(mana, meta["cost_text"], discard_source=True)
    if ability.cost_schema != expected_cost or ability.target_schema != raw.get("target_schema"):
        raise PackError("Channel activation price or targets differ from source declarations")
    return "channel_hand"


def _expected_compact_choice(catalog_choice):
    compact = {
        "k": catalog_choice["kind"],
        "n": catalog_choice["count"],
        "z": catalog_choice["zone"],
    }
    if catalog_choice["card_type"] is not None:
        compact["t"] = catalog_choice["card_type"]
    if catalog_choice["another"]:
        compact["other"] = 1
    if "predicate" in catalog_choice:
        compact["q"] = catalog_choice["predicate"]
    return compact


def _lower_selected_predicate(raw_pred, *, zone, payer_field, schema_version):
    """Validate and translate a closed CostChoice ObjectQuerySpec to a native SelectedCost predicate."""
    if not isinstance(raw_pred, dict):
        raise PackError("Selected activation cost predicate must be an object")
    try:
        query = ObjectQuerySpec.from_dict(raw_pred)
    except (TypeError, ValueError) as error:
        raise PackError("Selected activation cost predicate is malformed") from error
    if (query.to_dict() != raw_pred
            or query.zones != (zone,)
            or query.known_to_actor is not True
            or getattr(query, payer_field) != "$actor"):
        raise PackError("Selected activation cost predicate deviates from exact payer/zone access")
    other_payer = "owner" if payer_field == "controller" else "controller"
    if getattr(query, other_payer) is not None:
        raise PackError("Selected activation cost predicate mixes payer ownership and control")
    exclude_source = False
    if query.exclude_ref is not None:
        if query.exclude_ref not in ("$source", "$source.ref"):
            raise PackError("Selected activation cost carries an unsupported source exclusion")
        exclude_source = True
    native_dict = query.to_dict()
    native_dict.pop("known_to_actor", None)
    native_dict.pop(payer_field, None)
    native_dict.pop("exclude_ref", None)
    if query.subtypes_all:
        if len(query.subtypes_all) != 1 or query.subtypes_any:
            raise PackError("Selected activation cost requires a single subtype or subtypes_any")
        native_dict.pop("subtypes_all", None)
        native_dict["subtypes_any"] = list(query.subtypes_all)
    predicate = lower_object_predicate(
        native_dict,
        zones=[zone],
        controller="any",
        exclude_source=False,
        schema_version=schema_version,
        allow_token=True,
        allow_keywords=True,
    )
    return predicate, exclude_source


def selected_object_payment(ability, catalog_choices, *, schema_version):
    """Lower one closed selected object activation cost (sacrifice/discard/exile/tap).

    Preserves the exact v5 legacy ``kind: "sacrifice"`` shape for the single
    controlled-Goblin sacrifice; emits the general v6 ``kind: "selected"``
    SelectedCost contract for all other closed predicates, counts, and actions.
    """
    if not catalog_choices:
        return None
    if (not isinstance(catalog_choices, list)
            or len(catalog_choices) != 1
            or not isinstance(catalog_choices[0], dict)):
        raise PackError("Selected activation costs require exactly one closed choice entry")
    choice = catalog_choices[0]
    keys = set(choice)
    if keys not in (_BASE_CHOICE_KEYS, _BASE_CHOICE_KEYS | {"predicate"}):
        raise PackError("Selected activation cost retains an unported choice field")
    kind = choice["kind"]
    spec = _SELECTED_COST_TABLE.get(kind)
    if spec is None:
        raise PackError(f"Selected activation cost kind {kind!r} is not admitted")
    operation, access, zone, payer_field, capability = spec
    count = choice["count"]
    another = choice["another"]
    card_type = choice["card_type"]
    if (type(count) is not int or not 1 <= count <= 65535
            or type(another) is not bool
            or choice["zone"] != zone
            or capability not in ability.capability_dependencies):
        raise PackError("Selected activation cost lacks exact count, zone, or capability proof")
    compact = _expected_compact_choice(choice)
    if (not isinstance(ability.cost_schema, dict)
            or ability.cost_schema.get("choices") != [compact]
            or type(ability.cost_schema["choices"][0]["n"]) is not int):
        raise PackError("Selected activation cost differs from its bound cost_schema")

    # Preserve exact v5/v6 legacy encoding for single controlled-Goblin sacrifice.
    if (kind == "sacrifice_one" and count == 1 and not another and card_type is None
            and choice.get("predicate") == _GOBLIN_QUERY):
        native_query = ObjectQuerySpec(zones=("battlefield",), subtypes_any=("goblin",))
        predicate = lower_object_predicate(
            native_query.to_dict(), controller="context_controller", schema_version=schema_version,
        )
        return {"objects": [{"kind": "sacrifice", "predicate": predicate}]}

    if schema_version < 6:
        raise PackError("Generalized selected object activation costs require schema-v6")
    if another and operation not in ("sacrifice", "exile"):
        raise PackError("Source exclusion is only admitted for selected sacrifice or graveyard exile")

    predicate = None
    if "predicate" in choice:
        if card_type is not None:
            raise PackError("Selected activation cost cannot mix card_type and predicate")
        predicate, pred_excludes_source = _lower_selected_predicate(
            choice["predicate"], zone=zone, payer_field=payer_field, schema_version=schema_version,
        )
        another = another or pred_excludes_source
    elif card_type is not None:
        if card_type not in CARD_TYPES:
            raise PackError(f"Selected activation cost card_type {card_type!r} is unsupported")
        predicate = lower_object_predicate(
            ObjectQuerySpec(zones=(zone,), types_any=(card_type,)).to_dict(),
            zones=[zone],
            controller="any",
            exclude_source=False,
            schema_version=schema_version,
        )

    term = {
        "operation": operation,
        "access": access,
        "source_relation": "another" if another else "eligible",
        "count": count,
    }
    if predicate is not None:
        term["predicate"] = predicate
    return {"objects": [{"kind": "selected", "term": term}]}


def selected_goblin_payment(ability, catalog_choices, *, schema_version):
    """Backwards-compatible alias delegating to the generalized selected cost lowering."""
    return selected_object_payment(ability, catalog_choices, schema_version=schema_version)


def _common_attachment_catalog_ok(raw, *, allow_zero_mana):
    return (
        all(raw.get(field) == default for field, default in COMMON_ATTACHMENT_CATALOG_DEFAULTS.items())
        and (allow_zero_mana or any(raw.get("mana", {}).values()))
    )


def reconfigure_activation(context, ability, raw, meta, mana):
    """Validate and classify a closed V6 fixed-mana Reconfigure attach/unattach ability.

    Preserves fail-closed rejection of unsupported unattach activation conditions
    instead of silently dropping or fake-lowering them.
    """
    if context.schema_version < 6:
        raise PackError("Reconfigure activation requires schema-v6 and a verified source face")
    verified_equipment_face(
        context, required_types=("artifact", "creature"), required_subtypes=("equipment",),
        label="Reconfigure activation",
    )
    if (ability.event != "activate" or ability.active_zone != "battlefield"
            or len(ability.handlers) != 1
            or RECONFIGURE_CAPABILITY not in ability.capability_dependencies
            or not _common_attachment_catalog_ok(raw, allow_zero_mana=False)):
        raise PackError("Reconfigure activation falls outside the closed fixed-mana Equipment pair")
    expected_cost = expected_cost_schema(mana, meta["cost_text"])
    if ability.cost_schema != expected_cost or raw.get("mana") != mana:
        raise PackError("Reconfigure activation cost differs from its pinned catalog declaration")
    if (ability.target_schema == RECONFIGURE_TARGET_SCHEMA
            and raw.get("target_schema") == RECONFIGURE_TARGET_SCHEMA
            and list(ability.effects) == [ATTACH_SOURCE_EFFECT]):
        return {"attachment": "reconfigure_attach"}
    if (ability.target_schema is None
            and raw.get("target_schema") is None
            and list(ability.effects) == [UNATTACH_SOURCE_EFFECT]):
        return {"attachment": "reconfigure_unattach"}
    raise PackError("Reconfigure activation requires an exact attach or unattach payload")


def _equip_keyword_authorization(context, ability, raw, required_capability):
    return [
        sibling for sibling in context.program.abilities
        if sibling is not ability and sibling.trust_level == "trusted"
        and sibling.active_zone == "battlefield"
        and context.is_current_face(sibling)
        and (sibling.provenance.get("source_span") or {}).get("line") == raw.get("line_index", -2) + 1
        and sibling.provenance.get("template_id") == "printed-keyword-list-v1"
        and required_capability in sibling.capability_dependencies
        and set(sibling.coverage) == {"generated_oracle_ir", "activated_ability", "equip"}
        and not sibling.handlers and not sibling.effects
        and sibling.target_schema is None and sibling.cost_schema is None
    ]


def restricted_equip_requirement(context, ability, raw, mana):
    """Validate a closed V6 restricted-Equip carrier without fake-lowering mismatched catalog rows."""
    if context.schema_version < 6:
        raise PackError("Restricted Equip requires schema-v6 and a verified source face")
    verified_equipment_face(context, label="Restricted Equip")
    authorization = _equip_keyword_authorization(context, ability, raw, RESTRICTED_EQUIP_CAPABILITY)
    if (len(authorization) != 1
            or raw.get("builtin_semantic_key") != "builtin:equip"
            or raw.get("target_schema") != RESTRICTED_EQUIP_TARGET_SCHEMA
            or raw.get("mana") != mana
            or not _common_attachment_catalog_ok(raw, allow_zero_mana=True)
            or ability.cost_schema is not None or ability.target_schema is not None or ability.effects):
        raise PackError("Restricted Equip activation differs from its verified upstream declaration")
    return {"attachment": "equip"}


def granted_equip_activation(context, ability, raw, meta, mana):
    """Validate an intrinsic granted Equip activation paired with its static public-state grant."""
    if context.schema_version < 6:
        raise PackError("Granted Equip activation requires schema-v6 and a verified source face")
    face = verified_equipment_face(context, required_types=(), required_subtypes=(), label="Granted Equip activation")
    prefix = f"ability:granted:{face.face_id}:"
    if not isinstance(ability.ability_id, str) or not ability.ability_id.startswith(prefix):
        raise PackError("Granted Equip activation lacks a face-scoped granted identity")
    suffix = ability.ability_id[len(prefix):]
    static_id = f"static:{face.face_id}:{suffix}"
    grant_siblings = [
        sibling for sibling in context.program.abilities
        if sibling is not ability and sibling.ability_id == static_id
        and sibling.active_zone == "battlefield"
        and context.is_current_face(sibling)
        and "continuous.ability.fixed_public_state_grant" in sibling.capability_dependencies
    ]
    expected_cost = expected_cost_schema(mana, meta["cost_text"])
    if (not suffix or len(grant_siblings) != 1
            or ability.event != "activate" or ability.active_zone != "battlefield"
            or len(ability.handlers) != 1
            or not GRANTED_EQUIP_CAPABILITIES <= set(ability.capability_dependencies)
            or not _common_attachment_catalog_ok(raw, allow_zero_mana=True)
            or raw.get("mana") != mana
            or ability.cost_schema != expected_cost
            or ability.target_schema != EQUIP_TARGET_SCHEMA
            or raw.get("target_schema") != EQUIP_TARGET_SCHEMA
            or list(ability.effects) != [ATTACH_SOURCE_EFFECT]):
        raise PackError("Granted Equip activation lacks its verified static grant or exact attach payload")
    return {"attachment": "equip"}
