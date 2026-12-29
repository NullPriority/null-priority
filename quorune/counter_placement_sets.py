from __future__ import annotations
from .value_codec import record_to_dict as _value_record_to_dict

"""Immutable affected-set selection for fixed permanent counter effects."""

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
from typing import Any, Protocol, Sequence

from .affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    PermanentControllerRelation,
    select_affected_permanents,
)
from .counter_placement import (
    CounterPlacementError,
    CounterPlacementHost,
    CounterPlacementRequest,
    CounterPlacementResult,
    place_counters,
)
from .characteristic_read_frames import characteristic_read_method
from .creature_subtypes import canonical_creature_subtype
from .native_rules import native
from .object_query import ObjectQueryResult
from .object_predicate import ObjectQuerySpec
from .util import stable_json


PAIRED_PLANESWALKER_LOYALTY_FIELD = "paired_other_planeswalker_loyalty_version"
PAIRED_PLANESWALKER_LOYALTY_CAPABILITY = "counter.producer.paired_creature_and_planeswalker"
PAIRED_ALL_PLANESWALKERS_CAPABILITY = "counter.producer.paired_creatures_and_all_planeswalkers"


SOURCE_AND_CONTROLLED_SUBTYPE_FIELD = "source_and_controlled_subtype_counter_version"
SOURCE_TARGET_COUNTER_BATCH_CAPABILITY = "counter.producer.target_and_source_multikind"
SOURCE_TARGET_COUNTER_BATCH_VERSION_FIELD = "source_target_counter_batch_version"
SOURCE_TARGET_COUNTER_BATCH_CARD_FIELD = "paired_source_card"
_SOURCE_TARGET_COUNTER_BATCH_FIELDS = {SOURCE_TARGET_COUNTER_BATCH_VERSION_FIELD, SOURCE_TARGET_COUNTER_BATCH_CARD_FIELD}


def closed_entrant_counter_pair(effects):
    """Admit two distinct, fixed recipients, never a caller-supplied amount."""
    from .rules.counter_placement_capability_shapes import entrant_source_counters

    return (tuple(effects) == entrant_source_counters()
            and all(type(effect.get("amount")) is int for effect in effects))


def uses_source_target_counter_batch(effect):
    return isinstance(effect, Mapping) and bool(_SOURCE_TARGET_COUNTER_BATCH_FIELDS.intersection(effect))


def source_target_counter_batch_projection(effect, *, bound=False):
    """Validate the paired placement and return its existing one-object form."""
    return native.project_paired_source_target_counter_batch(
        effect, bound, SOURCE_TARGET_COUNTER_BATCH_VERSION_FIELD, SOURCE_TARGET_COUNTER_BATCH_CARD_FIELD,
    )


def validate_counter_set_recipient_authority(intent, counter_name):
    """Validate the fixed counter-set recipient authority before resolution."""
    identity = intent.paired_loyalty_source
    if not native.counter_pair_source_authority(
        identity, intent.paired_loyalty_includes_source, intent.source_ref, counter_name, intent.amount,
    ):
        raise ValueError("Paired loyalty requires its original source and one fixed +1/+1 placement")
    source_and_subtype = intent.source_and_subtype_identity
    if source_and_subtype is not None and (
        identity is not None or not isinstance(source_and_subtype, tuple) or len(source_and_subtype) != 2
        or any(type(value) is not str or not value for value in source_and_subtype)
        or intent.source_ref is None or counter_name != "+1/+1" or type(intent.amount) is not int or intent.amount != 1
    ):
        raise ValueError("Source and subtype counters require one original source and one fixed +1/+1 placement")
    if intent.declared_attack_members is not None:
        from .rules.attack_batches import declared_attack_counter_set, validate_declared_attack_counter_members

        if (identity is not None or source_and_subtype is not None or intent.source_ref is None
                or counter_name != "+1/+1" or type(intent.amount) is not int or intent.amount != 1
                or intent.spec != declared_attack_counter_set()):
            raise ValueError("Declared attack counters need one fixed untargeted counter batch")
        return validate_declared_attack_counter_members(intent.declared_attack_members)
    return None


