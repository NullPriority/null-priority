from __future__ import annotations

"""Stable model classes and adapters for the native set transaction owner."""

from dataclasses import dataclass
import hashlib
from typing import Any, Mapping, Protocol, Sequence

from .affected_permanents import AffectedPermanentSetSpec
from .destruction import DestructionResult
from .native_rules import native
from .object_query import ObjectQueryResult
from .ordered_incarnation_exclusion import OrderedIncarnationExclusion
from .rules.committed_quantity_followups import CommittedQuantityFollowup
from .rules.destruction_result_model import DestructionFollowup
from .util import stable_json

_runtime = native.DestructionSetRuntime


def validate_created_token_exclusions(spec, exclusions):
    return _runtime.validate_created_token_exclusions(spec, exclusions)


class DestructionSetError(ValueError):
    """A mass-destruction snapshot or transaction is invalid."""


@dataclass(frozen=True, slots=True)
class DestructionSetPermanent:
    object_id: str
    logical_object_id: str
    ref: str
    controller: str

    def __post_init__(self) -> None:
        _runtime.permanent_validate(self)

    def to_dict(self) -> dict[str, str]:
        return _runtime.permanent_fields(self)


@dataclass(frozen=True, slots=True)
class DestructionSetSnapshot:
    spec: AffectedPermanentSetSpec
    permanents: tuple[DestructionSetPermanent, ...]

    def __post_init__(self) -> None:
        _runtime.snapshot_validate(self)

    def to_dict(self) -> dict[str, Any]:
        return _runtime.snapshot_fields(self)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_dict()).encode("utf-8")
        ).hexdigest()


class DestructionSetQuery(Protocol):
    state: Any

    def _attachment_public_state(self, card) -> tuple[bool, bool, bool]: ...
    def affected_permanent_active_seats(self) -> tuple[str, ...]: ...

    def affected_permanent_apnap_order(self) -> tuple[str, ...]: ...

    def affected_permanent_object_rows(
        self, actor: str
    ) -> tuple[ObjectQueryResult, ...]: ...


class DestructionSetHost(DestructionSetQuery, Protocol):
    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> None: ...


def snapshot_destruction_set(
    query: DestructionSetQuery,
    *,
    actor: str,
    spec: AffectedPermanentSetSpec,
    source_ref: str | None = None,
    object_rows: Sequence[ObjectQueryResult] | None = None,
    excluded_created_tokens=(),
) -> DestructionSetSnapshot:
    return _runtime.snapshot(query, actor, spec, source_ref, object_rows, excluded_created_tokens)


def resolve_destruction_set(
    host: DestructionSetHost,
    *,
    actor: str,
    spec: AffectedPermanentSetSpec,
    reason: str,
    source_ref: str | None = None,
    regeneration_prohibited: bool = False,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    followup: DestructionFollowup | None = None,
    ordered_exclusion: OrderedIncarnationExclusion | None = None,
    excluded_created_tokens=(),
) -> DestructionResult | CommittedQuantityFollowup:
    return _runtime.settle(host, actor, spec, reason, source_ref, regeneration_prohibited,
                           replacement_selections, followup, ordered_exclusion, excluded_created_tokens)


__all__ = [
    "DestructionSetError",
    "DestructionSetHost",
    "DestructionSetPermanent",
    "DestructionSetQuery",
    "DestructionSetSnapshot",
    "resolve_destruction_set",
    "snapshot_destruction_set",
]
