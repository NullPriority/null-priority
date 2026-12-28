"""Deferred source counters retain their existing primitive capability closure."""
from collections.abc import Mapping

from ..attack_batch_model import QUALIFIED_ATTACK_BATCH_CAPABILITY
from ..errors import GameRuleError
from ..event_counter_reference import EVENT_COUNTER_CONTEXT, EVENT_COUNTER_OBJECT
from ..qualified_attack_model import ATTACK_CHARACTERISTIC_RESULT_CAPABILITY
from ..resolution_characteristic_wire import CHARACTERISTIC_OPERATION
from ..delayed_object_model import DELAYED_OBJECT_CAPABILITY,DELAYED_OBJECT_MECHANIC,validate_delayed_object_instruction


def delayed_counter_node_capabilities(*,effects,target_schema,mechanic_ids):
    if any(MONARCH_ATTACK_FIELD in effect for effect in effects):
        return (monarch_attack_capabilities(effects, target_schema)
                if set(MONARCH_MECHANICS) <= set(mechanic_ids) else ())
    if set(PAIR_MECHANICS) <= set(mechanic_ids):
        return attack_pair_capabilities(effects, target_schema)
    if DELAYED_OBJECT_MECHANIC not in mechanic_ids or target_schema is not None or len(effects)!=1:return ()
    try:effect=validate_delayed_object_instruction(effects[0],compiled=True)
    except (ValueError,TypeError,KeyError):return ()
    if effect['schema_version']!=2:return ()
    from .node_capability_shapes import fixed_counter_placement_node_capabilities
    from .counter_removal_capabilities import fixed_counter_removal_node_capabilities
    primitive={key:effect[key] for key in ('counter','amount','source')}
    primitive.update(op=effect['action'],card=effect['object'])
    resolver=fixed_counter_placement_node_capabilities if effect['action']=='place_counters' else fixed_counter_removal_node_capabilities
    required=resolver(effects=(primitive,),target_schema=None,mechanic_ids=mechanic_ids)
    if not required:return ()
    return tuple(sorted({DELAYED_OBJECT_CAPABILITY,'trigger.placement.apnap',*required}))


PAIR_CAPABILITY = "trigger.attack.exactly_two_first_strike_draw_delayed_combat_counter"
PAIR_TEMPLATE = "declared-pair-strike-draw-combat-counter-v1"
PAIR_MECHANICS = (
    "cr-603-handling-triggered-abilities", "cr-603-7-delayed-triggered-ability",
    "cr-702-7-first-strike", "cr-121-drawing-a-card", "cr-122-counters",
)
PAIR_DEPENDENCIES = (
    PAIR_CAPABILITY, QUALIFIED_ATTACK_BATCH_CAPABILITY, ATTACK_CHARACTERISTIC_RESULT_CAPABILITY,
    "continuous.resolution.fixed_characteristics_until_end_of_turn", "zone.draw.library_to_hand",
    "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "trigger.event.normalized_damage", "counter.producer.fixed_event_object", "counter.producer.fixed_effect",
)
STRIKE_FIELD = "declared_pair_strike"
WATCH_FIELD = "declared_combat_counter"
_LABEL = "Put a +1/+1 counter on the damaging attacker"


def attack_pair_effects():
    return (
        {"op": CHARACTERISTIC_OPERATION, STRIKE_FIELD: 1, "keyword": "First strike"},
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
        {"op": "delayed_trigger", WATCH_FIELD: 1, "counter": "+1/+1", "amount": 1},
    )


def _placement():
    return {"op": "place_counters", "card": EVENT_COUNTER_OBJECT, "source": "$source",
            "counter": "+1/+1", "amount": 1}


def attack_pair_capabilities(effects, target_schema):
    from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities

    if target_schema is not None or len(effects) != 3 or not all(isinstance(e, Mapping) for e in effects):
        return ()
    grant, draw, watch = effects
    if (tuple(dict(e) for e in effects) != attack_pair_effects() or draw["private"] is not True
            or any(type(v) is not int for v in (grant[STRIKE_FIELD], draw["count"], watch[WATCH_FIELD], watch["amount"]))):
        return ()
    required = fixed_counter_placement_node_capabilities(
        effects=(_placement(),), target_schema=None, mechanic_ids=("cr-122-counters", "fixed-entry-event-object-counter"),
    )
    return PAIR_DEPENDENCIES if required and set(required) <= set(PAIR_DEPENDENCIES) else ()


