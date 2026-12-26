from __future__ import annotations

"""Put a paid CR 603.12 occurrence through ordinary pending trigger placement."""

from copy import deepcopy
from dataclasses import dataclass

from ..errors import GameRuleError
from ..model import StackItem
from ..reflexive_trigger_model import (
    BOUND_REFLEXIVE_PROGRAM_VERSIONS, REFLEXIVE_PAID_CREATURE_CONTEXT, ReflexiveTriggerProgram,
)
from ..replacement.immutable import FrozenMap
from ..trigger_processing import enqueue_trigger_batch
from .reflexive_payment_shapes import is_discard_defender_stat_child, reflexive_program_capabilities


def _bound_reflexive_context(parent, consequence, source_id):
    from ..creature_power_damage import validate_occurrence_power_snapshot
    from ..creature_power_damage_model import OCCURRENCE_POWER_DAMAGE_CONTEXT, occurrence_power_damage_in
    from ..target_source import BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, TargetingSourceBinding

    result = {}
    try:
        if consequence.target_schema is not None:
            source = TargetingSourceBinding.from_dict(parent.context.get(TARGETING_SOURCE_CONTEXT))
            if source.schema_version != BOUND_TARGETING_SOURCE_VERSION or source.object_id != source_id:
                raise ValueError('Reflexive targets lost their original ability source')
            result[TARGETING_SOURCE_CONTEXT] = source.to_dict()
            result['source_logical_object_id'] = source.logical_object_id
        if any(occurrence_power_damage_in(consequence.effects)):
            snapshot, occurrence = validate_occurrence_power_snapshot(
                parent.context, parent.context.get(OCCURRENCE_POWER_DAMAGE_CONTEXT),
            )
            result.update(card=occurrence.ref, card_object_identity=occurrence.logical_object_id)
            result[OCCURRENCE_POWER_DAMAGE_CONTEXT] = snapshot
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return result


def _require_resolving_parent(host, parent):
    if (parent is None or parent.context.get("currently_resolving") is not True
            or sum(item.ref == parent.ref for item in host.state.stack) != 1
            or not any(item is parent for item in host.state.stack)):
        raise GameRuleError("Reflexive creation requires the active resolution frame")


def enqueue_reflexive_trigger(host, intent):
    parent = next((item for item in host.state.stack if item.ref == intent.parent_stack_ref), None)
    _require_resolving_parent(host, parent)
    if parent.controller != intent.controller or intent.controller not in host.active_seats:
        raise GameRuleError('Reflexive trigger creation requires its original resolving controller and frame')
    program = host.semantics.get(parent.semantic_key)
    if intent.paid_energy is not None:
        from ..semantic_choices.energy_entry import authorized, child, PULSE
        try:
            authorized(host, parent, PULSE)
            consequence = child(intent.paid_energy)
            if intent.program != FrozenMap(consequence.to_dict()):
                raise ValueError("Reflexive energy damage changed")
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        return _place_reflexive_trigger(host, parent, consequence)
    if intent.paid_mana is not None:
        return _enqueue_paid_mana_entrant(host, parent, program, intent)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not any(effect.get('op') == 'offer_optional_mana_payment' and effect.get('schema_version') == 4
                       and FrozenMap(effect.get('reflexive_program', {})) == intent.program for effect in program.effects)):
        raise GameRuleError('Reflexive consequence does not belong to the admitted creating program')
    consequence = ReflexiveTriggerProgram.from_dict(intent.program)
    if not reflexive_program_capabilities(consequence):
        raise GameRuleError('Reflexive consequence ownership is incomplete')
    return _place_reflexive_trigger(host, parent, consequence, paid_creature=intent.paid_creature)


