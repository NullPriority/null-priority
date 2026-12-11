"""The equipped recipient of one death-triggered subtype-qualified counter placement."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attachment_references import ATTACHMENT_INFORMATION_CAPABILITY, AttachmentReferenceKind, AttachmentReferenceSpec
from ..native_rules import native
from ..replacement.immutable import FrozenMap


BODY = "Put a +1/+1 counter on equipped creature. If equipped creature is a Vampire, put two +1/+1 counters on it instead."
VARIANT = "any_creature_death_equipped_vampire_counter"
TEMPLATE = "creature-death-equipped-vampire-counters-v1"
AMOUNT_KIND = "equipped_death_vampire_counter_amount"
CAPABILITY = "counter.producer.equipped_creature_death_subtype_amount"
DEPENDENCIES = (
    CAPABILITY, ATTACHMENT_INFORMATION_CAPABILITY, "attachment.reference.current_or_lki",
    "counter.producer.fixed_attached_effect", "counter.producer.fixed_effect",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def equipped_death_condition():
    return {"field": "token", "op": "in", "value": [False, True]}


def _attachment():
    return AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature", schema_version=2).to_dict()


def _amount():
    return {"kind": AMOUNT_KIND, "attachment": _attachment()}


def equipped_death_counter_effect():
    return {"op": "place_counters", "card": _attachment(), "counter": "+1/+1", "amount": _amount(), "source": "$source"}


def uses_equipped_death_counter_amount(effect):
    amount = effect.get("amount")
    return isinstance(amount, Mapping) and amount.get("kind") == AMOUNT_KIND


def equipped_death_counter_node_dependencies(effects, target_schema):
    if target_schema is None and len(effects) == 1 and FrozenMap(effects[0]) == FrozenMap(equipped_death_counter_effect()):
        return DEPENDENCIES
    return ()


def equipped_death_counter_program_dependencies(program):
    if not any(uses_equipped_death_counter_amount(effect) for effect in program.effects):
        return ()
    dependencies = equipped_death_counter_node_dependencies(program.effects, program.target_schema)
    if (not dependencies or (program.event, program.active_zone) != ("creature.dies", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(equipped_death_condition())
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Equipped death counters require their actual death occurrence and current source ability")
    return dependencies


def resolve_equipped_death_counter_amount(host, amount, resolve):
    if FrozenMap(amount) != FrozenMap(_amount()):
        raise ValueError("Equipped death counters require their original attached creature and subtype")
    reference = resolve(amount["attachment"])
    if reference is None:
        return 0
    target = host._target_snapshot(reference)
    _, subtypes, _ = host._type_parts(str(target.get("type_line") or ""))
    return native.native_equipped_death_counter_count(list(subtypes))
