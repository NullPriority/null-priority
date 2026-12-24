import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.effect_runtime.delayed_trigger_results import _apply_delayed_trigger
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.semantic_runtime.context import semantic_source_context


class DelayParentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    def setUp(self):
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=24710)
        keep_all(session)
        self.engine = session.engine
        self.state = self.engine.state
        card = find_fixture_card(self.engine, "A", "Sensei's Divining Top")
        from quorune.zone_transitions import ZoneTransitionOwner
        _zone_owner = ZoneTransitionOwner(self.engine)
        _zone_owner.remove_from_zone(card)
        _zone_owner.reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = "C"
        self.card = card
        self.parent = StackItem(
            "parent", "S901", "spell", "C", "Parent", card_object_id=card.object_id,
            context={"currently_resolving": True},
        )
        self.state.stack[:] = [
            self.parent, StackItem("later", "S902", "spell_copy", "D", "Later"),
        ]

    def schedule(self, **changes):
        source = semantic_source_context(self.parent, self.state.cards).to_dict()
        source.update(changes)
        effect = {"label": "Delay", "_runtime_source": source}
        return _apply_delayed_trigger(
            self.engine, effect, actor="C", operation="delayed_trigger", reason="parent",
        )

    def test_parent_below_new_stack_object(self):
        self.schedule()
        delay = self.state.delayed_triggers[-1]
        self.assertEqual(
            ("C", self.card.object_id, self.card.logical_object_id),
            (delay.controller, delay.source_object_id, delay.source_logical_object_id),
        )

    def test_wrong_parent_or_incarnation_leaves_state_unchanged(self):
        before = self.state.to_dict()
        for override in (
            {"stack_ref": "S902"}, {"stack_ref": "absent"},
            {"logical_object_id": "stale"}, {"object_id": "unrelated"},
            {"logical_object_id": None},
        ):
            with self.subTest(override=override), self.assertRaises(GameRuleError):
                self.schedule(**override)
            self.assertEqual(before, self.state.to_dict())

    def test_activation_uses_pre_payment_identity(self):
        original = self.card.logical_object_id
        self.engine.move_card(self.card.object_id, "graveyard", log=False)
        self.assertNotEqual(original, self.card.logical_object_id)
        self.parent = StackItem(
            "activation", "S903", "activated_ability", "C", "Activation",
            source_object_id=self.card.object_id,
            context={"currently_resolving": True, "source_logical_object_id": original},
        )
        self.state.stack[0] = self.parent
        with self.assertRaises(GameRuleError):
            self.schedule(logical_object_id=self.card.logical_object_id)
        self.schedule()
        self.assertEqual(original, self.state.delayed_triggers[-1].source_logical_object_id)
