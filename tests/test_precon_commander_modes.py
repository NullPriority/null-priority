"""Commander modal regressions. Exercise cast authorization before resolving the selected mode."""
import unittest
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from pathlib import Path


class PreconModeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.db.close()
        path = Path(cls.temporary.name) / "precon-modes.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "inherited-rule-composition-cards.json",
            "precons-finish-cards.json")], path)
        cls.db = CardDatabase(path)

    def play(self, name, *, creature_zone=None, move=False, recipient=False, x=None, first=False):
        game = self.session(5764131)
        spell = self.add(game.engine, name, zone="hand")
        creature = None
        if creature_zone:
            creature = self.add(game.engine, "Generic Bound Body", zone=creature_zone)
            if creature_zone == "battlefield":
                creature.counters["charge"] = 2
        if move:
            other = self.add(game.engine, "Generic Bound Mentor", zone="battlefield")
            creature.counters["shield"] = 1
        self.assert_closed(game, spell)
        self.prepare(game, mana={"U": 1, "B": 1, "R": 2, "G": 1, "C": 6})
        self.checkpoint(game)
        self.priority(game, "A")
        offer = self.action(game, "A", spell)
        targets = ["B"] if recipient else [creature.ref] if creature else []
        action = dict(action_id=offer["id"], pay="auto", targets=targets, modes=["mode_2"])
        if first:
            action.update(modes=["mode_1"], targets=[] if x is not None else targets)
        if move:
            action.update(modes=["mode_1"], targets=[creature.ref, other.ref])
            start = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {**action, "targets": [creature.ref] * 2}).ok)
            self.assertEqual(start, authoritative_state_hash(game.state))
        if x is not None:
            action["x"] = x
        before = authoritative_state_hash(game.state)
        if x == 0 or first and recipient:
            self.assertFalse(game.act("pilot:A", {**action, "targets": ["A"]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.act("pilot:A", {**action, "modes": ["mode_1", "mode_2"]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        seat = "B" if recipient else "A"
        library = len(game.state.players[seat].zones["library"])
        result = game.act("pilot:A", action)
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        if move:
            moved = game.state.cards[other.object_id].counters
            self.assertEqual((2, 1), (moved.get("charge"), moved.get("shield")))
        return game, game.state.cards[creature.object_id] if creature else None, (
            library - len(game.state.players[seat].zones["library"]))

    def test_klauth_zero(self):
        game, _, _ = self.play("Klauth's Will", x=0)
        self.assertFalse(game.state.stack)

    def test_nexus_removed_count(self):
        _, creature, drawn = self.play("Nexus Mentality", creature_zone="battlefield")
        self.assertEqual((0, 2), (creature.counters.get("charge", 0), drawn))

    def test_abzan_return(self):
        _, creature, _ = self.play("Will of the Abzan", creature_zone="graveyard")
        self.assertEqual("battlefield", creature.zone)

    def test_temur_controller_max(self):
        _, _, drawn = self.play("Will of the Temur", creature_zone="battlefield", recipient=True)
        self.assertEqual(1, drawn)

    def test_nexus_transfer(self):
        _, donor, drawn = self.play("Nexus Mentality", creature_zone="battlefield", move=True)
        self.assertFalse(donor.counters)
        self.assertEqual(0, drawn)

    def test_nexus_withdrawal(self):
        self.assert_requires_capability("6bdbe36f-b46d-4746-baf2-04f0977bb532",
                                        "counter.producer.controlled_nonland_modes")

    def test_commander_withdrawal(self):
        for oracle_id in ("1ae29791-aa7c-4050-bf72-dd0f739b11b8", "639926c1-c4b4-4a49-b125-0e1b584c5bb8",
                          "6bdbe36f-b46d-4746-baf2-04f0977bb532", "ebe1448e-21c5-4b73-8296-03d3e5097c50"):
            with self.subTest(oracle_id=oracle_id):
                self.assert_shared_capability_required(oracle_id, "choice.modal.commander_cast_both")

    def test_nexus_role_mutation(self):
        from quorune.semantic_choices.controlled_counter_action import MOVE, DRAW, leaf
        for text in (MOVE, DRAW):
            self.assertIsNotNone(leaf(text))
            self.assertIsNone(leaf(text.replace("nonland ", "", 1)))
            self.assertIsNone(leaf(text.replace("you control", "an opponent controls", 1)))

    def test_stolen_commander_both(self):
        for name in ("Nexus Mentality", "Will of the Temur", "Will of the Abzan", "Klauth's Will"):
            with self.subTest(name=name):
                game = self.session(5764132)
                commander = next(c for c in game.state.cards.values() if c.is_commander and c.owner == "B")
                game.engine.move_card(commander.object_id, "battlefield", controller="A", log=False)
                spell = self.add(game.engine, name, zone="hand")
                body = self.add(game.engine, "Generic Bound Body",
                                zone="graveyard" if name == "Will of the Abzan" else "battlefield")
                relic = self.add(game.engine, "Generic Bound Mentor", zone="battlefield")
                if name == "Nexus Mentality":
                    body.counters["charge"] = 2
                self.prepare(game, mana={"U": 1, "B": 1, "R": 2, "G": 1, "C": 6})
                self.checkpoint(game)
                self.priority(game, "A")
                offer = self.action(game, "A", spell)
                self.assertEqual(2, offer["target_schema"]["max_modes"])
                targets = {"Nexus Mentality": [body.ref, relic.ref, relic.ref],
                           "Will of the Temur": [body.ref, "B"],
                           "Will of the Abzan": [{"group": "mode_1:opponents", "ref": "B"},
                                                 {"group": "mode_2_target_1", "ref": body.ref}],
                           "Klauth's Will": [relic.ref]}[name]
                action = dict(action_id=offer["id"], pay="auto", modes=["mode_1", "mode_2"], targets=targets)
                if name == "Klauth's Will":
                    action["x"] = 1
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**action, "modes": ["mode_2", "mode_2"]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                if name == "Klauth's Will":
                    self.assertFalse(game.act("pilot:A", {**action, "x": 0}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                cast = game.act("pilot:A", action)
                self.assertTrue(cast.ok, cast.summary)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                if name == "Klauth's Will":
                    self.assertEqual("graveyard", game.state.cards[relic.object_id].zone)
                    self.assertEqual(1, game.state.cards[body.object_id].marked_damage)
                elif name == "Will of the Abzan":
                    self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
                    self.assertEqual(37, game.state.players["B"].life)
                elif name == "Nexus Mentality":
                    self.assertFalse(game.state.cards[relic.object_id].counters)
                    self.assertFalse(game.state.cards[body.object_id].counters)
                else:
                    self.assertTrue(any(c.is_token for c in game.state.cards.values()))
                self.replay(game, load=True)

    def test_klauth_modal_branch_validation(self):
        from quorune.compiler.modal_templates import FIXED_NONREPEATING_MODAL_MECHANIC
        from quorune.rules.commander_mode_pairs import x_schema
        from quorune.rules.modal_capability_shapes import fixed_nonrepeating_modal_branches
        schema = x_schema()
        mechanics = {FIXED_NONREPEATING_MODAL_MECHANIC}
        for mode in schema["modes"].values():
            mechanics.update(mode["mechanics"])
        args = dict(effects=(), target_schema=schema, mechanic_ids=mechanics)
        damage, destroy = fixed_nonrepeating_modal_branches(**args)
        self.assertIsNone(damage.target_schema)
        self.assertEqual(0, destroy.target_schema["groups"][0]["up_to"])
        group = schema["modes"]["mode_2"]["groups"][0]
        group["count_parameter"]["selection"] = "exact"
        self.assertIsNone(fixed_nonrepeating_modal_branches(**args))

    def test_klauth_announced_bounds(self):
        from quorune.rules.commander_mode_pairs import x_schema
        from quorune.rules.announced_x_modal import bind_announced_x_modal_targets
        schema = x_schema()
        for x in (0, 1, 4):
            bound = bind_announced_x_modal_targets(schema, x)
            self.assertEqual(x, bound["modes"]["mode_2"]["groups"][0]["up_to"])
        schema["modes"]["mode_2"]["groups"][0]["count_parameter"]["selection"] = "exact"
        with self.assertRaises(ValueError):
            bind_announced_x_modal_targets(schema, 2)

    def test_klauth_ground(self):
        _, creature, _ = self.play("Klauth's Will", creature_zone="battlefield", x=2, first=True)
        self.assertEqual(2, creature.marked_damage)

    def test_abzan_opponent_without_creature(self):
        game, _, _ = self.play("Will of the Abzan", recipient=True, first=True)
        self.assertEqual(37, game.state.players["B"].life)
        self.assertEqual(40, game.state.players["A"].life)

    def test_temur_dragon(self):
        game, _, _ = self.play("Will of the Temur", creature_zone="battlefield", first=True)
        tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(1, len(tokens))
        data = game.engine._effective_card_data(tokens[0])
        self.assertIn("Dragon", data["type_line"])
        self.assertIn("Flying", data["keywords"])
        self.assertEqual(("4", "4"), (str(data["power"]), str(data["toughness"])))

    def test_pair_qualifiers(self):
        from quorune.rules.commander_mode_pairs import COPY, SAC, leaf
        self.assertIsNone(leaf(COPY.replace("4/4", "5/5")))
        self.assertIsNone(leaf(SAC.replace("opponents", "players")))
