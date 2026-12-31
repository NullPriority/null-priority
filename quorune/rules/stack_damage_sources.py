from __future__ import annotations

"""Current and immediate last-known source facts for represented stack damage."""

from copy import deepcopy
from dataclasses import replace
from collections.abc import Mapping
from types import SimpleNamespace

from ..damage_source import DamageError, DamageSourceSnapshot
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_LKI_CONTEXT, CREATURE_POWER_DAMAGE_OPERATION,
    OCCURRENCE_POWER_DAMAGE_CONTEXT, OCCURRENCE_POWER_DAMAGE_SOURCE, OCCURRENCE_POWER_DAMAGE_VERSION,
)
from ..entry_copy import copiable_oracle_id
from ..graveyard_exile_branches_model import GRAVEYARD_EXILE_BRANCH_OPERATION, GraveyardExileBranchSpec
from ..trigger_batches import PendingTriggerBatch
from .committed_mill_cards import uses_milled_mana_damage
from .damage_snapshots import source_snapshot
from .source_references import CYCLED_SOURCE_DAMAGE_COVERAGE


SOURCE_DAMAGE_CONTEXT = 'source_damage_snapshot'
_OPERATIONS = {'first_cast_random_opponent_damage', 'damage', 'damage_each_opponent', 'damage_fixed_set'}


def _public_source_snapshot(host, source, *, characteristics=None):
    controller = source.controller if getattr(source, 'zone', 'battlefield') in {'battlefield', 'stack'} else source.owner
    snapshot = source_snapshot(host, source.ref, controller=controller,
        source_card=source, characteristics=characteristics)
    if snapshot.zone not in {'battlefield', 'stack'}:
        snapshot = replace(snapshot, controller=snapshot.owner)
    return replace(snapshot, oracle_id=None) if getattr(source, 'face_down', False) else snapshot


def linked_receiving_player_context(host, source, program, event, context=None):
    from .paired_damage_loss import TEMPLATE, other_player
    if event == "damage.dealt" and program.provenance.get("template_id") == TEMPLATE:
        return {"other_designated_player": other_player(host, source, context)}
    from ..entry_designations import LINKED_PLAYER_RECEIVED_DAMAGE_PROGRAM_TEMPLATE, LINKED_RECEIVED_DAMAGE_PLAYER_FIELD

    if event != "damage.received" or program.provenance.get("template_id") != LINKED_PLAYER_RECEIVED_DAMAGE_PROGRAM_TEMPLATE:
        return {}
    from .linked_entry_opponent import current_linked_entry_player

    return {LINKED_RECEIVED_DAMAGE_PLAYER_FIELD: current_linked_entry_player(host, source)}


def bind_source_relative_damage(host, effect, item, *, resolve):
    from ..entry_designations import LINKED_RECEIVED_DAMAGE_PLAYER_FIELD
    from .damage_capability_shapes import SOURCE_RELATIVE_DAMAGE_VERSION_FIELD, source_relative_damage_role

    role = source_relative_damage_role(effect)
    if role == "linked_player":
        seat = item.context.get(LINKED_RECEIVED_DAMAGE_PLAYER_FIELD)
        target = seat if type(seat) is str and seat in host.active_seats else None
    else:
        target = resolve("$source.zone_object")
        if target is not None:
            current = host.state.cards.get(item.source_object_id)
            characteristics = host._effective_card_data(current)
            types, _, _ = host._type_parts(str(characteristics.get("type_line") or ""))
            if not {"creature", "planeswalker", "battle"}.intersection(types):
                target = None
    return {
        **{key: value for key, value in effect.items() if key != SOURCE_RELATIVE_DAMAGE_VERSION_FIELD},
        "target": target, "amount": effect["amount"] if target is not None else 0,
    }


