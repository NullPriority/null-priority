from __future__ import annotations

"""Apply layer-7 scalar operations to a detached characteristic proposal."""

from collections.abc import Iterable

from .continuous_effect_model import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousEffectError, ContinuousEffectOrigin,
    ContinuousOperation, Layer,
)
from .recipient_modifier_model import (RecipientQuantityKind,validate_recipient_modifier,
    RECIPIENT_MODIFIER_OPERATION)
from .counter_snapshot import permanent_counter_snapshot
from .creature_subtypes import canonical_creature_subtype
from .mana_symbol_counts import colored_mana_symbol_count
from .linked_exile_characteristic_model import MODIFIER_OPERATION as LINKED_STAT_MODIFIER

type PowerToughness = tuple[int | None, int | None]

_EXPIRING_STAT_DURATIONS = frozenset((
    ContinuousEffectDuration.UNTIL_END_OF_TURN,
    ContinuousEffectDuration.UNTIL_NEXT_TURN,
    ContinuousEffectDuration.UNTIL_END_OF_NEXT_TURN,
    ContinuousEffectDuration.UNTIL_RECIPIENT_CONTROLLER_UNTAP,
    ContinuousEffectDuration.UNTIL_CONTROL_CHANGE,
    ContinuousEffectDuration.UNTIL_UNATTACHED,
    ContinuousEffectDuration.UNTIL_SOURCE_LEAVES,
    ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT,
    ContinuousEffectDuration.UNTIL_SOURCE_CONTROL_CHANGES,
    ContinuousEffectDuration.UNTIL_SOURCE_LEAVES_OR_UNTAPS,
    ContinuousEffectDuration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS,
))


def is_expiring_resolution(effect: ContinuousEffect) -> bool:
    return effect.origin is ContinuousEffectOrigin.RESOLUTION and effect.duration in _EXPIRING_STAT_DURATIONS


def has_expiring_stat_effect(effects: Iterable[ContinuousEffect]) -> bool:
    return any(effect.layer is Layer.POWER_TOUGHNESS and is_expiring_resolution(effect) for effect in effects)


def advance_stat_baseline(
    baseline: PowerToughness, operation: ContinuousOperation,
    before: PowerToughness, after: PowerToughness,
) -> PowerToughness:
    """Carry stats without expiring operations through an already applied operation."""
    op = operation.op
    if op in {"set_power_toughness", "set_power_toughness_to_mana_value"}:
        return after
    if op == "set_power":
        return after[0], baseline[1]
    if op == "set_toughness":
        return baseline[0], after[1]
    if op == "switch_power_toughness":
        return baseline[1], baseline[0]
    if op == "modify_power_toughness":
        power, toughness = operation.value
        return (
            baseline[0] + power if baseline[0] is not None else None,
            baseline[1] + toughness if baseline[1] is not None else None,
        )
    if op in {RECIPIENT_MODIFIER_OPERATION, LINKED_STAT_MODIFIER}:
        def modified(value: int | None, old: int | None, new: int | None) -> int | None:
            return value + new - old if value is not None and old is not None and new is not None else None

        return modified(baseline[0], before[0], after[0]), modified(baseline[1], before[1], after[1])
    if op == "default_creature_stats":
        return baseline
    if op == "set_linked_exile_creature_stats" and before != after:
        return after
    # A same-number linked lookup is indistinguishable from a missing linked object.
    return None, None


def recipient_quantity_amount(spec,state,context):
    if spec.kind is RecipientQuantityKind.COLORS:
        if not set(state.colors)<={'W','U','B','R','G'}:raise ContinuousEffectError('Recipient colors are malformed')
        amount=len(set(state.colors))
    elif spec.kind is RecipientQuantityKind.COUNTERS:
        if 'counters' not in context:raise ContinuousEffectError('Recipient counters are unavailable')
        amount=permanent_counter_snapshot(context['counters']).get(spec.counter,0)
    elif spec.kind is RecipientQuantityKind.MANA_SYMBOLS:
        amount=colored_mana_symbol_count(state.mana_cost,(spec.mana_color,))
    elif spec.kind is RecipientQuantityKind.CREATURE_TYPES:
        amount=len({kind for value in state.subtypes if (kind:=canonical_creature_subtype(value)) is not None})
    else:
        raise ContinuousEffectError('A shared-type quantity requires its typed battlefield snapshot')
    return min(amount,spec.maximum) if spec.maximum is not None else amount


def apply_stat_operation(state,operation,context):
    """Return false for operations belonging to another characteristic layer."""
    op=operation.op;value=operation.value
    if op=='set_power':state.power=int(value);state._unresolved_power=False;return True
    if op=='set_toughness':state.toughness=int(value);state._unresolved_toughness=False;return True
    if op=='set_power_toughness':state.power=int(value[0]);state.toughness=int(value[1]);state._unresolved_power=state._unresolved_toughness=False;return True
    if op == "set_power_toughness_to_mana_value":
        state.power = state.toughness = int(state.mana_value)
        state._unresolved_power = state._unresolved_toughness = False
        return True
    if op == "default_creature_stats":
        if any(kind.casefold() == "creature" for kind in state.card_types):
            if state.power is None and not state._unresolved_power:
                state.power = 0
            if state.toughness is None and not state._unresolved_toughness:
                state.toughness = 0
        return True
    if op=='switch_power_toughness':
        state.power,state.toughness=state.toughness,state.power
        state._unresolved_power,state._unresolved_toughness=state._unresolved_toughness,state._unresolved_power
        return True
    if op==RECIPIENT_MODIFIER_OPERATION:
        spec=validate_recipient_modifier(value)
        if spec.kind is RecipientQuantityKind.SHARED_CREATURE_TYPES:
            from .continuous_effect_model import ContinuousObjectIdentity
            from .shared_creature_type_model import shared_creature_type_count
            identity=ContinuousObjectIdentity(context.get('object_id'),context.get('logical_object_id'))
            amount=shared_creature_type_count(value['objects'],recipient=identity,creature_types=state.subtypes)
            if spec.maximum is not None:amount=min(amount,spec.maximum)
        elif spec.kind is RecipientQuantityKind.OTHER_SAME_NAME_CREATURES:
            from .continuous_effect_model import ContinuousObjectIdentity
            from .recipient_modifier_model import same_name_objects

            recipient = ContinuousObjectIdentity(context.get('object_id'), context.get('logical_object_id'))
            members = same_name_objects(value['objects'])
            names = members.get(recipient, frozenset())
            amount = sum(identity != recipient and bool(names & other) for identity, other in members.items())
        else:amount=recipient_quantity_amount(spec,state,context)
        power,toughness=value['power']*amount,value['toughness']*amount
    elif op=='modify_power_toughness':power,toughness=int(value[0]),int(value[1])
    else:return False
    if state.power is not None:state.power+=power
    if state.toughness is not None:state.toughness+=toughness
    return True
