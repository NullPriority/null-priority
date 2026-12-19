"""Interest checks for registered observers and read-only counter discovery."""
from dataclasses import dataclass
from functools import lru_cache
from inspect import getattr_static
from types import MethodType

from .ability_fragments import (
    CopiableProgramSourceSpec, CopiableStaticInstanceSpec, GrantedTriggeredAbilitySpec,
    StaticComponentScopeSpec, StaticComponentSpec,
    ability_fragment_from_dict, canonical_ability_fragments,
)
from .characteristic_fragments import (
    DynamicPowerToughnessSpec, QueryCharacteristicModifierSpec, QueryPowerToughnessDefinitionSpec,
)
from .characteristic_read_frames import (
    memoized_characteristic_read, read_compiled_characteristics, read_pinned_state_interest,
)
from .activation_usage import _ACTIVATED_FIELD
from .copiable_program_source import COPIABLE_ORACLE_FIELD
from .continuous_effect_model import ContinuousEffect, ContinuousOperation
from .continuous_effect_state import active_resolution_effects
from .entry_copy import copiable_oracle_id
from .loyalty_usage import LOYALTY_TURN_MARKER_FIELD
from .model import CardInstance
from .native_rules import native
from .semantics import SemanticProgram, SemanticRegistry, has_stock_slots
from .state_trigger_model import STATE_TRIGGER_EVENT


_STANDARD_ORACLE_CANDIDATES = SemanticRegistry._oracle_candidates
_LOYALTY_HISTORY_FIELDS = frozenset({"loyalty_initialized", LOYALTY_TURN_MARKER_FIELD})
_TAP_PROOF_CARD_FIELDS = (
    "zone", "object_kind", "oracle_id", "is_token", "face_down", "phased_out",
    "active_face", "shared_type_doors", "permanent_composition", "attached_to",
    "suspected_at", "annotations", "counters", "attachments", "temporary_keywords",
)


def registered_trigger_events(registry):
    """Read the declared event inventory, retaining discovery if it is uncertain."""
    from .rules.event_subscriptions import FixedEventSubscriptionSet

    events = set()
    try:
        for program in registry.programs():
            subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
            if subscriptions is None:
                events.add(program.event.removesuffix(".self"))
            else:
                events.update(sub.event.removesuffix(".self") for sub in subscriptions.subscriptions)
    except (AttributeError, TypeError, ValueError, KeyError):
        return None
    return frozenset(events)


def counter_observer_registry(host):
    """Return the registry only for the standard current-source read path."""
    registry = getattr(host, "semantics", None)
    if type(registry) is not SemanticRegistry or registry.runtime_handler_compatibility_enabled:
        return None
    from .characteristic_evaluation_host import _STANDARD_EFFECTIVE_CARD_DATA, _STANDARD_EFFECTIVE_CARD_EVALUATION
    from .semantics import _STANDARD_ORACLE_READ

    owners = (
        (getattr(host, "_effective_card_data", None), _STANDARD_EFFECTIVE_CARD_DATA),
        (getattr(host, "_effective_card_evaluation", None), _STANDARD_EFFECTIVE_CARD_EVALUATION),
        (registry.programs_for_oracle, _STANDARD_ORACLE_READ),
        (registry._oracle_candidates, _STANDARD_ORACLE_CANDIDATES),
    )
    if all(type(method) is MethodType and method.__func__ is standard for method, standard in owners):
        return registry
    return None


def quiet_counter_observer_key(registry, source, characteristics):
    """Identify an unchanged plain source with no copiable or granted ability data."""
    if (type(source) is not CardInstance or type(source.zone) is not str or source.zone != "battlefield"
            or type(source.object_kind) is not str or source.object_kind != "card"
            or type(source.object_id) is not str or type(source.oracle_id) is not str
            or type(source.zone_change_counter) is not int or source.face_down is not False
            or source.phased_out is not False
            or source.active_face is not None or source.shared_type_doors is not None
            or source.permanent_composition is not None or type(source.annotations) is not dict
            or source.annotations or type(characteristics) is not dict
            or COPIABLE_ORACLE_FIELD in characteristics):
        return None
    fragments = characteristics.get("ability_fragments", ())
    if (type(fragments) is list or type(fragments) is tuple) and not fragments:
        return source.logical_object_id, id(characteristics), registry._oracle_lookup_identity
    return None


