import json
from dataclasses import replace
from pathlib import Path
import test_recipient_control as recipients
import test_opponent_greater_metrics as metrics
from inherited_composition_fixture import InheritedNativeFixture


import unittest
from types import SimpleNamespace
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.selection import land_difference_search as search
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_fixed_creature_power_damage import card_record


class LandDifferenceTests(unittest.TestCase):
    def test_printed_trigger(self):
        text = ("Flying\nWhen this creature leaves the battlefield, choose an opponent who controls more lands "
                "than you. Search your library for a number of Plains cards equal to the difference, reveal those "
                "cards, put one of them onto the battlefield tapped and the rest into your hand, then shuffle.")
        ir = compile_oracle_card(card_record(text, type_line="Creature — Pegasus"),
            capability_registry=load_default_capability_registry(), capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)

    def test_chosen_opponent_and_rejections(self):
        host = SimpleNamespace(state=None, _effective_card_data=lambda card: {"type_line": card.line})
        cards = [SimpleNamespace(owner="A", zone="library", ref=str(i), line="Land — Island Plains")
                 for i in range(4)]
        def allocate(seat, chosen):
            return search.plains_search_destinations(host, "A", seat, chosen, frozenset("0123"))
        with patch.object(search, "current_player_metric_values", return_value={"A": 2, "B": 3, "C": 7, "D": 2}):
            self.assertEqual(("battlefield", "hand", "hand", "hand"), allocate("C", cards))
            self.assertEqual((), allocate("B", []))
            for seat, chosen in (("B", cards), ("D", []), (None, []), ("C", cards[:1] * 2)):
                with self.assertRaises(GameRuleError):
                    allocate(seat, chosen)
            cards[0].line = "Basic Land — Island"
            with self.assertRaises(GameRuleError):
                allocate("C", cards)
        with patch.object(search, "current_player_metric_values", return_value={"A": 2, "B": 2}):
            self.assertEqual((), allocate(None, []))
            with self.assertRaises(GameRuleError):
                allocate(None, cards)

    def test_closed_descriptor_and_mutation(self):
        from quorune.semantic_choices import land_surplus as owner
        spec = owner.search("B", 5)
        owner.validate(spec)
        for change in ({"reveal": False}, {"count": {"minimum": 0, "maximum": True}},
                       {"land_surplus_opponent": None}, {"extra": True}):
            with self.assertRaises(GameRuleError):
                owner.validate({**spec, **change})
        with patch("quorune.compiler.departure_land_search.departure_search_node", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_printed_trigger()


class DepartureSearchTests(InheritedNativeFixture, unittest.TestCase):
    scene = recipients.RecipientControlNativeTests.scene
    reject = recipients.RecipientControlNativeTests.reject
    finish = recipients.RecipientControlNativeTests.finish
    select_search = metrics.OpponentGreaterMetricNativeTests.select_search

    @classmethod
    def setUpClass(cls):
        recipients.RecipientControlNativeTests.setUpClass.__func__(cls)
        folder = Path(cls.temporary.name)
        path = folder / "departure.sqlite3"
        fixtures = recipients.ROOT / "tests/fixtures"
        recipients.build_fixture_database([folder / "basic.json", fixtures / "recipient-control-cards.json",
                                           fixtures / "precons-finish-cards.json"], path)
        cls.db = recipients.CardDatabase(path)

    def board(self, behind=True):
        extra = {}
        def before(s, source, gift):
            if behind:
                for seat, count in (("B", 1), ("C", 4)):
                    for i in range(count):
                        self.add(s.engine, "Island", seat=seat, ref=f"land-{seat}-{i}")
            extra["bounce"] = self.add(s.engine, "Boomerang", seat="B", zone="hand")
            s.state.players["B"].mana_pool["U"] = 2
            extra["first"] = self.add(s.engine, "Tundra", zone="library")
            extra["second"] = self.add(s.engine, "Generic Bound Plains", zone="library", ref="second-plains")
            extra["wrong"] = self.add(s.engine, "Forest", zone="library")
        s, source, _, private = self.scene("Boreas Charger", zone="battlefield", before=before)
        return s, source, private, extra

    def test_departure_choice_rollback_and_replay(self):
        for opponent in ("B", "C", None):
            s, source, private, x = self.board(opponent is not None)
            self.cast(s, "B", x["bounce"], [source.ref])
            decision = self.resolve(s)
            if opponent:
                self.assertEqual("semantic.choice", decision.kind)
                self.reject(s, "A", {"action_id": "choose", "choice": "D"})
                result = s.act("pilot:A", {"action_id": "choose", "choice": opponent})
                self.assertTrue(result.ok, result.summary)
                decision = self.resolve(s)
            self.assertEqual("semantic.search", decision.kind)
            refs = [x[k].ref for k in ("first", "second")]
            for viewer in "BCD":
                self.assertNotIn(refs[0], json.dumps(s.packet("pilot:" + viewer, full=True)))
            self.reject(s, "A", {"action_id": "choose", "search_cards": [x["wrong"].ref]})
            if opponent != "C":
                self.reject(s, "A", {"action_id": "choose", "search_cards": refs})
            chosen = refs if opponent == "C" else refs[:1] if opponent else []
            s = self.select_search(s, chosen)
            first = s.state.cards[x["first"].object_id]
            self.assertEqual("battlefield" if chosen else "library", first.zone)
            if chosen:
                self.assertTrue(first.tapped)
            if opponent == "C":
                self.assertEqual("hand", s.state.cards[x["second"].object_id].zone)
                self.assertIn(refs[1], json.dumps(s.packet("pilot:D", full=True)))
            self.finish(s, private)

    def test_departure_dependency_withdrawal(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.semantic_choices.land_surplus import CAP
        s, source, _, _ = self.board()
        program = next(p for p in s.engine.semantics.programs_for_oracle(source.oracle_id)
                       if CAP in p.capability_dependencies)
        deps = tuple(k for k in program.capability_dependencies if k != CAP)
        stripped = replace(program, coverage=(), capability_dependencies=deps,
            capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAP, bound["blockers"])
