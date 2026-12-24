"""CR 702.22j/k/m through the immutable damage proposal boundary."""
from dataclasses import replace
import unittest

from quorune.combat_damage_assignment import (
    CombatDamageAssignmentError, build_combat_damage_assignment_proposal,
)
from quorune.combat_damage_snapshot import (
    CombatAttackRelationship, CombatBlockRelationship, CombatDamageParticipant,
    CombatDamageRecipient, CombatDamageSnapshot,
)


FLIERS = "Bands with other creatures with flying"
LEGENDS = "Bands with other legendary creatures"


def proposal(snapshot, seat):
    return build_combat_damage_assignment_proposal(snapshot=snapshot, seat=seat)


def combat(grants, *, attacking=True, leader_flies=True, partner_flies=True,
           partner_legend=False):
    def creature(ref, keywords, legendary=False):
        return CombatDamageParticipant(
            ref, ref, ("C" if attacking else "A"), 1, 5, 0,
            keywords, False, legendary=legendary,
        )

    source = CombatDamageParticipant(
        "source", "source", "A" if attacking else "B", 7, 5, 0,
        frozenset({"lifelink"}), True, logical_object_id="source@1",
    )
    group = (
        creature("leader", tuple(grants) + (("Flying",) if leader_flies else ()), True),
        creature("partner", ("Flying",) if partner_flies else (), partner_legend),
        creature("other", ()),
    )
    target = CombatDamageRecipient("B", "player:B", "B", "player", True)
    attackers = (source,) if attacking else group
    attacks = tuple(CombatAttackRelationship(c.object_id, target) for c in attackers)
    pairs = tuple(
        CombatBlockRelationship("source", c.object_id) if attacking
        else CombatBlockRelationship(c.object_id, "source")
        for c in group
    )
    return CombatDamageSnapshot(
        "step-1", 0, False, "A", (source, *group), attacks, pairs,
        frozenset(c.object_id for c in attackers),
    )


