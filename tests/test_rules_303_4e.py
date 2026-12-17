"""CR 303.4e distinguishes the source of an activation from its grantor."""
import unittest

import test_attached_static_characteristics as attached
import test_fixed_attachment_actions as fixed
from quorune.attachments import attach_objects
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash


class AuraAbilityOriginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for fixture in (fixed.FixedAttachmentActionRuntimeTests, attached.AttachedQuotedAbilityRuntimeTests):
            fixture.setUpClass()
            cls.addClassCleanup(fixture.tearDownClass)

    def test_aura_controller_cannot_use_the_bearers_granted_ability(self):
        fixture = attached.AttachedQuotedAbilityRuntimeTests()
        session = fixture.session(3034091)
        engine = session.engine
        source = fixture.add_fixture(engine, name="Attached Grant Damage Fixture", ref="grant", seat="A")
        body = fixture.creature(engine, ref="bearer", seat="B")
        attach_objects(engine.state.cards, source, body, source_timestamp=engine._next_zone_timestamp())
        ability, = [item for item in engine._activated_abilities(body)
                    if item.builtin_semantic_key == "fixture-attached-grant-damage:ability:granted:front:n2"]
        command = {"source": body.ref, "ability": ability.ability_id, "targets": ["A"]}
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            engine._activate("A", command)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.priority_player = "B"
        engine._activate("B", command)
        item = engine.state.stack[-1]
        self.assertEqual(("B", body.object_id), (item.controller, item.source_object_id))
        self.assertTrue(body.tapped)
        self.assertFalse(source.tapped)
        life = engine.state.players["A"].life
        fixture.resolve_top(engine)
        self.assertEqual(life - 1, engine.state.players["A"].life)

    def test_bearer_controller_cannot_move_the_aura_using_its_own_ability(self):
        fixture = fixed.FixedAttachmentActionRuntimeTests()
        session = fixture.session(3034092, players=4)
        engine = session.engine
        aura = fixture.add_card(engine, seat="A", name="Exclusive Moving Aura Fixture",
                                ref="moving", zone="battlefield")
        first, second = [engine._resolve_object("A", engine.create_token(
            seat, name="Bear " + seat, characteristics={
                "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
            })[0]) for seat in ("B", "C")]
        attach_objects(engine.state.cards, aura, first, source_timestamp=engine._next_zone_timestamp())
        engine.state.active_player = "B"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        for seat in "AB":
            engine.state.players[seat].mana_pool["U"] = 3
        command = {"source": aura.ref, "ability": "ab3", "targets": [second.ref]}
        engine.state.priority_player = "B"
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            engine._activate("B", command)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.priority_player = "A"
        engine._activate("A", command)
        item = engine.state.stack[-1]
        self.assertEqual(("A", aura.object_id), (item.controller, item.source_object_id))
        fixture.resolve_top(engine)
        self.assertEqual((second.object_id, "A", "B", "C"),
                         (aura.attached_to, aura.controller, first.controller, second.controller))
