from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from functools import wraps
from typing import Any, Mapping, Protocol, Sequence, TYPE_CHECKING
from .characteristic_read_frames import (
    characteristic_read_frame, characteristic_read_method, read_characteristic_fields,
    invalidate_characteristic_reads, release_characteristic_reads,
)
from .control_effects import ControlEffectHost, synchronize_control_effects

from .counter_removal import (
    commit_counter_removals,
    CounterRemoval,
    CounterRemovalError,
    CounterRemovalPlan,
    plan_counter_removals,
)
from .counter_state import (
    CounterStateError,
    CounterTransition,
    normalized_counter_name,
)
from .destruction import (
    commit_destruction_plan,
    DestructionCause,
    DestructionDisposition,
    DestructionHost,
    DestructionPlan,
    prepare_destructions,
    request_for_card,
)
from .state_based_actions import (
    PermanentSnapshot, StateBasedActionBatch, evaluate_state_based_actions, player_loss_seats,
)
from .keyword_abilities import normalized_characteristic_keywords
from .native_rules import native as _native
from .ability_fragments import counter_maximum_values
from .saga_progression import saga_final_chapter_snapshot
from .util import unique_preserving_order
from .semantic_runtime.zone_replacement_model import PreparedZoneChange
if TYPE_CHECKING:
    from .composition_departure_batch import PreparedCompositionDepartureBatch
    from .dungeon_runtime import DungeonCompletion
    from .model import GameState
    from .state_based_legend_model import LegendChoicePlan, LegendConflictSnapshot


@dataclass(slots=True)
class _ObjectStateBasedFrontier:
    host: Any
    table: Any = None
    candidates: tuple = ()


_OBJECT_FRONTIER = ContextVar("state_based_object_frontier", default=None)


class _ConditionalReturnPending(Exception):
    """Stop the stabilization loop before a new state-based choice can open."""


def state_based_object_read_scope(stabilize):
    @wraps(stabilize)
    def scoped(host, *args, **kwargs):
        # Resolution can suspend for a choice with the resolving item
        # below another spell. Defer the entire priority check, including
        # control synchronization and player losses, until it has left.
        if any(item.context.get("currently_resolving") for item in host.state.stack):
            return True
        token = _OBJECT_FRONTIER.set(_ObjectStateBasedFrontier(host))
        try:
            return stabilize(host, *args, **kwargs)
        except _ConditionalReturnPending:
            return True
        finally:
            _OBJECT_FRONTIER.reset(token)
    return scoped


def invalidate_state_based_object_candidates(host):
    frontier = _OBJECT_FRONTIER.get()
    if frontier is not None and frontier.host is host:
        frontier.table = None


def state_based_object_candidates(host):
    """Read only the copy/token frontier, retaining live zones across SBA passes."""
    table = host.state.cards
    frontier = _OBJECT_FRONTIER.get()
    if frontier is not None and frontier.host is host and frontier.table is table:
        return frontier.candidates
    candidates = tuple(card for card in table.values() if card.is_token or not card.is_card_object)
    if frontier is not None and frontier.host is host:
        frontier.table = table
        frontier.candidates = candidates
    return candidates


@dataclass(frozen=True, slots=True)
class WorldTimestampChanges:
    clears: tuple[str, ...]
    gains: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StateBasedActionRead:
    batch: StateBasedActionBatch
    pending_legend: LegendChoicePlan | None
    legend_groups: tuple[LegendConflictSnapshot, ...]


@dataclass(slots=True)
class StateBasedPriorityCheck:
    """Track whether the end of the scan can change state after its rules reads."""

    needs_recheck: bool = True

    def record_final_pass(self, state: GameState, batch: StateBasedActionBatch) -> None:
        self.needs_recheck = bool(
            batch.deathtouch_checks
            or state.pending_trigger_batches
            or any(item.context.get("trigger_target_selection_pending") for item in state.stack)
        )


def _read_world_timestamp_changes(host) -> WorldTimestampChanges:
    from inspect import getattr_static

    from .engine import _STOCK_WORLD_SUPERTYPE, _uses_stock_live_observer_host

    if (_uses_stock_live_observer_host(host)
            and getattr_static(host, "_has_world_supertype", None) is _STOCK_WORLD_SUPERTYPE):
        return WorldTimestampChanges(*_native.world_timestamp_changes(host, single_pass=True))
    return WorldTimestampChanges(*_native.world_timestamp_changes(host))


def _read_state_based_action_inputs(host) -> StateBasedActionRead:
    from .rules.influence_snapshot import influence_snapshot
    from .state_based_legend_choices import read_state_based_legend_inputs

    permanents = tuple(host._permanent_sba_snapshots())
    batch = evaluate_state_based_actions(
        permanents=permanents,
        influence=influence_snapshot(getattr(host, 'state', None)),
        objects=host._object_sba_snapshots(),
    )
    # The shared detector reports raw lethal candidates. Remove impossible
    # destruction before choosing replacements, preserving zero toughness,
    # counter cancellation and deathtouch bookkeeping in this same pass.
    if batch.destroy:
        immune = {item.object_id for item in permanents if item.indestructible}
        if immune:
            batch = replace(batch, destroy=tuple(key for key in batch.destroy if key not in immune))
    pending, groups = read_state_based_legend_inputs(host)
    return StateBasedActionRead(batch, pending, groups)


