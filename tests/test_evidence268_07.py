"""Regression probes for CR 711 and 712 using the runtime fixture databases."""
import json
import unittest

from tests import test_activated_self_transform as transform
from tests import test_leveler_bands as levels
from quorune.entry_designations import resolve_entry_card_name
from quorune.permanent_transform import commit_transform_batch, transform_permanent
from quorune.record import authoritative_state_hash
from quorune.zone_transitions import ZoneTransitionOwner


class LevelBoundaryTests(unittest.TestCase):
    setUpClass = classmethod(levels.LevelerBandRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(levels.LevelerBandRuntimeTests.tearDownClass.__func__)
    session = levels.LevelerBandRuntimeTests.session
    add_card = levels.LevelerBandRuntimeTests.add_card

    def test_falling_through_both_thresholds_keeps_stat_counter(self):
        game = self.session(268071, players=4)
        engine = game.engine
        card = self.add_card(game, name="Beastbreaker of Bala Ged", ref="level-C", seat="C")
        card.counters["+1/+1"] = 1
        for count, size, trample in (
            (50, 7, True), (4, 7, True), (3, 5, False), (1, 5, False),
            (0, 3, False), (4, 7, True),
        ):
            with self.subTest(count=count):
                card.counters["level"] = count
                before = authoritative_state_hash(game.state)
                self.assertEqual((size, size), tuple(
                    engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")
                ))
                self.assertEqual(trample, "Trample" in engine._effective_card_data(card)["keywords"])
                self.assertEqual(before, authoritative_state_hash(game.state))


class PhysicalSideTests(unittest.TestCase):
    setUpClass = classmethod(transform.ActivatedTransformRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(transform.ActivatedTransformRuntimeTests.tearDownClass.__func__)
    session = transform.ActivatedTransformRuntimeTests.session
    add = transform.ActivatedTransformRuntimeTests.add
    pairs = (
        ("Bonded Herdbeast", "Plated Kilnbeast"),
        ("Monica Rambeau", "Photon, Living Light"),
    )

    def test_manifest_blocks_both_changes_then_reveals_only_front(self):
        game = self.session(268072)
        engine = game.engine
        owner = ZoneTransitionOwner(engine)
        for seat, (front, back) in zip("BC", self.pairs, strict=True):
            with self.subTest(front=front):
                source = self.add(engine, f"{front} // {back}", seat=seat, zone="library",
                                  ref="hidden-" + seat)
                card = owner.move_card(source.object_id, "battlefield", controller=seat,
                                       manifest_entry=True)
                self.assertTrue(card.face_down)
                self.assertEqual("", engine._effective_card_data(card)["name"])
                identity = card.logical_object_id
                before = authoritative_state_hash(game.state)
                self.assertIsNone(transform_permanent(
                    engine, card, expected_transform_count=card.transform_count,
                    day_night_instruction=False,
                ))
                self.assertEqual((), commit_transform_batch(
                    engine, (card,), reason="convert", conversion=True, day_night_instruction=False,
                    expected_transform_counts={card.object_id: card.transform_count},
                ))
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertTrue(owner.turn_face_up(card, viewers=tuple(engine.seats)))
                self.assertFalse(card.face_down)
                self.assertEqual(identity, card.logical_object_id)
                self.assertEqual(front, engine._effective_card_data(card)["name"])
                self.assertEqual(front, engine._copyable_characteristics(card)["name"])
                before = authoritative_state_hash(game.state)
                self.assertFalse(owner.turn_face_down(card))
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_exile_masks_each_face_even_from_owner_without_look(self):
        game = self.session(268073)
        for index, (front, back) in enumerate(self.pairs):
            card = self.add(game.engine, f"{front} // {back}", seat="B", zone="exile",
                            ref=f"private-{index}")
            card.face_down = True
            card.known_to = ["C"]
            card.revealed_to = []
            before = authoritative_state_hash(game.state)
            for seat in "BCDA":
                with self.subTest(front=front, viewer=seat):
                    packet = game.packet("pilot:" + seat, full=True)
                    row, = (v for v in packet["state"]["players"]["B"]["ex"] if v["id"] == card.ref)
                    self.assertEqual(1, row["fd"])
                    if seat == "C":
                        self.assertEqual(card.oracle_id[:8], row["cid"])
                        self.assertNotEqual("?", row["n"])
                    else:
                        self.assertEqual("?", row["n"])
                        self.assertNotIn("cid", row)
                        for private in (front, back, card.oracle_id):
                            self.assertNotIn(private, json.dumps(packet, ensure_ascii=False))
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_choose_either_face_but_never_the_joined_label(self):
        for front, back in (*self.pairs, ("Autumnal Gloom", "Ancient of the Equinox")):
            for name in (front, back):
                with self.subTest(name=name):
                    self.assertEqual(name, resolve_entry_card_name(self.db, name, nonland=False))
            for joined in (f"{front} // {back}", f"{back}//{front}"):
                with self.assertRaises(ValueError):
                    resolve_entry_card_name(self.db, joined, nonland=False)
        creature = {"nonland": True, "required_types": ("creature",)}
        self.assertEqual("Ancient of the Equinox", resolve_entry_card_name(
            self.db, "Ancient of the Equinox", **creature,
        ))
        with self.assertRaises(ValueError):
            resolve_entry_card_name(self.db, "Autumnal Gloom", **creature)