def needs_stack_damage_source(value):
    if isinstance(value, Mapping):
        from .damage_discard_sacrifice import OPERATION as MIXED_TARGET_DAMAGE
        from .mixed_target_ordered_results import OPERATION as ORDERED_TARGET_DAMAGE
        if value.get('op') in {MIXED_TARGET_DAMAGE,ORDERED_TARGET_DAMAGE} and value.get('source')=='$source':
            return True
        from .linked_landfall_play import EXPLORE_SETTLE_FIELD

        if EXPLORE_SETTLE_FIELD in value and value.get("source") == "$source":
            return True
        from .departing_x_reflexive import OPERATION

        if value.get("op") == OPERATION:
            return True
        from ..impulse_access_model import POWER_COUNTED_IMPULSE_VERSION

        if value.get("op") == "fixed_impulse_access" and value.get("schema_version") == POWER_COUNTED_IMPULSE_VERSION:
            return True
        from .departing_x_reflexive import OPERATION

        if value.get("op") == OPERATION:
            return True
        if value.get("op") == GRAVEYARD_EXILE_BRANCH_OPERATION:
            return GraveyardExileBranchSpec.from_dict(value.get("result")).classifies_land
        if value.get("op") == "reveal_each_library_top":
            from .revealed_library_top import RevealedMaximumDamage

            return value == RevealedMaximumDamage.effect()
        if value.get("op") == "mill" and uses_milled_mana_damage(value):
            return True
        if value.get("op") == "choose_option":
            from .collective_source_damage import COLLECTIVE_SOURCE_DAMAGE_FIELD
            if COLLECTIVE_SOURCE_DAMAGE_FIELD in value:
                return True
        return (value.get('op') in _OPERATIONS and value.get('source') == '$source') or any(
            needs_stack_damage_source(child) for child in value.values())
    return isinstance(value, (list, tuple)) and any(needs_stack_damage_source(child) for child in value)


def cycled_damage_trigger_source(host, source, program, event, active_zone, characteristics):
    """CR 702.29c: this trigger's source is the card after its cycling discard."""
    if CYCLED_SOURCE_DAMAGE_COVERAGE not in program.coverage:
        return source, active_zone, characteristics
    if (event != 'card.cycled' or program.event != 'card.cycled.self'
            or program.active_zone != 'hand' or active_zone != 'hand'
            or not needs_stack_damage_source(program.effects)):
        raise DamageError('Cycled damage requires its own represented source event')
    current = host.state.cards.get(source.object_id)
    if (current is None or current.ref != source.ref
            or current.logical_object_id == source.logical_object_id):
        raise DamageError('Cycled damage requires the committed post-discard source')
    return current, current.zone, host._effective_card_data(current)


def fixed_damage_source_context(host, source, effects, *, characteristics=None):
    if not needs_stack_damage_source(effects):
        return {}
    retained = characteristics.get(SOURCE_DAMAGE_CONTEXT) if isinstance(characteristics, Mapping) else None
    if retained is not None:
        snapshot = DamageSourceSnapshot.from_dict(dict(retained))
        if snapshot.object_id != source.object_id or snapshot.logical_object_id != source.logical_object_id:
            raise DamageError('Damage source departure snapshot refers to another incarnation')
    else:
        snapshot = _public_source_snapshot(host, source, characteristics=characteristics)
    return {SOURCE_DAMAGE_CONTEXT: snapshot.to_dict()}


def capture_damage_source_characteristics(host, source):
    data = deepcopy(host._effective_card_data(source))
    programs = host.semantics.programs_for_oracle(copiable_oracle_id(source))
    if (any(needs_stack_damage_source((program.effects, program.target_schema)) for program in programs)
            or needs_stack_damage_source(data.get('ability_fragments', ()))):
        data.update(fixed_damage_source_context(host, source, ({'op':'damage', 'source':'$source'},), characteristics=data))
    return data


def _frame_effects(host, item):
    program = host.semantics.get(item.get('semantic_key')) if item.get('semantic_key') else None
    context = item.get('context', {})
    return ((program.effects, program.target_schema) if program is not None else (),
        context.get('dynamic_effects', ()), context.get('cast_option_effects', ()))


