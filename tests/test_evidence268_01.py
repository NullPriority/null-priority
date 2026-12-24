"""Boundary checks for prices, permanent spells and attachment eligibility."""

import unittest

from common import find_fixture_card, load_assets
import test_extort_rules as extort
import test_recovered265_04 as types_fixture
from test_recovered265_05 import witness
from quorune.characteristic_evaluation import type_parts
from quorune.errors import GameRuleError
from quorune.haste import (
    summoning_sickness_prohibits_declaration,
    summoning_sickness_prohibits_tap_or_untap_cost,
)
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.attachment_actions import equipment_attachment_is_legal


class PermanentBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.prepared_rules_by_players = {}

    make_engine = types_fixture.BattleTypeBoundaries.make_engine
    card = staticmethod(types_fixture.BattleTypeBoundaries.card)
    soldier = types_fixture.BattleTypeBoundaries.soldier

    def test_artifact_window_and_countered_permanents(self):
        for name, seat, color in (("Sol Ring", "A", "C"), ("Birds of Paradise", "B", "G")):
            with self.subTest(card=name):
                engine = self.make_engine(268011)
                state = engine.state
                state.active_player = state.priority_player = seat
                state.phase, state.step, state.phase_index = "precombat_main", "main", 3
                spell = find_fixture_card(engine, seat, name)
                engine.move_card(spell.object_id, "hand", log=False)
                state.players[seat].mana_pool[color] = 2
                action = {"card": spell.ref, "from": "hand", "pay": "manual", "payment": {color: 1}}

                def offered():
                    return any(row.get("id") == "cast:" + spell.ref
                               for row in engine._priority_action_hints(seat)["actions"])

                self.assertTrue(offered())
                state.priority_player = "A" if seat == "B" else "B"
                before = authoritative_state_hash(state)
                with self.assertRaises(GameRuleError):
                    engine._cast(seat, action)
                self.assertEqual(before, authoritative_state_hash(state))
                state.priority_player = seat
                lower = StackItem(stack_id="lower", ref="S-lower", kind="triggered_ability",
                                  controller=seat, label="Earlier ability", visibility=list(engine.active_seats))
                state.stack.append(lower)
                self.assertFalse(offered())
                before = authoritative_state_hash(state)
                with self.assertRaises(GameRuleError):
                    engine._cast(seat, action)
                self.assertEqual(before, authoritative_state_hash(state))
                self.assertIs(lower, state.stack.pop())
                engine._cast(seat, action)
                item, = state.stack
                self.assertEqual(("stack", seat, spell.object_id),
                                 (spell.zone, item.controller, item.card_object_id))
                self.assertEqual(1, state.players[seat].mana_pool[color])
                state.priority_player = seat
                engine._counter_stack_item(item.ref)
                self.assertFalse(state.stack)
                self.assertEqual("graveyard", spell.zone)
                self.assertIn(spell.object_id, state.players[seat].zones["graveyard"])
                for player in state.players.values():
                    self.assertNotIn(spell.object_id, player.zones["battlefield"])

    def test_artifact_resolves_under_new_controller(self):
        engine = self.make_engine(268012)
        state = engine.state
        state.active_player = state.priority_player = "A"
        state.phase, state.step, state.phase_index = "precombat_main", "main", 3
        spell = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(spell.object_id, "hand", log=False)
        state.players["A"].mana_pool["C"] = 1
        engine._cast("A", {"card": spell.ref, "from": "hand", "pay": "manual", "payment": {"C": 1}})
        item, = state.stack
        item.controller = spell.controller = "B"
        engine.permissions.invalidate_current()
        state.pending_decision = state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertFalse(state.stack)
        self.assertEqual(("A", "B", "battlefield"), (spell.owner, spell.controller, spell.zone))
        self.assertIn(spell.object_id, state.players["B"].zones["battlefield"])
        self.assertNotIn(spell.object_id, state.players["A"].zones["battlefield"])

    def test_subtype_boundaries(self):
        for line, types, terms in (
            ("Artifact", {"artifact"}, set()),
            ("Artifact — Food Equipment", {"artifact"}, {"food", "equipment"}),
            ("Creature — Human Soldier", {"creature"}, {"human", "soldier"}),
            ("Artifact Creature — Golem", {"artifact", "creature"}, {"golem"}),
        ):
            with self.subTest(line=line):
                self.assertEqual((types, terms, set()), type_parts(line))

    def test_vehicle_needs_an_ability_and_equipment_needs_a_creature(self):
        engine = self.make_engine(268013)
        state = engine.state
        state.active_player = state.priority_player = "A"
        state.phase, state.step, state.phase_index = "precombat_main", "main", 3
        pilot = self.soldier(engine, "A")

        def token(name, line, **extra):
            ref, = engine.create_token("A", name=name, characteristics={"type_line": line, **extra})
            return self.card(engine, ref)

        vehicle = token("Empty carriage", "Token Artifact — Vehicle", power="2", toughness="3")
        land = token("Plain land", "Token Land")
        gear = token("Harness", "Token Artifact — Equipment")
        self.assertTrue(equipment_attachment_is_legal(engine, gear, pilot))
        for target in (vehicle, land, gear):
            self.assertFalse(equipment_attachment_is_legal(engine, gear, target))
        self.assertEqual(({"artifact"}, {"vehicle"}), engine._effective_type_parts(vehicle)[:2])
        hints = engine._priority_action_hints("A")["actions"]
        self.assertFalse(any(row["id"].startswith("activate:" + vehicle.ref + ":") for row in hints))

    def test_reacquisition_restarts_both_control_checks(self):
        engine = self.make_engine(268015)
        body = self.soldier(engine, "A")
        original = body.logical_object_id

        def restricted(expected):
            self.assertEqual(expected, summoning_sickness_prohibits_declaration(engine, body))
            self.assertEqual(expected, summoning_sickness_prohibits_tap_or_untap_cost(engine, body))

        engine.state.players["A"].turns_begun += 1
        restricted(False)
        engine.change_control(body.object_id, "B", reason="borrow")
        restricted(True)
        engine.change_control(body.object_id, "A", reason="return")
        restricted(True)
        engine.state.players["B"].turns_begun += 1
        restricted(True)
        engine.state.players["A"].turns_begun += 1
        restricted(False)
        self.assertEqual(original, body.logical_object_id)

    def test_extort_rebuilds_menu_after_first_payment(self):
        with witness(extort.ExtortRuntimeTests) as fixture:
            game = fixture.session(268016)
            engine = game.engine
            fixture.add(engine, "Syndic of Tithes")
            fixture.add(engine, "Basilica Screecher")
            target = fixture.add(engine, "Generic Bound Body", seat="B")
            spell = fixture.add(engine, "Unsummon", zone="hand")
            action = fixture.ready(game, spell, {"U": 1, "W": 1, "B": 1})
            fixture.checkpoint(game)
            result = game.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)

            def menu():
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                return set(ctx["legal_actions"][0]["choice_schema"]["legal_values"])

            self.assertEqual("semantic.choice", fixture.resolve(game).kind)
            self.assertEqual({"decline", "W", "B"}, menu())
            self.assertTrue(game.act("pilot:A", {"action_id": "choose", "pay": "W"}).ok)
            if not game.state.pending_decision or game.state.pending_decision.kind != "semantic.choice":
                fixture.resolve(game)
            self.assertEqual({"decline", "B"}, menu())
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "pay": "W"}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertTrue(game.act("pilot:A", {"action_id": "choose", "pay": "B"}).ok)
            fixture.resolve(game)
            self.assertEqual([46, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
            fixture.replay(game, load=True)
