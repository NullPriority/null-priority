"""Focused compiler, guard, behavioral, and replay tests for Cavalier of Flame (P1, fam_trigger_effect Wave 4)."""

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
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class FamTriggerEffectWave4CavalierTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te4-cavalier.sqlite3"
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

    def test_fam_te4_cavalier_compiles_exact_and_binds_strictly(self):
        record = self.pinned_db.lookup("Cavalier of Flame", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        node = next(n for n in ir.faces[0].nodes if n.event == "creature.dies.self")
        self.assertEqual(1, len(node.effects))
        effect = node.effects[0]
        self.assertEqual("damage_fixed_set", effect["op"])
        self.assertEqual("public_query_effect_amount", effect["amount"]["kind"])
        self.assertEqual("land", effect["amount"]["quantity"]["query"]["types_all"][0])
        self.assertEqual("graveyard", effect["amount"]["quantity"]["query"]["zones"][0])
        groups = effect["groups"]
        self.assertEqual(["opponents", "opponents"], [g.get("relation") or g.get("controller_relation") for g in groups])
        self.assertEqual(["planeswalker"], groups[1]["query"]["types_all"])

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

    def test_fam_te4_cavalier_damage_group_guards_fail_closed(self):
        tpl = fixed_damage_effect_template(
            "This creature deals 2 damage to each opponent and each planeswalker they control.",
            card_name="Cavalier of Flame",
        )
        self.assertIsNotNone(tpl)
        # Mismatched/unrepresented group combinations must remain rejected.
        for bad in (
            "This creature deals 2 damage to each opponent and each enchantment they control.",
            "This creature deals 2 damage to each opponent and each land they control.",
        ):
            with self.subTest(text=bad):
                self.assertIsNone(fixed_damage_effect_template(bad, card_name="Cavalier of Flame"))

    def test_fam_te4_cavalier_damages_opponent_scaled_by_gy_lands_and_replays(self):
        record = self.pinned_db.lookup("Cavalier of Flame", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        node = next(n for n in ir.faces[0].nodes if n.event == "creature.dies.self")
        effect = dict(node.effects[0])

        game = self.session(20261601)
        engine = game.engine
        src = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="CAV")
        self.add(engine, "Generic Bound Plains", seat="A", zone="graveyard", ref="L1")
        self.add(engine, "Generic Bound Plains", seat="A", zone="graveyard", ref="L2")
        self.add(engine, "Generic Bound Plains", seat="A", zone="graveyard", ref="L3")
        opp_before = engine.state.players["B"].life
        own_before = engine.state.players["A"].life
        from quorune.query_effect_amount_model import PublicQueryAmountSpec

        spec = PublicQueryAmountSpec.from_dict(effect["amount"])
        self.assertEqual(("land",), spec.quantity.query.types_all)
        self.assertEqual(("graveyard",), spec.quantity.query.zones)
        engine.apply_effect({**effect, "source": src.ref, "amount": 3}, actor="A")
        self.assertEqual(opp_before - 3, engine.state.players["B"].life)
        self.assertEqual(own_before, engine.state.players["A"].life)
        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
