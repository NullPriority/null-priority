from __future__ import annotations

from ..continuous_effect_model import ContinuousObjectIdentity
from ..rules.graveyard_card_targets import GraveyardReturnScope
from .zone_move_intent import (
    MillCardsIntent, ZoneMoveIntent, ExilePublicGraveyardCardIntent, MovePublicZoneSetIntent,
    MoveObjectsSimultaneouslyIntent, _freeze_replacement_selections,
)
from ..source_untap_rule_model import PendingSourceUntapRestraint
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, TYPE_CHECKING, TypeAlias
from ..ordered_incarnation_exclusion import OrderedIncarnationExclusion
from ..affected_permanents import AffectedPermanentSetSpec
from ..rules.destruction_result_model import DestructionFollowup
from ..rules.artifact_destruction_treasure import ArtifactDestructionTreasure
from ..rules.destroyed_creature_toughness_life import DestroyedCreatureToughnessLife
from ..rules.destroy_nonbasic_land_damage import DestroyNonbasicLandDamage
from ..rules.destroy_other_died_draw import DestroyOtherDiedDraw
from ..rules.destroy_subtype_toughness_life import DestroySubtypeToughnessLife
from ..rules.destroyed_creature_copy import DestroyedCreatureCopy
from ..rules.nonbasic_land_source_untap import NonbasicLandSourceUntap
from ..rules.target_controller_library_reveal import TargetControllerLibraryReveal
from ..rules.announced_destruction_controller_tokens import AnnouncedDestructionControllerTokens
from ..rules.controlled_destruction_source_counters import ControlledDestructionSourceCounters
from ..announced_damage import AllocatedDamageRecipient
from ..fixed_damage_set_model import FixedDamageSetSpec, dealt_life_gain_group_is_closed
from ..damage_death_exile_model import DamageDeathExileScope
from ..fractional_quantity_model import HalfQuantitySpec
from ..impulse_access_model import (
    ImpulseAccessDuration, impulse_access_request_count_is_legal, impulse_access_play_policy_is_legal,
)
from ..replacement.immutable import FrozenMap, thaw_value

if TYPE_CHECKING:
        from ..triggered_token_movement_model import TriggeredTokenMovementCause


@dataclass(frozen=True, slots=True)
class ImpulseAccessIntent:
    actor: str
    player: str
    count: int | HalfQuantitySpec
    duration: ImpulseAccessDuration | None
    reason: str
    schema_version: int = 1
    replacement_selections: tuple[str | FrozenMap, ...] = ()

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.player, self.reason)
        ):
            raise ValueError(
                "Impulse-access intents require an actor, player, and reason"
            )
        if not impulse_access_request_count_is_legal(self.count, self.schema_version):
            raise ValueError("Impulse-access intent count is invalid for its version")
        if not impulse_access_play_policy_is_legal(self.actor, self.player, self.duration, self.schema_version):
            raise ValueError("Impulse-access intents require their typed supplier and play policy")
        from ..impulse_access_model import REPLACEMENT_RESUMABLE_IMPULSE_VERSIONS

        if self.replacement_selections and self.schema_version not in REPLACEMENT_RESUMABLE_IMPULSE_VERSIONS:
            raise ValueError("Impulse replacements require their supported continuation")
        object.__setattr__(self, "replacement_selections",
                           _freeze_replacement_selections(self.replacement_selections, family="Impulse access"))

@dataclass(frozen=True, slots=True)
class BecomeMonarchIntent:
    player: str
    reason: str

@dataclass(frozen=True, slots=True)
class SetPermanentTappedIntent:
    object_ref: str
    actor: str
    tapped: bool
    reason: str
    logical_object_id: str | None = None
    untap_restraint: PendingSourceUntapRestraint | None = None
    activation_lock_source_id: str | None = None
    add_colorless_mana_value: bool = False

@dataclass(frozen=True, slots=True)
class ProhibitNextUntapIntent:
    object_ref: str
    actor: str
    reason: str
    logical_object_id: str | None = None
    step_count: int = 1