def _enqueue_paid_mana_entrant(host, parent, program, intent):
    from .entrant_x_reflexive import (
        ENTRANT_X_COUNTER_CONTEXT, entrant_x_child, entrant_x_payment_program_dependencies, original_entrant_receipt,
    )

    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("The entrant reflexive consequence requires its admitted payment program")
    try:
        required = entrant_x_payment_program_dependencies(program)
        consequence = entrant_x_child()
        if (not required or not set(required) <= set(program.capability_dependencies)
                or FrozenMap(consequence.to_dict()) != intent.program):
            raise ValueError("The entrant reflexive consequence lost its creating program")
        receipt = original_entrant_receipt(parent)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    source_id = parent.source_object_id or parent.card_object_id
    # Legacy completions had one accepted payment and no receipt field.
    # Its magnitude (including zero) is data for the effect only.
    ids = intent.payment_receipts
    if ids is None:
        ids = intent.entrant_receipts(parent.ref)
    return _place_reflexive_trigger(
        host, parent, consequence, occurrences=ReflexiveOccurrences(parent.ref, ids, repeated_payment=True),
        source_id=source_id, source_context={
            ENTRANT_X_COUNTER_CONTEXT: {"entrant": receipt.to_dict(), "paid_x": intent.paid_mana},
        },
    )[0]


def resolving_reflexive_source(host, parent, consequence):
    """Use the resolving spell entity or the original battlefield source's locked facts."""
    from ..target_source import BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, capture_targeting_source

    if parent.kind in {'triggered_ability', 'triggered_ability_copy', 'activated_ability'}:
        source_id = parent.source_object_id
        return source_id, _bound_reflexive_context(parent, consequence, source_id)
    source = host.state.cards.get(parent.card_object_id)
    if source is None or source.zone != 'stack' or source.controller != parent.controller:
        raise GameRuleError('Reflexive creation requires the resolving spell incarnation')
    binding = capture_targeting_source(host, source, schema_version=BOUND_TARGETING_SOURCE_VERSION)
    return source.object_id, {TARGETING_SOURCE_CONTEXT: binding.to_dict(), 'source_logical_object_id': binding.logical_object_id}


def enqueue_resolving_reflexive(host, parent, consequence, *, occurrences: ReflexiveOccurrences | None = None):
    """An internal producer supplies the whole matched history or one scalar result."""
    _require_resolving_parent(host, parent)
    source_id, source_context = resolving_reflexive_source(host, parent, consequence)
    return _place_reflexive_trigger(
        host, parent, consequence, source_id=source_id, source_context=source_context, occurrences=occurrences,
    )


def enqueue_captured_reflexive_trigger(
    host, parent, consequence, *, source_id, occurrences: ReflexiveOccurrences | None = None,
):
    """Captured replacement events have no stack frame or elective payment."""
    incarnation = parent.context.get("source_logical_object_id")
    if (type(source_id) is not str or not source_id.strip()
            or type(incarnation) is not str or not incarnation.strip()
            or occurrences is not None and (
                type(occurrences) is not ReflexiveOccurrences or occurrences.repeated_payment
            )):
        raise GameRuleError("Captured reflexive events require their original source and ordinary matches")
    return _place_reflexive_trigger(
        host, parent, consequence, source_id=source_id, source_context={}, occurrences=occurrences,
    )


def _controls_other_permanent_of_color(host, actor, source_incarnation, color):
    from .token_creation_reflexive import REFLEXIVE_OTHER_COLOR_FIELD, token_reflexive_other_color

    if token_reflexive_other_color({REFLEXIVE_OTHER_COLOR_FIELD: color}) is None or (
        type(source_incarnation) is not str or not source_incarnation or actor not in host.active_seats
    ):
        raise GameRuleError("A reflexive color condition requires the original source and controller")
    return any(
        card.logical_object_id != source_incarnation and not card.phased_out
        and color in host._effective_card_data(card).get("colors", ())
        for card in (host.state.cards[key] for key in host.state.players[actor].zones["battlefield"])
    )


def enqueue_token_creation_reflexive(host, parent, consequence, color=None):
    if color is None:
        return enqueue_resolving_reflexive(host, parent, consequence)
    _require_resolving_parent(host, parent)
    source_id, context = resolving_reflexive_source(host, parent, consequence)
    source_incarnation = context.get("source_logical_object_id")
    if not _controls_other_permanent_of_color(host, parent.controller, source_incarnation, color):
        return None
    return _place_reflexive_trigger(
        host, parent, consequence, source_id=source_id,
        source_context={**context, "reflexive_other_permanent_color": color},
    )


