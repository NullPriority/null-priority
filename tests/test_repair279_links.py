import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from tests import test_closure273_join_exile as fixtures
from quorune import linked_ability_exile_state as links
from quorune.linked_exile_activation_model import LINKED_ACTIVATION_BINDING, self_descriptor_binding


class Printed(fixtures.PrintedLinks):
    def test_self_only(self):
        nested = f'This creature has "{self.local}"'
        writer, first, second = self.compile(self.trigger, nested + "\n" + self.local, layout="transform")
        pair = writer.effects[0][LINKED_ACTIVATION_BINDING]
        for reader in (first, second):
            self.assertEqual(pair, self_descriptor_binding(reader.handlers[0]))
        modal = self.compile(self.trigger, nested, layout="modal_dfc")
        self.assertNotIn(LINKED_ACTIVATION_BINDING, modal[0].effects[0])
        self.assertFalse(modal[1].exact)
        card = NS(object_id="d", ref="D", logical_object_id="d:1", annotations={},
                  zone="exile", is_token=False, is_spell_copy=False)
        host = NS(state=NS(cards={"d": card}))
        source = links.ContinuousObjectIdentity("s", "s:1")
        arrival = links.ExiledObjectIdentity("d", "D", "d:1")
        links.record_linked_ability_exile(host, source=source, ability_pair=pair, objects=(arrival,))
        for reader in (first, second):
            binding = self_descriptor_binding(reader.handlers[0])
            self.assertEqual((arrival,), links.current_linked_ability_exile(
                host, source=source, ability_pair=binding))
        self.assertEqual((), links.current_linked_ability_exile(host, source=source, ability_pair="other"))
        card.logical_object_id = "d:2"
        self.assertEqual((), links.current_linked_ability_exile(host, source=source, ability_pair=pair))

    def test_repair279_links_Printed_atomic(self):
        cards = {key: NS(object_id=key, ref=key, logical_object_id="same", annotations={},
                         zone="exile", is_token=False, is_spell_copy=False) for key in ("a", "b")}
        host = NS(state=NS(cards=cards))
        source = links.ContinuousObjectIdentity("s", "s:1")
        with self.assertRaises(links.GameRuleError):
            links.record_linked_ability_exile(host, source=source, ability_pair="pair",
                objects=[links.ExiledObjectIdentity(key, key, "same") for key in cards])
        self.assertTrue(all(not card.annotations for card in cards.values()))
        with patch.object(links, "ZoneTransitionOwner") as move:
            with self.assertRaises(links.GameRuleError):
                links.exile_batch_for_linked_ability(host, cards=[cards["a"]] * 2,
                    source=source, ability_pair="pair", reason="test")
            move.assert_not_called()
