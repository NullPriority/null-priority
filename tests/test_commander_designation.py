import unittest

from common import keep_all, load_assets, make_session
from quorune.commander import current_commander_objects


class CommanderDesignationTests(unittest.TestCase):
    def test_matching_commanders_keep_their_owners_across_incarnations(self):
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, mishra, zimone, players=4, seed=903_100_001)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        state = engine.state
        first, other = (
            next(c for c in state.cards.values() if c.owner == seat and c.is_commander)
            for seat in ("A", "C")
        )
        self.assertEqual(first.oracle_id, other.oracle_id)
        designation = first.commander_designation_id
        self.assertTrue(designation)
        self.assertNotEqual(designation, other.commander_designation_id)
        physical_ref = first.ref
        self.assertNotEqual(physical_ref, other.ref)
        seen = {first.logical_object_id}
        for zone in ("battlefield", "graveyard", "battlefield"):
            kwargs = {"controller": "C"} if zone == "battlefield" else {}
            engine.move_card(first.object_id, zone, reason="designation fixture",
                             log=False, semantic_events=False, **kwargs)
            self.assertEqual(zone, first.zone)
            self.assertEqual(physical_ref, first.ref)
            self.assertEqual("A", first.owner)
            self.assertNotIn(first.logical_object_id, seen)
            seen.add(first.logical_object_id)
            if zone == "battlefield":
                self.assertEqual("C", first.controller)
            self.assertEqual(designation, first.commander_designation_id)
            self.assertEqual([first.ref], [c.ref for c in current_commander_objects(state, "A")])
            self.assertEqual([other.ref], [c.ref for c in current_commander_objects(state, "C")])
