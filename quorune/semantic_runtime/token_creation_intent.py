"""Immutable creation intent, including versioned created-token cleanup."""
from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass, field
from ..created_token_cleanup import CreatedTokenCleanupPlan
from ..created_token_cleanup_model import CreatedTokenCleanupSpec
from ..replacement.immutable import FrozenMap
from .zone_move_intent import _freeze_replacement_selections


@dataclass(frozen=True, slots=True)
class CreateTokenIntent:
    actor: str
    controller: str
    name: str
    quantity: int
    reason: str
    characteristics: FrozenMap = field(default_factory=FrozenMap)
    copy_of: str | None = None
    copy_snapshot: FrozenMap | None = None
    temporary_keywords: tuple[str, ...] = ()
    tapped: bool = False
    attacking_assignments: tuple[str, ...] = ()
    attacking_groups: tuple[str, ...] = ()
    sacrifice_at_end_step: bool = False
    sacrifice_on_controller_end_step: bool = False
    exile_at_end_of_combat: bool = False
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    token_cleanup: CreatedTokenCleanupPlan | None = None

    @property
    def source_bound_haste_copy(self) -> bool:
        return self.token_cleanup is not None and self.copy_of is not None and self.copy_snapshot is None

    def __post_init__(self) -> None:
        if self.token_cleanup is not None and (
                not isinstance(self.token_cleanup, CreatedTokenCleanupPlan)
                or self.sacrifice_at_end_step
                or self.sacrifice_on_controller_end_step or self.exile_at_end_of_combat):
            raise ValueError('Typed token cleanup cannot mix with legacy lifecycle flags')
        if self.token_cleanup is not None and self.copy_snapshot is not None:
            from ..characteristic_evaluation import type_parts

            values = self.copy_snapshot.get("characteristics") if isinstance(self.copy_snapshot, Mapping) else None
            if not isinstance(values, Mapping) or type(values.get("type_line")) is not str:
                raise ValueError("A temporary attacking copy requires its copiable values")
            _, subtypes, supertypes = type_parts(values["type_line"])
            if (self.token_cleanup.spec != CreatedTokenCleanupSpec("sacrifice", "next_end_step")
                    or self.controller != self.actor or self.quantity != 1 or self.name or self.characteristics
                    or self.temporary_keywords or self.tapped is not True or "legendary" in supertypes
                    or "illusion" not in subtypes or tuple(self.attacking_groups) not in ((), ("any",))):
                raise ValueError("Temporary attacking copies require one tapped nonlegendary Illusion")
        if self.source_bound_haste_copy and (
            self.token_cleanup.spec != CreatedTokenCleanupSpec("sacrifice", "next_end_step")
            or self.controller != self.actor or self.quantity != 1 or self.name or self.characteristics
            or tuple(self.temporary_keywords) != ("Haste",) or self.tapped or self.attacking_assignments
            or self.attacking_groups
        ):
            raise ValueError("A source-bound haste copy requires a single current model and next-end-step sacrifice")
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.controller, self.reason)
        ):
            raise ValueError(
                "Token-creation intents require actor, controller, and reason"
            )
        if type(self.quantity) is not int or self.quantity < 0:
            raise ValueError("Token-creation quantity must be nonnegative")
        if self.copy_of is not None and (
            type(self.copy_of) is not str or not self.copy_of
        ):
            raise ValueError("Token-copy source must be nonempty or null")
        if self.copy_snapshot is not None:
            if self.copy_of is None:
                raise ValueError("A token copy snapshot requires a copy source")
            if not isinstance(self.copy_snapshot, FrozenMap):
                if not isinstance(self.copy_snapshot, Mapping):
                    raise ValueError("Token copy snapshot must be an object")
                object.__setattr__(
                    self, "copy_snapshot", FrozenMap(self.copy_snapshot)
                )
        if type(self.name) is not str or not (self.name or self.copy_of):
            raise ValueError("Token creation requires a name or copy source")
        keywords = tuple(self.temporary_keywords)
        if (
            any(type(value) is not str or not value for value in keywords)
            or len(keywords) != len(set(keywords))
        ):
            raise ValueError(
                "Temporary token keywords must be unique nonempty strings"
            )
        if (
            type(self.sacrifice_at_end_step) is not bool
            or type(self.sacrifice_on_controller_end_step) is not bool
            or type(self.exile_at_end_of_combat) is not bool
            or type(self.tapped) is not bool
        ):
            raise ValueError("Token sacrifice flags must be booleans")
        assignments = tuple(self.attacking_assignments)
        groups = tuple(self.attacking_groups)
        malformed_plan = (
            any(
                type(value) is not str or not value
                for value in (*assignments, *groups)
            )
            or (groups and len(groups) != self.quantity)
            or (not groups and assignments and len(assignments) != self.quantity)
            or (groups and len(assignments) < self.quantity)
        )
        if malformed_plan:
            raise ValueError("Attacking token plan is malformed")
        object.__setattr__(self, "temporary_keywords", keywords)
        object.__setattr__(self, "attacking_assignments", assignments)
        object.__setattr__(self, "attacking_groups", groups)
        if not isinstance(self.characteristics, FrozenMap):
            object.__setattr__(
                self,
                "characteristics",
                FrozenMap(self.characteristics),
            )
        object.__setattr__(
            self,
            "replacement_selections",
            _freeze_replacement_selections(
                tuple(self.replacement_selections),
                family="Token creation",
            ),
        )


@dataclass(frozen=True, slots=True)
class DistributedTokenCreationIntent:
    actor: str
    creators: tuple[str, ...]
    token: FrozenMap
    stack_ref: str
    instruction_pointer: int
    reason: str
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    creator_quantities: tuple[int, ...] = ()
    reward_treasure_creators: bool = False
    exiled_power: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if self.exiled_power and (len(self.exiled_power) != len(self.creators)
                or any(type(n) is not int or n < 0 for n in self.exiled_power)):
            raise ValueError('Exile totals must cover every creator')
        if any(type(value) is not str or not value for value in (self.actor, self.stack_ref, self.reason)):
            raise ValueError("Distributed token creation requires its resolving actor, stack, and reason")
        if type(self.instruction_pointer) is not int or self.instruction_pointer < 0:
            raise ValueError("Distributed token creation requires a current instruction")
        if (type(self.creators) is not tuple
                or any(type(creator) is not str or not creator for creator in self.creators)
                or len(self.creators) != len(set(self.creators))):
            raise ValueError("Distributed token creators must be distinct ordered principals")
        if (type(self.creator_quantities) is not tuple
                or self.creator_quantities and len(self.creator_quantities) != len(self.creators)
                or any(type(quantity) is not int or quantity <= 0 for quantity in self.creator_quantities)):
            raise ValueError("Distributed token quantities must match the ordered creators")
        if not isinstance(self.token, FrozenMap):
            raise ValueError("Distributed token creation requires a frozen token definition")
        if type(self.reward_treasure_creators) is not bool:
            raise ValueError("Distributed Treasure rewards require a strict flag")
        object.__setattr__(self, "replacement_selections", _freeze_replacement_selections(
            tuple(self.replacement_selections), family="Distributed token creation",
        ))
