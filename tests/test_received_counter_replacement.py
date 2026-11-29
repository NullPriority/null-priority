"""The actual controller's receipt and existing permanent counter replacement."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

NAME="Winding Constrictor"


class ReceivedCounterReplacementTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=TemporaryDirectory()
        path=Path(cls.temporary.name)/"received-counters.sqlite3"
        fixtures=ROOT/"tests/fixtures"
        build_fixture_database([fixtures/"bound-effect-program-cards.json",
                                fixtures/"combat-removal-cards.json",
                                fixtures/"source-explore-cards.json",
                                fixtures/"turn-counter-placement-history-cards.json"],path)
        cls.db=CardDatabase(path)
        cls.registry=load_default_capability_registry()
        commander="Isamaru, Hound of Konda"
        cls.deck=DeckDefinition("Received player counters",
            [DeckEntry(commander,1,"commander"),DeckEntry("Generic Bound Plains",30)],[commander])

    def proliferate(self, game, spell, refs):
        self.cast_for(game,"B",spell)
        decision=self.resolve(game)
        self.assertEqual(("semantic.choice",["B"]),(decision.kind,decision.actors))
        saved_hash=authoritative_state_hash(game.state)
        reply=game.act("pilot:A",{"action_id":"choose","objects":refs})
        self.assertFalse(reply.ok,reply.summary)
        self.assertEqual(saved_hash,authoritative_state_hash(game.state))
        game=self.replay(game,load=True)
        response=game.act("pilot:B",{"action_id":"choose","objects":refs})
        self.assertTrue(response.ok,response.summary)
        self.assertIsNone(self.resolve(game))
        return game

    def values(self, game, controlled):
        a,b=game.state.players["A"],game.state.players["B"]
        return a.energy,a.poison,b.poison,game.state.cards[controlled.object_id].counters["+1/+1"]

    def test_each_controller_counter_kind_is_replaced_on_opponents_turn_and_released_at_departure(self):
        game=self.session(57679711)
        game.state.config.semantic_policy="trusted_only"
        snake=self.add(game.engine,NAME)
        body=self.add(game.engine,"Grizzly Bears")
        first=self.add(game.engine,"Contentious Plan",seat="B",zone="hand",ref="received-counter-first")
        second=self.add(game.engine,"Contentious Plan",seat="B",zone="hand",ref="received-counter-second")
        remove=self.add(game.engine,"Unsummon",seat="B",zone="hand",ref="received-counter-remove")
        for index,name in enumerate(("Island",)*5):
            self.add(game.engine,name,seat="B",ref=f"received-counter-land-{index}")
        a,b=game.state.players["A"],game.state.players["B"]
        a.energy=a.poison=b.poison=1
        body.counters["+1/+1"]=1
        self.assert_closed(game,snake)
        self.prepare(game,active="B")
        self.checkpoint(game)
        game=self.proliferate(game,first,[body.ref,"A","B"])
        self.assertEqual((3,3,2,3),self.values(game,body))
        self.cast_for(game,"B",remove,[snake.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand",game.state.cards[snake.object_id].zone)
        game=self.proliferate(game,second,[body.ref,"A","B"])
        self.assertEqual((4,4,3,4),self.values(game,body))
        self.replay(game,load=True)

    def test_the_second_source_span_keeps_the_player_recipient_and_every_kind(self):
        card=self.db.lookup(NAME)
        profile="commander_review"
        program=compile_oracle_card(card,capability_registry=self.registry,capability_profile=profile)
        self.assertEqual("exact",program.status,program.material_residuals)
        first,second=program.faces[0].nodes
        for node in (first,second):
            self.assertIn("counter.placement.quantity_replacement",node.capability_dependencies)
        expected={"effect_scope":"any","placing_player_relation":"any","target_controller_relation":"source_controller",
                  "target_kinds":["player"],"counter_names":[],"target_types_all":[],"target_types_any":[]}
        self.assertEqual(expected,second.handlers[0]["condition"])
        self.assertEqual({"multiplier":1,"additional":1},second.handlers[0]["modification"])
        changed=replace(card,oracle_text=card.oracle_text.replace("you would get","an opponent would get"))
        self.assertNotEqual("exact",compile_oracle_card(changed,capability_registry=self.registry,
                                                        capability_profile=profile).status)
