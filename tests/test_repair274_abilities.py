import unittest
from dataclasses import replace

from quorune.abilities import parse_activated_abilities, choose_ability
from quorune.errors import GameRuleError
from quorune.model import StackItem
import test_stack_counter_rules as fixtures


class AbilityTests(unittest.TestCase):
    def test_activation_roles(self):
        mana, repeated = parse_activated_abilities(
            card_name="Test", oracle_text='Draw a card.\n{T}: Add {G}.\n{T}: Add {G}.\nWhenever you draw a card, gain 1 life.\nFlying'
        )
        self.assertTrue(mana.mana_ability)
        self.assertIs(repeated, choose_ability((mana, repeated), repeated.ability_id))
        self.assertEqual((1, 2), (mana.line_index, repeated.line_index))
        with self.assertRaises(ValueError):
            replace(mana, loyalty_delta=0)
        with self.assertRaises(ValueError):
            replace(mana, target_schema={"count": 1})

    def test_activation_origins(self):
        def zones(extra):
            ability, = parse_activated_abilities(card_name="Test", oracle_text="{1}: Draw a card." + extra)
            return ability.zones

        self.assertEqual(("battlefield",), zones(""))
        denied = " This ability doesn't function in your hand."
        self.assertEqual(("graveyard",), zones(" Activate only from your hand or your graveyard." + denied))
        with self.assertRaises(ValueError):
            zones(" Activate only from your hand." + denied)

    def test_counter_identity(self):
        fixture = fixtures.StackCounterRuleTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        helper = fixture()
        engine = helper.session(274113, players=3).engine
        spell = helper.put_spell_on_stack(engine, "B", "Unanswerable Test Spell", ref="S-1")
        engine.state.cards[spell.card_object_id].annotations["cant_be_countered"] = True
        trigger = StackItem("trigger", "S-2", "triggered_ability", "B", "Trigger",
                            source_object_id=spell.card_object_id)
        copy = replace(trigger, stack_id="S-2", ref="S-3", controller="C",
                       context={"copied_from_stack": trigger.ref})
        engine.state.stack.extend([trigger, copy])

        def counter(item):
            engine._counter_stack_item(item.ref, reason="counter witness", countered_by="A")

        with self.assertRaises(GameRuleError):
            counter(trigger)
        self.assertEqual([spell, trigger, copy], engine.state.stack)
        copy.stack_id = "copy"
        counter(spell)
        trigger.context["cant_be_countered"] = True
        counter(trigger)
        self.assertEqual([spell, trigger, copy], engine.state.stack)
        trigger.context.clear()
        counter(trigger)
        self.assertEqual([spell, copy], engine.state.stack)
        self.assertEqual({"copied_from_stack": trigger.ref}, copy.context)
        self.assertEqual("stack", engine.state.cards[spell.card_object_id].zone)

    def test_block_loss(self):
        import test_combat_declaration_restrictions as combat
        fixture = combat.CombatDeclarationRestrictionTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        helper = fixture()
        engine = helper.make_combat_session(274112, players=2).engine
        attacker = helper.creature(engine, "A", "Attacker")
        blocker = helper.creature(engine, "B", "Blocker", oracle_text="This creature can't block.")
        self.assertFalse(engine._can_block(attacker, blocker)[0])
        combat.commit_continuous_effect(engine.state, combat.ContinuousEffect(
            effect_id="test:loss", source_id="test:loss", layer=combat.Layer.ABILITY,
            sublayer="6", timestamp=engine._next_zone_timestamp(),
            operations=(combat.ContinuousOperation("remove_all_abilities"),),
            origin=combat.ContinuousEffectOrigin.RESOLUTION,
            duration=combat.ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(combat.ContinuousObjectIdentity(blocker.object_id, blocker.logical_object_id),),
        ))
        engine.permissions.invalidate_current()
        self.assertTrue(engine._can_block(attacker, blocker)[0])
