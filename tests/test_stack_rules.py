from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from pathlib import Path

from common import reset_rules_fixture_session_with_empty_stack
from common import keep_all, load_assets, make_session, find_fixture_card
from quorune.engine import GameRuleError
from quorune.model import StackItem
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from native_database_fixture import native_database_teardown


class StackRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return reset_rules_fixture_session_with_empty_stack(session)

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    def put_spell_on_stack(
        self,
        engine,
        owner: str,
        name: str,
        *,
        ref: str,
    ) -> StackItem:
        card = self.card(engine, owner, name)
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = owner
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell",
            controller=owner,
            label=name,
            card_object_id=card.object_id,
            default_destination=(
                "battlefield"
                if self.db.lookup(name).is_permanent_spell
                else "graveyard"
            ),
            visibility=list(engine.seats),
            context={"dynamic_effects": []},
        )
        engine.state.stack.append(item)
        return item

    def test_contract_traces_every_cr_405_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root / "mechanics" / "contracts" / "stack.json"
            ).read_text(encoding="utf-8")
        )

        self.assertEqual(
            {
                "405",
                "405.1",
                "405.2",
                "405.3",
                "405.4",
                "405.5",
                "405.6",
                "405.6a",
                "405.6b",
                "405.6c",
                "405.6d",
                "405.6e",
                "405.6f",
                "405.6g",
                "405.6h",
            },
            set(contract["rule_references"]),
        )

    def test_stack_is_last_in_first_out_and_replays_exactly(self):
        session = self.make_session(40502)
        engine = session.engine
        lower = self.put_spell_on_stack(
            engine,
            "A",
            "Sol Ring",
            ref="S-lower",
        )
        top = self.put_spell_on_stack(
            engine,
            "B",
            "Elves of Deep Shadow",
            ref="S-top",
        )
        lower_card = engine.state.cards[lower.card_object_id]
        top_card = engine.state.cards[top.card_object_id]
        engine.state.priority_player = "A"
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        first = scenario.accepted_action(self, session.act, "pilot:A", {"a": "pass"})
        self.assertEqual([lower, top], engine.state.stack)

        second = scenario.accepted_action(self, session.act, "pilot:B", {"a": "pass"})
        self.assertEqual([lower], engine.state.stack)
        self.assertEqual("battlefield", top_card.zone)
        self.assertEqual("stack", lower_card.zone)

        third = scenario.accepted_action(self, session.act, "pilot:A", {"a": "pass"})
        self.assertEqual([lower], engine.state.stack)

        fourth = scenario.accepted_action(self, session.act, "pilot:B", {"a": "pass"})
        self.assertFalse(engine.state.stack)
        self.assertEqual("battlefield", lower_card.zone)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "stack-lifo"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(4, replay["commands"])

    def test_non_top_stack_object_cannot_begin_resolution(self):
        session = self.make_session(40505)
        engine = session.engine
        lower = self.put_spell_on_stack(
            engine,
            "A",
            "Sol Ring",
            ref="S-lower",
        )
        self.put_spell_on_stack(
            engine,
            "B",
            "Elves of Deep Shadow",
            ref="S-top",
        )
        before_hash = authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(
            GameRuleError,
            "Only the top object of the stack can begin resolving",
        ):
            engine._begin_resolve_item(lower, [], "battlefield")

        self.assertEqual(before_hash, authoritative_state_hash(engine.state))

    def test_activated_mana_ability_is_immediate_and_preserves_priority(
        self,
    ):
        session = self.make_session(40506)
        engine = session.engine
        island = self.card(engine, "A", "Island")
        engine.move_card(
            island.object_id,
            "battlefield",
            controller="A",
            reason="CR 405.6c fixture",
            log=False,
            semantic_events=False,
        )
        island.tapped = False
        engine.state.priority_player = "A"
        before_stack = list(engine.state.stack)

        engine._activate_mana_plan(
            "A",
            [
                {
                    "source": island.ref,
                    "bundle": {"U": 1},
                }
            ],
        )

        self.assertEqual(before_stack, engine.state.stack)
        self.assertTrue(island.tapped)
        self.assertEqual(1, engine.state.players["A"].mana_pool["U"])
        self.assertEqual("A", engine.state.priority_player)

    def test_effect_and_state_action_execute_without_stack_objects(self):
        session = self.make_session(40561, players=3)
        engine = session.engine
        before_life = engine.state.players["A"].life

        engine.apply_effect(
            {
                "op": "life",
                "player": "A",
                "delta": -1,
                "reason": "CR 405.6a fixture",
            },
            actor="A",
            as_cost=False,
        )

        self.assertEqual(before_life - 1, engine.state.players["A"].life)
        self.assertFalse(engine.state.stack)

        engine.state.players["B"].life = 0
        engine._stabilize()

        self.assertNotIn("B", engine.active_seats)
        self.assertFalse(engine.state.stack)

    def test_simultaneous_departures_follow_the_priority_holder_in_turn_order(self):
        from quorune.engine import CommanderEngine
        from quorune.model import GameState

        session = self.make_session(80041, players=4)
        snapshot = json.dumps(session.state.to_dict())
        for holder, departing, successor in (
            ("A", ("A", "C"), "B"), ("A", ("C", "A"), "B"),
            ("C", ("C", "A"), "D"), ("D", ("D", "B"), "A"),
            ("A", ("B", "D"), "A"), ("B", ("B", "C"), "D"),
        ):
            with self.subTest(holder=holder, departing=departing):
                state = GameState.from_dict(json.loads(snapshot))
                engine = CommanderEngine(self.db, state, session.engine.semantics)
                state.priority_player = holder
                engine._eliminate_players(departing, reason="simultaneous departure fixture")
                self.assertEqual(set("ABCD") - set(departing), set(engine.active_seats))
                self.assertEqual(successor, state.priority_player)

    def test_player_leaving_removes_owned_spell_and_controlled_ability(
        self,
    ):
        session = self.make_session(40568, players=3)
        engine = session.engine
        spell = self.put_spell_on_stack(
            engine,
            "B",
            "Elves of Deep Shadow",
            ref="S-owned",
        )
        ability = StackItem(
            stack_id=engine._stable_runtime_id(
                "stack",
                "S-controlled",
            ),
            ref="S-controlled",
            kind="activated_ability",
            controller="B",
            label="Controlled ability",
            visibility=list(engine.seats),
            context={"dynamic_effects": []},
        )
        engine.state.stack.append(ability)
        spell_card = engine.state.cards[spell.card_object_id]

        engine._eliminate_players(["B"], reason="CR 405.6h fixture")

        self.assertNotIn("B", engine.active_seats)
        self.assertEqual("outside", spell_card.zone)
        self.assertFalse(engine.state.stack)


if __name__ == "__main__":
    unittest.main()
