import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from common import ROOT
import test_boast_restrictions as helpers
from test_fixed_mana_abilities import record
from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.scalar_effect_amount_model import PAID_ACTIVATION_DAMAGE_MANA_VALUE_CAPABILITY
from scripts.build_test_database import build_fixture_database


class ArtifactDamageTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = helpers.BoastRestrictionTests.session
    prepare = helpers.BoastRestrictionTests.prepare
    add = helpers.BoastRestrictionTests.add
    checkpoint = helpers.BoastRestrictionTests.checkpoint
    replay = helpers.BoastRestrictionTests.replay
    resolve = helpers.BoastRestrictionTests.resolve
    assert_closed = helpers.BoastRestrictionTests.assert_closed
    reject = helpers.BoastRestrictionTests._reject_broadside

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        path = Path(cls.temp.name) / "artifact.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "boast-restriction-cards.json", "precons-wave3-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = helpers.DeckDefinition("Artifact damage", [
            helpers.DeckEntry("Generic Bound Commander", 1, "commander"),
            helpers.DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_artifact_cost_and_self_payment(self):
        for self_pay, amount in ((True, 8), (False, 1)):
            with self.subTest(self_pay=self_pay):
                session = self.session(751192)
                source = self.add(session.engine, "Bosh, Iron Golem", ref="golem")
                self.assert_closed(session, source)
                payment = self.add(session.engine, "Sol Ring", ref="ring")
                foreign = self.add(session.engine, "Sol Ring", seat="B", ref="foreign")
                bear = self.add(session.engine, "Grizzly Bears", ref="bear")
                scenario.prepare_checkpoint(self, session, mana={"R": 4})
                ability, = session.engine._activated_abilities(source)
                paid = source if self_pay else payment
                cmd = {"action_id": f"activate:{source.ref}:{ability.ability_id}",
                       "targets": ["D"], "cost_objects": [paid.ref], "pay": "auto"}
                for refs in ([foreign.ref], [bear.ref], [payment.ref, source.ref]):
                    self.reject(session, "A", {**cmd, "cost_objects": refs})
                self.reject(session, "A", {**cmd, "targets": [foreign.ref]})
                result = session.act("pilot:A", cmd)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", session.state.cards[paid.object_id].zone)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(40 - amount, session.state.players["D"].life)
                self.replay(session)

    def test_closed_price_and_withdrawal(self):
        text = ("Trample\n{3}{R}, Sacrifice an artifact: Relic deals damage equal to the "
                "sacrificed artifact's mana value to any target.")

        def status(line, registry):
            witness = replace(record(line, name="Relic, Test Golem"), type_line="Legendary Artifact Creature — Golem")
            return compile_oracle_card(witness, capability_registry=registry, capability_profile="commander_review").status

        self.assertEqual("exact", status(text, self.registry))
        for variant in (text.replace("{R}", "{U}"), text.replace("Relic deals", "Other deals"),
                        text.replace("mana value", "power")):
            self.assertNotEqual("exact", status(variant, self.registry))
        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        cap = next(row for row in data["capabilities"] if row["id"] == PAID_ACTIVATION_DAMAGE_MANA_VALUE_CAPABILITY)
        cap.update(status="blocked", blockers=["Withdrawn for test"])
        registry = CapabilityRegistry(data)
        registry.mark_evidence_verified("0" * 64)
        self.assertNotEqual("exact", status(text, registry))
