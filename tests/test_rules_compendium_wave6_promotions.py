"""Wave 6b real multi-scenario promotion tests for CR 104, 105, 202.2f, and 205.4."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import keep_all, load_assets, make_session
from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.model import CardInstance
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.casting.public_conditions import legendary_spell_cast_is_legal
from native_database_fixture import native_database_teardown


class RulesCompendiumWave6PromotionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_wave6p_cr205_4e_legendary_spell_restriction_real_host(self):
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=20540)
        keep_all(session)
        host = session.engine
        # Negative: seat A controls no legendary creature or planeswalker
        self.assertFalse(legendary_spell_cast_is_legal(host, "A", "Legendary Sorcery"))
        self.assertFalse(legendary_spell_cast_is_legal(host, "A", "Legendary Instant"))
        # Non-legendary sorcery always legal
        self.assertTrue(legendary_spell_cast_is_legal(host, "A", "Sorcery"))
        # Interaction: opponent's legendary creature does not satisfy seat A
        opp_leg = CardInstance(
            object_id="w6-opp-leg", ref="w6-opp-leg", oracle_id="w6-opp-leg",
            printed_name="Opponent Legend", owner="B", controller="B", zone="battlefield",
        )
        host.state.cards[opp_leg.object_id] = opp_leg
        host.state.players["B"].zones["battlefield"].append(opp_leg.object_id)
        opp_data = {"type_line": "Legendary Creature — Human", "name": "Opponent Legend", "colors": ["W"], "keywords": [], "mana_cost": "{2}{W}", "mana_value": 3, "power": "2", "toughness": "2", "oracle_text": ""}
        orig_eff = host._effective_card_data
        def _eff(card, **kwargs):
            if card.object_id == "w6-opp-leg":
                return opp_data
            if card.object_id == "w6-own-leg":
                return {"type_line": "Legendary Planeswalker — Jace", "name": "Own Legend", "colors": ["U"], "keywords": [], "mana_cost": "{2}{U}", "mana_value": 3, "loyalty": "3", "oracle_text": ""}
            return orig_eff(card, **kwargs)
        host._effective_card_data = _eff
        try:
            self.assertFalse(legendary_spell_cast_is_legal(host, "A", "Legendary Sorcery"))
            # Positive: own unphased legendary planeswalker unlocks cast
            own_leg = CardInstance(
                object_id="w6-own-leg", ref="w6-own-leg", oracle_id="w6-own-leg",
                printed_name="Own Legend", owner="A", controller="A", zone="battlefield",
            )
            host.state.cards[own_leg.object_id] = own_leg
            host.state.players["A"].zones["battlefield"].append(own_leg.object_id)
            self.assertTrue(legendary_spell_cast_is_legal(host, "A", "Legendary Sorcery"))
            self.assertTrue(legendary_spell_cast_is_legal(host, "A", "Legendary Instant"))
            # Interaction: phased-out legendary planeswalker stops satisfying CR 205.4e
            own_leg.phased_out = True
            self.assertFalse(legendary_spell_cast_is_legal(host, "A", "Legendary Sorcery"))
        finally:
            host._effective_card_data = orig_eff

    def test_wave6p_cr105_2_105_3_202_2f_color_layers_replace_add_and_remove(self):
        card = CardInstance(
            object_id="w6-col-1", ref="w6-col-1", oracle_id="w6-col-1",
            printed_name="Color Probe", owner="A", controller="A", zone="battlefield",
        )
        base = {
            "name": "Color Probe", "mana_cost": "{1}{G}", "mana_value": 2,
            "type_line": "Creature — Bear", "oracle_text": "",
            "colors": ["G"], "keywords": [], "power": "2", "toughness": "2",
            "ability_fragments": [], "activated_abilities": [],
        }
        # Positive: printed green (105.2)
        self.assertEqual(["G"], evaluate_card_characteristics(card, base)["colors"])
        # Replace (105.3 / 202.2f): Layer 5 set_colors replaces prior colors
        set_r = ContinuousEffect("e1", "s1", Layer.COLOR, "5", 1, operations=(ContinuousOperation("set_colors", ("R",)),))
        self.assertEqual(["R"], evaluate_card_characteristics(card, base, runtime_effects=(set_r,))["colors"])
        # Interaction: add_colors adds onto current colors (canonical WUBRG order); later remove_colors strips it
        add_u = ContinuousEffect("e2", "s2", Layer.COLOR, "5", 2, operations=(ContinuousOperation("add_colors", ("U",)),))
        self.assertEqual(["U", "R"], evaluate_card_characteristics(card, base, runtime_effects=(set_r, add_u))["colors"])
        rm_r = ContinuousEffect("e3", "s3", Layer.COLOR, "5", 3, operations=(ContinuousOperation("remove_colors", ("R",)),))
        self.assertEqual(["U"], evaluate_card_characteristics(card, base, runtime_effects=(set_r, add_u, rm_r))["colors"])
        # Removing all colors produces colorless; empty set_colors is rejected fail-closed
        rm_all = ContinuousEffect("e4", "s4", Layer.COLOR, "5", 4, operations=(ContinuousOperation("remove_colors", ("R", "U")),))
        self.assertEqual([], evaluate_card_characteristics(card, base, runtime_effects=(set_r, add_u, rm_all))["colors"])
        # Negative: later set_colors timestamp wins over earlier add_colors
        set_g = ContinuousEffect("e5", "s5", Layer.COLOR, "5", 5, operations=(ContinuousOperation("set_colors", ("G",)),))
        self.assertEqual(["G"], evaluate_card_characteristics(card, base, runtime_effects=(add_u, set_g))["colors"])

    def test_wave6p_cr205_4b_supertype_independence_on_type_change(self):
        card = CardInstance(
            object_id="w6-sup-1", ref="w6-sup-1", oracle_id="w6-sup-1",
            printed_name="Snow Legend", owner="A", controller="A", zone="battlefield",
        )
        base = {
            "name": "Snow Legend", "mana_cost": "{3}", "mana_value": 3,
            "type_line": "Legendary Snow Artifact", "oracle_text": "",
            "colors": [], "keywords": [], "power": None, "toughness": None,
            "ability_fragments": [], "activated_abilities": [],
        }
        # Positive + Interaction: turning artifact into Creature preserves Legendary and Snow supertypes
        add_creature = ContinuousEffect(
            "e-type", "s-type", Layer.TYPE, "4", 1,
            operations=(ContinuousOperation("add_types", ("Creature",), field="card_types"),),
        )
        result = evaluate_card_characteristics(card, base, runtime_effects=(add_creature,))
        self.assertIn("Legendary", result["type_line"])
        self.assertIn("Snow", result["type_line"])
        self.assertIn("Creature", result["type_line"])
        # Negative: setting card type without Snow/Legendary does not add supertypes to a plain artifact
        plain_base = {**base, "type_line": "Artifact"}
        plain_res = evaluate_card_characteristics(card, plain_base, runtime_effects=(add_creature,))
        self.assertNotIn("Legendary", plain_res["type_line"])
        self.assertNotIn("Snow", plain_res["type_line"])
        self.assertIn("Creature", plain_res["type_line"])

    def test_wave6p_cr104_3a_104_5_104_1_concession_exit_and_win_with_replay(self):
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=10430)
        keep_all(session)
        before = authoritative_state_hash(session.state)
        did = session.state.pending_decision.decision_id
        # Negative: confirm_concede=False rejects without state change, and wrong decision_id rejects
        self.assertFalse(session.act("pilot:A", {"action": "concede_self", "confirm_concede": False, "decision_id": did}).ok)
        self.assertFalse(session.act("pilot:A", {"action": "concede_self", "confirm_concede": True, "decision_id": "stale-id"}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        # Positive + Multiplayer: out-of-turn player B concedes self at any time (CR 104.3a), leaving A's decision intact
        self.assertTrue(session.act("pilot:B", {"action": "concede_self", "confirm_concede": True, "decision_id": did}).ok)
        self.assertIn("B", session.state.eliminated_players)
        self.assertNotIn("B", session.engine.active_seats)
        self.assertNotIn("A", session.state.eliminated_players)
        self.assertFalse(session.state.game_over)
        # Interaction: active player A concedes with explicit confirmation; C (now holding priority or out-of-turn) concedes -> D wins immediately (CR 104.1)
        self.assertFalse(session.act("pilot:A", {"a": "concede"}).ok)
        self.assertTrue(session.act("pilot:A", {"a": "concede", "confirm_concede": True}).ok)
        self.assertIn("A", session.state.eliminated_players)
        if "C" in session.state.pending_decision.actors:
            c_res = session.act("pilot:C", {"a": "concede", "confirm_concede": True})
        else:
            cur = session.state.pending_decision.decision_id
            c_res = session.act("pilot:C", {"action": "concede_self", "confirm_concede": True, "decision_id": cur})
        self.assertTrue(c_res.ok, c_res.summary)
        self.assertTrue(session.state.game_over)
        self.assertEqual("D", session.state.winner)
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "cr104_concede_win"
            session.save(target)
            self.assertTrue(replay_record(target, self.db, verify=True)["ok"])


if __name__ == "__main__":
    unittest.main()
