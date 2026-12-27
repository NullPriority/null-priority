from __future__ import annotations

from ..life_change import PreparedLifeChangeBatch

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .graveyard_exile import DirectTokenPlan

from ..entry_keyword_grants import EntryKeywordGrant
from ..discard_effect_origin import DiscardEffectOrigin
from ..entry_counters import EffectEntryCounter, IntrinsicEntryCounter
from ..entry_state_conditions import FixedEntryMetric
from ..replacement.entry_counter_types import EntryTimeCounterTypes
from ..replacement.immutable import FrozenMap
from ..counter_permission import ALLOW_ALL_COUNTERS, CounterPermissionSnapshot
from ..replacement_effects import (
    ReplaceableEvent,
    ReplacementBatchChoice,
    ReplacementEffect,
    ReplacementEventBatch,
    ReplacementSelection,
)
from ..zone_trigger_events import ZoneTransitionKind
from ..composition_commander_replacement_model import CommanderZoneComponent,commander_subject_components
from ..composition_zone_replacement_model import CardZoneComponent,card_zone_components
from .entry_admission import BattlefieldEntryAdmission
_EXILE_ZONE = "exile"
_LIBRARY_ZONE = "library"
SUPPORTED_ZONE_DESTINATIONS = frozenset(
    {
        "battlefield",
        "command",
        _EXILE_ZONE,
        "graveyard",
        "hand",
        _LIBRARY_ZONE,
        "outside",
    }
)


class ZoneReplacementError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ZoneDestinationReplacementNode:
    destination: str
    object_kind: str
    owner_relation: str
    replacement_destination: str
    counters: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class ZoneChangeReplacementContext:
    source_ref: str
    source_controller: str
    object_id: str
    object_ref: str
    object_owner: str
    object_controller: str | None
    object_types: tuple[str, ...]
    origin: str
    destination: str
    is_card_object: bool
    component_id: str = ""

    def __post_init__(self) -> None:
        if not all(
            (
                self.source_ref,
                self.source_controller,
                self.object_id,
                self.object_ref,
                self.object_owner,
                self.origin,
                self.destination,
            )
        ):
            raise ZoneReplacementError(
                "Zone replacement context requires stable source and event facts"
            )


@dataclass(frozen=True, slots=True)
class ZoneDestinationIntent:
    handler_id: str
    source_ref: str
    destination: str
    counters: tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class ZoneChangeReplacementResolution:
    batch: ReplacementEventBatch
    event: ReplaceableEvent
    effects: tuple[ReplacementEffect, ...]
    journal: tuple[ReplacementSelection, ...]
    pending: ReplacementBatchChoice | None

    @property
    def destination(self) -> str:
        return str(self.event.payload["destination"])

    @property
    def counter_events(self) -> tuple[ReplaceableEvent, ...]:
        from .zone_preparation_results import zone_counter_events

        return zone_counter_events(self.event)


def _frozen_dynamic_self_entry_amounts(value: Any) -> FrozenMap:
    if not isinstance(value, FrozenMap):
        try:
            value = FrozenMap(value)
        except (TypeError, ValueError) as exc:
            raise ZoneReplacementError(
                "Dynamic self-entry counter amounts must be an object"
            ) from exc
    if any(
        type(key) is not str
        or not key
        or type(amount) is not int
        or amount < 0
        for key, amount in value.items()
    ):
        raise ZoneReplacementError(
            "Dynamic self-entry counter amounts require stable IDs and "
            "nonnegative integers"
        )
    return value


def _validate_cast_option(value: str | None) -> None:
    if value is not None and (type(value) is not str or not value):
        raise ZoneReplacementError(
            "Zone replacement cast option must be nonempty or null"
        )


def _validate_entry_event_flags(*values: Any) -> None:
    if any(type(value) is not bool for value in values):
        raise ZoneReplacementError("Zone replacement event flags must be boolean")


