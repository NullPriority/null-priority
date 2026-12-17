import random
import unittest
from dataclasses import replace
from unittest.mock import patch

from common import load_assets
from quorune.commander import commander_damage_losers
from quorune.commander_cast_counts import command_zone_tax
from quorune.model import DecisionGroup, GameConfig, GameState, PlayerState
from quorune.planar import PlanarSetup
from quorune.session import ArchenemyCommanderPreparation, CommanderSession
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup


def schemes(owner, *, commander=False):
    copies = 1 if commander else 2
    return tuple(
        Card(f"{owner}-scheme-{i}", f"Scheme {i // copies}", Kind.SCHEME, True)
        for i in range(10 * copies)
    )


class RoleTests(unittest.TestCase):
    def test_coalition_and_solo_opponent(self):
        for names in ("AB", "ABCD"):
            seats = tuple(Seat(n, schemes(n) if n == "B" else ()) for n in names)
            for seed in (11, 22):
                plan = VariantSetup.resolve(Profile.ARCHENEMY, seats, seed, archenemy="B")
                self.assertEqual(plan.first, "B")
                self.assertEqual(plan.villains, ("B",))
                self.assertEqual(plan.teams, (("B",), tuple(names.replace("B", ""))))
                self.assertEqual(
                    plan.life_pools,
                    tuple(((n,), 40 if n == "B" else 20) for n in names),
                )
                self.assertTrue(plan.shared_turns)
                self.assertTrue(plan.attack_multiple)
                self.assertIsNone(plan.range_of_influence)
                self.assertFalse(plan.uses_commander_rules)
                self.assertEqual(len(plan.command[1].deck), 20)
                self.assertFalse(plan.command[0].deck)

    def test_invalid_roles_and_decks_before_randomization(self):
        boss = Seat("B", schemes("B"))
        ally = Seat("A")
        excess = boss.supplement[:-1] + (replace(boss.supplement[-1], english_name="Scheme 0"),)
        wrong = boss.supplement[:-1] + (Card("other", "Avatar", Kind.VANGUARD, True),)
        with patch("quorune.variant_setup.Random") as rng:
            for seats, role in (
                ((boss,), "B"),
                ((boss, boss), "B"),
                ((boss, ally), None),
                ((boss, ally), "C"),
                ((boss, ally), ("B", "A")),
                ((boss, Seat("A", schemes("A"))), "B"),
                ((boss, ally), "A"),
                ((replace(boss, supplement=excess), ally), "B"),
                ((replace(boss, supplement=wrong), ally), "B"),
                ((replace(boss, supplement=boss.supplement[:-1]), ally), "B"),
            ):
                with self.subTest(role=role), self.assertRaises(ValueError):
                    VariantSetup.resolve(Profile.ARCHENEMY, seats, 5, archenemy=role)
            rng.assert_not_called()
        with self.assertRaises(ValueError):
            Card("standard", "False Scheme", Kind.SCHEME)

    def test_rumble_replay_private_decks_and_first_seat(self):
        seats = tuple(Seat(n, schemes(n)) for n in "ABCD")
        outcomes = set()
        original = random.getstate()
        for seed in range(24):
            plan = VariantSetup.resolve(Profile.RUMBLE, seats, seed)
            self.assertEqual(plan, VariantSetup.resolve(Profile.RUMBLE, seats, seed))
            outcomes.add(plan.first)
            self.assertEqual(plan.villains, tuple("ABCD"))
            self.assertEqual(plan.life_pools, tuple(((n,), 40) for n in "ABCD"))
            self.assertFalse(plan.shared_turns)
            self.assertTrue(plan.attack_multiple)
            self.assertIsNone(plan.range_of_influence)
            for zone, seat in zip(plan.command, seats, strict=True):
                self.assertCountEqual(zone.deck, seat.supplement)
                for viewer in (None, *"ABCD"):
                    self.assertEqual(zone.view(viewer), {
                        "owner": seat.name, "placed": (), "deck_size": 20,
                        "sideboard": () if viewer == seat.name else None,
                    })
        self.assertGreater(len(outcomes), 1)
        self.assertEqual(original, random.getstate())
        for last in (Seat("D"), Seat("D", seats[0].supplement)):
            with self.assertRaises(ValueError):
                VariantSetup.resolve(Profile.RUMBLE, seats[:-1] + (last,), 1)
        with self.assertRaises(ValueError):
            VariantSetup.resolve(Profile.RUMBLE, seats, 1, archenemy="A")

    def test_failure_after_partial_shuffle_preserves_prior_setup(self):
        seats = tuple(Seat(n, schemes(n)) for n in "ABCD")
        before = VariantSetup.resolve(Profile.RUMBLE, seats, 97)
        projected = tuple(before.view(viewer) for viewer in "ABCD")
        originals = tuple(seat.supplement for seat in seats)
        global_rng = random.getstate()
        calls = []

        def interrupt(rng, cards):
            cards.reverse()
            calls.append(cards[0].uid)
            if len(calls) == 3:
                raise RuntimeError("Interrupted shuffle")

        with patch("quorune.variant_setup.Random.shuffle", interrupt):
            with self.assertRaisesRegex(RuntimeError, "Interrupted shuffle"):
                VariantSetup.resolve(Profile.RUMBLE, seats, 97)
        self.assertEqual(len(calls), 3)
        self.assertEqual(tuple(seat.supplement for seat in seats), originals)
        self.assertEqual(tuple(before.view(viewer) for viewer in "ABCD"), projected)
        self.assertEqual(random.getstate(), global_rng)
        self.assertEqual(VariantSetup.resolve(Profile.RUMBLE, seats, 97), before)

    def test_only_villains_can_move_their_own_top_scheme(self):
        seats = tuple(Seat(n, schemes(n)) for n in "ABCD")
        rumble = VariantSetup.resolve(Profile.RUMBLE, seats, 86)
        for index, actor in enumerate("ABCD"):
            changed, card = rumble.set_top_scheme_in_motion(actor)
            self.assertEqual(card, rumble.command[index].deck[0])
            self.assertEqual(changed.command[index].deck, rumble.command[index].deck[1:])
            self.assertEqual(changed.view()["command"][index]["placed"], (card.english_name,))
            self.assertEqual(changed, rumble.set_top_scheme_in_motion(actor)[0])
            for other in range(4):
                if other != index:
                    self.assertEqual(changed.command[other], rumble.command[other])
        normal = VariantSetup.resolve(Profile.ARCHENEMY, (seats[0], Seat("B")), 8, archenemy="A")
        with self.assertRaises(ValueError):
            normal.set_top_scheme_in_motion("B")
        self.assertEqual(len(normal.command[0].deck), 20)

    def test_malformed_inputs_never_fall_back_to_an_ordinary_profile(self):
        seats = (Seat("A"), Seat("B"))
        with patch("quorune.variant_setup.Random") as rng:
            for profile, participants, seed in (
                ("unknown", seats, 3),
                (Profile.COMMANDER, seats, True),
                (Profile.VANGUARD, (Seat("A", []), Seat("B")), 3),
                (Profile.CONSTRUCTED, (Seat("  "), Seat("B")), 3),
                (Profile.CONSTRUCTED, (Seat("A"), Seat("A")), 3),
            ):
                with self.assertRaises(ValueError):
                    VariantSetup.resolve(profile, participants, seed)
            rng.assert_not_called()
        with self.assertRaises(ValueError):
            Card("bad", "", Kind.PLANE, True)
        with self.assertRaises(ValueError):
            Card("bad", "Avatar", Kind.VANGUARD, True, hidden_agenda=True)

    def test_normal_profiles_have_no_schemes(self):
        for profile in (Profile.CONSTRUCTED, Profile.COMMANDER):
            seats = tuple(Seat(n) for n in "ABCD")
            plan = VariantSetup.resolve(profile, seats, 13)
            self.assertFalse(plan.villains)
            self.assertFalse(plan.teams)
            self.assertTrue(all(not zone.deck for zone in plan.command))
            with self.assertRaises(ValueError):
                VariantSetup.resolve(profile, (Seat("A", schemes("A")), *seats[1:]), 13)

    def test_commander_preparation_retains_designations_and_admission_gate(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        decks = {"A": first, "B": second, "C": first, "D": second}
        seats = (Seat("A"), Seat("B", schemes("B", commander=True)), Seat("C"), Seat("D"))
        result = ArchenemyCommanderPreparation.prepare(db, decks, seats, archenemy="B", seed=17)
        self.assertTrue(result.plan.uses_commander_rules)
        self.assertEqual(result.plan.life_pools, ((("B",), 60), (("A", "C", "D"), 60)))
        state = result.commander
        self.assertEqual(state.turn_order, list("BCDA"))
        self.assertEqual(state.config.commander_damage_to_lose, 21)
        self.assertEqual(state.config.poison_to_lose, 10)
        for name, player in state.players.items():
            self.assertTrue(state.commander_oracle_ids[name])
            self.assertEqual(player.commander_damage_received, {})
            self.assertEqual(player.commander_casts, {})
            self.assertTrue(any(
                state.cards[uid].commander_designation_id for uid in player.zones["command"]
            ))
        commander = next(
            state.cards[uid] for uid in state.players["B"].zones["command"]
            if state.cards[uid].is_commander
        )
        self.assertEqual(command_zone_tax(state, "B", commander), 0)
        state.players["B"].commander_casts[commander.oracle_id] = 2
        damage = state.players["A"].commander_damage_received
        damage[commander.commander_designation_id] = 20
        self.assertFalse(commander_damage_losers(state))
        next_plan, scheme = result.plan.set_top_scheme_in_motion("B")
        self.assertEqual(next_plan.command[1].placed, (scheme,))
        self.assertEqual(command_zone_tax(state, "B", commander), 4)
        damage[commander.commander_designation_id] = 21
        self.assertEqual(commander_damage_losers(state), ("A",))
        self.assertEqual(next_plan.life_pools, result.plan.life_pools)
        replay = ArchenemyCommanderPreparation.prepare(db, decks, seats, archenemy="B", seed=17)
        self.assertEqual(replay.plan, result.plan)
        self.assertEqual(replay.plan.turn_order, tuple(state.turn_order))
        for name in decks:
            def library_refs(component):
                return tuple(component.cards[uid].ref for uid in component.players[name].zones["library"])

            self.assertEqual(library_refs(state), library_refs(replay.commander))
        with self.assertRaisesRegex(ValueError, "Unsupported Commander format profile"):
            CommanderSession.create(db, decks, first_player="A", config=GameConfig(profile="archenemy_commander"))
        with self.assertRaises(ValueError):
            ArchenemyCommanderPreparation.prepare(db, decks, seats[::-1], archenemy="B", seed=17)
        with self.assertRaises(ValueError):
            VariantSetup.resolve(
                Profile.ARCHENEMY_COMMANDER, (Seat("B", schemes("B")), Seat("A")), 2,
                archenemy="B",
            )


DIE = ("chaos", "planeswalker", "blank", "blank", "blank", "blank")


def planar(name, count=10):
    return Seat(name, tuple(
        Card(f"{name}-plane-{i}", f"English {i}",
             Kind.PHENOMENON if i < 2 else Kind.PLANE, True)
        for i in range(count)
    ))


class PlaneTests(unittest.TestCase):
    def test_duel_and_four_player_replay(self):
        for names in ("AB", "ABCD"):
            seats = tuple(planar(n, 11 if n == "A" else 10) for n in names)
            plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 12, die=DIE)
            self.assertEqual(plan, VariantSetup.resolve(Profile.PLANECHASE, seats, 12, die=DIE))
            self.assertEqual(plan.die, DIE)
            self.assertFalse(plan.teams)
            self.assertFalse(plan.shared_turns)
            self.assertEqual(plan.attack_multiple, len(names) > 2)
            self.assertIsNone(plan.range_of_influence)
            self.assertEqual(plan.hand_sizes, tuple((n, 7) for n in names))
            self.assertEqual(plan.life_pools, tuple(((n,), 20) for n in names))
            for seat, zone in zip(seats, plan.command, strict=True):
                self.assertCountEqual(zone.deck, seat.supplement)
                self.assertFalse(zone.placed)
                for viewer in (None, *names):
                    self.assertEqual(zone.view(viewer)["deck_size"], len(seat.supplement))
                    self.assertNotIn("English", repr(zone.view(viewer)))
                    self.assertNotIn("-plane-", repr(zone.view(viewer)))
            with self.assertRaises(ValueError):
                VariantSetup.resolve(Profile.CONSTRUCTED, seats, 12, die=DIE)

    def test_finish_opening_is_silent_and_atomic(self):
        seats = tuple(planar(n) for n in "ABCD")
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, 162, die=DIE)
        # Control deck order to put both phenomena before the first plane.
        leader = next(i for i, seat in enumerate(seats) if seat.name == plan.first)
        cards = seats[leader].supplement
        zones = list(plan.command)
        zones[leader] = replace(zones[leader], deck=cards)
        plan = replace(plan, command=tuple(zones))
        state = GameState(
            game_id="test", config=GameConfig(format_name="planechase", seed=162),
            players={n: PlayerState(n, n, life=20) for n in plan.turn_order},
            cards={}, deck_names={}, commander_oracle_ids={},
            turn_order=list(plan.turn_order), current_turn=None, last_normal_turn_player=None,
        )
        snapshot = plan.view()
        with self.assertRaises(ValueError):
            PlanarSetup.finish_opening(plan, state)
        for player in state.players.values():
            player.mulligan_status = "kept"
        pending = DecisionGroup("1", "opening.hand", "pilot", [plan.first], ["choose"])
        state.pending_decision = pending
        with self.assertRaises(ValueError):
            PlanarSetup.finish_opening(plan, state)
        self.assertIs(state.pending_decision, pending)
        self.assertEqual(plan.view(), snapshot)
        state.pending_decision = None
        before = state.to_dict()
        revealed = PlanarSetup.finish_opening(plan, state)
        self.assertEqual(revealed, PlanarSetup.finish_opening(plan, state))
        self.assertEqual(state.to_dict(), before)
        self.assertEqual(revealed.command[leader].deck, cards[3:] + cards[:2])
        self.assertEqual(revealed.command[leader].placed, (cards[2],))
        for index, zone in enumerate(revealed.command):
            if index != leader:
                self.assertEqual(zone, plan.command[index])
        for viewer in (None, *"ABCD"):
            view = revealed.view(viewer)
            self.assertEqual(view["command"][leader]["placed"], ("English 2",))
            self.assertNotIn("English 0", repr(view))
            self.assertNotIn("-plane-", repr(view))
        with self.assertRaises(ValueError):
            PlanarSetup.finish_opening(revealed, state)
        state.started = True
        with self.assertRaises(ValueError):
            PlanarSetup.finish_opening(plan, state)

    def test_per_seat_limits_and_translated_duplicate(self):
        cards = planar("D").supplement
        for last in (
            Seat("D"), planar("D", 9), planar("A"),
            Seat("D", cards[:-1] + (replace(cards[-1], kind=Kind.PHENOMENON),)),
            Seat("D", cards[:-1] + (replace(cards[-1], kind=Kind.SCHEME),)),
            Seat("D", cards[:-1] + (Card("foreign-print", "English 3", Kind.PLANE, True),)),
        ):
            seats = (planar("A"), planar("B"), planar("C"), last)
            with patch("quorune.variant_setup.Random") as rng, self.assertRaises(ValueError):
                VariantSetup.resolve(Profile.PLANECHASE, seats, 55, die=DIE)
            rng.assert_not_called()

    def test_exactly_one_shared_die(self):
        seats = (planar("A"), planar("B"))
        for die in (None, (), DIE * 2, DIE[1:], ("chaos",) + DIE[:-1],
                    ("blank",) + DIE[1:], ("other",) + DIE[1:], (DIE, DIE)):
            with self.subTest(die=die), self.assertRaises(ValueError):
                VariantSetup.resolve(Profile.PLANECHASE, seats, 12, die=die)
        reverse = VariantSetup.resolve(Profile.PLANECHASE, seats, 12, die=DIE[::-1])
        self.assertEqual(reverse.die, DIE[::-1])


