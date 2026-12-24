"""P1 slice W18 Wave 4: Hero of Bretagard (exiling_controller + hand/battlefield exile batch trigger)."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.hero_exile_batch import (
    CAPABILITY,
    EVENT,
    effect as hero_effect,
    event_condition as hero_condition,
    hero_exile_batch_program_dependencies,
)
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneChangeOccurrence, ZoneTriggerEventError
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


CARD = "Hero of Bretagard"
PROFILE = "commander_review"


def _extended_registry(base_registry: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template = next(e for e in raw["capabilities"] if e["id"] == "trigger.event.owned_library_graveyard_exile_batch")
    raw["capabilities"] = [e for e in raw["capabilities"] if e["id"] != CAPABILITY]
    raw["capabilities"].append(dict(template, id=CAPABILITY, status="trusted"))
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base_registry.evidence_fingerprint)
    return extended


class HeroOfBretagardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-res3p-hero.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-res3p-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.registry = _extended_registry(cls.default_registry)
        cls.deck = DeckDefinition(
            "P1 W18 Hero of Bretagard fixture",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown()

    def test_default_fails_closed_extended_exact_and_occurrence_validation(self):
        rec = self.db.lookup(CARD, fuzzy=False)
        registered_ir = compile_oracle_card(rec, capability_registry=self.default_registry, capability_profile=PROFILE)
        self.assertEqual("exact", registered_ir.status, registered_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [e for e in raw["capabilities"] if e["id"] != CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        default_ir = compile_oracle_card(rec, capability_registry=stripped, capability_profile=PROFILE)
        self.assertEqual("partial", default_ir.status)
        self.assertEqual(1, len(default_ir.material_residuals))
        self.assertEqual((f"capability:missing:{CAPABILITY}",), default_ir.material_residuals[0].blockers)

        ext_ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ext_ir.status, ext_ir.material_residuals)
        self.assertEqual((), ext_ir.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertEqual(3, len(progs))
        self.assertTrue(all(p.trust_level == "trusted" for p in progs))
        trigger_prog = next(p for p in progs if p.event == EVENT)
        self.assertIn(CAPABILITY, hero_exile_batch_program_dependencies(trigger_prog))
        self.assertEqual(hero_condition(), dict(trigger_prog.event_condition))
        self.assertEqual(hero_effect(), dict(trigger_prog.effects[0]))

        # ZoneChangeOccurrence rejects exiling_controller on non-exile destinations.
        with self.assertRaises(ZoneTriggerEventError):
            ZoneChangeOccurrence(
                object_id="o1",
                card_ref="c1",
                owner="A",
                origin="battlefield",
                destination="graveyard",
                previous_controller="A",
                current_controller="A",
                previous_logical_object_id="l1",
                current_logical_object_id="l2",
                zone_change_counter=1,
                token=False,
                card_object=True,
                previous_characteristics={},
                current_characteristics={},
                previous_attachments=(),
                previous_attached_to=None,
                tapped=False,
                cause="test",
                exiling_controller="A",
            )

    def test_controlled_battlefield_exile_batch_puts_that_many_counters_and_ignores_opponent_exile(self):
        game = self.session(18480001)
        hero = self.add(game.engine, CARD, seat="A")
        p1 = self.add(game.engine, "Grizzly Bears", seat="B")
        p2 = self.add(game.engine, "Centaur Courser", seat="B")
        p3 = self.add(game.engine, "Ornithopter", seat="C")
        self.assert_closed(game, hero)

        # Opponent B exiling a permanent must NOT trigger A's Hero.
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            [(p3.object_id, "exile")],
            reason="opponent exile",
            exiling_controllers={p3.object_id: "B"},
        )
        self.assertEqual([], game.state.pending_trigger_batches)
        self.assertEqual(0, game.state.cards[hero.object_id].counters.get("+1/+1", 0))

        # Controller A simultaneously exiling 2 permanents triggers ONCE with count=2.
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            [(p1.object_id, "exile"), (p2.object_id, "exile")],
            reason="controller batch exile",
            exiling_controllers={p1.object_id: "A", p2.object_id: "A"},
        )
        self.assertEqual(1, len(game.state.pending_trigger_batches))
        from quorune.trigger_processing import begin_pending_trigger_batch
        begin_pending_trigger_batch(game.engine)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(2, game.state.stack[-1].context["count"])
        scenario.prepare_checkpoint(self, game)
        self.resolve_top(game)
        self.assertEqual(2, game.state.cards[hero.object_id].counters.get("+1/+1", 0))
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_simultaneous_hand_and_battlefield_exile_triggers_twice_and_reaches_angel_threshold(self):
        game = self.session(18480002)
        hero = self.add(game.engine, CARD, seat="A")
        h1 = self.add(game.engine, "Plains", seat="A", zone="hand")
        h2 = self.add(game.engine, "Swamp", seat="A", zone="hand")
        b1 = self.add(game.engine, "Grizzly Bears", seat="B")
        b2 = self.add(game.engine, "Centaur Courser", seat="B")
        b3 = self.add(game.engine, "Hill Giant", seat="B")
        self.assert_closed(game, hero)

        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            [
                (h1.object_id, "exile"),
                (h2.object_id, "exile"),
                (b1.object_id, "exile"),
                (b2.object_id, "exile"),
                (b3.object_id, "exile"),
            ],
            reason="simultaneous hand and battlefield exile",
            exiling_controllers={
                b1.object_id: "A",
                b2.object_id: "A",
                b3.object_id: "A",
            },
        )
        self.assertEqual(1, len(game.state.pending_trigger_batches))
        self.assertEqual(2, len(game.state.pending_trigger_batches[0].groups[0].items))
        from quorune.trigger_processing import begin_pending_trigger_batch
        begin_pending_trigger_batch(game.engine)
        self.checkpoint(game)
        while game.state.pending_trigger_batches:
            if game.state.pending_decision is None:
                begin_pending_trigger_batch(game.engine)
            decision = game.state.pending_decision
            if decision is not None:
                order = [t["id"] for t in decision.payload_by_actor["A"]["triggers"]]
                self.assertTrue(game.act("pilot:A", {"action_id": "order", "order": order}).ok)
        self.assertEqual(2, len(game.state.stack))
        # Hand-exile trigger must NEVER leak card identities/refs in its context.
        hand_item = next(item for item in game.state.stack if item.context["origin"] == "hand")
        self.assertNotIn(h1.ref, json.dumps(dict(hand_item.context)))
        self.assertNotIn(h2.ref, json.dumps(dict(hand_item.context)))
        while game.state.stack:
            self.priority(game, "A")
            self.resolve_top(game)
        # 2 from hand + 3 from battlefield = 5 +1/+1 counters -> Angel with flying (W4 static threshold!).
        self.assertEqual(5, game.state.cards[hero.object_id].counters.get("+1/+1", 0))
        eff = game.engine._effective_card_data(game.state.cards[hero.object_id])
        self.assertIn("flying", {k.casefold() for k in eff.get("keywords", ())})
        self.assertIn("Angel", eff.get("type_line", ""))
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))
