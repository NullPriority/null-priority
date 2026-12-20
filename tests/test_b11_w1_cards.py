"""Batch 11 Wave 1: Intrusive Packbeast, Dwarven Patrol, Karplusan Wolverine, Flame Sweep."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.damage_templates import fixed_damage_effect_template
from quorune.compiler.fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
from quorune.compiler.fixed_public_event_trigger_bindings import fixed_public_event_binding_spec
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class Batch11Wave1Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b11-w1.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/b11-w1-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Batch 11 Wave 1 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_b11_w1_requires_capability(self, record, capability_id):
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

    def test_b11_w1_cards_compile_exact_and_trusted_and_fail_closed(self):
        cases = (
            ("Intrusive Packbeast", 2, "resolution.effect.fixed_homogeneous_target_set"),
            ("Dwarven Patrol", 2, "trigger.event.normalized_spell_cast"),
            ("Karplusan Wolverine", 1, "effect.choice.optional_fixed"),
            ("Flame Sweep", 1, "damage.batch.fixed_set"),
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
                self._assert_b11_w1_requires_capability(record, required_cap)

    def test_b11_w1_negative_template_guards(self):
        self.assertIsNotNone(
            fixed_homogeneous_target_set_effect_template("Tap up to two target creatures your opponents control.")
        )
        self.assertIsNone(
            fixed_public_event_binding_spec(
                "Whenever you cast a noncolorless spell, untap this creature.",
                card_name="Dwarven Patrol",
            )
        )
        self.assertIsNone(
            fixed_damage_effect_template(
                "Flame Sweep deals 2 damage to each creature except for creatures you control with reach.",
                card_name="Flame Sweep",
            )
        )

    def test_b11_w1_intrusive_packbeast_taps_up_to_two_opponents_creatures_and_replays(self):
        game = self.session(71110101)
        game.state.config.semantic_policy = "trusted_only"
        packbeast = self.add(game.engine, "Intrusive Packbeast", zone="hand")
        self.assert_closed(game, packbeast)
        own_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-bear")
        opp_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-b")
        opp_c = self.add(game.engine, "Grizzly Bears", seat="C", ref="opp-c")
        self.prepare(game, actor="A", active="A", mana={"W": 1, "C": 4})
        self.checkpoint(game)

        self.cast_for(game, "A", packbeast)
        self.resolve(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        # Negative: own creature cannot be targeted.
        bad = game.act("pilot:A", {"action_id": "choose", "targets": [own_bear.ref]})
        self.assertFalse(bad.ok)
        # Positive: tap two opponent creatures.
        chosen = game.act("pilot:A", {"action_id": "choose", "targets": [opp_b.ref, opp_c.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.resolve(game)
        self.assertFalse(game.state.cards[own_bear.object_id].tapped)
        self.assertTrue(game.state.cards[opp_b.object_id].tapped)
        self.assertTrue(game.state.cards[opp_c.object_id].tapped)
        self.replay(game, load=True)

    def test_b11_w1_dwarven_patrol_untaps_on_nonred_not_red_spell_and_replays(self):
        game = self.session(71110102)
        game.state.config.semantic_policy = "trusted_only"
        patrol = self.add(game.engine, "Dwarven Patrol")
        self.assert_closed(game, patrol)
        patrol.tapped = True
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand", ref="red-bolt")
        ring = self.add(game.engine, "Sol Ring", zone="hand", ref="nonred-ring")
        self.prepare(game, actor="A", active="A", mana={"R": 1, "C": 2})
        self.checkpoint(game)

        # Negative: casting a red spell does NOT untap Dwarven Patrol.
        cast_bolt = game.act("pilot:A", {"action_id": f"cast:{bolt.ref}", "pay": "auto", "targets": ["B"]})
        self.assertTrue(cast_bolt.ok, cast_bolt.summary)
        self.resolve(game)
        self.assertTrue(game.state.cards[patrol.object_id].tapped)
        self.assertEqual(37, game.state.players["B"].life)

        # Positive: casting a nonred spell (Sol Ring) DOES untap Dwarven Patrol.
        self.cast_for(game, "A", ring)
        self.resolve(game)
        self.assertFalse(game.state.cards[patrol.object_id].tapped)
        self.replay(game, load=True)

    def test_b11_w1_karplusan_wolverine_optional_damage_on_blocked_and_replays(self):
        for accept in (True, False):
            with self.subTest(accept=accept):
                game = self.session(71110110 + int(accept))
                game.state.config.semantic_policy = "trusted_only"
                wolverine = self.add(game.engine, "Karplusan Wolverine")
                self.assert_closed(game, wolverine)
                wolverine.entered_battlefield_turn_sequence = -1
                wolverine.acquired_control_turn_count = -1
                blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-blocker")
                self.prepare(game, actor="A", active="A", mana={})
                self.checkpoint(game)

                self.attack(game, [(wolverine, "B")])
                self.until(game, lambda g: g.state.pending_decision and g.state.pending_decision.kind == "combat.blockers")
                blocked = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: wolverine.ref}})
                self.assertTrue(blocked.ok, blocked.summary)
                self.until(game, lambda g: self.trigger_count(g, wolverine) == 1)
                self.resolve(game)
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                targeted = game.act("pilot:A", {"action_id": "choose", "targets": ["C"]})
                self.assertTrue(targeted.ok, targeted.summary)
                self.resolve(game)
                self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                game = self.replay(game, load=True)
                choice = game.act("pilot:A", {"action_id": "choose", "choice": "apply" if accept else "decline"})
                self.assertTrue(choice.ok, choice.summary)
                self.resolve(game)
                self.assertEqual(39 if accept else 40, game.state.players["C"].life)
                self.replay(game, load=True)

    def test_b11_w1_flame_sweep_spares_own_flyers_damages_all_others_and_replays(self):
        game = self.session(71110104)
        game.state.config.semantic_policy = "trusted_only"
        sweep = self.add(game.engine, "Flame Sweep", zone="hand")
        self.assert_closed(game, sweep)
        own_crow = self.add(game.engine, "Storm Crow", seat="A", ref="own-crow")
        opp_crow = self.add(game.engine, "Storm Crow", seat="B", ref="opp-crow")
        own_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-bear")
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bear")
        self.prepare(game, actor="A", active="A", mana={"R": 1, "C": 2})
        self.checkpoint(game)

        self.cast_for(game, "A", sweep)
        self.resolve(game)
        game.engine._stabilize()
        self.assertEqual("battlefield", game.state.cards[own_crow.object_id].zone)
        self.assertEqual(0, game.state.cards[own_crow.object_id].marked_damage)
        self.assertEqual("graveyard", game.state.cards[opp_crow.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[own_bear.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[opp_bear.object_id].zone)
        self.replay(game, load=True)
