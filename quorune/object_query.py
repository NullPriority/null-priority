from __future__ import annotations

from .battlefield_mana_value_query import permanent_mana_value_matches
from .qualified_hexproof import keyword_type_terms
from . import object_predicate as _state_query_owner

from dataclasses import dataclass, field, fields, replace
from enum import Enum
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Iterable, Mapping

if TYPE_CHECKING:
    from .continuous_effect_model import ContinuousObjectIdentity

from .object_predicate import (
    ObjectQueryError,
    ObjectQuerySpec,
    CounterAbsenceSpec,
    PermanentStatePredicateSpec,
    permanent_state_predicate_matches,
    validate_chosen_damage_source_predicate,
)
from .replacement.immutable import FrozenMap
from .target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
from .native_rules import OBJECT_QUERY_PLAN_FIELDS, native as _quorune_rules_native, packed_object_query
from .characteristic_read_frames import read_native_object_table


@dataclass(frozen=True, slots=True)
class ObjectQueryResult:
    object_id: str
    ref: str
    printed_name: str
    owner: str
    controller: str | None
    zone: str
    types: tuple[str, ...] = ()
    subtypes: tuple[str, ...] = ()
    supertypes: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    counters: FrozenMap = field(default_factory=FrozenMap)
    mana_value: float = 0.0
    effective_power: int | None = None
    effective_toughness: int | None = None
    token: bool = False
    tapped: bool = False
    phased_out: bool = False
    known_to_actor: bool = True
    attached_to_ref: str | None = None
    battle_protector: str | None = None
    logical_object_id: str = ""
    monstrous_value: int | None = None
    renowned: bool = False
    entered_this_turn: bool = False
    attacking: bool = False
    blocking: bool = False
    enchanted: bool = False
    equipped: bool = False
    modified: bool = False
    commander: bool = False
    face_down: bool = False
    physical_card: bool = True
    sacrifice_prohibited: bool = False
    public_rules_names: tuple[str, ...] = field(default=(), compare=False)
    double_faced_card: bool = False
    object_kind: str = "card"

    # Carry the remaining represented CR 109.3 fields without projecting
    # arbitrary annotations, targeting state or ownership as characteristics.
    name: str | None = field(default=None, compare=False)
    mana_cost: str | None = field(default=None, compare=False)
    rules_text: str | None = field(default=None, compare=False)
    color_indicator: tuple[str, ...] | None = field(default=None, compare=False)
    defense: int | None = None
    loyalty: int | None = None
    hand_modifier: int | None = None
    life_modifier: int | None = None
    abilities: FrozenMap | None = field(default=None, compare=False, repr=False)

    @property
    def characteristics(self) -> FrozenMap:
        """Represented characteristic values only. Never expose private rows."""
        if self.known_to_actor is not True:
            raise ObjectQueryError("Hidden characteristic inquiry")
        return FrozenMap({
            key: value for key, value in (
                ("name", self.name), ("mana_cost", self.mana_cost),
                ("rules_text", self.rules_text), ("color_indicator", self.color_indicator),
                ("types", self.types), ("subtypes", self.subtypes),
                ("supertypes", self.supertypes), ("colors", self.colors),
                ("keywords", self.keywords), ("power", self.effective_power),
                ("toughness", self.effective_toughness), ("defense", self.defense),
                ("loyalty", self.loyalty), ("hand_modifier", self.hand_modifier),
                ("life_modifier", self.life_modifier), ("abilities", self.abilities),
            ) if value is not None
        })

    def project_characteristics(
        self,
        projection: CharacteristicProjectionSpec | Iterable[str],
    ) -> CharacteristicProjection:
        """CR 608.2j: expose only the requested characteristics, never related ones."""
        spec = (
            projection
            if isinstance(projection, CharacteristicProjectionSpec)
            else CharacteristicProjectionSpec.from_names(projection)
        )
        available = self.characteristics
        return CharacteristicProjection(
            spec=spec,
            values=FrozenMap({
                key: available[key]
                for key in spec.characteristics
                if key in available
            }),
        )

    @property
    def asked_controller(self) -> str:
        """CR 108.4a applies only to a request for a controller."""
        from .replacement.model import AffectedObject
        return AffectedObject(self.object_id, self.owner, self.controller).chooser

    def __post_init__(self) -> None:
        if not isinstance(self.counters, FrozenMap):
            object.__setattr__(self, "counters", FrozenMap(self.counters))
        if self.battle_protector is not None and (
            type(self.battle_protector) is not str
            or not self.battle_protector
        ):
            raise ValueError(
                "Object query battle protector must be a nonempty seat"
            )
        if type(self.renowned) is not bool:
            raise ValueError("Object query renowned state must be a boolean")
        for field_name in (
            "entered_this_turn",
            "attacking",
            "blocking",
            "enchanted",
            "equipped",
            "modified",
            "commander",
            "face_down",
            "sacrifice_prohibited",
            "double_faced_card",
        ):
            if type(getattr(self, field_name)) is not bool:
                raise ValueError(
                    "Object query "
                    f"{field_name.replace('_', '-')} state must be a boolean"
                )


class SwitchedStats(dict):
    """Layer snapshot with reversed modifier axes, without changing wire fields."""


def exact_numeric_characteristic(
    card: Any,
    effective: Mapping[str, Any],
    stat: str,
) -> int | None:
    """Return one represented effective power/toughness without guessing."""

    if stat not in {"power", "toughness"}:
        raise ValueError("Exact numeric characteristics are power or toughness")
    if getattr(card,'zone',None)=='battlefield' and 'type_line' in effective:
        from .characteristic_evaluation import type_parts
        if 'creature' not in type_parts(str(effective['type_line']))[0]:
            return None

    def exact_integer(value: Any) -> int | None:
        if type(value) is int:
            return value
        if type(value) is not str or not value.strip():
            return None
        try:
            return int(value.strip())
        except ValueError:
            return None

    base = exact_integer(
        card.annotations.get(
            f"continuous_{stat}", effective.get(stat)
        )
    )
    if base is None:
        return None
    from .counter_names import power_toughness_counter_modifier
    # Deferred additive modifiers commute with 7d only if we permute
    # their axes too. The evaluated base has already been switched.
    axis = stat
    if isinstance(effective, SwitchedStats) or effective.get("_pt_switched") is True:
        axis = "toughness" if stat == "power" else "power"
    counter_delta = power_toughness_counter_modifier(card.counters, axis)
    if counter_delta is None:
        return None
    duration = card.annotations.get("until_end_of_turn") or {}
    if not isinstance(duration, Mapping):
        return None
    delta = exact_integer(duration.get(axis, 0))
    if delta is None:
        return None
    return base + counter_delta + delta


