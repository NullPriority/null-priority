from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Mapping, Protocol, Sequence

from .ordered_incarnation_exclusion import OrderedIncarnationExclusion
from .affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    select_affected_permanents,
)
from .destruction import (
    DestructionCause,
    DestructionError,
    DestructionRequest,
    DestructionResult,
    commit_destruction_plan,
    prepare_destructions,
)
from .rules.committed_quantity_followups import CommittedQuantityFollowup
from .rules.destruction_result_model import DestructionFollowup, owned_creature_return_from_committed_batch
from .rules.target_player_destruction_death_tokens import tokens_after_target_player_creature_deaths
from .object_query import ObjectQueryResult
from .rules.qualified_destruction import (
    RelativePowerDestructionSetSpec, SameNameAnchoredDestructionSetSpec,
    select_relative_power_destruction_rows, select_same_name_anchored_destruction_rows,
)
from .util import stable_json

_REASON_FIELD = "reason"


def validate_created_token_exclusions(spec, exclusions):
    from .continuous_effect_model import ContinuousObjectIdentity
    from .object_predicate import ObjectQuerySpec

    if (not isinstance(exclusions, tuple)
            or any(not isinstance(identity, ContinuousObjectIdentity) for identity in exclusions)
            or len({identity.object_id for identity in exclusions}) != len(exclusions)):
        raise ValueError('Destruction exemptions require distinct committed token incarnations')
    if exclusions and spec != AffectedPermanentSetSpec(ObjectQuerySpec(zones=('battlefield',), types_all=('creature',))):
        raise ValueError('Created-token exemptions require the complete current creature set')


class DestructionSetError(ValueError):
    """A mass-destruction snapshot or transaction is invalid."""


def _nonempty(value: Any, *, field: str) -> str:
    if type(value) is not str or not value:
        raise DestructionSetError(f"{field} must be a nonempty string")
    return value


@dataclass(frozen=True, slots=True)
class DestructionSetPermanent:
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
            _nonempty(value, field=f"Destruction set {field}")

    def to_dict(self) -> dict[str, str]:
        return {
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "ref": self.ref,
            "controller": self.controller,
        }


@dataclass(frozen=True, slots=True)
class DestructionSetSnapshot:
    spec: AffectedPermanentSetSpec
    permanents: tuple[DestructionSetPermanent, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.spec, AffectedPermanentSetSpec):
            raise DestructionSetError(
                "Destruction snapshots require a typed affected set"
            )
        values = tuple(self.permanents)
        if any(not isinstance(value, DestructionSetPermanent) for value in values):
            raise DestructionSetError(
                "Destruction snapshots require typed permanents"
            )
        logical_ids = tuple(value.logical_object_id for value in values)
        object_ids = tuple(value.object_id for value in values)
        if len(logical_ids) != len(set(logical_ids)) or len(object_ids) != len(
            set(object_ids)
        ):
            raise DestructionSetError(
                "Destruction snapshots require unique permanent identities"
            )
        object.__setattr__(self, "permanents", values)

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


class DestructionSetQuery(Protocol):
    state: Any

    def _attachment_public_state(self, card) -> tuple[bool, bool, bool]: ...
    def affected_permanent_active_seats(self) -> tuple[str, ...]: ...

    def affected_permanent_apnap_order(self) -> tuple[str, ...]: ...
    def public_zone_move_rules_names(self, row: ObjectQueryResult) -> tuple[str, ...]: ...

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
    """Freeze the complete affected set before destruction preflight."""

    try:
        from .attachment_destruction_model import (
            AttachmentDestructionSetSpec, current_attachment_destruction_rows,
            current_enchanted_destruction_rows, uses_enchanted_permanent_state,
        )
        rows = query.affected_permanent_object_rows(actor) if object_rows is None else object_rows
        if isinstance(spec, AttachmentDestructionSetSpec):
            rows = current_attachment_destruction_rows(query, rows)
        elif uses_enchanted_permanent_state(spec.query):
            rows = current_enchanted_destruction_rows(query, rows)
        selected = select_affected_permanents(
            rows,
            spec,
            actor=actor,
            active_seats=query.affected_permanent_active_seats(),
            apnap_order=query.affected_permanent_apnap_order(),
            source_ref=source_ref,
        )
        if isinstance(spec, RelativePowerDestructionSetSpec):
            selected = select_relative_power_destruction_rows(selected, spec, actor=actor)
        elif isinstance(spec, SameNameAnchoredDestructionSetSpec):
            selected = select_same_name_anchored_destruction_rows(query, selected, spec, actor=actor)
        validate_created_token_exclusions(spec, excluded_created_tokens)
        if excluded_created_tokens:
            excluded = {(identity.object_id, identity.logical_object_id) for identity in excluded_created_tokens}
            selected = tuple(row for row in selected
                if not (row.token and (row.object_id, row.logical_object_id) in excluded))
    except AffectedPermanentSetError as exc:
        raise DestructionSetError(str(exc)) from exc
    return DestructionSetSnapshot(
        spec=spec,
        permanents=tuple(
            DestructionSetPermanent(
                object_id=row.object_id,
                logical_object_id=row.logical_object_id,
                ref=row.ref,
                controller=row.controller,
            )
            for row in selected
        ),
    )