def controlled_counter_subtype_subjects(subtype):
    if canonical_creature_subtype(subtype) != subtype or subtype is None:
        raise CounterPlacementSetError("Controlled counter subtype must be a canonical creature subtype")
    return AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtype,)),
        controller_relation=PermanentControllerRelation.ACTOR,
    )


def controlled_counter_subjects(card_type, *, exclude_source=False):
    return AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=(card_type,)),
        controller_relation=PermanentControllerRelation.ACTOR, exclude_source=exclude_source,
    )


def controlled_nonflying_counter_subjects() -> AffectedPermanentSetSpec:
    return AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_none=("flying",)),
        controller_relation=PermanentControllerRelation.ACTOR,
    )


def controlled_creature_or_vehicle_subjects() -> AffectedPermanentSetSpec:
    return AffectedPermanentSetSpec(
        query=ObjectQuerySpec(
            zones=("battlefield",),
            any_of=(
                ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                ObjectQuerySpec(zones=("battlefield",), subtypes_all=("vehicle",)),
            ),
        ),
        controller_relation=PermanentControllerRelation.ACTOR,
    )


def controlled_nonflying_counter_payload_dependencies(effect) -> tuple[str, ...]:
    """Validate the represented characteristic exclusion before binding the batch."""
    from .replacement.immutable import FrozenMap

    if not native.controlled_nonflying_counter_attachment(
        effect, controlled_nonflying_counter_subjects, FrozenMap,
    ):
        return ()
    return (
        "counter.producer.fixed_permanent_set_effect",
        "state_query.permanent.public_state_predicate",
        "counter.characteristic.keyword",
        "combat.block.flying",
    )


def _receipt_counter_subjects():
    return controlled_counter_subjects("creature", exclude_source=True).to_dict()


def bind_counter_receipt_source_exclusion(host, item, effect):
    """Exclude the original source of a receipt-qualified creature-set result."""
    if not native.counter_receipt_represents_original_set(
        effect, _receipt_counter_subjects,
    ):
        return effect
    from .public_history_query_model import SOURCE_COUNTER_RECEIPT_CAPABILITY

    program = host.semantics.get(item.semantic_key)
    if (program is None or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or SOURCE_COUNTER_RECEIPT_CAPABILITY not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program)):
        return effect
    original = item.context.get("source_logical_object_id")
    if type(original) is not str or not original:
        raise CounterPlacementSetError("Counter receipt source exclusion requires the triggering incarnation")
    source = host.state.cards.get(item.source_object_id)
    if source is not None and source.logical_object_id == original:
        return effect
    return {**effect, "set": controlled_counter_subjects("creature").to_dict()}


SOURCE_AND_CONTROLLED_SUBTYPE_CAPABILITY = "counter.producer.source_and_controlled_subtype"


SOURCE_POWER_COMBAT_COUNTER_CONDITION = {"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "beginning_combat"},
]}
_SOURCE_POWER_COMBAT_COUNTER_BINDING = "scalar:x:source-power-combat-counter-set"
SOURCE_POWER_COMBAT_TARGET_COUNTER_CAPABILITY = "counter.producer.source_power_combat_target"
SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC = "source-power-combat-target-counter"
SOURCE_POWER_COMBAT_TARGET_HASTE_CAPABILITY = "counter.producer.source_power_combat_target_haste"


def source_power_combat_counter_target_schema():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
        "count": 1, "controller_relation": "you", "source_exclusion": True,
    }


def source_power_combat_counter_amount():
    from .scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    return ScalarEffectAmountSpec(
        ScalarAmountOrigin.SOURCE, characteristic="power", binding_id=_SOURCE_POWER_COMBAT_COUNTER_BINDING,
    ).to_dict()


