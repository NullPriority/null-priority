"""Wave 3 unlocks for fam_tail_other: Wild Slash and Unstable Footing."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.resolution_conditions import validate_resolution_condition_instruction
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.kicked_target_shapes import kicked_target_capabilities
from scripts.build_test_database import build_fixture_database


class FamTailWave3Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-wave3.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-wave3.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-wave3 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Mountain", 20), DeckEntry("Plains", 10)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _demoted_registry(self, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        return demoted

    def test_fam_tail_wave3_compile_exact_trusted_and_fail_closed(self):
        cases = (
            ("Wild Slash", 1, "damage.prevention.prohibition.static"),
            ("Unstable Footing", 2, "damage.prevention.prohibition.static"),
        )
        for name, expected_count, required_cap in cases:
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
                self.assertEqual(expected_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))
                demoted = self._demoted_registry(required_cap)
                demoted_ir = compile_oracle_card(
                    record,
                    capability_registry=demoted,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", demoted_ir.status)
                self.assertTrue(demoted_ir.material_residuals)

    def test_fam_tail_wave3_negative_empty_mechanic_guards(self):
        # Empty mechanic_ids is still rejected for non-unpreventable effects.
        bad_wrapper = {
            "op": "apply_if_public_condition",
            "player": "$controller",
            "condition": {"schema_version": 1, "kind": "controller_has_citys_blessing"},
            "effects": [{"op": "draw", "player": "$controller", "count": 1}],
            "mechanic_ids": [],
            "prefix_mechanic_ids": [],
        }
        with self.assertRaisesRegex(ValueError, "Resolution condition result mechanics must be present"):
            validate_resolution_condition_instruction(bad_wrapper)

        # Empty prefix_mechanic_ids is still rejected for non-unpreventable prefix in kicked target wrapper.
        bad_kicked = [
            {"op": "draw", "player": "$controller", "count": 1},
            {
                "op": "apply_if_public_condition",
                "schema_version": 10,
                "player": "$controller",
                "condition": {"schema_version": 1, "kind": "kicked_cast"},
                "cast_fact": "$context.kicked",
                "effects": [{"op": "damage", "source": "$source", "target": "$target_group.target_1.0", "amount": 5}],
                "mechanic_ids": ["cr-120-damage", "cr-115-targets"],
                "prefix_mechanic_ids": [],
                "target_binding": {
                    "schema_version": 1,
                    "groups": [{"id": "target_1", "schema": {"zones": ["player", "battlefield"], "categories": ["player", "permanent"], "predicate": "player_or_planeswalker", "count": 1}, "different_from_groups": []}],
                    "conditional_group": "target_1",
                },
            },
        ]
        self.assertEqual(
            (),
            kicked_target_capabilities(
                effects=bad_kicked,
                target_schema={"groups": [{"zones": ["player", "battlefield"], "categories": ["player", "permanent"], "predicate": "player_or_planeswalker", "id": "target_1", "min": 0, "max": 1, "different_from_groups": []}]},
                mechanic_ids={"fixed-resolution-public-condition", "fixed-cast-fact-condition", "cr-120-damage", "cr-115-targets"},
            ),
        )

    def test_fam_tail_wild_slash_ferocious_false_and_true_and_replay(self):
        # Negative: without power >= 4 creature, damage prevention is NOT prohibited.
        g_off = self.session(71300301)
        g_off.state.config.semantic_policy = "trusted_only"
        ws = self.add(g_off.engine, "Wild Slash", seat="A", zone="hand", ref="ws-off")
        self.add(g_off.engine, "Grizzly Bears", seat="A", ref="ws-bear")
        self.assert_closed(g_off, ws)
        life_b = g_off.state.players["B"].life
        self.prepare(g_off, actor="A", active="A", mana={"R": 1})
        self.checkpoint(g_off)
        self.cast_for(g_off, "A", ws, targets=["B"])
        self.assertIsNone(self.resolve(g_off))
        self.assertEqual(life_b - 2, g_off.state.players["B"].life)
        self.assertFalse(any(e.code == "damage.prevention.prohibition.created" for e in g_off.state.events))
        self.replay(g_off, load=True)

        # Positive: with Craw Wurm (6/4), ferocious triggers damage prevention prohibition.
        g_on = self.session(71300302)
        g_on.state.config.semantic_policy = "trusted_only"
        ws2 = self.add(g_on.engine, "Wild Slash", seat="A", zone="hand", ref="ws-on")
        self.add(g_on.engine, "Craw Wurm", seat="A", ref="ws-wurm")
        life_b2 = g_on.state.players["B"].life
        self.prepare(g_on, actor="A", active="A", mana={"R": 1})
        self.checkpoint(g_on)
        self.cast_for(g_on, "A", ws2, targets=["B"])
        self.assertIsNone(self.resolve(g_on))
        self.assertEqual(life_b2 - 2, g_on.state.players["B"].life)
        self.assertTrue(any(e.code == "damage.prevention.prohibition.created" for e in g_on.state.events))
        self.replay(g_on, load=True)

    def test_fam_tail_unstable_footing_unkicked_and_kicked_and_replay(self):
        # Unkicked: prohibits damage prevention, deals 0 damage.
        g_un = self.session(71300303)
        g_un.state.config.semantic_policy = "trusted_only"
        uf = self.add(g_un.engine, "Unstable Footing", seat="A", zone="hand", ref="uf-un")
        self.assert_closed(g_un, uf)
        life_b = g_un.state.players["B"].life
        self.prepare(g_un, actor="A", active="A", mana={"R": 2, "C": 3})
        self.checkpoint(g_un)
        actions = g_un.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_act = next(a for a in actions if uf.ref in str(a.get("id", "")))
        res = g_un.act("pilot:A", {"action_id": cast_act["id"]})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(g_un))
        self.assertEqual(life_b, g_un.state.players["B"].life)
        self.assertTrue(any(e.code == "damage.prevention.prohibition.created" for e in g_un.state.events))
        self.replay(g_un, load=True)

        # Kicked: prohibits damage prevention AND deals 5 damage to target player B.
        g_k = self.session(71300304)
        g_k.state.config.semantic_policy = "trusted_only"
        uf_k = self.add(g_k.engine, "Unstable Footing", seat="A", zone="hand", ref="uf-k")
        life_b2 = g_k.state.players["B"].life
        self.prepare(g_k, actor="A", active="A", mana={"R": 2, "C": 3})
        self.checkpoint(g_k)
        actions = g_k.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_act_k = next(a for a in actions if uf_k.ref in str(a.get("id", "")))
        cost_opts = cast_act_k.get("cost_options") or []
        kicker_opt = next(o["id"] for o in cost_opts if "kicker" in str(o.get("id", "")).casefold() or "kicked" in str(o).casefold())
        res_k = g_k.act(
            "pilot:A",
            {
                "action_id": cast_act_k["id"],
                "cost_option": kicker_opt,
                "targets": [{"group": "target_1", "ref": "B"}],
            },
        )
        self.assertTrue(res_k.ok, res_k.summary)
        self.assertIsNone(self.resolve(g_k))
        self.assertEqual(life_b2 - 5, g_k.state.players["B"].life)
        self.assertTrue(any(e.code == "damage.prevention.prohibition.created" for e in g_k.state.events))
        self.replay(g_k, load=True)
