from __future__ import annotations

import unittest
from tests.test_budgeted_resolving_cast import (
    CardDatabase,
    DeckDefinition,
    DeckEntry,
    InheritedNativeFixture,
    Path,
    ROOT,
    SOURCE,
    TemporaryDirectory,
    authoritative_state_hash,
    build_fixture_database,
    load_default_capability_registry,
)


class BudgetedResolvingCastTests(InheritedNativeFixture, unittest.TestCase):
    @staticmethod
    def make_deck():
        commander="Isamaru, Hound of Konda"
        return DeckDefinition("Budgeted resolving cast",[DeckEntry(commander,1,"commander"),DeckEntry("Plains",30)],[commander])

    @classmethod
    def setUpClass(cls):
        cls.temporary=TemporaryDirectory()
        path=Path(cls.temporary.name)/"invoke-calamity.sqlite3"
        build_fixture_database([ROOT/"tests/fixtures/budgeted-resolving-cast-cards.json"],path)
        cls.db=CardDatabase(path)
        cls.registry=load_default_capability_registry()
        cls.deck=cls.make_deck()

    def command(self,game,seat,request,*,succeeds=True):
        before=authoritative_state_hash(game.state)
        response=game.act("pilot:"+seat,request)
        self.assertEqual(succeeds,response.ok,response.summary)
        if not succeeds:self.assertEqual(before,authoritative_state_hash(game.state))

    def cast_invoke(self,game,source):
        self.assert_closed(game,source)
        self.prepare(game,mana={"R":6})
        game.state.players["B"].mana_pool.update({"U":3,"C":1})
        self.checkpoint(game)
        self.cast_for(game,"A",source)
        return self.resolve(game)

    def options(self,game):
        return game.packet("pilot:A",full=True)["decision"]["ctx"]["cast_options"]

    def select(self,game,option,*,succeeds=True,**fields):
        payload={"card":option["card"],"cost_option":option["id"],**fields}
        self.command(game,"A",{"action_id":"choose","choice":"cast","cast":payload},succeeds=succeeds)

    def test_graveyard_first_keeps_parent_and_rechecks_hand(self):
        game = self.session(159700109)
        source = self.add(game.engine, SOURCE, zone="hand")
        hand = self.add(game.engine, "Cathartic Reunion", zone="hand")
        grave = self.add(game.engine, "Harmonize", zone="graveyard")
        costs = [self.add(game.engine, "Plains", zone="hand", ref=f"reverse-cost-{i}") for i in range(2)]
        self.cast_invoke(game, source)
        offers = {row["card"]: row for row in self.options(game)}
        self.select(game, offers[grave.ref])
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual([source.object_id, grave.object_id], [s.card_object_id for s in game.state.stack])
        self.select(game, offers[grave.ref], succeeds=False)
        game = self.replay(game, load=True)
        remaining, = self.options(game)
        self.assertEqual(hand.ref, remaining["card"])
        self.select(game, remaining, discard_cards=[c.ref for c in costs])
        self.assertEqual([grave.object_id, hand.object_id], [s.card_object_id for s in game.state.stack])
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)
