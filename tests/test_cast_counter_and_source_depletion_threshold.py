"""The original source's committed depletion count is read after placement."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT, change_permanent_counter, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.counter_placement import CounterPlacementRequest, place_counters
from quorune.counter_transition_model import COUNTER_TRANSITION_EVENT as CROSSING
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.event_counter_threshold import SOURCE_DEPLETION_THRESHOLD_CAPABILITY as CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


NAME = "Decree of Silence"
OBSERVER = "Shang-Chi and the Ten Rings"
OBSERVER_ID = "5063703b-ddb3-4680-8b16-4cd342dc7d0c"
PLUS = "+1/+1"
DRAW = "card.drawn"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests/fixtures"


class CastCounterAndSourceDepletionThresholdTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((FIXTURES / "bound-effect-program-cards.json").read_bytes())
        base["cards"] = [row for row in base["cards"] if row["name"] == "Generic Bound Plains"]
        base["rulings"] = []
        basic = folder / "base.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        path = folder / "source-depletion.sqlite3"
        build_fixture_database([basic, FIXTURES / "cast-counter-and-source-depletion-threshold-cards.json"], path)
        native_fixture.finish_native_database(cls, path, deck_name='Source depletion', land='Generic Bound Plains')

    def programs(self):
        record = self.db.lookup(NAME, fuzzy=False)
        result, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        return record, {program.event: program for program in semantics.programs_for_oracle(record.oracle_id)}

    def test_complete_original_keeps_cast_sequence_and_separate_cycling_siblings(self):
        record, programs = self.programs()
        self.assertEqual({"spell.cast", "card.cycled.self", "activate"}, set(programs))
        trigger = programs["spell.cast"]
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        counter, place, sacrifice = trigger.effects
        self.assertEqual({"op": "counter_stack_target", "stack": "$context.stack"}, counter)
        self.assertEqual(("depletion", 1, "$source.zone_object"),
                         (place["counter"], place["amount"], place["card"]))
        self.assertEqual((2, "depletion", 3, "$source.depletion_counter_count"),
                         (sacrifice["schema_version"], sacrifice["counter"],
                          sacrifice["minimum"], sacrifice["observed"]))
        for clause_index, text in enumerate((
            record.oracle_text.replace("an opponent", "a player", 1),
            record.oracle_text.replace("three or more", "exactly three", 1),
            record.oracle_text.replace("depletion counter", "charge counter"),
            record.oracle_text.replace("and put", ". If you do, put", 1),
            record.oracle_text + " Invent an unsupported instruction.",
        )):
            with self.subTest(clause_index=clause_index):
                ir = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                        capability_profile=PROFILE)
                self.assertFalse(any(CAPABILITY in n.capability_dependencies for f in ir.faces for n in f.nodes)
                                 and ir.status == "exact")

    def test_raw_depletion_result_rejects_unsealed_threshold_body_or_binding(self):
        _, programs = self.programs()
        program = programs["spell.cast"]
        counter, place, threshold = program.effects
        for changed in (
            replace(program, effects=(place, counter, threshold)),
            replace(program, effects=(counter, place, {**threshold, "minimum": 2})),
            replace(program, effects=(counter, place, {**threshold, "observed": 3})),
            replace(program, event_condition=None),
        ):
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)
        deps = [cap for cap in program.capability_dependencies if cap != CAPABILITY]
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"], result)
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, result["blockers"])

    def test_actual_replacement_order_crosses_the_threshold_after_uncounterable_cast(self):
        game = self.session(701612203)
        source = self.add(game.engine, NAME)
        source.counters["depletion"] = 1
        season = self.add(game.engine, "Doubling Season")
        vorinclex = self.add(game.engine, "Vorinclex, Monstrous Raider")
        verdict = self.add(game.engine, "Supreme Verdict", seat="B", zone="hand")
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="decree-private")
        for card in (source, season, vorinclex, verdict):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"C": 1, "W": 2, "U": 1})
        self.cast_for(game, "B", verdict)
        original_spell, trigger = game.state.stack
        self.assertEqual(original_spell.ref, trigger.context["stack"])
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, list(pending.actors)))
        self.assertEqual(1, game.state.cards[source.object_id].counters["depletion"])
        self.assertIn(original_spell.ref, [item.ref for item in game.state.stack])
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        option, = [row["id"] for row in options if row["source"] == season.ref]
        command = {"action_id": "choose", "replacement": option}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        game = self.replay(game, load=True)
        selected = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual([original_spell.ref], [item.ref for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[verdict.object_id].zone)
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
        self.replay(game, load=True)

    def test_actual_prohibited_placement_compares_the_existing_count(self):
        for count, destination in ((2, "battlefield"), (3, "graveyard")):
            with self.subTest(count=count):
                game = self.session(701612210 + count)
                source = self.add(game.engine, NAME)
                source.counters["depletion"] = count
                restriction = self.add(game.engine, "Solemnity")
                bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                scenario.prepare_checkpoint(self, game, source, restriction, actor="B", active="B", mana={"R": 1})
                self.cast_for(game, "B", bolt, ["D"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(destination, game.state.cards[source.object_id].zone)
                if destination == "battlefield":
                    self.assertEqual(2, game.state.cards[source.object_id].counters["depletion"])
                self.assertEqual(40, game.state.players["D"].life)
                self.replay(game, load=True)

    def test_actual_blink_preserves_original_counter_but_new_source_gets_no_depletion(self):
        game = self.session(701612214)
        source = self.add(game.engine, NAME)
        source.counters["depletion"] = 2
        blink = self.add(game.engine, "Flicker of Fate", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, actor="B", active="B", mana={"R": 1})
        game.state.players["A"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        identity = source.logical_object_id
        self.cast_for(game, "B", bolt, ["D"])
        self.cast_for(game, "A", blink, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(identity, game.state.cards[source.object_id].logical_object_id)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertEqual(0, current.counters.get("depletion", 0))
        self.assertEqual(40, game.state.players["D"].life)
        self.replay(game, load=True)

    def test_actual_cycling_draw_stays_legal_with_no_spell_to_counter(self):
        game = self.session(701612215)
        source = self.add(game.engine, NAME, zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "U": 2})
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [offer for offer in offers if offer["id"].startswith(f"activate:{source.ref}:")]
        hand = set(game.state.players["A"].zones["hand"]) - {source.object_id}
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(set(game.state.players["A"].zones["hand"]) - hand))
        self.replay(game, load=True)

    def test_native_threshold_witness_kills_preplacement_count_mutation(self):
        from quorune.rules import event_counter_threshold

        with patch.object(event_counter_threshold, "current_source_depletion_count", return_value=2):
            with self.assertRaisesRegex(AssertionError, "'graveyard' != 'battlefield'"):
                self.test_actual_replacement_order_crosses_the_threshold_after_uncounterable_cast()

    def _observer_record(self):
        if self.db is type(self).db:
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            self.deck = DeckDefinition("Ordinal counters", [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
            ], ["Isamaru, Hound of Konda"])
        return self.db.by_oracle_id(OBSERVER_ID)

    def _observer_programs(self):
        self._observer_record()
        result, semantics = register_card(self.db, self.registry, OBSERVER)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        programs = semantics.programs_for_oracle(OBSERVER_ID)
        self.assertCountEqual(["continuous", DRAW, CROSSING], [p.event for p in programs])
        return {p.event: p for p in programs}

    def _observer_game(self, count=0, *, seat="A", zone="battlefield"):
        self._observer_record()
        game = self.session(741001)
        source = self.add(game.engine, OBSERVER, seat=seat, zone=zone)
        self.assert_closed(game, source)
        if count:
            source.counters[PLUS] = count
        return game, source

    def _draw(self, game, count=1, seat="A"):
        game.engine._begin_draw_sequence(seat, count, reason="outside draw step", private=True)

    def _place(self, game, *rows, kind=PLUS):
        requests = tuple(CounterPlacementRequest("permanent", card.object_id, kind, amount, actor)
                         for card, amount, actor in rows)
        return place_counters(game.engine, requests, reason="external placement")

    def _order(self, game):
        while game.state.pending_decision and game.state.pending_decision.kind == "trigger.order":
            actor = game.pending_principals()[0]
            options = game.packet(actor, full=True)["decision"]["ctx"]["triggers"]
            scenario.accepted_action(self, game.act, actor, {"action_id": "order",
                                                            "triggers": [row["id"] for row in options]})

    def _reward(self, game, source):
        self._place(game, (source, 1, "B"))
        scenario.prepare_checkpoint(self, game)
        trigger, = game.state.stack
        self.assertEqual((CROSSING, 9, 10), tuple(trigger.context[k] for k in ("event", "before", "after")))
        return trigger

    def _pending(self, game, event):
        return [item for batch in game.state.pending_trigger_batches for item in batch.items
                if item.normalized_event_id == event]

    def _blank(self, game, source):
        from test_attached_static_characteristics import AttachedQuotedAbilityRuntimeTests
        AttachedQuotedAbilityRuntimeTests.remove_all_abilities(game.engine, source, suffix="ordinal")

    def test_ordinaldraw_original_binding(self):
        card = self._observer_record()
        self.assertEqual((OBSERVER_ID, OBSERVER, "{1}{W}{U}", "Legendary Creature — Human Warrior Hero", "2", "2"),
                         (card.oracle_id, card.name, card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertEqual({"W", "U"}, set(card.colors))
        self.assertEqual({"W", "U"}, set(card.color_identity))
        self.assertFalse(card.faces)
        self.assertFalse(self.db.rulings(card))
        self.assertEqual("First strike\nWhenever you draw a card, put a +1/+1 counter on Shang-Chi.\n"
                         "When the tenth +1/+1 counter is put on Shang-Chi, you draw five cards and gain 5 life.",
                         card.oracle_text)
        self._observer_programs()

    def test_ordinaldraw_neutral_registration(self):
        card = self._observer_record()
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        self.assertEqual(card.oracle_text.splitlines(), [card.oracle_text[n.span.start:n.span.end] for n in face.nodes])
        self.assertEqual(["continuous", DRAW, CROSSING], [n.event for n in face.nodes])
        self.assertTrue(all(n.lowerable and not n.template_id.startswith("p2-") for n in face.nodes))
        programs = self._observer_programs()
        self.assertIn("first strike", programs["continuous"].coverage)
        self.assertEqual("$source.zone_object", programs[DRAW].effects[0]["card"])
        self.assertEqual(["draw", "life"], [e["op"] for e in programs[CROSSING].effects])

    def test_ordinaldraw_near_misses(self):
        card = self._observer_record()
        for old, new, event in (
            ("Shang-Chi.", "Someone else.", DRAW), ("Shang-Chi,", "Someone else,", CROSSING),
            ("tenth", "ninth", CROSSING), ("five cards", "six cards", CROSSING),
            ("gain 5", "gain 6", CROSSING), ("tenth +1/+1", "tenth charge", CROSSING),
            ("5 life.", "5 life. Scry 1.", CROSSING), ("you draw a card", "an opponent draws a card", DRAW),
        ):
            with self.subTest(new=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertFalse(any(n.event == event and n.template_id in {
                    "controller-draw-source-plus-one-counter-v1", "source-tenth-plus-one-counter-draw-gain-v1"
                } for face in ir.faces for n in face.nodes))

    def test_ordinaldraw_positive_resolution(self):
        game, source = self._observer_game()
        engine = game.engine
        engine.state.started = True
        engine.state.phase, engine.state.step, engine.state.phase_index = "beginning", "upkeep", 1
        engine._grant_priority("A")
        engine.pump()
        self.checkpoint(game)
        self.until(game, lambda s: bool(s.state.stack))
        trigger, = game.state.stack
        self.assertEqual((DRAW, True, "A"), (trigger.context["event"], trigger.context["in_own_draw_step"],
                                           trigger.controller))
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertFalse(trigger.targets)
        self.assertFalse(source.counters)
        self.resolve_top(game)
        self.assertEqual(1, source.counters[PLUS])
        self.replay(game, load=True)

    def test_ordinaldraw_multiple_draws(self):
        game, source = self._observer_game()
        self._draw(game, 3)
        self.prepare(game)
        self._order(game)
        self.assertEqual(3, len({item.ref for item in game.state.stack}))
        self.assertFalse(source.counters)
        game.engine._counter_stack_item(game.state.stack[-1].ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, source.counters[PLUS])

    def test_ordinaldraw_negative_boundary(self):
        game, source = self._observer_game()
        self.assertFalse(game.state.pending_trigger_batches)
        self._draw(game, seat="B")
        game.engine.move_card(game.state.players["A"].zones["library"][-1], "hand")
        game.engine.move_card(source.object_id, "exile")
        self._draw(game)
        self.assertFalse(self._pending(game, DRAW))
        self.assertFalse(source.counters)

    def test_ordinaldraw_doubled_draw(self):
        game, source = self._observer_game()
        reflection = self.add(game.engine, "Thought Reflection")
        self.assert_closed(game, reflection)
        self._draw(game)
        self.assertEqual(2, len(self._pending(game, DRAW)))
        self.assertEqual(2, sum(e.code == "card.draw" for e in game.state.events[-6:]))
        self.prepare(game)
        self._order(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, source.counters[PLUS])

    def test_ordinaldraw_redirected_draw(self):
        game, source = self._observer_game()
        other = self.add(game.engine, OBSERVER, seat="B", ref="other-observer")
        thief = self.add(game.engine, "Notion Thief", seat="B")
        self.assert_closed(game, thief)
        self._draw(game)
        self.prepare(game)
        trigger, = game.state.stack
        self.assertEqual(("B", "B"), (trigger.controller, trigger.context["player"]))
        self.resolve_top(game)
        self.assertFalse(source.counters)
        self.assertEqual(1, other.counters[PLUS])

    def test_ordinaldraw_controller_and_incarnation(self):
        game, source = self._observer_game(seat="B")
        game.engine.change_control(source.object_id, "A", reason="borrow")
        self._draw(game)
        self.prepare(game)
        self.assertEqual("A", game.state.stack[-1].controller)
        game.engine.change_control(source.object_id, "B", reason="return")
        self.resolve_top(game)
        self.assertEqual(1, source.counters[PLUS])
        self._draw(game, seat="B")
        self.prepare(game)
        self.assertEqual("B", game.state.stack[-1].controller)

    def test_ordinaldraw_blink(self):
        game, source = self._observer_game()
        other = self.add(game.engine, OBSERVER, seat="B", ref="namesake")
        self._draw(game)
        self.prepare(game)
        old = source.logical_object_id
        game.engine.move_card(source.object_id, "exile")
        game.engine.move_card(source.object_id, "battlefield")
        self.assertNotEqual(old, source.logical_object_id)
        self.resolve_top(game)
        self.assertFalse(source.counters)
        self.assertFalse(other.counters)

    def test_ordinaldraw_pending_source(self):
        game, source = self._observer_game()
        self._draw(game, 2)
        self.prepare(game)
        self._order(game)
        self._blank(game, source)
        game.engine._counter_stack_item(game.state.stack[-1].ref)
        self.resolve_top(game)
        self.assertEqual(1, source.counters[PLUS])
        self._draw(game)
        self.assertFalse(self._pending(game, DRAW))


    def _prevent_draws(self, amount):
        from quorune.replacement import PreventDraw, ReplacementClass, ReplacementEffect
        prevention = ReplacementEffect(
            effect_id="prevent-draw", source_id="fixture:prevention", event_kind="draw",
            replacement_class=ReplacementClass.OTHER, conditions={"is_draw": {"eq": True}},
            operations=(PreventDraw(),),
        )
        from quorune.drawing import coordinator
        original = coordinator.collect_draw_replacement_effects
        remaining = iter(range(amount))

        def collect(host, seat):
            return (prevention,) if next(remaining, None) is not None else original(host, seat)

        return patch.object(coordinator, "collect_draw_replacement_effects", side_effect=collect)

    def test_ordinaldraw_prevented_draw(self):
        game, source = self._observer_game()
        before = list(game.state.players["A"].zones["hand"])
        with self._prevent_draws(1):
            self._draw(game)
        self.assertEqual("card.draw.prevented", game.state.events[-1].code)
        self.assertEqual(before, game.state.players["A"].zones["hand"])
        self.assertFalse(self._pending(game, DRAW))
        self.assertFalse(source.counters)

    def _placement_replacement(self, permanent, expected):
        game, source = self._observer_game(9)
        modifier = self.add(game.engine, permanent)
        self.assert_closed(game, modifier)
        self._draw(game)
        self.prepare(game)
        self.resolve_top(game)
        self.assertEqual(expected, source.counters[PLUS])
        self.assertEqual((expected + 2, expected + 2), tuple(
            game.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness")))
        return game

    def test_ordinaldraw_prevented_placement(self):
        game = self._placement_replacement("Solemnity", 9)
        self.assertFalse(game.state.stack)
        self.assertFalse(self._pending(game, CROSSING))

    def test_ordinaldraw_doubled_placement(self):
        game = self._placement_replacement("Doubling Season", 11)
        trigger, = game.state.stack
        self.assertEqual((CROSSING, 9, 11, 2), tuple(trigger.context[k] for k in ("event", "before", "after", "amount")))

    def test_ordinaldraw_redirected_placement(self):
        game, source = self._observer_game(9)
        other = self.add(game.engine, "Grizzly Bears", seat="B")
        other.counters[PLUS] = 9
        self._place(game, (source, 10, "A"), kind="charge")
        self._place(game, (other, 1, "A"))
        self.assertEqual((9, 10, 10), (source.counters[PLUS], source.counters["charge"], other.counters[PLUS]))
        self.assertFalse(self._pending(game, CROSSING))

    def test_ordinaldraw_exact_tenth(self):
        game, source = self._observer_game(9)
        trigger = self._reward(game, source)
        self.assertEqual(source.logical_object_id, trigger.context["card_object_identity"])
        self.assertFalse(trigger.targets)
        self.assertEqual(10, source.counters[PLUS])

    def test_ordinaldraw_ordinal_edges(self):
        for start, end, expected in ((0, 9, 0), (0, 10, 1), (8, 12, 1), (10, 11, 0), (11, 14, 0)):
            with self.subTest(start=start, end=end):
                game, source = self._observer_game(start)
                self._place(game, (source, end - start, "C"))
                self.assertEqual(end, source.counters[PLUS])
                self.assertEqual(expected, len(self._pending(game, CROSSING)))

    def test_ordinaldraw_recross(self):
        game, source = self._observer_game(9)
        first = self._reward(game, source)
        self.assertEqual((10, 8), change_permanent_counter(game.engine, source, PLUS, -2))
        self._place(game, (source, 3, "C"))
        self.prepare(game)
        self.assertEqual([first.ref, game.state.stack[-1].ref], [i.ref for i in game.state.stack])
        self.assertNotEqual(first.context["event_id"], game.state.stack[-1].context["event_id"])
        game.engine._counter_stack_item(game.state.stack[-1].ref)
        change_permanent_counter(game.engine, source, PLUS, -3)
        self.resolve_top(game)
        self.assertEqual(45, game.state.players["A"].life)

    def test_ordinaldraw_grouped_placement(self):
        game, source = self._observer_game(8)
        rows = self._place(game, (source, 1, "A"), (source, 2, "B"), (source, 1, "C"))
        item, = self._pending(game, CROSSING)
        facts = item.event_facts
        self.assertEqual((8, 12, 4), tuple(facts[k] for k in ("before", "after", "amount")))
        self.assertEqual([row.committed_transition.event_id for row in rows], list(facts["counter_event_ids"]))

    def test_ordinaldraw_separate_recipients(self):
        game, source = self._observer_game(9)
        other = self.add(game.engine, OBSERVER, seat="C", ref="second-observer")
        bear = self.add(game.engine, "Grizzly Bears", seat="D")
        self._place(game, (source, 1, "B"), (other, 12, "B"), (bear, 10, "B"))
        items = self._pending(game, CROSSING)
        self.assertCountEqual([(source.ref, "A"), (other.ref, "C")],
                              [(item.event_facts["card"], item.event_facts["controller"]) for item in items])

    def test_ordinaldraw_entry_counters(self):
        from quorune.entry_counter_model import EffectEntryCounter
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source = self._observer_game(zone="hand")
        old = source.logical_object_id
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((source.object_id, "battlefield"),), reason="entry counters",
            effect_entry_counters={source.object_id: (EffectEntryCounter(PLUS, 10, "A", source.ref, "122.6a"),)},
        )
        trigger, = self._pending(game, CROSSING)
        self.assertNotEqual(old, source.logical_object_id)
        self.assertEqual((0, 10, source.logical_object_id), tuple(
            trigger.event_facts[k] for k in ("before", "after", "card_object_identity")))
        game, source = self._observer_game(10)
        self.prepare(game)
        self.assertFalse(game.state.stack)

    def test_ordinaldraw_apnap(self):
        game, source = self._observer_game(9)
        other = self.add(game.engine, OBSERVER, seat="B", ref="nonactive")
        self._place(game, (other, 10, "A"), (source, 1, "B"))
        self._draw(game)
        self.prepare(game)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self._order(game)
        self.assertEqual(["A", "A", "B"], [item.controller for item in game.state.stack])
        self.resolve_top(game)
        self.assertEqual((40, 45), tuple(game.state.players[p].life for p in "AB"))
        self.assertEqual(5, len(self._pending(game, DRAW)))

    def test_ordinaldraw_controller_snapshot(self):
        game, source = self._observer_game(9)
        self._reward(game, source)
        game.engine.change_control(source.object_id, "B", reason="take observer")
        self.resolve_top(game)
        self.assertEqual((45, 40), tuple(game.state.players[p].life for p in "AB"))
        self.assertEqual((12, 7), tuple(len(game.state.players[p].zones["hand"]) for p in "AB"))
        self.assertFalse(self._pending(game, DRAW))
        self.assertFalse(game.state.stack)
        self._draw(game, seat="B")
        self.assertEqual(1, len(self._pending(game, DRAW)))

    def test_ordinaldraw_countered_reward(self):
        game, source = self._observer_game(9)
        trigger = self._reward(game, source)
        game.engine._counter_stack_item(trigger.ref)
        self.assertFalse(game.state.stack)
        self.assertEqual(10, source.counters[PLUS])
        self.assertEqual((7, 40), (len(game.state.players["A"].zones["hand"]), game.state.players["A"].life))

    def test_ordinaldraw_five_then_gain(self):
        game, source = self._observer_game(9)
        self._reward(game, source)
        player = game.state.players["A"]
        expected = player.zones["library"][:-6:-1]
        offset = len(game.state.events)
        self.resolve_top(game)
        self.assertEqual(expected, player.zones["hand"][-5:])
        self.assertEqual(45, player.life)
        codes = [e.code for e in game.state.events[offset:]]
        self.assertEqual(["card.draw", "card.draw.private"] * 5 + ["effect.life"],
                         codes[codes.index("card.draw"):codes.index("stack.resolve")])

    def test_ordinaldraw_short_library(self):
        for available in (0, 4, 5):
            with self.subTest(available=available):
                game, source = self._observer_game(9)
                player = game.state.players["A"]
                for oid in list(player.zones["library"])[available:]:
                    game.engine.move_card(oid, "exile", reason="short library")
                self._reward(game, source)
                offset = len(game.state.events)
                self.resolve_top(game)
                codes = [e.code for e in game.state.events[offset:]]
                self.assertEqual(available, codes.count("card.draw"))
                self.assertEqual(45, player.life)
                self.assertEqual(1, codes.count("effect.life"))
                self.assertEqual(available == 5, "A" in game.engine.active_seats)

    def test_ordinaldraw_independent_replacements(self):
        game, source = self._observer_game(9)
        phial = self.add(game.engine, "Phial of Galadriel")
        self.assert_closed(game, phial)
        game.state.players["A"].life = 5
        self._reward(game, source)
        with self._prevent_draws(5):
            self.resolve_top(game)
        self.assertEqual((7, 15), (len(game.state.players["A"].zones["hand"]), game.state.players["A"].life))
        self.assertFalse(game.state.stack)

    def test_ordinaldraw_five_followups(self):
        game, source = self._observer_game(9)
        self._reward(game, source)
        self.resolve_top(game)
        self._order(game)
        self.assertEqual([DRAW] * 5, [item.context["event"] for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(15, source.counters[PLUS])
        self.assertEqual(45, game.state.players["A"].life)

    def test_ordinaldraw_partial_followups(self):
        for departed in (False, True):
            with self.subTest(departed=departed):
                game, source = self._observer_game(9)
                self._reward(game, source)
                if departed:
                    game.engine.move_card(source.object_id, "graveyard")
                with self._prevent_draws(2):
                    self.resolve_top(game)
                self.assertEqual(10, len(game.state.players["A"].zones["hand"]))
                self.assertEqual(45, game.state.players["A"].life)
                self._order(game)
                self.assertEqual(0 if departed else 3, len(game.state.stack))

    def test_ordinaldraw_new_crossing(self):
        game, source = self._observer_game(9)
        self._reward(game, source)
        self.resolve_top(game)
        self._order(game)
        change_permanent_counter(game.engine, source, PLUS, -2)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual([DRAW, DRAW, DRAW, CROSSING], [i.context["event"] for i in game.state.stack])
        game.engine._counter_stack_item(game.state.stack[-1].ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(13, source.counters[PLUS])
        self.assertEqual(45, game.state.players["A"].life)


    def _combat(self, game, attacker, blocker):
        from test_as_unblocked_assignment import AsUnblockedAssignmentRuntimeTests
        AsUnblockedAssignmentRuntimeTests.damage(self, game, attacker, blocker)
        game.engine.pump()

    def test_ordinaldraw_strike_lethal(self):
        game, source = self._observer_game(seat="B")
        bear = self.add(game.engine, "Grizzly Bears")
        self._combat(game, bear, source)
        self.assertTrue(game.state.combat.first_strike_step)
        self.assertEqual(("graveyard", 0), (bear.zone, source.marked_damage))
        self.until(game, lambda g: g.state.combat.damage_step_index == 1 or g.state.step == "end_combat")
        self.assertFalse(game.engine._assigns_combat_damage_this_step(source))
        self.assertEqual(0, source.marked_damage)

    def test_ordinaldraw_strike_peer(self):
        game, source = self._observer_game(1)
        defender = self.add(game.engine, OBSERVER, seat="B", ref="peer")
        self._combat(game, source, defender)
        self.assertTrue(game.state.combat.first_strike_step)
        self.assertEqual(("graveyard", 2), (defender.zone, source.marked_damage))
        game, source = self._observer_game(3)
        double = self.add(game.engine, "Fencing Ace", seat="B")
        double.counters[PLUS] = 5
        self._combat(game, source, double)
        self.assertEqual(5, double.marked_damage)
        self.until(game, lambda g: g.state.combat.damage_step_index == 1)
        self.assertTrue(game.engine._assigns_combat_damage_this_step(double))

    def test_ordinaldraw_strike_loss(self):
        game, source = self._observer_game()
        self._blank(game, source)
        self._draw(game)
        self.assertFalse(self._pending(game, DRAW))
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        self._combat(game, source, bear)
        self.assertFalse(game.state.combat.first_strike_step)
        self.assertEqual(("graveyard", "graveyard"), (source.zone, bear.zone))

    def _interrupted_reward(self):
        game, source = self._observer_game(9)
        dredger = self.add(game.engine, "Life from the Loam", zone="graveyard")
        self._reward(game, source)
        decision = self.resolve(game)
        self.assertEqual(("draw.replacement", ["A"]), (decision.kind, list(decision.actors)))
        self.assertEqual(40, game.state.players["A"].life)
        return game, {"action_id": "choose", "choice": dredger.ref}

    def _resume_reward(self, game, command):
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self._order(game)
        self.assertEqual(45, game.state.players["A"].life)
        self.assertEqual([DRAW] * 4, [i.context["event"] for i in game.state.stack])

    def test_ordinaldraw_wrong_principal(self):
        game, command = self._interrupted_reward()
        for actor, attempt in (("B", command), ("A", dict(command, choice="stale"))):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, attempt)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        refs = [row["id"] for row in options]
        self.assertEqual(4, len(refs))
        for forged in (refs[:-1], refs + [refs[0]], refs[:-1] + ["stale"]):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                                                        {"action_id": "order", "triggers": forged})
        self._order(game)
        self.assertEqual(4, len(game.state.stack))

    def test_ordinaldraw_resume(self):
        game, command = self._interrupted_reward()
        resumed = self.replay(game, load=True)
        events = []
        for session in (game, resumed):
            offset = len(session.state.events)
            self._resume_reward(session, command)
            events.append(session.state.events[offset:])
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
        self.assertEqual(*events)
        self.assertEqual(game.state.stack, resumed.state.stack)
        self.replay(resumed, load=True)

    def _rollback(self, boundary, *, privacy=False):
        from quorune import counter_placement
        from quorune.drawing import coordinator
        from quorune.effect_runtime import life_effects
        from quorune.errors import GameRuleError

        game, source = self._observer_game(9)
        private = self.add(game.engine, "Plains", zone="hand", ref="private-before-reward")
        secret = self.add(game.engine, "Plains", zone="library", ref="private-top-of-library")
        secret.known_to.clear()
        secret.revealed_to.clear()
        if boundary == "placement":
            self._draw(game)
            scenario.prepare_checkpoint(self, game)
        else:
            self._reward(game, source)
        hand_count = len(game.state.players["A"].zones["hand"])
        owner, name, stop = {
            "placement": (counter_placement, "finish_counter_placement_commit", 1),
            "draw": (coordinator, "commit_prepared_draw_result", 3),
            "life": (life_effects, "commit_life_change_batch", 1),
        }[boundary]
        original = getattr(owner, name)
        calls = []

        def fault(*args, **kwargs):
            result = original(*args, **kwargs)
            calls.append(boundary)
            if len(calls) == stop:
                player = game.state.players["A"]
                if boundary == "placement":
                    self.assertEqual(10, game.state.cards[source.object_id].counters[PLUS])
                    self.assertEqual(1, len(self._pending(game, CROSSING)))
                else:
                    actual = 3 if boundary == "draw" else 5
                    self.assertEqual(hand_count + actual, len(player.zones["hand"]))
                    self.assertEqual(actual, len(self._pending(game, DRAW)))
                    self.assertEqual(40 if boundary == "draw" else 45, player.life)
                raise GameRuleError("Injected failure after " + boundary)
            return result

        def projections(*, drawn):
            pilot = json.dumps(game.packet("pilot:A", full=True))
            self.assertIn(private.ref, pilot)
            self.assertEqual(drawn, secret.ref in pilot)
            for viewer in ("pilot:B", "spectator"):
                packet = json.dumps(game.packet(viewer, full=True))
                self.assertNotIn(private.ref, packet)
                self.assertNotIn(secret.ref, packet)

        if privacy:
            projections(drawn=False)
        command = {"action_id": "pass"}
        with patch.object(owner, name, new=fault):
            for _ in range(4):
                actor = game.pending_principals()[0]
                before = authoritative_state_hash(game.state)
                record = (list(game.commands), list(game.decisions))
                result = game.act(actor, command)
                if not result.ok:
                    self.assertIn("Injected failure after " + boundary, result.summary)
                    break
            else:
                self.fail("The resolving pass never reached the injected failure")
        self.assertEqual([boundary] * stop, calls)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(record, (game.commands, game.decisions[:-1]))
        self.assertFalse(game.decisions[-1]["accepted"])
        if privacy:
            projections(drawn=False)
        clean = self.replay(game, load=True)
        for trial in (game, clean):
            scenario.accepted_action(self, trial.act, actor, command)
            self._order(trial)
        self.assertEqual(authoritative_state_hash(clean.state), authoritative_state_hash(game.state))
        self.assertEqual(1 if boundary == "placement" else 5, len(game.state.stack))
        if privacy:
            projections(drawn=True)
        self.replay(game, load=True)

    def test_ordinaldraw_rollback_after_placement(self):
        self._rollback("placement")

    def test_ordinaldraw_rollback_after_draw(self):
        self._rollback("draw")

    def test_ordinaldraw_rollback_after_life(self):
        self._rollback("life")

    def test_ordinaldraw_privacy_rollback_replay(self):
        self._rollback("draw", privacy=True)
        game, command = self._interrupted_reward()
        for viewer in ("pilot:B", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True)["decision"])
        self._resume_reward(game, command)
        self.replay(game, load=True)


    def test_ordinaldraw_dependency_withdrawal(self):
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        from quorune.rules.counter_threshold_reset import DRAW_COUNTER_DEPENDENCIES, DRAW_GAIN_DEPENDENCIES

        record = self._observer_record()
        profiles = ("commander_review", "commander_duel", "traditional")
        for profile in profiles:
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for cap in sorted(set(DRAW_COUNTER_DEPENDENCIES + DRAW_GAIN_DEPENDENCIES)):
            row = next(entry for entry in raw["capabilities"] if entry["id"] == cap)
            with patch.dict(row, status="blocked", blockers=["Withheld for source-counter test"]):
                denied = CapabilityRegistry(raw)
                denied.mark_evidence_verified(self.registry.evidence_fingerprint)
                for profile in profiles:
                    with self.subTest(profile=profile, capability=cap):
                        ir = compile_oracle_card(record, capability_registry=denied, capability_profile=profile)
                        self.assertTrue(ir.material_residuals)
                        self.assertTrue(any(cap in blocker for residual in ir.material_residuals
                                            for blocker in residual.blockers))

    def test_ordinaldraw_forged_payload(self):
        from quorune.counter_transition_model import CounterTransitionOccurrence

        programs = self._observer_programs()
        draw, reward = programs[DRAW], programs[CROSSING]
        effect, = draw.effects
        cards, life = reward.effects
        leaves = reward.event_condition["all"]
        for changed in (
            replace(draw, effects=({**effect, "card": "$source"},)),
            replace(draw, effects=({**effect, "amount": True},)),
            replace(draw, event_condition=None),
            replace(reward, effects=(life, cards)),
            replace(reward, effects=({**cards, "count": True}, life)),
            replace(reward, effects=({**cards, "private": 1}, life)),
            replace(reward, effects=(cards, {**life, "delta": 5.0})),
            replace(reward, coverage=["generated_oracle_ir", "triggered_ability"]),
            replace(reward, coverage=[*reward.coverage, "intervening_condition"]),
            replace(reward, event_condition={"all": [*leaves[:-1], {**leaves[-1], "op": "gt"}]}),
            replace(reward, event_condition={"all": [leaves[0], *leaves[2:]]}),
        ):
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)

        game, source = self._observer_game(9)
        trigger = self._reward(game, source)
        facts = {key: trigger.context[key] for key in (
            "card", "card_object_identity", "controller", "owner", "counter", "before", "after",
            "amount", "counter_event_ids", "event_id",
        )}
        CounterTransitionOccurrence(facts)
        for update in ({"event_id": "wrong"}, {"counter_event_ids": ["other"]}, {"amount": True}):
            with self.assertRaises(ValueError):
                CounterTransitionOccurrence({**facts, **update})
        legacy, observer = self._observer_game(9)
        legacy.state.counter_quantity_provenance_version = None
        self._place(legacy, (observer, 1, "A"))
        self.assertEqual(10, observer.counters[PLUS])
        self.assertFalse(self._pending(legacy, CROSSING))

    def test_ordinaldraw_mutation_owner_reached_and_restored(self):
        from quorune import counter_placement_events as events
        from quorune.compiler import counter_threshold_reset as compiler

        card = self._observer_record()

        def compilation():
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertEqual([DRAW, CROSSING], [node.event for node in ir.faces[0].nodes[1:] if node.lowerable])

        def placement():
            game, source = self._observer_game(9)
            self._place(game, (source, 1, "B"))
            self.assertEqual(1, len(self._pending(game, CROSSING)))

        for owner, symbol, witness, disabled in (
            (compiler, "_source_reward", compilation, None),
            (events, "group_counter_transitions", placement, ()),
        ):
            with self.subTest(symbol=symbol):
                with patch.object(owner, symbol, wraps=getattr(owner, symbol)) as live:
                    witness()
                    self.assertGreater(live.call_count, 0)
                with patch.object(owner, symbol, return_value=disabled) as mutant:
                    with self.assertRaises(AssertionError):
                        witness()
                    self.assertGreater(mutant.call_count, 0)
                witness()