def variant_controller(setup, uid: str, *, planes=None, expected_owner=None) -> str | None:
    """Resolve private supplementary identities against current command membership."""
    from .variant_setup import Kind, Profile, VariantSetup
    from .rules.planes import PlanarState, Position

    if not isinstance(setup, VariantSetup):
        raise ObjectQueryError("Expected variant setup")
    found = [(zone.owner, card) for zone in setup.command
             for card in (*zone.placed, *zone.deck) if card.uid == uid]
    if len(found) != 1:
        raise ObjectQueryError("Missing or ambiguous variant card")
    owner, card = found[0]
    if expected_owner is not None and owner != expected_owner:
        raise ObjectQueryError("Inconsistent command ownership")
    if setup.profile is Profile.PLANECHASE and card.kind in (Kind.PLANE, Kind.PHENOMENON):
        if not isinstance(planes, PlanarState):
            raise ObjectQueryError("Missing current planar state")
        current = next((item for item in planes.cards if item.ref.uid == uid), None)
        if current is None or current.owner != owner or current.phenomenon != (card.kind is Kind.PHENOMENON):
            raise ObjectQueryError("Inconsistent planar identity")
        return planes.control.seat if current.position is Position.FACE_UP else None
    if setup.profile in {
        Kind.SCHEME: (Profile.ARCHENEMY, Profile.ARCHENEMY_COMMANDER, Profile.RUMBLE),
        Kind.VANGUARD: (Profile.VANGUARD,),
        Kind.CONSPIRACY: (Profile.CONSPIRACY_DRAFT, Profile.LIMITED),
    }.get(card.kind, ()):
        return owner
    raise ObjectQueryError("Incompatible variant card")


def _actual_controller(card: Any, zone: str) -> str | None:
    """CR 108.4 and 109.4c. Storage may retain a former controller."""
    from .model import CardInstance
    if isinstance(card, ObjectQueryResult) and zone == card.zone:
        return card.controller
    return CardInstance.controller_in_zone(card, zone)


def requested_controller(source: Any, *, zone: str | None = None) -> str:
    """CR 108.4a. Resolve a seat request without changing control predicates."""
    if isinstance(source, ObjectQueryResult) and zone is None:
        return source.asked_controller
    if zone is None and not hasattr(source, "zone"):
        # Quantity contexts can carry just a resolved controller seat.
        return source.controller
    controller = _actual_controller(source, source.zone if zone is None else zone)
    return source.owner if controller is None else controller


_NO_ATTEMPT = object()


def require_attempting_player(seat: object, state: Any = None) -> str:
    """Validate an explicit attempt before any player-specific lookup."""
    players = getattr(state, "players", None)
    if (type(seat) is not str or not seat.strip()
            or isinstance(players, Mapping) and seat not in players):
        raise ObjectQueryError("Expected a would-be controller")
    return seat


def contextual_you(source: Any, *, attempting_player: object = _NO_ATTEMPT) -> str:
    """CR 109.5. Activation and trigger records already own their locked seat."""
    from .model import DelayedTrigger, StackItem
    from .trigger_batches import TriggerOccurrence

    from .triggered_mana import TriggeredManaOutput

    if isinstance(source, (DelayedTrigger, StackItem, TriggerOccurrence, TriggeredManaOutput)):
        if attempting_player is not _NO_ATTEMPT:
            raise ObjectQueryError("An existing ability or spell has a locked controller")
        if isinstance(source, TriggeredManaOutput) and source.controller is None:
            raise ObjectQueryError("Legacy mana output has no recorded ability controller")
        return requested_controller(source)
    if attempting_player is not _NO_ATTEMPT:
        return require_attempting_player(attempting_player)
    return requested_controller(source)


def _represented_stats(effective):
    for key in ("loyalty", "defense", "hand_modifier", "life_modifier"):
        value = effective.get(key)
        if type(value) is int:
            yield key, value
        elif type(value) is str and value.isascii():
            digits = value[1:] if value.startswith(("+", "-")) else value
            if digits.isdecimal() and len(digits) <= 18:
                yield key, int(value)


def _canonical_ability_fragment_wire(values: Any) -> Any:
    if isinstance(values, (list, tuple)) and any(not isinstance(item, Mapping) for item in values):
        from .ability_fragments import canonical_ability_fragment_dicts
        return canonical_ability_fragment_dicts(values)
    return values


def object_query_result(
    card: Any,
    effective: Mapping[str, Any],
    *,
    type_parts: tuple[Iterable[str], Iterable[str], Iterable[str]],
    known_to_actor: bool,
    attached_to_ref: str | None,
    entered_this_turn: bool = False,
    attacking: bool | None = None,
    blocking: bool | None = None,
    enchanted: bool = False,
    equipped: bool = False,
    modified: bool | None = None,
    sacrifice_prohibited: bool = False,
    public_rules_names: tuple[str, ...] = (),
    variant_setup=None,
    planes=None,
) -> ObjectQueryResult:
    types, subtypes, supertypes = type_parts
    kind = getattr(card, "object_kind", "token" if card.is_token else "card")
    controller = _actual_controller(card, card.zone)
    if variant_setup is not None and card.zone == "command" and kind == "card":
        controller = variant_controller(variant_setup, card.object_id, planes=planes, expected_owner=card.owner)
    if (not public_rules_names and known_to_actor is True and card.zone == "battlefield"
            and card.is_token and not card.phased_out and not getattr(card, "face_down", False)):
        from .carddb_characteristics import public_object_rules_names

        public_rules_names = public_object_rules_names(card, effective)
    return ObjectQueryResult(
        object_id=str(card.object_id),
        logical_object_id=str(card.logical_object_id),
        ref=str(card.ref),
        printed_name=str(card.printed_name),
        owner=(card.outside_owner(involved=card)
               if card.zone == "outside" and kind == "card" and hasattr(card, "outside_owner")
               else str(card.owner)),
        controller=controller,
        zone=str(card.zone),
        types=tuple(sorted(str(value).casefold() for value in types)),
        subtypes=tuple(sorted(str(value).casefold() for value in subtypes)),
        supertypes=tuple(
            sorted(str(value).casefold() for value in supertypes)
        ),
        colors=tuple(
            str(value).upper() for value in effective.get("colors", ())
        ),
        keywords=tuple(
            str(value).casefold() for value in effective.get("keywords", ())
        ),
        counters=FrozenMap(card.counters),
        # Use the effective programs after copy, losses and grants. Do not
        # infer abilities from printed text or include live activation choices.
        abilities=FrozenMap({
            key: (
                _canonical_ability_fragment_wire(effective[key])
                if key == "ability_fragments" and effective[key]
                else effective[key]
            )
            for key in ("ability_fragments", "activated_abilities")
            if key in effective
        }) if known_to_actor is True and (
            "ability_fragments" in effective or "activated_abilities" in effective
        ) else None,
        **(dict(_represented_stats(effective)) if known_to_actor is True else {}),
        **{key: effective[key] for key in ("name", "mana_cost")
           if known_to_actor is True and type(effective.get(key)) is str},
        rules_text=(text if known_to_actor is True and type(text := effective.get(
            "executable_oracle_text", effective.get("oracle_text")
        )) is str else None),
        color_indicator=(tuple(indicator) if known_to_actor is True
                         and type(indicator := effective.get("color_indicator")) in (tuple, list)
                         and all(type(term) is str for term in indicator) else None),
        mana_value=float(effective.get("mana_value") or 0),
        effective_power=exact_numeric_characteristic(
            card, effective, "power"
        ),
        effective_toughness=exact_numeric_characteristic(
            card, effective, "toughness"
        ),
        token=bool(card.is_token),
        object_kind=kind,
        physical_card=not card.is_token and kind == "card",
        commander=bool(getattr(card,'is_commander',False)),
        tapped=bool(card.tapped),
        phased_out=bool(card.phased_out),
        face_down=getattr(card, "face_down", False) is True,
        sacrifice_prohibited=sacrifice_prohibited,
        public_rules_names=public_rules_names,
        known_to_actor=known_to_actor,
        attached_to_ref=attached_to_ref,
        battle_protector=getattr(card, "battle_protector", None),
        monstrous_value=card.monstrous_value,
        renowned=card.renowned,
        entered_this_turn=entered_this_turn,
        attacking=(card.attacking is not None if attacking is None else attacking),
        blocking=(card.blocking is not None if blocking is None else blocking),
        enchanted=enchanted,
        equipped=equipped,
        modified=(
            any(
                type(amount) is int and amount > 0
                for amount in card.counters.values()
            )
            or equipped
            if modified is None
            else modified
        ),
    )


