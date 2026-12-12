"""CR 608.2b and the final self-exile clause on a two-role legendary spell."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class TargetedExtraTurnExileTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "turn.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/targeted-extra-turn-exile-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Legendary turn", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_exile_must_be_terminal_and_bound_to_the_printed_source(self):
        card = self.db.lookup("Karn's Temporal Sundering")
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = generated_programs(self.db, card, trust_level="trusted", **opts)
        self.assertEqual("exile", program.destination)
        self.assertEqual(["extra_turn", "return_permanent_targets_to_owner_hand"], [e["op"] for e in program.effects])
        first, second = program.provenance["components"]
        self.assertNotIn("spell-resolution-self-exile", first["coverage"])
        self.assertIn("spell-resolution-self-exile", second["coverage"])
        changed = replace(card, oracle_text=card.oracle_text.replace("Exile " + card.name, "Exile another spell"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)

    def test_turn_bounce_and_exile_depend_on_the_surviving_targets(self):
        for mode in ("both", "omit", "blink", "depart", "none"):
            with self.subTest(mode=mode):
                game = self.session(60839000 + len(mode))
                spell = self.add(game.engine, "Karn's Temporal Sundering", zone="hand")
                self.add(game.engine, "Generic Bound Commander")
                body = self.add(game.engine, "Grizzly Bears", seat="C")
                blink = self.add(game.engine, "Cloudshift", seat="C", zone="hand")
                land = self.add(game.engine, "Plains", seat="C")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"U": 2, "C": 4})
                self.checkpoint(game)
                self.priority(game, "A")
                targets = [{"group": "clause_0", "ref": "B"}]
                command = {"action_id": "cast:" + spell.ref, "pay": "auto"}
                before = authoritative_state_hash(game.state)
                bad = [*targets, {"group": "clause_1", "ref": land.ref}]
                self.assertFalse(game.act("pilot:A", {**command, "targets": bad}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                if mode not in ("omit", "none"):
                    targets.append({"group": "clause_1", "ref": body.ref})
                result = game.act("pilot:A", {**command, "targets": targets})
                self.assertTrue(result.ok, result.summary)
                if mode == "blink":
                    self.cast(game, "C", blink, [body.ref])
                    self.resolve_top(game)
                if mode in ("depart", "none"):
                    self.priority(game, "B")
                    self.assertTrue(game.act("pilot:B", {"action_id": "concede", "confirm_concede": True}).ok)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([] if mode in ("depart", "none") else ["B"],
                                 [turn.player for turn in game.state.extra_turns])
                self.assertEqual("hand" if mode in ("both", "depart") else "battlefield",
                                 game.state.cards[body.object_id].zone)
                self.assertEqual("graveyard" if mode == "none" else "exile", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)
