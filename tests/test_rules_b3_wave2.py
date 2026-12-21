"""B3 Wave 2 focused tests for CR 508.1m, 508.2b, 508.3a, 508.3d, 508.6, 509.1i, 509.2a, 509.3c, and 509.3e."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.attack_transition_engine_adapter import attack_transition_stack_items
from quorune.attack_transition_model import (
    AttackRecipient,
    AttackRecipientKind,
    AttackTransitionAssignment,
    AttackTransitionEvent,
    AttackTransitionParticipant,
    _transition_id as _attack_transition_id,
    _transition_payload as _attack_transition_payload,
)
from quorune.block_transition_engine_adapter import (
    _dispatch_block_relationship_triggers,
    commit_engine_blocked_status,
    dispatch_count_changes,
    enqueue_block_transition_triggers,
)
from quorune.block_transitions import (
    BlockCounterparts,
    BlockTransitionAssignment,
    BlockTransitionEvent,
    BlockTransitionParticipant,
    _transition_id as _block_transition_id,
    _transition_payload as _block_transition_payload,
)
from quorune.model import CombatState, StackItem
from quorune.rules.attack_declaration_mana import (
    CAPABILITY as PLAYER_ATTACK_CAPABILITY,
    EVENT as PLAYER_ATTACK_EVENT,
    dispatch_player_attack_declaration,
)
from quorune.rules.attacking_card_entry import AttackingEntryRecipient, commit_attacking_entry
from quorune.rules.opponents_attacked import opponents_attacked, opponents_being_attacked
from quorune.turn_history import TurnHistory, TurnHistoryEvent
from quorune.unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION


def _card(
    object_id: str,
    controller: str,
    *,
    zone: str = "battlefield",
    ref: str | None = None,
    logical_object_id: str | None = None,
    attacking: str | None = None,
    blocking: str | None = None,
    phased_out: bool = False,
):
    return SimpleNamespace(
        object_id=object_id,
        object_kind="card",
        controller=controller,
        owner=controller,
        zone=zone,
        ref=ref or f"C:{object_id}",
        logical_object_id=logical_object_id or f"{object_id}@1",
        attacking=attacking,
        blocking=blocking,
        phased_out=phased_out,
        face_down=False,
        battle_protector=None,
        annotations={},
    )


def _host(
    cards: dict[str, object],
    combat: CombatState,
    *,
    active_player: str = "A",
    seats: tuple[str, ...] = ("A", "B", "C"),
    active_seats: tuple[str, ...] | None = None,
    step: str = "declare_attackers",
    types_by_id: dict[str, tuple[str, ...]] | None = None,
    attack_targets: dict[str, dict] | None = None,
    programs_by_event: dict[str, tuple] | None = None,
    turn_history: TurnHistory | None = None,
):
    live = seats if active_seats is None else active_seats
    types_by_id = types_by_id or {}
    attack_targets = attack_targets or {
        s: {"target": s, "kind": "player", "defending_player": s} for s in live
    }
    programs_by_event = programs_by_event or {}
    events: list[tuple[str, dict]] = []
    logs: list[tuple[str, dict]] = []
    counter = {"n": 0}

    def _next_ref(prefix: str) -> str:
        counter["n"] += 1
        return f"{prefix}:{counter['n']}"

    def _type_parts(card_or_line):
        if isinstance(card_or_line, str):
            line = card_or_line.lower()
            return {t for t in ("creature", "planeswalker", "battle") if t in line}, set(), set()
        return set(types_by_id.get(card_or_line.object_id, ("creature",))), set(), set()

    def _effective_card_data(card):
        card_types = types_by_id.get(card.object_id, ("creature",))
        return {"type_line": " ".join(t.title() for t in card_types), "ability_fragments": ()}

    def _dispatch(name, ctx, *, sources=(), trigger_batch=None, **kw):
        events.append((name, dict(ctx)))
        if trigger_batch is not None and name in programs_by_event:
            ref = _next_ref("S")
            trigger_batch.append(
                StackItem(
                    ref=ref,
                    kind="triggered_ability",
                    controller=active_player,
                    label=name,
                    card_object_id=None,
                    source_object_id=None,
                    default_destination="battlefield",
                    visibility=list(seats),
                    context={"event": name, **ctx},
                    stack_id=f"stack:{ref}",
                )
            )
            return [ref]
        return []

    state = SimpleNamespace(
        phase="combat",
        step=step,
        active_player=active_player,
        turn_sequence=1,
        priority_epoch=1,
        turn_order=list(seats),
        players={
            seat: SimpleNamespace(
                in_game=(seat in live),
                team=None,
                life=40,
                zones={
                    "battlefield": [oid for oid, c in cards.items() if c.zone == "battlefield" and c.controller == seat],
                    "command": [],
                    "graveyard": [],
                },
            )
            for seat in seats
        },
        cards=cards,
        combat=combat,
        teams=None,
        stack=[],
        pending_triggers=[],
        delayed_triggers=(),
        turn_history=turn_history,
        config=SimpleNamespace(format_name="commander", giant_teams=None, multiplayer=None),
        influence_snapshot=None,
        unblocked_attacker_event_version=CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION,
        declare_attack_cast_version=None,
        initiative=None,
    )

    host = SimpleNamespace(
        state=state,
        active_seats=live,
        seats=seats,
        semantics=SimpleNamespace(programs_for_event=lambda event: programs_by_event.get(event, ())),
        _type_parts=_type_parts,
        _effective_type_parts=_type_parts,
        _effective_card_data=_effective_card_data,
        _attack_target_details=lambda _actor, ref: attack_targets.get(ref),
        _defending_player_for_attacker=lambda oid, target: (
            target if target in live else attack_targets.get(target, {}).get("defending_player")
        ),
        _combat_damage_target_exists=lambda target, attacker_id=None: (
            target in live or any(c.ref == target and c.zone == "battlefield" for c in cards.values())
        ),
        _semantic_event_sources=lambda zones=None: tuple(cards.values()),
        _dispatch_semantic_event=_dispatch,
        _next_ref=_next_ref,
        _stable_runtime_id=lambda kind, ref: f"{kind}:{ref}",
        _numeric_stat=lambda oid, stat: 2,
        _log=lambda actor, kind, msg, data, **kw: logs.append((kind, data)),
        _recorded_events=events,
        _recorded_logs=logs,
        transaction=lambda: nullcontext(),
    )
    return host


def _attack_event(assignments, participants, *, turn_sequence=1, priority_epoch=1, active_player="A"):
    payload = _attack_transition_payload(
        turn_sequence=turn_sequence,
        priority_epoch=priority_epoch,
        active_player=active_player,
        participants=participants,
        assignments=assignments,
    )
    return AttackTransitionEvent(
        transition_id=_attack_transition_id(payload),
        turn_sequence=turn_sequence,
        priority_epoch=priority_epoch,
        active_player=active_player,
        participants=participants,
        assignments=assignments,
    )


def _block_event(assignments, participants, *, turn_sequence=1, priority_epoch=1, active_player="A"):
    payload = _block_transition_payload(
        turn_sequence=turn_sequence,
        priority_epoch=priority_epoch,
        active_player=active_player,
        participants=participants,
        assignments=assignments,
    )
    return BlockTransitionEvent(
        transition_id=_block_transition_id(payload),
        turn_sequence=turn_sequence,
        priority_epoch=priority_epoch,
        active_player=active_player,
        participants=participants,
        assignments=assignments,
    )


class B3Wave2TriggerAndProvenanceTests(unittest.TestCase):
    def test_b3_508_1m_2b_3a_declared_attackers_trigger_before_priority_unlike_entry(self):
        pw = _card("pw", "B")
        a1 = _card("a1", "A", attacking="B")
        a2 = _card("a2", "A", attacking="C:pw")
        late = _card("late", "A")
        cards = {c.object_id: c for c in (pw, a1, a2, late)}
        types = {"pw": ("planeswalker",), "a1": ("creature",), "a2": ("creature",), "late": ("creature",)}
        attack_targets = {
            "B": {"target": "B", "kind": "player", "defending_player": "B"},
            "C:pw": {"target": "C:pw", "kind": "planeswalker", "defending_player": "B", "logical_object_id": pw.logical_object_id},
        }
        combat = CombatState(
            attackers={"a1": "B", "a2": "C:pw"},
            attack_target_context=dict(a1=attack_targets["B"], a2=attack_targets["C:pw"]),
        )
        host = _host(
            cards,
            combat,
            types_by_id=types,
            attack_targets=attack_targets,
            programs_by_event={"creature.attacks": (SimpleNamespace(coverage=(), active_zone="battlefield", capability_dependencies=()),)},
        )
        with patch("quorune.ring_triggers.ring_attack_stack_items", return_value=[]):
            items = attack_transition_stack_items(host)
        creature_attacks = [ctx for name, ctx in host._recorded_events if name == "creature.attacks"]
        # CR 508.1m / 508.3a: fires once per declared attacker with its exact recipient.
        self.assertEqual(2, len(creature_attacks))
        self.assertEqual({"C:a1": "B", "C:a2": "C:pw"}, {c["card"]: c["defender"] for c in creature_attacks})
        # CR 508.2b: returns complete trigger batch ready for enqueue before active priority.
        self.assertEqual(2, len(items))

        # Contrary: empty declaration emits zero attack triggers.
        empty_host = _host({}, CombatState(), programs_by_event={"creature.attacks": (SimpleNamespace(coverage=(), active_zone="battlefield", capability_dependencies=()),)})
        self.assertEqual((), attack_transition_stack_items(empty_host))
        self.assertEqual([], empty_host._recorded_events)

        # Contrary: creature put onto battlefield / made attacking via effect never triggers creature.attacks (CR 508.3a).
        host._recorded_events.clear()
        commit_attacking_entry(host, late, AttackingEntryRecipient("B", None))
        self.assertEqual("B", combat.attackers["late"])
        self.assertFalse(any(name == "creature.attacks" for name, _ in host._recorded_events))

    def test_b3_508_3d_player_attacks_fires_once_per_nonempty_declaration(self):
        p1 = AttackTransitionParticipant("x1", "x1@1", "C:x1", "A", True)
        p2 = AttackTransitionParticipant("x2", "x2@1", "C:x2", "A", True)
        one = _attack_event(
            (AttackTransitionAssignment("x1", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),),
            (p1,),
        )
        two = _attack_event(
            (
                AttackTransitionAssignment("x1", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
                AttackTransitionAssignment("x2", AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")),
            ),
            (p1, p2),
        )
        empty = SimpleNamespace(assignments=())
        program = SimpleNamespace(
            event=PLAYER_ATTACK_EVENT,
            active_zone="battlefield",
            capability_dependencies=(PLAYER_ATTACK_CAPABILITY,),
        )
        observer = _card("obs", "A")
        host = _host({"obs": observer}, CombatState(), programs_by_event={PLAYER_ATTACK_EVENT: (program,)})
        batch = []
        refs_one = dispatch_player_attack_declaration(host, one, receivers=(observer,), trigger_batch=batch)
        self.assertEqual(1, len(refs_one))
        host._recorded_events.clear()
        batch.clear()
        refs_two = dispatch_player_attack_declaration(host, two, receivers=(observer,), trigger_batch=batch)
        # Still fires ONCE even with two attackers.
        self.assertEqual(1, len(refs_two))
        self.assertEqual("A", host._recorded_events[0][1]["player"])
        # Contrary: empty declaration triggers zero times.
        host._recorded_events.clear()
        self.assertEqual((), dispatch_player_attack_declaration(host, empty, receivers=(observer,), trigger_batch=[]))
        self.assertEqual([], host._recorded_events)

    def test_b3_508_6_attacking_vs_has_attacked_provenance(self):
        # A declared attack against B (now departed from game) and put-onto-battlefield creature attacking C.
        a_decl = _card("a_decl", "A", attacking="B")
        a_entry = _card("a_entry", "A", attacking="C")
        cards = {"a_decl": a_decl, "a_entry": a_entry}
        combat = CombatState(
            attackers={"a_decl": "B", "a_entry": "C"},
            attack_target_context={
                "a_decl": {"target": "B", "kind": "player", "defending_player": "B"},
                "a_entry": {"target": "C", "kind": "player", "defending_player": "C"},
            },
        )
        history = TurnHistory(
            turn_sequence=1,
            schema_version=1,
            events=[
                TurnHistoryEvent(
                    kind="creature_attacked",
                    actor="A",
                    object_incarnation="a_decl@1",
                    target="B",
                    target_kind="player",
                ),
            ],
        )
        # B has left the game (active_seats omits B), while C is still in game.
        host = _host(cards, combat, seats=("A", "B", "C"), active_seats=("A", "C"), turn_history=history)
        # Currently "attacking": counts C (live, even via entry), ignores B (departed).
        self.assertEqual(1, opponents_being_attacked(host, "A"))
        # Has "attacked": counts B (declared, even though departed), ignores C (never declared).
        self.assertEqual(1, opponents_attacked(host.state, "A"))
        # Remove a_entry from combat: no longer attacking C, still has attacked B.
        combat.attackers.pop("a_entry")
        self.assertEqual(0, opponents_being_attacked(host, "A"))
        self.assertEqual(1, opponents_attacked(host.state, "A"))

    def test_b3_509_1i_2a_block_triggers_enqueue_before_priority(self):
        a1 = _card("a1", "A", attacking="B")
        b1 = _card("b1", "B", blocking="a1")
        combat = CombatState(
            attackers={"a1": "B"},
            attack_target_context={"a1": {"target": "B", "kind": "player", "defending_player": "B"}},
            blockers={"a1": ["b1"]},
            blockers_declared=True,
        )
        host = _host(
            {"a1": a1, "b1": b1},
            combat,
            step="declare_blockers",
            programs_by_event={"creature.blocks": (SimpleNamespace(coverage=(), active_zone="battlefield"),)},
        )
        enqueued = []
        with patch("quorune.block_transition_engine_adapter.enqueue_trigger_batch", side_effect=lambda _e, items: enqueued.extend(items)), \
             patch("quorune.rules.unblocked_attackers.unblocked_attacker_occurrences", return_value=()), \
             patch("quorune.rules.unblocked_attackers.unblocked_attacker_trigger_items", return_value=([], ())), \
             patch("quorune.ring_triggers.ring_block_stack_items", return_value=[]):
            enqueue_block_transition_triggers(host)
        self.assertEqual(1, len(enqueued))
        self.assertEqual("creature.blocks", enqueued[0].context["event"])

        # Empty declaration still calls enqueue_trigger_batch to release any prior CR 509.1 triggers (e.g. mana tap).
        enqueued_empty = []
        empty_host = _host({}, CombatState(blockers_declared=True), step="declare_blockers")
        with patch("quorune.block_transition_engine_adapter.enqueue_trigger_batch", side_effect=lambda _e, items: enqueued_empty.append(list(items))), \
             patch("quorune.rules.unblocked_attackers.unblocked_attacker_occurrences", return_value=()), \
             patch("quorune.rules.unblocked_attackers.unblocked_attacker_trigger_items", return_value=([], ())):
            enqueue_block_transition_triggers(empty_host)
        self.assertEqual([[]], enqueued_empty)

    def test_b3_509_3c_becomes_blocked_once_per_combat_including_effect_without_blocker(self):
        a1 = _card("a1", "A", attacking="B")
        b1 = _card("b1", "B", blocking="a1")
        b2 = _card("b2", "B", blocking="a1")
        combat = CombatState(
            attackers={"a1": "B"},
            attack_target_context={"a1": {"target": "B", "kind": "player", "defending_player": "B"}},
            blockers={"a1": ["b1", "b2"]},
            blockers_declared=True,
        )
        host = _host({"a1": a1, "b1": b1, "b2": b2}, combat, step="declare_blockers")
        parts = tuple(BlockTransitionParticipant(c.object_id, c.logical_object_id, c.ref, c.controller) for c in (a1, b1, b2))
        event = _block_event((BlockTransitionAssignment("a1", "b1"), BlockTransitionAssignment("a1", "b2")), parts)
        _dispatch_block_relationship_triggers(host, event, [], put_blocking=False, already_blocked=frozenset())
        # Two blockers on one attacker -> ONLY one creature.becomes_blocked event.
        self.assertEqual(1, sum(1 for name, _ in host._recorded_events if name == "creature.becomes_blocked"))

        # Effect making an unblocked attacker blocked without a physical blocker fires creature.becomes_blocked once.
        u = _card("u", "A", attacking="B")
        c2 = CombatState(
            attackers={"u": "B"},
            attack_target_context={"u": {"target": "B", "kind": "player", "defending_player": "B"}},
            blockers_declared=True,
        )
        h2 = _host({"u": u}, c2, step="declare_blockers")
        with patch("quorune.block_transition_engine_adapter.enqueue_trigger_batch"), \
             patch("quorune.ring_triggers.ring_block_stack_items", return_value=[]):
            self.assertTrue(commit_engine_blocked_status(h2, u))
            # Contrary: already blocked -> returns False and does not fire again.
            self.assertFalse(commit_engine_blocked_status(h2, u))
        self.assertEqual(1, sum(1 for name, _ in h2._recorded_events if name == "creature.becomes_blocked"))
        self.assertEqual([], c2.blockers["u"])

    def test_b3_509_3e_numeric_block_count_exact_and_at_least_changes(self):
        before = BlockCounterparts.capture({"a1": ["b1"]})
        after_add = BlockCounterparts.capture({"a1": ["b1", "b2"]})
        # Exact match on 2 triggers a1; at-least 2 triggers a1; exact match on 1 triggers b2 (0->1) but NOT a1 (1->2).
        self.assertEqual(("a1",), after_add.changed_matches(before, 2, at_least=False))
        self.assertEqual(("a1",), after_add.changed_matches(before, 2, at_least=True))
        self.assertEqual(("b2",), after_add.changed_matches(before, 1, at_least=False))
        # Removing one blocker drops a1 from 2 back to 1 -> triggers exact match on 1 and at-least 1!
        self.assertEqual(("a1",), before.changed_matches(after_add, 1, at_least=False))
        self.assertEqual(("a1",), before.changed_matches(after_add, 1, at_least=True))
        # Contrary: unchanged counts never trigger.
        self.assertEqual((), after_add.changed_matches(after_add, 2, at_least=True))

        # Live engine adapter emits creature.block_count_changed after adding a second blocker.
        a1 = _card("a1", "A", attacking="B")
        b1 = _card("b1", "B", blocking="a1")
        b2 = _card("b2", "B", blocking="a1")
        combat = CombatState(
            attackers={"a1": "B"},
            attack_target_context={"a1": {"target": "B", "kind": "player", "defending_player": "B"}},
            blockers={"a1": ["b1", "b2"]},
            blockers_declared=True,
        )
        host = _host({"a1": a1, "b1": b1, "b2": b2}, combat, step="declare_blockers")
        with patch("quorune.block_transition_engine_adapter.enqueue_trigger_batch"):
            dispatch_count_changes(host, before)
        changed = {ctx["card"]: (ctx["previous_block_counterpart_count"], ctx["block_counterpart_count"])
                   for name, ctx in host._recorded_events if name == "creature.block_count_changed"}
        self.assertEqual({"C:a1": (1, 2), "C:b2": (0, 1)}, changed)
        # b1's count stayed 1, so it must NOT emit a change event.
        self.assertNotIn("C:b1", changed)


if __name__ == "__main__":
    unittest.main()
