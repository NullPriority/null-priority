from __future__ import annotations

from collections.abc import Mapping

from ..manifest import (
    MANIFEST_AURA_VERSION, MANIFEST_AURA_RESULT, MANIFEST_AURA_CAPABILITY, is_manifest_aura,
    MANIFEST_ATTACHMENT_CAPABILITY, MANIFEST_ATTACHMENT_RESULT, MANIFEST_ATTACHMENT_VERSION,
    MANIFEST_CAPABILITY, MANIFEST_COUNTERS_CAPABILITY, MANIFEST_COUNTERS_FIELD, MANIFEST_COUNTERS_OPERATION,
    MANIFEST_DREAD_CAPABILITY, MANIFEST_HAND_CAPABILITY, MANIFEST_TOP_TWO_CAPABILITY, is_manifested,
)
from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..shared_type_doors import DOOR_UNLOCKED_EVENT


SHUFFLED_PILE = "shuffled_exile_pile"
PILE_CAPABILITY = "combat.damage.player_exile_shuffle_manifest_pile"
PILE_REQUIREMENTS = (
    PILE_CAPABILITY, MANIFEST_CAPABILITY, "trigger.event.normalized_damage",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def shuffled_pile_effect(actor="$controller"):
    return {"op": "manifest_card", "mode": SHUFFLED_PILE, "player": actor}


DEATH_COUNT = "death_counter_count"
DEATH_MANIFEST_REQUIREMENTS = (
    MANIFEST_CAPABILITY, "quantity_expression.public_counter_total", "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def death_manifest_effect():
    return {"op": "manifest_card", "player": "$controller", "mode": DEATH_COUNT, "count": "$context.death_counter_total"}


def death_manifest_context(source, program, event, occurrence):
    from ..counter_snapshot import permanent_counter_total

    if not program.effects or program.effects[0].get("mode") != DEATH_COUNT:
        return {}
    if (event != "creature.dies" or occurrence.get("card") != source.ref
            or occurrence.get("from") != "battlefield" or occurrence.get("to") != "graveyard"
            or occurrence.get("card_object_identity") != source.logical_object_id):
        raise ValueError("Manifest count requires the source's original battlefield departure")
    return {"death_counter_total": permanent_counter_total(source.counters)}


def validate_manifest_instruction(effect, actor, *, resolved=False):
    if effect.get("mode") == SHUFFLED_PILE:
        if effect != shuffled_pile_effect(actor):
            raise ValueError("Shuffled manifest accepts no chosen members or order")
        return False
    if MANIFEST_AURA_VERSION in effect:
        if (type(effect[MANIFEST_AURA_VERSION]) is not int or effect != {
                "op": "manifest_card", "player": actor, "mode": "top", MANIFEST_AURA_VERSION: 1}):
            raise ValueError("Manifest Aura requires one top card and the original enchantment")
        return True
    if effect.get("mode") == DEATH_COUNT:
        count = effect.get("count")
        if (effect != {**death_manifest_effect(), "player": actor, "count": count}
                or (resolved and (type(count) is not int or count < 0))
                or (not resolved and count != "$context.death_counter_total")):
            raise ValueError("Death manifest requires the source's original counter total")
        return False
    fields = {"op", "player", "mode"}
    attaches = MANIFEST_ATTACHMENT_VERSION in effect
    counters = MANIFEST_COUNTERS_FIELD in effect
    if attaches:
        fields.add(MANIFEST_ATTACHMENT_VERSION)
    if counters:
        fields.add(MANIFEST_COUNTERS_FIELD)
    if (set(effect) != fields or effect.get("op") != "manifest_card"
            or effect.get("player") != actor or type(effect.get("mode")) is not str
            or effect["mode"] not in {"top", "top_two", "dread", "hand"}):
        raise ValueError("Manifest needs one current controller and represented mode")
    if attaches and (effect["mode"] != "dread" or type(effect[MANIFEST_ATTACHMENT_VERSION]) is not int
                     or effect[MANIFEST_ATTACHMENT_VERSION] != 1):
        raise ValueError("Manifest attachment requires one versioned Dread result")
    if counters:
        spec = effect[MANIFEST_COUNTERS_FIELD]
        if (attaches or effect["mode"] in {"top_two", "hand"} or not isinstance(spec, Mapping)
                or set(spec) != {"schema_version", "count"} or type(spec["schema_version"]) is not int
                or spec["schema_version"] != 1):
            raise ValueError("Manifest counters require one versioned creature result")
        count = spec["count"]
        if not resolved and isinstance(count, Mapping) and effect["mode"] == "top":
            if CastXAmountSpec.from_dict(count).coefficient != 1:
                raise ValueError("Manifest counters use the announced X")
        elif type(count) is not int or (count < 0 if resolved else count not in {1, 2, 3}):
            raise ValueError("Manifest counter count is malformed")
    return attaches


def manifest_result_payload_dependencies(effect):
    if effect.get("mode") == SHUFFLED_PILE:
        validate_manifest_instruction(effect, "$controller")
        return PILE_REQUIREMENTS
    if MANIFEST_AURA_RESULT in effect:
        raise ValueError("Manifest Aura binding requires a committed entry")
    if MANIFEST_AURA_VERSION in effect:
        return _manifest_effect_capabilities(effect)
    if effect.get("op") == "manifest_card" and effect.get("mode") == DEATH_COUNT:
        validate_manifest_instruction(effect, "$controller")
        return DEATH_MANIFEST_REQUIREMENTS
    if MANIFEST_ATTACHMENT_RESULT in effect or effect.get("op") == MANIFEST_COUNTERS_OPERATION:
        raise ValueError("Manifest follow-ups require a committed choice")
    if (MANIFEST_ATTACHMENT_VERSION in effect or MANIFEST_COUNTERS_FIELD in effect
            or (effect.get("op") == "manifest_card" and effect.get("mode") in {"top_two", "hand"})):
        return _manifest_effect_capabilities(effect)
    return ()


def validate_manifest_result_envelope(program):
    from .effect_shape_walkers import nested_effects

    if any(effect.get("mode") == SHUFFLED_PILE for effect in nested_effects((*program.effects, *program.handlers))):
        from ..replacement.immutable import FrozenMap
        from .die_roll_token_count import SOURCE_COMBAT_PLAYER_CONDITION

        if ((program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
                or program.target_schema is not None or program.cost_schema is not None
                or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_PLAYER_CONDITION
                or program.handlers or program.trigger_limit is not None
                or tuple(program.effects) != (shuffled_pile_effect(),)):
            raise ValueError("Shuffled manifest requires one combat-damage-to-player trigger")
    if any(effect.get("mode") == DEATH_COUNT for effect in nested_effects((*program.effects, *program.handlers))):
        if ((program.event, program.active_zone) != ("creature.dies.self", "battlefield")
                or program.target_schema is not None or program.cost_schema is not None or program.event_condition
                or program.handlers or program.trigger_limit is not None or tuple(program.effects) != (death_manifest_effect(),)):
            raise ValueError("Death manifest requires one unqualified self-death trigger")
    hand = tuple(effect for effect in nested_effects((*program.effects, *program.handlers))
                 if effect.get("op") == "manifest_card" and effect.get("mode") == "hand")
    if hand:
        if (program.event != "activate" or tuple(program.effects) != hand
                or len(program.handlers) != 1
                or program.handlers[0].get("handler_id") != "activation.catalog.pinned.v1"
                or program.event_condition is not None
                or not hand_manifest_activation_capabilities(
                    effects=hand, target_schema=program.target_schema,
                    active_zone=program.active_zone, cost_schema=program.cost_schema,
                )):
            raise ValueError("Manifest from hand requires the original untargeted tap activation")

    def contains(value, field):
        if isinstance(value, Mapping):
            return field in value or any(contains(child, field) for child in value.values())
        return isinstance(value, (tuple, list)) and any(contains(child, field) for child in value)

    if contains((program.effects, program.handlers), MANIFEST_AURA_VERSION) and (
        program.event != "permanent.enter.self" or program.active_zone != "battlefield"
        or program.target_schema is not None or program.event_condition or len(program.effects) != 1
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or MANIFEST_AURA_VERSION not in program.effects[0]
        or not validate_manifest_instruction(program.effects[0], "$controller")
    ):
        raise ValueError("Manifest Aura requires a single self-entry trigger")
    if contains(program.effects, MANIFEST_ATTACHMENT_VERSION) and (
        program.event != "permanent.enter.self" or program.active_zone != "battlefield"
        or program.target_schema is not None or program.event_condition or len(program.effects) != 1
        or not validate_manifest_instruction(program.effects[0], "$controller")
    ):
        raise ValueError("Manifest attachment requires one original self-entry trigger")
    if contains(program.effects, MANIFEST_COUNTERS_FIELD):
        effects = program.effects
        if (len(effects) != 1 or MANIFEST_COUNTERS_FIELD not in effects[0] or program.target_schema is not None):
            raise ValueError("Manifest counters require one complete untargeted instruction")
        effect, = effects
        validate_manifest_instruction(effect, "$controller")
        if (program.event, program.active_zone) == ("resolve", "stack") and not program.event_condition:
            return
        if ((program.event, program.active_zone) != (DOOR_UNLOCKED_EVENT, "battlefield") or effect["mode"] != "dread"):
            raise ValueError("Manifest counters require a spell or an unlocked Room door")


def manifested_attachment_is_current(cards, effect):
    aura = MANIFEST_AURA_RESULT in effect
    key = MANIFEST_AURA_RESULT if aura else MANIFEST_ATTACHMENT_RESULT
    binding = effect[key]
    if (set(effect) != {"op", "attachment_kind", "source", "target", key}
            or effect.get("op") != "attach" or effect.get("attachment_kind") != ("aura" if aura else "equipment")
            or not isinstance(binding, dict) or set(binding) != {"source", "target"}):
        raise ValueError("Manifest attachment requires both exact object incarnations")
    for role in ("source", "target"):
        identity, object_id = binding[role], effect[role]
        if (type(identity) is not str or type(object_id) is not str or not object_id
                or identity.rpartition("@")[0] != object_id or not identity.rpartition("@")[2].isdecimal()):
            raise ValueError("Manifest attachment incarnation is malformed")
    source, target = cards.get(effect["source"]), cards.get(effect["target"])
    return (source is not None and target is not None and source.zone == "battlefield"
            and (not aura or is_manifest_aura(source))
            and not source.phased_out and not target.phased_out and is_manifested(target)
            and source.logical_object_id == binding["source"] and target.logical_object_id == binding["target"])


def _manifest_effect_capabilities(effect):
    attaches = validate_manifest_instruction(effect, "$controller")
    if effect["mode"] == SHUFFLED_PILE:
        return PILE_REQUIREMENTS
    deps = {MANIFEST_CAPABILITY}
    if attaches:
        deps.add(MANIFEST_AURA_CAPABILITY if MANIFEST_AURA_VERSION in effect else MANIFEST_ATTACHMENT_CAPABILITY)
    if effect["mode"] == "dread":
        deps.add(MANIFEST_DREAD_CAPABILITY)
    if effect["mode"] == "top_two":
        deps.add(MANIFEST_TOP_TWO_CAPABILITY)
    if effect["mode"] == "hand":
        deps.add(MANIFEST_HAND_CAPABILITY)
    if MANIFEST_COUNTERS_FIELD in effect:
        deps.add(MANIFEST_COUNTERS_CAPABILITY)
        if isinstance(effect[MANIFEST_COUNTERS_FIELD]["count"], Mapping):
            deps.add(DECLARED_AMOUNT_CAPABILITY)
    return tuple(sorted(deps))


def hand_manifest_activation_capabilities(*, effects, target_schema, active_zone, cost_schema):
    if (active_zone != "battlefield" or target_schema is not None or len(effects) != 1
            or not isinstance(cost_schema, Mapping) or cost_schema.get("text") != "{T}"
            or cost_schema.get("tap_source") is not True):
        return ()
    effect, = effects
    if effect.get("mode") != "hand":
        return ()
    try:
        return _manifest_effect_capabilities(effect)
    except (TypeError, ValueError):
        return ()


def manifest_node_capabilities(*, effects, target_schema, mechanics):
    if target_schema is not None or not effects or 'manifest' not in mechanics:
        return ()
    try:
        deps = {cap for effect in effects for cap in _manifest_effect_capabilities(effect)}
    except (TypeError, ValueError, KeyError):
        return ()
    if len(effects) != 1 and deps & {PILE_CAPABILITY, MANIFEST_ATTACHMENT_CAPABILITY, MANIFEST_COUNTERS_CAPABILITY, MANIFEST_TOP_TWO_CAPABILITY,
                                     MANIFEST_HAND_CAPABILITY, MANIFEST_AURA_CAPABILITY}:
        return ()
    if 'cr-603-handling-triggered-abilities' in mechanics:
        deps.add('trigger.placement.apnap')
    if 'trigger-event-normalized-zone-change' in mechanics:
        deps.add('trigger.event.normalized_zone_change')
    return tuple(sorted(deps))
