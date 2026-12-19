from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Iterable, Mapping, Protocol, Sequence

from .damage_modifier_state import (
    ChosenDamageSource,
    DamageModifierDuration,
    DamageModifierError,
    DamagePreventionShield,
    DamageRedirectionEffect,
    DamageSubject,
    TARGETED_CREATURE_REDIRECTION_DESTINATION,
    PreventionDamageKind,
    PreventionMode,
    PreventionRecipientKind,
)
from .replacement import (
    PreventAmount,
    PreventUsingShield,
    RedirectDamage,
    ReplacementClass,
    ReplacementEffect,
)
from .replacement.damage_redirection import controller_redirection_conditions
from .replacement.operations import TRACK_UNPREVENTABLE_AMOUNT_VERSION
from .util import stable_json
from .damage_values import DamageProposal


class DamageModifierHost(Protocol):
    state: Any
    active_seats: Sequence[str]

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...


@dataclass(frozen=True, slots=True)
class DamageModifierSnapshot:
    """Immutable durable-modifier view used to prepare sequential damage."""

    shields: tuple[DamagePreventionShield, ...]
    redirections: tuple[DamageRedirectionEffect, ...]


def damage_modifier_snapshot(
    host: DamageModifierHost,
) -> DamageModifierSnapshot:
    return DamageModifierSnapshot(
        shields=tuple(host.state.damage_prevention_shields),
        redirections=tuple(host.state.damage_redirections),
    )


def _bind_chosen_source(conditions, source: ChosenDamageSource | None) -> None:
    """A chosen source narrows existing predicates and cannot erase scope filters."""
    if source is None:
        return
    for field, constraint in source.event_conditions().items():
        combined = dict(conditions.get(field, {}))
        for operator, expected in constraint.items():
            if operator in combined and combined[operator] != expected:
                raise DamageModifierError("Chosen damage source predicates conflict with prevention scope")
            combined[operator] = expected
        conditions[field] = combined


def _shield_replacement_effect(
    shield: DamagePreventionShield,
    *, source_powers: Sequence[tuple[str, int]] | None = None,
) -> ReplacementEffect:
    conditions = shield.subject.event_conditions()
    scope_conditions = shield.scope.event_conditions(
        controller=shield.controller, source_powers=source_powers,
    )
    for field, predicate in scope_conditions.items():
        if field in conditions and conditions[field] != predicate:
            raise DamageModifierError(
                "Prevention subject and scope predicates conflict"
            )
        conditions[field] = predicate
    if shield.damage_kind != PreventionDamageKind.ANY:
        conditions["combat"] = {
            "eq": shield.damage_kind == PreventionDamageKind.COMBAT
        }
    if shield.recipient_kind != PreventionRecipientKind.ANY:
        conditions["target_kind"] = {"eq": shield.recipient_kind.value}
    _bind_chosen_source(conditions, shield.chosen_source)
    operation: PreventAmount | PreventUsingShield
    if shield.source_next_instance_batch_version is not None:
        # The commit plan consumes a marked next-instance shield once after all its matching rows.
        operation = PreventAmount()
    elif shield.mode == PreventionMode.ALL:
        operation = (PreventAmount(schema_version=TRACK_UNPREVENTABLE_AMOUNT_VERSION)
                     if shield.tracks_unpreventable_amount else PreventAmount())
    else:
        operation = PreventUsingShield(
            shield_id=shield.shield_id,
            remaining=shield.remaining,
            consume_on_application=True,
        )
    return ReplacementEffect(
        effect_id=shield.effect_id,
        source_id=shield.source_id,
        event_kind="damage",
        replacement_class=ReplacementClass.OTHER,
        conditions=conditions,
        operations=(operation,),
        label=shield.label or f"Prevent damage with {shield.source_id}",
        application_group_id=shield.application_group_id,
    )