def source_power_combat_counter_effect():
    return {
        "op": "place_counters_on_set", "source": "$source",
        "set": controlled_counter_subjects("creature").to_dict(),
        "counter": "+1/+1", "amount": source_power_combat_counter_amount(),
    }


def source_power_combat_target_counter_effect():
    return {
        "op": "place_counters", "card": "$target.0", "source": "$source",
        "counter": "+1/+1", "amount": source_power_combat_counter_amount(),
    }


def source_power_combat_target_haste_effect():
    return {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Haste"}


def _matches_source_power_combat_binding(binding):
    return native.source_power_combat_binding_matches(binding, _SOURCE_POWER_COMBAT_COUNTER_BINDING)


def is_source_power_combat_counter_amount(amount):
    from .replacement.immutable import thaw_value
    from .scalar_effect_amount_model import ScalarEffectAmountSpec

    if not isinstance(amount, Mapping) or not _matches_source_power_combat_binding(amount.get("binding_id")):
        return False
    descriptor = {**thaw_value(amount), "binding_id": _SOURCE_POWER_COMBAT_COUNTER_BINDING}
    try:
        return ScalarEffectAmountSpec.from_dict(descriptor).to_dict() == source_power_combat_counter_amount()
    except (TypeError, ValueError, KeyError):
        return False


def uses_source_power_combat_counter_set(effect):
    from .scalar_effect_amount_model import SCALAR_AMOUNT_KIND, ScalarAmountOrigin, ScalarEffectAmountSpec

    amount = effect.get("amount") if isinstance(effect, Mapping) else None
    if not isinstance(amount, Mapping):
        return False
    if _matches_source_power_combat_binding(amount.get("binding_id")):
        return True
    if effect.get("op") != "place_counters_on_set" or amount.get("kind") != SCALAR_AMOUNT_KIND:
        return False
    if amount.get("origin") == ScalarAmountOrigin.HISTORY_COUNT.value:
        try:
            ScalarEffectAmountSpec.from_dict(amount)
        except (TypeError, ValueError):
            return True
        return False
    return True


def source_power_combat_counter_projection(effect):
    from .replacement.immutable import thaw_value

    if not uses_source_power_combat_counter_set(effect) or not is_source_power_combat_counter_amount(effect["amount"]):
        raise CounterPlacementSetError("Source-power counters require the declared source-power amount")
    expected = (
        source_power_combat_target_counter_effect() if effect.get("op") == "place_counters"
        else source_power_combat_counter_effect()
    )
    try:
        return native.counter_set_scalar_replacement(dict(thaw_value(effect)), expected)
    except ValueError as exc:
        raise CounterPlacementSetError(str(exc)) from exc


def source_power_combat_counter_sequence_projection(effects):
    """Check the original counter shape and any exact same-target haste follow-up."""
    from .replacement.immutable import thaw_value

    if not 1 <= len(effects) <= 2:
        raise CounterPlacementSetError("Source-power counters require one bounded result sequence")
    counter = source_power_combat_counter_projection(effects[0])
    if len(effects) == 1:
        return (counter,)
    haste = thaw_value(effects[1])
    if not native.source_power_counter_followup_is_closed(counter, haste, source_power_combat_target_haste_effect()):
        raise CounterPlacementSetError("Source-power counters may only precede haste on their original target")
    return counter, haste


def source_power_combat_target_counter_node_capabilities(effects, target_schema):
    from .query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
    from .scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY

    if not native.source_power_combat_counter_target_fields(effects, target_schema, source_power_combat_counter_target_schema()):
        return ()
    try:
        projected = source_power_combat_counter_sequence_projection(effects)
    except (TypeError, ValueError, KeyError):
        return ()
    base = (
        SOURCE_POWER_COMBAT_TARGET_COUNTER_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, DECLARED_AMOUNT_CAPABILITY,
        "counter.producer.fixed_effect", "counter.producer.fixed_event_trigger",
        "target.revalidate_resolution", "trigger.placement.apnap",
    )
    if len(projected) == 1:
        return base
    from .keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES

    return (*base, SOURCE_POWER_COMBAT_TARGET_HASTE_CAPABILITY,
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            *FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES["Haste"])


def source_power_combat_counter_program_dependencies(program):
    from .replacement.immutable import thaw_value
    from .rules.effect_shape_walkers import nested_effects
    from .scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY

    haste = SOURCE_POWER_COMBAT_TARGET_HASTE_CAPABILITY in program.capability_dependencies
    if not haste and not any(uses_source_power_combat_counter_set(effect)
                             for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if not native.source_power_combat_counter_program_scope(
        program, thaw_value(program.event_condition) == SOURCE_POWER_COMBAT_COUNTER_CONDITION,
    ):
        raise CounterPlacementSetError("Source-power counters require the controller's beginning-of-combat trigger")
    if haste and len(program.effects) != 2:
        raise CounterPlacementSetError("The source-power haste result requires both printed instructions")
    if program.effects[0].get("op") == "place_counters":
        required = source_power_combat_target_counter_node_capabilities(program.effects, program.target_schema)
        if not required or program.trigger_limit is not None:
            raise CounterPlacementSetError("Source-power targeting requires exactly one other controlled creature")
        return required
    if program.target_schema is not None or len(program.effects) != 1:
        raise CounterPlacementSetError("A source-power counter set has one instruction and no direct target")
    source_power_combat_counter_projection(program.effects[0])
    from .query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY

    return (SCALAR_AMOUNT_CAPABILITY, DECLARED_AMOUNT_CAPABILITY, "counter.producer.fixed_permanent_set_effect",
            "counter.producer.fixed_event_trigger", "trigger.placement.apnap")


def scalar_counter_set_program_dependencies(program):
    from .rules.combat_source_power_subtype import runtime_dependencies
    if required := runtime_dependencies(program):
        return required
    from .rules.animate_land_source_power import animate_land_source_power_runtime_dependencies
    if required := animate_land_source_power_runtime_dependencies(program):
        return required
    from .rules.source_death_legendary_counters import source_death_legendary_counter_program_dependencies
    from .rules.optional_life_counters import exact_life_counter_limit_program
    from .rules.trigger_limits import LIFE_GAIN_COUNTER_SET_LIMIT_VERSION, trigger_limit_capabilities

    limit = program.trigger_limit
    if (limit is not None and limit.get("schema_version") == LIFE_GAIN_COUNTER_SET_LIMIT_VERSION
            and exact_life_counter_limit_program(program)):
        return trigger_limit_capabilities(limit)

    if required := source_death_legendary_counter_program_dependencies(program):
        return required

    # The named death result also reads source power, without the combat
    # binding. Validate its entire trigger before the broad scalar fallback.
    from .rules import source_death_named_counters

    if required := source_death_named_counters.runtime_dependencies(program):
        if {SOURCE_POWER_COMBAT_TARGET_COUNTER_CAPABILITY, SOURCE_POWER_COMBAT_TARGET_HASTE_CAPABILITY}.intersection(
            program.capability_dependencies
        ):
            raise CounterPlacementSetError("Named death counters cannot declare a combat target")
        return required
    return source_power_combat_counter_program_dependencies(program)


def source_and_controlled_subtype_dependencies(effect, *, source_ref="$source"):
    if not native.paired_counter_source_and_subtype_fields(effect, source_ref, SOURCE_AND_CONTROLLED_SUBTYPE_FIELD):
        raise CounterPlacementSetError("Source and subtype require one closed fixed counter instruction")
    spec = AffectedPermanentSetSpec.from_dict(effect["set"])
    subtypes = spec.query.subtypes_all
    if len(subtypes) != 1 or spec != controlled_counter_subtype_subjects(subtypes[0]):
        raise CounterPlacementSetError("Source and subtype require one current controlled subtype")
    return ("counter.producer.fixed_permanent_set_effect", SOURCE_AND_CONTROLLED_SUBTYPE_CAPABILITY)


def _has_source_and_subtype_counter(value):
    from .rules.effect_shape_walkers import contains_nested_key

    return contains_nested_key(value, SOURCE_AND_CONTROLLED_SUBTYPE_FIELD)


def source_and_controlled_subtype_program_dependencies(program):
    if _has_source_and_subtype_counter((program.target_schema, program.cost_schema, program.handlers)):
        raise ValueError("Source and subtype counters belong only to the fixed triggered result")
    if not _has_source_and_subtype_counter(program.effects):
        return ()
    if not native.closed_source_subtype_program(program):
        raise ValueError("Source and subtype counters require one ordinary original artifact departure")
    return source_and_controlled_subtype_dependencies(program.effects[0])


def paired_planeswalker_loyalty_includes_source(effect, *, source_ref="$source"):
    try:
        include = native.paired_planeswalker_loyalty_includes_source(effect, source_ref, PAIRED_PLANESWALKER_LOYALTY_FIELD)
    except ValueError as exc:
        raise CounterPlacementSetError(str(exc)) from exc
    if AffectedPermanentSetSpec.from_dict(effect["set"]) != controlled_counter_subjects("creature"):
        raise CounterPlacementSetError("Paired loyalty requires both fixed controlled sets and the original source")
    return include


def paired_planeswalker_loyalty_dependencies(effect, *, source_ref="$source"):
    includes_source = paired_planeswalker_loyalty_includes_source(effect, source_ref=source_ref)
    capability = PAIRED_ALL_PLANESWALKERS_CAPABILITY if includes_source else PAIRED_PLANESWALKER_LOYALTY_CAPABILITY
    return ("counter.producer.fixed_permanent_set_effect", capability)


class CounterPlacementSetError(ValueError):
    """A fixed affected-set counter instruction or snapshot is invalid."""


def _nonempty(value: Any, *, field: str) -> str:
    if type(value) is not str or not value:
        raise CounterPlacementSetError(f"{field} must be a nonempty string")
    return value


@dataclass(frozen=True, slots=True)
class CounterPlacementSetPermanent:
    object_id: str
    logical_object_id: str
    ref: str
    controller: str

    def __post_init__(self) -> None:
        for field, value in (
            ("object ID", self.object_id),
            ("logical object ID", self.logical_object_id),
            ("reference", self.ref),
            ("controller", self.controller),
        ):
            _nonempty(value, field=f"Counter-set permanent {field}")

    def to_dict(self) -> dict[str, str]:
        return _value_record_to_dict(self, __class__)


@dataclass(frozen=True, slots=True)
class CounterPlacementSetSnapshot:
    spec: AffectedPermanentSetSpec
    permanents: tuple[CounterPlacementSetPermanent, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.spec, AffectedPermanentSetSpec):
            raise CounterPlacementSetError(
                "Counter-set snapshots require a typed affected set"
            )
        permanents = tuple(self.permanents)
        if any(
            not isinstance(value, CounterPlacementSetPermanent)
            for value in permanents
        ):
            raise CounterPlacementSetError(
                "Counter-set snapshots require typed permanents"
            )
        object_ids = tuple(value.object_id for value in permanents)
        logical_ids = tuple(value.logical_object_id for value in permanents)
        if not native.unique_counter_set_snapshot(object_ids, logical_ids):
            raise CounterPlacementSetError(
                "Counter-set snapshots require unique permanent identities"
            )
        object.__setattr__(self, "permanents", permanents)

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec": self.spec.to_dict(),
            "permanents": [value.to_dict() for value in self.permanents],
        }

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_dict()).encode("utf-8")
        ).hexdigest()