class ObjectDomain(Enum):
    """The noun of a rules-text description, before characteristic filtering."""

    UNQUALIFIED = "unqualified"
    CARD = "card"
    SPELL = "spell"
    ABILITY = "ability"
    SOURCE = "source"

    @classmethod
    def stack_categories(cls, *, includes_abilities: bool) -> tuple[str, ...]:
        return (cls.SPELL.value, cls.ABILITY.value) if includes_abilities else (cls.SPELL.value,)


def stack_domain(item: object) -> ObjectDomain | None:
    from .model import StackItem

    if isinstance(item, StackItem):
        if item.kind in ("spell", "spell_copy"):
            return ObjectDomain.SPELL
        if item.kind in ("activated_ability", "triggered_ability"):
            return ObjectDomain.ABILITY
    return None


def is_rules_object(value: object, *, stack: Iterable[object] = ()) -> bool:
    """Use membership in the current stack, never equality with a stale item."""
    from .model import CardInstance

    if isinstance(value, CardInstance):
        # Includes tokens, emblems, nontraditional cards and both copy kinds.
        return True
    return stack_domain(value) is not None and any(item is value for item in stack)


@dataclass(frozen=True, slots=True)
class ObjectDescription:
    """CR 109.2 interpretation for object rows, separate from raw characteristic tests.

    The caller supplies the visible rows and any captured source identity. Stacked
    abilities have no card row and are classified by stack_domain directly.
    """

    query: ObjectQuerySpec
    domain: ObjectDomain = ObjectDomain.UNQUALIFIED
    source: ContinuousObjectIdentity | None = None

    def __post_init__(self) -> None:
        from .continuous_effect_model import ContinuousObjectIdentity

        if not isinstance(self.query, ObjectQuerySpec) or not isinstance(self.domain, ObjectDomain):
            raise ObjectQueryError("Expected a typed description and characteristic query")
        if self.domain is ObjectDomain.ABILITY:
            raise ObjectQueryError("Stacked abilities require stack items")
        if self.domain is ObjectDomain.SOURCE:
            if not isinstance(self.source, ContinuousObjectIdentity):
                raise ObjectQueryError("A source requires a captured incarnation")
        elif self.source is not None:
            raise ObjectQueryError("Unexpected source identity")
        spec = self.query
        if self.domain is ObjectDomain.CARD and not spec.zones:
            raise ObjectQueryError("A card description requires its stated zones")
        if self.domain is ObjectDomain.SPELL:
            if spec.zones and spec.zones != ("stack",):
                raise ObjectQueryError("Spells exist only on the stack")
            object.__setattr__(self, "query", replace(spec, zones=("stack",)))
        elif self.domain is ObjectDomain.UNQUALIFIED and not spec.zones and (
            spec.types_any or spec.types_all or spec.subtypes_any or spec.subtypes_all
            or spec.excluded_types or spec.excluded_subtypes
        ):
            object.__setattr__(self, "query", replace(spec, zones=("battlefield",)))

    @classmethod
    def for_source(cls, query: ObjectQuerySpec, origin: object) -> ObjectDescription:
        """Use event provenance, never a live card guessed from a display name."""
        from .continuous_effect_model import ContinuousObjectIdentity
        from .damage_source import DamageSourceSnapshot
        from .mana_undo import ReversibleManaActivation
        from .model import DelayedTrigger, StackItem

        from .trigger_batches import TriggerOccurrence

        from .triggered_mana import ManaProduction, _positive_production
        if isinstance(origin, ManaProduction):
            if origin.producer_identity is None or not _positive_production(origin.bundle):
                raise ObjectQueryError("No represented producing incarnation")
            oid, incarnation = origin.producer_identity
        elif isinstance(origin, DamageSourceSnapshot):
            oid, incarnation = origin.object_id, origin.logical_object_id
        elif isinstance(origin, (ReversibleManaActivation, DelayedTrigger, TriggerOccurrence)):
            oid, incarnation = origin.source_object_id, origin.source_logical_object_id
        elif isinstance(origin, StackItem) and stack_domain(origin) is ObjectDomain.ABILITY:
            oid = origin.source_object_id
            incarnation = origin.context.get("source_logical_object_id")
        else:
            raise ObjectQueryError("Unsupported source origin")
        if type(oid) is not str or not oid.strip() or type(incarnation) is not str or not incarnation.strip():
            raise ObjectQueryError("Missing source incarnation")
        return cls(query, ObjectDomain.SOURCE, ContinuousObjectIdentity(oid, incarnation))

    @classmethod
    def for_effect(cls, query: ObjectQuerySpec) -> ObjectDescription:
        """CR 609.2. Other zones, including implicit ones, are supplied by the compiler."""
        return cls(query if query.zones else replace(query, zones=("battlefield",)))

    def admits(self, row: ObjectQueryResult) -> bool:
        if not isinstance(row, ObjectQueryResult) or row.known_to_actor is not True:
            return False
        if self.domain is ObjectDomain.CARD:
            return row.object_kind == "card" and row.physical_card and not row.token
        if self.domain is ObjectDomain.SPELL:
            return row.object_kind in ("card", "spell_copy", "card_copy") and not row.token
        if self.source is not None:
            return (row.object_id == self.source.object_id
                    and row.logical_object_id == self.source.logical_object_id)
        return True