def _redirection_replacement_effect(
    redirection: DamageRedirectionEffect,
    destination: Any,
) -> ReplacementEffect:
    conditions = redirection.subject.event_conditions()
    scope = redirection.controller_scope is not None
    if scope:
        from .damage_modifier_state import CONTROLLED_CREATURES_REDIRECTION_SCOPE

        is_controlled_creatures = redirection.controller_scope == CONTROLLED_CREATURES_REDIRECTION_SCOPE
        conditions = controller_redirection_conditions(
            redirection.controller,
            redirection.controller_scope in {TARGETED_CREATURE_REDIRECTION_DESTINATION, CONTROLLED_CREATURES_REDIRECTION_SCOPE},
            include_player=not is_controlled_creatures,
        )
    _bind_chosen_source(conditions, redirection.chosen_source)
    return ReplacementEffect(
        effect_id=redirection.effect_id,
        source_id=redirection.source_id,
        event_kind="damage",
        replacement_class=ReplacementClass.OTHER,
        conditions=conditions,
        exclusive_damage_scope=redirection.controller if scope else None,
        operations=(
            RedirectDamage(
                maximum_damage=redirection.maximum_damage,
                target=destination.ref,
                target_kind=destination.kind,
                target_controller=destination.controller,
                target_object_id=destination.object_id,
                target_logical_object_id=destination.logical_object_id,
                target_owner=destination.owner,
                target_types=destination.types,
                target_subtypes=destination.subtypes,
                target_scope_facts=destination.scope_facts,
                target_combat_partners=destination.combat_partners,
                target_colors=destination.colors,
                target_supertypes=destination.supertypes,
            ),
        ),
        label=(
            redirection.label
            or f"Redirect damage with {redirection.source_id}"
        ),
    )


def _subject_is_current(
    host: DamageModifierHost, subject: DamageSubject, *, require_phased_in: bool = False,
) -> bool:
    if subject.kind == "player":
        return subject.ref in host.active_seats
    if subject.kind == "any":
        return True
    assert subject.object_id is not None
    card = host.state.cards.get(subject.object_id)
    return bool(
        card is not None
        and card.zone == "battlefield"
        and card.logical_object_id == subject.logical_object_id
        and (not require_phased_in or not card.phased_out)
    )


def _current_battlefield_source_powers(host: DamageModifierHost) -> tuple[tuple[str, int], ...]:
    from .object_query import exact_numeric_characteristic

    powers = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        power = exact_numeric_characteristic(card, host._effective_card_data(card), "power")
        if power is not None:
            powers.append((card.logical_object_id, power))
    return tuple(sorted(powers))


def _effective_absorb_instances(data):
    from .damage_prevention_scope import AbsorbLimit

    return AbsorbLimit.effective_instances(data)


def _absorb_effects(
    host: DamageModifierHost, proposals: Sequence[DamageProposal],
    effects: Iterable[ReplacementEffect],
) -> Iterable[ReplacementEffect]:
    from .damage_prevention_scope import AbsorbLimit

    sources = sorted({p.source.identity_key for p in proposals if not p.unpreventable})
    if not sources:
        return
    # Include potential redirect destinations. Event predicates evaluate
    # against the current recipient after each replacement, not the proposal.
    recipients = {p.recipient.ref for p in proposals if p.recipient.kind == "permanent"}
    recipients.update(
        operation.target for effect in effects for operation in effect.operations
        if isinstance(operation, RedirectDamage)
    )
    if not recipients:
        return
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.ref not in recipients:
            continue
        instances = _effective_absorb_instances(host._effective_card_data(card))
        for index, amount in enumerate(instances):
            if not amount:
                continue
            for source in sources:
                limit = AbsorbLimit(card.logical_object_id, source, index, amount)
                identity = limit.effect_id
                yield ReplacementEffect(
                    effect_id=identity,
                    source_id=card.ref,
                    event_kind="damage",
                    replacement_class=ReplacementClass.OTHER,
                    conditions=limit.conditions(),
                    operations=(PreventUsingShield(
                        shield_id=identity, remaining=amount, consume_on_application=False,
                    ),),
                    label=f"Absorb {amount} on {card.ref}",
                )


