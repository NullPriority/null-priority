"""My Precious pays one ordinary Equip action with both mana and life."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


PRECIOUS = "My Precious"
COMMANDER = "Isamaru, Hound of Konda"


class MyPreciousTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
        }
        files = [ROOT / "tests/fixtures/my-precious-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "my-precious.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(PRECIOUS, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_precious_pays_both_costs_and_the_equipped_creature_cannot_be_blocked(self):
        game = self.session(8673473)
        equipment = self.add(game.engine, PRECIOUS, ref="precious-source")
        recipient = self.add(game.engine, "Grizzly Bears", ref="precious-recipient")
        other = self.add(game.engine, "Grizzly Bears", ref="precious-ordinary-attacker")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="precious-opponent-creature")
        recipient.acquired_control_turn_count = other.acquired_control_turn_count = -1
        self.assert_closed(game, equipment)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith("activate:" + equipment.ref + ":"))
        before = authoritative_state_hash(game.state)
        command = {"action_id": offer["id"], "targets": [recipient.ref], "pay": "auto"}
        self.assertFalse(game.act("pilot:A", {**command, "targets": [blocker.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        life = game.state.players["A"].life
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual((0, life - 2), (game.state.players["A"].mana_pool.get("C", 0), game.state.players["A"].life))
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual(recipient.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertIn("hexproof", game.engine._combat_keywords(game.state.cards[recipient.object_id]))
        self.attack(game, [(recipient, "B"), (other, "B")])
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.blockers")
        before = authoritative_state_hash(game.state)
        invalid = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: recipient.ref}})
        self.assertFalse(invalid.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        valid = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: other.ref}})
        self.assertTrue(valid.ok, valid.summary)
        self.replay(game, load=True)

    def test_precious_uses_the_exact_printed_mixed_equip_price_and_retains_adventure(self):
        import _quorune_rules_native as native

        card = self.db.lookup(PRECIOUS, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        equip, = (node for face in ir.faces for node in face.nodes if node.event == "activate")
        self.assertEqual((2, 2), (equip.cost["mana"]["GENERIC"], equip.cost["life_payment"]))
        self.assertTrue(any(node.event == "resolve" for node in ir.faces[-1].nodes))
        compiler = native.AttachmentReassignment

        class WithdrawMixedEquip:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def fixed_mixed_mana_life_equip_price(self, _):
                return None

        with patch.object(native, "AttachmentReassignment", WithdrawMixedEquip()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
