"""Focused CR 702 conformance tests for B7 keyword slice rules."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.cast_lifecycles import (
    FixedCastLifecycleError,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    compile_fixed_cast_lifecycle,
)
from quorune.gift_card_model import GiftCardPromise, GiftKind
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.gift_card_spells import deliver_gift
from quorune.spree_model import TIERED_VERSION
from test_bound_effect_programs import record


class B7KeywordRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def _compile(self, text: str, type_line: str, keywords: tuple[str, ...] = ()):
        return compile_oracle_card(
            replace(record(text, type_line), keywords=keywords),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    # CR 702.152a / 702.152b — Blitz
    def test_b7_blitz_single_and_multiple_instances_compile_distinct_lifecycles(self) -> None:
        single = self._compile("Blitz {1}{R}", "Creature — Human", ("Blitz",))
        self.assertEqual("exact", single.status, single.material_residuals)
        self.assertEqual(1, len(single.faces[0].nodes))
        spec = compile_fixed_cast_lifecycle(
            material_line="Blitz {1}{R}", oracle_line="Blitz {1}{R}", line_index=0
        )
        self.assertIsNotNone(spec)
        self.assertEqual(FixedCastLifecycleKind.BLITZ, spec.kind)
        option = spec.fixed_cost_option()
        self.assertEqual("alternate", option["kind"])
        self.assertEqual("blitz", option["id"])
        self.assertEqual(
            {"GENERIC": 1, "R": 1},
            {k: v for k, v in option["requirements"].items() if v},
        )
        # Multiple instances produce distinct nodes with distinct node_ids (702.152b).
        double = self._compile("Blitz {1}{R}\nBlitz {2}{R}", "Creature — Human", ("Blitz",))
        self.assertEqual("exact", double.status, double.material_residuals)
        nodes = double.faces[0].nodes
        self.assertEqual(2, len(nodes))
        self.assertNotEqual(nodes[0].node_id, nodes[1].node_id)
        # Contrary: open cost must not compile as an exact fixed blitz lifecycle.
        self.assertIsNone(
            compile_fixed_cast_lifecycle(
                material_line="Blitz {X}{R}", oracle_line="Blitz {X}{R}", line_index=0
            )
        )
        with self.assertRaises(FixedCastLifecycleError):
            FixedCastLifecycleSpec.from_dict({**spec.to_dict(), "cost_text": "{X}{R}"})

    # CR 702.161a — Living Metal
    def test_b7_living_metal_adds_artifact_creature_only_on_controller_turn(self) -> None:
        ir = self._compile("Living metal", "Artifact — Vehicle", ("Living metal",))
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        descriptor, = node.handlers
        self.assertEqual("controller_turn", descriptor["source_condition"]["kind"])
        type_ops = descriptor["modifier"]["type_operations"]
        self.assertEqual(
            [{"op": "add_types", "field": "card_types", "values": ["Artifact", "Creature"]}],
            type_ops,
        )
        # Contrary: trailing text must not be accepted as bare Living Metal.
        bad = self._compile("Living metal 2", "Artifact — Vehicle", ("Living metal",))
        self.assertNotEqual("exact", bad.status)

    # CR 702.174d, 702.174f, 702.174h, 702.174i — Gift token delivery
    def test_b7_gift_token_deliveries_match_cr_702_174_definitions(self) -> None:
        host = SimpleNamespace(
            state=SimpleNamespace(players=dict.fromkeys("ABC")),
            active_seats=("A", "B", "C"),
        )
        promise = GiftCardPromise("B")
        # 702.174d: Gift a Food
        food, = deliver_gift(host, promise, GiftKind.FOOD)
        self.assertEqual("create_token", food["op"])
        self.assertEqual("B", food["controller"])
        self.assertEqual(1, food["quantity"])
        self.assertEqual("Food Token", food["name"])
        self.assertIn("Food", food["characteristics"]["type_line"])
        self.assertIn("Artifact", food["characteristics"]["type_line"])
        # 702.174f: Gift a tapped Fish (1/1 blue tapped Fish creature token)
        fish, = deliver_gift(host, promise, GiftKind.FISH)
        self.assertEqual("create_token", fish["op"])
        self.assertEqual("B", fish["controller"])
        self.assertTrue(fish.get("tapped"))
        self.assertEqual("Fish Token", fish["name"])
        self.assertEqual(
            ("1", "1", ["U"]),
            (
                fish["characteristics"]["power"],
                fish["characteristics"]["toughness"],
                fish["characteristics"]["colors"],
            ),
        )
        self.assertIn("Fish", fish["characteristics"]["type_line"])
        # 702.174h: Gift a Treasure
        treasure, = deliver_gift(host, promise, GiftKind.TREASURE)
        self.assertEqual("create_token", treasure["op"])
        self.assertEqual("B", treasure["controller"])
        self.assertEqual(1, treasure["quantity"])
        self.assertEqual("Treasure Token", treasure["name"])
        self.assertIn("Treasure", treasure["characteristics"]["type_line"])
        self.assertIn("Artifact", treasure["characteristics"]["type_line"])
        # 702.174i: Gift an Octopus (8/8 blue Octopus creature token, untapped)
        octopus, = deliver_gift(host, promise, GiftKind.OCTOPUS)
        self.assertEqual("create_token", octopus["op"])
        self.assertEqual("B", octopus["controller"])
        self.assertFalse(octopus.get("tapped", False))
        self.assertEqual("Octopus Token", octopus["name"])
        self.assertEqual(
            ("8", "8", ["U"]),
            (
                octopus["characteristics"]["power"],
                octopus["characteristics"]["toughness"],
                octopus["characteristics"]["colors"],
            ),
        )
        self.assertIn("Octopus", octopus["characteristics"]["type_line"])
        # Contrary: declined promise and departed recipient produce no token.
        declined = GiftCardPromise(None)
        departed_host = SimpleNamespace(
            state=SimpleNamespace(players=dict.fromkeys("ABC")),
            active_seats=("A", "C"),
        )
        for kind in (GiftKind.FOOD, GiftKind.FISH, GiftKind.TREASURE, GiftKind.OCTOPUS):
            self.assertEqual([], deliver_gift(host, declined, kind))
            self.assertEqual([], deliver_gift(departed_host, promise, kind))

    # CR 702.183a — Tiered
    def test_b7_tiered_compiles_choose_one_with_associated_mode_costs(self) -> None:
        text = (
            "Tiered\n"
            "\u2022 Alpha \u2014 {1} \u2014 Draw a card.\n"
            "\u2022 Beta \u2014 {2}{B} \u2014 You gain 3 life."
        )
        ir = self._compile(text, "Sorcery", ("Tiered",))
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(1, node.target_schema["min_modes"])
        self.assertEqual(1, node.target_schema["max_modes"])
        self.assertEqual(["mode_1", "mode_2"], list(node.target_schema["modes"]))
        tiered = node.cost["tiered"]
        self.assertEqual(TIERED_VERSION, tiered["schema_version"])
        self.assertEqual({"mode_1": "Alpha", "mode_2": "Beta"}, tiered["mode_labels"])
        self.assertEqual(1, tiered["mode_costs"]["mode_1"]["GENERIC"])
        self.assertEqual(2, tiered["mode_costs"]["mode_2"]["GENERIC"])
        self.assertEqual(1, tiered["mode_costs"]["mode_2"]["B"])
        # Contrary: missing label / Spree bullet / {X} cost must not compile as exact Tiered.
        for bad_text in (
            "Tiered\n+ {1} \u2014 Draw a card.\n+ {2} \u2014 You gain 3 life.",
            text.replace("{1}", "{X}"),
        ):
            with self.subTest(bad_text=bad_text):
                self.assertNotEqual("exact", self._compile(bad_text, "Sorcery", ("Tiered",)).status)


if __name__ == "__main__":
    unittest.main()
