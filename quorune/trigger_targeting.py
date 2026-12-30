from __future__ import annotations

from copy import deepcopy
from enum import Enum
from hashlib import sha256
from typing import Any, Mapping, Protocol

from .entry_control_exchange_model import ENTRY_EXCHANGE_TARGET_FIELD
from .errors import GameRuleError
from .linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION, LinkedAbilityExile
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD
from .mandatory_loop_model import LINKED_EXILE_LOOP_FAMILY, RECEIVED_DAMAGE_LOOP_FAMILY, LoopTrace
from .public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY
from .rules.linked_exile_return_shapes import linked_ability_exile_runtime_dependencies
from .rules.modal_selection import (
    has_distinct_turn_trigger_modes,
    optional_trigger_mode_capability,
)
from .target_source import stack_targeting_source
from .targets import TargetGroup
from .util import stable_json


_PRIORITY_EVENTS = frozenset({"activate", "resolve", "mana.activate"})
_PASSIVE_COMBAT_CAPABILITIES = frozenset({
    "combat.attack.vigilance", "combat.block.flying", "combat.block.landwalk.basic_type", "combat.block.shadow",
})
_HISTORY_AVAILABILITY_CAPABILITIES = frozenset({PUBLIC_HISTORY_QUERY_CAPABILITY, "activation.condition.fixed_public_state"})


class TriggerTargetingHost(Protocol):
    """Narrow engine surface needed to place triggered-ability targets."""

    state: Any
    semantics: Any
    permissions: Any

    def _stack_target_schema(
        self,
        item: Any,
        program: Any,
    ) -> Mapping[str, Any] | None: ...

    def _public_target_schema(
        self,
        controller: str,
        schema: Mapping[str, Any],
        *,
        source_ref: str,
        acting_source: Any = None,
    ) -> Mapping[str, Any] | None: ...

    def _stack_source_ref(self, item: Any) -> str: ...

    def _target_selection_continuation(
        self,
        *,
        actor: str,
        item: Any,
        public_schema: Mapping[str, Any],
        trigger_creation: bool = False,
    ) -> Any: ...

    def _log(self, *args: Any, **kwargs: Any) -> None: ...


def _reset_linked_loop(state):
    watch = getattr(state, "mandatory_linked_loop", None)
    if watch is not None and watch.cursor is not None:
        state.mandatory_linked_loop = watch.cleared()


def record_linked_loop_decision(state, decision):
    """Discard the witness on any completed choice outside its forced path."""
    watch = getattr(state, "mandatory_linked_loop", None)
    if watch is None or watch.cursor is None:
        return
    if (decision.kind == "priority" and decision.responses
            and all(isinstance(value, Mapping) and value.get("action") == "pass"
                    for value in decision.responses.values())):
        return
    if decision.kind == "semantic.target" and watch.family != RECEIVED_DAMAGE_LOOP_FAMILY:
        selection = decision.continuation.get("selection")
        if isinstance(selection, Mapping) and selection.get("stack_ref") == watch.cursor:
            return
    _reset_linked_loop(state)


def _is_closed_link_pair(host, programs):
    if len(programs) != 2 or {program.event for program in programs} != {"permanent.enter.self", "permanent.leave.self"}:
        return False
    pairs = set()
    for program in programs:
        if not linked_ability_exile_runtime_dependencies(program) or not host.semantic_program_is_current_trusted(program):
            return False
        effect = program.effects[0]
        if effect["op"] == "offer_optional_effect":
            effect = effect["effects"][0]
        pairs.add(effect["binding_id"])
    return len(pairs) == 1


def _is_passive_combat_program(host, program):
    return (program.event == "continuous" and not program.effects and not program.handlers
            and len(program.capability_dependencies) == 1
            and program.capability_dependencies[0] in _PASSIVE_COMBAT_CAPABILITIES
            and host.semantic_program_is_current_trusted(program))


