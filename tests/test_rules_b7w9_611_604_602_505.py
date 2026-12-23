"""B7-w9 live conformance tests for CR 505.3 and CR 505.5 (plus audit probes)."""
from __future__ import annotations

import unittest
from dataclasses import replace
from unittest.mock import patch

from common import load_assets
from test_impl242_33 import schemes
import test_impl244_10 as attraction_fixture

from quorune.engine import TURN_STEPS
from quorune.errors import GameRuleError
from quorune.model import GameConfig, GameState, PlayerState, StackItem
from quorune.record import authoritative_state_hash
from quorune.schemes import Function, SchemeEngine, SchemeText
from quorune.semantic_choices.attraction import AttractionAction, AttractionTable
from quorune.session import ArchenemyCommanderPreparation
from quorune.variant_setup import Profile, Seat, VariantSetup
from native_database_fixture import native_database_teardown


def _make_archenemy_host(db, decks, *, role: str = "C", seed: int = 50503,
                         ongoing_indices: frozenset[int] = frozenset(),
                         motion_key: str | None = None,
                         other_motion_key: str | None = None):
    seats = tuple(Seat(n, schemes(n) if n == role else ()) for n in decks)
    plan = VariantSetup.resolve(Profile.ARCHENEMY, seats, seed, archenemy=role)
    state = GameState(
        "b7w9-archenemy",
        GameConfig(format_name=Profile.ARCHENEMY.value, archenemy_seat=role, seed=seed),
        {n: PlayerState(n, n, life=40 if n == role else 20) for n in decks},
        {}, {}, {}, list(plan.turn_order), None, None,
    )
    for player in state.players.values():
        player.mulligan_status = "kept"
    zone = next(z for z in plan.command if z.owner == role)
    catalog = {}
    for idx, card in enumerate(zone.deck):
        abilities = []
        if motion_key and idx == 0:
            abilities.append((Function.MOTION, motion_key))
        if other_motion_key and idx in ongoing_indices:
            abilities.append((Function.OTHER_MOTION, other_motion_key))
        catalog[card.uid] = SchemeText(idx in ongoing_indices, tuple(abilities))
    host = SchemeEngine(db, state, plan=plan, catalog=catalog)
    return host, state, plan