class CounterPlacementSetQuery(Protocol):
    def affected_permanent_active_seats(self) -> tuple[str, ...]: ...

    def affected_permanent_apnap_order(self) -> tuple[str, ...]: ...

    def affected_permanent_object_rows(
        self, actor: str
    ) -> tuple[ObjectQueryResult, ...]: ...


class CounterPlacementSetHost(
    CounterPlacementHost,
    CounterPlacementSetQuery,
    Protocol,
):
    pass


@characteristic_read_method
def snapshot_counter_placement_set(
    query: CounterPlacementSetQuery,
    *,
    actor: str,
    spec: AffectedPermanentSetSpec,
    source_ref: str | None = None,
) -> CounterPlacementSetSnapshot:
    """Freeze the exact public affected set before counter preflight."""

    try:
        selected = select_affected_permanents(
            query.affected_permanent_object_rows(actor),
            spec,
            actor=actor,
            active_seats=query.affected_permanent_active_seats(),
            apnap_order=query.affected_permanent_apnap_order(),
            source_ref=source_ref,
        )
    except AffectedPermanentSetError as exc:
        raise CounterPlacementSetError(str(exc)) from exc
    return CounterPlacementSetSnapshot(
        spec=spec,
        permanents=tuple(
            CounterPlacementSetPermanent(
                object_id=row.object_id,
                logical_object_id=row.logical_object_id,
                ref=row.ref,
                controller=row.controller,
            )
            for row in selected
        ),
    )


