"""Prepare detached, statically ordered continuous effects for Rust."""
from dataclasses import fields, replace
from copy import deepcopy
from functools import lru_cache
from math import isfinite

from .continuous_effect_model import (
    CONTINUOUS_DEPENDENCY_ORDER_FIELD, CONTINUOUS_DEPENDENCY_ORDER_VERSION,
    ContinuousEffect, ContinuousEffectRelation, Layer,
)
from . import continuous_effects as _layers
from .continuous_stat_operations import is_expiring_resolution
from .continuous_type_dependencies import (
    TypeEffectOrder, bind_type_applicability_dependencies, effects_with_live_type_recipient_scopes,
    retain_active_type_recipient_scopes, uses_live_type_dependencies,
)
from .native_rules import OBJECT_QUERY_PLAN_FIELDS, native, packed_object_query
from .object_predicate import ObjectQuerySpec
from .util import stable_json


_PREDICATES = {name for group in OBJECT_QUERY_PLAN_FIELDS for name in ((group,) if isinstance(group, str) else group)}
_PREDICATES.update({"owner", "controller", "excluded_controllers", "exclude_ref", "token",
                    "controlled_by_nonowner", "_serialization_version"})
_OTHER_PREDICATES = tuple((field.name, field.default) for field in fields(ObjectQuerySpec) if field.name not in _PREDICATES)
_TYPES = {None: 0, "card_types": 0, "subtypes": 1, "supertypes": 2}
_CODES = dict(getattr(native, "CONTINUOUS_LAYER_OPERATIONS", ()))


def _ascii_words(values):
    return all(type(item) is str and item.isascii() and item.isprintable() for item in values)


@lru_cache(maxsize=1)
def _vocabulary():
    from .basic_land_types import LAND_SUBTYPES
    from .continuous_effects import LANDWALK_KEYWORDS
    from .creature_subtypes import CREATURE_SUBTYPES
    from .qualified_hexproof import QUALIFIED_HEXPROOF_KEYWORDS
    from .type_subtype_vocabulary import CORRELATED_CARD_TYPE_SUBTYPES

    return native.Vocabulary({
        "correlated": {kind: set(values) for kind, values in CORRELATED_CARD_TYPE_SUBTYPES.items()},
        "creature_subtypes": set(CREATURE_SUBTYPES),
        "all_creature_subtypes_title": sorted(value.title() for value in CREATURE_SUBTYPES),
        "planeswalker_subtypes": set(CORRELATED_CARD_TYPE_SUBTYPES["planeswalker"]),
        "landwalk": set(LANDWALK_KEYWORDS),
        "land_subtypes": set(LAND_SUBTYPES),
        "hexproof": set(QUALIFIED_HEXPROOF_KEYWORDS),
    })


def prepare_native_layer_vocabulary():
    """Warm the immutable layer vocabulary during verified lobby preparation."""
    if _CODES:
        _vocabulary()


def _fragment_key(fragment):
    from .ability_fragments import ability_fragment_to_dict

    return stable_json(ability_fragment_to_dict(fragment))