def collect_damage_modifier_effects(
    host: DamageModifierHost,
    *,
    snapshot: DamageModifierSnapshot | None = None,
    proposals: Sequence[DamageProposal] = (),
    ambient: Sequence[ReplacementEffect] = (),
) -> tuple[ReplacementEffect, ...]:
    """Lower durable modifiers and batch-local static prevention."""

    from .damage import DamageError, recipient_snapshot

    current = snapshot or damage_modifier_snapshot(host)
    effects: list[ReplacementEffect] = []
    source_powers = None
    for shield in current.shields:
        if _subject_is_current(host, shield.subject):
            if shield.scope.source_power_max is not None and source_powers is None:
                source_powers = _current_battlefield_source_powers(host)
            effects.append(_shield_replacement_effect(shield, source_powers=source_powers))
    for redirection in current.redirections:
        scope = redirection.controller_scope
        require_phased_in = (
            redirection.maximum_damage is not None or scope is not None
            or redirection.chosen_source_scope_version is not None
        )
        if scope is not None and redirection.controller not in host.active_seats:
            continue
        if not _subject_is_current(host, redirection.subject, require_phased_in=require_phased_in) or not _subject_is_current(
            host, redirection.destination, require_phased_in=require_phased_in,
        ):
            continue
        try:
            destination = recipient_snapshot(
                host,
                redirection.destination.ref,
                actor=redirection.controller,
            )
        except DamageError:
            # CR 614.9: an invalid destination makes redirection do nothing.
            continue
        if scope is not None:
            from .rules.controller_damage_redirection import DESTINATION_TYPES

            if DESTINATION_TYPES[scope].isdisjoint(destination.types):
                continue
        if (
            (redirection.creature_destination_only or redirection.chosen_source_scope_version == 2)
            and "creature" not in destination.types
        ):
            continue
        effects.append(_redirection_replacement_effect(redirection, destination))
    effects.extend(_absorb_effects(host, proposals, (*ambient, *effects)))
    ids = [effect.effect_id for effect in effects]
    if len(ids) != len(set(ids)):
        raise DamageModifierError("Durable damage modifier IDs must be unique")
    return tuple(sorted(effects, key=lambda effect: effect.effect_id))


@dataclass(frozen=True, slots=True)
class DamageModifierCommitPlan:
    state_fingerprint: str = ""
    shield_remaining: tuple[tuple[str, int], ...] = ()
    remove_shields: tuple[str, ...] = ()
    remove_redirections: tuple[str, ...] = ()


def _modifier_state_fingerprint(snapshot: DamageModifierSnapshot) -> str:
    return stable_json(
        {
            "shields": [
                shield.to_dict() for shield in snapshot.shields
            ],
            "redirections": [
                effect.to_dict() for effect in snapshot.redirections
            ],
        }
    )


def plan_damage_modifier_commit(
    host: DamageModifierHost,
    events: Iterable[Any],
    *,
    snapshot: DamageModifierSnapshot | None = None,
) -> DamageModifierCommitPlan:
    current = snapshot or damage_modifier_snapshot(host)
    by_effect: dict[str, int] = {}
    applied: set[str] = set()
    for event in events:
        applied.update(str(value) for value in event.applied_effects)
        for effect_id, amount in dict(
            event.payload.get("prevention_applied") or {}
        ).items():
            by_effect[str(effect_id)] = by_effect.get(str(effect_id), 0) + int(
                amount
            )

    remaining: list[tuple[str, int]] = []
    remove_shields: list[str] = []
    for shield in current.shields:
        prevented = by_effect.get(shield.effect_id, 0)
        if prevented <= 0:
            continue
        if shield.mode == PreventionMode.AMOUNT:
            assert shield.remaining is not None
            after = shield.remaining - prevented
            if after < 0:
                raise DamageModifierError(
                    "Prepared damage over-consumed a prevention shield"
                )
            if after == 0:
                remove_shields.append(shield.shield_id)
            else:
                remaining.append((shield.shield_id, after))
        elif shield.mode == PreventionMode.NEXT_INSTANCE:
            remove_shields.append(shield.shield_id)

    remove_redirections = [
        effect.redirection_id
        for effect in current.redirections
        if effect.consume_on_application and effect.effect_id in applied
    ]
    return DamageModifierCommitPlan(
        state_fingerprint=_modifier_state_fingerprint(current),
        shield_remaining=tuple(sorted(remaining)),
        remove_shields=tuple(sorted(set(remove_shields))),
        remove_redirections=tuple(sorted(set(remove_redirections))),
    )


def commit_damage_modifier_plan(
    host: DamageModifierHost, plan: DamageModifierCommitPlan
) -> None:
    result = project_damage_modifier_snapshot(damage_modifier_snapshot(host), plan)
    host.state.damage_prevention_shields = list(result.shields)
    host.state.damage_redirections = list(result.redirections)


def validate_damage_modifier_plan(
    host: DamageModifierHost, plan: DamageModifierCommitPlan
) -> None:
    _validate_snapshot_plan(damage_modifier_snapshot(host), plan)


