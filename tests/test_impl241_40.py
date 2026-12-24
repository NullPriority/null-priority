import unittest
from types import SimpleNamespace

from quorune.activation_cost_choice import CostChoice
from quorune.characteristic_evaluation import type_parts
from quorune.errors import GameRuleError
from quorune.rules.activation_costs import activation_choice_candidates
from quorune.selection.target_validation import validate_grouped_target_assignment
from quorune.target_predicates import target_predicate_matches
from quorune.targets import TargetGroup, TargetPlan


class SelectionBoundaryTests(unittest.TestCase):
    def test_material_type_and_subtype_are_exact_and_exclude_source(self):
        lines = {
            "source": "Artifact — Food",
            "first": "Artifact Creature — Food Golem",
            "second": "Creature — Cat",
            "third": "Creature — Atog",
            "fourth": "Basic Land — Island",
        }
        cards = {ref: SimpleNamespace(ref=ref, object_id=ref, controller="A", owner="A",
                                      phased_out=False) for ref in lines}
        player = SimpleNamespace(zones={"battlefield": list(cards)})
        host = SimpleNamespace(state=SimpleNamespace(players={"A": player}, cards=cards),
                               _type_parts=type_parts,
                               _effective_card_data=lambda card: {"type_line": lines[card.ref]})
        for word, expected in (
            ("Artifact", ("first",)), ("food", ("first",)), ("cat", ("second",)),
            ("at", ()), ("island", ("fourth",)), ("basic", ()), ("land", ("fourth",)),
        ):
            with self.subTest(word=word):
                choice = CostChoice(kind="craft_material", another=True, card_type=word)
                self.assertEqual(expected, activation_choice_candidates(
                    host, "A", cards["source"], choice,
                ))

    def test_one_object_may_fill_two_roles_but_not_two_slots_of_one_role(self):
        groups = (TargetGroup(group_id="artifact"), TargetGroup(group_id="creature"))
        both = {group.group_id: ["O1"] for group in groups}
        self.assertEqual(["O1", "O1"], validate_grouped_target_assignment(
            None, TargetPlan(groups), both, both,
        ))
        pair = TargetGroup(group_id="pair", min_targets=2, max_targets=2)
        with self.assertRaisesRegex(GameRuleError, "distinct"):
            validate_grouped_target_assignment(
                None, TargetPlan((pair,)), {"pair": ["O1", "O1"]}, {"pair": ["O1", "O2"]},
            )

    def test_damageable_permanent_types_and_players(self):
        group = TargetGroup(predicate="damageable", zones=("battlefield", "player"))
        for kind in ("battle", "creature", "planeswalker", "artifact", "land", "player"):
            with self.subTest(kind=kind):
                player = kind == "player"
                row = {"ref": "B" if player else "O1",
                       "category": "player" if player else "permanent",
                       "zone": "player" if player else "battlefield"}
                self.assertEqual(kind not in {"artifact", "land"}, target_predicate_matches(
                    None, group, row, types=set() if player else {kind},
                    colors=set(), supertypes=set(), derived={},
                ))
