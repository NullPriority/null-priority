"""Face selection at entry and physical disclosures after checkpoint reload."""
from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

import test_activated_self_transform as transform
import test_face_status_copy as status
import test_permanent_composition as composition
import test_repair283_transforms as previous
from inherited_composition_fixture import InheritedNativeFixture
from test_impl255_03 import printing
from quorune.face_down_characteristics_model import reveal_face_down_results
from quorune.permanent_transform import physical_entry_plan
from quorune.rules.composition_capture import projected_copy_values
from quorune.zone_transitions import ZoneTransitionOwner


class Selection(unittest.TestCase):
    def test_copy_choice_survives_arrival(self):
        for layout in ("modal_dfc", "transform"):
            record = printing(layout=layout)
            host = SimpleNamespace(card_record=lambda _: record, state=SimpleNamespace(day_night="day"))
            card = composition.CompositionSnapshotTests().card(
                object_kind="card_copy", zone="stack", face_down=False,
                oracle_id=record.oracle_id, active_face="Second")
            for selected in (None, "Second"):
                self.assertEqual("Second", physical_entry_plan(host, card, selected).face)
            self.assertIsNone(physical_entry_plan(host, card, "First").destination)
            self.assertEqual("Second", card.active_face)
            card.active_face = None
            self.assertIsNone(physical_entry_plan(host, card, "Second").destination)
            card.zone = "exile"
            card.active_face = "Second"
            self.assertEqual("First", physical_entry_plan(host, card, None).face)
            self.assertEqual("Second", physical_entry_plan(host, card, "Second").face)
            self.assertIsNone(physical_entry_plan(host, card, "Other").destination)

    def test_modal_copy_land_sides(self):
        record = printing(layout="modal_dfc")
        record = replace(record, faces=tuple(dict(side, type_line="Land") for side in record.faces))
        host = SimpleNamespace(card_record=lambda _: record, state=SimpleNamespace(day_night="day"))
        card = composition.CompositionSnapshotTests().card(
            object_kind="card_copy", zone="exile", face_down=False,
            oracle_id=record.oracle_id, active_face=None)
        for side in ("First", "Second"):
            self.assertEqual(side, physical_entry_plan(host, card, side).face)
        record = replace(record, faces=(dict(record.faces[0], type_line="Instant"), record.faces[1]))
        self.assertIsNone(physical_entry_plan(host, card, "First").destination)
        self.assertIsNone(card.active_face)


class Hidden(unittest.TestCase):
    fixture = transform.ActivatedTransformRuntimeTests
    setUpClass = classmethod(previous.FaceTests.setUpClass.__func__)
    session = fixture.session
    add = fixture.add
    checkpoint = fixture.checkpoint
    replay = fixture.replay

    def test_distinct_history_after_reload(self):
        from quorune.projection import StateProjector

        game = self.session(287706)
        game.state.turn_sequence = max(1, game.state.turn_sequence)
        cards = []
        for index, name in enumerate(previous.FaceTests.layouts):
            card = self.add(game.engine, name, seat="A", zone="library", ref=f"TRACK_{index}")
            cards.append(ZoneTransitionOwner(game.engine).move_card(
                card.object_id, "battlefield", reason="manifest", controller="A",
                putting_player="A", manifest_entry=True))
        first, second = cards
        self.assertLess(first.zone_timestamp, second.zone_timestamp)
        game.engine._log("A", "combat.attack", "Attack", {"attackers": {first.ref: "D"}},
                         changed_objects=[first.object_id], changed_players=["A"])
        game.state.turn_sequence += 1
        self.checkpoint(game)
        loaded = self.replay(game, load=True)
        for current in (game, loaded):
            projector = StateProjector(self.db, current.state)
            for original in (second, first):
                obj = projector._obj(current.state.cards[original.object_id], "pilot:D")
                self.assertEqual("manifest", obj["fd_method"])
                self.assertEqual(original.zone_timestamp, obj["fd_entry_order"])
                self.assertEqual(original is first, bool(obj.get("fd_attacked_last_turn")))
                self.assertNotIn(original.printed_name, json.dumps(obj))

    def test_library_entries(self):
        game = self.session(287712)
        for seat, name, cloak in zip("AB", previous.FaceTests.layouts, (False, True), strict=True):
            card = self.add(game.engine, name, seat=seat, zone="library", ref="HIDDEN_" + seat)
            ZoneTransitionOwner(game.engine).move_card(
                card.object_id, "battlefield", reason="hidden entry", controller=seat,
                putting_player=seat, manifest_entry=not cloak, cloak_entry=cloak)
        self.checkpoint(game)
        for current in (game, self.replay(game, load=True)):
            for seat, name, cloak in zip("AB", previous.FaceTests.layouts, (False, True), strict=True):
                card = next(c for c in current.state.cards.values() if c.ref == "HIDDEN_" + seat)
                self.assertTrue(card.face_down)
                self.assertEqual("battlefield", card.zone)
                values = projected_copy_values(current.engine, card)
                self.assertEqual(("", "Creature", "2", "2"),
                                 tuple(values[key] for key in ("name", "type_line", "power", "toughness")))
                self.assertEqual(["Ward {2}"] if cloak else [], values["keywords"])
                for viewer in "ABCD":
                    if viewer != seat:
                        packet = json.dumps(current.packet("pilot:" + viewer, full=True))
                        for side in name.split(" // "):
                            self.assertNotIn(side, packet)


class Merged(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(status.FaceStatusCopyTests.setUpClass.__func__)

    def test_checkpoint_and_owner_sweep(self):
        game, root = composition.CompositionCaptureNativeTests.morphed_composition_fixture(self)
        self.checkpoint(game)
        loaded = self.replay(game, load=True)
        for current in (game, loaded):
            card = current.state.cards[root.object_id]
            values = projected_copy_values(current.engine, card)
            self.assertEqual(("", "Creature", "2", "2"),
                             tuple(values[key] for key in ("name", "type_line", "power", "toughness")))
            for viewer in "BCD":
                packet = json.dumps(current.packet("pilot:" + viewer, full=True))
                self.assertNotIn("Lumithread Field", packet)
                self.assertNotIn("Zoetic Cavern", packet)
            start = len(current.state.events)
            reveal_face_down_results(current.engine, departing=("B", "C"))
            self.assertEqual(start, len(current.state.events))
            if current is game:
                reveal_face_down_results(current.engine, departing=("A",))
            else:
                current.state.game_over = True
                reveal_face_down_results(current.engine, departing=None)
            self.assertEqual(["Zoetic Cavern", "Lumithread Field"],
                             [e.details["card"] for e in current.state.events[start:] if e.code == "card.reveal"])