def _loop_participants(host):
    """Admit only a closed set of automatic effects at this boundary."""
    if host.state.continuous_effects or host.state.annotations or any(trigger.active for trigger in host.state.delayed_triggers):
        return None
    sources = host._semantic_event_sources()
    programs = {card.oracle_id: [] for card in sources}
    for key in host.semantics.keys():
        program = host.semantics.get(key)
        if program.oracle_id in programs:
            programs[program.oracle_id].append(program)
    from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD
    participants = {}
    for card in sources:
        if card.zone == "battlefield" and (
            card.face_down or card.phased_out or card.object_kind != "card" or card.permanent_composition is not None
            or card.attached_to or card.attachments
            or set(card.annotations) - {LINKED_ABILITY_EXILE_ANNOTATION, CAST_COST_PROVENANCE_FIELD}
        ):
            return None
        automatic = []
        for program in programs[card.oracle_id]:
            if program.event in _PRIORITY_EVENTS:
                closure = program.capability_closure or {}
                if _HISTORY_AVAILABILITY_CAPABILITIES.intersection(
                    (*program.capability_dependencies, *closure.get("reachable", ()))
                ):
                    return None
            elif not _is_passive_combat_program(host, program):
                automatic.append(program)
        battlefield = [program for program in automatic if program.active_zone == "battlefield"]
        if card.zone in {"battlefield", "exile"} and _is_closed_link_pair(host, battlefield):
            if not card.is_card_object or card.is_commander or card.source_continuity is not None:
                return None
            participants[card.object_id] = card
        elif card.zone == "battlefield" and battlefield:
            return None
        if card.zone != "battlefield" and any(program.active_zone == card.zone for program in automatic):
            return None
    return participants


def _loop_card_links(card, records, participants):
    if not isinstance(records, list):
        raise ValueError("Linked loop requires a closed link record list")
    result = []
    for value in records:
        link = LinkedAbilityExile.from_dict(value)
        if link.exiled.object_id != card.object_id or link.exiled.ref != card.ref:
            raise ValueError("A link belongs to another object")
        data = link.to_dict()
        source = participants.get(link.source.object_id)
        if source is not None and link.source.logical_object_id == source.logical_object_id:
            data["source"]["logical_object_id"] = None
        if link.exiled.logical_object_id == card.logical_object_id:
            data["exiled"]["logical_object_id"] = None
        result.append(data)
    return result


def _linked_loop_position(state, item, schema, participants):
    """Compare a closed loop position separately from exact replay identity."""
    payload = deepcopy(state.to_dict(include_ephemeral=False, copy_journal_context=False))
    for field in ("mandatory_linked_loop", "revision", "event_sequence", "priority_epoch", "ref_counters",
                  "timestamp_sequence", "action_opportunities", "opportunity_sequence"):
        payload.pop(field)
    for player in payload["players"].values():
        player["stats"].pop("decision_optimization", None)
    for object_id, card in participants.items():
        data = payload["cards"][object_id]
        for field in ("zone_change_counter", "zone_timestamp", "acquired_control_timestamp"):
            data.pop(field, None)
        data["annotations"].pop(CAST_COST_PROVENANCE_FIELD, None)
        if LINKED_ABILITY_EXILE_ANNOTATION in data["annotations"]:
            records = data["annotations"][LINKED_ABILITY_EXILE_ANNOTATION]
            data["annotations"][LINKED_ABILITY_EXILE_ANNOTATION] = _loop_card_links(card, records, participants)
    if history := payload.get("turn_history"):
        # The closed effects above cannot read the recurring arrival, departure
        # or targeting-crime facts. Keep their actual journal in the checkpoint.
        history["events"] = [event for event in history["events"]
            if event["kind"] != "crime_committed" and (
                event["kind"] not in {"permanent_entered", "permanent_left", "card_arrived_exile"}
                or (event.get("object_incarnation") or "").rpartition("@")[0] not in participants
            )]
    stack = payload["stack"][0]
    del stack["ref"], stack["stack_id"]
    context = stack["context"]
    source = participants[item.source_object_id]
    context["source_logical_object_id"] = None
    if context.get("card_object_identity") == source.logical_object_id:
        context["card_object_identity"] = None
    if context.get("card_zone_change_counter") == source.zone_change_counter:
        context["card_zone_change_counter"] = None
    targeting = context.get("targeting_source_characteristics")
    if isinstance(targeting, dict) and targeting.get("logical_object_id") == source.logical_object_id:
        targeting["logical_object_id"] = None
    payload["target"] = schema
    return sha256(stable_json(payload).encode("utf-8")).hexdigest()