def _frozen_multikicker_payment(value, origin, destination, cast_option):
    if value is None:
        return None
    from ..multikicker_model import validate_multikicker_fact
    try:
        fact = validate_multikicker_fact(value)
    except ValueError as exc:
        raise ZoneReplacementError(str(exc)) from exc
    if origin != 'stack' or destination != 'battlefield' or cast_option != 'kicked':
        raise ZoneReplacementError('Multikicker snapshot requires its resolving spell')
    return FrozenMap(fact)


def _validated_commander_subject_components(subject):
    if type(subject.is_commander) is not bool:
        raise ZoneReplacementError('Zone replacement commander state must be boolean')
    if subject.commander_designation_id=='':
        raise ZoneReplacementError('Commander designation identity cannot be empty')
    if subject.commander_designation_id is not None and not subject.is_commander:
        raise ZoneReplacementError('Only a commander subject may carry a designation')
    try:return commander_subject_components(subject.commander_components,is_commander=subject.is_commander,owner=subject.owner)
    except ValueError as exc:raise ZoneReplacementError(str(exc)) from exc


def _validated_prospective_types(subject):
    object_types = tuple(sorted(set(subject.object_types)))
    if any(type(value) is not str or not value for value in object_types):
        raise ZoneReplacementError("Zone replacement subject types must be canonical strings")
    if type(subject.granted_read_ahead_chapters) is not tuple:
        raise ZoneReplacementError("Granted Read Ahead chapters require an immutable tuple")
    if subject.granted_read_ahead_chapters:
        from ..read_ahead import read_ahead_entry_handler_descriptor

        if subject.destination != "battlefield" or not subject.is_card_object or "saga" not in subject.object_types:
            raise ZoneReplacementError("Granted Read Ahead requires a physical Saga entering the battlefield")
        read_ahead_entry_handler_descriptor(subject.granted_read_ahead_chapters)
    counter_view = subject.entry_time_counter_types
    if counter_view is not None and (
        not isinstance(counter_view, EntryTimeCounterTypes)
        or (subject.origin, subject.destination) != ("stack", "battlefield")
        or counter_view.without_counter != object_types
    ):
        raise ZoneReplacementError("Time-counter type preview must match the prospective stack entry")
    return object_types


def _validate_discard_replacement_origin(subject):
    origin = subject.discard_effect_origin
    if origin is not None and (
        not isinstance(origin, DiscardEffectOrigin) or subject.origin != "hand"
        or subject.destination != "graveyard" or subject.transition_kind is not ZoneTransitionKind.DISCARD
    ):
        raise ZoneReplacementError("Discard replacement provenance requires its original hand discard")


