"""Green Slime: counter artifact/enchantment ability and destroy that permanent."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as native_turns
from quorune.ability_source_information import (
    ABILITY_SOURCE_INFORMATION_CAPABILITY, ARTIFACT_OR_ENCHANTMENT_ABILITY_SOURCE_FILTER,
)
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry

REGISTRY_PATH = ROOT / "quorune/rules/capability-registry.json"
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.intents import CounterStackIntent
from quorune.semantic_runtime.stack_counter_handlers import CounterStackTargetHandler
from quorune.stack_counter import COUNTERED_ABILITY_SOURCE_DESTROY_FIELD, COUNTERED_ABILITY_SOURCE_LOSS_FIELD
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


class GreenSlimeP1Tests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "green-slime.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-green-slime-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Green Slime", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def activation(self, game, seat, card):
        self.priority(game, seat)
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith(f"activate:{card.ref}:")]

    def activate(self, game, seat, card, target):
        offered, = self.activation(game, seat, card)
        result = game.act(f"pilot:{seat}", {"action_id": offered["id"], "targets": [target], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return game.state.stack[-1].ref

    def test_complete_original_keeps_flash_foretell_and_exact_destroy_followup(self):
        admitted, semantics = register_card(self.db, self.registry, "Green Slime")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        record = self.db.lookup("Green Slime", fuzzy=False)
        programs = semantics.programs_for_oracle(record.oracle_id)
        events = sorted(program.event for program in programs)
        self.assertIn("cast.permission", events)
        self.assertIn("permanent.enter.self", events)
        trigger, = (program for program in programs if program.event == "permanent.enter.self")
        self.assertEqual(
            {
                "zones": ["stack"],
                "categories": ["ability"],
                "source_exclusion": True,
                "count": 1,
                "predicate": ARTIFACT_OR_ENCHANTMENT_ABILITY_SOURCE_FILTER,
            },
            trigger.target_schema,
        )
        effect, = trigger.effects
        self.assertEqual(1, effect[COUNTERED_ABILITY_SOURCE_DESTROY_FIELD])
        self.assertIn(ABILITY_SOURCE_INFORMATION_CAPABILITY, trigger.capability_dependencies)
        self.assertIn("permanent.destroy.effect", trigger.capability_dependencies)

        # Fail-closed binding mutations.
        for changed in (
            replace(trigger, event="permanent.enter"),
            replace(trigger, target_schema={**trigger.target_schema, "categories": ["spell"]}),
            replace(trigger, target_schema={**trigger.target_schema, "predicate": "noncreature_ability_source"}),
            replace(trigger, effects=[{**effect, COUNTERED_ABILITY_SOURCE_DESTROY_FIELD: True}]),
            replace(trigger, coverage=tuple(c for c in trigger.coverage if c != "destroy")),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])

        # Fail-closed oracle mutation.
        for text in (
            record.oracle_text.replace("artifact or enchantment", "artifact or creature"),
            record.oracle_text.replace("destroy that permanent", "exile that permanent"),
        ):
            self.assertNotEqual(
                "exact",
                compile_oracle_card(
                    replace(record, oracle_text=text),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                ).status,
            )

        # Fail-closed capability withdrawal.
        for cap_id in (ABILITY_SOURCE_INFORMATION_CAPABILITY, "permanent.destroy.effect"):
            with self.subTest(withdrawn=cap_id):
                raw = read_capability_registry_document(REGISTRY_PATH)
                entry = next(row for row in raw["capabilities"] if row["id"] == cap_id)
                entry["status"] = "blocked"
                entry["blockers"] = ["withdrawal check"]
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        record,
                        capability_registry=CapabilityRegistry(raw),
                        capability_profile="commander_review",
                    ).status,
                )

    def test_handler_and_intent_reject_malformed_source_destroy(self):
        handler = CounterStackTargetHandler()
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticSourceContext
        from types import SimpleNamespace

        source = SemanticSourceContext(stack_ref="stack:1", object_id="obj:1", logical_object_id="log:1", card_ref="c:1")
        with self.assertRaises(ValueError):
            CounterStackIntent(
                actor="A", stack_ref="stack:2", reason="bad", countered_by="A",
                ability_source_loss=source, ability_source_destroy=source,
            )
        with self.assertRaises(ValueError):
            CounterStackIntent(
                actor="A", stack_ref="stack:2", reason="bad", countered_by="A",
                counter_destination="exile", ability_source_destroy=source,
            )
        query = SimpleNamespace(require_known_seat=lambda *args, **kwargs: None)
        ctx = ReadOnlyHandlerContext(actor="A", default_reason="test", query=query, source=None)
        with self.assertRaises(SemanticNodeError):
            handler.lower(
                {"op": "counter_stack_target", "stack": "stack:2", COUNTERED_ABILITY_SOURCE_DESTROY_FIELD: 1},
                ctx,
            )
        ctx_src = ReadOnlyHandlerContext(actor="A", default_reason="test", query=query, source=source)
        with self.assertRaises(SemanticNodeError):
            handler.lower(
                {
                    "op": "counter_stack_target", "stack": "stack:2",
                    COUNTERED_ABILITY_SOURCE_LOSS_FIELD: 1,
                    COUNTERED_ABILITY_SOURCE_DESTROY_FIELD: 1,
                },
                ctx_src,
            )

    def test_4p_counters_artifact_ability_and_destroys_source_with_replay(self):
        game = self.playing(71001001)
        slime = self.add(game.engine, "Green Slime", zone="hand")
        relic = self.add(game.engine, "Fixture Ping Relic", seat="B")
        for card in (slime, relic):
            self.assert_closed(game, card)
        self.prepare(game, actor="B", active="B")
        game.state.players["A"].mana_pool.update({"C": 2, "G": 1})
        self.checkpoint(game)
        ability_ref = self.activate(game, "B", relic, "A")
        self.cast_for(game, "A", slime)
        self.target(game, "A", [ability_ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual("battlefield", game.state.cards[slime.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[relic.object_id].zone)
        self.replay(game, load=True)

    def test_4p_counters_enchantment_ability_and_rejects_creature_ability(self):
        game = self.playing(71001002)
        slime = self.add(game.engine, "Green Slime", zone="hand")
        ench = self.add(game.engine, "Fixture Ping Enchantment", seat="B")
        pyro = self.add(game.engine, "Prodigal Pyromancer", seat="C")
        pyro.acquired_control_turn_count = -1
        for card in (slime, ench, pyro):
            self.assert_closed(game, card)
        self.prepare(game, actor="B", active="B", mana={"C": 1})
        game.state.players["A"].mana_pool.update({"C": 2, "G": 1})
        self.checkpoint(game)
        pyro_ref = self.activate(game, "C", pyro, "A")
        ench_ref = self.activate(game, "B", ench, "A")
        self.cast_for(game, "A", slime)
        before_hash = authoritative_state_hash(game.state)
        bad = game.act("pilot:A", {"action_id": "choose", "targets": [pyro_ref]})
        self.assertFalse(bad.ok)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))
        self.target(game, "A", [ench_ref])
        self.assertIsNone(self.resolve(game))
        # Enchantment ability countered and destroyed; creature ability resolved for 1 damage.
        self.assertEqual(39, game.state.players["A"].life)
        self.assertEqual("graveyard", game.state.cards[ench.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[pyro.object_id].zone)
        self.replay(game, load=True)

    def test_4p_indestructible_artifact_ability_countered_without_destroying(self):
        game = self.playing(71001003)
        slime = self.add(game.engine, "Green Slime", zone="hand")
        relic = self.add(game.engine, "Fixture Indestructible Relic", seat="B")
        for card in (slime, relic):
            self.assert_closed(game, card)
        self.prepare(game, actor="B", active="B")
        game.state.players["A"].mana_pool.update({"C": 2, "G": 1})
        self.checkpoint(game)
        ability_ref = self.activate(game, "B", relic, "A")
        self.cast_for(game, "A", slime)
        self.target(game, "A", [ability_ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual("battlefield", game.state.cards[relic.object_id].zone)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
