from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from common import change_permanent_counter
import test_intrinsic_entry_counters as fixtures
from quorune.compiler.card_form_rules import compile_intrinsic_entry_counter_forms
from quorune.engine import GameRuleError
from quorune.entry_counter_model import intrinsic_entry_counters
from quorune.model import StackItem
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.semantic_runtime.entry_copy import _copied_entry_effects
from engine_advance_support import reset_session_checkpoint_and_logs


class PrintedEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = fixtures.IntrinsicEntryCounterTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.cards = fixture()

    @contextmanager
    def _printed_records(self, engine):
        # Back synthetic Planeswalker/Battle cards with their own printed records
        # so CR 400.7 resetting copy_overrides does not revert them to Island.
        records = {}
        orig_record = engine.card_record
        orig_lookup = engine.card_db.by_oracle_id

        def register(card, record):
            records[record.oracle_id] = record
            card.oracle_id = record.oracle_id
            card.annotations.pop("copy_overrides", None)

        def card_record(value):
            oid = value.oracle_id if hasattr(value, "oracle_id") else engine.state.cards[value].oracle_id
            return records[oid] if oid in records else orig_record(value)

        def by_oracle_id(oracle_id):
            return records[oracle_id] if oracle_id in records else orig_lookup(oracle_id)

        with (
            patch.object(engine, "card_record", side_effect=card_record),
            patch.object(engine.card_db, "by_oracle_id", side_effect=by_oracle_id),
        ):
            yield register

    @contextmanager
    def _printed_record(self, engine, card, record):
        with self._printed_records(engine) as register:
            register(card, record)
            yield

    def _check_form(self, zone, type_line, field, number, rule):
        engine = self.cards.session(209100 + number, players=4).engine
        face = {"type_line": type_line, field: str(number)}
        record = self.cards.card_form_record(**face)
        compilation = compile_intrinsic_entry_counter_forms(record, compiled_face_ids=("front",))
        self.assertEqual((), compilation.residuals)
        node, = compilation.nodes
        counter = node.entry_counter
        self.assertEqual((field, number, rule), (counter.counter_name, counter.amount, counter.rule_id))

        card = self.cards.add_entry_card(engine, seat="A", ref=f"printed-{field}", zone=zone, **face)
        with self._printed_record(engine, card, record):
            self.assertEqual(zone, card.zone)
            self.assertEqual(str(number), engine._effective_card_data(card)[field])
            self.assertNotIn(field, card.counters)
            options = {"controller": "A", "semantic_events": False}
            if field == "defense":
                before = authoritative_state_hash(engine.state)
                with self.assertRaises(GameRuleError):
                    engine.move_card(card.object_id, "battlefield", battle_protector="A", **options)
                self.assertEqual(before, authoritative_state_hash(engine.state))
                options["battle_protector"] = "C"
            engine.move_card(card.object_id, "battlefield", **options)
            self.assertEqual("battlefield", card.zone)
            self.assertEqual({field: number}, card.counters)
            if field == "defense":
                self.assertEqual("C", card.battle_protector)
            change_permanent_counter(engine, card, field, -2)
            self.assertEqual(number - 2, card.counters[field])
            if field == "defense":
                self.assertEqual(str(number - 2), engine._effective_card_data(card)[field])

    def test_hand_loyalty_to_entry(self):
        self._check_form("hand", "Planeswalker — Test", "loyalty", 4, "306.5b")

    def test_exile_defense_to_entry_with_rollback(self):
        self._check_form("exile", "Battle — Siege", "defense", 6, "310.4b")

    def test_wrong_card_types_do_not_seed_counters(self):
        engine = self.cards.session(209199).engine
        card = self.cards.add_entry_card(
            engine, seat="A", ref="wrong-kind", type_line="Artifact", loyalty="4", defense="6",
        )
        engine.move_card(card.object_id, "battlefield", controller="A", semantic_events=False)
        self.assertEqual("battlefield", card.zone)
        self.assertNotIn("loyalty", card.counters)
        self.assertNotIn("defense", card.counters)

    def test_repeated_type_and_equal_amounts_keep_distinct_origins(self):
        result = intrinsic_entry_counters(
            {"loyalty": "4", "defense": "4"},
            card_types=("Battle", "Planeswalker", "battle", "PLANESWALKER"),
        )
        self.assertEqual(
            [("loyalty", 4, "306.5b"), ("defense", 4, "310.4b")],
            [(c.counter_name, c.amount, c.rule_id) for c in result],
        )

    def test_recordless_copied_face_uses_printed_value_once(self):
        engine = self.cards.session(210145).engine
        subject = SimpleNamespace(object_ref="entrant", destination_controller="A")
        for kind, field, number in (("Planeswalker", "loyalty", 4), ("Battle", "defense", 6)):
            with self.subTest(kind=kind):
                ref, = engine.create_token(
                    "B", name=f"Test {kind}",
                    characteristics={"type_line": f"Token {kind}", field: str(number)},
                )
                target = next(card for card in engine.state.cards.values() if card.ref == ref)
                self.assertIsNone(engine.card_record(target))
                change_permanent_counter(engine, target, field, 1 - number)
                face = dict(engine._copyable_characteristics(target))
                self.assertEqual(str(number), face[field])

                def bind():
                    return _copied_entry_effects(
                        engine, subject, None, target, face,
                        form_key="selected", simultaneous_departures=(),
                    )

                effect, = bind()
                self.assertEqual((effect,), bind())
                self.assertEqual({"eq": "selected"}, effect.conditions["entry_copy_form"])
                op, = effect.operations
                self.assertEqual((field, number, "A"), (op.counter_name, op.amount, op.placing_player))
                self.assertEqual({field: 1}, target.counters)
                face["type_line"] = "Token Artifact"
                self.assertEqual((), bind())

    def test_four_player_choice_replays_with_one_seed_per_order(self):
        totals = []
        for index in (0, 1):
            session = self.cards.session(209189, players=4)
            engine = session.engine
            self.cards.stage_competing_sources(engine, seat="A")
            walker = self.cards.add_entry_card(
                engine, seat="A", ref="printed-stack", zone="stack",
                type_line="Planeswalker — Test", loyalty="4",
            )
            self.assertEqual("4", engine._effective_card_data(walker)["loyalty"])
            item = StackItem(
                stack_id="printed-stack-id", ref="S-printed-stack", kind="spell",
                controller="A", label="Printed walker", card_object_id=walker.object_id,
                default_destination="battlefield", visibility=list(engine.seats),
            )
            engine.state.stack.append(item)
            engine._continue_resolution(
                stack_ref=item.ref, effects=[], destination=None, note="printed loyalty",
            )
            self.assertEqual("replacement.order", engine.state.pending_decision.kind)
            self.assertNotIn("loyalty", walker.counters)
            projection = StateProjector(self.cards.db, engine.state)
            for other in ("B", "C", "D"):
                self.assertIsNone(projection._decision(f"pilot:{other}"))
            decision = projection._decision("pilot:A")
            self.assertNotIn(walker.object_id, json.dumps(decision))
            self.assertNotIn("replacement_batch", json.dumps(decision))
            choices = decision["ctx"]["options"]
            self.assertEqual(2, len(choices))
            reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
            result = session.act("pilot:A", {
                "action_id": "choose", "choices": {"replacement": choices[index]["id"]},
            })
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("battlefield", walker.zone)
            totals.append(walker.counters["loyalty"])
            with tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary) / "printed-order"
                session.save(path)
                replay = replay_record(path, self.cards.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])
        self.assertCountEqual([9, 10], totals)

    def test_clone_of_depleted_creature_walker_uses_starting_loyalty(self):
        import test_entry_copy_values as copies

        fixture = copies.EntryCopyValueRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        runtime = fixture()
        session = runtime.session(209707)
        engine = session.engine
        ref, = engine.create_token(
            "B", name="Test walker", characteristics={
                "type_line": "Token Creature Planeswalker", "loyalty": "4",
                "power": "2", "toughness": "2",
            },
        )
        donor = next(card for card in session.state.cards.values() if card.ref == ref)
        self.assertIsNone(engine.card_record(donor))
        change_permanent_counter(engine, donor, "loyalty", -3)
        source = runtime.add(engine, "Clone", zone="hand", ref="printed-clone")
        runtime.assert_closed(session, source)
        runtime.prepare(session, mana={"U": 4, "C": 4})
        runtime.checkpoint(session)
        runtime.cast(session, "A", source)
        session = runtime.choose_copy(session, donor)
        clone = session.state.cards[source.object_id]
        self.assertEqual("battlefield", clone.zone)
        self.assertEqual(4, clone.counters["loyalty"])
        self.assertEqual(1, session.state.cards[donor.object_id].counters["loyalty"])
        runtime.replay(session, load=True)

    def test_doubling_applies_once_without_altering_printed_values(self):
        engine = self.cards.session(210149, players=4).engine
        self.cards.add_permanent(engine, seat="A", name="Doubling Season", ref="double-entry")
        with self._printed_records(engine) as register:
            for kind, field, number, zone in (
                ("Planeswalker — Test", "loyalty", 4, "hand"),
                ("Battle — Siege", "defense", 6, "exile"),
            ):
                with self.subTest(field=field):
                    record = self.cards.card_form_record(type_line=kind, **{field: str(number)})
                    card = self.cards.add_entry_card(
                        engine, seat="A", ref=f"doubled-{field}", zone=zone,
                        type_line=kind, **{field: str(number)},
                    )
                    register(card, record)
                    self.assertEqual(str(number), engine._effective_card_data(card)[field])
                    options = {"battle_protector": "D"} if field == "defense" else {}
                    engine.move_card(
                        card.object_id, "battlefield", controller="A", semantic_events=False, **options,
                    )
                    self.assertEqual({field: number * 2}, card.counters)
                    self.assertEqual(str(number), engine._copyable_characteristics(card)[field])
