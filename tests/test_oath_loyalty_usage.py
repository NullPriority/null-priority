"""Native counted loyalty usage, legacy markers, and Oath's live ceiling."""
from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.loyalty_usage import (
    CountedLoyaltyUsage, LOYALTY_TURN_MARKER_FIELD, LOYALTY_USAGE_FIELD,
    committed_loyalty_uses, loyalty_usage_after_payment,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.action_permissions import CONTROLLED_LOYALTY_TWICE_CAPABILITY
from scripts.build_test_database import build_fixture_database


OATH = "Oath of Teferi"
TEFERI = "Teferi, Master of Time"
NISSA = "Nissa, Vital Force"
PROFILE = "commander_review"


class OathLoyaltyUsageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name)/"oath-loyalty-usage.sqlite3"
        fixture = Path(os.environ.get("QUORUNE_OATH_TEST_FIXTURE",
                                       ROOT/"tests/fixtures/oath-loyalty-usage-cards.json"))
        build_fixture_database([fixture],db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Loyalty usage", [DeckEntry(commander,1,"commander"),DeckEntry("Plains",30)],[commander])

    def act(self, game, seat, command, *, accepted=True):
        state = authoritative_state_hash(game.state)
        result = game.act("pilot:"+seat,command)
        self.assertEqual(accepted,result.ok,result.summary)
        if not accepted:
            self.assertEqual(state,authoritative_state_hash(game.state))

    def ready(self, game, *sources, mana=None):
        for player in game.state.players.values():
            basics = [oid for oid in player.zones["hand"] if game.state.cards[oid].printed_name == "Plains"]
            for oid in basics[3:]:
                game.engine.move_card(oid,"library",log=False)
        game.state.config.semantic_policy = "trusted_only"
        for source in sources:
            self.assert_closed(game,source)
        self.prepare(game,mana=mana or {"C":0})
        self.checkpoint(game)

    def command(self, game, source, delta, target):
        current = game.state.cards[source.object_id]
        ability, = [ability for ability in game.engine._activated_abilities(current) if ability.loyalty_delta == delta]
        return {"action_id":f"activate:{current.ref}:{ability.ability_id}","targets":[target.ref],"pay":"auto"}

    def available(self, game, actor, command):
        self.priority(game,actor)
        return command["action_id"] in {
            row["id"] for row in game.packet("pilot:"+actor,full=True)["decision"]["ctx"]["legal"]["actions"]
        }

    def uses(self, game, source):
        current = game.state.cards[source.object_id]
        return committed_loyalty_uses(current.annotations,logical_object_id=current.logical_object_id,
                                     turn_sequence=game.state.turn_sequence)

    def test_counted_usage_preserves_marker_only_records_and_rejects_inconsistent_identity(self):
        facts = {"logical_object_id":"source@2","turn_sequence":12}
        old = {LOYALTY_TURN_MARKER_FIELD:12}
        self.assertEqual(0,committed_loyalty_uses({},**facts))
        self.assertIsNone(loyalty_usage_after_payment({},**facts))
        self.assertEqual(1,committed_loyalty_uses(old,**facts))
        paid = loyalty_usage_after_payment(old,**facts)
        self.assertEqual(CountedLoyaltyUsage("source@2",12,2),CountedLoyaltyUsage.from_dict(paid))
        self.assertEqual(2,committed_loyalty_uses({**old,LOYALTY_USAGE_FIELD:paid},**facts))
        self.assertEqual(0,committed_loyalty_uses({**old,LOYALTY_USAGE_FIELD:paid},**{**facts,"turn_sequence":13}))
        for bad in ({"logical_object_id":"source@3"},{"count":True},{"turn_sequence":11}):
            with self.assertRaises(ValueError):
                committed_loyalty_uses({**old,LOYALTY_USAGE_FIELD:{**paid,**bad}},**facts)
        self.assertEqual({LOYALTY_TURN_MARKER_FIELD:12},old)

    def test_oath_whole_card_and_separate_permission_authority(self):
        original = self.db.lookup(OATH)
        opts = {"capability_registry":self.registry,"capability_profile":PROFILE}
        ir = compile_oracle_card(original,**opts)
        self.assertEqual("exact",ir.status,ir.material_residuals)
        for old,new in (("twice each turn","three times each turn"),("planeswalkers you control","planeswalkers you own")):
            changed = replace(original,oracle_text=original.oracle_text.replace(old,new))
            self.assertNotEqual("exact",compile_oracle_card(changed,**opts).status)
        game = self.session(183001)
        source = self.add(game.engine,OATH)
        permission, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                       if p.event == "action.permission"]
        self.assertIn(CONTROLLED_LOYALTY_TWICE_CAPABILITY,permission.capability_dependencies)
        from quorune.loyalty_usage import LOYALTY_USAGE_CAPABILITY

        deps = (LOYALTY_USAGE_CAPABILITY,)
        removed = replace(permission,capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps,profile=PROFILE).to_dict())
        witness = bind_semantic_program_runtime(removed,capability_registry=self.registry,profile=PROFILE)
        self.assertFalse(witness["strict"],witness)

    def test_duplicate_oaths_allow_exactly_two_repetitions_and_failed_quote_does_not_spend(self):
        game = self.session(183010)
        oath = self.add(game.engine,OATH,ref="first-oath")
        extra = self.add(game.engine,OATH,ref="second-oath")
        self.add(game.engine,"Mirror Gallery",ref="live-legend-exemption")
        walker = self.add(game.engine,NISSA)
        walker.counters["loyalty"] = 5
        land = self.add(game.engine,"Forest")
        wrong = self.add(game.engine,"Grizzly Bears")
        self.ready(game,oath,walker)
        command = self.command(game,walker,1,land)
        self.assertTrue(self.available(game,"A",command))
        self.act(game,"A",{**command,"targets":[wrong.ref]},accepted=False)
        self.assertEqual(0,self.uses(game,walker))
        self.act(game,"A",command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1,self.uses(game,walker))
        self.assertNotIn(LOYALTY_USAGE_FIELD,game.state.cards[walker.object_id].annotations)
        game = self.replay(game,load=True)
        self.assertTrue(self.available(game,"A",command))
        self.act(game,"A",command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2,self.uses(game,walker))
        self.assertEqual(7,game.state.cards[walker.object_id].counters["loyalty"])
        self.assertFalse(self.available(game,"A",command))
        self.act(game,"A",command,accepted=False)
        self.assertEqual(2,self.uses(game,walker))
        self.assertEqual("battlefield",game.state.cards[extra.object_id].zone)
        self.replay(game,load=True)

    def test_live_legend_choice_and_oath_blink_reset_usage_in_the_same_turn(self):
        game = self.session(183011)
        existing = self.add(game.engine,OATH,ref="retained-oath")
        arriving = self.add(game.engine,OATH,zone="hand",ref="arriving-oath")
        walker = self.add(game.engine,TEFERI)
        walker.counters["loyalty"] = 9
        creatures = [self.add(game.engine,"Grizzly Bears",seat="B",ref=f"phase-{i}") for i in range(3)]
        self.ready(game,existing,walker,mana={"C":3,"W":1,"U":1})
        for target in creatures[:2]:
            command = self.command(game,walker,-3,target)
            self.assertTrue(self.available(game,"A",command))
            self.act(game,"A",command)
            self.assertIsNone(self.resolve(game))
        self.assertEqual(2,self.uses(game,walker))
        old = game.state.cards[walker.object_id].logical_object_id
        turn = game.state.turn_sequence
        self.cast(game,"A",arriving)
        self.assertEqual("state.legend",self.resolve(game).kind)
        game = self.replay(game,load=True)
        self.act(game,"A",{"action_id":"choose","card":existing.ref})
        self.target(game,"A",[game.state.cards[walker.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard",game.state.cards[arriving.object_id].zone)
        self.assertEqual("exile",game.state.cards[walker.object_id].zone)
        self.until(game,lambda s:s.state.step=="end_step" and s.state.cards[walker.object_id].zone=="battlefield"
                   and s.state.pending_decision.kind=="priority")
        self.assertEqual(turn,game.state.turn_sequence)
        self.assertNotEqual(old,game.state.cards[walker.object_id].logical_object_id)
        self.assertEqual(0,self.uses(game,walker))
        command = self.command(game,walker,-3,creatures[2])
        # The existing instant-loyalty permission still applies in the end step.
        self.assertTrue(self.available(game,"A",command))
        self.act(game,"A",command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard",game.state.cards[walker.object_id].zone)
        self.replay(game,load=True)

    def test_control_transfer_retains_usage_and_only_the_current_controllers_oath_applies(self):
        game = self.session(183012)
        first_oath = self.add(game.engine,OATH,ref="oath-a")
        other_oath = self.add(game.engine,OATH,seat="B",zone="hand",ref="oath-b")
        walker = self.add(game.engine,TEFERI)
        walker.counters["loyalty"] = 9
        their_first = self.add(game.engine,"Grizzly Bears",seat="C",ref="phase-first")
        their_second = self.add(game.engine,"Grizzly Bears",seat="D",ref="phase-second")
        orrery = self.add(game.engine,"Vedalken Orrery",seat="B")
        confiscate = self.add(game.engine,"Confiscate",seat="B",zone="hand")
        game.state.players["B"].mana_pool.update({"C":7,"U":3,"W":1})
        self.ready(game,first_oath,walker)
        first = self.command(game,walker,-3,their_first)
        self.assertTrue(self.available(game,"A",first))
        self.act(game,"A",first)
        self.assertIsNone(self.resolve(game))
        identity = game.state.cards[walker.object_id].logical_object_id
        self.cast_for(game,"B",confiscate,[walker.ref],reserve={"U":1,"W":1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B",identity),(game.state.cards[walker.object_id].controller,
                                        game.state.cards[walker.object_id].logical_object_id))
        self.assertEqual(1,self.uses(game,walker))
        second = self.command(game,walker,-3,their_second)
        self.assertFalse(self.available(game,"B",second))
        self.act(game,"B",second,accepted=False)
        self.cast(game,"B",other_oath)
        self.target(game,"B",[orrery.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A",game.state.active_player)
        self.assertTrue(self.available(game,"B",second))
        self.act(game,"B",second)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2,self.uses(game,walker))
        self.assertFalse(self.available(game,"B",second))
        self.replay(game,load=True)