def _observe_linked_loop(host, item, program, schema):
    state = host.state
    watch = getattr(state, "mandatory_linked_loop", None)
    if watch is None:
        return False
    if (schema is None or len(state.stack) != 1 or state.pending_trigger_batches or program is None
            or program.event != "permanent.enter.self" or len(program.effects) != 1
            or program.effects[0].get("op") != "linked_exile_return" or item.context.get("dynamic_effects")):
        _reset_linked_loop(state)
        return False
    try:
        required = linked_ability_exile_runtime_dependencies(program)
        group = TargetGroup.from_mapping(program.target_schema)
        if not required or (group.min_targets, group.max_targets) != (1, 1) or len(schema.get("legal_refs", ())) != 1:
            _reset_linked_loop(state)
            return False
        participants = _loop_participants(host)
        source = participants.get(item.source_object_id) if participants is not None else None
        if (source is None or source.zone != "battlefield"
                or item.context.get("source_logical_object_id") != source.logical_object_id
                or not any(card.zone == "battlefield" and card.ref == schema["legal_refs"][0] for card in participants.values())):
            _reset_linked_loop(state)
            return False
        signature = _linked_loop_position(state, item, schema, participants)
    except (ValueError, TypeError, KeyError):
        _reset_linked_loop(state)
        return False
    return _observe_mandatory_position(
        host, signature, item.ref, family=LINKED_EXILE_LOOP_FAMILY,
        controllers=lambda: _linked_controllers(host, item, schema, participants),
        reason="Mandatory linked abilities repeated a forced cycle.",
    )


def _linked_controllers(host, item, schema, participants):
    from .continuous_effect_model import ContinuousObjectIdentity
    from .linked_ability_exile_state import current_linked_ability_exile

    # The watcher also sees idle exiled cards with the same program.
    # Resolve the actual return group exactly as the leave trigger does.
    live = [card for card in participants.values() if card.zone == "battlefield"]
    targets = [card for card in live if card.ref == schema["legal_refs"][0]]
    source = participants[item.source_object_id]
    if (len(live) != 2 or len(targets) != 1 or source.zone != "battlefield"
            or source is targets[0] or source.controller != item.controller):
        raise GameRuleError("Cannot establish scoped linked loop controllers")
    target = targets[0]
    programs = tuple(host.semantics.programs_for_oracle(
        target.oracle_id, active_zone="battlefield", event="permanent.leave.self",
    ))
    if len(programs) != 1:
        raise GameRuleError("Ambiguous linked return program")
    arrivals = current_linked_ability_exile(
        host, source=ContinuousObjectIdentity(target.object_id, target.logical_object_id),
        ability_pair=programs[0].effects[0]["binding_id"],
    )
    if len(arrivals) != 1 or arrivals[0].object_id not in participants:
        raise GameRuleError("Unresolved linked return participant")
    returning = participants[arrivals[0].object_id]
    if not arrivals[0].matches_exiled_card(returning):
        raise GameRuleError("Stale linked return participant")
    return item.controller, target.controller, returning.owner


def _damage_controllers(state):
    from .rules.received_damage_loop import _watch_pair

    # Reuse the closed reciprocal proof, including its binding to the stack
    # frame. Never infer participation merely from an observer being active.
    pair = _watch_pair(state, state.stack[0]) if len(state.stack) == 1 else None
    if pair is None:
        return None
    receivers, _ = pair
    controllers = []
    for object_id, logical_id in receivers.items():
        card = state.cards.get(object_id)
        if card is None or card.zone != "battlefield" or card.logical_object_id != logical_id:
            return None
        controllers.append(card.controller)
    # _watch_pair requires exactly two active watches on distinct receivers.
    controllers.extend(trigger.controller for trigger in state.delayed_triggers if trigger.active)
    return tuple(controllers)


