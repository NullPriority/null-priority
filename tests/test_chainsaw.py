"""Chainsaw binds an optional single creature before dealing ordinary fixed damage."""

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


CHAINSAW = "Chainsaw"
COMMANDER = "Isamaru, Hound of Konda"


class ChainsawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER, "Grizzly Bears"},
            "activation-result-views-cards.json": {"Sol Ring"},
        }
        files = [ROOT / "tests/fixtures/chainsaw-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "chainsaw.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CHAINSAW, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_chainsaw_target_is_optional_and_a_real_death_updates_equipped_power(self):
        for selected in (False, True):
            with self.subTest(selected=selected):
                game = self.session(626931 + selected)
                original = self.add(game.engine, CHAINSAW, zone="hand", ref="chainsaw-original")
                recipient = self.add(game.engine, "Grizzly Bears", ref="chainsaw-equipped-bear")
                victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="chainsaw-victim")
                forbidden = self.add(game.engine, "Sol Ring", seat="B", ref="chainsaw-forbidden-noncreature")
                self.assert_closed(game, original)
                self.prepare(game, mana={"C": 4, "R": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", original, reserve={"C": 3})
                self.resolve_top(game)
                self.until(game, lambda s: s.state.pending_decision.kind == "semantic.target")
                game = self.replay(game, load=True)
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:A", {"action_id": "choose", "targets": [forbidden.ref]})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [victim.ref] if selected else [])
                self.settle(game)
                self.assertEqual("graveyard" if selected else "battlefield", game.state.cards[victim.object_id].zone)
                self.assertEqual(int(selected), game.state.cards[original.object_id].counters.get("rev", 0))
                self.priority(game, "A")
                offer = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                             if row["id"].startswith("activate:" + original.ref + ":"))
                result = game.act("pilot:A", {"action_id": offer["id"], "targets": [recipient.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.settle(game)
                self.assertEqual(2 + int(selected), game.engine._numeric_stat(recipient.object_id, "power"))
                self.replay(game, load=True)

    def test_chainsaw_requires_the_exact_single_optional_creature_schema(self):
        import _quorune_rules_native as native
        from quorune.rules.damage_capability_shapes import fixed_damage_node_capabilities

        card = self.db.lookup(CHAINSAW, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "permanent.enter.self")
        self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"],
                          "types_any": ["creature"], "up_to": 1}, trigger.target_schema)
        for invalid in (True, 2):
            self.assertEqual((), fixed_damage_node_capabilities(
                effects=trigger.effects, target_schema={**trigger.target_schema, "up_to": invalid},
                mechanic_ids=trigger.mechanics))
        native_bindings = native.DamageEventBindings

        class WithdrawOptionalCreature:
            def __getattr__(self, name):
                return getattr(native_bindings, name)

            def optional_creature_recipient(self, _):
                return False

        with patch.object(native, "DamageEventBindings", WithdrawOptionalCreature()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