def dynamic_reflexive_effects(host, item):
    from .quest_counter_reflexive import CONTEXT, quest_reflexive_resolution_allowed

    effects = list(item.context.get("dynamic_effects") or [])
    if not effects and item.modes and isinstance(item.context.get("target_schema_override"), dict):
        modes = item.context["target_schema_override"].get("modes") or {}
        effects = [
            deepcopy(effect)
            for mode_id in item.modes
            for effect in modes.get(mode_id, {}).get("effects", ())
        ]
    elif not effects and item.modes and item.context.get("target_schema_override") is not None:
        from collections.abc import Mapping
        override = item.context["target_schema_override"]
        if isinstance(override, Mapping):
            modes = override.get("modes") or {}
            effects = [
                deepcopy(effect)
                for mode_id in item.modes
                for effect in modes.get(mode_id, {}).get("effects", ())
            ]
    from .narset_discard_reflexive import bind_reflexive_damage
    effects=bind_reflexive_damage(host,item,effects)
    if "reflexive_other_permanent_color" in item.context and not _controls_other_permanent_of_color(
        host, item.controller, item.context.get("source_logical_object_id"),
        item.context["reflexive_other_permanent_color"],
    ):
        return []
    if CONTEXT not in item.context:
        return effects
    try:
        return effects if quest_reflexive_resolution_allowed(host, item, effects) else []
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class ReflexiveOccurrences:
    """Complete matches for one consequence in one resolution, in event order.

    Producers validate the action and its provenance before sealing this batch.
    A declined positive condition supplies no matches. Repeated payment means
    one elective cost offered multiple times, never ordinary separate costs.
    """

    resolution_ref: str
    event_ids: tuple[str, ...]
    repeated_payment: bool = False

    def matches(self, parent):
        if (type(self.resolution_ref) is not str or not self.resolution_ref.strip()
                or self.resolution_ref != parent.ref or type(self.event_ids) is not tuple
                or type(self.repeated_payment) is not bool
                or any(type(key) is not str or not key.strip() for key in self.event_ids)):
            raise GameRuleError("Invalid reflexive occurrence history for this resolution")
        distinct = tuple(dict.fromkeys(self.event_ids))
        return distinct[:1] if self.repeated_payment else distinct


def _place_reflexive_trigger(host, parent, consequence, *, paid_creature=None, source_id=None,
                             source_context=None, occurrences: ReflexiveOccurrences | None = None):
    # Preserve the single-ref contract for fixed payments and legacy action results.
    scalar = occurrences is None
    if scalar:
        occurrences = ReflexiveOccurrences(parent.ref, (parent.ref,))
    refs = enqueue_reflexive_occurrences(
        host, parent, consequence, occurrences, paid_creature=paid_creature,
        source_id=source_id, source_context=source_context,
    )
    return refs[0] if scalar else refs


_ATTACK_DEFENDER_VERSION = "reflexive_attack_defender_version"


def _attack_defender(host, source_id, context, fallback):
    """CR 508.5, 508.7a. Follow this incarnation's attack, not a new declaration."""
    from ..combat_relationship_state import consistent_attack_recipient, current_attacker, sealed_attack_recipient
    from ..target_source import BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, TargetingSourceBinding

    source = TargetingSourceBinding.from_dict(context.get(TARGETING_SOURCE_CONTEXT))
    if (source.schema_version != BOUND_TARGETING_SOURCE_VERSION or source.object_id != source_id
            or source.logical_object_id != context.get("source_logical_object_id")
            or fallback not in host.state.players):
        raise ValueError("Defender target lost its initial attack identity")
    combat = host.state.combat
    card = host.state.cards.get(source_id)
    last = combat.last_attacks.get(source_id)
    if current_attacker(combat, card) and card.logical_object_id == source.logical_object_id:
        edge = combat.attack_target_context.get(source_id)
        if not sealed_attack_recipient(host, source_id, card.attacking, edge):
            raise ValueError("Current attack recipient is inconsistent")
    elif last is not None and last.get("attacker") == source.logical_object_id:
        # A bounce or blink changes the live object's identity. The former
        # attack still supplies its last defender, including a reselection.
        if not consistent_attack_recipient(source_id, last.get("target"), last):
            raise ValueError("Previous attack recipient is inconsistent")
        edge = last
    else:
        # Never borrow a later incarnation's recipient.
        return fallback
    if edge["defending_player"] not in host.state.players:
        raise ValueError("Unknown defending player")
    return edge["defending_player"]


