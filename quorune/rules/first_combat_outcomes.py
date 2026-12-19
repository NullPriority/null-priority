from __future__ import annotations

"""Use the existing combat ordinal and untap owners for two distinct triggers."""

from dataclasses import replace

from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..extra_combat_model import (
    ExtraCombatUntap, extra_combat_effect, EXTRA_COMBAT_FOLLOWUP_FIELD as FIELD,
    FIRST_ATTACK_EXTRA_COMBAT_CAPABILITY as ATTACK_CAPABILITY,
    FIRST_ATTACK_EXTRA_COMBAT_VERSION as ATTACK_VERSION,
    FIRST_ATTACK_EXTRA_COMBAT_DEPENDENCIES as ATTACK_DEPENDENCIES,
    POWER_DAMAGE_EXTRA_COMBAT_CAPABILITY as DAMAGE_CAPABILITY,
    POWER_DAMAGE_EXTRA_COMBAT_VERSION as DAMAGE_VERSION,
    POWER_DAMAGE_EXTRA_COMBAT_DEPENDENCIES as DAMAGE_DEPENDENCIES,
)
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..public_tap_state_sets import resolve_public_tap_state_set
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


ATTACK_TEMPLATE = "first-combat-attack-untap-and-first-strike-v1"
DAMAGE_TEMPLATE = "grouped-powerful-combat-damage-untap-extra-first-v1"
ATTACK_SCOPE = ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE.value
DAMAGE_SCOPE = ExtraCombatUntap.POWER_DAMAGE_FIRST_OWN_COMBAT.value
DAMAGE_EVENT = "damage.dealt.controlled_power_seven_combat_player"
DAMAGE_POWER = "source_combat_power"
_CREATURES = AffectedPermanentSetSpec(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                                     controller_relation=PermanentControllerRelation.ACTOR)
_ATTACKERS = AffectedPermanentSetSpec(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
    state_predicate=PermanentStatePredicateSpec(attacking=True)))
def combat_effect(*, from_attack):
    return extra_combat_effect(
        ExtraCombatUntap.FIRST_ATTACK_WITH_FIRST_STRIKE if from_attack else ExtraCombatUntap.POWER_DAMAGE_FIRST_OWN_COMBAT,
    )


def attack_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "attacker_count", "op": "gte", "value": 1},
        native.native_first_combat_phase_leaf(),
    ]}


def damage_condition():
    from .controlled_subtype_damage_batch import controlled_combat_player_condition

    return controlled_combat_player_condition()


def uses_first_combat_result(effect, *, from_attack):
    scope = ATTACK_SCOPE if from_attack else DAMAGE_SCOPE
    return contains_nested_key(effect, scope)


def first_combat_result_dependencies(program, *, from_attack):
    capability = ATTACK_CAPABILITY if from_attack else DAMAGE_CAPABILITY
    if (capability not in program.capability_dependencies
            and not any(uses_first_combat_result(effect, from_attack=from_attack) for effect in program.effects)):
        return ()
    event, template, condition = (("creature.attacks", ATTACK_TEMPLATE, attack_condition) if from_attack
                                  else (DAMAGE_EVENT, DAMAGE_TEMPLATE, damage_condition))
    if ((program.event, program.active_zone) != (event, "battlefield")
            or program.provenance.get("template_id") != template or program.handlers or program.target_schema is not None
            or program.cost_schema is not None or program.trigger_limit is not None or program.requires_arbiter
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition()) or len(program.effects) != 1
            or FrozenMap(program.effects[0]) != FrozenMap(combat_effect(from_attack=from_attack))):
        raise ValueError("The original first-combat result requires its exact occurrence and scope")
    return ATTACK_DEPENDENCIES if from_attack else DAMAGE_DEPENDENCIES


def first_combat_outcome_dependencies(program):
    return (*first_combat_result_dependencies(program, from_attack=True),
            *first_combat_result_dependencies(program, from_attack=False))


