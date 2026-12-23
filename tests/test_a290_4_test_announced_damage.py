import scenario_protocol_fixture as scenario
import unittest
import test_announced_damage as fixtures
import json
from unittest.mock import patch
from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT


class AnnouncedDamageTests(unittest.TestCase):
    register_fixture_cards_on_add = fixtures.AnnouncedDamageTests.register_fixture_cards_on_add
    session = fixtures.AnnouncedDamageTests.session
    add = fixtures.AnnouncedDamageTests.add
    prepare = fixtures.AnnouncedDamageTests.prepare
    checkpoint = fixtures.AnnouncedDamageTests.checkpoint
    action = fixtures.AnnouncedDamageTests.action
    actions = fixtures.AnnouncedDamageTests.actions
    cast = fixtures.AnnouncedDamageTests.cast
    resolve = fixtures.AnnouncedDamageTests.resolve
    until = fixtures.AnnouncedDamageTests.until
    replay = fixtures.AnnouncedDamageTests.replay
    binding = fixtures.AnnouncedDamageTests.binding
    reject = fixtures.AnnouncedDamageTests.reject
    private_replay = fixtures.AnnouncedDamageTests.private_replay
    setUpClass = classmethod(fixtures.AnnouncedDamageTests.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.AnnouncedDamageTests.tearDownClass.__func__)

    def test_division_is_validated_before_placement_and_paid_only_after_announcement(self):
        from quorune.errors import GameRuleError
        from quorune.rules.casting.source_placement import observe_cast_source_placement

        game = self.session(60123001)
        source = self.add(game.engine, "Rolling Thunder", zone="hand")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"R": 2, "C": 3})
        action = self.action(game, source)
        command = {
            "action_id": action["id"], "x": 3, "pay": "auto", "targets": ["D", "B"],
            "damage_allocation": {"B": 2, "D": 1},
        }
        placements = []

        def observe(host, item):
            card = host.state.cards[source.object_id]
            player = host.state.players["A"]
            placements.append((
                host.state.stack[-1] is item, item.card_object_id, item.kind,
                item.controller, card.zone, card.controller,
                card.object_id in player.zones["hand"], item.x_value,
                tuple(item.targets), player.mana_pool["R"], player.mana_pool["C"],
            ))
            observe_cast_source_placement(host, item)

        with patch("quorune.rules.casting.commit.observe_cast_source_placement", side_effect=observe):
            self.reject(game, command, "pilot:D")
            for invalid in (
                {"x": 2},
                {"targets": ["D", "D"], "damage_allocation": {"D": 3}},
                {"damage_allocation": {"B": 3, "D": 0}},
                {"damage_allocation": {"B": 2, "D": True}},
                {"damage_allocation": {"B": 2, "C": 1}},
            ):
                self.reject(game, {**command, **invalid})
            self.assertEqual([], placements)
            def abort_after_payment(host, proposal, card, item, selected_option):
                self.assertEqual(0, sum(host.state.players["A"].mana_pool.values()))
                self.assertEqual("stack", card.zone)
                self.assertEqual(source.object_id, item.card_object_id)
                self.assertEqual(("D", "B"), tuple(item.targets))
                raise GameRuleError("Abort after payment")

            with patch("quorune.rules.casting.commit.commit_reveal_additional_costs",
                       side_effect=abort_after_payment) as abort:
                self.reject(game, command)
                abort.assert_called_once()
            self.assertEqual("hand", game.state.cards[source.object_id].zone)
            self.assertEqual([], game.state.stack)
            for seat in "BCD":
                self.assertNotIn(source.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
            accepted = game.act("pilot:A", command)
            self.assertTrue(accepted.ok, accepted.summary)

        self.assertEqual([(True, source.object_id, "spell", "A", "stack", "A",
                           False, 3, ("D", "B"), 2, 3)] * 2, placements)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual({"schema_version": 2, "total": 3, "shares": [1, 2]},
                         game.state.stack[-1].context[ANNOUNCED_DAMAGE_CONTEXT])
        game = self.private_replay(game, private)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((39, 38), (game.state.players["D"].life, game.state.players["B"].life))
        self.private_replay(game, private)