def prepare_state_based_pass(host) -> tuple[StateBasedActionBatch, StateBasedExecutionPlan | None] | None:
    """Synchronize observers and prepare one state-based pass before committing it."""

    from .day_night import synchronize_day_night
    from .preparation import synchronize_preparation_copies
    from .rules.city_blessing import synchronize_citys_blessing
    from .rules.state_triggers import observe_public_state_triggers
    from .soulbond_state import reconcile_soulbond_pairs
    from .state_based_replacement_coordination import prepare_state_based_execution_or_choice
    from .transform_order_model import TransformTimestampOrderRequired

    synchronize_preparation_copies(host)
    reconcile_soulbond_pairs(host)
    synchronize_citys_blessing(host, reason="before state-based actions")
    try:
        synchronize_day_night(host, reason="continuous day/night synchronization")
    except TransformTimestampOrderRequired as needed:
        from .transform_timestamp_order import begin_transform_timestamp_order

        begin_transform_timestamp_order(host, needed.request, resume_kind="stabilize")
        return None

    with characteristic_read_frame(host):
        changes = _read_world_timestamp_changes(host)
        if changes.clears or changes.gains:
            with release_characteristic_reads(host):
                host._synchronize_world_supertype_timestamps(changes)
        if observe_public_state_triggers(host):
            invalidate_characteristic_reads(host)
        inputs = _read_state_based_action_inputs(host)
        # Freeze principal and permanent inputs in one read frame. Choices
        # suspend the entire pass and force a new joint read on resumption.
        principal = prepare_principal_pass(host)
        prepared = prepare_state_based_execution_or_choice(host, inputs)
    batch, execution = prepared
    if execution is None or principal.outcome is None:
        return prepared
    return batch, replace(execution, principal=principal)


class StateBasedSnapshotHost(Protocol):
    state: Any
    active_seats: Sequence[str]

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...
    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]: ...
    def _numeric_stat(self, object_id: str, field: str) -> int: ...
    def _battle_trigger_pending(self, card: Any) -> bool: ...
    def _attachment_is_legal(self, card: Any, *, subtypes: set[str]) -> bool: ...


def _other_zone_attachment_controller(host, card):
    if card.attached_to is None:
        return None
    recipient = host.state.cards.get(card.attached_to)
    if recipient is None or recipient.zone in ("outside", "battlefield"):
        return None
    from .rules.influence_snapshot import object_controller
    return object_controller(recipient)


@characteristic_read_method
def permanent_sba_snapshots(host: StateBasedSnapshotHost) -> list[PermanentSnapshot]:
    """Capture one current public view before any state-based mutation."""
    from .characteristic_evaluation import LiveCharacteristics
    from .sacrifice_prohibition_model import sacrifice_is_prohibited

    snapshots: list[PermanentSnapshot] = []
    seen: set[str] = set()
    for seat in host.active_seats:
        for object_id in host.state.players[seat].zones["battlefield"]:
            if object_id in seen:
                continue
            seen.add(object_id)
            card = host.state.cards[object_id]
            if card.zone != "battlefield":
                continue
            if card.phased_out:
                snapshots.append(
                    PermanentSnapshot(
                        object_id=card.object_id,
                        deathtouch_damage=card.deathtouch_damage,
                        phased_out=True,
                    )
                )
                continue
            data = read_characteristic_fields(host, card, ("type_line", "keywords", "ability_fragments"))
            card_types, subtypes, supertypes = host._type_parts(
                str(data.get("type_line") or "")
            )
            live = LiveCharacteristics.battlefield(card, card_types)
            keywords = normalized_characteristic_keywords(data)
            snapshots.append(
                PermanentSnapshot(
                    object_id=card.object_id,
                    controller=card.controller,
                    timestamp=card.zone_timestamp,
                    card_types=frozenset(card_types),
                    subtypes=frozenset(subtypes),
                    world="world" in supertypes,
                    world_timestamp=(
                        card.world_supertype_timestamp
                    ),
                    toughness=(
                        host._numeric_stat(object_id, "toughness")
                        if "creature" in card_types
                        else None
                    ),
                    marked_damage=card.marked_damage,
                    deathtouch_damage=card.deathtouch_damage,
                    indestructible="indestructible" in keywords,
                    loyalty=live.loyalty,
                    defense=live.defense,
                    battle_trigger_pending=(
                        host._battle_trigger_pending(card)
                        if "battle" in card_types
                        else False
                    ),
                    saga=(None if sacrifice_is_prohibited(host.state, card)
                          else saga_final_chapter_snapshot(host, card)),
                    attached_to=card.attached_to,
                    other_zone_attachment_controller=_other_zone_attachment_controller(host, card),
                    battle_protector=card.battle_protector,
                    attachment_legal=(
                        host._attachment_is_legal(
                            card,
                            subtypes=subtypes,
                        )
                        if card.attached_to is not None
                        else False
                    ),
                    counters=dict(card.counters),
                    counter_maximums=counter_maximum_values(
                        data.get("ability_fragments", ())
                    ),
                )
            )
    return snapshots


class StateBasedExecutionError(ValueError):
    """A state-based action batch cannot be prepared transactionally."""


class StateBasedPrincipalHost(ControlEffectHost, Protocol):
    def _eliminate_players(self, seats: list[str], *, reason: str) -> None: ...


