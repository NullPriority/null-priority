from dataclasses import replace
from unittest import TestCase

from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.scry import private_partition_rows
from tests import test_impl255_20


class LibraryProjectionTests(TestCase):
    def test_repair277_integrated_library_LibraryProjectionTests_private(self):
        fixture = test_impl255_20.SurveilWindowTests()
        fixture.setUp()
        context = fixture.context
        refs = ("one", "two")
        self.assertEqual(tuple(fixture.rows[r] for r in refs),
                         private_partition_rows(context, "C", refs))
        with self.assertRaises(SemanticChoiceError):
            private_partition_rows(replace(context, actor="B"), "C", refs)

    def test_expanded(self):
        fixture = test_impl255_20.SurveilWindowTests()
        fixture.setUp()
        prepare = fixture.handler.prepare
        result = prepare(fixture.instruction, fixture.context)
        reveal, = result.preparation_intents
        self.assertEqual(("one", "two", "three"), reveal.refs_top_first)
        self.assertEqual("C", reveal.viewer)
        fixture.rows["three"] = fixture.rows["two"]
        with self.assertRaises(SemanticChoiceError):
            prepare(fixture.instruction, fixture.context)
