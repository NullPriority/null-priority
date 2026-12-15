"""One committed destruction batch charges current controllers in one life batch."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.destruction_result_model import DestructionFollowup
from scripts.build_test_database import build_fixture_database


TEMPEST = "Deadly Tempest"
COMMANDER = "Isamaru, Hound of Konda"


class DeadlyTempestTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER, "Grizzly Bears"},
            "announced-destruction-controller-tokens-cards.json": {"Darksteel Myr"},
        }
        files = [ROOT / "tests/fixtures/deadly-tempest-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "deadly-tempest.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(TEMPEST, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_tempest_counts_destroyed_objects_by_previous_controller_in_one_life_batch(self):
        game = self.session(7743245)
        source = self.add(game.engine, TEMPEST, zone="hand", ref="tempest-spell")
        own = self.add(game.engine, "Grizzly Bears", ref="tempest-own-creature")
        opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="tempest-opponent-creature")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="tempest-borrowed-creature")
        stable = self.add(game.engine, "Darksteel Myr", seat="C", ref="tempest-indestructible-creature")
        shielded = self.add(game.engine, "Grizzly Bears", seat="D", ref="tempest-shielded-creature")
        game.engine.move_card(borrowed.object_id, "battlefield", controller="B", reason="Fixture borrowed creature")
        shielded.counters["shield"] = 1
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4, "B": 2})
        self.checkpoint(game)
        life = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.cast_for(game, "A", source)
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual({"A": life["A"] - 1, "B": life["B"] - 2, "C": life["C"], "D": life["D"]},
                         {seat: game.state.players[seat].life for seat in "ABCD"})
        for card in (own, opponent, borrowed):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual("D", game.state.cards[borrowed.object_id].owner)
        for card in (stable, shielded):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.assertEqual(0, game.state.cards[shielded.object_id].counters.get("shield", 0))
        event, = (event for event in game.state.events if event.code == "effect.life"
                  and event.details.get("requested_deltas") == {"A": -1, "B": -2})
        self.assertEqual({"A", "B"}, set(event.details["players"]))
        self.replay(game, load=True)

    def test_tempest_withdrawal_and_malformed_destruction_scope_fail_closed(self):
        import _quorune_rules_native as native

        card = self.db.lookup(TEMPEST, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        effect, = ir.faces[0].nodes[0].effects
        scope = DestructionFollowup.from_destruction_effect(effect)
        self.assertTrue(scope.uses_controller_life_loss)
        with self.assertRaises(ValueError):
            DestructionFollowup.from_destruction_effect({**effect, "regeneration_prohibited": True})
        native_compiler = native.DestructionCompiler

        class WithdrawDestructionLoss:
            def __getattr__(self, name):
                return getattr(native_compiler, name)

            def creature_destruction_controller_life_loss_text(self, _):
                return False

        with patch.object(native, "DestructionCompiler", WithdrawDestructionLoss()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
