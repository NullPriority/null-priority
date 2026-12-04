"""Kicked self-cast land exile through the normal cast and target owners."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.kicker import KICKER_CAST_OPTION_ID
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.spell_cast_events import SOURCE_KICKED_CAST_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


NAME = "Sowing Mycospawn"
PROFILE = "commander_review"


class SourceKickedCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "kicked-cast.sqlite3"
        build_fixture_database(ROOT / "tests/fixtures/sowing-mycospawn-kicked-cast-cards.json", db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Kicked cast", [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)], [commander])

    def test_paid_source_cast_requires_its_own_spell_and_exact_condition(self):
        record = self.db.lookup(NAME, fuzzy=False)
        settings = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **settings)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        trigger, = [entry for entry in semantics.programs_for_oracle(record.oracle_id)
                    if SOURCE_KICKED_CAST_CAPABILITY in entry.capability_dependencies]
        self.assertEqual(("spell.cast", "stack"), (trigger.event, trigger.active_zone))
        self.assertEqual({"controller", "card", "kicked"}, {leaf["field"] for leaf in trigger.event_condition["all"]})
        self.assertIn("intervening_condition", trigger.coverage)
        for field in ("card", "kicked"):
            mutated = replace(trigger, event_condition={
                "all": [row for row in trigger.event_condition["all"] if row["field"] != field],
            })
            receipt = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(receipt["strict"], receipt)

    def test_omitting_kicked_self_cast_binding_leaves_material_oracle(self):
        record = self.db.lookup(NAME, fuzzy=False)
        with patch("quorune.compiler.public_trigger_conditions._kicked_source_cast_binding", return_value=None):
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertTrue(ir.material_residuals)

    def act(self, game, seat, command, *, ok=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(ok, result.ok, result.summary)
        if not ok:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def prepare_cast(self, game, spell, kicked):
        self.priority(game, "A")
        offered = self.action(game, "A", spell)
        self.act(game, "A", {
            "action_id": offered["id"], "pay": "auto",
            "cost_option": KICKER_CAST_OPTION_ID if kicked else "normal",
        })

    def test_cast_search_is_independent_and_paid_land_exile_survives_source_counter(self):
        for kicked in (False, True):
            with self.subTest(kicked=kicked):
                game = self.session(189001 + kicked)
                spell = self.add(game.engine, NAME, zone="hand")
                land = self.add(game.engine, "Plains", seat="B", ref="kicked-land")
                other = self.add(game.engine, "Grizzly Bears", seat="B", ref="wrong-kind")
                counter = self.add(game.engine, "Counterspell", seat="C", zone="hand")
                found = self.add(game.engine, "Forest", zone="library", ref="found-land")
                game.state.config.semantic_policy = "trusted_only"
                self.assert_closed(game, spell)
                game.state.players["C"].mana_pool.update({"U": 2})
                self.prepare(game, mana={"C": 5, "G": 1})
                self.checkpoint(game)
                self.prepare_cast(game, spell, kicked)
                original, = [row for row in game.state.stack if row.card_object_id == spell.object_id]
                if kicked:
                    decision = game.packet("pilot:A", full=True)["decision"]
                    self.assertEqual("trigger.order", decision["kind"])
                    order = [row["id"] for row in decision["ctx"]["triggers"]]
                    self.assertEqual(2, len(order))
                    game = self.replay(game, load=True)
                    self.act(game, "A", {"action_id": "order", "triggers": order})
                    if game.state.pending_decision.kind != "semantic.target":
                        self.until(game, lambda state: state.state.pending_decision.kind == "semantic.target")
                    self.act(game, "A", {"action_id": "choose", "targets": [other.ref]}, ok=False)
                    self.target(game, "A", [land.ref])
                    extra, = [row for row in game.state.stack if row.targets == [land.ref]]
                    self.assertIs(extra.context["kicked"], True)
                    self.cast_for(game, "C", counter, [original.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                    game = self.replay(game, load=True)
                else:
                    self.assertEqual(1, sum(row.kind == "triggered_ability" for row in game.state.stack))
                search = self.resolve(game)
                self.assertEqual("semantic.search", search.kind)
                self.assertEqual(["A"], search.actors)
                self.assertIsNone(game.packet("pilot:D", full=True)["decision"])
                game = self.replay(game, load=True)
                self.act(game, "A", {"action_id": "choose", "search_cards": [found.ref]})
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[found.object_id].zone)
                self.assertEqual("exile" if kicked else "battlefield", game.state.cards[land.object_id].zone)
                self.assertEqual("graveyard" if kicked else "battlefield", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)
