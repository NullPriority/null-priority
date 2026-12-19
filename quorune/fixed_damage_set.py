from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Mapping, Protocol, Sequence

from .announced_damage import AllocatedDamageRecipient
from .damage import (
    DamageBatchResult,
    DamageError,
    recipient_snapshot,
    resolve_damage_batch,
    source_snapshot,
)
from .damage_values import DamageProposal
from .damage_source import DamageSourceSnapshot
from .damage_death_exile_model import DamageDeathExileScope
from .rules.damage_death_exile import commit_damage_death_exile
from .affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    select_affected_permanents,
)
from .fixed_damage_set_model import (
    CombatPlayerCreatureDamageGroup,
    FixedDamageGroup,
    FixedDamageSetError,
    FixedDamageSetSpec,
    PermanentControllerRelation,
    PermanentDamageGroup,
    PlayerDamageGroup,
    PlayerDamageRelation,
    TargetPlayerDamageGroup,
    require_nonempty_string,
)
from .object_query import ObjectQueryResult
from .util import stable_json
from .team import TeamLedger
from .rules.influence_snapshot import EffectOrigin, influence_snapshot

_REASON_FIELD = "".join(("rea", "son"))


@dataclass(frozen=True, slots=True)
class FixedDamageSetRecipient:
    kind: str
    ref: str
    controller: str
    object_id: str | None = None
    logical_object_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in {"player", "permanent"}:
            raise FixedDamageSetError("Fixed damage recipient kind is invalid")
        for field, value in (
            ("ref", self.ref),
            ("controller", self.controller),
        ):
            require_nonempty_string(value, field=f"Recipient {field}")
        if self.kind == "player":
            if self.object_id is not None or self.logical_object_id is not None:
                raise FixedDamageSetError(
                    "Player damage recipients cannot carry object identity"
                )
        elif not self.object_id or not self.logical_object_id:
            raise FixedDamageSetError(
                "Permanent damage recipients require physical and logical identity"
            )

    @property
    def identity(self) -> str:
        return (
            f"player:{self.ref}"
            if self.kind == "player"
            else f"permanent:{self.logical_object_id}"
        )

    def to_dict(self) -> dict[str, str | None]:
        return {
            "kind": self.kind,
            "ref": self.ref,
            "controller": self.controller,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
        }


@dataclass(frozen=True, slots=True)
class FixedDamageSetSnapshot:
    spec: FixedDamageSetSpec
    recipients: tuple[FixedDamageSetRecipient, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.spec, FixedDamageSetSpec):
            raise FixedDamageSetError(
                "Fixed damage snapshots require a typed specification"
            )
        recipients = tuple(self.recipients)
        identities = [recipient.identity for recipient in recipients]
        if len(identities) != len(set(identities)):
            raise FixedDamageSetError(
                "Fixed damage snapshots require unique recipient identities"
            )
        object.__setattr__(self, "recipients", recipients)

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec": self.spec.to_dict(),
            "recipients": [recipient.to_dict() for recipient in self.recipients],
        }

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_dict()).encode("utf-8")
        ).hexdigest()


class FixedDamageSetQuery(Protocol):
    def fixed_damage_active_seats(self) -> tuple[str, ...]: ...

    def fixed_damage_apnap_order(self) -> tuple[str, ...]: ...

    def fixed_damage_object_rows(
        self, actor: str
    ) -> tuple[ObjectQueryResult, ...]: ...


class FixedDamageSetHost(FixedDamageSetQuery, Protocol):
    state: Any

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


