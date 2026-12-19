"""Focused compiler, guard, behavioral, and replay tests for Batch 3 Wave 7."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.activation_mana_restriction_text import _mana_spend_restriction
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_restrictions import (
    mana_restriction_allows,
    spell_mana_spend_context,
    with_devoid_spell_fact,
    with_exile_cast_origin,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.announced_destruction_controller_tokens import (
    AnnouncedDestructionControllerTokens,
    optional_legendary_junk_token_dependencies,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.spell_mana_payments import cast_mana_spend_context
from quorune.rules.committed_quantity_followups import COMMITTED_TOKEN_CREATOR_COUNTS_FIELD
from quorune.semantic_runtime.executor import _destroy_target_set_with_followup
from quorune.semantic_runtime.intents import DestroyPermanentTargetsIntent
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"


class Batch3Wave7Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b3-w7.sqlite3"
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

    def _assert_exact_closed_bound(self, name: str):
        record = self.pinned_db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, (name, ir.material_residuals))
        self.assertEqual((), ir.material_residuals, name)
        program = compile_best_available_card_program(
            self.pinned_db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name)
        self.assertEqual([], program.trust_closure.get("blockers"), name)
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertEqual([], bound.get("blockers"), name)
        return record, ir, program

    def test_both_wave7_cards_compile_exact_and_bind_strictly(self):
        # 1. Commander Sofia Daguerre
        _, sofia_ir, _ = self._assert_exact_closed_bound("Commander Sofia Daguerre")
        enter_node = sofia_ir.faces[0].nodes[1]
        self.assertEqual("permanent.enter.self", enter_node.event)
        self.assertEqual("destroy-optional-legendary-controller-junk-v1", enter_node.template_id)
        self.assertEqual(3, enter_node.effects[0]["followup"]["schema_version"])
        self.assertEqual("Junk Token", enter_node.effects[0]["followup"]["token"]["name"])
        self.assertEqual(["legendary"], list(enter_node.target_schema["supertypes_any"]))
        self.assertEqual(1, enter_node.target_schema["up_to"])
        self.assertIn("permanent.destroy.controller_token_result", enter_node.capability_dependencies)
        self.assertIn("zone.impulse_access.fixed", enter_node.capability_dependencies)

        # 2. Corrupted Crossroads
        _, cc_ir, _ = self._assert_exact_closed_bound("Corrupted Crossroads")
        self.assertEqual(2, len(cc_ir.faces[0].nodes))
        self.assertEqual("activated-mana-restricted-fixed-output-v1", cc_ir.faces[0].nodes[1].template_id)
        self.assertEqual(
            "devoid_spell_only",
            _mana_spend_restriction("Add one mana of any color. Spend this mana only to cast a spell with devoid."),
        )

    def test_wave7_guards_fail_closed(self):
        junk = fixed_token_creation_effect_template("Create a Junk token.").effect
        treasure = fixed_token_creation_effect_template("Create a Treasure token.").effect
        zombie = fixed_token_creation_effect_template("Create a 2/2 black Zombie creature token.").effect

        # Junk token is only valid for schema_version=3, not 1 or 2.
        for bad_version in (1, 2):
            with self.subTest(bad_version=bad_version):
                with self.assertRaises(ValueError):
                    AnnouncedDestructionControllerTokens(junk, schema_version=bad_version)
        # schema_version=3 rejects non-Junk tokens.
        for bad_token in (treasure, zombie):
            with self.subTest(bad_token=bad_token["name"]):
                with self.assertRaises(ValueError):
                    AnnouncedDestructionControllerTokens(bad_token, schema_version=3)
        # Wrong supertype key rejected.
        eff = AnnouncedDestructionControllerTokens(junk, schema_version=3).effect()
        with self.assertRaises(ValueError):
            optional_legendary_junk_token_dependencies(
                eff, {"zones": ["battlefield"], "categories": ["permanent"], "supertypes_all": ["legendary"], "up_to": 1},
            )
        # >1 ref rejected for schema_version=3.
        with self.assertRaises(ValueError):
            DestroyPermanentTargetsIntent(
                actor="A", object_refs=("R1", "R2"), reason="Sofia",
                followup=AnnouncedDestructionControllerTokens(junk, schema_version=3),
            )

        # Devoid mana spend guards.
        with self.assertRaises(ValueError):
            with_devoid_spell_fact("ability")
        self.assertIsNone(
            _mana_spend_restriction("Add {C}. Spend this mana only to activate an ability with devoid.")
        )
        base_ctx = spell_mana_spend_context("Creature — Eldrazi")
        self.assertFalse(mana_restriction_allows("devoid_spell_only", base_ctx))
        self.assertFalse(mana_restriction_allows("devoid_spell_only", "ability"))
        self.assertFalse(mana_restriction_allows("devoid_spell_only", None))

    def test_wave7_runtime_behaviors_and_replay(self):
        # 1. Commander Sofia Daguerre: destroys target legendary permanent and credits Junk to its controller,
        # including when indestructible (CR 608.2h).
        junk = fixed_token_creation_effect_template("Create a Junk token.").effect
        followup = AnnouncedDestructionControllerTokens(junk, schema_version=3)

        game = self.session(7409941)
        engine = game.engine
        opp_perm = self.add(engine, "Generic Bound Commander", seat="B", zone="battlefield", ref="LEG-B")
        out = _destroy_target_set_with_followup(
            engine,
            DestroyPermanentTargetsIntent(
                actor="A", object_refs=(opp_perm.ref,), reason="Sofia", followup=followup,
            ),
        )
        self.assertEqual("graveyard", opp_perm.zone)
        self.assertEqual(1, len(out.effects))
        self.assertEqual({"B": 1}, dict(out.effects[0][COMMITTED_TOKEN_CREATOR_COUNTS_FIELD]))

        # Zero targets chosen -> no Junk token created.
        empty_out = _destroy_target_set_with_followup(
            engine,
            DestroyPermanentTargetsIntent(
                actor="A", object_refs=(), reason="Sofia", followup=followup,
            ),
        )
        self.assertEqual((), empty_out.effects)

        # Indestructible legendary permanent -> survives, STILL credits Junk to its controller!
        from quorune.counter_placement import place_counters_on_refs
        ind = self.add(engine, "Generic Bound Commander", seat="B", zone="battlefield", ref="LEG-IND")
        place_counters_on_refs(
            engine, actor="B", object_refs=(ind.ref,),
            counter_name="indestructible", amount=1, reason="setup",
        )
        ind_out = _destroy_target_set_with_followup(
            engine,
            DestroyPermanentTargetsIntent(
                actor="A", object_refs=(ind.ref,), reason="Sofia", followup=followup,
            ),
        )
        self.assertEqual("battlefield", ind.zone)
        self.assertEqual(1, len(ind_out.effects))
        self.assertEqual({"B": 1}, dict(ind_out.effects[0][COMMITTED_TOKEN_CREATOR_COUNTS_FIELD]))

        # 2. Corrupted Crossroads: cast_mana_spend_context tags Devoid spells only, including from exile.
        plain_card = self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="H-PLAIN")
        devoid_card = self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="H-DEVOID")
        devoid_card.temporary_keywords = ["Devoid"]
        plain_ctx = cast_mana_spend_context(engine, "A", plain_card, "Creature — Eldrazi")
        devoid_ctx = cast_mana_spend_context(engine, "A", devoid_card, "Creature — Eldrazi")
        self.assertFalse(mana_restriction_allows("devoid_spell_only", plain_ctx))
        self.assertTrue(mana_restriction_allows("devoid_spell_only", devoid_ctx))
        exile_devoid_ctx = with_exile_cast_origin(devoid_ctx)
        self.assertTrue(mana_restriction_allows("devoid_spell_only", exile_devoid_ctx))
        # Ordinary spell restrictions still work unaffected by ;devoid=1.
        self.assertTrue(mana_restriction_allows("creature_spell_only", devoid_ctx))
        self.assertFalse(mana_restriction_allows("artifact_spell_only", devoid_ctx))

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(game.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
