"""P1 unlock owner tests for Poison the Cup (foretold cast-fact condition)."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.foretold_spell_conditions import (
    FORETOLD_CAST_CAPABILITY,
    FORETOLD_CAST_FACT,
    FORETOLD_CAST_MECHANIC,
    FORETOLD_CAST_VERSION,
    ForetoldCastCondition,
    foretold_condition_node_capabilities,
    foretold_condition_runtime_dependencies,
    validate_foretold_instruction,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _extended_registry(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template = next(c for c in raw["capabilities"] if c["id"] == "resolution.effect.fixed_cast_fact")
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != FORETOLD_CAST_CAPABILITY]
    raw["capabilities"].append({
        **template,
        "id": FORETOLD_CAST_CAPABILITY,
        "status": "trusted",
        "applicability": {
            "summary": "Select one fixed additional result from the stack object's sealed was_foretold cast fact after its independently closed mandatory prefix.",
            "inputs": ["resolving ordinary spell with sealed was_foretold boolean", "closed mandatory prefix", "closed nontargeted fixed conditional result"],
            "outputs": ["optional conditional continuation gated strictly on was_foretold(item)", "exact replay"],
            "exclusions": ["instead replacement clauses", "targeted conditional results", "nested conditional programs"],
        },
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1PoisonTheCupTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-poison-cup.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-poison-cup.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Poison the Cup fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Swamp", 15), DeckEntry("Plains", 15)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _extended_session(self, seed: int):
        game = self.session(seed)
        game.engine.capabilities = self.extended_registry
        game.state.config.semantic_policy = "trusted_only"
        # Re-register Poison the Cup under extended registry semantics.
        rec = self.db.lookup("Poison the Cup", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def test_fam_p1_poison_the_cup_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Poison the Cup", fuzzy=False)
        # Registered default registry compiles exact; removing the capability must still fail closed.
        default_ir = compile_oracle_card(
            rec,
            capability_registry=self.default_registry,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != FORETOLD_CAST_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec,
            capability_registry=stripped,
            capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        blockers = [b for r in ir.material_residuals for b in r.blockers]
        self.assertIn(f"capability:missing:{FORETOLD_CAST_CAPABILITY}", blockers)
        compiled = compile_best_available_card_program(
            self.db, rec, semantic_registry=self.semantics,
            capability_registry=stripped, capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled, capability_registry=stripped, profile="commander_duel",
        )
        self.assertFalse(binding["strict_capability_ready"])

    def test_fam_p1_poison_the_cup_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Poison the Cup", fuzzy=False)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        programs = generated_programs(
            self.db, rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        )
        self.assertEqual(2, len(programs))
        self.assertTrue(all(p.trust_level == "trusted" for p in programs))
        compiled = compile_best_available_card_program(
            self.db, rec, semantic_registry=self.semantics,
            capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled, capability_registry=self.extended_registry, profile="commander_duel",
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])

        # Demoting foretold_cast_fact must fail closed.
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        template = next(c for c in raw["capabilities"] if c["id"] == "resolution.effect.fixed_cast_fact")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != FORETOLD_CAST_CAPABILITY]
        raw["capabilities"].append({**template, "id": FORETOLD_CAST_CAPABILITY, "status": "implemented"})
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        demoted_ir = compile_oracle_card(rec, capability_registry=demoted, capability_profile="commander_duel")
        self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_poison_the_cup_negative_guards(self):
        good = {
            "op": "apply_if_public_condition",
            "schema_version": FORETOLD_CAST_VERSION,
            "player": "$controller",
            "condition": ForetoldCastCondition().to_dict(),
            "cast_fact": FORETOLD_CAST_FACT,
            "effects": [{"op": "scry", "player": "$controller", "count": 2}],
            "mechanic_ids": ["scry"],
            "prefix_mechanic_ids": ["destroy", "cr-115-targets"],
        }
        validate_foretold_instruction(good)
        for bad in (
            {**good, "cast_fact": "$context.kicked"},
            {**good, "cast_fact": 1},
            {**good, "schema_version": 2},
            {**good, "effects": [{"op": "destroy", "card": "$target.0"}]},
            {**good, "effects": [good]},
        ):
            with self.assertRaises(ValueError):
                validate_foretold_instruction(bad)

        # Reject targeted conditional body.
        self.assertEqual(
            (),
            foretold_condition_node_capabilities(
                (good,),
                {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1},
                (FORETOLD_CAST_MECHANIC, "fixed-resolution-public-condition", "scry"),
            ),
        )
        # Non-spell event fails closed.
        fake_trigger = SimpleNamespace(
            effects=(good,),
            target_schema=None,
            coverage=(FORETOLD_CAST_MECHANIC,),
            ability_id="trigger:front:n1",
            event="permanent.enter.self",
            active_zone="battlefield",
            cost_schema=None,
            event_condition=None,
            handlers=(),
        )
        with self.assertRaises(ValueError):
            foretold_condition_runtime_dependencies(fake_trigger)

    def test_fam_p1_poison_the_cup_cast_normally_skips_scry_and_replays(self):
        game = self._extended_session(71400201)
        cup = self.add(game.engine, "Poison the Cup", seat="A", zone="hand", ref="cup-normal")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="cup-bear-1")
        # Save top1 ref on the normal test too
        top1 = self.add(game.engine, "Swamp", seat="A", zone="library", ref="lib-1")
        self.add(game.engine, "Plains", seat="A", zone="library", ref="lib-2")
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"B": 2, "C": 1})

        # Save library order before casting normally.
        lib_before = list(game.state.players["A"].zones["library"])
        cast = game.act("pilot:A", {"action": "cast", "card": cup.ref, "targets": [bear.ref]})
        self.assertTrue(cast.ok, cast.summary)
        self.resolve(game)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual("priority", game.packet("pilot:A", full=True)["decision"]["ctx"].get("kind", "priority"))
        self.assertEqual(lib_before, list(game.state.players["A"].zones["library"]))
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)

    def test_fam_p1_poison_the_cup_foretold_scriess_2_and_replays(self):
        game = self._extended_session(71400202)
        cup = self.add(game.engine, "Poison the Cup", seat="A", zone="hand", ref="cup-ft")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="cup-bear-2")
        top1 = self.add(game.engine, "Swamp", seat="A", zone="library", ref="ft-lib-1")
        top2 = self.add(game.engine, "Plains", seat="A", zone="library", ref="ft-lib-2")
        self.prepare(game, actor="A", active="A", mana={"C": 2})
        # Foretell from hand for {2}.
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        foretell_action = next(a for a in actions if "foretell" in str(a.get("id", "")).lower() or "foretell" in str(a.get("label", "")).lower())
        res = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": foretell_action["id"]})
        self.assertEqual("exile", game.state.cards[cup.object_id].zone)

        # Advance turn so foretold card may be cast on a later turn (CR 702.143a).
        from common import advance_fixture_turn
        advance_fixture_turn(game.engine)
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"B": 1, "C": 1})
        exiled_id = game.state.players["A"].zones["exile"][0]
        cup_exiled = game.state.cards[exiled_id]
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_action = next(
            a for a in actions
            if any(opt.get("id") == "foretell" for opt in a.get("cost_options", ()))
            and a.get("card") == cup_exiled.ref
        )
        cast = scenario.accepted_action(self, game.act,
            "pilot:A",
            {"action_id": cast_action["id"], "cost_option": "foretell", "targets": [bear.ref]},
        )
        self.assertTrue(game.state.stack[-1].context.get("was_foretold"))
        # Resolve Poison the Cup -> destroys bear AND opens scry 2 pending semantic choice!
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        scry_refs = [game.state.cards[oid].ref for oid in game.state.players["A"].zones["library"][-2:]]
        # Privacy: opponent cannot see scryed card refs in their packet.
        opp_packet = json.dumps(game.packet("pilot:B", full=True))
        for ref in scry_refs:
            self.assertNotIn(ref, opp_packet)
        # Replay mid-scry preserves the exact pending choice.
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)
        # Complete scry 2 putting both cards on bottom (negative: wrong seat rejected).
        wrong = game.act("pilot:B", {"action_id": "choose", "cards": {"top": [], "bottom": scry_refs}})
        self.assertFalse(wrong.ok)
        done = game.act("pilot:A", {"action_id": "choose", "cards": {"top": [], "bottom": scry_refs}})
        self.assertTrue(done.ok, done.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(scry_refs, [game.state.cards[oid].ref for oid in game.state.players["A"].zones["library"][:2]])
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
