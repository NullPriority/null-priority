import unittest
from types import SimpleNamespace

from fixed_trigger_runtime_fixture import FixedTriggerRuntimeFixture
from inherited_composition_fixture import InheritedNativeFixture
from tests import test_attack_keyword_triggers as keywords
from tests import test_combat_declaration_costs as costs
from tests import test_impl241_02 as entry
from quorune.ability_fragments import CombatKeywordTriggerKind
from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient, existing_attacker_choice, reselect_attacker_choice,
)
from quorune.rules.variant_spec import Attack, Variant, VariantSpec
from quorune.semantic_choices.attacking_card_entry import prepare_attacking_card_entry_choice


class AttackChoices(InheritedNativeFixture, unittest.TestCase):
    setUp = entry.CombatEntryTests.setUp
    token = entry.CombatEntryTests.token

    def prepare(self, effect, actor):
        query = self.engine._semantic_choice_query(actor, effect=effect)
        return prepare_attacking_card_entry_choice(effect, SimpleNamespace(query=query, actor=actor))

    def test_directional(self):
        card = self.token("A")
        allowed = self.token("C", "Token Battle — Siege", protector="B")
        excluded = self.token("B", "Token Battle — Siege", protector="C")
        effect = existing_attacker_choice(card)
        full = self.prepare(effect, "A")
        self.assertEqual(["B", "C", "D"], [option["id"] for option in full["options"][:3]])
        self.state.config.multiplayer = VariantSpec.resolve(
            Variant.FREE_FOR_ALL, tuple("ABCD"), attack=Attack.LEFT)
        self.combat.defending_players = ["B"]
        limited = self.prepare(effect, "A")
        self.assertEqual(["B", allowed.ref], [option["id"] for option in limited["options"]])
        self.assertNotIn(excluded.ref, limited["then_by_choice"])
        self.assertEqual(limited, self.prepare(effect, "A"))
        self.engine.apply_effect(limited["then_by_choice"][allowed.ref][0], actor="A")
        self.assertEqual(allowed.ref, card.attacking)
        self.assertIsNone(self.combat.declared_player_attacks)

    def test_repair286_attack_AttackChoices_redirect(self):
        card, other = self.token("A"), self.token("A")
        battle = self.token("A", "Token Battle — Siege", protector="C")
        commit_attack_declaration(self.combat, self.state.cards, controller="A",
            assignments=tuple(AttackDeclarationAssignment(c.object_id, "B", "player", "B")
                              for c in (card, other)), capture_declared_players=True)
        self.combat.blockers[card.object_id] = []
        effect = reselect_attacker_choice(card, effect_controller="D")
        choice = self.prepare(effect, "D")
        self.assertNotIn("A", choice["then_by_choice"])
        self.assertIn("D", choice["then_by_choice"])
        move, = choice["then_by_choice"][battle.ref]
        before = self.combat.to_dict()
        with self.assertRaises(GameRuleError):
            self.engine.apply_effect(move, actor="B")
        self.assertEqual(before, self.combat.to_dict())
        battle.phased_out = True
        with self.assertRaises(GameRuleError):
            self.engine.apply_effect(move, actor="D")
        self.assertEqual(before, self.combat.to_dict())
        battle.phased_out = False
        self.engine.apply_effect(move, actor="D")
        restored = CombatState.from_dict(self.combat.to_dict())
        self.assertEqual(("B",), restored.declared_player_attacks.players)
        self.assertEqual([], restored.blockers[card.object_id])
        self.assertEqual("C", self.engine._defending_player_for_attacker(card.object_id, battle.ref))
        self.assertEqual("B", self.engine._defending_player_for_attacker(other.object_id, "B"))
        self.combat.last_attacks[card.object_id]["attacker"] = "obsolete"
        self.assertIsNone(self.prepare(effect, "D").request)

    def test_repair286_attack_AttackChoices_fixed(self):
        walker = self.token("B", "Token Planeswalker")
        fixed = AttackingEntryRecipient(walker.ref, walker.logical_object_id)
        cards = [self.token("A"), self.token("A")]
        moves = []
        for card, instructions in zip(cards, ((None, fixed), (fixed, None))):
            effect = existing_attacker_choice(card, *instructions)
            result = self.prepare(effect, "A")
            self.assertIsNone(result.request)
            moves.append(result.auto_continue.prepend_effects[0])
        self.engine.apply_effect(moves[0], actor="A")
        self.assertEqual(walker.ref, cards[0].attacking)
        walker.phased_out = True
        self.engine.apply_effect(moves[1], actor="A")
        self.assertIsNone(cards[1].attacking)
        self.assertNotIn(cards[1].object_id, self.combat.attackers)


class PaymentTriggers(FixedTriggerRuntimeFixture, unittest.TestCase):
    fragment = staticmethod(keywords.AttackKeywordTriggerIntegrationTests.fragment)

    def test_repair286_attack_PaymentTriggers_sacrifice(self):
        game = self.session(508020286, players=3)
        engine, state = game.engine, game.state
        state.phase_index, state.phase, state.step = 5, "combat", "declare_attackers"
        state.combat = CombatState()
        sources = [self.add_card(engine, seat=seat, name="Any Creature Death Counter Trigger Fixture",
                                 ref="death-" + seat, zone="battlefield") for seat in "ABC"]
        self.register_trigger(engine, sources[0])
        payer = costs.CombatDeclarationCostTests.creature(engine, "A", "Sacrificed Attacker",
            oracle_text=("This creature can't attack unless you pay {1}.\n"
                         "{T}, Sacrifice this creature: Add one mana of any type."),
            keywords=("Haste", "Vigilance"), activated_ability=costs._TAP_SAC_ANY_COLOR_ABILITY)
        survivor = keywords.AttackKeywordTriggerIntegrationTests.permanent(
            self, engine, "Battle Cry attacker", CombatKeywordTriggerKind.BATTLE_CRY)
        engine._issue_attackers()
        result = game.act("pilot:A", {"a": "attack", "atk": {payer.ref: "B", survivor.ref: "C"},
                                      "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertNotIn(payer.object_id, state.combat.attackers)
        decision = state.pending_decision
        self.assertEqual("trigger.order", decision.kind)
        self.assertEqual(["A"], decision.actors)
        self.assertIsNone(state.priority_player)
        refs = [row["id"] for row in decision.payload_by_actor["A"]["triggers"]]
        self.assertEqual(2, len(refs))
        self.assertFalse(game.act("pilot:A", {"action_id": "order", "triggers": refs[:1]}).ok)
        self.assertIsNone(game.state.priority_player)
        result = game.act("pilot:A", {"action_id": "order", "triggers": refs[::-1]})
        self.assertTrue(result.ok, result.summary)
        stack = game.state.stack
        self.assertEqual(refs[::-1], [item.ref for item in stack[:2]])
        self.assertEqual(["A", "A", "B", "C"], [item.controller for item in stack])
        self.assertCountEqual([survivor.object_id, *(c.object_id for c in sources)],
                              [item.source_object_id for item in stack])
        self.assertEqual("A", game.state.priority_player)
