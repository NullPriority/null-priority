import unittest
from pinned_heading import check_heading

from common import find_fixture_card, load_assets, make_rules_fixture_session
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.turn_step_owner import TURN_STEPS
import test_continuous_effect_components as effects
from priority_counter_fixture import isolated_counter


class PrioritySequenceTests(unittest.TestCase):
    def test_priority_assignment_heading(self):
        check_heading(
            self, "117.3", "abcd", 951, 63,
            "ce678c32c600e495665a28736007737f972a53762977ad32d5153439e68e605b",
        )

    def engine(self, seed):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        engine = make_rules_fixture_session(db, first, second, players=2, seed=seed).engine
        self.main(engine, "A")
        return engine

    @staticmethod
    def main(engine, active):
        state = engine.state
        state.active_player = active
        state.phase, state.step = "precombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        engine._grant_priority(active)

    def reject(self, engine, reason, action):
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, reason):
            action()
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_main_phase_actions_require_all_three_gates(self):
        engine = self.engine(11703)
        state = engine.state
        top = find_fixture_card(engine, "A", "Sensei's Divining Top")
        island = find_fixture_card(engine, "A", "Island")
        for card in (top, island):
            engine.move_card(card.object_id, "hand", log=False)
        state.players["A"].mana_pool["U"] = 1

        def cast():
            engine._cast("A", {"card": top.ref, "pay": "manual", "payment": {"U": 1}})

        def play():
            engine._play_land("A", {"card": island.ref})

        engine._pass_priority("A")
        for action in (cast, play):
            self.reject(engine, "^A does not have priority$", action)
        self.main(engine, "B")
        engine._pass_priority("B")
        for action in (cast, play):
            self.reject(engine, "requires the active player", action)
        state.active_player = "A"
        state.phase, state.step = "combat", "beginning_combat"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        for action in (cast, play):
            self.reject(engine, "requires a main phase", action)
        self.main(engine, "A")
        play()
        self.assertEqual("battlefield", island.zone)
        self.assertFalse(state.stack)
        self.assertEqual("A", state.priority_player)
        cast()
        self.assertEqual([top.object_id], [item.card_object_id for item in state.stack])
        self.assertEqual("A", state.priority_player)

    def test_spell_response_restarts_the_round(self):
        fixture = isolated_counter(self)
        engine = fixture.session(11704, players=2).engine
        state = engine.state
        self.main(engine, "B")
        first = fixture.card(engine, "B", "Unanswerable Test Spell")
        response = fixture.card(engine, "A", "Counterspell")
        for card in (first, response):
            engine.move_card(card.object_id, "hand", log=False)
        state.players["B"].mana_pool["U"] = 1
        state.players["A"].mana_pool["U"] = 2
        engine._cast("B", {"card": first.ref, "pay": "manual", "payment": {"U": 1}})
        earlier, = state.stack
        self.assertTrue(earlier.context["cant_be_countered"])
        engine._pass_priority("B")
        self.assertEqual(["B"], state.priority_passes)
        engine._cast("A", {"card": response.ref, "targets": [earlier.ref],
                           "pay": "manual", "payment": {"U": 2}})
        self.assertEqual(("A", []), (state.priority_player, state.priority_passes))
        engine._pass_priority("A")
        self.assertEqual([first.object_id, response.object_id],
                         [item.card_object_id for item in state.stack])
        self.assertEqual(["A"], state.priority_passes)
        engine._pass_priority("B")
        self.assertEqual([earlier.ref], [item.ref for item in state.stack])
        self.assertEqual("graveyard", response.zone)
        self.assertEqual(("B", []), (state.priority_player, state.priority_passes))
        engine._pass_priority("B")
        self.assertTrue(state.stack)
        engine._pass_priority("A")
        self.assertEqual("graveyard", first.zone)
        self.assertFalse(state.stack)
        self.assertEqual(("B", "main"), (state.priority_player, state.step))
        engine._pass_priority("B")
        self.assertEqual("main", state.step)
        engine._pass_priority("A")
        self.assertEqual(("B", "beginning_combat"), (state.priority_player, state.step))

    def test_activation_resolves_before_private_choice(self):
        engine = self.engine(11705)
        state = engine.state
        top = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(top.object_id, "battlefield", controller="A", tapped=False, log=False)
        self.main(engine, "B")
        engine._pass_priority("B")
        player = state.players["A"]
        island = find_fixture_card(engine, "A", "Island")
        engine.move_card(island.object_id, "battlefield", controller="A", tapped=False, log=False)
        mana = engine._activated_abilities(island)[0]
        engine._activate("A", {"source": island.ref, "ability": mana.ability_id})
        self.assertFalse(state.stack)
        self.assertEqual(("A", []), (state.priority_player, state.priority_passes))
        self.assertEqual(1, player.mana_pool["U"])
        engine._activate("A", {"source": top.ref, "ability": "ab1", "pay": "manual",
                               "payment": {"U": 1}})
        earlier, = state.stack
        self.assertEqual(("A", []), (state.priority_player, state.priority_passes))
        drawn = player.zones["library"][-1]
        engine._activate("A", {"source": top.ref, "ability": "ab2"})
        self.assertEqual(2, len(state.stack))
        engine._pass_priority("A")
        self.assertNotIn(drawn, player.zones["hand"])
        engine._pass_priority("B")
        self.assertEqual([earlier.ref], [item.ref for item in state.stack])
        self.assertIn(drawn, player.zones["hand"])
        self.assertEqual(top.object_id, player.zones["library"][-1])
        self.assertEqual("B", state.priority_player)
        self.assertIsNone(state.pending_decision)
        engine._pass_priority("B")
        engine._pass_priority("A")
        self.assertEqual("semantic.choice", state.pending_decision.kind)
        self.assertEqual(["A"], state.pending_decision.actors)
        self.assertIsNone(state.priority_player)
        for seat in ("A", "B"):
            self.reject(engine, "does not have priority", lambda seat=seat: engine._pass_priority(seat))

    def test_noninstant_cannot_join_a_pending_ability(self):
        engine = self.engine(11706)
        top = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(top.object_id, "battlefield", controller="A", tapped=False, log=False)
        engine._activate("A", {"source": top.ref, "ability": "ab2"})
        self.assertEqual(1, len(engine.state.stack))
        for name, submit in (("Island", engine._play_land), ("Ichor Wellspring", engine._cast)):
            card = find_fixture_card(engine, "A", name)
            engine.move_card(card.object_id, "hand", log=False)
            engine.state.players["A"].mana_pool["C"] = 2
            self.reject(engine, "requires an empty stack",
                        lambda submit=submit, card=card: submit("A", {
                            "card": card.ref, "pay": "manual", "payment": {"C": 2}}))

    def test_static_effect_updates_without_priority(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        engine = make_rules_fixture_session(db, first, second, players=2, seed=11707).engine
        state = engine.state
        creature = effects.ContinuousEffectComponentTests.raw_thopter(engine)
        source = find_fixture_card(engine, "A", "Stridehangar Automaton")
        self.assertIsNone(state.priority_player)
        self.assertEqual(1, engine._numeric_stat(creature.object_id, "toughness"))
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        self.assertEqual(2, engine._numeric_stat(creature.object_id, "toughness"))
        self.assertIsNone(state.priority_player)
        self.assertFalse(state.stack)
        engine.move_card(source.object_id, "graveyard", log=False)
        self.assertEqual(1, engine._numeric_stat(creature.object_id, "toughness"))
        self.assertIsNone(state.priority_player)
        self.assertFalse(state.stack)
