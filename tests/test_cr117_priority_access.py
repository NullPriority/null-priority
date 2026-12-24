import json
import unittest
from unittest.mock import patch

from common import ROOT, load_assets, make_rules_fixture_session, find_fixture_card
from quorune.abilities import parse_activated_abilities
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from priority_counter_fixture import isolated_counter


class PriorityAccessTests(unittest.TestCase):
    def test_heading(self):
        rows = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf8"))["rules"]
        heading, = [r for r in rows if r["rule_id"] == "117"]
        self.assertEqual("Timing and Priority", heading["heading"])
        self.assertIsNone(heading["parent_rule_id"])
        self.assertEqual("164cedbfbabe43af7e66f9679bbd2833251199cb517eed83633bef1fb01e4597",
                         heading["text_sha256"])
        for key, parent in (("117.1", "117"), ("117.1a", "117.1"), ("117.1b", "117.1")):
            child, = [r for r in rows if r["rule_id"] == key]
            self.assertIsNone(child["heading"])
            self.assertEqual(parent, child["parent_rule_id"])

    def exercise(self, engine, submit):
        state = engine.state
        state.active_player = "B"
        state.phase, state.step, state.phase_index = "precombat_main", "main", 3
        for holder in (None, "B"):
            if holder:
                engine._grant_priority(holder)
            self.assertEqual(holder, state.priority_player)
            before = authoritative_state_hash(state)
            with self.assertRaisesRegex(GameRuleError, "^A does not have priority$"):
                submit()
            self.assertEqual(before, authoritative_state_hash(state))
        engine._grant_priority("A")
        self.assertEqual("A", state.priority_player)
        depth = len(state.stack)
        submit()
        self.assertEqual(depth + 1, len(state.stack))
        self.assertEqual("A", state.stack[-1].controller)

    def test_instant(self):
        fixture = isolated_counter(self)
        engine = fixture.session(11701, players=2).engine
        target = fixture.put_spell_on_stack(engine, "B", "Unanswerable Test Spell", ref="S900")
        card = fixture.card(engine, "A", "Counterspell")
        engine.move_card(card.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool["U"] = 2
        self.exercise(engine, lambda: engine._cast("A", {
            "card": card.ref, "targets": [target.ref], "pay": "manual", "payment": {"U": 2}}))
        self.assertEqual(card.object_id, engine.state.stack[-1].card_object_id)

    def test_priority_alone_cannot_cast_an_ordinary_artifact(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        engine = make_rules_fixture_session(db, first, second, players=2, seed=11703).engine
        state = engine.state
        card = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(card.object_id, "hand", log=False)
        state.phase, state.step, state.phase_index = "precombat_main", "main", 3
        state.active_player = "B"
        state.players["A"].mana_pool["U"] = 1
        engine._grant_priority("A")
        self.assertFalse(state.stack)
        self.assertEqual("A", state.priority_player)
        action = {"card": card.ref, "pay": "manual", "payment": {"U": 1}}
        before = authoritative_state_hash(state)
        with self.assertRaisesRegex(GameRuleError, "^Sorcery-speed action requires the active player$"):
            engine._cast("A", action)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.active_player = "A"
        engine._cast("A", action)
        self.assertEqual(card.object_id, engine.state.stack[-1].card_object_id)

    def test_activation(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        engine = make_rules_fixture_session(db, first, second, players=2, seed=11702).engine
        source = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(source.object_id, "battlefield", controller="A", tapped=False, log=False)
        ability = parse_activated_abilities(
            card_name="Priority fixture", oracle_text="{0}: Draw a card.", keywords=())[0]
        with patch.object(engine, "_activated_abilities", return_value=(ability,)):
            self.exercise(engine, lambda: engine._activate("A", {
                "source": source.ref, "ability": ability.ability_id}))