@dataclass(frozen=True, slots=True)
class OutcomeBatch:
    """Public seat identities in frozen turn order, including departed partners."""

    losses: tuple[str, ...]
    draws: tuple[str, ...]
    winners: tuple[str, ...]
    lost_teams: tuple[tuple[str, ...], ...]
    drawn_teams: tuple[tuple[str, ...], ...]
    game_draw: bool


def outcome_seats(values: Sequence[str]) -> tuple[str, ...]:
    # A single seat identifier must never expand into several participants.
    if isinstance(values, (str, bytes, Mapping)):
        raise StateBasedExecutionError("Expected a collection of outcome seats")
    try:
        seats = tuple(values)
    except TypeError as exc:
        raise StateBasedExecutionError("Expected a collection of outcome seats") from exc
    if any(type(seat) is not str or not seat for seat in seats):
        raise StateBasedExecutionError("Invalid outcome participant")
    return seats


@dataclass(frozen=True, slots=True)
class OutcomeRoster:
    seats: tuple[str, ...]
    active: tuple[str, ...]
    teams: tuple[tuple[str, ...], ...] = ()
    emperors: frozenset[str] = frozenset()
    # Each row is (controller, in-range seats other than controller).
    ranges: tuple[tuple[str, frozenset[str]], ...] | None = None
    giant: bool = False
    # Remember which constraints came from live state. A removed constraint
    # must invalidate a captured roster just as a changed one does. Explicit
    # supplemental scopes remain possible when no live scope ever existed.
    _scope_marker: str | None = field(default=None, compare=False, repr=False, kw_only=True)
    _live_scope: bool = field(default=False, compare=False, repr=False, kw_only=True)
    _live_teams: bool = field(default=False, compare=False, repr=False, kw_only=True)

    def __post_init__(self) -> None:
        # A caller may be iterating live state. Retain no mutable references.
        object.__setattr__(self, "seats", tuple(self.seats))
        object.__setattr__(self, "active", tuple(self.active))
        object.__setattr__(self, "teams", tuple(tuple(g) for g in self.teams))
        object.__setattr__(self, "emperors", frozenset(self.emperors))
        if self.ranges is not None:
            object.__setattr__(self, "ranges", tuple(
                (s, frozenset(outcome_seats(scope))) for s, scope in self.ranges
            ))

    @classmethod
    def current(cls, host) -> OutcomeRoster:
        from .team import TeamLedger

        from .rules.influence_snapshot import influence_snapshot

        snapshot = influence_snapshot(host.state)
        ledger = TeamLedger.read(host.state)
        pairs = ledger.pairs
        active = tuple(host.active_seats)
        seats = tuple(host.state.turn_order)
        ranges = None
        if snapshot is not None:
            if not set(snapshot.seats) <= set(seats):
                raise StateBasedExecutionError("Foreign seat in influence snapshot")
            # Never compress the frozen ring after an earlier departure.
            ranges = tuple(
                (seat, frozenset(snapshot.participants(seat, active)) - {seat})
                for seat in active
            )
        marker = getattr(snapshot, "turn_marker", None)
        archenemy = getattr(ledger, "archenemy", None)
        config = getattr(host.state, "config", None)
        setup = getattr(config, "emperor_roster", None)
        spec = getattr(config, "multiplayer", None)
        if spec is not None:
            from .rules.variant_spec import Variant

            # TeamLedger already validated the sealed topology. Keep original
            # sides and roles even after the first partner has departed.
            emperor = spec.variant is Variant.EMPEROR
            if setup is not None or (
                str(getattr(config, "format_name", "")).strip().casefold() == "emperor"
                and not emperor
            ):
                raise StateBasedExecutionError("Conflicting Emperor setup")
            roles = frozenset(spec.starting_candidates) if emperor else frozenset()
            return cls(seats, active, ledger.alliances, roles, ranges,
                       _scope_marker=marker, _live_scope=snapshot is not None, _live_teams=True)
        if str(getattr(config, "format_name", "")).strip().casefold() == "emperor":
            if (type(setup) is not cls or setup.seats != seats or setup.active != seats
                    or setup.giant or not setup.emperors or setup.ranges is not None
                    or len(setup.teams) < 2 or pairs or archenemy is not None):
                raise StateBasedExecutionError("Expected frozen Emperor membership")
            setup.resolve()
            return cls(seats, active, setup.teams, setup.emperors, ranges,
                       _scope_marker=marker, _live_scope=snapshot is not None, _live_teams=True)
        if setup is not None:
            raise StateBasedExecutionError("Unexpected Emperor roster")
        if archenemy is not None:
            allies = tuple(s for s in seats if ledger.are_opponents(archenemy, s))
            return cls(seats, active, ((archenemy,), allies), ranges=ranges,
                       _scope_marker=marker, _live_scope=snapshot is not None, _live_teams=True)
        return cls(seats, active, pairs, ranges=ranges, giant=bool(pairs),
                   _scope_marker=marker, _live_scope=snapshot is not None, _live_teams=bool(pairs))

    def resolve(
        self, *, wins: Sequence[str] = (), losses: Sequence[str] = (),
        draw_controllers: Sequence[str] = (), protected: Sequence[str] = (),
        win_prohibited: Sequence[str] = (),
    ) -> OutcomeBatch:
        """Reduce one simultaneous event. Do not combine later SBAs with spell results."""
        wins, losses, draw_controllers, protected = map(
            outcome_seats, (wins, losses, draw_controllers, protected)
        )
        blocked = outcome_seats(win_prohibited)
        # Validate the original instruction before replacements or prevention
        # can hide an invalid participant or a disjoint mixed outcome.
        if draw_controllers and (wins or losses):
            raise StateBasedExecutionError("Mixed draw and win/loss instruction")
        active = set(self.active)
        seats = set(self.seats)
        if (not active or len(active) != len(self.active) or len(seats) != len(self.seats)
                or not active <= seats or any(type(s) is not str or not s for s in seats)):
            raise StateBasedExecutionError("Invalid outcome roster")
        groups = self.teams or tuple((s,) for s in self.seats)
        members = {seat: group for group in groups for seat in group}
        if (set(members) != seats or any(not group for group in groups)
                or sum(map(len, groups)) != len(seats)):
            raise StateBasedExecutionError("Outcome teams must partition the entire roster")
        if self.giant and (self.emperors or self.ranges is not None or len(groups) != 2
                           or any(len(group) != 2 for group in groups)):
            raise StateBasedExecutionError("Invalid shared pair outcome")
        if self.emperors and (not self.teams or not self.emperors <= seats
                              or any(len(self.emperors.intersection(g)) != 1 for g in groups)):
            raise StateBasedExecutionError("Expected one emperor per team")
        if not set().union(wins, losses, draw_controllers, protected, blocked) <= active:
            raise StateBasedExecutionError("Outcome names an inactive player")
        scopes = None
        if self.ranges is not None:
            scopes = dict(self.ranges)
            if (set(scopes) != active or len(scopes) != len(self.ranges)
                    or any(not scope <= active - {s} for s, scope in scopes.items())):
                raise StateBasedExecutionError("Incomplete or stale influence snapshot")

        def ordered(collection):
            return tuple(s for s in self.seats if s in collection)

        def expand(players):
            return {partner for s in players for partner in members[s]}

        denied = expand(protected) if self.giant else set(protected)
        losing = set(losses) - denied
        drawing: set[str] = set()
        # A prohibited win never creates in-range losses. Expand team
        # prevention before the range replacement, then apply 104.3f to
        # surviving win instructions after simultaneous team losses.
        barred = expand(blocked) if self.giant else set(blocked)
        winning = set(wins).difference(barred)
        if scopes is not None:
            # Replacement applies to every win before any player leaves.
            for s in winning:
                losing.update(scopes[s].difference(members[s], denied))
            winning.clear()
            for controller in draw_controllers:
                drawing.update(scopes[controller])
                drawing.add(controller)
        elif draw_controllers:
            drawing.update(active)

        if self.giant:
            losing = expand(losing) & active
            winning = expand(winning) & active
        losing.update(expand(self.emperors & losing) & active)
        drawing.update(expand(self.emperors & drawing) & active)
        winning.difference_update(losing)
        if drawing & (losing | winning):
            raise StateBasedExecutionError("Conflicting simultaneous draw outcomes")
        remaining = active - losing - drawing
        surviving = {members[s] for s in remaining}
        if len(surviving) == 1:
            winning = set(next(iter(surviving)))
        elif winning:
            winning.update(expand(self.emperors & winning))
            if len({members[s] for s in winning}) != 1:
                raise StateBasedExecutionError("Multiple winning sides require adjudication")

        def eliminated_by(cohort):
            if not self.teams:
                return ()
            completed = {g for g in groups if active.intersection(g)
                         and active.intersection(g) <= cohort}
            return tuple(
                ordered(members[s]) for s in self.seats
                if members[s] in completed and s == ordered(members[s])[0]
            )

        return OutcomeBatch(
            ordered(losing), ordered(drawing), ordered(winning),
            eliminated_by(losing), eliminated_by(drawing), not remaining,
        )


