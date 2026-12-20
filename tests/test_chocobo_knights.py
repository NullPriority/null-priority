"""One attack declaration grants double strike to the resolved countered set."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


KNIGHTS = "Chocobo Knights"
COMMANDER = "Isamaru, Hound of Konda"


class ChocoboKnightsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "activation-result-views-cards.json": {"Sol Ring"},
        }
        files = [ROOT / "tests/fixtures/chocobo-knights-cards.json"]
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
        db = folder / "chocobo-knights.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(KNIGHTS, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_knights_grant_double_strike_to_all_current_countered_controlled_creatures(self):
        game = self.session(7893345)
        source = self.add(game.engine, KNIGHTS, ref="knights-observer")
        ordinary = self.add(game.engine, "Grizzly Bears", ref="knights-uncountered-attacker")
        countered = self.add(game.engine, "Grizzly Bears", ref="knights-countered-attacker")
        foreign = self.add(game.engine, "Grizzly Bears", seat="D", ref="knights-foreign-countered-creature")
        artifact = self.add(game.engine, "Sol Ring", ref="knights-countered-noncreature")
        ordinary.acquired_control_turn_count = countered.acquired_control_turn_count = -1
        source.counters["charge"] = 1
        countered.counters["shield"] = 1
        foreign.counters["+1/+1"] = 1
        artifact.counters["charge"] = 1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(ordinary, "B"), (countered, "C")])
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.settle(game)
        for card, expected in ((source, True), (countered, True), (ordinary, False),
                               (foreign, False), (artifact, False)):
            keywords = game.engine._combat_keywords(game.state.cards[card.object_id])
            self.assertEqual(expected, "double strike" in keywords)
        self.replay(game, load=True)

    def test_knights_require_the_countered_creature_group_and_original_keyword(self):
        import _quorune_rules_native as native

        card = self.db.lookup(KNIGHTS, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual("creature.attacks", trigger.event)
        effect, = trigger.effects
        query = ObjectQuerySpec.from_dict(effect["predicate"])
        self.assertEqual(("$controller", ("creature",), PermanentStatePredicateSpec(minimum_total_counter_count=1)),
                         (query.controller, query.types_all, query.state_predicate))
        self.assertEqual(["Double Strike"], effect["keywords"])
        compiler = native.TemporaryInteractionCompiler

        class WithdrawCounteredDoubleStrike:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def countered_creature_double_strike_text(self, _):
                return False

        with patch.object(native, "TemporaryInteractionCompiler", WithdrawCounteredDoubleStrike()):
            fallback = compile_oracle_card(card, **options)
            self.assertEqual("exact", fallback.status, fallback.material_residuals)
            fallback_trigger, = fallback.faces[0].nodes
            self.assertEqual("fixed-typed-effect-public-attack-trigger-v1", fallback_trigger.template_id)
            self.assertEqual((trigger.event, trigger.effects), (fallback_trigger.event, fallback_trigger.effects))
