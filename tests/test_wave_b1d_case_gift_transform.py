"""Wave B1d tests for Case designations, Gift token delivery, and Transform/Convert rules."""

from contextlib import ExitStack
from copy import deepcopy
from dataclasses import asdict
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from quorune.compiler.case_context_nodes import SolvedChild, case_scope
from quorune.defined_token_faces import (
    DEFINED_TOKEN_ACTIVE_FACE_FIELD,
    DEFINED_TOKEN_FACES_FIELD,
    incubator_definition,
)
from quorune.entry_results import EntryFacePlan
from quorune.gift_card_model import GiftCardPromise, GiftKind
from quorune.model import CardInstance, PlayerState
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics
from quorune.permanent_designations import (
    CaseTrigger,
    PermanentDesignationError,
    case_face_available,
    current_solved,
)
from quorune.permanent_transform import (
    PermanentTransformError,
    PermanentTransformResult,
    _prepared_transform_faces,
    _transform_prohibitions,
    commit_transform_batch,
    physical_entry_plan,
    set_transform_prohibition,
)
from quorune.rules.casting.gift_card_costs import expand_gift_card_costs, validate_gift_commit
from quorune.rules.gift_card_spells import deliver_gift, prepare_gift_card_resolution
from quorune.zone_object_state import reset_card_after_zone_change


class WaveB1dCaseLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.players = {seat: PlayerState(seat, seat, life=20) for seat in "ABCD"}
        self.source = CardInstance("c1", "ref1", "oid1", "Test Case", "B", "B", "battlefield")
        self.pair = "To solve — You have 20 or more life.\nSolved — "

    def test_case_phasing_departure_copy_and_reload(self):
        scopes = [case_scope(self.pair + child.value) for child in SolvedChild]
        pending = scopes[0].end_step(self.source, "B", players=self.players)
        self.assertIsNotNone(pending)
        reloaded = CaseTrigger(**json.loads(json.dumps(asdict(pending))))

        # Second trigger before resolution can still discover, but only the first solves.
        second = scopes[0].end_step(self.source, "B", players=self.players)
        self.assertIsNotNone(second)
        self.assertTrue(reloaded.resolve(self.source, players=self.players))
        self.assertFalse(second.resolve(self.source, players=self.players))
        self.assertTrue(current_solved(self.source))
        self.assertEqual(list(SolvedChild), [s.available_child(self.source) for s in scopes])

        # Phased out: treated as nonexistent now, designation preserved on phase-in.
        self.source.phased_out = True
        self.assertFalse(current_solved(self.source))
        self.assertFalse(case_face_available(self.source))
        self.assertTrue(all(s.available_child(self.source) is None for s in scopes))
        self.source.phased_out = False
        self.assertTrue(current_solved(self.source))
        self.assertEqual(list(SolvedChild), [s.available_child(self.source) for s in scopes])

        # Copy carrying the serialized marker belongs to a different logical object.
        copy = CardInstance.from_dict({**self.source.to_dict(), "object_id": "c2"})
        self.assertFalse(current_solved(copy))
        self.assertTrue(all(s.available_child(copy) is None for s in scopes))
        copy_pending = scopes[0].end_step(copy, "B", players=self.players)
        self.assertIsNotNone(copy_pending)
        self.assertTrue(copy_pending.resolve(copy, players=self.players))
        self.assertTrue(current_solved(copy))

        # Control change preserves solved designation and does not affect original.
        self.source.controller = "D"
        self.assertTrue(current_solved(self.source))
        self.assertEqual(list(SolvedChild), [s.available_child(self.source) for s in scopes])

        # Leaving the battlefield clears the solved designation completely.
        reset_card_after_zone_change(self.source, destination="graveyard", stack_to_battlefield=False)
        self.assertFalse(current_solved(self.source))
        self.assertNotIn("case_solved_incarnation", self.source.annotations)

    def test_case_trigger_rejects_departed_controller_and_bad_identity(self):
        scope = case_scope(self.pair + SolvedChild.TRIGGERED.value)
        pending = scope.end_step(self.source, "B", players=self.players)
        self.players["B"].in_game = False
        self.assertIsNone(scope.end_step(self.source, "B", players=self.players))
        self.assertFalse(pending.resolve(self.source, players=self.players))
        self.assertFalse(current_solved(self.source))
        with self.assertRaises(PermanentDesignationError):
            CaseTrigger("", "B")
        with self.assertRaises(PermanentDesignationError):
            CaseTrigger("c1@0", "")

    def test_case_face_down_resolves_pending_without_exposing_child(self):
        scope = case_scope(self.pair + SolvedChild.STATIC.value)
        pending = scope.end_step(self.source, "B", players=self.players)
        self.source.face_down = True
        self.assertIsNone(scope.end_step(self.source, "B", players=self.players))
        self.assertTrue(pending.resolve(self.source, players=self.players))
        self.assertTrue(current_solved(self.source))
        self.assertIsNone(scope.available_child(self.source))
        self.source.face_down = False
        self.assertEqual(SolvedChild.STATIC, scope.available_child(self.source))

    def test_case_scope_rejects_non_matching_inputs(self):
        self.assertIsNone(case_scope("Solved — " + SolvedChild.STATIC.value))
        self.assertIsNone(case_scope("To solve — You have 20 or more life."))
        self.assertIsNone(case_scope(self.pair + "Draw two cards."))
        self.assertIsNone(case_scope(self.pair + SolvedChild.STATIC.value + "\nExtra line."))


