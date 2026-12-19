import unittest
from dataclasses import replace

from quorune.command_sources import Ability
from quorune.model import CardInstance
from tests import test_closure273_final_hidden as fixtures


class CommandRepair(unittest.TestCase):
    def test_repair276_command_CommandRepair_draft(self):
        fixture = fixtures.SealedTableTests()
        fixture.setUp()
        prep = fixture.plan
        for name in ("backup PLAN", "Unexpected Potential"):
            bad = replace(prep, libraries=((name,) * 40,) + prep.libraries[1:])
            with self.assertRaises(ValueError):
                bad.seal((fixture.note,))
        zones = list(prep.setup.command)
        zones[0] = replace(zones[0], placed=zones[1].placed)
        with self.assertRaises(ValueError):
            replace(prep.placement, setup=replace(prep.setup, command=tuple(zones)))
        table = fixture.table
        before = table.view()
        state = fixture.state
        state.cards["alias"] = CardInstance("alias", "R", "id", "Backup Plan", "B", "B", "hand")
        with self.assertRaises(ValueError):
            table.start(shuffle_and_open=fixture.opening)
        self.assertEqual(before, table.view())
        state.cards.clear()
        table.start(shuffle_and_open=fixture.opening)
        self.assertEqual([s.slot for s in table.sources(Ability.TRIGGERED)], [0, 2])
        state.priority_player = "B"
        table.reveal("B", 1)
        self.assertEqual([s.slot for s in table.sources(Ability.STATIC)], [0, 1, 2])
        self.assertFalse(table.sources(Ability.ACTIVATED))
        state.cards["alias"] = CardInstance("alias", "private:x", "id", "Island", "B", "B", "hand")
        with self.assertRaises(ValueError):
            table.sources(Ability.STATIC)

    def test_repair276_command_CommandRepair_scheme(self):
        from quorune.schemes import Function, SchemeEngine, SchemeText
        from tests.test_schemes import table, BLANK
        watcher = SchemeText(True, ((Function.OTHER_MOTION, "watch"),))
        host = table(watcher, BLANK)
        plan = host.schemes.plan
        with self.assertRaises(ValueError):
            SchemeEngine(None, host.state, plan=replace(plan, villains=("A", "A")),
                         catalog=host._texts)
        host.set_scheme_in_motion("A")
        host.set_scheme_in_motion("A")
        first, second = host.schemes.exposed
        trigger = host.state.pending_trigger_batches[0].items[0]
        self.assertEqual(trigger.source_object_id, first.source)
        self.assertEqual(trigger.payload["context"]["subject"], second.source)
        for source in (first.uid, second.source):
            with self.assertRaises(ValueError):
                host._motion_trigger(source, "A", "watch", second.source)
        old = host.schemes
        with self.assertRaises(ValueError):
            with host.transaction():
                host.schemes = replace(old, sources=frozenset())
                host.scheme_abilities(Function.OTHER_MOTION)
        self.assertEqual(host.schemes, old)
        host.abandon_scheme(first.source)
        with self.assertRaises(ValueError):
            host._motion_trigger(first.source, "A", "watch", second.source)
