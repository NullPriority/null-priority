"""Dependent copies of triggered abilities caused by attacking or entering."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_conditions import RESOLUTION_CONDITION_OPERATION
from ..trigger_batches import SECONDARY_TRIGGER_CONTEXT
from .effect_shape_walkers import nested_effects
from .nonmana_activation_copy_model import ActivationCopySource, TRIGGER_COPY_SOURCE_VERSION


ENTRY_EVENT = "permanent.enter.opponent_creature_triggered"
ENTRY_TEMPLATE = "opposing-entrant-own-trigger-copy-v1"
ENTRY_CAPABILITY = "trigger.copy.opponent_entering_creature_etb"
ENTRY_DEPENDENCIES = (
    ENTRY_CAPABILITY, "effect.choice.optional_fixed", "stack.copy.fixed_qualified_target",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)
_ENTRY_EVENTS = frozenset({"permanent.enter", "creature.enter", "artifact.enter", "enchantment.enter", "land.enter"})
EVENT = "ability.triggered.by_declared_attack"
TEMPLATE = "declared-attacking-creature-ability-quest-copy-v1"
CAPABILITY = "stack.copy.declared_attack_trigger"
COPY_CONTEXT = "declared_attack_copy_source"
QUEST_CONTEXT = "declared_attack_copy_quest_observation"
RESULT_FIELD = "declared_attack_quest_copy"
DEPENDENCIES = (
    CAPABILITY, "counter.producer.fixed_effect", "counter.placement.quantity_replacement",
    "effect.choice.optional_fixed", "resolution.effect.public_condition", "stack.copy.fixed_qualified_target",
    "trigger.effect.fixed_event", "trigger.event.normalized_public_action", "trigger.placement.apnap",
)


def entry_condition():
    return {"field": "player", "op": "ne", "value": "$source.controller"}


def entry_copy_effect():
    return {"op": "copy_stack_item", "stack": "$context.stack", "copy_source": "$context." + COPY_CONTEXT}


def entry_effects():
    return ({"op": "offer_optional_effect", "player": "$controller", "effects": [entry_copy_effect()]},)


def uses_entry_copy(effect):
    return (isinstance(effect, Mapping) and effect.get("copy_source") == "$context." + COPY_CONTEXT
            and dict(effect) == entry_copy_effect())


def condition():
    return {"field": "player", "op": "eq", "value": "$source.controller"}


def effects():
    return (
        {"op": "place_counters", "card": "$source.zone_object", "counter": "quest",
         "amount": 1, "source": "$source"},
        {"op": RESOLUTION_CONDITION_OPERATION, "player": "$controller",
         RESULT_FIELD: {"schema_version": 1, "counter": "quest", "minimum": 4}},
    )


def uses_quest_copy(effect):
    return isinstance(effect, Mapping) and RESULT_FIELD in effect


def program_dependencies(program):
    entry = program.event == ENTRY_EVENT or ENTRY_CAPABILITY in getattr(program, "capability_dependencies", ())
    if not entry and program.event != EVENT:
        for effect in nested_effects((program.effects, program.handlers)):
            if uses_entry_copy(effect):
                entry = True
                break
            if uses_quest_copy(effect):
                break
        else:
            return ()
    if entry:
        if ((program.event, program.active_zone) != (ENTRY_EVENT, "battlefield")
                or program.target_schema is not None or program.cost_schema is not None
                or program.handlers or program.trigger_limit is not None
                or FrozenMap(program.event_condition or {}) != FrozenMap(entry_condition())
                or thaw_value(program.effects) != thaw_value(entry_effects())):
            raise ValueError("Entry copying requires the opposing entrant's own occurrence and optional copy")
        return ENTRY_DEPENDENCIES
    expected = effects()
    if ((program.event, program.active_zone) != (EVENT, "battlefield") or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or thaw_value(program.effects) != thaw_value(expected)
            or type(program.effects[0]["amount"]) is not int
            or type(program.effects[1][RESULT_FIELD]["schema_version"]) is not int
            or type(program.effects[1][RESULT_FIELD]["minimum"]) is not int):
        raise ValueError("Attack-trigger copying requires the complete staged occurrence and quest result")
    return DEPENDENCIES


def _counter_snapshot_matches(card, observation):
    return (card is not None and card.zone == "battlefield" and card.ref == observation["reference"]
            and card.logical_object_id == observation["logical_object_id"])


def quest_observation(context):
    observation = context.get(QUEST_CONTEXT)
    if (not isinstance(observation, Mapping)
            or set(observation) != {"reference", "logical_object_id", "counter", "departure_count"}
            or observation["counter"] != "quest"
            or any(type(observation[key]) is not str or not observation[key]
                   for key in ("reference", "logical_object_id"))
            or observation["departure_count"] is not None and (
                type(observation["departure_count"]) is not int or observation["departure_count"] < 0)):
        raise ValueError("Attack-trigger copying requires the original quest counter subject")
    return observation, observation


def initial_counter_observation(source, current):
    observation = {"reference": source.ref, "logical_object_id": source.logical_object_id,
                   "counter": "quest", "departure_count": None}
    if not _counter_snapshot_matches(current, observation):
        observation["departure_count"] = source.counters.get("quest", 0)
    return {QUEST_CONTEXT: observation, "source_logical_object_id": source.logical_object_id}


def _builtin_attack_transition_id(item):
    from ..attack_counter_triggers import ATTACK_COUNTER_TRIGGER_SEMANTIC_KEY
    from ..attack_transition_resolution import ATTACK_KEYWORD_TRIGGER_SEMANTIC_KEY
    from ..mentor import MENTOR_TRIGGER_SEMANTIC_KEY

    contexts = {
        ATTACK_COUNTER_TRIGGER_SEMANTIC_KEY: "attack_counter_trigger",
        ATTACK_KEYWORD_TRIGGER_SEMANTIC_KEY: "attack_keyword_trigger",
        MENTOR_TRIGGER_SEMANTIC_KEY: "mentor_trigger",
    }
    context_field = contexts.get(item.semantic_key)
    if context_field is None or item.context.get("event") != "combat.attack_transition":
        return None
    occurrence = item.context.get(context_field)
    return occurrence.get("transition_id") if isinstance(occurrence, Mapping) else None


def _caused_by_own_attack(host, item, event, attackers):
    if item.kind != "triggered_ability" or item.source_object_id not in attackers:
        return False
    card = host.state.cards[item.source_object_id]
    if item.controller != card.controller or item.controller != event.active_player:
        return False
    if _builtin_attack_transition_id(item) == event.transition_id:
        return True
    program = host.semantics.get(item.semantic_key)
    context = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or context.get("event_id") != event.transition_id):
        return False

    from .attack_declaration_mana import EVENT as PLAYER_ATTACK_EVENT

    if (program.event, context.get("event")) == (PLAYER_ATTACK_EVENT, PLAYER_ATTACK_EVENT):
        declaration = context.get("attack_transition")
        return isinstance(declaration, Mapping) and FrozenMap(declaration) == FrozenMap(event.to_dict())
    return context.get("event") == "creature.attacks" and context.get("card") == card.ref


def _append_observer(host, event, item, items, sources, *, player):
    from .nonmana_activation_copy import capture_activation_copy_source

    capture = capture_activation_copy_source(host, item, schema_version=TRIGGER_COPY_SOURCE_VERSION)
    start = len(items)
    host._dispatch_semantic_event(event, {
        "event_id": item.stack_id, "player": player, "stack": item.ref,
        COPY_CONTEXT: capture.to_dict(), SECONDARY_TRIGGER_CONTEXT: True,
    }, sources=sources, trigger_batch=items)
    for observer in items[start:]:
        observer.label = f"{observer.label} — {item.label} ({item.ref})"


def append_attack_trigger_observers(host, event, items, sources):
    from .event_subscriptions import event_has_capability_subscriber

    if not event_has_capability_subscriber(host, EVENT, CAPABILITY):
        return
    attackers = frozenset(assignment.attacker_object_id for assignment in event.assignments)
    for item in tuple(items):
        if _caused_by_own_attack(host, item, event, attackers):
            _append_observer(host, EVENT, item, items, sources, player=item.controller)


def builtin_entry_source_identity(item):
    """Evoke's built-in sacrifice carries the normalized entry in event_context."""
    context = item.context
    if (item.semantic_key != "builtin:sacrifice-source" or context.get("evoke") is not True
            or context.get("event") != "permanent.enter" or item.kind != "triggered_ability"):
        return None
    entry = context.get("event_context")
    identity = context.get("source_logical_object_id")
    if (not isinstance(entry, Mapping) or type(identity) is not str
            or type(item.source_object_id) is not str or not item.source_object_id
            or entry.get("card_object_identity") != identity or entry.get("controller") != item.controller
            or not identity.startswith(item.source_object_id + "@")
            or not identity.removeprefix(item.source_object_id + "@").isdigit()
            or not entry.get("card") or "creature" not in (entry.get("types") or ())
            or entry.get("to") != "battlefield" or "copied_from_stack" in context):
        return None
    return identity


