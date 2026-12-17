import unittest

from quorune.carddb_characteristics import custom_copyable_characteristics, copiable_card_characteristics
from quorune.model import CardInstance
from quorune.object_query import object_query_result


class IntegratedCopy(unittest.TestCase):
    def test_wording(self):
        card = CardInstance("a", "a", "id", "A", "P1", "P2", "battlefield")
        base = dict(oracle_text="Flying", printed_text="Haste", copyright="Artist")
        card.annotations["token_characteristics"] = base
        card.annotations["copy_overrides"] = {"CopyrightNotice": "Publisher"}
        for result in (custom_copyable_characteristics(card),
                       copiable_card_characteristics(card, None, base)):
            self.assertEqual(result["oracle_text"], "Flying")
            self.assertTrue(result.keys().isdisjoint({"printed_text", "copyright", "CopyrightNotice"}))

    def test_repair278_integrated_copy_IntegratedCopy_command(self):
        def project(card):
            return object_query_result(card, {}, type_parts=((), (), ()),
                                       known_to_actor=True, attached_to_ref=None).controller

        card = CardInstance("a", "a", "id", "A", "P1", "P2", "command", is_commander=True)
        self.assertIsNone(project(card))
        emblem = CardInstance("b", "b", "id", "B", "P1", "P1", "command", object_kind="emblem")
        self.assertEqual(project(emblem), "P1")

        from quorune.schemes import Exposure, Function, SchemeText
        from tests.test_vanguard_avatar import open_game

        text = SchemeText(True, ((Function.STATIC, "bonus"),), "id", extra_maximum=1)
        scheme = text.projection(Exposure("source", "P2", "uid"), "Scheme")
        self.assertEqual(project(scheme), "P2")
        table = open_game()
        avatars = [c for c in table.host.state.cards.values() if c.zone == "command"]
        self.assertTrue(avatars)
        for avatar in avatars:
            self.assertEqual(project(avatar), avatar.owner)
