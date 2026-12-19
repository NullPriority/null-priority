import unittest
from types import SimpleNamespace

import test_activated_self_transform as fixtures
from quorune.rules.composition_faces import physical_card_transform_faces


class PhysicalFaceTests(unittest.TestCase):
    session = fixtures.ActivatedTransformRuntimeTests.session
    add = fixtures.ActivatedTransformRuntimeTests.add

    @classmethod
    def setUpClass(cls):
        fixtures.ActivatedTransformRuntimeTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_reference_edits_cannot_change_live_faces_or_state(self):
        from quorune.physical_face_layout import reference_faces
        from quorune.record import authoritative_state_hash

        game = self.session(7120303)
        engine = game.engine
        for seat, name, field in (
            ("C", "Monica Rambeau // Photon, Living Light", "hint_bar"),
            ("D", "Bonded Herdbeast // Plated Kilnbeast", "back_stats_reminder"),
        ):
            card = self.add(engine, name, seat=seat, ref="reference_" + seat)
            record = engine.card_record(card)
            original = engine._effective_card_data(card)
            before = authoritative_state_hash(game.state)
            views = reference_faces(record)
            views[0][field].update(power="99", oracle_text="{T}: Add {R}.")
            views[0]["face_mark"]["symbol"] = views[1]["face_mark"]["symbol"]
            self.assertNotEqual(views, reference_faces(record))
            self.assertEqual(original, engine._effective_card_data(card))
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_uninstructed_nonstack_entries_use_front_in_single_and_batch(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        engine = self.session(7121103).engine
        owner = ZoneTransitionOwner(engine)
        name = "Monica Rambeau // Photon, Living Light"
        pending = []
        for seat, zone in (("A", "hand"), ("B", "graveyard"), ("C", "exile"), ("D", "exile")):
            card = self.add(engine, name, seat=seat, zone=zone, ref="arrival_" + seat)
            if seat == "D":
                chosen = owner.move_card(card.object_id, "battlefield", controller=seat,
                                         putting_player=seat, reason="selected",
                                         enter_face="Photon, Living Light")
                self.assertEqual("Photon, Living Light", chosen.active_face)
            elif seat == "A":
                arrived = owner.move_card(card.object_id, "battlefield", controller=seat,
                                          putting_player=seat, reason="default")
                self.assertEqual("Monica Rambeau", arrived.active_face)
            else:
                pending.append(card)
        controllers = {card.object_id: card.owner for card in pending}
        results = owner.move_cards_simultaneously(
            [(oid, "battlefield") for oid in controllers], reason="default",
            destination_controllers=controllers, putting_players=controllers,
        )
        self.assertCountEqual([("B", "Monica Rambeau"), ("C", "Monica Rambeau")],
                              [(card.controller, card.active_face) for card in results])

    def test_rejected_selection_and_reference_reads_leave_default_return_deterministic(self):
        from quorune.engine import CommanderEngine
        from quorune.model import GameState
        from quorune.physical_face_layout import reference_faces
        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner

        base = self.session(7121104)
        base_card = self.add(base.engine, "Bonded Herdbeast // Plated Kilnbeast", seat="D", ref="depart")
        base_card.active_face = "Plated Kilnbeast"
        base_snapshot = base.state.to_dict()

        def return_after_departure(with_probe):
            engine = CommanderEngine(self.db, GameState.from_dict(base_snapshot), base.engine.semantics)
            owner = ZoneTransitionOwner(engine)
            card = engine.state.cards[base_card.object_id]
            exiled = owner.move_card(card.object_id, "exile", reason="blink")
            before = authoritative_state_hash(engine.state)
            if with_probe:
                views = reference_faces(engine.card_record(exiled))
                views[0]["back_stats_reminder"]["power"] = "17"
                rejected = owner.move_card(
                    exiled.object_id, "battlefield", controller="D", putting_player="B",
                    enter_face="Unprinted", reason="blink",
                )
                self.assertEqual("exile", rejected.zone)
                self.assertEqual(before, authoritative_state_hash(engine.state))
            returned = owner.move_card(
                exiled.object_id, "battlefield", controller="D", putting_player="B", reason="blink",
            )
            self.assertEqual(("battlefield", "D", "Bonded Herdbeast"),
                             (returned.zone, returned.controller, returned.active_face))
            return before, authoritative_state_hash(engine.state)

        self.assertEqual(return_after_departure(False), return_after_departure(True))

    def test_blink_reenters_front_after_back_departure(self):
        from quorune.linked_exile_return import owner_front_return_entries
        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(7121101)
        engine = game.engine
        owner = ZoneTransitionOwner(engine)
        card = self.add(engine, "Monica Rambeau // Photon, Living Light", seat="C", ref="blink")
        card.active_face = "Photon, Living Light"
        exiled = owner.move_card(card.object_id, "exile", reason="blink")
        self.assertEqual("exile", exiled.zone)
        before = authoritative_state_hash(game.state)
        allowed, faces = owner_front_return_entries(engine, (exiled,))
        self.assertEqual((exiled,), allowed)
        self.assertEqual({card.object_id: "Monica Rambeau"}, faces)
        self.assertEqual(before, authoritative_state_hash(game.state))
        returned = owner.move_card(
            exiled.object_id, "battlefield", controller=exiled.owner, putting_player="B",
            enter_face=faces[exiled.object_id], reason="blink",
        )
        self.assertEqual(("battlefield", "C", "Monica Rambeau"),
                         (returned.zone, returned.controller, returned.active_face))
        self.assertEqual("Monica Rambeau", engine._effective_card_data(returned)["name"])

    def test_temporary_set_snapshots_only_the_current_creature_face(self):
        from quorune.rules.temporary_self_copy import TemporaryPermanentCopySet

        game = self.session(7070801)
        engine = game.engine
        model = self.add(engine, "Autumnal Gloom // Ancient of the Equinox", seat="B", ref="model")
        body = self.add(engine, "Generic Bound Body", seat="C", ref="recipient")
        scope = TemporaryPermanentCopySet.ALL_OTHER_CREATURES
        effect = {**scope.to_effect(), "target": model.ref}
        engine.apply_effect(effect, actor="A")
        self.assertNotIn("copy_overrides", body.annotations)
        model.active_face = "Ancient of the Equinox"
        model.counters["+1/+1"] = 3
        engine.apply_effect(effect, actor="A")
        self.assertNotIn("copy_overrides", model.annotations)
        self.assertEqual("Ancient of the Equinox", body.annotations["copy_overrides"]["name"])
        self.assertIsNone(body.active_face)
        self.assertFalse(body.counters)
        model.active_face = "Autumnal Gloom"
        self.assertEqual("Ancient of the Equinox", engine._effective_card_data(body)["name"])
        self.assertEqual("C", body.controller)

    def test_refacing_depends_on_physical_identity_even_under_copy_history(self):
        from quorune.entry_results import begin_face_status_copy
        from quorune.record import authoritative_state_hash
        from quorune.replacement.face_status_copy import COPY_HISTORY_FIELD
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(7121301)
        engine = game.engine
        owner = ZoneTransitionOwner(engine)
        body = self.add(engine, "Generic Bound Body")
        double = self.add(engine, "Bonded Herdbeast // Plated Kilnbeast", seat="B", ref="double")
        modal = self.add(engine, "Monica Rambeau // Photon, Living Light", seat="C", ref="modal")
        original = engine._copyable_characteristics(double)
        for physical in (double, modal):
            begin_face_status_copy(physical, engine._copyable_characteristics(body))
            self.assertIn(COPY_HISTORY_FIELD, physical.annotations)
            before = authoritative_state_hash(game.state)
            self.assertFalse(owner.turn_face_down(physical))
            self.assertEqual(before, authoritative_state_hash(game.state))
        begin_face_status_copy(body, original)
        self.assertTrue(owner.turn_face_down(body))
        self.assertTrue(body.face_down)
        self.assertNotIn(COPY_HISTORY_FIELD, body.annotations)

    def test_physical_layout_and_orientation(self):
        engine = self.session(71202).engine
        for layout, front, back in (
            ("transform", "Autumnal Gloom", "Ancient of the Equinox"),
            ("modal_dfc", "Monica Rambeau", "Photon, Living Light"),
        ):
            with self.subTest(layout=layout):
                card = self.add(engine, f"{front} // {back}")
                record = engine.card_record(card)
                self.assertEqual(layout, record.layout)
                self.assertEqual((front, back), physical_card_transform_faces(engine, card, record))
                card.active_face = back
                self.assertEqual((back, front), physical_card_transform_faces(engine, card, record))
                for other in ("meld", "split", "flip", "normal"):
                    contrary = SimpleNamespace(layout=other, faces=record.faces)
                    self.assertIsNone(physical_card_transform_faces(engine, card, contrary))
                incomplete = SimpleNamespace(layout=layout, faces=record.faces[:1])
                self.assertIsNone(physical_card_transform_faces(engine, card, incomplete))
                card.active_face = "Unknown"
                with self.assertRaises(ValueError):
                    physical_card_transform_faces(engine, card, record)
