"""Wild Ricochet first retargets the original and then retargets its separate copy."""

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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.stack_target_change_model import optional_instant_sorcery_retarget_and_copy
from scripts.build_test_database import build_fixture_database


RICOCHET = "Wild Ricochet"
COMMANDER = "Isamaru, Hound of Konda"


class WildRicochetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER},
            "fixed-stack-spell-copy-cards.json": {"Shock"},
        }
        files = [ROOT / "tests/fixtures/wild-ricochet-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "wild-ricochet.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(RICOCHET, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_ricochet_keeps_the_two_target_choices_and_their_controllers_distinct(self):
        for change_original in (False, True):
            with self.subTest(change_original=change_original):
                game = self.session(6133442 + change_original)
                ricochet = self.add(game.engine, RICOCHET, zone="hand", ref="ricochet-caster-spell")
                shock = self.add(game.engine, "Shock", seat="B", zone="hand", ref="ricochet-opponent-original")
                self.assert_closed(game, ricochet)
                self.prepare(game, mana={"C": 2, "R": 2})
                game.state.players["B"].mana_pool["R"] = 1
                self.checkpoint(game)
                life = {seat: game.state.players[seat].life for seat in "BCD"}
                self.cast_for(game, "B", shock, ["D"])
                original, = (item for item in game.state.stack if item.card_object_id == shock.object_id)
                self.cast_for(game, "A", ricochet, [original.ref])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                first = {"action_id": "choose"}
                if change_original:
                    first["targets"] = ["C"]
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", first).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", first)
                self.assertTrue(result.ok, result.summary)
                current = next(item for item in game.state.stack if item.ref == original.ref)
                original_seat = "C" if change_original else "D"
                self.assertEqual(("B", [original_seat]), (current.controller, current.targets))
                self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "targets": ["B"]})
                self.assertTrue(result.ok, result.summary)
                copied, = (item for item in game.state.stack if item.kind == "spell_copy")
                self.assertEqual(("A", ["B"]), (copied.controller, copied.targets))
                self.settle(game)
                self.assertEqual({seat: total - (2 if seat in {"B", original_seat} else 0)
                                  for seat, total in life.items()},
                                 {seat: game.state.players[seat].life for seat in "BCD"})
                self.replay(game, load=True)

    def test_ricochet_requires_the_same_legal_instant_or_sorcery_across_both_instructions(self):
        import _quorune_rules_native as native

        card = self.db.lookup(RICOCHET, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        effects, target_schema, _mechanics = optional_instant_sorcery_retarget_and_copy()
        self.assertEqual((effects, target_schema), (node.effects, node.target_schema))
        compiler = native.OutcomeTemplates

        class WithdrawRicochet:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def instant_sorcery_retarget_and_copy_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawRicochet()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
