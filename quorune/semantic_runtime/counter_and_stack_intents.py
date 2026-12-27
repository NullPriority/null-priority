from __future__ import annotations

from ..stack_spell_copy_model import PermanentSpellCopySpec
from ..counter_placement_sets import validate_counter_set_recipient_authority
from ..announced_counter_allocation import validate_bound_counter_shares
from .zone_move_intent import (
    MillCardsIntent, ZoneMoveIntent, ExilePublicGraveyardCardIntent, MovePublicZoneSetIntent,
    MoveObjectsSimultaneouslyIntent, _freeze_replacement_selections,
)
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, TYPE_CHECKING, TypeAlias
from ..affected_permanents import AffectedPermanentSetSpec
from ..native_rules import native
from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap, thaw_value
from .context import SemanticSourceContext

if TYPE_CHECKING:
        from ..stack_counter import CounterActivationProhibition


@dataclass(frozen=True, slots=True)
class PlaceCountersIntent:
    actor: str
    object_refs: tuple[str, ...]
    counter_name: str | None
    amount: int | Literal["existing_named_counter_count","existing_all_counter_counts"]
    reason: str
    source_ref: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    effect_generated: bool = True
    ordered_cost_version: int | None = None

    def __post_init__(self) -> None:
        if self.ordered_cost_version is not None and (
            type(self.ordered_cost_version) is not int or self.ordered_cost_version != 2
            or self.effect_generated is not False or type(self.amount) is not int or self.amount != 1
        ):
            raise ValueError("Ordered counter cost occurrences require explicit version two")
        if type(self.effect_generated) is not bool:
            raise ValueError("Counter placement provenance must be boolean")
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                tuple(self.replacement_selections),
                family="Counter placement",
            ),
        )

@dataclass(frozen=True, slots=True)
class RemoveCountersIntent:
    actor: str
    object_ref: str
    counter_name: str
    amount: int
    reason: str
    source_ref: str | None = None
    gain_life_from_removed: bool = False
    mana_from_removed_charge: bool = False

    def __post_init__(self) -> None:
        normalized = (
            " ".join(self.counter_name.casefold().split())
            if type(self.counter_name) is str
            else ""
        )
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.object_ref, normalized, self.reason)
        ):
            raise ValueError(
                "Counter-removal intents require actor, object, counter, and reason"
            )
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError(
                "Counter-removal intent amount must be a positive exact integer"
            )
        if self.source_ref is not None and (
            type(self.source_ref) is not str or not self.source_ref
        ):
            raise ValueError(
                "Counter-removal intent source must be a nonempty reference"
            )
        if (type(self.gain_life_from_removed) is not bool or self.gain_life_from_removed
                and (self.source_ref != self.object_ref or normalized != "+1/+1")):
            raise ValueError("Life from counter removal requires the original source's +1/+1 counters")
        if (type(self.mana_from_removed_charge) is not bool or self.mana_from_removed_charge
                and (self.gain_life_from_removed or self.source_ref != self.object_ref or normalized != "charge")):
            raise ValueError("Mana from counter removal requires only the original source's charge counters")
        object.__setattr__(self, "counter_name", normalized)

@dataclass(frozen=True, slots=True)
class CounterPlacementAmount:
    counter_name: str
    amount: int

    def __post_init__(self) -> None:
        normalized = (
            " ".join(self.counter_name.casefold().split())
            if type(self.counter_name) is str
            else ""
        )
        if not normalized or type(self.amount) is not int or self.amount <= 0:
            raise ValueError(
                "Counter batch entries require a name and positive exact amount"
            )
        object.__setattr__(self, "counter_name", normalized)

