"""P1 slice W18 Wave 5: Caesar, Legion's Emperor (reflexive sacrifice choose-two modal attack trigger)."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.reflexive_trigger_model import (
    MODAL_REFLEXIVE_PROGRAM_VERSION,
    MODAL_REFLEXIVE_SACRIFICE_CAPABILITY,
    ReflexiveTriggerProgram,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Caesar, Legion's Emperor"
PROFILE = "commander_review"


def _extended_registry(base_registry: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    tpl = next(e for e in raw["capabilities"] if e["id"] == "trigger.reflexive.selected_sacrifice")
    raw["capabilities"] = [e for e in raw["capabilities"] if e["id"] != MODAL_REFLEXIVE_SACRIFICE_CAPABILITY]
    raw["capabilities"].append(dict(tpl, id=MODAL_REFLEXIVE_SACRIFICE_CAPABILITY, status="trusted"))
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base_registry.evidence_fingerprint)
    return extended


class CaesarLegionsEmperorTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-res3p-caesar.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-res3p-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.registry = _extended_registry(cls.default_registry)
        cls.deck = DeckDefinition(
            "P1 W18 Caesar fixture",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_default_fails_closed_extended_exact_and_model_validation(self):
        rec = self.db.lookup(CARD, fuzzy=False)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [e for e in raw["capabilities"] if e["id"] != MODAL_REFLEXIVE_SACRIFICE_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        default_ir = compile_oracle_card(rec, capability_registry=stripped, capability_profile=PROFILE)
        self.assertEqual("partial", default_ir.status)
        self.assertEqual(1, len(default_ir.material_residuals))
        self.assertEqual(
            (f"capability:missing:{MODAL_REFLEXIVE_SACRIFICE_CAPABILITY}",),
            default_ir.material_residuals[0].blockers,
        )

        default_exact_ir = compile_oracle_card(rec, capability_registry=self.default_registry, capability_profile=PROFILE)
        self.assertEqual("exact", default_exact_ir.status, default_exact_ir.material_residuals)

        ext_ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ext_ir.status, ext_ir.material_residuals)
        self.assertEqual((), ext_ir.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertEqual(1, len(progs))
        prog = progs[0]
        self.assertEqual("trusted", prog.trust_level)
        self.assertIn(MODAL_REFLEXIVE_SACRIFICE_CAPABILITY, prog.capability_dependencies)
        self.assertIn("choice.modal.fixed_nonrepeating", prog.capability_dependencies)
        self.assertIn("cost.sacrifice.another_fixed_resolution", prog.capability_dependencies)
        self.assertIn("token.creation.fixed_attacking_definition", prog.capability_dependencies)
        self.assertIn("quantity_expression.public_query_effect_amount", prog.capability_dependencies)

        # Historical schema versions still reject empty effects.
        for ver in (1, 2, 3):
            with self.assertRaises(ValueError):
                ReflexiveTriggerProgram(
                    effects=(),
                    target_schema={"modes": {}},
                    mechanic_ids=("fixed-nonrepeating-modal",),
                    schema_version=ver,
                )
        # Modal v4 rejects nonempty effects or missing fixed-nonrepeating-modal mechanic.
        with self.assertRaises(ValueError):
            ReflexiveTriggerProgram(
                effects=({"op": "draw", "player": "$controller", "count": 1},),
                target_schema={"modes": {}},
                mechanic_ids=("fixed-nonrepeating-modal",),
                schema_version=MODAL_REFLEXIVE_PROGRAM_VERSION,
            )
        with self.assertRaises(ValueError):
            ReflexiveTriggerProgram(
                effects=(),
                target_schema={"modes": {}},
                mechanic_ids=("cr-121-drawing-a-card",),
                schema_version=MODAL_REFLEXIVE_PROGRAM_VERSION,
            )

    def test_attack_sacrifice_other_creature_chooses_two_modes_and_replays(self):
        game = self.session(18580001)
        caesar = self.add(game.engine, CARD, seat="A")
        fodder = self.add(game.engine, "Grizzly Bears", seat="A")
        self.assert_closed(game, caesar)
        self.assert_closed(game, fodder)
        start_life_b = game.state.players["B"].life
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(caesar, "B")])

        # Resolve attack trigger -> optional sacrifice choice (must exclude Caesar itself).
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        choice_schema = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertIn(fodder.ref, choice_schema["legal_refs"])
        self.assertNotIn(caesar.ref, choice_schema["legal_refs"])

        # Sacrifice Grizzly Bears -> queues reflexive choose-two modal trigger.
        res = game.act("pilot:A", {"action_id": "choose", "cards": [fodder.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("graveyard", game.state.cards[fodder.object_id].zone)

        # Next decision: choose two modes (mode_1: two 1/1 Soldier tokens + mode_3: damage = token count to B).
        modal_dec = self.resolve(game)
        self.assertIsNotNone(modal_dec)
        res = game.act("pilot:A", {"action_id": "choose", "modes": ["mode_1", "mode_3"], "targets": ["B"]})
        self.assertTrue(res.ok, res.summary)

        # Choose what each entering tapped-and-attacking Soldier token is attacking.
        atk_dec = self.resolve(game)
        self.assertIsNotNone(atk_dec)
        self.assertEqual("semantic.choice", atk_dec.kind)
        res = game.act("pilot:A", {"action_id": "choose", "attacking": {"attacking:0": "B", "attacking:1": "C"}})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(game))

        soldiers = [
            c for c in game.state.cards.values()
            if c.is_token and c.zone == "battlefield" and c.controller == "A"
        ]
        self.assertEqual(2, len(soldiers))
        self.assertTrue(all(s.tapped for s in soldiers))
        # Mode 1 created 2 tokens BEFORE Mode 3 counted creature tokens you control -> 2 damage to B!
        self.assertEqual(start_life_b - 2, game.state.players["B"].life)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_decline_sacrifice_does_not_queue_reflexive_modal(self):
        game = self.session(18580002)
        caesar = self.add(game.engine, CARD, seat="A")
        fodder = self.add(game.engine, "Grizzly Bears", seat="A")
        self.assert_closed(game, caesar)
        self.assert_closed(game, fodder)
        start_life_b = game.state.players["B"].life
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(caesar, "B")])

        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        res = game.act("pilot:A", {"action_id": "decline"})
        if not res.ok:
            res = game.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[fodder.object_id].zone)
        self.assertEqual(start_life_b, game.state.players["B"].life)
