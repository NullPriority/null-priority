"""Exercise the original Pawprint spell through authenticated cast and replay."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.pawprint_modes import PAWPRINT_CAPABILITY, PAWPRINT_FIELD, PawprintModeBudget
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


BURROW = "Season of the Burrow"
PROFILE = "commander_review"


class PawprintModeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "pawprint-mode.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "nonartifact-nonblack-mass-destruction-cards.json",
            fixtures / "grouped-choose-one-cards.json",
            fixtures / "pawprint-mode-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Pawprint native proof", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_complete_original_uses_three_closed_bodies_and_the_repeat_budget(self):
        card = self.db.lookup(BURROW, fuzzy=False)
        args = dict(capability_registry=self.registry, capability_profile=PROFILE)
        ir = compile_oracle_card(card, **args)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        ready, semantics = register_card(self.db, self.registry, BURROW)
        self.assertTrue(ready["strict_capability_ready"], ready["blockers"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertIn(PAWPRINT_CAPABILITY, program.capability_dependencies)
        model = PawprintModeBudget.from_dict(program.cost_schema[PAWPRINT_FIELD])
        model.validate_schema(program.target_schema)
        self.assertEqual(16, len(model.available_choices()))
        other = deepcopy(program.cost_schema)
        other[PAWPRINT_FIELD]["mode_ids"].reverse()
        deps = tuple(dep for dep in program.capability_dependencies if dep != PAWPRINT_CAPABILITY)
        for forged in (
            replace(program, cost_schema=other),
            replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                forged, capability_registry=self.registry, profile=PROFILE,
            )["strict"])
        for before, after in (("up to five", "up to six"), ("{P}{P}{P}", "{P}{P}"),
                              ("Create a 1/1 white Rabbit creature token.", "Rewrite history.")):
            with self.subTest(after=after):
                changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
                self.assertNotEqual("exact", compile_oracle_card(changed, **args).status)

    def test_all_printed_budgets_and_quoted_occurrences_agree(self):
        from itertools import product
        from quorune.pawprint_modes import FixedRepeatableModeChoices
        from quorune.targets import target_plan

        budget = PawprintModeBudget()
        _, semantics = register_card(self.db, self.registry, BURROW)
        program, = semantics.programs_for_oracle(self.db.lookup(BURROW, fuzzy=False).oracle_id)
        schema = program.target_schema
        expected = []
        for a, b, c in product(range(7), repeat=3):
            modes = ("mode_1",) * a + ("mode_2",) * b + ("mode_3",) * c
            if a + 2*b + 3*c > 5:
                with self.assertRaises(ValueError):
                    budget.selection(modes)
                continue
            expected.append(modes)
            instances = budget.selection(modes)
            aliases = tuple(alias for alias, _ in instances)
            self.assertEqual(modes, tuple(mode for _, mode in instances))
            self.assertEqual(instances, budget.selection(aliases))
            selected = budget.selected_schema(schema, instances)
            plan = target_plan(selected, aliases)
            self.assertEqual(aliases, plan.modes)
            self.assertEqual(b + c, len(plan.groups))
        self.assertEqual(tuple(expected), budget.available_choices())
        for owner in (budget, FixedRepeatableModeChoices()):
            quoted = owner.selection(("mode_1", "mode_2", "mode_2"))
            for forged in (quoted[::-1], quoted[:2] + quoted[1:2],
                           quoted[:2] + (("mode_2_repeat_2", "mode_1"),)):
                with self.assertRaises(ValueError):
                    owner.selected_schema(schema, forged)
        with self.assertRaisesRegex(ValueError, "same mode"):
            target_plan(schema, ("mode_2", "mode_2"))

    def state_strings(self, value):
        if isinstance(value, dict):
            return {part for child in value.values() for part in self.state_strings(child)}
        if isinstance(value, list):
            return {part for child in value for part in self.state_strings(child)}
        return {value} if isinstance(value, str) else set()

    def accept(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def scene(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, BURROW, zone="hand")
        left = self.add(game.engine, "Grizzly Bears", seat="B", ref="pawprint-target-b")
        right = self.add(game.engine, "Ornithopter", seat="C", ref="pawprint-target-c")
        land = self.add(game.engine, "Plains", seat="B", ref="pawprint-nontarget-land")
        grave = self.add(game.engine, "Ornithopter", zone="graveyard", ref="pawprint-own-grave")
        other = self.add(game.engine, "Ornithopter", seat="B", zone="graveyard", ref="pawprint-foreign-grave")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        return game, source, left, right, land, grave, other

    def option(self, offered, *modes):
        suffix = "+pawprint:" + (",".join(modes) or "empty")
        row, = [row for row in offered["cost_options"] if row["id"] == "normal" + suffix]
        return row

    def prove_repeat_targets(self):
        game, source, left, right, land, _, _ = self.scene(75180011)
        offered = self.action(game, "A", source)
        modes = ["mode_2", "mode_2_repeat_2"]
        price = self.option(offered, *modes)
        self.assertIn("Mode 2 ×2", price["label"])
        groups = [group for mode in modes
                  for group in price["target_schema"]["mode_schemas"][mode]["groups"]]
        self.assertEqual(2, len(groups))
        self.assertEqual(2, len({group["id"] for group in groups}))
        for group in groups:
            self.assertIn(left.ref, group["legal_refs"])
            self.assertIn(right.ref, group["legal_refs"])
            self.assertNotIn(land.ref, group["legal_refs"])
        submissions = [{"group": group["id"], "ref": card.ref}
                       for group, card in zip(groups, (left, right), strict=True)]
        command = {"action_id": offered["id"], "cost_option": price["id"], "pay": "auto",
                   "modes": ["mode_2", "mode_2"], "targets": submissions}
        self.reject(game, "D", command)
        for invalid in (
            {"modes": ["mode_1", "mode_2", "mode_3"]},
            {"modes": ["mode_3", "mode_3"]},
            {"modes": ["mode_2", "mode_2_repeat_3"]},
            {"targets": submissions[:1]},
            {"targets": [submissions[0], {**submissions[1], "ref": land.ref}]},
            {"targets": [submissions[0], {**submissions[1], "group": groups[0]["id"]}]},
            {"cost_option": self.option(offered, "mode_2")["id"]},
        ):
            self.reject(game, "A", {**command, **invalid})
        self.accept(game, "A", command)
        self.assertEqual(modes, game.state.stack[-1].modes)
        self.assertEqual([left.ref, right.ref], game.state.stack[-1].targets)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        top = {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[left.object_id].zone)
        self.assertEqual("exile", game.state.cards[right.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        for seat in "ABCD":
            added = set(game.state.players[seat].zones["hand"]) - top[seat]
            self.assertEqual(int(seat in "BC"), len(added))
            if added:
                object_id, = added
                ref = game.state.cards[object_id].ref
                owner = game.packet("pilot:" + seat, full=True)["state"]
                self.assertIn(ref, self.state_strings(owner))
                for other in set("ABCD") - {seat}:
                    same = game.packet("pilot:" + other, full=True)["state"]
                    self.assertNotIn(ref, self.state_strings(same))
        self.replay(game, load=True)

    def test_repeated_targeted_modes_keep_two_independent_groups_and_private_draws(self):
        self.prove_repeat_targets()

    def test_two_and_three_pawprints_use_printed_order_and_keep_the_own_graveyard(self):
        game, source, left, _, _, grave, other = self.scene(75180012)
        offered = self.action(game, "A", source)
        price = self.option(offered, "mode_2", "mode_3")
        command = {"action_id": offered["id"], "cost_option": price["id"], "pay": "auto",
                   "modes": ["mode_3", "mode_2"], "targets": [left.ref, grave.ref]}
        self.reject(game, "A", {**command, "targets": [left.ref, other.ref]})
        self.accept(game, "A", command)
        self.assertEqual(["mode_2", "mode_3"], game.state.stack[-1].modes)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[left.object_id].zone)
        updated = game.state.cards[grave.object_id]
        self.assertEqual("battlefield", updated.zone)
        self.assertEqual({"indestructible": 1}, updated.counters)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)

    def test_zero_or_five_single_pawprint_modes_preserve_the_ordinary_cast_price(self):
        for count in (0, 5):
            with self.subTest(count=count):
                game, source, *_ = self.scene(75180020 + count)
                offered = self.action(game, "A", source)
                selected = ["mode_1" if i == 1 else f"mode_1_repeat_{i}" for i in range(1, count + 1)]
                price = self.option(offered, *selected)
                command = {"action_id": offered["id"], "cost_option": price["id"], "pay": "auto",
                           "modes": ["mode_1"] * count}
                self.reject(game, "A", {**command, "modes": ["mode_1"] * 6})
                self.reject(game, "A", {**command, "targets": ["A"]})
                self.accept(game, "A", command)
                self.assertEqual(selected, game.state.stack[-1].modes)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                rabbits = [card for card in game.state.cards.values()
                           if card.is_token and card.zone == "battlefield" and card.controller == "A"]
                self.assertEqual(count, len(rabbits))
                for card in rabbits:
                    self.assertEqual("Rabbit Token", card.printed_name)
                    data = game.engine._effective_card_data(card)
                    self.assertEqual(("1", "1", ["W"]), (data["power"], data["toughness"], data["colors"]))
                    self.assertIn("Creature", data["type_line"])
                self.replay(game, load=True)

    def test_repeated_same_target_uses_last_known_controller_after_one_move(self):
        game, source, target, *_ = self.scene(75180032)
        offered = self.action(game, "A", source)
        price = self.option(offered, "mode_2", "mode_2_repeat_2")
        count = len(game.state.players["B"].zones["hand"])
        incarnation = target.zone_change_counter
        self.accept(game, "A", {"action_id": offered["id"], "cost_option": price["id"], "pay": "auto",
                               "modes": ["mode_2", "mode_2_repeat_2"], "targets": [target.ref, target.ref]})
        game = self.replay(game, load=True)
        self.resolve_top(game)
        target_after = game.state.cards[target.object_id]
        self.assertEqual(("exile", incarnation + 1), (target_after.zone, target_after.zone_change_counter))
        self.assertEqual(count + 2, len(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)

    def test_stale_targets_stop_their_occurrence_and_all_stale_stop_the_spell(self):
        for two in (False, True):
            with self.subTest(two=two):
                game, source, left, right, *_ = self.scene(75180040 + two)
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                game.state.players["B"].mana_pool["U"] = 1
                self.assert_closed(game, bounce)
                self.checkpoint(game)
                offered = self.action(game, "A", source)
                modes = ["mode_1", "mode_2", "mode_2_repeat_2"] if two else ["mode_1", "mode_2"]
                targets = [left.ref, right.ref] if two else [left.ref]
                price = self.option(offered, *modes)
                self.accept(game, "A", {"action_id": offered["id"], "cost_option": price["id"], "pay": "auto",
                                       "modes": modes, "targets": targets})
                self.cast_for(game, "B", bounce, [left.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[left.object_id].zone)
                counts = {seat: len(game.state.players[seat].zones["hand"]) for seat in "BC"}
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual("exile" if two else "battlefield", game.state.cards[right.object_id].zone)
                self.assertEqual(counts["B"], len(game.state.players["B"].zones["hand"]))
                self.assertEqual(counts["C"] + int(two), len(game.state.players["C"].zones["hand"]))
                self.assertEqual(int(two), sum(c.is_token and c.controller == "A" and c.zone == "battlefield"
                                               for c in game.state.cards.values()))
                self.replay(game, load=True)

    def test_copy_keeps_departed_slot_and_changes_only_its_legal_sibling(self):
        game, source, left, right, land, *_ = self.scene(75180054)
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        copier = self.add(game.engine, "Reverberate", seat="B", zone="hand")
        fresh = self.add(game.engine, "Grizzly Bears", seat="D", ref="partial-copy-fresh")
        self.assert_closed(game, bounce)
        self.assert_closed(game, copier)
        game.state.players["B"].mana_pool.update({"R": 2, "U": 1})
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        action = self.action(game, "A", source)
        modes = ["mode_2", "mode_2_repeat_2"]
        price = self.option(action, *modes)
        self.accept(game, "A", {"action_id": action["id"], "cost_option": price["id"], "pay": "auto",
                                "modes": modes, "targets": [left.ref, right.ref]})
        original = game.state.stack[-1]
        pinned = deepcopy(original.context["target_snapshots"][left.ref])
        self.cast_for(game, "B", bounce, [left.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[left.object_id].zone)
        self.cast_for(game, "B", copier, [original.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        def answer(ref):
            return {"action_id": "choose", "targets": [{"retain": 0}, {"ref": ref}]}

        self.reject(game, "C", answer(fresh.ref))
        self.reject(game, "B", answer(land.ref))
        self.accept(game, "B", answer(fresh.ref))
        clone = game.state.stack[-1]
        self.assertEqual(("spell_copy", modes, [left.ref, fresh.ref]), (clone.kind, clone.modes, clone.targets))
        self.assertEqual(pinned, clone.context["target_snapshots"][left.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[fresh.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[right.object_id].zone)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[right.object_id].zone)
        self.assertEqual("hand", game.state.cards[left.object_id].zone)
        self.replay(game, load=True)

    def test_copy_preserves_repeat_instances_and_can_change_each_target(self):
        game, source, left, right, *_ = self.scene(75180053)
        copier = self.add(game.engine, "Reverberate", seat="B", zone="hand")
        new_left = self.add(game.engine, "Grizzly Bears", seat="D", ref="pawprint-copy-target-d")
        new_right = self.add(game.engine, "Ornithopter", ref="pawprint-copy-target-a")
        self.assert_closed(game, copier)
        game.state.players["B"].mana_pool["R"] = 2
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        offered = self.action(game, "A", source)
        modes = ["mode_2", "mode_2_repeat_2"]
        price = self.option(offered, *modes)
        self.accept(game, "A", {"action_id": offered["id"], "cost_option": price["id"], "pay": "auto",
                               "modes": modes, "targets": [left.ref, right.ref]})
        original = game.state.stack[-1]
        self.cast_for(game, "B", copier, [original.ref])
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        game = self.replay(game, load=True)
        groups = [group for mode in modes
                  for group in price["target_schema"]["mode_schemas"][mode]["groups"]]
        targets = [{"group": group["id"], "ref": ref} for group, ref in
                   zip(groups, (new_left.ref, new_right.ref), strict=True)]
        self.reject(game, "C", {"action_id": "choose", "targets": targets})
        self.reject(game, "B", {"action_id": "choose", "targets": [
            {"group": "mode_3_target_1", "ref": new_left.ref}, targets[1],
        ]})
        self.accept(game, "B", {"action_id": "choose", "targets": targets})
        clone = game.state.stack[-1]
        self.assertEqual(("spell_copy", "B", modes, [new_left.ref, new_right.ref]),
                         (clone.kind, clone.controller, clone.modes, clone.targets))
        self.assertEqual([left.ref, right.ref],
                         next(i for i in game.state.stack if i.ref == original.ref).targets)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "exile"
                            for card in (left, right, new_left, new_right)))
        self.replay(game, load=True)

    def test_coalescing_repeat_occurrences_breaks_the_real_quote(self):
        original = PawprintModeBudget.selection

        def coalesced(budget, submitted):
            return original(budget, tuple(dict.fromkeys(submitted)))

        with patch.object(PawprintModeBudget, "selection", coalesced):
            with self.assertRaises((AssertionError, ValueError)):
                self.prove_repeat_targets()


class ExactRepeatableModeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "repeatable-mode-choice.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "pawprint-mode-cards.json", "event-spell-copy-cards.json",
            "ability-source-counter-cards.json", "announced-destruction-controller-tokens-cards.json",
            "precons-wave2-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Exact repeatable modal choices", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    accept = PawprintModeTests.accept
    reject = PawprintModeTests.reject

    def test_modes_native_parity(self):
        from quorune.native_rules import native
        from quorune.pawprint_modes import FixedRepeatableModeChoices

        for name, count in (("Unite the Coalition", 5), ("Obscura Confluence", 3),
                            ("Riveteers Confluence", 3), ("Maestros Confluence", 3)):
            with self.subTest(name=name):
                header, *rows = self.db.lookup(name, fuzzy=False).oracle_text.splitlines()
                budget = native.OutcomeTemplates.fixed_repeatable_modal_budget
                version, ids = budget(header, len(rows))
                model = FixedRepeatableModeChoices(ids, count, version)
                self.assertEqual(126 if count == 5 else 10, len(model.available_choices()))
                self.assertIsNone(budget(header.replace("may", "must"), len(rows)))
                with self.assertRaises(ValueError):
                    replace(model, count=count - 1)
                with self.assertRaises(ValueError):
                    model.selection(["mode_1"] * (count - 1))

    def _coalition(self):
        game = self.session(75181245)
        source = self.add(game.engine, "Unite the Coalition", zone="hand")
        self.assert_closed(game, source)
        land = self.add(game.engine, "Plains", seat="B", ref="coalition-land")
        self.prepare(game, mana={"C": 2, "W": 1, "U": 1, "B": 1, "R": 1, "G": 1})
        self.checkpoint(game)
        return game, source, land

    def test_modes_normal_action(self):
        game, source, land = self._coalition()
        self._cast_ordered(game, source, ["mode_1", "mode_4", "mode_4_repeat_2",
                                          "mode_4_repeat_3", "mode_4_repeat_4"],
                           [land.ref, "B", "C", "D", "B"])
        self.settle(game)
        self.assertTrue(game.state.cards[land.object_id].phased_out)
        self.assertEqual([36, 38, 38], [game.state.players[s].life for s in "BCD"])
        self.replay(game, load=True)

    def test_modes_rejection(self):
        game, source, _ = self._coalition()
        offer = self.action(game, "A", source)
        modes = ["mode_2"] + [f"mode_2_repeat_{i}" for i in range(2, 6)]
        option = self._option(offer, modes)
        self.reject(game, "A", {"action_id": offer["id"], "cost_option": option["id"],
                                "modes": modes[:-1], "targets": [], "pay": "auto"})

    def test_modes_rollback_replay(self):
        game, source, _ = self._coalition()
        modes = ["mode_2"] + [f"mode_2_repeat_{i}" for i in range(2, 6)]
        self._cast_ordered(game, source, modes, ["B"] * 5)
        before = len(game.state.players["B"].zones["hand"])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual(before + 5, len(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)

    def test_modes_withdrawal(self):
        from quorune.pawprint_modes import REPEATABLE_MODE_CAPABILITY

        card = self.db.lookup("Unite the Coalition", fuzzy=False)
        self.assert_requires_capability(card.oracle_id, REPEATABLE_MODE_CAPABILITY)

    def test_modes_mutation(self):
        card = self.db.lookup("Unite the Coalition", fuzzy=False)
        for old, new in (("Choose five", "Choose three"), ("Target permanent", "Target player")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)

    def _confluence(self, name, seed):
        from quorune.pawprint_modes import REPEATABLE_MODE_CAPABILITY

        card = self.db.lookup(name, fuzzy=False)
        self.assert_requires_capability(card.oracle_id, REPEATABLE_MODE_CAPABILITY)
        changed = replace(card, oracle_text=card.oracle_text.replace("Choose three.", "Choose four."))
        self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
        game = self.session(seed)
        source = self.add(game.engine, name, zone="hand")
        self.assert_closed(game, source)
        return game, source

    def test_obscura_target_chooses_own_creature_replay(self):
        game, source = self._confluence("Obscura Confluence", 7608001)
        body = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
        land = self.add(game.engine, "Plains", seat="B", zone="graveyard")
        self.prepare(game, mana={"C": 1, "W": 1, "U": 1, "B": 1})
        self.checkpoint(game)
        self._cast_ordered(game, source, ["mode_3", "mode_3_repeat_2", "mode_3_repeat_3"], ["B"] * 3)
        self.assertEqual(["B"], self.resolve(game).actors)
        game = self.replay(game, load=True)
        choice = {"action_id": "choose", "choice": body.ref}
        self.reject(game, "A", choice)
        self.reject(game, "B", {**choice, "choice": land.ref})
        self.accept(game, "B", choice)
        self.assertEqual("hand", game.state.cards[body.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_riveteers_private_tapped_land_replay(self):
        game, source = self._confluence("Riveteers Confluence", 7608002)
        land = self.add(game.engine, "Plains", zone="graveyard")
        foreign = self.add(game.engine, "Plains", seat="B", zone="graveyard", ref="riveteers-foreign-plains")
        bear = self.add(game.engine, "Grizzly Bears", seat="C")
        self.prepare(game, mana={"C": 2, "B": 1, "R": 1, "G": 1})
        self.checkpoint(game)
        self._cast_ordered(game, source, ["mode_1", "mode_2", "mode_3"])
        self.assertEqual(["A"], self.resolve(game).actors)
        self.assertEqual(39, game.state.players["A"].life)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        game = self.replay(game, load=True)
        choice = {"action_id": "choose", "card": land.ref}
        self.reject(game, "B", choice)
        self.reject(game, "A", {**choice, "card": foreign.ref})
        self.accept(game, "A", choice)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertEqual(1, game.state.cards[bear.object_id].marked_damage)
        self.replay(game, load=True)

    def test_maestros_monocolored_return_replay(self):
        game, source = self._confluence("Maestros Confluence", 7608003)
        spell = self.add(game.engine, "Unsummon", zone="graveyard")
        multi = self.add(game.engine, "Obscura Confluence", zone="graveyard")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        self.prepare(game, mana={"C": 3, "U": 1, "B": 1, "R": 1})
        self.checkpoint(game)
        modes = ["mode_1", "mode_2", "mode_3"]
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        option = self._option(offer, modes)
        groups = [group for mode in modes for group in option["target_schema"]["mode_schemas"][mode]["groups"]]
        invalid = [{"group": group["id"], "ref": ref}
                   for group, ref in zip(groups, [multi.ref, bear.ref, "B"], strict=True)]
        self.reject(game, "A", {"action_id": offer["id"], "cost_option": option["id"],
                                "modes": modes, "targets": invalid, "pay": "auto"})
        self._cast_ordered(game, source, modes, [spell.ref, bear.ref, "B"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[spell.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def _mystic(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Mystic Confluence", zone="hand")
        self.assert_closed(game, source)
        return game, source

    def _option(self, offer, modes):
        return next(row for row in offer["cost_options"] if row["id"] == "normal+repeatable_modes:" + ",".join(modes))

    def _cast_ordered(self, game, source, modes, targets=(), *, reserve=None):
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        option = self._option(offer, modes)
        groups = [group for mode in modes for group in option["target_schema"]["mode_schemas"][mode]["groups"]]
        self.assertEqual(len(groups), len({group["id"] for group in groups}))
        submissions = [{"group": group["id"], "ref": target} for group, target in zip(groups, targets, strict=True)]
        command = {"action_id": offer["id"], "cost_option": option["id"], "modes": modes, "targets": submissions, "pay": "auto"}
        if reserve:
            command["reserve"] = reserve
        self.reject(game, "D", command)
        for invalid in (modes[:2], [*modes, "mode_3"], ["mode_3", "mode_3_repeat_2", "mode_3_repeat_4"]):
            self.reject(game, "A", {**command, "modes": invalid})
        if groups:
            self.reject(game, "A", {**command, "targets": []})
        self.accept(game, "A", command)
        item = game.state.stack[-1]
        self.assertEqual(modes, item.modes)
        self.assertEqual(list(targets), item.targets)
        return item

    def test_mystic_compiler_requires_the_exact_repeat_descriptor_and_independent_modes(self):
        from quorune.pawprint_modes import REPEATABLE_MODE_CAPABILITY, REPEATABLE_MODE_FIELD, FixedRepeatableModeChoices

        game, source = self._mystic(75181001)
        card = self.db.lookup(source.printed_name, fuzzy=False)
        def witness():
            ir = compile_oracle_card(card, capability_registry=self.registry)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node = ir.faces[0].nodes[0]
            self.assertIn(REPEATABLE_MODE_CAPABILITY, node.capability_dependencies)
            model = FixedRepeatableModeChoices.from_dict(node.cost[REPEATABLE_MODE_FIELD])
            self.assertEqual(10, len(model.available_choices()))
            self.assertEqual("counter_unless_pay", node.target_schema["modes"]["mode_1"]["effects"][0]["op"])
        witness()
        with patch("quorune.compiler.pawprint_mode_templates.fixed_repeatable_mode_template", return_value=None):
            with self.assertRaises(AssertionError):
                witness()

    def test_mystic_exactly_three_draw_modes_use_the_ordinary_cast_price(self):
        game, source = self._mystic(75181002)
        self.prepare(game, mana={"C": 3, "U": 2})
        self.checkpoint(game)
        self._cast_ordered(game, source, ["mode_3", "mode_3_repeat_2", "mode_3_repeat_3"])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        initial = len(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(initial + 3, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_mystic_each_counter_offer_uses_its_own_target_player_and_payment(self):
        game, source = self._mystic(75181003)
        bspell = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="mystic-b-bolt")
        cspell = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand", ref="mystic-c-bolt")
        self.prepare(game, mana={"C": 3, "U": 2})
        for seat in "BC":
            game.state.players[seat].mana_pool.update({"C": 3, "R": 1})
        self.checkpoint(game)
        self.cast(game, "B", bspell, ["A"])
        b_ref = game.state.stack[-1].ref
        self.cast(game, "C", cspell, ["D"])
        c_ref = game.state.stack[-1].ref
        self._cast_ordered(game, source, ["mode_1", "mode_1_repeat_2", "mode_3"], [b_ref, c_ref])
        initial = len(game.state.players["A"].zones["hand"])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        self.assertEqual("counter_unless_pay", pending.payload_by_actor["B"]["operation"])
        game = self.replay(game, load=True)
        pay = {"action_id": "choose", "pay": True, "plan": "auto"}
        self.reject(game, "C", pay)
        self.accept(game, "B", pay)
        pending = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
        self.assertEqual(initial, len(game.state.players["A"].zones["hand"]))
        game = self.replay(game, load=True)
        self.accept(game, "C", {"action_id": "choose", "pay": False})
        self.assertEqual(initial + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(0, game.state.players["B"].mana_pool.get("C", 0))
        self.assertEqual(3, game.state.players["C"].mana_pool.get("C", 0))
        self.assertEqual("graveyard", game.state.cards[cspell.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((37, 40), (game.state.players["A"].life, game.state.players["D"].life))
        self.replay(game, load=True)

    def test_mystic_skips_all_modes_when_its_only_target_is_illegal(self):
        game, source = self._mystic(75181007)
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        unsummon = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.prepare(game, mana={"C": 3, "U": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self._cast_ordered(game, source, ["mode_2", "mode_3", "mode_3_repeat_2"], [bear.ref])
        before = len(game.state.players["A"].zones["hand"])
        self.cast(game, "B", unsummon, [bear.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[bear.object_id].zone)
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_mystic_copies_keep_modes_and_bounce_each_retained_legal_target(self):
        game, source = self._mystic(75181004)
        left = self.add(game.engine, "Grizzly Bears", seat="B", ref="mystic-bounce-first")
        right = self.add(game.engine, "Grizzly Bears", seat="B", ref="mystic-bounce-second")
        game.engine.change_control(right.object_id, "C", reason="Seed a borrowed creature")
        third = self.add(game.engine, "Grizzly Bears", seat="B", ref="mystic-copy-new-bounce")
        game.engine.change_control(third.object_id, "D", reason="Seed a distinct borrowed creature")
        twin = self.add(game.engine, "Twincast", zone="hand")
        self.prepare(game, mana={"C": 3, "U": 4})
        self.checkpoint(game)
        modes = ["mode_2", "mode_2_repeat_2", "mode_3"]
        original = self._cast_ordered(game, source, modes, [left.ref, right.ref], reserve={"U": 2})
        self.cast(game, "A", twin, [original.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        initial = set(game.state.players["A"].zones["hand"])
        self.assertEqual(["pilot:A"], game.pending_principals())
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        game = self.replay(game, load=True)
        self.accept(game, "A", {"action_id": "choose", "targets": [third.ref, right.ref]})
        copied, = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual((modes, [third.ref, right.ref]), (copied.modes, copied.targets))
        original_after = next(item for item in game.state.stack if item.ref == original.ref)
        self.assertEqual((modes, [left.ref, right.ref]), (original_after.modes, original_after.targets))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        added = set(game.state.players["A"].zones["hand"]) - initial
        self.assertEqual(2, len(added))
        for seat in "BCD":
            packet = str(game.packet("pilot:" + seat, full=True)["state"])
            self.assertTrue(all(game.state.cards[oid].ref not in packet for oid in added))
        self.assertEqual([third.object_id, right.object_id, left.object_id], game.state.players["B"].zones["hand"][-3:])
        self.assertEqual("hand", game.state.cards[third.object_id].zone)
        self.replay(game, load=True)
