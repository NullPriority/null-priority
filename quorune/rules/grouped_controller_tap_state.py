"""One original three-role loyalty result partitioned by current control."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from .linked_loyalty_exile_shapes import _LOYALTY_COST_DEFAULTS, has_plain_loyalty_catalog


CAPABILITY = "resolution.target_set.grouped_controller_tap_untap_life"
MECHANIC = "grouped-controller-tap-untap-life"
TEMPLATE = "loyalty-grouped-controller-tap-untap-life-v1"
FIELD = "grouped_controller_tap_state_version"
GROUPS = ("artifact", "creature", "land")
DEPENDENCIES = (
    CAPABILITY, "permanent.untap.effect", "permanent.tap.effect", "life.change.effect",
    "resolution.effect.fixed_homogeneous_target_set", "target.revalidate_resolution",
)


def grouped_loyalty_targets():
    return {"groups": [
        {"id": kind, "zones": ["battlefield"], "categories": ["permanent"],
         "types_any": [kind], "min": 0, "max": 1}
        for kind in GROUPS
    ]}


def grouped_loyalty_results():
    return (
        {"op": "untap_targets", FIELD: 1},
        {"op": "tap_targets", FIELD: 1},
        {"op": "life", "player": "$controller", "delta": 2},
    )


def grouped_loyalty_activation_dependencies(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if (len(effects) != 3 or MECHANIC not in mechanics or active_zone != "battlefield"
            or type((cost_schema or {}).get("loyalty_delta")) is not int
            or FrozenMap(cost_schema) != FrozenMap({**_LOYALTY_COST_DEFAULTS, "text": "+1", "loyalty_delta": 1})
            or not isinstance(target_schema, Mapping)
            or FrozenMap(target_schema) != FrozenMap(grouped_loyalty_targets())):
        return ()
    if (any(type(group[field]) is not int for group in target_schema["groups"] for field in ("min", "max"))
            or any(type(effect.get(FIELD)) is not int for effect in effects[:2])
            or type(effects[2].get("delta")) is not int
            or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, grouped_loyalty_results()))):
        return ()
    return DEPENDENCIES


def grouped_loyalty_runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    required = grouped_loyalty_activation_dependencies(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not required or program.provenance.get("template_id") != TEMPLATE
            or not has_plain_loyalty_catalog(program, require_semantic_key=True)):
        raise ValueError("Grouped tap and untap need the original three-role loyalty activation")
    return required


def is_closed_grouped_loyalty_program(program):
    try:
        required = grouped_loyalty_runtime_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required and set(required) <= set(program.capability_dependencies))


def bind_grouped_controlled_tap_state(host, item, effect):
    if FIELD not in effect:
        return effect
    program = host.semantics.get(item.semantic_key)
    groups = item.context.get("target_groups_current")
    if (not isinstance(groups, Mapping) or set(groups) != set(GROUPS)
            or any(len(refs) > 1 for refs in groups.values())
            or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("targets_revalidated") is not True
            or item.context.get("currently_resolving") is not True
            or type(effect.get(FIELD)) is not int or effect not in grouped_loyalty_results()[:2]
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not grouped_loyalty_runtime_dependencies(program)):
        raise ValueError("Grouped tap state requires the original revalidated loyalty result")
    selections = [ref for role in GROUPS for ref in groups[role]]
    if selections != list(item.targets):
        raise ValueError("Grouped tap state changed the original role slots")
    untap = effect["op"] == "untap_targets"
    cards = []
    snapshots = item.context.get("target_snapshots", {})
    for ref in dict.fromkeys(ref for ref in selections if ref is not None):
        original = snapshots.get(ref, {})
        card = host.state.cards.get(original.get("object_id"))
        if (card is not None and card.zone == "battlefield" and not card.phased_out
                and card.zone_change_counter == original.get("zone_change_counter")
                and (card.controller == item.controller) == untap):
            cards.append(card.ref)
    return {"op": effect["op"], "cards": cards, "maximum_targets": 3}
