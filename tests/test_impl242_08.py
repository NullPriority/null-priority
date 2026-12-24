"""CR 731.2e–j. Exercise the physical owner separately from merge permission."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

import test_bound_effect_programs as programs
import test_permanent_composition as fixtures
from quorune.characteristic_evaluation import type_parts
from quorune.composition_characteristics import composition_copiable_values
from quorune.composition_storage import PermanentCompositionStorage
from quorune.continuous_effect_model import ContinuousObjectIdentity as Identity
from quorune.errors import GameRuleError
from quorune.permanent_composition import MergePosition
from quorune.record import authoritative_state_hash
from quorune.rules.composition_faces import (
    prepare_composition_face_up, prepare_composition_transform, project_flipped_components,
)
from quorune.rules.composition_merge import PreparedCompositionMerge, prepare_composition_merge
from quorune.zone_transitions import ZoneTransitionOwner


def identity(card):
    return Identity(card.object_id, card.logical_object_id)


class MergedStatusTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(fixtures.CompositionCaptureNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(fixtures.CompositionCaptureNativeTests.tearDownClass.__func__)

    def mixed(self, position):
        helper = programs.BoundEffectProgramRuntimeTests
        session, root = fixtures.CompositionCaptureNativeTests.morphed_composition_fixture(self)
        engine = session.engine
        source = helper.add(self, engine, "Ornithopter", zone="hand", ref="VISIBLE_PART")
        action = helper.ready(self, session, source, {})
        helper.checkpoint(self, session)
        self.assertTrue(session.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
        session = helper.replay(self, session, load=True)
        engine = session.engine
        root = engine.state.cards[root.object_id]
        source = engine.state.cards[source.object_id]
        ref = next(item.ref for item in engine.state.stack if item.card_object_id == source.object_id)
        plan = prepare_composition_merge(engine, target=identity(root), source=identity(source),
                                         stack_ref=ref, position=position)
        self.assertEqual(plan, PreparedCompositionMerge.from_dict(plan.to_dict()))
        start = len(engine.state.events)
        owner = ZoneTransitionOwner(engine)
        stored = owner.commit_composition_merge(plan)
        self.assertEqual(["composition.merge"], [event.code for event in engine.state.events[start:]
                         if event.code in {"composition.merge", "permanent.turn_face_up", "card.reveal"}])
        self.assertEqual(plan.prior_storage.parts, tuple(p for p in stored.parts if p != plan.incoming))
        return session, engine.state.cards[root.object_id]

    def test_mixed_merge_is_silent_and_uses_top_only(self):
        for position, hidden in ((MergePosition.TOP, False), (MergePosition.BOTTOM, True)):
            with self.subTest(position=position):
                session, root = self.mixed(position)
                self.assertIs(root.face_down, hidden)
                self.assertIs(root.permanent_composition.parts[0].card_state["face_down"], hidden)
                for seat in "BCD":
                    public = str(session.packet("pilot:" + seat, full=True))
                    self.assertNotIn("Lumithread Field", public)
                    self.assertNotIn("Zoetic Cavern", public)
                plan = prepare_composition_face_up(session.engine, identity(root))
                if hidden:
                    self.assertEqual(plan.before.parts[-1], plan.after.parts[-1])
                    self.assertTrue(all(not p.card_state["face_down"] for p in plan.after.parts))
                else:
                    self.assertIsNone(plan)

    def test_explicit_down_then_up_preserves_matching_parts_and_rejects_stale_plan(self):
        session, root = self.mixed(MergePosition.TOP)
        engine = session.engine
        owner = ZoneTransitionOwner(engine)
        buried = root.permanent_composition.parts[1:]
        self.assertTrue(owner.turn_face_down(root))
        self.assertEqual(buried, root.permanent_composition.parts[1:])
        self.assertTrue(all(p.card_state["face_down"] for p in root.permanent_composition.parts))
        plan = prepare_composition_face_up(engine, identity(root))
        self.assertEqual(tuple("ABCD"), plan.viewers)
        root.tapped = not root.tapped
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            owner.commit_composition_face_up(plan)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        current = engine.state.cards[root.object_id]
        after = owner.commit_composition_face_up(prepare_composition_face_up(engine, identity(current)))
        self.assertTrue(all(not p.card_state["face_down"] for p in after.parts))
        self.assertFalse(engine.state.cards[root.object_id].face_down)

    def test_buried_sorcery_reveals_without_turning_up_or_changing_copy_values(self):
        helper = programs.BoundEffectProgramRuntimeTests
        for name, allowed in (("Divination", False), ("Viashino Firstblade", True)):
            with self.subTest(name=name):
                session, root = fixtures.CompositionCaptureNativeTests.manifested_composition_fixture(
                    self, manifested_name=name)
                engine = session.engine
                # Put another hidden part above the manifest. Inspecting just
                # the top face or just the combined copy cannot find the spell.
                card = helper.add(self, engine, "Lumithread Field", zone="hand", ref="HIDDEN_TOP")
                helper.ready(self, session, card, {"C": 3})
                offers = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer = next(row for row in offers if row["id"] == "cast-morph:" + card.ref)
                self.assertTrue(session.act("pilot:A", {"action_id": offer["id"], "pay": "auto"}).ok)
                root = engine.state.cards[root.object_id]
                card = engine.state.cards[card.object_id]
                ref = next(item.ref for item in engine.state.stack if item.card_object_id == card.object_id)
                owner = ZoneTransitionOwner(engine)
                storage = owner.commit_composition_merge(prepare_composition_merge(
                    engine, target=identity(root), source=identity(card), stack_ref=ref, position=MergePosition.TOP))
                self.assertEqual(root.ref, storage.parts[1].card_state["ref"])
                plan = prepare_composition_face_up(engine, identity(root))
                self.assertEqual(() if allowed else (root.ref,), plan.blocked_refs)
                for seat in "BCD":
                    self.assertNotIn(name, str(session.packet("pilot:" + seat, full=True)))
                start = len(engine.state.events)
                clock = engine.state.timestamp_sequence
                self.assertIs(owner.turn_face_up(root, viewers=tuple(engine.seats)), allowed)
                after = root.permanent_composition
                if allowed:
                    self.assertFalse(root.face_down)
                    self.assertTrue(all(not part.card_state["face_down"] for part in after.parts))
                    self.assertEqual(storage.parts[-1], after.parts[-1])
                    continue
                self.assertTrue(root.face_down)
                self.assertEqual(clock, engine.state.timestamp_sequence)
                events = [event.code for event in engine.state.events[start:]]
                self.assertEqual(1, events.count("card.reveal"))
                self.assertNotIn("permanent.turn_face_up", events)
                for old, new in zip(storage.parts, after.parts, strict=True):
                    self.assertEqual(old.copiable_values, new.copiable_values)
                    self.assertEqual(old.card_state["face_down"], new.card_state["face_down"])
                    if old.card_state["face_down"]:
                        self.assertEqual(set("ABCD"), set(new.card_state["known_to"]))
                    else:
                        self.assertEqual(old, new)

    def test_printed_flip_half_uses_battlefield_values_without_changing_capture_zone(self):
        from quorune.entry_copy import COPIABLE_FACE_FIELD
        from quorune.rules.composition_faces import project_flip_component

        helper = programs.BoundEffectProgramRuntimeTests
        session = helper.session(self, 731208)
        engine = session.engine
        name = "Faithful Squire // Kaiso, Memory of Loyalty"
        card = helper.add(self, engine, name, zone="hand", ref="FLIP_PART")
        _, _, incoming = fixtures.CompositionStorageTests().snapshots()
        stack_card = replace(card, zone="stack")
        incoming = replace(incoming, card_state=stack_card.to_dict(), controller="A")
        before = authoritative_state_hash(engine.state)
        normal = project_flip_component(engine, incoming, flipped=False)
        alternate = project_flip_component(engine, incoming, flipped=True)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("Faithful Squire", normal.copiable_values[COPIABLE_FACE_FIELD])
        self.assertEqual("Kaiso, Memory of Loyalty", alternate.copiable_values[COPIABLE_FACE_FIELD])
        self.assertEqual("2", str(normal.copiable_values["power"]))
        self.assertEqual("3", str(alternate.copiable_values["power"]))
        self.assertIn("Remove a ki counter", alternate.copiable_values["oracle_text"])
        self.assertNotIn("Remove a ki counter", normal.copiable_values["oracle_text"])
        for projected in (normal, alternate):
            self.assertEqual(incoming.identity, projected.identity)
            self.assertEqual("stack", projected.card_state["zone"])
            self.assertEqual(incoming.stack_ref, projected.stack_ref)
            self.assertEqual(projected, type(projected).from_dict(projected.to_dict()))

    def test_buried_double_faces_veto_down_and_transform_together(self):
        session, root, _ = fixtures.CompositionCaptureNativeTests.physical_face_fixture(self)
        engine = session.engine
        owner = ZoneTransitionOwner(engine)
        values = engine._copyable_characteristics(root)
        before = authoritative_state_hash(engine.state)
        self.assertFalse(owner.turn_face_down(root))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(values, engine._copyable_characteristics(root))
        plan = prepare_composition_transform(engine, identity(root), expected_transform_count=0)
        after = owner.commit_composition_transform(plan)
        self.assertEqual(plan.before.parts[0], after.parts[0])
        self.assertEqual(["Stonewing Antagonizer", "Ulvenwald Abomination"],
                         [p.card_state["active_face"] for p in after.parts[1:]])
        self.assertIsNone(root.active_face)
        self.assertEqual(1, root.transform_count)


class FlipProjectionTests(unittest.TestCase):
    def test_missing_physical_layout_and_unrepresented_token_faces_abort_down(self):
        from quorune.composition_face_changes import _prevents_turn_face_down
        from quorune.rules.composition_faces import _next_physical_face

        card = fixtures.CompositionSnapshotTests().card(face_down=False, active_face=None)
        records = {}
        host = SimpleNamespace(card_db=SimpleNamespace(by_oracle_id=records.get))
        with self.assertRaises(GameRuleError):
            _prevents_turn_face_down(host, card, token=False)
        records[card.oracle_id] = SimpleNamespace(layout="transform", faces=({}, {}))
        copied = replace(card, object_kind="spell_copy", zone="stack")
        with self.assertRaises(GameRuleError):
            _prevents_turn_face_down(host, copied, token=True)
        with self.assertRaises(ValueError):
            _next_physical_face(host, copied, is_token=True)
        self.assertTrue(_prevents_turn_face_down(host, card, token=False))

    def test_buried_flip_uses_retained_status_even_for_stack_snapshot(self):
        root, base, incoming = fixtures.CompositionStorageTests().snapshots()
        root.face_down = True
        base = replace(base, card_state=root.to_dict())
        card = incoming.detached_card()
        card.oracle_id = "physical-flip"
        card.face_down = True
        incoming = replace(incoming, card_state=card.to_dict())
        storage = PermanentCompositionStorage.single(base).merge(
            incoming, position=MergePosition.BOTTOM, timestamp=7, expected_object=base.identity)
        root.permanent_composition = storage
        faces = ({"name": "Student", "type_line": "Creature", "keywords": ["Flying"]},
                 {"name": "Teacher", "type_line": "Legendary Creature", "keywords": ["Haste"]})
        records = {root.oracle_id: SimpleNamespace(layout="normal", type_line="Creature"),
                   card.oracle_id: SimpleNamespace(layout="flip", faces=faces)}

        def copied(view):
            if view.oracle_id == root.oracle_id:
                return {"name": "Root", "type_line": "Creature"}
            self.assertEqual("battlefield", view.zone)
            half = faces[int(view.annotations["flipped"])]
            self.assertEqual(view.active_face, half["name"])
            return half

        host = SimpleNamespace(state=SimpleNamespace(cards={root.object_id: root}), seats=tuple("ABCD"),
                               card_db=SimpleNamespace(by_oracle_id=records.get),
                               _type_parts=type_parts, _copyable_characteristics=copied)
        for flipped, expected in ((False, "Flying"), (True, "Haste")):
            root.annotations["flipped"] = flipped
            before = root.to_dict()
            plan = prepare_composition_face_up(host, identity(root))
            self.assertEqual(before, root.to_dict())
            self.assertEqual([expected], composition_copiable_values(plan.after)["keywords"])
            self.assertEqual("stack", plan.after.parts[1].card_state["zone"])
            other = project_flipped_components(host, plan.after, flipped=not flipped)
            self.assertEqual(["Flying" if flipped else "Haste"], composition_copiable_values(other)["keywords"])
            self.assertEqual(storage, project_flipped_components(host, storage, flipped=flipped))
        root.annotations["flipped"] = 1
        with self.assertRaises(ValueError):
            prepare_composition_face_up(host, identity(root))
