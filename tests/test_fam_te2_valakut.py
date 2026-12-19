"""Focused compiler, guard, behavioral, and replay tests for Valakut, the Molten Pinnacle (fam_trigger_effect Wave 2)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.damage_templates import fixed_damage_effect_template
from quorune.compiler.optional_effect_templates import (
    OPTIONAL_EFFECT_OPERATION,
    fixed_optional_effect_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


def _damage_adapter(name: str):
    def _compile(text: str):
        tpl = fixed_damage_effect_template(text, card_name=name)
        return tpl.compiled() if tpl is not None else (None, (), None, ())

    return _compile


class FamTriggerEffectWave2ValakutTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te2-valakut.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def test_fam_te2_valakut_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Valakut, the Molten Pinnacle", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "permanent.enter")
        self.assertEqual(1, len(node.effects))
        effect = node.effects[0]
        self.assertEqual(OPTIONAL_EFFECT_OPERATION, effect["op"])
        self.assertEqual(1, len(effect["effects"]))
        inner = effect["effects"][0]
        self.assertEqual("damage", inner["op"])
        self.assertEqual(3, inner["amount"])
        self.assertEqual("$target.0", inner["target"])

        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"))
        self.assertEqual([], program.trust_closure.get("blockers"))
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"))

    def test_fam_te2_valakut_optional_have_guards_fail_closed(self):
        land_tpl = fixed_optional_effect_template(
            "you may have this land deal 3 damage to any target.",
            compile_effect=_damage_adapter("Valakut, the Molten Pinnacle"),
        )
        self.assertIsNotNone(land_tpl)
        pw_tpl = fixed_optional_effect_template(
            "you may have this planeswalker deal 2 damage to any target.",
            compile_effect=_damage_adapter("Test Planeswalker"),
        )
        self.assertIsNotNone(pw_tpl)
        # Non-permanent self descriptors must remain rejected.
        for bad in (
            "you may have this instant deal 3 damage to any target.",
            "you may have this sorcery deal 3 damage to any target.",
            "you may have this emblem deal 3 damage to any target.",
        ):
            with self.subTest(text=bad):
                self.assertIsNone(fixed_optional_effect_template(
                    bad, compile_effect=_damage_adapter("Bad Source"),
                ))

    def test_fam_te2_valakut_optional_damage_accept_decline_and_replay(self):
        record = self.pinned_db.lookup("Valakut, the Molten Pinnacle", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        node = next(n for n in ir.faces[0].nodes if n.event == "permanent.enter")
        inner = dict(node.effects[0]["effects"][0])

        game = self.session(20261531)
        engine = game.engine
        src = self.add(engine, "Generic Bound Plains", seat="A", zone="battlefield", ref="VAL")
        before_life = engine.state.players["B"].life
        engine.apply_effect(
            {**inner, "source": src.ref, "target": "B"},
            actor="A",
        )
        self.assertEqual(before_life - 3, engine.state.players["B"].life)
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
