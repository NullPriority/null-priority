"""CR 701.52, 701.71, 701.72 and 702.123. No capability changes."""
import scenario_protocol_fixture as scenario
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery, ChoiceObjectView
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceFrame, SemanticChoiceError
from quorune.semantic_runtime.context import SemanticSourceContext


def pending(handler, context, offer):
    frame = SemanticChoiceFrame(context.semantic_program_id, 1, context.stack_ref, 0, context.actor)
    action = SemanticChoiceContinuation(handler.handler_id, handler.schema_version, context.stack_ref,
                                        offer.continuation_effect, (), None, "", frame)
    return SemanticChoiceContinuation.from_dict(json.loads(json.dumps(action.to_dict())))


class EntryTests(unittest.TestCase):
    def test_adjusted_visit(self):
        import test_open_attraction as visits

        fixture = visits.AttractionStackTests()
        fixture.setUp()
        fixture.compile(visits.VISIT)
        fixture.game.enter_all()
        cards = fixture.game.cards.values()

        def change_control(*args, **kwargs):
            for owner, controller in (("A", "B"), ("B", "A")):
                next(card for card in cards if card.owner == owner
                     and card.printing.scryfall_id.endswith("-a")).controller = controller
            return visits.FixedDieRollOccurrence("A", "ability-1|0", 6, (3,), (), (2,))

        with patch("quorune.semantic_choices.attraction.roll_adjusted_game_die", side_effect=change_control) as die:
            fixture.resolve()
            fixture.reload()
            fixture.resolve()
            die.assert_called_once()
        event, = fixture.host.events
        expected = tuple(c.logical_object_id for c in cards if c.controller == "A"
                         and c.printing.scryfall_id.endswith("-a"))
        self.assertEqual(2, len(expected))
        self.assertEqual(("attraction.visited", 2, expected), (event[0], event[1]["result"], event[2]))

    def test_separate_triggers(self):
        from quorune.semantic_choices.token_and_copy import FabricateChoiceHandler

        handler = FabricateChoiceHandler()
        row = ChoiceObjectView("c", "C", "Artificer", "A", "A", "battlefield", logical_object_id="c@1")
        seats = tuple("ABCD")
        query = SnapshotSemanticChoiceQuery(seats, seats, object_rows=(row,))
        ctx = SemanticChoiceContext("A", "first", "A", "Fabricate", "C", None, "printed", 1, query, "c@1", "c")
        grant = replace(ctx, stack_ref="second", semantic_program_id="granted")
        first = pending(handler, ctx, handler.prepare({"amount": 2}, ctx))
        second = pending(handler, grant, handler.prepare({"amount": 1}, grant))
        before = second.to_dict()
        for effect in (first.effect, dict(second.effect, amount=2), dict(second.effect, _legal_values=("token",))):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(replace(second, effect=effect), {"choice": "token"}, query)
        phased = replace(query, object_rows=(replace(row, phased_out=True),))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(second, {"choice": "counter"}, phased)
        self.assertEqual(before, second.to_dict())
        self.assertEqual(2, handler.complete(first, {"choice": "counter"}, query).intents[0].amount)
        self.assertEqual(1, handler.complete(second, {"choice": "token"}, query).intents[0].quantity)

    def test_cube_source(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_exile_return_model import ExiledObjectIdentity
        from quorune.rules.borg_assimilation import effect, pair
        from quorune.semantic_choices.borg_assimilation import BorgAssimilationChoiceHandler

        handler = BorgAssimilationChoiceHandler()
        rows = tuple(ChoiceObjectView(x, x, "Myr", x, x, "exile", types=("creature",),
                                      logical_object_id=x+"@1") for x in "BC")
        origin = SemanticSourceContext("trigger", "cube", "cube@1", "cube")
        query = SnapshotSemanticChoiceQuery(tuple("ABC"), tuple("ABC"), object_rows=rows, resolution_source=origin)
        context = SemanticChoiceContext("A", "trigger", "A", "Borg", "cube", None, "model", 1, query, "cube@1", "cube")
        link = ContinuousObjectIdentity("cube", "cube@1")
        bound = dict(effect(pair("model", "front", 2)), cards=[], player="A", _source=link.to_dict(),
                     _eligible=[ExiledObjectIdentity(x, x, x+"@1").to_dict() for x in "BC"], _parent="trigger")
        prompt = pending(handler, context, handler.prepare(bound, context))
        for drift in (replace(origin, logical_object_id="cube@2"), replace(origin, stack_ref="other")):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(prompt, {"card": "B"}, replace(query, resolution_source=drift))
        result, = handler.complete(prompt, {"card": "B"}, query).intents
        self.assertEqual((link, ("creature",)), (result.linked_source, result.required_types))
        for zone in ("battlefield", "hand"):
            moved = replace(query, object_rows=(replace(rows[0], zone=zone), rows[1]))
            with self.assertRaises(SemanticChoiceError):
                handler.complete(prompt, {"card": "B"}, moved)

    def test_receipt_key(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.rules.borg_assimilation import AssimilationLink, pair

        source = ContinuousObjectIdentity("cube", "cube@1")
        link = AssimilationLink(source, pair("cube", "front", 1))
        card = NS(zone="battlefield", object_id="c", logical_object_id="c@1", annotations={}, ref="C", phased_out=False)
        link._record(card)
        state = NS(cards={"c": card, "alias": card})
        self.assertEqual((card,), link.current(state))
        self.assertFalse(replace(link, ability_pair=pair("cube", "front", 2)).current(state))
        self.assertFalse(replace(link, source=ContinuousObjectIdentity("cube", "cube@3")).current(state))
        card.logical_object_id = "c@3"
        self.assertFalse(link.current(state))

    def test_jace_offer(self):
        import test_loyalty_spell_results as ways
        from quorune.rules.token_creation_reflexive import empower_jace_effect, empower_jace_instruction
        from quorune.semantic_choices.public_selection import PublicObjectChoiceHandler

        fixture = ways.WayOfThePyromancerTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        outer = fixture._empower_program()
        fragments = empower_jace_instruction(outer.effects[0]).token["ability_fragments"]
        handler = PublicObjectChoiceHandler()
        empty = SnapshotSemanticChoiceQuery(tuple("ABC"), tuple("ABC"))
        ctx = SemanticChoiceContext("A", "S", "A", "Empower", "way", None, outer.key, 1, empty)
        action = empower_jace_effect(fragments, player="A", source="way", amount=3)
        plan = handler.prepare(action, ctx)
        self.assertEqual(1, plan.preparation_intents[0].quantity)
        after, = plan.auto_continue.prepend_effects
        rows = tuple(ChoiceObjectView(x, x, "Jace", "A", "A", "battlefield", token=True,
                     types=("planeswalker",), subtypes=("jace",), logical_object_id=x+"@1") for x in "ab")
        query = replace(empty, object_rows=rows)
        offer = handler.prepare(dict(after, player="A", source="way"), replace(ctx, query=query))
        choice = pending(handler, ctx, offer)
        response = {"objects": ["b"]}
        for drift in (replace(query, object_rows=(replace(rows[0], logical_object_id="a@2"), rows[1])),
                      replace(query, resolution_source=SemanticSourceContext("other"))):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(choice, response, drift)
        intent, = handler.complete(choice, response, query).intents
        self.assertEqual((("b",), 3), (intent.object_refs, intent.amount))

    def test_printed_and_granted(self):
        import test_cayth_famed_mechanist as grants
        from scripts.build_test_database import read_card_fixture, build_fixture_database
        from quorune.carddb import CardDatabase
        from quorune.record import authoritative_state_hash

        fixture = grants.CaythFabricateGrantTests()
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        folder = Path(fixture.temporary.name)
        source = ROOT / "tests/fixtures"
        original = read_card_fixture(source / "trigger-view-equivalence-cards.json")
        apprentice, = [c for c in original["cards"] if c["name"] == "Marionette Apprentice"]
        addition = folder / "apprentice.json"
        rulings = [r for r in original["rulings"] if r["oracle_id"] == apprentice["oracle_id"]]
        addition.write_text(json.dumps({**original, "cards": [apprentice], "rulings": rulings}), encoding="utf8")
        path = folder / "combined.sqlite3"
        build_fixture_database([source / "cayth-famed-mechanist-cards.json",
                                source / "targeted-same-turn-graveyard-return-cards.json", addition], path)
        fixture.db = CardDatabase(path)
        self.addCleanup(fixture.db.close)
        game = fixture.session(70212377)
        cayth = fixture.add(game.engine, "Cayth, Famed Mechanist")
        card = fixture.add(game.engine, "Marionette Apprentice", zone="hand")
        for source_card in (cayth, card):
            fixture.assert_closed(game, source_card)
        fixture.prepare(game, mana={"C": 1, "B": 1})
        fixture.checkpoint(game)
        fixture.cast_for(game, "A", card)
        decision = fixture.resolve(game)
        self.assertEqual("trigger.order", decision.kind)
        triggers = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        ids = [row["id"] for row in triggers]
        self.assertEqual(2, len(set(ids)))
        order = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": ids})
        self.assertEqual(2, fixture.trigger_count(game, card))
        fixture.choose_counter(game)
        self.assertEqual(1, fixture.trigger_count(game, card))
        game = fixture.replay(game, load=True)
        self.assertEqual("semantic.choice", fixture.resolve(game).kind)
        command = {"action_id": "choose", "choice": "token"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        answer = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(1, game.state.cards[card.object_id].counters["+1/+1"])
        self.assertEqual(1, sum(c.is_token and c.zone == "battlefield" and c.controller == "A"
                                for c in game.state.cards.values()))
        self.assertEqual(0, fixture.trigger_count(game, card))
        fixture.replay(game, load=True)