def _current_combat(state):
    history = state.turn_history
    if (state.phase != "combat" or history is None or type(history.turn_sequence) is not int
            or history.turn_sequence != state.turn_sequence or type(history.combat_phase_history_version) is not int
            or history.combat_phase_history_version != 1 or type(history.combat_phases_begun) is not int
            or history.combat_phases_begun < 1):
        raise ValueError("A combat watch requires the current turn and combat ordinal")
    return history.combat_phases_begun


def _resolving_pair(host, effect, actor, index):
    from ..trigger_processing import DelayedTriggerOrigin
    from .attack_batches import resolving_attack_pair

    item, origin = DelayedTriggerOrigin.resolve_parent(host, effect, require_runtime=True)
    raw = {key: value for key, value in effect.items() if key not in {"_runtime_source", "reason"}}
    expected = attack_pair_effects()[index]
    if (origin is None or origin.kind != "ability" or origin.controller != actor or raw != expected
            or any(type(raw[key]) is not type(value) for key, value in expected.items())):
        raise ValueError("The strike grant and combat watch require the original resolving ability")
    return origin, resolving_attack_pair(host, item, actor), _current_combat(host.state)


def apply_declared_strike(host, effect, *, actor, reason):
    from ..continuous_effect_model import ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
    )

    try:
        _, pair, _ = _resolving_pair(host, effect, actor, 0)
        targets = tuple(card for member in pair if (card := host.state.cards.get(member.object_id)) is not None
                        and card.zone == "battlefield" and not card.phased_out and card.ref == member.reference
                        and card.logical_object_id == member.logical_object_id)
        if not targets:
            return []
        component = ResolutionContinuousComponent(Layer.ABILITY, "6", (
            ContinuousOperation("add_ability", "First strike"),
        ))
        create_resolution_continuous_effect_components(
            host, source=ResolutionEffectSource.from_effect(effect), targets=targets, components=(component,),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = [card.ref for card in targets]
    host._log(actor, "permanent.keyword", "The declared attackers gained first strike until end of turn.",
              {"objects": refs, "reason": reason}, changed_objects=[card.object_id for card in targets])
    return refs


def schedule_combat_counters(host, effect, *, actor):
    from ..trigger_processing import schedule_delayed_trigger

    origin, members, combat = _resolving_pair(host, effect, actor, 2)
    refs = []
    for member in members:
        watch = schedule_delayed_trigger(
            host, origin=origin, event_kind="damage.dealt", label=_LABEL, once=False,
            expires_turn_sequence=host.state.turn_sequence, referred_object_ids=(member.object_id,),
            condition={WATCH_FIELD: 1, "combat": True, "combat_ordinal": combat,
                       "source_object_id": member.object_id, "source_logical_object_id": member.logical_object_id,
                       "source": member.reference}, stack_template={"label": _LABEL},
        )
        refs.append(watch.ref)
    return refs


def _valid_incarnation(physical, logical):
    if not all(type(value) is str and value for value in (physical, logical)):
        return False
    prefix, separator, count = logical.rpartition("@")
    return bool(separator and prefix == physical and count.isascii() and count.isdecimal())


def validate_combat_counter_trigger(trigger):
    condition = trigger.condition
    if (not isinstance(condition, Mapping)
            or set(condition) != {WATCH_FIELD, "combat", "combat_ordinal", "source_object_id",
                                  "source_logical_object_id", "source"}
            or type(condition[WATCH_FIELD]) is not int or condition[WATCH_FIELD] != 1
            or type(condition["combat_ordinal"]) is not int or condition["combat_ordinal"] < 1
            or condition["combat"] is not True or trigger.event_kind != "damage.dealt" or trigger.once is not False
            or type(trigger.created_turn_sequence) is not int or trigger.created_turn_sequence < 0
            or type(trigger.expires_turn_sequence) is not int or trigger.expires_turn_sequence != trigger.created_turn_sequence
            or not _valid_incarnation(trigger.source_object_id, trigger.source_logical_object_id)
            or not _valid_incarnation(condition["source_object_id"], condition["source_logical_object_id"])
            or any(type(v) is not str or not v for v in (condition["source"], trigger.controller))
            or trigger.label != _LABEL or trigger.stack_template != {"label": _LABEL}
            or list(trigger.referred_object_ids) != [condition["source_object_id"]]):
        raise ValueError("The combat counter watch lost its dealer, source, duration or result")


def _recipient(condition):
    return {"reference": condition["source"], "logical_object_id": condition["source_logical_object_id"]}


def validate_combat_counter_item(row, item):
    """Check the delayed receipt again even if the combat or source has ended."""
    validate_combat_counter_trigger(row)
    context = item.context
    if (item.targets or context.get(EVENT_COUNTER_CONTEXT) != _recipient(row.condition)
            or context.get("dynamic_effects") != [_placement()]
            or type(context["dynamic_effects"][0]["amount"]) is not int
            or any(type(context.get(k)) is not str or not context[k] for k in ("event_id", "player"))
            or type(context.get("amount")) is not int or context["amount"] <= 0):
        raise ValueError("The combat counter must refer to its original positive player damage")


def collect_combat_counters(host, context, trigger_batch):
    """Consume committed damage, once per dealer and player, never per damage point."""
    from ..trigger_processing import TriggerProcessingOwner

    if (context.get("combat") is not True or context.get("target_kind") != "player"
            or context.get("target") != context.get("player") or context.get("player") not in host.seats
            or type(context.get("amount")) is not int or context["amount"] < 1 or host.state.phase != "combat"
            or not any(row.active and WATCH_FIELD in row.condition for row in host.state.delayed_triggers)):
        return
    owner = TriggerProcessingOwner(host)
    try:
        combat = _current_combat(host.state)
        for row in owner._active_delays():
            condition = row.condition
            if WATCH_FIELD not in condition:
                continue
            validate_combat_counter_trigger(row)
            if (row.created_turn_sequence != host.state.turn_sequence or condition["combat_ordinal"] != combat
                    or any(context.get(k) != condition[k] for k in ("source", "source_object_id", "source_logical_object_id"))):
                continue
            item = owner.materialize_delayed_trigger(row, event_context=context)
            item.context.update({
                EVENT_COUNTER_CONTEXT: _recipient(condition), "dynamic_effects": [_placement()],
                "event_id": context.get("event_id"), "player": context["player"], "amount": context["amount"],
            })
            validate_combat_counter_item(row, item)
            trigger_batch.append(item)
    except (ValueError, KeyError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc


def expire_combat_counters(host):
    """Retire subscriptions only. Already stacked occurrences retain their receipts."""
    from ..trigger_processing import TriggerProcessingOwner

    for row in TriggerProcessingOwner(host)._active_delays():
        if WATCH_FIELD in row.condition:
            row.active = False


MONARCH_ATTACK_CAPABILITY = "trigger.begin_combat.counter_delayed_attack_monarch_double_strike_trample"
MONARCH_ATTACK_TEMPLATE = "combat-target-counter-watch-monarch-attack-v1"
MONARCH_ATTACK_FIELD = "watched_attack_on_monarch"
MONARCH_GRANT_FIELD = "declared_monarch_attack_grant"
MONARCH_LABEL = "The attacking creature gains double strike and trample until end of turn"
MONARCH_MECHANICS = ("cr-603-handling-triggered-abilities", "cr-115-targets", "cr-122-counters",
                     "cr-603-7-delayed-triggered-ability")
MONARCH_DEPENDENCIES = (
    MONARCH_ATTACK_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
    "counter.producer.fixed_event_trigger", "counter.producer.fixed_effect", "target.revalidate_resolution",
    "trigger.event.normalized_public_action", "variant.monarch.designate",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "combat.damage.participation.strike_steps", "combat.damage.assignment.trample",
)


def monarch_attack_target():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}


def monarch_attack_effects():
    return (
        {"op": "place_counters", "counter": "+1/+1", "amount": 1, "card": "$target.0", "source": "$source"},
        {"op": "delayed_trigger", MONARCH_ATTACK_FIELD: 1},
    )


def monarch_attack_capabilities(effects, schema):
    from ..replacement.immutable import FrozenMap
    from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities

    if (not isinstance(schema, Mapping) or type(schema.get("count")) is not int
            or FrozenMap(schema) != FrozenMap(monarch_attack_target()) or len(effects) != 2
            or not all(isinstance(e, Mapping) for e in effects)
            or tuple(map(dict, effects)) != monarch_attack_effects()
            or type(effects[0]["amount"]) is not int or type(effects[1][MONARCH_ATTACK_FIELD]) is not int):
        return ()
    leaf = fixed_counter_placement_node_capabilities(
        effects=effects[:1], target_schema=schema, mechanic_ids=MONARCH_MECHANICS,
    )
    return MONARCH_DEPENDENCIES if leaf and set(leaf) <= set(MONARCH_DEPENDENCIES) else ()


def monarch_attack_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap
    from .condition_schema_common import controller_step_condition
    from .effect_shape_walkers import contains_nested_key

    if not (MONARCH_ATTACK_CAPABILITY in program.capability_dependencies
            or (program.provenance or {}).get("template_id") == MONARCH_ATTACK_TEMPLATE
            or any(contains_nested_key((program.effects, program.handlers), k)
                   for k in (MONARCH_ATTACK_FIELD, MONARCH_GRANT_FIELD))):
        return ()
    required = monarch_attack_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or not isinstance(program.ability_id, str) or not program.ability_id.startswith("trigger:")
            or (program.provenance or {}).get("template_id") != MONARCH_ATTACK_TEMPLATE
            or program.provenance.get("granted_only") or "granted_triggered_ability" in program.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.destination is not None or "one_or_more_event_batch" in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(controller_step_condition("beginning_combat"))
            or program.cost_schema is not None or program.trigger_limit is not None or program.handlers
            or "intervening_condition" in program.coverage):
        raise ValueError("The combat counter must precede one watch on the same mandatory target")
    return required


