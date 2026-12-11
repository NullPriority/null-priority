"""Use the source's own attack and a second legendary creature from its sealed declaration."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..replacement.immutable import FrozenMap


FIELD = "declared_legendary_coattacker"
EVENT = "creature.attacks"
TEMPLATE = "source-attack-with-legendary-coattacker-draw-v1"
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


def effect():
    return {"op": "draw", "player": "$controller", "count": 1, "private": True}


def runtime_dependencies(program):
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