def builtin_trigger_source_identity(item):
    """The capture boundary admits only independently recognized built-in triggers."""
    if item.context.get("event") == "permanent.enter":
        return builtin_entry_source_identity(item)
    return _builtin_attack_transition_id(item)


# Retain the capture owner's import. Combat itself still checks only the attack transition.
builtin_attack_source_identity = builtin_trigger_source_identity


def _entry_facts(item):
    if builtin_entry_source_identity(item) is not None:
        return item.context["event_context"]
    return item.context


def _trusted_entry_trigger(host, item):
    from .event_subscriptions import FixedEventSubscriptionSet

    if builtin_entry_source_identity(item) is not None:
        return True
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        return False
    subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
    events = (program.event,) if subscriptions is None else (row.event for row in subscriptions.subscriptions)
    return any(event.removesuffix(".self") == item.context.get("event") for event in events)


def append_entry_trigger_observers(host, event, context, items, sources):
    """Observe primary occurrences only, using the post-entry characteristics (CR 603.6a)."""
    if event not in _ENTRY_EVENTS or "creature" not in (context.get("types") or ()):
        return
    from .event_subscriptions import event_has_capability_subscriber
    from ..team import TeamLedger

    if not event_has_capability_subscriber(host, ENTRY_EVENT, ENTRY_CAPABILITY):
        return
    controller = context.get("controller")
    entrant = next((card for card in sources if card.ref == context.get("card")), None)
    if (entrant is None or entrant.zone != "battlefield" or entrant.controller != controller
            or entrant.logical_object_id != context.get("card_object_identity")):
        return
    teams = TeamLedger.read(host.state)
    opponents = tuple(card for card in sources if card.zone == "battlefield"
                      and teams.are_opponents(card.controller, controller))
    if not opponents:
        return
    for item in tuple(items):
        entry = _entry_facts(item)
        if (item.kind != "triggered_ability" or item.source_object_id != entrant.object_id
                or item.context.get("event") != event or entry.get("card") != entrant.ref
                or entry.get("card_object_identity") != entrant.logical_object_id
                or item.context.get(SECONDARY_TRIGGER_CONTEXT) or "copied_from_stack" in item.context):
            continue
        if _trusted_entry_trigger(host, item):
            _append_observer(host, ENTRY_EVENT, item, items, opponents, player=controller)


