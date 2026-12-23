"""P1 Wizard's Rockets: {X}, {T}, Sacrifice self for X mana in any combination of colors."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import parse_activated_abilities
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.paid_x_combination_mana import (
    CAPABILITY,
    HANDLER,
    OUTPUT,
    PaidXCombinationManaSpec,
    specialize,
    validate_ability,
)
from scripts.build_test_database import build_fixture_database


def _extended_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != CAPABILITY]
    raw["capabilities"].append({
        "id": CAPABILITY,
        "version": 1,
        "status": "trusted",
        "dependencies": [
            "mana.activated.storage_split",
            "activation.mana_cost.announced_x",
            "activation.mana_cost.announced_x_source_sacrifice",
        ],
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "official_rules": ["107.3a", "602.2b", "605.1a", "605.3b"],
        "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
        "positive_tests": ["test_fam_tail_p1_wizards_rockets_extended_live_x3_x0_and_replay"],
        "negative_tests": ["test_fam_tail_p1_wizards_rockets_negative_guards_and_rollback"],
        "interaction_tests": ["test_fam_tail_p1_wizards_rockets_extended_live_x3_x0_and_replay"],
        "multiplayer_tests": ["test_fam_tail_p1_wizards_rockets_extended_live_x3_x0_and_replay"],
        "privacy_tests": ["test_fam_tail_p1_wizards_rockets_extended_live_x3_x0_and_replay"],
        "replay_tests": ["test_fam_tail_p1_wizards_rockets_extended_live_x3_x0_and_replay"],
        "implementation_components": ["quorune.rules.paid_x_combination_mana.compile_node"],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Default registry omits capability and fails closed.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Invalid splits and self-funding are rejected.",
        "blockers": [],
        "applicability": {
            "summary": "Pay {X}, {T}, Sacrifice self for X mana in any combination of colors.",
            "inputs": ["announced X", "mana output split"],
            "outputs": ["unrestricted colored mana"],
            "exclusions": ["spend restrictions", "other costs"],
        },
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(default_registry.evidence_fingerprint)
    return extended


class FamTailP1WizardsRocketsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-p1-wizards-rockets.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-p1-wizards-rockets.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.extended = _extended_registry(cls.registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-p1-wizards-rockets fixture",
            [
                DeckEntry(commander, 1, "commander"),
                DeckEntry("Plains", 6),
                DeckEntry("Island", 6),
                DeckEntry("Swamp", 6),
                DeckEntry("Mountain", 6),
                DeckEntry("Forest", 6),
            ],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _rockets_offer(self, game, rockets):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        for offer in actions:
            if str(offer.get("id", "")).startswith(f"activate:{rockets.ref}:"):
                return offer
        return None

    def _activate_rockets(self, game, rockets, *, x, mana_output, extra=None):
        offer = self._rockets_offer(game, rockets)
        self.assertIsNotNone(offer, "Expected Wizard's Rockets activation offer")
        payload = {
            "action_id": offer["id"],
            "x": x,
            "mana_output": mana_output,
        }
        if extra:
            payload.update(extra)
        return game.act("pilot:A", payload)

    @contextmanager
    def _using_extended(self):
        saved = self.registry
        self.registry = self.extended
        try:
            with patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended):
                yield
        finally:
            self.registry = saved

    def _assert_bound_extended(self, game, rockets):
        rec = self.db.lookup("Wizard's Rockets", fuzzy=False)
        progs = generated_programs(
            self.db, rec, capability_registry=self.extended,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(3, len(progs))
        self.assertTrue(all(p.trust_level == "trusted" for p in progs))
        for prog in progs:
            bound = bind_semantic_program_runtime(
                prog,
                capability_registry=self.extended,
                profile="commander_review",
            )
            self.assertEqual([], bound["blockers"])
        return progs

    def test_fam_tail_p1_wizards_rockets_default_registry_fails_closed(self):
        rec = self.db.lookup("Wizard's Rockets", fuzzy=False)
        default_ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(rec, capability_registry=stripped, capability_profile="commander_review")
        self.assertEqual("partial", ir.status)
        residuals = list(ir.material_residuals)
        self.assertEqual(1, len(residuals))
        self.assertEqual("dependency_contract", residuals[0].kind)
        self.assertIn(f"capability:missing:{CAPABILITY}", residuals[0].blockers)

        progs = generated_programs(
            self.db, rec, capability_registry=stripped,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertFalse(any(CAPABILITY in p.capability_dependencies for p in progs))

        saved = self.registry
        self.registry = stripped
        try:
            with patch("quorune.rules.capabilities.load_default_capability_registry", return_value=stripped):
                game = self.session(71300801)
                game.state.config.semantic_policy = "trusted_only"
                rockets = self.add(game.engine, "Wizard's Rockets", seat="A", ref="rockets")
                self.prepare(game, actor="A", active="A")
                game.state.cards[rockets.object_id].tapped = False
                self.assertIsNone(self._rockets_offer(game, rockets))
        finally:
            self.registry = saved

    def test_fam_tail_p1_wizards_rockets_extended_registry_exact_and_tamper_closed(self):
        rec = self.db.lookup("Wizard's Rockets", fuzzy=False)
        ir = compile_oracle_card(rec, capability_registry=self.extended, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        progs = generated_programs(
            self.db, rec, capability_registry=self.extended,
            capability_profile="commander_review", trust_level="trusted",
        )
        self.assertEqual(3, len(progs))
        mana_progs = [p for p in progs if any(h.get("handler_id") == HANDLER for h in p.handlers)]
        self.assertEqual(1, len(mana_progs))
        mana_prog = mana_progs[0]
        self.assertIn(CAPABILITY, mana_prog.capability_dependencies)

        # Stripping the new capability from capability_dependencies must fail binding.
        remaining_deps = tuple(d for d in mana_prog.capability_dependencies if d != CAPABILITY)
        remaining_closure = self.extended.closure(remaining_deps, profile="commander_review")
        tampered = replace(
            mana_prog,
            capability_dependencies=remaining_deps,
            capability_closure=remaining_closure.to_dict(),
        )
        bound_tampered = bind_semantic_program_runtime(
            tampered,
            capability_registry=self.extended,
            profile="commander_review",
        )
        self.assertIn(f"capability:undeclared_runtime_dependency:{CAPABILITY}", bound_tampered["blockers"])

    def test_fam_tail_p1_wizards_rockets_extended_live_x3_x0_and_replay(self):
        # X = 3: cast to verify enters tapped, untap, pay 3 from lands, add {"W": 1, "U": 1, "G": 1}, draw 1 on death trigger.
        with self._using_extended():
            game = self.session(71300802)
            game.state.config.semantic_policy = "trusted_only"
            rockets = self.add(game.engine, "Wizard's Rockets", seat="A", zone="hand", ref="rockets")
            self._assert_bound_extended(game, rockets)
            scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"C": 1})
            self.cast(game, "A", rockets)
            self.resolve(game)
            self.assertEqual("battlefield", game.state.cards[rockets.object_id].zone)
            self.assertTrue(game.state.cards[rockets.object_id].tapped)
            game.state.cards[rockets.object_id].tapped = False
            lands = [
                self.add(game.engine, name, seat="A", ref=f"land-{idx}")
                for idx, name in enumerate(("Mountain", "Island", "Swamp"))
            ]
            for land in lands:
                game.state.cards[land.object_id].tapped = False
            self.prepare(game, actor="A", active="A")
            hand_before = len(game.state.players["A"].zones["hand"])
            self.checkpoint(game)

            res = self._activate_rockets(game, rockets, x=3, mana_output={"W": 1, "U": 1, "G": 1})
            self.assertTrue(res.ok, res.summary)
            self.assertEqual("graveyard", game.state.cards[rockets.object_id].zone)
            self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
            self.assertEqual(
                {"W": 1, "U": 1, "G": 1},
                {k: v for k, v in game.state.players["A"].mana_pool.items() if v},
            )
            self.resolve(game)
            self.assertEqual(hand_before + 1, len(game.state.players["A"].zones["hand"]))
            self.replay(game, load=True)

        # X = 0: zero lands tapped, Rockets sacrificed, 0 mana added, draw 1 on death trigger.
        with self._using_extended():
            game = self.session(71300803)
            game.state.config.semantic_policy = "trusted_only"
            rockets = self.add(game.engine, "Wizard's Rockets", seat="A", ref="rockets")
            game.state.cards[rockets.object_id].tapped = False
            land = self.add(game.engine, "Mountain", seat="A", ref="land-0")
            game.state.cards[land.object_id].tapped = False
            self.prepare(game, actor="A", active="A")
            hand_before = len(game.state.players["A"].zones["hand"])
            self.checkpoint(game)

            res = self._activate_rockets(game, rockets, x=0, mana_output={})
            self.assertTrue(res.ok, res.summary)
            self.assertEqual("graveyard", game.state.cards[rockets.object_id].zone)
            self.assertFalse(game.state.cards[land.object_id].tapped)
            self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
            self.resolve(game)
            self.assertEqual(hand_before + 1, len(game.state.players["A"].zones["hand"]))
            self.replay(game, load=True)

    def test_fam_tail_p1_wizards_rockets_negative_guards_and_rollback(self):
        rec = self.db.lookup("Wizard's Rockets", fuzzy=False)
        raw_ab, = parse_activated_abilities(card_name=rec.name, oracle_text=rec.oracle_text)
        bound = specialize(raw_ab)
        self.assertIsNotNone(bound)
        self.assertEqual(OUTPUT, bound.dynamic_mana_output)
        spec = PaidXCombinationManaSpec(bound)
        self.assertEqual(bound, spec.to_activated_ability())

        for overrides in (
            {"zones": ("hand",)},
            {"sacrifice_source": False},
            {"tap_source": False},
            {"mana_spend_restriction": "dragon_spells"},
            {"mana": {**bound.mana, "GENERIC": 1}},
        ):
            with self.assertRaises(ValueError):
                replace(bound, **overrides)

        with self._using_extended():
            game = self.session(71300804)
            game.state.config.semantic_policy = "trusted_only"
            rockets = self.add(game.engine, "Wizard's Rockets", seat="A", ref="rockets")
            game.state.cards[rockets.object_id].tapped = False
            lands = [
                self.add(game.engine, name, seat="A", ref=f"land-{idx}")
                for idx, name in enumerate(("Mountain", "Island", "Swamp"))
            ]
            for land in lands:
                game.state.cards[land.object_id].tapped = False
            self.prepare(game, actor="A", active="A")

            # Cannot pay X = 4 with only 3 other mana sources (Rockets cannot fund itself).
            bad = self._activate_rockets(game, rockets, x=4, mana_output={"W": 1, "U": 1, "B": 1, "R": 1})
            self.assertFalse(bad.ok)
            self.assertEqual("battlefield", game.state.cards[rockets.object_id].zone)
            self.assertFalse(game.state.cards[rockets.object_id].tapped)

            # Wrong split sum rolls back cleanly.
            bad = self._activate_rockets(game, rockets, x=3, mana_output={"W": 2, "U": 2})
            self.assertFalse(bad.ok)
            self.assertEqual("battlefield", game.state.cards[rockets.object_id].zone)
            self.assertFalse(game.state.cards[rockets.object_id].tapped)

            # Colorless mana is rejected in WUBRG combination split.
            bad = self._activate_rockets(game, rockets, x=2, mana_output={"C": 2})
            self.assertFalse(bad.ok)
            self.assertEqual("battlefield", game.state.cards[rockets.object_id].zone)
            self.assertFalse(game.state.cards[rockets.object_id].tapped)

            # Duplicate mana_choice alongside mana_output is rejected.
            bad = self._activate_rockets(game, rockets, x=1, mana_output={"U": 1}, extra={"mana_choice": "U"})
            self.assertFalse(bad.ok)
            self.assertEqual("battlefield", game.state.cards[rockets.object_id].zone)
            self.assertFalse(game.state.cards[rockets.object_id].tapped)