class PlacementTests(unittest.TestCase):
    def test_vanguard_only_and_face_up(self):
        seats = tuple(
            Seat(n, (Card(n, f"Avatar {n}", Kind.VANGUARD, True,
                          life_modifier=-2, hand_modifier=1),))
            for n in "AB"
        )
        plan = VariantSetup.resolve(Profile.VANGUARD, seats, 10)
        self.assertEqual(plan.hand_sizes, (("A", 8), ("B", 8)))
        self.assertEqual(plan.life_pools, ((("A",), 18), (("B",), 18)))
        for zone in plan.command:
            self.assertEqual(zone.view()["placed"], (f"Avatar {zone.owner}",))
            self.assertFalse(zone.deck)
        with self.assertRaises(ValueError):
            VariantSetup.resolve(Profile.COMMANDER, seats, 10)
        for other in (Seat("B"), Seat("B", schemes("B")), planar("B")):
            with self.assertRaises(ValueError):
                VariantSetup.resolve(Profile.VANGUARD, (seats[0], other), 10)
        with self.assertRaises(ValueError):
            Card("standard", "False Avatar", Kind.VANGUARD)

    def test_private_agendas_and_opt_out(self):
        side = (
            Card("private-1", "Secret", Kind.CONSPIRACY, hidden_agenda=True),
            Card("public-2", "Known", Kind.CONSPIRACY),
            Card("private-3", "Remaining", Kind.ORDINARY),
        )
        other = tuple(Seat(n) for n in "BCD")
        for profile in (Profile.LIMITED, Profile.CONSPIRACY_DRAFT):
            empty = Seat("A", sideboard=side)
            opted_out = VariantSetup.resolve(profile, (empty, *other), 713)
            self.assertEqual(opted_out.command[0].remaining_sideboard, side)
            self.assertFalse(opted_out.command[0].placed)
            seats = (replace(empty, selected=("public-2", "private-1")), *other)
            plan = VariantSetup.resolve(profile, seats, 713)
            self.assertEqual(plan, VariantSetup.resolve(profile, seats, 713))
            self.assertEqual(plan.first, opted_out.first)
            zone = plan.command[0]
            self.assertEqual(zone.remaining_sideboard, side[2:])
            self.assertEqual(zone.view("A")["placed"], ("Known", "Secret"))
            self.assertEqual(zone.view("A")["sideboard"], ("Remaining",))
            for viewer in (None, *"BCD"):
                self.assertEqual(zone.view(viewer), {
                    "owner": "A", "deck_size": 0, "placed": ("Known", None), "sideboard": None,
                })
            self.assertNotIn("Secret", repr(plan))
            self.assertNotIn("Secret", repr(plan.view()))
            self.assertNotIn("Secret", repr(plan.view("D")))
            self.assertIn("Secret", repr(plan.view("A")))
            with self.assertRaises(ValueError):
                plan.view("Z")
            self.assertEqual(seats[0].sideboard, side)
        with self.assertRaises(ValueError):
            VariantSetup.resolve(Profile.CONSTRUCTED, (empty, *other), 713)

    def test_selection_failure_is_atomic(self):
        a = Seat("A", sideboard=(Card("a", "One", Kind.CONSPIRACY),), selected=("a",))
        b = Seat("B", sideboard=(Card("b", "Two", Kind.CONSPIRACY), Card("c", "Land", Kind.ORDINARY)))
        original = VariantSetup.resolve(Profile.LIMITED, (a, b), 7)
        for ids in (("a",), ("b", "b"), ("b", "missing"), ("c",)):
            with patch("quorune.variant_setup.Random") as rng, self.assertRaises(ValueError):
                VariantSetup.resolve(Profile.LIMITED, (a, replace(b, selected=ids)), 7)
            rng.assert_not_called()
            self.assertEqual(VariantSetup.resolve(Profile.LIMITED, (a, b), 7), original)