def resolved_entry_copy(host, item, raw_effect):
    """Read the finished announcement or its pinned departure, never the pre-target snapshot."""
    from .event_spell_copy import resolve_event_spell_copy_source
    from ..selection.copy_targets import validate_entry_copy_announcement

    context = item.context
    original = ActivationCopySource.from_dict(context.get(COPY_CONTEXT))
    cause = original.item()
    entry = _entry_facts(cause)
    identity = entry.get("card_object_identity")
    if (FrozenMap(raw_effect) != FrozenMap(entry_effects()[0]) or item.kind != "triggered_ability"
            or context.get("event") != ENTRY_EVENT or context.get(SECONDARY_TRIGGER_CONTEXT) is not True
            or original.schema_version != TRIGGER_COPY_SOURCE_VERSION
            or cause.stack_id != context.get("event_id") or cause.ref != context.get("stack")
            or cause.context.get("event") not in _ENTRY_EVENTS
            or type(identity) is not str or not identity.startswith(cause.source_object_id + "@")
            or not identity.removeprefix(cause.source_object_id + "@").isdigit()
            or entry.get("controller") != context.get("player") or not entry.get("card")
            or entry.get("to") != "battlefield" or "creature" not in (entry.get("types") or ())
            or "copied_from_stack" in cause.context or cause.context.get(SECONDARY_TRIGGER_CONTEXT)
            or not _trusted_entry_trigger(host, cause)):
        raise ValueError("Entry copying lost its causing occurrence")
    if not original.departed and not any(row.ref == cause.ref for row in host.state.stack):
        # A mandatory target could not be announced, so the original never finished placement.
        if cause.context.get("trigger_target_selection_pending"):
            return None
        raise ValueError("The entry trigger has no current or last-known announcement")
    source = resolve_event_spell_copy_source(host, {"stack": cause.ref, "copy_source": original.to_dict()})
    announced = source.item()
    if (announced.source_object_id != cause.source_object_id or announced.semantic_key != cause.semantic_key
            or announced.context.get("event") != cause.context.get("event")
            or _entry_facts(announced).get("card_object_identity") != identity):
        raise ValueError("The entry trigger announcement changed identity")
    validate_entry_copy_announcement(host, announced, thaw_value(source.target_schema))
    return {"op": "offer_optional_effect", "player": item.controller, "effects": [
        {"op": "copy_stack_item", "stack": cause.ref, "copy_source": source.to_dict()},
    ]}


