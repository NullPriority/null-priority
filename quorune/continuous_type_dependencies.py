from __future__ import annotations

"""CR 613.8 applicability dependencies for represented type changes."""

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, replace
from itertools import groupby
from .continuous_effect_model import ContinuousEffectDuration, ContinuousEffectOrigin, Layer
from .basic_land_types import BASIC_LAND_MANA
from .object_predicate import ObjectQuerySpec


CREATURE_SUBTYPE_BATTLEFIELD_QUERY = ObjectQuerySpec(
    zones=("battlefield",), types_any=("creature", "kindred"),
)


def _locked_creature_subtype_scope(effect):
    return (
        effect.layer is Layer.TYPE
        and effect.origin is ContinuousEffectOrigin.RESOLUTION
        and effect.duration is ContinuousEffectDuration.ZONE_OBJECT
        and bool(effect.locked_objects)
        and effect.applies in (
            CREATURE_SUBTYPE_BATTLEFIELD_QUERY,
            ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        )
        and len(effect.operations) == 1
        and effect.operations[0].op == "add_types" and effect.operations[0].field == "subtypes"
    )


def uses_live_type_dependencies(effect):
    return effect.recipient_scope_anchor is not None or _locked_creature_subtype_scope(effect)


def bind_type_applicability_dependencies(effects, base, context, live_layer=None):
    """Bind a current layer's edges, retaining historical land-only snapshot semantics."""
    if live_layer is not None:
        remaining = {effect.effect_id: effect for effect in effects}
        if any(effect.layer is not live_layer for effect in remaining.values()):
            raise ValueError("Live dependency probes require one layer")
        current = _current_type_dependencies(remaining, base, context)
        return tuple(
            replace(effect, depends_on=tuple(sorted(current[key])))
            for key, effect in remaining.items()
        )

    from .continuous_effects import _matches,_apply_operation
    values=tuple(effects);result=[]
    from .continuous_effects import _recipient_identity_matches
    for effect in values:
        if (effect.layer is not Layer.TYPE or effect.applies.types_all!=('land',) or not effect.applies.subtypes_any
                or not set(effect.applies.subtypes_any)<=set(BASIC_LAND_MANA)):
            result.append(effect);continue
        original=_matches(effect.applies,base,context);dependencies=set(effect.depends_on)
        for candidate in values:
            if candidate.effect_id==effect.effect_id or candidate.layer is not Layer.TYPE or candidate.sublayer!=effect.sublayer:
                continue
            if effect.characteristic_defining != candidate.characteristic_defining:
                continue
            if not any(op.op in {'set_basic_land_types','set_types','add_types','remove_types'} for op in candidate.operations):continue
            if not _recipient_identity_matches(candidate, context) or not _matches(candidate.applies,base,context):continue
            changed=deepcopy(base)
            for operation in candidate.operations:_apply_operation(changed,operation,context)
            if _matches(effect.applies,changed,context)!=original:dependencies.add(candidate.effect_id)
        result.append(replace(effect,depends_on=tuple(sorted(dependencies))))
    return tuple(result)

def _type_effect_matches_object(effect, base, context, memberships=None):
    from .continuous_effects import _matches

    from .continuous_effects import _recipient_identity_matches

    if not _recipient_identity_matches(effect, context):
        return False
    if effect.layer is Layer.POWER_TOUGHNESS or effect.recipient_scope_anchor not in (None, effect.effect_id):
        from .continuous_effects import _matches_effect_recipient

        return _matches_effect_recipient(effect, base, context, dict(memberships or {}))
    return _matches(effect.applies, base, context)


def _has_subtype_result(operation):
    return (operation.op in {"set_basic_land_types", "set_creature_subtype", "set_creature_subtypes",
                             "set_creature_subtype_set", "set_linked_exile_creature_subtypes"}
            or operation.op in {"set_types", "add_types"} and operation.field == "subtypes")


def _subtype_grants(effect, state):
    """Compare the applicable instructions, including earlier operations in this effect."""
    from .continuous_effects import _as_words, _apply_operation
    from .type_subtype_vocabulary import correlated_subtypes

    results = []
    for index, operation in enumerate(effect.operations):
        if not _has_subtype_result(operation):
            continue
        current = state
        if index:
            current = deepcopy(state)
            for prior in effect.operations[:index]:
                if (prior.op in {"remove_planeswalker_card_type", "remove_creature_card_type",
                                 "add_creature_for_enchantment_threshold"}
                        or prior.op in {"add_types", "set_types", "remove_types"}
                        and prior.field in {None, "card_types"}):
                    _apply_operation(current, prior, {})
        kinds = {kind.casefold() for kind in current.card_types}
        if operation.op == "set_basic_land_types":
            results.append("land" in kinds)
        elif operation.field == "subtypes":
            results.append(correlated_subtypes(_as_words(operation.value), kinds))
        else:
            results.append(bool(kinds.intersection({"creature", "kindred"})))
    return tuple(results)


