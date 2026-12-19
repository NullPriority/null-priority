"""Cost identity and event ordering controls for the November keyword rules."""

import unittest

import test_enduring_story as story
import test_fixed_combat_entry_keyword_lifecycles as combat
import test_fixed_keyword_event_effects as events
import test_harmonize_announced_x as music
import test_player_speed as racing
from quorune.model import CombatState
from quorune.power_up_model import power_up_reduction_options, reduce_power_up_requirements
from quorune.record import authoritative_state_hash
from quorune.rules.enduring_story import has_story
from quorune.rules.player_speed_model import SpeedIncrease, player_speed
from quorune.rules.player_speed_state import commit_speed_increase


class KeywordPaymentTests(unittest.TestCase):
    def fixture(self, suite):
        self.addCleanup(suite.doClassCleanups)
        suite.setUpClass()
        self.addCleanup(suite.tearDownClass)
        return suite()

    def test_equal_increases_preserve_absent_and_present_event_history(self):
        witness = self.fixture(racing.PlayerSpeedRuntimeTests)
        game = witness.session(2682901)
        game.state.players["B"].stats["speed"] = 1
        game.state.players["C"].stats["speed"] = 0
        for seat, expected in (("A", 3), ("B", 4), ("C", 3)):
            self.assertEqual(expected, commit_speed_increase(game.engine, SpeedIncrease(seat, 3)))
        self.assertEqual([3, 4, 3, None], [player_speed(game.state.players[s]) for s in "ABCD"])
        self.assertEqual(
            [("A", None, 3), ("B", 1, 4), ("C", 0, 3)],
            [(e.actor, e.details["before"], e.details["after"])
             for e in game.state.events if e.code == "player.speed"],
        )

    def test_harmonize_equal_power_is_not_interchangeable_at_payment(self):
        witness = self.fixture(music.HarmonizeAnnouncedXTests)
        game = witness.session(2682902)
        spell = witness.add(game.engine, "Wild Ride", zone="graveyard")
        first, second = [witness.add(game.engine, "Grizzly Bears", ref=ref)
                         for ref in ("first-bear", "other-bear")]
        for bear in (first, second):
            bear.counters["+1/+1"] = 2
        witness.start(game, spell, mana={"R": 1})
        offer = witness.action(game, "A", spell)
        options = {row["id"]: row for row in offer["cost_options"]}
        for bear in (first, second):
            option = options[f"harmonize:{bear.ref}"]
            self.assertEqual([bear.ref], option["choice_schema"]["tap_cost_cards"]["legal_refs"])
            self.assertFalse(game.state.cards[bear.object_id].tapped)
        command = {
            "action_id": offer["id"], "cost_option": f"harmonize:{first.ref}",
            "targets": [second.ref], "tap_cost_cards": [first.ref], "pay": "auto",
        }
        witness.reject(game, "A", {**command, "tap_cost_cards": [second.ref]})
        witness.reject(game, "A", {**command, "tap_cost_cards": [first.ref, second.ref]})
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(game.state.cards[first.object_id].tapped)
        self.assertFalse(game.state.cards[second.object_id].tapped)
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.assertIsNone(witness.resolve(game))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.assertEqual(7, game.engine._numeric_stat(second.object_id, "power"))
        witness.replay(game, load=True)

    def test_web_slinging_returns_borrowed_creature_to_its_owner(self):
        witness = self.fixture(combat.FixedCombatEntryKeywordLifecycleRuntimeTests)
        game = witness.session(2682903, players=3)
        engine = game.engine
        spell = witness.add_card(engine, name="Generic Web-Slinging Adept", ref="web")

        def body(ref, seat):
            return witness.add_card(engine, name="Generic Returning Attacker",
                                    ref=ref, zone="battlefield", seat=seat)

        borrowed = body("borrowed", "A")
        borrowed.owner = "B"
        borrowed.tapped = True
        untapped = body("ready", "A")
        foreign = body("foreign", "C")
        foreign.tapped = True
        engine.state.players["A"].mana_pool.update({"C": 1, "G": 1})
        witness.prepare_main(game)
        command = {
            "action_id": witness.cast_action(engine, spell)["id"],
            "cost_option": "web-slinging", "pay": "auto", "return_cards": [borrowed.ref],
        }
        before = authoritative_state_hash(game.state)
        for invalid in (untapped, foreign):
            self.assertFalse(game.act("pilot:A", {**command, "return_cards": [invalid.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("hand", game.state.cards[borrowed.object_id].zone)
        self.assertEqual(["B"], [s for s in "ABC" if borrowed.object_id in game.state.players[s].zones["hand"]])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        witness.resolve_stack_with_passes(game)
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)

    def test_matching_colorless_precedes_generic_spillover(self):
        reduction, = power_up_reduction_options("{R}{C}")
        for cost, expected in (
            ({"GENERIC": 3, "R": 1}, {"GENERIC": 2}),
            ({"GENERIC": 3, "R": 1, "C": 1}, {"GENERIC": 3}),
            ({"GENERIC": 1, "U": 1}, {"U": 1}),
        ):
            with self.subTest(cost=cost):
                actual = reduce_power_up_requirements(cost, reduction)
                self.assertEqual(expected, {key: n for key, n in actual.items() if n})

    def test_two_qualifying_permanents_produce_only_one_dwarf_trigger(self):
        witness = self.fixture(story.EnduringStoryTests)
        game = witness.session(2682904)
        witness.add(game.engine, "Story Relic")
        witness.add(game.engine, "Story Other Relic", seat="B")
        source = witness.add(game.engine, "Bifur, Melodic Rider", zone="hand")
        target = witness.add(game.engine, "Generic Bound Body")
        witness.prepare(game, mana={"C": 4, "W": 2})
        witness.checkpoint(game)
        witness.cast(game, "A", source)
        pending = witness.resolve(game)
        self.assertEqual("semantic.target", pending.kind)
        self.assertFalse(has_story(game.state.players["A"]))
        witness.target(game, "A", [target.ref])
        self.assertIsNone(witness.resolve(game))
        self.assertEqual(1, game.state.cards[target.object_id].counters.get("+1/+1"))
        self.assertFalse(has_story(game.state.players["A"]))
        witness.replay(game, load=True)

    def test_sneak_attacks_paid_battle_instead_of_its_protector(self):
        witness = self.fixture(combat.FixedCombatEntryKeywordLifecycleRuntimeTests)
        game = witness.session(2682905, players=4)
        engine = game.engine
        spell = witness.add_card(engine, name="Generic Sneak Adept", ref="incoming")
        attacker = witness.add_card(engine, name="Generic Returning Attacker",
                                    ref="outgoing", zone="battlefield")
        battle = engine.create_token(
            "D", name="Western Siege", battle_protector="B",
            characteristics={"type_line": "Token Battle \u2014 Siege", "defense": "5"},
        )[0]
        paid = engine._attack_target_details("A", battle)
        self.assertEqual(("battle", "B", battle), (paid["kind"], paid["defending_player"], paid["target"]))
        attacker.attacking = battle
        attacker.tapped = True
        state = game.state
        state.active_player = "A"
        state.started = True
        state.phase = "combat"
        state.step = "declare_blockers"
        state.combat = CombatState(
            attackers_declared=True, blockers_declared=True, had_attacking_creature=True,
            attackers={attacker.object_id: battle},
            attack_target_context={attacker.object_id: dict(paid)}, defending_players=["B"],
        )
        state.players["A"].mana_pool.update({"C": 1, "B": 1})
        engine.permissions.invalidate_current()
        state.priority_player = None
        engine._grant_priority("A")
        engine.pump()
        result = game.act("pilot:A", {
            "action_id": witness.cast_action(engine, spell)["id"],
            "cost_option": "sneak", "return_cards": [attacker.ref], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", game.state.cards[attacker.object_id].zone)
        witness.resolve_stack_with_passes(game)
        entrant = game.state.cards[spell.object_id]
        self.assertEqual(("battlefield", True, battle), (entrant.zone, entrant.tapped, entrant.attacking))
        self.assertEqual({**paid, "battle_controller": "D"}, game.state.combat.attack_target_context[spell.object_id])
        self.assertNotIn(attacker.object_id, game.state.combat.attackers)

    def test_mobilize_warriors_have_red_creature_characteristics_on_entry(self):
        witness = self.fixture(events.FixedKeywordEventEffectRuntimeTests)
        game = witness.session(2682906, players=4)
        engine = game.engine
        source = witness.add_card(engine, seat="A", name="Mobilize Event Fixture",
                                  ref="mobilizer", zone="battlefield")
        witness.register(engine, source)
        witness.declare_attack(game, source, target="B")
        witness.resolve_top(engine)
        command = {"action_id": "choose", "attacking": {"mobilize:0": "C", "mobilize:1": "D"}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        self.assertEqual({"C", "D"}, {card.attacking for card in tokens})
        for token in tokens:
            self.assertTrue(token.tapped)
            self.assertEqual("A", token.controller)
            data = game.engine._effective_card_data(token)
            self.assertIn("Warrior", data["type_line"])
            self.assertIn("Creature", data["type_line"])
            self.assertEqual(["R"], list(data["colors"]))
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, stat)
                                           for stat in ("power", "toughness")))
