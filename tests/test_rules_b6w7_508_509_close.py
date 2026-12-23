"""Targeted closure tests for CR 508.7d, 508.1/509.1, and 406.3a pre-move reveal."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment,
    CombatRelationshipStateError,
    reselect_attack,
)
from quorune.errors import GameRuleError
from quorune.land_entry_coordination import execute_land_entry_priority_action
from quorune.model import CombatState
from quorune.record import authoritative_state_hash
from quorune.rules.variant_spec import Attack, Variant, VariantSpec
from quorune.zone_object_state import mark_library_card_exiled_face_down
from native_database_fixture import native_database_teardown


class RulesB6W7CloseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_combat_session(self, seed: int, *, players: int = 4):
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
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        engine.state.active_player = "A"
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def create_perm(
        engine,
        seat: str,
        name: str,
        *,
        type_line: str = "Token Creature — Test",
        keywords: tuple[str, ...] = ("Haste",),
        oracle_text: str = "",
        protector: str | None = None,
    ):
        characteristics: dict[str, object] = {
            "type_line": type_line,
            "oracle_text": oracle_text,
            "ability_fragments": compiled_declaration_fragments(name, oracle_text),
            "power": "2",
            "toughness": "2",
        }
        if "planeswalker" in type_line.casefold():
            characteristics["loyalty"] = "4"
        if "battle" in type_line.casefold():
            characteristics["defense"] = "3"
        ref = engine.create_token(
            seat,
            name=name,
            battle_protector=protector,
            characteristics=characteristics,
            temporary_keywords=keywords,
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_b6w7_508_7d_reselection_respects_attack_left_right_and_multiple(self) -> None:
        session = self.make_combat_session(202612201, players=4)
        engine = session.engine
        seats = ("A", "B", "C", "D")

        attacker = self.create_perm(engine, "A", "Reselected Knight")
        pw_b = self.create_perm(engine, "B", "Jace B", type_line="Legendary Planeswalker — Jace", keywords=())
        pw_c = self.create_perm(engine, "C", "Jace C", type_line="Legendary Planeswalker — Jace", keywords=())
        battle_b = self.create_perm(engine, "A", "Siege B", type_line="Battle — Siege", keywords=(), protector="B")
        battle_d = self.create_perm(engine, "A", "Siege D", type_line="Battle — Siege", keywords=(), protector="D")

        # Attack.LEFT: only B (and B's planeswalkers / battles protected by B) may be attacked or reselected.
        left_spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, seats, attack=Attack.LEFT)
        engine.state.config.multiplayer = left_spec
        engine.state.influence_snapshot = left_spec.turn_start(seats).influence

        engine._issue_attackers()
        offer = engine.state.pending_decision.payload_by_actor["A"]
        self.assertEqual(set(offer["defenders"]), {"B", pw_b.ref, battle_b.ref})

        self.assertTrue(
            session.act("pilot:A", {"action_id": "attack", "attackers": {attacker.ref: "B"}}).ok
        )

        # Positive: reselect within single defending player B (planeswalker and battle).
        reselect_attack(
            engine,
            AttackDeclarationAssignment(attacker.object_id, pw_b.ref, "planeswalker", "B", pw_b.logical_object_id),
            attacker_logical_id=attacker.logical_object_id,
            actor="A",
            effect_controller="A",
        )
        self.assertEqual(engine.state.combat.attackers[attacker.object_id], pw_b.ref)

        reselect_attack(
            engine,
            AttackDeclarationAssignment(attacker.object_id, battle_b.ref, "battle", "B", battle_b.logical_object_id),
            attacker_logical_id=attacker.logical_object_id,
            actor="A",
            effect_controller="A",
        )
        self.assertEqual(engine.state.combat.attackers[attacker.object_id], battle_b.ref)

        # Negative: reselect to C, C's planeswalker, or D's protected battle fails closed.
        for bad in (
            AttackDeclarationAssignment(attacker.object_id, "C", "player", "C"),
            AttackDeclarationAssignment(attacker.object_id, pw_c.ref, "planeswalker", "C", pw_c.logical_object_id),
            AttackDeclarationAssignment(attacker.object_id, battle_d.ref, "battle", "D", battle_d.logical_object_id),
        ):
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(CombatRelationshipStateError):
                reselect_attack(
                    engine,
                    bad,
                    attacker_logical_id=attacker.logical_object_id,
                    actor="A",
                    effect_controller="A",
                )
            self.assertEqual(authoritative_state_hash(engine.state), before)

        # Attack.RIGHT: only D and battles protected by D are legal reselection targets.
        right_spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, seats, attack=Attack.RIGHT)
        engine.state.config.multiplayer = right_spec
        engine.state.influence_snapshot = right_spec.turn_start(seats).influence
        reselect_attack(
            engine,
            AttackDeclarationAssignment(attacker.object_id, battle_d.ref, "battle", "D", battle_d.logical_object_id),
            attacker_logical_id=attacker.logical_object_id,
            actor="A",
            effect_controller="A",
        )
        self.assertEqual(engine.state.combat.attackers[attacker.object_id], battle_d.ref)
        with self.assertRaises(CombatRelationshipStateError):
            reselect_attack(
                engine,
                AttackDeclarationAssignment(attacker.object_id, "B", "player", "B"),
                attacker_logical_id=attacker.logical_object_id,
                actor="A",
                effect_controller="A",
            )

        # Attack.MULTIPLE: all opponents and their planeswalkers/battles are legal reselection targets.
        multi_spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, seats, attack=Attack.MULTIPLE)
        engine.state.config.multiplayer = multi_spec
        engine.state.influence_snapshot = multi_spec.turn_start(seats).influence
        reselect_attack(
            engine,
            AttackDeclarationAssignment(attacker.object_id, pw_c.ref, "planeswalker", "C", pw_c.logical_object_id),
            attacker_logical_id=attacker.logical_object_id,
            actor="A",
            effect_controller="A",
        )
        self.assertEqual(engine.state.combat.attackers[attacker.object_id], pw_c.ref)

    def test_b6w7_exile_land_play_reveals_before_move(self) -> None:
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=202612202,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.phase_index = 2
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.active_player = "A"
        engine.state.priority_player = "A"
        engine.state.players["A"].land_plays_remaining = 1
        engine.state.players["A"].stats.pop("land_play_accounting_v1", None)

        # Find a land card in A's library and exile it face down with play permission for A.
        land_card = None
        for oid in list(engine.state.players["A"].zones["library"]):
            candidate = engine.state.cards[oid]
            record = engine.card_record(candidate)
            if record is not None and "land" in record.type_line.casefold():
                land_card = candidate
                break
        self.assertIsNotNone(land_card)
        engine.move_card(land_card.object_id, "exile", log=False)
        mark_library_card_exiled_face_down(land_card, viewer="A")
        land_card.annotations["temporary_play_permission"] = {
            "controller": "A",
            "expires_turn": engine.state.turn_sequence,
            "source_id": "test-exile-source",
        }
        self.assertTrue(land_card.face_down)

        observed_before_move: list[tuple[bool, list[str], list[str]]] = []
        original_move_card = engine.move_card

        def spy_move_card(object_id: str, destination: str, *args, **kwargs):
            if object_id == land_card.object_id and destination == "battlefield":
                current = engine.state.cards[object_id]
                observed_before_move.append(
                    (current.face_down, list(current.known_to), list(current.revealed_to))
                )
            return original_move_card(object_id, destination, *args, **kwargs)

        with (
            patch.object(engine, "_compiled_land_play_permission", return_value=True),
            patch("quorune.rules.source_land_plays.source_land_play_choices", return_value=("base",)),
            patch.object(engine, "move_card", side_effect=spy_move_card),
        ):
            completed = execute_land_entry_priority_action(
                engine,
                seat="A",
                response={"card": land_card.ref, "from": "exile"},
                entry_action_id="b6w7-exile-land-1",
            )
        self.assertTrue(completed)
        self.assertEqual(len(observed_before_move), 1)
        face_down_at_move, known_at_move, revealed_at_move = observed_before_move[0]
        self.assertFalse(face_down_at_move)
        self.assertEqual(set(known_at_move), set(engine.seats))
        self.assertEqual(set(revealed_at_move), set(engine.seats))
        self.assertEqual(engine.state.cards[land_card.object_id].zone, "battlefield")

    def test_b6w7_exile_land_play_reveal_rolls_back_on_move_failure(self) -> None:
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=202612203,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.phase_index = 2
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.active_player = "A"
        engine.state.priority_player = "A"
        engine.state.players["A"].land_plays_remaining = 1
        engine.state.players["A"].stats.pop("land_play_accounting_v1", None)

        land_card = None
        for oid in list(engine.state.players["A"].zones["library"]):
            candidate = engine.state.cards[oid]
            record = engine.card_record(candidate)
            if record is not None and "land" in record.type_line.casefold():
                land_card = candidate
                break
        self.assertIsNotNone(land_card)
        engine.move_card(land_card.object_id, "exile", log=False)
        mark_library_card_exiled_face_down(land_card, viewer="A")
        before_hash = authoritative_state_hash(engine.state)

        with (
            patch.object(engine, "_compiled_land_play_permission", return_value=True),
            patch("quorune.rules.source_land_plays.source_land_play_choices", return_value=("base",)),
            patch.object(engine, "move_card", side_effect=GameRuleError("boom")),
        ):
            with self.assertRaises(GameRuleError) as ctx:
                execute_land_entry_priority_action(
                    engine,
                    seat="A",
                    response={"card": land_card.ref, "from": "exile"},
                    entry_action_id="b6w7-exile-land-rollback",
                )
        self.assertEqual(str(ctx.exception), "boom")
        self.assertEqual(authoritative_state_hash(engine.state), before_hash)
        self.assertTrue(engine.state.cards[land_card.object_id].face_down)
        self.assertEqual(engine.state.cards[land_card.object_id].zone, "exile")

    def test_b6w7_508_1g_508_1_509_1_fail_closed_boundaries(self) -> None:
        # Confirm that arbitrary uncompiled attack cost grammar still fails closed
        # in the runtime cost parser rather than silently allowing a free attack.
        from quorune.declaration_costs import parse_declaration_cost_line

        for line in (
            "Domain — Creatures can't attack you unless their controller pays {X} for each creature they control that's attacking you, where X is the number of basic land types among lands you control.",
            "Creatures can't attack you unless their controller pays {W/P} for each creature they control that's attacking you.",
        ):
            parsed = parse_declaration_cost_line(line)
            self.assertTrue(parsed.recognized)
            self.assertIsNone(parsed.template)
            self.assertIsNotNone(parsed.reason)


if __name__ == "__main__":
    unittest.main()
