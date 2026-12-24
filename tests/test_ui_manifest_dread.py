"""NP-FX-001 uses ordinary Manifest Dread casts and principal-scoped projections."""

import json
import unittest

import test_manifest
from quorune.record import authoritative_state_hash


CREATURE = "Viashino Firstblade"
NONCREATURE = "Lightning Bolt"


def _cast(scene, names):
    game = scene.session(311103)
    engine = game.engine
    for object_id in tuple(game.state.players["A"].zones["library"]):
        engine.move_card(object_id, "exile", log=False)
    spell = scene.add(engine, "Manifest Dread", zone="hand", ref="A91")
    for index, name in reversed(tuple(enumerate(names))):
        scene.add(engine, name, zone="library", ref=f"A{92 + index}")
    offer = scene.ready(game, spell, {"G": 1, "C": 2, "R": 1, "W": 1})
    scene.checkpoint(game)
    cast = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
    scene.assertTrue(cast.ok, cast.summary)
    return game


def _fixture():
    class SessionFixture(test_manifest.ManifestEntryOwnerTests):
        """One database per room, including repeated browser runs."""

    SessionFixture.setUpClass()
    return SessionFixture()


def build_manifest_dread_scene(stack, names=(NONCREATURE, CREATURE), *, before_resolution=False):
    scene = _fixture()
    stack.callback(type(scene).tearDownClass)
    game = _cast(scene, names)
    if not before_resolution:
        scene.resolve(game)
    return game


class ManifestDreadUITests(unittest.TestCase):
    """CR 701.62a and 708.5. The chooser sees the faces, other viewers see a 2/2."""

    @classmethod
    def setUpClass(cls):
        cls.scene = _fixture()
        cls.addClassCleanup(type(cls.scene).tearDownClass)

    def exercise(self, names, selected=None):
        game = _cast(self.scene, names)
        start = game.state.event_sequence
        pending = self.scene.resolve(game)
        others = ("pilot:B", "pilot:C", "pilot:D", "spectator")
        if names:
            self.assertEqual(pending.kind, "semantic.choice")
            decision = game.packet("pilot:A", full=True)["decision"]
            offer, = decision["legal_actions"]
            field, = offer["form"]["fields"]
            self.assertEqual((offer["id"], field["name"], field["control"], field["required"]),
                             ("choose", "card", "ref", True))
            expected = [(f"A{index + 92}", name) for index, name in enumerate(names)]
            self.assertEqual([(row["value"], row["label"]) for row in field["options"]], expected)
            for viewer in others:
                packet = game.packet(viewer, full=True)
                self.assertIsNone(packet.get("decision"))
                history = game.projector.event_page(viewer, after=start)
                for ref, name in expected:
                    for marker in (ref, name):
                        self.assertNotIn(marker, json.dumps([packet, history]))
            chosen, identity = expected[selected]
            before = authoritative_state_hash(game.state)
            for viewer, ref in (("pilot:B", chosen), ("pilot:A", "A91")):
                result = game.act(viewer, {"action_id": "choose", "card": ref})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            accepted = game.act("pilot:A", {"action_id": offer["id"], "card": chosen})
            self.assertTrue(accepted.ok, accepted.summary)
        else:
            self.assertIsNone(pending)

        self.assertFalse(game.state.stack)
        self.assertEqual(game.state.pending_decision.kind, "priority")
        events = [event for event in game.state.events if event.event_id > start]
        self.assertEqual(1, sum(event.code == "stack.resolve" for event in events))
        self.assertEqual(int(bool(names)), sum(event.code == "library.look" for event in events))
        self.assertEqual(len(names), sum(event.code == "zone.move" for event in events))
        resumed = self.scene.replay(game, load=True)
        for session in (game, resumed):
            for viewer in ("pilot:A", *others):
                packet = session.packet(viewer, full=True)
                state = packet["state"]["players"]["A"]
                self.assertEqual(state["lib_n"], 0)
                self.assertEqual([row["n"] for row in state.get("gy", [])],
                                 [name for i, name in enumerate(names) if i != selected] + ["Manifest Dread"])
                if not names:
                    self.assertFalse(state.get("bf"))
                    continue
                card, = state["bf"]
                self.assertEqual((chosen, 1, "manifest"), (card["id"], card["fd"], card["fd_method"]))
                self.assertEqual((2, 2), (card["fd_base"]["power"], card["fd_base"]["toughness"]))
                if viewer == "pilot:A":
                    self.assertEqual(card["n"], identity)
                    legal = [row["id"] for row in packet["decision"]["legal_actions"]]
                    self.assertEqual(identity == CREATURE, f"turn-face-up:{chosen}:manifest" in legal)
                else:
                    self.assertEqual(card["n"], "?")
                    self.assertNotIn("cid", card)
                    history = session.projector.event_page(viewer, after=start)
                    self.assertNotIn(identity, json.dumps([packet, history]))
                    self.assertNotIn("library.look", json.dumps(history))

    def test_empty_library_finishes_without_request(self):
        self.exercise(())

    def test_single_creature_has_no_graveyard_alternative(self):
        self.exercise((CREATURE,), 0)

    def test_single_instant_cannot_turn_face_up(self):
        self.exercise((NONCREATURE,), 0)

    def test_pair_manifests_creature_and_bins_instant(self):
        self.exercise((NONCREATURE, CREATURE), 1)

    def test_pair_manifests_instant_and_bins_creature(self):
        self.exercise((NONCREATURE, CREATURE), 0)
