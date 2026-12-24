"""CR 704.5x/y distinguish absent from ineligible protectors during combat."""

from dataclasses import replace
import unittest

from common import keep_all, load_assets, make_session
from quorune.record import authoritative_state_hash
from quorune.state_based_actions import (
    PermanentSnapshot,
    evaluate_permanent_state_based_actions,
    evaluate_state_based_actions,
)


class BattleProtectorBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.left, cls.right = load_assets()
        cls.addClassCleanup(cls.db.close)
        cls.prepared = {}

    def scene(self, *, siege, attacker="C"):
        session = make_session(
            self.db, self.left, self.right, seed=704551,
            prepared_rules_by_players=self.prepared,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        attacker_ref, = engine.create_token(
            attacker, name="Boundary attacker",
            characteristics={"type_line": "Token Creature", "power": "2", "toughness": "2"},
        )
        battle_ref, = engine.create_token(
            "A", name="Boundary battle",
            characteristics={"type_line": "Token Battle — Siege" if siege else "Token Battle",
                             "defense": "3"},
            **({"battle_protector": "B"} if siege else {}),
        )
        by_ref = {card.ref: card for card in engine.state.cards.values()}
        engine.state.combat.attackers[by_ref[attacker_ref].object_id] = battle_ref
        return engine, by_ref[battle_ref]

    def test_missing_typeless_waits_until_last_attacker_leaves(self):
        for absent in (None, "B"):
            with self.subTest(absent=absent):
                engine, battle = self.scene(siege=False)
                engine.state.players["B"].in_game = False
                battle.battle_protector = absent
                before = authoritative_state_hash(engine.state)
                self.assertIsNone(engine._repair_battle_protectors())
                self.assertEqual(before, authoritative_state_hash(engine.state))
                engine.state.combat.attackers.clear()
                self.assertEqual("changed", engine._repair_battle_protectors())
                self.assertEqual(("A", "battlefield"), (battle.battle_protector, battle.zone))
                self.assertIsNone(engine._repair_battle_protectors())
                self.assertIsNone(engine.state.pending_decision)

    def test_ineligible_active_protector_is_repaired_during_attack(self):
        engine, battle = self.scene(siege=False)
        battle.battle_protector = "B"
        self.assertEqual("changed", engine._repair_battle_protectors())
        self.assertEqual("A", battle.battle_protector)
        self.assertIsNone(engine._repair_battle_protectors())
        self.assertTrue(engine.state.combat.attackers)

    def test_controller_only_siege_choice_is_atomic(self):
        engine, battle = self.scene(siege=True)
        self.assertIsNone(engine._repair_battle_protectors())
        battle.battle_protector = "A"
        self.assertEqual("waiting", engine._repair_battle_protectors())
        decision = engine.state.pending_decision
        self.assertEqual(("A",), tuple(decision.actors))
        self.assertEqual(["B", "C", "D"], decision.payload_by_actor["A"]["protectors"])
        capability, = (cap for cap in engine.state.capabilities.values()
                       if cap.decision_id == decision.decision_id
                       and cap.principal == "pilot:A" and not cap.consumed)
        for principal, choice in (("pilot:C", "D"), ("pilot:A", "A")):
            before = authoritative_state_hash(engine.state)
            result = engine.try_submit(token=capability.token, principal=principal,
                                       action="choose", payload={"protector": choice})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        result = engine.try_submit(token=capability.token, principal="pilot:A",
                                   action="choose", payload={"protector": "D"})
        self.assertTrue(result.ok, result.summary)
        current = engine.state.cards[battle.object_id]
        self.assertEqual(("battlefield", "D"), (current.zone, current.battle_protector))
        self.assertIsNone(engine._repair_battle_protectors())

    def test_no_candidate_fallback_distinguishes_missing_and_ineligible(self):
        # The absence of alternatives does not cancel the attack exception.
        for protector in ("B", "A"):
            with self.subTest(protector=protector):
                engine, battle = self.scene(siege=True, attacker="A")
                battle.battle_protector = protector
                for seat in "BCD":
                    engine.state.players[seat].in_game = False
                if protector == "B":
                    self.assertIsNone(engine._repair_battle_protectors())
                    self.assertEqual("battlefield", battle.zone)
                    engine.state.combat.attackers.clear()
                self.assertEqual("changed", engine._repair_battle_protectors())
                self.assertEqual("graveyard", battle.zone)
                self.assertIn(battle.object_id, engine.state.players[battle.owner].zones["graveyard"])
                self.assertIsNone(engine.state.pending_decision)
                self.assertIsNone(engine._repair_battle_protectors())

    def test_repair_choice_rejects_stale_candidates_even_if_selection_still_legal(self):
        engine, battle = self.scene(siege=True)
        engine.state.combat.attackers.clear()
        battle.battle_protector = None
        self.assertEqual("waiting", engine._repair_battle_protectors())
        decision = engine.state.pending_decision
        capability, = (cap for cap in engine.state.capabilities.values()
                       if cap.decision_id == decision.decision_id
                       and cap.principal == "pilot:A" and not cap.consumed)
        engine.state.players["B"].in_game = False
        before = authoritative_state_hash(engine.state)
        result = engine.try_submit(token=capability.token, principal="pilot:A",
                                   action="choose", payload={"protector": "C"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertIsNone(engine.state.cards[battle.object_id].battle_protector)


class AttachmentBoundaries(unittest.TestCase):
    def test_attachment_dispositions_share_one_snapshot(self):
        # CR 704.5m/n/p. One object may qualify for both removal and detachment.
        aura = PermanentSnapshot(
            "aura", card_types=frozenset({"enchantment"}), subtypes=frozenset({"aura"}),
            attached_to="target", attachment_legal=True,
        )
        fort = replace(aura, object_id="fort", card_types=frozenset({"artifact"}),
                       subtypes=frozenset({"fortification"}))
        equipment = replace(fort, object_id="equipment", subtypes=frozenset({"equipment"}))
        rows = (
            aura, fort, equipment,
            replace(aura, object_id="illegal", attachment_legal=False),
            replace(aura, object_id="loose", attached_to=None),
            replace(aura, object_id="both", card_types=frozenset({"creature", "enchantment"}),
                    toughness=2),
            replace(fort, object_id="wrong-land", attachment_legal=False),
            replace(equipment, object_id="wrong-body", attachment_legal=False),
            replace(equipment, object_id="animated", card_types=frozenset({"artifact", "creature"}),
                    toughness=1),
            replace(fort, object_id="ordinary", subtypes=frozenset()),
            replace(fort, object_id="battle", card_types=frozenset({"battle"}), defense=2),
            replace(aura, object_id="phased", phased_out=True, attached_to=None),
        )
        reference = evaluate_permanent_state_based_actions(rows)
        self.assertEqual(("both", "illegal", "loose"), reference.put_in_graveyard)
        self.assertEqual(("animated", "battle", "ordinary", "wrong-body", "wrong-land"),
                         reference.detach)
        for presentation in (rows, rows[::-1], iter(rows)):
            self.assertEqual(reference, evaluate_state_based_actions(
                permanents=presentation, objects=(),
            ))
