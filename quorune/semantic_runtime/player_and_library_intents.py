from __future__ import annotations

from .zone_move_intent import (
    MillCardsIntent, ZoneMoveIntent, ExilePublicGraveyardCardIntent, MovePublicZoneSetIntent,
    MoveObjectsSimultaneouslyIntent, _freeze_replacement_selections,
)
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, TYPE_CHECKING, TypeAlias
from ..stack_target_change_model import GreatestRevealTargetChange
from ..rules.revealed_library_top import RevealedLibraryTopSpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.library_scry import ScryArrangement
from .library_arrangement_intent_validation import validate_scry_intent, validate_surveil_intent
from ..rules.library_surveillance import SurveilArrangement

_EXPLORE_LABEL = "Explore"
_REASON_FIELD = "reason"


@dataclass(frozen=True, slots=True)
class AddManaIntent:
    player: str
    color: str
    amount: int
    actor: str
    reason: str
    source_ref: str | None = None
    spend_restriction: str | None = None
    retained_stack_ref: str | None = None

@dataclass(frozen=True, slots=True)
class BecomeMonstrousIntent:
    actor: str
    object_id: str
    object_ref: str
    logical_object_id: str
    value: int
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (
                self.actor,
                self.object_id,
                self.object_ref,
                self.logical_object_id,
                self.reason,
            )
        ):
            raise ValueError(
                "Monstrous intents require complete object identity"
            )
        if type(self.value) is not int or self.value < 0:
            raise ValueError(
                "Monstrous intents require an exact nonnegative value"
            )

@dataclass(frozen=True, slots=True)
class BecomeRenownedIntent:
    actor: str
    object_id: str
    object_ref: str
    logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (
                self.actor,
                self.object_id,
                self.object_ref,
                self.logical_object_id,
                self.reason,
            )
        ):
            raise ValueError(
                "Renowned intents require complete object identity"
            )

@dataclass(frozen=True, slots=True)
class RecordChoiceIntent:
    actor: str
    event_code: str
    message: str
    details: FrozenMap
    importance: int = 1
    visibility: tuple[str, ...] | None = None
    changed_object_refs: tuple[str, ...] = ()
    changed_players: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.details, FrozenMap):
            object.__setattr__(self, "details", FrozenMap(self.details))

@dataclass(frozen=True, slots=True)
class ExploreCompletedIntent:
    actor: str
    player: str
    explorer_ref: str
    explorer_logical_object_id: str
    result: Literal[
        "empty_library",
        "land_revealed",
        "nonland_graveyard_choice",
        "nonland_top_choice",
    ]
    reason: str
    revealed_card_ref: str | None = None
    explorer_types: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("player", self.player),
            ("explorer_ref", self.explorer_ref),
            ("explorer_logical_object_id", self.explorer_logical_object_id),
            (_REASON_FIELD, self.reason),
        ):
            if type(value) is not str or not value:
                raise ValueError(
                    f"{_EXPLORE_LABEL} {label} must be a nonempty string"
                )
        if self.revealed_card_ref is not None and (
            type(self.revealed_card_ref) is not str
            or not self.revealed_card_ref
        ):
            raise ValueError(
                "Explore revealed-card reference must be nonempty or null"
            )
        if self.explorer_types is not None and (
            type(self.explorer_types) is not tuple
            or any(type(value) is not str or not value or value != value.casefold()
                   for value in self.explorer_types)
            or len(set(self.explorer_types)) != len(self.explorer_types)
        ):
            raise ValueError('Explore completion types require immutable canonical terms or unavailable')

@dataclass(frozen=True, slots=True)
class ChooseOneRestBottomRandomIntent:
    actor: str
    player: str
    chosen_ref: str
    looked_refs: tuple[str, ...]
    reason: str
    source_stack_ref: str
    event_code: str = "library.choose_one_rest_bottom_random"

@dataclass(frozen=True, slots=True)
class ShuffleLibraryIntent:
    actor: str
    player: str
    reason: str

@dataclass(frozen=True, slots=True)
class ReturnCardsToLibraryTopIntent:
    actor: str
    player: str
    refs_top_first: tuple[str, ...]
    reason: str

