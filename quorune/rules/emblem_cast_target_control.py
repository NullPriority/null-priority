"""Bind a command-zone trigger to the permanent targets of its original cast."""

from __future__ import annotations

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousObjectIdentity
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import immutable_fingerprint
from .spell_cast_events import SpellCastEvent


CAPABILITY = "continuous.control.emblem_cast_permanent_targets"
FIELD = "emblem_cast_target_control_version"
ORIGINAL_TARGETS = "cast_permanent_target_identities"
RECEIVERS = ObjectQuerySpec(zones=("battlefield",))
DURATION = ContinuousEffectDuration.ZONE_OBJECT
DEPENDENCIES = (
    CAPABILITY, "continuous.control.fixed_resolution", "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
)


def emblem_cast_target_control_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": ORIGINAL_TARGETS, "op": "truthy", "value": True},
    ]}


def emblem_cast_target_control_effect():
    return {"op": "gain_control_set", FIELD: 1, "controller": "$controller", "duration": DURATION.value}


def emblem_cast_target_control_dependencies(program):
    from ..emblem_program_model import EMBLEM_CHILD_COVERAGE
    from .effect_shape_walkers import contains_nested_key

    if (not contains_nested_key((program.effects, program.handlers), FIELD)
            and not (program.active_zone == "command" and program.event == "spell.cast"
                     and CAPABILITY in program.capability_dependencies)):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "command")
            or EMBLEM_CHILD_COVERAGE not in program.coverage or program.provenance.get("granted_only") is not True
            or program.target_schema is not None or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None
            or immutable_fingerprint(program.event_condition) != immutable_fingerprint(emblem_cast_target_control_condition())
            or immutable_fingerprint(program.effects) != immutable_fingerprint((emblem_cast_target_control_effect(),))):
        raise ValueError("Emblem control requires its original untargeted cast-trigger instruction")
    return DEPENDENCIES


def capture_emblem_cast_permanent_targets(host, source, context):
    """Use the original slots that still refer to permanents when cast completes."""
    cast = SpellCastEvent.from_context(context)
    if cast.controller != source.controller or not cast.targets:
        return ()
    original = next((item for item in host.state.stack if item.ref == cast.stack_ref), None)
    if (original is None or original.kind != "spell" or original.controller != cast.controller
            or original.card_object_id != cast.object_id or tuple(original.targets) != cast.targets):
        raise ValueError("Emblem control requires the actual original cast and target slots")
    snapshots = original.context.get("target_snapshots", {})
    result = []
    for ref in dict.fromkeys(cast.targets):
        snapshot = snapshots.get(ref)
        if not isinstance(snapshot, Mapping) or not host._target_identity_matches_snapshot(ref, snapshot):
            continue
        card = host.state.cards.get(snapshot.get("object_id"))
        if card is not None and card.zone == "battlefield" and not card.phased_out and card.ref == ref:
            identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
            result.append({"ref": ref, "identity": identity.to_dict()})
    return tuple(result)


def bind_emblem_cast_target_control(state, item, effect):
    if FIELD not in effect:
        return effect
    if (immutable_fingerprint(effect) != immutable_fingerprint(emblem_cast_target_control_effect())
            or item.kind != "triggered_ability" or item.context.get("event") != "spell.cast"
            or item.context.get("source_zone") != "command" or item.targets):
        raise ValueError("Emblem control requires its original cast-trigger occurrence")
    original = item.context.get(ORIGINAL_TARGETS)
    announced = item.context.get("targets")
    if not isinstance(original, (tuple, list)) or not original or not isinstance(announced, (tuple, list)):
        raise ValueError("Emblem control lost its original permanent target identities")
    seen = set()
    surviving = []
    for row in original:
        if (not isinstance(row, Mapping) or set(row) != {"ref", "identity"}
                or type(row["ref"]) is not str or row["ref"] not in announced or row["ref"] in seen):
            raise ValueError("Emblem control needs distinct originally announced permanent targets")
        seen.add(row["ref"])
        identity = ContinuousObjectIdentity.from_dict(row["identity"])
        card = state.cards.get(identity.object_id)
        if (card is not None and card.zone == "battlefield" and not card.phased_out
                and card.ref == row["ref"] and card.logical_object_id == identity.logical_object_id):
            surviving.append(card.ref)
    return {**effect, "target_refs": surviving} if surviving else None


def bound_emblem_cast_target_control_refs(effect, actor):
    expected = {**emblem_cast_target_control_effect(), "controller": actor}
    retained = {key: value for key, value in effect.items() if key != "target_refs"}
    refs = effect.get("target_refs")
    if (immutable_fingerprint(retained) != immutable_fingerprint(expected)
            or not isinstance(refs, (tuple, list)) or not refs
            or any(type(ref) is not str or not ref for ref in refs) or len(set(refs)) != len(refs)):
        raise ValueError("Emblem control lost its exact controller or bound permanent sequence")
    return tuple(refs)