class WaveB1dGiftTokenTests(unittest.TestCase):
    def setUp(self):
        self.host = NS(
            state=NS(players=dict.fromkeys("ABC"), stack=[]),
            active_seats=("A", "B", "C"),
            semantics={},
            semantic_program_is_current_trusted=lambda _p: True,
            _dispatch_semantic_event=Mock(),
        )

    def test_food_treasure_and_octopus_token_definitions(self):
        promise = GiftCardPromise("C")
        food, = deliver_gift(self.host, promise, GiftKind.FOOD)
        self.assertEqual((food["op"], food["controller"], food["quantity"]), ("create_token", "C", 1))
        self.assertEqual(food["name"], "Food Token")
        self.assertEqual(food["characteristics"]["type_line"], "Token Artifact — Food")
        self.assertIn("You gain 3 life", food["characteristics"]["display_text"])
        self.assertNotIn("tapped", food)

        treasure, = deliver_gift(self.host, promise, GiftKind.TREASURE)
        self.assertEqual((treasure["op"], treasure["controller"], treasure["quantity"]), ("create_token", "C", 1))
        self.assertEqual(treasure["name"], "Treasure Token")
        self.assertEqual(treasure["characteristics"]["type_line"], "Token Artifact — Treasure")
        self.assertIn("Add one mana of any color", treasure["characteristics"]["display_text"])
        self.assertNotIn("tapped", treasure)

        octopus, = deliver_gift(self.host, promise, GiftKind.OCTOPUS)
        self.assertEqual((octopus["op"], octopus["controller"], octopus["quantity"]), ("create_token", "C", 1))
        self.assertEqual(octopus["name"], "Octopus Token")
        self.assertNotIn("tapped", octopus)
        octo_traits = octopus["characteristics"]
        self.assertEqual(
            (octo_traits["type_line"], octo_traits["colors"], octo_traits["power"], octo_traits["toughness"]),
            ("Token Creature — Octopus", ["U"], "8", "8"),
        )

    def test_gift_token_delivery_isolation_departure_and_declines(self):
        for kind in (GiftKind.FOOD, GiftKind.TREASURE, GiftKind.OCTOPUS):
            with self.subTest(kind=kind):
                promise = GiftCardPromise("B")
                first, = deliver_gift(self.host, promise, kind)
                snapshot = deepcopy(first)
                first["characteristics"].clear()
                replayed, = deliver_gift(self.host, GiftCardPromise.from_dict(promise.to_dict()), kind)
                self.assertEqual(replayed, snapshot)
                self.assertEqual(deliver_gift(self.host, GiftCardPromise(None), kind), [])
                with patch.object(self.host, "active_seats", ("A", "C")):
                    self.assertEqual(deliver_gift(self.host, promise, kind), [])
                with self.assertRaises(ValueError):
                    deliver_gift(self.host, GiftCardPromise("Z"), kind)
                with self.assertRaises(ValueError):
                    deliver_gift(self.host, NS(active_recipient=lambda _h: "B"), kind)

    def test_unregistered_token_cost_fields_remain_rejected(self):
        for field in ("gift_a_food", "gift_a_treasure", "gift_an_octopus"):
            program = NS(cost_schema={field: {"schema_version": 1}}, provenance={})
            self.host.semantics = {"spell": program}
            item = NS(
                semantic_key="spell", kind="spell", controller="A",
                context={"gift_card_promise": GiftCardPromise("B").to_dict(), "targets_revalidated": True},
            )
            self.host.state.stack = [item]
            self.assertEqual(expand_gift_card_costs(self.host, "A", program, [{"id": "base"}], suppress_source_costs=False), [])
            with self.assertRaises(ValueError):
                validate_gift_commit(self.host, "A", program, {"id": "base+gift:B", "gift_card_promise": GiftCardPromise("B").to_dict()})
            with self.assertRaises(ValueError):
                prepare_gift_card_resolution(self.host, item, [])