@dataclass(frozen=True, slots=True)
class _StateObserverInterest:
    interest: object

    def __deepcopy__(self, memo):
        return self


def _fragment_requires_read(fragment):
    if isinstance(fragment, GrantedTriggeredAbilitySpec):
        return fragment.event.removesuffix(".self") == STATE_TRIGGER_EVENT
    return isinstance(fragment, (
        CopiableStaticInstanceSpec, CopiableProgramSourceSpec, DynamicPowerToughnessSpec,
        QueryCharacteristicModifierSpec, QueryPowerToughnessDefinitionSpec,
    ))


@lru_cache(maxsize=512)
def _effect_requires_read(effect):
    for operation in effect.operations:
        if operation.op in {"copy_values", "face_down"}:
            return True
        if operation.op == "add_ability_fragment" and _fragment_requires_read(ability_fragment_from_dict(operation.value)):
            return True
    return False


def _program_interest(registry):
    from .trigger_discovery import _selected_event_subscription

    interested = []
    for program in registry.programs():
        if program.active_zone != "battlefield" or program.provenance.get("granted_only"):
            continue
        try:
            if (program.trust_level == "unresolved" or not isinstance(program.event, str)
                    or _selected_event_subscription(program, STATE_TRIGGER_EVENT)[0]):
                interested.append(program.oracle_id)
        except (TypeError, ValueError, KeyError):
            interested.append(program.oracle_id)
    return native.ProgramInterest(interested)


def _ambient_observer_effects(host):
    keys = host._effective_static_component_key_map()
    return host._battlefield_program_characteristic_effects(
        maximum_layer=None, enforce_static_components=True, keys=keys,
    )


def _ambient_requires_read(host):
    return any(_effect_requires_read(effect) for effect in _ambient_observer_effects(host))


def _stock_state_catalog_reader(host):
    from .characteristic_evaluation_host import _stock_printed_fragment_catalog_is_empty, _uses_stock_static_catalog

    if getattr(native, "stock_static_catalog_is_empty", None) is not None and _uses_stock_static_catalog(host):
        return _stock_printed_fragment_catalog_is_empty
    return None


def _stock_tap_observer_readers(host, registry):
    from .engine import _STOCK_LIVE_OBSERVER_READERS
    from .semantics import (
        _STANDARD_ORACLE_READ, _STANDARD_ORACLE_READ_CODE, _STOCK_NATIVE_ORACLE_SELECTOR,
        _uses_stock_candidate_reader,
    )

    if (type(registry) is not SemanticRegistry
            or SemanticRegistry.__getattribute__ is not object.__getattribute__
            or registry.runtime_handler_compatibility_enabled
            or SemanticProgram.__getattribute__ is not object.__getattribute__
            or type(registry._programs) is not dict
            or not all(type(program) is SemanticProgram for program in registry._programs.values())
            or not has_stock_slots(SemanticProgram, vars(SemanticProgram), (
                "oracle_id", "active_zone", "event", "event_condition", "trust_level", "provenance",
            ))
            or not has_stock_slots(CardInstance, vars(CardInstance), _TAP_PROOF_CARD_FIELDS)):
        return False
    return (
        all(getattr_static(host, name, None) is reader and reader.__code__ is code
            for name, reader, code in _STOCK_LIVE_OBSERVER_READERS)
        and getattr_static(registry, "programs_for_oracle", None) is _STANDARD_ORACLE_READ
        and _STANDARD_ORACLE_READ.__code__ is _STANDARD_ORACLE_READ_CODE
        and getattr_static(registry, "_oracle_candidates", None) is _STANDARD_ORACLE_CANDIDATES
        and _uses_stock_candidate_reader(registry, registry._oracle_candidates)
        and native.select_oracle_programs is _STOCK_NATIVE_ORACLE_SELECTOR
    )


