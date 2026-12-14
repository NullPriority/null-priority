"""Four-player tests for controller experience, death counters and artifact activations."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.manifest import is_manifested
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CounterActivationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        db = Path(cls.temporary.name) / "triggers.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/public-damage-links.json",
                                ROOT / "tests/fixtures/counter-and-activation-triggers.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Triggers", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                              DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_linked_graveyard_choice_checks_land_and_spell_types(self):
        for card_name in ("Forest", "Grizzly Bears"):
            with self.subTest(card=card_name):
                game = self.session(12719)
                source = self.add(game.engine, "Cemetery Gatekeeper", zone="hand")
                selected = self.add(game.engine, card_name, seat="B", zone="graveyard", ref="linked-card")
                self.add(game.engine, "Murder", seat="C", zone="graveyard")
                land = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="played-plains")
                spell = self.add(game.engine, "Generic Bound Body", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"R": 3, "W": 4})
                self.checkpoint(game)
                self.cast(game, "A", source)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                command = {"action_id": "choose", "objects": [selected.ref]}
                self.assertFalse(game.act("pilot:B", command).ok)
                response = game.act("pilot:A", command)
                self.assertTrue(response.ok, response.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards[selected.object_id].zone)
                before = game.state.players["A"].life
                result = game.act("pilot:A", {"action_id": f"play-land:{land.ref}"})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before - (2 if card_name == "Forest" else 0), game.state.players["A"].life)
                self.cast(game, "A", spell)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before - 2, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_combat_requires_another_controlled_creature(self):
        game = self.session(12713)
        source = self.add(game.engine, "Ezuri, Claw of Progress")
        other = self.add(game.engine, "Grizzly Bears", zone="hand")
        enemy = self.add(game.engine, "Generic Bound Body", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, mana={"G": 1, "C": 1})
        self.checkpoint(game)
        self.cast(game, "A", other)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.players["A"].counters["experience"])
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
        for illegal in (source, enemy):
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [illegal.ref]}).ok)
        self.target(game, "A", [other.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[other.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_attack_optional_draw_discards_only_when_accepted(self):
        for accept in (True, False):
            with self.subTest(accept=accept):
                game = self.session(12714 + int(accept))
                source = self.add(game.engine, "Katara, Waterbending Master")
                self.assert_closed(game, source)
                self.prepare(game)
                game.state.players["A"].counters["experience"] = 3
                self.checkpoint(game)
                self.attack(game, [(source, "B")])
                before = len(game.state.players["A"].zones["hand"])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                result = game.act("pilot:A", {"action_id": "choose", "choice": "apply" if accept else "decline"})
                self.assertTrue(result.ok, result.summary)
                if accept:
                    self.assertEqual("choice.apnap", self.resolve(game).kind)
                    self.assertEqual(before + 3, len(game.state.players["A"].zones["hand"]))
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                    result = game.act("pilot:A", {"action_id": "choose", "cards": options[:1]})
                    self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + (2 if accept else 0), len(game.state.players["A"].zones["hand"]))
                self.replay(game, load=True)

    def test_manifest_all_departing_counters(self):
        game = self.session(12717)
        source = self.add(game.engine, "Omarthis, Ghostfire Initiate")
        source.counters.update({"+1/+1": 2, "charge": 1})
        murder = self.add(game.engine, "Murder", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"B": 3})
        self.checkpoint(game)
        self.cast(game, "A", murder, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(3, game.state.stack[-1].context["death_counter_total"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        manifested = [card for card in game.state.cards.values() if is_manifested(card)]
        self.assertEqual(3, len(manifested))
        self.assertTrue(all(card.controller == "A" and card.zone == "battlefield" for card in manifested))
        self.replay(game, load=True)

    def test_opponent_artifact_mana_and_nonmana(self):
        game = self.session(12718)
        source = self.add(game.engine, "Avalanche of Sector 7", seat="B")
        self.add(game.engine, "Sol Ring")
        tome = self.add(game.engine, "Jayemdae Tome")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [action for action in actions if action["id"].startswith(f"activate:{tome.ref}:")]
        life = game.state.players["A"].life
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("trigger.order", self.resolve(game).kind)
        triggers = game.packet("pilot:B", full=True)["decision"]["ctx"]["triggers"]
        self.assertEqual(2, len(triggers))
        ordered = game.act("pilot:B", {"action_id": "order", "triggers": [row["id"] for row in triggers]})
        self.assertTrue(ordered.ok, ordered.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 2, game.state.players["A"].life)
        self.replay(game, load=True)