@dataclass(frozen=True, slots=True)
class PrincipalPass:
    outcome: OutcomeBatch | None
    prevented: tuple[str, ...] = ()
    roster: OutcomeRoster | None = None
    candidates: tuple[str, ...] = ()
    protected: tuple[str, ...] = ()


def synchronize_principal_state(host: StateBasedPrincipalHost) -> bool:
    # CR 117.5, 903.9a. The next commander check precedes object planning.
    # Let the previous pass's one-shot return finish before either check.
    decision = getattr(host.state, "pending_decision", None)
    if decision is not None:
        from .conditional_exile_return import conditional_return_choice_pending

        frontier = _OBJECT_FRONTIER.get()
        if frontier is not None and frontier.host is host and conditional_return_choice_pending(decision):
            raise _ConditionalReturnPending
    return synchronize_control_effects(host, reason="control effect changed")


def prepare_principal_pass(host: StateBasedPrincipalHost) -> PrincipalPass:
    losers = player_loss_seats(host.state, host.active_seats)
    if not losers:
        return PrincipalPass(None)
    from .rules.match_outcome_restrictions import current_match_outcome_restrictions

    prohibited = current_match_outcome_restrictions(host).loss_prohibited
    roster = OutcomeRoster.current(host)
    protected = tuple(seat for seat in roster.active if seat in prohibited)
    if set(protected) != set(prohibited):
        raise StateBasedExecutionError("Inactive loss protection")
    batch = roster.resolve(losses=losers, protected=protected)
    return PrincipalPass(batch, tuple(seat for seat in losers if seat not in batch.losses),
                         roster, tuple(losers), protected)