@dataclass(frozen=True, slots=True)
class PlaceCounterBatchIntent:
    actor: str
    object_ref: str
    placements: tuple[CounterPlacementAmount, ...]
    reason: str
    source_ref: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    paired_source_ref: str | None = None
    recipient_identity: str | None = None
    source_departure: bool = False
    graveyard_cost: bool = False

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.object_ref, self.reason)
        ):
            raise ValueError(
                "Counter batch intents require actor, object, and reason"
            )
        if self.source_ref is not None and (
            type(self.source_ref) is not str or not self.source_ref
        ):
            raise ValueError("Counter batch source must be a nonempty reference")
        if self.paired_source_ref is not None and (
            type(self.paired_source_ref) is not str or not self.paired_source_ref
            or self.paired_source_ref == self.object_ref or self.paired_source_ref != self.source_ref
        ):
            raise ValueError("The paired source must be a distinct original battlefield reference")
        placements = tuple(self.placements)
        if type(self.source_departure) is not bool or (
            self.source_departure and self.paired_source_ref is not None
        ):
            raise ValueError("A source departure requires a typed, unpaired counter batch")
        if self.recipient_identity is not None and (
            type(self.recipient_identity) is not str
            or not self.recipient_identity
            or self.paired_source_ref is not None
        ):
            raise ValueError("A departure counter batch pins one original controlled recipient")
        if type(self.graveyard_cost) is not bool:
            raise ValueError("Graveyard-cost counter batch requires a typed scope")
        if any(not isinstance(value, CounterPlacementAmount) for value in placements):
            raise ValueError("Counter batch placements require typed amounts")
        if self.graveyard_cost:
            from ..rules.graveyard_counter_batch import PLACEMENTS

            allowed_count = (
                self.source_ref is not None and self.recipient_identity is None and self.paired_source_ref is None
                and not self.source_departure
                and tuple((value.counter_name, value.amount) for value in placements) == PLACEMENTS
            )
        elif self.recipient_identity is not None or self.source_departure:
            allowed_count = bool(placements)
        else:
            allowed_count = 2 <= len(placements) <= 3
        if not allowed_count:
            raise ValueError("Counter batch placements do not match their exact source shape")
        names = [value.counter_name for value in placements]
        if len(names) != len(set(names)):
            raise ValueError("Counter batch kinds must be distinct")
        object.__setattr__(self, "placements", placements)
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                tuple(self.replacement_selections),
                family="Counter batch placement",
            ),
        )

    @property
    def object_refs(self) -> tuple[str, ...]:
        if self.paired_source_ref is None:
            return (self.object_ref,)
        return (self.object_ref, self.paired_source_ref)

@dataclass(frozen=True, slots=True)
class PlaceCountersOnSetIntent:
    actor: str
    spec: AffectedPermanentSetSpec
    counter_name: str
    amount: int | Literal["existing_named_counter_count"]
    reason: str
    source_ref: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    paired_loyalty_source: tuple[str, str] | None = None
    source_and_subtype_identity: tuple[str, str] | None = None
    declared_attack_members: tuple[tuple[str, str], ...] | None = None
    paired_loyalty_includes_source: bool = False
    rules_name: str | None = None

    def __post_init__(self) -> None:
        normalized = (
            " ".join(self.counter_name.casefold().split())
            if type(self.counter_name) is str
            else ""
        )
        native.validate_counter_set_actor_and_reason(self.actor, normalized, self.reason)
        if not isinstance(self.spec, AffectedPermanentSetSpec):
            raise ValueError("Counter-set intents require a typed affected set")
        native.validate_counter_set_price_and_source(self.amount, self.source_ref, self.spec.exclude_source)
        if self.rules_name is not None:
            from ..counter_placement_sets import controlled_counter_subjects

            if (type(self.rules_name) is not str or not self.rules_name.strip()
                    or self.rules_name != self.rules_name.strip() or normalized != "+1/+1"
                    or self.spec != controlled_counter_subjects("creature")
                    or self.paired_loyalty_source is not None or self.paired_loyalty_includes_source
                    or self.source_and_subtype_identity is not None or self.declared_attack_members is not None
                    or type(self.amount) is not int or self.amount <= 0 or not self.source_ref):
                raise ValueError("Named placement requires a single controlled creature cohort")
        members = validate_counter_set_recipient_authority(self, normalized)
        object.__setattr__(self, "declared_attack_members", members)
        object.__setattr__(self, "counter_name", normalized)
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                tuple(self.replacement_selections),
                family="Counter-set placement",
            ),
        )