def object_matches_query(
    row: ObjectQueryResult,
    spec: ObjectQuerySpec | ObjectDescription,
) -> bool:
    if isinstance(spec, ObjectDescription):
        if not spec.admits(row):
            return False
        spec = spec.query
    if spec.zones and row.zone not in spec.zones:
        return False
    types = frozenset(row.types)
    subtypes = frozenset(row.subtypes)
    colors = frozenset(row.colors)
    return bool(
        (spec.owner is None or row.owner == spec.owner)
        and (spec.controller is None or row.controller == spec.controller)
        and (not spec.controlled_by_nonowner or bool(row.owner and row.controller and row.owner != row.controller))
        and (spec.commander is None or row.commander is spec.commander)
        and row.controller not in spec.excluded_controllers
        and set(spec.types_all).issubset(types)
        and (not spec.types_any or not types.isdisjoint(spec.types_any))
        and types.isdisjoint(spec.excluded_types)
        and set(spec.subtypes_all).issubset(subtypes)
        and (not spec.subtypes_any or not subtypes.isdisjoint(spec.subtypes_any))
        and subtypes.isdisjoint(spec.excluded_subtypes)
        and set(spec.supertypes_all).issubset(row.supertypes)
        and set(spec.excluded_supertypes).isdisjoint(row.supertypes)
        and set(spec.colors_all).issubset(colors)
        and (not spec.colors_any or not set(spec.colors_any).isdisjoint(colors))
        and colors.isdisjoint(spec.colors_none)
        and (spec.colorless is None or (not colors) is spec.colorless)
        and (
            spec.minimum_color_count is None
            or len(colors) >= spec.minimum_color_count
        )
        and set(spec.keywords_all).issubset(keyword_type_terms(row.keywords))
        and set(spec.keywords_none).isdisjoint(keyword_type_terms(row.keywords))
        and (spec.token is None or row.token is spec.token)
        and (spec.tapped is None or row.tapped is spec.tapped)
        and (spec.include_phased_out or not row.phased_out)
        and (
            spec.known_to_actor is None
            or row.known_to_actor is spec.known_to_actor
        )
        and (spec.exclude_ref is None or row.ref != spec.exclude_ref)
        and (spec.mana_value_max is None or row.mana_value <= spec.mana_value_max)
        and permanent_mana_value_matches(row, spec)
        and (not spec.any_of or any(object_matches_query(row, part) for part in spec.any_of))
        and (spec.numeric_characteristic is None or spec.numeric_characteristic.permits(
            power=row.effective_power, toughness=row.effective_toughness))
        and (
            spec.state_predicate is None
            or permanent_state_predicate_matches(
                spec.state_predicate,
                counters=row.counters,
                entered_this_turn=row.entered_this_turn,
                tapped=row.tapped,
                attacking=row.attacking,
                blocking=row.blocking,
                enchanted=row.enchanted,
                equipped=row.equipped,
                modified=row.modified,
                monstrous=row.monstrous_value is not None,
                face_down=row.face_down,
            )
        )
    )


_STANDARD_QUERY_OWNERS = (object_matches_query, keyword_type_terms, permanent_mana_value_matches)
_STANDARD_NUMERIC_OWNER = TargetNumericCharacteristicSpec.permits
_STANDARD_STATE_OWNER = permanent_state_predicate_matches
_STANDARD_TOTAL_COUNTER_OWNER = _state_query_owner.permanent_counter_total
_STANDARD_NAMED_COUNTER_OWNER = _state_query_owner._counter_kind_amount
_STATE_QUERY_FLAGS = (
    "entered_this_turn", "tapped", "attacking", "blocking", "enchanted", "equipped", "modified", "monstrous", "face_down",
)
_NATIVE_NUMERIC_KINDS = {
    TargetNumericCharacteristic.POWER: 0,
    TargetNumericCharacteristic.TOUGHNESS: 1,
    TargetNumericCharacteristic.POWER_OR_TOUGHNESS: 2,
    TargetNumericCharacteristic.TOTAL_POWER_AND_TOUGHNESS: 3,
    TargetNumericCharacteristic.POWER_AND_TOUGHNESS: 4,
}
_PACKED_QUERY_OPTIONS = (
    "owner", "controller", "excluded_controllers", "commander", "token", "tapped", "known_to_actor",
    "exclude_ref", "mana_value_max", "minimum_color_count", "keywords_all", "keywords_none",
)
_BATTLEFIELD_PLAN_FIELDS = {name for group in OBJECT_QUERY_PLAN_FIELDS for name in (
    (group,) if type(group) is str else group
)}
_PACKED_SPEC_FIELDS = set(_BATTLEFIELD_PLAN_FIELDS)
_PACKED_SPEC_FIELDS.update((*_PACKED_QUERY_OPTIONS, "controlled_by_nonowner", "numeric_characteristic", "state_predicate",
                            "any_of", "permanent_mana_value_max", "_serialization_version"))
_OTHER_SPEC_FIELDS = tuple((field.name, field.default) for field in fields(ObjectQuerySpec) if field.name not in _PACKED_SPEC_FIELDS)
_OTHER_CHARACTERISTIC_FIELDS = tuple(
    (field.name, field.default) for field in fields(ObjectQuerySpec)
    if field.name not in _BATTLEFIELD_PLAN_FIELDS | {"token", "_serialization_version"}
)


@lru_cache(maxsize=512)
def _native_query_plan(spec):
    packed = {field: getattr(spec, field) for field in _PACKED_QUERY_OPTIONS}
    packed["plan"] = packed_object_query(spec)
    packed["nonowner_control"] = spec.controlled_by_nonowner
    if spec.permanent_mana_value_max is not None:
        packed["mana_value_max"] = spec.permanent_mana_value_max
    numeric = spec.numeric_characteristic
    packed["numeric"] = _numeric_plan(numeric) if numeric is not None else None
    state = spec.state_predicate
    packed["state"] = _native_state_plan(state) if state is not None else None
    packed["counters"] = _native_counter_plan(state) if state is not None else None
    packed["receiver_union"] = [(packed_object_query(part), part.exclude_ref) for part in spec.any_of]
    return _quorune_rules_native.ObjectQueryPlan(packed)