def resolved_quest_copy(host, instruction, item):
    expected = effects()[1]
    if FrozenMap(instruction) != FrozenMap(expected):
        raise ValueError("Attack-trigger copying requires its exact quest instruction")
    context = item.context
    original = ActivationCopySource.from_dict(context.get(COPY_CONTEXT))
    observed, _ = quest_observation(context)
    if (original.schema_version != TRIGGER_COPY_SOURCE_VERSION or context.get("event") != EVENT
            or context.get(SECONDARY_TRIGGER_CONTEXT) is not True or original.logical_object_id != context.get("event_id")
            or original.item().ref != context.get("stack") or item.kind != "triggered_ability"):
        raise ValueError("Attack-trigger copying lost its causing occurrence")
    source = host.state.cards.get(item.source_object_id)
    count = source.counters.get("quest", 0) if _counter_snapshot_matches(source, observed) else observed["departure_count"]
    if type(count) is not int or count < 0:
        raise ValueError("Attack-trigger copying has no valid current or last-known quest count")
    original_available = original.departed or any(
        row.ref == original.item().ref for row in host.state.stack
    )
    return {**expected, "player": item.controller, "quest_count": count,
            COPY_CONTEXT: original.to_dict() if count >= 4 and original_available else None}


def quest_copy_results(effect, *, actor, stack_controller):
    expected = {**effects()[1], "player": actor}
    if (actor != stack_controller or set(effect) != {*expected, "quest_count", COPY_CONTEXT}
            or FrozenMap({key: effect[key] for key in expected}) != FrozenMap(expected)
            or type(effect["quest_count"]) is not int or effect["quest_count"] < 0):
        raise ValueError("Attack-trigger quest result lost its original controller or count")
    if effect[COPY_CONTEXT] is None:
        return ()
    source = ActivationCopySource.from_dict(effect[COPY_CONTEXT])
    if effect["quest_count"] < 4 or source.schema_version != TRIGGER_COPY_SOURCE_VERSION:
        raise ValueError("Attack-trigger copying requires four actual quest counters and one cause")
    return (FrozenMap({"op": "offer_optional_effect", "player": actor, "effects": [
        {"op": "copy_stack_item", "stack": source.item().ref, "copy_source": source.to_dict()},
    ]}),)
