"""Batch 11 Wave 2: Imperial Cosmographer, HYDRA Assault Robot, Goblin Swine-Rider."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.damage_templates import fixed_damage_effect_template
from quorune.compiler.fixed_public_event_trigger_bindings import fixed_public_event_binding_spec
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class Batch11Wave2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b11-w2.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b11-w2-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 11 Wave 2 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_b11_w2_requires_capability(self, record, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status, f"{record.name} should fail closed without {capability_id}")
        self.assertTrue(ir.material_residuals)

    def test_b11_w2_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("Imperial Cosmographer", 2, "trigger.event.normalized_zone_change"),
            ("HYDRA Assault Robot", 1, "trigger.event.normalized_zone_change"),
            ("Goblin Swine-Rider", 1, "damage.batch.fixed_set"),
        )
        for name, program_count, required_cap in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertEqual(program_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                self._assert_b11_w2_requires_capability(record, required_cap)

    def test_b11_w2_negative_template_guards(self):
        self.assertIsNone(
            fixed_public_event_binding_spec(
                "Whenever another permanent you control leaves the battlefield without dying, put two +1/+1 counters on this creature.",
                card_name="Imperial Cosmographer",
            )
        )
        self.assertIsNone(
            fixed_public_event_binding_spec(
                "Whenever another Hero and/or artifact you control enters, this creature deals 1 damage to target opponent.",
                card_name="HYDRA Assault Robot",
            )
        )
        self.assertIsNone(
            fixed_damage_effect_template(
                "Goblin Swine-Rider deals 2 damage to each attacking creature and each unblocked creature.",
                card_name="Goblin Swine-Rider",
            )
        )

    def test_b11_w2_imperial_cosmographer_triggers_only_on_non_death_departure_and_replays(self):
        game = self.session(71120101)
        game.state.config.semantic_policy = "trusted_only"
        cosmo = self.add(game.engine, "Imperial Cosmographer")
        self.assert_closed(game, cosmo)
        dying_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="dying-bear")
        bounced_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="bounced-bear")
        exiled_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="exiled-bear")
        opp_bounced = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bounced")
        noncreature_exiled = self.add(game.engine, "Sol Ring", seat="A", ref="ring-exiled")
        self.prepare(game, actor="A", active="A", mana={})

        # Negative 1: dying (battlefield -> graveyard) does NOT trigger.
        game.engine.move_card(dying_bear.object_id, "graveyard", reason="test dies", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, cosmo))

        # Negative 2: opponent creature leaving does NOT trigger.
        game.engine.move_card(opp_bounced.object_id, "hand", reason="test opp bounce", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, cosmo))

        # Negative 3: noncreature artifact leaving does NOT trigger.
        game.engine.move_card(noncreature_exiled.object_id, "exile", reason="test noncreature exile", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, cosmo))

        # Positive 1: bounce (battlefield -> hand) DOES trigger.
        game.engine.move_card(bounced_bear.object_id, "hand", reason="test bounce", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(1, self.trigger_count(game, cosmo))

        # Positive 2: exile (battlefield -> exile) DOES trigger.
        game.engine.move_card(exiled_bear.object_id, "exile", reason="test exile", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(2, self.trigger_count(game, cosmo))
        self.checkpoint(game)

        self.resolve(game)
        self.assertEqual(4, game.state.cards[cosmo.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_b11_w2_hydra_assault_robot_triggers_on_other_artifact_not_bear_and_replays(self):
        game = self.session(71120102)
        game.state.config.semantic_policy = "trusted_only"
        robot = self.add(game.engine, "HYDRA Assault Robot")
        self.assert_closed(game, robot)
        bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="hand", ref="plain-bear")
        ring = self.add(game.engine, "Sol Ring", seat="A", zone="hand", ref="own-ring")
        opp_ring = self.add(game.engine, "Sol Ring", seat="B", zone="hand", ref="opp-ring")
        self.prepare(game, actor="A", active="A", mana={"G": 1, "C": 3})

        # Negative: opponent artifact entering does not trigger A's robot.
        game.engine.move_card(opp_ring.object_id, "battlefield", reason="test opp artifact", semantic_events=True)
        game.engine._stabilize()
        self.assertEqual(0, self.trigger_count(game, robot))
        self.checkpoint(game)

        # Negative: plain non-Villain non-artifact creature entering does not trigger.
        self.cast_for(game, "A", bear)
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual(40, game.state.players["B"].life)

        # Positive: casting Sol Ring (artifact) triggers and deals 1 damage to target opponent.
        self.cast_for(game, "A", ring)
        self.resolve(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        targeted = game.act("pilot:A", {"action_id": "choose", "targets": ["B"]})
        self.assertTrue(targeted.ok, targeted.summary)
        self.resolve(game)
        self.assertEqual(39, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_b11_w2_goblin_swine_rider_damages_attackers_and_blockers_only_and_replays(self):
        game = self.session(71120103)
        game.state.config.semantic_policy = "trusted_only"
        rider = self.add(game.engine, "Goblin Swine-Rider")
        self.assert_closed(game, rider)
        atk_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="atk-bear")
        idle_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="idle-bear")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-blocker")
        for creature in (rider, atk_bear, idle_bear, blocker):
            creature.entered_battlefield_turn_sequence = -1
            creature.acquired_control_turn_count = -1
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)

        self.attack(game, [(rider, "B"), (atk_bear, "B")])
        self.until(game, lambda g: g.state.pending_decision and g.state.pending_decision.kind == "combat.blockers")
        blocked = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: rider.ref}})
        self.assertTrue(blocked.ok, blocked.summary)
        self.until(game, lambda g: self.trigger_count(g, rider) == 1)
        self.resolve(game)
        game.engine._stabilize()
        # Both attackers (rider 1/1, atk_bear 2/2) and the blocker (2/2) die to 2 damage.
        self.assertEqual("graveyard", game.state.cards[rider.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[atk_bear.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        # Non-attacking, non-blocking creature is unharmed.
        self.assertEqual("battlefield", game.state.cards[idle_bear.object_id].zone)
        self.assertEqual(0, game.state.cards[idle_bear.object_id].marked_damage)
        self.replay(game, load=True)