def _observe_mandatory_position(host, signature, cursor, *, family, reason, controllers):
    state = host.state
    from .turn_direction import directed_roster

    # Only these closed proof families certify steps with no voluntary choices.
    observed, decision = state.mandatory_linked_loop.observe_trace(
        signature, cursor, family=family, trace=LoopTrace(),
        turn_order=directed_roster(state), active_player=state.active_player,
    )
    if decision is not None and decision.draw:
        from .state_based_execution import OutcomeRoster, commit_effect_outcomes

        roster = OutcomeRoster.current(host)
        drawing = roster.active
        from .rules.influence_snapshot import influence_snapshot

        limited = (roster.ranges is not None if hasattr(roster, "ranges")
                   else influence_snapshot(state) is not None)
        if limited:
            # Keep witness order out of the deterministic draw transaction.
            # A single seat label must never be interpreted as a collection.
            from .state_based_execution import StateBasedExecutionError, outcome_seats

            try:
                involved = frozenset(outcome_seats(controllers()))
            except StateBasedExecutionError as exc:
                raise GameRuleError("Expected mandatory loop controllers") from exc
            if not involved or not involved <= set(roster.active):
                raise GameRuleError("Unresolved mandatory loop controller")
            drawing = tuple(s for s in roster.active if s in involved)
        commit_effect_outcomes(host, roster, reason=reason, draw_controllers=drawing)
        _reset_linked_loop(state)
        return True
    state.mandatory_linked_loop = observed
    return False


def observe_received_damage_loop(host):
    watch = host.state.mandatory_linked_loop
    if watch is None or watch.schema_version != 2:
        return False
    from .rules.received_damage_loop import received_damage_loop_position

    try:
        position = received_damage_loop_position(host)
    except (GameRuleError, KeyError, TypeError, ValueError):
        position = None
    if position is None:
        if watch.family == RECEIVED_DAMAGE_LOOP_FAMILY:
            _reset_linked_loop(host.state)
        return False
    witnesses = _damage_controllers(host.state)
    if witnesses is None:
        _reset_linked_loop(host.state)
        return False
    signature, cursor = position
    return _observe_mandatory_position(
        host, signature, cursor, family=RECEIVED_DAMAGE_LOOP_FAMILY,
        controllers=lambda: witnesses,
        reason="Mandatory received-damage abilities repeated a forced cycle.",
    )


def _can_decline_trigger_modes(program) -> bool:
    return (program is not None
            and optional_trigger_mode_capability(program.target_schema) in program.capability_dependencies)


class PlacementFailure(Enum):
    UNUSED = ("no_unused_modes", "no unused modes remained")
    TARGETS = ("no_legal_targets", "its mandatory targets could not be chosen")
    DECLINED = ("no_modes_chosen", "no modes were chosen")


def _placement_index(host: TriggerTargetingHost, item) -> int:
    """A selection continuation names only a public stack ref, never a list index."""
    # Do not let a stale response remove a value-equal replacement.
    indices = [index for index, candidate in enumerate(host.state.stack) if candidate.ref == item.ref]
    if len(indices) != 1 or host.state.stack[indices[0]] is not item:
        raise GameRuleError("Trigger placement identity changed")
    return indices[0]


def _remove_placement(host, item, failure: PlacementFailure, reason_field):
    index = _placement_index(host, item)
    reason, message = failure.value
    if getattr(host.state, "mandatory_linked_loop", None) is not None:
        _reset_linked_loop(host.state)
    del host.state.stack[index]
    host._log(
        item.controller, "stack.trigger.removed",
        f"Removed {item.ref}: {item.label}; {message}.",
        {"stack": item.ref, reason_field: reason},
        importance=2,
    )


