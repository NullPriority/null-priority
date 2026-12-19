"""Verify a repeated public linked copy, cast and mana recharge."""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from typing import TYPE_CHECKING

from .loop_priority_witness import observed_explicit_passes, witnessed_pass_round
from .mana import MANA_COLORS
from .rules.linked_exile_copy_cast import LINKED_EXILE_COPY_AUTHORITY, LinkedCopyReceipt
from .rules.linked_hand_copy_cast import CAST_OFFER, COPY_CHOICE

if TYPE_CHECKING:
    from .model import Event, GameState
    from .session import CommanderSession


@dataclass(frozen=True, slots=True)
class LinkedSpellCycle:
    seat: str
    source: str
    ability: str
    original: str
    original_incarnation: str
    mana_actions: tuple[tuple[str, str, tuple[tuple[str, int], ...]], ...]
    gain: tuple[tuple[str, int], ...]
    pass_order: tuple[str, ...]
    next_gain: tuple[tuple[str, int], ...] | None = None

    def phases(self) -> tuple["LinkedSpellCycle", ...]:
        if self.next_gain is None:
            return (self,)
        return (replace(self, next_gain=None), replace(self, gain=self.next_gain, next_gain=None))

    def total_gain(self) -> tuple[tuple[str, int], ...]:
        result: Counter[str] = Counter()
        for phase in self.phases():
            result.update(dict(phase.gain))
        return tuple((color, result[color]) for color in MANA_COLORS if result[color])


def _copy_cast_option(context):
    options = context.get("cast_options", ())
    if not isinstance(options, (list, tuple)) or len(options) != 1:
        return None
    offer, = options
    if (not isinstance(offer, Mapping) or not isinstance(offer.get("card"), str) or not isinstance(offer.get("id"), str)
            or not offer["id"].startswith(f"linked-exile-copy:{offer['card']}:") or offer.get("kind") != "alternate"
            or offer.get("required_cast") is not True or offer.get("face") is not None or offer.get("cast_method") is not None
            or any((offer.get("requirements") or {}).values()) or offer.get("target_schema") or offer.get("choice_schema")):
        return None
    return offer


def _linked_spell_receipt(
    state: "GameState", seat: str, events: Sequence["Event"], order: tuple[str, ...],
    *, explicit_passes: tuple[str, ...] | None = None,
):
    public = [event for event in events if event.code != "decision.response"]
    if any("spectator" not in event.visibility for event in public):
        return None
    effects = [event for event in public if event.code not in {"priority.pass", "mana.remaining"}]
    mana_count = next((index for index, event in enumerate(effects) if event.code != "mana.ability"), 0)
    if not 1 <= mana_count <= 8:
        return None
    mana = effects[:mana_count]
    tail = effects[mana_count:]
    if tuple(event.code for event in tail) != (
        "stack.activate", "stack.cast", "stack.resolve", *("permanent.untap",) * (mana_count + 1),
        "effect.permanent.tap_state_set", "stack.resolve", "state.objects_ceased",
    ) or any(event.actor != seat for event in effects[:-1]):
        return None
    activation, cast, resolved, *untaps, state_set, spell, ceased = tail
    source, ability = activation.details.get("source"), activation.details.get("ability")
    if (resolved.details.get("stack") != activation.details.get("stack")
            or spell.details.get("stack") != cast.details.get("stack")
            or cast.details.get("from") != "exile" or cast.details.get("cost_option") != "without_mana_cost"
            or any(cast.details.get(key) for key in ("targets", "payment", "mana_sources", "additional_cost_objects", "tap_cost_objects"))
            or any(activation.details.get(key) for key in ("targets", "cost_objects", "mana_sources", "modes", "life_paid", "energy_paid"))
            or state_set.details.get("tapped") is not False or state_set.details.get("affected_count") != len(untaps)):
        return None
    copy_ref = cast.details.get("object")
    if ceased.details.get("objects") != [{"object": copy_ref, "kind": "card_copy", "zone": "graveyard"}]:
        return None
    copy = next((card for card in state.cards.values() if card.ref == copy_ref and card.zone == "outside" and card.is_card_copy), None)
    original = state.cards.get(copy.annotations.get("copied_from")) if copy is not None else None
    if original is None or original.zone != "exile" or original.face_down:
        return None
    generated: Counter[str] = Counter()
    mana_actions = []
    for event in mana:
        ref, mana_ability, bundle = (event.details.get(key) for key in ("source", "ability", "bundle"))
        if (not isinstance(ref, str) or not isinstance(mana_ability, str) or not isinstance(bundle, Mapping)
                or event.details.get("cost_objects") or any(color not in MANA_COLORS or type(n) is not int or n < 1
                                                           for color, n in bundle.items())):
            return None
        generated.update(bundle)
        mana_actions.append((ref, mana_ability, tuple((color, bundle[color]) for color in MANA_COLORS if color in bundle)))
    generated.subtract(activation.details.get("payment", {}))
    gain = tuple((color, generated[color]) for color in MANA_COLORS if generated[color])
    if (not gain or any(value < 0 for _, value in gain)
            or {event.details.get("object") for event in untaps} != {source, *(ref for ref, _, _ in mana_actions)}
            or tuple(event.actor for event in public if event.code == "priority.pass")
            != (order * 2 if explicit_passes is None else explicit_passes)):
        return None
    return LinkedSpellCycle(seat, source, ability, original.object_id, original.logical_object_id, tuple(mana_actions), gain, order), copy_ref


