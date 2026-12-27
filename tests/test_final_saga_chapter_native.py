import native_database_fixture as native_fixture
from copy import deepcopy
from itertools import permutations
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import assert_fixture_replays, keep_all
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.saga_lifecycle import FINAL_SAGA_CHAPTER_RESOLVED_EVENT
from quorune.session import CommanderSession
from native_database_fixture import native_database_teardown


class FinalSagaChapterNativeTests(unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='test.sqlite3',
        sources=('bound-effect-program-cards.json', 'final-saga-chapter-pinned-cards.json',
                 'ordinary-saga-chapter-programs.json', 'counter-prohibition-cards.json'),
    )

    tearDownClass = native_database_teardown()

    def start(self, seats="AB"):
        deck = DeckDefinition("Final chapter native witness", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])
        session = CommanderSession.create(
            self.db, {seat: deepcopy(deck) for seat in seats}, first_player="A", seed=714608,
            config=GameConfig(seed=714608, auto_pass_empty_priority=False),
        )
        keep_all(session)
        self.session = session
        self.engine = session.engine
        self.engine.permissions.invalidate_current()
        self.engine.state.pending_decision = None
        self.engine.state.priority_player = None
        self.engine.state.priority_passes = []
        self.engine.state.started = True
        self.engine.state.active_player = "A"
        self.engine.state.phase = "precombat_main"
        self.engine.state.step = "main"
        self.engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        return session

    def add(self, name, ref, seat="A", zone="battlefield"):
        record = self.db.lookup(name, fuzzy=False)
        register_generated_programs(
            self.db, self.engine.semantics, (record,),
            capability_registry=self.registry, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        visible = list(self.engine.seats) if zone != "library" else []
        card = CardInstance(
            object_id=f"final-chapter:{ref}", ref=ref, oracle_id=record.oracle_id,
            printed_name=record.name, owner=seat, controller=seat, zone=zone,
            zone_timestamp=self.engine._next_zone_timestamp(), known_to=visible, revealed_to=visible,
        )
        self.engine.state.cards[card.object_id] = card
        self.engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def build_chapter(self, saga, previous):
        from quorune.saga_progression import dispatch_saga_chapters
        from quorune.trigger_processing import enqueue_trigger_batch

        saga.counters["lore"] = previous + 1
        batch = []
        dispatch_saga_chapters(self.engine, saga, previous_lore=previous, trigger_batch=batch)
        self.assertEqual(len(batch), 1)
        enqueue_trigger_batch(self.engine, batch)
        return batch[0]

    def priority(self):
        self.engine._grant_priority("A")
        self.engine.pump()

    def pass_priority(self):
        principal, = self.session.pending_principals()
        result = self.session.act(principal, {"action_id": "pass"})
        self.assertTrue(result.ok, result.summary)

    def pass_until_gone(self, ref):
        for _ in range(12):
            if not any(item.ref == ref for item in self.engine.state.stack):
                return
            self.pass_priority()
        self.fail(f"{ref} did not resolve")

    def observe(self):
        return [item for item in self.engine.state.stack
                if item.context.get("event") == FINAL_SAGA_CHAPTER_RESOLVED_EVENT]

    def replay(self):
        assert_fixture_replays(self, self.session, self.db, "final-saga-chapter-record")

    def ordinary(self, seat="A", zone="battlefield"):
        # Exercise the native progression owner independently of grant registration.
        return self.add("Ordinary Saga Chapter Fixture", "ordinary-" + seat, seat=seat, zone=zone)

    def crossed(self, saga, before, after):
        from quorune.saga_progression import dispatch_saga_chapters

        saga.counters["lore"] = after
        batch = []
        dispatch_saga_chapters(self.engine, saga, previous_lore=before, trigger_batch=batch)
        return batch

    def order_chapters(self, batch):
        from quorune.trigger_processing import enqueue_trigger_batch

        enqueue_trigger_batch(self.engine, batch)
        self.priority()
        self.assertEqual("trigger.order", self.session.state.pending_decision.kind)
        decision = self.session.packet("pilot:A", full=True)["decision"]
        return [row["id"] for row in decision["ctx"]["triggers"]]

    def submit_order(self, refs, principal="pilot:A"):
        result = self.session.act(principal, {"action_id": "order", "triggers": list(refs)})
        self.assertTrue(result.ok, result.summary)

    def test_sagacohort_entry_and_precombat_lore(self):
        from quorune.saga_progression import advance_active_player_sagas

        self.start()
        other = self.ordinary("B")
        saga = self.ordinary(zone="hand")
        self.engine.move_card(saga.object_id, "battlefield", controller="A", semantic_events=True)
        self.assertEqual(1, saga.counters["lore"])
        self.assertFalse(self.engine.state.stack)
        entry, = self.engine.state.pending_trigger_batches[-1].items
        self.assertEqual("saga.chapter.1", entry.normalized_event_id)
        self.priority()
        self.pass_until_gone(entry.ref)
        batch = []
        advance_active_player_sagas(self.engine, "A", trigger_batch=batch)
        self.assertEqual(2, saga.counters["lore"])
        self.assertNotIn("lore", other.counters)
        self.assertEqual(["saga.chapter.2"], [self.engine.semantics.get(item.semantic_key).event for item in batch])

    def test_sagacohort_skipped_and_extra_phases(self):
        from quorune.saga_progression import saga_step_batch

        self.start()
        saga = self.ordinary()
        for phase, step in (("beginning", "draw"), ("combat", "begin_combat"),
                            ("postcombat_main", "main"), ("postcombat_main", "main")):
            self.assertFalse(saga_step_batch(self.engine, "A", phase, step, ()))
        self.assertNotIn("lore", saga.counters)
        self.assertEqual(1, len(saga_step_batch(self.engine, "A", "precombat_main", "main", ())))
        self.assertEqual(1, saga.counters["lore"])

    def test_sagacohort_prevented_lore(self):
        from quorune.saga_progression import advance_active_player_sagas

        self.start()
        self.add("Solemnity", "prohibition", seat="B")
        saga = self.ordinary(zone="hand")
        self.engine.move_card(saga.object_id, "battlefield", controller="A", semantic_events=True)
        advance_active_player_sagas(self.engine, "A")
        self.assertEqual(0, saga.counters.get("lore", 0))
        self.assertFalse(self.engine.state.pending_trigger_batches)

    def test_sagacohort_threshold_jump_and_retrigger(self):
        self.start()
        saga = self.ordinary()
        batch = self.crossed(saga, 0, 3)
        self.assertEqual(["saga.chapter.1", "saga.chapter.2", "saga.chapter.3"],
                         [self.engine.semantics.get(item.semantic_key).event for item in batch])
        self.assertEqual(3, len({item.semantic_key for item in batch}))
        self.assertFalse(self.crossed(saga, 3, 4))
        saga.counters["lore"] = 1
        self.assertFalse(self.engine.state.stack)
        second, = self.crossed(saga, 1, 2)
        self.assertEqual(batch[1].semantic_key, second.semantic_key)
        self.assertNotEqual(batch[1].ref, second.ref)

    def test_sagacohort_order_permutations_and_priority(self):
        for order in permutations(range(3)):
            with self.subTest(order=order):
                self.start()
                saga = self.ordinary()
                refs = self.order_chapters(self.crossed(saga, 0, 3))
                requested = [refs[i] for i in order]
                self.submit_order(requested)
                self.assertEqual(requested, [item.ref for item in self.engine.state.stack])
                for remaining, ref in enumerate(reversed(requested)):
                    self.assertEqual("priority", self.engine.state.pending_decision.kind)
                    self.assertEqual("battlefield", saga.zone)
                    self.pass_until_gone(ref)
                    self.assertEqual(2 - remaining, len(self.engine.state.stack))
                self.assertEqual("graveyard", saga.zone)

    def test_sagacohort_apnap_and_duplicate_orders(self):
        self.start("ABC")
        batch = self.crossed(self.ordinary("B"), 0, 2) + self.crossed(self.ordinary(), 0, 2)
        refs = self.order_chapters(batch)
        self.assertEqual(["A", "B"], [row.controller for row in self.engine.state.pending_trigger_batches[0].groups])
        before = authoritative_state_hash(self.session.state)
        for principal, order in (("pilot:B", refs), ("pilot:A", refs[:1] * 2), ("pilot:A", [refs[0], "stale"])):
            self.assertFalse(self.session.act(principal, {"action_id": "order", "triggers": order}).ok)
            self.assertEqual(before, authoritative_state_hash(self.session.state))
        self.submit_order(refs)
        decision = self.session.packet("pilot:B", full=True)["decision"]
        self.submit_order([row["id"] for row in decision["ctx"]["triggers"]], "pilot:B")
        self.assertEqual(["A", "A", "B", "B"], [item.controller for item in self.engine.state.stack])

    def test_sagacohort_restored_order_and_replay(self):
        self.start()
        refs = self.order_chapters(self.crossed(self.ordinary(), 0, 3))
        self.assertIsNone(self.session.packet("spectator", full=True)["decision"])
        self.assertIsNone(self.session.packet("pilot:B", full=True)["decision"])
        self.session.initial_checkpoint = checkpoint_envelope(self.session.state)
        self.session.commands.clear()
        self.session.decisions.clear()
        self.submit_order(refs[::-1])
        for ref in refs:
            self.pass_until_gone(ref)
        self.replay()

    def test_sagacohort_final_sacrifice_and_counters(self):
        for countered in (True, False):
            with self.subTest(countered=countered):
                self.start()
                saga = self.ordinary()
                final = self.build_chapter(saga, 2)
                self.priority()
                self.assertEqual("battlefield", saga.zone)
                if countered:
                    self.engine._counter_stack_item(final.ref, as_rule=True)
                else:
                    self.pass_until_gone(final.ref)
                self.engine._stabilize()
                self.assertEqual("graveyard", saga.zone)
                self.assertEqual(1, sum(e.code == "state.saga_sacrificed" for e in self.session.state.events))

    def test_sagacohort_final_pending_chapters_and_lore(self):
        self.start()
        saga = self.ordinary()
        refs = self.order_chapters(self.crossed(saga, 0, 3))
        self.submit_order(refs)
        self.pass_until_gone(refs[-1])
        self.assertEqual("battlefield", saga.zone)
        saga.counters["lore"] = 2
        self.pass_until_gone(refs[1])
        self.pass_until_gone(refs[0])
        self.assertEqual("battlefield", saga.zone)
        self.assertFalse(self.engine.state.stack)

    def test_sagacohort_source_departure_and_control(self):
        for departed in (True, False):
            with self.subTest(departed=departed):
                self.start()
                saga = self.ordinary()
                first = self.build_chapter(saga, 0)
                self.priority()
                a, b = (self.engine.state.players[seat] for seat in "AB")
                if departed:
                    self.engine.move_card(saga.object_id, "graveyard", reason="Depart before resolution")
                else:
                    a.zones["battlefield"].remove(saga.object_id)
                    b.zones["battlefield"].append(saga.object_id)
                    saga.controller = "B"
                before = a.life, b.life
                self.pass_until_gone(first.ref)
                self.assertEqual((before[0] + 2, before[1]), (a.life, b.life))

    def test_sagacohort_counter_then_keywords_one_cohort(self):
        from test_saga_chapter_grants import commit_cohort

        self.start()
        first = self.add("Generic Bound Body", "one")
        second = self.add("Generic Bound Body", "two")
        other = self.add("Generic Bound Body", "other", seat="B")
        first.counters["charge"] = 3
        self.assertCountEqual([first.ref, second.ref], commit_cohort(self.engine))
        for card in (first, second):
            self.assertEqual(1, card.counters["+1/+1"])
            self.assertTrue({"vigilance", "trample", "indestructible"} <= self.engine._combat_keywords(card))
        self.assertEqual(3, first.counters["charge"])
        self.assertFalse(other.counters)
        self.assertNotIn("trample", self.engine._combat_keywords(other))

    def test_sagacohort_final_empty_and_late_creatures(self):
        from test_saga_chapter_grants import commit_cohort

        self.start()
        self.assertEqual((), commit_cohort(self.engine))
        early = self.add("Generic Bound Body", "early")
        self.assertEqual((early.ref,), commit_cohort(self.engine))
        late = self.add("Generic Bound Body", "late")
        self.assertFalse(late.counters)
        self.assertNotIn("indestructible", self.engine._combat_keywords(late))

    def test_sagacohort_copies_and_countered_chapters(self):
        from test_saga_chapter_grants import commit_cohort

        self.start()
        first = self.add("Generic Bound Body", "one")
        other = self.add("Generic Bound Body", "other", seat="B")
        original = self.build_chapter(self.ordinary(), 2)
        self.priority()
        self.assertEqual((other.ref,), commit_cohort(self.engine, actor="B", copy=True))
        self.engine._counter_stack_item(original.ref, as_rule=True)
        self.engine._stabilize()
        self.assertFalse(first.counters)
        self.assertEqual(1, other.counters["+1/+1"])
        self.assertIn("indestructible", self.engine._combat_keywords(other))

    def test_tom_bombadil_final_chapter_reveals_first_saga_once_and_replays(self):
        self.start()
        tom = self.add("Tom Bombadil", "native-tom")
        source = self.add("Final Chapter Test Saga", "native-source")
        suffix = self.add("Generic Bound Plains", "native-private-suffix", zone="library")
        next_saga = self.add("Final Chapter Short Saga", "native-first-saga", zone="library")
        revealed = self.add("Generic Bound Plains", "native-revealed-prefix", zone="library")
        chapter = self.build_chapter(source, 1)
        self.priority()
        self.session.initial_checkpoint = checkpoint_envelope(self.session.state)
        self.session.commands.clear()
        self.session.decisions.clear()
        self.pass_until_gone(chapter.ref)
        first, = self.observe()
        self.assertEqual(first.source_object_id, tom.object_id)
        self.assertEqual(source.zone, "graveyard")
        self.pass_until_gone(first.ref)
        self.assertEqual(next_saga.zone, "battlefield")
        self.assertEqual(self.engine.state.players["A"].zones["library"][0], revealed.object_id)
        self.assertFalse("B" in suffix.known_to, "Uninspected suffix must remain private")
        short_chapter, = self.engine.state.stack
        self.pass_until_gone(short_chapter.ref)
        self.assertEqual([], self.observe())
        self.assertEqual(next_saga.zone, "graveyard")
        self.replay()

    def test_earlier_countered_or_departed_chapter_does_not_trigger(self):
        for scenario in ("earlier", "countered", "departed"):
            with self.subTest(scenario=scenario):
                self.start()
                self.add("Tom Bombadil", "native-tom")
                saga = self.add("Final Chapter Test Saga", "native-saga")
                chapter = self.build_chapter(saga, 0 if scenario == "earlier" else 1)
                self.priority()
                if scenario == "countered":
                    self.engine._counter_stack_item(chapter.ref, as_rule=True)
                    self.engine._stabilize()
                else:
                    if scenario == "departed":
                        self.engine.move_card(saga.object_id, "graveyard", reason="Fixture departure")
                    self.pass_until_gone(chapter.ref)
                self.assertEqual([], self.observe())

    def test_current_saga_controller_is_distinct_from_chapter_controller(self):
        self.start("ABCD")
        self.add("Tom Bombadil", "native-other-tom")
        tom = self.add("Tom Bombadil", "native-tom", seat="C")
        saga = self.add("Final Chapter Test Saga", "native-saga")
        chapter = self.build_chapter(saga, 1)
        self.assertEqual(chapter.controller, "A")
        self.engine.state.players["A"].zones["battlefield"].remove(saga.object_id)
        self.engine.state.players["C"].zones["battlefield"].append(saga.object_id)
        saga.controller = "C"
        self.priority()
        self.pass_until_gone(chapter.ref)
        trigger, = self.observe()
        self.assertEqual((trigger.controller, trigger.source_object_id), ("C", tom.object_id))

    def test_final_chapter_returned_observer_and_state_actions(self):
        self.start()
        returned = self.add("Tom Bombadil", "native-returned", zone="graveyard")
        saga = self.add("Final Chapter Return Saga", "native-saga")
        chapter = self.build_chapter(saga, 1)
        self.priority()
        pending = self.engine.state.pending_decision
        self.assertEqual(pending.kind, "semantic.target")
        result = self.session.act("pilot:A", {"action_id": "choose", "targets": [returned.ref]})
        self.assertTrue(result.ok, result.summary)
        self.pass_until_gone(chapter.ref)
        first, = self.observe()
        self.assertEqual(first.source_object_id, returned.object_id)
        self.assertEqual(saga.zone, "graveyard")

    def test_tom_bombadil_counts_only_lore_on_current_controlled_sagas(self):
        self.start()
        tom = self.add("Tom Bombadil", "native-tom")
        first = self.add("Final Chapter Test Saga", "native-saga-first")
        second = self.add("Final Chapter Test Saga", "native-saga-second")
        opposing = self.add("Final Chapter Test Saga", "native-saga-opposing", seat="B")
        tom.counters["lore"] = 20
        opposing.counters["lore"] = 20
        first.counters.update({"lore": 2, "+1/+1": 20})
        second.counters["lore"] = 1
        protected = {"hexproof", "indestructible"}
        def abilities():
            return {value.casefold() for value in self.engine._effective_card_data(tom)["keywords"]}
        self.assertTrue(protected.isdisjoint(abilities()))
        second.counters["lore"] = 2
        self.assertTrue(protected <= abilities())
        second.phased_out = True
        self.assertTrue(protected.isdisjoint(abilities()))

    def test_missing_committed_completion_suppresses_the_observer(self):
        self.start()
        self.add("Tom Bombadil", "native-tom")
        saga = self.add("Final Chapter Test Saga", "native-saga")
        chapter = self.build_chapter(saga, 1)
        self.priority()
        with patch("quorune.saga_progression.dispatch_resolved_final_saga_chapter"):
            self.pass_until_gone(chapter.ref)
        self.assertEqual([], self.observe())
