from __future__ import annotations

"""Wave 1 & 2 focused behavioral witnesses for CR 608.3e, 723.2a, and 723.3b."""

from types import SimpleNamespace
import unittest

from quorune.model import CardInstance
from quorune.preparation import clear_prepared, has_prepare_spell, prepared_designation
from quorune.preparation_model import (
    PREPARED_FIELD,
    PREPARE_SPELL_FIELD,
    PreparedDesignation,
    PrepareSpellSpec,
    UnprepareSourceIntent,
)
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


class _LoggingPrepHost:
    def __init__(self, card: CardInstance) -> None:
        self.state = SimpleNamespace(cards={card.object_id: card})
        self.logs: list[tuple[str, str, dict[str, object]]] = []

    def _log(self, actor: str, code: str, message: str, details: dict[str, object], **_: object) -> None:
        self.logs.append((actor, code, dict(details)))

    def card_record(self, card: CardInstance):
        return None


class Wave2CR723Tests(unittest.TestCase):
    @staticmethod
    def _spec() -> PrepareSpellSpec:
        return PrepareSpellSpec(
            oracle_id="o-prep",
            face_id="Inset Flash",
            mana_cost="{1}{U}",
            mana_value=2,
            type_line="Instant",
            colors=("U",),
        )

    def test_cr601_608_w2_723_2a_has_prepare_spell_checks_copiable_values_independently_of_designation(self) -> None:
        spec = self._spec()
        card = CardInstance(
            object_id="p1",
            ref="P1",
            oracle_id="o-prep",
            printed_name="Prep Creature",
            owner="A",
            controller="A",
            zone="battlefield",
            annotations={"copy_overrides": {PREPARE_SPELL_FIELD: spec.to_dict()}},
        )
        host = _LoggingPrepHost(card)
        # True even without prepared designation (unused alternative).
        self.assertIsNone(prepared_designation(card))
        self.assertTrue(has_prepare_spell(host, card))
        # Face-down or inset copy itself does not have a prepare spell alternative.
        card.face_down = True
        self.assertFalse(has_prepare_spell(host, card))
        card.face_down = False
        card.annotations["copy_overrides"] = {"is_prepare_spell": True}
        self.assertFalse(has_prepare_spell(host, card))

    def test_cr601_608_w2_723_3b_clear_prepared_removes_designation_and_ignores_stale_or_phased(self) -> None:
        spec = self._spec()
        card = CardInstance(
            object_id="p2",
            ref="P2",
            oracle_id="o-prep",
            printed_name="Prepared Body",
            owner="A",
            controller="B",
            zone="battlefield",
            zone_change_counter=1,
        )
        designation = PreparedDesignation(card.object_id, card.ref, card.logical_object_id, spec)
        card.annotations[PREPARED_FIELD] = designation.to_dict()
        host = _LoggingPrepHost(card)

        # Stale incarnation or phased-out source does not clear designation.
        self.assertFalse(clear_prepared(host, UnprepareSourceIntent("p2", "p2@0")))
        card.phased_out = True
        self.assertFalse(clear_prepared(host, UnprepareSourceIntent("p2", card.logical_object_id)))
        self.assertIsNotNone(prepared_designation(card))
        self.assertEqual([], host.logs)

        # Present exact incarnation clears designation even with no current inset record.
        card.phased_out = False
        self.assertTrue(clear_prepared(host, UnprepareSourceIntent("p2", card.logical_object_id)))
        self.assertIsNone(prepared_designation(card))
        self.assertEqual([("B", "permanent.unprepared", {"source": "P2"})], host.logs)

        # Repeating unprepare is a clean no-op.
        self.assertFalse(clear_prepared(host, UnprepareSourceIntent("p2", card.logical_object_id)))
        self.assertEqual(1, len(host.logs))


if __name__ == "__main__":
    unittest.main()
