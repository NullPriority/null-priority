"""Join physical face owners to actual flip, stabilization and entry boundaries."""
from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import test_bound_effect_programs as bound
import test_permanent_composition as fixtures
from quorune.composition_characteristics import composition_copiable_values
from quorune.composition_storage import PermanentCompositionStorage
from quorune.day_night import _designation_after_casts
from quorune.permanent_composition import MergePosition
from quorune.permanent_transform import commit_source_flip, physical_entry_plan
from quorune.state_based_execution import prepare_state_based_pass


class FlipTests(unittest.TestCase):
    def setUp(self):
        root, base, incoming = fixtures.CompositionStorageTests().snapshots()
        self.root = root
        card = incoming.detached_card()
        card.oracle_id = "physical-flip"
        faces = ({"name": "Student", "type_line": "Creature", "keywords": ["Flying"]},
                 {"name": "Teacher", "type_line": "Legendary Creature", "keywords": ["Haste"]})
        incoming = replace(incoming, card_state=card.to_dict(), copiable_values=faces[0])
        root.permanent_composition = PermanentCompositionStorage.single(base).merge(
            incoming, position=MergePosition.BOTTOM, timestamp=7, expected_object=base.identity)
        records = {root.oracle_id: NS(layout="normal"), card.oracle_id: NS(layout="flip", faces=faces)}
        self.host = NS(state=NS(cards={root.object_id: root}), _log=Mock(),
                       card_db=NS(by_oracle_id=records.get),
                       _copyable_characteristics=Mock(side_effect=lambda view: faces[int(view.annotations["flipped"])]))
        self.intent = NS(actor="B", object_id=root.object_id, card_ref=root.ref,
                         incarnation=root.logical_object_id, reason="flip")
        for name in ("characteristic_read_frames.invalidate_characteristic_reads",
                     "soulbond_state.reconcile_soulbond_pairs"):
            self.enterContext(patch("quorune." + name))

    def test_buried_flip(self):
        root = self.root
        before = root.permanent_composition
        self.assertEqual(["Flying"], composition_copiable_values(before)["keywords"])
        self.assertEqual(root.ref, commit_source_flip(self.host, self.intent))
        after = PermanentCompositionStorage.from_dict(root.permanent_composition.to_dict())
        self.assertEqual(before.parts[0], after.parts[0])
        self.assertEqual("stack", after.parts[1].card_state["zone"])
        self.assertEqual(["Haste"], composition_copiable_values(after)["keywords"])
        self.assertIsNone(commit_source_flip(self.host, self.intent))
        self.host._log.assert_called_once()
        self.intent.incarnation = "PART@1"
        root.annotations.pop("flipped")
        self.assertIsNone(commit_source_flip(self.host, self.intent))
        self.host._copyable_characteristics.assert_called_once()

    def test_projection_failure(self):
        before = self.root.to_dict()
        self.host._copyable_characteristics.side_effect = ValueError("bad component")
        with self.assertRaisesRegex(ValueError, "bad component"):
            commit_source_flip(self.host, self.intent)
        self.assertEqual(before, self.root.to_dict())
        self.host._log.assert_not_called()


