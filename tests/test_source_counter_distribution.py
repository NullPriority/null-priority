"""Native witnesses for one nontarget upkeep movement and its original cast sibling."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.choice_forms import build_action_form
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.source_counter_distribution import (
    LIFE_GAINED_COUNTER_CAPABILITY, life_gained_counter_effect, life_gained_counter_schema,
    SOURCE_COUNTER_DISTRIBUTION_CAPABILITY, source_counter_distribution_effect,
)
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


DONOR = "Generic Upkeep Donor"
SHROUDED = "Generic Shrouded Counter Recipient"
PROFILE = "commander_review"


LIFE_SOURCE = "Lathiel, the Bounteous Dawn"


def gain_placement(test, seed, *, active="A", others=(), donor=0):
    game = test.session(seed)
    source = test.add(game.engine, LIFE_SOURCE, ref="gain-source")
    if donor:
        source.counters["+1/+1"] = donor
    own = test.add(game.engine, "Grizzly Bears", ref="gain-first")
    foreign = test.add(game.engine, "Grizzly Bears", seat="B", ref="gain-second")
    gain = test.add(game.engine, "Revitalize", zone="hand", ref="gain-before")
    extra = [test.add(game.engine, name, seat=seat, zone=zone, ref=f"gain-extra-{index}")
             for index, (name, seat, zone) in enumerate(others)]
    game.state.config.semantic_policy = "trusted_only"
    scenario.prepare_checkpoint(test, game, source, actor="A", active=active, mana={"W": 2})
    test.cast(game, "A", gain)
    test.assertIsNone(test.resolve(game))
    test.until(game, lambda current: current.state.step == "end_step")
    test.assertEqual(1, test.trigger_count(game, source))
    pending = game.state.pending_decision
    test.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
    return game, source, own, foreign, extra


def announce_gain(test, game, *pairs):
    scenario.accepted_action(test, game.act, "pilot:A", {
        "action_id": "choose", "targets": [card.ref for card, _ in pairs],
        "target_counter_allocation": {card.ref: amount for card, amount in pairs},
    })


class SourceCounterDistributionTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="source-counter-distribution.sqlite3",
        sources=(
            "fixed-one-counter-movement-cards.json",
            "current-target-replacement-cards.json",
            "source-counter-distribution-cards.json",
            "pinned-ci-backfill-part-01-cards.json",
            "bound-effect-program-cards.json",
            "same-turn-life-gain-loss-cards.json",
        ),
        deck_name="Source counter distribution witness",
    )

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def submit(self, game, seat, **choices):
        action = scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", **choices})

    def counts(self, game, *cards):
        return tuple(game.state.cards[card.object_id].counters.get("+1/+1", 0) for card in cards)

    def upkeep(self, game, source, *carriers):
        for card in (source, *carriers):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        previous = game.state.turn_order[game.state.turn_order.index("A") - 1]
        game.state.last_normal_turn_player = previous
        scenario.prepare_checkpoint(self, game, actor=previous, active=previous)
        self.until(game, lambda session: session.state.active_player == "A" and session.state.step == "upkeep")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual([], game.state.stack[-1].targets)

    def test_compiler_requires_the_complete_upkeep_and_leaves_the_cast_sibling_exact(self):
        record = self.db.lookup(DONOR, fuzzy=False)
        result = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", result.status, result.material_residuals)
        cast, upkeep = result.faces[0].nodes
        self.assertEqual(("spell.cast", "fixed-counter-spell-cast-trigger-optional-v1"),
                         (cast.event, cast.template_id))
        self.assertEqual(("step.begin", (source_counter_distribution_effect(),)), (upkeep.event, upkeep.effects))
        self.assertIsNone(upkeep.target_schema)
        with patch("quorune.compiler.counter_movement_templates.fixed_counter_movement_trigger_result", return_value=None):
            mutant = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertTrue(mutant.faces[0].nodes[0].exact)
            self.assertFalse(mutant.faces[0].nodes[1].exact)
        for change in ("onto other target creatures", "onto creatures you control", "onto other permanents"):
            narrowed = replace(record, oracle_text=record.oracle_text.replace("onto other creatures", change))
            alternate = compile_oracle_card(narrowed, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertFalse(alternate.faces[0].nodes[1].exact, change)
            self.assertTrue(alternate.faces[0].nodes[0].exact, change)

        report, semantics = register_card(self.db, self.registry, DONOR)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        capability = SOURCE_COUNTER_DISTRIBUTION_CAPABILITY
        program, = (p for p in semantics.programs_for_oracle(record.oracle_id) if p.event == "step.begin")
        dependencies = tuple(key for key in program.capability_dependencies if key != capability)
        withdrawn = replace(program, capability_dependencies=dependencies,
                            capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        check = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=PROFILE)
        self.assertIn(f"capability:undeclared_runtime_dependency:{capability}", check["blockers"])

    def test_public_partition_waits_for_affected_replacement_order_then_commits_once(self):
        game = self.session(608204112)
        source = self.add(game.engine, DONOR, ref="counter-donor")
        source.counters.update({"+1/+1": 4, "charge": 1})
        own = self.add(game.engine, "Grizzly Bears", ref="counter-own")
        foreign = self.add(game.engine, SHROUDED, seat="B", ref="counter-opponent")
        land = self.add(game.engine, "Plains", seat="C", ref="counter-land")
        prior = game.state.turn_order[game.state.turn_order.index("A") - 1]
        hidden_seat = next(seat for seat in game.state.turn_order if seat not in {"A", "B", prior})
        hidden = self.add(game.engine, "Grizzly Bears", seat=hidden_seat, zone="hand", ref="counter-private-hidden")
        scales = self.add(game.engine, "Hardened Scales", seat="B", ref="counter-scales")
        season = self.add(game.engine, "Doubling Season", seat="B", ref="counter-double")
        self.upkeep(game, source, foreign, scales, season)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        decision = game.packet("pilot:A", full=True)["decision"]
        context = decision["ctx"]
        action, = context["legal_actions"]
        schema = action["choice_schema"]
        self.assertEqual(("counter_allocation", "quantity_map", 4, 1),
                         (schema["field"], schema["shape"], schema["maximum_total"], schema["minimum_each"]))
        self.assertEqual({own.ref, foreign.ref}, set(schema["legal_refs"]))
        self.assertNotIn(hidden.ref, json.dumps(context))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        form = build_action_form(action, decision_kind="semantic.choice", context=context)
        self.assertEqual("quantity_map", form["fields"][0]["control"])
        choose = {"action_id": "choose", "counter_allocation": {own.ref: 1, foreign.ref: 2}}
        self.reject(game, "B", choose)
        for bad in ({source.ref: 1}, {land.ref: 1}, {hidden.ref: 1}, {own.ref: 5},
                    {own.ref: 3, foreign.ref: 2}, {own.ref: 0}, {own.ref: True},
                    {own.ref: -1}, [{"ref": own.ref, "amount": 1}]):
            self.reject(game, "A", {"action_id": "choose", "counter_allocation": bad})
        game = self.replay(game, load=True)
        self.submit(game, "A", counter_allocation=choose["counter_allocation"])
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        self.assertEqual((4, 0, 0), self.counts(game, source, own, foreign))
        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        selection, = (row["id"] for row in options if row["source"] == scales.ref)
        self.reject(game, "A", {"action_id": "choose", "replacement": selection})
        self.submit(game, "B", replacement=selection)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1, 6), self.counts(game, source, own, foreign))
        self.assertEqual(1, game.state.cards[source.object_id].counters["charge"])
        self.replay(game, load=True)

    def test_decline_keeps_counters_and_cast_counter_resolves_before_the_spell(self):
        game = self.session(608204113)
        source = self.add(game.engine, DONOR)
        source.counters["+1/+1"] = 2
        recipient = self.add(game.engine, "Grizzly Bears")
        unsummon = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.upkeep(game, source, unsummon)
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        self.submit(game, "A", counter_allocation={})
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 0), self.counts(game, source, recipient))
        self.cast(game, "B", unsummon, [recipient.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.submit(game, "A", choice="put")
        self.assertEqual((3, 0), self.counts(game, source, recipient))
        self.assertEqual("battlefield", game.state.cards[recipient.object_id].zone)
        self.assertEqual("spell", game.state.stack[-1].kind)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[recipient.object_id].zone)
        self.replay(game, load=True)

    def test_reentered_donor_cannot_supply_its_prior_upkeep_trigger(self):
        game = self.session(608204114)
        source = self.add(game.engine, DONOR)
        source.counters["+1/+1"] = 3
        original = source.logical_object_id
        recipient = self.add(game.engine, "Grizzly Bears", seat="C", ref="reentry-eligible")
        displaced = self.add(game.engine, "Grizzly Bears", seat="D", ref="reentry-displaced")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        unsummon = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Plains")
        self.add(game.engine, "Island", seat="B")
        self.upkeep(game, source, blink, unsummon)
        self.cast(game, "A", blink, [source.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.submit(game, "A", choice="decline")
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertNotEqual(original, current.logical_object_id)
        self.assertEqual(1, self.trigger_count(game, current))
        self.cast(game, "B", unsummon, [displaced.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.submit(game, "A", choice="put")
        self.resolve_top(game)
        self.assertEqual((1, 0), self.counts(game, source, recipient))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 0), self.counts(game, source, recipient))
        self.replay(game, load=True)

    def test_lifeshares_source_and_dependencies(self):
        record = self.db.lookup(LIFE_SOURCE, fuzzy=False)
        self.assertEqual("d3c56fc4-3611-41b1-952e-4c5311b1510b", record.oracle_id)
        self.assertEqual("Lifelink\nAt the beginning of each end step, if you gained life this turn, "
                         "distribute up to that many +1/+1 counters among any number of other target creatures.",
                         record.oracle_text)
        result = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", result.status, result.material_residuals)
        keyword, trigger = result.faces[0].nodes
        self.assertTrue(keyword.exact)
        self.assertEqual(("step.begin", (life_gained_counter_effect(),)), (trigger.event, trigger.effects))
        self.assertIn(LIFE_GAINED_COUNTER_CAPABILITY, trigger.capability_dependencies)
        report, semantics = register_card(self.db, self.registry, LIFE_SOURCE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (p for p in semantics.programs_for_oracle(record.oracle_id) if p.event == "step.begin")
        dependencies = tuple(key for key in program.capability_dependencies if key != LIFE_GAINED_COUNTER_CAPABILITY)
        withdrawn = replace(program, capability_dependencies=dependencies,
                            capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        checked = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=PROFILE)
        self.assertIn(f"capability:undeclared_runtime_dependency:{LIFE_GAINED_COUNTER_CAPABILITY}", checked["blockers"])
        for changed in (replace(program, event_condition={}), replace(program, target_schema=life_gained_counter_schema(9)),
                        replace(program, effects=({**life_gained_counter_effect(), "amount": 3},))):
            self.assertTrue(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile=PROFILE,
            )["blockers"])

    def test_lifeshares_unsupported_neighbors(self):
        record = self.db.lookup(LIFE_SOURCE, fuzzy=False)
        for before, after in (("each end step", "your upkeep"), ("you gained", "an opponent gained"),
                              ("up to that many", "exactly that many"), ("other target", "target"),
                              ("creatures.", "creatures you control."), ("+1/+1", "-1/-1")):
            with self.subTest(change=after):
                altered = replace(record, oracle_text=record.oracle_text.replace(before, after))
                result = compile_oracle_card(altered, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertTrue(result.faces[0].nodes[0].exact)
                self.assertNotEqual("exact", result.status)
        with patch("quorune.compiler.counter_movement_templates.life_gained_counter_trigger_result", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry,
                                                             capability_profile=PROFILE).status)

    def test_lifeshares_zero_targets(self):
        game, source, own, foreign, _ = gain_placement(self, 62341001)
        announce_gain(self, game)
        self.assertEqual([], game.state.stack[-1].targets)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 0, 0), self.counts(game, source, own, foreign))
        self.replay(game)

    def test_lifeshares_foreign_creatures(self):
        game, source, own, foreign, _ = gain_placement(self, 62341002)
        announce_gain(self, game, (foreign, 2), (own, 1))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 1, 2), self.counts(game, source, own, foreign))

    def test_lifeshares_target_rejections(self):
        game, source, own, _, (land, shroud, hidden) = gain_placement(self, 62341003, others=(
            ("Plains", "B", "battlefield"), (SHROUDED, "C", "battlefield"), ("Grizzly Bears", "C", "hand"),
        ))
        for refs in ([source.ref], [own.ref, own.ref], [land.ref], [shroud.ref], [hidden.ref], ["B"]):
            self.reject(game, "A", {"action_id": "choose", "targets": refs,
                                     "target_counter_allocation": dict.fromkeys(refs, 1)})
        announce_gain(self, game, (own, 1))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1,), self.counts(game, own))

    def test_lifeshares_authority_and_privacy(self):
        game, _, own, foreign, (hidden,) = gain_placement(self, 62341004, others=(("Grizzly Bears", "C", "hand"),))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
            self.reject(game, seat, {"action_id": "choose", "targets": [own.ref],
                                     "target_counter_allocation": {own.ref: 3}})
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        announce_gain(self, game, (foreign, 1), (own, 2))
        for viewer in "ABCD":
            public = game.packet("pilot:" + viewer, full=True)["state"]["stack"][-1]
            self.assertEqual(([foreign.ref, own.ref], [1, 2]), (public["targets"], public["counter_shares"]))
            self.assertNotIn(hidden.ref, json.dumps(public))

    def test_lifeshares_rollback_and_replay(self):
        game, _, own, foreign, _ = gain_placement(self, 62341005)
        before = authoritative_state_hash(game.state)
        for bad in ({own.ref: 1}, {own.ref: 2, foreign.ref: 2}, {own.ref: True, foreign.ref: 1}):
            self.reject(game, "A", {"action_id": "choose", "targets": [own.ref, foreign.ref],
                                     "target_counter_allocation": bad})
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        announce_gain(self, game, (own, 1), (foreign, 1))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1), self.counts(game, own, foreign))
        self.replay(game)

    def test_lifeshares_responding_gain(self):
        game, _, own, foreign, (gain, *_) = gain_placement(self, 62341006, others=(
            ("Revitalize", "A", "hand"), ("Plains", "A", "battlefield"), ("Plains", "A", "battlefield"),
        ))
        announce_gain(self, game, (own, 1), (foreign, 2))
        before = game.state.players["A"].life
        self.cast(game, "A", gain)
        self.resolve_top(game)
        self.assertEqual(before + 3, game.state.players["A"].life)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 2), self.counts(game, own, foreign))

    def test_lifeshares_mixed_and_all_illegal(self):
        for mixed in (False, True):
            game, source, own, foreign, (bounce, _) = gain_placement(self, 62341007 + mixed, others=(
                ("Unsummon", "B", "hand"), ("Island", "B", "battlefield"),
            ))
            pairs = ((foreign, 2), (own, 1)) if mixed else ((foreign, 3),)
            announce_gain(self, game, *pairs)
            self.cast(game, "B", bounce, [foreign.ref])
            self.resolve_top(game)
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("hand", game.state.cards[foreign.object_id].zone)
            self.assertEqual((0, int(mixed), 0), self.counts(game, source, own, foreign))
            self.replay(game)

    def test_lifeshares_copy_and_retarget(self):
        from types import SimpleNamespace
        from quorune.announced_counter_allocation import bind_announced_counter_allocation
        from quorune.selection.copy_targets import prepare_copy_targets, stack_copy_context
        from quorune.target_source import stack_targeting_source

        game, source, own, foreign, (new,) = gain_placement(self, 62341009, others=(
            ("Grizzly Bears", "D", "battlefield"),
        ))
        announce_gain(self, game, (own, 1), (foreign, 2))
        original = game.state.stack[-1]
        schema = game.engine._stack_target_schema(original, game.engine.semantics.get(original.semantic_key))
        copied = prepare_copy_targets(game.engine, actor="A", schema=schema, modes=(), source_ref=source.ref,
                                      acting_source=stack_targeting_source(game.engine, original),
                                      original_targets=original.targets, original_groups=original.context["target_groups"],
                                      original_snapshots=original.context["target_snapshots"],
                                      submitted=[new.ref, foreign.ref])
        context = stack_copy_context(original, copied.groups, copied.snapshots,
                                     permanent_spell=False, characteristics={})
        context["targets_revalidated"] = True
        result = bind_announced_counter_allocation(life_gained_counter_effect(),
                                                   SimpleNamespace(context=context, targets=copied.targets))
        self.assertEqual({new.ref: 1, foreign.ref: 2}, result["counter_target_shares"])
        self.assertEqual([own.ref, foreign.ref], original.targets)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 2), self.counts(game, own, foreign))


from common import resolve_pinned_card_db
from fixture_db_support import attach_fixture_db_deck
from native_database_fixture import native_database_teardown


class OpposingLifeCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        attach_fixture_db_deck(cls, resolve_pinned_card_db(), "Intervening condition on a copied trigger",
                               commander="Isamaru, Hound of Konda", land="Plains", land_count=30)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _copy(self, seed, *, watcher, change, late=False):
        game = self.session(seed)
        add = self.add
        source = add(game.engine, LIFE_SOURCE, ref="life-source")
        observer = add(game.engine, "Soul Warden", seat=watcher, ref="one-life-observer")
        original = add(game.engine, "Grizzly Bears", seat="C", ref="original-recipient")
        other = add(game.engine, "Grizzly Bears", seat="D", ref="copy-recipient")
        bear = add(game.engine, "Grizzly Bears", zone="hand", ref="one-entry")
        gain = add(game.engine, "Revitalize", zone="hand", ref="three-life")
        favor = add(game.engine, "Return the Favor", zone="hand", seat="B", ref="opposing-copy")
        mountains = [add(game.engine, "Mountain", seat="B", ref=f"red-{j}") for j in range(3)]
        if late:
            late_gain = add(game.engine, "Revitalize", zone="hand", seat="B", ref="late-gain")
            for j in range(2):
                add(game.engine, "Plains", seat="B", ref=f"white-{j}")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, source, observer, favor, mana={"G": 1, "W": 1, "C": 2})
        start = {s: game.state.players[s].life for s in "ABCD"}
        self.cast_for(game, "A", bear, reserve={"W": 1, "C": 1})
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", gain)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.step == "end_step")
        self.assertEqual([3, int(watcher == "B"), int(watcher == "C"), 0],
                         [game.state.players[s].life - start[s] for s in "ABCD"])
        self.assertEqual(("semantic.target", ["A"]),
                         (game.state.pending_decision.kind, game.state.pending_decision.actors))
        announce_gain(self, game, (original, 3))
        parent, = game.state.stack
        self.priority(game, "B")
        for land in mountains:
            actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            tap = next(a for a in actions if a.get("mana_ability") and land.ref in a["id"])
            scenario.accepted_action(self, game.act, "pilot:B", {"action_id": tap["id"], "pay": "auto"})
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "cast:" + favor.ref, "modes": ["mode_1"], "targets": [parent.ref], "pay": "auto",
        })
        prompt = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (prompt.kind, prompt.actors))
        chosen = other if change else original
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "targets": [chosen.ref]})
        pending, copied = game.state.stack
        self.assertEqual(("A", parent.ref, "B", parent.ref, source.object_id),
                         (pending.controller, pending.ref, copied.controller,
                          copied.context["copied_from_stack"], copied.source_object_id))
        self.assertNotEqual(pending.ref, copied.ref)
        stack = game.packet("pilot:B", full=True)["state"]["stack"]
        self.assertEqual([([chosen.ref], [3]), ([original.ref], [3])],
                         [(v["targets"], v["counter_shares"]) for v in stack])
        if late:
            self.cast(game, "B", late_gain)
            self.resolve_top(game)
            self.assertEqual(start["B"] + 3, game.state.players["B"].life)
        game = self.replay(game, load=True)

        def counts():
            return tuple(game.state.cards[c.object_id].counters.get("+1/+1", 0)
                         for c in (original, other))

        self.assertEqual((0, 0), counts())
        self.resolve_top(game)
        self.assertEqual([parent.ref], [v.ref for v in game.state.stack])
        after_copy = counts()
        self.assertIsNone(self.resolve(game))
        after_original = counts()
        self.replay(game, load=True)
        return after_copy, after_original

    def test_opposing_copy_no_gain_inherited_target(self):
        self.assertEqual(((0, 0), (3, 0)), self._copy(7153051, watcher="C", change=False))

    def test_opposing_copy_no_gain_changed_target(self):
        self.assertEqual(((0, 0), (3, 0)), self._copy(7153052, watcher="C", change=True))

    def test_opposing_copy_one_life_preserves_three_counter_share(self):
        self.assertEqual(((0, 3), (3, 3)), self._copy(7153053, watcher="B", change=True))

    def test_opposing_copy_gain_only_after_copy_before_recheck(self):
        self.assertEqual(((0, 3), (3, 3)), self._copy(7153054, watcher="C", change=True, late=True))
