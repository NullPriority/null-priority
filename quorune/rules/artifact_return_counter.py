"""Resolve one optional return using battlefield characteristics before the zone change."""

from ..errors import GameRuleError
from .committed_quantity_followups import CommittedQuantityFollowup, fixed_quantity_effect
from .entry_return_capability_shapes import (
    ARTIFACT_RETURN_CAPABILITY, ARTIFACT_RETURN_VERSION_FIELD, checked_entry_return_runtime_dependencies,
)
from .entry_type_return import battlefield_permanent_types


def _resolving_return(host, effect, actor):
    from ..stack_resolution import live_resolution_item

    if (set(effect) != {"op", "card", ARTIFACT_RETURN_VERSION_FIELD, "stack_ref", "_replacement_selections"}
            or effect["op"] != "bounce" or type(effect[ARTIFACT_RETURN_VERSION_FIELD]) is not int
            or effect[ARTIFACT_RETURN_VERSION_FIELD] != 1 or type(effect["stack_ref"]) is not str
            or not effect["stack_ref"] or not isinstance(effect["_replacement_selections"], (list, tuple))):
        raise GameRuleError("Invalid artifact return commitment")
    item = live_resolution_item(host, effect["stack_ref"])
    program = host.semantics.get(item.semantic_key)
    try:
        required = checked_entry_return_runtime_dependencies(program) if program is not None else ()
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError("Invalid artifact return program") from exc
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or actor != item.controller or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or ARTIFACT_RETURN_CAPABILITY not in required
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("Artifact return requires its own trusted resolving trigger")
    return item


def commit_artifact_return(host, effect, *, actor, reason):
    from ..return_to_hand import return_permanent_to_owner_hand
    from ..selection.target_query import target_identity_matches_snapshot

    item = _resolving_return(host, effect, actor)
    ref = effect["card"]
    selections = effect["_replacement_selections"]
    if ref is None and not item.targets and not selections:
        return CommittedQuantityFollowup(())
    if (type(ref) is not str or not ref or tuple(item.targets) != (ref,)
            or item.context.get("targets_revalidated") is not True):
        raise GameRuleError("Artifact return requires one revalidated announced target")
    snapshot = item.context.get("target_snapshots", {}).get(ref, {})
    if (type(snapshot.get("zone_change_counter")) is not int
            or not target_identity_matches_snapshot(host, ref, snapshot)):
        raise GameRuleError("Artifact return lost its original announced object")
    target = host._resolve_object(actor, ref, zones={"battlefield"})
    types = battlefield_permanent_types(host, target)
    if (target.phased_out or target.controller != actor or not {"artifact", "creature"}.intersection(types)
            or target.logical_object_id == item.context.get("source_logical_object_id")):
        raise GameRuleError("Artifact return requires another controlled artifact or creature")
    # Replacement suspensions propagate before any rider is produced. CR 608.2h uses
    # the old battlefield type even when a commander moves to the command zone.
    result = return_permanent_to_owner_hand(
        host, ref, actor=actor, reason=reason, replacement_selections=selections,
    )
    if result.object_id != snapshot["object_id"]:
        raise GameRuleError("The committed return does not match its announcement")
    if "artifact" not in types:
        return CommittedQuantityFollowup(())
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != item.context.get("source_logical_object_id")):
        return CommittedQuantityFollowup(())
    return CommittedQuantityFollowup((fixed_quantity_effect({
        "op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
        "amount": 1, "source": "$source",
    }),))
