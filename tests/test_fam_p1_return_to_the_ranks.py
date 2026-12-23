"""P1 unlock tests for Return to the Ranks (mana-announced X graveyard reanimation)."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.announced_target_sets import announced_target_set_effect_template
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import CastXAmountSpec
from quorune.rules.announced_mana_value_target import (
    distinct_graveyard_reanimation_effect,
    uses_distinct_graveyard_reanimation,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.fixed_homogeneous_target_set_capability_shapes import (
    announced_target_runtime_dependencies,
    announced_target_set_node_capabilities,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


class FamP1ReturnToTheRanksTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-return-ranks.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-return-ranks.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Return to the Ranks fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _assert_requires_capability(self, record, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status, f"{record.name} must fail closed without {capability_id}")
        self.assertTrue(ir.material_residuals)

    def test_fam_p1_return_to_the_ranks_compiles_exact_and_fails_closed(self):
        record = self.db.lookup("Return to the Ranks", fuzzy=False)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db,
            record,
            capability_registry=self.registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        )
        self.assertEqual(2, len(programs))
        self.assertTrue(all(p.trust_level == "trusted" for p in programs))
        compiled = compile_best_available_card_program(
            self.db,
            record,
            semantic_registry=self.semantics,
            capability_registry=self.registry,
            capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled,
            capability_registry=self.registry,
            profile="commander_duel",
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])
        for cap_id in (
            "target.cardinality.mana_announced_x",
            "zone.reanimate.fixed_target_set",
            "zone.reanimate.fixed_target",
            "resolution.effect.fixed_homogeneous_target_set",
            "casting.payment.convoke",
        ):
            with self.subTest(capability=cap_id):
                self._assert_requires_capability(record, cap_id)

    def test_fam_p1_return_to_the_ranks_negative_guards(self):
        # Distinct MV reanimation stays gated as distinct.
        distinct_effect = distinct_graveyard_reanimation_effect()
        self.assertTrue(uses_distinct_graveyard_reanimation(distinct_effect))

        # Forged X-announced reanimation with altered policy stays gated as distinct.
        cast_x = CastXAmountSpec().to_dict()
        announced = {
            "op": "reanimate_targets",
            "cards": "$targets",
            "maximum_targets": cast_x,
            "announced_target_count": True,
            "schema_version": 2,
            "battlefield_controller": "actor",
            "battlefield_tapped": False,
        }
        self.assertFalse(uses_distinct_graveyard_reanimation(announced))
        self.assertTrue(uses_distinct_graveyard_reanimation({**announced, "battlefield_tapped": True}))
        self.assertTrue(uses_distinct_graveyard_reanimation({**announced, "battlefield_controller": "owner"}))
        self.assertTrue(uses_distinct_graveyard_reanimation({**announced, "announced_target_count": False}))

        # Reject non-creature or opposing graveyard X-reanimation templates.
        self.assertIsNone(
            announced_target_set_effect_template(
                "Return X target creature cards with mana value 2 or less from an opponent's graveyard to the battlefield."
            )
        )
        self.assertIsNone(
            announced_target_set_effect_template(
                "Return X target artifact cards from your graveyard to the battlefield."
            )
        )

        # Missing count_parameter in target_schema fails closed.
        bad_schema = {
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "you",
            "types_any": ["creature"],
            "mana_value_max": 2,
            "count": 2,
        }
        self.assertEqual(
            (),
            announced_target_set_node_capabilities(
                effects=(announced,),
                target_schema=bad_schema,
                mechanic_ids=("mana-announced-target-set", "fixed-target-reanimation-set", "fixed-target-reanimation"),
            ),
        )
        fake_program = SimpleNamespace(
            effects=(announced,),
            target_schema=bad_schema,
            coverage=("mana-announced-target-set",),
            capability_dependencies=(),
            ability_id="spell:front",
            event="resolve",
            active_zone="stack",
            cost_schema=None,
            event_condition=None,
            handlers=(),
        )
        with self.assertRaises(ValueError):
            announced_target_runtime_dependencies(fake_program)

    def test_fam_p1_return_to_the_ranks_casts_x2_filters_mv_and_owner_and_replays(self):
        game = self.session(71400101)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, "Return to the Ranks", seat="A", zone="hand", ref="return-ranks")
        own_bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="own-bear")
        own_lions = self.add(game.engine, "Savannah Lions", seat="A", zone="graveyard", ref="own-lions")
        own_giant = self.add(game.engine, "Hill Giant", seat="A", zone="graveyard", ref="own-giant")
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="opp-bear")
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"W": 4})

        # Illegal targets: MV 4 creature and opponent's graveyard creature must be rejected.
        bad = scenario.rejected_action_without_message(self, game.act,
            "pilot:A",
            {"action": "cast", "card": spell.ref, "x": 2, "targets": [own_bear.ref, own_giant.ref]},
        )
        bad_opp = scenario.rejected_action_without_message(self, game.act,
            "pilot:A",
            {"action": "cast", "card": spell.ref, "x": 2, "targets": [own_bear.ref, opp_bear.ref]},
        )

        # Positive: cast with X=2 returning both own MV<=2 creatures untapped.
        cast = scenario.accepted_action(self, game.act,
            "pilot:A",
            {"action": "cast", "card": spell.ref, "x": 2, "targets": [own_bear.ref, own_lions.ref]},
        )
        self.resolve(game)

        for card in (own_bear, own_lions):
            state_card = game.state.cards[card.object_id]
            self.assertEqual("battlefield", state_card.zone)
            self.assertEqual("A", state_card.controller)
            self.assertFalse(state_card.tapped)
        self.assertEqual("graveyard", game.state.cards[own_giant.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[opp_bear.object_id].zone)
        self.replay(game, load=True)

    def test_fam_p1_return_to_the_ranks_x0_and_convoke_replay(self):
        game = self.session(71400102)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, "Return to the Ranks", seat="A", zone="hand", ref="ranks-convoke")
        helper = self.add(game.engine, "Savannah Lions", seat="A", zone="battlefield", ref="convoke-helper")
        helper.entered_battlefield_turn_sequence = -1
        own_bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="convoke-bear")
        # Only {W}{1} in pool; Convoke taps white creature helper to pay the second {W}.
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"W": 1, "C": 1})

        cast = scenario.accepted_action(self, game.act,
            "pilot:A",
            {
                "action": "cast",
                "card": spell.ref,
                "x": 1,
                "targets": [own_bear.ref],
                "convoke_cards": [helper.ref],
            },
        )
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[own_bear.object_id].zone)
        self.assertTrue(game.state.cards[helper.object_id].tapped)
        self.replay(game, load=True)
