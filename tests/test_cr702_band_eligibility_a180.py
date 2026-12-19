"""CR 702.22. Check attack and damage consumers against the same current facts."""

import unittest
from types import SimpleNamespace

from quorune.banding_model import (
    LEGENDARY_BANDING, band_member_ids, combat_assignment_actor,
    projected_attack_bands,
)
from quorune.continuous_effects import keyword_is_removed
from quorune.errors import GameRuleError
from quorune.keyword_abilities import normalized_characteristic_keywords
from quorune.rules.banding import banding_offer, expanded_block_pairs, prepare_attack_bands


class BandFactsTests(unittest.TestCase):
    def setUp(self):
        self.cards = {}
        self.combat = SimpleNamespace(attackers={}, attack_bands=())
        self.host = SimpleNamespace(
            state=SimpleNamespace(active_player="A", cards=self.cards, combat=self.combat),
            _resolve_object=lambda seat, ref, zones: self.cards[ref],
            _combat_keywords=lambda card: card.keywords,
            _effective_card_data=lambda card: {"type_line": "legendary" if card.legendary else "ordinary"},
            _type_parts=lambda line: ((), (), {line}),
        )

    def unit(self, ref, *keywords, legendary=False, controller="A"):
        card = SimpleNamespace(
            object_id=ref, ref=ref, logical_object_id=ref + "@1", controller=controller,
            keywords=normalized_characteristic_keywords({"keywords": keywords}),
            legendary=legendary,
        )
        self.cards[ref] = card
        return card

    def offer(self):
        return banding_offer(self.host, [{"id": ref} for ref in self.cards])

    def declare(self, groups, *, targets=None):
        chosen = [(card, {"target": (targets or {}).get(ref, "B")}) for ref, card in self.cards.items()]
        return prepare_attack_bands(self.host, chosen, groups)

    def test_current_leader_offers_and_both_wire_forms_agree(self):
        # 702.22a-c,m. An ineligible bearer is not itself legendary.
        self.unit("false", LEGENDARY_BANDING)
        self.unit("guest", legendary=True)
        self.assertIsNone(self.offer())
        with self.assertRaises(GameRuleError):
            self.declare([["false", "guest"]])
        self.unit("hero", "Banding", "banding")
        self.unit("lord", LEGENDARY_BANDING, LEGENDARY_BANDING, legendary=True)
        self.unit("peer", legendary=True)
        offer = self.offer()
        self.assertEqual(["hero", "lord"], offer["banding_attackers"])
        self.assertEqual(["lord"], offer["legendary_band_leaders"])
        options = {row["value"]: [v["value"] for v in row["options"]] for row in offer["rows"]}
        self.assertEqual(["hero"], options["false"])
        self.assertEqual(["hero", "lord"], options["guest"])
        expected = self.declare([["hero", "false"], ["peer", "lord", "guest"]])
        self.assertEqual(2, len(expected))
        self.assertEqual(expected, self.declare({
            "guest": "lord", "peer": "lord", "false": "hero", "lord": "lord", "hero": "hero",
        }))
        self.assertEqual(expected, self.declare([["guest", "lord", "peer"], ["false", "hero"]]))
        for raw in (
            [["hero", "lord", "guest"]],  # two guests and hero is not legendary
            [["hero", "guest"], ["lord", "guest"]],
            [["lord", "false"]],
            {"guest": "guest", "lord": "guest"},
            {"guest": "lord"},
            {"hero": "hero", "guest": "hero", "false": "hero"},
        ):
            with self.subTest(raw=raw), self.assertRaises(GameRuleError):
                self.declare(raw)
        self.assertEqual((), self.combat.attack_bands)

    def test_same_attack_target_not_just_same_defending_seat(self):
        # 702.22d. Distinct attacked permanents still cannot share a band.
        self.unit("hero", "banding")
        self.unit("other")
        for raw in ([["hero", "other"]], {"hero": "hero", "other": "hero"}):
            for target in ("B", "walker", "battle"):
                with self.subTest(target=target, raw=raw):
                    self.assertEqual(1, len(self.declare(raw, targets=dict(hero=target, other=target))))
                    with self.assertRaises(GameRuleError):
                        self.declare(raw, targets=dict(hero=target, other="different"))
        self.assertEqual({}, self.combat.attackers)

    def test_block_expansion_and_projection_use_identical_live_members(self):
        # 702.22e-h. A band endures ability loss but cannot follow a zone change.
        hero = self.unit("hero", "banding")
        bird = self.unit("bird", "flying")
        third = self.unit("third", "banding")
        outsider = self.unit("outsider", "banding")
        blocker = self.unit("wall", controller="B")
        self.combat.attack_bands = self.declare([["hero", "bird", "third"]])
        self.combat.attackers = dict.fromkeys(("hero", "bird", "third", "outsider"), "B")
        self.assertEqual(frozenset({"flying"}), bird.keywords)
        self.assertNotIn("flying", hero.keywords)
        hero.keywords = third.keywords = frozenset()

        def check(expected):
            self.assertEqual([expected], projected_attack_bands(self.combat, self.cards))
            self.assertEqual(tuple(expected), band_member_ids(self.combat, self.cards, "hero"))
            pairs = expanded_block_pairs(self.host, [(blocker, hero), (blocker, hero)])
            self.assertEqual([("wall", ref) for ref in expected],
                             [(source.ref, target.ref) for source, target in pairs])
            self.assertEqual(((blocker, outsider),), expanded_block_pairs(self.host, [(blocker, outsider)]))

        check(["bird", "hero", "third"])
        del self.combat.attackers["third"]
        check(["bird", "hero"])
        bird.logical_object_id = "bird@2"
        check(["hero"])
        self.assertEqual(("bird",), band_member_ids(self.combat, self.cards, "bird"))
        self.assertEqual(frozenset({"flying"}), bird.keywords)
        self.assertEqual(frozenset(), hero.keywords)

    def test_assignment_uses_present_opposing_abilities_in_both_directions(self):
        # 702.22j/k. No declared band is required, nor does a past ability suffice.
        state = self.host.state
        for attacking in (True, False):
            original, chooser = ("A", "C") if attacking else ("C", "A")
            source = self.unit("source", controller=original)
            leader = self.unit("leader", LEGENDARY_BANDING, legendary=True, controller=chooser)
            partner = self.unit("partner", controller=chooser)
            opponents = {"source": ("leader", "partner")}

            def actor():
                recipient = SimpleNamespace(controller="C", defending_player="C", defending_choice_player="C")
                return combat_assignment_actor(
                    state, source, self.cards, {"source": SimpleNamespace(recipient=recipient)} if attacking else {},
                    opponents if attacking else {}, {} if attacking else opponents,
                )

            self.assertEqual(original, actor())
            partner.legendary = True
            self.assertEqual(chooser, actor())
            leader.keywords = frozenset()
            self.assertEqual(original, actor())
            partner.legendary = False
            partner.keywords = frozenset({"banding"})
            self.assertEqual(chooser, actor())
            self.assertEqual(original, source.controller)

    def test_loss_of_banding_includes_qualified_ability_only_in_that_direction(self):
        # 702.22b. Losing a qualified ability leaves ordinary banding alone.
        self.assertTrue(keyword_is_removed(LEGENDARY_BANDING, "Banding"))
        self.assertTrue(keyword_is_removed("Banding", "Banding"))
        self.assertFalse(keyword_is_removed("Banding", LEGENDARY_BANDING))
        self.assertFalse(keyword_is_removed("Flying", "Banding"))