_PASSIVE_OBSERVER_OPERATIONS = frozenset({
    "set_colors", "add_colors", "remove_colors", "remove_all_colors", "modify_power_toughness", "set_power_toughness",
})


def _can_supply_observer(effect, event):
    if type(effect) is not ContinuousEffect:
        return True
    for operation in effect.operations:
        if type(operation) is not ContinuousOperation:
            return True
        if operation.op in _PASSIVE_OBSERVER_OPERATIONS:
            continue
        if operation.op != "add_ability_fragment":
            return True
        fragment = ability_fragment_from_dict(operation.value)
        if type(fragment) is not GrantedTriggeredAbilitySpec or fragment.event.removesuffix(".self") == event:
            return True
    return False


def resolution_observers_possible(host, event):
    effects = getattr(getattr(host, "state", None), "continuous_effects", ())
    try:
        return any(_can_supply_observer(effect, event) for effect in (effects or ()))
    except (AttributeError, KeyError, TypeError, ValueError):
        return True


def _tap_ambient_effects_present(host):
    from .ring_state import current_ring_rule_views

    return bool(current_ring_rule_views(host) or _ambient_observer_effects(host))


def _plain_tap_printed_programs(registry, source, event):
    from .replacement.immutable import FrozenMap
    from .rules.event_subscriptions import FixedEventSubscriptionSet

    for program in registry.programs_for_oracle(source.oracle_id, active_zone=source.zone):
        if (type(program) is not SemanticProgram or type(program.event) is not str
                or type(program.trust_level) is not str or program.trust_level == "unresolved"
                or type(program.provenance) is not dict
                or any(type(key) is not str for key in program.provenance)):
            return False
        condition = program.event_condition
        if condition is not None and (type(condition) not in (dict, FrozenMap)
                                      or any(type(key) is not str for key in condition)):
            return False
        subscriptions = FixedEventSubscriptionSet.from_condition(condition)
        events = (program.event,) if subscriptions is None else (sub.event for sub in subscriptions.subscriptions)
        if any(declared.removesuffix(".self") == event for declared in events):
            return False
    return True


def _benign_tap_annotations(annotations):
    if type(annotations) is not dict:
        return False
    if not annotations:
        return True
    if len(annotations) != 1 or _ACTIVATED_FIELD not in annotations:
        return False
    marker = annotations[_ACTIVATED_FIELD]
    return (
        type(marker) is list and len(marker) == 2
        and type(marker[0]) is str and bool(marker[0])
        and type(marker[1]) is int and marker[1] >= 0
    )


def _plain_tap_battlefield_source(source):
    return (
        type(source.zone) is str and source.zone == "battlefield"
        and type(source.object_kind) is str and source.object_kind == "card"
        and type(source.oracle_id) is str and source.is_token is False
        and source.face_down is False and source.phased_out is False
        and source.active_face is None and source.shared_type_doors is None
        and source.permanent_composition is None and source.attached_to is None
        and source.suspected_at is None and _benign_tap_annotations(source.annotations)
        and type(source.counters) is dict and not source.counters
        and type(source.attachments) is list and not source.attachments
        and type(source.temporary_keywords) is list and not source.temporary_keywords
    )