@dataclass(frozen=True, slots=True)
class ZoneChangeSubjectSnapshot:
    object_id: str
    object_ref: str
    logical_object_id: str
    owner: str
    controller: str | None
    origin: str
    destination: str
    destination_controller: str | None
    entry_face_id: str
    object_types: tuple[str, ...]
    is_card_object: bool
    transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY
    is_commander: bool = False
    commander_designation_id: str | None = None
    requested_tapped: bool = False
    entry_pay_life: bool | None = None
    opponent_count: int = 0
    controller_basic_land_types: tuple[str, ...] = ()
    entry_condition_metrics: FrozenMap = field(default_factory=FrozenMap)
    opponent_was_dealt_damage_this_turn: bool = False
    mana_colors_spent: tuple[str, ...] = ()
    intrinsic_entry_counters: tuple[IntrinsicEntryCounter, ...] = ()
    effect_entry_counters: tuple[EffectEntryCounter, ...] = ()
    self_entry_counter_amounts: FrozenMap = field(default_factory=FrozenMap)
    cast_option: str | None = None
    multikicker_paid: FrozenMap | None = None
    prospective_subject: bool = False
    counter_permissions: CounterPermissionSnapshot = ALLOW_ALL_COUNTERS
    object_colors: tuple[str, ...] | None = None
    commander_components: tuple[CommanderZoneComponent,...] = ()
    card_components: tuple[CardZoneComponent,...] = ()
    active_players: tuple[str,...] = ()
    entry_time_counter_types: EntryTimeCounterTypes | None = None
    discard_effect_origin: DiscardEffectOrigin | None = None
    granted_read_ahead_chapters: tuple[int, ...] = ()
    entry_admission: BattlefieldEntryAdmission | None = None
    # Older fixed-only subjects retain the boolean fact without a magnitude.
    opponent_damage_total_this_turn: int | None = None

    def __post_init__(self) -> None:
        if self.entry_admission is not None and (
            not isinstance(self.entry_admission, BattlefieldEntryAdmission)
            or not self.entry_admission.matches(
                object_id=self.object_id, logical_object_id=self.logical_object_id,
                origin=self.origin, destination=self.destination,
            )
        ):
            raise ZoneReplacementError("Entry admission must retain the exact original subject")
        _validate_discard_replacement_origin(self)
        if (type(self.active_players) is not tuple or any(type(p) is not str or not p for p in self.active_players)
                or len(set(self.active_players))!=len(self.active_players)):
            raise ZoneReplacementError('Entry participants must be distinct captured player identities')
        object.__setattr__(self,'commander_components',_validated_commander_subject_components(self))
        if not isinstance(self.card_components,(list,tuple)):
            raise ZoneReplacementError('Physical card scope must be an array of captured identities')
        if self.card_components:
            if self.is_card_object or self.origin!='battlefield':
                raise ZoneReplacementError('Only departing token permanents carry physical card scope')
            try:object.__setattr__(self,'card_components',card_zone_components(self.card_components))
            except ValueError as exc:raise ZoneReplacementError(str(exc)) from exc
        else:object.__setattr__(self,'card_components',())
        if not isinstance(self.counter_permissions, CounterPermissionSnapshot):
            raise ZoneReplacementError('Entry counter permissions require a typed immutable snapshot')
        required = (
            self.object_id,
            self.object_ref,
            self.logical_object_id,
            self.owner,
            self.origin,
            self.destination,
            self.entry_face_id,
        )
        if any(type(value) is not str or not value for value in required):
            raise ZoneReplacementError(
                "Zone replacement subjects require stable pre-move identity"
            )
        if self.controller == "" or self.destination_controller == "":
            raise ZoneReplacementError(
                "Zone replacement controllers cannot be empty"
            )
        if self.destination not in SUPPORTED_ZONE_DESTINATIONS:
            raise ZoneReplacementError(
                "Zone replacement subjects require a supported destination"
            )
        object.__setattr__(self, "object_types", _validated_prospective_types(self))
        entry_counters = tuple(self.intrinsic_entry_counters)
        if any(
            not isinstance(value, IntrinsicEntryCounter)
            for value in entry_counters
        ):
            raise ZoneReplacementError(
                "Zone replacement entry counters must be typed instructions"
            )
        object.__setattr__(
            self, "intrinsic_entry_counters", entry_counters
        )
        effect_entry_counters = tuple(self.effect_entry_counters)
        if any(
            not isinstance(value, EffectEntryCounter)
            for value in effect_entry_counters
        ):
            raise ZoneReplacementError(
                "Zone replacement effect entry counters must be typed instructions"
            )
        object.__setattr__(
            self,
            "effect_entry_counters",
            effect_entry_counters,
        )
        object.__setattr__(
            self,
            "self_entry_counter_amounts",
            _frozen_dynamic_self_entry_amounts(
                self.self_entry_counter_amounts
            ),
        )
        _validate_cast_option(self.cast_option)
        object.__setattr__(self, 'multikicker_paid', _frozen_multikicker_payment(
            self.multikicker_paid, self.origin, self.destination, self.cast_option))
        if type(self.is_card_object) is not bool:
            raise ZoneReplacementError(
                "Zone replacement card-object state must be boolean"
            )
        if not isinstance(self.transition_kind, ZoneTransitionKind):
            raise ZoneReplacementError(
                "Zone replacement transition kind must be typed"
            )
        if type(self.requested_tapped) is not bool:
            raise ZoneReplacementError(
                "Zone replacement requested tapped state must be boolean"
            )
        if self.entry_pay_life is not None and (
            type(self.entry_pay_life) is not bool
        ):
            raise ZoneReplacementError(
                "Zone replacement entry life choice must be boolean or null"
            )
        if type(self.opponent_count) is not int or self.opponent_count < 0:
            raise ZoneReplacementError(
                "Zone replacement opponent count must be nonnegative"
            )
        self._freeze_entry_context()

    def _freeze_entry_context(self) -> None:
        basic_types = tuple(sorted(set(self.controller_basic_land_types)))
        if any(
            type(value) is not str or not value for value in basic_types
        ):
            raise ZoneReplacementError(
                "Zone replacement controlled basic land types must be strings"
            )
        object.__setattr__(
            self,
            "controller_basic_land_types",
            basic_types,
        )
        metrics = self.entry_condition_metrics
        if not isinstance(metrics, FrozenMap):
            try:
                metrics = FrozenMap(metrics)
            except (TypeError, ValueError) as exc:
                raise ZoneReplacementError(
                    "Zone replacement entry metrics must be an object"
                ) from exc
        allowed_entry_metrics = {metric.value for metric in FixedEntryMetric}
        if any(key not in allowed_entry_metrics for key in metrics):
            raise ZoneReplacementError(
                "Zone replacement entry metric keys are outside the closed "
                "vocabulary"
            )
        if any(
            type(value) is not int
            or (
                value < 0
                and key != FixedEntryMetric.MINIMUM_PLAYER_LIFE.value
            )
            for key, value in metrics.items()
        ):
            raise ZoneReplacementError(
                "Zone replacement entry metrics must be nonnegative integers"
            )
        object.__setattr__(self, "entry_condition_metrics", metrics)
        _validate_entry_event_flags(self.opponent_was_dealt_damage_this_turn, self.prospective_subject)
        damage = self.opponent_damage_total_this_turn
        if damage is not None:
            if type(damage) is not int or damage < 0:
                raise ZoneReplacementError("Opponent damage must be a nonnegative integer")
            if not damage and self.opponent_was_dealt_damage_this_turn:
                raise ZoneReplacementError("Opponent damage disagrees with the entry condition")
            object.__setattr__(self, "opponent_was_dealt_damage_this_turn", damage > 0)
        mana_colors = tuple(self.mana_colors_spent)
        if any(
            type(value) is not str or value not in "WUBRG"
            for value in mana_colors
        ) or len(mana_colors) != len(set(mana_colors)):
            raise ZoneReplacementError(
                "Zone replacement cast colors must be distinct WUBRG symbols"
            )
        object.__setattr__(
            self,
            "mana_colors_spent",
            tuple(color for color in "WUBRG" if color in mana_colors),
        )

    @property
    def chooser(self) -> str:
        return self.controller or self.owner