def _current_type_dependencies(remaining, base, context, enabled=None, *, memberships=None):
    from .continuous_effects import _apply_operation, _recipient_operations

    matches = {key: (enabled is None or key in enabled) and _type_effect_matches_object(effect, base, context, memberships)
               for key, effect in remaining.items()}
    dependencies = {key: set(effect.depends_on).intersection(remaining) for key, effect in remaining.items()}
    for earlier_id, earlier in remaining.items():
        if not matches[earlier_id]:
            continue
        if earlier.layer is Layer.TEXT and any(op.op == "transfer_text" for op in earlier.operations):
            continue
        preview = deepcopy(base)
        for operation in _recipient_operations(earlier, context):
            _apply_operation(preview, operation, context, effect_timestamp=earlier.timestamp)
        for later_id, later in remaining.items():
            if (earlier_id != later_id and earlier.characteristic_defining == later.characteristic_defining
                    and earlier.layer == later.layer and earlier.sublayer == later.sublayer
                    and (enabled is None or later_id in enabled)):
                if (_type_effect_matches_object(later, preview, context, memberships) != matches[later_id]
                        or matches[later_id] and later.layer is Layer.TYPE
                        and base.card_types != preview.card_types
                        and _subtype_grants(later, base) != _subtype_grants(later, preview)):
                    dependencies[later_id].add(earlier_id)
    return dependencies


def live_dependency_effect_order(effects, dependencies_for, cycles):
    """Use only the first native choice. Later edges can change after the yield."""
    from .continuous_effects import _order_layer_rows
    from .continuous_effect_model import ContinuousEffectError

    effects = tuple(effects)
    remaining = {effect.effect_id: effect for effect in effects}
    if len(remaining) != len(effects):
        raise ContinuousEffectError("Live dependency identifiers must be unique")
    ignored = set()
    while remaining:
        dependencies = dependencies_for(remaining)
        group = tuple(remaining.values())
        # This is one layer/sublayer, including when the caller supplies
        # activation grants instead of ContinuousEffect descriptors.
        rows = [
            (0, 0, effect.characteristic_defining, effect.timestamp, key,
             tuple(peer for peer in dependencies[key]
                   if peer in remaining and (key, peer) not in ignored))
            for key, effect in remaining.items()
        ]
        ordered, loops = _order_layer_rows(group, rows)
        first = ordered[0].effect_id
        if loops and first in loops[0]:
            cycle = loops[0]
            cycles.append(cycle)
            ignored.update((key, peer) for key in cycle for peer in cycle)
        yield remaining.pop(first)


def reads_live_stats(query):
    return query.numeric_characteristic is not None or any(map(reads_live_stats, query.any_of))


def live_scope_layers(effects, context, board_order):
    """Select local plans needing scope probes at the actual layer boundary."""
    from .continuous_effect_model import CONTINUOUS_DEPENDENCY_ORDER_FIELD, CONTINUOUS_DEPENDENCY_ORDER_VERSION

    if context.get(CONTINUOUS_DEPENDENCY_ORDER_FIELD, CONTINUOUS_DEPENDENCY_ORDER_VERSION) is None:
        return frozenset()
    layers = set()
    if any(effect.layer is Layer.POWER_TOUGHNESS and reads_live_stats(effect.applies)
           for effect in effects):
        layers.add(Layer.POWER_TOUGHNESS)
    for layer in (Layer.COPY, Layer.CONTROL, Layer.TEXT, Layer.COLOR, Layer.TYPE, Layer.ABILITY):
        if layer is Layer.TYPE and board_order is not None:
            continue
        group = [effect for effect in effects if effect.layer is layer]
        if len(group) < 2 or (layer is Layer.TYPE and any(
                effect.recipient_scope_anchor is not None for effect in group)):
            # Layer four has its own battlefield planner. A later retained
            # grant must not suppress live queries on unrelated abilities.
            continue
        if layer is Layer.TEXT and any(
                op.op == "transfer_text" for effect in group for op in effect.operations):
            # Transfers read a visible pair in the evaluator. Probe local edits
            # between those boundaries without reading a hidden donor.
            layers.add(layer)
            continue
        for effect in group:
            query = effect.applies
            if layer is Layer.COPY:
                # Copied characteristics can enable or disable another copy.
                conditional = query != ObjectQuerySpec()
            elif layer is Layer.TEXT:
                # Printed subtype edits can enable or disable another edit.
                conditional = query.subtypes_all or query.subtypes_any or query.excluded_subtypes
            elif layer is Layer.CONTROL:
                conditional = query.controller is not None or query.excluded_controllers
            elif layer is Layer.ABILITY:
                conditional = query.keywords_all or query.keywords_none
            elif layer is Layer.COLOR:
                conditional = (query.colors_all or query.colors_any or query.colors_none
                               or query.colorless is not None or query.minimum_color_count is not None)
            else:
                conditional = (query.types_all or query.types_any or query.excluded_types
                               or query.subtypes_all or query.subtypes_any or query.excluded_subtypes
                               or query.supertypes_all or query.excluded_supertypes
                               or any(_has_subtype_result(op) for op in effect.operations))
            if conditional or query.any_of:
                layers.add(layer)
                break
    return frozenset(layers)


