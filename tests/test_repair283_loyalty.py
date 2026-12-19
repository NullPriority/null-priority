from types import SimpleNamespace
from unittest import TestCase

from common import keep_all, load_assets, make_session
from quorune.abilities import parse_activated_abilities
from quorune.entry_counter_model import EffectEntryCounter, EntryCounterError, IntrinsicEntryCounter
from quorune.rules.activation.model import ActivationProposalError
from quorune.rules.activation_costs import craft_materials
from quorune.semantic_runtime.zone_replacements import _compleated_counters


class EntryAndCraft(TestCase):
    def test_single_reduction(self):
        fact = {"object": "stack1", "count": 2}
        card = SimpleNamespace(logical_object_id="stack1", annotations={"compleated_life_symbols": fact})
        printed = IntrinsicEntryCounter("loyalty", 3, "planeswalker", "306.5b")
        bonus = EffectEntryCounter("loyalty", 1, "A", "p1", "test", "planeswalker")
        other = EffectEntryCounter("charge", 2, "B", "p2", "test")

        def preview():
            return _compleated_counters(card, {"keywords": ["Compleated"]}, (printed,),
                                        (other, bonus, bonus), ("planeswalker",))

        intrinsic, effects = preview()
        self.assertEqual(intrinsic[0].amount, 0)
        self.assertEqual(effects, (other, bonus))
        self.assertEqual(preview(), (intrinsic, effects))
        self.assertEqual(printed.amount, 3)
        fact["object"] = card.logical_object_id = ""
        with self.assertRaises(EntryCounterError):
            preview()

    def setUpCraft(self):
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, mishra, zimone, players=2, seed=1124)
        keep_all(session)
        engine = session.engine
        state = engine.state
        engine.permissions.invalidate_current()
        state.pending_decision = None
        blade = next(c for c in state.cards.values() if c.owner == "A"
                     and c.printed_name == "Tithing Blade // Consuming Sepulcher")
        material = next(c for c in state.cards.values() if c.owner == "A" and c.zone == "library"
                        and "Creature" in engine.card_record(c).type_line)
        engine.move_card(blade.object_id, "battlefield", controller="A", log=False)
        engine.move_card(material.object_id, "graveyard", log=False)
        state.active_player = "A"
        state.priority_player = None
        state.phase, state.step = "precombat_main", "main"
        state.stack.clear()
        state.players["A"].mana_pool.update({"C": 4, "B": 1})
        return session, blade, material

    def test_public_craft(self):
        session, blade, material = self.setUpCraft()
        engine = session.engine
        engine._grant_priority("A")
        engine.pump()
        command = {"a": "x", "source": blade.ref, "ability": "craft_graveyard",
                   "cost_cards": [material.ref], "pay": "manual", "payment": {"C": 4, "B": 1}}
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertFalse(session.act("pilot:A", dict(command, cost_cards=[blade.ref])).ok)
        self.assertEqual(session.engine.state.cards[blade.object_id].zone, "battlefield")
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        state = session.engine.state
        paid = state.cards[material.object_id]
        self.assertEqual(paid.zone, "exile")
        self.assertEqual(state.stack[-1].context["craft_materials"], [
            {"object_id": paid.object_id, "logical_object_id": paid.logical_object_id}])

    def test_mixed_materials(self):
        session, blade, material = self.setUpCraft()
        engine = session.engine
        artifact = next(c for c in engine.state.cards.values() if c.owner == "A"
                        and c.zone == "library" and "Artifact" in engine.card_record(c).type_line
                        and "Creature" not in engine.card_record(c).type_line)
        engine.move_card(artifact.object_id, "battlefield", controller="A", log=False)
        routes = parse_activated_abilities(card_name="Workshop", oracle_text="Craft with artifact and a creature {2}")
        route = next(a for a in routes if [c.zone for c in a.choices] == ["battlefield", "graveyard"])
        refs = [artifact.ref, material.ref]
        self.assertEqual(craft_materials(engine, "A", blade, route, {"cost_cards": refs}),
                         tuple((c.object_id, c.logical_object_id) for c in (artifact, material)))
        with self.assertRaises(ActivationProposalError):
            craft_materials(engine, "A", blade, route, {"cost_cards": refs[::-1]})