@dataclass(frozen=True, slots=True)
class SetPermanentsTappedIntent:
    object_refs: tuple[str, ...]
    actor: str
    tapped: bool
    reason: str
    prohibit_next_untap: bool = False

    def __post_init__(self) -> None:
        if (
            not isinstance(self.object_refs, (list, tuple))
            or any(
                type(value) is not str or not value
                for value in self.object_refs
            )
            or len(self.object_refs) != len(set(self.object_refs))
            or type(self.actor) is not str
            or not self.actor
            or type(self.tapped) is not bool
            or type(self.prohibit_next_untap) is not bool
            or (self.prohibit_next_untap and not self.tapped)
            or type(self.reason) is not str
            or not self.reason
        ):
            raise ValueError("Target-set tap-state intent is malformed")
        object.__setattr__(self, "object_refs", tuple(self.object_refs))

@dataclass(frozen=True, slots=True)
class UntapAllCreaturesIntent:
    actor: str
    reason: str

@dataclass(frozen=True, slots=True)
class DestroyPermanentIntent:
    actor: str
    object_ref: str
    reason: str
    regeneration_prohibited: bool = False
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    followup: (
        ArtifactDestructionTreasure | NonbasicLandSourceUntap | DestroyedCreatureCopy
        | DestroyedCreatureToughnessLife | DestroyNonbasicLandDamage | DestroyOtherDiedDraw | DestroySubtypeToughnessLife
        | TargetControllerLibraryReveal | None
    ) = None

    def __post_init__(self) -> None:
        if not all((self.actor, self.object_ref, self.reason)):
            raise ValueError(
                "Destruction intents require actor, object, and reason"
            )
        if type(self.regeneration_prohibited) is not bool:
            raise ValueError(
                "Destruction regeneration prohibition must be boolean"
            )
        if self.followup is not None and (
            not isinstance(self.followup, (
                ArtifactDestructionTreasure, NonbasicLandSourceUntap, DestroyedCreatureCopy,
                DestroyedCreatureToughnessLife, DestroyNonbasicLandDamage, DestroyOtherDiedDraw, DestroySubtypeToughnessLife, TargetControllerLibraryReveal,
            ))
            or self.regeneration_prohibited
        ):
            raise ValueError("Destruction results require their typed ordinary destruction follow-up")
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                self.replacement_selections,
                family="Destruction",
            ),
        )

@dataclass(frozen=True, slots=True)
class DestroyPermanentSetIntent:
    actor: str
    spec: AffectedPermanentSetSpec
    reason: str
    source_ref: str | None = None
    regeneration_prohibited: bool = False
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    followup: DestructionFollowup | None = None
    ordered_exclusion: OrderedIncarnationExclusion | None = None
    excluded_created_tokens: tuple[ContinuousObjectIdentity, ...] = ()

    def __post_init__(self) -> None:
        if self.ordered_exclusion is not None and (
            not isinstance(self.ordered_exclusion, OrderedIncarnationExclusion)
            or self.followup is not None and (
                not isinstance(self.followup, DestructionFollowup) or not self.followup.uses_ordered_return
                or self.ordered_exclusion.protected
            )
        ):
            raise ValueError("Ordered destruction requires its typed incarnation exclusion")
        if self.followup is not None and not isinstance(self.followup, DestructionFollowup):
            raise ValueError("Destruction-set follow-up must be typed")
        if self.followup is not None and self.followup.uses_ordered_return and self.ordered_exclusion is None:
            raise ValueError("An owned destruction return requires its ordered batch")
        if any(type(value) is not str or not value for value in (self.actor, self.reason)):
            raise ValueError(
                "Destruction-set intents require actor and reason"
            )
        if not isinstance(self.spec, AffectedPermanentSetSpec):
            raise ValueError(
                "Destruction-set intents require a typed affected set"
            )
        if type(self.regeneration_prohibited) is not bool:
            raise ValueError(
                "Destruction-set regeneration prohibition must be boolean"
            )
        if self.source_ref is not None and (
            type(self.source_ref) is not str or not self.source_ref
        ):
            raise ValueError(
                "Destruction-set source must be a nonempty reference"
            )
        from ..destruction_sets import validate_created_token_exclusions

        validate_created_token_exclusions(self.spec, self.excluded_created_tokens)
        if self.excluded_created_tokens and (self.regeneration_prohibited or self.followup is not None):
            raise ValueError('Created-token exemptions require ordinary destruction')
        if self.spec.exclude_source and self.source_ref is None:
            raise ValueError(
                "Source-excluding destruction sets require a source"
            )
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                self.replacement_selections,
                family="Destruction-set",
            ),
        )

