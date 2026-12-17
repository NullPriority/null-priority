from __future__ import annotations
from pathlib import Path
import tempfile
import unittest
from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as witnesses
import test_counter_placement_events as counter_witnesses


class ExtortRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'extort.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/extort-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Extort',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    session=witnesses.BoundEffectProgramRuntimeTests.session

    add=witnesses.BoundEffectProgramRuntimeTests.add

    ready=witnesses.BoundEffectProgramRuntimeTests.ready

    checkpoint=witnesses.BoundEffectProgramRuntimeTests.checkpoint

    replay=witnesses.BoundEffectProgramRuntimeTests.replay

    resolve=counter_witnesses.CounterPlacementEventRuntimeTests.resolve

    order_triggers=counter_witnesses.CounterPlacementEventRuntimeTests.order_triggers

    def begin(self,seed,mana):
        s=self.session(seed);e=s.engine;source=self.add(e,'Syndic of Tithes');target=self.add(e,'Generic Bound Body',seat='B')
        spell=self.add(e,'Unsummon',zone='hand');action=self.ready(s,spell,{'U':1,**mana});self.checkpoint(s)
        accepted=s.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        pending=self.resolve(s);self.assertEqual('semantic.choice',pending.kind)
        return s,source

    def test_extort_selects_either_symbol_at_resolution_from_one_checkpoint(self):
        original, _ = self.begin(316035, {"W": 1, "B": 1})
        checkpoint = authoritative_state_hash(original.state)
        for chosen in ("W", "B", "decline"):
            with self.subTest(chosen=chosen):
                branch = self.replay(original, load=True)
                ctx = branch.packet("pilot:A", full=True)["decision"]["ctx"]
                values = ctx["legal_actions"][0]["choice_schema"]["legal_values"]
                self.assertEqual({"W", "B", "decline"}, set(values))
                other = branch.act("pilot:C", {"action_id": "choose", "pay": chosen})
                self.assertFalse(other.ok)
                self.assertEqual(checkpoint, authoritative_state_hash(branch.state))
                result = branch.act("pilot:A", {"action_id": "choose", "pay": chosen})
                self.assertTrue(result.ok, result.summary)
                self.resolve(branch)
                paid = chosen != "decline"
                players = branch.state.players
                self.assertEqual(40 + 3 * paid, players["A"].life)
                self.assertEqual([40 - paid] * 3, [players[key].life for key in "BCD"])
                for color in ("W", "B"):
                    self.assertEqual(int(color != chosen), players["A"].mana_pool.get(color, 0))
                self.replay(branch, load=True)
        self.assertEqual(checkpoint, authoritative_state_hash(original.state))