@lru_cache(maxsize=1024)
def _lower(effects, presorted=False):
    from .ability_fragments import StaticComponentSpec, ability_fragment_from_dict
    from .basic_land_types import BASIC_LAND_MANA
    _SUBLAYER_ORDER, _as_words = _layers._SUBLAYER_ORDER, _layers._as_words

    encoded, fragments, removals, targets = [], [], [], []
    sorts_fragments = False
    positions = {effect.effect_id: index for index, effect in enumerate(effects)} if presorted else {}
    for effect in effects:
        spec = effect.applies
        if (type(effect) is not ContinuousEffect or type(spec) is not ObjectQuerySpec
                or (not presorted and uses_live_type_dependencies(effect)) or effect.denied_keyword_grants
                or any(getattr(spec, name) != default for name, default in _OTHER_PREDICATES)):
            return None
        if (not presorted and effect.layer is Layer.TYPE and spec.types_all == ("land",)
                and spec.subtypes_any and set(spec.subtypes_any) <= BASIC_LAND_MANA.keys()):
            return None
        operations = []
        for operation in effect.operations:
            name, value = operation.op, operation.value
            opcode = _CODES.get(name)
            if opcode is None:
                return None
            field, words, power, toughness, fragment = 0, (), 0, 0, None
            if name in {"add_ability_fragment", "remove_ability_fragment"}:
                value = ability_fragment_from_dict(value)
                if name == "add_ability_fragment" and isinstance(value, StaticComponentSpec) and value.schema_version == 3:
                    value = replace(value, grant_timestamp=effect.timestamp)
                if name == "add_ability_fragment":
                    sorts_fragments = True
                    sort_key = _fragment_key(value)
                else:
                    if effect.layer is not Layer.ABILITY:
                        return None
                    removals.append(len(fragments))
                    if isinstance(value, StaticComponentSpec):
                        words = (value.semantic_key,)
                    sort_key = ""
                fragment = (sort_key, len(fragments))
                fragments.append(value)
            elif name == "set_basic_land_types":
                if effect.layer is not Layer.TYPE:
                    return None
                words = tuple(value)
            elif name == "set_creature_subtype":
                words = (value.title(),)
            elif name == "set_creature_subtypes":
                words = tuple(subtype.title() for subtype in value)
            elif name == "set_creature_subtype_set":
                words = (value,)
            elif name in {"remove_creature_card_type", "remove_planeswalker_card_type"}:
                if effect.layer is not Layer.TYPE:
                    return None
            elif name in {"set_types", "add_types", "remove_types"}:
                field = _TYPES.get(operation.field)
                if field is None:
                    return None
                words = tuple(_as_words(value))
            elif name in {"set_colors", "add_colors", "remove_colors", "remove_all_colors"}:
                field = 3
                words = tuple(word.upper() for word in _as_words(value))
            elif name in {"add_ability", "remove_ability", "prohibit_ability"}:
                words = (str(value),)
                # The Python owner includes the special legendary-banding removal.
                if name != "add_ability" and words[0].casefold() in {"banding", "reconfigure"}:
                    return None
            elif name == "remove_all_abilities":
                if effect.layer is not Layer.ABILITY:
                    return None
            elif name in {"set_controller", "set_name"}:
                words = (value,)
            elif name == "replace_text":
                if effect.layer is not Layer.TEXT:
                    return None
                # The native literal editor cannot preserve names or edit type lines.
                if _layers._text_domain(value["from"], value["to"]) is not None:
                    return None
                words = (value["from"], value["to"])
            elif name == "set_power":
                power = int(value)
            elif name == "set_toughness":
                toughness = int(value)
            elif name in {"set_power_toughness", "modify_power_toughness"}:
                power, toughness = map(int, value)
            elif name in {"add_creature_for_enchantment_threshold", "set_power_toughness_to_mana_value"}:
                if not presorted:
                    return None
            elif name not in {"switch_power_toughness", "default_creature_stats", "remove_landwalk_abilities"}:
                return None
            if not _ascii_words(words):
                return None
            operations.append((opcode, field, words, power, toughness, fragment))
        plan = packed_object_query(spec)
        encoded.append({
            "order": (int(effect.layer), _SUBLAYER_ORDER.get((effect.layer, effect.sublayer), 0),
                      effect.characteristic_defining, effect.timestamp, effect.effect_id, effect.depends_on),
            "plan": plan, "owner": spec.owner, "controller": spec.controller,
            "excluded_controllers": spec.excluded_controllers, "reference_excluded": spec.exclude_ref,
            "token": spec.token, "controlled_by_nonowner": spec.controlled_by_nonowner,
            "recipient_anchor": positions.get(effect.recipient_scope_anchor),
            "operations": operations, "source_absent": False, "temporary": is_expiring_resolution(effect),
        })
        related = effect.related_object
        related_key = None if related is None else (related.object_id, related.logical_object_id)
        targets.append((effect.relation is not ContinuousEffectRelation.NONE, related_key, tuple(
            (identity.object_id, identity.logical_object_id) for identity in effect.locked_objects
        )))
    planned_removals = tuple(
        (target, tuple(index for index, value in enumerate(fragments) if value == fragments[target]))
        for target in removals
    )
    return native.LayerProgram(encoded, presorted, targets), tuple(fragments), planned_removals, sorts_fragments


def _pack_layer_input(base, context, added, removals, sorts_fragments):
    mana = int(base.mana_value)
    categories = base.card_types, base.subtypes, base.supertypes, base.colors
    statistics = (base.power, base.toughness), mana if -(2**63) <= mana < 2**63 else None
    available = base.ability_fragments
    fragments = available, None
    if added:
        offset = len(added)
        removed = {}
        for target, planned in removals:
            matches = list(planned)
            matches.extend(index for index, value in enumerate(available, offset) if value == added[target])
            removed[target] = matches
        fragments = (
            [(_fragment_key(fragment) if sorts_fragments else "", index)
             for index, fragment in enumerate(available, offset)],
            removed,
        )
        available = added + tuple(available)
    identity = base.controller, base.name, base.text, base.executable_text, base.abilities
    layer_input = categories, statistics, fragments, identity, context
    return layer_input, available


