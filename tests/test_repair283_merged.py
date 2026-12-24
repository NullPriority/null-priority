import unittest
from types import SimpleNamespace

import test_closure273_join_transform as transforms
import test_permanent_composition as fixtures
from quorune.composition_departure_batch import _group_facts
from quorune.composition_replacements import validate_composition_replacements
from quorune.errors import GameRuleError
from quorune.permanent_transform import commit_source_flip


class GroupTests(unittest.TestCase):
    def test_redirect_binding(self):
        prepared = fixtures.CompositionReplacementProjectionTests().prepared()
        validate_composition_replacements(prepared)
        prepared.destination = "library"
        with self.assertRaisesRegex(GameRuleError, "resolved event"):
            validate_composition_replacements(prepared)
        prepared.destination = "exile"
        prepared.effects *= 2
        with self.assertRaisesRegex(GameRuleError, "Ambiguous"):
            validate_composition_replacements(prepared)

    def test_incomplete_group(self):
        states = tuple({"object_id": key} for key in ("a", "b"))
        group = SimpleNamespace(subject=SimpleNamespace(physical_states=states))
        cards = {key: SimpleNamespace(object_id=key) for key in ("a", "b")}
        for order in (("a",), ("a", "a"), ("b", "a", "b")):
            with self.assertRaisesRegex(GameRuleError, "physical departure group"):
                _group_facts(None, group, cards, cards, order, "departure")

    def test_flip_retry(self):
        fixture = transforms.FlipTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        project = fixture.host._copyable_characteristics
        normal = project.side_effect
        before = fixture.root.to_dict()
        project.side_effect = ValueError("unavailable face")
        with self.assertRaises(ValueError):
            commit_source_flip(fixture.host, fixture.intent)
        self.assertEqual(before, fixture.root.to_dict())
        project.side_effect = normal
        self.assertEqual(fixture.root.ref, commit_source_flip(fixture.host, fixture.intent))
        values = transforms.composition_copiable_values(fixture.root.permanent_composition)
        self.assertEqual(["Haste"], values["keywords"])
        fixture.host._log.assert_called_once()