class BoundaryTests(unittest.TestCase):
    def test_previous_team(self):
        for current, counts, expected in (
            ("day", {}, "night"), ("day", {"B": 1}, "day"),
            ("night", {"A": 1, "B": 1}, "night"), ("night", {"B": 2}, "day"),
        ):
            self.assertEqual(expected, _designation_after_casts(
                current, previous_active_player="A", previous_active_players=("A", "B"),
                cast_counts={"C": 4, **counts}))

    def test_closure273_join_transform_BoundaryTests_entry(self):
        card = fixtures.CompositionSnapshotTests().card(zone="stack", face_down=False, active_face="Front")
        for line, expected in (("Instant", "graveyard"), ("Sorcery", "graveyard"), ("Creature", "battlefield")):
            record = NS(layout="modal_dfc", faces=({"name": "Front", "type_line": "Creature"},
                                                   {"name": "Back", "type_line": line}))
            host = NS(state=NS(day_night="day"), card_record=lambda _: record)
            self.assertEqual(expected, physical_entry_plan(host, card, "Back").destination)
            self.assertEqual(("stack", "Front"), (card.zone, card.active_face))

    def test_zone_transitions_forward_entry_instruction(self):
        from quorune.entry_results import EntryFacePlan
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        card = fixtures.CompositionSnapshotTests().card(zone="stack", face_down=False, active_face="Front")
        state = NS(cards={card.object_id: card}, players={"A": NS(zones={"library": []})})
        owner = ZoneTransitionOwner(NS(state=state, active_seats=("A", "B")))
        owner._command_bound = lambda *_: False
        owner._departed_token_cannot_move = lambda *_: False

        with self.assertRaisesRegex(GameRuleError, "transformed or converted"):
            owner.move_card(card.object_id, "battlefield", entry_instruction="invalid")
        with self.assertRaisesRegex(GameRuleError, "Simultaneous entry options changed"):
            owner.move_cards_simultaneously(
                ((card.object_id, "battlefield"),), reason="test",
                entry_instructions={"missing": "transformed"},
            )
        with self.assertRaisesRegex(GameRuleError, "Simultaneous entry options changed"):
            owner.move_cards_simultaneously(
                ((card.object_id, "battlefield"),), reason="test",
                entry_instructions={card.object_id: "invalid"},
            )
        with self.assertRaisesRegex(GameRuleError, "Simultaneous entry options changed"):
            owner.move_cards_simultaneously(
                ((card.object_id, "graveyard"),), reason="test",
                entry_instructions={card.object_id: "transformed"},
            )

        for instruction in ("transformed", "converted"):
            with patch("quorune.zone_transitions.physical_entry_plan",
                       return_value=EntryFacePlan(None)) as mocked:
                result = owner._prepare_move(
                    card, "battlefield", controller="A", tapped=None, entry_pay_life=False,
                    enter_face=None, entry_instruction=instruction, battle_protector=None,
                    aura_target_ref=None, resolving_as_aura_spell=False, aura_enchant_spec=None,
                    position="top", reason="test", log=False, replacement_selections=(),
                    prepared_replacement=None, transition_kind=None,
                )
                self.assertIs(result, card)
                mocked.assert_called_once_with(
                    owner.host, card, None, entry_instruction=instruction,
                )

        # Simultaneous batch forwards entry_instructions to physical_entry_plan and
        # routes CR 701.27j / 701.28h nonpermanent reverse faces without mutating input.
        owner.host.state = owner.state
        owner._entry_controller = lambda c, d, ctrl, put: ctrl or "A"
        owner.host._type_parts = lambda line: (set(line.casefold().split()), set(), set())
        with (patch("quorune.zone_transitions.physical_entry_plan",
                    return_value=EntryFacePlan(None)) as mocked,
              patch("quorune.semantic_runtime.zone_replacement_inputs.validated_zone_change_snapshot_inputs"),
              patch("quorune.zone_transitions.normalized_transition_kind_map", return_value={})):
            moved = owner.move_cards_simultaneously(
                ((card.object_id, "battlefield"),), reason="test",
                entry_instructions={card.object_id: "converted"},
            )
            self.assertEqual([], moved)
            mocked.assert_called_once_with(
                owner.host, card, None, entry_instruction="converted",
            )

    def test_engine_move_card_forwards_entry_instruction(self):
        from quorune.engine import CommanderEngine

        sentinel = object()
        engine = CommanderEngine.__new__(CommanderEngine)
        with patch("quorune.engine.ZoneTransitionOwner") as owner_cls:
            owner_cls.return_value.move_card.return_value = sentinel
            result = engine.move_card(
                "obj1", "battlefield", entry_instruction="transformed",
            )
            self.assertIs(result, sentinel)
            self.assertEqual(
                "transformed",
                owner_cls.return_value.move_card.call_args.kwargs["entry_instruction"],
            )


class BoundTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(fixtures.CompositionCaptureNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.CompositionCaptureNativeTests.tearDownClass.__func__)

    def test_before_state_based_read(self):
        helper = bound.BoundEffectProgramRuntimeTests
        engine = helper.session(self, 959234).engine
        engine.state.day_night = "day"
        card = helper.add(self, engine, "Sunlit Adept // Moonlit Adept", ref="BOUND_CHECK")
        for designation, count in (("day", 0), ("night", 1), ("night", 1), ("day", 2)):
            engine.state.day_night = designation
            prepare_state_based_pass(engine)
            self.assertEqual(count, card.transform_count)
