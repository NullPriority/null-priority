from __future__ import annotations

"""Closed choice composition over the existing source-characteristic owner."""

from collections.abc import Mapping

from ..compiler.source_keyword_choices import (
    ATTACHED_STAT_CHOICE_CAPABILITY, ATTACHED_STAT_CHOICE_MECHANIC, CAPABILITY, MECHANIC,
    attached_stat_choice_effect,
)
from ..replacement.immutable import thaw_value
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES
from ..keyword_counters import keyword_counter_mechanic
from .node_capability_shapes import fixed_source_characteristics_node_capabilities


def _attached_stat_choice_dependencies(effects, target_schema, mechanics):
    from .fixed_resolution_characteristic_shapes import fixed_attached_characteristic_node_capabilities

    if target_schema is not None or len(effects) != 1 or "cr-611-continuous-effects" not in mechanics:
        return ()
    choice = thaw_value(effects[0])
    if not isinstance(choice, Mapping):
        return ()
    options, branches = choice.get("options"), choice.get("then_by_choice")
    if (not isinstance(options, list) or len(options) != 2 or not isinstance(branches, Mapping) or len(branches) != 2):
        return ()
    deltas = []
    dependencies = {ATTACHED_STAT_CHOICE_CAPABILITY}
    for option in options:
        if not isinstance(option, Mapping) or type(option.get("id")) is not str:
            return ()
        branch = branches.get(option["id"])
        if not isinstance(branch, list) or len(branch) != 1 or not isinstance(branch[0], Mapping):
            return ()
        leaf = branch[0]
        power, toughness = leaf.get("power"), leaf.get("toughness")
        if any(type(value) is not int or not -99 <= value <= 99 for value in (power, toughness)):
            return ()
        owned = fixed_attached_characteristic_node_capabilities(effects=branch, target_schema=None, mechanic_ids=mechanics)
        if not owned or leaf.get("op") != "modify_stats_until_end_of_turn":
            return ()
        deltas.append((power, toughness))
        dependencies.update(owned)
    if len(set(deltas)) != 2 or choice != attached_stat_choice_effect(deltas):
        return ()
    return tuple(sorted(dependencies))


def source_keyword_choice_capabilities(*, effects, target_schema, mechanic_ids):
    mechanics = set(mechanic_ids)
    if ATTACHED_STAT_CHOICE_MECHANIC in mechanics:
        return _attached_stat_choice_dependencies(effects, target_schema, mechanics)
    if MECHANIC not in mechanics or not 1 <= len(effects) <= 2:
        return ()
    choice = effects[-1]
    if not isinstance(choice, Mapping) or set(choice) != {"op", "player", "prompt", "options", "then_by_choice"}:
        return ()
    if choice["op"] != "choose_option" or choice["player"] != "$controller" or choice["prompt"] != "Choose a temporary keyword.":
        return ()
    options, branches = choice["options"], choice["then_by_choice"]
    if not isinstance(options, (list, tuple)) or len(options) < 2 or not isinstance(branches, Mapping):
        return ()
    words = []
    for option in options:
        if not isinstance(option, Mapping) or set(option) != {"id", "label"} or option["id"] != option["label"]:
            return ()
        word = option["id"]
        if type(word) is not str or word not in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES:
            return ()
        words.append(word)
    if len(set(words)) != len(words) or set(words) != set(branches):
        return ()
    dependencies = {CAPABILITY}
    if target_schema is not None:
        from ..creature_subtypes import canonical_creature_subtype
        from .node_capability_shapes import fixed_target_characteristics_node_capabilities

        if not isinstance(target_schema, Mapping) or len(effects) != 1 or len(words) not in (2, 3):
            return ()
        base = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1}
        controlled = {**base, "controller_relation": "you"}
        subtypes = target_schema.get("subtypes_any")
        if (type(target_schema.get("count")) is not int or not (
            target_schema == {**base, "types_all": ["artifact", "creature"]}
            or target_schema == {**controlled, "types_any": ["creature"]}
            or isinstance(subtypes, list) and len(subtypes) == 1 and type(subtypes[0]) is str
            and canonical_creature_subtype(subtypes[0]) is not None
            and target_schema == {**controlled, "subtypes_any": subtypes}
        )):
            return ()
        for word, branch in branches.items():
            if (thaw_value(branch) != [{"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": word}]
                    or (keyword_counter_mechanic(word) or word.casefold()) not in mechanics):
                return ()
            owned = fixed_target_characteristics_node_capabilities(
                effects=branch, target_schema=target_schema, mechanic_ids=mechanics,
            )
            if not owned:
                return ()
            dependencies.update(owned)
            dependencies.update(FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[word])
        return tuple(sorted(dependencies))
    for word, branch in branches.items():
        if (not isinstance(branch, (list, tuple)) or len(branch) != 1
                or not isinstance(branch[0], Mapping) or branch[0].get("keywords") not in ([word], (word,))
                or branch[0].get("power") != 0 or branch[0].get("toughness") != 0
                or any(branch[0].get(key) is not None for key in ("set_card_types", "set_subtypes", "set_colors", "base_power", "base_toughness"))
                or (keyword_counter_mechanic(word) or word.casefold()) not in mechanics):
            return ()
        owned = fixed_source_characteristics_node_capabilities(effects=branch, target_schema=None, mechanic_ids=mechanics)
        if not owned:
            return ()
        dependencies.update(owned)
        dependencies.update(FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[word])
    if len(effects) == 2:
        prefix = effects[0]
        if (not isinstance(prefix, Mapping) or prefix.get("keywords") not in ([], ())
                or any(prefix.get(key) is not None for key in ("set_card_types", "set_subtypes", "set_colors", "base_power", "base_toughness"))):
            return ()
        owned = fixed_source_characteristics_node_capabilities(effects=(prefix,), target_schema=None, mechanic_ids=mechanics)
        if not owned:
            return ()
        dependencies.update(owned)
    return tuple(sorted(dependencies))