class RulesB7W9Cr505AndAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.deck_a, cls.deck_b = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_b7w9_505_3_archenemy_precombat_main_sets_top_scheme_in_motion(self):
        decks = {"A": self.deck_a, "B": self.deck_b, "C": self.deck_a, "D": self.deck_b}
        host, state, plan = _make_archenemy_host(
            self.db, decks, role="C", seed=50531, motion_key="scheme.motion.self",
        )
        zone_before = next(z for z in host.schemes.plan.command if z.owner == "C")
        self.assertEqual(len(zone_before.deck), 20)
        self.assertEqual(host.schemes.exposed, ())

        state.active_player = "C"
        state.phase = "precombat_main"
        state.step = "main"
        state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        host._enter_step(phase="precombat_main", step="main", active="C")

        zone_after = next(z for z in host.schemes.plan.command if z.owner == "C")
        self.assertEqual(len(zone_after.deck), 19)
        self.assertEqual(len(host.schemes.exposed), 1)
        exposed = host.schemes.exposed[0]
        self.assertEqual(exposed.controller, "C")
        # The set-in-motion turn-based action itself does not use the stack;
        # only its triggered ability (Function.MOTION) is queued.
        queued = [
            item for batch in state.pending_trigger_batches for item in batch.items
        ] + list(state.stack)
        self.assertEqual([item.semantic_key for item in queued], ["scheme.motion.self"])
        self.assertEqual(queued[0].source_object_id, exposed.source)

    def test_b7w9_505_3_non_archenemy_and_cast_attempt_fail_closed(self):
        decks = {"A": self.deck_a, "B": self.deck_b, "C": self.deck_a, "D": self.deck_b}
        host, state, _plan = _make_archenemy_host(self.db, decks, role="C", seed=50532)
        state.active_player = "A"
        state.phase = "precombat_main"
        state.step = "main"
        state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        host._enter_step(phase="precombat_main", step="main", active="A")
        self.assertEqual(host.schemes.exposed, ())

        before = authoritative_state_hash(state)
        with self.assertRaises(ValueError):
            host.set_scheme_in_motion("A")
        self.assertEqual(before, authoritative_state_hash(state))

        host.set_scheme_in_motion("C")
        source = host.schemes.exposed[0].source
        with self.assertRaises(GameRuleError):
            host._cast("C", {"card": source})

    def test_b7w9_505_3_multiplayer_other_motion_and_hidden_deck_ids(self):
        decks = {"A": self.deck_a, "B": self.deck_b, "C": self.deck_a, "D": self.deck_b}
        host, state, plan = _make_archenemy_host(
            self.db,
            decks,
            role="C",
            seed=50533,
            ongoing_indices=frozenset({0}),
            other_motion_key="scheme.motion.other",
        )
        zone = next(z for z in plan.command if z.owner == "C")
        hidden_uid = zone.deck[-1].uid

        state.active_player = "C"
        state.phase = "precombat_main"
        state.step = "main"
        state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        host._enter_step(phase="precombat_main", step="main", active="C")
        first_source = host.schemes.exposed[0].source

        # Second precombat main phase sets another scheme in motion, triggering
        # the face-up ongoing scheme's OTHER_MOTION ability.
        state.pending_decision = None
        host._enter_step(phase="precombat_main", step="main", active="C")
        self.assertEqual(len(host.schemes.exposed), 2)
        second_source = host.schemes.exposed[1].source
        queued = [
            item for batch in state.pending_trigger_batches for item in batch.items
        ] + list(state.stack)
        self.assertTrue(
            any(
                item.semantic_key == "scheme.motion.other"
                and item.source_object_id == first_source
                and item.context.get("subject") == second_source
                for item in queued
            )
        )
        for viewer in ("A", "B", "D"):
            view = host.scheme_view(viewer)
            self.assertNotIn(hidden_uid, repr(view))
            owner_view = next(z for z in view["command"] if z["owner"] == "C")
            self.assertEqual(owner_view["sources"], (first_source, second_source))

    def test_b7w9_505_5_precombat_visit_rolls_only_when_controlling_attraction(self):
        f = attraction_fixture.AttractionInstructionTests()
        f.setUp()
        host = f.host
        batch: list[StackItem] = []

        # No Attractions on the battlefield: no die roll, no event.
        self.assertIsNone(f.table.visit_precombat(host, f.item, trigger_batch=batch))
        self.assertEqual(host.events, [])

        # Open an Attraction onto the battlefield, then visit in precombat main.
        result = f.run_action()
        self.assertIsNone(result[0])
        self.assertEqual(len(result[1]), 1)
        subjects = f.table.visit_subjects(host, "A")
        self.assertEqual(len(subjects), 1)
        lit = next(iter(subjects[0][1]))

        visit_item = StackItem("b7w9-visit", "b7w9-visit", "ability", "A", "Roll to visit")
        fake_occurrence = type(
            "Occ",
            (),
            {"single_result": lit, "instruction_key": f"{visit_item.ref}|0", "seat": "A", "sides": 6},
        )()
        orig_dispatch = host._dispatch_semantic_event

        def dispatch_with_batch(event_name, payload, *, sources=(), trigger_batch=None):
            if trigger_batch is not None:
                trigger_batch.append(event_name)
            return orig_dispatch(event_name, payload, sources=sources)

        with patch.object(host, "_dispatch_semantic_event", side_effect=dispatch_with_batch), patch(
            "quorune.semantic_choices.attraction.roll_adjusted_game_die",
            return_value=fake_occurrence,
        ):
            roll_result, visited_ids = f.table.visit_precombat(host, visit_item, trigger_batch=batch)
        self.assertEqual(roll_result, lit)
        self.assertEqual(len(visited_ids), 1)
        self.assertEqual(batch, ["attraction.visited"])
        self.assertTrue(any(ev[0] == "attraction.visited" for ev in host.events))

    def test_b7w9_505_5_rejects_copied_attraction_and_reuses_receipt(self):
        f = attraction_fixture.AttractionInstructionTests()
        f.setUp()
        f.run_action()
        card = f.table.visit_subjects(f.host, "A")[0][0]

        # Copied Attraction without verified light provenance must fail closed.
        card.annotations["copy_overrides"] = {"name": "Fake Copy"}
        with self.assertRaisesRegex(ValueError, "light provenance"):
            f.table.visit_subjects(f.host, "A")
        del card.annotations["copy_overrides"]

        # Repeat delivery with the same pointer returns the saved receipt without re-rolling.
        visit_item = StackItem("b7w9-receipt", "b7w9-receipt", "ability", "A", "Roll to visit")
        fake_occurrence = type(
            "Occ",
            (),
            {"single_result": 1, "instruction_key": f"{visit_item.ref}|0", "seat": "A", "sides": 6},
        )()
        with patch(
            "quorune.semantic_choices.attraction.roll_adjusted_game_die",
            return_value=fake_occurrence,
        ) as roll_mock:
            first = f.table.resolve(f.host, visit_item, AttractionAction.VISIT, pointer=0)
            second = f.table.resolve(
                f.host, attraction_fixture.restored(visit_item), AttractionAction.VISIT, pointer=0,
            )
            self.assertEqual(first, second)
            self.assertEqual(roll_mock.call_count, 1)


if __name__ == "__main__":
    unittest.main()
