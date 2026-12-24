"""November CR 703.4e–g. Supply trusted private setup, never admit a deck."""

from dataclasses import replace
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

import test_impl244_10 as rides
from test_qualified_zone_event_queries import query_record
from quorune.carddb import PrintingReference
from quorune.rules.attractions import AttractionPrinting
import test_saga_counter_progression as sagas
from quorune.ability_fragment_primitives import INTRINSIC_ABILITIES_REMOVED
from quorune.saga_progression import saga_step_batch as sagas_batch
from quorune.model import CardInstance, GameState, PlayerState, StackItem
from quorune.turn_counter_coordination import (
    MainActionPlan, MainActionSetup, coordinate_turn_counter_step, resume_turn_counter_replacement,
)
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


MAIN = ("precombat_main", "main")


def ride_printing(index, variant="a"):
    # GameState restores only canonical UUID printing identities.
    identity = f"20000000-0000-4000-8000-00000000000{1 if variant == 'a' else 2}"
    oracle = f"oracle-{index}"
    source = identity.encode()
    record = replace(query_record(""), oracle_id=oracle, name=f"Ride {index}",
                     raw={"id": identity, "oracle_id": oracle}, type_line="Artifact — Attraction")
    return AttractionPrinting(
        record, PrintingReference(identity, oracle, sha256(source).hexdigest()), source,
        back="Astrotorium", column="text-right", circled=(1, 2, 3, 4, 5, 6),
        white=frozenset({2 if variant == "a" else 3, 6}), bright=frozenset({2, 3, 6}),
    )


