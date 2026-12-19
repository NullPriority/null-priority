from __future__ import annotations

"""Focused Rules B4-w2 verification tests (CR 703.4m, 704.5x/y snapshot, 702.37 boundaries)."""

from types import SimpleNamespace
import unittest

from common import keep_all, load_assets, make_session
from quorune.compiled_morph import compiled_fixed_mana_face_down_method_spec
from quorune.entry_counters import battle_protector_plan
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.morph import (
    MORPH_CAST_METHOD,
    compile_fixed_mana_face_down_method,
    compile_fixed_mana_morph,
)
from quorune.rules.game_numbers import reject_fixed_special_action_x


class RulesB4w2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def _combat_session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.phase = "combat"
        engine.state.step = "combat_damage"
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def _creature(engine, controller: str, name: str, power: int, toughness: int = 20):
        ref = engine.create_token(
            controller,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "power": str(power),
                "toughness": str(toughness),
            },
        )[0]
        return engine._resolve_object(controller, ref, zones={"battlefield"})

    def test_b4w2_703_4m_combat_damage_tba_simultaneous_no_stack_or_priority(self):
        """CR 703.4m — Combat damage is dealt simultaneously as a stackless TBA."""
        session = self._combat_session(703413)
        engine = session.engine
        attacker_a = self._creature(engine, "A", "B4w2 Attacker A", 3, toughness=4)
        attacker_b = self._creature(engine, "A", "B4w2 Attacker B", 2, toughness=4)
        blocker = self._creature(engine, "B", "B4w2 Blocker", 4, toughness=2)

        attacker_a.attacking = "B"
        attacker_b.attacking = "B"
        blocker.blocking = attacker_a.object_id
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            attackers={
                attacker_a.object_id: "B",
                attacker_b.object_id: "B",
            },
            defending_players=["B"],
            blockers={attacker_a.object_id: [blocker.object_id]},
        )
        life_before = engine.state.players["B"].life
        stack_before = list(engine.state.stack)

        engine._begin_combat_damage()

        # Both creatures dealt lethal damage simultaneously; unblocked attacker hit B.
        self.assertEqual(life_before - 2, engine.state.players["B"].life)
        self.assertEqual("outside", attacker_a.zone)
        self.assertEqual("outside", blocker.zone)
        self.assertEqual("battlefield", attacker_b.zone)
        # No stack object was created for the combat damage turn-based action.
        self.assertEqual(stack_before, list(engine.state.stack))
        damage_events = [
            event for event in engine.state.events if event.code == "combat.damage"
        ]
        self.assertEqual(1, len(damage_events))
        # All three damage assignments were committed in one simultaneous batch.
        assignments = damage_events[0].details["assignments"]
        self.assertEqual(3, len(assignments))
        # Priority is only granted after the TBA completes.
        self.assertEqual("A", engine.state.priority_player)

    def test_b4w2_703_4m_multiplayer_damage_tba_simultaneous_across_defenders(self):
        """CR 703.4m — Multiplayer unblocked combat damage hits all defenders in one batch."""
        session = self._combat_session(703414, players=3)
        engine = session.engine
        attacker_b = self._creature(engine, "A", "B4w2 vs B", 3, toughness=4)
        attacker_c = self._creature(engine, "A", "B4w2 vs C", 5, toughness=4)
        attacker_b.attacking = "B"
        attacker_c.attacking = "C"
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            attackers={
                attacker_b.object_id: "B",
                attacker_c.object_id: "C",
            },
            defending_players=["B", "C"],
            blockers={},
        )
        life_b = engine.state.players["B"].life
        life_c = engine.state.players["C"].life

        engine._begin_combat_damage()

        self.assertEqual(life_b - 3, engine.state.players["B"].life)
        self.assertEqual(life_c - 5, engine.state.players["C"].life)
        self.assertEqual([], list(engine.state.stack))
        damage_events = [
            event for event in engine.state.events if event.code == "combat.damage"
        ]
        self.assertEqual(1, len(damage_events))
        self.assertEqual(2, len(damage_events[0].details["assignments"]))

    def test_b4w2_704_5x_5y_battle_protector_plan_is_snapshot_independent(self):
        """CR 704.5x/y — Individual battle repair plans distinguish absent vs ineligible."""
        # Typeless battle with missing protector waits during combat (704.5x)
        # and repairs automatically to controller once combat ends.
        self.assertEqual(
            "skip",
            battle_protector_plan(
                card_types=("Battle",),
                subtypes=(),
                controller="A",
                protector="B",
                active_seats=("A", "C", "D"),
                entry=False,
                attacked=True,
            ).action,
        )
        self.assertEqual(
            "automatic",
            battle_protector_plan(
                card_types=("Battle",),
                subtypes=(),
                controller="A",
                protector="B",
                active_seats=("A", "C", "D"),
                entry=False,
                attacked=False,
            ).action,
        )
        # Active ineligible protector repairs immediately even while attacked (704.5y).
        plan_704_5y = battle_protector_plan(
            card_types=("Battle",),
            subtypes=(),
            controller="A",
            protector="C",
            active_seats=("A", "C", "D"),
            entry=False,
            attacked=True,
        )
        self.assertEqual(("automatic", ("A",)), (plan_704_5y.action, plan_704_5y.candidates))

    def test_b4w2_702_37_variable_x_morph_fails_closed_and_copy_gate_is_explicit(self):
        """CR 702.37a/f — Variable X morph stays closed; copy_overrides require explicit copiable source."""
        for line in ("Morph {X}", "Morph {X}{R}", "Morph {X}{X}{R}", "Megamorph {X}{G}"):
            with self.subTest(line=line):
                self.assertIsNone(compile_fixed_mana_morph(line))
                self.assertIsNone(compile_fixed_mana_face_down_method(line))
        with self.assertRaises(GameRuleError):
            reject_fixed_special_action_x({"x": 2})
        with self.assertRaises(GameRuleError):
            reject_fixed_special_action_x({"x_value": 1})

        # Verify compiled_fixed_mana_face_down_method_spec refuses copy_overrides
        # when use_copiable_source=False (printed query boundary).
        fake_record = SimpleNamespace(
            oracle_id="oid-morph",
            layout="normal",
            faces=(),
            keywords=("Morph",),
        )
        card = SimpleNamespace(
            oracle_id="oid-morph",
            annotations={"copy_overrides": {"oracle_id": "oid-other"}},
        )
        fake_host = SimpleNamespace(
            semantics=SimpleNamespace(
                runtime_handler_programs_for_oracle=lambda *args, **kwargs: ()
            ),
            card_db=SimpleNamespace(by_oracle_id=lambda _oid: fake_record),
            card_record=lambda _card: fake_record,
            semantic_program_is_current_trusted=lambda _p: True,
        )
        self.assertIsNone(
            compiled_fixed_mana_face_down_method_spec(
                fake_host, card, method=MORPH_CAST_METHOD, use_copiable_source=False
            )
        )