@dataclass(frozen=True, slots=True)
class ZoneChangeReplacementSnapshot:
    revision: int
    event_sequence: int
    apnap_order: tuple[str, ...]
    source_refs: tuple[str, ...]
    subjects: tuple[ZoneChangeSubjectSnapshot, ...]
    effects: tuple[ReplacementEffect, ...]
    devour_candidates: tuple[ZoneChangeSubjectSnapshot,...] = ()

    def __post_init__(self) -> None:
        if type(self.revision) is not int or self.revision < 0:
            raise ZoneReplacementError(
                "Zone replacement snapshots require a nonnegative revision"
            )
        if type(self.event_sequence) is not int or self.event_sequence < 0:
            raise ZoneReplacementError(
                "Zone replacement snapshots require a nonnegative event sequence"
            )
        order = tuple(self.apnap_order)
        if (
            not order
            or any(not value for value in order)
            or len(order) != len(set(order))
        ):
            raise ZoneReplacementError(
                "Zone replacement snapshots require a complete APNAP order"
            )
        source_refs = tuple(sorted(set(self.source_refs)))
        if any(type(value) is not str or not value for value in source_refs):
            raise ZoneReplacementError(
                "Zone replacement snapshots require stable source refs"
            )
        subjects = tuple(self.subjects)
        object_ids = [subject.object_id for subject in subjects]
        if not subjects or len(object_ids) != len(set(object_ids)):
            raise ZoneReplacementError(
                "Zone replacement snapshots require unique affected objects"
            )
        effects = tuple(self.effects)
        if any(not isinstance(effect, ReplacementEffect) for effect in effects):
            raise ZoneReplacementError(
                "Zone replacement snapshots require typed effects"
            )
        effect_ids = [effect.effect_id for effect in effects]
        if len(effect_ids) != len(set(effect_ids)):
            raise ZoneReplacementError(
                "Zone replacement snapshot effect IDs must be unique"
            )
        object.__setattr__(self, "apnap_order", order)
        object.__setattr__(self, "source_refs", source_refs)
        object.__setattr__(self, "subjects", subjects)
        object.__setattr__(self, "effects", effects)
        candidates=tuple(self.devour_candidates)
        if (any(not isinstance(v,ZoneChangeSubjectSnapshot) or v.origin!='battlefield' or v.destination!='graveyard'
                or v.transition_kind is not ZoneTransitionKind.SACRIFICE for v in candidates)
                or len({v.object_id for v in candidates})!=len(candidates)):
            raise ZoneReplacementError('Devour candidates require distinct captured battlefield sacrifice subjects')
        object.__setattr__(self,'devour_candidates',candidates)


