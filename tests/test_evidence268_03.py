"""CR 105, 107, 309 and 310 through shared production owners."""
import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
import test_dungeon_progress as venture
import test_intrinsic_entry_counters as counters
from quorune import dungeon_progress, dungeon_runtime
from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.dungeon_catalog import DUNGEON_CATALOG, DungeonId
from quorune.errors import StateInvariantError
from quorune.model import CardInstance, StackItem
from quorune.record import authoritative_state_hash
from quorune.semantic_choices import venture as choices
from quorune.util import mana_cost_to_vector, pay_mana_from_pool


class RoomOwnershipTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(venture.DungeonVentureNativeTests.setUpClass.__func__)
    _activate_map = venture.DungeonVentureNativeTests._activate_map
    _room_options = venture.DungeonVentureNativeTests._room_options
    _choose = venture.DungeonVentureNativeTests._choose

    def test_independent_visits_and_duplicate_membership(self):
        game = self.session(2680301)
        maps = [self.add(game.engine, "Dungeon Map", ref=f"map-{n}") for n in range(2)]
        reversal = self.add(game.engine, "Fates' Reversal", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, game, actor="C", active="C", mana={"C": 1, "B": 1})
        self.cast_for(game, "C", reversal)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "choice": "mad_mage:0"}
        self.assertTrue(game.act("pilot:C", command).ok)
        source_c = game.state.stack[-1].source_object_id
        self.assertEqual("C", game.state.stack[-1].controller)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

        scenario.prepare_checkpoint(self, game, mana={"C": 6})
        self._activate_map(game, maps[0])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", dict(command, choice="mad_mage:1")).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._choose(game, choice="mad_mage:0")
        source_a = game.state.stack[-1].source_object_id
        self.assertNotEqual(source_c, source_a)
        self.assertEqual("A", game.state.stack[-1].controller)
        self.assertIsNone(self.resolve(game))
        self._activate_map(game, maps[1])
        self.resolve_top(game)
        item = game.state.stack[-1]
        self.assertEqual((source_a, "A", "dungeon-room:mad_mage:1"),
                         (item.source_object_id, item.controller, item.semantic_key))
        for current in (game, self.replay(game, load=True)):
            dungeon_runtime.validate_dungeon_membership(current.engine)
            for seat, uid, index in (("A", source_a, 1), ("C", source_c, 0)):
                player = current.state.players[seat]
                self.assertEqual(index, player.dungeon_journey.active.room.index)
                self.assertEqual([uid], [key for key in player.zones["command"]
                                         if current.state.cards[key].object_kind == "dungeon"])
                card = current.state.cards[uid]
                self.assertEqual((seat, "command"), (card.owner, card.zone))
            commands = current.state.players["A"].zones["command"]
            before = authoritative_state_hash(current.state)
            with patch.dict(current.state.cards, {"extra": replace(current.state.cards[source_a], object_id="extra")}):
                commands.append("extra")
                try:
                    with self.assertRaisesRegex(StateInvariantError, "outside its owner's active visit"):
                        dungeon_runtime.validate_dungeon_membership(current.engine)
                finally:
                    commands.pop()
            self.assertEqual(before, authoritative_state_hash(current.state))

    def test_swapped_display_names_leave_goblin_ability_and_exits_intact(self):
        game = self.session(2680302)
        maps = [self.add(game.engine, "Dungeon Map", ref=f"map-{n}") for n in range(2)]
        scenario.prepare_checkpoint(self, game, mana={"C": 6})
        self._activate_map(game, maps[0])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._choose(game, choice="lost_mine:0")
        source = game.state.stack[-1].source_object_id
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        private = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIsNone(game.packet("pilot:C", full=True)["decision"])
        self._choose(game, cards={"top": private, "bottom": []})
        self._activate_map(game, maps[1])
        mine = DUNGEON_CATALOG[DungeonId.LOST_MINE]
        rooms = list(mine.rooms)
        rooms[1], rooms[2] = replace(rooms[1], label=rooms[2].label), replace(rooms[2], label=rooms[1].label)
        catalog = {**DUNGEON_CATALOG, DungeonId.LOST_MINE: replace(mine, rooms=tuple(rooms))}
        with patch.object(choices, "DUNGEON_CATALOG", catalog), \
                patch.object(dungeon_progress, "DUNGEON_CATALOG", catalog), \
                patch.object(dungeon_runtime, "DUNGEON_CATALOG", catalog):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(("lost_mine:1", "lost_mine:2"), self._room_options(game))
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            self.assertTrue(options[0]["label"].endswith(mine.rooms[2].label))
            before = authoritative_state_hash(game.state)
            for bad in ("lost_mine:0", "lost_mine:3", "tomb:0", mine.rooms[1].label):
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "choice": bad}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            self._choose(game, choice="lost_mine:1")
            item = game.state.stack[-1]
            self.assertEqual(("A", source, "dungeon-room:lost_mine:1"),
                             (item.controller, item.source_object_id, item.semantic_key))
            self.assertIsNone(self.resolve(game))
            self.assertEqual(["A"], [c.controller for c in game.state.cards.values()
                                     if c.printed_name == "Goblin Token"])
            self.assertEqual((3, 4), game.state.players["A"].dungeon_journey.active.room.exits)


