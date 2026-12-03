"""Choose one counter amount from the resolved equipped creature's live subtype."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attachment_references import (
    ATTACHMENT_INFORMATION_CAPABILITY, ATTACHMENT_INFORMATION_VERSION, AttachmentReferenceKind,
    AttachmentReferenceSpec, resolve_source_attachment,
)
from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


CAPABILITY = "counter.producer.attached_creature_subtype_amount"
AMOUNT_KIND = "attached_creature_subtype_counter_amount"
EVENT = "creature.dies"
VARIANT = "creature:any:including_source:any_object"
EVENT_CONDITION = FrozenMap({"field": "token", "op": "in", "value": [False, True]})
TEMPLATE = "fixed-creature-death-attached-subtype-counter-v1"
MECHANIC = "equipped-creature-subtype-counter-amount"
ATTACHMENT = AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature", schema_version=2)
DEPENDENCIES = (
    CAPABILITY, "counter.producer.fixed_attached_effect", "counter.producer.fixed_effect",
    ATTACHMENT_INFORMATION_CAPABILITY, "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class AttachedCreatureSubtypeCounterAmount:
    subtype: str

    def __post_init__(self):
        if type(self.subtype) is not str or canonical_creature_subtype(self.subtype) != self.subtype:
            raise ValueError("The counter amount requires a canonical creature subtype")

    def to_dict(self):
        return {"kind": AMOUNT_KIND, "schema_version": 1, "subtype": self.subtype,
                "default_amount": 1, "matching_amount": 2}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {
            "kind", "schema_version", "subtype", "default_amount", "matching_amount",
        } or value["kind"] != AMOUNT_KIND or type(value["schema_version"]) is not int
                or value["schema_version"] != 1 or type(value["default_amount"]) is not int
                or value["default_amount"] != 1 or type(value["matching_amount"]) is not int
                or value["matching_amount"] != 2):
            raise ValueError("The equipped subtype amount requires its exact version-one quantities")
        return cls(value["subtype"])


def attached_creature_subtype_counter_effect(subtype):
    return {"op": "place_counters", "card": ATTACHMENT.to_dict(), "counter": "+1/+1",
            "amount": AttachedCreatureSubtypeCounterAmount(subtype).to_dict(), "source": "$source"}


def uses_attached_creature_subtype_counter(effect):
    amount = effect.get("amount")
    return isinstance(amount, Mapping) and amount.get("kind") == AMOUNT_KIND


def _validate_effect(effect):
    amount = AttachedCreatureSubtypeCounterAmount.from_dict(effect.get("amount"))
    if FrozenMap(effect) != FrozenMap(attached_creature_subtype_counter_effect(amount.subtype)):
        raise ValueError("The equipped subtype amount belongs only to its one original attached counter placement")
    return amount


def attached_creature_counter_effect_dependencies(effects, target_schema, mechanics):
    if target_schema is not None or len(effects) != 1 or MECHANIC not in mechanics:
        return ()
    try:
        _validate_effect(effects[0])
    except (TypeError, ValueError):
        return ()
    return DEPENDENCIES


def attached_creature_counter_runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(uses_attached_creature_subtype_counter(effect) for effect in nested_effects(program.effects))):
        return ()
    dependencies = attached_creature_counter_effect_dependencies(program.effects, program.target_schema, program.coverage)
    if (not dependencies or (program.event, program.active_zone) != (EVENT, "battlefield")
            or not isinstance(program.event_condition, Mapping) or FrozenMap(program.event_condition) != EVENT_CONDITION
            or any(type(flag) is not bool for flag in program.event_condition["value"])
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or program.destination is not None or program.requires_arbiter
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed-counter-event-trigger"} <= set(program.coverage)
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)):
        raise ValueError("The equipped subtype amount requires one ordinary creature death trigger")
    return dependencies


def bind_attached_creature_counter_amount(host, item, effect):
    if not uses_attached_creature_subtype_counter(effect):
        return effect
    amount = _validate_effect(effect)
    program = host.semantics.get(item.semantic_key)
    if (program is None or not attached_creature_counter_runtime_dependencies(program)
            or FrozenMap(program.effects[0]) != FrozenMap(effect)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind != "triggered_ability" or item.context.get("event") != EVENT):
        raise ValueError("The equipped subtype amount lost its original trusted trigger")
    version = item.context.get(ATTACHMENT_INFORMATION_VERSION)
    if type(version) is not int or version != 1:
        raise ValueError("The equipped subtype amount requires versioned attachment information")
    target = resolve_source_attachment(
        host.state.cards, item.context.get("source_attachment_snapshot"), ATTACHMENT,
        source_object_id=item.source_object_id, source_logical_object_id=item.context.get("source_logical_object_id"),
    )
    if target is None:
        return None
    public = host._public_object_query_result(target)
    if ((public.object_id, public.logical_object_id, public.ref)
            != (target.object_id, target.logical_object_id, target.ref)):
        raise ValueError("The equipped subtype amount lost its resolved creature identity")
    if public.zone != "battlefield" or public.phased_out or "creature" not in public.types:
        return None
    selected_amount = 2 if amount.subtype in public.subtypes else 1
    return {**thaw_value(effect), "card": public.ref, "amount": selected_amount}