@dataclass(frozen=True, slots=True)
class TypeEffectOrder:
    effect_ids: tuple[str, ...]
    dependency_cycles: tuple[tuple[str, ...], ...]
    inactive_recipient_scopes: frozenset[str] = frozenset()


def _enchantment_threshold(effect):
    if effect.layer is Layer.TYPE and len(effect.operations) == 1:
        operation = effect.operations[0]
        if operation.op == "add_creature_for_enchantment_threshold":
            return operation.value
    return None


def _is_battlefield_enchantment(base, context):
    return (context.get("zone") == "battlefield" and not context.get("phased_out")
            and any(kind.casefold() == "enchantment" for kind in base.card_types))


def _controlled_enchantments(rows):
    return Counter(base.controller for base, context, _ in rows if _is_battlefield_enchantment(base, context))


def _meets_enchantment_threshold(effect, counts):
    threshold = _enchantment_threshold(effect)
    return threshold is None or counts[effect.applies.controller] >= threshold


def _enchantment_threshold_dependencies(result, remaining, rows, counts, enabled):
    from .continuous_effects import _apply_operation

    conditional = {key: effect for key, effect in remaining.items() if _enchantment_threshold(effect) is not None}
    for earlier_id in enabled:
        earlier = remaining[earlier_id]
        if not any(op.op in {"set_types","add_types","remove_types"} and op.field in {None,"card_types"}
                   for op in earlier.operations):
            continue
        updated = counts.copy()
        for base, context, local in rows:
            if earlier_id not in local or not _type_effect_matches_object(earlier, base, context):
                continue
            preview = deepcopy(base)
            for operation in earlier.operations:
                _apply_operation(preview, operation, context)
            updated[base.controller] += int(_is_battlefield_enchantment(preview, context)) - int(
                _is_battlefield_enchantment(base, context))
        for later_id, later in conditional.items():
            if (earlier_id != later_id and earlier.characteristic_defining == later.characteristic_defining
                    and earlier.sublayer == later.sublayer
                    and _meets_enchantment_threshold(later, updated) != (later_id in enabled)):
                result[later_id].add(earlier_id)


def retain_active_type_recipient_scopes(effects, board_order):
    if board_order is None:
        if any(_enchantment_threshold(effect) is not None for effect in effects):
            from .continuous_effect_model import ContinuousEffectError
            raise ContinuousEffectError("Enchantment animation requires its current battlefield type order")
        return effects
    inactive = board_order.inactive_recipient_scopes
    return tuple(effect for effect in effects if effect.recipient_scope_anchor not in inactive) if inactive else effects