def _set_counter_requests(snapshot, *, actor, counter_name, amount, source_ref):
    return tuple(CounterPlacementRequest(
        subject_kind="permanent", subject_id=current.object_id,
        counter_name=counter_name, amount=amount, placing_player=actor, source_ref=source_ref,
    ) for current in snapshot.permanents)


def source_and_controlled_subtype_counter_requests(snapshot, current_source, *, actor, source_ref):
    """Seal the source and subtype contributions through the shared request type."""
    if not isinstance(snapshot, CounterPlacementSetSnapshot):
        raise CounterPlacementSetError("Controlled subtype requires a counter set snapshot")
    if current_source is not None and not isinstance(current_source, CounterPlacementSetPermanent):
        raise CounterPlacementSetError("The source contribution needs a current scoped permanent")
    subtypes = snapshot.spec.query.subtypes_all
    if len(subtypes) != 1 or snapshot.spec != controlled_counter_subtype_subjects(subtypes[0]):
        raise CounterPlacementSetError("The subtype contribution requires an exact controlled subtype set")

    selected = {permanent.object_id: permanent for permanent in snapshot.permanents}
    if current_source is not None:
        candidate = selected.get(current_source.object_id)
        if candidate is not None and candidate != current_source:
            raise CounterPlacementSetError("Counter contributions disagree about the current source")
        selected = {current_source.object_id: current_source, **selected}
    members = {permanent.object_id for permanent in snapshot.permanents}
    return tuple(CounterPlacementRequest(
        subject_kind="permanent", subject_id=object_id, counter_name="+1/+1",
        amount=int(object_id in members) + int(permanent == current_source),
        placing_player=actor, source_ref=source_ref,
    ) for object_id, permanent in selected.items())


