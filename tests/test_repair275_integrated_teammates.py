import unittest
from types import SimpleNamespace as NS

from quorune.errors import GameRuleError
from quorune.team import TeamLedger
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.effect_runtime.life_total_setting import (
    LifeRecipientRequired, _recipients,
)
from quorune.life_total_setting_model import LifeTotalValueSpec


class TeamEffects(unittest.TestCase):
    def setUp(self):
        self.seats = tuple("CADB")
        config = NS(format_name="two_headed_giant", giant_teams=dict(zip("ABCD", "xyxy")))
        self.state = NS(players=dict.fromkeys(self.seats), config=config, revision=3, event_sequence=2)
        self.ledger = TeamLedger.read(self.state)
        self.host = NS(active_seats=self.seats, state=self.state)

    def test_opponents(self):
        from quorune.semantic_choices.paired_token_creators import _opponents
        from quorune.semantic_choices.actual_life_transfer import ActualLifeTransferHandler
        query = NS(active_seats=self.seats, team_groups=self.ledger.pairs)
        handler = ActualLifeTransferHandler()
        context = NS(actor="A", query=query, stack_label="Transfer", source_ref="SOURCE")
        effect = dict(op=handler.operation, schema_version=1, player="A", amount=3)
        self.assertEqual(("D", "B"), _opponents(query, "A"))
        self.assertEqual(("D", "B"), handler.prepare(effect, context).preparation_intents[0].players)
        query.active_seats = ("A", "C")
        self.assertEqual((), _opponents(query, "A"))
        self.assertFalse(handler.prepare(effect, context).preparation_intents)
        query.team_groups = (("A",),)
        with self.assertRaises(SemanticChoiceError):
            _opponents(query, "A")
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(effect, context)

    def test_increment(self):
        from quorune.compiler.counter_replacement_templates import static_counter_quantity_replacement_handler
        from quorune.semantic_runtime.counter_replacements import collect_counter_placement_replacement_effects
        text = ("If one or more counters would be put on a permanent your team controls, "
                "that many plus one of each of those kinds of counters are put on that permanent instead.")
        _, descriptor, _ = static_counter_quantity_replacement_handler(text, capability_profile="traditional")
        program = NS(handlers=(descriptor,), coverage=(), key="increment")
        self.host.semantic_program_is_current_trusted = lambda p: p is program
        self.host.semantics = NS(runtime_handler_programs_for_oracle=lambda *a, **k: (program,))
        source = NS(object_id="obj", ref="SOURCE", controller="A", oracle_id="inc",
                    phased_out=False, zone="battlefield")

        def collect():
            return collect_counter_placement_replacement_effects(self.host, sources=(source,))

        effects = collect()
        self.assertEqual(["A", "C"], [e.conditions["target_controller"]["eq"] for e in effects])
        self.assertEqual(2, len({e.effect_id for e in effects}))
        self.assertEqual(effects, collect())
        self.host.active_seats = tuple("ADB")
        self.assertEqual(effects[:1], collect())
        self.state.config = NS(format_name="traditional")
        self.host.active_seats = self.seats
        self.assertEqual(effects[:1], collect())

    def test_team_retry(self):
        from quorune.replacement_decisions import _issue_life_team, complete_replacement_order_choice
        host = self.host
        item = NS(controller="A", ref="Stack")
        self.state.stack = [item]
        value = LifeTotalValueSpec("fixed", 8)
        effect = dict(op="set_life_total", scope="all_active_players", value=value.to_dict(), schema_version=1)
        lives = dict.fromkeys(self.seats, 30)
        decisions, committed = [], []

        def issue(**data):
            decision = NS(**data, decision_id=str(len(decisions)))
            decisions.append(decision)
            return decision

        def run(**kwargs):
            try:
                committed.append(_recipients(host, self.ledger, self.seats, lives, "A", None, value))
            except LifeRecipientRequired as required:
                _issue_life_team(host, item, effect, ([], None, "life", 0), required)

        def answer(seat, recipient):
            decision = decisions[-1]
            self.assertEqual([seat], decision.actors)
            decision.responses = {seat: {"replacement": recipient}}
            complete_replacement_order_choice(host, decision, error_type=GameRuleError)

        host._continue_resolution = run
        host._semantic_frame = lambda *args, **kwargs: {}
        host._validate_semantic_frame = lambda frame, parent: self.assertIs(item, parent)
        host.permissions = NS(issue=issue)
        run()
        with self.assertRaises(GameRuleError):
            answer("C", "B")
        answer("C", "A")
        self.assertEqual({"D"}, set(decisions[-1].payload_by_actor))
        self.assertNotIn("answers", decisions[-1].payload_by_actor["D"])
        lives["C"] = 29
        with self.assertRaises(GameRuleError):
            answer("D", "B")
        self.assertFalse(committed)
        lives["C"] = 30
        answer("D", "B")
        self.assertEqual([("A", "B")], committed)
        run()
        self.assertEqual(["C"], decisions[-1].actors)
