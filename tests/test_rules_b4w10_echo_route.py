"""Rules B4-w10 tests closing variable Echo routing and closed-program recognition.

Covers:
- ``quorune.compiler.keyword_templates.keyword_mechanics`` matching comma-clause
  variable Echo via ``parse_variable_echo_cost`` before ``printed_keyword_parts``
  splits on commas.
- ``compile_oracle_card`` routing ``"Echo {X}, where X is your life total."``
  (and bounded variants) through ``fixed_mana_echo_node`` as a single node,
  while failing closed under the default registry and rejecting invalid forms.
- ``quorune.compiler.program_generation._is_closed_fixed_echo_program``
  recognizing ``variable_echo_node_capabilities`` and rejecting mutations.
"""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import unittest
from types import SimpleNamespace

from common import ROOT
from quorune.carddb import CardRecord
from quorune.compiler.echo_nodes import (
    VARIABLE_ECHO_CAPABILITY,
    VARIABLE_ECHO_TEMPLATE,
)
from quorune.compiler.keyword_templates import keyword_mechanics
from quorune.compiler.program_generation import _is_closed_fixed_echo_program
from quorune.echo import (
    DISCARD_ECHO_CAPABILITY,
    compile_discard_echo,
    compile_fixed_mana_echo,
    echo_upkeep_condition,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXED_MANA_ECHO_CAPABILITY = "trigger.keyword.echo.fixed_mana"


def _b4w10_echo_record(text: str, suffix: int, keywords: tuple[str, ...] = ("Echo",)) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-9010-{suffix:012d}",
        name=f"B4w10 Echo Fixture {suffix}",
        mana_cost="{2}{R}",
        mana_value=3.0,
        type_line="Creature — Hellion",
        oracle_text=text,
        power="6",
        toughness="5",
        loyalty=None,
        defense=None,
        colors=("R",),
        color_identity=("R",),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _b4w10_registry_with_variable_echo_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_PATH)
    existing = next((row for row in raw["capabilities"] if row["id"] == VARIABLE_ECHO_CAPABILITY), None)
    if existing is None:
        template = dict(
            next(
                row
                for row in raw["capabilities"]
                if row["id"] == FIXED_MANA_ECHO_CAPABILITY
            )
        )
        template["id"] = VARIABLE_ECHO_CAPABILITY
        template["official_rules"] = ["702.1b", "702.30a"]
        raw["capabilities"].append(template)
    else:
        existing["status"] = "trusted"
        existing["blockers"] = []
    registry = CapabilityRegistry(raw)
    registry.mark_evidence_verified(load_default_capability_registry().evidence_fingerprint)
    return registry


def _b4w10_variable_echo_program(
    *,
    effect: dict | None = None,
    capabilities: tuple[str, ...] = (VARIABLE_ECHO_CAPABILITY,),
    coverage: tuple[str, ...] = ("echo", "intervening_condition"),
    event_condition: dict | None = None,
    target_schema: dict | None = None,
    effects: tuple[dict, ...] | None = None,
) -> SimpleNamespace:
    if effect is None:
        effect = {
            "op": "echo_upkeep",
            "schema_version": 1,
            "player": "$controller",
            "source": "$source",
            "variable_cost": True,
            "cost_kind": "mana",
            "cost_template": "{X}",
            "variable_binding": "your life total",
            "x_multiplier": 1,
        }
    return SimpleNamespace(
        event_condition=echo_upkeep_condition() if event_condition is None else event_condition,
        target_schema=target_schema,
        effects=(effect,) if effects is None else effects,
        coverage=coverage,
        capability_dependencies=capabilities,
    )


