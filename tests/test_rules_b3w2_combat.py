"""Rules B3-w2 live verification tests for CR 506.8, 508.3b, and 509.1h."""

from contextlib import contextmanager
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.attack_batch_model import AttackedPermanentSpec
from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
from quorune.attack_transition_model import (
    AttackTransitionAssignment,
    AttackTransitionEvent,
    AttackTransitionParticipant,
)
from quorune.block_transition_engine_adapter import (
    commit_engine_blocked_status,
    commit_engine_unblocked_status,
)
from quorune.combat_relationship_state import (
    commit_unblocked_status,
    is_blocked_attacker_after_declaration,
    is_unblocked_attacker_after_declaration,
    remove_combat_relationships,
)
from quorune.errors import StateInvariantError
from quorune.model import CombatState
from quorune.rules.attack_batches import (
    attack_batch_aggregation_scope,
    direct_player_attack_facts,
    seal_attack_declaration,
)
from quorune.rules.attacking_opponent_library_exile import (
    ATTACKED_PLAYER_OR_WALKER_EVENT,
    dispatch_player_or_walker_attacked,
    player_or_walker_defenders,
)
from quorune.rules.combat_window import combat_condition, combat_fact_holds, record_first_combat_step
from quorune.turn_history import record_begun_combat_phase
from quorune.turn_history_model import TurnHistory
from quorune.unblocked_attacker_model import CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION
from tests.engine_card_fixture_support import make_combat_card_ns


def _card(
    object_id: str,
    controller: str,
    *,
    logical_id: str | None = None,
    type_line: str = "Creature — Bear",
    attacking: str | None = None,
    blocking: str | None = None,
):
    return make_combat_card_ns(
        object_id,
        controller,
        logical_object_id=logical_id,
        attacking=attacking,
        blocking=blocking,
        include_object_kind=False,
        include_owner=False,
        type_line=type_line,
        include_keywords=True,
    )


def _combat_host(cards, combat, *, step: str = "declare_blockers", version=CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION):
    logs = []
    state = SimpleNamespace(
        turn_sequence=2,
        priority_epoch=1,
        active_player="A",
        phase="combat",
        step=step,
        cards=cards,
        combat=combat,
        unblocked_attacker_event_version=version,
        players={seat: SimpleNamespace(seat=seat) for seat in ("A", "B", "C")},
    )

    class _Host:
        def __init__(self):
            self.state = state
            self.logs = logs
            self._recorded_events = []
            self.seats = ("A", "B", "C")
            self.active_seats = ("A", "B", "C")
            self.semantics = SimpleNamespace(programs_for_event=lambda _name: ())

        @contextmanager
        def transaction(self):
            snap_blockers = copy.deepcopy(self.state.combat.blockers)
            snap_detached = (
                None
                if self.state.combat.detached_blocker_ids is None
                else list(self.state.combat.detached_blocker_ids)
            )
            try:
                yield
            except Exception:
                self.state.combat.blockers = snap_blockers
                self.state.combat.detached_blocker_ids = snap_detached
                raise

        def _effective_card_data(self, card):
            return {"type_line": card.type_line, "keywords": list(card.keywords)}

        def _type_parts(self, type_line):
            tokens = {t.casefold() for t in type_line.replace("—", " ").split()}
            return tokens, set(), set()

        def _log(self, _actor, kind, message, payload, *, importance=1, changed_objects=()):
            self.logs.append((kind, message, payload, list(changed_objects)))

        def _dispatch_semantic_event(self, event_name, context, *, sources=(), trigger_batch=None):
            self._recorded_events.append((event_name, context))
            return []

        def _semantic_event_sources(self, *, zones=None):
            return ()

        def _next_ref(self, prefix):
            return f"{prefix}1"

        def _stable_runtime_id(self, kind, ref):
            return f"{kind}:{ref}"

        def _shared_combat(self):
            return None

        def _defending_players(self):
            return ("B", "C")

        def _defending_player_for_attacker(self, attacker_id, _target=None):
            return self.state.combat.attack_target_context.get(attacker_id, {}).get("defending_player")

        def _active_seats(self):
            return ("A", "B", "C")

    return _Host()


