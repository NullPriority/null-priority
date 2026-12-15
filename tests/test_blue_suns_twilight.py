"""Blue Sun uses one announced X for its creature target and copy threshold."""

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
from quorune.rules.announced_x_control_copy import announced_target_schema, control_then_copy_effect
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


SOURCE = "Blue Sun's Twilight"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class BlueSunsTwilightTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "blue-sun-twilight.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/blue-suns-twilight-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SOURCE, [DeckEntry(COMMANDER, 1, "commander"),
                                             DeckEntry(FILLER, 30)], [COMMANDER])

    def test_blue_sun_announces_one_x_and_copies_only_the_revalidated_original_at_five(self):
        for x, stale in ((4, False), (5, False), (5, True)):
            with self.subTest(x=x, stale=stale):
                game = self.session(7173730 + x + 10 * stale)
                spell = self.add(game.engine, SOURCE, zone="hand", ref="blue-sun-spell")
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="blue-sun-target")
                larger = self.add(game.engine, "Air Elemental", seat="C", ref="blue-sun-larger")
                removal = self.add(game.engine, "Murder", seat="B", zone="hand", ref="blue-sun-removal")
                target.counters["+1/+1"] = 1
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 8, "U": 2})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(game)
                self.priority(game, "A")
                action = self.action(game, "A", spell)
                command = {"action_id": action["id"], "x": x, "targets": [target.ref], "pay": "auto"}
                if x < 5:
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {**command, "targets": [larger.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(x, game.state.stack[-1].x_value)
                if stale:
                    self.cast_for(game, "B", removal, [target.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                current = game.state.cards[target.object_id]
                tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                if stale:
                    self.assertEqual("graveyard", current.zone)
                    self.assertFalse(tokens)
                else:
                    self.assertEqual(("battlefield", "A", "B"), (current.zone, current.controller, current.owner))
                    self.assertEqual(1, current.counters["+1/+1"])
                    self.assertEqual(1 if x == 5 else 0, len(tokens))
                    if tokens:
                        token, = tokens
                        self.assertEqual(("A", "A"), (token.controller, token.owner))
                        self.assertNotIn("+1/+1", token.counters)
                        self.assertEqual((2, 2), tuple(game.engine._numeric_stat(token.object_id, stat)
                                                      for stat in ("power", "toughness")))
                self.replay(game, load=True)

    def test_blue_sun_requires_the_exact_announced_x_target_and_copy_branch(self):
        import _quorune_rules_native as native

        card = self.db.lookup(SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, = ir.faces[0].nodes
        self.assertEqual(announced_target_schema(), spell.target_schema)
        self.assertEqual((control_then_copy_effect(),), spell.effects)
        compiler = native.OutcomeTemplates

        class WithdrawControlCopy:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def announced_x_control_copy_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawControlCopy()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
