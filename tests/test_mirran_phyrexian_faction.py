"""Normal choice, branch targeting, ordered discard, and replay for Mirrodin Besieged."""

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
from scripts.build_test_database import build_fixture_database


class MirranPhyrexianFactionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db_path = Path(cls.temporary.name) / "mirran-phyrexian.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "mirran-phyrexian-faction-cards.json"], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Mirran or Phyrexian", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def enter(self, game, source, branch):
        self.assert_closed(game, source)
        self.cast_for(game, "A", source)
        decision = self.resolve(game)
        self.assertEqual("replacement.order", decision.kind)
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        offered = {row["id"].rsplit(":", 1)[-1]: row["id"] for row in context["options"]}
        self.assertEqual({"Mirran", "Phyrexian"}, set(offered))
        result = game.act("pilot:A", {"action_id": "choose", "choices": {"replacement": offered[branch]}})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        self.assertEqual(branch, game.state.cards[source.object_id].annotations["chosen_faction"])

    def test_phyrexian_announces_the_target_before_drawing_and_counts_the_discarded_artifact(self):
        # 603.3d/608.2b: choose a legal opponent before resolution. Under
        # 608.2c/h, the discard can satisfy the subsequent artifact count.
        game = self.session(61127510)
        source = self.add(game.engine, "Mirrodin Besieged", zone="hand")
        discard = self.add(game.engine, "Kefnet's Monument", zone="hand", ref="mirrodin-private-discard")
        for index in range(14):
            self.add(game.engine, "Kefnet's Monument", zone="graveyard", ref=f"mirrodin-artifact-{index}")
        self.prepare(game, mana={"C": 4, "U": 1})
        self.checkpoint(game)
        self.enter(game, source, "Phyrexian")
        self.target(game, "A", ["C"])
        decision = self.resolve(game)
        self.assertEqual("choice.apnap", decision.kind)
        self.assertTrue(game.state.players["C"].in_game)
        self.assertNotIn(discard.ref, json.dumps(game.packet("pilot:B", full=True)))
        before = authoritative_state_hash(game.state)
        action = {"action_id": "choose", "cards": [discard.ref]}
        self.assertFalse(game.act("pilot:B", action).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", action)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[discard.object_id].zone)
        self.assertFalse(game.state.players["C"].in_game)
        self.assertTrue(game.state.players["B"].in_game)
        self.replay(game, load=True)

    def test_mirran_creates_one_myr_on_the_artifact_cast_and_replays(self):
        game = self.session(61127511)
        source = self.add(game.engine, "Mirrodin Besieged", zone="hand")
        artifact = self.add(game.engine, "Kefnet's Monument", zone="hand")
        for index in range(4):
            self.add(game.engine, "Generic Bound Plains", ref=f"mirrodin-cast-mana-{index}")
        self.prepare(game, mana={"C": 3, "U": 1})
        self.checkpoint(game)
        self.enter(game, source, "Mirran")
        self.cast_for(game, "A", artifact)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        token, = (card for card in game.state.cards.values()
                  if card.zone == "battlefield" and card.is_token)
        self.assertEqual(("Myr Token", "A"), (token.printed_name, token.controller))
        self.replay(game, load=True)

    def test_unsupported_faction_sibling_keeps_the_original_program_open(self):
        record = self.db.lookup("Mirrodin Besieged", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        oracle = compile_oracle_card(record, **options)
        self.assertEqual("exact", oracle.status, oracle.material_residuals)
        mutation = replace(record, oracle_text=record.oracle_text.replace("target opponent", "each opponent"))
        self.assertNotEqual("exact", compile_oracle_card(mutation, **options).status)