@dataclass(frozen=True, slots=True)
class PlaceCountersOnTargetsIntent:
    actor: str
    object_refs: tuple[str, ...]
    maximum_targets: int
    counter_name: str
    amount: int | Literal["existing_named_counter_count"]
    reason: str
    source_ref: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    target_shares: FrozenMap | None = None
    resolution_allocation_version: int | None = None

    def __post_init__(self) -> None:
        refs = tuple(self.object_refs)
        normalized = (
            " ".join(self.counter_name.casefold().split())
            if type(self.counter_name) is str
            else ""
        )
        if any(
            type(value) is not str or not value
            for value in (self.actor, normalized, self.reason)
        ):
            raise ValueError(
                "Counter-target intents require actor, counter, and reason"
            )
        if (
            type(self.maximum_targets) is not int
            or self.maximum_targets <= 0
            or len(refs) > self.maximum_targets
            or any(type(ref) is not str or not ref for ref in refs)
            or len(refs) != len(set(refs))
        ):
            raise ValueError(
                "Counter-target intents require unique refs within a positive maximum"
            )
        if self.amount != "existing_named_counter_count" and (type(self.amount) is not int or self.amount <= 0):
            raise ValueError(
                "Counter-target intent amount must be a positive exact integer"
            )
        if self.source_ref is not None and (
            type(self.source_ref) is not str or not self.source_ref
        ):
            raise ValueError(
                "Counter-target intent source must be a nonempty reference"
            )
        if self.resolution_allocation_version is not None and self.target_shares is None:
            raise ValueError("A resolution allocation requires the sealed shares")
        if self.target_shares is not None:
            shares = validate_bound_counter_shares(
                self.target_shares, refs=refs, counter_name=normalized,
                amount=self.amount, maximum_targets=self.maximum_targets,
                resolution_allocation_version=self.resolution_allocation_version,
            )
            object.__setattr__(self, "target_shares", shares)
        object.__setattr__(self, "object_refs", refs)
        object.__setattr__(self, "counter_name", normalized)
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                tuple(self.replacement_selections),
                family="Counter-target placement",
            ),
        )

@dataclass(frozen=True, slots=True)
class PlacePlayerCountersIntent:
    actor: str
    player_ids: tuple[str, ...]
    counter_name: str | None
    amount: int | str
    reason: str
    source_ref: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()

    def __post_init__(self) -> None:
        from ..counter_names import ALL_COUNTER_AMOUNTS

        if not isinstance(self.player_ids, (list, tuple)):
            raise ValueError(
                "Player counter intent subjects must be an ordered sequence"
            )
        players = tuple(self.player_ids)
        all_kinds = self.amount == ALL_COUNTER_AMOUNTS
        if all_kinds:
            if self.counter_name is not None or players != (self.actor,):
                raise ValueError("All-kind player counter doubling requires the controller alone")
            normalized = None
        else:
            if type(self.counter_name) is not str or not self.counter_name.strip():
                raise ValueError("Player counter intents require a named counter")
            normalized = " ".join(self.counter_name.casefold().split())
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.reason)
        ):
            raise ValueError(
                "Player counter intents require actor, counter, and reason"
            )
        if (
            not players
            or any(type(player) is not str or not player for player in players)
            or len(players) != len(set(players))
        ):
            raise ValueError(
                "Player counter intent subjects must be unique nonempty seats"
            )
        if not all_kinds and (type(self.amount) is not int or self.amount <= 0):
            raise ValueError(
                "Player counter intent amount must be a positive integer"
            )
        if self.source_ref is not None and (
            type(self.source_ref) is not str or not self.source_ref
        ):
            raise ValueError(
                "Player counter intent source must be a nonempty reference"
            )
        object.__setattr__(self, "player_ids", players)
        object.__setattr__(self, "counter_name", normalized)
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                tuple(self.replacement_selections),
                family="Player counter placement",
            ),
        )

@dataclass(frozen=True, slots=True)
class CounterStackIntent:
    actor: str
    stack_ref: str
    reason: str
    countered_by: str
    counter_destination: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    source_controller: str | None = None
    ability_source_loss: SemanticSourceContext | None = None
    ability_source_destroy: SemanticSourceContext | None = None
    activation_prohibition: CounterActivationProhibition | None = None

    def __post_init__(self) -> None:
        if self.activation_prohibition is not None:
            from ..stack_counter import CounterActivationProhibition

            if (not isinstance(self.activation_prohibition, CounterActivationProhibition)
                    or self.ability_source_loss is not None
                    or self.ability_source_destroy is not None
                    or self.counter_destination is not None):
                raise ValueError("The resolved activation prohibition requires one ordinary counter instruction")
        if self.ability_source_loss is not None and (
            not isinstance(self.ability_source_loss, SemanticSourceContext)
            or self.ability_source_destroy is not None
            or self.counter_destination is not None
        ):
            raise ValueError("Countered ability source loss requires a typed plain-counter source")
        if self.ability_source_destroy is not None and (
            not isinstance(self.ability_source_destroy, SemanticSourceContext)
            or self.counter_destination is not None
        ):
            raise ValueError("Countered ability source destruction requires a typed plain-counter source")
        if self.source_controller is not None and (type(self.source_controller) is not str or not self.source_controller):
            raise ValueError("Counter source controller must be a player identity")
        if self.counter_destination is not None:
            from ..zone_trigger_events import counter_destination_fields

            counter_destination_fields(self.counter_destination)
        elif self.replacement_selections:
            raise ValueError("Counter replacement selections require a represented destination")
        object.__setattr__(self, "replacement_selections",
            _freeze_replacement_selections(self.replacement_selections, family="Countered spell"))

