"""The equipped creature's original graveyard incarnation returns to its owner."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opposing_death_delayed_return import (
    EQUIPPED_DEATH_DELAYED_RETURN_CAPABILITY, EQUIPPED_DEATH_DELAYED_RETURN_VERSION,
    equipped_death_delayed_return_condition,
)
from scripts.build_test_database import build_fixture_database


ORB = "Resurrection Orb"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class ResurrectionOrbTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "resurrection-orb.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/resurrection-orb-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(ORB, [DeckEntry(COMMANDER, 1, "commander"),
                                        DeckEntry(FILLER, 30)], [COMMANDER])

    def _equip(self, game, orb, creature):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith(f"activate:{orb.ref}:"))
        result = game.act("pilot:A", {"action_id": action["id"], "targets": [creature.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        self.assertEqual(creature.object_id, game.state.cards[orb.object_id].attached_to)

    def test_orb_returns_to_the_owner_after_equipment_removal_and_ignores_a_departed_arrival(self):
        for mode in ("lose_equipment", "lose_arrival"):
            with self.subTest(mode=mode):
                game = self.session(7153657 + len(mode))
                orb = self.add(game.engine, ORB, ref="resurrection-orb")
                creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="resurrection-foreign-bear")
                theft = self.add(game.engine, "Act of Treason", zone="hand", ref="resurrection-theft")
                destroy = self.add(game.engine, "Murder", seat="B", zone="hand", ref="resurrection-destroy")
                name = "Disenchant" if mode == "lose_equipment" else "Cremate"
                response = self.add(game.engine, name, seat="C", zone="hand", ref="resurrection-response")
                self.assert_closed(game, orb)
                self.prepare(game, mana={"C": 6, "R": 1})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                game.state.players["C"].mana_pool.update({"C": 1, "W": 1, "B": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", theft, [creature.ref])
                self.settle(game)
                self.assertEqual("A", game.state.cards[creature.object_id].controller)
                self._equip(game, orb, creature)

                self.cast_for(game, "B", destroy, [creature.ref])
                self.resolve_top(game)
                departed = game.state.cards[creature.object_id]
                self.assertEqual(("graveyard", "B"), (departed.zone, departed.owner))
                self.assertEqual(1, self.trigger_count(game, orb))
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
                death_incarnation = departed.logical_object_id
                target = orb if mode == "lose_equipment" else departed
                self.cast_for(game, "C", response, [target.ref])
                self.settle(game)
                self.until(game, lambda state: state.state.step == "end_step" and bool(state.state.stack))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                returned = game.state.cards[creature.object_id]
                expected = ("battlefield", "B") if mode == "lose_equipment" else ("exile", "B")
                self.assertEqual(expected, (returned.zone, returned.controller))
                self.assertNotEqual(death_incarnation, returned.logical_object_id)
                if mode == "lose_equipment":
                    self.assertFalse(returned.tapped)
                    self.assertEqual("graveyard", game.state.cards[orb.object_id].zone)
                self.replay(game, load=True)

    def test_orb_requires_equipped_death_owner_return_and_exact_next_end_step(self):
        import _quorune_rules_native as native

        card = self.db.lookup(ORB, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes
                    if EQUIPPED_DEATH_DELAYED_RETURN_CAPABILITY in node.capability_dependencies)
        self.assertEqual(equipped_death_delayed_return_condition(), trigger.event_condition)
        self.assertEqual(EQUIPPED_DEATH_DELAYED_RETURN_VERSION, trigger.effects[0]["schema_version"])
        self.assertIsNone(trigger.target_schema)
        changed = replace(card, oracle_text=card.oracle_text.replace("its owner's control", "your control"))
        altered = compile_oracle_card(changed, **options)
        self.assertFalse(any(EQUIPPED_DEATH_DELAYED_RETURN_CAPABILITY in node.capability_dependencies
                             for node in altered.faces[0].nodes))
        compiler = native.OutcomeTemplates

        class WithdrawOwnerReturn:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def equipped_death_delayed_owner_return_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawOwnerReturn()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
