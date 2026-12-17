"""Authenticated announced-X spell subset and exact exile remainder."""
import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.discover_templates import discover_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_top_exile import announced_spell_subset, validate_fixed_top_exile
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


BODY = ("Exile the top X cards of your library. You may cast instant and sorcery spells with mana value "
        "X or less from among them without paying their mana costs. Then put all cards exiled this way "
        "that weren't cast into your graveyard.")


class AnnouncedSubsetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.temporary = temp
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        cards = [r for r in base["cards"] if r["name"] in {"Generic Bound Commander", "Generic Bound Plains"}]
        source = dict(base["cards"][0], name="Epic Experiment", oracle_id="08bc10fd-8901-4836-ad4d-a867e1bcba77",
                      mana_cost="{X}{U}{R}", cmc=2, type_line="Sorcery", oracle_text=BODY,
                      colors=["U", "R"], color_identity=["U", "R"], keywords=[], power=None, toughness=None)
        cards.append(source)
        for index, (name, kind, value) in enumerate((
                ("At Ceiling", "Sorcery", 4), ("Under Ceiling", "Instant", 1), ("Above Ceiling", "Instant", 5))):
            cards.append(dict(source, name=name, oracle_id=f"00000000-0000-4000-8000-00000099500{index}",
                              type_line=kind, oracle_text="You gain 2 life.", mana_cost=f"{{{value}}}",
                              cmc=value, colors=[], color_identity=[]))
        fixture = Path(temp.name) / "subset.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf8")
        database = fixture.with_suffix(".sqlite3")
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Subset", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_closed_template_and_announced_count(self):
        def compile_text(text, available=True):
            return discover_effect_template(text, source_is_permanent=False, cast_x_available=available)
        self.assertEqual((announced_spell_subset(),), compile_text(BODY)[1])
        self.assertIsNone(compile_text(BODY, False))
        for text in (BODY.replace("or less", "or more"), BODY.replace("instant and ", ""),
                     BODY.replace("graveyard", "hand")):
            self.assertIsNone(compile_text(text))
        for count in (True, -1, "$x"):
            with self.assertRaises(ValueError):
                validate_fixed_top_exile(announced_spell_subset("A", count), resolved=True)

    def test_subset_cast_decline_rollback_and_replay(self):
        game = self.session(985510)
        source = self.add(game.engine, "Epic Experiment", zone="hand")
        unrelated = self.add(game.engine, "Under Ceiling", zone="exile", ref="prior-exile")
        batch = []
        for i, name in enumerate(("Under Ceiling", "At Ceiling", "Generic Bound Plains", "Above Ceiling", "Under Ceiling")):
            card = self.add(game.engine, name, zone="library", ref=f"subset-{i}")
            card.known_to = []
            card.revealed_to = []
            batch.append(card)
        below, exact, land, high, low = batch
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"U": 1, "R": 1, "C": 4})
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": "cast:" + source.ref, "x": 4, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        self.assertEqual({exact.ref, low.ref}, {row["card"] for row in options})
        request = {"action_id": "choose", "choice": "cast", "cast": {"cost_option": "stale"}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", request).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        request["cast"]["cost_option"] = next(row["id"] for row in options if row["card"] == exact.ref)
        result = game.act("pilot:A", request)
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        for card in (land, high, low, source):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual("stack", game.state.cards[exact.object_id].zone)
        self.assertEqual("library", game.state.cards[below.object_id].zone)
        self.assertEqual("exile", game.state.cards[unrelated.object_id].zone)
        self.replay(game, load=True)
