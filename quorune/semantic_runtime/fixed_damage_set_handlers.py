from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..announced_damage import ALLOCATED_DAMAGE_RIDERS_FIELD, ANNOUNCED_DAMAGE_EFFECT_FIELD, AllocatedDamageRecipient
from ..rules.collective_source_damage import COLLECTIVE_DAMAGE_RECIPIENTS, allocated_collective_damage
from ..fixed_damage_set_model import (
    DEALT_LIFE_GAIN_FIELD,
    CombatPlayerCreatureDamageGroup,
    FixedDamageSetError,
    FixedDamageSetSpec,
    PermanentControllerRelation,
    PermanentDamageGroup,
    TargetPlayerDamageGroup,
)
from ..damage_death_exile_model import DAMAGE_DEATH_EXILE_FIELD, damage_death_exile_scope
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import DealFixedDamageSetIntent, IntentPlan


_REASON_FIELD = "".join(("rea", "son"))
_FIELDS = frozenset(
    {
        "op",
        "source",
        "amount",
        "groups",
        ANNOUNCED_DAMAGE_EFFECT_FIELD,
        ALLOCATED_DAMAGE_RIDERS_FIELD,
        COLLECTIVE_DAMAGE_RECIPIENTS,
        'fixed_target_controller_damage',
        _REASON_FIELD,
        "_replacement_selections",
        "_replacement_event_ids",
        "source_snapshot",
        DAMAGE_DEATH_EXILE_FIELD,
        DEALT_LIFE_GAIN_FIELD,
    }
)


