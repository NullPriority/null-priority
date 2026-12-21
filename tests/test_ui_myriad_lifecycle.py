"""CR 702.116a. A Myriad copy is a creature before the scheduled exile resolves."""

import unittest

import test_equipped_myriad as native
from quorune.record import authoritative_state_hash


class MyriadLifecycleTests(unittest.TestCase):
    def test_public_targets_and_end_combat_exile_survive_replay(self):
        native.EquippedMyriadTests.setUpClass()
        self.addCleanup(native.EquippedMyriadTests.tearDownClass)
        fixture = native.EquippedMyriadTests()
        game = fixture.session(70211622)
        blade = fixture.add(game.engine, "Blade of Selves", zone="hand", ref="A91")
        original = fixture.add(game.engine, "Grizzly Bears", ref="A92")
        original.acquired_control_turn_count = -1
        reply = fixture.add(game.engine, "Verdant Rebirth", seat="B", zone="hand", ref="B91")
        for index in range(2):
            fixture.add(game.engine, "Forest", seat="B", ref=f"forest-{index}")
        for seat in ("C", "D"):
            game.engine.create_token(seat, name=f"{seat} guardian",
                                     characteristics={"type_line": "Token Planeswalker — Test", "loyalty": "5"})
        for card in (blade, original, reply):
            fixture.assert_closed(game, card)
        fixture.prepare(game, mana={"C": 6})
        fixture.checkpoint(game)
        fixture.cast(game, "A", blade)
        fixture.resolve_top(game)
        fixture.equip(game, game.state.cards[blade.object_id], original)
        fixture.attack(game, [(original, "B")])
        fixture.resolve(game)
        for answers in ({"myriad:C": "create", "myriad:D": "create"}, {"myriad:C:0": "C", "myriad:D:0": "D"}):
            self.assertFalse(any(card.is_token and card.controller == "A" for card in game.state.cards.values()))
            decision = game.packet("pilot:A", full=True)["decision"]
            self.assertEqual(set(answers), set(decision["legal_actions"][0]["form"]["fields"][0]["keys"]))
            accepted = game.act("pilot:A", {"action_id": "choose", "attacking": answers})
            self.assertTrue(accepted.ok, accepted.summary)

        game = fixture.replay(game, load=True)
        copies = [card for card in game.state.cards.values() if card.is_token and card.controller == "A"]
        self.assertEqual(2, len(copies))
        refs = {card.ref for card in copies}
        self.assertEqual(2, len(refs))
        self.assertNotIn(original.ref, refs)
        for viewer in ("pilot:A", "pilot:B", "spectator"):
            state = game.packet(viewer, full=True)["state"]
            attacking = {card["id"] for card in state["players"]["A"]["bf"]
                         if card.get("tok") and card.get("tap") and card["n"] == "Grizzly Bears"}
            self.assertEqual(refs, attacking)
            self.assertEqual({"C", "D"}, {state["combat"]["atk"][ref] for ref in refs})

        fixture.priority(game, "B")
        action = fixture.action(game, "B", game.state.cards[reply.object_id])
        self.assertTrue((refs | {original.ref}) <= set(action["target_schema"]["legal_refs"]))
        before = authoritative_state_hash(game.state)
        stale = game.act("pilot:B", {"action_id": action["id"], "targets": ["myriad:C:0"], "pay": "auto"})
        self.assertFalse(stale.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        chosen = copies[0].ref
        fixture.cast_for(game, "B", reply, [chosen])
        self.assertEqual([chosen], game.state.stack[-1].targets)
        hand = len(game.state.players["B"].zones["hand"])
        fixture.resolve_top(game)
        self.assertEqual(hand + 1, len(game.state.players["B"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[reply.object_id].zone)

        fixture.until(game, lambda current: current.state.step == "end_combat" and bool(current.state.stack))
        game = fixture.replay(game, load=True)
        for copy in copies:
            self.assertEqual("battlefield", game.state.cards[copy.object_id].zone)
        start = game.state.event_sequence
        fixture.until(game, lambda current: current.state.phase == "postcombat_main")
        game = fixture.replay(game, load=True)
        # State-based actions retire tokens after they reach exile. The cessation
        # receipt preserves the actual prior zone even when no move row is logged.
        ceased, = [row for row in game.state.events if row.event_id > start and row.code == "state.objects_ceased"]
        self.assertCountEqual(ceased.details["objects"], [
            {"object": ref, "kind": "token", "zone": "exile"} for ref in refs
        ])
        for copy in copies:
            self.assertEqual("outside", game.state.cards[copy.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[original.object_id].zone)
        for viewer in ("pilot:A", "pilot:B", "spectator"):
            board = game.packet(viewer, full=True)["state"]["players"]["A"]["bf"]
            self.assertEqual([original.ref], [card["id"] for card in board if card["n"] == "Grizzly Bears"])
