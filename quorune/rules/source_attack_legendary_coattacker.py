"""Check a distinct coattacker in the same sealed declaration as the required attacker."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import QUALIFIED_ATTACK_BATCH_CAPABILITY
from ..native_rules import native
from ..replacement.immutable import FrozenMap


FIELD = "declared_legendary_coattacker"
EVENT = "creature.attacks"
TEMPLATE = "source-attack-with-legendary-coattacker-draw-v1"
SOURCE_FIELD = "declared_source_creature_coattacker"
SOURCE_TEMPLATE = "source-attack-with-coattacker-draw-v1"
SOURCE_DEPENDENCIES = (
    QUALIFIED_ATTACK_BATCH_CAPABILITY, "trigger.event.normalized_public_action",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "zone.draw.library_to_hand",
)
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


def condition(field=FIELD):
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": field, "op": "eq", "value": True},
    ]}


def equipped_condition():
    return {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
        {"field": EQUIPPED_FIELD, "op": "eq", "value": True},
    ]}


def effect():
    return {"op": "draw", "player": "$controller", "count": 1, "private": True}


def runtime_dependencies(program):
    for template, field, expected, required in (
        (EQUIPPED_TEMPLATE, EQUIPPED_FIELD, equipped_condition(), EQUIPPED_DEPENDENCIES),
        (SOURCE_TEMPLATE, SOURCE_FIELD, condition(SOURCE_FIELD), SOURCE_DEPENDENCIES),
    ):
        if (getattr(program, "provenance", {}).get("template_id") != template
                and not any(isinstance(row, Mapping) and row.get("field") == field
                            for row in (program.event_condition or {}).get("all", ()))):
            continue
        if (len(program.effects) != 1 or type(program.effects[0].get("count")) is not int
                or program.effects[0].get("private") is not True or not native.native_closed_turn_result(
                    program, ("trigger:", EVENT, "battlefield"), ((effect(),), None, expected),
                    (CURRENT_ABILITY_FRAGMENT_COVERAGE,), template,
                )):
            raise ValueError("Coattacker draw requires its original attacker and exact declaration")
        return required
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
    rows, _groups = _sealed_rows(context)
    candidates = tuple((row["logical_object_id"], row["controller"],
                        row["characteristics"][ATTACK_FACT_PREFIX + "supertypes"]) for row in rows)
    return native.has_sealed_legendary_coattacker(candidates, source.logical_object_id, source.controller)


def declared_holds(host, source, predicate, context):
    from .attack_batches import _sealed_rows

    equipped = predicate.get("field") == EQUIPPED_FIELD
    expected = equipped_condition() if equipped else condition(SOURCE_FIELD)
    if FrozenMap(predicate) != FrozenMap(expected["all"][1]) or predicate.get("value") is not True:
        raise ValueError("Coattacker requires its exact declaration condition")
    attacker = host.state.cards.get(source.attached_to or "") if equipped else source
    if attacker is None or attacker.ref != context.get("card"):
        return False
    rows, _groups = _sealed_rows(context)
    candidates = tuple((row["reference"], row["logical_object_id"], row["controller"]) for row in rows)
    return native.native_has_declared_coattacker(
        candidates, attacker.ref, attacker.logical_object_id, attacker.controller,
    )