def commit_principal_pass(host: StateBasedPrincipalHost, plan: PrincipalPass) -> bool:
    # Protection stays frozen through simultaneous object changes. Membership
    # and scope must still belong to this pass before consuming draw flags.
    if plan.outcome is not None or plan.prevented or plan.candidates or plan.protected:
        if plan.roster is None:
            raise StateBasedExecutionError("Missing principal roster")
        _require_current_roster(host, plan.roster)
        # Object departures can change protection. Reconstruct from the
        # frozen read, never the post-departure battlefield.
        for cohort in (plan.candidates, plan.protected):
            if type(cohort) is not tuple or len(set(outcome_seats(cohort))) != len(cohort):
                raise StateBasedExecutionError("Invalid frozen principal cohort")
        expected = plan.roster.resolve(losses=plan.candidates, protected=plan.protected)
        prevented = tuple(s for s in plan.candidates if s not in expected.losses)
        if not plan.candidates or plan.outcome != expected or plan.prevented != prevented:
            raise StateBasedExecutionError("Inconsistent simultaneous loss plan")
    if plan.prevented:
        from .drawing.transaction import consume_prevented_empty_draws
        consume_prevented_empty_draws(host.state, plan.prevented)
    if plan.outcome is None or not plan.outcome.losses:
        return False
    from .conditional_exile_return import finish_departure_before_return_choice

    with finish_departure_before_return_choice(host):
        _commit_outcome_batch(host, plan.outcome, reason="state-based loss")
    return True


def commit_state_based_principal_changes(host: StateBasedPrincipalHost) -> bool:
    """Standalone principal check for callers without an object pass."""
    if synchronize_principal_state(host):
        return True
    plan = prepare_principal_pass(host)
    from .rules.player_speed_state import start_player_speeds

    speed_started = start_player_speeds(host)
    return commit_principal_pass(host, plan) or speed_started


# _eliminate_players calls commit_game_win synchronously for one surviving
# seat. Keep that callback bound to this event's pre-departure membership.
_DEPARTURE_RESULT = ContextVar("state_based_departure_result", default=None)


_DRAW_REASON = ContextVar("outcome_draw_reason", default=None)


def current_draw_reason() -> str | None:
    """Supply the original effect explanation during terminal cleanup."""
    return _DRAW_REASON.get()


def _commit_outcome_batch(host, batch: OutcomeBatch, *, reason: str) -> None:
    from .player_result_events import PlayerDepartureReason

    if batch.losses and not batch.draws and reason == PlayerDepartureReason.DRAW:
        raise StateBasedExecutionError("Draw reason cannot suppress a loss event")
    if batch.draws:
        if batch.losses:
            raise StateBasedExecutionError("Departure publisher requires one reason per batch")
        # Even terminal draws require normal departure cleanup (104.5).
        departure_reason = PlayerDepartureReason.DRAW.value
        # A scoped draw changes the legal actions even for a surviving
        # priority holder. Retire the old offer before its actor disappears.
        # Engine departure moves the cursor and normal advancement issues
        # the next offer after resolution and stabilization.
        pending = getattr(host.state, "pending_decision", None)
        if pending is not None and pending.kind == "priority":
            host.permissions.invalidate_current()
            host.state.priority_passes = []
    else:
        departure_reason = reason
    if batch.draws and batch.game_draw:
        _commit_terminal(host, (), reason=reason, departing=batch.draws)
        return
    departures = batch.draws or batch.losses
    if departures:
        token = _DEPARTURE_RESULT.set((host, batch))
        explanation = _DRAW_REASON.set(reason if batch.draws and batch.game_draw else None)
        try:
            host._eliminate_players(list(departures), reason=departure_reason)
        finally:
            _DRAW_REASON.reset(explanation)
            _DEPARTURE_RESULT.reset(token)
        if batch.draws and batch.game_draw and not host.state.game_over:
            _commit_terminal(host, (), reason=reason)
    # Existing departure cleanup closes zero/one-seat games. A surviving
    # pair can also win without either partner leaving.
    if batch.winners and not host.state.game_over:
        _commit_terminal(host, batch.winners, reason="")


def _commit_terminal(
    host,
    winners: tuple[str, ...],
    *,
    reason: str,
    departing: tuple[str, ...] | None = None,
) -> None:
    if host.state.game_over:
        return
    active = set(host.active_seats)
    representative = next((s for s in winners if s in active), None)
    if winners and representative is None:
        raise StateBasedExecutionError("No active winner")
    host.state.game_over = True
    host.state.winner = representative
    host.state.draw = not winners
    host.state.priority_player = None
    host.state.priority_passes = []
    # Invalidation needs the pending decision ID to consume its capabilities.
    host.permissions.invalidate_current()
    host.state.pending_decision = None
    if not winners:
        eliminated = getattr(host.state, "eliminated_players", None)
        players = getattr(host.state, "players", None)
        for seat in tuple(host.active_seats):
            if players is not None and seat in players and hasattr(players[seat], "in_game"):
                players[seat].in_game = False
            if isinstance(eliminated, list) and seat not in eliminated:
                eliminated.append(seat)
        watch = getattr(host.state, "mandatory_linked_loop", None)
        if watch is not None:
            host.state.mandatory_linked_loop = watch.cleared()
    from .rules.staged_cast_lifecycles import reveal_foretold_cards

    from .face_down_characteristics_model import reveal_face_down_results

    reveal_face_down_results(host, departing=departing)
    reveal_foretold_cards(host, departing=None)
    if not winners:
        host._log(None, "game.draw", reason, importance=3)
    elif len(winners) == 1:
        host._log(representative, "game.win", f"{representative} won the game.",
                  importance=3, changed_players=list(winners))
    else:
        host._log(representative, "game.win", f"{', '.join(winners)} won the game.",
                  {"winners": list(winners)}, importance=3, changed_players=list(winners))