def _native_state_plan(state):
    required = 0
    excluded = 0
    for position, name in enumerate(_STATE_QUERY_FLAGS):
        value = getattr(state, name)
        if value is True:
            required |= 1 << position
        elif value is False and name != "entered_this_turn":
            excluded |= 1 << position
    return required, excluded


def _native_state_facts(row):
    if type(row.counters) is not FrozenMap:
        return None
    flags = 0
    for position, name in enumerate(_STATE_QUERY_FLAGS):
        value = row.monstrous_value is not None if name == "monstrous" else getattr(row, name)
        if type(value) is not bool:
            return None
        flags |= int(value) << position
    return flags


def _native_counter_plan(state):
    if state.counter_absence is not None:
        return True, state.counter_absence.counter_name, 0
    if state.counter_name is not None:
        return False, state.counter_name, state.minimum_counter_count
    if state.minimum_total_counter_count is not None:
        return False, None, state.minimum_total_counter_count
    return None


def _native_counter_facts(row):
    facts = []
    total = 0
    for name, count in row.counters.items():
        if (type(name) is not str or not name or name != " ".join(name.casefold().split())
                or type(count) is not int or not 0 <= count < 2**64):
            return None
        facts.append((name, count))
        total += count
    return facts, total


def _native_object_table(rows, need_keywords, need_state, need_counters):
    facts = []
    for row in rows:
        if (type(row) is not ObjectQueryResult
                or not all(type(getattr(row, name)) is str for name in ("owner", "ref", "zone"))
                or not (row.controller is None or type(row.controller) is str)
                or not all(type(term) is str for values in (
                    row.types, row.subtypes, row.supertypes, row.colors,
                ) for term in values)
                or not all(type(getattr(row, name)) is bool for name in (
                    "commander", "token", "tapped", "known_to_actor", "phased_out",
                ))
                or type(row.mana_value) not in (int, float)
                or type(row.mana_value) is int and abs(row.mana_value) >= 2**53
                or any(value is not None and type(value) is not int
                       for value in (row.effective_power, row.effective_toughness))):
            return None
        state = _native_state_facts(row) if need_state else None
        if need_state and state is None:
            return None
        counters = total = None
        if need_counters:
            numeric_counters = _native_counter_facts(row)
            if numeric_counters is None:
                return None
            counters, total = numeric_counters
        facts.append({
            "row": (row.zone, row.types, row.subtypes, row.supertypes, row.colors, row.phased_out),
            "owner": row.owner, "controller": "" if row.controller is None else row.controller, "reference": row.ref,
            "commander": row.commander, "token": row.token, "tapped": row.tapped,
            "known_to_actor": row.known_to_actor, "mana_value": row.mana_value,
            "keyword_types": tuple(keyword_type_terms(row.keywords)) if need_keywords else (),
            "power": row.effective_power, "toughness": row.effective_toughness,
            "state_flags": state,
            "counters": counters, "counter_total": total,
        })
    return _quorune_rules_native.ObjectTable(facts)


def _has_empty_controller_filter(spec: ObjectQuerySpec) -> bool:
    return (
        spec.controller == ""
        or "" in spec.excluded_controllers
        or any(
            isinstance(part, ObjectQuerySpec) and _has_empty_controller_filter(part)
            for part in spec.any_of
        )
    )


def _validate_native_query_spec(spec):
    if type(spec) is not ObjectQuerySpec or any(getattr(spec, name) != default for name, default in _OTHER_SPEC_FIELDS):
        return None
    if _has_empty_controller_filter(spec):
        return None
    if type(spec.mana_value_max) is int and abs(spec.mana_value_max) >= 2**53:
        return None
    if spec.permanent_mana_value_max is not None and (
        spec.mana_value_max is not None or type(spec.permanent_mana_value_max) is not int
        or not 0 <= spec.permanent_mana_value_max <= 20
    ):
        return None
    if spec.any_of and any(type(part) is not ObjectQuerySpec for part in spec.any_of):
        return None
    numeric = spec.numeric_characteristic
    if numeric is not None and not _supports_native_numeric(numeric):
        return None
    state = spec.state_predicate
    if state is not None and (
        type(state) is not PermanentStatePredicateSpec or permanent_state_predicate_matches is not _STANDARD_STATE_OWNER
        or type(state.entered_this_turn) is not bool
        or state.attacking_or_blocking is not None
        or state.face_down is not None and state.face_down is not True
        or any(value is not None and type(value) is not bool
               for value in (getattr(state, name) for name in _STATE_QUERY_FLAGS))
        or state.counter_absence is not None and type(state.counter_absence) is not CounterAbsenceSpec
    ):
        return None
    counters = state is not None and _native_counter_plan(state) is not None
    if counters and (_state_query_owner.permanent_counter_total is not _STANDARD_TOTAL_COUNTER_OWNER
                     or _state_query_owner._counter_kind_amount is not _STANDARD_NAMED_COUNTER_OWNER):
        return None
    return bool(spec.keywords_all or spec.keywords_none), state is not None, counters


def _query_objects_native(rows, spec):
    validated = _validate_native_query_spec(spec)
    if validated is None:
        return None
    need_keywords, need_state, need_counters = validated
    try:
        table = read_native_object_table(rows, need_keywords, need_state, need_counters,
                                         lambda keywords, flags, counts: _native_object_table(rows, keywords, flags, counts))
        if table is None:
            return None
        indices = table.select(_native_query_plan(spec))
    except (TypeError, ValueError, UnicodeError, OverflowError):
        return None
    return tuple(rows[index] for index in indices)


def _query_objects_direct_native(rows, spec):
    if _quorune_rules_native is None:
        return None
    validated = _validate_native_query_spec(spec)
    if validated is None:
        return None
    need_keywords, need_state, need_counters = validated
    if need_keywords:
        return None
    try:
        rows_tuple = rows if type(rows) is tuple else tuple(rows)
        plan = _native_query_plan(spec)
        frozen_type = FrozenMap if (need_state or need_counters) else None
        indices = _quorune_rules_native.object_query_positions(
            rows_tuple, ObjectQueryResult, plan, frozen_type,
        )
    except (TypeError, ValueError, UnicodeError, OverflowError):
        return None
    return None if indices is None else tuple(rows_tuple[index] for index in indices)