def _count_original_destructions(snapshot, actual):
    committed = frozenset(actual)
    return sum(permanent.object_id in committed for permanent in snapshot.permanents)


def _followup_after_destruction(followup, result, snapshot, counted, *, actor, source_ref):
    if followup.uses_sized_token:
        return followup.from_committed_count(_count_original_destructions(snapshot, result.destroyed_object_ids))
    if followup.uses_target_player_death_tokens:
        count = _count_original_destructions(snapshot, result.died_object_ids)
        return tokens_after_target_player_creature_deaths(snapshot.spec, followup.effect, count)
    if followup.uses_destroyed_controllers or followup.uses_creature_controller_loss:
        destroyed = frozenset(result.destroyed_object_ids)
        return followup.from_committed_controllers(
            (permanent.controller for permanent in snapshot.permanents if permanent.object_id in destroyed),
            actor=actor, source_ref=source_ref,
        )
    if followup.uses_mana_allocation:
        return followup.mana_from_committed_count(
            len(result.destroyed_object_ids), actor=actor, source_ref=source_ref,
        )
    return followup.from_committed_count(sum(object_id in counted for object_id in result.destroyed_object_ids))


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
    """Resolve one fixed affected set through the canonical destruction owner."""

    _nonempty(actor, field="Destruction set actor")
    _nonempty(reason, field="Destruction set reason")
    if type(regeneration_prohibited) is not bool:
        raise DestructionSetError(
            "Destruction-set regeneration prohibition must be boolean"
        )
    rows = None
    counted = frozenset()
    artifact_facts = None
    if followup is not None:
        if not isinstance(followup, DestructionFollowup) or getattr(
            host.state, "effect_destruction_replacement_version", None
        ) != 1:
            raise DestructionSetError("Destruction follow-up requires the current typed replacement transaction")
        try:
            followup.validate_destruction_set(spec)
        except ValueError as exc:
            raise DestructionSetError(str(exc)) from exc
        if followup.uses_artifact_life:
            rows = host.affected_permanent_object_rows(actor)
        elif not (followup.uses_destroyed_controllers or followup.uses_mana_allocation
                or followup.uses_target_player_death_tokens or followup.uses_sized_token or followup.uses_owned_return
                or followup.uses_creature_controller_loss):
            rows = host.affected_permanent_object_rows(actor)
            count_snapshot = snapshot_destruction_set(host, actor=actor, spec=followup.scope, object_rows=rows)
            counted = frozenset(permanent.object_id for permanent in count_snapshot.permanents)
    if ordered_exclusion is not None:
        rows = tuple(row for row in host.affected_permanent_object_rows(actor)
                     if (row.object_id, row.logical_object_id) not in ordered_exclusion.protected)
    snapshot = snapshot_destruction_set(
        host, actor=actor, spec=spec, source_ref=source_ref, object_rows=rows,
        excluded_created_tokens=excluded_created_tokens,
    )
    if followup is not None and followup.uses_artifact_life:
        from .rules.artifact_destruction_life import capture_original_artifact_values

        artifact_facts = capture_original_artifact_values(snapshot, rows)
    try:
        plan = prepare_destructions(
            host,
            tuple(
                DestructionRequest(
                    object_id=value.object_id,
                    logical_object_id=value.logical_object_id,
                )
                for value in snapshot.permanents
            ),
            cause=DestructionCause.EFFECT,
            actor=actor,
            reason=reason,
            regeneration_prohibited=regeneration_prohibited,
            event_order=tuple(
                value.object_id for value in snapshot.permanents
            ),
            replacement_selections=replacement_selections,
        )
        record_deaths = followup is not None and (followup.uses_target_player_death_tokens or followup.uses_owned_return)
        result = commit_destruction_plan(
            host, plan, record_graveyard_outcomes=record_deaths,
            ordered_arrivals=ordered_exclusion,
        )
    except DestructionError as exc:
        raise DestructionSetError(str(exc)) from exc
    host._log(
        actor,
        "effect.permanent.destroy_set",
        f"Destroyed {len(result.destroyed_object_ids)} permanent(s) from a fixed set.",
        {
            "snapshot_fingerprint": snapshot.fingerprint,
            "affected_count": len(snapshot.permanents),
            "destroyed_count": len(result.destroyed_object_ids),
            "shielded_count": len(result.shielded_object_ids),
            "indestructible_count": len(result.indestructible_object_ids),
            _REASON_FIELD: reason,
        },
        importance=2,
        changed_objects=result.destroyed_object_ids,
        changed_players=tuple(
            sorted({value.controller for value in snapshot.permanents})
        ),
    )
    if artifact_facts is not None:
        from .rules.artifact_destruction_life import committed_affected_artifact_life

        return committed_affected_artifact_life(host, artifact_facts, actor=actor, source_ref=source_ref)
    if followup is not None:
        if followup.uses_owned_return:
            return owned_creature_return_from_committed_batch(host, result, actor=actor)
        return _followup_after_destruction(followup, result, snapshot, counted, actor=actor, source_ref=source_ref)
    return result


__all__ = [
    "DestructionSetError",
    "DestructionSetHost",
    "DestructionSetPermanent",
    "DestructionSetQuery",
    "DestructionSetSnapshot",
    "resolve_destruction_set",
    "snapshot_destruction_set",
]
