import unittest
from common import ROOT
from pathlib import Path
import tempfile
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_public_condition_self_replacements as controls


FIXTURE = ROOT / 'tests/fixtures/bounded-hand-cast-cards.json'


class BoundedHandCastRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True

    session=controls.PublicConditionSelfReplacementTests.session

    start=controls.PublicConditionSelfReplacementTests.start

    add=controls.PublicConditionSelfReplacementTests.add

    prepare=controls.PublicConditionSelfReplacementTests.prepare

    checkpoint=controls.PublicConditionSelfReplacementTests.checkpoint

    resolve=controls.PublicConditionSelfReplacementTests.resolve

    replay=controls.PublicConditionSelfReplacementTests.replay

    binding=controls.PublicConditionSelfReplacementTests.binding

    priority=controls.PublicConditionSelfReplacementTests.priority

    cast=controls.PublicConditionSelfReplacementTests.cast

    reject=controls.PublicConditionSelfReplacementTests.reject

    advance=controls.PublicConditionSelfReplacementTests.advance

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'bounded-hand-casts.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',FIXTURE],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Bounded free hand spells',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temp.cleanup()

    def ready_with(self,s,mana=None):
        self.prepare(s,mana=mana or {k:30 for k in 'CWUBRG'});self.checkpoint(s)

    def hand_offer(self,s):
        d=self.resolve(s);self.assertIsNotNone(d);self.assertEqual('semantic.choice',d.kind)
        return s.packet('pilot:A',full=True)['decision']['ctx']['cast_options']

    def choose_hand(self,s,option,*,targets=(),extra=None):
        card=next(c for c in s.state.cards.values() if c.ref==option['card'])
        binding=self.binding(s,card);self.assertTrue(binding['strict_capability_ready'],binding['blockers']);self.assertEqual('capability_closed',binding['trust_basis'])
        payload={'card':option['card'],'cost_option':option['id'],'targets':list(targets)}
        if extra:payload.update(extra)
        command={'action_id':'choose','choice':'cast','cast':payload};self.reject(s,command,'D')
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def test_cr118_absent_cost_stays_unpayable_under_tax_until_alternative(self):
        for spare in (0, 1):
            with self.subTest(spare=spare):
                s = self.start(928802 + spare)
                source = self.add(s.engine, "Sram's Expertise", zone="hand")
                child = self.add(s.engine, "Ancestral Vision", zone="hand")
                self.add(s.engine, "Thalia, Guardian of Thraben")
                mana = dict.fromkeys("CWUBRG", 0)
                mana.update(C=3 + spare, W=2)
                self.ready_with(s, mana)
                for hint in (False, True):
                    self.assertEqual(([], False), s.engine._compiled_printed_cost_options(
                        "A", child, x_value=None, hint=hint))
                self.reject(s, {"action_id": "cast:" + child.ref, "targets": ["A"], "pay": "auto"}, "A")
                self.assertEqual("hand", s.state.cards[child.object_id].zone)
                self.assertEqual(mana, {k: s.state.players["A"].mana_pool.get(k, 0) for k in mana})
                self.cast(s, source)
                if not spare:
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual("hand", s.state.cards[child.object_id].zone)
                else:
                    option, = [o for o in self.hand_offer(s) if o["card"] == child.ref]
                    self.assertEqual(1, option["requirements"]["GENERIC"])
                    self.assertEqual(1, sum(option["requirements"].values()))
                    for seat in "BCD":
                        self.assertNotIn(child.ref, str(s.packet("pilot:" + seat, full=True)))
                    self.reject(s, {"action_id": "choose", "choice": "cast",
                                    "cast": {"card": child.ref, "cost_option": option["id"],
                                             "targets": ["A"]}}, "B")
                    before = len(s.state.players["A"].draw_history)
                    self.choose_hand(s, option, targets=["A"])
                    self.assertEqual("stack", s.state.cards[child.object_id].zone)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(before + 3, len(s.state.players["A"].draw_history))
                self.assertEqual(0, sum(s.state.players["A"].mana_pool.values()))
                self.replay(s, load=True)
