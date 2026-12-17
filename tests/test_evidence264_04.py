"""CR 103 and 603 witnesses for review."""
import unittest

from common import find_fixture_card, keep_all, load_assets, make_session, prepare_fixture_main_phase
from state_trigger_fixture import StateTriggerFixture
from test_linked_abilities import move_choosing_entry_name
import test_mulligan_and_turns as mulligans
from test_zone_trigger_events import occurrence

from quorune.errors import GameRuleError
from quorune.rules.mulligan_redraw import MULLIGAN_REDRAW_ACTION
from quorune.semantics import SemanticProgram
from quorune.zone_trigger_events import ZoneTransitionKind, normalized_zone_trigger_events


class SetupAndTriggerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_default_life_and_public_command_before_keeps(self):
        for seats in ("AB", "ABCD"):
            with self.subTest(seats=seats):
                game = make_session(self.db, self.mishra, self.zimone, players=len(seats), seed=264041)
                state = game.state
                self.assertEqual("mulligan.declare", state.pending_decision.kind)
                self.assertCountEqual(seats, state.players)
                for seat in seats:
                    player = state.players[seat]
                    self.assertEqual(40, player.life)
                    oid, = player.zones["command"]
                    card = state.cards[oid]
                    self.assertTrue(card.is_commander)
                    self.assertFalse(card.face_down)
                    self.assertEqual((seat, "command"), (card.owner, card.zone))
                    self.assertCountEqual(seats, card.revealed_to)
                    for zone in ("library", "hand"):
                        self.assertTrue(player.zones[zone])
                        self.assertFalse(any(state.cards[key].is_commander for key in player.zones[zone]))

    def test_named_activation_ban_does_not_silence_trigger_without_priority(self):
        game = make_session(self.db, self.mishra, self.zimone, players=4, seed=264042)
        keep_all(game)
        engine = game.engine
        state = engine.state
        engine.permissions.invalidate_current()
        state.pending_decision = state.priority_player = None
        state.priority_passes = []
        needle = find_fixture_card(engine, "A", "Pithing Needle")
        top = find_fixture_card(engine, "C", "Sensei's Divining Top")
        move_choosing_entry_name(self, engine, needle, top.printed_name)
        engine.move_card(top.object_id, "battlefield", controller="C", log=False)
        state.players["C"].mana_pool["C"] = 1
        prepare_fixture_main_phase(game, "C")
        ability = next(a for a in engine._activated_abilities(top) if not a.mana_ability)
        self.assertEqual(("unavailable", "named_ability_prohibition"),
                         engine._ability_availability("C", top, ability))
        with self.assertRaisesRegex(GameRuleError, "named_ability_prohibition"):
            engine._activate("C", {"source": top.ref, "ability": ability.ability_id, "pay": "auto"})
        engine.permissions.invalidate_current()
        state.pending_decision = state.priority_player = None
        # Instrument the prohibited permanent with a distinct trigger, not a printed Top ability.
        engine.semantics.put(SemanticProgram(
            key=f"{top.oracle_id}:test:603.2a", label="Prohibition witness",
            oracle_id=top.oracle_id, ability_id="test:603.2a", active_zone="battlefield",
            event="test.trigger.match", effects=[{"op": "draw", "player": "$controller", "count": 1}],
        ))
        hand = tuple(state.players["C"].zones["hand"])
        self.assertIsNone(state.priority_player)
        engine._dispatch_semantic_event("test.trigger.other", {}, sources=[top])
        self.assertFalse(state.pending_trigger_batches)
        engine._dispatch_semantic_event("test.trigger.match", {}, sources=[top])
        self.assertTrue(state.pending_trigger_batches)
        self.assertFalse(state.stack)
        self.assertEqual(hand, tuple(state.players["C"].zones["hand"]))
        engine._grant_priority("C")
        item, = state.stack
        self.assertEqual(("Prohibition witness", top.object_id, "C"),
                         (item.label, item.source_object_id, item.controller))
        self.assertEqual(hand, tuple(state.players["C"].zones["hand"]))


class RedrawWindowTests(unittest.TestCase):
    setUp = mulligans.SerumPowderTests.setUp
    _session = mulligans.SerumPowderTests._session
    _act = mulligans.SerumPowderTests._act
    _assert_replay = mulligans.SerumPowderTests._assert_replay

    def test_kept_powder_cannot_reuse_another_seats_redraw_window(self):
        game = self._session({seat: [("Serum Powder", 8)] for seat in "AB"})
        self.assertIn(MULLIGAN_REDRAW_ACTION, game.state.pending_decision.allowed_actions)
        self._act(game, "A", "keep")
        self._act(game, "B", "mulligan")
        self._act(game, "C", "keep")
        pending = game.state.pending_decision
        self.assertEqual(["B"], pending.actors)
        self.assertIn(MULLIGAN_REDRAW_ACTION, pending.allowed_actions)
        before = game.state.to_dict()
        self.assertFalse(game.act("pilot:A", {"action_id": MULLIGAN_REDRAW_ACTION}).ok)
        self.assertEqual(before, game.state.to_dict())
        self._act(game, "B", MULLIGAN_REDRAW_ACTION)
        self.assertEqual(["B"], game.state.pending_decision.actors)
        self.assertEqual("mulligan.declare", game.state.pending_decision.kind)
        self.assertEqual(1, game.state.players["B"].mulligans_taken)
        self.assertFalse(game.state.players["A"].zones["exile"])
        self.assertEqual(2, len(game.state.players["B"].zones["exile"]))
        self._assert_replay(game)


class StateDepartureTests(StateTriggerFixture, unittest.TestCase):
    def test_counter_after_source_bounce_does_not_requeue(self):
        game = self.session(264043)
        source = self.add(game.engine, "Emperor Crocodile", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.prepare(game, mana={"C": 3, "G": 1})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertIn(source.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        self.cast(game, "B", counter, [trigger.ref])
        self.resolve_top(game)
        self.assertIn(counter.object_id, game.state.players["B"].zones["graveyard"])
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)
        self.replay(game, load=True)


class CounterLookbackTests(unittest.TestCase):
    def test_counter_reads_stack_controller_type_and_identity_even_when_exiled(self):
        for destination in ("graveyard", "exile"):
            with self.subTest(destination=destination):
                move = occurrence(
                    origin="stack", destination=destination,
                    previous_controller="B", current_controller="A",
                    previous_characteristics={"type_line": "Instant"},
                    current_characteristics={"type_line": "Creature — Human"},
                    transition_kind=ZoneTransitionKind.COUNTERED_SPELL,
                )
                events = normalized_zone_trigger_events(move)
                counter, = [event for event in events if event.kind == "spell.countered"]
                self.assertEqual("before", counter.source_timing)
                self.assertEqual("B", counter.context["controller"])
                self.assertEqual(["instant"], list(counter.context["types"]))
                self.assertEqual(move.previous_logical_object_id, counter.context["card_object_identity"])
                self.assertNotEqual(move.current_logical_object_id, counter.context["card_object_identity"])
                self.assertEqual(destination == "graveyard", any(e.kind == "card.enter_graveyard" for e in events))
