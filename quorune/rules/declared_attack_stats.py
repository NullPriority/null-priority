"""Give a fixed bonus to the original physical attack declaration."""

from collections.abc import Mapping
from types import SimpleNamespace

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import ATTACK_BATCH_CONDITION, QUALIFIED_ATTACK_BATCH_CAPABILITY, QualifiedAttackBatchSpec
from ..continuous_effect_model import ContinuousOperation, Layer
from ..continuous_effect_state import (
    ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
)
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..qualified_attack_model import ATTACK_CHARACTERISTIC_RESULT_CAPABILITY
from ..replacement.immutable import FrozenMap
from ..resolution_characteristic_model import CHARACTERISTIC_OPERATION
from .attack_batches import current_declared_attack_counter_recipients, qualified_attack_incarnations


FIELD = "declared_attack_stats"
TEMPLATE = "declared-attack-members-fixed-stats-v1"
DEPENDENCIES = (
    QUALIFIED_ATTACK_BATCH_CAPABILITY, ATTACK_CHARACTERISTIC_RESULT_CAPABILITY,
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def menace_condition():
    batch = QualifiedAttackBatchSpec(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                                     1, "opponent_or_their_planeswalker")
    return {"field": ATTACK_BATCH_CONDITION, "op": "gte", "value": 1, "attack_batch": batch.to_dict()}


def menace_instruction():
    return {"op": CHARACTERISTIC_OPERATION, FIELD: 2, "minimum": 1, "keyword": "Menace"}


def condition_for(minimum):
    subject = QualifiedAttackBatchSpec(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)), minimum)
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": ATTACK_BATCH_CONDITION, "op": "gte", "value": minimum, "attack_batch": subject.to_dict()},
    ]}


def instruction(minimum, power, toughness):
    return {"op": CHARACTERISTIC_OPERATION, FIELD: 1, "minimum": minimum, "power": power, "toughness": toughness}


def node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or FIELD not in effect:
        return ()
    if effect == menace_instruction() and type(effect[FIELD]) is int and type(effect["minimum"]) is int:
        return DEPENDENCIES
    minimum, power, toughness = (effect.get(field) for field in ("minimum", "power", "toughness"))
    if (type(effect[FIELD]) is not int or any(type(value) is not int for value in (minimum, power, toughness))
            or not 1 <= minimum <= 10 or power < 1 or toughness < 1
            or effect != instruction(minimum, power, toughness)):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if not any(FIELD in effect for effect in program.effects):
        return ()
    required = node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or not {"one_or_more_event_batch", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or FrozenMap(program.event_condition or {}) != FrozenMap(
                menace_condition() if program.effects[0].get(FIELD) == 2 else condition_for(program.effects[0]["minimum"])
            )):
        raise ValueError("Declared attack stats require one original controller's sealed attack group")
    return required


def apply_declared_attack_stats(host, effect, *, actor, reason):
    try:
        source = ResolutionEffectSource.from_effect(effect)
        item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
        program = host.semantics.get(item.semantic_key) if item is not None else None
        raw = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
        if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
                or item.controller != actor or item.context.get("currently_resolving") is not True
                or item.context.get("event") != "creature.attacks" or program is None
                or not host.semantic_program_is_current_trusted(program) or not program_dependencies(program)
                or not node_capabilities((raw,), None) or FrozenMap(raw) != FrozenMap(program.effects[0])):
            raise ValueError("Declared attack stats lost their original resolving declaration")
        context = item.context
        controller = context.get("controller")
        if type(controller) is not str or controller not in host.seats:
            raise ValueError("Declared attack stats lost their original attacking controller")
        grant = raw[FIELD] == 2
        members = qualified_attack_incarnations(
            SimpleNamespace(controller=actor if grant else controller),
            menace_condition() if grant else condition_for(raw["minimum"])["all"][1], context,
        )
        if len(members) < raw["minimum"]:
            raise ValueError("Declared attack stats lost their original qualifying declaration")
        public_by_ref = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield"}
        recipients = current_declared_attack_counter_recipients(members, public_by_ref.get)
        if not recipients:
            return []
        component = ResolutionContinuousComponent(Layer.ABILITY, "6", (
            ContinuousOperation("add_ability", raw["keyword"]),
        )) if grant else ResolutionContinuousComponent(Layer.POWER_TOUGHNESS, "7c", (
            ContinuousOperation("modify_power_toughness", (raw["power"], raw["toughness"])),
        ))
        create_resolution_continuous_effect_components(host, source=source, targets=recipients, components=(component,))
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = [card.ref for card in recipients]
    if grant:
        host._log(actor, "permanent.keyword", "The declared attackers gained menace until end of turn.",
                  {"objects": refs, "reason": reason}, changed_objects=[card.object_id for card in recipients])
        return refs
    host._log(actor, "permanent.stats", "The declared attackers gained power and toughness until end of turn.",
              {"objects": refs, "power": raw["power"], "toughness": raw["toughness"], "reason": reason},
              changed_objects=[card.object_id for card in recipients])
    return refs
