"""Identify a demonstrated sacrifice, replacement token and mana payment."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from typing import TYPE_CHECKING

from .loop_priority_witness import witnessed_pass_round

if TYPE_CHECKING:
    from .model import Event, GameState
    from .session import CommanderSession


@dataclass(frozen=True, slots=True)
class SacrificeTokenPlan:
    seat: str
    source: str
    ability: str
    target: str
    trigger: tuple[str, str]
    color: str
    mana_ability: str | None
    pass_order: tuple[str, ...]

    @property
    def auto_mana(self) -> bool:
        return self.mana_ability is None


@dataclass(frozen=True, slots=True)
class SacrificeTokenReceipt:
    plan: SacrificeTokenPlan
    spent: str
    replacement: str
    treasure: str
    added_stack: str
    spent_treasure: str | None = None


def sacrifice_token_receipt(
    events: Sequence["Event"], seat: str, *, pass_order: tuple[str, ...] | None = None,
) -> SacrificeTokenReceipt | None:
    public = [event for event in events if event.code != "decision.response"]
    if any("spectator" not in event.visibility for event in public):
        return None
    effects = [event for event in public if event.code != "priority.pass"]
    codes = tuple(event.code for event in effects)
    if codes == (
        "stack.activate", "state.objects_ceased", "stack.trigger", "token.create", "stack.resolve",
        "zone.move", "mana.ability", "state.objects_ceased",
    ):
        activation, spent_exit, trigger, creation, resolved, treasure_exit, mana, treasure_ceased = effects
        mana_ability = mana.details.get("ability")
        if not isinstance(mana_ability, str) or not mana_ability:
            return None
    elif codes == (
        "zone.move", "mana.produce", "stack.activate", "state.objects_ceased", "stack.trigger", "token.create", "stack.resolve",
    ):
        treasure_exit, mana, activation, spent_exit, trigger, creation, resolved = effects
        treasure_ceased = None
        mana_ability = None
    else:
        return None
    if any(event.actor != seat for event in (activation, trigger, creation, resolved, mana)):
        return None
    source, ability, added_stack = (activation.details.get(key) for key in ("source", "ability", "stack"))
    costs, targets = (activation.details.get(key) for key in ("cost_objects", "targets"))
    objects, components = (creation.details.get(key) for key in ("objects", "replacement_components"))
    trigger_identity = tuple(trigger.details.get(key) for key in ("source", "semantic_program"))
    if (any(not isinstance(ref, str) or not ref for ref in (source, ability, added_stack, *trigger_identity))
            or not isinstance(costs, list) or len(costs) != 1 or not isinstance(costs[0], str)
            or not isinstance(targets, list) or len(targets) != 1 or not isinstance(targets[0], str)
            or not isinstance(objects, list) or len(objects) != 2 or any(not isinstance(ref, str) for ref in objects)
            or len({costs[0], *objects}) != 3 or not isinstance(components, list) or len(components) != 1
            or not isinstance(components[0], Mapping) or components[0].get("source") != source
            or components[0].get("quantity") != 1 or creation.details.get("base_quantity") != 1
            or resolved.details.get("stack") != trigger.details.get("stack")
            or trigger.details.get("event") != "creature.dies"):
        return None
    spent, = costs
    mana_source = mana.details.get("source")
    if (not isinstance(mana_source, str) or not mana_source or treasure_exit.details.get("object") != mana_source
            or (treasure_exit.details.get("from"), treasure_exit.details.get("to")) != ("battlefield", "graveyard")):
        return None
    paid_creature = {"object": spent, "kind": "token", "zone": "graveyard"}
    paid_mana = {"object": mana_source, "kind": "token", "zone": "graveyard"}
    if mana_ability is None:
        ceased = spent_exit.details.get("objects")
        if (mana_source in objects or mana_source == spent or ceased not in ([paid_mana, paid_creature], [paid_creature, paid_mana])
                or creation.details.get("base_name") != "Treasure Token" or treasure_exit.details.get("reason") != "mana ability cost"):
            return None
        treasure, replacement = objects
        spent_treasure = mana_source
    elif (mana_source in objects and spent_exit.details.get("objects") == [paid_creature]
          and treasure_ceased.details.get("objects") == [paid_mana]):
        treasure = mana_source
        replacement, = (ref for ref in objects if ref != treasure)
        spent_treasure = None
    else:
        return None
    payment = activation.details.get("payment")
    if not isinstance(payment, Mapping) or len(payment) != 1 or payment != mana.details.get("bundle"):
        return None
    color, = payment
    expected_sources = [] if spent_treasure is None else [{"source": spent_treasure, "bundle": payment}]
    if payment[color] != 1 or activation.details.get("mana_sources", []) != expected_sources or mana.details.get("cost_objects"):
        return None
    if any(activation.details.get(key) for key in ("life_paid", "energy_paid", "source_counter_cost", "modes")):
        return None
    passes = tuple(event.actor for event in public if event.code == "priority.pass")
    if pass_order is None:
        pass_order = passes
    if not pass_order or any(not isinstance(actor, str) for actor in passes):
        return None
    return SacrificeTokenReceipt(
        SacrificeTokenPlan(seat, source, ability, targets[0], trigger_identity, color, mana_ability, pass_order),
        spent, replacement, treasure, added_stack, spent_treasure,
    )


def _witnessed_sacrifice_pass_order(
    state: "GameState", seat: str, events: Sequence["Event"], commands: Sequence[Mapping],
) -> tuple[str, ...]:
    trigger = next((event for event in events if event.code == "stack.trigger"), None)
    creation = next((event for event in events if event.code == "token.create"), None)
    if trigger is None or creation is None:
        return ()
    active = tuple(state.active_seats())
    start = active.index(seat)
    order = (*active[start:], *active[:start])
    return order if witnessed_pass_round(
        state, order, events, commands, start=trigger.event_id, end=creation.event_id,
    ) else ()


def observed_sacrifice_token_cycle(session: "CommanderSession", seat: str) -> SacrificeTokenReceipt | None:
    state = session.state
    if (seat not in state.active_seats() or state.priority_player != seat or state.pending_decision is None
            or state.pending_decision.kind != "priority"
            or len(state.stack) < 2 or not any(event.code == "token.create" for event in state.events[-36:])):
        return None
    rows = [row for row in session.decisions[-50:] if row.get("accepted")]
    mana = [index for index, row in enumerate(rows) if row["actor"] == seat and row["action"] == "activate"
            and isinstance(row["payload"].get("mana_output"), Mapping)]
    auto = not mana or mana[-1] != len(rows) - 1
    if auto:
        activations = [index for index, row in enumerate(rows) if row["actor"] == seat and row["action"] == "activate"
                       and row["payload"].get("x") == 1 and row["payload"].get("cost_cards")]
        if len(activations) < 2:
            return None
        start, split = activations[-2:]
    else:
        if len(mana) < 2:
            return None
        split = mana[-2] + 1
        start = next((index for index in range(split - 2, -1, -1)
                      if rows[index]["action"] == "activate" and rows[index]["actor"] == seat), None)
        if start is None:
            return None
    segments = rows[start:split], rows[split:]
    if any(len(segment) < (1 if auto else 2) or segment[0]["action"] != "activate"
           or segment[0]["actor"] != seat for segment in segments):
        return None
    tail = rows[start:]
    if len(session.commands) < len(tail):
        return None
    if any((row["decision_id"], row["after_state_hash"]) != (command.get("decision_id"), command.get("after_state_hash"))
           or command.get("rng", {}).get("consumed") is not False
           or (row["turn"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
           or row["kind"] != "priority" or row["principal"] != f"pilot:{row['actor']}"
           for row, command in zip(tail, session.commands[-len(tail):], strict=True)):
        return None

    events = state.events[-200:]
    responses = {event.details.get("decision"): index for index, event in enumerate(events)
                 if event.code == "decision.response"}
    boundaries = [responses.get(segment[0]["decision_id"]) for segment in segments]
    if None in boundaries:
        return None
    receipts = []
    for segment, (begin, end) in zip(segments, ((boundaries[0], boundaries[1]), (boundaries[1], len(events))), strict=True):
        emitted = events[begin:end]
        order = _witnessed_sacrifice_pass_order(state, seat, emitted, segment[1:] if auto else segment[1:-1])
        if not order:
            return None
        receipts.append(sacrifice_token_receipt(emitted, seat, pass_order=order))
    first, last = receipts
    if (first is None or last is None or first.plan != last.plan or first.replacement != last.spent
            or last.plan.auto_mana != auto or (auto and first.treasure != last.spent_treasure)):
        return None
    for receipt, segment in zip(receipts, segments, strict=True):
        if (segment[0]["payload"].get("x") != 1 or segment[0]["payload"].get("cost_cards") != [receipt.spent]
                or (not auto and segment[-1]["payload"].get("source") != receipt.treasure)):
            return None
    if [item.ref for item in state.stack[-2:]] != [first.added_stack, last.added_stack]:
        return None
    replacement = next((card for card in state.cards.values() if card.ref == last.replacement), None)
    if (replacement is None or not replacement.is_token or replacement.zone != "battlefield"
            or replacement.owner != seat or replacement.controller != seat or replacement.face_down or replacement.phased_out):
        return None
    return last


def current_sacrifice_token_witness(session: "CommanderSession", original: SacrificeTokenReceipt) -> SacrificeTokenReceipt | None:
    state = session.state
    if not state.stack or state.priority_player != original.plan.seat:
        return None
    top = state.stack[-1].ref
    if top == original.added_stack:
        return original
    events = state.events[-60:]
    for index, event in enumerate(events):
        if event.code == "stack.activate" and event.details.get("stack") == top:
            begin = index - 2 if original.plan.auto_mana else index
            current = sacrifice_token_receipt(events[begin:], original.plan.seat) if begin >= 0 else None
            return current if current is not None and current.plan == original.plan else None
    return None


def replay_sacrifice_token_repeat(
    session: "CommanderSession", witnessed: SacrificeTokenReceipt, *, consented: frozenset[str],
    at_window: Callable[[str, str], bool] | None = None, before_hash: str | None = None,
) -> SacrificeTokenReceipt | None:
    """Rebind the two token roles and check one complete native repeat."""
    from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _RollbackBoundary, _actions
    from .errors import GameRuleError
    from .mana import ManaPlanError
    from .permissions import PermissionDenied
    from .shortcut_priority import ObservedPriorityScope, observed_repeat_rollback
    from .turn_priority_model import PriorityWindowHolds

    plan = witnessed.plan
    seat = plan.seat
    state = session.state
    if (set(state.active_seats()) != consented or set(plan.pass_order) != consented
            or state.priority_player != seat or not state.stack or state.stack[-1].ref != witnessed.added_stack):
        return None
    spent = next((card for card in state.cards.values() if card.ref == witnessed.replacement), None)
    if (spent is None or spent.controller != seat or spent.zone != "battlefield" or not spent.is_token
            or spent.face_down or spent.phased_out):
        return None
    paid_treasure = None
    if plan.auto_mana:
        paid_treasure = next((card for card in state.cards.values() if card.ref == witnessed.treasure), None)
        if (paid_treasure is None or not paid_treasure.is_token or paid_treasure.zone != "battlefield"
                or paid_treasure.controller != seat or paid_treasure.face_down or paid_treasure.phased_out or paid_treasure.tapped):
            return None
    rollback = _RollbackBoundary.capture(session)
    before = rollback.state
    spent = before.cards[spent.object_id]
    if paid_treasure is not None:
        paid_treasure = before.cards[paid_treasure.object_id]
    holds = {actor: PriorityWindowHolds((), True) for actor in consented}
    accepted = False

    def act(actor, action_id, choices, scope=None):
        nonlocal before_hash
        try:
            with observed_repeat_rollback(session.engine):
                result = session.act(f"pilot:{actor}", {"action_id": action_id, "choices": choices},
                                     priority_window_holds=holds, shortcut_priority=scope, _adjacent_state_hash=before_hash)
        except (GameRuleError, PermissionDenied, ValueError, ManaPlanError):
            return False
        if result.ok:
            before_hash = session.commands[-1]["after_state_hash"]
        return result.ok

    try:
        activations = [offer for offer in _actions(session, seat) if offer.get("source") == plan.source
                       and offer.get("ability") == plan.ability and offer.get("action") == "activate"]
        if len(activations) != 1:
            return None
        offer, = activations
        groups = (offer.get("target_schema") or {}).get("groups", [])
        if len(groups) != 1 or plan.target not in groups[0].get("legal_refs", []):
            return None
        if not act(seat, offer["id"], {"x": 1, "cost_cards": [spent.ref], "targets": {groups[0]["id"]: [plan.target]},
                                      "pay": "auto"}):
            return None
        upcoming = session.state.stack
        if (len(upcoming) != len(before.stack) + 2 or upcoming[:-2] != before.stack
                or upcoming[-1].kind != "triggered_ability" or upcoming[-1].controller != seat):
            return None
        source = session.state.cards.get(upcoming[-1].source_object_id)
        if source is None or (source.ref, upcoming[-1].semantic_key) != plan.trigger:
            return None
        activation = next((event for event in session.state.events[len(before.events):]
                           if event.code == "stack.activate" and event.details.get("stack") == upcoming[-2].ref), None)
        payment = {plan.color: 1}
        expected_sources = [] if paid_treasure is None else [{"source": paid_treasure.ref, "bundle": payment}]
        if (activation is None or activation.details.get("payment") != payment
                or activation.details.get("mana_sources") != expected_sources):
            return None
        if at_window is None:
            scope = ObservedPriorityScope(
                seat, plan.pass_order, state.turn_sequence, state.phase, state.step,
                tuple(item.ref for item in upcoming[:-1]), source.object_id, plan.trigger[1], state.event_sequence,
                trigger_ref=upcoming[-1].ref, leading_trigger_pass=True,
            )
            if not any(action.get("id") == "pass" for action in _actions(session, seat)) or not act(seat, "pass", {}, scope):
                return None
        else:
            for actor in plan.pass_order:
                if not any(action.get("id") == "pass" for action in _actions(session, actor)):
                    return None
                if at_window(actor, "before-token-creation"):
                    accepted = True
                    return None
                if not act(actor, "pass", {}):
                    return None
        if not plan.auto_mana:
            creations = [ref for event in session.state.events[len(before.events):] if event.code == "token.create"
                         and event.actor == seat and "spectator" in event.visibility for ref in event.details.get("objects", [])]
            mana_actions = [offer for offer in _actions(session, seat) if offer.get("source") in creations
                            and offer.get("ability") == plan.mana_ability and offer.get("mana_ability")]
            if len(creations) != 2 or len(mana_actions) != 1:
                return None
            if not act(seat, mana_actions[0]["id"], {"mana_output": payment}):
                return None
        after = session.state
        receipt = sacrifice_token_receipt(after.events[len(before.events):], seat)
        if (receipt is None or receipt.plan != plan or receipt.spent != spent.ref
                or receipt.spent_treasure != (paid_treasure.ref if paid_treasure is not None else None)
                or len(after.stack) != len(before.stack) + 1 or after.stack[:-1] != before.stack
                or after.stack[-1].ref != receipt.added_stack or after.priority_player != seat
                or after.pending_decision is None or after.pending_decision.kind != "priority"
                or any(row["rng"]["consumed"] for row in session.commands[rollback.command_count:])):
            return None
        ignored = _CYCLE_JOURNAL_FIELDS | {"cards", "players", "stack", "turn_history", "timestamp_sequence"}
        if any(getattr(before, entry.name) != getattr(after, entry.name)
               for entry in fields(before) if entry.name not in ignored):
            return None
        paid = (spent,) if paid_treasure is None else (spent, paid_treasure)
        paid_ids = {card.object_id for card in paid}
        if (any(after.cards.get(oid) != card for oid, card in before.cards.items() if oid not in paid_ids)
                or any(not _retired_token_matches(card, after.cards.get(card.object_id)) for card in paid)):
            return None
        created = {card.ref: card for oid, card in after.cards.items() if oid not in before.cards}
        if set(created) != {receipt.treasure, receipt.replacement}:
            return None
        treasure, new = created[receipt.treasure], created[receipt.replacement]
        if (not treasure.is_token or (plan.auto_mana and (
            treasure.zone != "battlefield" or treasure.controller != seat or treasure.owner != seat or treasure.tapped
            or treasure.face_down or treasure.phased_out
        )) or (not plan.auto_mana and (treasure.zone != "outside" or not treasure.has_left_battlefield))):
            return None
        if (new.ref != receipt.replacement or not new.is_token or new.zone != "battlefield"
                or new.controller != seat or new.owner != seat or new.face_down or new.phased_out):
            return None
        renewed = (treasure.object_id, new.object_id) if plan.auto_mana else (new.object_id,)
        if not _replacement_player_state_matches(
            before, after, seat, paid_ids, renewed,
            color=plan.color, new_treasure=None if plan.auto_mana else treasure,
        ):
            return None
        if (before.turn_history is None or after.turn_history is None
                or replace(after.turn_history, events=after.turn_history.events[:len(before.turn_history.events)])
                != before.turn_history):
            return None
        accepted = True
        return receipt
    finally:
        if not accepted:
            rollback.restore(session)


def _retired_token_matches(spent, retired) -> bool:
    return (retired is not None and retired.zone == "outside" and retired.has_left_battlefield
            and retired.zone_change_counter == spent.zone_change_counter + 1
            and retired.annotations == {key: value for key, value in spent.annotations.items() if key != "token_copy_value_version"}
            and replace(retired, zone=spent.zone, zone_change_counter=spent.zone_change_counter,
                        has_left_battlefield=spent.has_left_battlefield, zone_timestamp=spent.zone_timestamp,
                        annotations=spent.annotations) == spent)


def _mana_provenance_replaced_treasure(old_stats, new_stats, *, color: str | None, new_treasure) -> bool:
    old_lots = old_stats.get("mana_provenance_v1")
    new_lots = new_stats.get("mana_provenance_v1")
    if old_lots == new_lots:
        return True
    if (color is None or new_treasure is None or not isinstance(old_lots, list) or not isinstance(new_lots, list)
            or len(old_lots) != 1 or len(new_lots) != 1):
        return False
    old_lot, new_lot = old_lots[0], new_lots[0]
    expected_bundle = {color: 1}
    return (isinstance(old_lot, dict) and isinstance(new_lot, dict)
            and old_lot.get("bundle") == expected_bundle and new_lot.get("bundle") == expected_bundle
            and old_lot.get("treasure") is True and new_lot.get("treasure") is True
            and old_lot.get("snow") is False and new_lot.get("snow") is False
            and old_lot.get("restriction") is None and new_lot.get("restriction") is None
            and new_lot.get("source_ref") == new_treasure.ref
            and new_lot.get("producer_identity") == [new_treasure.object_id, f"{new_treasure.object_id}@0"])


def _replacement_player_state_matches(
    before, after, seat: str, spent: set[str], replacement: tuple[str, ...],
    *, color: str | None = None, new_treasure=None,
) -> bool:
    if before.players.keys() != after.players.keys():
        return False
    for actor, old in before.players.items():
        current = after.players[actor]
        stats = {key: value for key, value in old.stats.items() if key != "decision_optimization"}
        latest_stats = {key: value for key, value in current.stats.items() if key != "decision_optimization"}
        zones = old.zones
        if actor == seat:
            turn = str(before.turn_sequence)
            totals = stats.get("tokens_created_by_turn", {})
            stats["tokens_created_by_turn"] = {**totals, turn: totals.get(turn, 0) + 2}
            zones = {**zones, "battlefield": [*[oid for oid in zones["battlefield"] if oid not in spent], *replacement]}
            if not _mana_provenance_replaced_treasure(stats, latest_stats, color=color, new_treasure=new_treasure):
                return False
            stats.pop("mana_provenance_v1", None)
            latest_stats.pop("mana_provenance_v1", None)
        if replace(old, zones=zones, stats=stats) != replace(current, stats=latest_stats):
            return False
    return True
