from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune import fixed_damage_set as damage
from quorune.damage_source import DamageSourceSnapshot
from quorune.damage_values import DamageProposal, DamageRecipientSnapshot
from quorune.replacement.damage_redirection import redirect_in_range, seal_damage_influence
from quorune.replacement.model import ReplacementEffectError
from quorune.rules.clash import clash_opponents
from quorune.rules.influence import ChoiceKind, InfluenceChoice, opponents_for
from quorune.rules.influence_snapshot import EffectOrigin, InfluenceError, InfluenceSnapshot
from quorune.team import TeamLedger
from tests.test_influence_effects import Host, MASS


class JoinedTeams(TestCase):
    def test_opposition_and_range(self):
        order = ("D", "A", "B", "C")
        state = NS(players=dict.fromkeys(order), config=NS(format_name="archenemy", archenemy_seat="B"))
        host = NS(state=state, apnap_order=lambda: order)
        ledger = TeamLedger.read(state)
        self.assertEqual(ledger.members("D"), ("D",))
        self.assertEqual(clash_opponents(host, "D"), ("B",))
        self.assertEqual(opponents_for(order, "D", ledger.opposition_groups(order)), ("B",))
        state.config = NS(format_name="two_headed_giant", giant_teams=dict(A="x", B="x", C="y", D="y"))
        self.assertEqual(clash_opponents(host, "D"), ("A", "B"))
        state.influence_snapshot = InfluenceSnapshot(order, (1,) * 4)
        self.assertEqual(clash_opponents(host, "D"), ("A",))

    def test_frozen_seats(self):
        ring = InfluenceSnapshot(tuple("ABCDE"), (1,) * 5)
        live = tuple("ACDE")
        self.assertEqual(ring.participants("A", live), ("A", "E"))
        self.assertEqual(ring.participants("A", live, EffectOrigin.RESTART), live)
        with self.assertRaises(InfluenceError):
            ring.participants("A", set(live), EffectOrigin.RESTART)
        for kind in (ChoiceKind.TARGET_OBJECT, ChoiceKind.ACTIVATION):
            choice = InfluenceChoice("A", "A", kind)
            source = NS(owner="A", controller="E", tapped=False)
            self.assertTrue(choice.authorize(ring, source))
            source.controller = "C"
            self.assertFalse(choice.authorize(ring, source))
            self.assertFalse(source.tapped)

    def test_redirect_cause(self):
        source = DamageSourceSnapshot("spell", "s", "s@1", "C", "C")
        event = DamageProposal("hit", source, DamageRecipientSnapshot("B", "player", "B"),
                               5, False, "test").event()
        frame = NS(controller="A", source_object_id="p", context={"currently_resolving": True})
        state = NS(stack=[frame], damage_prevention_shields=(),
                   influence_snapshot=InfluenceSnapshot(tuple("ABCDE"), (1,) * 5, planechase=True))
        endpoint = NS(target_kind="player", target="C")
        sealed = seal_damage_influence(state, event)
        self.assertFalse(redirect_in_range(sealed.payload, endpoint))
        self.assertEqual(sealed.payload["source_controller"], "C")
        plane = DamageSourceSnapshot("plane", "p", "p@1", "E", "E", zone="command", types=("plane",))
        frame.context["source_damage_snapshot"] = plane.to_dict()
        self.assertTrue(redirect_in_range(seal_damage_influence(state, event).payload, endpoint))
        self.assertFalse(redirect_in_range(sealed.payload, endpoint))
        frame.context["source_logical_object_id"] = "p@2"
        with self.assertRaises(ReplacementEffectError):
            seal_damage_influence(state, event)

    def test_fixed_damage_ancestry(self):
        source = DamageSourceSnapshot("spell", "s", "s@1", "C", "C")
        phenomenon = DamageSourceSnapshot("ref", "p", "p@1", "E", "E", zone="command",
                                          types=("phenomenon",))
        for melee, expected in ((False, "CDEAB"), (True, "EAB")):
            host = Host(InfluenceSnapshot(tuple("ABCDE"), (1,) * 5, True, melee))
            host.state.stack = [NS(controller="A", source_object_id="p", context={
                "currently_resolving": True, "source_damage_snapshot": phenomenon.to_dict(),
            })]

            def recipient(host, ref, *, actor):
                row = next(row for row in host.rows if row.ref == ref)
                return DamageRecipientSnapshot(ref, "permanent", row.controller, row.object_id,
                                               row.logical_object_id, row.owner, row.types)

            with (patch.object(damage, "source_snapshot", return_value=source),
                  patch.object(damage, "recipient_snapshot", side_effect=recipient),
                  patch.object(damage, "resolve_damage_batch", return_value=NS(
                      events=(), changed_objects=(), changed_players=())) as batch):
                damage.resolve_fixed_damage_set(host, actor="A", source_ref="spell",
                                                amount=1, spec=MASS, reason="test")
                self.assertEqual(tuple(p.recipient.controller for p in batch.call_args.args[1]),
                                 tuple(expected))
