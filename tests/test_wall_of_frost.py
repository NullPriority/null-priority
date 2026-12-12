"""CR 509.1 and 502.2: a block can restrict an untap without tapping either creature."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.tap_state import NEXT_UNTAP_PROHIBITION_ANNOTATION
from scripts.build_test_database import build_fixture_database


class WallOfFrostTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "wall-of-frost.sqlite3"
        fixture = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixture / "bound-effect-program-cards.json",
            fixture / "qualified-block-pair-cards.json",
            fixture / "wall-of-frost-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Wall of Frost", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                              DeckEntry("Generic Bound Plains", 30)], ["Isamaru, Hound of Konda"],
        )

    def test_exact_restriction_uses_only_the_original_block_counterpart(self):
        wall = self.db.lookup("Wall of Frost")
        ir = compile_oracle_card(wall, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "creature.blocks")
        self.assertIsNone(trigger.target_schema)
        self.assertEqual(({"op": "prohibit_next_untap", "card": "$event.block_counterpart"},), trigger.effects)
        self.assertIn("untap.step.prohibit_next_controller", trigger.capability_dependencies)
        self.assertNotIn("permanent.tap.effect", trigger.capability_dependencies)

        changed = replace(wall, oracle_text=wall.oracle_text.replace("next untap step", "next two untap steps"))
        self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)

    def test_block_restricts_the_attacker_without_tapping_it_and_replays(self):
        for name, expected_tapped in (("Wall of Frost", False), ("Vertigo Spawn", True)):
            with self.subTest(blocker=name):
                game = self.session(50950201)
                attacker = self.add(game.engine, "Generic Bound Body", ref="frost-attacker")
                bystander = self.add(game.engine, "Generic Bound Body", ref="frost-bystander")
                wall = self.add(game.engine, name, seat="B", ref="frost-blocker")
                for card in (attacker, bystander):
                    card.acquired_control_turn_count = -1
                self.assert_closed(game, wall)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(attacker, "B"), (bystander, "B")])
                self.until(game, lambda session: session.state.pending_decision.kind == "combat.blockers")

                command = {"action_id": "block", "blocks": {wall.ref: attacker.ref}}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:C", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:B", command)
                self.assertTrue(result.ok, result.summary)
                self.until(game, lambda session: len(session.state.stack) == 1 and not session.state.pending_trigger_batches)
                stack_item, = game.state.stack
                self.assertFalse(stack_item.targets)
                self.assertEqual(attacker.logical_object_id, stack_item.context["block_counterpart_recipient"]["logical_object_id"])
                self.assertFalse(game.state.cards[attacker.object_id].tapped)

                game = self.replay(game, load=True)
                self.resolve_top(game)
                recipient = game.state.cards[attacker.object_id]
                self.assertEqual(expected_tapped, recipient.tapped)
                self.assertIs(recipient.annotations[NEXT_UNTAP_PROHIBITION_ANNOTATION], True)
                self.assertIn(recipient.object_id, game.state.combat.attackers)
                self.assertNotIn(NEXT_UNTAP_PROHIBITION_ANNOTATION, game.state.cards[bystander.object_id].annotations)
                self.replay(game, load=True)
