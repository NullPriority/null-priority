"""Private library choices and continuous replacement boundaries."""

from dataclasses import replace
import random
from types import SimpleNamespace as NS
import unittest

from quorune.continuous_effect_model import ContinuousObjectIdentity as Identity
from quorune.destruction_replacement_options import (
    DestructionReplacementSubject, destruction_replacement_options,
)
from quorune.errors import GameRuleError
from quorune.hideaway_model import HideawaySelection, validate_hideaway_arrangement, validate_hideaway_selection
from quorune.regeneration import RegenerationSource, current_regeneration_sources
from quorune.replacement.immutable import FrozenMap
from quorune.rules.library_selection import _shuffle_bottom_selection
from quorune.semantic_choices.context import ChoiceObjectView, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.scry import ScryChoiceHandler
from quorune.semantic_runtime.context import SemanticSourceContext


class LibraryRepairTests(unittest.TestCase):
    def test_hideaway(self):
        selection = HideawaySelection(5, True)
        payload = selection.effect()
        self.assertEqual(selection, validate_hideaway_selection(payload, player="$controller"))
        with self.assertRaises(ValueError):
            validate_hideaway_selection(dict(payload, selected_reveal=True), player="$controller")
        arrangement = NS(looked=(NS(ref="one"),), selected_refs=("one",), remainder_refs=(),
                         remainder_destination="library_bottom", remainder_order="random")
        validate_hideaway_arrangement(arrangement)
        arrangement.selected_refs = ("unseen",)
        arrangement.remainder_refs = ("one",)
        with self.assertRaises(ValueError):
            validate_hideaway_arrangement(arrangement)

    def test_shuffle(self):
        host = NS(state=NS(config=NS(seed=73), event_sequence=12))
        expected = list("abcdef")
        random.Random("73|C|fixed-library-selection|12|S1").shuffle(expected)
        for _ in range(2):
            pile = list("abcdef")
            _shuffle_bottom_selection(host, "C", "S1", pile)
            self.assertEqual(expected, pile)
        for pile in (["x", "x"], ["x", None]):
            before = pile.copy()
            with self.assertRaises(GameRuleError):
                _shuffle_bottom_selection(host, "C", "S1", pile)
            self.assertEqual(before, pile)

    def test_surveil(self):
        row = ChoiceObjectView("one", "R", "Grant", "B", "A", "battlefield",
                               keywords=("Look at two additional cards while you surveil",))
        query = SnapshotSemanticChoiceQuery(("A", "B"), ("A", "B"), (row,))
        self.assertEqual(2, query.additional_surveil_looks("A"))
        self.assertEqual(0, query.additional_surveil_looks("B"))
        for lost in (replace(row, phased_out=True), replace(row, zone="graveyard"),
                     replace(row, controller="B"), replace(row, keywords=())):
            self.assertEqual(0, replace(query, object_rows=(lost,)).additional_surveil_looks("A"))

    def test_scry(self):
        row = ChoiceObjectView("one", "R", "Card", "A", "A", "library", logical_object_id="one:1")
        query = SnapshotSemanticChoiceQuery(
            ("A", "B"), ("A", "B"), (row,), libraries_by_seat=FrozenMap({"A": ["R"]}),
            resolution_source=SemanticSourceContext(stack_ref="S1"),
        )
        checkpoint = NS(stack_ref="S1", semantic_frame=NS(stack_object="S1"), effect=FrozenMap({
            "op": "scry", "player": "A", "count": 1, "_choice_actor": "A", "_stack_label": "Scry",
            "_looked_refs": ["R"], "_looked_incarnations": [["one", "one:1"]],
        }))
        response = {"cards": {"top": ["R"], "bottom": []}}
        handler = ScryChoiceHandler()
        self.assertEqual(1, len(handler.complete(checkpoint, response, query).intents))
        for changed in (replace(row, logical_object_id="one:2"), replace(row, owner="B")):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(checkpoint, response, replace(query, object_rows=(changed,)))

    def test_repair277_library_LibraryRepairTests_sources(self):
        card = NS(object_id="target", logical_object_id="target:1")
        source = NS(object_id="grant", logical_object_id="grant:1", zone="battlefield", phased_out=False)
        host = NS(state=NS(cards={"grant": source}))
        grant = RegenerationSource(Identity("grant", "grant:1"), Identity("target", "target:1"))
        data = {"regeneration_sources": (grant,)}
        for _ in range(2):
            self.assertEqual((grant,), current_regeneration_sources(host, card, data))
        source.object_id = "foreign"
        self.assertEqual((), current_regeneration_sources(host, card, data))
        with self.assertRaises(ValueError):
            DestructionReplacementSubject("target", "R", "target:1", "A", "B",
                                          regeneration_sources=(grant, grant))

    def test_ban(self):
        ban = RegenerationSource(Identity("ban", "ban:1"), Identity("target", "target:1"), True)
        subject = DestructionReplacementSubject("target", "R", "target:1", "A", "B",
                                                shield_counters=1, regeneration_shields=1)
        for providers, prohibited, size in (((), False, 2), ((ban,), False, 1), ((), True, 1)):
            options = destruction_replacement_options(
                (replace(subject, regeneration_sources=providers),), (), batch_id="batch",
                apnap_order=("A", "B"), cause="effect", regeneration_prohibited=prohibited,
            )
            self.assertEqual(size, len(options.effects))
            self.assertTrue(any(effect.effect_id.endswith(":shield") for effect in options.effects))
            self.assertEqual(1, subject.regeneration_shields)
