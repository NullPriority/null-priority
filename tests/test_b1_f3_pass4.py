"""Focused F3 Pass #4 tests for Conspiracy Theorist nonland discard exile-cast."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_fixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.discard_effect_origin import DISCARD_BATCH_CAPABILITY
from quorune.fixed_top_exile import CHOSEN_IMPULSE_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.discarded_card_exile import (
    DISCARD_EXILE_CAPABILITY,
    DISCARD_PLAY_CAPABILITY,
)
from quorune.rules.nonland_discard_cast import (
    NONLAND_DISCARD_GRAVEYARD_FIELD,
    nonland_discard_cast_program_dependencies,
    nonland_discard_choice_refs,
)
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.zone_trigger_events import ZoneChangeOccurrence, ZoneTransitionKind
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_processing import dispatch_committed_discard_groups
from test_controller_creature_keyword_absence import register_card


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        str(ROOT / "local" / "test-data" / "ci.sqlite3"),
    )
)
PROFILE = "commander_review"


class F3Pass4ConspiracyTheoristTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "F3 Pass 4 Fixture",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def pass_stack(self, game, *, stop_for_decision: bool = False) -> None:
        for _ in range(40):
            if not game.state.stack:
                return
            decision = game.state.pending_decision
            if decision.kind != "priority":
                if stop_for_decision:
                    return
                raise AssertionError(f"Unexpected pending decision: {decision.kind}")
            seat = decision.actors[0]
            result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        raise AssertionError("Stack did not empty within 40 passes")

    def test_conspiracy_theorist_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup("Conspiracy Theorist", fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, "Conspiracy Theorist")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        programs = semantics.programs_for_oracle(record.oracle_id)
        for cap in (
            DISCARD_BATCH_CAPABILITY,
            DISCARD_EXILE_CAPABILITY,
            DISCARD_PLAY_CAPABILITY,
            CHOSEN_IMPULSE_CAPABILITY,
        ):
            program = next(p for p in programs if cap in p.capability_dependencies)
            reduced = [c for c in program.capability_dependencies if c != cap]
            closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
            tampered = replace(program, capability_dependencies=reduced, capability_closure=closure)
            self.assertFalse(
                bind_semantic_program_runtime(
                    tampered, capability_registry=self.registry, profile=PROFILE,
                )["strict"],
                f"Expected missing {cap} to fail strict binding for Conspiracy Theorist",
            )

        for old, new in (
            ("one or more nonland cards", "one or more cards"),
            ("you may cast it this turn.", "you may play it this turn."),
            ("from your graveyard", "from an opponent's graveyard"),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual(
                "exact",
                compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
            )

        batch_prog = next(p for p in programs if p.event == "card.discarded.batch")
        with self.assertRaises(ValueError):
            nonland_discard_cast_program_dependencies(replace(batch_prog, event_condition={"field": "previous_controller", "op": "eq", "value": "$source.controller"}))

    def test_nonland_batch_offers_only_nonland_exiles_and_casts_this_turn_and_replays(self) -> None:
        game = self.playing(61606001)
        theorist = self.add(game.engine, "Conspiracy Theorist", seat="A", ref="theorist-a")
        self.add(game.engine, "Mountain", seat="A", ref="mtn-a")
        shock = self.add(game.engine, "Shock", seat="A", zone="hand", ref="hand-shock")
        land = self.add(game.engine, "Plains", seat="A", zone="hand", ref="hand-land")

        self.assert_closed(game, theorist)
        self.assert_closed(game, shock)
        self.assert_closed(game, land)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)

        # Simultaneous discard of 1 land + 1 nonland triggers once and offers ONLY the nonland.
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((shock.object_id, "graveyard"), (land.object_id, "graveyard")),
            reason="test_discard",
            transition_kinds={
                shock.object_id: ZoneTransitionKind.DISCARD,
                land.object_id: ZoneTransitionKind.DISCARD,
            },
        )
        begin_pending_trigger_batch(game.engine)
        self.assertEqual(1, len(game.state.stack))
        self.pass_stack(game, stop_for_decision=True)
        decision = game.state.pending_decision
        self.assertEqual("semantic.choice", decision.kind)
        serialized = repr(decision.to_dict())
        self.assertIn(shock.ref, serialized)
        self.assertNotIn(land.ref, serialized)

        chosen = game.act("pilot:A", {"action_id": "choose", "objects": [shock.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.pass_stack(game)

        exiled = game.state.cards[shock.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertFalse(exiled.face_down)
        perm = exiled.annotations["temporary_play_permission"]
        self.assertFalse(perm["allow_land"])
        self.assertTrue(perm["allow_spell"])
        self.assertFalse(perm["without_mana_cost"])
        self.assertEqual(game.state.turn_sequence, perm["turn_sequence"])

        self.priority(game, "A")
        offer = self.action(game, "A", exiled)
        cast = game.act("pilot:A", {"action_id": offer["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.pass_stack(game)
        self.assertEqual("graveyard", game.state.cards[shock.object_id].zone)
        self.assertEqual(38, game.state.players["B"].life)

    def test_concealed_library_discard_triggers_without_leaking_identity(self) -> None:
        game = self.playing(61606002)
        theorist = self.add(game.engine, "Conspiracy Theorist", seat="A", ref="theorist-b")
        hidden_shock = self.add(game.engine, "Shock", seat="A", zone="hand", ref="hidden-shock")
        self.assert_closed(game, theorist)
        self.assert_closed(game, hidden_shock)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)

        # Simulate a Library of Leng-style discard redirected to top of library (concealed zone).
        from quorune.replacement.immutable import FrozenMap

        occurrence = ZoneChangeOccurrence(
            object_id=hidden_shock.object_id,
            card_ref=hidden_shock.ref,
            owner="A",
            origin="hand",
            destination="library",
            previous_controller="A",
            current_controller="A",
            previous_logical_object_id=hidden_shock.logical_object_id,
            current_logical_object_id=f"{hidden_shock.object_id}@1",
            zone_change_counter=1,
            token=False,
            card_object=True,
            previous_characteristics=FrozenMap({"type_line": "Instant"}),
            current_characteristics=FrozenMap({}),
            transition_kind=ZoneTransitionKind.DISCARD,
        )
        batch = []
        dispatch_committed_discard_groups(game.engine, (occurrence,), trigger_batch=batch)
        self.assertEqual(1, len(batch))
        trigger = batch[0]
        self.assertEqual(1, trigger.context["nonland_discard_count"])
        self.assertEqual([], trigger.context[NONLAND_DISCARD_GRAVEYARD_FIELD])
        self.assertEqual(
            (),
            nonland_discard_choice_refs(
                game.engine, trigger, "A", {"op": "choose_objects", "nonland_discard_exile_cast": 1},
            ),
        )
        self.assertEqual("hand", game.state.cards[hidden_shock.object_id].zone)

    def test_land_only_discard_does_not_trigger_and_decline_leaves_card_in_graveyard(self) -> None:
        game = self.playing(61606003)
        theorist = self.add(game.engine, "Conspiracy Theorist", seat="A", ref="theorist-c")
        land = self.add(game.engine, "Plains", seat="A", zone="hand", ref="only-land")
        shock = self.add(game.engine, "Shock", seat="A", zone="hand", ref="decline-shock")
        self.assert_closed(game, theorist)
        self.assert_closed(game, land)
        self.assert_closed(game, shock)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)

        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((land.object_id, "graveyard"),),
            reason="test_land_discard",
            transition_kinds={land.object_id: ZoneTransitionKind.DISCARD},
        )
        begin_pending_trigger_batch(game.engine)
        self.assertEqual(0, len(game.state.stack))

        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((shock.object_id, "graveyard"),),
            reason="test_nonland_discard",
            transition_kinds={shock.object_id: ZoneTransitionKind.DISCARD},
        )
        begin_pending_trigger_batch(game.engine)
        self.assertEqual(1, len(game.state.stack))
        self.pass_stack(game, stop_for_decision=True)
        decline = game.act("pilot:A", {"action_id": "choose", "objects": []})
        self.assertTrue(decline.ok, decline.summary)
        self.pass_stack(game)
        self.assertEqual("graveyard", game.state.cards[shock.object_id].zone)
        self.assertNotIn("temporary_play_permission", game.state.cards[shock.object_id].annotations)


if __name__ == "__main__":
    unittest.main()