class BattleControllerTests(unittest.TestCase):
    setUpClass = classmethod(counters.IntrinsicEntryCounterTests.setUpClass.__func__)
    tearDownClass = classmethod(counters.IntrinsicEntryCounterTests.tearDownClass.__func__)
    session = counters.IntrinsicEntryCounterTests.session
    add_entry_card = counters.IntrinsicEntryCounterTests.add_entry_card
    add_permanent = counters.IntrinsicEntryCounterTests.add_permanent

    def test_foreign_battle_uses_spell_controller_for_entry_and_doubling(self):
        for seat, expected in (("A", 5), ("B", 10)):
            with self.subTest(doubler=seat):
                engine = self.session(2680303, players=4).engine
                self.add_permanent(engine, seat=seat, name="Doubling Season", ref="doubler")
                card = self.add_entry_card(engine, seat="A", ref="foreign-battle", type_line="Battle",
                                           defense="5", zone="stack")
                card.controller = "B"
                item = StackItem(stack_id="foreign", ref="S-foreign", kind="spell", controller="B",
                                 label=card.printed_name, card_object_id=card.object_id,
                                 default_destination="battlefield", visibility=list(engine.seats))
                engine.state.stack.append(item)
                self.assertEqual("5", engine._effective_card_data(card)["defense"])
                self.assertNotIn("defense", card.counters)
                engine._continue_resolution(stack_ref=item.ref, effects=[], destination=None, note="battle entry")
                live = engine.state.cards[card.object_id]
                self.assertEqual(("A", "B", "battlefield"), (live.owner, live.controller, live.zone))
                self.assertIn(live.object_id, engine.state.players["B"].zones["battlefield"])
                self.assertNotIn(live.object_id, engine.state.players["A"].zones["battlefield"])
                self.assertEqual(expected, live.counters["defense"])
                self.assertEqual(str(expected), engine._effective_card_data(live)["defense"])


class ColorTests(unittest.TestCase):
    def test_live_color_removal_addition_and_replacement(self):
        card = CardInstance(object_id="color", ref="color", oracle_id="color", printed_name="Color",
                            owner="A", controller="A", zone="battlefield")
        base = dict(name="Color", mana_cost="{R}", mana_value=1, type_line="Creature",
                    oracle_text="", colors=["R"], power="2", toughness="2", keywords=[],
                    ability_fragments=[], activated_abilities=[])

        def effect(name, timestamp):
            operation = ContinuousOperation(name) if name == "remove_all_colors" else ContinuousOperation(name, ("U",))
            return ContinuousEffect(effect_id=name, source_id="source", layer=Layer.COLOR,
                                    sublayer="5", timestamp=timestamp, operations=(operation,))

        clear, add, setting = effect("remove_all_colors", 2), effect("add_colors", 1), effect("set_colors", 3)
        for effects, expected in (((), "R"), ((add,), "RU"), ((setting,), "U"), ((add, setting), "U"),
                                  ((clear,), ""), ((clear, add), ""), ((setting, clear), "U")):
            with self.subTest(expected=expected, effects=effects):
                result = evaluate_card_characteristics(card, base, runtime_effects=effects)
                self.assertCountEqual(expected, result["colors"])
                self.assertEqual(["R"], base["colors"])

    def test_ordinary_pip_cannot_be_paid_by_any_other_unit(self):
        for symbol in "WUBRG":
            required, complex_symbols = mana_cost_to_vector("{" + symbol + "}")
            self.assertEqual([], complex_symbols)
            self.assertEqual({symbol: 1}, {k: v for k, v in required.items() if v})
            for unit in "WUBRGC":
                pool = {unit: 1}
                for declared in (None, dict(pool)):
                    with self.subTest(symbol=symbol, unit=unit, declared=declared):
                        if unit == symbol:
                            left, spent = pay_mana_from_pool(pool, required, payment=declared)
                            self.assertEqual(0, sum(left.values()))
                            self.assertEqual({symbol: 1}, {k: v for k, v in spent.items() if v})
                        else:
                            with self.assertRaises(ValueError):
                                pay_mana_from_pool(pool, required, payment=declared)
                        self.assertEqual({unit: 1}, pool)
