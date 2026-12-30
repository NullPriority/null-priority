"""Derive complete fixed creature token definitions from typed V2 effect data."""

import hashlib

from quorune.characteristic_evaluation import type_parts
from quorune.fixed_token_production import fixed_token_effect_shape_is_closed, literal_token_name_version

from .context import COLORS, KEYWORDS, PackError, canonical_json, is_version_one
from .quantities import amount_binding_id, lower_amount


def _printed_integer(value):
    if type(value) is not str:
        return None
    try:
        number = int(value)
    except ValueError:
        return None
    return number if -(2**31) <= number < 2**31 and str(number) == value else None


def _mapped(values, mapping, convert=lambda value: value):
    if not isinstance(values, list) or any(type(value) is not str for value in values):
        return None
    mapped = [mapping.get(convert(value)) for value in values]
    if None in mapped or len(set(mapped)) != len(mapped):
        return None
    return mapped


def lower_fixed_creature_token(context, effect):
    """Admit the ordinary untapped fixed-creature descriptor with complete traits."""
    if (not fixed_token_effect_shape_is_closed(effect) or "tapped" in effect
            or effect["quantity"] >= 2**32
            or "token.creation.fixed_definition" not in context.current_ability.capability_dependencies):
        return None
    values = effect["characteristics"]
    required = {"type_line", "colors", "power", "toughness", "literal_token_name_version"}
    if not required <= set(values) <= required | {"keywords"}:
        return None
    try:
        version = literal_token_name_version(values)
    except ValueError:
        return None
    if version != 1 or type(values["type_line"]) is not str:
        return None
    type_line = values["type_line"]
    if (context.schema_version >= 4 and type_line.startswith("Token Creature \ufffd ")
            and type_line.count("\ufffd") == 1):
        # The pinned declared-amount compiler uses this separator in otherwise
        # complete literal token type lines. Keep the source and exact suffix.
        type_line = type_line.replace(" \ufffd ", " \u2014 ", 1)
    types, subtypes, supertypes = type_parts(type_line)
    represented_types = types == {"creature"} or (
        context.schema_version >= 5 and types == {"artifact", "creature"}
    )
    if not represented_types or not subtypes or supertypes - {"token"}:
        return None
    # The ordinary type-line helper intentionally ignores unknown left-hand words.
    # A closed derivative accepts only its known ordinary creature type.
    head = type_line.replace("\u2013", "\u2014").partition("\u2014")[0].casefold().split()
    if not head or head[0] != "token" or len(head[1:]) != len(types) or set(head[1:]) != types:
        return None
    power = _printed_integer(values["power"])
    toughness = _printed_integer(values["toughness"])
    colors = _mapped(values["colors"], COLORS)
    keywords = _mapped(values.get("keywords", []), KEYWORDS, str.casefold)
    if power is None or toughness is None or colors is None or keywords is None or "colorless" in colors:
        return None

    return _register(context, effect, {
        "card_types": sorted(types), "subtypes": sorted(subtypes), "colors": colors,
        "power": power, "toughness": toughness, "keywords": keywords, "abilities": [],
    })


def _register(context, effect, traits):
    token_id, path = context.token_scope()
    definition = {
        "id": token_id,
        "parent_card": context.record.oracle_id,
        "parent_ability": context.current_ability.key,
        "name": effect["name"],
        **traits,
    }
    if path is not None:
        definition["instruction_path"] = path
    definition["definition_sha256"] = hashlib.sha256(canonical_json(definition)).hexdigest()
    context.add_token(definition)
    return {"op": "create_token", "token": token_id, "count": effect["quantity"]}


def _any_color_mana_result():
    return {
        "kind": "mana",
        "value": {
            "kind": "one_from",
            "value": {
                "kind": "fixed_colors",
                "value": [COLORS[color] for color in "WUBRG"],
            },
        },
    }


def _predefined_ability_profiles():
    return {
        "tap_sac_any_color_mana_v1": {
            "type_line": "Token Artifact \u2014 Treasure",
            "subtype": "treasure",
            "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
            "capability": "mana.activated.fixed_output",
            "ability_suffix": "mana:0",
            "generic": 0,
            "tap_source": True,
            "result": _any_color_mana_result(),
            "instructions": [],
            "error": "Treasure result lacks its exact typed token mana activation",
        },
        "sac_any_color_mana_v1": {
            "type_line": "Token Artifact \u2014 Gold",
            "subtype": "gold",
            "display_text": "Sacrifice this token: Add one mana of any color.",
            "capability": "mana.activated.fixed_output",
            "ability_suffix": "mana:0",
            "generic": 0,
            "tap_source": False,
            "result": _any_color_mana_result(),
            "instructions": [],
            "error": "Gold result lacks its exact typed token mana activation",
        },
        "two_tap_sac_gain_three_life_v1": {
            "type_line": "Token Artifact \u2014 Food",
            "subtype": "food",
            "display_text": "{2}, {T}, Sacrifice this token: You gain 3 life.",
            "capability": "life.change.effect",
            "ability_suffix": "activated:0",
            "generic": 2,
            "tap_source": True,
            "result": {"kind": "stack"},
            "instructions": [{"op": "gain_life", "amount": 3}],
            "error": "Food result lacks its exact typed token life activation",
        },
        "two_sac_draw_card_v1": {
            "type_line": "Token Artifact \u2014 Clue",
            "subtype": "clue",
            "display_text": "{2}, Sacrifice this token: Draw a card.",
            "capability": "zone.draw.library_to_hand",
            "ability_suffix": "activated:0",
            "generic": 2,
            "tap_source": False,
            "result": {"kind": "stack"},
            "instructions": [{"op": "draw", "amount": 1}],
            "error": "Clue result lacks its exact typed token draw activation",
        },
        "one_tap_sac_explore_controlled_creature_v1": {
            "type_line": "Token Artifact \u2014 Map",
            "subtype": "map",
            "display_text": (
                "{1}, {T}, Sacrifice this token: Target creature you control "
                "explores. Activate only as a sorcery."
            ),
            "capability": "keyword_action.explore.single",
            "ability_suffix": "activated:0",
            "timing": "sorcery",
            "generic": 1,
            "tap_source": True,
            "build_targets": _map_token_targets,
            "result": {"kind": "stack"},
            "instructions": [{"op": "library", "instruction": {"kind": "explore", "target": 0}}],
            "error": "Map result lacks its exact typed token explore activation",
        },
    }