class B4w10EchoRouteAndClosureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.default_registry = load_default_capability_registry()
        cls.trusted_registry = _b4w10_registry_with_variable_echo_trusted()

    def test_b4w10_keyword_mechanics_matches_comma_clause_variable_echo(self) -> None:
        cases = (
            "Echo {X}, where X is your life total.",
            "Echo {1}{X}{X}, where X is the number of creatures you control.",
            "Echo—Pay X life, where X is the number of cards in your hand.",
            "Echo—Pay an amount of life equal to your life total.",
        )
        for line in cases:
            with self.subTest(line=line):
                self.assertEqual(("echo",), keyword_mechanics(line, ("Echo",)))

    def test_b4w10_keyword_mechanics_rejects_missing_metadata_or_disallowed_binding(self) -> None:
        self.assertIsNone(
            keyword_mechanics("Echo {X}, where X is your life total.", ())
        )
        self.assertIsNone(
            keyword_mechanics("Echo {X}, where X is your life total or 5.", ("Echo",))
        )
        self.assertIsNone(
            keyword_mechanics("Echo {X}, where X is ", ("Echo",))
        )

    def test_b4w10_compile_oracle_card_routes_variable_echo_single_node_trusted(self) -> None:
        cases = (
            (
                "Echo {X}, where X is your life total.",
                "mana",
                "{X}",
                "your life total",
                1,
            ),
            (
                "Echo {1}{X}{X}, where X is the number of creatures you control.",
                "mana",
                "{1}{X}{X}",
                "the number of creatures you control",
                2,
            ),
            (
                "Echo—Pay X life, where X is the number of cards in your hand.",
                "life",
                "Pay X life",
                "the number of cards in your hand",
                1,
            ),
        )
        for idx, (text, kind, template, binding, multiplier) in enumerate(cases, start=1):
            with self.subTest(text=text):
                record = _b4w10_echo_record(text, idx)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.trusted_registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                self.assertFalse(ir.material_residuals)
                echo_nodes = [n for f in ir.faces for n in f.nodes if n.mechanics == ("echo",)]
                self.assertEqual(1, len(echo_nodes))
                node = echo_nodes[0]
                self.assertTrue(node.lowerable)
                self.assertTrue(node.exact)
                self.assertEqual(VARIABLE_ECHO_TEMPLATE, node.template_id)
                self.assertEqual(text, node.text)
                self.assertEqual((VARIABLE_ECHO_CAPABILITY,), node.capability_dependencies)
                self.assertEqual(
                    {
                        "op": "echo_upkeep",
                        "schema_version": 1,
                        "player": "$controller",
                        "source": "$source",
                        "variable_cost": True,
                        "cost_kind": kind,
                        "cost_template": template,
                        "variable_binding": binding,
                        "x_multiplier": multiplier,
                    },
                    node.effects[0],
                )

    def test_b4w10_compile_oracle_card_fails_closed_with_default_registry(self) -> None:
        text = "Echo {X}, where X is your life total."
        record = _b4w10_echo_record(text, 100)
        raw = read_capability_registry_document(REGISTRY_PATH)
        for row in raw["capabilities"]:
            if row["id"] == VARIABLE_ECHO_CAPABILITY:
                row["status"] = "blocked"
                row["blockers"] = ["withheld for fail-closed verification"]
        blocked_registry = CapabilityRegistry(raw)
        blocked_registry.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=blocked_registry,
            capability_profile="commander_review",
        )
        echo_nodes = [n for f in ir.faces for n in f.nodes if n.mechanics == ("echo",)]
        self.assertEqual(1, len(echo_nodes))
        node = echo_nodes[0]
        self.assertEqual(text, node.text)
        self.assertEqual(VARIABLE_ECHO_TEMPLATE, node.template_id)
        self.assertFalse(node.lowerable)
        self.assertFalse(node.exact)
        self.assertTrue(ir.material_residuals)
        self.assertIn(VARIABLE_ECHO_CAPABILITY, node.capability_dependencies)

    def test_b4w10_compile_oracle_card_rejects_disallowed_variable_echo_binding(self) -> None:
        text = "Echo {X}, where X is your life total or 5."
        record = _b4w10_echo_record(text, 101)
        ir = compile_oracle_card(
            record,
            capability_registry=self.trusted_registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)
        echo_nodes = [n for f in ir.faces for n in f.nodes if n.mechanics == ("echo",)]
        self.assertFalse(any(n.exact for n in echo_nodes))

    def test_b4w10_closed_fixed_echo_program_accepts_variable_echo_mana_and_life(self) -> None:
        mana_program = _b4w10_variable_echo_program()
        self.assertTrue(_is_closed_fixed_echo_program(mana_program))

        life_program = _b4w10_variable_echo_program(
            effect={
                "op": "echo_upkeep",
                "schema_version": 1,
                "player": "$controller",
                "source": "$source",
                "variable_cost": True,
                "cost_kind": "life",
                "cost_template": "Pay X life",
                "variable_binding": "the number of cards in your hand",
                "x_multiplier": 1,
            }
        )
        self.assertTrue(_is_closed_fixed_echo_program(life_program))

    def test_b4w10_closed_fixed_echo_program_rejects_invalid_variable_echo_mutations(self) -> None:
        self.assertFalse(
            _is_closed_fixed_echo_program(
                _b4w10_variable_echo_program(capabilities=(FIXED_MANA_ECHO_CAPABILITY,))
            )
        )
        self.assertFalse(
            _is_closed_fixed_echo_program(
                _b4w10_variable_echo_program(capabilities=())
            )
        )
        self.assertFalse(
            _is_closed_fixed_echo_program(
                _b4w10_variable_echo_program(coverage=("intervening_condition",))
            )
        )
        self.assertFalse(
            _is_closed_fixed_echo_program(
                _b4w10_variable_echo_program(event_condition={})
            )
        )
        self.assertFalse(
            _is_closed_fixed_echo_program(
                _b4w10_variable_echo_program(target_schema={"type": "creature"})
            )
        )
        bad_multiplier = _b4w10_variable_echo_program(
            effect={
                "op": "echo_upkeep",
                "schema_version": 1,
                "player": "$controller",
                "source": "$source",
                "variable_cost": True,
                "cost_kind": "mana",
                "cost_template": "{X}",
                "variable_binding": "your life total",
                "x_multiplier": 2,
            }
        )
        self.assertFalse(_is_closed_fixed_echo_program(bad_multiplier))

    def test_b4w10_closed_fixed_echo_program_preserves_fixed_and_discard_echo(self) -> None:
        fixed_spec = compile_fixed_mana_echo("Echo {R}")
        self.assertIsNotNone(fixed_spec)
        discard_effect = compile_discard_echo("Echo—discard a card.")
        self.assertIsNotNone(discard_effect)
        fixed_program = SimpleNamespace(
            event_condition=echo_upkeep_condition(),
            target_schema=None,
            effects=(fixed_spec.effect_descriptor(),),
            coverage=("echo", "intervening_condition"),
            capability_dependencies=(FIXED_MANA_ECHO_CAPABILITY,),
        )
        discard_program = SimpleNamespace(
            event_condition=echo_upkeep_condition(),
            target_schema=None,
            effects=(discard_effect,),
            coverage=("echo", "intervening_condition"),
            capability_dependencies=(DISCARD_ECHO_CAPABILITY,),
        )
        self.assertTrue(_is_closed_fixed_echo_program(fixed_program))
        self.assertTrue(_is_closed_fixed_echo_program(discard_program))


if __name__ == "__main__":
    unittest.main()
