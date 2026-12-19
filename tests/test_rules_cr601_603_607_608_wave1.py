from __future__ import annotations

"""Wave 1 focused behavioral witnesses for CR 608.3e refused permanent entry."""

from types import SimpleNamespace
import unittest

from quorune.model import CardInstance
from quorune.stack_resolution import _finish_refused_permanent_entry


class _RecordingHost:
    def __init__(self, card: CardInstance | None) -> None:
        cards = {card.object_id: card} if card is not None else {}
        self.state = SimpleNamespace(cards=cards)
        self.moves: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def move_card(self, object_id: str, destination: str, **kwargs: object) -> CardInstance:
        self.moves.append(((object_id, destination), dict(kwargs)))
        card = self.state.cards[object_id]
        card.zone = destination
        card.controller = str(kwargs["controller"])
        return card


class Wave1CR6083eTests(unittest.TestCase):
    def test_cr601_608_w1_608_3e_refused_permanent_spell_moves_to_owner_graveyard(self) -> None:
        card = CardInstance(
            object_id="perm-1",
            ref="C1",
            oracle_id="o-perm",
            printed_name="Refused Permanent",
            owner="B",
            controller="A",
            zone="stack",
            zone_change_counter=2,
        )
        host = _RecordingHost(card)
        _finish_refused_permanent_entry(host, card, card.logical_object_id)

        self.assertEqual(1, len(host.moves))
        args, kwargs = host.moves[0]
        self.assertEqual(("perm-1", "graveyard"), args)
        self.assertEqual("B", kwargs["controller"])
        self.assertEqual("permanent spell could not enter the battlefield", kwargs["reason"])
        self.assertIs(True, kwargs["semantic_events"])
        self.assertIs(False, kwargs["log"])
        self.assertEqual(("graveyard", "B"), (card.zone, card.controller))

    def test_cr601_608_w1_608_3e_refused_spell_copy_reverts_token_flag_before_graveyard(self) -> None:
        card = CardInstance(
            object_id="copy-1",
            ref="SC1",
            oracle_id="o-copy",
            printed_name="Refused Copy",
            owner="A",
            controller="A",
            zone="stack",
            object_kind="token",
            is_token=True,
            zone_change_counter=1,
        )
        host = _RecordingHost(card)
        _finish_refused_permanent_entry(host, card, card.logical_object_id, spell_copy=True)

        self.assertEqual("spell_copy", card.object_kind)
        self.assertIs(False, card.is_token)
        self.assertEqual("graveyard", card.zone)
        self.assertEqual(1, len(host.moves))
        self.assertEqual(("copy-1", "graveyard"), host.moves[0][0])

    def test_cr601_608_w1_608_3e_stale_incarnation_or_departed_card_is_noop(self) -> None:
        # Wrong logical_object_id
        card = CardInstance(
            object_id="perm-2",
            ref="C2",
            oracle_id="o-perm",
            printed_name="Stale Permanent",
            owner="A",
            controller="A",
            zone="stack",
            object_kind="token",
            is_token=True,
            zone_change_counter=3,
        )
        host = _RecordingHost(card)
        _finish_refused_permanent_entry(host, card, "perm-2@2", spell_copy=True)
        self.assertEqual([], host.moves)
        self.assertEqual("token", card.object_kind)
        self.assertIs(True, card.is_token)

        # Already moved off the stack (e.g. replaced into exile)
        card.zone = "exile"
        _finish_refused_permanent_entry(host, card, card.logical_object_id, spell_copy=True)
        self.assertEqual([], host.moves)
        self.assertEqual("exile", card.zone)

        # Absent from state.cards
        empty_host = _RecordingHost(None)
        _finish_refused_permanent_entry(empty_host, card, card.logical_object_id)
        self.assertEqual([], empty_host.moves)


if __name__ == "__main__":
    unittest.main()