def schedule_monarch_attack(host, effect, *, actor):
    from ..trigger_processing import DelayedTriggerOrigin, schedule_delayed_trigger

    item, origin = DelayedTriggerOrigin.resolve_parent(host, effect, require_runtime=True)
    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    raw = {k: v for k, v in effect.items() if k not in {"_runtime_source", "reason"}}
    if (origin is None or origin.kind != "ability" or origin.controller != actor
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not (required := monarch_attack_dependencies(program))
            or not set(required) <= set(program.capability_dependencies)
            or item.context.get("targets_revalidated") is not True or len(item.targets) != 1
            or type(raw.get(MONARCH_ATTACK_FIELD)) is not int or raw != monarch_attack_effects()[1]):
        raise GameRuleError("The monarch watch requires its revalidated combat trigger")
    # A replacement can prevent the placement. The second instruction is unconditional.
    ref = host._semantic_value("$target.0", item)
    if ref is None:
        return None
    snapshot = item.context.get("target_snapshots", {}).get(ref)
    if not snapshot or not host._target_identity_matches_snapshot(ref, snapshot):
        raise GameRuleError("The combat watch lost its originally targeted incarnation")
    card = host.state.cards[snapshot["object_id"]]
    return schedule_delayed_trigger(
        host, origin=origin, event_kind="creature.attacks", label=MONARCH_LABEL, once=False,
        expires_turn_sequence=host.state.turn_sequence, referred_object_ids=(card.object_id,),
        condition={MONARCH_ATTACK_FIELD: 1, "object_id": card.object_id,
                   "logical_object_id": card.logical_object_id, "reference": card.ref},
        stack_template={"label": MONARCH_LABEL},
    ).ref


