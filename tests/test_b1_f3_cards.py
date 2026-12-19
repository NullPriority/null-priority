"""Focused F3 card tests for Storm Cauldron and Slip On the Ring."""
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
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler.action_permission_templates import (
    _ADDITIONAL_LAND_PLAYS,
    _SHARED_ADDITIONAL_LAND_PLAYS,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.ring_model import RING_MECHANIC, RING_TEMPTATION_CAPABILITY
from quorune.ring_state import current_ring_state
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_exile_return_shapes import linked_exile_return_node_capabilities
from quorune.semantics import SemanticRegistry
from quorune.semantic_runtime.action_permissions import additional_land_play_permission_slots
from quorune.triggered_mana_model import (
    LAND_MANA_TAP_EVENT,
    land_mana_tap_return_effect,
)
from test_controller_creature_keyword_absence import register_card


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        str(ROOT / "local" / "test-data" / "ci.sqlite3"),
    )
)


class F3Batch1CardsTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing
    activate = untap_fixture.NextPlayerUntapRestrictionTests.activate

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "F3 Batch 1 Fixture",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_additional_land_play_regex_accepts_on_and_during(self) -> None:
        for text in (
            "You may play an additional land on each of your turns.",
            "You may play an additional land during each of your turns.",
            "You may play two additional lands during each of your turns.",
        ):
            self.assertIsNotNone(_ADDITIONAL_LAND_PLAYS.fullmatch(text), text)
        for text in (
            "Each player may play an additional land on each of their turns.",
            "Each player may play an additional land during each of their turns.",
        ):
            self.assertIsNotNone(_SHARED_ADDITIONAL_LAND_PLAYS.fullmatch(text), text)

    def test_storm_cauldron_compiles_strict_and_rejects_mutated_shapes(self) -> None:
        admitted, semantics = register_card(self.db, self.registry, "Storm Cauldron")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        self.assertTrue(admitted["compatible_ready"], admitted["blockers"])
        card = self.db.lookup("Storm Cauldron", fuzzy=False)
        rows = semantics.programs_for_oracle(card.oracle_id)
        bounce_row, = (row for row in rows if row.event == LAND_MANA_TAP_EVENT)
        self.assertIsNone(bounce_row.event_condition)
        self.assertEqual([land_mana_tap_return_effect()], bounce_row.effects)
        self.assertIsNone(bounce_row.target_schema)
        self.assertTrue(any(row.event == "action.permission" for row in rows))
        for mutated in (
            replace(bounce_row, event_condition={"field": "land_basic", "op": "eq", "value": False}),
            replace(bounce_row, effects=[{"op": "bounce", "card": "$target.0"}]),
            replace(bounce_row, event="permanent.tapped_for_mana"),
        ):
            self.assertFalse(
                bind_semantic_program_runtime(
                    mutated, capability_registry=self.registry, profile="commander_review",
                )["strict"]
            )

    def test_storm_cauldron_bounces_both_players_lands_and_grants_extra_land_plays(self) -> None:
        game = self.playing(61603001)
        cauldron = self.add(game.engine, "Storm Cauldron", zone="hand")
        own_land = self.add(game.engine, "Forest", ref="cauldron-own-forest")
        opp_land = self.add(game.engine, "Island", seat="B", ref="cauldron-opp-island")
        self.assert_closed(game, cauldron)
        self.prepare(game, mana={"C": 5})
        self.checkpoint(game)
        self.cast_for(game, "A", cauldron)
        self.resolve_top(game)

        for seat in ("A", "B"):
            slots = additional_land_play_permission_slots(game.engine, seat)
            self.assertEqual(1, len(slots), seat)

        # Own land tapped for mana produces G and triggers bounce to owner's hand.
        self.activate(game, "A", own_land)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[own_land.object_id].zone)

        # Opponent land tapped for mana produces U and bounces to opponent's hand.
        self.activate(game, "B", opp_land)
        self.assertEqual(1, game.state.players["B"].mana_pool["U"])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[opp_land.object_id].zone)

        self.replay(game, load=True)

    def test_slip_on_the_ring_compiles_strict_and_rejects_mutated_shapes(self) -> None:
        record = self.db.lookup("Slip On the Ring", fuzzy=False)
        program = compile_best_available_card_program(
            self.db,
            record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(
            program, capability_registry=self.registry, profile="commander_review",
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])
        self.assertFalse([r for r in program.residuals if r.get("material")])

        admitted, semantics = register_card(self.db, self.registry, "Slip On the Ring")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        spell, = semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual(3, len(spell.effects))
        self.assertEqual("you", spell.target_schema["owner_relation"])
        self.assertIn(RING_TEMPTATION_CAPABILITY, spell.capability_dependencies)

        # Without owner_relation="you", the owned-creature blink+ring shape must fail closed.
        bad_schema = {k: v for k, v in spell.target_schema.items() if k != "owner_relation"}
        self.assertEqual(
            (),
            linked_exile_return_node_capabilities(
                effects=spell.effects,
                target_schema=bad_schema,
                mechanic_ids=("linked-exile-return", "cr-115-targets", RING_MECHANIC),
            ),
        )
        # Missing Ring mechanic marker must fail closed.
        self.assertEqual(
            (),
            linked_exile_return_node_capabilities(
                effects=spell.effects,
                target_schema=spell.target_schema,
                mechanic_ids=("linked-exile-return", "cr-115-targets"),
            ),
        )

    def test_slip_on_the_ring_blinks_owned_stolen_creature_and_tempts_and_replays(self) -> None:
        game = self.playing(61603002)
        spell = self.add(game.engine, "Slip On the Ring", zone="hand")
        own_stolen = self.add(
            game.engine, "Isamaru, Hound of Konda", seat="A", ref="ring-owned-stolen",
        )
        # Owned by A, currently controlled by B (and indexed under B's battlefield).
        own_stolen.controller = "B"
        game.state.players["A"].zones["battlefield"].remove(own_stolen.object_id)
        game.state.players["B"].zones["battlefield"].append(own_stolen.object_id)
        opp_creature = self.add(
            game.engine, "Grizzly Bears", seat="B", ref="ring-opp-owned",
        )
        before_identity = own_stolen.logical_object_id
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 1, "W": 1})
        self.checkpoint(game)

        # Opponent-owned creature is not a legal target.
        rejected = game.act(
            "pilot:A",
            {"action_id": f"cast:{spell.ref}", "targets": [opp_creature.ref], "pay": "auto"},
        )
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertNotIn("No pending capability", rejected.summary)

        # Owned creature controlled by B IS legal; returns under A's control as a new object and tempts A.
        cast = game.act(
            "pilot:A",
            {"action_id": f"cast:{spell.ref}", "targets": [own_stolen.ref], "pay": "auto"},
        )
        self.assertTrue(cast.ok, cast.summary)
        # Pass priority around to resolve Slip On the Ring into its Ring-bearer choice.
        while game.state.stack and game.state.pending_decision.kind == "priority":
            seat = game.state.pending_decision.actors[0]
            self.assertTrue(game.act(f"pilot:{seat}", {"action_id": "pass"}).ok)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        chosen = game.act("pilot:A", {"action_id": "choose", "objects": [own_stolen.ref]})
        self.assertTrue(chosen.ok, chosen.summary)

        returned = game.state.cards[own_stolen.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertEqual("A", returned.controller)
        self.assertNotEqual(before_identity, returned.logical_object_id)
        ring = current_ring_state(game.engine, "A")
        self.assertEqual(1, ring.temptation_count)

        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
