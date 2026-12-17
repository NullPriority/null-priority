import unittest
from types import SimpleNamespace as Row

from quorune.rules.influence import ChoiceKind, InfluenceChoice, trigger_observers
from quorune.rules.influence_snapshot import InfluenceSnapshot
from quorune.state_based_actions import PermanentSnapshot, evaluate_permanent_state_based_actions
from quorune.state_based_execution import _other_zone_attachment_controller
from quorune.zone_trigger_processing import _dispatch_after_move, _dispatch_before_move


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.ring = InfluenceSnapshot(tuple("abcd"), (1,) * 4)
        self.card = Row(controller="b", owner="c", zone="graveyard", battle_protector="a")
        self.calls = []
        self.source = Row(controller="a", object_id="observer")
        self.host = Row(
            active_seats=self.ring.seats,
            state=Row(influence_snapshot=self.ring, cards={"x": self.card}),
            _semantic_event_sources=lambda: (self.source,),
            _type_parts=lambda line: ({line}, set(), set()),
            _dispatch_semantic_event=lambda *args, **kw: self.calls.append(kw["sources"]),
        )

    def test_chooser(self):
        pick = InfluenceChoice("c", "a", ChoiceKind.OBJECT)
        self.assertFalse(pick.authorize(self.ring, self.card))
        self.assertTrue(pick.authorize(None, self.card))
        self.assertTrue(InfluenceChoice("c", "a", ChoiceKind.OPTION).authorize(self.ring, self.card))
        self.card.owner, self.card.controller = "a", "c"
        self.assertTrue(pick.authorize(self.ring, self.card))
        target = InfluenceChoice("c", "a", ChoiceKind.TARGET_OBJECT)
        self.assertFalse(target.authorize(self.ring, self.card))

    def test_repair283_scope_ScopeTests_pair(self):
        observers = (self.source,)
        self.assertEqual(trigger_observers(self.host, observers, "b"), observers)
        self.assertEqual(trigger_observers(self.host, observers, "b", "c"), ())

    def test_timing(self):
        prior = Row(object_id="x", controller="c", battle_protector="b")
        departure = Row(sources=(self.source, prior), source_zones={}, source_characteristics={})
        event = Row(previous_controller="c", current_controller="c", object_id="x",
                    origin="battlefield", destination="battlefield",
                    previous_characteristics={"type_line": "battle"},
                    current_characteristics={"type_line": "battle"})
        self.card.controller = "c"
        self.card.zone = "battlefield"
        self.card.battle_protector = "c"
        _dispatch_before_move(self.host, departure, "leave", {}, [], occurrence=event)
        self.assertEqual(self.calls, [(self.source, prior)])
        _dispatch_after_move(self.host, "enter", {}, [], event)
        self.assertEqual(len(self.calls), 1)
        self.card.battle_protector = "b"
        _dispatch_after_move(self.host, "enter", {}, [], event)
        self.assertEqual(self.calls[-1], (self.source,))
        event.current_characteristics = {"type_line": "artifact"}
        _dispatch_after_move(self.host, "enter", {}, [], event)
        self.assertEqual(len(self.calls), 2)

    def check_attachment(self, kind):
        controller = _other_zone_attachment_controller(self.host, Row(attached_to="x"))
        row = PermanentSnapshot("attachment", controller="a", subtypes=frozenset((kind,)),
                                attached_to="x", attachment_legal=True,
                                other_zone_attachment_controller=controller)
        return evaluate_permanent_state_based_actions([row], influence=self.ring)

    def test_repair283_scope_ScopeTests_aura(self):
        self.assertEqual(self.check_attachment("Aura").put_in_graveyard, ("attachment",))
        self.card.owner = "b"
        self.assertFalse(self.check_attachment("Aura").put_in_graveyard)

    def test_repair283_scope_ScopeTests_equipment(self):
        for kind in ("equipment", "fortification"):
            for owner in "bc":
                self.card.owner = owner
                result = self.check_attachment(kind)
                self.assertEqual(result.detach, ("attachment",))
                self.assertFalse(result.put_in_graveyard)