@dataclass(frozen=True, slots=True)
class PreparedZoneChange:
    object_id: str
    logical_object_id: str
    origin: str
    requested_destination: str
    destination_controller: str | None
    entry_face_id: str
    state_revision: int
    event_sequence: int
    destination: str
    transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY
    requested_tapped: bool = False
    requested_entry_pay_life: bool | None = None
    entry_tapped: bool = False
    entry_life_payment: int = 0
    read_ahead_chapter: int | None = None
    entry_chosen_color: str | None = None
    entry_chosen_creature_type: str | None = None
    event: ReplaceableEvent | None = None
    effects: tuple[ReplacementEffect, ...] = ()
    counter_events: tuple[ReplaceableEvent, ...] = ()
    keyword_grants: tuple[EntryKeywordGrant, ...] = ()
    journal: tuple[ReplacementSelection, ...] = ()
    devour_sacrifices: tuple[PreparedZoneChange,...] = ()
    graveyard_copy_exiles: tuple[PreparedZoneChange,...] = ()
    entry_land_discard: PreparedZoneChange | None = None
    entry_basic_land_sacrifice: PreparedZoneChange | None = None
    entry_chosen_card_name: str | None = None
    replacement_life: PreparedLifeChangeBatch | None = None
    entry_admission: BattlefieldEntryAdmission | None = None
    direct_token_plan: DirectTokenPlan | None = None

    @property
    def entry_prohibited(self) -> bool:
        return self.entry_admission is not None and self.entry_admission.prohibited

    @property
    def entry_chosen_basic_land_type(self) -> str | None:
        return (None if self.event is None or self.destination != "battlefield"
                else self.event.payload.get("entry_chosen_basic_land_type"))

    @property
    def entry_chosen_number(self) -> str | None:
        return (None if self.event is None or self.destination != "battlefield"
                else self.event.payload.get("entry_chosen_number"))

    @property
    def entry_chosen_faction(self) -> str | None:
        return None if self.event is None else self.event.payload.get("entry_chosen_faction")

    @property
    def entry_chosen_jeskai_temur_faction(self) -> str | None:
        return (None if self.event is None
                else self.event.payload.get("entry_chosen_jeskai_temur_faction"))

    @property
    def entry_chosen_temur_sultai_faction(self) -> str | None:
        return None if self.event is None else self.event.payload.get("entry_chosen_temur_sultai_faction")

    @property
    def resolved_destination_controller(self) -> str | None:
        if self.event is None or self.destination != "battlefield":
            return self.destination_controller
        from ..entry_designations import ENTRY_OPPONENT_FIELD, EntryOpponentChoice

        raw_choice = self.event.payload.get(ENTRY_OPPONENT_FIELD)
        if raw_choice is not None:
            choice = EntryOpponentChoice.from_dict(raw_choice)
            if choice.changes_entry_controller:
                return choice.seat
        return self.event.payload["destination_controller"]

    def __post_init__(self) -> None:
        if self.entry_admission is not None and (
            not isinstance(self.entry_admission, BattlefieldEntryAdmission)
            or not self.entry_admission.matches(
                object_id=self.object_id, logical_object_id=self.logical_object_id,
                origin=self.origin, destination=self.requested_destination,
            )
            or self.entry_prohibited and (self.destination != self.origin or self.journal
                                           or self.entry_life_payment or self.counter_events)
        ):
            raise ZoneReplacementError("Prepared entry admission must retain the exact original attempt")
        sacrifices=tuple(self.devour_sacrifices)
        if (any(not isinstance(v,PreparedZoneChange) or v.devour_sacrifices or v.origin!='battlefield'
                or v.requested_destination!='graveyard' or v.transition_kind is not ZoneTransitionKind.SACRIFICE
                or v.state_revision!=self.state_revision for v in sacrifices)
                or len({v.object_id for v in sacrifices})!=len(sacrifices)):
            raise ZoneReplacementError('Prepared Devour sacrifices require one captured nonrecursive simultaneous zone batch')
        object.__setattr__(self,'devour_sacrifices',sacrifices)
        required = (
            self.object_id,
            self.logical_object_id,
            self.origin,
            self.requested_destination,
            self.entry_face_id,
            self.destination,
        )
        if any(type(value) is not str or not value for value in required):
            raise ZoneReplacementError(
                "Prepared zone changes require an exact transition identity"
            )
        if self.destination_controller == "":
            raise ZoneReplacementError(
                "Prepared zone-change controllers cannot be empty"
            )
        if not isinstance(self.transition_kind, ZoneTransitionKind):
            raise ZoneReplacementError(
                "Prepared zone-change transition kind must be typed"
            )
        if (
            type(self.state_revision) is not int
            or self.state_revision < 0
            or type(self.event_sequence) is not int
            or self.event_sequence < 0
        ):
            raise ZoneReplacementError(
                "Prepared zone changes require nonnegative state coordinates"
            )
        if self.requested_destination not in SUPPORTED_ZONE_DESTINATIONS or (
            self.destination not in SUPPORTED_ZONE_DESTINATIONS
        ):
            raise ZoneReplacementError(
                "Prepared zone changes require supported destinations"
            )
        if type(self.requested_tapped) is not bool:
            raise ZoneReplacementError(
                "Prepared requested tapped state must be boolean"
            )
        if self.requested_entry_pay_life is not None and (
            type(self.requested_entry_pay_life) is not bool
        ):
            raise ZoneReplacementError(
                "Prepared entry life choice must be boolean or null"
            )
        if type(self.entry_tapped) is not bool:
            raise ZoneReplacementError(
                "Prepared entry tapped state must be boolean"
            )
        if type(self.entry_life_payment) is not int or (
            self.entry_life_payment < 0
        ):
            raise ZoneReplacementError(
                "Prepared entry life payment must be nonnegative"
            )
        if self.read_ahead_chapter is not None and (
            type(self.read_ahead_chapter) is not int
            or self.read_ahead_chapter < 1
        ):
            raise ZoneReplacementError(
                "Prepared Read Ahead chapter must be positive or null"
            )
        if not isinstance(self.event, ReplaceableEvent):
            raise ZoneReplacementError(
                "Prepared zone changes require a typed resolved event"
            )
        from ..rules.graveyard_entry_copy import GRAVEYARD_COPY_PAIRS_FIELD, GraveyardCopyPair
        from ..rules.linked_graveyard_entry import linked_graveyard_entry_actual_exiles, linked_graveyard_entry_choices
        exiles=tuple(self.graveyard_copy_exiles)
        selected_exiles=tuple(card for row in self.event.payload.get(GRAVEYARD_COPY_PAIRS_FIELD,())
            for card in GraveyardCopyPair.from_dict(row["pair"]).cards)
        selected_exiles += tuple(card for choice in linked_graveyard_entry_choices(self.event) for card in choice.cards)
        if (len(exiles)!=len(selected_exiles) or len({card.object_id for card in selected_exiles})!=len(exiles)
                or any(not isinstance(plan,PreparedZoneChange) or plan.devour_sacrifices or plan.graveyard_copy_exiles
                    or plan.origin!="graveyard" or plan.requested_destination!="exile"
                    or plan.state_revision!=self.state_revision or plan.object_id!=card.object_id
                    or plan.logical_object_id!=card.incarnation or plan.event.payload.get("object_ref")!=card.ref
                    for plan,card in zip(exiles,selected_exiles,strict=True))):
            raise ZoneReplacementError("Prepared graveyard copy exiles differ from their selected incarnations")
        try:
            linked_graveyard_entry_actual_exiles(self.event, exiles)
        except ValueError as exc:
            raise ZoneReplacementError(str(exc)) from exc
        object.__setattr__(self,"graveyard_copy_exiles",exiles)
        if self.entry_land_discard is not None:
            from ..rules.entry_land_discard import require_prepared_discard

            require_prepared_discard(self, self.entry_land_discard)
        if self.entry_basic_land_sacrifice is not None:
            from ..rules.entry_basic_land_sacrifice import require_prepared_sacrifice

            require_prepared_sacrifice(self, self.entry_basic_land_sacrifice)
        from ..devour import DevourProposal
        selected={}
        for value in self.event.payload.get('devour_proposals',()):
            proposal=DevourProposal.from_dict(value)
            for obj in proposal.objects:
                if obj.object_id in selected:raise ZoneReplacementError('Prepared Devour repeats a sacrifice incarnation')
                selected[obj.object_id]=(obj,proposal.controller)
        if set(selected)!={v.object_id for v in sacrifices}:raise ZoneReplacementError('Prepared Devour sacrifices differ from its selected identities')
        for sacrifice in sacrifices:
            obj,controller=selected[sacrifice.object_id]
            if (sacrifice.logical_object_id!=obj.logical_object_id or sacrifice.event.payload.get('object_ref')!=obj.ref
                    or sacrifice.event.affected_object is None or sacrifice.event.affected_object.controller!=controller):
                raise ZoneReplacementError('Prepared Devour sacrifice lost its selected controller or incarnation')
        from ..entry_designations import ENTRY_CARD_NAME_FIELD, EntryDesignationKind, validate_bound_entry_card_name, validate_designation
        if self.entry_chosen_card_name is not None:
            try:
                name = validate_bound_entry_card_name(self.entry_chosen_card_name)
                if self.event is None or self.event.payload.get(ENTRY_CARD_NAME_FIELD) != name:
                    raise ValueError("The prepared name does not match its original entry choice")
            except ValueError as exc:
                raise ZoneReplacementError(str(exc)) from exc
        for kind, value in (
            (EntryDesignationKind.COLOR, self.entry_chosen_color),
            (EntryDesignationKind.NUMBER_ONE_TO_TEN, self.entry_chosen_number),
            (EntryDesignationKind.CREATURE_TYPE, self.entry_chosen_creature_type),
            (EntryDesignationKind.BASIC_LAND_TYPE, self.entry_chosen_basic_land_type),
            (EntryDesignationKind.FACTION, self.entry_chosen_faction),
            (EntryDesignationKind.JESKAI_TEMUR_FACTION, self.entry_chosen_jeskai_temur_faction),
            (EntryDesignationKind.TEMUR_SULTAI_FACTION, self.entry_chosen_temur_sultai_faction),
        ):
            if value is not None:
                try:
                    validate_designation(kind, value)
                except ValueError as exc:
                    raise ZoneReplacementError(str(exc)) from exc
        for field_name, values, value_type in (
            ("effects", tuple(self.effects), ReplacementEffect),
            ("counter events", tuple(self.counter_events), ReplaceableEvent),
            ("keyword grants", tuple(self.keyword_grants), EntryKeywordGrant),
            ("journal", tuple(self.journal), ReplacementSelection),
        ):
            if any(not isinstance(value, value_type) for value in values):
                raise ZoneReplacementError(
                    f"Prepared zone-change {field_name} must be typed"
                )