def _count_objects_direct_native(rows, specs):
    if not specs:
        return 0
    if _quorune_rules_native is None:
        return None
    need_frozen = False
    plans = []
    for spec in specs:
        validated = _validate_native_query_spec(spec)
        if validated is None:
            return None
        need_keywords, need_state, need_counters = validated
        if need_keywords:
            return None
        need_frozen = need_frozen or need_state or need_counters
        plans.append(_native_query_plan(spec))
    try:
        rows_tuple = rows if type(rows) is tuple else tuple(rows)
        return _quorune_rules_native.object_query_count(
            rows_tuple, ObjectQueryResult, tuple(plans), FrozenMap if need_frozen else None,
        )
    except (TypeError, ValueError, UnicodeError, OverflowError):
        return None


def _supports_native_numeric(numeric) -> bool:
    return (type(numeric) is TargetNumericCharacteristicSpec
            and type(numeric.characteristic) is TargetNumericCharacteristic
            and type(numeric.comparison) is TargetNumericComparison
            and type(numeric.value) is int and 0 <= numeric.value < 2**63
            and TargetNumericCharacteristicSpec.permits is _STANDARD_NUMERIC_OWNER)


def _numeric_plan(numeric: TargetNumericCharacteristicSpec):
    return (_NATIVE_NUMERIC_KINDS[numeric.characteristic],
            numeric.comparison is TargetNumericComparison.AT_LEAST, numeric.value)


@lru_cache(maxsize=512)
def _is_direct_numeric_creature_query(spec: ObjectQuerySpec) -> bool:
    return spec == ObjectQuerySpec(
        zones=("battlefield",), types_all=("creature",), controller=spec.controller,
        numeric_characteristic=spec.numeric_characteristic,
    )


def _query_numeric_creatures_native(rows, spec):
    if (
        _quorune_rules_native is None
        or type(rows) is not tuple or type(spec) is not ObjectQuerySpec
            or not _supports_native_numeric(spec.numeric_characteristic)
            or not (spec.controller is None or type(spec.controller) is str)):
        return None
    try:
        if not _is_direct_numeric_creature_query(spec):
            return None
        indices = _quorune_rules_native.numeric_creature_positions(
            rows, ObjectQueryResult, spec.controller, _numeric_plan(spec.numeric_characteristic),
        )
    except (TypeError, ValueError, UnicodeError, OverflowError):
        return None
    return None if indices is None else tuple(rows[index] for index in indices)


def query_objects(
    rows: Iterable[ObjectQueryResult],
    spec: ObjectQuerySpec | ObjectDescription,
) -> tuple[ObjectQueryResult, ...]:
    """Filter immutable rules facts without applying target legality."""

    if isinstance(spec, ObjectDescription):
        rows = tuple(row for row in rows if spec.admits(row))
        spec = spec.query

    if (type(rows) in (list, tuple) and len(rows) >= 8
            and standard_object_matchers_active()):
        result = _query_objects_native(rows, spec)
        if result is None:
            result = _query_numeric_creatures_native(rows, spec)
        if result is None:
            result = _query_objects_direct_native(rows, spec)
        if result is not None:
            return result
    return tuple(row for row in rows if object_matches_query(row, spec))


def count_objects(
    rows: Iterable[ObjectQueryResult],
    spec: ObjectQuerySpec | ObjectDescription,
) -> int:
    """Count matching immutable rules facts without materializing a result tuple."""

    if isinstance(spec, ObjectDescription):
        rows = tuple(row for row in rows if spec.admits(row))
        spec = spec.query

    if (type(rows) in (list, tuple) and len(rows) >= 8
            and standard_object_matchers_active()):
        count = _count_objects_direct_native(rows, (spec,))
        if count is not None:
            return count
    return sum(1 for row in rows if object_matches_query(row, spec))


def count_matching_objects(
    rows: Iterable[ObjectQueryResult],
    specs: tuple[ObjectQuerySpec, ...],
) -> int:
    """Count each row once if any supported object query admits it."""

    if (type(rows) in (list, tuple) and len(rows) >= 8
            and standard_object_matchers_active()):
        count = _count_objects_direct_native(rows, specs)
        if count is not None:
            return count
    return sum(any(object_matches_query(row, spec) for spec in specs) for row in rows)


def standard_object_matchers_active() -> bool:
    return all(hook is owner for hook, owner in zip(
        (object_matches_query, keyword_type_terms, permanent_mana_value_matches), _STANDARD_QUERY_OWNERS,
    ))


@lru_cache(maxsize=128)
def _characteristic_count_plans(specs: tuple[ObjectQuerySpec, ...]):
    if any(type(spec) is not ObjectQuerySpec or any(getattr(spec, field) != default
           for field, default in _OTHER_CHARACTERISTIC_FIELDS) for spec in specs):
        return None
    return [(packed_object_query(spec), spec.token) for spec in specs]


def count_characteristic_matches(
    rows: Iterable[ObjectQueryResult], specs: tuple[ObjectQuerySpec, ...],
) -> int:
    """Count each row once if any closed characteristic query admits it."""
    if standard_object_matchers_active():
        try:
            plans = _characteristic_count_plans(specs)
        except TypeError:
            plans = None
        if plans is not None:
            rows = tuple(rows)
            if len(rows) >= 8 and all(
                type(row) is ObjectQueryResult and type(row.zone) is str
                and type(row.token) is type(row.phased_out) is bool
                and all(type(values) is tuple and all(type(term) is str for term in values)
                        for values in (row.types, row.subtypes, row.supertypes, row.colors, row.keywords))
                for row in rows
            ):
                try:
                    return _quorune_rules_native.count_characteristic_matches([
                        ((row.zone, row.types, row.subtypes, row.supertypes, row.colors, row.phased_out), row.token)
                        for row in rows
                    ], plans)
                except (TypeError, ValueError, UnicodeError, OverflowError):
                    pass
    return sum(any(object_matches_query(row, spec) for spec in specs) for row in rows)


CANONICAL_CHARACTERISTIC_NAMES: frozenset[str] = frozenset({
    "name",
    "mana_cost",
    "rules_text",
    "color_indicator",
    "types",
    "subtypes",
    "supertypes",
    "colors",
    "keywords",
    "power",
    "toughness",
    "defense",
    "loyalty",
    "hand_modifier",
    "life_modifier",
    "abilities",
})

_NON_CHARACTERISTIC_QUERY_FIELDS: tuple[tuple[str, Any], ...] = (
    ("owner", None),
    ("controller", None),
    ("excluded_controllers", ()),
    ("controlled_by_nonowner", False),
    ("commander", None),
    ("token", None),
    ("tapped", None),
    ("exclude_ref", None),
    ("mana_value_max", None),
    ("permanent_mana_value_max", None),
    ("state_predicate", None),
    ("any_of", ()),
)


