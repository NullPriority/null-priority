"""Group spell-type allowances after optional land entry."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_top_exile import TYPE_GRANT_CAPABILITY
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

NAME = "Aminatou's Augury"
OID = "c9160997-0305-47f5-9a2f-77588d167da0"
BODY = ("Exile the top eight cards of your library. You may put a land card from among them "
        "onto the battlefield. Until end of turn, for each nonland card type, you may cast "
        "a spell of that type from among the exiled cards without paying its mana cost.")


class TopExileTypeGameTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        cards = [r for r in base["cards"] if r["name"] in {"Generic Bound Commander", "Generic Bound Plains"}]
        source = dict(base["cards"][0], name=NAME, oracle_id=OID, oracle_text=BODY,
                      mana_cost="{6}{U}{U}", cmc=8, type_line="Sorcery", colors=["U"],
                      color_identity=["U"], keywords=[], power=None, toughness=None)
        partner = dict(source, name="Batch Construct", oracle_id="00000000-0000-4000-8000-000000923207",
                       mana_cost="{4}", cmc=4, colors=[], color_identity=[], oracle_text="",
                       type_line="Artifact Creature — Construct", power="3", toughness="3")
        fixture = folder / "type-group.json"
        fixture.write_text(json.dumps({**base, "cards": [*cards, source, partner], "rulings": []}), encoding="utf8")
        database = folder / "type-group.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Grouped permissions", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def compile_source(self, body):
        record = replace(self.db.by_oracle_id(OID), oracle_text=body)
        return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

    def test_augury_withdrawal_and_count_near_miss(self):
        self.assert_requires_capability(OID, TYPE_GRANT_CAPABILITY)
        self.assertNotEqual("exact", self.compile_source(BODY.replace("eight", "seven")).status)

    def test_augury_native_type_mutation(self):
        self.assertEqual("exact", self.compile_source(BODY).status)
        with patch.object(native, "is_type_grant_body", return_value=False):
            self.assertNotEqual("exact", self.compile_source(BODY).status)

    def reject(self, game, seat, action, **kwargs):
        before = authoritative_state_hash(game.state), len(game.commands)
        self.assertFalse(game.act("pilot:" + seat, {"action_id": action, **kwargs}).ok)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def accept(self, game, action, **kwargs):
        result = game.act("pilot:A", {"action_id": action, **kwargs})
        self.assertTrue(result.ok, result.summary)

    def test_augury_land_two_free_types_rollback_and_replay(self):
        game = self.session(923207)
        source = self.add(game.engine, NAME, zone="hand", ref="augury-source")
        prior = self.add(game.engine, "Generic Bound Plains", zone="exile", ref="prior-land")
        batch = []
        for index in range(9):
            name = "Batch Construct" if index in (0, 1, 2, 3) else "Generic Bound Plains"
            card = self.add(game.engine, name, zone="library", ref=f"batch-{index}")
            card.known_to = []
            card.revealed_to = []
            batch.append(card)
        below, first, second, third, land, other, *_ = batch
        self.assert_closed(game, source)
        self.assert_closed(game, first)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 6, "U": 2})
        game.state.players["A"].land_plays_remaining = 0
        self.checkpoint(game)
        self.cast(game, "A", source)
        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            for card in batch:
                self.assertNotIn(card.ref, packet)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("library", game.state.cards[below.object_id].zone)
        for card in batch[1:]:
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
        schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual({c.ref for c in batch[4:]}, set(schema["legal_refs"]))
        self.assertEqual((0, 1), (schema["minimum"], schema["maximum"]))
        self.reject(game, "B", "choose", objects=[land.ref])
        self.reject(game, "A", "choose", objects=[prior.ref])
        self.reject(game, "A", "choose", objects=[land.ref, other.ref])
        self.accept(game, "choose", objects=[land.ref])
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        game = self.replay(game, load=True)

        def choices(card):
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            return [option["id"] for row in actions if row["id"] == f"cast:{card.ref}"
                    for option in row["cost_options"]]

        artifact = "without_mana_cost:type:Artifact"
        creature = "without_mana_cost:type:Creature"
        self.assertEqual({artifact, creature}, set(choices(first)))
        self.accept(game, f"cast:{first.ref}", cost_option=artifact, pay="auto")
        self.reject(game, "A", f"cast:{second.ref}", cost_option=creature, pay="auto")
        self.resolve_top(game)
        self.assertEqual([creature], choices(second))
        self.reject(game, "A", f"cast:{second.ref}", cost_option=artifact, pay="auto")
        self.accept(game, f"cast:{second.ref}", cost_option=creature, pay="auto")
        self.resolve_top(game)
        self.assertEqual([], choices(third))
        self.reject(game, "A", f"cast:{third.ref}", cost_option=creature, pay="auto")
        for card in (first, second):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.assertEqual("exile", game.state.cards[third.object_id].zone)
        self.replay(game, load=True)