def remove_declined_optional_trigger(host: TriggerTargetingHost, item, program) -> bool:
    """Remove a declined modal trigger during placement under CR 603.3c."""
    if item.modes or not _can_decline_trigger_modes(program):
        return False
    _remove_placement(host, item, PlacementFailure.DECLINED, "reason")
    return True


def _exchange_candidates(host, item, original: str) -> tuple[str, ...]:
    from .team import TeamLedger

    live = tuple(host.active_seats)
    if original not in host.state.players or item.controller not in live:
        raise GameRuleError("Unknown exchange participant")
    teams = TeamLedger.read(host.state)
    from .rules.influence import eligible_choosers
    from .rules.influence_snapshot import influence_snapshot

    appropriate = live
    if teams.are_opponents(item.controller, original):
        opponents = tuple(other for other in live if teams.are_opponents(item.controller, other))
        appropriate = opponents or live
    return eligible_choosers(influence_snapshot(host.state), item.controller, appropriate)


def exchange_choice_actor(host, item, schema) -> str | None:
    """The entrant supplies the target relation even when a substitute chooses."""
    from .rules.entry_control_exchange import entry_exchange_target_chooser

    original = entry_exchange_target_chooser(schema)
    if original is None or original in host.active_seats:
        if "exchange_nomination" in item.context:
            raise GameRuleError("Exchange chooser changed")
        return original
    candidates = _exchange_candidates(host, item, original)
    nomination = item.context.get("exchange_nomination")
    if nomination is None:
        return candidates[0] if len(candidates) == 1 else None
    actor = nomination.get("actor") if isinstance(nomination, Mapping) else None
    if actor not in candidates or nomination != {
        "controller": item.controller, "original": original, "actor": actor,
    }:
        raise GameRuleError("Stale exchange nomination")
    return actor


def _reconcile_historical_order(host, decision):
    from .trigger_processing import (
        _resume_legacy_delayed_trigger_groups, _validate_legacy_delayed_trigger_groups,
    )

    raw = decision.continuation
    if (len(decision.actors) != 1 or set(raw) != {"groups", "after", "trigger_ids"}
            or raw["after"] != "grant_priority" or not isinstance(raw["groups"], list)):
        raise GameRuleError("Historical delayed-trigger continuation is malformed")
    current = {"controller": decision.actors[0], "trigger_ids": raw["trigger_ids"]}
    groups = [current, *raw["groups"]]
    # Check aliases, controller identity and cross-group duplicates before
    # dropping anything, including registrations whose controller just left.
    _validate_legacy_delayed_trigger_groups(host, groups, already_seen=())
    if any(group["controller"] not in host.state.players for group in groups):
        raise GameRuleError("Unknown delayed trigger controller")
    surviving = [group for group in groups if group["controller"] in host.active_seats]
    if len(surviving) != len(groups):
        host.permissions.invalidate_current()
        _resume_legacy_delayed_trigger_groups(host, surviving)