def _attack_event(assignments, participants):
    return AttackTransitionEvent.create(
        turn_sequence=2,
        priority_epoch=1,
        active_player="A",
        participants=participants,
        assignments=assignments,
    )


def _characteristic_context():
    from quorune.qualified_attack_model import (
        ATTACK_FACT_BOOLEANS,
        ATTACK_FACT_COLLECTIONS,
        ATTACK_FACT_NUMBERS,
        ATTACK_FACT_PREFIX,
    )

    facts = {f"{ATTACK_FACT_PREFIX}version": 1}
    for name in ATTACK_FACT_COLLECTIONS:
        facts[f"{ATTACK_FACT_PREFIX}{name}"] = ("creature",) if name == "types" else ()
    for name in ATTACK_FACT_BOOLEANS:
        facts[f"{ATTACK_FACT_PREFIX}{name}"] = name == "attacking"
    for name in ATTACK_FACT_NUMBERS:
        facts[f"{ATTACK_FACT_PREFIX}{name}"] = 2 if name in {"power", "toughness"} else 0
    return facts


class B3W2CombatRulesTests(unittest.TestCase):
    def test_b3w2_506_8_all_six_combat_points_before_and_after(self):
        state = SimpleNamespace(
            phase="precombat_main",
            step="main",
            active_player="A",
            turn_sequence=1,
            turn_history=TurnHistory(
                turn_sequence=1,
                combat_phase_history_version=1,
                combat_phases_begun=0,
                first_combat_progress="pending",
            ),
            combat=SimpleNamespace(blockers_declared=False),
            unblocked_attacker_event_version=CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION,
        )

        def holds(suffix: str) -> bool:
            spec = combat_condition(suffix)
            self.assertIsNotNone(spec, suffix)
            return combat_fact_holds(state, "A", spec.fact)

        points = (
            "attackers are declared",
            "blockers are declared",
            "the combat damage step",
            "the end of combat step",
            "the combat phase",
            "combat",
        )
        # Precombat main: every "before <point>" holds, every "after <point>" is False.
        for point in points:
            self.assertTrue(holds(f"before {point}"), point)
            self.assertFalse(holds(f"after {point}"), point)

        # Enter beginning of combat -> attackers not yet declared.
        state.phase, state.step = "combat", "beginning_combat"
        record_begun_combat_phase(state)
        record_first_combat_step(state, "beginning_combat")
        self.assertFalse(holds("before combat"))
        self.assertFalse(holds("before the combat phase"))
        self.assertTrue(holds("before attackers are declared"))
        self.assertFalse(holds("after attackers are declared"))

        # Declare attackers -> before attackers closes, after attackers opens.
        state.step = "declare_attackers"
        record_first_combat_step(state, "declare_attackers")
        self.assertFalse(holds("before attackers are declared"))
        self.assertTrue(holds("after attackers are declared"))
        self.assertTrue(holds("before blockers are declared"))
        self.assertFalse(holds("after blockers are declared"))

        # Declare blockers (empty declaration still counts once blockers_declared=True).
        state.step = "declare_blockers"
        record_first_combat_step(state, "declare_blockers")
        self.assertFalse(holds("before blockers are declared"))
        self.assertFalse(holds("after blockers are declared"))
        state.combat.blockers_declared = True
        self.assertTrue(holds("after blockers are declared"))
        self.assertTrue(holds("before the combat damage step"))
        self.assertFalse(holds("after the combat damage step"))

        # Combat damage step.
        state.step = "combat_damage"
        record_first_combat_step(state, "combat_damage")
        self.assertFalse(holds("before the combat damage step"))
        self.assertFalse(holds("after the combat damage step"))
        self.assertTrue(holds("before the end of combat step"))

        # End of combat step.
        state.step = "end_combat"
        record_first_combat_step(state, "end_combat")
        self.assertTrue(holds("after the combat damage step"))
        self.assertFalse(holds("before the end of combat step"))
        self.assertFalse(holds("after the end of combat step"))

        # Postcombat main: every "after <point>" holds, every "before <point>" is False.
        state.phase, state.step = "postcombat_main", "main"
        for point in points:
            self.assertFalse(holds(f"before {point}"), point)
            self.assertTrue(holds(f"after {point}"), point)

        # Negative: unsupported timing text is rejected.
        for bad in ("after attackers leave", "during any combat step", "before combat damage"):
            self.assertIsNone(combat_condition(bad))

    def test_b3w2_508_3b_player_planeswalker_and_battle_grouped_triggers(self):
        p_a1 = AttackTransitionParticipant("a1", "a1@1", "C:a1", "A", True)
        p_a2 = AttackTransitionParticipant("a2", "a2@1", "C:a2", "A", True)
        p_a3 = AttackTransitionParticipant("a3", "a3@1", "C:a3", "A", True)
        p_a4 = AttackTransitionParticipant("a4", "a4@1", "C:a4", "A", True)

        r_player_b = AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")
        r_pw_b = AttackRecipient(AttackRecipientKind.PLANESWALKER, "C:pw1", "B", "pw1@1")
        r_battle_c = AttackRecipient(AttackRecipientKind.BATTLE, "C:bat1", "C", "bat1@1")

        # Two attackers on player B, one on B's planeswalker, one on battle protected by C.
        event = _attack_event(
            (
                AttackTransitionAssignment("a1", r_player_b),
                AttackTransitionAssignment("a2", r_player_b),
                AttackTransitionAssignment("a3", r_pw_b),
                AttackTransitionAssignment("a4", r_battle_c),
            ),
            (p_a1, p_a2, p_a3, p_a4),
        )

        # Direct player attack facts group both attackers on B into one fact and exclude planeswalker/battle.
        facts = direct_player_attack_facts(event, initiative_holder="B")
        self.assertEqual(
            [{"player": "A", "defender": "B", "attacker_count": 2, "defender_has_initiative": True}],
            [dict(f) for f in facts],
        )

        # Player-or-planeswalker dispatch notifies B once and excludes battle protector C.
        self.assertEqual(("B",), player_or_walker_defenders(event))
        dispatched = []
        fake_host = SimpleNamespace(
            semantics=SimpleNamespace(programs_for_event=lambda name: (object(),) if name == ATTACKED_PLAYER_OR_WALKER_EVENT else ()),
            _dispatch_semantic_event=lambda name, ctx, sources, trigger_batch: dispatched.append((name, ctx)) or [],
        )
        dispatch_player_or_walker_attacked(fake_host, event, (), [])
        self.assertEqual(1, len(dispatched))
        self.assertEqual(ATTACKED_PLAYER_OR_WALKER_EVENT, dispatched[0][0])
        self.assertEqual("B", dispatched[0][1]["defender"])

        # Grouped AttackedPermanentSpec coalesces multiple declared attackers on the same battle or planeswalker.
        battle_event = _attack_event(
            (
                AttackTransitionAssignment("a1", r_battle_c),
                AttackTransitionAssignment("a2", r_battle_c),
            ),
            (p_a1, p_a2),
        )
        pw_event = _attack_event(
            (
                AttackTransitionAssignment("a1", r_pw_b),
                AttackTransitionAssignment("a2", r_pw_b),
            ),
            (p_a1, p_a2),
        )
        sealed_bat = seal_attack_declaration(battle_event, {"a1": _characteristic_context(), "a2": _characteristic_context()})
        bat_prog = SimpleNamespace(event_condition=AttackedPermanentSpec(AttackRecipientKind.BATTLE, True).condition())
        bat_ctx_1 = {
            "event": "creature.attacks",
            "event_id": battle_event.transition_id,
            "attack_transition": battle_event.to_dict(),
            "declared_attacker_snapshots": sealed_bat,
            "controller": "A",
            "defending_player": "C",
            "attacked_recipient_logical_object_id": "bat1@1",
            "attacked_recipient_kind": "battle",
            "defender": "C:bat1",
        }
        bat_ctx_2 = {**bat_ctx_1, "card": "C:a2"}
        self.assertEqual(
            {"attacked_recipient_kind": "battle", "attacked_recipient": "C:bat1", "attacked_recipient_logical_object_id": "bat1@1"},
            attack_batch_aggregation_scope(bat_prog, {**bat_ctx_1, "card": "C:a1"}),
        )
        self.assertEqual(
            attack_batch_aggregation_scope(bat_prog, {**bat_ctx_1, "card": "C:a1"}),
            attack_batch_aggregation_scope(bat_prog, bat_ctx_2),
        )

        sealed_pw = seal_attack_declaration(pw_event, {"a1": _characteristic_context(), "a2": _characteristic_context()})
        pw_prog = SimpleNamespace(event_condition=AttackedPermanentSpec(AttackRecipientKind.PLANESWALKER, True).condition())
        pw_ctx = {
            "event": "creature.attacks",
            "event_id": pw_event.transition_id,
            "attack_transition": pw_event.to_dict(),
            "declared_attacker_snapshots": sealed_pw,
            "controller": "A",
            "defending_player": "B",
            "attacked_recipient_logical_object_id": "pw1@1",
            "attacked_recipient_kind": "planeswalker",
            "defender": "C:pw1",
            "card": "C:a1",
        }
        self.assertEqual(
            {"attacked_recipient_kind": "planeswalker", "attacked_recipient": "C:pw1", "attacked_recipient_logical_object_id": "pw1@1"},
            attack_batch_aggregation_scope(pw_prog, pw_ctx),
        )

        # Negative: AttackedPermanentSpec rejects PLAYER and ungrouped/nested wrappers.
        with self.assertRaises(ValueError):
            AttackedPermanentSpec(AttackRecipientKind.PLAYER, True)
        with self.assertRaises(ValueError):
            AttackedPermanentSpec.subscription({"all": [bat_prog.event_condition]})

    def test_b3w2_508_3b_entry_attacking_bypasses_declared_attack_dispatch(self):
        # Undeclared/None transitions emit no player/planeswalker/battle facts.
        self.assertEqual((), direct_player_attack_facts(None, initiative_holder="B"))
        # Entry-attacking path (commit_attacking_entry) does not invoke declared-attack dispatchers.
        import inspect
        from quorune.rules import attacking_card_entry

        entry_source = inspect.getsource(attacking_card_entry.commit_attacking_entry)
        self.assertNotIn("attack_transition_stack_items", entry_source)
        self.assertNotIn("dispatch_player_or_walker_attacked", entry_source)
        self.assertNotIn("direct_player_attack_facts", entry_source)

    def test_b3w2_509_1h_blocked_stays_blocked_and_transitions_both_ways(self):
        a1 = _card("a1", "A", attacking="B")
        a2 = _card("a2", "A", attacking="B")
        a3 = _card("a3", "A", attacking="B")
        b1 = _card("b1", "B", blocking="a1")
        b2 = _card("b2", "B", blocking="a2")
        b3 = _card("b3", "B", blocking="a2")
        combat = CombatState(
            attackers={"a1": "B", "a2": "B", "a3": "B"},
            attack_target_context={
                "a1": {"target": "B", "kind": "player", "defending_player": "B"},
                "a2": {"target": "B", "kind": "player", "defending_player": "B"},
                "a3": {"target": "B", "kind": "player", "defending_player": "B"},
            },
            blockers={"a1": ["b1"], "a2": ["b2", "b3"]},
            blockers_declared=True,
        )
        host = _combat_host({"a1": a1, "a2": a2, "a3": a3, "b1": b1, "b2": b2, "b3": b3}, combat)

        # Removing physical blocker b1 keeps a1 blocked (empty blocker list, NOT unblocked).
        removed = remove_combat_relationships(combat, "b1")
        self.assertTrue(removed.removed_as_blocker)
        self.assertEqual([], combat.blockers["a1"])
        self.assertTrue(is_blocked_attacker_after_declaration(combat, a1, step="declare_blockers"))
        self.assertFalse(is_unblocked_attacker_after_declaration(combat, a1, step="declare_blockers"))

        # Unblocked -> blocked without a physical blocker via commit_engine_blocked_status.
        self.assertTrue(is_unblocked_attacker_after_declaration(combat, a3, step="declare_blockers"))
        with patch("quorune.block_transition_engine_adapter.enqueue_trigger_batch"), \
             patch("quorune.ring_triggers.ring_block_stack_items", return_value=[]):
            self.assertTrue(commit_engine_blocked_status(host, a3))
            self.assertFalse(commit_engine_blocked_status(host, a3))
        self.assertEqual([], combat.blockers["a3"])
        self.assertTrue(is_blocked_attacker_after_declaration(combat, a3, step="declare_blockers"))

        # Blocked (empty list) -> unblocked clears combat.blockers entry with no detached blockers.
        self.assertTrue(commit_engine_unblocked_status(host, a1))
        self.assertNotIn("a1", combat.blockers)
        self.assertEqual([], combat.detached_blocker_ids)
        self.assertTrue(is_unblocked_attacker_after_declaration(combat, a1, step="declare_blockers"))
        # Calling again on now-unblocked attacker returns False.
        self.assertFalse(commit_engine_unblocked_status(host, a1))

        # Multi-blocker where b2 also blocks a3 -> only b3 detaches, no duplicate in blocker_object_ids().
        combat.blockers["a3"] = ["b2"]
        self.assertTrue(commit_engine_unblocked_status(host, a2))
        self.assertNotIn("a2", combat.blockers)
        self.assertEqual(["b3"], combat.detached_blocker_ids)
        self.assertEqual(["b2", "b3"], sorted(combat.blocker_object_ids()))
        self.assertEqual("combat.unblocked_status", host.logs[-1][0])
        self.assertEqual(["a2", "b3"], host.logs[-1][3])

    def test_b3w2_509_1h_unblocked_status_guards_and_rollback(self):
        a1 = _card("a1", "A", attacking="B")
        b1 = _card("b1", "B", blocking="a1")
        outsider = _card("x1", "A")
        stale = _card("a1", "A", logical_id="a1@999", attacking="B")
        combat = CombatState(
            attackers={"a1": "B"},
            attack_target_context={"a1": {"target": "B", "kind": "player", "defending_player": "B"}},
            blockers={"a1": ["b1"]},
            blockers_declared=False,
        )
        host = _combat_host({"a1": a1, "b1": b1, "x1": outsider}, combat, step="declare_blockers")

        # Before blockers are declared -> False.
        self.assertFalse(is_blocked_attacker_after_declaration(combat, a1, step="declare_blockers"))
        self.assertFalse(commit_engine_unblocked_status(host, a1))
        self.assertEqual({"a1": ["b1"]}, combat.blockers)

        combat.blockers_declared = True
        # Non-attacker or stale logical incarnation -> False, no mutation.
        self.assertFalse(commit_engine_unblocked_status(host, outsider))
        self.assertFalse(commit_engine_unblocked_status(host, stale))
        self.assertIsNone(commit_unblocked_status(combat, a1, logical_object_id="a1@999", step="declare_blockers"))
        self.assertEqual({"a1": ["b1"]}, combat.blockers)

        # Wrong unblocked_attacker_event_version -> StateInvariantError.
        bad_host = _combat_host({"a1": a1, "b1": b1}, combat, version=None)
        with self.assertRaises(StateInvariantError):
            commit_engine_unblocked_status(bad_host, a1)

        # Failure during logging rolls back both blockers and detached_blocker_ids.
        def _boom(*_args, **_kwargs):
            raise RuntimeError("log failure")

        host._log = _boom
        with self.assertRaises(RuntimeError):
            commit_engine_unblocked_status(host, a1)
        self.assertEqual({"a1": ["b1"]}, combat.blockers)
        self.assertEqual([], combat.detached_blocker_ids)


if __name__ == "__main__":
    unittest.main()
