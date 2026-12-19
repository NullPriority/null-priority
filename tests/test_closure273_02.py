import unittest
from dataclasses import replace
from unittest.mock import patch

from priority_counter_fixture import isolated_counter


class ZoneRestrictions(unittest.TestCase):
    def test_mixed_arrivals(self):
        fixture = isolated_counter(self)
        engine = fixture.session(27302, players=2).engine
        sorcery = next(c for c in engine.state.cards.values()
                       if c.owner == "A" and c.zone in {"library", "hand"}
                       and "sorcery" in engine._type_parts(engine.card_record(c).type_line)[0])
        creature = fixture.card(engine, "B", "Birds of Paradise")
        for card in (sorcery, creature):
            engine.move_card(card.object_id, "hand", log=False)
        hand = list(engine.state.players["A"].zones["hand"])
        before = sorcery.logical_object_id
        engine.move_card(sorcery.object_id, "battlefield", log=False)
        self.assertEqual(before, sorcery.logical_object_id)
        engine._move_cards_simultaneously(
            [(c.object_id, "battlefield") for c in (sorcery, creature)], reason="return",
        )
        self.assertEqual(("hand", before), (sorcery.zone, sorcery.logical_object_id))
        self.assertEqual(hand, engine.state.players["A"].zones["hand"])
        self.assertEqual("battlefield", creature.zone)

    def test_command_restrictions(self):
        fixture = isolated_counter(self)
        engine = fixture.session(27303, players=2).engine
        card = next(c for c in engine.state.cards.values() if c.zone == "command" and c.owner == "A")
        before = card.logical_object_id
        original = engine.card_db.by_oracle_id
        for line in ("Phenomenon", "Plane — Test", "Scheme", "Vanguard", "Conspiracy"):
            def lookup(oid):
                return replace(original(oid), type_line=line) if oid == card.oracle_id else original(oid)

            with self.subTest(line=line), patch.object(engine.card_db, "by_oracle_id", side_effect=lookup):
                engine.move_card(card.object_id, "hand", log=False)
                engine._move_cards_simultaneously([(card.object_id, "exile")], reason="exile")
                self.assertEqual(("command", before), (card.zone, card.logical_object_id))
        from quorune.replacement.ordering import ReplacementChoiceRequired
        with self.assertRaises(ReplacementChoiceRequired):
            engine.move_card(card.object_id, "hand", log=False)
        engine.move_card(card.object_id, "exile", log=False)
        self.assertEqual("exile", card.zone)
