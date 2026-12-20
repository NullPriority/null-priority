"""P1 unlock owner tests for Static Prison (linked exile + {E}{E}, first-main sacrifice unless {E})."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest

from common import ROOT, advance_fixture_turn
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.closed_effect_program_shapes import (
    LINKED_EXILE_ENERGY_CAPABILITY,
    _linked_exile_then_energy_dependencies,
)
from quorune.semantic_choices.energy_source_maintenance import (
    ENERGY_SOURCE_MAINTENANCE_CAPABILITY,
    instruction as energy_maintenance_instruction,
    requirements as energy_maintenance_requirements,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if demote is not None:
        for entry in raw["capabilities"]:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    tpl_linked = next(c for c in raw["capabilities"] if c["id"] == "resolution.effect_program.closed_components")
    tpl_maint = next(c for c in raw["capabilities"] if c["id"] == "trigger.source.fixed_maintenance")
    prison_ids = {LINKED_EXILE_ENERGY_CAPABILITY, ENERGY_SOURCE_MAINTENANCE_CAPABILITY}
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in prison_ids]
    raw["capabilities"].extend([
        {
            **tpl_linked,
            "id": LINKED_EXILE_ENERGY_CAPABILITY,
            "status": "implemented" if demote == LINKED_EXILE_ENERGY_CAPABILITY else "trusted",
            "applicability": {
                "summary": "Resolve a closed linked-exile-until-source-leaves program followed by fixed controller energy counters.",
                "inputs": ["single targeted opponent permanent", "paired linked_exile_return effects", "positive fixed energy gain"],
                "outputs": ["linked exile until departure", "controller energy counter placement", "exact replay"],
                "exclusions": ["non-energy counter suffixes", "mismatched binding ids", "variable amounts"],
            },
        },
        {
            **tpl_maint,
            "id": ENERGY_SOURCE_MAINTENANCE_CAPABILITY,
            "status": "implemented" if demote == ENERGY_SOURCE_MAINTENANCE_CAPABILITY else "trusted",
            "applicability": {
                "summary": "Sacrifice the original battlefield enchantment on your first main phase unless you pay fixed {E}.",
                "inputs": ["step.begin first main phase trigger", "original battlefield source", "fixed positive energy cost"],
                "outputs": ["optional energy payment or source sacrifice", "auto-sacrifice when energy is insufficient", "exact replay"],
                "exclusions": ["variable energy costs", "non-source sacrifices", "non-main-phase triggers"],
            },
        },
    ])
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1StaticPrisonTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-static-prison.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-static-prison.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Static Prison fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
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
        rec = self.db.lookup("Static Prison", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def _advance_to_event(self, current_game, stop):
        commands = {
            "priority": {"action_id": "pass"},
            "combat.attackers": {"action_id": "attack", "attackers": {}},
            "combat.blockers": {"action_id": "block", "blocks": {}},
        }
        for _ in range(600):
            if stop(current_game):
                return current_game.state.pending_decision
            pending = current_game.state.pending_decision
            principal = current_game.pending_principals()[0]
            if pending.kind == "cleanup.discard":
                ctx = current_game.packet(principal, full=True)["decision"]["ctx"]
                cards = [row["id"] for row in ctx["hand"][:ctx["count"]]]
                res = current_game.act(principal, {"action_id": "discard", "cards": cards})
                self.assertTrue(res.ok, res.summary)
                continue
            self.assertIn(pending.kind, commands)
            res = current_game.act(principal, commands[pending.kind])
            self.assertTrue(res.ok, res.summary)
        self.fail("Expected first main phase maintenance did not arrive")

    def test_fam_p1_static_prison_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Static Prison", fuzzy=False)
        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        prison_ids = {LINKED_EXILE_ENERGY_CAPABILITY, ENERGY_SOURCE_MAINTENANCE_CAPABILITY}
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in prison_ids]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertEqual(2, len(ir.material_residuals))

    def test_fam_p1_static_prison_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Static Prison", fuzzy=False)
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

        for cid in (LINKED_EXILE_ENERGY_CAPABILITY, ENERGY_SOURCE_MAINTENANCE_CAPABILITY):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_static_prison_negative_guards(self):
        with self.assertRaises(ValueError):
            energy_maintenance_instruction(0)
        with self.assertRaises(ValueError):
            energy_maintenance_instruction(-1)
        self.assertEqual((), energy_maintenance_requirements(
            (energy_maintenance_instruction(1),),
            {"zones": ["battlefield"], "categories": ["permanent"], "count": 1},
        ))
        schema = {"categories": ["permanent"], "controller_relation": "opponent", "count": 1, "types_none": ["land"], "zones": ["battlefield"]}
        spec = {"schema_version": 2, "timing": "source_departure", "controller": "owner", "tapped": False, "entry_counters": [], "keywords": []}
        bad_counter = (
            {"op": "linked_exile_return", "phase": "exile", "cards": "$targets", "binding_id": "blink:1", "spec": spec},
            {"op": "linked_exile_return", "phase": "return", "binding_id": "blink:1", "spec": spec},
            {"op": "place_player_counters", "subjects": "controller", "counter": "poison", "amount": 2, "source": "$source"},
        )
        self.assertEqual((), _linked_exile_then_energy_dependencies(bad_counter, schema, {"linked-exile-return", "cr-115-targets", "cr-122-counters"}))
        bad_binding = (
            {"op": "linked_exile_return", "phase": "exile", "cards": "$targets", "binding_id": "blink:1", "spec": spec},
            {"op": "linked_exile_return", "phase": "return", "binding_id": "blink:2", "spec": spec},
            {"op": "place_player_counters", "subjects": "controller", "counter": "energy", "amount": 2, "source": "$source"},
        )
        self.assertEqual((), _linked_exile_then_energy_dependencies(bad_binding, schema, {"linked-exile-return", "cr-115-targets", "cr-122-counters"}))

    def test_fam_p1_static_prison_exiles_grants_energy_maintains_and_returns_on_sacrifice(self):
        game = self._extended_session(71400601)
        prison = self.add(game.engine, "Static Prison", seat="A", zone="hand", ref="prison")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", ref="bears")
        game.state.players["A"].mana_pool["W"] = 1
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)

        # Cast Static Prison and resolve its ETB trigger targeting opponent's Grizzly Bears.
        res = game.act("pilot:A", {"action_id": f"cast:{prison.ref}", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.resolve(game)
        # Respond to ETB target selection if pending.
        pending = game.state.pending_decision
        if pending is not None and pending.kind != "priority":
            res_t = game.act("pilot:A", {"action_id": "choose", "targets": [bears.ref]})
            self.assertTrue(res_t.ok, res_t.summary)
            self.resolve(game)
        else:
            self.resolve(game)

        self.assertEqual("battlefield", game.state.cards[prison.object_id].zone)
        self.assertEqual("exile", game.state.cards[bears.object_id].zone)
        self.assertEqual(2, game.state.players["A"].energy)

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)

        # Turn 2 first main phase: pay {E} to keep Static Prison (2 -> 1 energy).
        pending = self._advance_to_event(
            game,
            lambda g: g.state.pending_decision is not None
            and g.state.pending_decision.kind == "semantic.choice"
            and g.state.active_player == "A",
        )
        self.assertIsNotNone(pending)
        res_pay = game.act("pilot:A", {"action_id": "choose", "choice": "pay"})
        self.assertTrue(res_pay.ok, res_pay.summary)
        self.assertEqual(1, game.state.players["A"].energy)
        self.assertEqual("battlefield", game.state.cards[prison.object_id].zone)
        self.assertEqual("exile", game.state.cards[bears.object_id].zone)

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)

        # Turn 3 first main phase: decline -> sacrifices Static Prison, returns Grizzly Bears!
        pending2 = self._advance_to_event(
            game,
            lambda g: g.state.pending_decision is not None
            and g.state.pending_decision.kind == "semantic.choice"
            and g.state.active_player == "A",
        )
        self.assertIsNotNone(pending2)
        res_decline = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(res_decline.ok, res_decline.summary)
        self.assertEqual(1, game.state.players["A"].energy)
        self.assertEqual("graveyard", game.state.cards[prison.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)

    def test_fam_p1_static_prison_auto_sacrifices_with_zero_energy(self):
        game = self._extended_session(71400602)
        prison = self.add(game.engine, "Static Prison", seat="A", zone="hand", ref="prison")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", ref="bears")
        game.state.players["A"].mana_pool["W"] = 1
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)

        res = game.act("pilot:A", {"action_id": f"cast:{prison.ref}", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.resolve(game)
        pending = game.state.pending_decision
        if pending is not None and pending.kind != "priority":
            self.assertTrue(game.act("pilot:A", {"action_id": "choose", "targets": [bears.ref]}).ok)
            self.resolve(game)
        else:
            self.resolve(game)

        self.assertEqual("exile", game.state.cards[bears.object_id].zone)
        # Spend both energy counters via two real first-main payments (2 -> 1 -> 0).
        for expected_after in (1, 0):
            pending = self._advance_to_event(
                game,
                lambda g: g.state.pending_decision is not None
                and g.state.pending_decision.kind == "semantic.choice"
                and g.state.active_player == "A",
            )
            self.assertIsNotNone(pending)
            res_pay = game.act("pilot:A", {"action_id": "choose", "choice": "pay"})
            self.assertTrue(res_pay.ok, res_pay.summary)
            self.assertEqual(expected_after, game.state.players["A"].energy)
            self.assertEqual("battlefield", game.state.cards[prison.object_id].zone)
        # Next real first main phase with 0 energy -> auto-sacrifice without prompt!
        self._advance_to_event(
            game,
            lambda g: g.state.cards[prison.object_id].zone == "graveyard",
        )
        self.assertEqual("graveyard", game.state.cards[prison.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)
