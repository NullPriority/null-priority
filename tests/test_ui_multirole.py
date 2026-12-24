"""NP-FX-002. Public type choices through authenticated service commands."""

from contextlib import ExitStack
import json
from pathlib import Path
import unittest

from common import ROOT
import test_keep_permanents_by_type as native
from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.carddb import CardDatabase
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


def build_roles_scene(stack, *, foreign=False):
    class Scene(native.KeepPermanentsByTypeTests):
        """Isolate the registered programs and temporary database per room."""

    Scene.setUpClass()
    stack.callback(Scene.tearDownClass)
    scene = Scene()
    if foreign:
        path = Path(scene.temporary.name) / "hexproof.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "keep-permanents-by-type-cards.json", "blight-cards.json",
        )], path)
        scene.db = CardDatabase(path)
        stack.callback(scene.db.close)
    game = scene.session(76301509)
    seat = "B" if foreign else "A"
    spell = scene.add(game.engine, "Tragic Arrogance" if foreign else "Cataclysm", zone="hand", ref="A91")
    scene.add(game.engine, "Darksteel Myr", seat=seat, ref=seat + "92")
    creature = scene.add(game.engine, "Gladecover Scout" if foreign else "Grizzly Bears", seat=seat, ref=seat + "93")
    scene.add(game.engine, "Omen of the Sea" if foreign else "Forest", seat=seat, ref=seat + "94")
    scene.add(game.engine, "Plains", zone="hand", ref="hidden-role-neighbor")
    scene.start(game, spell, mana={"C": 3 if foreign else 2, "W": 2})
    scene.resolve(game)
    if foreign:
        scene.assertIn("hexproof", game.engine._combat_keywords(game.state.cards[creature.object_id]))
    return game


class MultiRoleServiceTests(unittest.TestCase):
    def exercise(self, *, foreign, repeat):
        stack = self.enterContext(ExitStack())
        game = build_roles_scene(stack, foreign=foreign)
        service = GameService(game)
        seat = "B" if foreign else "A"
        myr, other, last = [seat + suffix for suffix in ("92", "93", "94")]
        previous = []
        for role, options, selected in (
            ("artifact", [myr], myr),
            ("creature", [myr, other], myr if repeat else other),
            ("enchantment" if foreign else "land", [last], last),
        ):
            self.assertFalse(game.state.stack[-1].targets)
            packet = service.observe("pilot:A", full=True)
            decision = packet["decision"]
            ctx = decision["ctx"]
            self.assertEqual((seat, role, previous), (ctx["affected"], ctx["category"], ctx["prior_public_choices"]))
            self.assertIn("Choose one " + role, ctx["prompt"])
            action, = decision["legal_actions"]
            field, = action["form"]["fields"]
            self.assertEqual(("cards", "refs", 1, 1),
                             (field["name"], field["control"], field["minimum"], field["maximum"]))
            self.assertCountEqual(options, [row["value"] for row in field["options"]])
            for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                observation = service.observe(viewer, full=True)
                self.assertIsNone(observation["decision"])
                self.assertNotIn("hidden-role-neighbor", json.dumps(observation))

            def submit(label, principal, cards):
                command = CommandEnvelope.from_mapping({
                    "protocol_version": PROTOCOL_VERSION, "game_id": game.state.game_id,
                    "command_id": role + "-" + label, "decision_id": decision["id"],
                    "action_id": action["id"], "capability": decision["cap"],
                    "expected_view_revision": packet["view_revision"], "choices": {"cards": cards},
                })
                return service.command(command, principal=principal)

            before = authoritative_state_hash(game.state)
            for label, principal, cards in (
                ("seat", "pilot:B", [selected]),
                ("wrong", "pilot:A", [myr if selected == last else last]),
                ("twice", "pilot:A", [selected, selected]),
            ):
                self.assertFalse(submit(label, principal, cards).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            receipt = submit("keep", "pilot:A", [selected])
            self.assertTrue(receipt.ok, receipt.summary)
            previous.append({"affected": seat, "category": role, "permanent": selected})

        self.assertFalse(game.state.stack)
        public = service.observe("spectator", full=True)["state"]["players"][seat]
        expected = [myr, last] if repeat else [myr, other, last]
        self.assertCountEqual(expected, [row["id"] for row in public["bf"]])
        self.assertNotIn("hidden-role-neighbor", json.dumps(service.event_page("spectator", limit=200)))

    def test_same_artifact_creature_without_enchantment(self):
        self.exercise(foreign=False, repeat=True)

    def test_distinct_choices_include_opposing_hexproof_creature(self):
        self.exercise(foreign=True, repeat=False)
