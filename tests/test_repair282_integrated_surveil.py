"""CR 701.25b extended private windows and committed loyalty returns."""
from dataclasses import replace
import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quorune.rules.library_surveillance import SurveilledCardResult, SurveilResult
from quorune.rules.surveil_nonland_return import recovery_surveil_effect
from quorune.semantic_choices.counter_coordination import _with_committed_quantity_followup
from quorune.semantic_choices.engine_coordination import SemanticChoiceCoordinationMixin
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.surveil import SurveilChoiceHandler
from tests.test_repair278_draw import card, context, saved


GRANT = "You may look at two additional cards while you surveil"


class RecoveryTests(unittest.TestCase):
    def test_loyalty(self):
        from test_loyalty_surveil_stun import LoyaltySurveilStunTests as Fixture

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        driver = Fixture()
        game = driver.session(70125282)
        source = driver.source(game)
        cards = [driver.add(game.engine, name, zone="library", ref="hidden-surveil-" + str(i))
                 for i, name in enumerate(("Naturalize", "Plains", "Sol Ring"))]
        decoy = driver.add(game.engine, "Cloudshift", zone="graveyard", ref="earlier-spell")
        driver.prepare(game)
        driver.checkpoint(game)
        original = SemanticChoiceCoordinationMixin._semantic_choice_query

        def granting(engine, *args, **kwargs):
            # Supply only the effective permission. Use real decisions, commits and replay.
            query = original(engine, *args, **kwargs)
            return replace(query, object_rows=tuple(
                replace(row, keywords=(GRANT,)) if row.ref == source.ref else row
                for row in query.object_rows
            ))

        with patch.object(SemanticChoiceCoordinationMixin, "_semantic_choice_query", granting):
            driver.activate_surveil(game, source)
            self.assertEqual("semantic.choice", driver.resolve(game).kind)
            for seat in "ABCD":
                decision = game.packet("pilot:" + seat, full=True)["decision"]
                self.assertNotIn("hidden-surveil-", json.dumps(decision))
            choose = {"action_id": "choose", "additional": 2}
            driver.reject(game, "A", {**choose, "additional": 1})
            driver.accept(game, "A", choose)
            refs = [row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]]
            self.assertCountEqual([c.ref for c in cards], refs)
            for seat in "BCD":
                self.assertNotIn("hidden-surveil-", json.dumps(game.packet("pilot:" + seat, full=True)))
            game = driver.replay(game, load=True)
            command = {"action_id": "choose", "cards": {"top": [], "graveyard": refs}}
            driver.reject(game, "B", command)
            driver.reject(game, "A", choose)
            driver.accept(game, "A", command)
            self.assertEqual(["hand", "graveyard", "hand", "graveyard"],
                             [driver.current(game, c).zone for c in (*cards, decoy)])
            self.assertFalse(game.state.stack)
            driver.reject(game, "A", command)
            driver.replay(game, load=True)

    def test_receipts(self):
        ctx = context(card("source", "battlefield", keywords=(GRANT,)), *map(card, "abc"))
        handler = SurveilChoiceHandler()
        offer = handler.prepare(recovery_surveil_effect("A"), ctx)
        repeat = handler.complete(saved(offer), {"additional": 2}, ctx.query).repeat_effect
        window = handler.prepare(repeat, ctx)
        completion = handler.complete(saved(window), {"cards": {"top": [], "graveyard": list("cab")}}, ctx.query)
        intent, = completion.intents
        ids = {row.ref: row for row in intent.arrangement.looked}
        arrivals = tuple(SurveilledCardResult(ids[r], "graveyard", r + "@2") for r in "cab")
        receipt = SurveilResult("A", 1, 3, arrivals)
        cards = {r: NS(ref=r, object_id=r, zone="graveyard", owner="A", logical_object_id=r + "@2",
                       is_card_object=True, zone_change_counter=1) for r in "abc"}
        host = NS(state=NS(cards=cards), _type_parts=lambda line: ({line},),
                  _effective_card_data=lambda c: {"type_line": "instant"})

        def bind(result, pending=completion):
            return _with_committed_quantity_followup(
                host, pending, intent, 0, result, effect=window.continuation_effect,
            )

        bound = bind(receipt)
        self.assertEqual(list("cab"), [row["card"] for row in bound.prepend_effects])
        with self.assertRaises(SemanticChoiceError):
            bind(receipt, bound)
        for bad in (replace(receipt, looked_count=4), replace(receipt, cards=arrivals[::-1]),
                    replace(receipt, cards=(replace(arrivals[0], identity=replace(
                        ids["c"], logical_object_id="earlier")), *arrivals[1:]))):
            with self.assertRaises(SemanticChoiceError):
                bind(bad)
        cards["a"].logical_object_id = "later"
        redirected = replace(receipt, cards=(*arrivals[:2], replace(arrivals[2], destination="exile")))
        self.assertEqual(["c"], [row["card"] for row in bind(redirected).prepend_effects])
