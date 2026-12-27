"""November CR 205.3j and 704.5u integration controls."""
import json
import unittest
from dataclasses import replace

from inherited_composition_fixture import InheritedNativeFixture
import test_impl248_05 as layer_fixture
from quorune.continuous_effect_model import ContinuousOperation
from quorune.record import authoritative_state_hash
from quorune.rules.sectors import designation
from quorune.turn_step_owner import TURN_STEPS


class WalkerRemovalTests(unittest.TestCase):
    def test_november_walker_loss_in_both_evaluators(self):
        # Transcribed from CR 205.3j, independent of the runtime vocabulary.
        names = """
        Ajani Aminatou Angrath Arlinn Arzakon Ashiok Bahamut Basri Bolas Calix Chandra Comet Dack
        Dakkon Daretti Davriel Dellian Dihada Domri Dovin Dyfed Ellywick Elminster Elspeth Estrid
        Feroz Freyalise Garruk Gideon Greensleeves Grist Guff Huatli Jace Jared Jaya Jeska Kaito
        Karn Kasmina Kaya Kiora Koth Liliana Lolth Lukka Minsc Mordenkainen Nahiri Narset Niko
        Nissa Nixilis Oko Quintorius Ral Rowan Saheeli Samut Sarkhan Serra Sifa Sivitri Sorin Szat
        Tamiyo Tasha Teferi Teyo Tezzeret Thomil Tibalt Tyvar Ugin Urza Venser Vivien Vraska
        Vronos Will Windgrace Worzel Wrenn Xenagos Yanggu Yanling Zariel
        """.split()
        for name in names:
            printed = f"Creature Planeswalker — Dragon {name}"
            for operation_index, (operation, types, terms) in enumerate((
                (ContinuousOperation("remove_planeswalker_card_type"), {"creature"}, {"dragon"}),
                (ContinuousOperation("remove_types", ["planeswalker"]), {"creature"}, {"dragon"}),
                (ContinuousOperation("remove_types", ["creature"]), {"planeswalker"}, {name.lower()}),
            )):
                with self.subTest(name=name, operation_index=operation_index):
                    layer_fixture.LayerFamilyTests.assert_layers(
                        self, printed, (operation,), (types, terms, set()),
                    )


class SectorPriorityTests(InheritedNativeFixture, unittest.TestCase):
    def test_sector_choices_block_priority_reject_stale_and_replay(self):
        # Begin after keyword grants. No claim about the producing spell.
        s = self.session(704520012)
        engine = s.engine
        engine.permissions.invalidate_current()
        s.state.started = True
        s.state.active_player = s.state.last_normal_turn_player = "B"
        if s.state.current_turn is not None:
            s.state.current_turn = replace(s.state.current_turn, player="B")
        s.state.phase, s.state.step = "precombat_main", "main"
        s.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        ids = {}
        for seat in "ABCD":
            card = next(c for c in s.state.cards.values() if c.owner == seat and c.is_commander)
            ids[seat] = card.object_id
            engine.move_card(card.object_id, "battlefield", controller=seat, log=False)
            if seat in "BD":
                s.state.cards[card.object_id].annotations["copy_overrides"] = {
                    "keywords": ["Space Sculptor"],
                }
        hidden = self.add(engine, "Generic Bound Plains", seat="D", zone="hand", ref="sector-private")
        engine.permissions.invalidate_current()
        s.state.priority_player = None
        s.state.priority_passes = []
        engine.pump()
        self.checkpoint(s)

        def reject(actor, value):
            before = authoritative_state_hash(s.state)
            result = s.act("pilot:" + actor, {"action_id": "choose", "choice": value})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(s.state))

        self.assertEqual("state.sector", s.state.pending_decision.kind)
        reject("B", "alpha")
        reject("C", "delta")
        # A later participant leaving the battlefield invalidates the saved frame.
        s.state.cards[ids["A"]].phased_out = True
        reject("C", "alpha")
        s.state.cards[ids["A"]].phased_out = False
        self.assertTrue(all(designation(s.state.cards[key]) is None for key in ids.values()))

        choices = (("C", "alpha"), ("A", "beta"), ("B", "gamma"), ("D", "alpha"))
        for actor, value in choices:
            decision = s.state.pending_decision
            self.assertEqual(("state.sector", [actor]), (decision.kind, decision.actors))
            self.assertEqual({actor}, set(decision.payload_by_actor))
            self.assertEqual(s.state.cards[ids[actor]].ref, decision.payload_by_actor[actor]["card"])
            for viewer in "ABC":
                self.assertNotIn(hidden.ref, json.dumps(s.packet("pilot:" + viewer, full=True)))
            result = s.act("pilot:" + actor, {"action_id": "choose", "choice": value})
            self.assertTrue(result.ok, result.summary)
            if actor == "A":
                s = self.replay(s, load=True)
        s = self.replay(s, load=True)
        decision = s.state.pending_decision
        self.assertEqual(("priority", ["B"]), (decision.kind, decision.actors))
        for actor, value in choices:
            self.assertEqual(value, designation(s.state.cards[ids[actor]]))