def snapshot_fixed_damage_set(
    query: FixedDamageSetQuery,
    *,
    actor: str,
    spec: FixedDamageSetSpec,
    source_ref: str | None = None,
    source_logical_object_id: str | None = None,
    origin: EffectOrigin = EffectOrigin.ORDINARY,
) -> FixedDamageSetSnapshot:
    """Materialize one immutable simultaneous recipient set from public facts."""

    if not isinstance(spec, FixedDamageSetSpec):
        raise FixedDamageSetError(
            "Fixed damage recipient selection requires a typed specification"
        )
    active = tuple(query.fixed_damage_active_seats())
    order = tuple(query.fixed_damage_apnap_order())
    if (
        actor not in active
        or len(active) != len(set(active))
        or set(order) != set(active)
        or len(order) != len(active)
    ):
        raise FixedDamageSetError(
            "Fixed damage recipient selection requires a complete APNAP view"
        )
    order_index = {seat: index for index, seat in enumerate(order)}
    try:
        state = getattr(query, "state", query)
        ledger = TeamLedger.read(state)
        influence = influence_snapshot(state)
        reached = None if influence is None else influence.participants(actor, order, origin)
    except ValueError as exc:
        raise FixedDamageSetError(str(exc)) from exc
    rows = tuple(query.fixed_damage_object_rows(actor))
    recipients: list[FixedDamageSetRecipient] = []
    seen: set[str] = set()

    def append(recipient: FixedDamageSetRecipient) -> None:
        if recipient.identity not in seen:
            seen.add(recipient.identity)
            recipients.append(recipient)

    for group in spec.groups:
        if isinstance(group, TargetPlayerDamageGroup):
            seat = group.target
            if seat in active and (reached is None or seat in reached):
                append(
                    FixedDamageSetRecipient(
                        kind="player",
                        ref=seat,
                        controller=seat,
                    )
                )
            continue
        if isinstance(group, PlayerDamageGroup):
            for seat in (order if reached is None else reached):
                if (
                    group.relation is PlayerDamageRelation.OPPONENTS
                    and not ledger.are_opponents(actor, seat)
                ):
                    continue
                append(
                    FixedDamageSetRecipient(
                        kind="player",
                        ref=seat,
                        controller=seat,
                    )
                )
            continue
        try:
            if isinstance(group, CombatPlayerCreatureDamageGroup):
                if group.player not in active:
                    continue
                affected_set = group.affected_set()
            else:
                affected_set = AffectedPermanentSetSpec(
                    query=group.query,
                    controller_relation=group.controller_relation,
                    target_controller=group.target_controller,
                    exclude_source=group.exclude_source and (source_logical_object_id is None or any(
                        row.ref == source_ref and row.logical_object_id == source_logical_object_id for row in rows)),
                )
            selected = select_affected_permanents(
                rows,
                affected_set,
                actor=actor,
                active_seats=active,
                apnap_order=order,
                reached_seats=reached,
                source_ref=source_ref,
            )
        except AffectedPermanentSetError as exc:
            raise FixedDamageSetError(str(exc)) from exc
        for row in selected:
            if (affected_set.controller_relation is PermanentControllerRelation.OPPONENTS
                    and not ledger.are_opponents(actor, row.controller)):
                continue
            append(
                FixedDamageSetRecipient(
                    kind="permanent",
                    ref=row.ref,
                    controller=row.controller,
                    object_id=row.object_id,
                    logical_object_id=row.logical_object_id,
                )
            )
    recipients.sort(
        key=lambda recipient: (
            order_index[recipient.controller],
            recipient.identity,
        )
    )
    return FixedDamageSetSnapshot(spec=spec, recipients=tuple(recipients))


