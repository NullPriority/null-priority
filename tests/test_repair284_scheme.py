import unittest
from dataclasses import replace

from quorune.schemes import SchemeEngine
from quorune.variant_setup import Profile
from tests import test_repair278_host as opening
from tests.test_schemes import BLANK, MOTION, main, table


class SchemeBoundary(unittest.TestCase):
    def test_repair284_scheme_SchemeBoundary_registration(self):
        fixture = opening.Host()
        fixture.setUp()
        for profile in (Profile.ARCHENEMY, Profile.RUMBLE):
            host = fixture.open_game(profile, fixture.plain)
            plan = host.schemes.plan
            view = host.scheme_view()
            self.assertTrue(view["attack_multiple"])
            self.assertEqual(view["shared_turns"], profile is Profile.ARCHENEMY)
            self.assertEqual(plan.first, host.state.turn_order[0])
            pools = tuple((group, float(total)) for group, total in plan.life_pools)
            for forged in (replace(plan, life_pools=pools), replace(plan, attraction_piles=(None,)),
                           replace(plan, teams=(("A", "B", "C"),))):
                with self.assertRaisesRegex(ValueError, "opening policy|designated archenemy|Unexpected shared opening"):
                    SchemeEngine.validate_registration(host.state, forged)

    def test_repair284_scheme_SchemeBoundary_motion(self):
        host = table(MOTION, rumble=True)
        first = host.schemes.plan.first
        main(host, first)
        face, = host.schemes.exposed
        self.assertEqual(face.controller, first)
        self.assertIn(face.source, repr(host.scheme_view()))
        self.assertNotIn(face.uid, repr(host.scheme_view()))
        host.schemes = replace(host.schemes, sources=frozenset())
        with self.assertRaises(ValueError):
            host.scheme_view()

    def test_repair284_scheme_SchemeBoundary_bottom(self):
        host = table(BLANK, BLANK, rumble=True)
        for seat in ("B", "A"):
            for _ in range(2):
                host.set_scheme_in_motion(seat)
        self.assertTrue(host._stabilize())
        decision = host.state.pending_decision
        self.assertEqual(tuple(decision.actors), ("A",))
        self.assertNotIn("secret-", repr(decision.payload_by_actor))

    def test_repair284_scheme_SchemeBoundary_overlay(self):
        fixture = opening.Host()
        fixture.db, first, second = opening.load_assets()
        self.addCleanup(fixture.db.close)
        host = fixture.open_game(Profile.ARCHENEMY_COMMANDER, {"A": first, "B": second, "C": first})
        plan = host.schemes.plan
        self.assertTrue(all(host.state.commander_oracle_ids.values()))
        self.assertIn((("A", "C"), 60), plan.life_pools)
        forged = replace(plan, life_pools=tuple(((s,), 60) for s in "ABC"))
        with self.assertRaisesRegex(ValueError, "opening policy"):
            SchemeEngine.validate_registration(host.state, forged)
