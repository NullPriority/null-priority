"""Stack decisions, player outcomes, damage, life and mana payments."""

from __future__ import annotations
from ..semantic_runtime.stack_execution import execute_stack_copy, execute_stack_counter
from ..semantic_runtime.life_batch_intent import LifeLossBatchIntent
from ..semantic_runtime.life_gain_cost_intent import LifeGainCostBatchIntent
from ..semantic_runtime.connive_intent import ConniveCompletedIntent
from typing import Any
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..fixed_damage_set import FixedDamageSetError, resolve_fixed_damage_set
from ..effect_runtime import dispatch_effect
from ..life_state import LifeStateError, pay_life_cost
from ..replacement.immutable import thaw_value
from ..semantic_runtime import (
    AddManaIntent,
    CopyStackItemIntent,
    DealFixedDamageSetIntent,
    DomainEffectIntent,
    EliminatePlayersIntent,
    WinGameIntent,
    ExploreCompletedIntent,
    LifeChangeIntent,
    PayLifeIntent,
    PayManaCostIntent,
    RecordChoiceIntent,
    RetargetStackItemIntent,
)


class ResolutionIntentMixin:
    def fixed_damage_active_seats(self) -> tuple[str, ...]:
        return tuple(self.active_seats)

    def fixed_damage_apnap_order(self) -> tuple[str, ...]:
        return tuple(self.apnap_order())

    def fixed_damage_object_rows(self, actor: str):
        return tuple(self._semantic_choice_object_rows(actor))

    def deal_fixed_damage_set_intent(
        self,
        intent: DealFixedDamageSetIntent,
    ):
        try:
            result = resolve_fixed_damage_set(
                self,
                actor=intent.actor,
                source_ref=intent.source_ref,
                amount=intent.amount,
                spec=intent.spec,
                reason=intent.reason,
                replacement_selections=tuple(
                    thaw_value(value)
                    for value in intent.replacement_selections
                ),
                replacement_event_ids=intent.replacement_event_ids,
                source_override=(thaw_value(intent.source_snapshot) if intent.source_snapshot is not None else None),
                death_exile_scope=intent.death_exile_scope,
                allocated_recipients=intent.allocated_recipients,
            )
            if intent.apply_allocated_damage_riders:
                from ..rules.allocated_damage_riders import apply_allocated_damage_riders

                apply_allocated_damage_riders(self, intent, result.events)
            if intent.gain_life_from_dealt:
                from ..rules.committed_quantity_followups import damage_dealt_life_followup

                return damage_dealt_life_followup(result.dealt_amount)
            return result
        except FixedDamageSetError as exc:
            raise GameRuleError(str(exc)) from exc

    def apply_domain_effect_intent(self, intent: DomainEffectIntent) -> Any:
        try:
            effect = thaw_value(intent.effect)
            return dispatch_effect(
                self,
                effect,
                actor=intent.actor,
                operation=intent.operation,
                reason=intent.reason,
            )
        except KeyError as exc:
            raise GameRuleError(
                f"Malformed {intent.operation!r} effect: missing {exc.args[0]!r}"
            ) from exc

    def apply_mana_intent(self, intent: AddManaIntent) -> int:
        return int(
            dispatch_effect(
                self,
                {
                    "op": "mana",
                    "player": intent.player,
                    "color": intent.color,
                    "amount": intent.amount,
                    "source": intent.source_ref,
                    **({"retain_until": "end_of_turn",
                        "_runtime_source": ResolutionEffectSource(
                            stack_ref=intent.retained_stack_ref, card_ref=intent.source_ref,
                        ).to_dict()}
                       if intent.retained_stack_ref is not None else {}),
                    **({"spend_restriction": intent.spend_restriction} if intent.spend_restriction is not None else {}),
                },
                actor=intent.actor,
                operation="mana",
                reason=intent.reason,
            )
        )

    def record_choice_intent(self, intent: RecordChoiceIntent) -> None:
        from .amass import AMASS_COMPLETED, commit_amass_completion

        if intent.event_code == AMASS_COMPLETED:
            return commit_amass_completion(self, intent)

        changed_objects = [
            card.object_id
            for ref in intent.changed_object_refs
            for card in [
                next(
                    (
                        candidate
                        for candidate in self.state.cards.values()
                        if candidate.ref == ref
                    ),
                    None,
                )
            ]
            if card is not None
        ]
        self._log(
            intent.actor,
            intent.event_code,
            intent.message,
            dict(intent.details),
            importance=intent.importance,
            visibility=intent.visibility,
            changed_objects=changed_objects,
            changed_players=intent.changed_players,
        )

    def complete_explore_intent(self, intent: ExploreCompletedIntent) -> None:
        from ..semantic_runtime.explore import commit_explore_completion
        commit_explore_completion(self, intent)

    def complete_connive_intent(self, intent: ConniveCompletedIntent) -> None:
        retained = intent.conniver
        current = self.state.cards.get(retained.object_id)
        details = {
            'player': retained.controller, 'controller': retained.controller,
            'conniver': retained.ref, 'conniver_object_id': retained.object_id,
            'conniver_logical_object_id': retained.logical_object_id,
            'count': intent.count, 'nonlands_discarded': intent.nonlands_discarded,
            'reason': intent.reason,
        }
        from ..rules.connive_type_facts import committed as committed_connive_types
        facts=committed_connive_types(self,retained)
        if facts is not None:details.update(facts)
        self._log(intent.actor, 'connive.complete', f'{retained.ref} connived for {retained.controller}.', details,
                  importance=2, changed_players=[retained.controller],
                  changed_objects=([retained.object_id] if current is not None
                                   and current.logical_object_id == retained.logical_object_id else []))
        self._dispatch_semantic_event('permanent.connives', details)

    def apply_life_gain_cost_batch_intent(self, intent: LifeGainCostBatchIntent) -> int:
        from .life_intent_commit import apply_life_gain_cost_batch_intent
        return apply_life_gain_cost_batch_intent(self,intent)

    def apply_life_loss_batch_intent(self, intent: LifeLossBatchIntent) -> int:
        from .life_intent_commit import apply_life_loss_batch_intent
        return apply_life_loss_batch_intent(self,intent)

    def apply_life_change_intent(self, intent: LifeChangeIntent) -> int:
        from .life_intent_commit import apply_life_change_intent
        return apply_life_change_intent(self,intent)

    def pay_life_intent(self, intent: PayLifeIntent) -> int:
        try:
            transition = pay_life_cost(
                self,
                intent.player,
                intent.amount,
                recorded_by_caller=True,
            )
        except LifeStateError as exc:
            raise GameRuleError(str(exc)) from exc
        self._log(
            intent.actor,
            "life.pay",
            f"{intent.player} paid {intent.amount} life.",
            {
                "player": intent.player,
                "amount": intent.amount,
                "reason": intent.reason,
            },
            importance=1,
            changed_players=[intent.player],
        )
        return transition.after

    def pay_mana_cost_intent(self, intent: PayManaCostIntent) -> None:
        from ..rules.mana_pool_payment import MANA_POOL_PAYMENT_FIELD

        requirements = self._mana_vector(dict(intent.requirements))
        if not self._cost_is_affordable(intent.player, requirements):
            raise GameRuleError("The optional payment is no longer payable")
        self._pay_for_cost(
            intent.player,
            requirements,
            ({"pay": "auto"} if intent.pool_payment is None
             else {MANA_POOL_PAYMENT_FIELD: thaw_value(intent.pool_payment)}),
        )
        changed_objects: list[str] = []
        if intent.changed_object_ref:
            card = self._resolve_object(intent.actor, intent.changed_object_ref)
            changed_objects.append(card.object_id)
        self._log(
            intent.actor,
            intent.event_code,
            intent.message,
            thaw_value(intent.details),
            importance=2,
            changed_objects=changed_objects,
            changed_players=[intent.player],
        )

    counter_stack_intent = execute_stack_counter

    def player_outcome_intent(self, intent: EliminatePlayersIntent | WinGameIntent) -> None:
        from ..state_based_execution import OutcomeRoster, StateBasedExecutionError, commit_effect_outcomes, outcome_seats

        # Resolve one instruction before any departing source can change
        # restrictions. Keep prior no-op semantics for absent recipients.
        active = frozenset(self.active_seats)
        from ..semantic_runtime.intents import SimultaneousResultIntent

        wins = draws = losses = ()
        if isinstance(intent, WinGameIntent):
            wins = (intent.player,) if intent.player in active else ()
            reason = "win effect"
        else:
            # Validate before filtering. A scalar seat must not expand into
            # multiple losses, nor can empty text stand in for a draw.
            try:
                recipients = outcome_seats(intent.players)
            except StateBasedExecutionError as exc:
                raise GameRuleError(str(exc)) from exc
            losses = tuple(s for s in recipients if s in active)
            reason = intent.reason
            if isinstance(intent, SimultaneousResultIntent):
                resolving = None
                for frame in reversed(getattr(self.state, "stack", ())):
                    marker = frame.context.get("currently_resolving", False)
                    if type(marker) is not bool or (marker and resolving is not None):
                        raise GameRuleError("Invalid resolving outcome frame")
                    if marker:
                        resolving = frame
                if (type(intent.actor) is not str or intent.actor not in active
                        or (resolving is not None and resolving.controller != intent.actor)
                        or type(intent.players) is not tuple or type(intent.win_for_actor) is not bool
                        or intent.win_for_actor != bool(intent.players)
                        or len(losses) != len(intent.players) or len(set(losses)) != len(losses)):
                    raise GameRuleError("Invalid simultaneous outcome roster")
                if intent.win_for_actor:
                    wins = (intent.actor,)
                else:
                    draws = (intent.actor,)
        if wins or losses or draws:
            commit_effect_outcomes(
                self, OutcomeRoster.current(self), wins=wins, losses=losses,
                draw_controllers=draws, reason=reason,
            )

    def copy_stack_item_intent(self, intent: CopyStackItemIntent) -> str | None:
        return execute_stack_copy(self, intent)

    def retarget_stack_item_intent(
        self,
        intent: RetargetStackItemIntent,
    ) -> str:
        target = next(
            (
                item
                for item in self.state.stack
                if item.ref == intent.target_stack_ref
            ),
            None,
        )
        if target is None:
            raise GameRuleError(
                "The stack object selected for retargeting no longer exists"
            )
        if intent.excluded_name is not None:
            from .revealed_library_top import require_reveal_target_intent

            require_reveal_target_intent(self, intent, target)
        previous_targets = tuple(target.targets)
        previous_target_snapshots = target.context.get("target_snapshots", {})
        target.targets = list(intent.targets)
        target.context["target_groups"] = thaw_value(intent.target_groups)
        target.context["target_snapshots"] = (
            thaw_value(intent.target_snapshots) if intent.target_snapshots is not None
            else {ref: self._target_snapshot(ref) for ref in intent.targets}
        )
        target.context["targets_revalidated"] = False
        from ..rules.target_announcements import dispatch_target_announcements
        dispatch_target_announcements(
            self, target, previous_targets=previous_targets, previous_target_snapshots=previous_target_snapshots,
            chooser=intent.actor, excluded_name=intent.excluded_name,
            chose_targets=bool(intent.targets) and (
                previous_targets != tuple(intent.targets) or previous_target_snapshots != target.context["target_snapshots"]
            ),
            collect_ward=intent.collect_single_target_ward or intent.target_snapshots is not None,
        )
        self._log(
            intent.actor,
            "stack.retarget",
            f"{intent.actor} chose targets for {target.ref}.",
            {
                "stack": target.ref,
                "targets": list(intent.targets),
                "source": intent.source_stack_ref,
            },
            importance=2,
        )
        return target.ref