def reconcile_trigger_departure(host, removed):
    """Retire authority only for the affected placement or waiting group."""
    decision = host.state.pending_decision
    if host.state.game_over or decision is None:
        return
    if decision.kind == "trigger.order":
        batch_id = (decision.continuation.get("trigger_batch_id")
                    or decision.continuation.get("semantic_trigger_batch_id"))
        if batch_id is None and "trigger_ids" in decision.continuation:
            _reconcile_historical_order(host, decision)
            return
        if batch_id and any(actor in host.state.eliminated_players for actor in decision.actors):
            from .trigger_processing import begin_pending_trigger_batch

            batches = host.state.pending_trigger_batches
            if (not batches or batches[0].batch_id != batch_id or not batches[0].groups
                    or decision.actors != [batches[0].groups[0].controller]):
                raise GameRuleError("Departed trigger ordering group changed")
            host.permissions.invalidate_current()
            begin_pending_trigger_batch(host)
        return
    if decision.kind not in ("trigger.nominate", "semantic.target"):
        return
    nominating = decision.kind == "trigger.nominate"
    ref = (decision.continuation.get("stack") if nominating
           else decision.continuation.get("selection", {}).get("stack_ref"))
    item = next((obj for obj in host.state.stack if obj.ref == ref), None)
    if ref in removed:
        if item is not None:
            raise GameRuleError("Removed trigger reference reused")
        host.permissions.invalidate_current()
        host._begin_pending_trigger_target_selection()
        return
    if item is None or item.context.get("trigger_target_selection_pending") is not True:
        return
    if not nominating and all(seat in host.active_seats for seat in decision.actors):
        return
    schema = host._stack_target_schema(item, host.semantics.get(item.semantic_key))
    if not schema or ENTRY_EXCHANGE_TARGET_FIELD not in schema:
        return
    if item.controller not in host.active_seats:
        return
    if not nominating:
        nomination = item.context.get("exchange_nomination")
        if nomination is not None:
            if not isinstance(nomination, Mapping) or decision.actors != [nomination.get("actor")]:
                raise GameRuleError("Exchange nomination changed")
            item.context.pop("exchange_nomination")
    host.permissions.invalidate_current()
    host._begin_pending_trigger_target_selection()


def complete_exchange_nomination(host, decision):
    from .rules.entry_control_exchange import entry_exchange_target_chooser

    item = next((obj for obj in host.state.stack if obj.ref == decision.continuation.get("stack")), None)
    if (item is None or item.context.get("trigger_target_selection_pending") is not True
            or decision.actors != [item.controller] or "exchange_nomination" in item.context):
        raise GameRuleError("Exchange nomination changed")
    _placement_index(host, item)
    schema = host._stack_target_schema(item, host.semantics.get(item.semantic_key))
    if not schema or ENTRY_EXCHANGE_TARGET_FIELD not in schema:
        raise GameRuleError("Exchange binding changed")
    original = entry_exchange_target_chooser(schema)
    candidates = _exchange_candidates(host, item, original)
    actor = decision.responses[item.controller].get("player")
    if (original in host.active_seats or actor not in candidates or decision.continuation != {
            "stack": item.ref, "original": original, "candidates": list(candidates)}):
        raise GameRuleError("Invalid exchange nominee")
    item.context["exchange_nomination"] = {
        "controller": item.controller, "original": original, "actor": actor,
    }
    host._begin_pending_trigger_target_selection()