def _validate_snapshot_plan(snapshot: DamageModifierSnapshot, plan: DamageModifierCommitPlan) -> None:
    if not plan.state_fingerprint or plan.state_fingerprint != _modifier_state_fingerprint(snapshot):
        raise DamageModifierError("Prepared damage modifier state no longer matches GameState")
    current = {shield.shield_id: shield for shield in snapshot.shields}
    redirects = {row.redirection_id: row for row in snapshot.redirections}
    remaining = dict(plan.shield_remaining)
    removed = set(plan.remove_shields)
    consumed = set(plan.remove_redirections)
    if (
        len(current) != len(snapshot.shields) or len(redirects) != len(snapshot.redirections)
        or len(remaining) != len(plan.shield_remaining) or len(removed) != len(plan.remove_shields)
        or len(consumed) != len(plan.remove_redirections) or removed.intersection(remaining)
        or not removed.union(remaining).issubset(current) or not consumed.issubset(redirects)
        or any(current[key].mode == PreventionMode.ALL for key in removed)
        or any(not redirects[key].consume_on_application for key in consumed)
    ):
        raise DamageModifierError("Prepared damage modifier consumption is ambiguous or stale")
    for key, after in remaining.items():
        shield = current[key]
        if (shield.mode != PreventionMode.AMOUNT or shield.remaining is None
                or type(after) is not int or not 0 < after < shield.remaining):
            raise DamageModifierError("Prepared prevention consumption is stale or invalid")


def project_damage_modifier_snapshot(
    snapshot: DamageModifierSnapshot,
    plan: DamageModifierCommitPlan,
) -> DamageModifierSnapshot:
    """Validate once against the same immutable base used for the live write."""
    _validate_snapshot_plan(snapshot, plan)
    remaining = dict(plan.shield_remaining)
    removed = set(plan.remove_shields)
    consumed = set(plan.remove_redirections)
    return DamageModifierSnapshot(
        shields=tuple(
            replace(shield, remaining=remaining[shield.shield_id])
            if shield.shield_id in remaining else shield
            for shield in snapshot.shields if shield.shield_id not in removed
        ),
        redirections=tuple(row for row in snapshot.redirections if row.redirection_id not in consumed),
    )


def validate_pending_damage_modifiers(host, effects, *, error_type):
    """Replay combat choices against the durable effects on the original proposal."""
    offered = sorted(
        (effect for effect in effects if effect.effect_id.startswith(("prevention.shield:", "damage.redirection:"))),
        key=lambda effect: effect.effect_id,
    )
    try:
        current = collect_damage_modifier_effects(host)
    except DamageModifierError as exc:
        raise error_type("Combat damage prevention state is invalid") from exc
    if tuple(effect.to_dict() for effect in offered) != tuple(effect.to_dict() for effect in current):
        raise error_type("Combat damage modifiers changed after the replacement offer")


def expire_end_of_turn_damage_modifiers(state: Any) -> tuple[str, ...]:
    removed = tuple(
        sorted(
            [
                shield.shield_id
                for shield in state.damage_prevention_shields
                if shield.duration == DamageModifierDuration.UNTIL_END_OF_TURN
            ]
            + [
                effect.redirection_id
                for effect in state.damage_redirections
                if effect.duration == DamageModifierDuration.UNTIL_END_OF_TURN
            ]
        )
    )
    state.damage_prevention_shields = [
        shield
        for shield in state.damage_prevention_shields
        if shield.duration != DamageModifierDuration.UNTIL_END_OF_TURN
    ]
    state.damage_redirections = [
        effect
        for effect in state.damage_redirections
        if effect.duration != DamageModifierDuration.UNTIL_END_OF_TURN
    ]
    return removed


def expire_next_turn_damage_modifiers(state: Any, seat: str) -> tuple[str, ...]:
    removed = tuple(
        sorted(
            effect.redirection_id
            for effect in state.damage_redirections
            if (
                effect.duration == DamageModifierDuration.UNTIL_CONTROLLER_NEXT_TURN
                and effect.controller == seat
                and effect.created_turn_sequence < state.turn_sequence
            )
        )
    )
    if removed:
        removed_set = set(removed)
        state.damage_redirections = [
            effect for effect in state.damage_redirections if effect.redirection_id not in removed_set
        ]
    return removed


__all__ = [
    "ChosenDamageSource",
    "DamageModifierCommitPlan",
    "DamageModifierDuration",
    "DamageModifierError",
    "DamagePreventionShield",
    "DamageRedirectionEffect",
    "DamageSubject",
    "PreventionMode",
    "collect_damage_modifier_effects",
    "commit_damage_modifier_plan",
    "expire_end_of_turn_damage_modifiers",
    "expire_next_turn_damage_modifiers",
    "plan_damage_modifier_commit",
    "validate_damage_modifier_plan",
]
