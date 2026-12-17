"""Additional rule probes against existing native fixtures."""

import unittest

from quorune.declaration_requirement_runtime import typed_attacker_requirements
from tests import test_fixed_combat_entry_keyword_lifecycles as combat
from tests import test_fixed_zone_cast_lifecycles as zones


class KeywordBoundaries(unittest.TestCase):
    def fixture(self, base):
        # Keep this probe's database lifetime separate from the imported suite.
        class LocalFixture(base):
            pass

        LocalFixture.setUpClass()
        self.addCleanup(LocalFixture.tearDownClass)
        return LocalFixture()

    def test_foretell_spends_two_without_stack_or_priority_transfer(self):
        fixture = self.fixture(zones.FixedZoneCastLifecycleRuntimeTests)
        session = fixture.session(215101, players=4)
        card = fixture.add_card(session, name="Foretell Lifecycle Fixture", ref="F215")
        engine = session.engine
        engine.state.players["A"].mana_pool.update({"C": 3})
        fixture.prepare_main(session)
        stage = fixture.action(engine, card=card, action="stage_cast_lifecycle")
        self.assertFalse(engine.state.stack)
        denied = session.act("pilot:B", {"action_id": stage["id"], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(("hand", 3), (card.zone, engine.state.players["A"].mana_pool["C"]))
        accepted = session.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        current = engine.state.cards[card.object_id]
        self.assertEqual(("exile", True), (current.zone, current.face_down))
        self.assertEqual(1, engine.state.players["A"].mana_pool["C"])
        self.assertFalse(engine.state.stack)
        self.assertEqual("A", engine.state.priority_player)

    def test_encore_activation_and_recipient_specific_requirements(self):
        fixture = self.fixture(combat.FixedCombatEntryKeywordLifecycleRuntimeTests)
        session = fixture.session(215102, players=4)
        engine = session.engine
        source, second = [
            fixture.add_card(engine, name="Generic Encore Adept", ref=ref, zone="graveyard")
            for ref in ("first-encore", "second-encore")
        ]
        engine.state.players["A"].mana_pool.update({"B": 4, "C": 2})
        fixture.prepare_main(session)
        second_id = f"activate:{second.ref}:ab1"
        self.assertIn(second_id, {
            row["id"] for row in engine._priority_action_hints("A")["actions"]
        })
        activation = session.act(
            "pilot:A", {"action_id": f"activate:{source.ref}:ab1", "pay": "auto"}
        )
        self.assertTrue(activation.ok, activation.summary)
        self.assertEqual("exile", engine.state.cards[source.object_id].zone)
        self.assertEqual(3, sum(engine.state.players["A"].mana_pool.values()))
        self.assertTrue(engine.state.stack)
        self.assertNotIn(second_id, {
            row["id"] for row in engine._priority_action_hints("A")["actions"]
        })
        fixture.resolve_stack_with_passes(session)
        fixture.prepare_main(session)
        self.assertIn(second_id, {
            row["id"] for row in engine._priority_action_hints("A")["actions"]
        })
        copies = [card for card in engine.state.cards.values()
                  if card.zone == "battlefield" and card.is_token
                  and card.oracle_id == source.oracle_id]
        self.assertEqual(3, len(copies))
        destinations = []
        for token in copies:
            requirements = typed_attacker_requirements(
                engine, token, active_seats=("A", "B", "C", "D"), error_type=ValueError
            )
            [specific] = [row for row in requirements if row.kind == "choose_option"]
            self.assertEqual(token.ref, specific.variable)
            destinations.append(specific.option)
            remaining = tuple(seat for seat in "ABCD" if seat != specific.option)
            self.assertFalse(typed_attacker_requirements(
                engine, token, active_seats=remaining, error_type=ValueError
            ))
        self.assertCountEqual("BCD", destinations)

    def test_granted_blitz_payment_does_not_also_pay_printed_instance(self):
        fixture = self.fixture(combat.FixedCombatEntryKeywordLifecycleRuntimeTests)
        for option, remaining, expected in (("normal", 0, 0), ("blitz-granted", 1, 1)):
            with self.subTest(option=option):
                session, commander = fixture.henzie_fixture(
                    215103, mana={"C": 3, "R": 1}, players=2
                )
                engine = session.engine
                creature = fixture.add_card(
                    engine, name="Generic Blitz Adept", ref="dual-blitz"
                )
                fixture.prepare_main(session)
                fixture.henzie_cast_commander(session, commander)
                self.assertEqual(
                    {"normal", "blitz", "blitz-granted"},
                    set(fixture.henzie_cast_options(session, creature)[1]),
                )
                fixture.henzie_cast(session, creature, cost_option=option)
                self.assertEqual(remaining, session.state.players["A"].mana_pool.get("C", 0))
                fixture.resolve_stack_with_passes(session)
                self.assertEqual(expected, len(session.state.delayed_triggers))
                hand = session.state.players["A"].zones["hand"]
                before = len(hand)
                fixture.begin_end_step(engine)
                fixture.resolve_stack_with_passes(session)
                self.assertEqual(before + expected, len(session.state.players["A"].zones["hand"]))
                self.assertEqual(
                    "graveyard" if expected else "battlefield",
                    session.state.cards[creature.object_id].zone,
                )
