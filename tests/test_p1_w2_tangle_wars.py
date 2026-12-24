"""P1-11 slice: Tangle Wire (dynamic upkeep fade-counter multi-tap) and War's Toll (opponent land-mana-tap)."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.opponent_mana_tap_lands import (
    OPPONENT_MANA_TAP_LANDS_TEMPLATE,
    opponent_mana_tap_lands_condition,
    opponent_mana_tap_lands_effect,
)
from quorune.rules.upkeep_fade_counter_tap import (
    UPKEEP_FADE_TAP_CAPABILITY,
    UPKEEP_FADE_TAP_OPERATION,
    UPKEEP_FADE_TAP_TEMPLATE,
)
from quorune.semantics import SemanticRegistry
from quorune.triggered_mana_model import LAND_MANA_TAP_EVENT
from test_controller_creature_keyword_absence import register_card
import test_next_player_untap_restrictions as untap_fixture
from native_database_fixture import native_database_teardown


PROFILE = "commander_review"
PINNED_DB = resolve_pinned_card_db()
def _registry_without(*cap_ids: str) -> CapabilityRegistry:
    excluded = set(cap_ids)
    base = load_default_capability_registry()
    raw = read_capability_registry_document(ROOT / "quorune" / "rules" / "capability-registry.json")
    raw["capabilities"] = [item for item in raw["capabilities"] if item["id"] not in excluded]
    registry = CapabilityRegistry(raw)
    registry.mark_evidence_verified(base.evidence_fingerprint or ("0" * 64))
    return registry


class P1W2TangleWarsTests(InheritedNativeFixture, unittest.TestCase):
    activate = untap_fixture.NextPlayerUntapRestrictionTests.activate

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.base_registry = load_default_capability_registry()
        cls.aug_registry = cls.base_registry
        cls.registry = cls.base_registry
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "P1-11 Tangle Wire and War's Toll",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _ready(self, game, source, *, active="A"):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, actor=active, active=active)
        # Keep hands within maximum hand size so advancing to upkeep does not pause on cleanup.discard.
        for seat in game.state.players:
            hand = list(game.state.players[seat].zones["hand"])
            for oid in hand[6:]:
                game.engine.move_card(oid, "library", reason="test hand trim")
        self.checkpoint(game)

    def _act(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def _reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, f"Expected rejection for {command}")
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _upkeep(self, game, seat):
        self.until(
            game,
            lambda current: (
                current.state.active_player == seat
                and current.state.step == "upkeep"
                and bool(current.state.stack or current.state.pending_trigger_batches)
            ),
        )

    def _register_tangle_wire(self, game):
        card = self.db.lookup("Tangle Wire", fuzzy=False)
        program = compile_best_available_card_program(
            self.db,
            card,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.aug_registry,
            capability_profile=PROFILE,
        )
        binding = bind_card_program_runtime(program, capability_registry=self.aug_registry, profile=PROFILE)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        for ability in program.abilities:
            game.engine.semantics.put(ability)

    def _register_wars_toll(self, game):
        card = self.db.lookup("War's Toll", fuzzy=False)
        register_generated_programs(
            self.db,
            game.engine.semantics,
            (card,),
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )

    def test_p1_w2_tangle_wire_compiles_with_exact_fading_and_upkeep_tap_template(self):
        card = self.db.lookup("Tangle Wire", fuzzy=False)
        base_ir = compile_oracle_card(
            card,
            capability_registry=_registry_without(UPKEEP_FADE_TAP_CAPABILITY),
            capability_profile=PROFILE,
        )
        self.assertEqual("partial", base_ir.status)
        self.assertEqual(1, len(base_ir.material_residuals))
        base_nodes = base_ir.faces[0].nodes
        self.assertEqual(3, len(base_nodes))
        self.assertTrue(base_nodes[0].exact)
        self.assertTrue(base_nodes[1].exact)
        self.assertEqual("fixed-typed-effect-step-trigger-v1", base_nodes[2].template_id)
        self.assertIn(UPKEEP_FADE_TAP_CAPABILITY, base_nodes[2].capability_dependencies)

        aug_ir = compile_oracle_card(card, capability_registry=self.aug_registry, capability_profile=PROFILE)
        self.assertEqual("exact", aug_ir.status, aug_ir.faces[0].residuals)
        self.assertEqual(0, len(aug_ir.material_residuals))

    def test_p1_w2_tangle_wire_opponent_chooses_exact_fade_count_subset(self):
        game = self.session(7111101)
        self._register_tangle_wire(game)
        wire = self.add(game.engine, "Tangle Wire", seat="A", ref="p1-w2-tw-src")
        wire.counters["fade"] = 2
        b_art = self.add(game.engine, "Sol Ring", seat="B", ref="p1-w2-tw-b-art")
        b_cre = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-tw-b-cre")
        b_land1 = self.add(game.engine, "Plains", seat="B", ref="p1-w2-tw-b-l1")
        b_land2 = self.add(game.engine, "Forest", seat="B", ref="p1-w2-tw-b-l2")
        b_ench = self.add(game.engine, "Pacifism", seat="B", ref="p1-w2-tw-b-ench")
        b_tapped = self.add(game.engine, "Island", seat="B", ref="p1-w2-tw-b-tapped")
        b_tapped.tapped = True
        b_tapped.counters["stun"] = 1
        game.state.last_normal_turn_player = "A"
        self._ready(game, wire, active="A")
        self._upkeep(game, "B")

        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual(UPKEEP_FADE_TAP_OPERATION, ctx["operation"])
        self.assertEqual(2, ctx["count"])
        offered = {row["id"] for row in ctx["objects"]}
        self.assertEqual({b_art.ref, b_cre.ref, b_land1.ref, b_land2.ref}, offered)
        self.assertNotIn(b_ench.ref, offered)
        self.assertNotIn(b_tapped.ref, offered)

        # Reject wrong count or ineligible objects
        self._reject(game, "B", {"action_id": "choose", "objects": [b_art.ref]})
        self._reject(game, "B", {"action_id": "choose", "objects": [b_art.ref, b_cre.ref, b_land1.ref]})
        self._reject(game, "B", {"action_id": "choose", "objects": [b_art.ref, b_ench.ref]})
        self._reject(game, "B", {"action_id": "choose", "objects": [b_art.ref, b_tapped.ref]})
        # Reject wrong actor (A cannot choose for B)
        self._reject(game, "A", {"action_id": "choose", "objects": [b_art.ref, b_cre.ref]})

        self._act(game, "B", {"action_id": "choose", "objects": [b_art.ref, b_cre.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[b_art.object_id].tapped)
        self.assertTrue(game.state.cards[b_cre.object_id].tapped)
        self.assertFalse(game.state.cards[b_land1.object_id].tapped)
        self.assertFalse(game.state.cards[b_land2.object_id].tapped)
        self.assertFalse(game.state.cards[b_ench.object_id].tapped)
        self.replay(game, load=True)

    def test_p1_w2_tangle_wire_own_upkeep_ordering_reduces_tap_count(self):
        for remove_first in (True, False):
            with self.subTest(remove_first=remove_first):
                game = self.session(7111110 + int(remove_first))
                self._register_tangle_wire(game)
                wire = self.add(game.engine, "Tangle Wire", seat="A", ref="p1-w2-tw-own-src")
                wire.counters["fade"] = 2
                cre = self.add(game.engine, "Grizzly Bears", seat="A", ref="p1-w2-tw-own-cre")
                land = self.add(game.engine, "Plains", seat="A", ref="p1-w2-tw-own-land")
                game.state.last_normal_turn_player = "D"
                self._ready(game, wire, active="D")
                self._upkeep(game, "A")

                self.assertEqual(
                    "trigger.order",
                    game.state.pending_decision.kind,
                    f"stack={[(i.ref, i.label) for i in game.state.stack]} batches={[[(i.ref, i.label) for i in b.items] for b in game.state.pending_trigger_batches]}",
                )
                triggers = [item for batch in game.state.pending_trigger_batches for item in batch.items]
                fading, = (item for item in triggers if "fading" in item.label.casefold() or "remove a fade" in item.label.casefold())
                tap, = (item for item in triggers if item.ref != fading.ref)
                # Stack is LIFO: first ordered resolves LAST
                order = [tap.ref, fading.ref] if remove_first else [fading.ref, tap.ref]
                self._act(game, "A", {"action_id": "order", "triggers": order})

                pending = self.resolve(game)
                self.assertIsNotNone(pending)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                expected_count = 1 if remove_first else 2
                self.assertEqual(expected_count, ctx["count"])
                chosen = [cre.ref] if remove_first else [cre.ref, land.ref]
                self._act(game, "A", {"action_id": "choose", "objects": chosen})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, game.state.cards[wire.object_id].counters["fade"])
                self.assertTrue(game.state.cards[cre.object_id].tapped)
                self.assertEqual(not remove_first, game.state.cards[land.object_id].tapped)

    def test_p1_w2_tangle_wire_short_player_forced_taps_all_eligible_without_prompt(self):
        game = self.session(7111120)
        self._register_tangle_wire(game)
        wire = self.add(game.engine, "Tangle Wire", seat="A", ref="p1-w2-tw-short-src")
        wire.counters["fade"] = 3
        b_art = self.add(game.engine, "Sol Ring", seat="B", ref="p1-w2-tw-short-art")
        b_cre = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-tw-short-cre")
        b_ench = self.add(game.engine, "Pacifism", seat="B", ref="p1-w2-tw-short-ench")
        game.state.last_normal_turn_player = "A"
        self._ready(game, wire, active="A")
        self._upkeep(game, "B")

        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[b_art.object_id].tapped)
        self.assertTrue(game.state.cards[b_cre.object_id].tapped)
        self.assertFalse(game.state.cards[b_ench.object_id].tapped)

    def test_p1_w2_tangle_wire_zero_fade_counters_skips_tap_choice(self):
        game = self.session(7111130)
        self._register_tangle_wire(game)
        wire = self.add(game.engine, "Tangle Wire", seat="A", ref="p1-w2-tw-zero-src")
        wire.counters["fade"] = 0
        b_art = self.add(game.engine, "Sol Ring", seat="B", ref="p1-w2-tw-zero-art")
        b_cre = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-tw-zero-cre")
        game.state.last_normal_turn_player = "A"
        self._ready(game, wire, active="A")
        self._upkeep(game, "B")

        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[b_art.object_id].tapped)
        self.assertFalse(game.state.cards[b_cre.object_id].tapped)

    def test_p1_w2_wars_toll_compiles_exact_land_tap_and_defers_combat_static(self):
        from quorune.rules.wars_toll_attack_rule import WARS_TOLL_ATTACK_CAPABILITY

        card = self.db.lookup("War's Toll", fuzzy=False)
        full_ir = compile_oracle_card(card, capability_registry=self.base_registry, capability_profile=PROFILE)
        self.assertEqual("exact", full_ir.status, full_ir.material_residuals)
        self.assertEqual(0, len(full_ir.material_residuals))

        ir = compile_oracle_card(
            card,
            capability_registry=_registry_without(WARS_TOLL_ATTACK_CAPABILITY),
            capability_profile=PROFILE,
        )
        self.assertEqual("partial", ir.status)
        self.assertEqual(1, len(ir.material_residuals))
        n1, n2 = ir.faces[0].nodes
        self.assertTrue(n1.exact)
        self.assertEqual(LAND_MANA_TAP_EVENT, n1.event)
        self.assertEqual(OPPONENT_MANA_TAP_LANDS_TEMPLATE, n1.template_id)
        self.assertFalse(n2.exact)
        self.assertEqual("combat.declaration.requirement", n2.event)

        semantics = SemanticRegistry()
        register_generated_programs(
            self.db,
            semantics,
            (card,),
            capability_registry=self.base_registry,
            capability_profile=PROFILE,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        prog, = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == LAND_MANA_TAP_EVENT]
        self.assertEqual(opponent_mana_tap_lands_condition(), prog.event_condition)
        self.assertEqual([opponent_mana_tap_lands_effect()], prog.effects)
        self.assertTrue(
            bind_semantic_program_runtime(prog, capability_registry=self.base_registry, profile=PROFILE)["strict"]
        )
        self.assertFalse(
            bind_semantic_program_runtime(
                replace(prog, event_condition=None),
                capability_registry=self.base_registry,
                profile=PROFILE,
            )["strict"]
        )

    def test_p1_w2_wars_toll_opponent_land_mana_tap_taps_all_their_lands_only(self):
        game = self.session(7111201)
        self._register_wars_toll(game)
        source = self.add(game.engine, "War's Toll", seat="A", ref="p1-w2-wt-src")
        own_forest = self.add(game.engine, "Forest", seat="A", ref="p1-w2-wt-a-forest")
        own_island = self.add(game.engine, "Island", seat="A", ref="p1-w2-wt-a-island")
        b_forest = self.add(game.engine, "Forest", seat="B", ref="p1-w2-wt-b-forest")
        b_island = self.add(game.engine, "Island", seat="B", ref="p1-w2-wt-b-island")
        b_mountain = self.add(game.engine, "Mountain", seat="B", ref="p1-w2-wt-b-mountain")
        b_cre = self.add(game.engine, "Grizzly Bears", seat="B", ref="p1-w2-wt-b-cre")
        c_plains = self.add(game.engine, "Plains", seat="C", ref="p1-w2-wt-c-plains")
        self._ready(game, source, active="A")

        # Controller tapping own land does NOT trigger War's Toll
        self.activate(game, "A", own_forest)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.cards[own_island.object_id].tapped)

        # Opponent B tapping a land for mana triggers War's Toll
        self.activate(game, "B", b_forest)
        self.assertEqual(1, game.state.players["B"].mana_pool["G"])
        pending_items = [
            item for item in game.state.stack
            if item.source_object_id == source.object_id and item.context.get("event") == LAND_MANA_TAP_EVENT
        ]
        self.assertEqual(1, len(pending_items))
        self.assertFalse(game.state.cards[b_island.object_id].tapped)
        self.assertFalse(game.state.cards[b_mountain.object_id].tapped)

        # Another land may produce mana while the first trigger is still pending.
        self.activate(game, "B", b_island)
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertEqual(1, game.state.players["B"].mana_pool["U"])
        self.assertFalse(game.state.cards[b_mountain.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[b_forest.object_id].tapped)
        self.assertTrue(game.state.cards[b_island.object_id].tapped)
        self.assertTrue(game.state.cards[b_mountain.object_id].tapped)
        self.assertFalse(game.state.cards[b_cre.object_id].tapped)
        self.assertFalse(game.state.cards[c_plains.object_id].tapped)
        self.assertFalse(game.state.cards[own_island.object_id].tapped)
        self.replay(game, load=True)

    def test_p1_w2_wars_toll_trigger_still_taps_after_source_destroyed(self):
        game = self.session(7111210)
        self._register_wars_toll(game)
        source = self.add(game.engine, "War's Toll", seat="A", ref="p1-w2-wt-lki-src")
        b_forest = self.add(game.engine, "Forest", seat="B", ref="p1-w2-wt-lki-b1")
        b_island = self.add(game.engine, "Island", seat="B", ref="p1-w2-wt-lki-b2")
        self._ready(game, source, active="B")

        self.activate(game, "B", b_forest)
        self.assertEqual(1, len(game.state.stack))
        # Move source to graveyard before trigger resolves
        game.engine.move_card(source.object_id, "graveyard", reason="destroyed before resolution")
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)

        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[b_island.object_id].tapped)


if __name__ == "__main__":
    unittest.main()
