"""Family D Wave 2: multi-sentence attached conditionals (Tenza, Godo's Maul)
and creature-subtype dynamic cast-cost reduction (Sokka, Swordmaster).
"""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects, detach_object
from quorune.carddb import CardDatabase
from quorune.compiler.otherwise_characteristic_templates import (
    _attached_base_with_conditionals,
)
from quorune.compiler.program_generation import generated_programs
from quorune.compiler.public_cast_cost_modifiers import (
    public_cast_cost_modifier_v2_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class FamilyStaticWave2Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-w2.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-w2-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D Wave 2 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_fam_static_w2_requires_capability(self, record, capability_id):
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
        self.assertNotEqual(
            "exact",
            ir.status,
            f"{record.name} should fail closed without {capability_id}",
        )
        self.assertTrue(ir.material_residuals)

    def test_fam_static_w2_cards_compile_exact_and_fail_closed(self):
        tenza = self.db.lookup("Tenza, Godo's Maul", fuzzy=False)
        tenza_ir = compile_oracle_card(
            tenza,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", tenza_ir.status, tenza_ir.material_residuals)
        tenza_programs = generated_programs(
            self.db,
            tenza,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        tenza_by_event = {p.event: p for p in tenza_programs}
        self.assertEqual("trusted", tenza_by_event["characteristics.evaluate"].trust_level)
        self.assertEqual("trusted", tenza_by_event["continuous"].trust_level)
        self._assert_fam_static_w2_requires_capability(
            tenza, "continuous.characteristics.fixed_public_state"
        )
        self._assert_fam_static_w2_requires_capability(
            tenza, "continuous.attached.fixed_characteristics"
        )

        sokka = self.db.lookup("Sokka, Swordmaster", fuzzy=False)
        sokka_ir = compile_oracle_card(
            sokka,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", sokka_ir.status, sokka_ir.material_residuals)
        sokka_programs = generated_programs(
            self.db,
            sokka,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(3, len(sokka_programs))
        self.assertTrue(all(p.trust_level == "trusted" for p in sokka_programs))
        self._assert_fam_static_w2_requires_capability(
            sokka, "casting.cost.modifier.fixed_query"
        )

    def test_fam_static_w2_negative_template_guards(self):
        self.assertIsNotNone(
            _attached_base_with_conditionals(
                "Equipped creature gets +1/+1. As long as it's legendary, it gets an additional +2/+2. As long as it's red, it has trample.",
                source_name="Tenza, Godo's Maul",
            )
        )
        # Single sentence is not handled by multi-sentence helper.
        self.assertIsNone(
            _attached_base_with_conditionals(
                "Equipped creature gets +1/+1.",
                source_name="Short Sword",
            )
        )
        # Mismatched Equipped vs Enchanted subject.
        self.assertIsNone(
            _attached_base_with_conditionals(
                "Equipped creature gets +1/+1. As long as enchanted creature is red, enchanted creature has trample.",
                source_name="Bad Maul",
            )
        )
        # Mismatched pronoun vs explicit subject.
        self.assertIsNone(
            _attached_base_with_conditionals(
                "Equipped creature gets +1/+1. As long as it's red, equipped creature has trample.",
                source_name="Bad Maul",
            )
        )
        # Unsupported tail must fail closed.
        self.assertIsNone(
            _attached_base_with_conditionals(
                "Equipped creature gets +1/+1. As long as it's red, it gains control of target permanent.",
                source_name="Bad Maul",
            )
        )
        # Cast-cost subtype branch accepts canonical CR 205.3m creature subtype.
        spec = public_cast_cost_modifier_v2_template(
            "Equipment spells you cast cost {1} less to cast for each Ally you control."
        )
        self.assertIsNotNone(spec)
        self.assertEqual(
            ["ally"],
            spec.multiplier["queries"][0]["query"]["subtypes_all"],
        )
        # Non-creature types / unknown words / plurals fail closed.
        for bad in (
            "Equipment spells you cast cost {1} less to cast for each artifact you control.",
            "Equipment spells you cast cost {1} less to cast for each permanent you control.",
            "Equipment spells you cast cost {1} less to cast for each Allies you control.",
            "Equipment spells you cast cost {1} less to cast for each notatype you control.",
        ):
            self.assertIsNone(public_cast_cost_modifier_v2_template(bad), bad)

    def test_fam_static_w2_tenza_godos_maul_four_quadrants_and_replays(self):
        game = self.session(71620101)
        game.state.config.semantic_policy = "trusted_only"
        tenza = self.add(game.engine, "Tenza, Godo's Maul", seat="A", ref="tenza")
        self.assert_closed(game, tenza)
        bears = self.add(game.engine, "Grizzly Bears", seat="A", ref="bears")
        isamaru = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref="isamaru")
        piker = self.add(game.engine, "Goblin Piker", seat="A", ref="piker")
        norin = self.add(game.engine, "Norin the Wary", seat="A", ref="norin")
        self.prepare(game, actor="A", active="A", mana={})
        self.checkpoint(game)

        def stats_and_kws(card):
            data = game.engine._effective_card_data(game.state.cards[card.object_id])
            kws = {k.casefold() for k in data.get("keywords", ())}
            return (str(data.get("power")), str(data.get("toughness")), kws)

        def attach_and_read(target):
            attach_objects(
                game.state.cards,
                game.state.cards[tenza.object_id],
                game.state.cards[target.object_id],
                source_timestamp=game.engine._next_zone_timestamp(),
            )
            return stats_and_kws(target)

        # Quadrant 1: non-legendary non-red (2/2 -> 3/3, no trample).
        p, t, kws = attach_and_read(bears)
        self.assertEqual(("3", "3"), (p, t))
        self.assertNotIn("trample", kws)

        # Quadrant 2: legendary non-red (2/2 -> 5/5, no trample).
        p, t, kws = attach_and_read(isamaru)
        self.assertEqual(("5", "5"), (p, t))
        self.assertNotIn("trample", kws)

        # Quadrant 3: non-legendary red (2/1 -> 3/2, trample).
        p, t, kws = attach_and_read(piker)
        self.assertEqual(("3", "2"), (p, t))
        self.assertIn("trample", kws)

        # Quadrant 4: legendary red (2/1 -> 5/4, trample).
        p, t, kws = attach_and_read(norin)
        self.assertEqual(("5", "4"), (p, t))
        self.assertIn("trample", kws)

        # Detach clears both bonus and trample immediately.
        detach_object(game.state.cards, game.state.cards[tenza.object_id])
        p, t, kws = stats_and_kws(norin)
        self.assertEqual(("2", "1"), (p, t))
        self.assertNotIn("trample", kws)

        # Checkpoint + reload replay with Tenza attached to legendary red Norin.
        attach_and_read(norin)
        self.checkpoint(game)
        self.assertEqual(("5", "4"), stats_and_kws(norin)[:2])
        self.assertIn("trample", stats_and_kws(norin)[2])
        self.replay(game, load=True)

    def test_fam_static_w2_sokka_swordmaster_cost_reduction_and_replays(self):
        # Phase 1: 1 Ally (Sokka only; opponent Ally ignored) -> Greatsword {3} -> {2}.
        game = self.session(71620202)
        game.state.config.semantic_policy = "trusted_only"
        sokka = self.add(game.engine, "Sokka, Swordmaster", seat="A", ref="sokka")
        self.assert_closed(game, sokka)
        self.add(game.engine, "Expedition Envoy", seat="B", ref="opp-ally")
        gs_1 = self.add(game.engine, "Greatsword", seat="A", ref="gs-1", zone="hand")
        self.prepare(game, actor="A", active="A", mana={"C": 1})
        with self.assertRaises(StopIteration):
            self.action(game, "A", gs_1)

        # Exactly {2} casts Greatsword and empties the pool.
        self.prepare(game, actor="A", active="A", mana={"C": 2})
        offered_1 = self.action(game, "A", gs_1)
        self.assertEqual(2, offered_1["cost_options"][0]["requirements"]["GENERIC"])
        self.checkpoint(game)
        self.cast_for(game, "A", gs_1)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[gs_1.object_id].zone)
        self.replay(game, load=True)

        # Phase 2: 2 Allies (Sokka + Expedition Envoy) -> Greatsword {3} -> {1},
        # while non-Equipment Sol Ring ({1}) is NOT reduced.
        game2 = self.session(71620203)
        game2.state.config.semantic_policy = "trusted_only"
        sokka2 = self.add(game2.engine, "Sokka, Swordmaster", seat="A", ref="sokka2")
        self.assert_closed(game2, sokka2)
        self.add(game2.engine, "Expedition Envoy", seat="A", ref="own-ally")
        self.add(game2.engine, "Expedition Envoy", seat="B", ref="opp-ally2")
        gs_2 = self.add(game2.engine, "Greatsword", seat="A", ref="gs-2", zone="hand")
        sol_ring = self.add(game2.engine, "Sol Ring", seat="A", ref="ring-1", zone="hand")
        self.prepare(game2, actor="A", active="A", mana={})
        with self.assertRaises(StopIteration):
            self.action(game2, "A", sol_ring)
        with self.assertRaises(StopIteration):
            self.action(game2, "A", gs_2)

        self.prepare(game2, actor="A", active="A", mana={"C": 1})
        offered_2 = self.action(game2, "A", gs_2)
        self.assertEqual(1, offered_2["cost_options"][0]["requirements"]["GENERIC"])
        self.checkpoint(game2)
        self.cast_for(game2, "A", gs_2)
        self.assertEqual(0, sum(game2.state.players["A"].mana_pool.values()))
        self.resolve(game2)
        self.assertEqual("battlefield", game2.state.cards[gs_2.object_id].zone)
        self.replay(game2, load=True)
