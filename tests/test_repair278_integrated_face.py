import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from quorune import morph
from quorune.manifest import library_face_down_annotations
from quorune.projection import StateProjector
from quorune.rules.casting import costs


class FaceIntegration(unittest.TestCase):
    def test_method(self):
        card = NS(face_down=True, annotations=library_face_down_annotations(cloaked=True))
        self.assertEqual(morph.public_face_down_method(card), "cloak")
        card.annotations[morph.EFFECT_FACE_DOWN_ANNOTATION] = {"schema_version": 1}
        self.assertIsNone(morph.public_face_down_method(card))

    def test_hidden_effect(self):
        host = Mock()
        host._card_visible.return_value = True
        item = NS(semantic_key="private", context={})
        card = NS(face_down=True)
        self.assertFalse(StateProjector._stack_touches_graveyard(host, item, card))
        host.stack_effects_resolver.assert_not_called()
        card.face_down = False
        host.stack_effects_resolver.return_value = [{"op": "mill"}]
        self.assertTrue(StateProjector._stack_touches_graveyard(host, item, card))

    def test_variant(self):
        host = Mock()
        host._mana_vector.side_effect = dict
        option = {"id": "morph+life-reduction:abc", "requirements": {"GENERIC": 3}}
        with patch.object(costs, "bind_granted_payment_mechanics", return_value=()), \
                patch.object(costs, "bind_hand_credit") as credit, \
                patch.object(costs, "apply_static_reductions", side_effect=StopIteration) as reduce:
            with self.assertRaises(StopIteration):
                costs._finalize_option(host, "A", NS(), option, NS(), (), (), {}, hint=True,
                    spend_context=None, has_x=False, cast_type_line="Creature", face_down_method="morph")
            credit.assert_not_called()
            self.assertEqual(reduce.call_args.kwargs["face_down_method"], "morph")
            self.assertNotIn("base_requirements", option)
