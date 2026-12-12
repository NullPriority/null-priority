"""Use the source's own attack and a second legendary creature from its sealed declaration."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import QUALIFIED_ATTACK_BATCH_CAPABILITY
from ..native_rules import native
from ..replacement.immutable import FrozenMap


FIELD = "declared_legendary_coattacker"
EVENT = "creature.attacks"
TEMPLATE = "source-attack-with-legendary-coattacker-draw-v1"
EQUIPPED_FIELD = "declared_equipped_creature_coattacker"
EQUIPPED_TEMPLATE = "equipped-creature-attack-with-coattacker-draw-v1"
EQUIPPED_DEPENDENCIES = (
    QUALIFIED_ATTACK_BATCH_CAPABILITY,
    "attachment.reference.current_or_lki", "trigger.event.normalized_public_action",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.draw.library_to_hand",
)
CAPABILITY = "trigger.event.declared_source_and_legendary_coattacker"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.draw.library_to_hand",
)


def condition():
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": FIELD, "op": "eq", "value": True},
    ]}


def equipped_condition():
    return {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
        {"field": EQUIPPED_FIELD, "op": "eq", "value": True},
    ]}


def effect():
    return {"op": "draw", "player": "$controller", "count": 1, "private": True}


def runtime_dependencies(program):
    if (getattr(program, "provenance", {}).get("template_id") == EQUIPPED_TEMPLATE
            or any(isinstance(row, Mapping) and row.get("field") == EQUIPPED_FIELD
                   for row in (program.event_condition or {}).get("all", ()))):
        if (len(program.effects) != 1 or type(program.effects[0].get("count")) is not int
                or program.effects[0].get("private") is not True or not native.native_closed_turn_result(
                    program, ("trigger:", EVENT, "battlefield"), ((effect(),), None, equipped_condition()),
                    (CURRENT_ABILITY_FRAGMENT_COVERAGE,), EQUIPPED_TEMPLATE,
                )):
            raise ValueError("Equipped creature draw requires the original attachment and coattacker")
        return EQUIPPED_DEPENDENCIES
    if (CAPABILITY not in getattr(program, "capability_dependencies", ())
            and getattr(program, "provenance", {}).get("template_id") != TEMPLATE
            and FrozenMap(program.event_condition or {}) != FrozenMap(condition())):
        return ()
    if (len(program.effects) != 1 or type(program.effects[0].get("count")) is not int
            or program.effects[0].get("private") is not True or not native.native_closed_turn_result(
                program, ("trigger:", EVENT, "battlefield"), ((effect(),), None, condition()),
                (CURRENT_ABILITY_FRAGMENT_COVERAGE,), TEMPLATE,
            )):
        raise ValueError("Legendary coattacker draw requires its original single source attack and exact result")
    return DEPENDENCIES


def holds(source, predicate, context):
    from ..qualified_attack_model import ATTACK_FACT_PREFIX
    from .attack_batches import _sealed_rows

    if FrozenMap(predicate) != FrozenMap(condition()["all"][1]) or predicate.get("value") is not True:
        raise ValueError("Legendary coattacker requires its exact declared condition")
    if context.get("card") != source.ref or context.get("controller") != source.controller:
        return False
    rows = _sealed_rows(context)
    candidates = tuple((row["logical_object_id"], row["controller"],
                        row["characteristics"][ATTACK_FACT_PREFIX + "supertypes"]) for row in rows)
    return native.has_sealed_legendary_coattacker(candidates, source.logical_object_id, source.controller)


def equipped_holds(host, source, predicate, context):
    from .attack_batches import _sealed_rows

    if FrozenMap(predicate) != FrozenMap(equipped_condition()["all"][1]) or predicate.get("value") is not True:
        raise ValueError("Equipped coattacker requires its exact declaration condition")
    attached = host.state.cards.get(source.attached_to or "")
    if attached is None or attached.ref != context.get("card"):
        return False
    rows = _sealed_rows(context)
    candidates = tuple((row["reference"], row["logical_object_id"], row["controller"]) for row in rows)
    return native.native_has_equipped_coattacker(
        candidates, attached.ref, attached.logical_object_id, attached.controller,
    )