@dataclass(frozen=True, slots=True)
class RecordZoneMoveIntent:
    actor: str
    object_ref: str
    event_code: str
    message: str
    details: FrozenMap
    importance: int = 2
    changed_player: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.details, FrozenMap):
            object.__setattr__(self, "details", FrozenMap(self.details))

@dataclass(frozen=True, slots=True)
class LifeChangeIntent:
    actor: str
    player: str
    amount: int
    reason: str
    source_ref: str | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.player, self.reason)
        ):
            raise ValueError(
                "Life-change intents require actor, player, and reason"
            )
        if type(self.amount) is not int:
            raise ValueError("Life-change intent amounts must be integers")
        if self.source_ref is not None and (
            type(self.source_ref) is not str or not self.source_ref
        ):
            raise ValueError(
                "Life-change intent sources must be nonempty references"
            )
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                tuple(self.replacement_selections),
                family="Life change",
            ),
        )

@dataclass(frozen=True, slots=True)
class PayLifeIntent:
    actor: str
    player: str
    amount: int
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.player, self.reason)
        ):
            raise ValueError(
                "Life-payment intents require actor, player, and reason"
            )
        if type(self.amount) is not int or self.amount < 0:
            raise ValueError(
                "Life-payment intent amounts must be nonnegative integers"
            )

@dataclass(frozen=True, slots=True)
class RevealLibraryCardsIntent:
    actor: str
    player: str
    viewer: str
    refs_top_first: tuple[str, ...]
    reason: str
    public: bool = False
    announce_public_top: bool = False
    announce_public_prefix: bool = False
    retain_public_top_visibility: bool = False
    end_public_top_visibility: bool = False
    public_top_stack_ref: str | None = None

@dataclass(frozen=True, slots=True)
class RevealEachLibraryTopIntent:
    actor: str
    reason: str
    followup: RevealedLibraryTopSpec | GreatestRevealTargetChange

@dataclass(frozen=True, slots=True)
class MoveLibraryCardsToBottomIntent:
    actor: str
    player: str
    refs: tuple[str, ...]
    looked_count: int
    reason: str
    random_source_stack_ref: str | None = None

    def __post_init__(self) -> None:
        if self.random_source_stack_ref is not None and (
            type(self.random_source_stack_ref) is not str or not self.random_source_stack_ref
            or self.actor != self.player or not self.refs
            or type(self.looked_count) is not int or not len(self.refs) <= self.looked_count <= 5
            or any(type(ref) is not str or not ref for ref in self.refs)
            or len(self.refs) != len(set(self.refs))
        ):
            raise ValueError("Random library bottom placement needs its original source and remainder")

@dataclass(frozen=True, slots=True)
class ScryLibraryIntent:
    actor: str
    player: str
    arrangement: ScryArrangement
    reason: str
    requested_count: int | None = None

    def __post_init__(self) -> None:
        validate_scry_intent(self)

@dataclass(frozen=True, slots=True)
class SurveilLibraryIntent:
    actor: str
    player: str
    arrangement: SurveilArrangement
    requested_count: int
    reason: str
    replacement_selections: tuple[str | FrozenMap, ...] = ()

    def __post_init__(self) -> None:
        validate_surveil_intent(self)

@dataclass(frozen=True, slots=True)
class ReorderLibraryTopIntent:
    actor: str
    player: str
    viewer: str
    refs_top_first: tuple[str, ...]
    reason: str
    shuffle_remainder: bool = False

@dataclass(frozen=True, slots=True)
class PayManaCostIntent:
    actor: str
    player: str
    requirements: FrozenMap
    reason: str
    event_code: str
    message: str
    details: FrozenMap
    changed_object_ref: str | None = None
    pool_payment: FrozenMap | None = None

    def __post_init__(self) -> None:
        if self.pool_payment is not None and not isinstance(self.pool_payment, FrozenMap):
            object.__setattr__(self, "pool_payment", FrozenMap(self.pool_payment))
        if not isinstance(self.requirements, FrozenMap):
            object.__setattr__(
                self,
                "requirements",
                FrozenMap(self.requirements),
            )
        if not isinstance(self.details, FrozenMap):
            object.__setattr__(self, "details", FrozenMap(self.details))
