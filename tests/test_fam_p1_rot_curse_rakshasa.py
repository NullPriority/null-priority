"""P1 unlock owner tests for Rot-Curse Rakshasa (Renew graveyard {X}{B}{B} exile -> decayed counters)."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.activation_x import ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY, activation_x_symbols
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.announced_x_decayed_counters import (
    ANNOUNCED_X_DECAYED_CAPABILITY,
    ANNOUNCED_X_DECAYED_MECHANIC,
    announced_x_decayed_dependencies,
    announced_x_decayed_effect,
    announced_x_decayed_target_schema,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if demote is not None:
        for entry in raw["capabilities"]:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    tpl_x = next(c for c in raw["capabilities"] if c["id"] == "activation.mana_cost.announced_x")
    tpl_c = next(c for c in raw["capabilities"] if c["id"] == "counter.producer.quantified_target_set")
    rak_ids = {ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY, ANNOUNCED_X_DECAYED_CAPABILITY}
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in rak_ids]
    raw["capabilities"].extend([
        {
            **tpl_x,
            "id": ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY,
            "status": "implemented" if demote == ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY else "trusted",
            "applicability": {
                "summary": "Pay announced X mana plus exiling the original source card from battlefield or graveyard.",
                "inputs": ["announced X activation cost", "source exile obligation"],
                "outputs": ["exact X mana payment", "source exile cost commit", "exact replay"],
                "exclusions": ["conflicting sacrifice/discard source costs", "mana abilities"],
            },
        },
        {
            **tpl_c,
            "id": ANNOUNCED_X_DECAYED_CAPABILITY,
            "status": "implemented" if demote == ANNOUNCED_X_DECAYED_CAPABILITY else "trusted",
            "applicability": {
                "summary": "Place one decayed counter on each of X target creatures via graveyard sorcery Renew activation.",
                "inputs": ["announced X exact creature targets", "decayed counter placement"],
                "outputs": ["decayed counter on each targeted creature", "exact replay"],
                "exclusions": ["non-decayed counters", "instant-speed activation", "non-creature targets"],
            },
        },
    ])
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1RotCurseRakshasaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-rot-curse-rakshasa.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-rot-curse-rakshasa.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Rot-Curse Rakshasa fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Swamp", 15), DeckEntry("Plains", 15)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _extended_session(self, seed: int):
        game = self.session(seed)
        game.engine.capabilities = self.extended_registry
        game.state.config.semantic_policy = "trusted_only"
        rec = self.db.lookup("Rot-Curse Rakshasa", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def test_fam_p1_rot_curse_rakshasa_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Rot-Curse Rakshasa", fuzzy=False)
        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        rak_ids = {ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY, ANNOUNCED_X_DECAYED_CAPABILITY}
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in rak_ids]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)

    def test_fam_p1_rot_curse_rakshasa_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Rot-Curse Rakshasa", fuzzy=False)
        ir = compile_oracle_card(
            rec, capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        compiled = compile_best_available_card_program(
            self.db, rec, semantic_registry=self.semantics,
            capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled, capability_registry=self.extended_registry, profile="commander_duel",
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])

        for cid in (ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY, ANNOUNCED_X_DECAYED_CAPABILITY):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_rot_curse_rakshasa_negative_guards(self):
        self.assertIsNone(activation_x_symbols("{X}{B}{B}, Exile this card from your graveyard", allow_source_exile=False))
        self.assertEqual(1, activation_x_symbols("{X}{B}{B}, Exile this card from your graveyard", allow_source_exile=True))
        eff = announced_x_decayed_effect()
        schema = announced_x_decayed_target_schema()
        self.assertTrue(announced_x_decayed_dependencies((eff,), schema, {ANNOUNCED_X_DECAYED_MECHANIC}))
        self.assertEqual((), announced_x_decayed_dependencies(({**eff, "counter": "+1/+1"},), schema, {ANNOUNCED_X_DECAYED_MECHANIC}))
        self.assertEqual((), announced_x_decayed_dependencies(({**eff, "amount": 2},), schema, {ANNOUNCED_X_DECAYED_MECHANIC}))

    def test_fam_p1_rot_curse_rakshasa_renews_two_targets_from_graveyard_and_replays(self):
        game = self._extended_session(71400801)
        rak = self.add(game.engine, "Rot-Curse Rakshasa", seat="A", zone="graveyard", ref="rak")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", ref="bears")
        giant = self.add(game.engine, "Hill Giant", seat="B", ref="giant")
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"B": 2, "C": 2})

        # Find graveyard Renew action.
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        renew = next(a for a in actions if a.get("id", "").startswith(f"activate:{rak.ref}:"))

        # Reject wrong target count (x=2 with only 1 target).
        bad = game.act("pilot:A", {"action_id": renew["id"], "x": 2, "targets": [bears.ref], "pay": "auto"})
        self.assertFalse(bad.ok)
        self.assertEqual("graveyard", game.state.cards[rak.object_id].zone)

        # Activate X=2 exiling Rakshasa from graveyard -> puts decayed counter on both creatures!
        ok = game.act(
            "pilot:A",
            {"action_id": renew["id"], "x": 2, "targets": [bears.ref, giant.ref], "pay": "auto"},
        )
        self.assertTrue(ok.ok, ok.summary)
        self.assertEqual("exile", game.state.cards[rak.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("B", 0))
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))

        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[bears.object_id].counters.get("decayed", 0))
        self.assertEqual(1, game.state.cards[giant.object_id].counters.get("decayed", 0))
        # Verify decayed keyword is granted via keyword counter layer evaluation!
        self.assertIn("decayed", [k.casefold() for k in game.engine._effective_card_data(game.state.cards[bears.object_id]).get("keywords", ())])

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
