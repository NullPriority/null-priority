"""Independent trigger snapshots and hand-only command authorization."""

import unittest

import test_fixed_counter_keyword_activations as reinforce
import test_gravestorm as grave
from quorune.record import authoritative_state_hash
from quorune.rules.gravestorm import bind_gravestorm_instruction
from quorune.semantic_choices.gravestorm import prepare_gravestorm
from quorune.turn_history_model import TurnHistoryEvent


class KeywordZoneBoundaries(unittest.TestCase):
    def test_separate_gravestorm_resolutions_observe_distinct_death_counts(self):
        fixture = grave.GravestormChoiceTests()
        history = grave.GravestormCountTests()
        host, item, effect, context = fixture.fixture(0)
        events = host.state.turn_history.events
        events.append(TurnHistoryEvent("card_discarded", actor="B"))
        empty = bind_gravestorm_instruction(host, item, effect)
        events.append(history.death("C", "land@1", ("land",)))
        first = bind_gravestorm_instruction(host, item, effect)
        events.append(history.death("D", "clue@2", ("artifact",), token=True))
        events.append(TurnHistoryEvent("spell_cast", actor="A"))
        second = bind_gravestorm_instruction(host, item, effect)
        self.assertNotIn("_gravestorm_copies", effect)
        for bound, count in ((second, 2), (empty, 0), (first, 1), (second, 2)):
            with self.subTest(count=count):
                effects = prepare_gravestorm(bound, context).auto_continue.prepend_effects
                self.assertEqual(
                    [("copy_stack_item", "B", "SPELL")] * count,
                    [(copy["op"], copy["player"], copy["stack"]) for copy in effects],
                )

    def test_reinforce_rejects_the_same_activation_outside_hand_without_payment(self):
        cls = reinforce.FixedCounterKeywordRuntimeTests
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        fixture = cls()
        for zone in ("graveyard", "exile", "hand"):
            with self.subTest(zone=zone):
                game = fixture.session(70277091, players=4)
                source, target, ability = fixture.stage_keyword(
                    game, name="Earthbrawn", source_zone="hand", ref="reinforce-window"
                )
                self.assertEqual(("hand",), ability.zones)
                self.assertTrue(ability.discard_source)
                if zone != "hand":
                    game.engine.move_card(source.object_id, zone, log=False)
                fixture.prepare_priority(game, active_player="C")
                action = f"activate:{source.ref}:{ability.ability_id}"
                self.assertEqual(zone == "hand", action in fixture.action_ids(game))
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id": action, "targets": [target.ref]})
                self.assertEqual(zone == "hand", result.ok, result.summary)
                self.assertEqual(0, target.counters.get("+1/+1", 0))
                if zone != "hand":
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertEqual(zone, source.zone)
                    continue
                self.assertEqual("graveyard", source.zone)
                fixture.pass_until(game, lambda: target.counters.get("+1/+1", 0) == 1)
                self.assertEqual(1, target.counters["+1/+1"])
