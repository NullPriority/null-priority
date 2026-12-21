"""Chef's Kiss: gain control of single-target spell, copy it, randomly retarget excluding you."""

from __future__ import annotations

from collections.abc import Mapping

from ..errors import GameRuleError
from ..model import CardInstance, StackItem
from ..replacement.immutable import thaw_value


PREDICATE = "spell_targets_only_one_permanent_or_player"
CAPABILITY = "stack.gain_control_copy_random_retarget_excluding_self"
MECHANIC = "chefs-kiss-steal-copy-random-retarget"
MARKER_FIELD = "chefs_kiss_version"
DEPENDENCIES = (
    CAPABILITY,
    "continuous.control.fixed_resolution",
    "trigger.event.normalized_target_announcement",
    "target.revalidate_resolution",
    "stack.copy.fixed_qualified_target",
)


def target_schema() -> dict[str, object]:
    return {
        "zones": ["stack"],
        "categories": ["spell"],
        "predicate": PREDICATE,
        "count": 1,
    }


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


def eligible_spell(host, spell):
    """CR 115.9c. Distinct subjects, not the number of target slots."""
    from ..selection.target_query import TargetSlotQuery

    return (isinstance(spell, StackItem) and spell.kind in {"spell", "spell_copy"}
            and TargetSlotQuery.for_item(spell).matches_only(
                host, lambda target: isinstance(target, str)
                or isinstance(target, CardInstance) and target.zone == "battlefield",
            ))


def dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    schema = program.target_schema
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), MARKER_FIELD)
            and not (isinstance(schema, Mapping) and schema.get("predicate") == PREDICATE)):
        return ()
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers
            or program.cost_schema is not None or program.event_condition is not None
            or MECHANIC not in program.coverage or thaw_value(schema) != target_schema()
            or type(schema["count"]) is not int or thaw_value(program.effects) != [effect_spec()]
            or type(program.effects[0][MARKER_FIELD]) is not int):
        raise ValueError("Random reselection requires the original single-subject spell and complete copy result")
    return DEPENDENCIES


def _reselect(host, spell, resolving_ref):
    """Preserve announcement groups and independently sample each occupied slot."""
    from ..selection.copy_targets import original_copy_groups, prepare_copy_targets, stack_target_slots
    from ..semantic_runtime.intents import RetargetStackItemIntent
    from ..target_source import stack_targeting_source
    from .random_selection import sample_identity_rows

    program = host.semantics.get(spell.semantic_key) if spell.semantic_key else None
    schema = host._stack_target_schema(spell, program)
    if schema is None:
        raise GameRuleError("Missing target schema for random reselection")
    schema, plan, refs = stack_target_slots(spell, schema)
    groups = original_copy_groups(host, schema, spell.modes, refs, spell.context.get("target_groups", {}))
    source = stack_targeting_source(host, spell, phased_out_lki=True)
    source_ref = host._stack_source_ref(spell)
    actor = spell.controller
    candidates = host._target_candidate_map(actor, plan, source_ref=source_ref, acting_source=source)
    selected = []
    for group in plan.groups:
        allowed = []
        for ref in candidates[group.group_id]:
            if ref in (actor, spell.ref):
                continue
            row = host._target_snapshot(ref)
            if row.get("category") == "permanent" and row.get("controller") == actor:
                continue
            allowed.append({"object_id": ref})
        for _ in groups[group.group_id]:
            index = len(selected)
            chosen = sample_identity_rows(
                allowed, 1, seed=host.state.config.seed, namespace="spell-reselection",
                instruction_key=f"{resolving_ref}|{spell.ref}|{index}", seat=actor,
            )
            selected.append({"ref": chosen[0]["object_id"]} if chosen else {"retain": index})
    if all("retain" in row for row in selected):
        return
    prepared = prepare_copy_targets(
        host, actor=actor, schema=schema, modes=spell.modes, source_ref=source_ref,
        original_targets=refs, original_groups=groups, original_snapshots=spell.context["target_snapshots"],
        submitted=selected, acting_source=source,
    )
    host.retarget_stack_item_intent(RetargetStackItemIntent(
        actor=actor, target_stack_ref=spell.ref, targets=prepared.targets, target_groups=prepared.groups,
        target_snapshots=prepared.snapshots, source_stack_ref=resolving_ref,
    ))


def execute_chefs_kiss(host, item: StackItem, raw_effect: Mapping[str, object], *, instruction_pointer: int):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..replacement.immutable import FrozenMap
    from ..semantic_runtime.control_intents import GainSpellControlIntent
    from ..semantic_runtime.intents import CopyStackItemIntent

    if (thaw_value(raw_effect) != effect_spec() or type(raw_effect[MARKER_FIELD]) is not int
            or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or len(item.targets) != 1 or instruction_pointer != 0):
        raise GameRuleError("Malformed random spell copy instruction")
    actor = item.controller
    spell = next((s for s in host.state.stack if s.ref == item.targets[0]), None)
    if actor not in host.active_seats or not eligible_spell(host, spell):
        return None
    host.gain_control_intent(GainSpellControlIntent(
        actor, spell.ref, ResolutionEffectSource(item.ref), item.label,
    ))
    copied_ref = host.copy_stack_item_intent(CopyStackItemIntent(
        actor=actor, controller=actor, target_stack_ref=spell.ref, targets=tuple(spell.targets),
        target_groups=FrozenMap(spell.context.get("target_groups", {})),
        target_snapshots=FrozenMap(spell.context["target_snapshots"]), reason=item.label,
    ))
    _reselect(host, spell, item.ref)
    if copied_ref:
        copied = next(row for row in host.state.stack if row.ref == copied_ref)
        _reselect(host, copied, item.ref)
    return None
