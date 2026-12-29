"""Counter placement, removal, proliferation and time travel."""

from __future__ import annotations
from ..rules.time_travel import TimeTravelIntent, execute_time_travel
from ..rules.opponent_blight import OpponentBlightBatchIntent
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
from ..counter_placement import CounterPlacementError, CounterPlacementRequest, place_counters
from ..counter_doubling import (
    player_counter_doubling_requests,
    resolve_effect_counters_on_refs as place_counters_on_refs,
)
from ..counter_names import ALL_COUNTER_AMOUNTS
from ..counter_placement_sets import CounterPlacementSetError
from ..counter_doubling import resolve_effect_counter_set as resolve_counter_placement_set
from ..counter_placement_targets import CounterPlacementTargetSetError, resolve_counter_placement_targets
from ..counter_removal import (
    FateCleanup,
    AllPermanentCountersThenTokenExileIntent,
    RemoveAllOpponentCountersIntent,
    commit_all_counter_removal_effect,
    commit_counter_removal_effect,
    AllCounterRemovalResult,
    CounterRemoval,
    CounterRemovalError,
    CounterRemovalResult,
    plan_all_counter_removal_effect,
    plan_counter_removal_effect,
)
from ..counter_state import CounterTransition, player_counter_snapshot
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..replacement.ordering import ReplacementChoiceRequired
from ..semantic_runtime import (
    PlaceCounterBatchIntent,
    PlaceCountersIntent,
    PlaceCountersOnSetIntent,
    PlaceCountersOnTargetsIntent,
    PlacePlayerCountersIntent,
    RemoveAllCountersIntent,
    RemoveCountersIntent,
    ProliferateIntent,
)
from .chosen_counter_removal import (
    record_counter_removal,
    commit_chosen_counter_batch,
    commit_loyalty_for_impulse,
)
from .saga_lore_reward import commit_saga_lore_reward
from ..util import unique_preserving_order