def pin_stack_damage_departures(host, cards, *, error_type=DamageError, phase_out=False):
    """Prepare all source facts before updating stack and waiting occurrences."""
    try:
        departing = {(card.object_id, card.logical_object_id):card for card in cards}
        updates = {}; snapshots = {}
        delayed_updates = []
        delayed_triggers = () if phase_out else host.state.delayed_triggers
        for index, trigger in enumerate(delayed_triggers):
            template = trigger.stack_template
            context = template.get("context", {})
            prior = context.get(SOURCE_DAMAGE_CONTEXT)
            source = departing.get((trigger.source_object_id, trigger.source_logical_object_id))
            if not trigger.active or source is None:
                continue
            if prior is None and not needs_stack_damage_source(_frame_effects(host, template)):
                continue
            if prior is not None:
                if not isinstance(prior, Mapping):
                    raise DamageError("Delayed damage source snapshot is malformed")
                known = DamageSourceSnapshot.from_dict(dict(prior))
                if (known.object_id, known.logical_object_id) != (source.object_id, source.logical_object_id):
                    raise DamageError("Delayed damage source refers to another incarnation")
            next_context = {**context, SOURCE_DAMAGE_CONTEXT: _public_source_snapshot(host, source).to_dict()}
            delayed_updates.append((index, replace(trigger, stack_template={**template, "context": next_context})))
        frames = [item.to_dict() for item in host.state.stack]
        for batch in host.state.pending_trigger_batches:
            frames.extend(item for group in batch.to_dict()['groups'] for item in group['items'])
        from .event_damage_sources import event_damage_departure_updates
        from ..event_damage_source_model import EVENT_DAMAGE_SOURCE_CONTEXT
        dealer_updates = event_damage_departure_updates(host, frames, departing, phase_out=phase_out)
        from .declared_attacks_damage import RECIPIENT_LKI, departure_updates as attack_recipient_departure_updates

        attack_recipient_updates = attack_recipient_departure_updates(host, frames, departing)
        from .sorcerer_class_cast_damage import departure_updates as cast_damage_departure_updates,SNAPSHOT as CAST_DAMAGE_SNAPSHOT
        cast_updates=cast_damage_departure_updates(host,frames,departing)
        from .sectors import SCULPTOR_LKI, sculptor_departures
        sector_updates = sculptor_departures(host, frames, departing)
        ordinary_frames = () if phase_out else frames
        for item in ordinary_frames:
            context = item.get('context', {})
            prior = context.get(SOURCE_DAMAGE_CONTEXT)
            if not needs_stack_damage_source(_frame_effects(host, item)) and SOURCE_DAMAGE_CONTEXT not in context:
                continue
            source_id = item.get('source_object_id') or item.get('card_object_id')
            if SOURCE_DAMAGE_CONTEXT in context:
                if not isinstance(prior, Mapping):
                    raise DamageError('Damage source frame snapshot is malformed')
                known = DamageSourceSnapshot.from_dict(dict(prior))
                if known.object_id != source_id or context.get('source_logical_object_id', known.logical_object_id) != known.logical_object_id:
                    raise DamageError('Damage source frame refers to another incarnation')
            identity = context.get('source_logical_object_id') or (prior.get('logical_object_id') if isinstance(prior, Mapping) else None)
            key = (source_id, identity)
            source = departing.get(key)
            if source is None:
                continue
            if key not in snapshots:
                snapshots[key] = _public_source_snapshot(host, source).to_dict()
            updates[item['ref']] = snapshots[key]
        pending = []
        for index, batch in enumerate(host.state.pending_trigger_batches):
            data = batch.to_dict(); changed = False
            for group in data['groups']:
                for item in group['items']:
                    if item['ref'] in sector_updates:
                        item.setdefault('context', {})[SCULPTOR_LKI] = deepcopy(sector_updates[item['ref']])
                        changed = True
                    if item['ref'] in cast_updates:
                        item.setdefault('context', {})[CAST_DAMAGE_SNAPSHOT] = deepcopy(cast_updates[item['ref']]); changed = True
                    if item['ref'] in updates:
                        item.setdefault('context', {})[SOURCE_DAMAGE_CONTEXT] = deepcopy(updates[item['ref']]); changed = True
                    if item['ref'] in dealer_updates:
                        item.setdefault('context', {})[EVENT_DAMAGE_SOURCE_CONTEXT] = deepcopy(dealer_updates[item['ref']]); changed = True
                    if item['ref'] in attack_recipient_updates:
                        item.setdefault('context', {})[RECIPIENT_LKI] = deepcopy(attack_recipient_updates[item['ref']])
                        changed = True
            if changed:
                pending.append((index, PendingTriggerBatch.from_dict(data)))
        for item in host.state.stack:
            if item.ref in sector_updates:
                item.context[SCULPTOR_LKI] = deepcopy(sector_updates[item.ref])
            if item.ref in cast_updates:
                item.context[CAST_DAMAGE_SNAPSHOT] = deepcopy(cast_updates[item.ref])
            if item.ref in updates:
                item.context[SOURCE_DAMAGE_CONTEXT] = deepcopy(updates[item.ref])
            if item.ref in dealer_updates:
                item.context[EVENT_DAMAGE_SOURCE_CONTEXT] = deepcopy(dealer_updates[item.ref])
            if item.ref in attack_recipient_updates:
                item.context[RECIPIENT_LKI] = deepcopy(attack_recipient_updates[item.ref])
        from ..trigger_processing import replace_pending_trigger_batch, replace_waiting_delayed_trigger
        for index, batch in pending:
            replace_pending_trigger_batch(host, index, batch)
        for index, trigger in delayed_updates:
            replace_waiting_delayed_trigger(host, index, trigger)
    except (KeyError, TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc


def _departing_power_references(item, context, source_ids):
    from ..creature_power_damage import _source_lki_value, validate_occurrence_power_snapshot

    source_id = item.get('source_object_id') or item.get('card_object_id')
    if source_id in source_ids and CREATURE_POWER_DAMAGE_LKI_CONTEXT in context:
        prior = context[CREATURE_POWER_DAMAGE_LKI_CONTEXT]
        if not isinstance(prior, Mapping) or not isinstance(prior.get('source'), Mapping):
            raise DamageError('Creature-power frame snapshot is malformed')
        parsed = _source_lki_value(prior['source'].get('ref'), prior)
        if parsed is None:
            raise DamageError('Creature-power frame snapshot is malformed')
        known = parsed[1]
        if known.object_id != source_id or context.get('source_logical_object_id', known.logical_object_id) != known.logical_object_id:
            raise DamageError('Creature-power frame refers to another incarnation')
        yield CREATURE_POWER_DAMAGE_LKI_CONTEXT, known
    identity = context.get('card_object_identity')
    if (OCCURRENCE_POWER_DAMAGE_CONTEXT in context and isinstance(identity, str)
            and identity.rpartition('@')[0] in source_ids):
        _raw, known = validate_occurrence_power_snapshot(context, context[OCCURRENCE_POWER_DAMAGE_CONTEXT])
        yield OCCURRENCE_POWER_DAMAGE_CONTEXT, known


def pin_creature_power_damage_departures(host, cards, *, error_type=DamageError, phase_out=False):
    """Refresh represented damage-source power before losing the original public view."""
    from ..creature_power_damage import capture_creature_power_damage_source_lki, occurrence_creature_power_snapshot
    from .effect_shape_walkers import nested_effects
    from ..creature_power_damage_model import is_occurrence_power_opponent_damage, uses_source_power_opponent_damage
    from .source_blocked_combat import BLOCKED_DAMAGE_FIELD, blocked_damage_effect

    try:
        departing = {(card.object_id, card.logical_object_id):card for card in cards}
        source_ids = {key[0] for key in departing}
        frames = [item.to_dict() for item in host.state.stack]
        for batch in host.state.pending_trigger_batches:
            frames.extend(item for group in batch.to_dict()['groups'] for item in group['items'])
        snapshots = {}; updates = {}
        for item in frames:
            if phase_out and not any(
                uses_source_power_opponent_damage(effect) or is_occurrence_power_opponent_damage(effect)
                # CR 608.2h, 702.26b,d. Retain the last visible power of
                # the blocked attacker even when an Aura owns the trigger.
                or (effect.get(BLOCKED_DAMAGE_FIELD) is True and effect == blocked_damage_effect()["effects"][0])
                for effect in nested_effects(_frame_effects(host, item))
            ):
                continue
            context = item.get('context', {})
            for field, known in _departing_power_references(item, context, source_ids):
                source = departing.get((known.object_id, known.logical_object_id))
                if source is None:
                    continue
                if known.ref != source.ref:
                    raise DamageError('Creature-power frame public source reference changed')
                key = (field, known.logical_object_id)
                if key not in snapshots:
                    value = (occurrence_creature_power_snapshot(host, source) if field == OCCURRENCE_POWER_DAMAGE_CONTEXT
                             else capture_creature_power_damage_source_lki(host, source,
                                 ({'op': CREATURE_POWER_DAMAGE_OPERATION, 'source': '$source'},)))
                    if value is None:
                        raise DamageError('Creature-power departure value is unrepresented')
                    snapshots[key] = value
                updates.setdefault(item['ref'], {})[field] = snapshots[key]
        pending = []
        for index, batch in enumerate(host.state.pending_trigger_batches):
            data = batch.to_dict(); changed = False
            for group in data['groups']:
                for item in group['items']:
                    if item['ref'] in updates:
                        item.setdefault('context', {}).update(deepcopy(updates[item['ref']])); changed = True
            if changed:
                pending.append((index, PendingTriggerBatch.from_dict(data)))
        for item in host.state.stack:
            if item.ref in updates:
                item.context.update(deepcopy(updates[item.ref]))
        from ..trigger_processing import replace_pending_trigger_batch
        for index, batch in pending:
            replace_pending_trigger_batch(host, index, batch)
    except (KeyError, TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc


def bound_stack_damage_source(host, effect, item):
    """Bind the damage dealer and any explicitly linked result fields."""
    if effect.get('op') in _OPERATIONS and isinstance(effect.get('source'), Mapping):
        from .event_damage_sources import bind_event_damage_source
        return bind_event_damage_source(host, effect, item)
    if (effect.get('op') == CREATURE_POWER_DAMAGE_OPERATION and effect.get('schema_version') == OCCURRENCE_POWER_DAMAGE_VERSION
            and effect.get('source') == OCCURRENCE_POWER_DAMAGE_SOURCE):
        from ..creature_power_damage import validate_occurrence_power_snapshot

        snapshot, source = validate_occurrence_power_snapshot(item.context, item.context.get(OCCURRENCE_POWER_DAMAGE_CONTEXT))
        return {'source': source.ref, 'source_lki': snapshot}
    if effect.get('op') not in _OPERATIONS or effect.get('source') != '$source':
        return {}
    source_id = getattr(item, 'source_object_id', None) or getattr(item, 'card_object_id', None)
    if not source_id:
        return {}
    source = host.state.cards.get(source_id)
    raw = item.context.get(SOURCE_DAMAGE_CONTEXT)
    if raw is not None and not isinstance(raw, Mapping):
        raise DamageError('Damage source frame snapshot is malformed')
    snapshot = DamageSourceSnapshot.from_dict(dict(raw)) if isinstance(raw, Mapping) else None
    expected = item.context.get('source_logical_object_id') or (snapshot.logical_object_id if snapshot else None)
    if snapshot is not None and (snapshot.object_id != source_id or snapshot.logical_object_id != expected):
        raise DamageError('Damage source frame refers to another incarnation')
    current = source is not None and (expected is None or source.logical_object_id == expected)
    if current and (snapshot is None or source.zone == snapshot.zone):
        snapshot = _public_source_snapshot(host, source)
    elif snapshot is None:
        raise DamageError('Damage source last-known information is unavailable')
    return {'source': snapshot.ref, 'source_snapshot': snapshot.to_dict()}


def refresh_stack_damage_source(host, snapshot, *, sealed=False):
    """Read source facts at the damage instruction, after any paid prefix."""
    if sealed:
        return snapshot
    item = next((value for value in reversed(getattr(host.state, 'stack', ()))
                 if value.context.get('currently_resolving')), None)
    if item is None or (item.source_object_id or item.card_object_id) != snapshot.object_id:
        return snapshot
    context = dict(item.context)
    expected = context.get('source_logical_object_id') or snapshot.logical_object_id
    if expected != snapshot.logical_object_id:
        return snapshot
    context.setdefault(SOURCE_DAMAGE_CONTEXT, snapshot.to_dict())
    context['source_logical_object_id'] = expected
    frame = SimpleNamespace(source_object_id=item.source_object_id, card_object_id=item.card_object_id,
        controller=item.controller, context=context)
    bound = bound_stack_damage_source(host, {'op':'damage','source':'$source'}, frame)
    return DamageSourceSnapshot.from_dict(bound['source_snapshot']) if bound else snapshot