def evaluate_battlefield_fragment_batch(host, effects, candidates):
    """Apply one closed ability-layer program to several independent source snapshots."""
    from .ability_fragments import canonical_ability_fragments
    from .characteristic_evaluation import _base_characteristic_state, _card_characteristic_query_context
    from .continuous_effect_model import ContinuousEffectDuration

    present = tuple(effect for effect in effects
                    if effect.duration is not ContinuousEffectDuration.WHILE_SOURCE_PRESENT or effect.source_present)
    if not present:
        return {}
    try:
        prepared = _lower(present)
    except (TypeError, ValueError, OverflowError, UnicodeError):
        return {}
    if prepared is None:
        return {}
    program, added, removals, sorts_fragments = prepared
    rows = []
    source_fragments = {}
    for source, base in candidates:
        try:
            state = _base_characteristic_state(source, base, resolve_undefined_stats=False)
            if not isfinite(state.mana_value):
                continue
            context = _card_characteristic_query_context(
                source, enchanted=False, equipped=False, modified=False, ignore_face_down=False,
            )
            layer_input, fragments = _pack_layer_input(state, context, added, removals, sorts_fragments)
            source_fragments[source.object_id] = fragments
            rows.append((layer_input, source.object_id, source.logical_object_id))
        except (TypeError, ValueError, OverflowError, UnicodeError):
            continue
    if len(rows) < 2:
        return {}
    try:
        results = native.scoped_layer_fragment_batch(
            rows, program, _vocabulary(), getattr(host.state, "continuous_dependency_order_version", None) is None,
        )
    except (TypeError, ValueError, OverflowError, UnicodeError):
        return {}
    return {
        row[1]: canonical_ability_fragments(source_fragments[row[1]][index] for index in indices)
        for row, indices in zip(rows, results, strict=True) if indices is not None
    }


def _evaluate_prepared(
    base, present, context, inapplicable, *, track_temporary_pt, fixed_cycles=None, prepared=None,
    _retain_activated_models=False,
):
    """Return a complete detached evaluation or let the Python owner continue."""
    if not present:
        return None
    CharacteristicState = _layers.CharacteristicState
    ContinuousEvaluation = _layers.ContinuousEvaluation

    if (not _CODES or type(base) is not CharacteristicState
            or type(base.mana_value) not in (int, float)
            or (type(base.mana_value) is float and not isfinite(base.mana_value))):
        return None
    try:
        if prepared is None:
            prepared = _lower(tuple(present), fixed_cycles is not None)
        if prepared is None:
            return None
        program, added, removals, sorts_fragments = prepared
        key = (str(context.get("object_id") or ""), str(context.get("logical_object_id") or ""))
        if any(value != value.strip() for value in key):
            return None
        layer_input, available = _pack_layer_input(base, context, added, removals, sorts_fragments)
        legacy = context.get(CONTINUOUS_DEPENDENCY_ORDER_FIELD, CONTINUOUS_DEPENDENCY_ORDER_VERSION) is None
        result, _ = native.evaluate_scoped_layers(
            layer_input, program, key, _vocabulary(), legacy, track_temporary_pt,
            immutable_output=True, effect_ids=True,
        )
    except (TypeError, ValueError, OverflowError, UnicodeError):
        return None
    if result is None:
        return None
    categories, pt, indices, (used, skipped, cycles), power, temporary, details, _ = result
    types, subtypes, supertypes, colors = map(set, categories)
    # The wire carries base power only. Recover its partner using the native
    # applied order and the shared scalar setter owner, without rerunning queries.
    # CR 208.5. Animation alone may expose an undefined axis even
    # without a 7c modifier. Retry before committing any native state
    # so Python's default_creature_stats also owns this base snapshot.
    if None in pt and any(kind.casefold() == "creature" for kind in types):
        return None
    toughness = pt[1]
    if any(effect.sublayer in {"7c", "7d"} for effect in present):
        from .continuous_stat_operations import apply_stat_operation

        before = CharacteristicState(base.name, card_types=types, mana_value=base.mana_value,
                                     power=base.power, toughness=base.toughness)
        setters = {effect.effect_id: effect for effect in present if effect.sublayer in {"7a", "7b"}}
        for key in used:
            if key in setters:
                for operation in setters[key].operations:
                    if not apply_stat_operation(before, operation, context):
                        return None
        # Unset creature axes require defaulting before arithmetic. Retry on
        # the canonical operation path while the input is still untouched.
        if None in (before.power, before.toughness) and any(kind.casefold() == "creature" for kind in types):
            return None
        if power != before.power:
            return None
        toughness = before.toughness
    name, controller, text, executable_text, abilities, prohibited, cleared, clear_intrinsic, removed_keys = details
    is_land = any(value.casefold() == "land" for value in categories[0])
    if is_land and (clear_intrinsic or removed_keys):
        return None
    existing = base.activated_abilities
    if cleared:
        existing = []
    elif removed_keys:
        existing = [ability for ability in existing if ability.builtin_semantic_key not in removed_keys]
    intrinsic = _layers.intrinsic_land_mana_abilities(types, subtypes, existing_abilities=existing) if is_land else ()
    base.card_types, base.subtypes, base.supertypes, base.colors = types, subtypes, supertypes, colors
    base.power, base.toughness = pt
    base.ability_fragments = [available[index] for index in indices]
    base.name, base.controller, base.text, base.executable_text = name, controller, text, executable_text
    base.abilities = list(abilities)
    base.prohibited_keywords.clear()
    base.prohibited_keywords.update(prohibited)
    base._intrinsic_mana_abilities = intrinsic
    if existing is not base.activated_abilities or intrinsic:
        base.activated_abilities[:] = [*existing, *intrinsic]
    return ContinuousEvaluation(
        characteristics=_layers._stat_snapshot(
            base.snapshot(
                _ordered_categories=categories, _ordered_prohibited=prohibited,
                _retain_activated_models=_retain_activated_models,
            ), present, used,
        ),
        applied_effects=used,
        dependency_cycles=tuple(fixed_cycles) if fixed_cycles is not None else cycles,
        inapplicable_effects=tuple(inapplicable) + skipped,
        base_power=power,
        base_toughness=toughness,
        temporary_pt=temporary,
    )