class SupplementTests(unittest.TestCase):
    def table(self, actor="A", count=2):
        fixture = rides.AttractionInstructionTests()
        with patch.object(rides, "printing", new=ride_printing):
            fixture.setUp()
        host = fixture.host
        state = host.state
        state.players["D"] = PlayerState("D", "D", life=0)
        state.turn_order.append("D")
        for oid in fixture.ids["A"][:count]:
            host.move_card(oid, "battlefield", controller="A")
        state.phase, state.step = MAIN
        state.turn_sequence = 3
        state.phase_index = sagas.TURN_STEPS.index(MAIN)
        state.active_player = actor
        state.config.format_name = "archenemy"
        state.config.archenemy_seat = "A"
        schemes = tuple(Card(f"private-scheme-{i}", f"Scheme {i}", Kind.SCHEME, True)
                        for i in range(20))
        variant = VariantSetup.resolve(
            Profile.ARCHENEMY, (Seat("A", schemes), Seat("B"), Seat("C"), Seat("D")),
            51, archenemy="A",
        )
        for i, source in enumerate(reversed(variant.command[0].deck)):
            state.cards[source.uid] = CardInstance(
                source.uid, f"S{i}", f"oracle-s{i}", source.english_name,
                "A", "A", "command", face_down=True,
            )
            state.players["A"].zones["command"].append(source.uid)
        host.main_action_setup = MainActionSetup(state.game_id, variant, fixture.table)

        def dispatch(event, context, *, sources=(), trigger_batch=None):
            host.events.append((event, context, tuple(c.ref for c in sources)))
            if trigger_batch is not None:
                trigger_batch.append(StackItem(event, event, "triggered_ability", actor, event))

        host._dispatch_semantic_event = dispatch
        return host

    def enter(self, host):
        return coordinate_turn_counter_step(host, host.state.active_player, *MAIN, ())

    def test_single_scheme_and_one_seeded_roll_for_two_rides(self):
        host = self.table()
        original = json.dumps(host.state.to_dict())
        other = self.table()
        other.state = GameState.from_dict(json.loads(original))
        for table in (host, other):
            top, second = table.main_action_setup.variant.command[0].deck[:2]
            self.assertNotIn(top.uid, repr(table.main_action_setup))
            with patch("quorune.turn_counter_coordination.saga_step_batch",
                       wraps=sagas_batch) as batch:
                waiting = self.enter(table)
            batch.assert_called_once()
            self.assertEqual(batch.call_args.args[4][0].ref, "scheme.motion")
            self.assertEqual(waiting[0].ref, "scheme.motion")
            self.assertFalse(table.state.cards[top.uid].face_down)
            self.assertTrue(table.state.cards[second.uid].face_down)
            self.assertEqual(table.state.cards[top.uid].revealed_to, list("ABCD"))
            self.assertEqual([row[1] for row in table.logs], ["scheme.motion", "die.roll"])
            self.assertEqual(table.logs[0][2], {
                "source": table.state.cards[top.uid].ref, "player": "A",
                "name": top.english_name, "remaining": 19,
            })
            result = table.logs[1][2]["result"]
            matches = tuple(table.state.cards[c.object_id].ref for c in table.main_action_setup.attractions.copies
                            if table.state.cards[c.object_id].zone == "battlefield"
                            and result in c.printing.lights)
            self.assertEqual([t.ref for t in waiting],
                             ["scheme.motion"] + (["attraction.visited"] if matches else []))
            if matches:
                self.assertCountEqual(table.events[-1][2], matches)
            self.assertEqual(table.state.stack, [])
            for viewer in "ABCD":
                view = table.main_action_setup.variant.view(viewer)
                self.assertNotIn(second.english_name, repr(view))
                self.assertNotIn(second.uid, repr((view, table.logs, table.events)))
            before = table.state.to_dict()
            with self.assertRaisesRegex(ValueError, "Repeated"):
                self.enter(table)
            self.assertEqual(before, table.state.to_dict())
            self.assertEqual(len(table.logs), 2)
        self.assertEqual(other.logs, host.logs)
        self.assertEqual(other.events, host.events)
        self.assertEqual(other.state.to_dict(), host.state.to_dict())

    def test_saved_lore_cursor_never_reveals_twice_or_accepts_different_rides(self):
        host = self.table()
        plan = MainActionPlan("A", 3, host.state.phase_index, host.main_action_setup)
        held = plan.begin(host, (), resume=False)
        self.assertEqual([row[1] for row in host.logs], ["scheme.motion"])
        self.assertEqual([t.ref for t in held], ["scheme.motion"])
        checkpoint = json.dumps(host.state.to_dict())
        restored = tuple(StackItem.from_dict(json.loads(json.dumps(t.to_dict()))) for t in held)
        host.state = GameState.from_dict(json.loads(checkpoint))
        host.state.cards["private-A-0"].controller = "B"
        before = json.dumps(host.state.to_dict(), sort_keys=True)
        with self.assertRaisesRegex(ValueError, "Stale precombat lore cursor"):
            plan.begin(host, restored, resume=True)
        self.assertEqual(before, json.dumps(host.state.to_dict(), sort_keys=True))
        self.assertEqual([row[1] for row in host.logs], ["scheme.motion"])
        host.state = GameState.from_dict(json.loads(checkpoint))
        waiting = plan.begin(host, restored, resume=True)
        self.assertEqual(waiting, list(restored))
        plan.finish(host, waiting)
        self.assertEqual([row[1] for row in host.logs], ["scheme.motion", "die.roll"])
        with self.assertRaisesRegex(ValueError, "Stale precombat lore cursor"):
            plan.begin(host, restored, resume=True)
        with self.assertRaisesRegex(ValueError, "Missing active lore boundary"):
            plan.finish(host, waiting)
        self.assertEqual(len(host.logs), 2)

    def test_final_six_discovers_both_visits_in_one_held_batch(self):
        host = self.table()
        key = f"precombat-visit:3:{host.state.phase_index}:A|0"
        die = rides.FixedDieRollOccurrence("A", key, 6, (6,), (), (6,))
        with patch("quorune.semantic_choices.attraction.roll_adjusted_game_die",
                   return_value=die) as roll:
            waiting = self.enter(host)
        roll.assert_called_once()
        self.assertEqual([t.ref for t in waiting], ["scheme.motion", "attraction.visited"])
        self.assertEqual([row[0] for row in host.events], ["scheme.motion", "attraction.visited"])
        self.assertCountEqual(host.events[-1][2], [
            host.state.cards[f"private-A-{i}"].ref for i in range(2)
        ])

    def test_other_player_or_later_main_does_not_reveal_or_roll(self):
        host = self.table(actor="B")
        self.assertEqual((), self.enter(host))
        self.assertFalse(host.logs)
        self.assertTrue(all(host.state.cards[c.uid].face_down
                            for c in host.main_action_setup.variant.command[0].deck))
        host.state.active_player = "A"
        host.state.phase = "postcombat_main"
        self.assertEqual((), coordinate_turn_counter_step(host, "A", "postcombat_main", "main", ()))
        self.assertFalse(host.logs)

    def test_bad_provenance_or_stale_actor_before_reveal(self):
        for error in ("actor", "deck", "lights", "setup", "face", "profile", "incarnation"):
            with self.subTest(error=error):
                host = self.table()
                if error == "deck":
                    host.state.players["A"].zones["command"].reverse()
                top = host.main_action_setup.variant.command[0].deck[0]
                if error == "face":
                    host.state.cards[top.uid].face_down = False
                if error == "profile":
                    host.state.config.format_name = "ordinary"
                if error == "incarnation":
                    host.state.cards[top.uid].zone_change_counter += 1
                if error == "lights":
                    host.state.cards["private-A-0"].printing = None
                if error == "setup":
                    del host.main_action_setup
                before = json.dumps(host.state.to_dict(), sort_keys=True)
                with self.assertRaises(ValueError):
                    coordinate_turn_counter_step(host, "B" if error == "actor" else "A", *MAIN, ())
                self.assertEqual(before, json.dumps(host.state.to_dict(), sort_keys=True))
                self.assertFalse(host.logs)
                self.assertFalse(host.events)

    def test_no_controlled_ride_next_turn_reveals_next_scheme(self):
        host = self.table(count=0)
        for turn in (3, 4):
            host.state.turn_sequence = turn
            self.enter(host)
        self.assertEqual([row[1] for row in host.logs], ["scheme.motion", "scheme.motion"])
        self.assertEqual([row[2]["source"] for row in host.logs], ["S19", "S18"])
        self.assertEqual([row[2]["remaining"] for row in host.logs], [19, 18])


class LoreBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = sagas.SagaCounterProgressionTests()
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)

    def session(self):
        session = self.fixture.session(703400, players=4)
        engine = session.engine
        card = self.fixture.card(engine, "A", "Urza's Saga")
        engine.move_card(card.object_id, "battlefield", controller="A",
                         log=False, semantic_events=False)
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.state.active_player = "A"
        engine.state.phase_index = sagas.TURN_STEPS.index(MAIN)
        engine.main_action_setup = MainActionSetup(engine.state.game_id)
        return session, card

    def test_current_chapters_only_and_rollback_on_late_failure(self):
        session, saga = self.session()
        engine = session.engine
        other = self.fixture.add_saga(
            engine, seat="B", ref="other", zone="battlefield", oracle_id=saga.oracle_id,
        )
        blank = self.fixture.add_saga(
            engine, seat="A", ref="blank", zone="battlefield", oracle_id=saga.oracle_id,
        )
        read = engine._effective_card_data

        def effective(card, **kwargs):
            data = read(card, **kwargs)
            if getattr(card, "object_id", card) == blank.object_id:
                return {**data, INTRINSIC_ABILITIES_REMOVED: True, "ability_fragments": ()}
            return data

        original = sagas.authoritative_state_hash(engine.state)
        with patch.object(engine, "_effective_card_data", side_effect=effective):
            with patch("quorune.turn_counter_coordination.MainActionPlan.finish",
                       side_effect=RuntimeError("after lore")):
                with self.assertRaisesRegex(RuntimeError, "after lore"), engine.transaction():
                    engine._enter_step()
            self.assertEqual(sagas.authoritative_state_hash(engine.state), original)
            engine._enter_step()
        self.assertEqual(engine.state.cards[saga.object_id].counters["lore"], 2)
        for card in (other, blank):
            self.assertNotIn("lore", engine.state.cards[card.object_id].counters)

    def test_replacement_resumes_lore_once_before_visit(self):
        session, saga = self.session()
        engine = session.engine
        for ref in ("doc-1", "doc-2"):
            self.fixture.add_permanent(
                engine, seat="A", name="Doc Samson, Super Psychiatrist", ref=ref,
            )
        table = rides.AttractionTable(engine.state.game_id, ())
        engine.main_action_setup = MainActionSetup(engine.state.game_id, attractions=table)
        observations = []

        def visit(table, host, item, *, trigger_batch):
            observations.append((item.controller, host.state.cards[saga.object_id].counters["lore"]))

        with patch.object(rides.AttractionTable, "visit_precombat", new=visit):
            engine._enter_step()
            self.assertEqual(observations, [])
            self.assertEqual(saga.counters["lore"], 1)
            projector = sagas.StateProjector(self.fixture.db, engine.state)
            for seat in "BCD":
                self.assertIsNone(projector._decision(f"pilot:{seat}"))
            continuation = engine.state.pending_decision.continuation
            restored = sagas.ReplacementContinuation.from_dict(continuation)
            marker = next(m for m in engine.state.annotations
                          if m.get("kind") == "turn.precombat_actions")
            marker["index"] += 1
            changed = sagas.authoritative_state_hash(engine.state)
            with self.assertRaisesRegex(ValueError, "Stale precombat lore cursor"):
                resume_turn_counter_replacement(engine, restored, "stale", error_type=ValueError)
            self.assertEqual(sagas.authoritative_state_hash(engine.state), changed)
            self.assertEqual(observations, [])
            marker["index"] -= 1
            choice = projector._decision("pilot:A")["ctx"]["options"][0]["id"]
            command = {"action_id": "choose", "choices": {"replacement": choice}}
            before = sagas.authoritative_state_hash(engine.state)
            self.assertFalse(session.act("pilot:B", command).ok)
            self.assertEqual(sagas.authoritative_state_hash(engine.state), before)
            result = session.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(observations, [("A", 4)])
            self.assertFalse(session.act("pilot:A", command).ok)
            self.assertEqual(observations, [("A", 4)])
