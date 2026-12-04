"""Interest checks for registered observers and read-only counter discovery."""
from dataclasses import dataclass
from functools import lru_cache
from types import MethodType

from .ability_fragments import (
    CopiableProgramSourceSpec, CopiableStaticInstanceSpec, GrantedTriggeredAbilitySpec,
    ability_fragment_from_dict, canonical_ability_fragments,
)
from .characteristic_fragments import (
    DynamicPowerToughnessSpec, QueryCharacteristicModifierSpec, QueryPowerToughnessDefinitionSpec,
)
from .characteristic_read_frames import (
    memoized_characteristic_read, read_compiled_characteristics, read_pinned_state_interest,
)
from .copiable_program_source import COPIABLE_ORACLE_FIELD
from .continuous_effect_state import active_resolution_effects
from .entry_copy import copiable_oracle_id
from .model import CardInstance
from .native_rules import native
from .semantics import SemanticRegistry
from .state_trigger_model import STATE_TRIGGER_EVENT


_STANDARD_ORACLE_CANDIDATES = SemanticRegistry._oracle_candidates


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


def _ambient_requires_read(host):
    keys = host._effective_static_component_key_map()
    ambient = host._battlefield_program_characteristic_effects(
        maximum_layer=None, enforce_static_components=True, keys=keys,
    )
    return any(_effect_requires_read(effect) for effect in ambient)


def can_skip_state_observer(host, source):
    """Prove that a plain battlefield object cannot observe this state event."""
    if (native is None or type(source) is not CardInstance or type(host.semantics) is not SemanticRegistry
            or source.zone != "battlefield" or source.object_kind != "card" or source.annotations or source.temporary_keywords
            or source.face_down or source.phased_out or source.active_face is not None
            or source.shared_type_doors is not None or source.permanent_composition is not None
            or not callable(getattr(host, "_battlefield_program_characteristic_effects", None))
            or not callable(getattr(host, "_read_compiled_base", None))
            or host.semantics.runtime_handler_compatibility_enabled):
        return False
    try:
        identity = host.semantics._oracle_lookup_identity
        prepared = memoized_characteristic_read(
            host, ("state-observer-registered", identity),
            lambda: _StateObserverInterest(read_pinned_state_interest(host.semantics, _program_interest)),
        )
        if type(source.oracle_id) is str and prepared.interest.contains(source.oracle_id):
            return False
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