def evaluate_static_layers(
    base, present, context, inapplicable, *, track_temporary_pt, type_order=None, _retain_activated_models=False,
):
    from .continuous_type_dependencies import reads_live_stats

    if any(reads_live_stats(effect.applies) for effect in present):
        return None
    if type_order is not None:
        if type(type_order) is not TypeEffectOrder or any(effect.layer is Layer.COPY for effect in present):
            return None
        return _evaluate_fixed_type_order(
            base, present, context, inapplicable, track_temporary_pt, type_order, _retain_activated_models,
        )
    if not any(effect.layer is Layer.COPY for effect in present):
        return _evaluate_prepared(
            base, present, context, inapplicable, track_temporary_pt=track_temporary_pt,
            _retain_activated_models=_retain_activated_models,
        )
    from .continuous_effects import CharacteristicState, ContinuousEvaluation, evaluate_continuous_effects

    if type(base) is not CharacteristicState or not _CODES:
        return None
    prefix = tuple(effect for effect in present if effect.layer is Layer.COPY)
    tail = tuple(effect for effect in present if effect.layer is not Layer.COPY)
    if (not tail or any(uses_live_type_dependencies(effect) for effect in present)
            or len({effect.effect_id for effect in present}) != len(present)):
        return None
    try:
        prepared = _lower(tail)
        if prepared is None:
            return None
    except (TypeError, ValueError, OverflowError, UnicodeError):
        return None

    # The copy owner binds incarnation-specific fragments before later layers.
    # Run it on a private proposal so an unsupported tail can use the original input.
    work = deepcopy(base)
    copied = evaluate_continuous_effects(work, prefix, context=context)
    previous = work._intrinsic_mana_abilities
    work.activated_abilities[:] = [
        ability for ability in work.activated_abilities if not any(ability is item for item in previous)
    ]
    work._intrinsic_mana_abilities = ()
    remaining = _evaluate_prepared(
        work, tail, context, (), track_temporary_pt=track_temporary_pt, prepared=prepared,
        _retain_activated_models=_retain_activated_models,
    )
    if remaining is None:
        return None
    temporary = remaining.temporary_pt
    if temporary is not None and any(
        effect.effect_id in copied.applied_effects and is_expiring_resolution(effect) for effect in prefix
    ):
        temporary = (None, None)
    for field in fields(base):
        setattr(base, field.name, getattr(work, field.name))
    return ContinuousEvaluation(
        characteristics=remaining.characteristics,
        applied_effects=copied.applied_effects + remaining.applied_effects,
        dependency_cycles=copied.dependency_cycles + remaining.dependency_cycles,
        inapplicable_effects=tuple(inapplicable) + copied.inapplicable_effects + remaining.inapplicable_effects,
        base_power=remaining.base_power,
        base_toughness=remaining.base_toughness,
        temporary_pt=temporary,
    )


def _evaluate_fixed_type_order(
    base, present, context, inapplicable, track_temporary_pt, type_order, _retain_activated_models,
):
    from .continuous_effects import _validate_recipient_scope_plan, order_continuous_effects

    present = retain_active_type_recipient_scopes(present, type_order)
    ordered, cycles = order_continuous_effects(
        bind_type_applicability_dependencies(present, base, context),
        dependency_order_version=context.get(CONTINUOUS_DEPENDENCY_ORDER_FIELD, CONTINUOUS_DEPENDENCY_ORDER_VERSION),
    )
    _validate_recipient_scope_plan(present)
    prepared = tuple(effects_with_live_type_recipient_scopes(ordered, present, base, context, cycles, type_order))
    return _evaluate_prepared(
        base, prepared, context, inapplicable, track_temporary_pt=track_temporary_pt, fixed_cycles=cycles,
        _retain_activated_models=_retain_activated_models,
    )
