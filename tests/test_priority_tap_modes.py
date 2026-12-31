"""Tap-cost eligibility is per ability, independent from payment and prohibition tests."""
import unittest
from contextlib import ExitStack
from itertools import product
from types import SimpleNamespace
from unittest.mock import patch

from quorune.abilities import ActivatedAbility
from quorune.fixed_mana_abilities import FixedManaMode
from quorune.haste import HasteRuleError
from quorune import mana_source_discovery as source_owner

def mode(name, *, tap=False, sacrifice=False):
    cost = "{T}" if tap else "Sacrifice this permanent"
    return ActivatedAbility(name, 0, cost + ": Add {G}.", cost, "Add {G}.", ("battlefield",), {},
                            tap_source=tap, sacrifice_source=sacrifice, mana_ability=True,
                            fixed_mana_outputs=(FixedManaMode(green=1),))

class PriorityTapModes(unittest.TestCase):
    def setUp(self):
        self.tap = mode("tap", tap=True)
        self.sacrifice = mode("sacrifice", sacrifice=True)
        self.both = mode("both", tap=True, sacrifice=True)
        self.card = SimpleNamespace(printed_name="Mana source", object_id="oid", logical_object_id="oid@1",
                                    ref="unit", oracle_id="fixture", controller="A", owner="A", zone="battlefield",
                                    tapped=False, phased_out=False, acquired_control_turn_count=1, counters={})
        players = {"A": SimpleNamespace(turns_begun=2), "B": SimpleNamespace(turns_begun=2)}
        self.current = {"type_line":"Creature", "keywords":[]}
        self.as_if = self.sacrifice_stop = False
        self.banned = set()
        self.seen = []
        self.host = SimpleNamespace(
            state=SimpleNamespace(players=players, cards={"oid":self.card}, revision=1),
            _activated_abilities=lambda c: (self.tap,self.sacrifice,self.both),
            _type_parts=lambda t: ({t.lower()},set(),set()),
            _effective_card_data=lambda *a,**k:self.current,
            _may_activate_creature_as_haste=lambda who,card:self.as_if,
        )
        self.controls = ExitStack()
        self.addCleanup(self.controls.close)
        self.controls.enter_context(patch("quorune.sacrifice_prohibition_model.sacrifice_is_prohibited",
                                          side_effect=lambda *args:self.sacrifice_stop))
        self.controls.enter_context(patch("quorune.semantic_runtime.activation_restrictions.current_activation_prohibitions",
                                          side_effect=self.prohibition))
        self.controls.enter_context(patch.object(source_owner,"_mana_plan_cost_is_supported",return_value=True))

    def prohibition(self,host,card,ability,*,actor):
        self.assertIs(self.host,host)
        self.assertIs(self.card,card)
        self.assertEqual("A",actor)
        self.seen.append(ability.ability_id)
        return ability.ability_id in self.banned

    def ids(self):
        return [a.ability_id for a in source_owner.mana_plan_abilities(self.host,"A",self.card)]

    def test_independent_tap_control_haste_and_restriction_matrix(self):
        for args in product((False, True),repeat=8):
            tapped,sick,creature,haste,as_if,no_sac,no_tap,no_both=args
            with self.subTest(state=args):
                self.card.tapped=tapped
                self.card.acquired_control_turn_count=2 if sick else 1
                self.current.update(type_line="Creature" if creature else "Artifact", keywords=["Haste"] if haste else [])
                self.as_if=as_if; self.sacrifice_stop=no_sac
                self.banned={mode for mode,deny in (("tap",no_tap),("both",no_both)) if deny}
                can_tap=not tapped and (not creature or not sick or haste or as_if)
                want=[k for k,admit in (("tap",can_tap and not no_tap),("sacrifice",not no_sac),
                                        ("both",can_tap and not no_sac and not no_both)) if admit]
                self.assertEqual(want,self.ids())

    def test_sacrifice_survives_tapped_without_ignoring_prohibition(self):
        self.card.tapped=True
        self.assertEqual(["sacrifice"],self.ids())
        self.banned.add("sacrifice")
        self.assertEqual([],self.ids())
        self.card.tapped=False
        self.assertEqual(["tap","both"],self.ids())
        self.card.phased_out=True
        self.assertEqual([],self.ids())
        self.card.phased_out=False;self.card.controller="B"
        self.assertEqual([],self.ids())
        self.card.controller="A";self.card.zone="graveyard"
        self.assertEqual([],self.ids())
        self.card.zone="battlefield";self.card.logical_object_id="oid@3";self.banned.clear()
        self.assertEqual(["tap","sacrifice","both"],self.ids())

    def test_charge_admission_remains_before_the_tap_filter(self):
        self.card.tapped=True
        with patch("quorune.rules.storage_mana.charge_output_admitted",return_value=False) as admit:
            self.assertEqual([],self.ids())
            self.assertEqual(3,admit.call_count)
        self.assertEqual([],self.seen)

    def test_malformed_continuous_control_is_rejected(self):
        self.card.acquired_control_turn_count="bad"
        with self.assertRaises(HasteRuleError):self.ids()
        self.card.acquired_control_turn_count=2
        self.current["keywords"]=[None]
        with self.assertRaises(HasteRuleError):self.ids()
        self.current["keywords"]=["Haste"]
        self.assertEqual(["tap","sacrifice","both"],self.ids())

    def test_payment_cost_decision_remains_live_for_an_eligible_mode(self):
        with patch.object(source_owner,"_mana_plan_cost_is_supported",return_value=False):
            self.assertEqual([],self.ids())
        self.assertEqual(["tap","sacrifice","both"],self.ids())