@dataclass(frozen=True, slots=True)
class EliminatePlayersIntent:
    actor: str
    players: tuple[str, ...]
    reason: str

@dataclass(frozen=True, slots=True)
class SimultaneousResultIntent(EliminatePlayersIntent):
    """One instruction, never a sequence of independently resolved effects."""

    win_for_actor: bool

@dataclass(frozen=True, slots=True)
class WinGameIntent:
    actor: str
    player: str

@dataclass(frozen=True, slots=True)
class CopyStackItemIntent:
    actor: str
    controller: str
    target_stack_ref: str
    targets: tuple[str, ...]
    target_groups: FrozenMap
    reason: str
    target_snapshots: FrozenMap | None = None
    copy_source: FrozenMap | None = None
    permanent_copy: PermanentSpellCopySpec | None = None

    def __post_init__(self) -> None:
        if self.permanent_copy is not None and not isinstance(self.permanent_copy, PermanentSpellCopySpec):
            raise ValueError("A permanent spell copy requires a typed exception")
        if self.copy_source is not None and not isinstance(self.copy_source,FrozenMap):object.__setattr__(self,'copy_source',FrozenMap(self.copy_source))
        if self.target_snapshots is not None and not isinstance(self.target_snapshots, FrozenMap):
            object.__setattr__(self, "target_snapshots", FrozenMap(self.target_snapshots))
        if not isinstance(self.target_groups, FrozenMap):
            object.__setattr__(
                self,
                "target_groups",
                FrozenMap(self.target_groups),
            )

@dataclass(frozen=True, slots=True)
class RetargetStackItemIntent:
    actor: str
    target_stack_ref: str
    targets: tuple[str, ...]
    target_groups: FrozenMap
    source_stack_ref: str
    collect_single_target_ward: bool = False
    target_snapshots: FrozenMap | None = None
    excluded_name: str | None = None
    prior_assignment: FrozenMap | None = None

    def __post_init__(self) -> None:
        if self.excluded_name is not None or self.prior_assignment is not None:
            if (type(self.excluded_name) is not str or not self.excluded_name.strip()
                    or not isinstance(self.prior_assignment, FrozenMap)
                    or set(self.prior_assignment) != {"controller", "targets", "target_groups", "target_snapshots"}
                    or self.collect_single_target_ward or self.target_snapshots is None
                    or not self.targets or len(self.targets) != len(self.prior_assignment["targets"])):
                raise ValueError("A reveal-based change needs its prior assignment and printed exception")
        if type(self.collect_single_target_ward) is not bool or self.collect_single_target_ward and len(self.targets) != 1:
            raise ValueError("A mandatory changed-target Ward occurrence requires one target")
        if self.target_snapshots is not None:
            if not isinstance(self.target_snapshots, Mapping) or set(self.target_snapshots) != set(self.targets):
                raise ValueError("Optional target changes require the exact selected snapshot identities")
            if not isinstance(self.target_snapshots, FrozenMap):
                object.__setattr__(self, "target_snapshots", FrozenMap(self.target_snapshots))
        if not isinstance(self.target_groups, FrozenMap):
            object.__setattr__(
                self,
                "target_groups",
                FrozenMap(self.target_groups),
            )

@dataclass(frozen=True, slots=True)
class CopyControlledTokensIntent:
    actor: str
    controller: str
    chosen_token_ref: str
    source_stack_ref: str
    reason: str

    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in (1, 2):
            raise ValueError("Controlled-token copies require a supported intent version")

