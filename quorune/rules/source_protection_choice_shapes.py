from __future__ import annotations

"""Closed typed protection branches through the existing ability bundle owner."""

from collections.abc import Mapping

from ..ability_fragments import ProtectionSpec, ability_fragment_from_dict
from ..compiler.source_protection_choices import CAPABILITY, COLORS, MECHANIC, TOKEN_PROTECTION_TEMPLATE
from ..object_predicate import ObjectQuerySpec, object_query_capabilities
from ..replacement.immutable import immutable_fingerprint, thaw_value
from .effect_shape_walkers import contains_nested_key
from .temporary_ability_grant import decode_temporary_ability_grant
from .spell_closure_common import is_unconditional_direct_spell_program


WHITE_CREATURE_PROTECTION_CAPABILITY = "continuous.resolution.white_creature_protection_choice"
WHITE_CREATURE_PROTECTION_FIELD = "white_creature_protection_color"
CONTROLLED_CREATURE_PROTECTION_FIELD = "controlled_creature_protection_color"
ARTIFACT_CREATURE_PROTECTION_FIELD = "artifact_creature_protection_color"
TOKEN_PROTECTION_CAPABILITY = "spell.tokens_and_artifact_creature_protection_choice"
PROTECTION_COLOR_FIELDS = (
    WHITE_CREATURE_PROTECTION_FIELD, CONTROLLED_CREATURE_PROTECTION_FIELD, ARTIFACT_CREATURE_PROTECTION_FIELD,
)


def _creature_protection_query(controller, field):
    if field not in PROTECTION_COLOR_FIELDS:
        raise ValueError("Unknown creature protection scope")
    return ObjectQuerySpec(
        zones=("battlefield",), controller=controller,
        types_all=("artifact", "creature") if field == ARTIFACT_CREATURE_PROTECTION_FIELD else ("creature",),
        colors_all=("W",) if field == WHITE_CREATURE_PROTECTION_FIELD else (),
    )


def _creature_protection_result(field, color, controller):
    return {"op": "modify_all_matching_permanents_until_end_of_turn",
            "predicate": _creature_protection_query(controller, field).to_dict(),
            "power": 0, "toughness": 0, "keywords": [], field: color}


def creature_protection_choice(field):
    return {"op": "choose_option", "player": "$controller", "prompt": "Choose a protection color.",
            "options": [{"id": color, "label": label} for color, label in COLORS],
            "then_by_choice": {color: [_creature_protection_result(field, color, "$controller")] for color, _ in COLORS}}


def white_creature_protection_result(color, controller="$controller", *, white_only=True):
    field = WHITE_CREATURE_PROTECTION_FIELD if white_only else CONTROLLED_CREATURE_PROTECTION_FIELD
    return _creature_protection_result(field, color, controller)


def white_creature_protection_choice(*, white_only=True):
    return creature_protection_choice(WHITE_CREATURE_PROTECTION_FIELD if white_only else CONTROLLED_CREATURE_PROTECTION_FIELD)


def _creature_protection_dependencies(field):
    owner = TOKEN_PROTECTION_CAPABILITY if field == ARTIFACT_CREATURE_PROTECTION_FIELD else WHITE_CREATURE_PROTECTION_CAPABILITY
    return (owner, "protection.typed.debt",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            *object_query_capabilities(_creature_protection_query("$controller", field).to_dict()))


def validate_white_creature_protection_result(effect, actor, *, white_only=True):
    field = WHITE_CREATURE_PROTECTION_FIELD if white_only else CONTROLLED_CREATURE_PROTECTION_FIELD
    return validate_creature_protection_result(effect, actor, field)


def validate_creature_protection_result(effect, actor, field):
    color = effect.get(field)
    fields = {key: value for key, value in effect.items() if key != "_runtime_source"}
    if (type(color) is not str or color not in dict(COLORS)
            or immutable_fingerprint(fields) != immutable_fingerprint(_creature_protection_result(field, color, actor))):
        raise ValueError("Chosen protection requires the exact current controlled creature set")
    return color


def _fixed_borg_creation_dependencies(effect, mechanics):
    from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    expected = {
        "op": "create_token", "controller": "$controller", "name": fixed_ordinary_token_name("Borg"),
        "quantity": 2, "characteristics": fixed_creature_token_characteristics(
            ("Artifact", "Creature"), "Borg", [], "1", "1",
        ),
    }
    if "cr-111-tokens" not in mechanics or immutable_fingerprint(effect) != immutable_fingerprint(expected):
        return ()
    return fixed_token_creation_node_capabilities(
        effects=(thaw_value(effect),), target_schema=None, mechanic_ids={"cr-111-tokens"},
    )


def source_protection_choice_capabilities(*, effects, target_schema, mechanic_ids):
    from ..compiler.untap_protection_choice_templates import untap_source_protection_choice_capabilities

    if untap_deps := untap_source_protection_choice_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
    ):
        return untap_deps
    for field in PROTECTION_COLOR_FIELDS:
        if contains_nested_key(effects, field):
            with_tokens = field == ARTIFACT_CREATURE_PROTECTION_FIELD
            if (target_schema is not None or len(effects) != (2 if with_tokens else 1)
                    or not {"protection", "cr-611-continuous-effects"} <= set(mechanic_ids)
                    or immutable_fingerprint(effects[-1]) != immutable_fingerprint(creature_protection_choice(field))):
                return ()
            required = _creature_protection_dependencies(field)
            if not with_tokens:
                return required
            token = _fixed_borg_creation_dependencies(effects[0], mechanic_ids)
            return (*required, *token) if token else ()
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
    marked = TOKEN_PROTECTION_CAPABILITY in getattr(program, "capability_dependencies", ())
    template = getattr(program, "provenance", {}).get("template_id")
    if (marked or template == TOKEN_PROTECTION_TEMPLATE
            or contains_nested_key((program.effects, program.handlers), ARTIFACT_CREATURE_PROTECTION_FIELD)):
        required = source_protection_choice_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (TOKEN_PROTECTION_CAPABILITY not in required or template != TOKEN_PROTECTION_TEMPLATE
                or not is_unconditional_direct_spell_program(program) or program.trigger_limit is not None):
            raise ValueError("Artifact creature protection requires the complete ordered token spell")
        return required
    if (WHITE_CREATURE_PROTECTION_CAPABILITY in getattr(program, "capability_dependencies", ())
            or contains_nested_key((program.effects, program.handlers), WHITE_CREATURE_PROTECTION_FIELD)
            or contains_nested_key((program.effects, program.handlers), CONTROLLED_CREATURE_PROTECTION_FIELD)):
        required = source_protection_choice_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (not required or not is_unconditional_direct_spell_program(program)
                or program.trigger_limit is not None):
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
    if (TOKEN_PROTECTION_CAPABILITY in program.capability_dependencies
            or contains_nested_key(program.effects, ARTIFACT_CREATURE_PROTECTION_FIELD)):
        try:
            required = source_protection_choice_runtime_dependencies(program)
        except (TypeError, ValueError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    required = set(source_protection_choice_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage))
    return bool(required) and required <= set(program.capability_dependencies)


def is_closed_source_protection_program(program):
    if is_closed_source_protection_choice_program(program):
        return True
    from .source_fixed_protection_shapes import is_closed_source_fixed_protection_program
    return is_closed_source_fixed_protection_program(program)