def begin_pending_trigger_target_selection(
    host: TriggerTargetingHost,
    *,
    decision_role: str,
    log_reason_field: str,
) -> bool:
    """Choose CR 603.3d targets as a represented trigger enters the stack.

    Dynamic typed triggers and registry-backed semantic triggers share this
    boundary.  The caller supplies only target/schema services; this module
    owns removal when mandatory targets have disappeared and issuance of the
    seat-scoped target capability.
    """

    while True:
        removed_invalid_trigger = False
        for item in host.state.stack:
            pending = item.context.get("trigger_target_selection_pending", False)
            if type(pending) is not bool:
                raise GameRuleError("Invalid trigger target placement marker")
            if not pending:
                continue
            _placement_index(host, item)
            program = host.semantics.get(item.semantic_key)
            target_schema = host._stack_target_schema(item, program)
            if not target_schema:
                # A pending placement was created with a choice. Losing its
                # binding cannot convert the ability into a targetless one.
                _remove_placement(host, item, PlacementFailure.TARGETS, log_reason_field)
                removed_invalid_trigger = True
                break
            from .announced_counter_allocation import validate_trigger_division
            try:
                validate_trigger_division(target_schema)
            except ValueError:
                _remove_placement(host, item, PlacementFailure.TARGETS, log_reason_field)
                removed_invalid_trigger = True
                break
            distinct_turn_modes = has_distinct_turn_trigger_modes(target_schema)
            if distinct_turn_modes and not target_schema["modes"]:
                _remove_placement(host, item, PlacementFailure.UNUSED, log_reason_field)
                removed_invalid_trigger = True
                break
            chooser = item.controller
            from .attached_defender import is_attacker_choice

            if is_attacker_choice(program):
                chooser = item.context.get("player")
                if chooser not in host.active_seats:
                    chooser = None
            if ENTRY_EXCHANGE_TARGET_FIELD in target_schema:
                from .rules.entry_control_exchange import entry_exchange_target_chooser
                original = entry_exchange_target_chooser(target_schema)
                chooser = exchange_choice_actor(host, item, target_schema)
                if original is None:
                    _remove_placement(host, item, PlacementFailure.TARGETS, log_reason_field)
                    removed_invalid_trigger = True
                    break
            public_schema = host._public_target_schema(
                item.controller,
                target_schema,
                acting_source=stack_targeting_source(host,item), source_ref=host._stack_source_ref(item),
            )
            if public_schema is None or public_schema.get("legal_modes") == []:
                if public_schema is None or not remove_declined_optional_trigger(host, item, program):
                    _remove_placement(host, item, PlacementFailure.TARGETS, log_reason_field)
                removed_invalid_trigger = True
                break
            if chooser is None:
                candidates = _exchange_candidates(host, item, original)
                host.permissions.issue(
                    kind="trigger.nominate", role=decision_role, actors=[item.controller],
                    allowed_actions=["choose"],
                    payload_by_actor={item.controller: {
                        "prompt": "Choose a player to select the exchange target.",
                        "legal_actions": [{"id": f"nominate:{seat}", "action": "choose", "player": seat}
                                          for seat in candidates],
                    }},
                    continuation={"stack": item.ref, "original": original, "candidates": list(candidates)},
                )
                return True
            if _observe_linked_loop(host, item, program, public_schema):
                return True
            host.permissions.issue(
                kind="semantic.target",
                role=decision_role,
                actors=[chooser],
                allowed_actions=["choose"],
                payload_by_actor={
                    chooser: {
                        "stack": item.ref,
                        "prompt": (f"Choose modes for {item.label}."
                                   if distinct_turn_modes or _can_decline_trigger_modes(program)
                                   else f"Choose legal targets for {item.label}."),
                        "target_schema": public_schema,
                        "legal_actions": [
                            {
                                "id": "choose",
                                "action": "choose",
                                "target_schema": public_schema,
                            }
                        ],
                    }
                },
                continuation={
                    "selection": host._target_selection_continuation(
                        actor=chooser,
                        item=item,
                        public_schema=public_schema,
                        trigger_creation=True,
                    ).to_dict()
                },
            )
            return True
        if not removed_invalid_trigger:
            return False


__all__ = ["begin_pending_trigger_target_selection"]


def random_trigger_targets(host, item):
    """Return selected refs, an empty list for no legal target, or None for ordinary targeting."""
    semantics = getattr(host, "semantics", None)
    program = semantics.get(item.semantic_key) if semantics is not None and item.semantic_key else None
    schema = item.context.get("target_schema_override") or (
        program.target_schema if program is not None else None
    )
    if isinstance(schema, Mapping) and schema.get("random_target") is True:
        from .rules.random_selection import sample_identity_rows
        from .target_source import stack_targeting_source

        public_schema = host._public_target_schema(
            item.controller,
            schema,
            acting_source=stack_targeting_source(host, item),
            source_ref=host._stack_source_ref(item),
        )
        legal_refs = list(public_schema.get("legal_refs") or ()) if public_schema else []
        if not legal_refs:
            # Ruling 73500: with no legal opponents, remove the trigger.
            host._log(
                item.controller,
                "stack.trigger.removed",
                f"Removed {item.ref}: {item.label}; no legal targets.",
                {"stack": item.ref, "reason": "no_legal_targets"},
                importance=2,
            )
            return []
        chosen = sample_identity_rows(
            [{"object_id": f"player:{seat}", "ref": seat} for seat in legal_refs],
            1,
            seed=host.state.config.seed,
            instruction_key=f"{host.state.revision}|{item.ref}|random_target",
            namespace="random-trigger-target",
            seat=item.controller,
        )
        return [chosen[0]["ref"]]
    return None
