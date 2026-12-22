"""CR 601.2a, 601.6a and 116.2k. Payment and priority boundaries."""

import json
import unittest
from unittest.mock import patch

import state_trigger_fixture as fixtures
import test_fixed_zone_cast_lifecycles as lifecycle
from quorune.record import authoritative_state_hash
from quorune.rules.casting import commit
from quorune.rules.casting.model import CastProposalError
from quorune.turn_step_owner import TURN_STEPS


class AnnouncementTests(fixtures.StateTriggerFixture, unittest.TestCase):
    def test_paid_announcement_rolls_back_then_replays_with_one_identity(self):
        session = self.session(2600901)
        spell = self.add(session.engine, "Grizzly Bears", zone="hand", ref="hidden-bears")
        self.prepare(session, mana={"G": 1, "C": 1})
        self.checkpoint(session)
        command = {"action_id": self.action(session, "A", spell)["id"], "pay": "auto"}

        def projections(tag):
            return {
                seat: json.dumps(session.packet(
                    "pilot:" + seat, full=True, cursor_key=tag + seat,
                ), sort_keys=True)
                for seat in "ABCD"
            }

        def identity(state):
            item, = state.stack
            card = state.cards[spell.object_id]
            self.assertEqual(("stack", "A"), (card.zone, card.controller))
            self.assertNotIn(card.object_id, state.players["A"].zones["hand"])
            self.assertEqual(("spell", "A", "Grizzly Bears", card.object_id),
                             (item.kind, item.controller, item.label, item.card_object_id))
            return item.stack_id, item.ref, card.zone_timestamp

        before = authoritative_state_hash(session.state)
        views = projections("before")
        for seat in "BCD":
            self.assertNotIn(spell.ref, views[seat])
            self.assertNotIn(spell.printed_name, views[seat])
        paid = []
        pay = commit._commit_cast_mana

        def observe(host, *args, **kwargs):
            announced = identity(host.state)
            self.assertEqual(2, sum(host.state.players["A"].mana_pool.values()))
            result = pay(host, *args, **kwargs)
            self.assertEqual(0, sum(host.state.players["A"].mana_pool.values()))
            self.assertEqual(announced, identity(host.state))
            paid.append(announced)
            return result

        with patch.object(commit, "_commit_cast_mana", observe):
            with patch(
                "quorune.rules.casting.post_mana_checks.revalidate_resources_after_mana",
                side_effect=CastProposalError("late rejection", reason="stale_spell_payment_grant"),
            ) as reject:
                self.assertFalse(session.act("pilot:A", command).ok)
                reject.assert_called_once()
            self.assertEqual(1, len(paid))
            self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertEqual(views, projections("restored"))
            accepted = session.act("pilot:A", command)
            self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([identity(session.state)] * 2, paid)
        for seat, view in projections("public").items():
            self.assertIn(spell.printed_name, view, seat)
        resumed = self.replay(session, load=True)
        self.assertEqual(paid[-1], identity(resumed.state))
        self.settle(resumed)
        self.assertEqual("battlefield", resumed.state.cards[spell.object_id].zone)
        self.replay(resumed)

    def test_losing_orrery_before_or_during_payment(self):
        # Inject only the departure. This does not test a particular mana ability.
        for early in (True, False):
            with self.subTest(before_announcement=early):
                session = self.session(2600902)
                engine = session.engine
                source = self.add(engine, "Vedalken Orrery")
                bears = self.add(engine, "Grizzly Bears", zone="hand", ref="first-bears")
                other = self.add(engine, "Grizzly Bears", zone="hand", ref="other-bears")
                self.assert_closed(session, source)
                self.prepare(session, active="B", mana={"G": 2, "C": 2})
                command = {"action_id": self.action(session, "A", bears)["id"], "pay": "auto"}
                self.action(session, "A", other)

                def depart(host):
                    host.move_card(source.object_id, "graveyard",
                                   reason="Timing source leaves", semantic_events=False)
                    self.assertEqual("graveyard", host.state.cards[source.object_id].zone)

                def offered():
                    return {row["id"] for row in engine._priority_action_hints("A")["actions"]}

                if early:
                    depart(engine)
                    self.prepare(session, active="B")
                    before = authoritative_state_hash(session.state)
                    self.assertNotIn(command["action_id"], offered())
                    self.assertFalse(session.act("pilot:A", command).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    self.assertFalse(session.state.stack)
                    continue

                pay = commit._commit_cast_mana

                def lose_permission(host, *args, **kwargs):
                    self.assertEqual(bears.object_id, host.state.stack[-1].card_object_id)
                    depart(host)
                    return pay(host, *args, **kwargs)

                with patch.object(commit, "_commit_cast_mana", lose_permission):
                    result = session.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                item, = session.state.stack
                self.assertEqual(bears.object_id, item.card_object_id)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                self.assertEqual(2, sum(session.state.players["A"].mana_pool.values()))
                self.prepare(session, active="B")
                self.assertNotIn("cast:" + other.ref, offered())
                self.assertEqual("hand", session.state.cards[other.object_id].zone)



class PlotWindowTests(unittest.TestCase):
    setUpClass = classmethod(lifecycle.FixedZoneCastLifecycleRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(lifecycle.FixedZoneCastLifecycleRuntimeTests.tearDownClass.__func__)
    session = lifecycle.FixedZoneCastLifecycleRuntimeTests.session
    add_card = lifecycle.FixedZoneCastLifecycleRuntimeTests.add_card

    def test_plot_requires_own_main_and_actor_even_with_empty_stack(self):
        # CR 702.170a narrows the own-turn description in 116.2k.
        session = self.session(2600903, players=3)
        engine = session.engine
        plot = self.add_card(session, name="Plot Lifecycle Fixture", ref="PLOT09")
        foretell = self.add_card(session, name="Foretell Lifecycle Fixture", ref="FORE09")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})

        def window(phase, step):
            lifecycle.FixedZoneCastLifecycleRuntimeTests.prepare_main(session)
            engine.permissions.invalidate_current()
            state = engine.state
            state.pending_decision = None
            state.phase_index = TURN_STEPS.index((phase, step))
            state.phase, state.step = phase, step
            engine._grant_priority("A")
            engine._issue_priority("A")
            self.assertFalse(state.stack)
            return {row["card"]: row["id"] for row in engine._priority_action_hints("A")["actions"]
                    if row.get("action") == "stage_cast_lifecycle"}

        action = window("precombat_main", "main")[plot.ref]
        upkeep = window("beginning", "upkeep")
        self.assertIn(foretell.ref, upkeep)
        self.assertNotIn(plot.ref, upkeep)
        before = authoritative_state_hash(engine.state)
        self.assertFalse(session.act("pilot:A", {"action_id": action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        command = {"action_id": window("postcombat_main", "main")[plot.ref], "pay": "auto"}
        before = authoritative_state_hash(engine.state)
        self.assertFalse(session.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        staged = engine.state.cards[plot.object_id]
        self.assertEqual(("exile", False), (staged.zone, staged.face_down))
        self.assertFalse(engine.state.stack)
        self.assertEqual(0, sum(engine.state.players["A"].mana_pool.values()))