class BandChoiceTests(unittest.TestCase):
    def check_split(self, snapshot, chooser, controller):
        for seat in "ABCD":
            if seat != chooser:
                self.assertEqual({}, proposal(snapshot, seat).projected_options())
        choice = proposal(snapshot, chooser)
        self.assertEqual({
            "power": 7, "targets": ["leader", "partner", "other"],
            "source_controller": controller, "assignment_controller": chooser,
        }, choice.projected_options()["source"])
        before = choice.proposal_id
        split = [
            {"source": "source", "target": "partner", "amount": 2},
            {"source": "source", "target": "other", "amount": 5},
        ]
        with self.assertRaises(CombatDamageAssignmentError):
            choice.validate([split[0], dict(split[1], target="other@old")])
        self.assertEqual(before, choice.proposal_id)
        self.assertEqual({"partner": 2, "other": 5},
                         {a.target: a.amount for a in choice.validate(split)})
        self.assertEqual(before, proposal(snapshot, chooser).proposal_id)

    def test_defender_instead_of_teammate_divides_among_all_blockers(self):
        for grant in ("Banding", FLIERS):
            with self.subTest(grant=grant):
                self.check_split(combat([grant]), "B", "A")
        for flag in ("leader_flies", "partner_flies"):
            isolated = combat([FLIERS], **{flag: False})
            self.assertIn("source", proposal(isolated, "A").projected_options())
            self.assertFalse(proposal(isolated, "B").sources)

    def test_active_player_divides_blocker_damage_until_ability_loss(self):
        for grant in ("Banding", FLIERS):
            snapshot = combat([grant], attacking=False)
            self.check_split(snapshot, "A", "B")
            source, leader, *rest = snapshot.participants
            stripped = replace(leader, keywords=frozenset({"flying"}))
            updated = replace(snapshot, participants=(source, stripped, *rest))
            self.assertFalse(proposal(updated, "A").sources)
            self.assertEqual("B", proposal(updated, "B").sources[0].controller)

    def test_duplicate_grants_collapse_until_last_copy_leaves(self):
        for grant in ("Banding", FLIERS):
            grants = [grant, grant]
            double = proposal(combat(grants), "B")
            grants.pop()
            single = proposal(combat(grants), "B")
            self.assertEqual(1, len(single.sources))
            self.assertEqual(single.proposal_id, double.proposal_id)
            self.assertEqual(single.projected_options(), double.projected_options())
            grants.pop()
            self.assertFalse(proposal(combat(grants), "B").sources)
            self.assertIn("source", proposal(combat(grants), "A").projected_options())

    def test_different_grants_keep_independent_qualified_partners(self):
        for flies, legendary, remaining in ((True, False, LEGENDS), (False, True, FLIERS)):
            flags = dict(partner_flies=flies, partner_legend=legendary)
            self.check_split(combat([LEGENDS, FLIERS], **flags), "B", "A")
            self.assertFalse(proposal(combat([remaining], **flags), "B").sources)

    def test_battle_protector_or_successor_instead_of_battle_controller(self):
        snapshot = combat(["Banding"])
        for active, seat in ((True, "B"), (False, "D")):
            recipient = CombatDamageRecipient(
                "siege", "siege@1", "A", "battle", True, object_id="siege-id",
                defending_player="B", defender_active=active, defending_choice_player=seat,
            )
            updated = replace(snapshot, attacks=(CombatAttackRelationship("source", recipient),))
            self.check_split(updated, seat, "A")

    def test_declaration_requires_one_common_quality_and_matches_offer(self):
        from types import SimpleNamespace
        from quorune.errors import GameRuleError
        from quorune.rules.banding import banding_offer, prepare_attack_bands

        group = combat([FLIERS, LEGENDS]).participants[1:]
        leader, partner, other = group
        other = replace(other, legendary=True)
        cards = {
            c.reference: SimpleNamespace(
                ref=c.reference, logical_object_id=c.logical_object_id,
                object_id=c.object_id, legendary=c.legendary, keywords=c.keywords,
            )
            for c in (leader, partner, other)
        }
        host = SimpleNamespace(
            state=SimpleNamespace(active_player="A"),
            _resolve_object=lambda actor, ref, zones: cards[ref],
            _combat_keywords=lambda card: card.keywords,
            _effective_card_data=lambda card: {"type_line": "legendary" if card.legendary else ""},
            _type_parts=lambda line: (set(), set(), set(line.split())),
        )
        offer = banding_offer(host, [{"id": ref} for ref in cards])
        self.assertEqual(["leader"], offer["legendary_band_leaders"])
        self.assertEqual([["leader"]] * 3,
                         [[o["value"] for o in row["options"]] for row in offer["rows"]])
        chosen = [(card, {"target": "B"}) for card in cards.values()]
        for ref in ("partner", "other"):
            band, = prepare_attack_bands(host, chosen, {"leader": "leader", ref: "leader"})
            self.assertEqual({"leader", ref}, {oid for oid, _ in band.members})
        for invalid in ([list(cards)], dict.fromkeys(cards, "leader")):
            with self.assertRaises(GameRuleError):
                prepare_attack_bands(host, chosen, invalid)

    def test_nonlegendary_grant_requires_leader_to_match_too(self):
        snapshot = combat(["Bands with other nonlegendary creatures"])
        # Both partners qualify but the leader is itself legendary.
        self.assertIn("source", proposal(snapshot, "A").projected_options())
        self.assertFalse(proposal(snapshot, "B").sources)
        source, leader, partner, other = snapshot.participants
        ordinary = replace(leader, legendary=False)
        updated = replace(snapshot, participants=(source, ordinary, partner, other))
        self.check_split(updated, "B", "A")

    def test_blink_removes_member_from_projection_and_block_expansion_together(self):
        from types import SimpleNamespace
        from quorune.banding_model import AttackBand, projected_attack_bands
        from quorune.rules.banding import expanded_block_pairs

        band = AttackBand((("z", "z@0"), ("a", "a@1"), ("m", "m@2")))
        combat_state = SimpleNamespace(
            attack_bands=(band,), attackers={"a": "B", "m": "B", "z": "B"},
        )
        cards = {
            oid: SimpleNamespace(object_id=oid, logical_object_id=logical, ref="ref-" + oid)
            for oid, logical in band.members
        }
        host = SimpleNamespace(state=SimpleNamespace(combat=combat_state, cards=cards))
        blocker = SimpleNamespace(ref="wall", object_id="wall-1")
        pairs = [(blocker, cards["z"])]
        for expected in (["ref-a", "ref-m", "ref-z"], ["ref-a", "ref-z"]):
            self.assertEqual([expected], projected_attack_bands(combat_state, cards))
            self.assertEqual(expected, [card.ref for _, card in expanded_block_pairs(host, pairs)])
            cards["m"].logical_object_id = "m@3"
