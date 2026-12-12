"""A fixed power-doubling result grants vigilance to its same resolving creature set."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fixed_stat_multipliers import decode_fixed_stat_multiplier
from scripts.build_test_database import build_fixture_database

NAME = "God-Eternal Rhonas"


class GodEternalRhonasTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "doubling-vigilance.sqlite3"
        files = ROOT / "tests" / "fixtures"
        build_fixture_database([files / "god-eternal-rhonas-cards.json", files / "bound-effect-program-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Fixed group power doubling", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_complete_ability_preserves_original_keyword_and_closed_set(self):
        card = self.db.lookup(NAME, fuzzy=False)

        def compile_card(text):
            return compile_oracle_card(replace(card, oracle_text=text),
                                       capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card.oracle_text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = [node for node in ir.faces[0].nodes if any(effect.get("grant_vigilance") for effect in node.effects)]
        self.assertIsNone(node.target_schema)
        effect, = node.effects
        typed, subject, exclude_source = decode_fixed_stat_multiplier(effect)
        self.assertEqual((2, "power", "Vigilance"), (typed.factor, typed.stat.value, typed.granted_keyword))
        self.assertEqual(("battlefield",), subject.zones)
        self.assertEqual(("$controller", ("creature",), True), (subject.controller, subject.types_all, exclude_source))
        for mutated in (
            {**effect, "exclude_source": False},
            {**effect, "grant_trample": True},
            {**effect, "factor": 3},
            {**effect, "stat": "toughness"},
        ):
            with self.assertRaises(ValueError):
                decode_fixed_stat_multiplier(mutated)
        for changed in (
            card.oracle_text.replace("each other creature", "each creature"),
            card.oracle_text.replace("gain vigilance", "gain flying"),
        ):
            self.assertNotEqual("exact", compile_card(changed).status)
        inherited = compile_card(card.oracle_text.replace(" Those creatures gain vigilance until end of turn.", ""))
        self.assertEqual("exact", inherited.status, inherited.material_residuals)

    def test_actual_entry_locks_its_recipients_and_signed_powers_and_replays(self):
        game = self.session(519061)
        source = self.add(game.engine, NAME, zone="hand")
        positive = self.add(game.engine, "Generic Bound Mentor", ref="positive-power")
        zero = self.add(game.engine, "Generic Bound Mentor", ref="zero-power")
        negative = self.add(game.engine, "Generic Bound Mentor", ref="negative-power")
        foreign = self.add(game.engine, "Generic Bound Mentor", ref="foreign-creature", seat="B")
        late = self.add(game.engine, "Generic Bound Mentor", ref="late-creature", zone="hand")
        zero.counters["-1/-1"] = 2
        negative.counters["-1/-1"] = 3
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 5, "G": 2})
        self.checkpoint(game)

        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", late)
        self.assertIsNone(self.resolve(game))
        for card, power, vigilance in (
            (source, 5, False), (positive, 4, True), (zero, 0, True),
            (negative, -2, True), (foreign, 2, False), (late, 2, False),
        ):
            current = game.state.cards[card.object_id]
            self.assertEqual(power, game.engine._numeric_stat(current.object_id, "power"), card.ref)
            self.assertEqual(vigilance, "vigilance" in game.engine._combat_keywords(current), card.ref)
        self.replay(game, load=True)
