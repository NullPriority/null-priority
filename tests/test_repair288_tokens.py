"""Routed CR 701.7b and 702.116b regressions using existing programs."""
import scenario_protocol_fixture as scenario
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database, read_card_fixture
import test_controlled_artifact_myriad as grants
import test_creature_token_definition_replacement as definitions


class TokenWindowsTests(InheritedNativeFixture, unittest.TestCase):
    actual_source = definitions.OjerTaqNativeTests.actual_source
    create_copies = grants.ControlledArtifactMyriadTests.create_copies
    assert_rejected = grants.ControlledArtifactMyriadTests.assert_rejected

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        sources = [fixtures / "bound-effect-program-cards.json"]
        for key, names in (
            ("fixed-combat-entry-keyword-lifecycle", {"Generic Myriad Adept"}),
            ("legion-loyalty", {"Legion Loyalty"}),
            ("ojer-taq", {"Ojer Taq, Deepest Foundation // Temple of Civilization"}),
            ("static-characteristic-setting", {"Thassa, Deep-Dwelling", "Generic Devotion Blue Artifact",
                                                "Generic Devotion Single Blue Artifact"}),
            ("external-entry-tapped", {"Imposing Sovereign"}),
        ):
            fixture = read_card_fixture(fixtures / (key + "-cards.json"))
            cards = [card for card in fixture["cards"] if card["name"] in names]
            path = folder / (key + ".json")
            path.write_text(json.dumps({**fixture, "cards": cards, "rulings": []}), encoding="utf8")
            sources.append(path)
        db = folder / "windows.sqlite3"
        build_fixture_database(sources, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Token windows", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_creation_before_devotion_entry_after_devotion(self):
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                game = self.session(7010702)
                engine = game.engine
                self.actual_source(game)
                source = self.add(engine, "Thassa, Deep-Dwelling", seat="C")
                sovereign = self.add(engine, "Imposing Sovereign", seat="B")
                for card in (source, sovereign):
                    self.assert_closed(game, card)
                if enabled:
                    self.add(engine, "Generic Devotion Blue Artifact")
                    self.add(engine, "Generic Devotion Single Blue Artifact")
                self.prepare(game, mana={})
                # The source is a noncreature on C's battlefield in both cases.
                self.assertNotIn("creature", engine._type_parts(engine._effective_card_data(source)["type_line"])[0])
                refs = engine.create_token("A", name="", copy_of=source.ref)
                self.assertEqual(3, len(set(refs)))
                copies = [card for card in game.state.cards.values() if card.ref in refs]
                self.assertEqual(3, len(copies))
                self.assertEqual([enabled] * 3, [card.tapped for card in copies])

    def test_printed_and_granted_myriad_independent(self):
        for decline in (True, False):
            with self.subTest(decline=decline):
                game = self.session(70211602)
                attacker = self.add(game.engine, "Generic Myriad Adept")
                attacker.acquired_control_turn_count = -1
                self.add(game.engine, "Legion Loyalty")
                scenario.prepare_checkpoint(self, game, mana={})
                self.attack(game, [(attacker, "B")])
                triggers = [item.ref for item in game.state.stack if item.source_object_id == attacker.object_id]
                self.assertEqual(2, len(set(triggers)))
                destinations = {"myriad:C:0": "C", "myriad:D:0": "D"}
                if decline:
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    action = {"action_id": "choose", "attacking": {"myriad:C": "decline", "myriad:D": "decline"}}
                    self.assert_rejected(game, "C", action)
                    result = game.act("pilot:A", action)
                    self.assertTrue(result.ok, result.summary)
                    self.assertFalse(game.state.delayed_triggers)
                else:
                    self.create_copies(game, destinations)
                game = self.replay(game, load=True)
                self.assertEqual([triggers[0]], [item.ref for item in game.state.stack])
                self.create_copies(game, destinations)
                copies = [card for card in game.state.cards.values()
                          if card.is_token and card.oracle_id == attacker.oracle_id]
                count = 1 if decline else 2
                self.assertEqual(sorted(["C", "D"] * count), sorted(card.attacking for card in copies))
                # CR 702.116a-b: one delayed trigger per resolving Myriad instance exiles its batch.
                self.assertEqual(count, len(game.state.delayed_triggers))
                self.assertEqual(
                    {card.object_id for card in copies},
                    {oid for trigger in game.state.delayed_triggers for oid in trigger.referred_object_ids},
                )
                self.until(game, lambda session: session.state.phase == "postcombat_main")
                self.assertTrue(all(game.state.cards[card.object_id].zone == "outside" for card in copies))
                self.assertFalse(any(trigger.active for trigger in game.state.delayed_triggers))
                self.replay(game, load=True)
