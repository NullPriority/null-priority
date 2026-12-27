"""One original target receives two counters or two original targets receive one each."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.split_two_counter_target_amount import SPLIT_TWO_COUNTER_TARGET_CAPABILITY, SplitTwoCounterTargetAmount
from test_controller_creature_keyword_absence import register_card
from test_source_counter_distribution import announce_gain, gain_placement
from quorune.rules.source_counter_distribution import life_gained_counter_effect, life_gained_counter_schema
import test_monarch_movement_replacements as movement_fixture


PROFILE = "commander_review"


class FixedTwoCounterTargetDistributionTests(InheritedNativeFixture, unittest.TestCase):
    reject = movement_fixture.MonarchMovementReplacementTests.reject

    setUpClass = native_database_setup(
        filename="fixed-two-counter-distribution.sqlite3",
        sources=(
            "fixed-two-counter-target-distribution-cards.json", "bound-effect-program-cards.json",
            "pinned-ci-backfill-part-01-cards.json", "same-turn-life-gain-loss-cards.json",
            "current-target-replacement-cards.json", "fixed-one-counter-movement-cards.json",
        ),
        deck_name="Two-counter distribution",
    )

    def lands(self, game, names, *, seat="A"):
        for index, name in enumerate(names):
            self.add(game.engine, name, seat=seat, ref=f"counter-budget-{seat}-{index}")

    def ready(self, game, *cards):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game)

    def counter(self, game, card, name="+1/+1"):
        return game.state.cards[card.object_id].counters.get(name, 0)

    def test_actual_spell_keeps_the_original_share_after_the_other_target_leaves(self):
        game = self.session(76333001)
        source = self.add(game.engine, "Elven Rite", zone="hand")
        own = self.add(game.engine, "Grizzly Bears")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="other-original-target")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.lands(game, ("Forest", "Forest"))
        self.lands(game, ("Island",), seat="B")
        self.ready(game, source, bounce)
        for refs in ([], [own.ref, own.ref]):
            self.reject(game, "A", {"action_id": f"cast:{source.ref}", "targets": refs, "pay": "auto"})
        self.cast(game, "A", source, [own.ref, other.ref])
        self.cast(game, "B", bounce, [other.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, self.counter(game, own))
        self.assertEqual("hand", game.state.cards[other.object_id].zone)
        self.assertEqual(0, self.counter(game, other))
        self.replay(game, load=True)

    def test_actual_single_target_receives_both_minus_counters_or_both_adventure_counters(self):
        for name, count_name in (("Splendid Agony", "-1/-1"), ("Ondu Knotmaster // Throw a Line", "+1/+1")):
            with self.subTest(original=name):
                game = self.session(76333010 + len(name))
                source = self.add(game.engine, name, zone="hand")
                target = self.add(game.engine, "Hill Giant", seat="B")
                adventure = name.startswith("Ondu")
                self.lands(game, ("Plains", "Swamp") if adventure else ("Swamp",)*3)
                self.ready(game, source)
                if adventure:
                    face = "Throw a Line"
                    action_id = f"cast:{source.ref}:face:{face}"
                    result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action_id, "face": face,
                                                   "targets": [target.ref], "pay": "auto"})
                else:
                    self.cast(game, "A", source, [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, self.counter(game, target, count_name))
                if adventure:
                    self.assertEqual("exile", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_actual_entry_targets_itself_and_rejects_a_foreign_controlled_creature(self):
        game = self.session(76333003)
        source = self.add(game.engine, "Armament Corps", zone="hand")
        own = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="not-controlled")
        self.lands(game, ("Forest", "Forest", "Forest", "Plains", "Swamp"))
        self.ready(game, source)
        self.cast(game, "A", source)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.reject(game, "A", {"action_id": "choose", "targets": [foreign.ref]})
        entered = game.state.cards[source.object_id]
        self.target(game, "A", [entered.ref, own.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1, 0), tuple(self.counter(game, card) for card in (entered, own, foreign)))
        self.replay(game, load=True)

    def test_actual_crystal_doubles_the_complete_one_target_allocation(self):
        game = self.session(76333004)
        source = self.add(game.engine, "The Earth Crystal")
        own = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="not-controlled")
        self.lands(game, ("Forest",)*6)
        self.ready(game, source)
        action_id = f"activate:{source.ref}:ab3"
        self.reject(game, "A", {"action_id": action_id, "targets": [foreign.ref], "pay": "auto"})
        result = game.act("pilot:A", {"action_id": action_id, "targets": [own.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 0), (self.counter(game, own), self.counter(game, foreign)))
        self.replay(game, load=True)

    def test_actual_modal_distribution_and_draw_use_their_own_printed_modes(self):
        for mode in ("mode_2", "mode_3"):
            with self.subTest(mode=mode):
                game = self.session(76333020 + int(mode[-1]))
                source = self.add(game.engine, "Abzan Charm", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                self.lands(game, ("Plains", "Swamp", "Forest"))
                self.ready(game, source)
                initial_life = game.state.players["A"].life
                initial_hand = len(game.state.players["A"].zones["hand"])
                command = {"action_id": f"cast:{source.ref}", "pay": "auto", "modes": [mode],
                           "targets": [target.ref] if mode == "mode_3" else []}
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertIsNone(self.resolve(game))
                draws = mode == "mode_2"
                self.assertEqual(initial_life - 2 * draws, game.state.players["A"].life)
                self.assertEqual(initial_hand - 1 + 2 * draws, len(game.state.players["A"].zones["hand"]))
                self.assertEqual(0 if draws else 2, self.counter(game, target))
                self.replay(game, load=True)

    def test_full_originals_require_one_exact_initial_allocation_and_its_independent_authority(self):
        cap = SPLIT_TWO_COUNTER_TARGET_CAPABILITY
        for name, (report, semantics) in (
            ("Abzan Charm", register_card(self.db, self.registry, "Abzan Charm")),
            ("Armament Corps", register_card(self.db, self.registry, "Armament Corps")),
            ("Elven Rite", register_card(self.db, self.registry, "Elven Rite")),
            ("Splendid Agony", register_card(self.db, self.registry, "Splendid Agony")),
            ("The Earth Crystal", register_card(self.db, self.registry, "The Earth Crystal")),
            ("Throw a Line", register_card(self.db, self.registry, "Ondu Knotmaster // Throw a Line")),
        ):
            with self.subTest(original=name):
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                program, = (row for row in semantics.programs_for_oracle(report["oracle_id"])
                            if cap in row.capability_dependencies)
                schema = program.target_schema
                if name == "Abzan Charm":
                    self.assertEqual({"mode_1", "mode_2", "mode_3"}, set(schema["modes"]))
                    schema = schema["modes"]["mode_3"]
                self.assertEqual((1, 2), (schema["min"], schema["max"]))
                effect, = schema["effects"] if name == "Abzan Charm" else program.effects
                self.assertEqual(SplitTwoCounterTargetAmount(), SplitTwoCounterTargetAmount.from_dict(effect["amount"]))
                deps = tuple(key for key in program.capability_dependencies if key != cap)
                absent = replace(program, capability_dependencies=deps,
                                 capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                bound = bind_semantic_program_runtime(absent, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(bound["strict"])
                self.assertIn(f"capability:undeclared_runtime_dependency:{cap}", bound["blockers"])
        card = self.db.lookup("Elven Rite", fuzzy=False)
        for old, new in (("two +1/+1 counters", "three +1/+1 counters"),
                         ("one or two", "up to two"),
                         ("target creatures.", "target creatures. Rewrite history.")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", result.status)

    def test_lifeshares_no_donor_cost(self):
        for existing in (0, 5):
            game, source, own, _, _ = gain_placement(self, 62342001 + existing, donor=existing)
            announce_gain(self, game, (own, 3))
            self.assertIsNone(self.resolve(game))
            self.assertEqual((existing, 3), (self.counter(game, source), self.counter(game, own)))

    def test_lifeshares_partial_and_large_shares(self):
        from types import SimpleNamespace
        from quorune.announced_counter_allocation import announce_counter_allocation, bind_announced_counter_allocation

        for shares in ([1], [2, 3], [1, 1, 1, 1, 1, 1, 1], [1000000, 7, 3]):
            targets = [str(i) for i in range(len(shares))]
            response = {"target_counter_allocation": dict(zip(targets, shares, strict=True))}
            context = announce_counter_allocation(life_gained_counter_schema(1000010), targets, response,
                                                  trigger_creation=True)
            context["targets_revalidated"] = True
            if len(targets) > 1:
                targets[1] = None
            bound = bind_announced_counter_allocation(life_gained_counter_effect(),
                                                      SimpleNamespace(targets=targets, context=context))
            self.assertEqual({ref: share for ref, share in zip(targets, shares, strict=True) if ref is not None},
                             bound["counter_target_shares"])

    def test_lifeshares_malformed_shares(self):
        from quorune.announced_counter_allocation import announce_counter_allocation, validate_trigger_division

        schema = life_gained_counter_schema(4)
        for shares in (None, [], {}, {"A": 0}, {"A": -1}, {"A": 5}, {"A": True}, {"A": 2.0},
                       {"A": "2"}, {"A": 2, "B": 1}, {"B": 3}):
            with self.subTest(shares=shares), self.assertRaises(ValueError):
                announce_counter_allocation(schema, ["A"], {"target_counter_allocation": shares}, trigger_creation=True)
        with self.assertRaises(ValueError):
            announce_counter_allocation(schema, ["A"], {"target_counter_allocation": {"A": 1}}, trigger_creation=False)
        for bad in (life_gained_counter_schema(), {**schema, "groups": []},
                    {**schema, "target_counter_allocation": {"schema_version": 3, "total": True, "up_to": True}}):
            with self.assertRaises(ValueError):
                validate_trigger_division(bad)

    def test_lifeshares_replacement_order(self):
        game, _, own, foreign, (scales, season) = gain_placement(self, 62342003, others=(
            ("Hardened Scales", "B", "battlefield"), ("Doubling Season", "B", "battlefield"),
        ))
        announce_gain(self, game, (own, 1), (foreign, 2))
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        self.assertEqual((0, 0), (self.counter(game, own), self.counter(game, foreign)))
        for first, expected in ((scales, 6), (season, 5)):
            resumed = self.replay(game, load=True)
            options = resumed.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
            selection, = (row["id"] for row in options if row["source"] == first.ref)
            scenario.accepted_action(self, resumed.act, "pilot:B", {"action_id": "choose", "replacement": selection})
            self.assertIsNone(self.resolve(resumed))
            self.assertEqual((1, expected), (self.counter(resumed, own), self.counter(resumed, foreign)))
            self.replay(resumed)

    def test_lifeshares_prevention_and_observers(self):
        from unittest.mock import patch
        from quorune import counter_placement_events as events

        for prevented in (False, True):
            others = (("Solemnity", "D", "battlefield"),) if prevented else ()
            game, _, own, _, _ = gain_placement(self, 62342004 + prevented, others=others)
            announce_gain(self, game, (own, 2))
            with patch.object(events, "dispatch_prepared_counter_events",
                              wraps=events.dispatch_prepared_counter_events) as dispatch:
                self.assertIsNone(self.resolve(game))
            placed = [(r.subject_id, r.placed) for call in dispatch.call_args_list for r in call.kwargs["results"]
                      if r.counter_name == "+1/+1" and r.placed]
            self.assertEqual([] if prevented else [(own.object_id, 2)], placed)
            self.assertEqual(0 if prevented else 2, self.counter(game, own))
            self.replay(game)
