"""Synthetic current-keyword controls. No card capability is granted here."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.combat_damage_assignment import CombatDamageAssignmentError
from quorune.errors import GameRuleError
from quorune.rules.banding import banding_offer, prepare_attack_bands
from test_impl242_25 import combat, proposal


STRIKE = "Bands with other creatures with first strike"
LIFE = "Bands with other creatures with lifelink"


def positions(attacking, leader, partner, other=()):
    snapshot = combat([], attacking=attacking)
    source, *members = snapshot.participants
    members = tuple(
        replace(card, keywords=keys)
        for card, keys in zip(members, (leader, partner, other), strict=True)
    )
    return replace(snapshot, participants=(source, *members))


class LiveQualityTests(unittest.TestCase):
    def test_qualified_pair_on_either_side_can_assign_all_to_unmatched_creature(self):
        for attacking, chooser, owner in ((True, "B", "A"), (False, "A", "B")):
            with self.subTest(attacking=attacking):
                state = positions(attacking, (STRIKE, "First Strike"), ("First Strike",))
                for seat in "ABCD":
                    self.assertEqual(seat == chooser, bool(proposal(state, seat).sources))
                decision = proposal(state, chooser)
                option = decision.projected_options()["source"]
                self.assertEqual(owner, option["source_controller"])
                self.assertEqual(chooser, option["assignment_controller"])
                self.assertEqual(["leader", "partner", "other"], option["targets"])
                before = decision.proposal_id
                with self.assertRaises(CombatDamageAssignmentError):
                    decision.validate([{"source": "source", "target": "stale", "amount": 7}])
                split = decision.validate([{"source": "source", "target": "other", "amount": 7}])
                self.assertEqual([("other", 7)], [(row.target, row.amount) for row in split])
                self.assertEqual(before, proposal(state, chooser).proposal_id)

    def test_live_qualities_are_exact_and_must_cover_both_distinct_members(self):
        for leader, partner in (
            ((STRIKE,), ("First Strike",)),
            ((STRIKE, "First Strike"), ("Double Strike",)),
            ((STRIKE, "First Strike"), ("First Strike 2",)),
            (("First Strike",), ("First Strike",)),
            (("Bands with other creatures with unknown", "unknown"), ("unknown",)),
            ((LIFE, "Lifelink"), ()),  # The source itself has lifelink.
        ):
            for attacking, owner in ((True, "A"), (False, "B")):
                with self.subTest(leader=leader, partner=partner, attacking=attacking):
                    state = positions(attacking, leader, partner)
                    for seat in "ABCD":
                        self.assertEqual(seat == owner, bool(proposal(state, seat).sources))

    def test_mixed_pairs_may_transfer_choice_without_a_single_legal_band(self):
        state = positions(False, (LIFE, STRIKE, "Lifelink", "First Strike"),
                          ("First Strike",), ("Lifelink",))
        self.assertIn("source", proposal(state, "A").projected_options())
        cards = {
            member.reference: SimpleNamespace(
                ref=member.reference, object_id=member.object_id,
                logical_object_id=member.logical_object_id, keywords=member.keywords,
            )
            for member in state.participants[1:]
        }
        host = SimpleNamespace(
            state=SimpleNamespace(active_player="A"),
            _resolve_object=lambda actor, ref, zones: cards[ref],
            _combat_keywords=lambda card: card.keywords,
        )
        candidates = [{"id": key} for key in cards]
        chosen = [(card, {"target": "B"}) for card in cards.values()]
        offer = banding_offer(host, candidates)
        self.assertEqual(["leader"], offer["banding_attackers"])
        self.assertEqual(["leader", "partner", "other"], [row["value"] for row in offer["rows"]])
        for row in offer["rows"]:
            self.assertEqual(["leader"], [entry["value"] for entry in row["options"]])
        for ref in ("partner", "other"):
            pair = ["leader", ref]
            self.assertEqual(
                prepare_attack_bands(host, chosen, [pair]),
                prepare_attack_bands(host, chosen, dict.fromkeys(pair, "leader")),
            )
        for raw in ([list(cards)], dict.fromkeys(cards, "leader")):
            with self.assertRaises(GameRuleError):
                prepare_attack_bands(host, chosen, raw)

        # An offer isn't authorization. Recompute at submit after losing one keyword.
        cards["leader"].keywords -= {"first strike"}
        with self.assertRaises(GameRuleError):
            prepare_attack_bands(host, chosen, [["leader", "partner"]])
        updated = banding_offer(host, candidates)
        self.assertEqual([], updated["rows"][1]["options"])
        self.assertTrue(prepare_attack_bands(host, chosen, [["leader", "other"]]))
        cards["partner"].keywords |= {"lifelink"}
        group, = prepare_attack_bands(host, chosen, dict.fromkeys(cards, "leader"))
        self.assertEqual(set(cards), {oid for oid, _ in group.members})

    def test_shared_combatants_only_qualify_against_the_same_damage_source(self):
        for attacking, chooser, owner in ((True, "B", "A"), (False, "A", "B")):
            with self.subTest(attacking=attacking):
                state = positions(attacking, (LIFE, "Lifelink"), ("Lifelink",))
                source = state.participants[0]
                second = replace(source, object_id="second", logical_object_id="second@1",
                                 reference="second")
                attacks = state.attacks
                blocked = state.was_blocked
                if attacking:
                    attacks += (replace(attacks[0], source_object_id="second"),)
                    blocked |= {"second"}

                def retarget(pair):
                    if attacking:
                        return replace(pair, attacker_object_id="second")
                    return replace(pair, blocker_object_id="second")

                leader, partner, unmatched = state.blocks
                split = replace(
                    state, participants=(*state.participants, second), attacks=attacks,
                    was_blocked=blocked, blocks=(leader, retarget(partner), unmatched),
                )
                self.assertFalse(proposal(split, chooser).sources)
                self.assertEqual({"source", "second"}, set(proposal(split, owner).projected_options()))
                joined = replace(split, blocks=(*split.blocks, retarget(leader)))
                self.assertEqual({"second"}, set(proposal(joined, chooser).projected_options()))
                self.assertEqual({"source"}, set(proposal(joined, owner).projected_options()))
                self.assertEqual({"leader", "partner"},
                                 set(proposal(joined, chooser).projected_options()["second"]["targets"]))
                self.assertEqual({"leader", "other"},
                                 set(proposal(joined, owner).projected_options()["source"]["targets"]))
                with self.assertRaises(CombatDamageAssignmentError):
                    proposal(joined, chooser).validate([
                        {"source": "second", "target": "other", "amount": 7},
                    ])
                with self.assertRaises(CombatDamageAssignmentError):
                    proposal(joined, owner).validate([
                        {"source": "second", "target": "leader", "amount": 7},
                    ])
                self.assertEqual({"source", "second"}, set(proposal(split, owner).projected_options()))
