"""Physical double faces under CR 712.11, 712.12, 712.12a and 701.40b."""

import json
import unittest

import test_activated_self_transform as transform
import test_morph_rules as morph
from quorune.record import authoritative_state_hash
from quorune.zone_transitions import ZoneTransitionOwner


class PhysicalArrivalTests(unittest.TestCase):
    fixture = transform.ActivatedTransformRuntimeTests
    session = fixture.session
    add = fixture.add
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    layouts = (
        ("Bonded Herdbeast", "Plated Kilnbeast", {"C": 4, "G": 1}),
        ("Monica Rambeau", "Photon, Living Light", {"C": 2, "W": 1}),
    )

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_same_departure_batch_keeps_back_instruction_local(self):
        for front, back, _ in self.layouts:
            with self.subTest(front=front):
                game = self.session(712110260)
                owner = ZoneTransitionOwner(game.engine)
                ids = {}
                for seat in "BC":
                    card = self.add(game.engine, front + " // " + back, seat=seat, ref="pair" + seat)
                    card.active_face = back
                    ids[card.object_id] = seat
                    self.assertEqual("exile", owner.move_card(card.object_id, "exile", reason="blink").zone)
                instructed = card.object_id
                arrivals = owner.move_cards_simultaneously(
                    [(key, "battlefield") for key in ids], reason="return",
                    destination_controllers=ids, putting_players=ids,
                    entry_faces={instructed: back},
                )
                self.assertCountEqual(
                    [("B", front, front), ("C", back, back)],
                    [(c.controller, c.active_face, game.engine._effective_card_data(c)["name"])
                     for c in arrivals],
                )

    def _hidden(self, game, card, front, back, method):
        self.assertTrue(card.face_down)
        self.assertEqual("battlefield", card.zone)
        before = authoritative_state_hash(game.state)
        keywords = ["Ward {2}"] if method == "cloak" else []
        for read in (game.engine._effective_card_data, game.engine._copyable_characteristics):
            data = read(card)
            self.assertEqual(("", "", 0, "Creature", 2, 2, keywords), (
                data["name"], data["mana_cost"], data["mana_value"], data["type_line"],
                int(data["power"]), int(data["toughness"]), data["keywords"],
            ))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            public = json.dumps(game.packet(viewer, full=True))
            for secret in (front, back, card.oracle_id):
                self.assertNotIn(secret, public, viewer)
        self.assertIn(front, json.dumps(game.packet("pilot:A", full=True)["state"]))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _journey(self, method):
        for front, back, price in self.layouts:
            with self.subTest(front=front, method=method):
                game = self.session(712120260)
                card = self.add(game.engine, front + " // " + back, zone="library", ref="hidden")
                owner = ZoneTransitionOwner(game.engine)
                card = owner.move_card(
                    card.object_id, "battlefield", controller="A",
                    manifest_entry=method == "manifest", cloak_entry=method == "cloak",
                )
                identity = card.logical_object_id
                game.state.players["A"].mana_pool.update(price)
                morph.FixedManaMorphRuntimeTests.prepare_priority(game, "A")
                self.checkpoint(game)
                self._hidden(game, card, front, back, method)
                game = self.replay(game, load=True)
                card = game.state.cards[card.object_id]
                self._hidden(game, card, front, back, method)
                command = {"action_id": f"turn-face-up:{card.ref}:{method}", "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:D", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                card = game.state.cards[card.object_id]
                self.assertEqual((identity, False, front), (
                    card.logical_object_id, card.face_down, game.engine._effective_card_data(card)["name"],
                ))
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertIn(front, json.dumps(game.packet(viewer, full=True)["state"]))

    def test_cloak_grants_ward_and_reveals_only_on_turn_up(self):
        self._journey("cloak")

    def test_manifest_grants_no_ward_and_accepts_front_creature_price(self):
        self._journey("manifest")