class WaveB1dTransformEntryTests(unittest.TestCase):
    def _dfc_record(self, back_type: str, layout: str = "transform"):
        return NS(
            oracle_id="oid-dfc",
            layout=layout,
            faces=(
                {"name": "Front Face", "type_line": "Creature — Human"},
                {"name": "Back Face", "type_line": back_type},
            ),
        )

    def _host(self, record):
        return NS(
            state=NS(day_night="night"),
            card_record=lambda _c: record,
            card_db=NS(by_oracle_id=lambda _oid: record),
            semantics=NS(programs_for_oracle=lambda *a, **kw: ()),
            semantic_program_is_current_trusted=lambda _p: True,
        )

    def test_front_face_spell_entering_transformed_or_converted(self):
        for verb in ("transformed", "converted"):
            for back_type, expected in (
                ("Instant", EntryFacePlan("graveyard")),
                ("Sorcery", EntryFacePlan("graveyard")),
                ("Creature — Wolf", EntryFacePlan("battlefield", "Back Face")),
            ):
                with self.subTest(verb=verb, back_type=back_type):
                    record = self._dfc_record(back_type)
                    host = self._host(record)
                    # Physical DFC spell
                    card = CardInstance("p1", "r1", "oid-dfc", "Front Face", "A", "A", "stack", active_face="Front Face")
                    self.assertEqual(physical_entry_plan(host, card, None, entry_instruction=verb), expected)

                    # Catalog-backed copy of DFC spell
                    copy = CardInstance(
                        "p2", "r2", "oid-dfc", "Front Face", "A", "A", "stack",
                        object_kind="card_copy", active_face="Front Face",
                    )
                    copy.annotations["copy_overrides"] = {"name": "Front Face"}
                    self.assertEqual(physical_entry_plan(host, copy, None, entry_instruction=verb), expected)

                    # Non-stack origin with instant/sorcery reverse stays in origin (CR 712.11)
                    grave = CardInstance("p3", "r3", "oid-dfc", "Front Face", "A", "A", "graveyard", active_face="Front Face")
                    origin_expected = EntryFacePlan(None) if expected.destination == "graveyard" else expected
                    self.assertEqual(physical_entry_plan(host, grave, None, entry_instruction=verb), origin_expected)

    def test_defined_transforming_token_copy_entry_instruction(self):
        base = incubator_definition()
        for verb in ("transformed", "converted"):
            for back_type, expected in (
                ("Instant", EntryFacePlan("graveyard")),
                ("Sorcery", EntryFacePlan("graveyard")),
                ("Artifact Creature — Phyrexian", EntryFacePlan("battlefield", "Back Face")),
            ):
                fake_def = NS(
                    front=NS(name="Front Face", type_line="Artifact"),
                    back=NS(name="Back Face", type_line=back_type),
                )
                card = NS(
                    zone="stack",
                    face_down=False,
                    is_token=True,
                    is_spell_copy=True,
                    is_card_copy=False,
                    active_face="Front Face",
                    annotations={"copy_overrides": {
                        DEFINED_TOKEN_FACES_FIELD: base.to_dict(),
                        DEFINED_TOKEN_ACTIVE_FACE_FIELD: "Front Face",
                    }},
                )
                with patch("quorune.defined_token_faces.DefinedTransformingToken.from_dict", return_value=fake_def):
                    self.assertEqual(physical_entry_plan(None, card, None, entry_instruction=verb), expected)

                    # Back-face-up copy is not a front-face-up spell (CR 701.27j / 701.28h).
                    card.annotations["copy_overrides"][DEFINED_TOKEN_ACTIVE_FACE_FIELD] = "Back Face"
                    self.assertEqual(physical_entry_plan(None, card, None, entry_instruction=verb), EntryFacePlan(None))

    def test_entry_instruction_negative_boundaries(self):
        record = self._dfc_record("Instant")
        host = self._host(record)
        back_up = CardInstance("p1", "r1", "oid-dfc", "Front Face", "A", "A", "stack", active_face="Back Face")
        front_up = CardInstance("p2", "r2", "oid-dfc", "Front Face", "A", "A", "stack", active_face="Front Face")
        single = CardInstance("p3", "r3", "oid-single", "Bear", "A", "A", "stack", active_face="Bear")
        single_host = self._host(NS(oracle_id="oid-single", layout="normal", faces=()))
        custom_copy = CardInstance(
            "p4", "r4", "custom-copy:1", "Copy", "A", "A", "stack",
            object_kind="card_copy", active_face="Copy",
        )
        hidden = CardInstance(
            "p5", "r5", "oid-dfc", "Front Face", "A", "A", "stack",
            active_face="Front Face", face_down=True,
            annotations={MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics("morph")},
        )

        with self.assertRaises(PermanentTransformError):
            physical_entry_plan(host, front_up, None, entry_instruction="flipped")
        self.assertEqual(physical_entry_plan(host, back_up, None, entry_instruction="transformed"), EntryFacePlan(None))
        self.assertEqual(physical_entry_plan(host, front_up, "Back Face", entry_instruction="transformed"), EntryFacePlan(None))
        self.assertEqual(physical_entry_plan(single_host, single, None, entry_instruction="converted"), EntryFacePlan(None))
        self.assertEqual(physical_entry_plan(host, custom_copy, None, entry_instruction="transformed"), EntryFacePlan(None))
        self.assertEqual(physical_entry_plan(host, hidden, None, entry_instruction="transformed"), EntryFacePlan("battlefield"))

        # Existing default behavior for incubator copies remains unchanged.
        definition = incubator_definition()
        inc = NS(
            zone="stack", face_down=False, is_token=True, is_spell_copy=False, is_card_copy=False,
            annotations={"copy_overrides": {DEFINED_TOKEN_FACES_FIELD: definition.to_dict()}},
        )
        self.assertEqual(physical_entry_plan(None, inc, definition.back.name), EntryFacePlan("battlefield", definition.back.name))


