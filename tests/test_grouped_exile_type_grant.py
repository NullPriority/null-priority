import unittest
from types import SimpleNamespace

from quorune.rules.casting.model import CastProposalError
from quorune.rules.casting.type_cast_grant import reserve_type_use, type_options


class GroupedExileTypeGrantTests(unittest.TestCase):
    def test_grouped_exile_type_commit_rejects_reuse(self):
        def make_card(identity):
            permission = {
                "source": "resolution", "player": "p", "turn_sequence": 3,
                "type_group": {"objects": ["x", "y"], "spent": []},
            }
            return SimpleNamespace(logical_object_id=identity,
                                   annotations={"temporary_play_permission": permission})

        cards = {key: make_card(key) for key in ("x", "y")}
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, turn_sequence=3),
            _effective_card_data=lambda card: {"type_line": "Artifact Creature — Construct"},
            _temporary_play_permission=lambda seat, card: card.annotations["temporary_play_permission"],
        )
        proposal = SimpleNamespace(seat="p", type_line="Artifact Creature — Construct")

        def options(card, line=proposal.type_line):
            return type_options(host, "p", card, host._temporary_play_permission("p", card),
                                line, [{"id": "without_mana_cost", "label": "Free"}])

        first, second = cards.values()
        self.assertEqual(options(first, "Artifact Land"), [])
        artifact, creature = options(first)
        self.assertEqual(options(first, None), [artifact, creature])
        reserve_type_use(host, proposal, first, artifact)
        self.assertEqual(options(second), [creature])
        with self.assertRaises(CastProposalError):
            reserve_type_use(host, proposal, second, artifact)
        self.assertEqual(options(second), [creature])
        host.state.turn_sequence += 1
        self.assertEqual(options(second), [])
