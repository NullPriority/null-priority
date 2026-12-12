from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.lesser_mana_value_death_return import CAPABILITY, PREDICATE
from scripts.build_test_database import build_fixture_database


class LesserManaValueDeathReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "lesser-mana-value-death-return.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/lesser-mana-value-death-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Lesser mana value from the exact death", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_original_keeps_the_flying_death_and_lesser_target(self):
        record = self.db.lookup("Jackdaw Savior", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "permanent.graveyard")
                self.assertIn(CAPABILITY, trigger.capability_dependencies)
                self.assertEqual(PREDICATE, trigger.target_schema["predicate"])
                self.assertEqual(1, trigger.target_schema["count"])
                with patch("quorune.native_rules.native.native_source_or_flying_death_lesser_mana_value_text",
                           return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_source_or_owned_flyer_death_offers_only_lesser_owned_creatures(self):
        for index, mode in enumerate(("source", "flyer", "foreign", "ground")):
            with self.subTest(mode=mode):
                game = self.session(37860010 + index)
                source = self.add(game.engine, "Jackdaw Savior")
                victim = source if mode == "source" else self.add(
                    game.engine, "Grizzly Bears" if mode == "ground" else "Wind Drake",
                    seat="C" if mode == "foreign" else "A", ref="jackdaw-death",
                )
                card = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="jackdaw-lower")
                same_value = self.add(game.engine, "Skyscanner", zone="graveyard", ref="jackdaw-equal")
                foreign = self.add(game.engine, "Grizzly Bears", seat="D", zone="graveyard", ref="jackdaw-wrong-owner")
                bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game)
                game.state.players["B"].mana_pool["R"] = 1
                self.checkpoint(game)

                self.cast_for(game, "B", bolt, [victim.ref])
                decision = self.resolve(game)
                if mode in {"ground", "foreign"}:
                    self.assertIsNone(decision)
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                else:
                    self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
                    before = authoritative_state_hash(game.state)
                    for illegal in (victim.ref, same_value.ref, foreign.ref):
                        command = {"action_id": "choose", "targets": [illegal]}
                        self.assertFalse(game.act("pilot:A", command).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    self.target(game, "A", [card.ref])
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                    self.assertFalse(game.state.cards[card.object_id].tapped)
                self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                self.replay(game, load=True)
