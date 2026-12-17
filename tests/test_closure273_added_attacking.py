import unittest
from types import SimpleNamespace as NS

from quorune.model import CombatState
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient, apply_attacking_entry_move, attacking_card_entry_choice_facts,
    attacking_entry_choice, existing_attacker_choice,
)
from quorune.semantic_choices.attacking_card_entry import prepare_attacking_card_entry_choice
from quorune.semantic_choices.token_destination_plans import prepare_attacking_destinations


class AttackingResolutionTests(unittest.TestCase):
    def setUp(self):
        self.card = NS(object_id="x", logical_object_id="x@1", controller="A", zone="battlefield",
                       phased_out=False, attacking=None, tapped=False)
        self.combat = CombatState()
        seats = ("A", "B", "C")
        self.host = NS(active_seats=seats, state=NS(phase="combat", active_player="A",
            combat=self.combat, cards={"x": self.card}),
            _effective_card_data=lambda _: {"type_line": "Creature"},
            _type_parts=lambda _: ({"creature"}, set(), set()),
            _attack_target_details=self.target)
        walker = NS(ref="W", types=("planeswalker",), controller="C",
                    printed_name="Walker", logical_object_id="W@1")
        self.query = NS(active_seats=seats, seats=seats, objects=lambda **kw: (walker,),
                        object=lambda ref, **kw: walker)
        self.ctx = NS(actor="A", query=self.query, stack_ref="S", stack_label="Attack")

    def target(self, actor, ref):
        if ref in ("B", "C"):
            return dict(target=ref, kind="player", defending_player=ref)
        return dict(target=ref, kind="planeswalker" if ref == "W" else "battle",
                    defending_player="C", logical_object_id=ref + "@1")

    def prepare(self, effect):
        self.query.__dict__.update(attacking_card_entry_choice_facts(self.host, "A", effect))
        return prepare_attacking_card_entry_choice(effect, self.ctx)

    def commit(self, effect):
        apply_attacking_entry_move(self.host, effect, actor="A", reason="test")

    def test_generic_walker(self):
        effect = existing_attacker_choice(self.card, None, None)
        options = self.prepare(effect)
        self.assertEqual(["B", "C", "W"], [row["id"] for row in options["options"]])
        self.assertEqual(options, self.prepare(effect))
        self.commit(options["then_by_choice"]["W"][0])
        self.assertEqual({"x": "W"}, self.combat.attackers)
        self.assertIsNone(self.combat.declared_player_attacks)
        self.assertFalse(self.card.tapped)

    def test_departed_defender_and_stale_creature(self):
        effect = existing_attacker_choice(self.card, AttackingEntryRecipient("B", None))
        move, = self.prepare(effect).auto_continue.prepend_effects
        self.host.active_seats = ("A", "C")
        self.commit(move)
        self.assertFalse(self.combat.attackers)
        self.host.active_seats = ("A", "B", "C")
        self.card.logical_object_id = "x@2"
        self.commit(move)
        self.assertFalse(self.combat.attackers)
        self.card.logical_object_id = "x@1"
        self.commit(move)
        self.assertEqual({"x": "B"}, self.combat.attackers)
        self.assertIsNone(self.combat.declared_player_attacks)

    def test_fixed_battle(self):
        fixed = AttackingEntryRecipient("D", "D@1")
        for first, second in ((fixed, None), (None, fixed)):
            original = existing_attacker_choice(self.card, first)
            combined = attacking_entry_choice(original["attacking_card_entry"], second)
            result = self.prepare(combined)
            self.assertIsNone(result.request)
            move, = result.auto_continue.prepend_effects
            self.assertEqual(fixed.to_dict(), dict(move["attacking_entry"]["recipient"]))
        with self.assertRaises(ValueError):
            attacking_entry_choice(combined["attacking_card_entry"], AttackingEntryRecipient("C", None))
        self.assertFalse(self.combat.attackers)
        self.commit(move)
        self.assertEqual({"x": "D"}, self.combat.attackers)

    def test_fixed_token_preview(self):
        self.query.token_creation_preview = lambda: (
            {"_attacking_group": "any", "quantity": 2, "attacking": "W"},)
        result = prepare_attacking_destinations(
            {"quantity": 1, "name": "Warrior", "characteristics": {"type_line": "Creature"}},
            self.ctx, operation="choose_attacking_token_destinations", label="Mobilize", prefix="mobilize")
        self.assertIsNone(result.request)
        intent, = result.preparation_intents
        self.assertEqual(("W", "W"), intent.attacking_assignments)
        self.assertTrue(intent.sacrifice_at_end_step)