def can_skip_plain_live_observer(host, source, event):
    """Prove one plain battlefield source has no printed or granted observer."""
    from .engine import _uses_stock_live_observer_host

    if not _uses_stock_live_observer_host(host):
        return False
    if (native is None or type(source) is not CardInstance
            or CardInstance.__getattribute__ is not object.__getattribute__):
        return False
    if not _plain_tap_battlefield_source(source) or host.state.continuous_effects:
        return False
    registry = host.semantics
    if not memoized_characteristic_read(
        host, ("tap-standard-observer-readers", id(registry)), lambda: _stock_tap_observer_readers(host, registry),
    ):
        return False
    try:
        if memoized_characteristic_read(
            host, ("tap-observer-ambient", registry._oracle_lookup_identity),
            lambda: _tap_ambient_effects_present(host), immutable=True,
        ) or not _plain_tap_printed_programs(registry, source, event):
            return False
        base = host._read_live_compiled_base(source)
        if type(base) is not dict or COPIABLE_ORACLE_FIELD in base:
            return False
        raw = base.get("ability_fragments", ())
        if type(raw) not in (list, tuple) or not all(
            type(fragment) in (StaticComponentSpec, StaticComponentScopeSpec)
            for fragment in canonical_ability_fragments(raw)
        ):
            return False
        # Reconfirm the source after compiled and registry reads before relying on their proof.
        return _plain_tap_battlefield_source(source)
    except (AttributeError, TypeError, ValueError, KeyError, UnicodeError):
        return False


def can_skip_state_observer(host, source):
    """Prove that a plain battlefield object cannot observe this state event."""
    if (native is None or type(source) is not CardInstance or type(host.semantics) is not SemanticRegistry
            or source.zone != "battlefield" or source.object_kind != "card" or source.temporary_keywords
            or source.face_down or source.phased_out or source.active_face is not None
            or source.shared_type_doors is not None or source.permanent_composition is not None
            or not callable(getattr(host, "_battlefield_program_characteristic_effects", None))
            or not callable(getattr(host, "_read_compiled_base", None))
            or host.semantics.runtime_handler_compatibility_enabled):
        return False
    annotations = source.annotations
    if type(annotations) is not dict or any(
        type(field) is not str or field not in _LOYALTY_HISTORY_FIELDS for field in annotations
    ):
        return False
    try:
        registry = host.semantics
        identity = registry._oracle_lookup_identity
        prepared = memoized_characteristic_read(
            host, ("state-observer-registered", identity),
            lambda: _StateObserverInterest(read_pinned_state_interest(registry, _program_interest)),
        )
        if type(source.oracle_id) is str and prepared.interest.contains(source.oracle_id):
            return False
        read_empty_catalog = None if annotations else memoized_characteristic_read(
            host, ("state-observer-stock-readers", identity), lambda: _stock_state_catalog_reader(host),
            immutable=True,
        )
        if not (read_empty_catalog is not None
                and native.plain_static_component_source(source)
                and read_empty_catalog(registry, source, host.card_record(source))):
            base = read_compiled_characteristics(host, source, ("ability_fragments", COPIABLE_ORACLE_FIELD))
            fragments = canonical_ability_fragments(base.get("ability_fragments", ()))
            if any(_fragment_requires_read(fragment) for fragment in fragments):
                return False
            if prepared.interest.contains(copiable_oracle_id(source, base)):
                return False
        if memoized_characteristic_read(
            host, ("state-observer-ambient", identity), lambda: _ambient_requires_read(host),
        ):
            return False
        return not any(_effect_requires_read(effect) for effect in active_resolution_effects(host.state, source))
    except (TypeError, ValueError, KeyError, UnicodeError):
        return False


def no_observer_in_pinned_batch(host, event, sources):
    # The shared Evoke, Blitz, Prowess, and synthetic Cipher events are
    # outside this set. Outside a pinned batch, use normal discovery.
    from .characteristic_read_frames import read_pinned_trigger_events

    events = read_pinned_trigger_events(host.semantics, registered_trigger_events)
    if events is None or event in events:
        return False
    return not resolution_observers_possible(host, event) and not any(
        source.object_kind == "emblem" or source.permanent_composition is not None
        or {"object_characteristics", "token_characteristics", "copy_overrides"} & source.annotations.keys()
        for source in sources
    )