def recheck_reflexive_defender(host, item, schema):
    """Recheck the controlling seat while leaving the announced references intact."""
    if _ATTACK_DEFENDER_VERSION not in item.context:
        return schema
    version = item.context[_ATTACK_DEFENDER_VERSION]
    if (type(version) is not int or version != 1 or item.context.get("event") != "trigger.reflexive"
            or not item.context.get("reflexive_parent")):
        raise GameRuleError("Malformed reflexive defender target")
    try:
        seat = _attack_defender(host, item.source_object_id, item.context, schema.get("controller_seat"))
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return {**schema, "controller_seat": seat}


def enqueue_reflexive_occurrences(host, parent, consequence, occurrences: ReflexiveOccurrences, *,
                                  paid_creature=None, source_id=None, source_context=None):
    """Queue a complete sealed batch immediately without persisting event IDs."""
    if type(occurrences) is not ReflexiveOccurrences or parent.controller not in host.active_seats:
        raise GameRuleError("Reflexive occurrences require their original active controller")
    matches = occurrences.matches(parent)
    if not matches:
        return ()
    retained = {'creature_power_damage_source_lki', 'scalar_reference_snapshots'}
    context = {key: deepcopy(value) for key, value in parent.context.items()
               if key.startswith('source_') or key in retained}
    if source_context is not None:
        context.update(source_context)
    else:
        source_id = parent.source_object_id or parent.card_object_id
        if consequence.schema_version in BOUND_REFLEXIVE_PROGRAM_VERSIONS:
            context.update(_bound_reflexive_context(parent, consequence, source_id))
    if paid_creature is not None:
        context[REFLEXIVE_PAID_CREATURE_CONTEXT] = paid_creature.to_dict()
    source = host.state.cards.get(source_id)
    if source is not None:
        if not context.get('source_logical_object_id'):
            context['source_logical_object_id'] = source.logical_object_id
        if source.logical_object_id == context['source_logical_object_id'] and 'source_damage_snapshot' not in context:
            from .stack_damage_sources import fixed_damage_source_context
            damage_effects = consequence.effects
            if not damage_effects and consequence.target_schema is not None and 'modes' in consequence.target_schema:
                damage_effects = tuple(
                    eff
                    for mode in consequence.target_schema['modes'].values()
                    for eff in mode.get('effects', ())
                )
            context.update(fixed_damage_source_context(host, source, damage_effects))
    effects = consequence.to_dict()['effects']
    context.update(event='trigger.reflexive', reflexive_parent=parent.ref,
        dynamic_effects=effects)
    if effects and effects[0].get("op") == "surveil_optional_return":
        from .surveil_reflexive import optional_effect
        context["dynamic_effects"] = [optional_effect(consequence)]

    if consequence.target_schema is not None:
        from .reflexive_defender_exile import bind_target_schema

        try:
            if is_discard_defender_stat_child(consequence):
                from .event_player_targets import bound_event_player_controller_schema

                if parent.context.get("event") != "creature.attacks":
                    raise ValueError("The paid discard lost its original defending player")
                defender = _attack_defender(host, source_id, context, parent.context.get("defending_player"))
                schema = bound_event_player_controller_schema(
                    consequence.to_dict()["target_schema"], {**parent.context, "defending_player": defender},
                )
                context[_ATTACK_DEFENDER_VERSION] = 1
            else:
                schema = bind_target_schema(host, parent, consequence, source)
        except (ValueError, TypeError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        context.update(target_schema_override=schema, trigger_target_selection_pending=True)
    items = []
    for _ in matches:
        ref = host._next_ref('S')
        items.append(StackItem(
            stack_id=host._stable_runtime_id('stack', ref), ref=ref, kind='triggered_ability',
            controller=parent.controller, label=parent.label + ' — reflexive', source_object_id=source_id,
            visibility=list(host.seats), context=deepcopy(context),
        ))
    enqueue_trigger_batch(host, items)
    return tuple(item.ref for item in items)
