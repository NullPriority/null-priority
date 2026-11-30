from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.target_source import TARGETING_SOURCE_CONTEXT
from scripts.build_test_database import build_fixture_database


class EarthbendQuestSearchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "earthbend-quest-search.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "earthbend-quest-search-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Earthbend and Landfall", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def verified_command(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def native_landfall(self, seed, *, counters, prevented=False, response=None):
        game = self.session(seed)
        engine = game.engine
        card = self.add(engine, "Earthbender Ascension")
        candidate = self.add(engine, "Generic Bound Body", ref="own-creature")
        self.add(engine, "Generic Bound Body", seat="C", ref="opposing-creature")
        land = self.add(engine, "Generic Bound Plains", zone="hand", ref="landfall-land")
        hidden = self.add(engine, "Unsummon", seat="D", zone="hand", ref="private-landfall-control")
        card.counters["quest"] = counters
        response_card = None
        if prevented:
            self.add(engine, "Solemnity", seat="B")
        if response == "remove":
            response_card = self.add(engine, "Vampire Hexmage", seat="B")
        if response == "destroy":
            response_card = self.add(engine, "Disenchant", seat="B", zone="hand")
            for i in range(2):
                self.add(engine, "Generic Bound Plains", seat="B", ref=f"disenchant-mana-{i}")
        self.prepare(game)
        self.assert_closed(game, card)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        play, = (row["id"] for row in actions if row.get("action") == "play_land" and row.get("card") == land.ref)
        self.verified_command(game, "A", {"action_id": play})
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertNotEqual("semantic.target", game.state.pending_decision.kind)
        self.resolve(game)
        return game, card, candidate, hidden, response_card

    def test_original_earthbend_precedes_private_tapped_land_search_and_landfall(self):
        game = self.session(641101)
        engine = game.engine
        card = self.add(engine, "Earthbender Ascension", zone="hand")
        land = self.add(engine, "Generic Bound Plains", ref="original-earthbend-land")
        hidden = self.add(engine, "Unsummon", seat="D", zone="hand", ref="unrelated-private-card")
        chosen_land_id = game.state.players["A"].zones["library"][0]
        chosen_land_ref = game.state.cards[chosen_land_id].ref
        self.assert_closed(game, card)
        self.prepare(game, mana={"G": 1, "C": 2})
        self.checkpoint(game)
        self.cast(game, "A", card)
        self.resolve_top(game)
        self.target(game, "A", (land.ref,))
        self.resolve(game)
        self.assertEqual(2, game.state.cards[land.object_id].counters["+1/+1"])
        self.assertEqual("library", game.state.cards[chosen_land_id].zone)
        self.assertNotIn(chosen_land_ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertEqual("semantic.search", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self.verified_command(game, "A", {"action_id": "choose", "search_cards": [chosen_land_ref]})
        self.assertEqual(("battlefield", True), (game.state.cards[chosen_land_id].zone, game.state.cards[chosen_land_id].tapped))
        self.resolve(game)
        self.assertEqual(1, game.state.cards[card.object_id].counters["quest"])
        self.replay(game, load=True)

    def test_original_lost_earthbend_target_skips_the_entire_search(self):
        game = self.session(641102)
        engine = game.engine
        card = self.add(engine, "Earthbender Ascension", zone="hand")
        land = self.add(engine, "Generic Bound Plains", ref="stale-earthbend-land")
        removal = self.add(engine, "Generous Gift", seat="B", zone="hand")
        for i in range(3):
            self.add(engine, "Generic Bound Plains", seat="B", ref=f"gift-mana-{i}")
        self.prepare(game, mana={"G": 1, "C": 2})
        self.checkpoint(game)
        self.cast(game, "A", card)
        self.resolve_top(game)
        self.target(game, "A", (land.ref,))
        size = len(game.state.players["A"].zones["library"])
        self.cast(game, "B", removal, (land.ref,))
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertEqual(size, len(game.state.players["A"].zones["library"]))
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.replay(game, load=True)

    def test_quest_source_requires_real_counter_and_threshold_before_target_choice(self):
        for index, (counters, prevented, expected) in enumerate(((2, False, 3), (4, True, 4))):
            with self.subTest(counters=counters, prevented=prevented):
                game, card, _, _, _ = self.native_landfall(641103 + index, counters=counters, prevented=prevented)
                self.assertFalse(game.state.stack)
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertEqual(expected, game.state.cards[card.object_id].counters["quest"])
                self.replay(game, load=True)

    def test_quest_reflexive_rechecks_live_or_final_original_source_count(self):
        for index, response in enumerate((None, "remove", "destroy")):
            with self.subTest(response=response):
                game, card, creature, hidden, responder = self.native_landfall(641110 + index, counters=3, response=response)
                self.assertEqual(4, game.state.cards[card.object_id].counters["quest"])
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                frozen = authoritative_state_hash(game.state)
                illegal = game.act("pilot:A", {"action_id": "choose", "targets": ["opposing-creature"]})
                self.assertFalse(illegal.ok, illegal.summary)
                self.assertEqual(frozen, authoritative_state_hash(game.state))
                self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
                game = self.replay(game, load=True)
                self.target(game, "A", (creature.ref,))
                reflexive = game.state.stack[-1]
                self.assertEqual(card.logical_object_id, reflexive.context[TARGETING_SOURCE_CONTEXT]["logical_object_id"])
                if response == "remove":
                    self.priority(game, "B")
                    options = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    activation, = (option for option in options if option["id"].startswith(f"activate:{responder.ref}:"))
                    self.verified_command(game, "B", {"action_id": activation["id"], "targets": [card.ref], "pay": "auto"})
                if response == "destroy":
                    self.cast(game, "B", responder, (card.ref,))
                self.resolve(game)
                receiver = game.state.cards[creature.object_id]
                self.assertEqual(int(response != "remove"), receiver.counters.get("+1/+1", 0))
                self.assertEqual(response != "remove", "trample" in game.engine._combat_keywords(receiver))
                if response == "destroy":
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.replay(game, load=True)

    def test_original_compiler_requires_earthbend_search_order_and_reflexive_threshold(self):
        card = self.db.lookup("Earthbender Ascension", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **profile).status)
        for before, after in (("battlefield tapped", "battlefield untapped"), ("four or more", "three or more")):
            with self.subTest(edited=before):
                altered = replace(card, oracle_text=card.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(altered, **profile).material_residuals)
