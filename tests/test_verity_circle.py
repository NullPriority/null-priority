"""Verity Circle watches real opponent tap transitions outside attack declaration."""

import scenario_protocol_fixture as scenario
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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CIRCLE = "Verity Circle"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"
PROFILE = "commander_review"


class VerityCircleTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "verity.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/verity-circle-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CIRCLE, [DeckEntry(COMMANDER, 1, "commander"),
                                           DeckEntry(FILLER, 30)], [COMMANDER])

    def _actions(self, game, seat):
        self.priority(game, seat)
        return game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _tap_elf_for_green(self, game, seat, elf):
        action, = (row for row in self._actions(game, seat)
                   if row.get("source") == elf.ref and row.get("mana_ability"))
        result = game.act(f"pilot:{seat}", {"action_id": action["id"], "mana_output": {"G": 1}})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[elf.object_id].tapped)

    def _draw_choice(self, game, option):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        command = {"action_id": "choose", "choice": option}
        prior = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(prior, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        return game

    def test_verity_distinguishes_attack_declaration_from_a_later_tap_and_offers_optional_draw(self):
        game = self.session(7103615)
        circle = self.add(game.engine, CIRCLE, ref="verity-circle")
        own = self.add(game.engine, "Llanowar Elves", ref="verity-own-elf")
        other = self.add(game.engine, "Llanowar Elves", seat="B", ref="verity-foreign-elf")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="verity-bear")
        vigilant = self.add(game.engine, "Sentinel Spider", seat="B", ref="verity-vigilance")
        for index in range(5):
            self.add(game.engine, "Island", ref=f"verity-island-{index}")
        for body in (own, other, bear, vigilant):
            body.acquired_control_turn_count = -1
        hidden = self.add(game.engine, "Grizzly Bears", zone="library", ref="verity-private-top")
        self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][-1])
        scenario.prepare_checkpoint(self, game, circle, active="B")
        hand = len(game.state.players["A"].zones["hand"])

        self._tap_elf_for_green(game, "A", own)
        self.assertEqual(0, self.trigger_count(game, circle))
        self._tap_elf_for_green(game, "B", other)
        self.assertEqual(1, self.trigger_count(game, circle))
        game = self._draw_choice(game, "decline")
        self.assertEqual(hand, len(game.state.players["A"].zones["hand"]))

        self.until(game, lambda state: state.state.pending_decision is not None
                   and state.state.pending_decision.kind == "combat.attackers")
        attackers = {"action_id": "attack", "attackers": {bear.ref: "C", vigilant.ref: "C"}}
        result = game.act("pilot:B", attackers)
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[bear.object_id].tapped)
        self.assertFalse(game.state.cards[vigilant.object_id].tapped)
        self.assertEqual(0, self.trigger_count(game, circle))

        activation, = (row for row in self._actions(game, "A")
                       if row["id"].startswith(f"activate:{circle.ref}:"))
        result = game.act("pilot:A", {"action_id": activation["id"], "targets": [vigilant.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[vigilant.object_id].tapped)
        self.assertIn(vigilant.object_id, game.state.combat.attackers)
        self.assertEqual(1, self.trigger_count(game, circle))
        game = self._draw_choice(game, "apply")
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        current = game.state.cards[hidden.object_id]
        self.assertEqual("hand", current.zone)
        self.assertNotIn(current.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_verity_preserves_the_exact_nondeclaration_predicate_and_withdraws_its_owner(self):
        card = self.db.lookup(CIRCLE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "permanent.tap")
        self.assertIsNone(trigger.target_schema)
        self.assertIn({"field": "declared_attacker", "op": "eq", "value": False},
                      trigger.event_condition["all"])
        self.assertEqual("offer_optional_effect", trigger.effects[0]["op"])
        with patch("quorune.compiler.fixed_counter_trigger_nodes._opponent_creature_nondeclaration_tap_draw",
                   return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
        broad = replace(card, oracle_text=card.oracle_text.replace(", if it isn't being declared as an attacker", ""))
        broad_ir = compile_oracle_card(broad, **options)
        self.assertNotIn(trigger.template_id, {node.template_id for node in broad_ir.faces[0].nodes})
        for result in ("draw a card. Rewrite history.", "draw a card for each tapped creature."):
            with self.subTest(result=result):
                changed = replace(card, oracle_text=card.oracle_text.replace("draw a card.", result))
                rejected = compile_oracle_card(changed, **options)
                self.assertTrue(rejected.material_residuals)
                self.assertNotIn(trigger.template_id, {node.template_id for node in rejected.faces[0].nodes})
