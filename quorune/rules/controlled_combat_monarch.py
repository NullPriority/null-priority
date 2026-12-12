"""One turn-bounded monarch trigger per committed qualifying combat damage batch."""

from collections.abc import Mapping

from ..query_effect_amount_model import CastXAmountSpec, cast_x_runtime_dependencies
from ..replacement.immutable import FrozenMap
from ..target_source import capture_targeting_source
from .effect_shape_walkers import contains_nested_key
from .token_creation_capability_shapes import fixed_token_creation_node_capabilities


CAPABILITY = "trigger.delayed.grouped_controlled_combat_monarch"
TEMPLATE = "cast-x-knights-then-same-turn-combat-monarch-v1"
CONTROLLED_COMBAT_MONARCH_FIELD = "grouped_controlled_combat_monarch"
_LABEL = "Become the monarch for combat damage to one or more players"


def _fixed_knights():
    from ..compiler.token_templates import fixed_token_creation_effect_template

    return fixed_token_creation_effect_template("Create a 2/2 red Human Knight creature token with trample and haste.")


def token_effect():
    return {**_fixed_knights().effect, "quantity": CastXAmountSpec().to_dict()}


def controlled_combat_monarch_instruction():
    return {"op": "delayed_trigger", CONTROLLED_COMBAT_MONARCH_FIELD: 1}


def controlled_combat_monarch_dependencies():
    fixed = _fixed_knights()
    token_authority = fixed_token_creation_node_capabilities(
        effects=(fixed.effect,), target_schema=None, mechanic_ids=fixed.mechanics,
    )
    return tuple(sorted({CAPABILITY, "trigger.event.normalized_damage", "trigger.placement.apnap",
                         "variant.monarch.designate", "activation.tap_untap_cost.haste",
                         "combat.attack.haste", "combat.damage.assignment.trample",
                         *token_authority, *cast_x_runtime_dependencies(token_effect())}))


def controlled_combat_monarch_program_dependencies(program):
    marked = (CAPABILITY in program.capability_dependencies or program.provenance.get("template_id") == TEMPLATE
              or contains_nested_key((program.effects, program.handlers, program.target_schema), CONTROLLED_COMBAT_MONARCH_FIELD))
    if not marked:
        return ()
    expected = (FrozenMap(token_effect()), FrozenMap(controlled_combat_monarch_instruction()))
    if ((program.event, program.active_zone) != ("resolve", "stack") or not program.ability_id.startswith("spell:")
            or tuple(FrozenMap(effect) for effect in program.effects) != expected
            or program.handlers or program.cost_schema is not None or program.target_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None):
        raise ValueError("Combat monarch requires its original resolving untargeted spell and exact token instruction")
    return controlled_combat_monarch_dependencies()


def bind_controlled_combat_monarch(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not controlled_combat_monarch_program_dependencies(program)
            or type(raw.get(CONTROLLED_COMBAT_MONARCH_FIELD)) is not int
            or FrozenMap(raw) != FrozenMap(controlled_combat_monarch_instruction())):
        raise ValueError("Combat monarch requires its original resolving spell")
    spell = host.state.cards.get(item.card_object_id or "")
    if spell is None or spell.zone != "stack" or spell.controller != item.controller:
        raise ValueError("Combat monarch requires its original stack object")
    return {
        "op": "delayed_trigger", "controller": item.controller, "label": _LABEL, "event": "damage.dealt",
        "condition": {CONTROLLED_COMBAT_MONARCH_FIELD: 1}, "once": False,
        "stack": {"label": _LABEL, "context": {"dynamic_effects": [{"op": "become_monarch", "player": item.controller}]}},
        "expires_turn_sequence": host.state.turn_sequence,
        "source_binding": capture_targeting_source(host, spell).to_dict(),
    }


def validate_bound_controlled_combat_monarch(host, effect, actor):
    source_binding = effect.get("source_binding")
    object_id = source_binding.get("object_id") if isinstance(source_binding, Mapping) else None
    item = next((item for item in host.state.stack if object_id and item.card_object_id == object_id), None)
    if item is None or item.controller != actor:
        raise ValueError("Combat monarch can only be scheduled by its original controller")
    expected = bind_controlled_combat_monarch(host, item, controlled_combat_monarch_instruction())
    actual = {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}
    if FrozenMap(actual) != FrozenMap(expected):
        raise ValueError("Combat monarch lost its original controller, duration or result")


def collect_controlled_combat_monarch_triggers(host, events, trigger_batch):
    watches = tuple(trigger for trigger in host.state.delayed_triggers
                    if trigger.active and CONTROLLED_COMBAT_MONARCH_FIELD in trigger.condition)
    if not watches:
        return
    from ..trigger_processing import TriggerProcessingOwner

    owner = TriggerProcessingOwner(host)
    controllers = {event.source_controller for event in events
                   if event.was_dealt and event.combat and event.target_kind == "player"
                   and event.source_zone == "battlefield" and "creature" in event.source_types}
    for watch in watches:
        if (watch.controller in host.active_seats and watch.controller in controllers
                and owner.trigger_matches(watch, "damage.dealt", {CONTROLLED_COMBAT_MONARCH_FIELD: 1})):
            trigger_batch.append(owner.materialize_delayed_trigger(watch))
