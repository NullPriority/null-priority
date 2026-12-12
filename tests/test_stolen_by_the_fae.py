"""Cast-X creature return and token creation through trusted Commander actions."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_granted_skulk import record

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


NAME = "Stolen by the Fae"
PROFILE = "commander_review"
TEXT = (
    "Return target creature with mana value X to its owner's hand. "
    "You create X 1/1 blue Faerie creature tokens with flying."
)


class StolenByTheFaeCompilerTests(unittest.TestCase):
    def test_exact_target_and_quantity_share_the_announced_value(self):
        from quorune.query_effect_amount_model import CastXAmountSpec
        from quorune.rules.announced_mana_value_target import (
            CAST_X_EQUALITY_CAPABILITY,
            bind_announced_mana_value_limit,
        )

        registry = load_default_capability_registry()

        def compile_text(text, cost="{X}{U}{U}"):
            return compile_oracle_card(
                replace(record(text, "Sorcery"), mana_cost=cost, mana_value=2),
                capability_registry=registry,
                capability_profile=PROFILE,
            )

        ir = compile_text(TEXT)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.target_schema)
        self.assertEqual(["bounce", "create_token"], [effect["op"] for effect in node.effects])
        self.assertEqual(CastXAmountSpec().to_dict(), node.effects[1]["quantity"])
        self.assertIn(CAST_X_EQUALITY_CAPABILITY, node.capability_dependencies)
        bound = bind_announced_mana_value_limit(node.target_schema, 2)
        self.assertEqual(["creature"], bound["types_any"])
        self.assertEqual(2, bound["mana_value"])

        for near in (
            TEXT.replace("mana value X", "mana value X or less"),
            TEXT.replace("You create X", "Its controller creates X"),
            TEXT.replace("You create X", "You may create X"),
        ):
            with self.subTest(near=near):
                self.assertTrue(compile_text(near).material_residuals)
        self.assertTrue(compile_text(TEXT, "{U}{U}").material_residuals)
        sibling = "Return target nonland permanent with mana value X to its owner's hand. Draw a card."
        sibling_ir = compile_text(sibling)
        self.assertEqual("exact", sibling_ir.status, sibling_ir.material_residuals)


class StolenByTheFaeNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "stolen-by-the-fae.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "announced-mana-value-target-cards.json",
            fixtures / "stolen-by-the-fae-cards.json",
        ], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Creature return witness", [
            DeckEntry(commander, 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def start(self, seed):
        session = self.session(seed)
        spell = self.add(session.engine, NAME, zone="hand")
        target = self.add(session.engine, "Grizzly Bears", seat="B")
        session.state.config.semantic_policy = "trusted_only"
        self.prepare(session, mana={"U": 2, "C": 3})
        self.assert_closed(session, spell)
        return session, spell, target

    def test_cast_rejects_wrong_value_and_nontype_then_returns_to_owner_and_creates_faeries(self):
        session, spell, target = self.start(651_010)
        artifact = self.add(session.engine, "Copper Vault", seat="C")
        session.engine.change_control(target.object_id, "A", reason="Separate owner and controller")
        self.checkpoint(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"] == "cast:" + spell.ref)
        self.assertEqual({"minimum": 2, "maximum": 2}, action["target_schema"]["x_bounds_by_ref"][target.ref])
        self.assertNotIn(artifact.ref, action["target_schema"]["legal_refs"])

        request = {"action_id": action["id"], "targets": [target.ref], "pay": "auto", "x": 2}
        for changed in ({"x": 1}, {"x": 3}, {"targets": [artifact.ref]}):
            with self.subTest(changed=changed):
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", {**request, **changed}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))

        result = session.act("pilot:A", request)
        self.assertTrue(result.ok, result.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertIn(target.object_id, session.state.players["B"].zones["hand"])
        tokens = [card for card in session.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(2, len(tokens))
        for token in tokens:
            self.assertEqual("A", token.controller)
            self.assertEqual("Faerie Token", token.printed_name)
            characteristics = session.engine._copyable_characteristics(token)
            self.assertIn("U", characteristics["colors"])
            self.assertIn("flying", {keyword.casefold() for keyword in characteristics["keywords"]})
            self.assertEqual(1, session.engine._numeric_stat(token.object_id, "power"))
            self.assertEqual(1, session.engine._numeric_stat(token.object_id, "toughness"))
        self.replay(session, load=True)

    def test_losing_the_only_target_prevents_the_tokens(self):
        session, spell, target = self.start(651_011)
        response = self.add(session.engine, "Unsummon", seat="B", zone="hand")
        session.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(session)
        result = session.act("pilot:A", {
            "action_id": "cast:" + spell.ref, "targets": [target.ref], "x": 2, "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        self.priority(session, "B")
        result = session.act("pilot:B", {
            "action_id": "cast:" + response.ref, "targets": [target.ref], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertIn(spell.object_id, session.state.players["A"].zones["graveyard"])
        self.assertIn(target.object_id, session.state.players["B"].zones["hand"])
        self.assertFalse(any(card.is_token for card in session.state.cards.values()))
        self.replay(session, load=True)
