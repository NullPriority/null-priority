from __future__ import annotations

"""Closed typed protection branches through the existing ability bundle owner."""

from collections.abc import Mapping

from ..ability_fragments import ProtectionSpec, ability_fragment_from_dict
from ..compiler.source_protection_choices import CAPABILITY, COLORS, MECHANIC
from ..object_predicate import ObjectQuerySpec, object_query_capabilities
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key
from .temporary_ability_grant import decode_temporary_ability_grant


WHITE_CREATURE_PROTECTION_CAPABILITY = "continuous.resolution.white_creature_protection_choice"
WHITE_CREATURE_PROTECTION_FIELD = "white_creature_protection_color"


def _white_creature_protection_query(controller):
    return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller=controller, colors_all=("W",))


def white_creature_protection_result(color, controller="$controller"):
    return {"op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": _white_creature_protection_query(controller).to_dict(),
            "power": 0, "toughness": 0, "keywords": [], WHITE_CREATURE_PROTECTION_FIELD: color}


def white_creature_protection_choice():
    return {"op": "choose_option", "player": "$controller", "prompt": "Choose a protection color.",
            "options": [{"id": color, "label": label} for color, label in COLORS],
            "then_by_choice": {color: [white_creature_protection_result(color)] for color, _ in COLORS}}


def _white_creature_protection_dependencies():
    return (WHITE_CREATURE_PROTECTION_CAPABILITY, "protection.typed.debt",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            *object_query_capabilities(_white_creature_protection_query("$controller").to_dict()))


def validate_white_creature_protection_result(effect, actor):
    color = effect.get(WHITE_CREATURE_PROTECTION_FIELD)
    fields = {key: value for key, value in effect.items() if key != "_runtime_source"}
    if (type(color) is not str or color not in dict(COLORS)
            or FrozenMap(fields) != FrozenMap(white_creature_protection_result(color, actor))
            or any(type(fields.get(key)) is not int for key in ("power", "toughness"))):
        raise ValueError("Chosen protection requires the exact current controlled white creature set")
    return color


def source_protection_choice_capabilities(*, effects, target_schema, mechanic_ids):
    if contains_nested_key(effects, WHITE_CREATURE_PROTECTION_FIELD):
        if (target_schema is not None or len(effects) != 1
                or not {"protection", "cr-611-continuous-effects"} <= set(mechanic_ids)
                or FrozenMap(effects[0]) != FrozenMap(white_creature_protection_choice())):
            return ()
        branches = effects[0]["then_by_choice"]
        if any(any(type(branch[0].get(key)) is not int for key in ("power", "toughness")) for branch in branches.values()):
            return ()
        return _white_creature_protection_dependencies()
    if target_schema is not None or not {MECHANIC, "protection", "cr-611-continuous-effects"} <= set(mechanic_ids) or len(effects) != 1:
        return ()
    choice = effects[0]
    if (not isinstance(choice, Mapping) or set(choice) != {"op", "player", "prompt", "options", "then_by_choice"}
            or choice["op"] != "choose_option" or choice["player"] != "$controller"
            or choice["prompt"] != "Choose a protection color."):
        return ()
    options = choice["options"]
    if not isinstance(options, (list, tuple)) or list(options) != [{"id": symbol, "label": word} for symbol, word in COLORS]:
        return ()
    branches = choice["then_by_choice"]
    if not isinstance(branches, Mapping) or set(branches) != {symbol for symbol, _ in COLORS}:
        return ()
    for symbol, branch in branches.items():
        if not isinstance(branch, (list, tuple)) or len(branch) != 1 or not isinstance(branch[0], Mapping):
            return ()
        grant = branch[0]
        try:
            keywords, fragments = decode_temporary_ability_grant(grant)
            if (keywords or len(fragments) != 1 or grant["card"] != "$source.zone_object"
                    or grant["exclude_source"] or grant["printed_only"]):
                return ()
            fragment = ability_fragment_from_dict(fragments[0])
        except (TypeError, ValueError, KeyError):
            return ()
        if not isinstance(fragment, ProtectionSpec) or fragment.quality != symbol:
            return ()
    return tuple(sorted((CAPABILITY, "protection.typed.debt",
        "continuous.resolution.fixed_characteristics_until_end_of_turn")))


def source_protection_choice_runtime_dependencies(program):
    if (WHITE_CREATURE_PROTECTION_CAPABILITY in getattr(program, "capability_dependencies", ())
            or contains_nested_key((program.effects, program.handlers), WHITE_CREATURE_PROTECTION_FIELD)):
        required = source_protection_choice_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (not required or (program.event, program.active_zone) != ("resolve", "stack")
                or not program.ability_id.startswith("spell:") or program.event_condition is not None
                or program.cost_schema is not None or program.handlers or program.trigger_limit is not None):
            raise ValueError("White creature protection requires its original untargeted resolving color choice")
        return required
    marked = MECHANIC in program.coverage
    for effect in program.effects:
        branches = effect.get("then_by_choice")
        if effect.get("op") != "choose_option" or not isinstance(branches, Mapping):
            continue
        marked = marked or any(isinstance(branch, (list, tuple)) and any(
            isinstance(leaf, Mapping) and leaf.get("op") == "apply_source_characteristics_until_end_of_turn"
            and leaf.get("schema_version") == 7 and leaf.get("card") == "$source.zone_object"
            and isinstance(leaf.get("ability_fragments"), (list, tuple))
            and any(isinstance(fragment, Mapping) and fragment.get("kind") == "protection"
                for fragment in leaf["ability_fragments"])
            for leaf in branch) for branch in branches.values())
    if not marked:
        return ()
    required = source_protection_choice_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage)
    if not required:
        raise ValueError("Source color protection requires its complete choice and source authority")
    return required


def is_closed_source_protection_choice_program(program):
    required = set(source_protection_choice_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage))
    return bool(required) and required <= set(program.capability_dependencies)


def is_closed_source_protection_program(program):
    if is_closed_source_protection_choice_program(program):
        return True
    from .source_fixed_protection_shapes import is_closed_source_fixed_protection_program
    return is_closed_source_fixed_protection_program(program)