def _sequence(value: Any, *, field: str) -> tuple[Any, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise SemanticNodeError(f"Fixed damage-set {field} must be an array")
    return tuple(value)


def _bound_player_damage_recipients(effect, *, context):
    if effect['amount'].get('kind') == 'bound_per_player_current_life_damage_amount':
        from ..rules.per_player_life_damage import bound_per_player_life_damage_recipients as resolve
    else:
        from ..rules.per_player_query_damage import bound_per_player_query_damage_recipients as resolve
    return resolve(effect, context=context)


@dataclass(frozen=True, slots=True)
class FixedDamageSetHandler:
    handler_id: str = "generic.damage-fixed-set.v1"
    schema_version: int = 1
    family: str = "effect.damage-fixed-set"
    operation: str = "damage_fixed_set"
    rule_references: tuple[str, ...] = (
        "120.1",
        "120.2",
        "120.4",
        "608.2c",
        "616.1",
    )
    capability_dependencies: tuple[str, ...] = (
        "damage.batch.fixed_set",
    )

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        unknown = sorted(set(effect) - _FIELDS)
        if unknown:
            raise SemanticNodeError(
                "Fixed damage-set effect has unknown fields: "
                + ", ".join(unknown)
            )
        with_riders = ALLOCATED_DAMAGE_RIDERS_FIELD in effect
        if with_riders and (type(effect[ALLOCATED_DAMAGE_RIDERS_FIELD]) is not int
                            or effect[ALLOCATED_DAMAGE_RIDERS_FIELD] not in (1, 2)):
            raise SemanticNodeError("Committed damage riders require their exact bound version")
        gain_life = DEALT_LIFE_GAIN_FIELD in effect
        if gain_life and (type(effect[DEALT_LIFE_GAIN_FIELD]) is not int or effect[DEALT_LIFE_GAIN_FIELD] != 1):
            raise SemanticNodeError("Dealt damage life gain requires its exact result version")
        source_ref = effect.get("source")
        if type(source_ref) is not str or not source_ref:
            raise SemanticNodeError(
                "Fixed damage-set effects require one represented source"
            )
        amount = effect.get("amount")
        bound_recipients = None
        if isinstance(amount, Mapping):
            if any(field in effect for field in ('fixed_target_controller_damage',ANNOUNCED_DAMAGE_EFFECT_FIELD,
                                                   DAMAGE_DEATH_EXILE_FIELD,COLLECTIVE_DAMAGE_RECIPIENTS)):
                raise SemanticNodeError('Per-player query damage cannot mix recipient encodings')
            try:amount,bound_recipients=_bound_player_damage_recipients(effect,context=context)
            except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
        elif type(amount) is not int or amount < 0:
            raise SemanticNodeError(
                "Fixed damage-set amount must be a nonnegative integer"
            )
        spec = None
        allocated_recipients = None
        if bound_recipients is not None:
            allocated_recipients = bound_recipients
        elif 'fixed_target_controller_damage' in effect:
            from ..rules.fixed_dual_damage import bound_fixed_dual_damage_recipients
            if any(field in effect for field in ('groups',ANNOUNCED_DAMAGE_EFFECT_FIELD,DAMAGE_DEATH_EXILE_FIELD,
                                                   COLLECTIVE_DAMAGE_RECIPIENTS)):
                raise SemanticNodeError('Fixed target/controller damage cannot mix recipient encodings')
            try:
                allocated_recipients = bound_fixed_dual_damage_recipients(
                    effect['fixed_target_controller_damage'],actor=context.actor,amount=amount)
            except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
        elif COLLECTIVE_DAMAGE_RECIPIENTS in effect:
            if any(field in effect for field in ("groups", ANNOUNCED_DAMAGE_EFFECT_FIELD, DAMAGE_DEATH_EXILE_FIELD)):
                raise SemanticNodeError("Collective damage cannot mix recipient encodings")
            try:
                allocated_recipients = allocated_collective_damage(
                    effect[COLLECTIVE_DAMAGE_RECIPIENTS], amount=amount, query=context.query,
                )
                amount = sum(recipient.amount for recipient in allocated_recipients)
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
        elif ANNOUNCED_DAMAGE_EFFECT_FIELD in effect:
            recipients = effect[ANNOUNCED_DAMAGE_EFFECT_FIELD]
            if "groups" in effect or not isinstance(recipients, (list, tuple)):
                raise SemanticNodeError("Announced damage requires bound allocated recipients")
            try:
                allocated_recipients = tuple(AllocatedDamageRecipient.from_dict(row) for row in recipients)
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
        else:
            try:
                spec = FixedDamageSetSpec.from_dict({"groups": effect.get("groups")})
            except FixedDamageSetError as exc:
                raise SemanticNodeError(str(exc)) from exc
        target_player_groups = tuple(
            group for group in (spec.groups if spec is not None else ())
            if isinstance(group, TargetPlayerDamageGroup)
        )
        allow_controller_target = any(group.allow_controller for group in target_player_groups)
        for group in spec.groups if spec is not None else ():
            if isinstance(group, TargetPlayerDamageGroup):
                context.query.require_active_seat(group.target)
                if not group.allow_controller and group.target == context.actor:
                    raise SemanticNodeError(
                        "Target-opponent damage cannot select the effect controller"
                    )
                continue
            if isinstance(group, CombatPlayerCreatureDamageGroup):
                context.query.require_known_seat(group.player)
                continue
            if (
                isinstance(group, PermanentDamageGroup)
                and group.controller_relation
                is PermanentControllerRelation.TARGET_PLAYER
            ):
                context.query.require_active_seat(
                    str(group.target_controller or "")
                )
                if not allow_controller_target and group.target_controller == context.actor:
                    raise SemanticNodeError(
                        "Target-opponent damage cannot select the effect controller"
                    )
        raw_reason = effect.get(_REASON_FIELD)
        if raw_reason is not None and (
            type(raw_reason) is not str or not raw_reason
        ):
            raise SemanticNodeError(
                "Fixed damage-set reason must be a nonempty string"
            )
        selections = _sequence(
            effect.get("_replacement_selections"),
            field="replacement selections",
        )
        event_ids = _sequence(
            effect.get("_replacement_event_ids"),
            field="replacement event identities",
        )
        try:
            intent = DealFixedDamageSetIntent(
                actor=context.actor,
                source_ref=source_ref,
                amount=amount,
                spec=spec,
                reason=raw_reason or context.default_reason,
                replacement_selections=selections,
                replacement_event_ids=event_ids,
                source_snapshot=effect.get('source_snapshot'),
                death_exile_scope=damage_death_exile_scope(effect),
                allocated_recipients=allocated_recipients,
                gain_life_from_dealt=gain_life,
                apply_allocated_damage_riders=with_riders,
                populate_on_death=effect.get(ALLOCATED_DAMAGE_RIDERS_FIELD) == 2,
            )
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(intent,),
        )


FIXED_DAMAGE_SET_HANDLERS = (FixedDamageSetHandler(),)


__all__ = ["FIXED_DAMAGE_SET_HANDLERS", "FixedDamageSetHandler"]