class CounterIntentMixin:
    def counter_target_active_seats(self) -> tuple[str, ...]:
        return tuple(self.active_seats)

    def counter_target_apnap_order(self) -> tuple[str, ...]:
        return tuple(self.apnap_order())

    def counter_target_object_rows(
        self,
        actor: str,
        refs: tuple[str, ...],
    ):
        by_ref = {
            row.ref: row
            for row in self._semantic_choice_object_rows(actor)
            if row.zone == "battlefield" and not row.phased_out
        }
        return tuple(by_ref[ref] for ref in refs if ref in by_ref)

    def _log_each_kind_increment(
        self, actor: str, message: str, *, target: str | None, target_kind: str | None,
        count: int, source_ref: str | None, fizzled: bool, importance: int = 1, **extra: Any,
    ) -> None:
        self._log(
            actor, "counter.target_each_kind_increment", message,
            {"target": target, "target_kind": target_kind, "counter_placements": count,
             "source": source_ref, "fizzled": fizzled},
            importance=importance, **extra,
        )

    def _apply_each_kind_requests(
        self, *, actor: str, subject_kind: str, subject_id: str, counts: Mapping[str, int],
        source_ref: str | None, reason: str, replacement_selections: tuple[object, ...],
    ):
        requests = tuple(
            CounterPlacementRequest(
                subject_kind=subject_kind, subject_id=subject_id, counter_name=name,
                amount=1, placing_player=actor, source_ref=source_ref,
            )
            for name in sorted(counts)
        )
        try:
            return place_counters(
                self, requests,
                selections=tuple(thaw_value(value) for value in replacement_selections),
                reason=reason,
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc

    def _increment_player_counter_kinds(
        self, *, actor: str, target: str, source_ref: str | None, reason: str,
        replacement_selections: tuple[object, ...],
    ) -> tuple[str, ...]:
        from ..rad_counter_model import RAD_COUNTER
        from ..rad_counters import require_rad_authority

        player = self.state.players.get(target)
        if player is None or not player.in_game or target not in self.active_seats:
            self._log_each_kind_increment(
                actor, f"{actor}'s counter increment fizzled (player {target} not in game).",
                target=target, target_kind="player", count=0, source_ref=source_ref, fizzled=True,
            )
            return ()
        counts = player_counter_snapshot(player)
        if not counts:
            self._log_each_kind_increment(
                actor, f"{actor} resolved counter increment on {target} (no counters present).",
                target=target, target_kind="player", count=0, source_ref=source_ref, fizzled=False,
            )
            return ()
        if RAD_COUNTER in counts:
            require_rad_authority(self)
        results = self._apply_each_kind_requests(
            actor=actor, subject_kind="player", subject_id=target, counts=counts,
            source_ref=source_ref, reason=reason, replacement_selections=replacement_selections,
        )
        changed = sorted({r.subject_id for r in results if r.subject_kind == "player" and r.after != r.before})
        self._log_each_kind_increment(
            actor, f"{actor} added one counter of each kind to {target}.",
            target=target, target_kind="player", count=len(results), source_ref=source_ref,
            fizzled=False, importance=2, changed_players=changed,
        )
        return tuple(unique_preserving_order(r.subject_id for r in results))

    def increment_each_counter_kind_on_target(
        self,
        *,
        actor: str,
        target: str | None,
        source_ref: str | None,
        reason: str,
        replacement_selections: tuple[object, ...] = (),
    ) -> tuple[str, ...]:
        """Give one targeted permanent or player another counter of each kind already there."""
        from ..counter_snapshot import permanent_counter_snapshot

        if target is None:
            self._log_each_kind_increment(
                actor, f"{actor}'s counter increment fizzled (no legal target).",
                target=None, target_kind=None, count=0, source_ref=source_ref, fizzled=True,
            )
            return ()
        if target in self.state.players:
            return self._increment_player_counter_kinds(
                actor=actor, target=target, source_ref=source_ref, reason=reason,
                replacement_selections=replacement_selections,
            )
        rows = self.counter_target_object_rows(actor, (target,))
        if not rows:
            self._log_each_kind_increment(
                actor, f"{actor}'s counter increment fizzled (permanent {target} no longer on battlefield).",
                target=target, target_kind="permanent", count=0, source_ref=source_ref, fizzled=True,
            )
            return ()
        row = rows[0]
        if not row.known_to_actor:
            raise GameRuleError("Target counter state is unavailable")
        try:
            counts = permanent_counter_snapshot(row.counters)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        if not counts:
            self._log_each_kind_increment(
                actor, f"{actor} resolved counter increment on {row.ref} (no counters present).",
                target=row.ref, target_kind="permanent", count=0, source_ref=source_ref, fizzled=False,
            )
            return ()
        results = self._apply_each_kind_requests(
            actor=actor, subject_kind="permanent", subject_id=row.object_id, counts=counts,
            source_ref=source_ref, reason=reason, replacement_selections=replacement_selections,
        )
        changed = sorted({r.subject_id for r in results if r.subject_kind == "permanent" and r.after != r.before})
        self._log_each_kind_increment(
            actor, f"{actor} added one counter of each kind to {row.ref}.",
            target=row.ref, target_kind="permanent", count=len(results), source_ref=source_ref,
            fizzled=False, importance=2, changed_objects=changed,
        )
        return tuple(unique_preserving_order(self.state.cards[r.object_id].ref for r in results))

    def place_counters_intent(
        self,
        intent: PlaceCountersIntent,
    ) -> tuple[str, ...]:
        from ..semantic_runtime.counter_placement_handlers import (
            TARGET_EACH_KIND_INCREMENT_AMOUNT,
        )

        if intent.amount == TARGET_EACH_KIND_INCREMENT_AMOUNT:
            if intent.counter_name is not None or len(intent.object_refs) != 1:
                raise GameRuleError(
                    "Each-kind counter increment requires one target and no fixed counter name"
                )
            return self.increment_each_counter_kind_on_target(
                actor=intent.actor,
                target=intent.object_refs[0],
                source_ref=intent.source_ref,
                reason=intent.reason,
                replacement_selections=intent.replacement_selections,
            )
        try:
            results = place_counters_on_refs(
                self,
                actor=intent.actor,
                object_refs=intent.object_refs,
                counter_name=intent.counter_name,
                amount=intent.amount,
                selections=intent.replacement_selections,
                reason=intent.reason,
                source_ref=intent.source_ref,
                effect_generated=intent.effect_generated,
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        from ..evolve import record_evolution
        record_evolution(self, intent, results)
        return tuple(
            self.state.cards[result.object_id].ref for result in results
        )

    def place_opponent_blight_batch_intent(self, intent: OpponentBlightBatchIntent) -> tuple[str, ...]:
        from .blight import commit_opponent_blight_batch

        return commit_opponent_blight_batch(self, intent)

    def place_counter_batch_intent(
        self,
        intent: PlaceCounterBatchIntent,
    ) -> tuple[str, ...]:
        try:
            cards = tuple(self._resolve_object(intent.actor, ref, zones={"battlefield"})
                          for ref in intent.object_refs)
            if intent.recipient_identity is not None and (
                    cards[0].logical_object_id != intent.recipient_identity
                    or not intent.source_departure and intent.source_ref != intent.object_ref
                    and cards[0].controller != intent.actor
                    or cards[0].phased_out):
                return ()
            results = place_counters(
                self,
                tuple(
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=card.object_id,
                        counter_name=placement.counter_name,
                        amount=placement.amount,
                        placing_player=intent.actor,
                        source_ref=intent.source_ref,
                    )
                    for card in cards
                    for placement in intent.placements
                ),
                selections=intent.replacement_selections,
                reason=intent.reason,
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        return tuple(
            unique_preserving_order(
                self.state.cards[result.object_id].ref for result in results
            )
        )

    def remove_counters_intent(
        self,
        intent: RemoveCountersIntent,
    ) -> CounterRemovalResult:
        try:
            card = self._resolve_object(
                intent.actor,
                intent.object_ref,
                zones={"battlefield"},
            )
            plan = plan_counter_removal_effect(
                self,
                CounterRemoval(
                    object_id=card.object_id,
                    counter_name=intent.counter_name,
                    amount=intent.amount,
                    expected_zone="battlefield",
                    expected_logical_object_id=card.logical_object_id,
                ),
            )
            result = commit_counter_removal_effect(self, plan)
        except CounterRemovalError as exc:
            raise GameRuleError(str(exc)) from exc
        record_counter_removal(self, intent, card, result)
        return result

    remove_counter_batch_intent = commit_chosen_counter_batch

    remove_loyalty_for_impulse_intent = commit_loyalty_for_impulse

    commit_saga_lore_reward_intent = commit_saga_lore_reward

    def remove_all_counters_intent(
        self,
        intent: RemoveAllCountersIntent | AllPermanentCountersThenTokenExileIntent | RemoveAllOpponentCountersIntent | FateCleanup,
    ) -> AllCounterRemovalResult | tuple[AllCounterRemovalResult, ...] | tuple[CounterTransition, ...]:
        if isinstance(intent, RemoveAllOpponentCountersIntent):
            from ..counter_removal import commit_all_opponent_counter_removals

            try:
                results = commit_all_opponent_counter_removals(self, intent.actor)
            except CounterRemovalError as exc:
                raise GameRuleError(str(exc)) from exc
            for result in results:
                self._log(intent.actor, "player.counters_removed",
                          f"{result.subject_id} lost {-result.applied_delta} {result.counter_name} counter(s).",
                          {"player": result.subject_id, "counter": result.counter_name,
                           "amount": -result.applied_delta, "source": intent.source_ref, "reason": intent.reason},
                          importance=1, changed_players=[result.subject_id])
            return results
        if isinstance(intent, FateCleanup):
            from ..counter_removal import commit_all_permanent_counter_removals
            try:
                results = commit_all_permanent_counter_removals(self, counter_name="fate")
            except CounterRemovalError as exc:
                raise GameRuleError(str(exc)) from exc
            for result in results:
                self._record_all_removed_counters(
                    result, self.state.cards[result.object_id], actor=intent.actor, source_ref=intent.source_ref,
                )
            return results
        if isinstance(intent, AllPermanentCountersThenTokenExileIntent):
            from ..counter_removal import commit_all_permanent_counter_removals

            try:
                results = commit_all_permanent_counter_removals(self)
            except CounterRemovalError as exc:
                raise GameRuleError(str(exc)) from exc
            for result in results:
                self._record_all_removed_counters(
                    result, self.state.cards[result.object_id], actor=intent.actor, source_ref=intent.source_ref,
                )
            token_ids = sorted(card.object_id for card in self.state.cards.values()
                               if card.zone == "battlefield" and card.is_token and not card.phased_out)
            if token_ids:
                self._move_cards_simultaneously(
                    [(object_id, "exile") for object_id in token_ids], reason=intent.reason, log=True,
                )
            return results
        try:
            card = self._resolve_object(
                intent.actor,
                intent.object_ref,
                zones={"battlefield"},
            )
            result = commit_all_counter_removal_effect(
                self,
                plan_all_counter_removal_effect(
                    self,
                    object_id=card.object_id,
                    expected_zone="battlefield",
                    expected_logical_object_id=card.logical_object_id,
                    counter_name=intent.counter_name,
                ),
            )
        except CounterRemovalError as exc:
            raise GameRuleError(str(exc)) from exc
        self._record_all_removed_counters(result, card, actor=intent.actor, source_ref=intent.source_ref)
        return result

    def _record_all_removed_counters(self, result, card, *, actor, source_ref):
        removed = dict(result.removed)
        self._log(
            actor,
            "permanent.counters_removed",
            f"{card.ref} had {result.total_removed} counter(s) removed.",
            {
                "object": card.ref,
                "removed": removed,
                "total_removed": result.total_removed,
                "source": source_ref,
            },
            importance=1,
            changed_objects=([card.object_id] if result.total_removed else []),
        )
        if removed.get("defense", 0) and card.counters.get("defense", 0) == 0:
            self._queue_siege_defeated_trigger(card)

    def place_counters_on_set_intent(
        self,
        intent: PlaceCountersOnSetIntent,
    ) -> tuple[str, ...]:
        try:
            from ..rules import source_death_named_counters as named

            spec = intent.spec
            resolving = tuple(item for item in self.state.stack
                              if item.context.get("currently_resolving") is True)
            if intent.rules_name is None:
                for item in resolving:
                    if item.semantic_key:
                        program = self.semantics.get(item.semantic_key)
                        if program is not None and named.runtime_dependencies(program):
                            raise CounterPlacementSetError("Named placement lost its rules name")
            else:
                from ..affected_permanents import bind_creature_set, select_affected_permanents
                from ..card_printing import normalized_printing_name
                from ..native_rules import native

                if len(resolving) != 1 or resolving[0].controller != intent.actor:
                    raise CounterPlacementSetError("Expected one resolving named counter trigger")
                item = resolving[0]
                program = self.semantics.get(item.semantic_key)
                if (program is None or not self.semantic_program_is_current_trusted(program)
                        or not named.runtime_dependencies(program) or len(program.effects) != 1):
                    raise CounterPlacementSetError("Expected an authorized death counter program")
                checked = named.bind(self, item, program.effects[0])
                if (not checked or checked.get("resolved_creature_name") != intent.rules_name
                        or checked.get("amount") != intent.amount or checked.get("source") != intent.source_ref):
                    raise CounterPlacementSetError("Named counter intent changed after binding")
                candidates = select_affected_permanents(
                    self.affected_permanent_object_rows(intent.actor), spec, actor=intent.actor,
                    active_seats=self.affected_permanent_active_seats(),
                    apnap_order=self.affected_permanent_apnap_order(), source_ref=intent.source_ref,
                )
                matches = native.chosen_name_lands(normalized_printing_name(intent.rules_name), [
                    (row.object_id, row.ref, True,
                     [normalized_printing_name(name) for name in self.public_zone_move_rules_names(row)])
                    for row in candidates
                ])
                if matches is None:
                    raise CounterPlacementSetError("Named placement lost public rules names")
                identities = frozenset(matches)
                selected = frozenset((row.object_id, row.logical_object_id, row.ref) for row in candidates
                                     if (row.object_id, row.ref) in identities)
                if len(selected) != len(matches):
                    raise CounterPlacementSetError("Invalid public named recipient")
                spec = bind_creature_set(spec, selected=selected)
            results = resolve_counter_placement_set(
                self,
                actor=intent.actor,
                spec=spec,
                counter_name=intent.counter_name,
                amount=intent.amount,
                reason=intent.reason,
                source_ref=intent.source_ref,
                paired_loyalty_source=intent.paired_loyalty_source,
                paired_loyalty_includes_source=intent.paired_loyalty_includes_source,
                source_and_subtype_identity=intent.source_and_subtype_identity,
                declared_attack_members=intent.declared_attack_members,
                replacement_selections=tuple(
                    thaw_value(value)
                    for value in intent.replacement_selections
                ),
            )
        except ReplacementChoiceRequired:
            # CR 616 suspends before commitment. Let the resolution owner ask the affected player.
            raise
        except (ValueError, KeyError, TypeError) as exc:
            raise GameRuleError(str(exc)) from exc
        return tuple(unique_preserving_order(self.state.cards[result.object_id].ref for result in results))

    def place_counters_on_targets_intent(
        self,
        intent: PlaceCountersOnTargetsIntent,
    ) -> tuple[str, ...]:
        try:
            results = resolve_counter_placement_targets(
                self,
                actor=intent.actor,
                refs=intent.object_refs,
                maximum_targets=intent.maximum_targets,
                counter_name=intent.counter_name,
                amount=intent.amount,
                target_shares=intent.target_shares,
                resolution_allocation_version=intent.resolution_allocation_version,
                reason=intent.reason,
                source_ref=intent.source_ref,
                replacement_selections=tuple(
                    thaw_value(value)
                    for value in intent.replacement_selections
                ),
            )
        except CounterPlacementTargetSetError as exc:
            raise GameRuleError(str(exc)) from exc
        return tuple(
            self.state.cards[result.object_id].ref for result in results
        )

    def place_player_counters_intent(
        self,
        intent: PlacePlayerCountersIntent,
    ) -> tuple[str, ...]:
        from ..rad_counter_model import RAD_COUNTER
        from ..rad_counters import require_rad_authority

        if intent.counter_name == RAD_COUNTER:
            require_rad_authority(self)
        for player in intent.player_ids:
            if player not in self.active_seats:
                raise GameRuleError(
                    "A player counter subject is no longer in the game"
                )
        try:
            if intent.amount == ALL_COUNTER_AMOUNTS:
                requests = player_counter_doubling_requests(self, actor=intent.actor, source_ref=intent.source_ref)
                if any(request.counter_name == RAD_COUNTER for request in requests):
                    require_rad_authority(self)
            else:
                requests = tuple(
                    CounterPlacementRequest(
                        subject_kind="player",
                        subject_id=player,
                        counter_name=intent.counter_name,
                        amount=intent.amount,
                        placing_player=intent.actor,
                        source_ref=intent.source_ref,
                    )
                    for player in intent.player_ids
                )
            results = place_counters(
                self, requests,
                selections=intent.replacement_selections,
                reason=intent.reason,
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        return tuple(result.subject_id for result in results)

    def time_travel_intent(self, intent: TimeTravelIntent) -> None:
        execute_time_travel(self, intent)

    def _proliferate_requests(self, intent: ProliferateIntent) -> list[CounterPlacementRequest]:
        """Validate the full selection, including shared team poison, before placement."""
        from ..rules.proliferate_team_poison import (
            teams_receiving_poison,
            validate_no_duplicate_team_poison_subjects,
        )
        from ..team import TeamLedger

        ledger = TeamLedger.read(self.state)
        try:
            validate_no_duplicate_team_poison_subjects(intent.subjects, ledger)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        poisoned_teams = teams_receiving_poison(intent.subjects, ledger)
        requests: list[CounterPlacementRequest] = []
        for subject in intent.subjects:
            if subject.subject_kind == "player":
                player = self.state.players.get(subject.subject_id)
                if player is None or not player.in_game:
                    raise GameRuleError(
                        "A Proliferate player is no longer in the game"
                    )
                current_names = tuple(player_counter_snapshot(player))
                if (
                    ledger.pairs
                    and "poison" in current_names
                    and "poison" not in subject.counter_names
                    and tuple(sorted(ledger.poison_members(subject.subject_id))) in poisoned_teams
                ):
                    expected_current = tuple(sorted((*subject.counter_names, "poison")))
                else:
                    expected_current = subject.counter_names
            else:
                card = self.state.cards.get(subject.subject_id)
                if (
                    card is None
                    or card.ref != subject.ref
                    or card.zone != "battlefield"
                    or card.phased_out
                    or card.logical_object_id
                    != subject.logical_object_id
                ):
                    raise GameRuleError(
                        "A Proliferate permanent changed identity before commit"
                    )
                current_names = tuple(
                    sorted(
                        name
                        for name, amount in card.counters.items()
                        if int(amount) > 0
                    )
                )
                expected_current = subject.counter_names
            if current_names != expected_current:
                raise GameRuleError(
                    "A Proliferate subject's counter set changed before commit"
                )
            requests.extend(
                CounterPlacementRequest(
                    subject_kind=subject.subject_kind,
                    subject_id=subject.subject_id,
                    counter_name=name,
                    amount=1,
                    placing_player=intent.actor,
                    source_ref=intent.source_ref,
                )
                for name in subject.counter_names
            )
        return requests

    def proliferate_intent(self, intent: ProliferateIntent) -> CommittedQuantityFollowup | None:
        requests = self._proliferate_requests(intent)
        try:
            results = place_counters(
                self,
                tuple(requests),
                selections=tuple(
                    thaw_value(value)
                    for value in intent.replacement_selections
                ),
                reason=intent.reason,
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
        changed_objects = sorted(
            {
                result.subject_id
                for result in results
                if result.subject_kind == "permanent"
                and result.after != result.before
            }
        )
        changed_players = sorted(
            {
                result.subject_id
                for result in results
                if result.subject_kind == "player"
                and result.after != result.before
            }
        )
        self._log(
            intent.actor,
            "counter.proliferate",
            f"{intent.actor} proliferated {len(intent.selections)} object(s).",
            {
                "subjects": list(intent.selections),
                "counter_placements": len(results),
                "source": intent.source_ref,
            },
            importance=2,
            changed_objects=changed_objects,
            changed_players=changed_players,
        )
        if intent.choose_phase_out:
            from ..rules.proliferate_phase_out import committed_proliferate_phase_choice

            return committed_proliferate_phase_choice(self, intent.actor, results)
        return None