def _require_current_roster(host, roster: OutcomeRoster) -> None:
    if (host.state.game_over or roster.seats != tuple(host.state.turn_order)
            or roster.active != tuple(host.active_seats)):
        raise StateBasedExecutionError("Stale outcome roster")
    current = OutcomeRoster.current(host)
    # A new turn may produce exactly the same range rows. Do not commit a
    # certified loop or effect against a different turn's frozen ring.
    if (current._live_scope or roster._live_scope) and (
            current.ranges != roster.ranges or current._scope_marker != roster._scope_marker):
        raise StateBasedExecutionError("Changed influence snapshot")
    if (current._live_teams or current.teams or roster._live_teams or roster.giant) and current != roster:
        raise StateBasedExecutionError("Changed shared team assignment")


def commit_effect_outcomes(
    host, roster: OutcomeRoster, *, wins: Sequence[str] = (), losses: Sequence[str] = (),
    draw_controllers: Sequence[str] = (), reason: str,
) -> OutcomeBatch:
    """Commit one resolved effect in the caller's transaction, before subsequent SBAs."""
    from .rules.match_outcome_restrictions import current_match_outcome_restrictions

    _require_current_roster(host, roster)
    restrictions = current_match_outcome_restrictions(host)
    batch = roster.resolve(
        wins=wins, losses=losses, win_prohibited=tuple(restrictions.win_prohibited),
        draw_controllers=draw_controllers, protected=tuple(restrictions.loss_prohibited),
    )
    _commit_outcome_batch(host, batch, reason=reason)
    return batch


def commit_game_win(host, seat: str) -> None:
    """Unscoped win effect or unconditional last survivor after departure."""
    if host.state.game_over:
        raise StateBasedExecutionError("Cannot win a finished game")
    roster = OutcomeRoster.current(host)
    # CR 104.2c applies even if multiple teammates remain and an
    # effect prohibits a win. Keep the pending event's original roster.
    if seat in roster.active and roster.resolve().winners:
        pending = _DEPARTURE_RESULT.get()
        if pending is not None and pending[0] is host:
            batch = pending[1]
            if seat not in batch.winners:
                raise StateBasedExecutionError("Survivor disagrees with departure plan")
        else:
            batch = roster.resolve(wins=(seat,))
        _commit_terminal(host, batch.winners, reason="")
    else:
        commit_effect_outcomes(host, roster, wins=(seat,), reason="win effect")


def commit_game_draw(host, *, reason: str) -> None:
    """Global draw, including simultaneous loss of every remaining player."""
    _commit_terminal(host, (), reason=reason)


@dataclass(frozen=True, slots=True)
class CounterPairRemoval:
    object_id: str
    pairs_removed: int


@dataclass(frozen=True, slots=True)
class CounterMaximumRemoval:
    object_id: str
    counter_name: str
    maximum: int
    required_removal: int


@dataclass(frozen=True, slots=True)
class StateBasedCounterRemovalPlan:
    counters: CounterRemovalPlan
    pairs: tuple[CounterPairRemoval, ...]
    maximums: tuple[CounterMaximumRemoval, ...]


@dataclass(frozen=True, slots=True)
class CounterMaximumRemovalResult:
    object_id: str
    counter_name: str
    before: int
    maximum: int
    required_removal: int
    after: int


@dataclass(frozen=True, slots=True)
class StateBasedCounterRemovalResult:
    pairs: tuple[CounterPairRemoval, ...]
    maximums: tuple[CounterMaximumRemovalResult, ...]


@dataclass(frozen=True, slots=True)
class StateBasedExecutionPlan:
    destruction: DestructionPlan
    ordinary_move_to_grave: tuple[str, ...]
    move_to_grave: tuple[str, ...]
    simultaneous_changes: tuple[tuple[str, str], ...]
    destruction_companions: tuple[tuple[str, str], ...]
    saga_sacrifices: tuple[str, ...]
    counter_removals: StateBasedCounterRemovalPlan
    state_changed: bool
    zone_replacements: tuple[tuple[str, PreparedZoneChange], ...] = ()
    composition_departure_batch: PreparedCompositionDepartureBatch | None = None
    resolved_batch: StateBasedActionBatch | None = None
    dungeon_completions: tuple[DungeonCompletion, ...] = ()
    principal: PrincipalPass = PrincipalPass(None)