@dataclass(frozen=True, slots=True)
class CharacteristicProjectionSpec:
    """CR 608.2j: typed declaration of the exact characteristics an effect checks."""

    characteristics: tuple[str, ...]

    def __post_init__(self) -> None:
        raw = self.characteristics
        if not isinstance(raw, (tuple, list)):
            raise ObjectQueryError("Characteristic projection must specify a sequence of names")
        normalized: set[str] = set()
        for item in raw:
            if type(item) is not str or item not in CANONICAL_CHARACTERISTIC_NAMES:
                raise ObjectQueryError(
                    f"Unsupported or non-characteristic field in projection: {item!r}"
                )
            normalized.add(item)
        if not normalized:
            raise ObjectQueryError("Characteristic projection must request at least one characteristic")
        object.__setattr__(self, "characteristics", tuple(sorted(normalized)))

    @classmethod
    def from_names(cls, names: Iterable[str]) -> CharacteristicProjectionSpec:
        if isinstance(names, (str, bytes)):
            raise ObjectQueryError("Characteristic projection expects an iterable of names, not a bare string")
        return cls(tuple(names))

    @classmethod
    def from_query_spec(cls, spec: ObjectQuerySpec) -> CharacteristicProjectionSpec:
        if not isinstance(spec, ObjectQuerySpec):
            raise ObjectQueryError("Expected an ObjectQuerySpec")
        requested: list[str] = []
        if spec.types_all or spec.types_any or spec.excluded_types:
            requested.append("types")
        if spec.subtypes_all or spec.subtypes_any or spec.excluded_subtypes:
            requested.append("subtypes")
        if spec.supertypes_all or spec.excluded_supertypes:
            requested.append("supertypes")
        if (
            spec.colors_all
            or spec.colors_any
            or spec.colors_none
            or spec.colorless is not None
            or spec.minimum_color_count is not None
        ):
            requested.append("colors")
        if spec.keywords_all or spec.keywords_none:
            requested.append("keywords")
        if spec.mana_value_max is not None or spec.permanent_mana_value_max is not None:
            requested.append("mana_cost")
        numeric = spec.numeric_characteristic
        if numeric is not None:
            if numeric.characteristic is TargetNumericCharacteristic.POWER:
                requested.append("power")
            elif numeric.characteristic is TargetNumericCharacteristic.TOUGHNESS:
                requested.append("toughness")
            else:
                requested.extend(("power", "toughness"))
        return cls(tuple(requested))

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "characteristic_projection_spec",
            "schema_version": 1,
            "characteristics": list(self.characteristics),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> CharacteristicProjectionSpec:
        if not isinstance(value, Mapping) or set(value) != {"kind", "schema_version", "characteristics"}:
            raise ObjectQueryError("Malformed characteristic projection spec")
        if value["kind"] != "characteristic_projection_spec" or type(value["schema_version"]) is not int or value["schema_version"] != 1:
            raise ObjectQueryError("Unsupported characteristic projection spec version")
        return cls(tuple(value["characteristics"]))


@dataclass(frozen=True, slots=True)
class CharacteristicProjection:
    """CR 608.2j: isolated view exposing only the declared characteristics."""

    spec: CharacteristicProjectionSpec
    values: FrozenMap

    def __post_init__(self) -> None:
        if not isinstance(self.spec, CharacteristicProjectionSpec):
            raise ObjectQueryError("CharacteristicProjection requires a CharacteristicProjectionSpec")
        frozen = self.values if isinstance(self.values, FrozenMap) else FrozenMap(self.values)
        allowed = frozenset(self.spec.characteristics)
        unexpected = set(frozen.keys()) - allowed
        if unexpected:
            raise ObjectQueryError(
                f"CharacteristicProjection contains undeclared characteristics: {sorted(unexpected)!r}"
            )
        object.__setattr__(self, "values", frozen)

    def get(self, name: str, default: Any = None) -> Any:
        if type(name) is not str or name not in self.spec.characteristics:
            raise ObjectQueryError(
                f"Characteristic {name!r} is outside declared projection {self.spec.characteristics!r}"
            )
        return self.values.get(name, default)

    def __getitem__(self, name: str) -> Any:
        if type(name) is not str or name not in self.spec.characteristics:
            raise ObjectQueryError(
                f"Characteristic {name!r} is outside declared projection {self.spec.characteristics!r}"
            )
        return self.values[name]

    def __contains__(self, name: object) -> bool:
        return type(name) is str and name in self.values

    def keys(self) -> tuple[str, ...]:
        return tuple(key for key in self.spec.characteristics if key in self.values)

    def to_dict(self) -> dict[str, Any]:
        return {key: self.values[key] for key in self.keys()}


def project_object_characteristics(
    row: ObjectQueryResult,
    projection: CharacteristicProjectionSpec | Iterable[str],
) -> CharacteristicProjection:
    """CR 608.2j: project only the specified characteristics from a visible object row."""
    if not isinstance(row, ObjectQueryResult):
        raise ObjectQueryError("Expected an ObjectQueryResult")
    return row.project_characteristics(projection)


