import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune import fixed_damage_set as fixed
from quorune.announced_damage import AllocatedDamageRecipient
from quorune.damage_modifier_state import (
    DamageModifierDuration, DamageModifierError, DamagePreventionShield, PreventionMode,
)
from quorune.damage_prevention import _shield_replacement_effect
from quorune.damage_prevention_creation import (
    DamageSourceReferences, PreventionShieldCreationRequest, PreventionSubjectAllocation,
    plan_prevention_shield_creation,
)
from quorune.damage_source import DamageSourceSnapshot
from quorune.damage_values import DamageProposal, DamageRecipientSnapshot
from quorune.replacement.damage_redirection import bind_nested_damage, seal_damage_influence
from quorune.replacement.model import ReplacementEventBatch
from quorune.rules.influence_snapshot import InfluenceSnapshot
from tests import test_influence_replacements as fixtures


class DamageRepairTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.InfluenceReplacementTests()
        self.state = NS(influence_snapshot=InfluenceSnapshot(self.fixture.seats, (1,) * 4, True),
                        damage_prevention_shields=(), cards={}, revision=1, event_sequence=1,
                        active_seats=lambda: self.fixture.seats, turn_sequence=1)
        self.hit = DamageProposal(
            "hit", DamageSourceSnapshot("spell", "s", "s@1", "C", "C"),
            DamageRecipientSnapshot("B", "player", "B"), 5, False, "test",
        )

    def test_stack_alias(self):
        card = NS(zone="stack", phased_out=False, face_down=False, object_id="s")
        refs = DamageSourceReferences(frozenset(), frozenset(), frozenset({("s", "alias")}), False)
        self.assertTrue(refs.permits(card, "alias"))
        for other in (("s", "other"), ("t", "alias")):
            self.assertFalse(replace(refs, spells=refs.spells | {other}).permits(card, "alias"))

    def test_repair284_damage_DamageRepairTests_planar(self):
        state = self.state
        state.cards["p"] = NS(zone="command", face_down=False, phased_out=False,
                              ref="plane", object_id="p", controller="A")
        host = NS(state=state, _effective_card_data=lambda card: {"type_line": "Plane"},
                  _type_parts=lambda line: ((line.lower(),), (), ()))
        request = PreventionShieldCreationRequest(
            "plane", "A", PreventionMode.ALL, DamageModifierDuration.UNTIL_END_OF_TURN,
            (PreventionSubjectAllocation("*", None),),
        )
        shield, = plan_prevention_shield_creation(host, request).shields
        state.cards.clear()
        with self.assertRaises(DamageModifierError):
            DamagePreventionShield.from_dict(dict(shield.to_dict(), planar_origin=1))
        for saved, expected in ((shield, 5), (replace(shield, planar_origin=False), 0)):
            restored = DamagePreventionShield.from_dict(saved.to_dict())
            state.damage_prevention_shields = (restored,)
            event = seal_damage_influence(state, self.hit.event())
            batch = ReplacementEventBatch("batch", (event,), self.fixture.seats)
            result = self.fixture.resolve(batch, _shield_replacement_effect(restored))
            self.assertEqual(expected, result.events[0].payload["prevented"])

    def test_intermediate(self):
        shield = self.fixture.shield()
        effect = _shield_replacement_effect(shield)
        parent, = self.fixture.batch(shields=(shield,)).events
        child = replace(self.hit.event(), kind="life.gain", payload={"amount": 2})
        middle = bind_nested_damage(parent, child, effect)
        self.assertIsNotNone(bind_nested_damage(middle, self.hit.event(), effect))
        distant = replace(self.hit, recipient=DamageRecipientSnapshot("C", "player", "C"))
        self.assertIsNone(bind_nested_damage(middle, distant.event(), effect))

    def test_repair284_damage_DamageRepairTests_actor(self):
        with patch.object(fixed, "source_snapshot", return_value=self.hit.source), (
            patch.object(fixed, "recipient_snapshot", return_value=self.hit.recipient)
        ), patch.object(fixed, "resolve_damage_batch") as resolve:
            fixed.resolve_fixed_damage_set(
                NS(state=self.state), actor="A", source_ref="spell", amount=5, spec=None,
                reason="test", allocated_recipients=(AllocatedDamageRecipient("B", None, 5),),
            )
        proposal, = resolve.call_args.args[1]
        event = seal_damage_influence(self.state, proposal.event(), effect_controller=proposal.effect_controller)
        batch = ReplacementEventBatch("batch", (event,), self.fixture.seats)
        for seat, expected in (("C", 2), ("D", 5)):
            result = self.fixture.resolve(batch, self.fixture.redirect(seat))
            self.assertEqual(expected, sum(row.payload["amount"] for row in result.events))
