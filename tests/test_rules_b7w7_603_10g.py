"""B7-w7 tests for CR 603.10g (planeswalk-away lookback) and CR 701.31d (planeswalk to/away from)."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.planar import PlanarSetup
from quorune.rules.planes import (
    Ability,
    PlanarAbility,
    PlanarAbilitySource,
    PlanarGrant,
    PlanarRef,
    Position,
)
from quorune.team import TeamLedger
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


_PLANAR_SAMPLE = "quorune.rules.die_roll_occurrence.roll_fixed_die"
_ENCOUNTER = PlanarAbility("encounter", Ability.TRIGGERED)
_AWAY = PlanarAbility("planeswalk_away", Ability.TRIGGERED)
_OTHER = PlanarAbility("other_trigger", Ability.TRIGGERED)


class _Host:
    def __init__(self, state):
        self.state = state
        self.active_seats = tuple(state.turn_order)

    def _stabilize(self):
        return False


def _make_state(plan, seed):
    state = GameState(
        game_id=f"b7w7-{seed}",
        config=GameConfig(format_name="planechase", seed=seed),
        players={n: PlayerState(n, n, life=20) for n in plan.turn_order},
        cards={},
        deck_names={},
        commander_oracle_ids={},
        turn_order=list(plan.turn_order),
        current_turn=None,
        last_normal_turn_player=None,
    )
    for player in state.players.values():
        player.mulligan_status = "kept"
    return state


def _activate_turn(state, seat, seq=1):
    state.started = True
    state.current_turn = TurnEntry(f"t{seq}", seat)
    state.turn_sequence = seq
    state.active_player = state.priority_player = seat
    state.phase, state.step = "precombat_main", "main"
    state.priority_passes = [state.turn_order[-1]]


def _build_planechase(seed, *, ledger=TeamLedger(), make_second_phenom=False,
                      away_first=True, extra_other=False, all_away=False):
    seats = tuple(
        Seat(
            name,
            tuple(Card(f"{name}-{i}", f"Plane {name} {i}", Kind.PLANE, nontraditional=True) for i in range(10)),
        )
        for name in "ABCD"
    )
    die = ("chaos", "planeswalker") + ("blank",) * 4
    plan = VariantSetup.resolve(Profile.PLANECHASE, seats, seed, die=die)
    first_zone = next(z for z in plan.command if z.owner == plan.first)
    phenom_card = None
    if make_second_phenom:
        phenom_card = replace(first_zone.deck[1], kind=Kind.PHENOMENON)
        plan = plan.with_zone(replace(first_zone, deck=(first_zone.deck[0], phenom_card) + first_zone.deck[2:]))

    catalog = {c.uid: () for z in plan.command for c in z.deck}
    if all_away:
        for uid in list(catalog):
            catalog[uid] = (_AWAY,)
    elif away_first:
        slots = (_AWAY, _OTHER) if extra_other else (_AWAY,)
        catalog[first_zone.deck[0].uid] = slots
    if phenom_card is not None:
        catalog[phenom_card.uid] = (_ENCOUNTER, _AWAY) if all_away else (_ENCOUNTER,)

    state = _make_state(plan, seed)
    table = PlanarSetup.open_table(plan, state, ledger=ledger, printed=catalog)
    state.planar_table = table
    _activate_turn(state, plan.first)
    return table, _Host(state), plan.turn_order, catalog


class CR60310gPlaneswalkAwayTests(unittest.TestCase):
    """CR 603.10g: Lookback-in-time snapshots for planeswalk-away triggered abilities."""

    def test_positive_away_grant_captured_with_pre_concealment_generation_only(self):
        table, host, (a, b, _c, _d), _catalog = _build_planechase(60310701, extra_other=True)
        opening_card = table.deck_for(a).placed[0]
        old_ref = PlanarRef(opening_card.uid, 0)

        # Plane with _AWAY and _OTHER has not been walked away from yet -> recipients fails closed.
        premature = PlanarGrant(PlanarAbilitySource(old_ref, a), _AWAY)
        with self.assertRaises(ValueError):
            table.recipients(premature)

        walked = table.instruct_walk(host, a)
        event, = walked.walks
        expected = PlanarGrant(PlanarAbilitySource(old_ref, a), _AWAY)

        # Only the explicitly bound planeswalk_away slot is captured (not _OTHER).
        self.assertEqual(event.away_grants, (expected,))
        self.assertEqual(walked.recipients(expected), (a,))
        self.assertIsNone(event.encounter_grant)

        # The physical plane is now face down in deck at generation 1.
        moved = next(c for c in walked.planes.cards if c.ref.uid == opening_card.uid)
        self.assertIs(moved.position, Position.DECK)
        self.assertEqual(moved.ref.generation, 1)

        # A second walk from a plain plane (no _AWAY slot) captures empty away_grants.
        second = walked.instruct_walk(host, a)
        self.assertEqual(second.walks[-1].away_grants, ())

        # Original lookback grant still resolves to controller A after subsequent walks.
        self.assertEqual(second.recipients(expected), (a,))
        # Non-controller B cannot claim the grant even after turn rotation.
        _activate_turn(host.state, b, seq=2)
        with self.assertRaises(ValueError):
            second.recipients(PlanarGrant(PlanarAbilitySource(old_ref, b), _AWAY))

    def test_negative_tampered_away_grants_fail_closed_without_state_drift(self):
        table, host, (a, b, _c, _d), _catalog = _build_planechase(60310702)
        walked = table.instruct_walk(host, a)
        event, = walked.walks
        grant, = event.away_grants
        other_uid = walked.deck_for(a).placed[0].uid

        tampered = (
            replace(event, away_grants=()),
            replace(event, away_grants=(grant, grant)),
            replace(event, away_grants=(replace(grant, source=replace(grant.source, controller=b)),)),
            replace(event, away_grants=(replace(grant, source=replace(grant.source, ref=PlanarRef(grant.source.ref.uid, 1))),)),
            replace(event, away_grants=(replace(grant, ability=_OTHER),)),
            replace(event, away_grants=(PlanarGrant(PlanarAbilitySource(PlanarRef(other_uid, 0), a), _AWAY),)),
            replace(event, away_grants=list(event.away_grants)),
        )
        for bad_event in tampered:
            bad = replace(walked, walks=(bad_event,))
            host.state.planar_table = bad
            with self.assertRaises(ValueError):
                bad.instruct_walk(host, a)
            self.assertIs(host.state.planar_table, bad)

        # Uncaptured card without _AWAY slot fails recipients().
        with self.assertRaises(ValueError):
            walked.recipients(PlanarGrant(PlanarAbilitySource(PlanarRef(other_uid, 0), a), _AWAY))

        # Restoring the valid table resumes cleanly.
        host.state.planar_table = walked
        self.assertEqual(len(walked.instruct_walk(host, a).walks), 2)

    def test_interaction_away_and_encounter_coexist_across_turn_rotation(self):
        table, host, (a, b, _c, _d), _catalog = _build_planechase(60310703, make_second_phenom=True)
        origin_uid = table.deck_for(a).placed[0].uid

        walked = table.instruct_walk(host, a)
        event, = walked.walks
        away_grant, = event.away_grants
        encounter_grant = event.encounter_grant
        self.assertIsNotNone(encounter_grant)
        self.assertEqual(away_grant.source.ref, PlanarRef(origin_uid, 0))
        self.assertEqual(away_grant.source.controller, a)
        self.assertEqual(encounter_grant.source.ref, event.destination)
        self.assertEqual(encounter_grant.source.controller, a)

        # Turn rotates to B while both triggers are pending.
        _activate_turn(host.state, b, seq=2)
        current = walked.before_priority(host, pending=(away_grant, encounter_grant))
        self.assertEqual(current.planes.control.seat, b)
        self.assertEqual(current.recipients(away_grant), (a,))
        self.assertEqual(current.recipients(encounter_grant), (a,))
        self.assertEqual(current.walks, walked.walks)

        # Once the encounter trigger leaves pending, phenomenon stabilization walks away
        # even if the old away_grant is still passed (different ref/generation).
        stabilized = current.before_priority(host, pending=(away_grant,))
        self.assertEqual(len(stabilized.walks), 2)
        self.assertEqual(stabilized.walks[-1].cause, "phenomenon")
        self.assertEqual(stabilized.walks[-1].controller, b)
        self.assertEqual(stabilized.walks[-1].origins, (event.destination,))

    def test_interaction_replay_determinism_and_cycling_generations(self):
        def run_sequence():
            table, host, (a, _b, _c, _d), _catalog = _build_planechase(60310704, all_away=True)
            deck_len = len(table.deck_for(a).deck) + len(table.deck_for(a).placed)
            cur = table
            for _ in range(deck_len + 2):
                cur = cur.instruct_walk(host, a)
            return cur

        first = run_sequence()
        second = run_sequence()
        self.assertEqual(first.walks, second.walks)

        # The starting plane cycled through generation 0 and was walked away from again at generation 1.
        first_uid = first.walks[0].origins[0].uid
        matching = [
            g
            for event in first.walks
            for g in event.away_grants
            if g.source.ref.uid == first_uid
        ]
        self.assertEqual([g.source.ref.generation for g in matching], [0, 1])

    def test_multiplayer_departure_and_multiple_origins_capture_away_grants(self):
        table, host, (a, b, c, _d), _catalog = _build_planechase(60310705, all_away=True)
        # Stage a second face-up plane owned by B alongside A's face-up plane.
        zone_b = table.deck_for(b)
        ref_b = table._ref(zone_b.deck[0].uid, Position.DECK)
        staged = replace(
            table,
            plan=table.plan.with_zone(zone_b.reveal_after(0)),
            planes=table.planes.transition(ref_b, Position.FACE_UP),
        )
        host.state.planar_table = staged
        ref_a = next(c_obj.ref for c_obj in staged.planes.cards if c_obj.owner == a and c_obj.position is Position.FACE_UP)

        staged.commit_departure(host, (a,))
        after = host.state.planar_table
        event = after.walks[-1]
        self.assertEqual(event.cause, "departure")
        self.assertEqual(event.controller, b)
        self.assertEqual(set(event.origins), {ref_a, ref_b})
        self.assertEqual(event.bottom, (ref_b.uid,))

        grant_a = PlanarGrant(PlanarAbilitySource(ref_a, b), _AWAY)
        grant_b = PlanarGrant(PlanarAbilitySource(ref_b, b), _AWAY)
        self.assertEqual(set(event.away_grants), {grant_a, grant_b})
        # Departed plane A is absent from live planes.cards, yet recipients still resolves to successor B.
        self.assertFalse(any(card.ref.uid == ref_a.uid for card in after.planes.cards))
        self.assertEqual(after.recipients(grant_a), (b,))
        self.assertEqual(after.recipients(grant_b), (b,))

        # Forged controllers/generations/abilities for the departed plane fail closed.
        for forged in (
            PlanarGrant(PlanarAbilitySource(ref_a, a), _AWAY),
            PlanarGrant(PlanarAbilitySource(ref_a, c), _AWAY),
            PlanarGrant(PlanarAbilitySource(PlanarRef(ref_a.uid, 1), b), _AWAY),
            PlanarGrant(PlanarAbilitySource(ref_a, b), _ENCOUNTER),
        ):
            with self.assertRaises(ValueError):
                after.recipients(forged)

        # Replay validation accepts the departure walk and rejects tampering with departed away_grant.
        bad = replace(after, walks=(replace(event, away_grants=(grant_b,)),))
        host.state.planar_table = bad
        with self.assertRaises(ValueError):
            bad.instruct_walk(host, b)

    def test_multiplayer_2hg_recipients_expand_teammates_on_away_grant(self):
        seats = tuple(
            Seat(
                name,
                tuple(Card(f"{name}-{i}", f"Plane {name} {i}", Kind.PLANE, nontraditional=True) for i in range(10)),
            )
            for name in "ABCD"
        )
        die = ("chaos", "planeswalker") + ("blank",) * 4
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 60310706, die=die)
        a, b, c, d = plan.turn_order
        ledger = TeamLedger(((a, c), (b, d)))
        catalog = {card.uid: (_AWAY,) for z in plan.command for card in z.deck}
        state = _make_state(plan, 60310706)
        table = PlanarSetup.open_table(plan, state, ledger=ledger, printed=catalog)
        state.planar_table = table
        _activate_turn(state, a)
        host = _Host(state)

        walked = table.instruct_walk(host, a)
        grant_a, = walked.walks[-1].away_grants
        self.assertEqual(walked.recipients(grant_a), (a, c))

        # Departing primary A transfers the departing plane's away_grant to team (B, D).
        walked.commit_departure(host, (a,))
        after = host.state.planar_table
        grant_b, = after.walks[-1].away_grants
        self.assertEqual(grant_b.source.controller, b)
        self.assertEqual(after.recipients(grant_b), (b, d))


class CR70131dPlaneswalkEndpointsTests(unittest.TestCase):
    """CR 701.31d: Planeswalk-to / planeswalk-away-from endpoints for planes and phenomena."""

    def test_positive_planes_and_phenomena_report_to_and_away_from(self):
        table, host, (a, _b, _c, _d), _catalog = _build_planechase(70131401, make_second_phenom=True, all_away=True)
        opening_ref = PlanarRef(table.deck_for(a).placed[0].uid, 0)
        phenom_uid = table.deck_for(a).deck[0].uid
        next_plane_uid = table.deck_for(a).deck[1].uid

        # Walk from plane -> phenomenon.
        w1 = table.instruct_walk(host, a)
        e1 = w1.walks[-1]
        self.assertEqual(e1.planeswalked_away_from, (opening_ref,))
        self.assertEqual(e1.planeswalked_to, PlanarRef(phenom_uid, 0))
        self.assertTrue(e1.encounter)
        self.assertEqual(e1.bottom, (opening_ref.uid,))
        self.assertEqual(e1.away_grants[0].source.ref, opening_ref)
        self.assertEqual(e1.encounter_grant.source.ref, PlanarRef(phenom_uid, 0))

        # Walk from phenomenon -> plane (CR 701.31d: "The same is true with respect to phenomena.")
        w2 = w1.before_priority(host, pending=())
        e2 = w2.walks[-1]
        self.assertEqual(e2.cause, "phenomenon")
        self.assertEqual(e2.planeswalked_away_from, (PlanarRef(phenom_uid, 0),))
        self.assertEqual(e2.planeswalked_to, PlanarRef(next_plane_uid, 0))
        self.assertFalse(e2.encounter)
        self.assertEqual(e2.bottom, (phenom_uid,))
        self.assertEqual(e2.away_grants[0].source.ref, PlanarRef(phenom_uid, 0))

    def test_interaction_departure_phenomenon_leaves_game_as_away_from(self):
        table, host, (a, b, _c, _d), _catalog = _build_planechase(70131402, make_second_phenom=True, all_away=True)
        # First walk brings A's phenomenon face up.
        w1 = table.instruct_walk(host, a)
        phenom_ref = w1.walks[-1].planeswalked_to
        self.assertTrue(w1.walks[-1].encounter)

        # A leaves the game while A's phenomenon is face up:
        # phenomenon leaves the game (away from, NOT bottomed); B's top card is turned face up (to).
        expected_dest = PlanarRef(w1.deck_for(b).deck[0].uid, 0)
        w1.commit_departure(host, (a,))
        host.state.players[a].in_game = False
        after = host.state.planar_table
        e2 = after.walks[-1]
        self.assertEqual(e2.cause, "departure")
        self.assertEqual(e2.planeswalked_away_from, (phenom_ref,))
        self.assertEqual(e2.bottom, ())
        self.assertEqual(e2.planeswalked_to, expected_dest)
        self.assertEqual(e2.away_grants, (PlanarGrant(PlanarAbilitySource(phenom_ref, b), _AWAY),))
        self.assertEqual(after.recipients(e2.away_grants[0]), (b,))

        # When a player with NO face-up plane/phenomenon leaves, no planeswalk happens.
        count_before = len(after.walks)
        bystander = next(seat for seat in after.planes.control.order if seat != b)
        after.commit_departure(host, (bystander,))
        self.assertEqual(len(host.state.planar_table.walks), count_before)
        self.assertEqual(host.state.planar_table.planes.control.seat, b)
        self.assertNotIn(bystander, host.state.planar_table.planes.control.order)

    @patch(_PLANAR_SAMPLE, return_value=2)
    def test_negative_non_controller_trigger_and_invalid_endpoints_fail_closed(self, _sample):
        table, host, (a, b, _c, _d), _catalog = _build_planechase(70131404, all_away=True)
        host.state.priority_player = None
        rolled, rolled_host = table.forced(host, b)
        trigger, = rolled_host.state.stack
        result, _ = rolled.resolve_walk(rolled_host, trigger.stack_id)
        self.assertEqual(result.walks, ())

        # Tampering with departure/bottom/destination metadata fails replay validation.
        walked = table.instruct_walk(host, a)
        event, = walked.walks
        for bad_event in (
            replace(event, bottom=()),
            replace(event, encounter=True),
            replace(event, destination=PlanarRef(walked.deck_for(a).deck[0].uid, 0)),
        ):
            bad = replace(walked, walks=(bad_event,))
            host.state.planar_table = bad
            with self.assertRaises(ValueError):
                bad.instruct_walk(host, a)
            self.assertIs(host.state.planar_table, bad)


if __name__ == "__main__":
    unittest.main()
