"""Tests for the ``p2-flyers-a`` shared-mechanic family."""
from __future__ import annotations

import os
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import attacker_declared_defender_token as addt
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.p2_flyers_a import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    FAMILY_ID,
    ArchangelChoiceState,
    DragonWhelpTurnState,
    activate_dragon_whelp,
    apnap_order,
    archangel_pt_bonus,
    can_activate_djinn_exchange,
    cleanup_dragon_whelp_turn,
    combat_calligrapher_can_attack,
    combat_calligrapher_token_effect,
    combat_calligrapher_triggers,
    combined_archangel_pt_bonus,
    conundrum_public_view,
    record_archangel_entry_choices,
    remove_archangel_instance,
    resolve_conundrum_sphinx_trigger,
    resolve_djinn_exchange,
    resolve_end_step_sacrifices,
    state_replay_hash,
    validate_djinn_targets,
)

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class P2FlyersAFamilyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_family_metadata_and_angelic_sleuth_exact_baseline(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-flyers-a")
        self.assertEqual(len(FAMILY_CARDS), 6)
        self.assertIn("Angelic Sleuth", ALREADY_EXACT_CARDS)

        rec = self.db.lookup("Angelic Sleuth")
        ir = compile_oracle_card(rec, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

    def test_combat_calligrapher_reuses_existing_token_contract(self) -> None:
        rec = self.db.lookup("Combat Calligrapher")
        ir = compile_oracle_card(rec, capability_registry=self.registry)
        static_nodes = [n for n in ir.faces[0].nodes if n.kind == "static_ability"]
        self.assertEqual(len(static_nodes), 1)
        self.assertTrue(static_nodes[0].exact)

        effect = combat_calligrapher_token_effect()
        self.assertEqual(effect["op"], "create_token")
        self.assertEqual(effect["controller"], "$context.player")
        self.assertTrue(effect["tapped"])
        self.assertEqual(effect[addt.FIELD], 1)
        self.assertEqual(effect["characteristics"]["power"], "2")
        self.assertEqual(effect["characteristics"]["toughness"], "1")
        self.assertEqual(effect["characteristics"]["colors"], ["W", "B"])
        self.assertEqual(effect["characteristics"]["keywords"], ["Flying"])

    def test_archangel_of_strife_apnap_stacking_removal_and_validation(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        seen_prior: list[tuple[str, tuple[tuple[str, str], ...]]] = []

        def chooser(seat: str, prior: tuple[tuple[str, str], ...]) -> str:
            seen_prior.append((seat, prior))
            return {"p2": "war", "p3": "peace", "p4": "WAR", "p1": "peace"}[seat]

        a1 = record_archangel_entry_choices("arch-1", seats, "p2", chooser)
        # APNAP order starting at p2, each player sees prior players' choices.
        self.assertEqual([s for s, _ in seen_prior], ["p2", "p3", "p4", "p1"])
        self.assertEqual(seen_prior[0][1], ())
        self.assertEqual(seen_prior[1][1], (("p2", "war"),))
        self.assertEqual(seen_prior[2][1], (("p2", "war"), ("p3", "peace")))
        self.assertEqual(archangel_pt_bonus(a1, "p2"), (3, 0))
        self.assertEqual(archangel_pt_bonus(a1, "p3"), (0, 3))
        self.assertEqual(archangel_pt_bonus(a1, "p4"), (3, 0))
        self.assertEqual(archangel_pt_bonus(a1, "p1"), (0, 3))
        self.assertEqual(archangel_pt_bonus(a1, "p9"), (0, 0))

        # Two Archangels stack (war + peace = +3/+3).
        a2 = record_archangel_entry_choices(
            "arch-2",
            seats,
            "p2",
            lambda seat, _: "peace" if seat == "p2" else "war",
        )
        self.assertEqual(combined_archangel_pt_bonus((a1, a2), "p2"), (3, 3))

        # Removing one instance stops its bonus immediately.
        remaining = remove_archangel_instance((a1, a2), "arch-1")
        self.assertEqual(combined_archangel_pt_bonus(remaining, "p2"), (0, 3))

        # Round-trip & replay hash determinism.
        roundtrip = ArchangelChoiceState.from_dict(a1.to_dict())
        self.assertEqual(roundtrip, a1)
        self.assertEqual(state_replay_hash(roundtrip.to_dict()), state_replay_hash(a1.to_dict()))

        # Negative: invalid choice, duplicate seat, extra field.
        with self.assertRaises(ValueError):
            record_archangel_entry_choices("arch-bad", seats, "p1", lambda *_: "truce")
        with self.assertRaises(ValueError):
            ArchangelChoiceState("arch-dup", (("p1", "war"), ("p1", "peace")))
        bad_dict = a1.to_dict()
        bad_dict["extra"] = True
        with self.assertRaises(ValueError):
            ArchangelChoiceState.from_dict(bad_dict)

    def test_combat_calligrapher_multiplayer_triggers_and_restriction(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        # p2 attacks p3 and p4 (and duplicate p3 entry); p1 controls Calligrapher.
        triggers = combat_calligrapher_triggers("p1", seats, "p2", ("p3", "p4", "p3"))
        self.assertEqual(len(triggers), 2)
        self.assertEqual([t["defending_player"] for t in triggers], ["p3", "p4"])
        self.assertTrue(all(t["token_controller"] == "p2" for t in triggers))
        self.assertTrue(all(t["tapped"] and t["attacking"] for t in triggers))

        # Negative: attacking the Calligrapher's controller does NOT trigger.
        self.assertEqual(combat_calligrapher_triggers("p1", seats, "p2", ("p1",)), ())

        # Controller attacking an opponent DOES trigger for controller.
        self_triggers = combat_calligrapher_triggers("p1", seats, "p1", ("p2",))
        self.assertEqual(len(self_triggers), 1)
        self.assertEqual(self_triggers[0]["token_controller"], "p1")
        self.assertEqual(self_triggers[0]["defending_player"], "p2")

        # Negative: player cannot attack themselves.
        with self.assertRaises(ValueError):
            combat_calligrapher_triggers("p1", seats, "p2", ("p2",))

        # Static restriction: Inklings can't attack controller or controller's planeswalkers.
        self.assertFalse(combat_calligrapher_can_attack("p1", ("Inkling",), defender_seat="p1"))
        self.assertFalse(
            combat_calligrapher_can_attack("p1", ("inkling",), defending_planeswalker_controller="p1")
        )
        self.assertTrue(combat_calligrapher_can_attack("p1", ("Inkling",), defender_seat="p2"))
        self.assertTrue(combat_calligrapher_can_attack("p1", ("Angel",), defender_seat="p1"))

        # Replay hash determinism.
        self.assertEqual(state_replay_hash(triggers), state_replay_hash(triggers))

    def test_conundrum_sphinx_privacy_apnap_and_mismatch_rules(self) -> None:
        seats = ("p1", "p2", "p3")
        libraries = {
            "p1": [{"id": "c1", "name": "Sol Ring"}, {"id": "c2", "name": "Island"}],
            "p2": [{"id": "c3", "name": "Lightning Bolt"}, {"id": "c4", "name": "Mountain"}],
            "p3": [],
        }
        hands = {"p1": [], "p2": [{"id": "h1", "name": "Plains"}], "p3": []}

        # p1 guesses Sol Ring (match -> hand); p2 guesses Sol Ring (mismatch even though p1 named it -> bottom);
        # p3 has empty library -> none.
        observed_calls: list[tuple[str, tuple[tuple[str, str], ...]]] = []

        def chooser(seat: str, prior: tuple[tuple[str, str], ...]) -> str:
            observed_calls.append((seat, prior))
            return {"p2": "sol ring", "p3": "Counterspell", "p1": "Sol Ring"}[seat]

        new_libs, new_hands, res = resolve_conundrum_sphinx_trigger(
            "sphinx-1", seats, "p2", libraries, hands, chooser
        )

        # APNAP order starting with p2; chooser never sees library cards.
        self.assertEqual([s for s, _ in observed_calls], ["p2", "p3", "p1"])
        self.assertEqual(observed_calls[0][1], ())
        self.assertEqual(observed_calls[1][1], (("p2", "sol ring"),))
        self.assertEqual(observed_calls[2][1], (("p2", "sol ring"), ("p3", "Counterspell")))

        by_seat = {o.seat: o for o in res.outcomes}
        self.assertTrue(by_seat["p1"].matched)
        self.assertEqual(by_seat["p1"].destination, "hand")
        self.assertEqual([c["id"] for c in new_hands["p1"]], ["c1"])
        self.assertEqual([c["id"] for c in new_libs["p1"]], ["c2"])

        # p2's Lightning Bolt goes to bottom even though p1 named Sol Ring.
        self.assertFalse(by_seat["p2"].matched)
        self.assertEqual(by_seat["p2"].destination, "bottom")
        self.assertEqual([c["id"] for c in new_libs["p2"]], ["c4", "c3"])
        self.assertEqual([c["id"] for c in new_hands["p2"]], ["h1"])

        # p3 empty library -> none.
        self.assertEqual(by_seat["p3"].destination, "none")
        self.assertIsNone(by_seat["p3"].revealed_card_id)

        # Public view is identical across viewers after resolution and contains no hidden library cards.
        v1 = conundrum_public_view(res, "p1")
        v2 = conundrum_public_view(res, "p2")
        self.assertEqual(v1, v2)
        self.assertNotIn("c2", str(v1))
        self.assertNotIn("c4", str(v1))
        self.assertEqual(state_replay_hash(v1), state_replay_hash(v2))

        # Negative: empty card name rejected.
        with self.assertRaises(ValueError):
            resolve_conundrum_sphinx_trigger("sphinx-bad", seats, "p1", libraries, hands, lambda *_: "   ")

    def test_djinn_of_infinite_deceits_timing_targets_and_resolution(self) -> None:
        # Combat restriction.
        for step in ("beginning_of_combat", "declare_attackers", "declare_blockers", "combat_damage", "end_of_combat"):
            ok, reason = can_activate_djinn_exchange(
                phase="combat", step=step, tapped=False, has_summoning_sickness=False
            )
            self.assertFalse(ok)
            self.assertEqual(reason, "cannot_activate_during_combat")

        # Main phase legal when untapped and no summoning sickness.
        self.assertEqual(
            can_activate_djinn_exchange(phase="main1", step="main1", tapped=False, has_summoning_sickness=False),
            (True, None),
        )
        # Summoning sickness / tapped negative cases.
        self.assertEqual(
            can_activate_djinn_exchange(phase="main1", step="main1", tapped=True, has_summoning_sickness=False),
            (False, "already_tapped"),
        )
        self.assertEqual(
            can_activate_djinn_exchange(phase="main1", step="main1", tapped=False, has_summoning_sickness=True),
            (False, "summoning_sickness"),
        )
        self.assertEqual(
            can_activate_djinn_exchange(
                phase="main1", step="main1", tapped=False, has_summoning_sickness=True, has_haste=True
            ),
            (True, None),
        )

        creatures = {
            "a": {"controller": "p2", "legendary": False, "is_creature": True},
            "b": {"controller": "p3", "legendary": False, "is_creature": True},
            "leg": {"controller": "p2", "legendary": True, "is_creature": True},
            "art": {"controller": "p2", "legendary": False, "is_creature": False},
            "hex": {"controller": "p2", "legendary": False, "is_creature": True, "hexproof": True},
            "shr": {"controller": "p1", "legendary": False, "is_creature": True, "shroud": True},
            "c": {"controller": "p2", "legendary": False, "is_creature": True},
        }
        # p1 can target two creatures controlled by opponents (ruling 78730).
        self.assertEqual(validate_djinn_targets(creatures, "a", "b", "p1"), (True, None))
        # Negative target checks.
        self.assertEqual(validate_djinn_targets(creatures, "a", "a", "p1")[1], "targets_must_be_distinct")
        self.assertEqual(validate_djinn_targets(creatures, "a", "leg", "p1")[1], "target_is_legendary")
        self.assertEqual(validate_djinn_targets(creatures, "a", "art", "p1")[1], "not_a_creature")
        self.assertEqual(validate_djinn_targets(creatures, "a", "hex", "p1")[1], "target_has_hexproof")
        self.assertEqual(validate_djinn_targets(creatures, "a", "shr", "p1")[1], "target_has_shroud")

        # Resolution: successful exchange.
        after, status = resolve_djinn_exchange(creatures, "a", "b", activator="p1")
        self.assertEqual(status, "exchanged")
        self.assertEqual(after["a"]["controller"], "p3")
        self.assertEqual(after["b"]["controller"], "p2")
        self.assertEqual(state_replay_hash(after), state_replay_hash(after))

        # Resolution: same controller -> no-op.
        same_after, same_status = resolve_djinn_exchange(creatures, "a", "c", activator="p1")
        self.assertEqual(same_status, "same_controller")
        self.assertEqual(same_after["a"]["controller"], "p2")
        self.assertEqual(same_after["c"]["controller"], "p2")

        # Resolution: one or both illegal -> fizzle with no exchange.
        one_after, one_status = resolve_djinn_exchange(creatures, "a", "leg", activator="p1")
        self.assertEqual(one_status, "fizzled_one_illegal")
        self.assertEqual(one_after["a"]["controller"], "p2")
        both_after, both_status = resolve_djinn_exchange(creatures, "missing1", "missing2", activator="p1")
        self.assertEqual(both_status, "fizzled_both_illegal")
        self.assertEqual(both_after, creatures)

    def test_dragon_whelp_threshold_multiple_triggers_and_end_step_timing(self) -> None:
        state = DragonWhelpTurnState(source_ref="whelp-1")

        # Negative: insufficient red mana.
        unchanged, ok, reason = activate_dragon_whelp(
            state, turn_number=1, current_step="main1", red_mana_available=0
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "insufficient_red_mana")
        self.assertEqual(unchanged, state)

        # First 3 activations: +3/+0, zero delayed triggers.
        for _ in range(3):
            state, ok, _ = activate_dragon_whelp(
                state, turn_number=1, current_step="main1", red_mana_available=1
            )
            self.assertTrue(ok)
        self.assertEqual(state.activations_this_turn, 3)
        self.assertEqual(state.power_bonus, 3)
        self.assertEqual(len(state.pending_sacrifice_triggers), 0)

        # 4th and 5th activations schedule two distinct delayed triggers for turn 1 end step.
        state, _, _ = activate_dragon_whelp(state, turn_number=1, current_step="main1", red_mana_available=1)
        state, _, _ = activate_dragon_whelp(state, turn_number=1, current_step="main1", red_mana_available=1)
        self.assertEqual(state.power_bonus, 5)
        self.assertEqual(len(state.pending_sacrifice_triggers), 2)
        self.assertEqual([t["trigger_turn"] for t in state.pending_sacrifice_triggers], [1, 1])

        # Replay hash determinism.
        self.assertEqual(state_replay_hash(state.to_dict()), state_replay_hash(state.to_dict()))

        # Resolving at end step fires both triggers and sacrifices if still on battlefield.
        after_sac, fired, sacrificed = resolve_end_step_sacrifices(state, turn_number=1, on_battlefield=True)
        self.assertEqual(fired, 2)
        self.assertTrue(sacrificed)
        self.assertEqual(len(after_sac.pending_sacrifice_triggers), 0)

        # If not on battlefield, triggers still fire but nothing is sacrificed.
        _, fired_gone, sacrificed_gone = resolve_end_step_sacrifices(state, turn_number=1, on_battlefield=False)
        self.assertEqual(fired_gone, 2)
        self.assertFalse(sacrificed_gone)

        # Ruling: 4th activation DURING end step waits until next turn's end step.
        late = DragonWhelpTurnState(source_ref="whelp-2", activations_this_turn=3, power_bonus=3)
        late, ok, _ = activate_dragon_whelp(late, turn_number=2, current_step="end_step", red_mana_available=1)
        self.assertTrue(ok)
        self.assertEqual(late.pending_sacrifice_triggers[0]["trigger_turn"], 3)

        # Turn 2 end step does NOT fire it; cleanup resets bonus/count but preserves future trigger.
        late, fired_t2, sac_t2 = resolve_end_step_sacrifices(late, turn_number=2, on_battlefield=True)
        self.assertEqual(fired_t2, 0)
        self.assertFalse(sac_t2)
        cleaned = cleanup_dragon_whelp_turn(late)
        self.assertEqual(cleaned.activations_this_turn, 0)
        self.assertEqual(cleaned.power_bonus, 0)
        self.assertEqual(len(cleaned.pending_sacrifice_triggers), 1)
        # Turn 3 end step fires it.
        _, fired_t3, sac_t3 = resolve_end_step_sacrifices(cleaned, turn_number=3, on_battlefield=True)
        self.assertEqual(fired_t3, 1)
        self.assertTrue(sac_t3)

    def test_apnap_order_validation(self) -> None:
        self.assertEqual(apnap_order(("a", "b", "c"), "b"), ("b", "c", "a"))
        with self.assertRaises(ValueError):
            apnap_order((), "a")
        with self.assertRaises(ValueError):
            apnap_order(("a", "b"), "z")


if __name__ == "__main__":
    unittest.main()