@dataclass(frozen=True, slots=True)
class DestroyPermanentTargetsIntent:
    actor: str
    object_refs: tuple[str, ...]
    reason: str
    regeneration_prohibited: bool = False
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    followup: AnnouncedDestructionControllerTokens | ControlledDestructionSourceCounters | None = None

    def __post_init__(self) -> None:
        if (
            type(self.actor) is not str
            or not self.actor
            or not isinstance(self.object_refs, (list, tuple))
            or any(
                type(value) is not str or not value
                for value in self.object_refs
            )
            or len(self.object_refs) != len(set(self.object_refs))
            or type(self.reason) is not str
            or not self.reason
            or type(self.regeneration_prohibited) is not bool
        ):
            raise ValueError("Target-set destruction intent is malformed")
        if self.followup is not None and (
            not isinstance(self.followup, (AnnouncedDestructionControllerTokens, ControlledDestructionSourceCounters))
            or self.regeneration_prohibited or isinstance(self.followup, AnnouncedDestructionControllerTokens)
            and ((self.followup.requires_graveyard and len(self.object_refs) > 3)
                 or (self.followup.uses_targeted_controllers and len(self.object_refs) > 1))
        ):
            raise ValueError("Destruction rewards require a typed ordinary target-set result")
        object.__setattr__(self, "object_refs", tuple(self.object_refs))
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                self.replacement_selections,
                family="Target-set destruction",
            ),
        )

@dataclass(frozen=True, slots=True)
class ReturnPermanentToOwnerHandIntent:
    actor: str
    object_ref: str
    reason: str
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    draw_if_previously_controlled: bool = False
    offer_plains_search: bool = False

    def __post_init__(self) -> None:
        if type(self.draw_if_previously_controlled) is not bool:
            raise ValueError("The controlled return draw flag must be boolean")
        if type(self.offer_plains_search) is not bool or (self.offer_plains_search and self.draw_if_previously_controlled):
            raise ValueError("Expected at most one typed return continuation")
        if not all((self.actor, self.object_ref, self.reason)):
            raise ValueError(
                "Return intents require actor, object, and reason"
            )
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                self.replacement_selections,
                family="return-to-owner-hand",
            ),
        )

@dataclass(frozen=True, slots=True)
class ReturnGraveyardCardToOwnerHandIntent:
    actor: str
    object_ref: str
    reason: str
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    target_snapshot: FrozenMap | None = None
    scope: GraveyardReturnScope = GraveyardReturnScope.OWN

    def __post_init__(self) -> None:
        if not all((self.actor, self.object_ref, self.reason)):
            raise ValueError(
                "Graveyard-return intents require actor, object, and reason"
            )
        if not isinstance(self.scope, GraveyardReturnScope):
            raise ValueError("Graveyard-return intent scope is unsupported")
        if self.scope is GraveyardReturnScope.PUBLIC and self.target_snapshot is None:
            raise ValueError("Public graveyard return requires its announced target incarnation")
        if self.target_snapshot is not None:
            snapshot=self.target_snapshot
            if (not isinstance(snapshot,Mapping) or set(snapshot)!={'ref','object_id','zone_change_counter'}
                    or snapshot['ref']!=self.object_ref or type(snapshot['object_id']) is not str or not snapshot['object_id']
                    or type(snapshot['zone_change_counter']) is not int or snapshot['zone_change_counter']<0):
                raise ValueError('Graveyard-return target identity snapshot is malformed')
            object.__setattr__(self,'target_snapshot',FrozenMap(snapshot))
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                self.replacement_selections,
                family="graveyard-card-return-to-owner-hand",
            ),
        )