def characteristic_matches_isolated(
    row: ObjectQueryResult,
    spec: ObjectQuerySpec,
) -> bool:
    """CR 608.2j: evaluate a characteristic-only ObjectQuerySpec solely against its projection.

    Related characteristics and non-characteristic metadata are excluded from the
    projected view and cannot influence the match result.
    """
    if not isinstance(row, ObjectQueryResult) or not isinstance(spec, ObjectQuerySpec):
        raise ObjectQueryError("Expected an ObjectQueryResult and ObjectQuerySpec")
    for field_name, default_value in _NON_CHARACTERISTIC_QUERY_FIELDS:
        if getattr(spec, field_name) != default_value:
            raise ObjectQueryError(
                f"Non-characteristic predicate field {field_name!r} cannot run in isolated characteristic matching"
            )
    proj_spec = CharacteristicProjectionSpec.from_query_spec(spec)
    projection = row.project_characteristics(proj_spec)
    if spec.zones and row.zone not in spec.zones:
        return False
    if not spec.include_phased_out and row.phased_out:
        return False
    if spec.known_to_actor is not None and row.known_to_actor is not spec.known_to_actor:
        return False
    if "types" in proj_spec.characteristics:
        types = frozenset(projection.get("types", ()))
        if (
            not set(spec.types_all).issubset(types)
            or (spec.types_any and types.isdisjoint(spec.types_any))
            or not types.isdisjoint(spec.excluded_types)
        ):
            return False
    if "subtypes" in proj_spec.characteristics:
        subtypes = frozenset(projection.get("subtypes", ()))
        if (
            not set(spec.subtypes_all).issubset(subtypes)
            or (spec.subtypes_any and subtypes.isdisjoint(spec.subtypes_any))
            or not subtypes.isdisjoint(spec.excluded_subtypes)
        ):
            return False
    if "supertypes" in proj_spec.characteristics:
        supertypes = frozenset(projection.get("supertypes", ()))
        if (
            not set(spec.supertypes_all).issubset(supertypes)
            or not supertypes.isdisjoint(spec.excluded_supertypes)
        ):
            return False
    if "colors" in proj_spec.characteristics:
        colors = frozenset(projection.get("colors", ()))
        if (
            not set(spec.colors_all).issubset(colors)
            or (spec.colors_any and set(spec.colors_any).isdisjoint(colors))
            or not colors.isdisjoint(spec.colors_none)
            or (spec.colorless is not None and (not colors) is not spec.colorless)
            or (spec.minimum_color_count is not None and len(colors) < spec.minimum_color_count)
        ):
            return False
    if "keywords" in proj_spec.characteristics:
        keywords = keyword_type_terms(projection.get("keywords", ()))
        if (
            not set(spec.keywords_all).issubset(keywords)
            or not set(spec.keywords_none).isdisjoint(keywords)
        ):
            return False
    if spec.numeric_characteristic is not None:
        power = projection.get("power", None) if "power" in proj_spec.characteristics else None
        toughness = projection.get("toughness", None) if "toughness" in proj_spec.characteristics else None
        if not spec.numeric_characteristic.permits(power=power, toughness=toughness):
            return False
    return True


def controlled_creature_refs(
    host_or_query: Any,
    controller: str,
    *,
    is_creature_fn: Any = None,
    is_creature_row_fn: Any = None,
    is_on_battlefield_fn: Any = None,
    iter_cards_fn: Any = None,
    controller_fn: Any = None,
    use_query_objects: bool = False,
    query_filter_controller: bool = False,
    query_fallback_oid: bool = False,
    pass_host_to_on_battlefield: bool = False,
    dedup: bool = False,
    sort_refs: bool = False,
    cast_ref_str: bool = False,
) -> tuple[str, ...]:
    """Return refs of battlefield creatures controlled by ``controller``."""
    refs: list[str] = []
    if use_query_objects and hasattr(host_or_query, "objects"):
        for row in host_or_query.objects(zones=("battlefield",), controller=controller):
            if query_filter_controller and getattr(row, "controller", None) != controller:
                continue
            if is_creature_row_fn is not None and not is_creature_row_fn(row):
                continue
            ref = getattr(row, "ref", None) or (getattr(row, "object_id", None) if query_fallback_oid else None)
            if isinstance(ref, str) and ref:
                refs.append(ref)
        return tuple(refs)
    if iter_cards_fn is not None:
        cards: Any = iter_cards_fn(host_or_query)
    else:
        state = getattr(host_or_query, "state", None)
        if state is None:
            return ()
        cards = state.cards.values()
    seen: set[str] = set()
    for card in cards:
        ref_raw = getattr(card, "ref", None)
        ref = str(ref_raw or "") if cast_ref_str else ref_raw
        if not isinstance(ref, str) or not ref or (dedup and ref in seen):
            continue
        if is_on_battlefield_fn is not None:
            on_bf = is_on_battlefield_fn(host_or_query, card) if pass_host_to_on_battlefield else is_on_battlefield_fn(card)
            if not on_bf:
                continue
        card_ctrl = controller_fn(card) if controller_fn is not None else getattr(card, "controller", None)
        if card_ctrl != controller:
            continue
        if is_creature_fn is not None and not is_creature_fn(host_or_query, card):
            continue
        if dedup:
            seen.add(ref)
        refs.append(ref)
    if sort_refs:
        refs.sort()
    return tuple(refs)


def is_battlefield_creature(
    host_or_query: Any,
    card: Any,
    *,
    check_phased_out: bool = False,
    casefold_zone: bool = False,
    types_fn: Any = None,
    type_parts_fn: Any = None,
    is_creature_fn: Any = None,
    card_data_fn: Any = None,
    check_ann_is_creature: bool = False,
    ann_card_types_fallback: bool = False,
    ann_added_types_fallback: bool = False,
) -> bool:
    """Return True iff ``card`` is a creature currently on the battlefield."""
    if card is None:
        return False
    zone = getattr(card, "zone", None)
    if (str(zone or "").casefold() if casefold_zone else zone) != "battlefield":
        return False
    if check_phased_out and bool(getattr(card, "phased_out", False)):
        return False
    if is_creature_fn is not None:
        return is_creature_fn(host_or_query, card)
    if card_data_fn is not None:
        from .characteristic_evaluation import type_parts
        tl = str(card_data_fn(host_or_query, card).get("type_line") or "")
        return bool(tl) and "creature" in type_parts(tl)[0]
    if type_parts_fn is not None:
        if "creature" in type_parts_fn(host_or_query, card)[0]:
            return True
    elif types_fn is not None:
        res = types_fn(host_or_query, card)
        types = res[0] if isinstance(res, tuple) else res
        if "creature" in types:
            return True
    else:
        from .characteristic_evaluation import effective_type_line, type_parts
        tl = effective_type_line(host_or_query, card)
        if tl and "creature" in type_parts(tl)[0]:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if check_ann_is_creature and bool(ann.get("is_creature", False)):
            return True
        if ann_card_types_fallback and any(str(t).casefold() == "creature" for t in (ann.get("card_types") or ())):
            return True
        if ann_added_types_fallback:
            extra = ann.get("added_types")
            if isinstance(extra, (list, tuple, set, frozenset)) and any(str(t).casefold() == "creature" for t in extra):
                return True
    return False


__all__ = [
    "CANONICAL_CHARACTERISTIC_NAMES",
    "CharacteristicProjection",
    "CharacteristicProjectionSpec",
    "characteristic_matches_isolated",
    "controlled_creature_refs",
    "is_battlefield_creature",
    "project_object_characteristics",
    "contextual_you",
    "variant_controller",
    "ObjectDescription",
    "ObjectDomain",
    "is_rules_object",
    "stack_domain",
    "ObjectQueryError",
    "ObjectQueryResult",
    "ObjectQuerySpec",
    "exact_numeric_characteristic",
    "count_matching_objects",
    "count_objects",
    "object_matches_query",
    "object_query_result",
    "query_objects",
    "validate_chosen_damage_source_predicate",
]
