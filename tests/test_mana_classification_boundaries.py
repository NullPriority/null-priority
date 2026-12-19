"""CR 605 tests at the parser, availability and payment boundaries."""
import unittest

from common import find_fixture_card
import test_mana_abilities as fixtures
from quorune.abilities import ActivatedAbility, parse_activated_abilities
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash


class ManaClassificationBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.ManaAbilityRuleTests.setUpClass.__func__(cls)
        cls.addClassCleanup(fixtures.ManaAbilityRuleTests.tearDownClass.__func__, cls)

    window = fixtures.ManaAbilityRuleTests.make_engine

    def test_embedded_library_moves_and_targets_disqualify_otherwise_identical_output(self):
        for text, expected in (
            ("{T}: Add {G}.", True),
            ("{T}: Add {G}. You gain 1 life.", True),
            ("{T}: Add {G}. Target player gains 1 life.", False),
            ("{T}: Add {G}. Each player mills a card.", False),
            ("{T}: Add {G}. Players shuffle their hands into their libraries.", False),
            ("Exile the top card of both libraries: Add {G}.", False),
            ("+2, -2: Add {G}.", False),
        ):
            with self.subTest(text=text):
                ability, = parse_activated_abilities(card_name="Mana Witness", oracle_text=text)
                self.assertIs(expected, ability.mana_ability)
                self.assertIs(expected, ActivatedAbility.from_dict(ability.to_dict()).mana_ability)

    def test_direct_and_planned_payment_agree_on_unavailable_sources(self):
        for direct in (False, True):
            with self.subTest(direct=direct):
                engine = self.window(605021)
                land = find_fixture_card(engine, "A", "Island")
                engine.move_card(land.object_id, "battlefield", controller="A", log=False)
                ability, = engine._activated_abilities(land)

                def activate():
                    if direct:
                        engine._activate("A", {"source": land.ref, "ability": ability.ability_id})
                    else:
                        engine._activate_mana_plan("A", [{"source": land.ref, "bundle": {"U": 1}}])

                land.tapped = True
                self.assertTrue(ability.mana_ability)
                self.assertEqual(("unavailable", "source_tapped"), engine._ability_availability("A", land, ability))
                before = authoritative_state_hash(engine.state)
                with self.assertRaises(GameRuleError):
                    activate()
                self.assertEqual(before, authoritative_state_hash(engine.state))
                land.tapped = False
                self.assertEqual(("payable", None), engine._ability_availability("A", land, ability))
                activate()
                self.assertTrue(land.tapped)
                self.assertEqual(1, engine.state.players["A"].mana_pool["U"])
                self.assertEqual([], engine.state.stack)
                self.assertTrue(engine._activated_abilities(land)[0].mana_ability)