@dataclass(frozen=True, slots=True)
class ExilePermanentIntent:
    actor: str
    object_ref: str
    reason: str
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    triggered_movement_cause: TriggeredTokenMovementCause | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if not all((self.actor, self.object_ref, self.reason)):
            raise ValueError(
                "Permanent-exile intents require actor, object, and reason"
            )
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                self.replacement_selections,
                family="Permanent-exile",
            ),
        )

@dataclass(frozen=True, slots=True)
class DealFixedDamageSetIntent:
    actor: str
    source_ref: str
    amount: int
    spec: FixedDamageSetSpec | None
    reason: str
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    replacement_event_ids: tuple[str, ...] = ()
    source_snapshot: FrozenMap | None = None
    death_exile_scope: DamageDeathExileScope | None = None
    allocated_recipients: tuple[AllocatedDamageRecipient, ...] | None = None
    gain_life_from_dealt: bool = False
    apply_allocated_damage_riders: bool = False
    populate_on_death: bool = False

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.source_ref, self.reason)
        ):
            raise ValueError(
                "Fixed damage-set intents require actor, source, and reason"
            )
        if type(self.amount) is not int or self.amount < 0:
            raise ValueError(
                "Fixed damage-set intent amount must be a nonnegative integer"
            )
        if self.allocated_recipients is None:
            if not isinstance(self.spec, FixedDamageSetSpec):
                raise ValueError("Fixed damage-set intents require a typed recipient set")
        else:
            recipients = self.allocated_recipients
            if (self.spec is not None or self.death_exile_scope is not None
                    or not isinstance(recipients, tuple)
                    or any(not isinstance(recipient, AllocatedDamageRecipient) for recipient in recipients)
                    or len({recipient.ref for recipient in recipients}) != len(recipients)
                    or sum(recipient.amount for recipient in recipients) > self.amount):
                raise ValueError("Announced damage intents require distinct recipients and bounded shares")
        if type(self.gain_life_from_dealt) is not bool or self.gain_life_from_dealt and (
            not dealt_life_gain_group_is_closed(self.spec) or self.allocated_recipients is not None
            or self.death_exile_scope is not None or self.amount <= 0
        ):
            raise ValueError("Dealt damage life gain requires one exact fixed player group")
        if type(self.populate_on_death) is not bool or self.populate_on_death and not self.apply_allocated_damage_riders:
            raise ValueError("Death populate requires allocated damage")
        if type(self.apply_allocated_damage_riders) is not bool or self.apply_allocated_damage_riders and (
            self.allocated_recipients is None or self.gain_life_from_dealt or self.death_exile_scope is not None
        ):
            raise ValueError("Committed damage riders require one bound allocated spell result")
        if self.death_exile_scope is not None and self.death_exile_scope is not DamageDeathExileScope.DEALT_CREATURES:
            raise ValueError('Fixed damage-set death exile follows actual damaged creatures')
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                self.replacement_selections,
                family="Fixed damage-set",
            ),
        )
        event_ids = tuple(self.replacement_event_ids)
        if any(type(value) is not str or not value for value in event_ids):
            raise ValueError(
                "Fixed damage-set replacement event identities are invalid"
            )
        if len(event_ids) != len(set(event_ids)):
            raise ValueError(
                "Fixed damage-set replacement event identities must be unique"
            )
        object.__setattr__(self, "replacement_event_ids", event_ids)
        if self.source_snapshot is not None:
            from ..damage_source import DamageSourceSnapshot
            snapshot = DamageSourceSnapshot.from_dict(dict(thaw_value(self.source_snapshot)))
            if snapshot.ref != self.source_ref:
                raise ValueError('Fixed damage-set source snapshot identity changed')
            object.__setattr__(self, 'source_snapshot', FrozenMap(snapshot.to_dict()))