def _prepare_counter_removals(
    host: DestructionHost,
    batch: StateBasedActionBatch,
    *,
    moving: frozenset[str],
) -> StateBasedCounterRemovalPlan:
    required: dict[tuple[str, str], int] = {}
    pairs: list[CounterPairRemoval] = []
    maximums: list[CounterMaximumRemoval] = []
    pair_objects: set[str] = set()
    maximum_keys: set[tuple[str, str]] = set()

    def surviving_card(object_id: str):
        if type(object_id) is not str or not object_id:
            raise StateBasedExecutionError(
                "State-based counter removal requires object identity"
            )
        card = host.state.cards.get(object_id)
        if card is None:
            raise StateBasedExecutionError(
                "State-based counter removal names an unknown object"
            )
        if object_id in moving or card.zone != "battlefield":
            return None
        return card

    for object_id, amount in batch.counter_pairs_to_remove:
        card = surviving_card(object_id)
        if card is None:
            continue
        if object_id in pair_objects:
            raise StateBasedExecutionError(
                "Opposing-counter removal names an object twice"
            )
        pair_objects.add(object_id)
        if type(amount) is not int or amount <= 0:
            raise StateBasedExecutionError(
                "Opposing-counter removal must be a positive integer"
            )
        pairs.append(CounterPairRemoval(object_id, amount))
        for counter_name in ("+1/+1", "-1/-1"):
            key = (object_id, counter_name)
            required[key] = max(required.get(key, 0), amount)

    for object_id, counter_name, amount in (
        batch.counter_maximums_to_remove
    ):
        card = surviving_card(object_id)
        if card is None:
            continue
        if type(counter_name) is not str:
            raise StateBasedExecutionError(
                "Maximum-counter removal requires a counter name"
            )
        try:
            counter_name = normalized_counter_name(counter_name)
        except CounterStateError as exc:
            raise StateBasedExecutionError(str(exc)) from exc
        maximum_key = (object_id, counter_name)
        if maximum_key in maximum_keys:
            raise StateBasedExecutionError(
                "Maximum-counter removal names a counter twice"
            )
        maximum_keys.add(maximum_key)
        if type(amount) is not int or amount <= 0:
            raise StateBasedExecutionError(
                "Maximum-counter removal must be a positive integer"
            )
        before_value = card.counters.get(counter_name, 0)
        if type(before_value) is not int or before_value < amount:
            raise StateBasedExecutionError(
                "Maximum-counter snapshot is malformed"
            )
        before = before_value
        maximums.append(
            CounterMaximumRemoval(
                object_id=object_id,
                counter_name=counter_name,
                maximum=before - amount,
                required_removal=amount,
            )
        )
        key = (object_id, counter_name)
        # Simultaneous SBA instructions may name the same indistinguishable
        # counters. The greatest required removal satisfies both instructions.
        required[key] = max(required.get(key, 0), amount)

    removals = tuple(
        CounterRemoval(
            object_id=object_id,
            counter_name=counter_name,
            amount=amount,
            expected_logical_object_id=(
                host.state.cards[object_id].logical_object_id
            ),
        )
        for (object_id, counter_name), amount in sorted(required.items())
    )
    try:
        counter_plan = plan_counter_removals(host, removals)
    except CounterRemovalError as exc:
        raise StateBasedExecutionError(str(exc)) from exc
    return StateBasedCounterRemovalPlan(
        counters=counter_plan,
        pairs=tuple(
            sorted(pairs, key=lambda value: value.object_id)
        ),
        maximums=tuple(
            sorted(
                maximums,
                key=lambda value: (
                    value.object_id,
                    value.counter_name,
                ),
            )
        ),
    )


def prepare_state_based_execution(
    host: DestructionHost,
    batch: StateBasedActionBatch,
    *, replacement_selections: Sequence[Any] = (),
    zone_replacement_selections: Sequence[Any] = (),
) -> StateBasedExecutionPlan:
    """Bind one pure SBA snapshot to typed destruction and zone owners."""

    if not isinstance(batch, StateBasedActionBatch):
        raise StateBasedExecutionError(
            "State-based execution requires a typed action batch"
        )
    destruction = prepare_destructions(
        host,
        tuple(
            request_for_card(host.state.cards[object_id])
            for object_id in batch.destroy
        ),
        cause=DestructionCause.STATE_BASED_ACTION,
        actor=None,
        reason="state-based action",
        replacement_selections=replacement_selections,
    )
    saga_ids = tuple(
        value.object_id for value in batch.saga_sacrifices
    )
    for value in batch.saga_sacrifices:
        card = host.state.cards.get(value.object_id)
        if (
            card is None
            or card.zone != "battlefield"
            or card.logical_object_id != value.logical_object_id
            or card.controller != value.controller
        ):
            raise StateBasedExecutionError(
                "Saga lifecycle snapshot changed before commit"
            )
    ordinary = tuple(
        unique_preserving_order(
            (*batch.put_in_graveyard, *destruction.destroyed_object_ids)
        )
    )
    moved = tuple(
        unique_preserving_order(
            (*ordinary, *batch.world_rule, *saga_ids)
        )
    )
    if any(
        not isinstance(object_id, str)
        or not object_id
        or object_id not in host.state.cards
        for object_id in moved
    ):
        raise StateBasedExecutionError(
            "State-based zone changes contain an unknown object"
        )
    simultaneous = tuple(
        (object_id, "graveyard")
        for object_id in moved
        if host.state.cards[object_id].zone == "battlefield"
    )
    destroyed = set(destruction.destroyed_object_ids)
    companions = tuple(
        change for change in simultaneous if change[0] not in destroyed
    )
    from .state_based_replacement_coordination import prepare_state_based_zone_replacements
    zone_replacements = prepare_state_based_zone_replacements(
        host, destruction, companions, saga_ids, zone_replacement_selections
    )
    counter_removals = _prepare_counter_removals(
        host,
        batch,
        moving=frozenset(moved),
    )
    from .dungeon_runtime import prepare_dungeon_completions
    dungeons = prepare_dungeon_completions(host)
    return StateBasedExecutionPlan(
        resolved_batch=batch,
        destruction=destruction,
        ordinary_move_to_grave=ordinary,
        move_to_grave=moved,
        simultaneous_changes=simultaneous,
        destruction_companions=companions,
        saga_sacrifices=saga_ids,
        counter_removals=counter_removals,
        zone_replacements=zone_replacements,
        dungeon_completions=dungeons,
        state_changed=bool(
            ordinary
            or any(entry.disposition is DestructionDisposition.REGENERATION
                for entry in destruction.entries)
            or destruction.umbra_protections
            or destruction.damage_clear_object_ids
            or batch.detach
            or counter_removals.counters.removals
            or batch.cease
            or batch.world_rule
            or saga_ids
            or dungeons
        ),
    )