def validate_monarch_attack_watch(row):
    c = row.condition
    if (set(c) != {MONARCH_ATTACK_FIELD, "object_id", "logical_object_id", "reference"}
            or type(c[MONARCH_ATTACK_FIELD]) is not int or c[MONARCH_ATTACK_FIELD] != 1
            or not _valid_incarnation(c["object_id"], c["logical_object_id"])
            or not _valid_incarnation(row.source_object_id, row.source_logical_object_id)
            or any(type(v) is not str or not v for v in (c["reference"], row.controller))
            or row.event_kind != "creature.attacks" or row.once is not False
            or row.stack_template != {"label": MONARCH_LABEL} or row.label != MONARCH_LABEL
            or type(row.created_turn_sequence) is not int or row.created_turn_sequence < 0
            or type(row.expires_turn_sequence) is not int or row.created_turn_sequence != row.expires_turn_sequence
            or list(row.referred_object_ids) != [c["object_id"]]):
        raise ValueError("The monarch attack watch requires one creature incarnation and this turn")


def _attack_grant():
    return {"op": CHARACTERISTIC_OPERATION, MONARCH_GRANT_FIELD: 1}


def validate_monarch_attack_item(row, item):
    validate_monarch_attack_watch(row)
    ctx = item.context
    if (item.targets or ctx.get("dynamic_effects") != [_attack_grant()]
            or type(ctx["dynamic_effects"][0][MONARCH_GRANT_FIELD]) is not int
            or ctx.get("card") != row.condition["reference"]
            or any(type(ctx.get(k)) is not str or not ctx[k] for k in ("event_id", "defender"))
            or ctx["defender"] != ctx.get("declared_monarch")):
        raise ValueError("Delayed grant must match the declared creature and monarch")


