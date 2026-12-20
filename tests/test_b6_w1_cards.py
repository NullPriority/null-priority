"""Batch 6 Wave 1: Roalesk, Rotating Fireplace, Elder Dragon War, and Time Beetle."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_effect_clause_sequences import fixed_proliferate_sequence_template
from quorune.compiler.program_generation import generated_programs
from quorune.compiler.time_travel import time_travel_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.time_travel import time_travel_node_capabilities
from scripts.build_test_database import build_fixture_database


class Batch6Wave1Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b6-w1.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b6-w1-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 6 Wave 1 witness",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    def _assert_requires_status_capability(self, record, capability):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(
            record, capability_registry=demoted, capability_profile="commander_review"
        )
        self.assertNotEqual("exact", denied.status, (record.name, capability))

    def test_all_four_cards_compile_exact_and_trusted_and_fail_closed(self):
        expected = (
            ("Roalesk, Apex Hybrid", 3, "counter.producer.proliferate"),
            ("Rotating Fireplace", 3, "counter.producer.time_travel"),
            ("The Elder Dragon War", 4, "counter.producer.saga_lore"),
            ("Time Beetle", 2, "counter.producer.time_travel"),
        )
        for name, program_count, required_cap in expected:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                ).to_dict()
                self.assertEqual("exact", ir["status"])
                self.assertEqual(0, ir["material_residual_count"])
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertEqual(program_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                self._assert_requires_status_capability(record, required_cap)

    def test_negative_template_and_shape_guards(self):
        self.assertIsNone(fixed_proliferate_sequence_template("Proliferate, then proliferate again."))
        self.assertIsNotNone(fixed_proliferate_sequence_template("Proliferate, then proliferate again.", allow_repeated_clause=True))
        self.assertIsNotNone(fixed_proliferate_sequence_template("Proliferate twice."))
        self.assertIsNone(fixed_proliferate_sequence_template("Proliferate three times."))
        self.assertIsNone(fixed_proliferate_sequence_template("Proliferate, then draw a card."))

        self.assertEqual(1, len(time_travel_template("Time travel.")[1]))
        self.assertEqual(2, len(time_travel_template("Time travel, then time travel.")[1]))
        self.assertEqual(3, len(time_travel_template("Time travel three times.")[1]))
        self.assertIsNone(time_travel_template("Time travel four times."))
        self.assertEqual(
            (),
            time_travel_node_capabilities(
                effects=tuple({"op": "time_travel"} for _ in range(4)),
                target_schema=None,
                mechanic_ids=("time-travel",),
            ),
        )
        self.assertEqual(
            (),
            time_travel_node_capabilities(
                effects=({"op": "time_travel"},),
                target_schema={"zones": ["battlefield"], "count": 1},
                mechanic_ids=("time-travel",),
            ),
        )

    def test_roalesk_death_proliferates_twice_and_replays(self):
        game = self.session(76010101)
        game.state.config.semantic_policy = "trusted_only"
        roalesk = self.add(game.engine, "Roalesk, Apex Hybrid")
        bear = self.add(game.engine, "Grizzly Bears")
        self.assert_closed(game, roalesk)
        bear.counters["+1/+1"] = 1
        self.prepare(game, actor="A", active="A", mana={})
        game.engine.move_card(roalesk.object_id, "graveyard", reason="test death", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(1, self.trigger_count(game, roalesk))
        self.checkpoint(game)
        self.resolve(game)
        # First proliferate choice
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        first = game.act("pilot:A", {"action_id": "choose", "objects": [bear.ref]})
        self.assertTrue(first.ok, first.summary)
        self.assertEqual(2, game.state.cards[bear.object_id].counters["+1/+1"])
        # Second proliferate choice
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        second = game.act("pilot:A", {"action_id": "choose", "objects": [bear.ref]})
        self.assertTrue(second.ok, second.summary)
        self.assertEqual(3, game.state.cards[bear.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_rotating_fireplace_activated_time_travel_and_replays(self):
        game = self.session(76010102)
        game.state.config.semantic_policy = "trusted_only"
        fireplace = self.add(game.engine, "Rotating Fireplace")
        self.assert_closed(game, fireplace)
        fireplace.counters["time"] = 1
        fireplace.tapped = False
        self.prepare(game, actor="A", active="A", mana={"C": 4})
        self.checkpoint(game)

        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        time_action = next(
            row for row in actions
            if row["id"].startswith(f"activate:{fireplace.ref}:") and "time travel" in row.get("label", "").casefold()
        )
        activated = game.act("pilot:A", {"action_id": time_action["id"], "pay": "auto"})
        self.assertTrue(activated.ok, activated.summary)
        self.resolve(game)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        chosen = game.act("pilot:A", {"action_id": "choose", "decisions": {fireplace.ref: "add"}})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertEqual(2, game.state.cards[fireplace.object_id].counters["time"])
        self.replay(game, load=True)

    def test_elder_dragon_war_chapter_1_damages_each_creature_and_opponent(self):
        game = self.session(76010103)
        game.state.config.semantic_policy = "trusted_only"
        saga = self.add(game.engine, "The Elder Dragon War", zone="hand")
        self.assert_closed(game, saga)
        own_bear = self.add(game.engine, "Grizzly Bears", ref="own-bear", seat="A")
        opp_bear = self.add(game.engine, "Grizzly Bears", ref="opp-bear", seat="B")
        self.prepare(game, actor="A", active="A", mana={"C": 2, "R": 2})
        self.checkpoint(game)

        self.cast_for(game, "A", saga)
        self.resolve(game)
        # Read ahead: choose chapter 1.
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        chosen = game.act("pilot:A", {"action_id": "choose", "replacement": game.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.resolve(game)
        game.engine._stabilize()
        self.assertEqual("graveyard", game.state.cards[own_bear.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[opp_bear.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        for seat in "BCD":
            self.assertEqual(38, game.state.players[seat].life)
        self.replay(game, load=True)

    def test_time_beetle_combat_damage_triggers_time_travel_and_replays(self):
        game = self.session(76010104)
        game.state.config.semantic_policy = "trusted_only"
        beetle = self.add(game.engine, "Time Beetle")
        self.assert_closed(game, beetle)
        beetle.entered_battlefield_turn_sequence = -1
        beetle.acquired_control_turn_count = -1
        clock = self.add(game.engine, "Grizzly Bears", ref="clock-bear", seat="A")
        clock.counters["time"] = 2
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)

        self.attack(game, [(beetle, "B")])
        self.until(game, lambda g: self.trigger_count(g, beetle) == 1)
        self.resolve(game)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        chosen = game.act("pilot:A", {"action_id": "choose", "decisions": {clock.ref: "add"}})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertEqual(3, game.state.cards[clock.object_id].counters["time"])
        self.assertEqual(39, game.state.players["B"].life)
        self.replay(game, load=True)
