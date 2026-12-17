from dataclasses import fields, replace
from quorune.combat_damage_engine_adapter import EffectiveCombatParticipant
from types import SimpleNamespace
import unittest

from quorune.errors import GameRuleError
from quorune.rules.banding import banding_offer, prepare_attack_bands
from test_impl242_25 import combat, proposal


BLUE = "bands with other blue creatures"
ELVES = "bands with other elves"


def effective(member, **facts):
    return EffectiveCombatParticipant(
        **{f.name: getattr(member, f.name) for f in fields(member)}, **facts,
    )


class BandQualityTests(unittest.TestCase):
    def test_distinct_groups_and_live_revalidation(self):
        cards = {
            ref: SimpleNamespace(ref=ref, object_id=ref, logical_object_id=ref + "@1",
                                 keys=frozenset(keys), colors=colors, subtype=subtype)
            for ref, keys, colors, subtype in (
                ("a", (BLUE,), "UR", "wizard"), ("b", (), "U", "human"),
                ("c", (), "U", "bird"), ("d", (ELVES,), "G", "elf"),
                ("e", (), "R", "elf"),
            )
        }
        host = SimpleNamespace(
            state=SimpleNamespace(active_player="A"),
            _combat_keywords=lambda card: card.keys,
            _resolve_object=lambda seat, ref, zones: cards[ref],
            _effective_card_data=lambda card: dict(type_line=card.subtype, colors=list(card.colors)),
            _type_parts=lambda line: ({"creature"}, {line}, set()),
        )
        chosen = [(card, {"target": "B"}) for card in cards.values()]
        offer = banding_offer(host, [{"id": ref} for ref in cards])
        self.assertEqual(["a", "d"], offer["banding_attackers"])
        self.assertEqual([["a"], ["a"], ["a"], ["d"], ["d"]],
                         [[o["value"] for o in row["options"]] for row in offer["rows"]])
        raw = [list("abc"), list("de")]
        bands = prepare_attack_bands(host, chosen, raw)
        self.assertEqual(bands, prepare_attack_bands(host, chosen, [list("ed"), list("cba")]))
        for bad in ([list("ad")], [list("ab"), list("ac")], [list("bc")]):
            with self.assertRaises(GameRuleError):
                prepare_attack_bands(host, chosen, bad)
        cards["b"].colors = "G"
        with self.assertRaises(GameRuleError):
            prepare_attack_bands(host, chosen, raw)
        cards["b"].colors = "U"
        self.assertEqual(bands, prepare_attack_bands(host, chosen, raw))

    def test_current_pair_and_chooser_on_both_sides(self):
        for attacking, chooser, owner in ((True, "B", "A"), (False, "A", "B")):
            for keyword, facts in ((BLUE, dict(colors=frozenset({"U"}))),
                                   (ELVES, dict(subtypes=frozenset({"elf"})))):
                state = combat([keyword], attacking=attacking)
                source, leader, partner, other = state.participants
                leader = effective(leader, **facts)
                alone = replace(state, participants=(source, leader, partner, other))
                self.assertTrue(proposal(alone, owner).sources)
                partner = effective(partner, **facts)
                paired = replace(state, participants=(source, leader, partner, other))
                for seat in "ABC":
                    self.assertEqual(seat == chooser, bool(proposal(paired, seat).sources))
                decision = proposal(paired, chooser)
                self.assertEqual(owner, decision.projected_options()["source"]["source_controller"])
                split = decision.validate([{"source": "source", "target": "other", "amount": 7}])
                self.assertEqual([("other", 7)], [(row.target, row.amount) for row in split])
                self.assertEqual(decision.proposal_id, proposal(paired, chooser).proposal_id)
                lost = replace(paired, participants=(
                    source, replace(leader, keywords=frozenset()), partner, other,
                ))
                self.assertTrue(proposal(lost, owner).sources)
                self.assertFalse(proposal(lost, chooser).sources)