def _paired_planeswalker_requests(host, actor, source_ref, identity, *, includes_source, amount=1):
    object_id, original_incarnation = identity
    source = host.state.cards.get(object_id)
    exclude_source = native.counter_pair_source_exclusion(
        includes_source, source is not None and source.zone == "battlefield",
        source is not None and source.logical_object_id == original_incarnation,
    )
    walkers = snapshot_counter_placement_set(
        host, actor=actor, source_ref=source_ref,
        spec=controlled_counter_subjects("planeswalker", exclude_source=exclude_source),
    )
    return _set_counter_requests(walkers, actor=actor, counter_name="loyalty", amount=amount, source_ref=source_ref)


def resolve_counter_placement_set(
    host: CounterPlacementSetHost,
    *,
    actor: str,
    spec: AffectedPermanentSetSpec,
    counter_name: str,
    amount: int,
    reason: str,
    source_ref: str | None = None,
    replacement_selections: Sequence[str | dict[str, Any]] = (),
    paired_loyalty_source: tuple[str, str] | None = None,
    paired_loyalty_includes_source: bool = False,
    source_and_subtype_identity: tuple[str, str] | None = None,
    declared_attack_members: tuple[tuple[str, str], ...] | None = None,
) -> tuple[CounterPlacementResult, ...]:
    """Resolve one fixed affected set through the canonical counter owner."""

    _nonempty(actor, field="Counter-set actor")
    normalized_counter = " ".join(
        _nonempty(counter_name, field="Counter-set counter").casefold().split()
    )
    _nonempty(normalized_counter, field="Counter-set counter")
    _nonempty(reason, field="Counter-set reason")
    if type(amount) is not int or amount <= 0:
        raise CounterPlacementSetError(
            "Counter-set amount must be a positive exact integer"
        )
    if source_ref is not None:
        _nonempty(source_ref, field="Counter-set source")
    if spec.exclude_source and source_ref is None:
        raise CounterPlacementSetError(
            "Source-excluding counter sets require a source"
        )
    if not native.counter_pair_source_authority(
        paired_loyalty_source, paired_loyalty_includes_source, source_ref, normalized_counter, amount,
    ):
        raise CounterPlacementSetError("Paired loyalty requires its original source and fixed paired counters")
    if declared_attack_members is not None:
        from .rules.attack_batches import current_declared_attack_counter_recipients, declared_attack_counter_set

        if (source_and_subtype_identity is not None or paired_loyalty_source is not None
                or normalized_counter != "+1/+1" or amount != 1 or spec != declared_attack_counter_set()):
            raise CounterPlacementSetError("Declared attack counters require the fixed recorded group")
        public = {row.ref: row for row in host.affected_permanent_object_rows(actor)}
        recipients = current_declared_attack_counter_recipients(declared_attack_members, public.get)
        snapshot = CounterPlacementSetSnapshot(spec, tuple(
            CounterPlacementSetPermanent(row.object_id, row.logical_object_id, row.ref, row.controller)
            for row in recipients
        ))
    else:
        snapshot = snapshot_counter_placement_set(host, actor=actor, spec=spec, source_ref=source_ref)
    if source_and_subtype_identity is None:
        requests = _set_counter_requests(
            snapshot, actor=actor, counter_name=normalized_counter, amount=amount, source_ref=source_ref,
        )
    else:
        if paired_loyalty_source is not None or normalized_counter != "+1/+1" or amount != 1:
            raise CounterPlacementSetError("Source and subtype counters require one fixed +1/+1 result")
        source_id, original_incarnation = source_and_subtype_identity
        source = host.state.cards.get(source_id)
        current_source = None
        if (source is not None and source.zone == "battlefield" and not source.phased_out
                and source.logical_object_id == original_incarnation):
            current_source = CounterPlacementSetPermanent(
                source.object_id, source.logical_object_id, source.ref, source.controller,
            )
        requests = source_and_controlled_subtype_counter_requests(
            snapshot, current_source, actor=actor, source_ref=source_ref,
        )
    if paired_loyalty_source is not None:
        requests += _paired_planeswalker_requests(
            host, actor, source_ref, paired_loyalty_source,
            includes_source=paired_loyalty_includes_source, amount=amount,
        )
    try:
        return place_counters(host, requests, selections=replacement_selections, reason=reason)
    except CounterPlacementError as exc:
        raise CounterPlacementSetError(str(exc)) from exc


__all__ = [
    "CounterPlacementSetError",
    "CounterPlacementSetHost",
    "CounterPlacementSetPermanent",
    "CounterPlacementSetQuery",
    "CounterPlacementSetSnapshot",
    "resolve_counter_placement_set",
    "snapshot_counter_placement_set",
]
