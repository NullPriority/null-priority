"""Private multiplayer selection through CR 901.2's catalog entry point."""
from contextlib import nullcontext
from dataclasses import FrozenInstanceError, replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.planar import PlanarSetup
from quorune.rules.influence_snapshot import EffectOrigin
from quorune.rules.variant_setup import PlanarCopy, PlanarDeck, prepare_planar_decks
from quorune.rules.variant_spec import Attack, Variant, VariantSpec, resolve_setup
from quorune.variant_setup import Profile, Seat


RING = tuple("ABCDEF")
DIE = ("chaos", "planeswalker") + ("blank",) * 4


class Catalog:
    def pinned_reads(self):
        return nullcontext()

    def by_oracle_id(self, oid):
        return SimpleNamespace(
            oracle_id=oid, name=f"Secret {oid}", layout="planar", type_line="Plane — Test",
        )


def prepare(ring, spec=None):
    decks = tuple(
        PlanarDeck(owner, tuple(
            PlanarCopy(f"unseen-{owner}-{n}", f"oracle-{n}") for n in range(10)
        ))
        for owner in ring
    )
    return prepare_planar_decks(
        Catalog(), Profile.PLANECHASE, decks, die=DIE, seed=806, multiplayer=spec,
    )


class PlanarVariantDispatchTests(unittest.TestCase):
    def test_ordinary_multiplayer_defaults_and_duel_remain_distinct(self):
        duel = prepare(RING[:2])
        self.assertFalse(duel.attack_multiple)
        self.assertNotIn("variant", duel.view())
        ordinary = prepare(RING)
        explicit = VariantSpec.resolve(Variant.FREE_FOR_ALL, RING, attack=Attack.MULTIPLE)
        self.assertEqual(ordinary, prepare(RING, explicit))
        self.assertTrue(ordinary.attack_multiple)
        self.assertIsNone(ordinary.range_of_influence)
        self.assertEqual(ordinary.teams, ())
        self.assertEqual(ordinary.view("F")["opening_seating"], {
            "opponents": tuple("ABCDE"), "attack_seats": tuple("ABCDE"), "in_range": RING,
        })
        self.assertEqual(ordinary.view()["variant"], "free_for_all")
        self.assertFalse(ordinary.view()["deploy"])

    def test_seating_mismatch_rejected_before_rng_and_without_state_drift(self):
        agreed = VariantSpec.resolve(Variant.GRAND_MELEE, RING)
        plan = prepare(RING, agreed)
        before = plan.view()
        with patch("quorune.variant_setup.Random") as rng:
            for ring, invalid in (
                (RING[::-1], agreed), (RING[1:] + RING[:1], agreed),
                (RING[:2], agreed), (RING, {"attack": "left"}),
            ):
                with self.subTest(ring=ring, invalid=invalid), self.assertRaises(ValueError):
                    prepare(ring, invalid)
            rng.assert_not_called()
        self.assertEqual(before, plan.view())
        self.assertEqual(plan, prepare(RING, agreed))
        self.assertFalse(plan.attack_multiple)
        self.assertEqual(plan.range_of_influence, 1)
        self.assertEqual(plan.view()["attack"], "left")
        self.assertNotIn("opening_seating", plan.view())
        self.assertEqual(plan.view("A")["opening_seating"], {
            "opponents": tuple("BCDEF"), "attack_seats": ("B",), "in_range": tuple("ABF"),
        })
        reach = plan.turn_start(RING).influence
        self.assertEqual(reach.scope("A", EffectOrigin.PLANAR), tuple("ABF"))
        self.assertTrue(reach.reaches("A", "B"))
        self.assertTrue(reach.reaches("A", "F"))
        self.assertFalse(reach.reaches("A", "C"))
        self.assertFalse(reach.reaches("A", "E"))

    def test_teams_are_independent_seats_and_private_replay_preserves_settings(self):
        agreed = VariantSpec.resolve(
            Variant.ALTERNATING_TEAMS, RING, teams=tuple("XYZXYZ"),
            attack=Attack.RIGHT, deploy=True, radius=1,
        )
        plan = prepare(RING, agreed)
        replay = prepare(RING, agreed)
        self.assertEqual(plan, replay)
        self.assertEqual(plan.teams, (("A", "D"), ("B", "E"), ("C", "F")))
        self.assertFalse(plan.shared_turns)
        self.assertFalse(plan.attack_multiple)
        self.assertEqual(plan.life_pools, tuple(((name,), 20) for name in RING))
        self.assertEqual(plan.hand_sizes, tuple((name, 7) for name in RING))
        self.assertEqual(plan.turn_order, prepare(RING).turn_order)
        self.assertEqual(plan.view("A")["opening_seating"], {
            "opponents": tuple("BCEF"), "attack_seats": ("F",), "in_range": tuple("ABF"),
        })
        self.assertEqual(plan.turn_start(RING).influence.scope("A", EffectOrigin.PLANAR), RING)
        for viewer in (None, *RING):
            projected = plan.view(viewer)
            self.assertEqual(projected, replay.view(viewer))
            self.assertEqual(projected["attack"], "right")
            self.assertTrue(projected["deploy"])
            self.assertEqual(projected["range_of_influence"], 1)
            for zone in projected["command"]:
                self.assertEqual(zone["deck_size"], 10)
                self.assertEqual(zone["sideboard"], () if zone["owner"] == viewer else None)
            for private in ("Secret", "unseen-", "oracle-"):
                self.assertNotIn(private, repr(projected))
        with self.assertRaises(ValueError):
            plan.view("unknown")
        updated = plan.with_zone(plan.command[0].reveal_after(0))
        self.assertIs(updated.multiplayer, agreed)
        self.assertEqual(updated.view()["attack"], "right")
        self.assertEqual(updated.view()["command"][0]["deck_size"], 9)
        self.assertEqual(plan.view()["command"][0]["deck_size"], 10)
        with self.assertRaises(FrozenInstanceError):
            updated.opening = prepare(RING).opening
        self.assertIs(updated.opening, plan.opening)
        with self.assertRaises(TypeError):
            replace(updated, multiplayer=VariantSpec.resolve(Variant.FREE_FOR_ALL, RING))
        self.assertEqual(updated, replay.with_zone(replay.command[0].reveal_after(0)))

    def test_asymmetric_departures_keep_original_settings_until_next_turn(self):
        plan = prepare(RING, VariantSpec.resolve(Variant.GRAND_MELEE, RING))
        initial = plan.turn_start(RING)
        live = tuple("ACDEF")
        next_turn = plan.turn_start(live[::-1])
        self.assertFalse(initial.influence.reaches("A", "C"))
        self.assertEqual(initial.attack_seats("A"), ("B",))
        self.assertTrue(next_turn.influence.reaches("A", "C"))
        self.assertEqual(next_turn.attack_seats("A"), ("C",))
        self.assertEqual(next_turn, plan.turn_start(live))
        self.assertEqual(plan.view("A")["opening_seating"]["attack_seats"], ("B",))
        with self.assertRaises(ValueError):
            plan.turn_start(tuple("ACDEZ"))
        self.assertEqual(initial, plan.turn_start(RING))

    def test_unrelated_profiles_and_stale_plan_reconstruction_fail_closed(self):
        spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, RING, attack=Attack.RIGHT, radius=1)
        plan = prepare(RING, spec)
        seats = tuple(Seat(name) for name in RING)
        with patch("quorune.variant_setup.Random") as rng:
            for profile in (Profile.COMMANDER, Profile.CONSTRUCTED, "planechase"):
                with self.subTest(profile=profile), self.assertRaises(ValueError):
                    resolve_setup(profile, seats, 16, die=DIE, multiplayer=spec)
            rng.assert_not_called()
        for changes in (
            {"profile": Profile.COMMANDER}, {"villains": ("A",)},
            {"command": plan.command[::-1]}, {"teams": (("A",), ("B",))},
            {"opening": plan.turn_start(RING[1:])},
            {"opening": spec.turn_start(RING)},
            {"opening": prepare(RING[::-1]).opening},
        ):
            with self.assertRaises(ValueError):
                replace(plan, **changes)
        self.assertEqual(plan, prepare(RING, spec))
        self.assertEqual(plan.view("F")["opening_seating"]["attack_seats"], ("E",))

    def test_ten_seat_melee_and_uniform_ffa_share_one_physical_replay(self):
        ring = tuple("ABCDEFGHIJ")
        melee = prepare(ring, VariantSpec.resolve(Variant.GRAND_MELEE, ring))
        ffa = prepare(ring, VariantSpec.resolve(Variant.FREE_FOR_ALL, ring, radius=2))
        self.assertEqual(ffa.command, melee.command)
        self.assertEqual(ffa.turn_order, melee.turn_order)
        self.assertEqual(ffa.life_pools, melee.life_pools)
        self.assertFalse(melee.teams)
        self.assertFalse(melee.shared_turns)
        self.assertEqual(melee.view("J")["opening_seating"], {
            "opponents": tuple("ABCDEFGHI"),
            "in_range": tuple("AIJ"),
            "attack_seats": ("A",),
        })
        self.assertEqual(ffa.view("J")["opening_seating"], {
            "opponents": tuple("ABCDEFGHI"),
            "in_range": tuple("ABHIJ"),
            "attack_seats": tuple("ABHI"),
        })
        for viewer in ring:
            projected = ffa.view(viewer)["opening_seating"]
            self.assertEqual(len(projected["in_range"]), 5)
            self.assertIn(viewer, projected["in_range"])
            self.assertEqual(set(projected["attack_seats"]), set(projected["in_range"]) - {viewer})
            self.assertEqual(len(melee.view(viewer)["opening_seating"]["attack_seats"]), 1)

    def test_first_plane_transition_cannot_reopen_the_seating(self):
        agreed = VariantSpec.resolve(Variant.FREE_FOR_ALL, RING, attack=Attack.LEFT, radius=2)
        setup = prepare(RING, agreed)
        players = {seat: SimpleNamespace(mulligan_status="kept") for seat in RING}
        state = SimpleNamespace(
            started=False, current_turn=None, pending_decision=None,
            turn_order=setup.turn_order, players=players,
        )
        players["D"].mulligan_status = "pending"
        with self.assertRaises(ValueError):
            PlanarSetup.finish_opening(setup, state)
        self.assertTrue(all(not zone.placed for zone in setup.command))
        players["D"].mulligan_status = "kept"
        opened = PlanarSetup.finish_opening(setup, state)
        self.assertIs(opened.opening, setup.opening)
        self.assertIs(opened.multiplayer, agreed)
        self.assertEqual(
            [zone.owner for zone in opened.command if zone.placed],
            [setup.first],
        )
        with self.assertRaises(ValueError):
            PlanarSetup.finish_opening(opened, state)
        replay = PlanarSetup.finish_opening(prepare(RING, agreed), state)
        self.assertEqual(replay, opened)
        for viewer in RING:
            self.assertEqual(opened.view(viewer), replay.view(viewer))
            self.assertEqual(
                opened.view(viewer)["opening_seating"], setup.view(viewer)["opening_seating"],
            )

    def test_melee_never_opens_as_a_single_controller_table(self):
        ring = tuple("ABCDEFGHIJ")
        setup = prepare(ring, VariantSpec.resolve(Variant.GRAND_MELEE, ring))
        state = SimpleNamespace(
            started=False, current_turn=None, pending_decision=None,
            turn_order=setup.turn_order,
            players={seat: SimpleNamespace(mulligan_status="kept") for seat in ring},
        )
        before = setup.view("J")
        with self.assertRaisesRegex(ValueError, "turn-marker assignments"):
            PlanarSetup.finish_opening(setup, state)
        self.assertEqual(setup.view("J"), before)
        self.assertTrue(all(len(zone.deck) == 10 and not zone.placed for zone in setup.command))
        # Identical physical inputs in the ordinary profile still use its
        # single starting plane without adopting any Melee options.
        opened = PlanarSetup.finish_opening(prepare(ring), state)
        self.assertEqual(sum(len(zone.placed) for zone in opened.command), 1)
        self.assertIs(opened.multiplayer.variant, Variant.FREE_FOR_ALL)