@dataclass(frozen=True, slots=True)
class AddSubtypeIntent:
    actor: str
    object_ref: str
    subtype: str
    source: SemanticSourceContext
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (
                self.actor,
                self.object_ref,
                self.subtype,
                self.reason,
            )
        ):
            raise ValueError(
                "Zone-object subtype intents require actor, object, subtype, and reason"
            )
        if not isinstance(self.source, SemanticSourceContext):
            raise TypeError(
                "Zone-object subtype intents require typed source context"
            )
        subtype = canonical_creature_subtype(self.subtype)
        if subtype is None:
            raise ValueError(
                "Zone-object subtype intents require a pinned creature subtype"
            )
        object.__setattr__(self, "subtype", subtype.title())

@dataclass(frozen=True, slots=True)
class GrantZoneObjectKeywordIntent:
    actor: str
    object_ref: str | None
    keyword: str
    source: SemanticSourceContext
    reason: str
    controlled_creature_set: bool = False

    def __post_init__(self) -> None:
        from ..zone_object_keyword_model import zone_object_intent_keyword

        if any(type(value) is not str or not value for value in (self.actor, self.keyword, self.reason)):
            raise ValueError("Zone-object keyword intents require actor, keyword, and reason")
        if not isinstance(self.source, SemanticSourceContext):
            raise TypeError("Zone-object keyword intents require typed source context")
        keyword = zone_object_intent_keyword(
            self.object_ref, self.keyword, controlled_creature_set=self.controlled_creature_set,
        )
        object.__setattr__(self, "keyword", keyword)

@dataclass(frozen=True, slots=True)
class ProliferateSubject:
    subject_kind: Literal["player", "permanent"]
    subject_id: str
    ref: str
    counter_names: tuple[str, ...]
    logical_object_id: str | None = None

    def __post_init__(self) -> None:
        if type(self.subject_kind) is not str or self.subject_kind not in {
            "player",
            "permanent",
        }:
            raise ValueError(
                "Proliferate subjects must be players or permanents"
            )
        if any(
            type(value) is not str or not value
            for value in (self.subject_id, self.ref)
        ):
            raise ValueError(
                "Proliferate subjects require stable IDs and references"
            )
        if not isinstance(self.counter_names, (list, tuple)) or any(
            type(value) is not str or not value
            for value in self.counter_names
        ):
            raise ValueError(
                "Proliferate counter names must be nonempty strings"
            )
        names = tuple(
            " ".join(value.casefold().split())
            for value in self.counter_names
        )
        if (
            not names
            or any(not value for value in names)
            or names != tuple(sorted(set(names)))
        ):
            raise ValueError(
                "Proliferate counter names must be unique canonical strings"
            )
        if self.subject_kind == "player":
            if self.subject_id != self.ref or self.logical_object_id is not None:
                raise ValueError(
                    "Player Proliferate subjects cannot carry object identity"
                )
        elif not self.logical_object_id:
            raise ValueError(
                "Permanent Proliferate subjects require logical identity"
            )
        object.__setattr__(self, "counter_names", names)

@dataclass(frozen=True, slots=True)
class ProliferateIntent:
    actor: str
    subjects: tuple[ProliferateSubject, ...]
    reason: str
    source_ref: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    choose_phase_out: bool = False

    def __post_init__(self) -> None:
        if type(self.choose_phase_out) is not bool:
            raise ValueError("Proliferate phase-out selection must be Boolean")
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.reason)
        ):
            raise ValueError(
                "Proliferate intents require an actor and reason"
            )
        if self.source_ref is not None and (
            type(self.source_ref) is not str or not self.source_ref
        ):
            raise ValueError(
                "Proliferate source references must be nonempty or null"
            )
        if any(
            not isinstance(subject, ProliferateSubject)
            for subject in self.subjects
        ):
            raise ValueError(
                "Proliferate intents require typed subject snapshots"
            )
        identities = tuple(
            (subject.subject_kind, subject.subject_id)
            for subject in self.subjects
        )
        if len(identities) != len(set(identities)):
            raise ValueError("Proliferate subject snapshots must be unique")
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                tuple(self.replacement_selections),
                family="Proliferate",
            ),
        )

    @property
    def selections(self) -> tuple[str, ...]:
        return tuple(subject.ref for subject in self.subjects)

@dataclass(frozen=True, slots=True)
class FlipSourcePermanentIntent:
    actor: str
    object_id: str
    incarnation: str
    card_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (
            self.actor, self.object_id, self.incarnation, self.card_ref, self.reason,
        )):
            raise ValueError("A flip intent requires its original source, actor and reason")