def collect_monarch_attacks(host, event, members, monarch, pending):
    from ..trigger_processing import TriggerProcessingOwner
    from .attack_batches import attacks_current_monarch

    if monarch is None or not any(row.active and MONARCH_ATTACK_FIELD in row.condition
                                  for row in host.state.delayed_triggers):
        return
    owner = TriggerProcessingOwner(host)
    declared = {(card.object_id, card.logical_object_id, card.reference)
                for card, recipient in members if attacks_current_monarch(recipient, monarch)}
    for row in owner._active_delays():
        c = row.condition
        if MONARCH_ATTACK_FIELD not in c or row.created_turn_sequence != host.state.turn_sequence:
            continue
        validate_monarch_attack_watch(row)
        if (c["object_id"], c["logical_object_id"], c["reference"]) not in declared:
            continue
        item = owner.materialize_delayed_trigger(row)
        item.context.update(event_id=event.transition_id, card=c["reference"], defender=monarch,
                            declared_monarch=monarch, dynamic_effects=[_attack_grant()])
        validate_monarch_attack_item(row, item)
        pending.append(item)


def apply_monarch_attack_grant(host, effect, *, actor, reason):
    from ..continuous_effect_model import ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent, ResolutionEffectSource, create_resolution_continuous_effect_components,
    )
    from ..trigger_processing import DelayedTriggerOrigin

    item, origin = DelayedTriggerOrigin.resolve_parent(host, effect, require_runtime=True)
    raw = {k: v for k, v in effect.items() if k not in {"reason", "_runtime_source"}}
    if (origin is None or origin.kind != "ability" or origin.controller != actor
            or type(raw.get(MONARCH_GRANT_FIELD)) is not int or raw != _attack_grant()
            or "delayed_trigger_ref" not in item.context):
        raise GameRuleError("The attacking creature needs its delayed declaration receipt")
    row = next(r for r in host.state.delayed_triggers if r.ref == item.context["delayed_trigger_ref"])
    validate_monarch_attack_item(row, item)
    c = row.condition
    card = host.state.cards.get(c["object_id"])
    if (card is None or card.zone != "battlefield" or card.phased_out
            or card.logical_object_id != c["logical_object_id"] or card.ref != c["reference"]):
        return []
    component = ResolutionContinuousComponent(Layer.ABILITY, "6", (
        ContinuousOperation("add_ability", "Double Strike"), ContinuousOperation("add_ability", "Trample"),
    ))
    create_resolution_continuous_effect_components(
        host, source=ResolutionEffectSource.from_effect(effect), targets=(card,), components=(component,),
    )
    host._log(actor, "permanent.keyword", MONARCH_LABEL, {"object": card.ref, "reason": reason},
              changed_objects=[card.object_id])
    return [card.ref]
