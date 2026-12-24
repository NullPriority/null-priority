"""Wave B2h tests for Planechase (CR 901) invariants inside planar.py and rules/planes.py."""

from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quorune.model import StackItem
from quorune.planar import MeleeOpening, PlanarSetup
from quorune.rules.planes import (
    Ability,
    Chaos,
    CommandCard,
    PlanarAbility,
    PlanarAbilitySource,
    PlanarController,
    PlanarGrant,
    PlanarRef,
    Position,
)
from quorune.rules.variant_spec import Variant, VariantSpec
from quorune.team import TeamLedger
from quorune.variant_setup import Kind
from tests import test_planar_roll as rolls
from tests.test_impl255_01 import prepare


class WaveB2hPlanarTests(unittest.TestCase):
    def setUp(self):
        fixture = rolls.PlanarRollTests()
        fixture.setUp()
        self.table, self.host = fixture.table, fixture.host
        self.a, self.b, self.c, self.d = self.table.plan.turn_order

    def _turn_face_up_into_phenomenon(self, table):
        zone = next(z for z in table.plan.command if z.placed)
        face = replace(zone.placed[0], kind=Kind.PHENOMENON)
        planes = replace(
            table.planes,
            cards=tuple(replace(c, phenomenon=True) if c.ref.uid == face.uid else c for c in table.planes.cards),
        )
        return face, replace(table, planes=planes, plan=table.plan.with_zone(replace(zone, placed=(face,))))

    def test_phenomenon_departure_keeps_planeswalk_and_transfers_phenomenon_ability(self):
        face, table = self._turn_face_up_into_phenomenon(self.table)
        # Put a planeswalking ability on the stack (sample=2 -> planeswalker).
        with patch(rolls.SAMPLE, return_value=2):
            table, host = table.forced(self.host, self.a)
        phenom_item = StackItem(
            "ph1", "ph1", "triggered_ability", self.a, "Phenomenon",
            source_object_id=face.uid, context={"planar_generation": 0},
        )
        host.state.stack.append(phenom_item)
        result, staged = table.depart(host, (self.a,))
        # CR 901.10a: a phenomenon leaving does NOT remove the planeswalking ability.
        # CR 901.10b: the phenomenon's ability stays on the stack controlled by new planar controller.
        self.assertEqual(len(staged.state.stack), 2)
        self.assertEqual(staged.state.stack[0].semantic_key, "planechase.planeswalk")
        self.assertEqual(staged.state.stack[1].stack_id, "ph1")
        self.assertEqual(staged.state.stack[1].controller, self.b)
        self.assertEqual([z.owner for z in result.plan.command if z.placed], [self.b])

    def test_plane_departure_removes_planeswalking_ability_and_all_exit_clears_table(self):
        with patch(rolls.SAMPLE, return_value=2):
            table, host = self.table.forced(self.host, self.a)
        result, staged = table.depart(host, (self.a,))
        # Plane left -> planeswalking ability ceased to exist (CR 901.10a).
        self.assertEqual(staged.state.stack, [])
        self.assertTrue(result.events[0].resolved)
        # All players leaving clears planar_table cleanly.
        host.state.planar_table = self.table
        self.table.commit_departure(host, (self.a, self.b, self.c, self.d))
        self.assertIsNone(host.state.planar_table)

    def test_forced_rolls_do_not_raise_cost_and_have_no_numeric_results(self):
        with patch(rolls.SAMPLE, return_value=5):  # blank
            table, host = self.table.forced(self.host, self.a)
        self.assertEqual(table.events[-1].price, None)
        self.assertEqual(table.events[-1].results, ())
        # Next manual roll still costs 0 (CR 901.9).
        self.assertEqual(table.offer(host.state, self.a), 0)

        # Chaos roll captures face-up plane sources and still has no numeric result (CR 901.9b/9d).
        with patch(rolls.SAMPLE, return_value=1):  # chaos
            chaos_table, _ = table.forced(host, self.a)
        self.assertEqual(chaos_table.events[-1].results, ())
        self.assertEqual(len(chaos_table.events[-1].chaos), 1)
        self.assertEqual(chaos_table.events[-1].chaos[0].controller, self.a)

    def test_2hg_interleaved_departure_advances_to_primary_and_expands_you(self):
        plan = self.table.plan
        zone = next(z for z in plan.command if z.placed)
        plan = plan.with_zone(replace(zone, deck=zone.placed + zone.deck, placed=()))
        state = self.host.state
        state.started, state.current_turn = False, None
        # Teams: (a, c) and (b, d) interleaved across turn order (a, b, c, d).
        ledger = TeamLedger(((self.a, self.c), (self.b, self.d)))
        table = PlanarSetup.open_table(plan, state, ledger=ledger)
        self.assertEqual(table.planes.control.seat, self.a)
        source = table.planes.sources(Ability.STATIC)[0]
        grant = PlanarGrant(source, PlanarAbility("you", Ability.STATIC))
        # CR 901.12c: "you" applies to both teammates.
        self.assertEqual(table.recipients(grant), (self.a, self.c))
        # Secondary teammate cannot claim planar controller.
        bad_grant = PlanarGrant(PlanarAbilitySource(source.ref, self.c), PlanarAbility("you", Ability.STATIC))
        with self.assertRaises(ValueError):
            table.recipients(bad_grant)
        # Departing primary/secondary pair promotes next team's primary and uses its own deck (CR 901.12a/b).
        state.started = True
        state.current_turn = NS(player=self.a)
        after, _ = table.depart(self.host, (self.a,))
        self.assertEqual(after.planes.control.seat, self.b)
        self.assertEqual(after.planes.control.order, (self.b, self.d))
        self.assertEqual([z.owner for z in after.plan.command if z.placed], [self.b])

    def test_2hg_teammates_have_independent_special_action_roll_costs(self):
        plan = self.table.plan
        zone = next(z for z in plan.command if z.placed)
        plan = plan.with_zone(replace(zone, deck=zone.placed + zone.deck, placed=()))
        state = self.host.state
        state.started, state.current_turn = False, None
        team = (self.a, self.b)
        ledger = TeamLedger((team, (self.c, self.d)))
        table = PlanarSetup.open_table(plan, state, ledger=ledger)
        state.started = True
        state.current_turn = NS(player=self.a)
        state.active_player = state.priority_player = self.a
        state.phase, state.step = "precombat_main", "main"
        state.stack.clear()
        state.players[self.a].mana_pool["C"] = 2
        state.players[self.b].mana_pool["C"] = 0
        with patch(rolls.SAMPLE, return_value=5):
            after, host = table.special(self.host, self.a, team=team)
        # A's next roll costs 1; teammate B's first roll still costs 0 (CR 901.12d).
        self.assertEqual(after.offer(host.state, self.a, team=team), 1)
        self.assertEqual(after.offer(host.state, self.b, team=team), 0)

    def test_planes_controller_and_chaos_trigger_boundaries(self):
        ctrl = PlanarController(("A", "B", "C"), "C")
        self.assertEqual(ctrl.before_departure(("C",)), PlanarController(("A", "B"), "A"))
        self.assertEqual(ctrl.before_departure(("A", "B", "C")), PlanarController((), None))
        with self.assertRaises(ValueError):
            ctrl.before_departure(("Z",))
        with self.assertRaises(ValueError):
            ctrl.before_departure(("A", "A"))

        # Reserved chaos trigger key 311.7 cannot be duplicated in printed abilities.
        with self.assertRaises(ValueError):
            CommandCard(PlanarRef("p1"), "A", False, Position.FACE_UP, (PlanarAbility("311.7", Ability.TRIGGERED),))

        # Chaos.SYMBOL_ROLLED ignores phenomena; Chaos.FOR_OBJECT requires a target.
        _, table = self._turn_face_up_into_phenomenon(self.table)
        self.assertEqual(table.planes.chaos_triggers(Chaos.SYMBOL_ROLLED), ())
        with self.assertRaises(ValueError):
            table.planes.chaos_triggers(Chaos.FOR_OBJECT)
        with self.assertRaises(ValueError):
            table.planes.chaos_triggers(Chaos.SYMBOL_ROLLED, target=PlanarRef("x"))

    def test_melee_opening_finish_and_reduce_replay_deterministic(self):
        ring = tuple("ABCDEFGH")
        plan = prepare(ring, VariantSpec.resolve(Variant.GRAND_MELEE, ring))
        state = NS(
            started=False, pending_decision=None, current_turn=None,
            turn_order=plan.turn_order,
            players={s: NS(mulligan_status="kept") for s in ring},
        )
        opened = PlanarSetup.open_melee(plan, state)
        moved = opened.finish_marker(1)
        holder = moved.holders[0]
        r1 = moved.reduce_on_exit(holder)
        r2 = opened.finish_marker(1).reduce_on_exit(holder)
        self.assertEqual(r1, r2)
        self.assertIsInstance(r1, MeleeOpening)
        self.assertEqual(len(r1.sources()), 2)
