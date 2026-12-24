import unittest
from dataclasses import replace

from quorune.schemes import SchemeEngine, SchemeText
from quorune.session import ArchenemyCommanderPreparation
from quorune.variant_setup import Profile, Seat
from tests import test_repair278_host as opening


class SchemeRegistration(unittest.TestCase):
    def test_repair281_integrated_scheme_SchemeRegistration_physical_registration(self):
        fixture = opening.Host()
        fixture.setUp()
        seats = tuple(Seat(s, opening.schemes(s, commander=False) if s == "B" else ()) for s in fixture.plain)
        setup = ArchenemyCommanderPreparation.prepare(
            fixture.db, fixture.plain, seats, archenemy="B", seed=11, profile=Profile.ARCHENEMY,
        )
        state, plan = setup.commander, setup.plan
        left, owner, right = plan.command
        deck = owner.deck
        catalog = {c.uid: SchemeText(False, ()) for c in deck}
        before = state.to_dict()
        self.assertNotIn("_scheme_registration", before)
        for substitute in ((replace(deck[0], english_name="Replacement Scheme"), *deck[1:]),
                           tuple(reversed(deck))):
            forged = replace(plan, command=(left, replace(owner, deck=substitute), right))
            with self.assertRaisesRegex(ValueError, "registered game"):
                SchemeEngine(fixture.db, state, plan=forged, catalog=catalog)
            self.assertEqual(before, state.to_dict())
        SchemeEngine.validate_registration(state, plan)
        state._scheme_registration = None
        with self.assertRaisesRegex(ValueError, "registered game"):
            SchemeEngine(fixture.db, state, plan=plan, catalog=catalog)
