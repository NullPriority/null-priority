import unittest
from types import SimpleNamespace as Row

from quorune.errors import GameRuleError
from quorune.semantic_choices.engine_coordination import SemanticChoiceCoordinationMixin, SemanticChoiceError
from quorune.stack_counter import counter_stack_item


class TriggerTests(unittest.TestCase):
    def test_fresh_rows(self):
        card = Row(object_id="o", logical_object_id="first", ref="G", zone="graveyard",
                   phased_out=False, face_down=False)
        shield = Row(subject=None, chosen_source=Row(object_id="o", logical_object_id="first"))
        host = Row(state=Row(cards={"o": card}, stack=[], delayed_triggers=[],
                             damage_prevention_shields=[shield], damage_redirections=[]))

        def choices(known=True):
            row = Row(**vars(card), known_to_actor=known)
            return SemanticChoiceCoordinationMixin._semantic_choice_damage_source_candidates(host, "A", (row,))

        self.assertEqual(("G",), choices())
        self.assertEqual((), choices(False))
        card.logical_object_id = "second"
        self.assertEqual((), choices())
        card.zone = "battlefield"
        self.assertEqual(("G",), choices())

    def test_invalid_counter(self):
        for kind in ("static_ability", "mana_ability"):
            item = Row(ref="X", stack_id="id", kind=kind)
            host = Row(state=Row(stack=[item]))
            with self.assertRaises(GameRuleError):
                counter_stack_item(host, "X")
            self.assertEqual([item], host.state.stack)

    def test_duplicate_copy_parent(self):
        from quorune.rules.targeted_discard_spell_copy import RESOLVING_COPY_FIELD
        item = Row(ref="S")
        host = Row(state=Row(stack=[item, item]))
        with self.assertRaises(SemanticChoiceError):
            SemanticChoiceCoordinationMixin._semantic_choice_stack_rows(host, {"stack": "S", RESOLVING_COPY_FIELD: 1})
