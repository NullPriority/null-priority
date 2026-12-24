import json
import unittest
from unittest.mock import patch

from tests import test_repair284_mask as old
from quorune.errors import GameRuleError
from quorune.face_down_characteristics_model import reveals_face_down_departure
from quorune.face_down_copy import current_face_down_copy_values, physical_refusal_type_line
from quorune.manifest import library_face_down_annotations
from quorune.rules.casting.proposal import _static_cast_rule_state
from quorune.rules.morph_actions import commit_turn_face_up


class Mask(unittest.TestCase):
    fixture = old.Mask.fixture
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add_card = fixture.add_card
    staged = old.Mask.staged

    def test_repair286_mask_Mask_reentry(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        engine.state.turn_sequence = max(1, engine.state.turn_sequence)
        def event(code, details):
            engine._log("B", code, "Public", details, changed_objects=[card.object_id],
                        changed_players=["B"])
        event("combat.attack", {"attackers": {card.ref: "D"}})
        event("zone.move", {"from": "battlefield", "to": "exile"})
        event("zone.move", {"from": "exile", "to": "battlefield"})
        engine.state.turn_sequence += 1
        packet = json.dumps(session.packet("pilot:D", full=True))
        self.assertNotIn("fd_attacked_last_turn", packet)
        self.assertNotIn(card.printed_name, packet)
        self.assertIn("fd_entry_order", packet)

    def test_repair286_mask_Mask_incarnation(self):
        session, card = self.staged(resolve=True)
        engine = session.engine
        engine.state.priority_player = "B"
        engine.state.players["B"].mana_pool.update(W=2, C=4)
        def interrupt(*args):
            card.zone = "exile"
        with patch("quorune.rules.nonmana_morph_costs.pay_nonmana_morph_cost", interrupt):
            with self.assertRaisesRegex(GameRuleError, "changed during payment"):
                commit_turn_face_up(engine, seat="B", response={"card": card.ref, "pay": "auto"})
        self.assertTrue(card.face_down)

    def test_repair286_mask_Mask_printed(self):
        session, card = self.staged(resolve=True)
        card.annotations["copy_overrides"] = {"type_line": "Instant", "power": "9"}
        self.assertEqual("Enchantment", physical_refusal_type_line(session.engine, card))
        self.assertEqual("2", current_face_down_copy_values(session.engine, card)["power"])
        self.assertTrue(card.face_down)
        self.assertNotIn(card.printed_name, json.dumps([e.summary for e in session.engine.state.events
                                                      if e.code == "card.reveal"]))

    def test_repair286_mask_Mask_land(self):
        session = self.session(708286)
        engine = session.engine
        card = self.add_card(session, name="Zoetic Cavern", ref="LAND286")
        engine.state.players["B"].mana_pool["C"] = 3
        self.fixture.prepare_priority(session)
        for banned in ("Creature", "Land"):
            def prohibition(*args, face, **kwargs):
                return "blocked" if banned in face["type_line"] else None
            with patch("quorune.rules.casting.proposal.static_cast_prohibition_reason", prohibition):
                reason, _ = _static_cast_rule_state(engine, "B", card, face=None,
                    face_name=None, face_down=True, face_down_method="morph")
                self.assertEqual("blocked" if banned == "Creature" else None, reason)
        action = next(a for a in engine._priority_action_hints("B")["actions"]
                      if a["id"] == f"cast-morph:{card.ref}")
        engine.permissions.invalidate_current()
        engine._cast("B", action)
        snapshot = current_face_down_copy_values(engine, card)
        self.assertFalse(reveals_face_down_departure(engine.state, card, "battlefield"))
        self.assertTrue(reveals_face_down_departure(engine.state, card, "graveyard"))
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(snapshot, current_face_down_copy_values(engine, card))
        self.assertEqual(("Creature", "", "2"), tuple(snapshot[k] for k in ("type_line", "name", "power")))
        for cloak in (False, True):
            card.annotations = library_face_down_annotations(cloaked=cloak)
            masked = current_face_down_copy_values(engine, card)
            self.assertEqual(["Ward {2}"] if cloak else [], masked["keywords"])
            self.assertNotIn(card.printed_name, json.dumps(masked))
