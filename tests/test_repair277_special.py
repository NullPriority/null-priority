from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import test_granted_special_actions as grants
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.rules.action_catalog import commit_granted_special
from quorune.rules.action_proposals import ActionOffer, freeze_json
from quorune.rules.casting import lifecycle_costs as costs
from quorune.rules.staged_cast_lifecycles import PlotOrigin, staged_candidates, validate_staging_quote
from quorune.semantic_runtime.action_permissions import GrantedKind
from quorune.zone_object_state import mark_fixed_zone_cast_designation


class SpecialTests(TestCase):
    setUp = grants.GrantedSpecialTests.setUp
    response = grants.GrantedSpecialTests.response

    def test_boundary(self):
        self.state.event_sequence = 16
        self.grant = replace(self.grant, before_event=17)
        reply = self.response()
        self.state.event_sequence = 17
        with self.assertRaises(GameRuleError):
            commit_granted_special(self.host, seat="A", response=reply)
        self.assertTrue(self.trigger.active)

    def test_receipt(self):
        grant = replace(self.grant, kind=GrantedKind.IGNORE, generic=1)
        grant.record_payment(self.state)
        self.assertTrue(grant.ignored(self.state))
        self.assertFalse(replace(grant, actor="C").ignored(self.state))
        with self.assertRaises(GameRuleError):
            grant.record_payment(self.state)

    def test_repair277_special_SpecialTests_copy(self):
        self.card.owner = self.card.controller = "A"
        self.card.zone = "hand"
        self.state.players["A"].zones["hand"].append("obj")
        grant = replace(self.grant, kind=GrantedKind.DISCARD, authority="oracle")
        self.host.card_record = lambda card: NS(
            oracle_id="oracle", name="Circling Vultures",
            oracle_text="You may discard Circling Vultures any time you could cast an instant.",
        )
        self.assertTrue(grant.current(self.host, "A"))
        self.card.annotations["copy_overrides"] = {}
        self.assertFalse(grant.current(self.host, "A"))

    def test_foretold(self):
        card = CardInstance("e", "E1", "oracle", "Island", "A", "A", "exile")
        line = "Foretell {1}{U}"
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        mark_fixed_zone_cast_designation(card, spec=spec, turn_sequence=3, viewers=("A", "B"))
        self.assertEqual(costs.foretold_stack_context(card), {"was_foretold": True})
        self.assertEqual(card.known_to, ["A"])
        card.zone_change_counter += 1
        self.assertEqual(costs.foretold_stack_context(card), {})

    def test_plot(self):
        self.card.zone = "command"
        self.card.owner = "A"
        self.state.players["A"].zones["command"].append("obj")
        grant = PlotOrigin("A", self.card.logical_object_id, "command", 4, "effect")
        self.host.turn_priority.plot_origins = lambda seat: (grant,)
        self.assertEqual(list(staged_candidates(self.host, "A")), [self.card])
        self.card.zone_change_counter += 1
        self.assertFalse(list(staged_candidates(self.host, "A")))

    def test_sneak(self):
        self.state.active_player = "A"
        self.state.phase, self.state.step = "combat", "declare_blockers"
        self.state.combat = NS(blockers_declared=True)
        self.card.zone = "exile"
        line = "Sneak {B}"
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        with patch.object(costs, "compiled_fixed_cast_lifecycle_specs", return_value=(spec,)):
            for actor in ("A", "B"):
                schema = costs.with_fixed_cast_lifecycle_costs(
                    self.host, self.card, {}, suppress_source_costs=False, actor=actor)
                self.assertEqual(bool(schema["alternate_costs"]), actor == "A")

    def test_quote(self):
        offer = ActionOffer("suspend:ref", "suspend", "A", "Suspend",
                            payload=freeze_json({"counter_count": 1}))
        validate_staging_quote(offer, {"counter_count": 1})
        with self.assertRaises(GameRuleError):
            validate_staging_quote(offer, {"counter_count": True})