def source_keyword_choice_runtime_dependencies(program):
    if (getattr(program, "provenance", {}).get("template_id") == "temporary-source-color-choice-v1"
            or any(effect.get("op") == "choose_option" and effect.get("prompt") == "Choose a color."
                   and isinstance(effect.get("then_by_choice"), Mapping)
                   and any(leaf.get("set_colors") for branch in effect["then_by_choice"].values() if isinstance(branch, (list, tuple))
                           for leaf in branch if isinstance(leaf, Mapping)) for effect in program.effects)):
        required = fixed_source_characteristics_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (not required or len(program.effects) != 1 or program.effects[0].get("op") != "choose_option"
                or program.effects[0].get("prompt") != "Choose a color."
                or (program.event, program.active_zone) != ("activate", "battlefield")
                or program.event_condition is not None or program.trigger_limit is not None
                or program.cost_schema is None or len(program.handlers) != 1):
            raise ValueError("A source color activation needs all five exact choices for the original permanent")
        return required
    if (ATTACHED_STAT_CHOICE_CAPABILITY in program.capability_dependencies
            or ATTACHED_STAT_CHOICE_MECHANIC in program.coverage):
        dependencies = _attached_stat_choice_dependencies(program.effects, program.target_schema, set(program.coverage))
        if not dependencies or (program.event, program.active_zone) != ("activate", "battlefield"):
            raise ValueError("Attached stat choice requires the complete original battlefield activation")
        return dependencies
    marked = MECHANIC in program.coverage or getattr(program, "provenance", {}).get("template_id") == "temporary-target-keyword-choice-v1"
    for effect in program.effects:
        branches = effect.get("then_by_choice")
        if effect.get("op") != "choose_option" or not isinstance(branches, Mapping):
            continue
        marked = marked or any(isinstance(branch, (list, tuple)) and any(
            isinstance(leaf, Mapping) and leaf.get("card") == "$source.zone_object"
            and leaf.get("op") == "apply_source_characteristics_until_end_of_turn"
            and "schema_version" not in leaf
            for leaf in branch) for branch in branches.values())
    if not marked:
        return ()
    dependencies = source_keyword_choice_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage)
    if not dependencies:
        raise ValueError("Source keyword choice lacks complete source and branch authority")
    return dependencies


def is_closed_source_keyword_choice_program(program):
    required = set(source_keyword_choice_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage))
    return bool(required) and required <= set(program.capability_dependencies)