def resolve_fixed_damage_set(
    host: FixedDamageSetHost,
    *,
    actor: str,
    source_ref: str,
    amount: int,
    spec: FixedDamageSetSpec | None,
    reason: str,
    replacement_selections: Sequence[
        str | None | Mapping[str, object]
    ] = (),
    replacement_event_ids: Sequence[str] = (),
    source_override: Mapping[str, Any] | None = None,
    death_exile_scope: DamageDeathExileScope | None = None,
    allocated_recipients: tuple[AllocatedDamageRecipient, ...] | None = None,
) -> DamageBatchResult:
    """Resolve one fixed set as one canonical simultaneous damage batch."""

    for field, value in (
        ("actor", actor),
        ("source", source_ref),
        (_REASON_FIELD, reason),
    ):
        require_nonempty_string(value, field=f"Fixed damage {field}")
    if type(amount) is not int or amount < 0:
        raise FixedDamageSetError(
            "Fixed damage set amount must be a nonnegative integer"
        )
    try:
        source = (DamageSourceSnapshot.from_dict(dict(source_override)) if source_override is not None
                  else source_snapshot(host, source_ref, controller=actor))
    except (DamageError, TypeError, ValueError) as exc:
        raise FixedDamageSetError(str(exc)) from exc
    if source.ref != source_ref:
        raise FixedDamageSetError('Fixed damage source snapshot identity changed')
    if source_override is not None:
        from .rules.stack_damage_sources import refresh_stack_damage_source
        source = refresh_stack_damage_source(host, source, sealed=bool(replacement_event_ids))
    snapshot = None
    if allocated_recipients is None:
        if spec is None:
            raise FixedDamageSetError("Fixed damage requires a recipient set")
        from .rules.influence_snapshot import DamageCause

        try:
            origin = EffectOrigin.ORDINARY
            if influence_snapshot(host.state) is not None:
                cause = DamageCause.read(host.state, actor, source.zone, source.types, source.object_id, host=host)
                if cause.controller != actor:
                    raise FixedDamageSetError("Damage ability controller changed")
                origin = cause.origin
        except (ValueError, TypeError) as exc:
            raise FixedDamageSetError(str(exc)) from exc
        snapshot = snapshot_fixed_damage_set(
            host,
            actor=actor,
            spec=spec,
            source_ref=source_ref,
            source_logical_object_id=source.logical_object_id,
            origin=origin,
        )
        recipients = tuple((row.ref, row.logical_object_id, amount) for row in snapshot.recipients)
    else:
        recipients = tuple((row.ref, row.logical_object_id, row.amount) for row in allocated_recipients)
    event_ids = tuple(replacement_event_ids)
    if any(type(value) is not str or not value for value in event_ids):
        raise FixedDamageSetError(
            "Fixed damage replacement event identities must be nonempty strings"
        )
    if event_ids and len(event_ids) != len(recipients):
        raise FixedDamageSetError(
            "Fixed damage replacement event identity count is stale"
        )
    try:
        proposals: list[DamageProposal] = []
        for index, (ref, logical_object_id, share) in enumerate(recipients):
            current = recipient_snapshot(host, ref, actor=actor)
            if current.logical_object_id != logical_object_id:
                raise FixedDamageSetError(
                    "Fixed damage recipient snapshot became stale before commit"
                )
            prefix = f"{host.state.revision}:{host.state.event_sequence + 1}:{index}"
            if event_ids:
                proposal_id = event_ids[index]
            elif snapshot is not None:
                proposal_id = f"damage.fixed-set:{prefix}:{snapshot.fingerprint[:12]}"
            else:
                proposal_id = f"damage.announced-allocation:{prefix}"
            proposals.append(
                DamageProposal(
                    proposal_id=proposal_id,
                    source=source,
                    recipient=current,
                    amount=share,
                    effect_controller=actor,
                    combat=False,
                    reason=reason,
                )
            )
        result = resolve_damage_batch(
            host,
            tuple(proposals),
            replacement_selections=tuple(replacement_selections),
        )
    except DamageError as exc:
        raise FixedDamageSetError(str(exc)) from exc
    if snapshot is None:
        return result
    if death_exile_scope is not None:
        commit_damage_death_exile(host, scope=death_exile_scope, source_ref=source_ref, events=result.events)
    host._log(
        actor,
        "effect.damage.fixed_set",
        f"{source_ref} dealt fixed damage to {len(result.events)} recipient(s).",
        {
            "source": source_ref,
            "assigned_amount": amount,
            "recipient_count": len(snapshot.recipients),
            "snapshot_fingerprint": snapshot.fingerprint,
            "damage_events": [
                event.semantic_context() for event in result.events
            ],
            _REASON_FIELD: reason,
        },
        importance=2,
        changed_objects=result.changed_objects,
        changed_players=result.changed_players,
    )
    return result


__all__ = [
    "FixedDamageGroup",
    "FixedDamageSetError",
    "FixedDamageSetHost",
    "FixedDamageSetQuery",
    "FixedDamageSetRecipient",
    "FixedDamageSetSnapshot",
    "FixedDamageSetSpec",
    "PermanentControllerRelation",
    "PermanentDamageGroup",
    "PlayerDamageGroup",
    "PlayerDamageRelation",
    "resolve_fixed_damage_set",
    "snapshot_fixed_damage_set",
]