def observed_linked_spell_cycle(session: "CommanderSession", seat: str) -> LinkedSpellCycle | None:
    pair = _observed_linked_spell_rounds(session, seat, 2)
    if pair is None:
        return None
    first, second = pair
    if first == second:
        return first
    if replace(first, gain=second.gain) != second:
        return None
    longer = _observed_linked_spell_rounds(session, seat, 4)
    return replace(first, next_gain=second.gain) if longer == (first, second, first, second) else None


def _observed_linked_spell_rounds(session: "CommanderSession", seat: str, count: int) -> tuple[LinkedSpellCycle, ...] | None:
    state = session.state
    if (seat not in state.active_seats() or state.priority_player != seat or state.stack
            or state.pending_decision is None or state.pending_decision.kind != "priority"):
        return None
    rows = [row for row in session.decisions[-100:] if row.get("accepted")]
    casts = [index for index, row in enumerate(rows) if row["kind"] == "semantic.choice"
             and row["decision_context"].get("operation") == CAST_OFFER]
    if len(casts) < count:
        return None
    casts = casts[-count:]
    active = tuple(state.active_seats())
    start = active.index(seat)
    order = (*active[start:], *active[:start])
    starts = []
    activations = []
    for cast_index in casts:
        if cast_index < 2 or rows[cast_index - 1]["decision_context"].get("operation") != COPY_CHOICE:
            return None
        parent = cast_index - 2
        while parent >= 0 and rows[parent]["action"] == "pass":
            parent -= 1
        if parent < 1 or rows[parent]["action"] != "activate" or rows[parent]["payload"].get("mana_ability"):
            return None
        beginning = parent
        while (beginning > 0 and rows[beginning - 1]["actor"] == seat and rows[beginning - 1]["action"] == "activate"
               and rows[beginning - 1]["payload"].get("mana_ability") is True):
            beginning -= 1
        if not 1 <= parent - beginning <= 8:
            return None
        starts.append(beginning)
        activations.append(parent)
    if any(left >= right for left, right in zip(casts[:-1], starts[1:], strict=True)):
        return None
    tail = rows[starts[0]:]
    if len(session.commands) < len(tail) or any(
        (row["decision_id"], row["after_state_hash"]) != (command.get("decision_id"), command.get("after_state_hash"))
        or command.get("rng", {}).get("consumed") is not False
        or (row["turn"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
        or row["principal"] != f"pilot:{row['actor']}"
        for row, command in zip(tail, session.commands[-len(tail):], strict=True)
    ):
        return None
    events = state.events[-240:]
    responses = {event.details.get("decision"): index for index, event in enumerate(events) if event.code == "decision.response"}
    boundaries = [responses.get(rows[index]["decision_id"]) for index in starts]
    if None in boundaries:
        return None
    observed = []
    for beginning, parent, cast_index, finish, begin, end in zip(
        starts, activations, casts, (*starts[1:], len(rows)), boundaries, (*boundaries[1:], len(events)), strict=True,
    ):
        emitted = events[begin:end]
        first_round, second_round = rows[parent + 1:cast_index - 1], rows[cast_index + 1:finish]
        activated = next((event for event in emitted if event.code == "stack.activate"), None)
        cast = next((event for event in emitted if event.code == "stack.cast"), None)
        parent_resolved = next((event for event in emitted if event.code == "stack.resolve"), None)
        untap = next((event for event in emitted if event.code == "permanent.untap"), None)
        if None in (activated, cast, parent_resolved, untap):
            return None
        if (not witnessed_pass_round(state, order, emitted, first_round, start=activated.event_id, end=cast.event_id)
                or not witnessed_pass_round(state, order, emitted, second_round,
                                            start=parent_resolved.event_id, end=untap.event_id)):
            return None
        opps = state.action_opportunities[-100:]
        first_opps = [row for row in opps if activated.event_id <= row["event_sequence"] < cast.event_id]
        second_opps = [row for row in opps if parent_resolved.event_id <= row["event_sequence"] < untap.event_id]
        explicit_first = observed_explicit_passes(emitted, first_opps, start=activated.event_id, end=cast.event_id)
        explicit_second = observed_explicit_passes(emitted, second_opps, start=parent_resolved.event_id, end=untap.event_id)
        def _is_unspent_auto(event):
            if event.code != "priority.pass" or event.importance != 1 or event.details or " Unspent mana: " not in event.summary:
                return False
            if activated.event_id <= event.event_id < cast.event_id:
                round_opps = first_opps
            elif parent_resolved.event_id <= event.event_id < untap.event_id:
                round_opps = second_opps
            else:
                return False
            return (
                event.actor in {r["seat"] for r in round_opps if r["outcome"] == "pass_only_auto_pass"}
                and event.actor not in {r["seat"] for r in round_opps if r["outcome"] == "pilot_task_issued"}
            )
        filtered = [event for event in emitted if not _is_unspent_auto(event)]
        receipt = _linked_spell_receipt(state, seat, filtered, order, explicit_passes=(*explicit_first, *explicit_second))
        if receipt is None:
            return None
        plan, copy_ref = receipt
        commands, copy_choice, cast_choice = rows[beginning:parent + 1], rows[cast_index - 1], rows[cast_index]
        option = _copy_cast_option(cast_choice["decision_context"])
        if (option is None or option["card"] != copy_ref
                or tuple((row["payload"].get("source"), row["payload"].get("ability")) for row in commands)
                != (*(entry[:2] for entry in plan.mana_actions), (plan.source, plan.ability))
                or any(row["payload"].get("mana_output") not in (None, dict(entry[2]))
                       for row, entry in zip(commands[:-1], plan.mana_actions, strict=True))
                or any(row["kind"] != "priority" or row["action"] != "activate" or row["actor"] != seat for row in commands)
                or copy_choice["decision_context"].get("operation") != COPY_CHOICE or copy_choice["payload"].get("choice") != "copy"
                or cast_choice["payload"].get("choice") != "cast"
                or cast_choice["payload"].get("cast") != {"cost_option": option["id"]}
                or any(row["kind"] != "semantic.choice" or row["actor"] != seat for row in (copy_choice, cast_choice))):
            return None
        observed.append(plan)
    return tuple(observed)


def replay_linked_spell_repeat(
    session: "CommanderSession", plan: LinkedSpellCycle, *, consented: frozenset[str],
    before_hash: str | None = None, at_window: Callable[[str, str], bool] | None = None,
) -> bool:
    """Replay through the native form. A requested hold preserves its partial repeat."""
    from .errors import GameRuleError
    from .loop_shortcut import _CYCLE_JOURNAL_FIELDS, _RollbackBoundary, _actions
    from .mana import ManaPlanError
    from .permissions import PermissionDenied
    from .shortcut_priority import ObservedPriorityScope, observed_repeat_rollback
    from .turn_priority_model import PriorityWindowHolds

    state = session.state
    seat = plan.seat
    source = next((card for card in state.cards.values() if card.ref == plan.source), None)
    original = state.cards.get(plan.original)
    if (state.stack or state.priority_player != seat or set(state.active_seats()) != consented
            or len(plan.pass_order) != len(consented) or set(plan.pass_order) != consented
            or source is None or source.zone != "battlefield" or source.controller != seat or source.face_down
            or source.phased_out or original is None or original.zone != "exile" or original.face_down
            or original.logical_object_id != plan.original_incarnation):
        return False
    rollback = _RollbackBoundary.capture(session)
    before = rollback.state
    holds = {actor: PriorityWindowHolds((), True) for actor in consented}
    accepted = False
    prior_hash = before_hash

    def act(actor, action_id, choices, scope=None):
        nonlocal prior_hash
        try:
            with observed_repeat_rollback(session.engine):
                result = session.act(f"pilot:{actor}", {"action_id": action_id, "choices": choices},
                                     priority_window_holds=holds, shortcut_priority=scope, _adjacent_state_hash=prior_hash)
        except (GameRuleError, PermissionDenied, ValueError, ManaPlanError):
            return False
        if result.ok:
            prior_hash = session.commands[-1]["after_state_hash"]
        return result.ok

    def pass_round(window):
        nonlocal accepted
        allowed = {"mana.ability", "mana.remaining", "stack.activate", "priority.pass"}
        if window == "before-copied-spell":
            allowed.update(("stack.cast", "stack.resolve"))
        for actor in plan.pass_order:
            if not any(offer.get("id") == "pass" for offer in _actions(session, actor)):
                return False
            if at_window is not None:
                if any(event.code != "decision.response" and ("spectator" not in event.visibility or event.code not in allowed)
                       for event in session.state.events[len(before.events):]):
                    return False
                if at_window(actor, window):
                    accepted = True
                    return False
            if not act(actor, "pass", {}):
                return False
        return True

    try:
        for ref, ability, bundle in (*plan.mana_actions, (plan.source, plan.ability, ())):
            options = [offer for offer in _actions(session, seat) if offer.get("source") == ref
                       and offer.get("ability") == ability and offer.get("action") == "activate"
                       and bool(offer.get("mana_ability")) == (ref != plan.source)]
            if len(options) != 1:
                return False
            offer = options[0]
            choices = {"pay": "auto"} if ref == plan.source else {}
            if bundle and "mana_output" in (offer.get("choice_schema") or {}):
                choices = {"mana_output": dict(bundle)}
            scope = None
            if ref == plan.source and at_window is None:
                scope = ObservedPriorityScope(seat, plan.pass_order, state.turn_sequence, state.phase, state.step,
                                              (), source.object_id, plan.ability, state.event_sequence)
            if not act(seat, offer["id"], choices, scope):
                return False
        if len(session.state.stack) != 1 or session.state.stack[-1].source_object_id != source.object_id:
            return False
        parent = session.state.stack[-1].ref
        payment: Counter[str] = Counter()
        for _, _, bundle in plan.mana_actions:
            payment.update(dict(bundle))
        payment.subtract(dict(plan.gain))
        activation = next((event for event in session.state.events[len(before.events):]
                           if event.code == "stack.activate" and event.details.get("stack") == parent), None)
        if activation is None or activation.details.get("payment") != {color: n for color, n in payment.items() if n}:
            return False
        if at_window is not None and not pass_round("before-copy"):
            return False

        def choice(expected):
            decision = session.state.pending_decision
            if decision is None or decision.kind != "semantic.choice" or decision.actors != [seat]:
                return None
            context = decision.payload_by_actor.get(seat, {})
            return context if context.get("operation") == expected and context.get("stack") == parent else None

        if choice(COPY_CHOICE) is None or not act(seat, "choose", {"choice": "copy"}):
            return False
        context = choice(CAST_OFFER)
        option = _copy_cast_option(context) if context is not None else None
        if option is None:
            return False
        copy = next((card for card in session.state.cards.values() if card.ref == option["card"]), None)
        if copy is None or copy.zone != "exile" or not copy.is_card_copy or copy.face_down:
            return False
        try:
            authority = LinkedCopyReceipt.from_dict(copy.annotations.get(LINKED_EXILE_COPY_AUTHORITY))
        except (TypeError, ValueError):
            return False
        if (authority.original.exiled.object_id != plan.original
                or authority.original.exiled.logical_object_id != plan.original_incarnation
                or authority.resolution.source.object_id != source.object_id
                or authority.resolution.source.logical_object_id != source.logical_object_id
                or authority.resolution.parent_ref != parent or authority.resolution.actor != seat
                or authority.copy.object_id != copy.object_id or authority.copy.logical_object_id != copy.logical_object_id):
            return False
        if not act(seat, "choose", {"choice": "cast", "cast": {"cost_option": option["id"]}}):
            return False
        if (len(session.state.stack) != 1 or session.state.stack[-1].card_object_id != copy.object_id
                or not pass_round("before-copied-spell")):
            return False
        after = session.state
        receipt = _linked_spell_receipt(after, seat, after.events[len(before.events):], plan.pass_order)
        if (receipt != (plan, copy.ref) or after.stack or after.priority_player != seat
                or after.pending_decision is None or after.pending_decision.kind != "priority"
                or any(command["rng"]["consumed"] for command in session.commands[rollback.command_count:])
                or any(after.cards.get(oid) != card for oid, card in before.cards.items())
                or after.cards.keys() - before.cards.keys() != {copy.object_id}):
            return False
        ignored = _CYCLE_JOURNAL_FIELDS | {"players", "cards", "turn_history", "spell_resolution_name_ledger", "timestamp_sequence"}
        if any(getattr(before, field.name) != getattr(after, field.name)
               for field in fields(before) if field.name not in ignored):
            return False
        for actor, old in before.players.items():
            new = after.players[actor]
            mana = dict(old.mana_pool)
            if actor == seat:
                for color, amount in plan.gain:
                    mana[color] = mana.get(color, 0) + amount
            if replace(old, mana_pool=mana, stats=new.stats) != new:
                return False
        if (before.turn_history is None or after.turn_history is None
                or replace(after.turn_history, events=after.turn_history.events[:len(before.turn_history.events)])
                != before.turn_history):
            return False
        accepted = True
        return True
    finally:
        if not accepted:
            rollback.restore(session)


def replay_linked_spell_cycle(
    session: "CommanderSession", plan: LinkedSpellCycle, *, consented: frozenset[str],
    before_hash: str | None = None, at_window: Callable[[str, str], bool] | None = None,
) -> bool:
    if plan.next_gain is None:
        return replay_linked_spell_repeat(session, plan, consented=consented, before_hash=before_hash, at_window=at_window)
    from .loop_shortcut import _RollbackBoundary

    rollback = _RollbackBoundary.capture(session)
    completed = held = False
    try:
        for index, phase in enumerate(plan.phases()):
            def stop(actor, window):
                nonlocal held
                held = at_window(actor, f"{window}-2" if index else window)
                return held

            if not replay_linked_spell_repeat(session, phase, consented=consented, before_hash=before_hash,
                                              at_window=stop if at_window is not None else None):
                return False
            before_hash = session.commands[-1]["after_state_hash"]
        completed = True
        return True
    finally:
        if not completed and not held:
            rollback.restore(session)
