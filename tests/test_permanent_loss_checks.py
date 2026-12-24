import unittest

import common  # Configure repository imports.
import test_damage_planeswalker_exile as witnesses
from inherited_composition_fixture import InheritedNativeFixture


class PermanentLossChecks(InheritedNativeFixture, unittest.TestCase):
    # Reuse the real Jace fixture without inheriting replacement tests.
    setUpClass = classmethod(witnesses.DamagePlaneswalkerExileTests.setUpClass.__func__)
    use_database = classmethod(witnesses.DamagePlaneswalkerExileTests.use_database.__func__)

    def test_stolen_planeswalker_zero_and_one_loyalty(self):
        for loyalty in (1, 0):
            with self.subTest(loyalty=loyalty):
                session = self.session(704005921)
                engine = session.engine
                walker = self.add(engine, "Jace Beleren", seat="B")
                walker.counters["loyalty"] = 3
                walker.annotations["loyalty_initialized"] = True
                engine.change_control(walker.object_id, "A", reason="Control witness")
                self.assertFalse(walker.is_token)
                self.assertEqual(("B", "A"), (walker.owner, walker.controller))
                walker.counters["loyalty"] = loyalty
                self.assertEqual("battlefield", walker.zone)
                for _ in range(2):
                    engine._stabilize()
                    current = session.state.cards[walker.object_id]
                    self.assertEqual("battlefield" if loyalty else "graveyard", current.zone)
                    self.assertEqual(
                        0 if loyalty else 1,
                        session.state.players["B"].zones["graveyard"].count(walker.object_id),
                    )
                    self.assertNotIn(walker.object_id, session.state.players["A"].zones["graveyard"])
                    if loyalty:
                        self.assertEqual(1, current.counters["loyalty"])