def _map_token_targets():
    from quorune.object_predicate import ObjectQuerySpec
    from .predicates import lower_object_predicate

    predicate = lower_object_predicate(
        ObjectQuerySpec(zones=("battlefield",), types_any=("creature",)).to_dict(),
        controller="context_controller",
    )
    return [{"object": {"predicate": predicate}}]


def _predefined_ability_token(context, effect):
    values = effect["characteristics"]
    profile = values.get("activated_ability_profile")
    spec = _predefined_ability_profiles().get(profile)
    if spec is None:
        raise PackError(f"unsupported predefined token activated ability profile {profile!r}")
    if (not fixed_token_effect_shape_is_closed(effect) or "tapped" in effect
            or effect["quantity"] >= 2**32):
        raise PackError("predefined ability token must be an ordinary untapped controller creation")
    expected_values = {
        "type_line": spec["type_line"],
        "literal_token_name_version": 1,
        "activated_ability_profile": profile,
        "display_text": spec["display_text"],
    }
    if (values != expected_values
            or not is_version_one(values["literal_token_name_version"])
            or not {"token.creation.fixed_definition", spec["capability"]}
                   <= set(context.current_ability.capability_dependencies)):
        raise PackError(spec["error"])
    token, _ = context.token_scope()
    targets = spec["build_targets"]() if "build_targets" in spec else []
    ability = {
        "id": f"{token}:{spec['ability_suffix']}",
        "targets": targets,
        "instructions": spec["instructions"],
        "kind": {"kind": "activated", "activation": {
            "timing": spec.get("timing", "priority"),
            "cost": {"mana": {"generic": spec["generic"], "colored": [0] * 6},
                     "tap_source": spec["tap_source"], "sacrifice_source": True},
            "result": spec["result"],
        }},
    }
    return _register(context, effect, {"card_types": ["artifact"], "subtypes": [spec["subtype"]],
                    "colors": [], "keywords": [], "abilities": [ability]})


def lower_fixed_token(context, effect):
    """Lower any closed fixed token definition (creature or predefined artifact token)."""
    if context is not None and context.schema_version >= 5:
        values = effect.get("characteristics")
        if isinstance(values, dict) and "activated_ability_profile" in values:
            return _predefined_ability_token(context, effect)
    return lower_fixed_creature_token(context, effect)


def _attack_this_combat(context, effect):
    source = context.current_ability
    fields = {"created_token_attack_this_combat", "created_token_haste_version"}
    if ((source.event, source.active_zone) != ("step.begin", "battlefield")
            or source.event_condition != {"all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "beginning_combat"},
            ]}
            or any(not is_version_one(effect.get(field)) for field in fields)
            or not is_version_one(effect.get("quantity"))
            or not {"token.creation.fixed_attack_this_combat", "token.creation.fixed_temporary_haste"}
                   <= set(source.capability_dependencies)):
        raise PackError("token attack grant needs its actual beginning-combat event and fixed haste")
    token = lower_fixed_creature_token(context, {key: value for key, value in effect.items() if key not in fields})
    if token is None:
        raise PackError("attack grant lost its exact created creature")
    return {"op": "create_token_attack_this_combat", "token": token["token"]}


def lower_creature_token(context, effect):
    if context is not None and context.schema_version >= 5:
        values = effect.get("characteristics")
        if isinstance(values, dict) and "activated_ability_profile" in values:
            return _predefined_ability_token(context, effect)
        if "created_token_attack_this_combat" in effect or "created_token_haste_version" in effect:
            return _attack_this_combat(context, effect)
    quantity = effect.get("quantity")
    if not isinstance(quantity, dict):
        return lower_fixed_creature_token(context, effect)
    if context is None or context.schema_version < 3:
        return None
    amount = lower_amount(quantity)
    if amount == {"captured": "announced_x"}:
        from .amount_binding import require_announced_x

        require_announced_x(context)
    elif not set(amount) <= {"source_stat", "public_query"}:
        raise PackError("token quantity needs current source or a represented public query")
    binding = amount_binding_id(quantity)
    if binding is not None and sum(
        amount_binding_id(node.get("quantity")) == binding for node in context.current_ability.effects
    ) != 1:
        raise PackError("token quantity does not have one closed binding in this instruction")
    # The derivative definition is independent of the number made by this instruction.
    traits = lower_fixed_creature_token(context, {**effect, "quantity": 1})
    if traits is None:
        return None
    return {"op": "create_token_amount", "token": traits["token"], "amount": amount}
