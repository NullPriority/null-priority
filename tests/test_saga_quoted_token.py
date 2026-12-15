"""The printed Saga's final chapter carries a copiable attack ability."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.saga_progression import dispatch_saga_chapters
from quorune.trigger_processing import enqueue_trigger_batch
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class SagaQuotedTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "quoted-saga-token.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures" / name for name in (
                "bound-effect-program-cards.json", "coming-of-galactus-pinned-cards.json",
                "summon-fat-chocobo-cards.json",
            )], path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Saga quoted token",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"])

    def test_original_galactus_last_chapter_creates_its_copiable_land_attack_and_replays(self):
        game = self.session(7144041)
        source = self.add(game.engine, "The Coming of Galactus", ref="native-galactus-saga")
        own = self.add(game.engine, "Generic Bound Plains", ref="native-galactus-own-land")
        opponent = self.add(game.engine, "Generic Bound Plains", seat="B", ref="native-galactus-opposing-land")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={})
        source.counters["lore"] = 4
        chapters = []
        dispatch_saga_chapters(game.engine, source, previous_lore=3, trigger_batch=chapters)
        self.assertEqual(1, len(chapters))
        enqueue_trigger_batch(game.engine, chapters)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.priority_passes = []
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)

        self.assertIsNone(self.resolve(game))
        token, = [card for card in game.state.cards.values() if card.is_token and card.printed_name == "Galactus"]
        effective = game.engine._effective_card_data(token)
        self.assertEqual((16, 16), (int(effective["power"]), int(effective["toughness"])))
        self.assertTrue({"flying", "trample"} <= {word.casefold() for word in effective["keywords"]})
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

        token.acquired_control_turn_count = -1
        self.checkpoint(game)
        self.attack(game, ((token, "B"),))
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        choices, = [row for row in game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                    if row["id"] == "choose"]
        self.assertTrue({own.ref, opponent.ref} <= set(choices["target_schema"]["legal_refs"]))
        self.assertNotIn(token.ref, choices["target_schema"]["legal_refs"])
        self.target(game, "A", (opponent.ref,))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[opponent.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[own.object_id].zone)
        self.replay(game, load=True)

    def test_printed_named_chapter_creates_a_token_that_gains_power_from_an_actual_land(self):
        game = self.session(38010011)
        saga = self.add(game.engine, "Summon: Fat Chocobo", zone="hand")
        land = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="wark-land")
        bystander = self.add(game.engine, "Generic Bound Commander", ref="wark-bystander")
        self.assert_closed(game, saga)
        self.prepare(game, mana={"G": 5})
        self.checkpoint(game)
        self.cast(game, "A", saga)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[saga.object_id].counters["lore"])
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual((2, 2), tuple(game.engine._numeric_stat(token.object_id, stat)
                                       for stat in ("power", "toughness")))

        self.priority(game, "A")
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        land_offer = next(row for row in offers if row.get("card") == land.ref and row.get("kind") != "cast")
        acted = game.act("pilot:A", {"action_id": land_offer["id"]})
        self.assertTrue(acted.ok, acted.summary)
        self.assertEqual(1, self.trigger_count(game, token))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 2), tuple(game.engine._numeric_stat(token.object_id, stat)
                                       for stat in ("power", "toughness")))
        self.assertEqual(2, game.engine._numeric_stat(bystander.object_id, "power"))
        self.replay(game, load=True)

    def test_printed_named_chapter_keeps_its_typed_recurring_token_ability(self):
        record = self.db.lookup("Summon: Fat Chocobo", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                chapter, = (node for node in ir.faces[0].nodes if node.event == "saga.chapter.1")
                token_effect, = chapter.effects
                self.assertEqual("create_token", token_effect["op"])
                self.assertIn("ability_fragments", token_effect["characteristics"])
                with patch("quorune.compiler.saga_chapter_grants.without_ability_word_label", side_effect=lambda line: line):
                    mutant = compile_oracle_card(record, **options)
                self.assertTrue(any("Wark" in residual.text for residual in mutant.material_residuals))

    def test_removed_saga_token_carrier_leaves_the_original_last_chapter_unresolved(self):
        record = self.db.lookup("The Coming of Galactus", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(record, **options).status)
        with patch("quorune.compiler.saga_chapter_grants._saga_token_chapter_plan", return_value=None):
            damaged = compile_oracle_card(record, **options)
        self.assertEqual(1, len(damaged.material_residuals))
        self.assertIn("Whenever Galactus attacks", damaged.material_residuals[0].text)