def seal_combat_source_power(host, event, *, effect_controller=None):
    # All proposals pass here before the first replacement choice, including
    # noncombat damage. Freeze range alongside other before-damage facts.
    from ..replacement.damage_redirection import seal_damage_influence

    event = seal_damage_influence(host.state, event, host=host, effect_controller=effect_controller)
    facts = event.payload
    if (facts.get("combat") is not True or facts.get("source_zone") != "battlefield"
            or "creature" not in facts.get("source_types", ()) or not host.semantics.programs_for_event(DAMAGE_EVENT)):
        return event
    from ..object_query import exact_numeric_characteristic

    card = host.state.cards.get(facts.get("source_object_id"))
    if card is None or card.logical_object_id != facts.get("source_logical_object_id"):
        raise ValueError("A combat power occurrence needs the original before-damage creature")
    power = exact_numeric_characteristic(card, host._effective_card_data(card), "power")
    return replace(event, payload={**facts, DAMAGE_POWER: power})


def collect_grouped_combat_damage(host, result, *, sources, source_zones, trigger_batch):
    from .controlled_subtype_damage_batch import dispatch_controlled_subtype_damage_batches

    options = {"sources": sources, "source_zones": source_zones, "trigger_batch": trigger_batch}
    from .monarch_combat_creatures import dispatch as dispatch_monarch_creature_damage

    dispatch_monarch_creature_damage(host, result, **options)
    dispatch_controlled_subtype_damage_batches(host, result, **options)
    collect_powerful_combat_damage(host, result, **options)


def collect_powerful_combat_damage(host, result, *, sources, source_zones, trigger_batch):
    if not host.semantics.programs_for_event(DAMAGE_EVENT):
        return
    grouped = {}
    for occurrence in result.events:
        if native.meets_committed_damage_power_threshold(occurrence):
            grouped.setdefault((occurrence.source_controller, occurrence.target), []).append(occurrence)
    for (controller, target), rows in grouped.items():
        host._dispatch_semantic_event(DAMAGE_EVENT, {
            "source_controller": controller, "target": target, "target_kind": "player", "combat": True,
            "event_batch_id": result.event_batch_id,
            "qualifying_damage_creatures": [event.source_logical_object_id for event in rows],
        }, sources=sources, source_zones=source_zones, trigger_batch=trigger_batch)


def _untap_attackers_and_grant_strike(host, intent, item):
    from ..continuous_effect_model import ContinuousOperation, Layer
    from ..continuous_effect_state import (ResolutionContinuousComponent, ResolutionEffectSource,
        create_resolution_continuous_effect_components, matching_battlefield_objects)

    recipients = matching_battlefield_objects(host, _ATTACKERS.query)
    resolve_public_tap_state_set(host, actor=intent.actor, spec=_ATTACKERS, tapped=False,
                                 reason=intent.reason, source_ref=intent.source_ref)
    if recipients:
        create_resolution_continuous_effect_components(host, source=ResolutionEffectSource(
            item.ref, intent.grant_source_object_id, intent.grant_source_logical_id, intent.source_ref,
        ), targets=recipients, components=(ResolutionContinuousComponent(
            Layer.ABILITY, "6", (ContinuousOperation("add_ability", "First strike"),),
        ),))


def execute_first_combat_result(host, intent, *, from_attack):
    from ..extra_combat_model import first_combat_phase_holds

    item = next((row for row in host.state.stack if row.ref == intent.grant_stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.controller != intent.actor or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets or item.context.get("currently_resolving") is not True
            or program is None or not first_combat_result_dependencies(program, from_attack=from_attack)
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("The combat result lost its original resolving trigger")
    first = first_combat_phase_holds(host.state)
    if from_attack:
        if not first:
            return
        _untap_attackers_and_grant_strike(host, intent, item)
    else:
        if item.context.get("event") != DAMAGE_EVENT or not item.context.get("qualifying_damage_creatures"):
            raise ValueError("The untap requires its committed powerful combat damage group")
        resolve_public_tap_state_set(host, actor=intent.actor, spec=_CREATURES, tapped=False,
                                     reason=intent.reason, source_ref=intent.source_ref)
    if first and (from_attack or host.turn_steps.in_current_own_combat(intent.actor)):
        host.turn_steps.schedule_extra_combat(intent.actor, source=intent.source_ref)
