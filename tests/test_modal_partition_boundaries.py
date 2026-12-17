"""Boundary witnesses for CR 700.2c/d/f/g/i, 700.3a-d, 705.1 and 707.13."""

from itertools import product
import unittest
from unittest.mock import patch

import test_named_card_copy
import test_pawprint_modes
from test_public_library_piles import PublicLibraryPileFixture

from quorune.pawprint_modes import PawprintModeBudget
from quorune.rules.random_selection import flip_fixed_coin


class PrintedBudgetTests(unittest.TestCase):
    def test_offers_and_submissions_agree_for_every_word_through_one_over_limit(self):
        # Oracle order gives each successive option one additional pawprint.
        costs = {"mode_1": 1, "mode_2": 2, "mode_3": 3}
        budget = PawprintModeBudget()
        offered = budget.available_choices()
        self.assertEqual(len(set(offered)), len(offered))
        self.assertEqual((), offered[0])
        expected = set()
        for length in range(7):
            for word in product(costs, repeat=length):
                if sum(costs[mode] for mode in word) > 5:
                    with self.assertRaises(ValueError, msg=str(word)):
                        budget.selection(word)
                    continue
                canonical = tuple(sorted(word))
                expected.add(canonical)
                instances = budget.selection(word)
                self.assertEqual(canonical, tuple(mode for _, mode in instances))
                aliases = tuple(alias for alias, _ in instances)
                self.assertEqual(length, len(set(aliases)))
                self.assertEqual(instances, budget.selection(aliases[::-1]))
        self.assertEqual(expected, set(offered))
        self.assertEqual(offered, PawprintModeBudget.from_dict(budget.to_dict()).available_choices())

    def test_occurrence_alias_cannot_buy_a_discount_or_skip_a_slot(self):
        budget = PawprintModeBudget()
        self.assertEqual(
            (("mode_2", "mode_2"), ("mode_2_repeat_2", "mode_2")),
            budget.selection(["mode_2_repeat_2", "mode_2"]),
        )
        for invalid in (
            ["mode_3", "mode_3_repeat_2"],
            ["mode_1_repeat_2"],
            ["mode_1", "mode_1_repeat_3"],
            ["mode_1", "mode_1_repeat_2", "mode_1_repeat_2"],
            ["mode_2", "mode_2_repeat_2_repeat_2"],
            ["mode_0"], ["mode_4"], [True], "mode_1", None,
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                budget.selection(invalid)

    def test_target_occurrences_require_explicit_repeat_permission(self):
        from quorune.pawprint_modes import FixedRepeatableModeChoices
        from quorune.rules.modal_selection import canonical_modes

        schema = {
            "mode_count": 1, "min_modes": 1, "max_modes": 3,
            "modes": {
                mode: {"groups": [{"id": f"{mode}_target_1", "count": 1}],
                       "effects": [], "mechanics": []}
                for mode in ("mode_1", "mode_2", "mode_3")
            },
        }
        repeated = ["mode_2", "mode_1", "mode_2"]
        with self.assertRaises(ValueError):
            canonical_modes(schema, repeated)
        self.assertEqual(("mode_1", "mode_2"), canonical_modes(schema, repeated[:2]))
        exact = FixedRepeatableModeChoices()
        with self.assertRaises(ValueError):
            exact.selection(repeated[:2])
        for budget in (exact, PawprintModeBudget()):
            instances = budget.selection(repeated)
            selected = budget.selected_schema(schema, instances)
            self.assertEqual(["mode_1", "mode_2", "mode_2_repeat_2"], list(selected["modes"]))
            self.assertEqual(["mode_1_target_1", "mode_2_target_1", "mode_2_repeat_2_target_1"],
                             [branch["groups"][0]["id"] for branch in selected["modes"].values()])
            selected["modes"]["mode_2_repeat_2"]["groups"][0]["count"] = 7
            self.assertEqual(1, selected["modes"]["mode_2"]["groups"][0]["count"])
            self.assertEqual(1, schema["modes"]["mode_2"]["groups"][0]["count"])

    def test_cost_adapter_agrees_with_submit_and_keeps_base_unchanged(self):
        from copy import deepcopy
        from types import SimpleNamespace
        from quorune.pawprint_modes import PAWPRINT_CAPABILITY, PAWPRINT_FIELD, PAWPRINT_RESULT_MODES
        from quorune.rules.casting.pawprint_costs import with_pawprint_mode_cost_options

        budget = PawprintModeBudget()
        target_schema = {
            "mode_count": 1, "min_modes": 1, "max_modes": 3,
            "modes": {mode: {"groups": [], "effects": [], "mechanics": []}
                      for mode in budget.mode_ids},
        }
        schema = {PAWPRINT_FIELD: budget.to_dict()}
        program = SimpleNamespace(cost_schema=deepcopy(schema), target_schema=target_schema,
                                  capability_dependencies=(PAWPRINT_CAPABILITY,))
        options = [{"id": "normal", "requirements": {"W": 2, "GENERIC": 3}}]
        unchanged = deepcopy((schema, options, target_schema))

        def adapt(response, *, hint=False):
            return with_pawprint_mode_cost_options(program, schema, options, response, hint=hint)

        offered = adapt({}, hint=True)
        self.assertEqual(len(budget.available_choices()), len(offered))
        self.assertEqual(len(offered), len({item["id"] for item in offered}))
        for item, modes in zip(offered, budget.available_choices(), strict=True):
            self.assertEqual([item], adapt({"modes": list(reversed(modes))}))
            self.assertEqual([item], adapt({"modes": item[PAWPRINT_RESULT_MODES]}))
            self.assertEqual(options[0]["requirements"], item["requirements"])
        self.assertEqual([], adapt({"modes": ["mode_3", "mode_3"]}))
        self.assertEqual([], adapt({"modes": ["mode_2_repeat_2"]}))
        self.assertEqual(unchanged, (schema, options, target_schema))
        program.capability_dependencies = ()
        self.assertEqual([], adapt({}, hint=True))
        self.assertEqual([], adapt({"modes": ["mode_2", "mode_3"]}))
        program.capability_dependencies = (PAWPRINT_CAPABILITY,)
        program.cost_schema[PAWPRINT_FIELD]["schema_version"] = 2
        self.assertEqual([], adapt({"modes": []}))
        self.assertEqual(unchanged, (schema, options, target_schema))


class ModalCastBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = test_pawprint_modes.PawprintModeTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.cases = fixture

    def test_mixed_repeat_uses_only_selected_target_groups(self):
        case = self.cases()
        game, source, left, right, _, grave, _ = case.scene(700204)
        offered = case.action(game, "A", source)
        aliases = ["mode_1", "mode_2", "mode_2_repeat_2"]
        price = case.option(offered, *aliases)
        command = {
            "action_id": offered["id"], "cost_option": price["id"], "pay": "auto",
            "modes": ["mode_2", "mode_1", "mode_2"], "targets": [right.ref, left.ref],
        }
        for invalid in (
            {"targets": [right.ref, left.ref, grave.ref]},
            {"targets": [right.ref]},
            {"targets": [right.ref, grave.ref]},
            {"modes": ["mode_2", "mode_3"]},
            {"modes": ["mode_2", "mode_2", "mode_2"]},
        ):
            case.reject(game, "A", {**command, **invalid})
        case.accept(game, "A", command)
        game = case.replay(game, load=True)
        self.assertEqual(aliases, game.state.stack[-1].modes)
        self.assertEqual([right.ref, left.ref], game.state.stack[-1].targets)
        case.resolve_top(game)
        self.assertEqual(["exile", "exile", "graveyard"],
                         [game.state.cards[c.object_id].zone for c in (left, right, grave)])
        case.replay(game, load=True)

    def test_copy_retarget_keeps_selected_mode_and_excludes_unselected_graveyard(self):
        case = self.cases()
        game, source, left, right, _, grave, _ = case.scene(700207)
        copier = case.add(game.engine, "Reverberate", seat="B", zone="hand")
        case.assert_closed(game, copier)
        game.state.players["B"].mana_pool["R"] = 2
        case.prepare(game, mana={"C": 3, "W": 2})
        case.checkpoint(game)
        offered = case.action(game, "A", source)
        price = case.option(offered, "mode_2")
        case.accept(game, "A", {
            "action_id": offered["id"], "cost_option": price["id"], "pay": "auto",
            "modes": ["mode_2"], "targets": [left.ref],
        })
        original = game.state.stack[-1]
        case.cast_for(game, "B", copier, [original.ref])
        self.assertEqual("semantic.choice", case.resolve(game).kind)
        group, = price["target_schema"]["mode_schemas"]["mode_2"]["groups"]
        command = {"action_id": "choose", "targets": [{"group": group["id"], "ref": right.ref}]}
        case.reject(game, "B", {"action_id": "choose",
                                "targets": [{"group": group["id"], "ref": grave.ref}]})
        case.accept(game, "B", command)
        game = case.replay(game, load=True)
        original, clone = game.state.stack[-2:]
        self.assertEqual((["mode_2"], [left.ref]), (original.modes, original.targets))
        self.assertEqual(("spell_copy", "B", ["mode_2"], [right.ref]),
                         (clone.kind, clone.controller, clone.modes, clone.targets))


class PileIdentityBoundaries(PublicLibraryPileFixture, unittest.TestCase):
    def test_reversed_partition_does_not_reorder_or_replace_library_objects(self):
        game, spell, cards, hidden, private = self.scene(700303, neighbor=True)
        self.announce(game, spell, cards, active="B")
        self.assertIsNotNone(self.resolve(game))
        self.submit(game, "A", opponent="D")
        self.stage(game, "D", "divide", "piles")
        refs = [card.ref for card in reversed(cards)]
        before = tuple(game.state.players["A"].zones["library"])
        identities = {c.object_id: c.logical_object_id for c in cards}
        for first, second in (
            (refs[:-1], []), (refs, refs[:1]), (refs[:-1], [hidden.ref]),
            (refs[:-1], ["second"]), (refs + refs[:1], []),
        ):
            self.reject(game, "D", {"action_id": "choose", "piles": {"first": first, "second": second}})
        self.submit(game, "D", piles={"first": refs, "second": []})
        game = self.replay(game, load=True)
        choice = self.stage(game, "A", "choose_pile", "pile")
        self.assertEqual({"first", "second"}, set(choice["legal_values"]))
        self.assertEqual(before, tuple(game.state.players["A"].zones["library"]))
        for oid, logical in identities.items():
            current = game.state.cards[oid]
            self.assertEqual(("library", logical), (current.zone, current.logical_object_id))
        self.assert_visible(game, cards, actor="A", seats="ABCD", hidden=hidden, private_hand=private)
        self.reject(game, "A", {"action_id": "choose", "pile": refs[0]})
        self.submit(game, "A", pile="first")
        self.assertIsNone(self.resolve(game))
        self.assert_destinations(game, cards, list(identities), [])
        self.assertEqual([hidden.object_id], game.state.players["A"].zones["library"])
        self.replay(game, load=True)


class CoinBoundaries(unittest.TestCase):
    def test_one_unbiased_bit_per_flip_and_instruction_local_replay(self):
        args = {"seed": 7051, "instruction_key": "S-17|2", "seat": "C"}
        with patch("quorune.rules.random_selection._instruction_randomizer") as factory:
            draw = factory.return_value.getrandbits
            draw.side_effect = [0, 1]
            self.assertIs(False, flip_fixed_coin(**args))
            self.assertIs(True, flip_fixed_coin(**args))
            self.assertEqual(2, draw.call_count)
            for call in draw.call_args_list:
                self.assertEqual((1,), call.args)
            factory.assert_called_with(namespace="coin-flip", **args)
        first = flip_fixed_coin(**args)
        for seat in "ABD":
            flip_fixed_coin(**{**args, "seat": seat})
        self.assertIs(first, flip_fixed_coin(**args))


class NamedCopyBoundaries(unittest.TestCase):
    def test_outside_copy_uses_selected_oracle_even_with_an_existing_permanent(self):
        fixture = test_named_card_copy.NamedCardCopyTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        case = fixture()
        game, source = case.scene(707131)
        other = case.add(game.engine, "Shivan Dragon", seat="B")
        other.tapped = True
        case.prepare(game, mana={"C": 4, "R": 2})
        case.checkpoint(game)
        case.activate(game, source)
        self.assertIn("Shivan Dragon", case.names(game))
        case.reject(game, "A", {"action_id": "choose", "card_name": other.ref})
        case.choose(game, "A", card_name="Shivan Dragon")
        copy, response = case.offered_copy(game, "A", "Shivan Dragon")
        self.assertNotEqual(other.object_id, copy.object_id)
        self.assertEqual(case.db.lookup("Shivan Dragon").oracle_id, copy.oracle_id)
        case.reject(game, "A", {"action_id": "choose", "choice": "cast",
                                "cast": {**response, "card": other.ref}})
        case.cast_named(game, "A", "Shivan Dragon")
        case.resolve_top(game)
        current = game.state.cards[copy.object_id]
        self.assertEqual(("A", "battlefield", False), (current.controller, current.zone, current.tapped))
        self.assertTrue(game.state.cards[other.object_id].tapped)
        case.replay(game, load=True)
