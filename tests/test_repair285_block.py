import json
import unittest
from unittest.mock import patch

import test_opponent_block_control as delegated
import test_impl241_02 as entry
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.errors import GameRuleError
from quorune.rules.opponent_block_control import commit_accepted_block_payment
from quorune.zone_transitions import ZoneTransitionOwner


class PaymentTests(InheritedNativeFixture, unittest.TestCase):
    scene = delegated.OpponentBlockControlTests.scene

    @classmethod
    def setUpClass(cls):
        build = delegated.build_fixture_database

        def extend(paths, database):
            data = json.loads(paths[0].read_bytes())
            for file, name in (("ordinary-land-mana-tap-damage", "Manabarbs"),
                               ("banding", "Generic Band Block Life")):
                rows = json.loads((ROOT / f"tests/fixtures/{file}-cards.json").read_bytes())["cards"]
                data["cards"].append(next(row for row in rows if row["name"] == name))
            paths[0].write_text(json.dumps(data), encoding="utf8")
            return build(paths, database)

        with patch.object(delegated, "build_fixture_database", extend):
            delegated.OpponentBlockControlTests.setUpClass.__func__(cls)

    def offer(self, *, double=False):
        add = self.add
        pieces = {}

        def insert(engine, name, *args, **kwargs):
            if name == "Block Cost Rule":
                if double:
                    pieces["extra"] = add(engine, "Generic Bound Body", seat="B", ref="extra-body")
                    pieces["land"] = add(engine, "Generic Bound Plains", seat="B", ref="extra-land")
                else:
                    pieces["observer"] = add(engine, "Manabarbs", seat="A", ref="tap-observer")
            if not double and kwargs.get("ref") == "delegated-blocker":
                name = "Generic Band Block Life"
            card = add(engine, name, *args, **kwargs)
            if name == "Block Cost Rule":
                pieces["tax"] = card
            return card

        with patch.object(self, "add", side_effect=insert):
            game, _, attacker, blocker = self.scene(921918, taxed=True)
        blocks = {blocker.ref: attacker.ref}
        if double:
            blocks[pieces["extra"].ref] = attacker.ref
        result = game.act("pilot:A", {"action_id": "block", "blocks": blocks})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("combat.block_payment", game.state.pending_decision.kind)
        return game, pieces, blocker

    def test_payment_and_declaration_share_priority(self):
        game, pieces, blocker = self.offer()
        self.assertFalse(game.state.stack)
        result = game.act("pilot:B", {"action_id": "choose", "pay": True})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([pieces["observer"].object_id, blocker.object_id],
                         [item.source_object_id for item in game.state.stack])
        self.assertFalse(game.state.pending_trigger_batches)

    def test_two_locked_charges_survive_departure(self):
        game, pieces, _ = self.offer(double=True)
        quote = game.state.pending_decision.payload_by_actor["B"]
        self.assertEqual(2, len(quote["costs"]))
        ZoneTransitionOwner(game.engine).move_card(pieces["tax"].object_id, "graveyard", reason="tax ends")
        result = game.act("pilot:B", {"action_id": "choose", "pay": True})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual({"block-cost-mana", "extra-land"}, {
            c.ref for c in game.state.cards.values() if c.controller == "B" and c.tapped
        })

    def test_corrupt_charge_identity_cannot_commit(self):
        game, _, _ = self.offer(double=True)
        decision = game.state.pending_decision
        quote = decision.payload_by_actor["B"]
        first, second = quote["costs"]
        for bad in (True, first["id"]):
            with patch.object(game.engine, "_complete_blockers") as commit:
                with self.assertRaises(GameRuleError):
                    commit_accepted_block_payment(game.engine, "B", {
                        "_delegated_blocker_frame": decision.continuation,
                        "_block_cost_lock": {"costs": [first, dict(second, id=bad)],
                                             "requirements": quote["requirements"]},
                    })
                commit.assert_not_called()


class EntryTests(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token
    put = entry.CombatEntryTests.put

    def test_repeated_entry_does_not_increment(self):
        attacker = self.token("A", attacking="B")
        blocker = self.token("B")
        self.put(attacker, blocker)
        with patch.object(self.engine, "_dispatch_semantic_event") as dispatch:
            self.assertEqual((), self.put(attacker, blocker))
            dispatch.assert_not_called()
