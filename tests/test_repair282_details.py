import unittest
from dataclasses import replace

import test_nonmodal_face_mana_value as fixtures
from quorune.carddb_characteristics import base_card_characteristics
from quorune.engine import TURN_STEPS
from quorune.record import authoritative_state_hash
from quorune.rules.room_copy_values import room_copy_characteristics
from quorune.shared_type_doors import SharedTypeDoors


class DetailsTests(unittest.TestCase):
    fixture = fixtures.NonmodalFaceManaValueRuntimeTests
    register_fixture_cards_on_add = True
    session = fixture.session
    add = fixture.add
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)

    def test_front_without_orientation(self):
        for layout in ("transform", "modal_dfc"):
            record = fixtures.face_record(layout=layout, keywords=("Flying",), produced_mana=("R",))
            for zone in ("hand", "library", "outside_game", "outside", "graveyard", "exile", "command"):
                for active in (None, "Back"):
                    card = fixtures.face_card(zone=zone, active_face=active)
                    data = base_card_characteristics(card, record, public_zone_front_faces=True)
                    self.assertEqual(("Front", [], []), (data["name"], data["keywords"], data["produced_mana"]))
            preview = replace(card, annotations={"prospective_cast_face": True})
            self.assertEqual("Back", base_card_characteristics(preview, record)["name"])

    def test_room_capture_before_cast(self):
        engine = self.session(282709).engine
        card = self.add(engine, "Roaring Furnace // Steaming Sauna", zone="hand")
        names = ("Roaring Furnace", "Steaming Sauna")
        before = authoritative_state_hash(engine.state)
        values = engine._copyable_characteristics(card)
        self.assertEqual(card.printed_name, room_copy_characteristics(card, values)["name"])
        for name in names:
            spell = replace(card, zone="stack", active_face=name)
            self.assertEqual(name, room_copy_characteristics(spell, values)["name"])
        with self.assertRaises(ValueError):
            room_copy_characteristics(replace(card, zone="stack", active_face="forged"), values)
        for mask in ((), names[:1], names[1:], names):
            doors = SharedTypeDoors(names, mask)
            permanent = replace(card, zone="battlefield", shared_type_doors=doors)
            printed = base_card_characteristics(permanent, engine.card_record(card))
            copied = room_copy_characteristics(replace(permanent, shared_type_doors=replace(doors, printed=False)), values)
            for key in ("name", "mana_cost", "mana_value", "type_line", "colors"):
                self.assertEqual(printed[key], copied[key])
            self.assertEqual(printed["oracle_text"], copied["display_text"])
            self.assertEqual("", copied["executable_oracle_text"])
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_split_draw_and_cleanup(self):
        for count in (1, 2):
            session = self.session(282710 + count)
            engine = session.engine
            player = session.state.players["A"]
            player.max_hand_size = len(player.zones["hand"])
            cards = [self.add(engine, "Bottomless Pool // Locker Room", ref=f"room{i}", zone="library")
                     for i in range(count)]
            engine._begin_draw_sequence("A", count, reason="draw", private=True)
            self.assertEqual([c.object_id for c in reversed(cards)], player.zones["hand"][-count:])
            engine.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
            engine._enter_step()
            decision = engine.state.pending_decision
            self.assertEqual("cleanup.discard", decision.kind)
            self.assertEqual(count, decision.payload_by_actor["A"]["count"])
            self.assertEqual(["pilot:A"], session.pending_principals())
            for seat in "BCD":
                self.assertNotIn("Bottomless Pool", str(session.packet("pilot:" + seat, full=True)))
            self.checkpoint(session)
            refs = [card.ref for card in cards]
            before = authoritative_state_hash(session.state)
            self.assertFalse(session.act("pilot:A", {"a": "discard", "cards": refs + refs[:1]}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            result = session.act("pilot:A", {"a": "discard", "cards": refs})
            self.assertTrue(result.ok, result.summary)
            grave = session.state.players["A"].zones["graveyard"]
            self.assertEqual(count, len(grave))
            self.assertCountEqual([card.object_id for card in cards], grave)
            self.replay(session)
