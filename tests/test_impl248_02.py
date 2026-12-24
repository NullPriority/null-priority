"""Command-zone observers across live, explicit and pre-event rosters."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.command_sources import Ability, CommandSource
from quorune.model import CardInstance
from quorune.zone_trigger_processing import (
    capture_zone_trigger_snapshot,
    order_observing_trigger_sources,
    ordered_trigger_source_reads,
    semantic_event_sources,
)


class CommandObserverTests(unittest.TestCase):
    def setUp(self):
        self.cards = []
        self.records = {}
        self.host = SimpleNamespace(
            state=SimpleNamespace(phasing_lifecycle_version=None),
            card_record=lambda card: self.records[card.oracle_id],
            _semantic_event_sources=lambda: semantic_event_sources(
                self.cards, active_seats=("A", "B", "C", "D"),
            ),
        )

    def add(self, printed_type, *, hidden=False, seat="A"):
        uid = f"card{len(self.cards)}"
        card = CardInstance(uid, uid, uid, "Same Name", seat, seat, "command", face_down=hidden)
        self.records[uid] = SimpleNamespace(type_line=printed_type)
        self.cards.append(card)
        return card

    def test_role_and_zone(self):
        for printed_type in ("Vanguard", "Scheme", "Ongoing Scheme", "Conspiracy"):
            with self.subTest(printed_type=printed_type):
                card = self.add(printed_type)
                source = CommandSource.capture(self.host, card)
                self.assertTrue(source.permits(Ability.STATIC))
                self.assertTrue(source.permits(Ability.TRIGGERED))
                self.assertEqual(printed_type != "Conspiracy", source.permits(Ability.ACTIVATED))
                self.assertFalse(source.permits("triggered"))
                card.zone = "outside"
                self.assertNotIn(card, order_observing_trigger_sources(self.host, None, None))
                outside = CommandSource.capture(self.host, card)
                self.assertFalse(any(outside.permits(kind) for kind in Ability))
                self.assertTrue(source.permits(Ability.TRIGGERED))

    def test_live_and_explicit_observers_follow_reveal(self):
        avatar = self.add("Vanguard")
        scheme = self.add("Ongoing Scheme", hidden=True, seat="B")
        agenda = self.add("Conspiracy", hidden=True, seat="C")
        ordinary = self.add("Creature — Scheme", seat="D")
        for card in (scheme, agenda):
            sealed = CommandSource.capture(self.host, card)
            self.assertFalse(any(sealed.permits(kind) for kind in Ability))
        with ordered_trigger_source_reads(self.host):
            for visible in (False, True, False):
                scheme.face_down = agenda.face_down = not visible
                expected = self.cards if visible else [avatar, ordinary]
                for roster in (None, reversed(self.cards)):
                    self.assertEqual(
                        expected, list(order_observing_trigger_sources(self.host, roster, None)),
                    )

    def test_departure_uses_detached_faces_without_hidden_reads(self):
        concealed = self.add("Conspiracy", hidden=True)
        exposed = self.add("Scheme", seat="B")
        self.add("Scheme", hidden=True, seat="C")
        with patch("quorune.zone_trigger_processing._damage_source_characteristics",
                   return_value={"type_line": "Scheme"}) as read:
            before = capture_zone_trigger_snapshot(self.host, self.cards)
            read.assert_called_once_with(self.host, exposed)
        self.assertEqual({exposed.object_id: "command"}, before.source_zones)
        self.assertEqual({exposed.object_id}, set(before.source_characteristics))
        exposed.face_down, concealed.face_down = True, False
        old = order_observing_trigger_sources(self.host, before.sources, before.source_zones)
        self.assertEqual([exposed.object_id], [card.object_id for card in old])
        self.assertFalse(old[0].face_down)
        current = capture_zone_trigger_snapshot(self.host, self.cards, capture_lki=False)
        self.assertEqual((concealed,), current.sources)
        self.assertEqual({}, current.source_characteristics)

    def test_retained_zone_and_incarnation(self):
        one = self.add("Scheme")
        two = self.add("Scheme")
        captured = CommandSource.capture(self.host, one)
        self.assertNotEqual(captured.logical_object_id, CommandSource.capture(self.host, two).logical_object_id)
        one.zone_change_counter += 1
        self.assertNotEqual(captured.logical_object_id, CommandSource.capture(self.host, one).logical_object_id)
        one.face_down = True
        one.zone = "graveyard"
        self.assertEqual([two], order_observing_trigger_sources(
            self.host, [one, two], {one.object_id: "command"},
        ))

    def test_dispatch_looks_up_only_visible_command_programs(self):
        from quorune.trigger_discovery import dispatch_semantic_event

        avatar = self.add("Vanguard")
        scheme = self.add("Scheme", hidden=True, seat="B")
        agenda = self.add("Conspiracy", hidden=True, seat="C")
        lookups = []

        def programs(oracle_id, *, active_zone):
            lookups.append((oracle_id, active_zone))
            return ()

        self.host.semantics = SimpleNamespace(programs_for_oracle=programs)
        self.host._effective_card_data = lambda card: {"type_line": self.records[card.oracle_id].type_line}
        for hidden in (True, False, True):
            scheme.face_down = agenda.face_down = hidden
            lookups.clear()
            batch = []
            self.assertEqual([], dispatch_semantic_event(
                self.host, "card.drawn", {"player": "D"}, trigger_batch=batch,
                source_zones={card.object_id: "command" for card in self.cards},
            ))
            self.assertEqual([], batch)
            expected = [avatar] if hidden else [avatar, scheme, agenda]
            self.assertEqual([(card.oracle_id, "command") for card in expected], lookups)

    def test_command_filter_preserves_other_zone_and_phasing_rules(self):
        from quorune.phasing_model import PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION

        face_down = self.add("Creature — Scheme", hidden=True)
        face_down.zone = "battlefield"
        phased = self.add("Creature")
        phased.zone = "battlefield"
        phased.phased_out = True
        ordinary = self.add("Legendary Creature — Scheme", hidden=True)
        emblem = self.add("Scheme")
        emblem.object_kind = "emblem"
        self.add("Ongoing Scheme", hidden=True)
        self.host.state.phasing_lifecycle_version = PHASING_TRIGGER_SOURCE_VISIBILITY_VERSION
        self.assertEqual(
            [face_down, ordinary, emblem], order_observing_trigger_sources(self.host, None, None),
        )
        self.assertIsNone(CommandSource.capture(self.host, ordinary))
        self.assertIsNone(CommandSource.capture(self.host, emblem))