def battlefield_type_effect_order(views):
    """Order type effects by their dependency on any public recipient."""
    from .continuous_effects import _apply_operation

    rows = []
    all_effects = {}
    for base, context, effects in views:
        local = {effect.effect_id: effect for effect in effects
                 if effect.layer is Layer.TYPE and (effect.source_present or effect.duration
                     is not ContinuousEffectDuration.WHILE_SOURCE_PRESENT)}
        all_effects.update(local)
        rows.append((base, context, local))
    has_threshold = any(_enchantment_threshold(effect) is not None for effect in all_effects.values())

    def dependencies_for(remaining):
        result = {key: set(effect.depends_on).intersection(remaining)
                  for key,effect in remaining.items()}
        counts = _controlled_enchantments(rows) if has_threshold else None
        enabled = (frozenset(key for key, effect in remaining.items() if _meets_enchantment_threshold(effect, counts))
                   if counts is not None else None)
        for base, context, local in rows:
            dependencies = _current_type_dependencies(
                {key: effect for key, effect in local.items() if key in remaining}, base, context, enabled,
            )
            for key, prerequisites in dependencies.items():
                result[key].update(prerequisites)
        if enabled is not None:
            _enchantment_threshold_dependencies(result, remaining, rows, counts, enabled)
        return result

    cycles = []
    ordered = []
    inactive = set()
    for effect in live_dependency_effect_order(all_effects.values(), dependencies_for, cycles):
        ordered.append(effect.effect_id)
        if (_enchantment_threshold(effect) is not None
                and not _meets_enchantment_threshold(effect, _controlled_enchantments(rows))):
            inactive.add(effect.effect_id)
            continue
        for base, context, local in rows:
            if effect.effect_id in local and _type_effect_matches_object(effect, base, context):
                for operation in effect.operations:
                    _apply_operation(base, operation, context)
    return TypeEffectOrder(tuple(ordered), tuple(cycles), frozenset(inactive))


def effects_with_live_type_recipient_scopes(
    ordered, present, base, context, cycles, board_order=None, *, live_layers=frozenset(), memberships=None,
):
    """Retain the existing order except where a new grouped recipient can participate."""
    from .continuous_effects import _matches

    if not live_layers and not any(uses_live_type_dependencies(effect) for effect in present):
        yield from ordered
        return
    for layer, grouped in groupby(ordered, key=lambda effect: effect.layer):
        group = tuple(grouped)
        if layer in live_layers:
            # Only declared edges survive from the preliminary static plan.
            ids = {effect.effect_id for effect in group}
            cycles[:] = [cycle for cycle in cycles if not ids.issuperset(cycle)]

            def current_edges(remaining):
                if layer in (Layer.ABILITY, Layer.POWER_TOUGHNESS):
                    deps = _current_type_dependencies(remaining, base, context, memberships=memberships)
                    if layer is Layer.ABILITY:
                        # CR 613.8a: preserve board-wide negative-keyword dependencies
                        # (e.g., Chaosphere + Humility on a creature without flying).
                        from .continuous_effects import _ability_presence_dependency_ids

                        group_values = tuple(remaining.values())
                        for key, effect in remaining.items():
                            if effect.applies.keywords_all or effect.applies.keywords_none:
                                deps[key].update(_ability_presence_dependency_ids(effect, group_values))
                    return deps
                bound = bind_type_applicability_dependencies(remaining.values(), base, context, layer)
                return {effect.effect_id: set(effect.depends_on) for effect in bound}

            # Preserve the native sublayer order. No dependency can move
            # a face-down mask ahead of a copy, even for an older mask.
            stages = dict.fromkeys(effect.sublayer for effect in group)
            for stage in stages:
                if layer is Layer.POWER_TOUGHNESS and stage in {"7c", "7d"}:
                    # Probe the same defaulted stats the consumer will see.
                    from .continuous_effects import _apply_operation, ContinuousOperation

                    _apply_operation(base, ContinuousOperation("default_creature_stats"), context)
                yield from live_dependency_effect_order(
                    (effect for effect in present
                     if effect.layer is layer and effect.sublayer == stage),
                    current_edges, cycles,
                )
            continue
        if layer is Layer.TYPE and board_order is not None:
            by_id = {effect.effect_id: effect for effect in group}
            cycles[:] = [cycle for cycle in cycles if not set(cycle).issubset(by_id)]
            cycles.extend(cycle for cycle in board_order.dependency_cycles if set(cycle).intersection(by_id))
            for key in board_order.effect_ids:
                if key in by_id:
                    yield by_id.pop(key)
            yield from by_id.values()
            continue
        if layer is not Layer.TYPE or not any(
            (effect.recipient_scope_anchor is not None
             and _matches(replace(effect.applies, types_all=()), base, context))
            or (_locked_creature_subtype_scope(effect)
                and _type_effect_matches_object(
                    replace(effect, applies=replace(effect.applies, types_any=(), types_all=())), base, context,
                ))
            for effect in group
        ):
            yield from group
            continue
        # Discard dependencies inferred by the historical one-pass type helper.
        type_ids = {effect.effect_id for effect in group}
        cycles[:] = [cycle for cycle in cycles if not set(cycle).issubset(type_ids)]
        yield from live_dependency_effect_order(
            tuple(effect for effect in present if effect.layer is Layer.TYPE),
            lambda remaining: _current_type_dependencies(remaining, base, context), cycles,
        )
