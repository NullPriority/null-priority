"""P1 unlock owner tests for Karn's Sylex (tapped entry, pay-life prohibition, X-MV exile sweep)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import ActivatedAbility
from quorune.activation_x import ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.activation.availability import activation_availability
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.cast_activation_life_prohibition import (
    CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY,
    CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER,
    cast_activate_life_payment_prohibited,
    cast_activate_life_prohibition_descriptor,
    decode_cast_activate_life_prohibition,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if demote is not None:
        for entry in raw["capabilities"]:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    tpl_x = next(c for c in raw["capabilities"] if c["id"] == "activation.mana_cost.announced_x")
    tpl_life = next(c for c in raw["capabilities"] if c["id"] == "life.change.prohibition.controller")
    sylex_ids = {ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY, CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY}
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in sylex_ids]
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
            **tpl_life,
            "id": CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY,
            "status": "implemented" if demote == CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY else "trusted",
            "applicability": {
                "summary": "Prohibit all players from paying life to cast spells or activate non-mana abilities while on battlefield.",
                "inputs": ["live battlefield permanent with static prohibition"],
                "outputs": ["cast/non-mana activation life-payment rejection", "mana abilities still allowed", "exact replay"],
                "exclusions": ["resolution-effect life payments", "mana abilities", "off-battlefield or phased-out sources"],
            },
        },
    ])
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1KarnsSylexTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-karns-sylex.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-karns-sylex.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Karn's Sylex fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 15), DeckEntry("Swamp", 15)],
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
        rec = self.db.lookup("Karn's Sylex", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def test_fam_p1_karns_sylex_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Karn's Sylex", fuzzy=False)
        default_ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        sylex_ids = {ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY, CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY}
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in sylex_ids]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)

    def test_fam_p1_karns_sylex_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Karn's Sylex", fuzzy=False)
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

        for cid in (CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY, ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_karns_sylex_negative_guards(self):
        good = cast_activate_life_prohibition_descriptor()
        self.assertEqual(CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER, good["handler_id"])
        self.assertEqual("any", decode_cast_activate_life_prohibition(good)["players"])
        for bad in (
            {**good, "schema_version": 2},
            {**good, "event": "resolve"},
            {**good, "condition": {"scope": "all", "players": "any"}},
            {**good, "extra": 1},
        ):
            with self.assertRaises(ValueError):
                decode_cast_activate_life_prohibition(bad)

    def test_fam_p1_karns_sylex_enters_tapped_blocks_life_payments_and_sweeps_mv_le_x(self):
        game = self._extended_session(71400901)
        sylex_hand = self.add(game.engine, "Karn's Sylex", seat="A", zone="hand", ref="sylex")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", ref="bears")
        giant = self.add(game.engine, "Hill Giant", seat="B", ref="giant")
        plains = self.add(game.engine, "Plains", seat="B", ref="b-plains")
        self.prepare(game, actor="A", active="A", mana={"C": 5})
        self.checkpoint(game)

        # In hand: life payment prohibition is NOT active.
        self.assertFalse(cast_activate_life_payment_prohibited(game.engine, "A"))
        self.assertFalse(cast_activate_life_payment_prohibited(game.engine, "B"))

        # Cast Karn's Sylex -> enters tapped -> prohibition is active for ALL players!
        cast = game.act("pilot:A", {"action_id": f"cast:{sylex_hand.ref}", "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertIsNone(self.resolve(game))
        sylex_card = game.state.cards[sylex_hand.object_id]
        self.assertEqual("battlefield", sylex_card.zone)
        self.assertTrue(sylex_card.tapped)
        self.assertTrue(cast_activate_life_payment_prohibited(game.engine, "A"))
        self.assertTrue(cast_activate_life_payment_prohibited(game.engine, "B"))

        # Non-mana ability with life payment is rejected; mana ability with life payment stays legal!
        nonmana = ActivatedAbility(
            ability_id="nm", line_index=0, oracle_line="Pay 1 life: Draw a card.",
            cost_text="Pay 1 life", effect_text="Draw a card.",
            zones=("battlefield",), mana={}, life_payment=1, mana_ability=False,
        )
        mana_ab = ActivatedAbility(
            ability_id="ma", line_index=0, oracle_line="Pay 1 life: Add {B}.",
            cost_text="Pay 1 life", effect_text="Add {B}.",
            zones=("battlefield",), mana={}, life_payment=1, mana_ability=True,
        )
        self.assertEqual(
            ("unpayable", "life_payment_prohibited"),
            activation_availability(game.engine, "B", game.state.cards[bears.object_id], nonmana),
        )
        self.assertEqual(
            "payable",
            activation_availability(game.engine, "B", game.state.cards[bears.object_id], mana_ab)[0],
        )

        # Advance through a real turn cycle so Karn's Sylex genuinely untaps on A's untap step!
        commands = {
            "priority": {"action_id": "pass"},
            "combat.attackers": {"action_id": "attack", "attackers": {}},
            "combat.blockers": {"action_id": "block", "blocks": {}},
        }
        start_turn = game.state.turn_sequence
        for _ in range(600):
            if (
                game.state.turn_sequence > start_turn
                and game.state.active_player == "A"
                and game.state.step == "main"
                and game.state.pending_decision is not None
                and game.state.pending_decision.kind == "priority"
                and game.state.priority_player == "A"
            ):
                break
            pending = game.state.pending_decision
            principal = game.pending_principals()[0]
            if pending.kind == "cleanup.discard":
                ctx = game.packet(principal, full=True)["decision"]["ctx"]
                cards = [row["id"] for row in ctx["hand"][:ctx["count"]]]
                res = game.act(principal, {"action_id": "discard", "cards": cards})
                self.assertTrue(res.ok, res.summary)
                continue
            self.assertIn(pending.kind, commands)
            res = game.act(principal, commands[pending.kind])
            self.assertTrue(res.ok, res.summary)
        self.assertFalse(game.state.cards[sylex_hand.object_id].tapped)
        self.prepare(game, actor="A", active="A", mana={"C": 2})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        sweep = next(a for a in actions if a.get("id", "").startswith(f"activate:{sylex_hand.ref}:"))
        act = game.act("pilot:A", {"action_id": sweep["id"], "x": 2, "pay": "auto"})
        self.assertTrue(act.ok, act.summary)
        self.assertEqual("exile", game.state.cards[sylex_hand.object_id].zone)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        # Once Sylex leaves the battlefield, the prohibition ends immediately!
        self.assertFalse(cast_activate_life_payment_prohibited(game.engine, "A"))

        self.assertIsNone(self.resolve(game))
        # MV <= 2 nonland (Grizzly Bears) destroyed; MV 4 (Hill Giant) & land (Plains) survive!
        self.assertEqual("graveyard", game.state.cards[bears.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[giant.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[plains.object_id].zone)

        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
