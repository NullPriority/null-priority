import copy
import json
import tempfile
import unittest
from dataclasses import replace

from quorune.errors import GameRuleError
from quorune.semantic_choices.clash import validate_clash_events
from quorune.semantic_choices.context import ChoiceStackView
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import SemanticSourceContext
from tests import test_repair282_integrated_window as window, test_villainous_choice as villain


class ChoiceRecords(unittest.TestCase):
    def test_public_clash_record(self):
        fixture = window.WindowTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        result = fixture.play(request=lambda p, q: (p, "B" if isinstance(q, tuple) else True),
                              finish=lambda _: None)
        reveal, end = copy.deepcopy(list(fixture.session.state.events[-2:]))
        validate_clash_events([reveal, end])
        self.assertEqual(result.record(), end.details["replay"])
        for key, value in (("winner", "D"), ("bottom", []), ("players", ["D", "B"])):
            bad = copy.deepcopy(end)
            bad.details[key] = value
            with self.assertRaises(GameRuleError):
                validate_clash_events([reveal, bad])
        for events in ([end], [reveal], [reveal, reveal, end]):
            with self.assertRaises(GameRuleError):
                validate_clash_events(events)
        fixture.session.state.events = list(fixture.session.state.events[:-1])
        with tempfile.TemporaryDirectory() as directory, self.assertRaisesRegex(GameRuleError, "clash"):
            fixture.session.save(directory)

    def test_source_across_repeat(self):
        fixture = villain.VillainousChoiceTests()
        fixture.setUp()
        row = ChoiceStackView("S1", "A", "Fixture", "test", (), ())
        origin = SemanticSourceContext("S1", "original", "logical")
        query = fixture.query = replace(fixture.query, stack_rows=(row,), resolution_source=origin)
        prompt = fixture.prepare(fixture.start(), "C")
        saved = fixture.saved(prompt)
        handler, restored = fixture.registry.decode_continuation(json.loads(json.dumps(saved.to_dict())))
        answer = {"choice": prompt.request.choice.legal_values[1]}
        effects = handler.complete(restored, answer, query).prepend_effects
        self.assertEqual(effects[-1]["iteration"], 2)
        fixture.prepare(effects[-1], "C")
        for bad in (replace(query, resolution_source=replace(origin, logical_object_id="other")),
                    replace(query, stack_rows=(replace(row, modes=("other",)),)),
                    replace(query, stack_rows=())):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(restored, answer, bad)
            fixture.query = bad
            with self.assertRaises(SemanticChoiceError):
                fixture.prepare(effects[-1], "C")
