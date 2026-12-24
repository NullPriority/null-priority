import json
from unittest import TestCase

from common import keep_all, load_assets, make_session
from quorune.model import GameState
from quorune.zone_object_state import cards_used_to_craft


class CraftRetention(TestCase):
    def setUp(self):
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, mishra, zimone, players=2, seed=1124)
        keep_all(session)
        engine = self.engine = session.engine
        state = engine.state
        engine.permissions.invalidate_current()
        state.pending_decision = None
        blade = self.blade = next(c for c in state.cards.values() if c.owner == "A"
                                  and c.printed_name == "Tithing Blade // Consuming Sepulcher")
        material = self.material = next(c for c in state.cards.values()
                                        if c.owner == "A" and c.zone == "library"
                                        and "Creature" in engine.card_record(c).type_line)
        engine.move_card(blade.object_id, "battlefield", controller="A", log=False)
        engine.move_card(material.object_id, "graveyard", log=False)
        state.active_player = state.priority_player = "A"
        state.phase, state.step = "precombat_main", "main"
        state.stack.clear()
        state.players["A"].mana_pool.update({"C": 4, "B": 1})
        engine._activate("A", {"source": blade.ref, "ability": "craft_graveyard",
                               "cost_cards": [material.ref], "pay": "manual",
                               "payment": {"C": 4, "B": 1}})
        state.priority_player = None

    def checkpoint(self):
        return GameState.from_dict(json.loads(json.dumps(self.engine.state.to_dict())))

    def reexile(self, card):
        self.engine.move_card(card.object_id, "graveyard", log=False)
        self.engine.move_card(card.object_id, "exile", log=False)

    def test_repair282_integrated_craft_CraftRetention_checkpoint(self):
        paid = self.checkpoint().stack[-1].context["craft_materials"]
        self.assertEqual(paid, [{"object_id": self.material.object_id,
                                 "logical_object_id": self.material.logical_object_id}])
        self.engine._prepare_stack_resolution()
        restored = self.checkpoint()
        blade = restored.cards[self.blade.object_id]
        self.assertEqual(blade.annotations["craft_materials"], paid)
        self.assertEqual(cards_used_to_craft(restored, blade), (restored.cards[self.material.object_id],))
        self.reexile(self.material)
        self.assertEqual(cards_used_to_craft(self.engine.state, self.blade), ())
        self.engine.move_card(self.blade.object_id, "graveyard", log=False)
        self.assertNotIn("craft_materials", self.blade.annotations)

    def test_replaced_material(self):
        self.reexile(self.material)
        self.engine._prepare_stack_resolution()
        self.assertEqual(self.blade.zone, "battlefield")
        self.assertEqual(self.blade.annotations["craft_materials"], [])

    def test_replaced_source(self):
        self.reexile(self.blade)
        self.engine._prepare_stack_resolution()
        self.assertEqual(self.blade.zone, "exile")
        self.assertFalse(self.engine.state.stack)
