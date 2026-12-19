"""Pinned November CR 509/510 and 500/502 boundary witnesses."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import load_assets
import test_combat_damage_rules as damage
import test_combat_declaration_costs as costs
import test_turn_structure_rules as turns
import test_untap_step_rules as untap
from quorune.block_transition_engine_adapter import (
    commit_engine_blocked_status,
    commit_engine_put_blocking,
)
from quorune.combat_relationship_state import BlockDeclarationAssignment
from quorune.model import CombatState
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules import fight_block_group_draw
from quorune.rules.unblocked_attackers import unblocked_attacker_occurrences
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec


class BoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    token = staticmethod(damage.CombatDamageRuleTests.token)

    def reject(self, session, seat, command):
        before = authoritative_state_hash(session.state)
        previous = len(session.commands)
        rejected = session.act("pilot:" + seat, command)
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual(previous, len(session.commands))

    def replay(self, session, count=1):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "boundary"
            session.save(path)
            result = replay_record(path, self.db, verify=True)
            self.assertTrue(result["ok"], result)
            self.assertEqual(count, result["commands"])

    def declaration(self, *, tax=False, mandatory=False, source_count=1, menace=False):
        fixture = costs.CombatDeclarationCostTests
        session = fixture.make_combat_session(self, 50918007, players=3)
        engine = session.engine
        text = (
            "As long as this creature is attacking, creatures can't block "
            "unless their controller pays {1} for each of those creatures."
        )
        attacker = fixture.creature(
            engine, "A", "Attacking Tithe Angel",
            oracle_text=text if tax else "", keywords=("Menace",) if menace else ("Haste",),
        )
        first = fixture.creature(
            engine, "B", "Required Blocking Creature",
            oracle_text="Required Blocking Creature blocks each combat if able." if mandatory else "",
        )
        second = fixture.creature(engine, "B", "Reserve")
        if mandatory and not menace:
            second.tapped = True
        lands = [fixture.colorless_land(engine, "B", "Payment")
                 for _ in range(source_count)] if tax else []
        attacker.attacking = "B"
        engine.state.phase_index = 6
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"}, attackers_declared=True,
            defending_players=["B"], blocker_cursor=0,
        )
        engine._issue_next_blocker()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        return session, attacker, first, second, lands

    def test_block_cost_total_cannot_be_partially_paid(self):
        # 509.1, 509.1d-f. Same source pays one declaration, never two.
        session, attacker, first, second, lands = self.declaration(tax=True)
        command = {"a": "block", "pay": "auto", "blocks": {
            first.ref: attacker.ref, second.ref: attacker.ref,
        }}
        self.reject(session, "B", command)
        self.assertFalse(session.state.cards[lands[0].object_id].tapped)
        self.assertFalse(session.state.combat.blockers)
        command = dict(command, blocks={first.ref: attacker.ref})
        self.reject(session, "C", command)
        result = session.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(session.state.cards[lands[0].object_id].tapped)
        self.assertEqual({attacker.object_id: [first.object_id]}, session.state.combat.blockers)
        self.assertFalse(session.state.stack)
        event = next(e for e in reversed(session.state.events) if e.code == "combat.block")
        self.assertEqual({"GENERIC": 1}, event.details["requirements"])
        self.replay(session)

    def test_required_block_cannot_include_tapped_reserve(self):
        # 509.1b-c. Maximizing requirements cannot excuse an illegal pair.
        session, attacker, first, second, _ = self.declaration(mandatory=True)
        self.reject(session, "B", {"a": "block", "blk": {}})
        self.reject(session, "B", {"a": "block", "blk": {
            first.ref: attacker.ref, second.ref: attacker.ref,
        }})
        result = session.act("pilot:B", {"a": "block", "blk": {first.ref: attacker.ref}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual({attacker.object_id: [first.object_id]}, session.state.combat.blockers)
        self.assertIsNone(session.state.cards[second.object_id].blocking)
        self.replay(session)

    def attacking(self):
        session = damage.CombatDamageRuleTests.make_session(self, 50918008)
        engine = session.engine
        attacker = self.token(engine, "A", "Entered attacking", 4)
        attacker.attacking = "B"
        session.state.step = "declare_blockers"
        session.state.phase_index = 6
        session.state.combat = CombatState(
            attackers_declared=True, blockers_declared=True,
            attackers={attacker.object_id: "B"}, defending_players=["B"],
        )
        return engine, attacker

    def test_blocked_status_and_put_blocking_emit_one_group(self):
        # 509.3c. The two ingress paths must agree on first and subsequent blocks.
        for status_only in (False, True):
            with self.subTest(status_only=status_only):
                engine, attacker = self.attacking()
                blockers = [self.token(engine, "B", str(i), 1) for i in range(3)]
                pairs = tuple(BlockDeclarationAssignment(b.object_id, attacker.object_id)
                              for b in blockers)
                with (
                    patch.object(fight_block_group_draw, "observed", return_value=True),
                    patch.object(fight_block_group_draw, "dispatch", return_value=[]) as group,
                    patch.object(type(engine), "_dispatch_semantic_event",
                                 autospec=True, return_value=[]) as emit,
                ):
                    if status_only:
                        self.assertTrue(commit_engine_blocked_status(engine, attacker))
                        self.assertFalse(commit_engine_blocked_status(engine, attacker))
                    commit_engine_put_blocking(engine, controller="B", assignments=pairs[:2])
                    commit_engine_put_blocking(engine, controller="B", assignments=pairs[2:])
                events = [call.args[1] for call in emit.call_args_list]
                self.assertEqual(1, events.count("creature.becomes_blocked"))
                self.assertEqual(3, events.count("creature.becomes_blocked_by"))
                self.assertNotIn("creature.blocks", events)
                group.assert_called_once()
                self.assertEqual("blocked", group.call_args.kwargs["origin"])
                self.assertEqual(1, len(group.call_args.kwargs["participants"]))

    def test_last_blocker_loss_never_reopens_unblocked_occurrence(self):
        # 509.1h, 509.3g. Absence of a live blocker alone is insufficient.
        engine, attacker = self.attacking()
        rows = unblocked_attacker_occurrences(engine)
        self.assertEqual([attacker.ref], [row.reference for row in rows])
        blocker = self.token(engine, "B", "Departing", 2)
        commit_engine_put_blocking(engine, controller="B", assignments=(
            BlockDeclarationAssignment(blocker.object_id, attacker.object_id),
        ))
        self.assertEqual((), unblocked_attacker_occurrences(engine))
        engine.move_card(blocker.object_id, "graveyard")
        self.assertEqual([], engine.state.combat.blockers[attacker.object_id])
        self.assertEqual((), unblocked_attacker_occurrences(engine))
        life = engine.state.players["B"].life
        engine.state.step = "combat_damage"
        engine.state.phase_index = 7
        engine._begin_combat_damage()
        self.assertEqual(life, engine.state.players["B"].life)

    def test_damage_has_no_intervening_priority_window(self):
        # 510.2-3. Invalid total cannot commit even the automatic blockers' damage.
        fixture = damage.CombatDamageRuleTests
        session = fixture.make_session(self, 51018007)
        attacker, first, second = fixture.set_up_multiblock(self, session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = session.state.priority_epoch

        def assign(amount):
            return {"a": "dmg", "assignments": [
                {"source": attacker.ref, "target": first.ref, "amount": 2},
                {"source": attacker.ref, "target": second.ref, "amount": amount},
            ]}

        def marks():
            return [session.state.cards[c.object_id].marked_damage
                    for c in (attacker, first, second)]

        self.reject(session, "A", assign(3))
        self.assertEqual([0, 0, 0], marks())
        self.assertEqual(before, session.state.priority_epoch)
        result = session.act("pilot:A", assign(2))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([3, 2, 2], marks())
        self.assertEqual(before + 1, session.state.priority_epoch)
        self.assertEqual("A", session.state.priority_player)
        self.assertFalse(session.state.stack)
        self.replay(session)

    def test_empty_mana_only_after_last_pass_inside_old_step(self):
        # 500.5, 500.12. No intermediate priority or unowned mana event.
        fixture = turns.TurnStructureRuleTests
        session = fixture.make_session(self, 50018007)
        fixture.enter_precombat_main(session, issue_task=False)
        state = session.state
        state.players["B"].mana_pool["G"] = 1
        state.players["D"].mana_pool["R"] = 2
        start = state.event_sequence
        for seat in "ABC":
            session.engine._pass_priority(seat)
            self.assertEqual(("precombat_main", "main"), (state.phase, state.step))
            self.assertEqual(1, state.players["B"].mana_pool["G"])
            self.assertEqual(2, state.players["D"].mana_pool["R"])
        session.engine._pass_priority("D")
        self.assertEqual(("combat", "beginning_combat"), (state.phase, state.step))
        self.assertFalse(any(any(p.mana_pool.values()) for p in state.players.values()))
        events = [event for event in state.events if event.event_id > start]
        boundary = next(i for i, event in enumerate(events) if event.code == "step.begin")
        self.assertEqual({"B", "D"}, {event.actor for event in events[:boundary]
                                      if event.code == "mana.empty"})
        self.assertEqual({("precombat_main", "main")},
                         {(e.phase, e.step) for e in events[:boundary]})
        self.assertEqual({("combat", "beginning_combat")},
                         {(e.phase, e.step) for e in events[boundary:]})
        self.assertFalse(state.stack)

    def test_skip_is_consumed_by_newest_matching_extra_turn_only(self):
        # 500.7, 500.11. Turn identity matters even when two grants name B.
        for skip in (False, True):
            with self.subTest(skip=skip):
                session = turns.TurnStructureRuleTests.make_session(self, 50018008)
                engine = session.engine
                first = engine.schedule_extra_turn("B", source="first")
                middle = engine.turn_steps.schedule_extra_turn("C", source="middle")
                newest = engine.schedule_extra_turn("B", source="last")
                if skip:
                    engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.TURN))
                selected = engine.turn_steps._first_unskipped_turn(engine._select_next_turn())
                self.assertEqual(middle if skip else newest, selected)
                self.assertFalse(session.state.scheduled_turn_skips)
                if not skip:
                    self.assertEqual(middle, engine.turn_steps.select_next_turn())
                self.assertEqual(first, engine._select_next_turn())
                normal = engine.turn_steps.select_next_turn()
                self.assertFalse(normal.extra)
                self.assertEqual("B", normal.player)
                skipped = [e.details["turn"] for e in session.state.events
                           if e.code == "turn.skip.applied"]
                self.assertEqual([newest.turn_id] if skip else [], skipped)

    def test_personal_combat_grant_requires_own_main(self):
        # 500.10a. The personal grant differs from an unconditional insertion.
        from quorune.engine import GameRuleError

        fixture = turns.TurnStructureRuleTests
        session = fixture.make_session(self, 50018009)
        fixture.enter_precombat_main(session, issue_task=False)
        owner = session.engine.turn_steps
        before = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            owner.schedule_main_phase_combat("B", source="S1", grant="G1")
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertIsNone(session.state.main_phase_extra_combats)
        owner.schedule_main_phase_combat("A", source="S1", grant="G1")
        queue = session.state.main_phase_extra_combats
        self.assertEqual([("combat", "G1")], [(i.kind, i.grant) for i in queue.pending])

    def test_untap_returns_only_scheduled_objects_before_priority(self):
        # 500.3, 502.1. Return seat is pinned, independent of active seat at planning.
        from quorune.phasing import commit_untap_phasing, plan_untap_phasing
        from quorune.phasing_model import PhasingRecord

        fixture = turns.TurnStructureRuleTests
        session = fixture.make_session(self, 50218007)
        engine = session.engine
        untap_fixture = untap.UntapStepRuleTests
        first, other, second = [
            untap_fixture.token(engine, seat, name, tapped=True)
            for seat, name in (("A", "Earlier"), ("B", "Opponent"), ("A", "Later"))
        ]
        for card in (first, other, second):
            card.phased_out = True
            card.phasing_record = PhasingRecord(card.controller)
        before = authoritative_state_hash(session.state)
        wrong = plan_untap_phasing(engine, "B")
        self.assertEqual([other.object_id], [t.object.object_id for t in wrong.transitions])
        with self.assertRaises(ValueError):
            commit_untap_phasing(engine, wrong)
        self.assertEqual(before, authoritative_state_hash(session.state))
        plan = plan_untap_phasing(engine, "A")
        self.assertEqual(plan, plan_untap_phasing(engine, "A"))
        expected = sorted([first.ref, second.ref])
        self.assertEqual(expected, [session.state.cards[t.object.object_id].ref for t in plan.transitions])
        self.assertTrue(all(not t.out for t in plan.transitions))
        start = session.state.event_sequence
        epoch = session.state.priority_epoch
        untap_fixture.enter_untap(session)
        self.assertFalse(first.phased_out or second.phased_out or first.tapped or second.tapped)
        self.assertTrue(other.phased_out and other.tapped)
        events = [e for e in session.state.events if e.event_id > start]
        batch, = [e for e in events if e.code == "untap.phasing"]
        self.assertEqual(expected, batch.details["in"])
        self.assertEqual([], batch.details["out"])
        self.assertLess(batch.event_id, next(e.event_id for e in events if e.code == "permanent.untap"))
        self.assertEqual(("upkeep", "A", epoch + 1),
                         (session.state.step, session.state.priority_player, session.state.priority_epoch))
        self.assertFalse(session.state.stack)

    def test_manual_two_blocker_payment_rejects_partial_activation(self):
        # 509.1d-f. A failed manual attempt cannot consume a selected land.
        session, attacker, first, second, lands = self.declaration(tax=True, source_count=3)
        choices = [{"source": land.ref, "bundle": {"C": 1}} for land in lands[1:]]
        block = {
            "a": "block", "pay": "manual",
            "blocks": {first.ref: attacker.ref, second.ref: attacker.ref},
            "mana": choices, "payment": {"C": 2},
        }
        self.reject(session, "B", dict(block, mana=choices[:1], payment={"C": 1}))
        self.assertFalse(any(session.state.cards[land.object_id].tapped for land in lands))
        result = session.act("pilot:B", block)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([False, True, True],
                         [session.state.cards[land.object_id].tapped for land in lands])
        event = next(e for e in reversed(session.state.events) if e.code == "combat.block")
        self.assertEqual({"GENERIC": 2}, event.details["requirements"])
        self.assertEqual({"C": 2}, event.details["payment"])
        self.assertCountEqual(choices, event.details["mana_sources"])
        self.assertCountEqual([first.object_id, second.object_id],
                              session.state.combat.blockers[attacker.object_id])
        self.replay(session)

    def test_menace_constrains_maximal_block_and_pair_count(self):
        # 509.1b-c. The required blocker needs a companion against menace.
        from quorune.combat import current_attacker_blocker_count

        session, attacker, first, second, _ = self.declaration(mandatory=True, menace=True)
        state = session.state
        constraints = state.pending_decision.payload_by_actor["B"]["declaration_constraints"]
        self.assertEqual(1, constraints["maximum_requirements"])
        self.reject(session, "B", {"a": "block", "blk": {}})
        self.reject(session, "B", {"a": "block", "blk": {first.ref: attacker.ref}})
        result = session.act("pilot:B", {"a": "block", "blk": {
            first.ref: attacker.ref, second.ref: attacker.ref,
        }})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, current_attacker_blocker_count(session.state, attacker.object_id))
        self.replay(session)
        for removed, expected in ((first, 1), (second, 0)):
            session.engine.move_card(removed.object_id, "graveyard")
            self.assertEqual(expected, current_attacker_blocker_count(session.state, attacker.object_id))
            self.assertIn(attacker.object_id, session.state.combat.blockers)
            self.assertEqual((), unblocked_attacker_occurrences(session.engine))

    def test_stale_phasing_batch_cannot_partially_return(self):
        # 502.1. A stale final transition invalidates the entire planned batch.
        from quorune.phasing import commit_untap_phasing, plan_untap_phasing
        from quorune.phasing_model import PhasingRecord

        session = turns.TurnStructureRuleTests.make_session(self, 50218008)
        engine = session.engine
        for name in ("Left", "Right"):
            card = untap.UntapStepRuleTests.token(engine, "A", name)
            card.phased_out = True
            card.phasing_record = PhasingRecord("A")
        plan = plan_untap_phasing(engine, "A")
        earlier, later = plan.transitions
        stale = session.state.cards[later.object.object_id]
        stale.phasing_record = PhasingRecord("B")
        before = authoritative_state_hash(session.state)
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            commit_untap_phasing(engine, plan)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.state.cards[earlier.object.object_id].phased_out)
        fresh = plan_untap_phasing(engine, "A")
        self.assertEqual((earlier.object,), commit_untap_phasing(engine, fresh))
        self.assertTrue(stale.phased_out)
        self.assertFalse(session.state.cards[earlier.object.object_id].phased_out)

    def test_block_pair_reference_cannot_leak_into_group_event(self):
        # 509.3c. A first-block event has no single selected counterpart.
        from types import SimpleNamespace
        from quorune.event_counter_reference import (
            BLOCK_COUNTERPART_CONTEXT, BLOCK_COUNTERPART_OBJECT,
            event_counter_recipient_context,
        )

        engine, attacker = self.attacking()
        blockers = [self.token(engine, "B", name, 1) for name in ("First", "Second")]
        with patch.object(type(engine), "_dispatch_semantic_event",
                          autospec=True, return_value=[]) as emit:
            commit_engine_put_blocking(engine, controller="B", assignments=tuple(
                BlockDeclarationAssignment(card.object_id, attacker.object_id) for card in blockers
            ))
        program = SimpleNamespace(
            effects=({"branches": [{"card": BLOCK_COUNTERPART_OBJECT}]},), target_schema={},
        )
        contexts = [(call.args[1], call.args[2]) for call in emit.call_args_list]
        group, = [ctx for event, ctx in contexts if event == "creature.becomes_blocked"]
        with self.assertRaisesRegex(ValueError, "two sealed transition participants"):
            event_counter_recipient_context(program, "creature.becomes_blocked", group)
        pairs = [ctx for event, ctx in contexts if event == "creature.becomes_blocked_by"]
        self.assertCountEqual([b.ref for b in blockers], [ctx["blocking_creature"] for ctx in pairs])
        for ctx in pairs:
            target = next(b for b in blockers if b.ref == ctx["blocking_creature"])
            selected = event_counter_recipient_context(program, "creature.becomes_blocked_by", ctx)
            self.assertEqual({BLOCK_COUNTERPART_CONTEXT: {
                "reference": target.ref, "logical_object_id": target.logical_object_id,
            }}, selected)
            reverse = dict(ctx, card=target.ref, blocked_attacker=attacker.ref)
            self.assertEqual({BLOCK_COUNTERPART_CONTEXT: {
                "reference": attacker.ref, "logical_object_id": attacker.logical_object_id,
            }}, event_counter_recipient_context(program, "creature.blocks", reverse))
            with self.assertRaisesRegex(ValueError, "not the selected blocking pair"):
                event_counter_recipient_context(
                    program, "creature.blocks", dict(reverse, blocked_attacker=target.ref),
                )
        no_reference = SimpleNamespace(
            effects=({BLOCK_COUNTERPART_OBJECT: "literal"},), target_schema={},
        )
        self.assertEqual({}, event_counter_recipient_context(
            no_reference, "creature.becomes_blocked", group,
        ))

    def test_indirect_phasing_uses_same_order_for_untap_and_departure(self):
        # 502.1. Equipment follows the root, even on another controller's schedule.
        from quorune.attachments import attach_objects
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.phasing import (
            commit_untap_phasing, phase_out_permanents, plan_untap_phasing,
            return_held_phasing_after_departures,
        )

        def identity(card):
            return ContinuousObjectIdentity(card.object_id, card.logical_object_id)

        for held in (False, True):
            with self.subTest(held=held):
                session = turns.TurnStructureRuleTests.make_session(self, 50218009)
                engine = session.engine
                state = session.state
                create = untap.UntapStepRuleTests.token
                root = create(engine, "A", "Host")
                sibling = create(engine, "A", "Sibling")
                equipment = create(
                    engine, "B", "Follower", type_line="Token Artifact — Equipment",
                )
                source = create(engine, "C", "Holding source")
                attach_objects(state.cards, equipment, root,
                               source_timestamp=equipment.zone_timestamp, players=state.players)
                members = sorted((root, equipment, sibling), key=lambda c: c.ref)
                expected = [card.ref for card in members]
                identities = tuple(identity(card) for card in members)
                hold = identity(source) if held else None
                chosen = (identity(sibling), identity(root), identity(root))
                result = phase_out_permanents(engine, chosen, actor="C", reason="boundary",
                                              departure_hold=hold, linked_phase_in_tapped=False)
                self.assertEqual(tuple(sorted((root.ref, sibling.ref))), result)
                self.assertTrue(all(card.phased_out for card in members))
                self.assertTrue(equipment.phasing_record.indirect)
                self.assertEqual(identity(root), equipment.phasing_record.attached_object)
                out = next(e for e in reversed(state.events) if e.code == "permanent.phase_out")
                self.assertEqual(expected, out.details["out"])
                self.assertFalse(plan_untap_phasing(engine, "B").transitions)
                plan = plan_untap_phasing(engine, "A")
                if held:
                    self.assertFalse(plan.transitions)
                    return_held_phasing_after_departures(engine, (hold,))
                    self.assertTrue(all(card.phased_out for card in members))
                    engine.move_card(source.object_id, "graveyard")
                    event_code = "permanent.phase_in"
                else:
                    self.assertEqual(identities, tuple(t.object for t in plan.transitions))
                    self.assertEqual(identities, commit_untap_phasing(engine, plan))
                    event_code = "untap.phasing"
                returned, = [e for e in state.events if e.code == event_code]
                self.assertEqual(expected, returned.details["in"])
                self.assertTrue(all(not card.phased_out for card in members))
                self.assertEqual(identities, tuple(identity(card) for card in members))
                self.assertEqual(root.object_id, equipment.attached_to)
                self.assertFalse(plan_untap_phasing(engine, "A").transitions)

    def test_skip_precedes_phasing_and_suppresses_whole_combat(self):
        # 500.11, 502.1. A skipped boundary has no step.begin or turn action.
        from quorune.engine import TURN_STEPS
        from quorune.phasing_model import PhasingRecord

        for seat in ("A", "B"):
            with self.subTest(grantee=seat):
                session = turns.TurnStructureRuleTests.make_session(self, 50018010)
                engine = session.engine
                state = session.state
                token = untap.UntapStepRuleTests.token(engine, "A", "Waiting", tapped=True)
                token.phased_out = True
                token.phasing_record = PhasingRecord("A")
                for boundary in (TurnBoundary.UNTAP, TurnBoundary.COMBAT):
                    engine.turn_steps.schedule_skip(seat, TurnSkipSpec(boundary))
                start = state.event_sequence
                untap.UntapStepRuleTests.enter_untap(session)
                events = [e for e in state.events if e.event_id > start]
                matching = seat == "A"
                self.assertEqual(["upkeep"] if matching else ["untap", "upkeep"],
                                 [e.step for e in events if e.code == "step.begin"])
                self.assertEqual(0 if matching else 1,
                                 sum(e.code == "untap.phasing" for e in events))
                self.assertEqual(matching, token.phased_out)
                self.assertEqual(matching, token.tapped)
                self.assertEqual("A", state.priority_player)
                start = state.event_sequence
                for player in "ABCD":
                    engine._pass_priority(player)
                self.assertEqual("draw", state.step)
                for player in "ABCD":
                    engine._pass_priority(player)
                self.assertEqual(("precombat_main", "main"), (state.phase, state.step))
                for player in "ABCD":
                    engine._pass_priority(player)
                expected = ("postcombat_main", "main") if matching else ("combat", "beginning_combat")
                self.assertEqual(expected, (state.phase, state.step))
                self.assertEqual(TURN_STEPS.index(expected), state.phase_index)
                entered = [(e.phase, e.step) for e in state.events
                           if e.event_id > start and e.code == "step.begin"]
                self.assertEqual([("beginning", "draw"), ("precombat_main", "main"), expected], entered)
                self.assertEqual(0 if matching else 2, len(state.scheduled_turn_skips))

    def test_two_defenders_seal_only_their_own_block_rows(self):
        # 509.1, 509.1h, 509.3g. APNAP is independent of attacker insertion order.
        fixture = costs.CombatDeclarationCostTests
        session = fixture.make_combat_session(self, 50918011, players=4)
        engine = session.engine
        attackers = {seat: fixture.creature(engine, "A", "Against " + seat) for seat in "CB"}
        blockers = {seat: fixture.creature(engine, seat, "Guard " + seat) for seat in "BCD"}
        for seat, attacker in attackers.items():
            attacker.attacking = seat
        session.state.phase_index = 6
        session.state.step = "declare_blockers"
        session.state.combat = CombatState(
            attackers_declared=True, defending_players=list("BCD"),
            attackers={card.object_id: seat for seat, card in attackers.items()},
        )
        engine._begin_blocker_decisions()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        for seat, foreign in (("B", "C"), ("C", "B")):
            pending = session.state.pending_decision
            self.assertEqual([seat], list(pending.actors))
            self.assertEqual({seat}, set(pending.payload_by_actor))
            offer = pending.payload_by_actor[seat]
            self.assertEqual([attackers[seat].ref], offer["attackers"])
            self.assertEqual({blockers[seat].ref: [attackers[seat].ref]}, offer["legal_blocks"])
            self.assertFalse(session.state.combat.blockers_declared)
            with self.assertRaisesRegex(ValueError, "completed blocker declarations"):
                unblocked_attacker_occurrences(engine)
            self.reject(session, "D", {"a": "block", "blk": {}})
            self.reject(session, seat, {"a": "block", "blk": {
                blockers[seat].ref: attackers[foreign].ref,
            }})
            self.reject(session, seat, {"a": "block", "blk": {
                blockers[foreign].ref: attackers[seat].ref,
            }})
            if seat == "C":
                self.assertEqual([blockers["B"].object_id],
                                 session.state.combat.blockers[attackers["B"].object_id])
            blocks = {blockers[seat].ref: attackers[seat].ref} if seat == "B" else {}
            result = session.act("pilot:" + seat, {"a": "block", "blk": blocks})
            self.assertTrue(result.ok, result.summary)
        self.assertTrue(session.state.combat.blockers_declared)
        self.assertEqual("A", session.state.priority_player)
        self.assertEqual([attackers["C"].ref],
                         [row.reference for row in unblocked_attacker_occurrences(engine)])
        self.assertEqual({attackers["B"].object_id: [blockers["B"].object_id]},
                         session.state.combat.blockers)
        self.replay(session, count=2)

    def test_mixed_phasing_plan_requires_every_outgoing_source(self):
        # 502.1. Isolate the planner from printed-source discovery at its query seam.
        from quorune.phasing import commit_untap_phasing, plan_untap_phasing
        from quorune.phasing_model import PhasingRecord

        session = turns.TurnStructureRuleTests.make_session(self, 50218010)
        engine = session.engine
        create = untap.UntapStepRuleTests.token
        incoming = create(engine, "A", "Returning", keywords=["Phasing"])
        incoming.phased_out = True
        incoming.phasing_record = PhasingRecord("A")
        outgoing = [create(engine, "A", name, keywords=["Phasing"])
                    for name in ("West", "East")]
        foreign = create(engine, "B", "Other side", keywords=["Phasing"])
        before = authoritative_state_hash(session.state)
        with patch("quorune.semantic_runtime.untap_steps.current_printed_phasing_object_ids") as discover:
            discover.return_value = frozenset({outgoing[0].object_id})
            denied = plan_untap_phasing(engine, "A")
            self.assertEqual(outgoing[1].object_id, denied.unsupported)
            self.assertEqual((), denied.transitions)
            with self.assertRaisesRegex(ValueError, "represented current untap plan"):
                commit_untap_phasing(engine, denied)
            self.assertEqual(before, authoritative_state_hash(session.state))
            discover.return_value = frozenset(c.object_id for c in outgoing)
            accepted = plan_untap_phasing(engine, "A")
            self.assertIsNone(accepted.unsupported)
            self.assertEqual(
                sorted([(incoming.ref, False)] + [(c.ref, True) for c in outgoing]),
                [(session.state.cards[t.object.object_id].ref, t.out) for t in accepted.transitions],
            )
            self.assertEqual(before, authoritative_state_hash(session.state))
            start = session.state.event_sequence
            returned, = commit_untap_phasing(engine, accepted)
        self.assertEqual(incoming.logical_object_id, returned.logical_object_id)
        self.assertFalse(incoming.phased_out or foreign.phased_out)
        self.assertTrue(all(c.phased_out and c.phasing_record == PhasingRecord("A")
                            for c in outgoing))
        batch, = [e for e in session.state.events
                  if e.event_id > start and e.code == "untap.phasing"]
        self.assertEqual([incoming.ref], batch.details["in"])
        self.assertEqual(sorted(c.ref for c in outgoing), batch.details["out"])
        self.assertFalse(session.state.stack)

    def test_maximization_never_forces_an_affordable_block_tax(self):
        # 509.1c-f. Electing a cost is independent of ability to pay it.
        for elect in (False, True):
            with self.subTest(elect=elect):
                session, attacker, required, _, lands = self.declaration(tax=True, mandatory=True)
                payload = session.state.pending_decision.payload_by_actor["B"]
                self.assertTrue(payload["declaration_costs"])
                self.assertIn(attacker.ref, payload["legal_blocks"][required.ref])
                blocks = {required.ref: attacker.ref} if elect else {}
                result = session.act("pilot:B", {"a": "block", "blocks": blocks, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(elect, session.state.cards[lands[0].object_id].tapped)
                self.assertEqual(elect, attacker.object_id in session.state.combat.blockers)
                event = next(e for e in reversed(session.state.events) if e.code == "combat.block")
                self.assertEqual({"GENERIC": 1} if elect else {}, event.details["requirements"])
                self.assertEqual([attacker.ref] if not elect else [],
                                 [row.reference for row in unblocked_attacker_occurrences(session.engine)])
                self.replay(session)
