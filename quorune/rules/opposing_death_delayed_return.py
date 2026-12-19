from __future__ import annotations

"""Schedule and resolve one opposing death's exact graveyard arrivals."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..characteristic_evaluation import type_parts
from ..continuous_effect_state import ResolutionEffectSource
from ..effect_contracts import REANIMATE_OPERATION
from ..errors import GameRuleError
from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..replacement.immutable import FrozenMap
from .death_battlefield_return import DEATH_BATTLEFIELD_ARRIVALS, decode_death_battlefield_arrivals


OPPOSING_DEATH_DELAYED_RETURN_VERSION = 21
EQUIPPED_DEATH_DELAYED_RETURN_VERSION = 37
EQUIPPED_DEATH_DELAYED_RETURN_CAPABILITY = "zone.return.equipped_death_owner_next_end_step"
EQUIPPED_DEATH_DELAYED_RETURN_TEMPLATE = "equipped-death-delayed-owner-return-v37"
EQUIPPED_DEATH_DELAYED_RETURN_DEPENDENCIES = (
    EQUIPPED_DEATH_DELAYED_RETURN_CAPABILITY, "attachment.reference.current_or_lki",
    "attachment.aura.typed_restriction", "trigger.delayed.fixed_object_action",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "zone.change.destination_replacement", "zone.composition.destination_result",
)
EQUIPPED_DEATH_SOURCE_REF = "equipped_death_source_ref"
OPPOSING_DEATH_DELAYED_RETURN_CAPABILITY = "zone.return.opposing_death_delayed_counter_characteristics"
OPPOSING_DEATH_DELAYED_RETURN_MECHANIC = "opposing-death-delayed-counter-characteristic-return"
OPPOSING_DEATH_OBSERVER_CONTROLLER = "opposing_death_observer_controller"
OPPOSING_DEATH_DELAYED_RETURN_DEPENDENCIES = (
    OPPOSING_DEATH_DELAYED_RETURN_CAPABILITY,
    "attachment.aura.typed_restriction",
    "counter.placement.quantity_replacement",
    "counter.producer.effect_entry",
    "trigger.delayed.fixed_object_action",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
_END_STEP = {"phase": "ending", "step": "end_step"}
_RUNTIME_METADATA = frozenset({"_runtime_source", "reason"})
_ENTRY_SELECTIONS = frozenset({"_replacement_selections", "_aura_target_refs"})


def opposing_creature_death_condition():
    return {"field": "controller", "op": "ne", "value": "$source.controller"}


def equipped_death_delayed_return_condition():
    return {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}


def opposing_death_delayed_return_effect(*, version=OPPOSING_DEATH_DELAYED_RETURN_VERSION):
    return {
        "op": REANIMATE_OPERATION,
        "schema_version": version,
        "phase": "schedule",
        DEATH_BATTLEFIELD_ARRIVALS: "$context." + DEATH_BATTLEFIELD_ARRIVALS,
        "controller": "$controller",
    }


def is_opposing_death_delayed_return(effect):
    from .liliana_heretical_healer import LILIANA_EMBLEM_VERSION
    return effect.get("op") == REANIMATE_OPERATION and (
        effect.get("schema_version") in (OPPOSING_DEATH_DELAYED_RETURN_VERSION, EQUIPPED_DEATH_DELAYED_RETURN_VERSION, LILIANA_EMBLEM_VERSION)
        or DEATH_BATTLEFIELD_ARRIVALS in effect and "phase" in effect
    )


def opposing_death_delayed_return_node_capabilities(effects, target_schema):
    if target_schema is None and tuple(effects) == (opposing_death_delayed_return_effect(),):
        if type(effects[0]["schema_version"]) is int:
            return OPPOSING_DEATH_DELAYED_RETURN_DEPENDENCIES
    return ()


def equipped_death_delayed_return_node_capabilities(effects, target_schema):
    expected = opposing_death_delayed_return_effect(version=EQUIPPED_DEATH_DELAYED_RETURN_VERSION)
    if (target_schema is None and tuple(map(FrozenMap, effects)) == (FrozenMap(expected),)
            and type(effects[0].get("schema_version")) is int):
        return EQUIPPED_DEATH_DELAYED_RETURN_DEPENDENCIES
    return ()


def opposing_death_delayed_return_runtime_dependencies(program):
    from .liliana_heretical_healer import LILIANA_EMBLEM_VERSION, liliana_emblem_program_dependencies
    if any(effect.get("schema_version") == LILIANA_EMBLEM_VERSION for effect in program.effects):
        return liliana_emblem_program_dependencies(program)
    if any(effect.get("schema_version") == EQUIPPED_DEATH_DELAYED_RETURN_VERSION for effect in program.effects):
        required = equipped_death_delayed_return_node_capabilities(program.effects, program.target_schema)
        if (not required or (program.event, program.active_zone) != ("creature.dies", "battlefield")
                or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
                or FrozenMap(program.event_condition or {}) != FrozenMap(equipped_death_delayed_return_condition())
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Equipped death return requires the original Equipment's exact attachment trigger")
        return required
    required = opposing_death_delayed_return_node_capabilities(program.effects, program.target_schema)
    if (
        not required or program.event != "creature.dies" or program.active_zone != "battlefield"
        or program.cost_schema is not None or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(opposing_creature_death_condition())
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("Delayed creature return requires the exact opposing battlefield death trigger")
    return required


def validate_opposing_death_delayed_return(effect, *, required_phase=None):
    """Read a materialized occurrence or a saved return continuation."""
    from .liliana_heretical_healer import LILIANA_EMBLEM_VERSION
    if not isinstance(effect, Mapping):
        raise ValueError("Opposing death continuation requires an instruction object")
    fields = opposing_death_delayed_return_effect().keys()
    phase = effect.get("phase")
    extras = _RUNTIME_METADATA | (_ENTRY_SELECTIONS if phase == "return" else frozenset())
    controller = effect.get("controller")
    if (
        not fields <= effect.keys() <= fields | extras or phase not in ("schedule", "return")
        or required_phase is not None and phase != required_phase
        or effect["op"] != REANIMATE_OPERATION or type(effect["schema_version"]) is not int
        or effect["schema_version"] not in (OPPOSING_DEATH_DELAYED_RETURN_VERSION, EQUIPPED_DEATH_DELAYED_RETURN_VERSION, LILIANA_EMBLEM_VERSION)
        or type(controller) is not str or not controller or controller.startswith("$")
        or not isinstance(effect.get("_replacement_selections", ()), (list, tuple))
    ):
        raise ValueError("Opposing death continuation has a malformed resolving instruction")
    arrivals = decode_death_battlefield_arrivals(effect[DEATH_BATTLEFIELD_ARRIVALS])
    aura_targets = effect.get("_aura_target_refs", {})
    if (
        not isinstance(aura_targets, Mapping) or not set(aura_targets) <= {row.object_id for row in arrivals}
        or any(type(ref) is not str or not ref for ref in aura_targets.values())
    ):
        raise ValueError("Opposing death Aura choices require their original arrivals")
    return arrivals


def _delayed_return_effect(arrivals, *, version):
    return {
        **opposing_death_delayed_return_effect(version=version),
        "phase": "return",
        DEATH_BATTLEFIELD_ARRIVALS: [row.to_dict() for row in arrivals],
    }


def opposing_death_observer_context(source, program):
    if EQUIPPED_DEATH_DELAYED_RETURN_CAPABILITY in program.capability_dependencies:
        return {EQUIPPED_DEATH_SOURCE_REF: source.ref}
    if OPPOSING_DEATH_DELAYED_RETURN_CAPABILITY not in program.capability_dependencies:
        return {}
    return {OPPOSING_DEATH_OBSERVER_CONTROLLER: source.controller}


def _sealed_death_source(host, item, arrivals):
    facts = item.context
    former = facts.get("previous_controller")
    observer = facts.get(OPPOSING_DEATH_OBSERVER_CONTROLLER)
    copied_from = facts.get("copied_from_stack")
    program = host.semantics.get(item.semantic_key)
    if (
        facts.get("event") != "creature.dies" or facts.get("from") != "battlefield"
        or facts.get("to") != "graveyard" or "creature" not in facts.get("types", ())
        or type(former) is not str or not former or facts.get("controller") != former
        or type(observer) is not str or not observer or observer == former
        or observer != item.controller and (type(copied_from) is not str or not copied_from)
        or program is None or OPPOSING_DEATH_DELAYED_RETURN_CAPABILITY not in program.capability_dependencies
        or decode_death_battlefield_arrivals(facts.get(DEATH_BATTLEFIELD_ARRIVALS)) != arrivals
    ):
        raise ValueError("Delayed creature return lost the original death occurrence")
    opposing_death_delayed_return_runtime_dependencies(program)
    _validate_original_arrival(facts, arrivals)


def _sealed_equipped_death_source(host, item, arrivals):
    facts = item.context
    equipment_ref = facts.get(EQUIPPED_DEATH_SOURCE_REF)
    program = host.semantics.get(item.semantic_key)
    if (
        (facts.get("event"), facts.get("from"), facts.get("to")) != ("creature.dies", "battlefield", "graveyard")
        or "creature" not in facts.get("types", ())
        or type(equipment_ref) is not str or not equipment_ref or equipment_ref not in facts.get("attachments", ())
        or program is None or EQUIPPED_DEATH_DELAYED_RETURN_CAPABILITY not in program.capability_dependencies
        or decode_death_battlefield_arrivals(facts.get(DEATH_BATTLEFIELD_ARRIVALS)) != arrivals
    ):
        raise ValueError("Equipped death return lost its original attachment and graveyard occurrence")
    opposing_death_delayed_return_runtime_dependencies(program)
    _validate_original_arrival(facts, arrivals)


def _validate_original_arrival(facts, arrivals):
    if facts.get("composition") is None and arrivals:
        arrival, = arrivals
        if (
            facts.get("token") is not False or facts.get("card") != arrival.reference
            or facts.get("card_zone_change_counter") != arrival.zone_change_counter
            or facts.get("owner") != arrival.owner
        ):
            raise ValueError("Delayed creature return has a different physical graveyard arrival")


def _schedule_opposing_return(host, item, actor, arrivals, *, version):
    from ..trigger_processing import schedule_delayed_trigger

    label = "Return the card from the original death"
    return schedule_delayed_trigger(
        host, controller=actor, label=label, event_kind="step.begin", condition=_END_STEP,
        stack_template={"context": {"dynamic_effects": [_delayed_return_effect(arrivals, version=version)]}},
        source_object_id=item.source_object_id, source_logical_object_id=item.context["source_logical_object_id"],
        referred_object_ids=[row.object_id for row in arrivals], once=True,
    ).ref


def _require_delayed_return_instruction(item, arrivals, *, version):
    original = item.context.get("dynamic_effects", ())
    if (
        item.context.get("event") != "step.begin" or not item.context.get("delayed_trigger_ref")
        or not isinstance(original, (list, tuple)) or len(original) != 1
        or not isinstance(original[0], Mapping)
        or FrozenMap(original[0]) != FrozenMap(_delayed_return_effect(arrivals, version=version))
    ):
        raise ValueError("Opposing death return lost its sealed end-step instruction")


def _return_eligible_arrivals(host, effect, source, actor, reason, arrivals):
    from .opposing_death_arrival import commit_opposing_death_return

    cards = tuple(
        card for row in arrivals
        if row.matches(card := host.state.cards.get(row.object_id)) and card.owner in host.active_seats
        and type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0] & PERMANENT_CARD_TYPES
    )
    if not cards:
        return ()
    if effect["schema_version"] == EQUIPPED_DEATH_DELAYED_RETURN_VERSION:
        from ..zone_transitions import ZoneTransitionOwner

        returned = ZoneTransitionOwner(host).move_cards_simultaneously(
            tuple((card.object_id, "battlefield") for card in cards), reason=reason,
            destination_controllers={card.object_id: card.owner for card in cards},
            putting_players={card.object_id: actor for card in cards},
            replacement_selections=tuple(effect.get("_replacement_selections", ())),
            aura_target_refs=effect.get("_aura_target_refs"),
        )
        return tuple(card.ref for card in returned if card.zone == "battlefield")
    return commit_opposing_death_return(
        host, cards, actor=actor, runtime_source=source, reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
        aura_target_refs=effect.get("_aura_target_refs"),
    )


def apply_opposing_death_delayed_return(host, effect, *, actor, reason):
    from .liliana_heretical_healer import LILIANA_EMBLEM_VERSION, liliana_emblem_program_dependencies
    try:
        arrivals = validate_opposing_death_delayed_return(effect)
        version = effect["schema_version"]
        emblem = version == LILIANA_EMBLEM_VERSION
        equipped = version == EQUIPPED_DEATH_DELAYED_RETURN_VERSION
        kinds = {"triggered_ability", "triggered_ability_copy"} if equipped else {"triggered_ability"}
        source = ResolutionEffectSource.from_effect(effect)
        item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
        if (
            item is None or item.kind not in kinds or actor not in host.active_seats
            or item.controller != actor or effect["controller"] != actor
            or item.context.get("currently_resolving") is not True
            or not item.source_object_id or not item.context.get("source_logical_object_id")
            or source.object_id is not None and (source.object_id != item.source_object_id
                or source.logical_object_id != item.context["source_logical_object_id"])
        ):
            raise ValueError("Opposing death return requires its resolving trigger and controller")
        scheduling = effect["phase"] == "schedule"
        if scheduling:
            if emblem:
                facts = item.context
                program = host.semantics.get(item.semantic_key)
                if (
                    facts.get("event") != "creature.dies"
                    or facts.get("from") != "battlefield"
                    or facts.get("to") != "graveyard"
                    or "creature" not in facts.get("types", ())
                    or program is None
                    or not liliana_emblem_program_dependencies(program)
                    or decode_death_battlefield_arrivals(facts.get(DEATH_BATTLEFIELD_ARRIVALS)) != arrivals
                ):
                    raise ValueError("Emblem creature death return lost its original occurrence")
                _validate_original_arrival(facts, arrivals)
            else:
                (_sealed_equipped_death_source if equipped else _sealed_death_source)(host, item, arrivals)
        else:
            _require_delayed_return_instruction(item, arrivals, version=version)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if scheduling:
        return _schedule_opposing_return(host, item, actor, arrivals, version=version)
    return _return_eligible_arrivals(host, effect, source, actor, reason, arrivals)


def reanimation_death_occurrence_owner(effect):
    from .death_battlefield_return import apply_death_battlefield_return, is_death_battlefield_return

    if is_opposing_death_delayed_return(effect):
        return apply_opposing_death_delayed_return
    if is_death_battlefield_return(effect):
        return apply_death_battlefield_return
    return None