def commit_state_based_zone_changes(
    host: DestructionHost,
    plan: StateBasedExecutionPlan,
) -> None:
    from .conditional_exile_return import defer_conditional_cost_returns, finish_conditional_cost_returns
    from .composition_state_based_order import prepared_state_based_compositions
    with defer_conditional_cost_returns() as waiting,prepared_state_based_compositions(plan.composition_departure_batch):
        _commit_state_based_zone_changes(host,plan)
        from .state_based_legend_choices import finish_state_based_legend_choices
        finish_state_based_legend_choices(host)
    finish_conditional_cost_returns(host,waiting)


def commit_state_based_zone_and_attachment_changes(
    host: DestructionHost, plan: StateBasedExecutionPlan, detach_ids: Sequence[str],
) -> list[str]:
    from .unattachment_triggers import dispatch_unattachment, prepare_equipment_unattachment
    from .attachments import detach_object

    former = {object_id: prepare_equipment_unattachment(host, host.state.cards[object_id])
              for object_id in detach_ids}
    commit_state_based_zone_changes(host, plan)
    detached = []
    for object_id in detach_ids:
        card = host.state.cards[object_id]
        if card.zone == "battlefield" and card.attached_to is not None:
            detach_object(host.state.cards, card, players=host.state.players)
            detached.append(object_id)
    for object_id in detached:
        dispatch_unattachment(host, former[object_id])
    return detached


def _commit_state_based_zone_changes(
    host: DestructionHost,
    plan: StateBasedExecutionPlan,
) -> None:
    if not isinstance(plan, StateBasedExecutionPlan):
        raise StateBasedExecutionError(
            "State-based commit requires a typed execution plan"
        )
    from .dungeon_runtime import commit_dungeon_completions, publish_dungeon_completions
    from .state_based_replacement_coordination import saga_transition_kinds
    completed_dungeons = commit_dungeon_completions(host, plan.dungeon_completions)
    commit_destruction_plan(
        host,
        plan.destruction,
        companion_changes=plan.destruction_companions,
        companion_transition_kinds=saga_transition_kinds(plan.saga_sacrifices),
        prepared_zone_replacements=dict(plan.zone_replacements),
    )
    log_saga_sacrifices(host, plan.saga_sacrifices)
    publish_dungeon_completions(host, completed_dungeons)


def log_saga_sacrifices(
    host: DestructionHost,
    object_ids: tuple[str, ...],
) -> None:
    """Journal one committed Saga SBA batch without owning its mutation."""

    if not object_ids:
        return
    cards = tuple(host.state.cards[object_id] for object_id in object_ids)
    host._log(
        None,
        "state.saga_sacrificed",
        f"State-based actions sacrificed {len(cards)} completed Saga permanent(s).",
        {"objects": [card.ref for card in cards], "rule": "704.5s"},
        importance=2,
        changed_objects=object_ids,
        changed_players=sorted({card.owner for card in cards}),
    )


def commit_state_based_counter_removals(
    host: DestructionHost,
    plan: StateBasedCounterRemovalPlan,
) -> StateBasedCounterRemovalResult:
    """Commit the surviving portion of one simultaneous SBA snapshot."""

    if not isinstance(plan, StateBasedCounterRemovalPlan):
        raise StateBasedExecutionError(
            "State-based counter commit requires a typed plan"
        )
    try:
        transitions = commit_counter_removals(host, plan.counters)
    except CounterRemovalError as exc:
        raise StateBasedExecutionError(str(exc)) from exc
    by_key: dict[tuple[str, str], CounterTransition] = {
        (transition.subject_id, transition.counter_name): transition
        for transition in transitions
    }
    maximum_results = tuple(
        CounterMaximumRemovalResult(
            object_id=value.object_id,
            counter_name=value.counter_name,
            before=by_key[(value.object_id, value.counter_name)].before,
            maximum=value.maximum,
            required_removal=value.required_removal,
            after=by_key[(value.object_id, value.counter_name)].after,
        )
        for value in plan.maximums
    )
    return StateBasedCounterRemovalResult(
        pairs=plan.pairs,
        maximums=maximum_results,
    )


__all__ = [
    "permanent_sba_snapshots",
    "StateBasedSnapshotHost",
    "commit_state_based_counter_removals",
    "commit_state_based_zone_changes",
    "CounterMaximumRemoval",
    "CounterMaximumRemovalResult",
    "CounterPairRemoval",
    "prepare_state_based_execution",
    "log_saga_sacrifices",
    "StateBasedCounterRemovalPlan",
    "StateBasedCounterRemovalResult",
    "StateBasedExecutionError",
    "StateBasedExecutionPlan",
]