class WaveB1dTransformRulesTests(unittest.TestCase):
    def _make_card(self):
        return CardInstance("t1", "rt1", "oid-dfc", "Front", "A", "A", "battlefield", active_face="Front")

    def test_prohibition_blocks_both_verbs_stacks_and_survives_reload(self):
        card = self._make_card()
        host = NS(
            state=NS(cards={"t1": card}, transform_timestamp_version=None, day_night=None),
            card_record=lambda _c: NS(oracle_id="oid-dfc", layout="transform", faces=(
                {"name": "Front", "type_line": "Creature"},
                {"name": "Back", "type_line": "Creature"},
            )),
            semantics=NS(programs_for_oracle=lambda *a, **kw: ()),
        )
        set_transform_prohibition(card, effect_id="eff-b", active=True)
        set_transform_prohibition(card, effect_id="eff-a", active=True)
        reloaded = CardInstance.from_dict(card.to_dict())
        host.state.cards = {"t1": reloaded}
        self.assertEqual(_transform_prohibitions(reloaded), ("eff-a", "eff-b"))

        with patch("quorune.day_night._bound_ability_presence", return_value=frozenset()), patch(
            "quorune.day_night._bound_programs", return_value=()
        ), patch("quorune.permanent_transform._other_face", return_value=("Front", "Back")):
            # Both transform and convert (via expected_transform_count) are blocked.
            self.assertIsNone(_prepared_transform_faces(host, reloaded, expected_transform_count=0, day_night_instruction=False))
            set_transform_prohibition(reloaded, effect_id="eff-a", active=False)
            self.assertEqual(_transform_prohibitions(reloaded), ("eff-b",))
            self.assertIsNone(_prepared_transform_faces(host, reloaded, expected_transform_count=0, day_night_instruction=False))
            # Expiry is permitted while phased out.
            reloaded.phased_out = True
            set_transform_prohibition(reloaded, effect_id="eff-b", active=False)
            self.assertEqual(_transform_prohibitions(reloaded), ())
            reloaded.phased_out = False
            self.assertEqual(_prepared_transform_faces(host, reloaded, expected_transform_count=0, day_night_instruction=False), ("Front", "Back"))

    def test_count_guard_rejects_stale_and_non_integer_snapshots(self):
        card = self._make_card()
        card.transform_count = 1
        host = NS(state=NS(cards={"t1": card}, transform_timestamp_version=None, day_night=None))
        with patch("quorune.day_night._bound_ability_presence", return_value=frozenset()), patch(
            "quorune.day_night._bound_programs", return_value=()
        ), patch("quorune.permanent_transform._other_face", return_value=("Back", "Front")):
            self.assertIsNone(_prepared_transform_faces(host, card, expected_transform_count=0, day_night_instruction=False))
            self.assertEqual(_prepared_transform_faces(host, card, expected_transform_count=1, day_night_instruction=False), ("Back", "Front"))
        for bad in (True, -1, 1.0, None):
            with self.assertRaises(PermanentTransformError):
                _prepared_transform_faces(host, card, expected_transform_count=bad, day_night_instruction=False)

    def test_prohibited_card_emits_no_opponent_choice_or_event(self):
        card = self._make_card()
        set_transform_prohibition(card, effect_id="no-flip", active=True)
        events = []
        host = NS(
            state=NS(cards={"t1": card}, transform_timestamp_version=None, day_night=None),
            semantics=NS(programs_for_event=lambda _: (NS(key="k"),)),
            _log=lambda *a, **kw: None,
            _semantic_event_sources=lambda **kw: (),
            _dispatch_semantic_event=lambda *a, **kw: events.append(a),
        )
        with patch("quorune.rules.transform_opponent_designation.opponent_subject") as subject, patch(
            "quorune.day_night._bound_ability_presence", return_value=frozenset()
        ), patch("quorune.day_night._bound_programs", return_value=()):
            results = commit_transform_batch(
                host, (card,), reason="effect", day_night_instruction=False,
                expected_transform_counts={"t1": 0}, trigger_batch=[], conversion=True,
            )
            self.assertEqual(results, ())
            subject.assert_not_called()
            self.assertEqual(events, [])
            self.assertEqual(card.transform_count, 0)

    def test_opponent_designation_precedes_event_for_transform_and_convert(self):
        for conversion in (False, True):
            with self.subTest(conversion=conversion):
                card = self._make_card()
                order = []
                host = NS(
                    state=NS(cards={"t1": card}, transform_timestamp_version=None, day_night=None),
                    semantics=NS(programs_for_event=lambda _: (NS(key="k", active_zone="graveyard", provenance={}),)),
                    _log=lambda *a, **kw: None,
                    _semantic_event_sources=lambda **kw: (),
                    _dispatch_semantic_event=lambda *a, **kw: order.append("event"),
                )
                result = PermanentTransformResult("t1", "rt1", card.logical_object_id, "Front", "Back", 1, "A")
                with ExitStack() as stack:
                    stack.enter_context(patch("quorune.permanent_transform._prepared_transform_faces", return_value=("Front", "Back")))
                    stack.enter_context(patch("quorune.permanent_transform._commit_transform_faces", return_value=result))
                    stack.enter_context(patch("quorune.rules.transform_opponent_designation.opponent_subject", return_value="subj"))
                    stack.enter_context(patch("quorune.transform_timestamp_order.select_transform_timestamp_cards", return_value=()))
                    stack.enter_context(patch("quorune.transform_timestamp_order.selected_transform_opponents", return_value={"t1": ("subj", "B")}))
                    stack.enter_context(patch(
                        "quorune.rules.transform_opponent_designation.commit_opponent_designation",
                        side_effect=lambda *a: order.append("commit"),
                    ))
                    stack.enter_context(patch(
                        "quorune.characteristic_read_frames.invalidate_characteristic_reads",
                        side_effect=lambda *a: order.append("invalidate"),
                    ))
                    stack.enter_context(patch("quorune.soulbond_state.reconcile_soulbond_pairs"))
                    commit_transform_batch(
                        host, (card,), reason="resolve", day_night_instruction=False,
                        expected_transform_counts={"t1": 0}, trigger_batch=[], conversion=conversion,
                    )
                self.assertEqual(order, ["commit", "invalidate", "event"])
