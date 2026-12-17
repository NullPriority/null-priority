import json
import unittest
from types import SimpleNamespace

from quorune.abilities import parse_activated_abilities
from quorune.activation_usage import (
    ActivationLimit, ActivationUsageError, activation_usage_verdict, commit_activation_usage,
)
from quorune.rules.activation.battlefield_grants import _grant_binding
from quorune.rules.activation.query import bind_donor_activation_catalog
from quorune.rules.linked_exile_activations import GrantOrigin


class ActivationScopeTests(unittest.TestCase):
    def parse(self, text):
        return parse_activated_abilities(card_name="Probe", oracle_text=text)

    def test_scope_intersection(self):
        prefix = "{1}: Draw a card. "
        pair = "This ability functions only in your hand or in your graveyard."
        single = "Activate only from your graveyard."
        for first, last in ((pair, single), (single, pair)):
            ability, = self.parse(prefix + first + " " + last)
            self.assertEqual(("graveyard",), ability.zones)
        with self.assertRaisesRegex(ValueError, "exclude every"):
            self.parse(prefix + pair + " Activate only from exile.")

    def test_cumulative_exclusions(self):
        prefix = "{1}: Draw a card. "
        clauses = ("This ability doesn't function in your graveyard. "
                   "This ability does not function on the battlefield or in exile.")
        ability, = self.parse(prefix + clauses)
        self.assertEqual(("hand", "library", "stack", "command", "ante", "outside_game", "pregame"),
                         ability.zones)
        with self.assertRaisesRegex(ValueError, "exclude every"):
            self.parse(prefix + clauses + " Activate only from exile.")

    def test_separate_paragraphs(self):
        line = "{1}: Draw a card."
        first, second = self.parse('Draw a card.\nCreatures gain "{T}: Add {G}."\n' + line + "\n" + line)
        self.assertNotEqual(first.ability_id, second.ability_id)
        self.assertEqual(("battlefield",), first.zones)
        mana, targeted = self.parse("{T}: Add {G}.\n{T}: Add {G}. Tap target creature.")
        self.assertTrue(mana.mana_ability)
        self.assertFalse(targeted.mana_ability)

    def test_bound_grant_reload(self):
        printed, = self.parse("{1}: Draw a card. Activate only once each turn.")
        self.assertIs(printed.activation_limit, ActivationLimit.ONCE_PER_TURN)

        def bound(instance, recipient="r1"):
            binding = _grant_binding(GrantOrigin(recipient, None, 0), GrantOrigin("d1", None, 0),
                                     ("grant", 8, instance))
            ability, = bind_donor_activation_catalog(
                SimpleNamespace(logical_object_id="d1"), [(printed, printed.builtin_semantic_key)],
                binding_identity=binding, ability_prefix="battlefield-creature", first_line_index=35000,
            )
            return dict(ability_id=ability.ability_id, limit=ability.activation_limit)

        source = SimpleNamespace(annotations={}, logical_object_id="r1", zone="battlefield")
        commit_activation_usage(source, turn_sequence=3, **bound(0))
        saved = json.dumps(source.annotations)
        source.annotations = json.loads(saved)
        with self.assertRaises(ActivationUsageError):
            commit_activation_usage(source, turn_sequence=3, **bound(0))
        self.assertEqual(saved, json.dumps(source.annotations))
        self.assertTrue(activation_usage_verdict(source, turn_sequence=3, **bound(1)).available)
        self.assertTrue(activation_usage_verdict(source, turn_sequence=4, **bound(0)).available)
        self.assertNotEqual(bound(0), bound(0, "r2"))
        for bad in ({"once_per_turn_activations": {"other": 4}},
                    {"second_boast_activations": {"other": 3}}):
            source.annotations = bad.copy()
            with self.assertRaises(ActivationUsageError):
                commit_activation_usage(source, turn_sequence=3, **bound(0))
            self.assertEqual(bad, source.annotations)
