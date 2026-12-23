import scenario_protocol_fixture as scenario
import unittest

from tests import test_combat_declaration_costs as costs
from quorune.combat_relationship_state import BlockDeclarationAssignment, CombatCounts
from quorune.rules.attacking_card_entry import AttackingEntryRecipient, commit_attacking_entry


class CombatHistory(unittest.TestCase):
    fixture = costs.CombatDeclarationCostTests
    make_combat_session = fixture.make_combat_session
    creature = staticmethod(fixture.creature)
    colorless_land = staticmethod(fixture.colorless_land)

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = costs.load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_automatic_goad(self):
        for required in (True, False):
            session = self.make_combat_session(50607)
            engine = session.engine
            card = self.creature(engine, "A", "Tapped", keywords=("Haste",))
            card.tapped = True
            if required:
                engine.apply_effect({"op": "goad", "card": card.ref}, actor="B")
            engine._issue_attackers()
            self.assertTrue(engine.state.combat.attackers_declared)
            events = [event for event in engine.state.events if event.code == "combat.attack"]
            self.assertEqual(int(required), len(events))
            if required:
                self.assertEqual([card.ref], events[0].details["required_attackers"])
                self.assertEqual({}, events[0].details["attackers"])

    def test_entry_after_attack(self):
        session = self.make_combat_session(50605)
        engine = session.engine
        lead = self.creature(engine, "A", "Lead", keywords=("Haste",))
        engine._issue_attackers()
        result = scenario.accepted_action(self, session.act, "pilot:A", {"a": "attack", "atk": {lead.ref: "B"}})
        extra = self.creature(engine, "A", "Reinforcement")
        commit_attacking_entry(engine, extra, AttackingEntryRecipient("C", None))
        event = next(event for event in engine.state.events if event.code == "combat.attack")
        self.assertEqual(1, event.details["declared_attackers"])
        self.assertEqual({lead.ref: "B"}, event.details["attackers"])
        self.assertEqual(2, CombatCounts.live(engine.state.combat).attackers)

    def test_blocks_across_decisions(self):
        for size in (1, 2):
            session, attacker, blockers, _, command = self.fixture._block_payment_fixture(self, taxed=False)
            command["blocks"] = {card.ref: attacker.ref for card in blockers[:size]}
            result = scenario.accepted_action(self, session.act, "pilot:B", command)
            event = next(event for event in session.state.events if event.code == "combat.block")
            self.assertEqual(size, event.details["declared_blockers_so_far"])
            edges = tuple(BlockDeclarationAssignment("other", oid) for oid in ("a", "b"))
            self.assertEqual(size + 1, session.engine._declared_blocker_count(edges))
