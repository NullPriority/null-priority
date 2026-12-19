"""Live core-engine tests for CR 704.5x/y multi-battle APNAP protector repair."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.record import checkpoint_envelope, replay_record


class CoreEngineBattleProtectorApnapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.left, cls.right = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.prepared = {}

    def _new_session(self, *, seed: int, active_player: str = "C"):
        session = make_session(
            self.db,
            self.left,
            self.right,
            seed=seed,
            prepared_rules_by_players=self.prepared,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.active_player = active_player
        return session, engine

    def _card_by_ref(self, engine, ref: str):
        for card in engine.state.cards.values():
            if card.ref == ref:
                return card
        raise AssertionError(f"Card ref not found: {ref}")

    def test_core_704_5x_multiple_missing_automatic_battles_repaired_in_apnap_order(self) -> None:
        _, engine = self._new_session(seed=704581, active_player="C")
        self.assertEqual(["C", "D", "A", "B"], engine.apnap_order())

        ref_a, = engine.create_token(
            "A",
            name="Typeless Battle A",
            characteristics={"type_line": "Token Battle", "defense": "3"},
        )
        ref_d, = engine.create_token(
            "D",
            name="Typeless Battle D",
            characteristics={"type_line": "Token Battle", "defense": "3"},
        )
        battle_a = self._card_by_ref(engine, ref_a)
        battle_d = self._card_by_ref(engine, ref_d)
        battle_a.battle_protector = None
        battle_d.battle_protector = None
        start_log_len = len(engine.state.events)

        self.assertEqual("changed", engine._repair_battle_protectors())
        self.assertEqual("A", battle_a.battle_protector)
        self.assertEqual("D", battle_d.battle_protector)

        repair_events = [
            entry for entry in engine.state.events[start_log_len:]
            if entry.code == "state.battle_protector"
        ]
        self.assertEqual(
            [(ref_d, "D"), (ref_a, "A")],
            [(entry.details["battle"], entry.details["protector"]) for entry in repair_events],
        )
        self.assertIsNone(engine._repair_battle_protectors())

    def test_core_704_5x_multiple_no_candidate_sieges_move_simultaneously_to_graveyard(self) -> None:
        _, engine = self._new_session(seed=704582, active_player="A")
        ref_1, = engine.create_token(
            "A",
            name="Orphan Siege 1",
            battle_protector="B",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
        )
        ref_2, = engine.create_token(
            "A",
            name="Orphan Siege 2",
            battle_protector="B",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
        )
        siege_1 = self._card_by_ref(engine, ref_1)
        siege_2 = self._card_by_ref(engine, ref_2)
        siege_1.battle_protector = None
        siege_2.battle_protector = None
        for seat in "BCD":
            engine.state.players[seat].in_game = False

        calls: list[list[tuple[str, str]]] = []
        original_move = engine._move_cards_simultaneously

        def spy_move(changes, **kwargs):
            calls.append(list(changes))
            return original_move(changes, **kwargs)

        with patch.object(engine, "_move_cards_simultaneously", side_effect=spy_move):
            self.assertEqual("changed", engine._repair_battle_protectors())

        self.assertEqual(1, len(calls))
        self.assertEqual(
            [(siege_1.object_id, "graveyard"), (siege_2.object_id, "graveyard")],
            calls[0],
        )
        self.assertEqual(("graveyard", "graveyard"), (siege_1.zone, siege_2.zone))
        self.assertIsNone(engine.state.pending_decision)
        self.assertIsNone(engine._repair_battle_protectors())

    def test_core_704_5x_mixed_auto_and_multiple_missing_sieges_prompt_in_apnap_order(self) -> None:
        session, engine = self._new_session(seed=704583, active_player="C")
        self.assertEqual(["C", "D", "A", "B"], engine.apnap_order())

        auto_ref, = engine.create_token(
            "A",
            name="Typeless Auto Battle",
            characteristics={"type_line": "Token Battle", "defense": "3"},
        )
        siege_a_ref, = engine.create_token(
            "A",
            name="Missing Siege A",
            battle_protector="B",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
        )
        siege_d_ref, = engine.create_token(
            "D",
            name="Missing Siege D",
            battle_protector="C",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
        )
        auto_battle = self._card_by_ref(engine, auto_ref)
        siege_a = self._card_by_ref(engine, siege_a_ref)
        siege_d = self._card_by_ref(engine, siege_d_ref)
        auto_battle.battle_protector = None
        siege_a.battle_protector = None
        siege_d.battle_protector = None

        # First pass applies all automatic assignments together before prompting.
        self.assertEqual("changed", engine._repair_battle_protectors())
        self.assertEqual("A", auto_battle.battle_protector)
        self.assertIsNone(engine.state.pending_decision)

        # Second pass issues the first Siege repair prompt in APNAP order: D before A.
        self.assertEqual("waiting", engine._repair_battle_protectors())
        decision_d = engine.state.pending_decision
        self.assertIsNotNone(decision_d)
        self.assertEqual(("D",), tuple(decision_d.actors))
        self.assertEqual(siege_d_ref, decision_d.payload_by_actor["D"]["battle"])

        res_d = session.act(
            "pilot:D",
            {
                "action_id": "choose",
                "choices": {"protector": "C"},
                "reason": "Choose legal protector for Siege D.",
                "plan": "RULES_CHOICE",
            },
        )
        self.assertTrue(res_d.ok, res_d.summary)
        self.assertEqual("C", siege_d.battle_protector)

        # Completing D's prompt stabilizes directly into A's Siege repair prompt.
        decision_a = engine.state.pending_decision
        self.assertIsNotNone(decision_a)
        self.assertEqual(("A",), tuple(decision_a.actors))
        self.assertEqual(siege_a_ref, decision_a.payload_by_actor["A"]["battle"])

        res_a = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "choices": {"protector": "B"},
                "reason": "Choose legal protector for Siege A.",
                "plan": "RULES_CHOICE",
            },
        )
        self.assertTrue(res_a.ok, res_a.summary)
        self.assertEqual("B", siege_a.battle_protector)
        self.assertIsNone(engine._repair_battle_protectors())

    def test_core_704_5y_multiple_ineligible_battles_repair_in_apnap_order_and_replay(self) -> None:
        session, engine = self._new_session(seed=704584, active_player="C")
        self.assertEqual(["C", "D", "A", "B"], engine.apnap_order())

        attacker_ref, = engine.create_token(
            "C",
            name="Attacker Against Typeless",
            characteristics={"type_line": "Token Creature", "power": "2", "toughness": "2"},
        )
        auto_d_ref, = engine.create_token(
            "D",
            name="Ineligible Typeless Battle D",
            characteristics={"type_line": "Token Battle", "defense": "3"},
        )
        siege_b_ref, = engine.create_token(
            "B",
            name="Ineligible Siege B",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
            battle_protector="C",
        )
        siege_d_ref, = engine.create_token(
            "D",
            name="Ineligible Siege D",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
            battle_protector="C",
        )
        attacker = self._card_by_ref(engine, attacker_ref)
        auto_d = self._card_by_ref(engine, auto_d_ref)
        siege_b = self._card_by_ref(engine, siege_b_ref)
        siege_d = self._card_by_ref(engine, siege_d_ref)
        auto_d.battle_protector = "A"
        siege_b.battle_protector = "B"
        siege_d.battle_protector = "D"
        engine.state.combat.attackers[attacker.object_id] = auto_d_ref

        # _stabilize repairs the attacked ineligible typeless Battle first,
        # then opens D's Siege choice ahead of B's Siege choice (APNAP: C, D, A, B).
        self.assertTrue(engine._stabilize())
        self.assertEqual("D", auto_d.battle_protector)
        first = engine.state.pending_decision
        self.assertIsNotNone(first)
        self.assertEqual(("D",), tuple(first.actors))
        self.assertEqual(siege_d_ref, first.payload_by_actor["D"]["battle"])

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        res_d = session.act(
            "pilot:D",
            {
                "action_id": "choose",
                "choices": {"protector": "A"},
                "reason": "Replace ineligible protector on Siege D.",
                "plan": "RULES_CHOICE",
            },
        )
        self.assertTrue(res_d.ok, res_d.summary)
        self.assertEqual("A", siege_d.battle_protector)

        second = engine.state.pending_decision
        self.assertIsNotNone(second)
        self.assertEqual(("B",), tuple(second.actors))
        self.assertEqual(siege_b_ref, second.payload_by_actor["B"]["battle"])

        res_b = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "choices": {"protector": "C"},
                "reason": "Replace ineligible protector on Siege B.",
                "plan": "RULES_CHOICE",
            },
        )
        self.assertTrue(res_b.ok, res_b.summary)
        self.assertEqual("C", siege_b.battle_protector)
        self.assertIsNone(engine._repair_battle_protectors())

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "battle-protector-apnap-704-5y"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_core_704_5y_multiple_no_candidate_ineligible_sieges_move_simultaneously(self) -> None:
        _, engine = self._new_session(seed=704585, active_player="A")
        attacker_ref, = engine.create_token(
            "A",
            name="Attacker Against Siege",
            characteristics={"type_line": "Token Creature", "power": "2", "toughness": "2"},
        )
        ref_1, = engine.create_token(
            "A",
            name="Ineligible Orphan Siege 1",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
            battle_protector="B",
        )
        ref_2, = engine.create_token(
            "A",
            name="Ineligible Orphan Siege 2",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
            battle_protector="B",
        )
        attacker = self._card_by_ref(engine, attacker_ref)
        siege_1 = self._card_by_ref(engine, ref_1)
        siege_2 = self._card_by_ref(engine, ref_2)
        siege_1.battle_protector = "A"
        siege_2.battle_protector = "A"
        engine.state.combat.attackers[attacker.object_id] = ref_1
        for seat in "BCD":
            engine.state.players[seat].in_game = False

        calls: list[list[tuple[str, str]]] = []
        original_move = engine._move_cards_simultaneously

        def spy_move(changes, **kwargs):
            calls.append(list(changes))
            return original_move(changes, **kwargs)

        with patch.object(engine, "_move_cards_simultaneously", side_effect=spy_move):
            self.assertEqual("changed", engine._repair_battle_protectors())

        self.assertEqual(1, len(calls))
        self.assertEqual(
            [(siege_1.object_id, "graveyard"), (siege_2.object_id, "graveyard")],
            calls[0],
        )
        self.assertEqual(("graveyard", "graveyard"), (siege_1.zone, siege_2.zone))
        self.assertIsNone(engine.state.pending_decision)
        self.assertIsNone(engine._repair_battle_protectors())


if __name__ == "__main__":
    unittest.main()
