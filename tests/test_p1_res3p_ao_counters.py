"""P1 slice W18 Wave 3: Ao, the Dawn Sky (modal dies trigger, MV-budgeted top-7, creature/Vehicle counters)."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.affected_permanents import select_affected_permanents
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.counter_placement_sets import controlled_creature_or_vehicle_subjects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.library_battlefield_model import (
    BUDGETED_NONLAND_ENTRY_CAPABILITY,
    budgeted_nonland_entry_effect,
    validate_budgeted_nonland_entry,
)
from quorune.object_query import object_matches_query
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Ao, the Dawn Sky"
PROFILE = "commander_review"
MODE_2_TEXT = "Put two +1/+1 counters on each permanent you control that's a creature or Vehicle."


def _extended_registry(base_registry: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template = next(e for e in raw["capabilities"] if e["id"] == "library.select.creature_up_to_controlled_lands")
    raw["capabilities"] = [e for e in raw["capabilities"] if e["id"] != BUDGETED_NONLAND_ENTRY_CAPABILITY]
    raw["capabilities"].append(dict(template, id=BUDGETED_NONLAND_ENTRY_CAPABILITY, status="trusted"))
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base_registry.evidence_fingerprint)
    return extended


class AoCreatureOrVehicleCounterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-res3p-ao.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-res3p-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.registry = _extended_registry(cls.default_registry)
        cls.deck = DeckDefinition(
            "P1 W18 Ao fixture",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_mode_2_compiles_exact_and_trusted_with_existing_capabilities(self):
        base = self.db.lookup("Nightmare Unmaking", fuzzy=False)
        rec = replace(base, oracle_text=MODE_2_TEXT)
        ir = compile_oracle_card(
            rec, capability_registry=self.default_registry, capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.default_registry, capability_profile=PROFILE,
            trust_level="trusted",
        )
        self.assertEqual(1, len(progs))
        self.assertEqual("trusted", progs[0].trust_level)
        self.assertEqual(
            {"counter.producer.fixed_permanent_set_effect", "state_query.permanent.receiver_union"},
            set(progs[0].capability_dependencies),
        )

    def test_ao_default_fails_closed_extended_exact_and_validation(self):
        rec = self.db.lookup(CARD, fuzzy=False)
        registered_ir = compile_oracle_card(rec, capability_registry=self.default_registry, capability_profile=PROFILE)
        self.assertEqual("exact", registered_ir.status, registered_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [e for e in raw["capabilities"] if e["id"] != BUDGETED_NONLAND_ENTRY_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        default_ir = compile_oracle_card(rec, capability_registry=stripped, capability_profile=PROFILE)
        self.assertEqual("partial", default_ir.status)
        self.assertEqual(1, len(default_ir.material_residuals))
        self.assertEqual(
            (f"capability:missing:{BUDGETED_NONLAND_ENTRY_CAPABILITY}",),
            default_ir.material_residuals[0].blockers,
        )

        ext_ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ext_ir.status, ext_ir.material_residuals)
        self.assertEqual((), ext_ir.material_residuals)
        progs = generated_programs(
            self.db, rec, capability_registry=self.registry, capability_profile=PROFILE, trust_level="trusted",
        )
        self.assertGreaterEqual(len(progs), 2)
        self.assertTrue(all(p.trust_level == "trusted" for p in progs))

        valid = budgeted_nonland_entry_effect(7, 4)
        validate_budgeted_nonland_entry(valid)
        for bad in (
            {**valid, "total_mana_value_max": -1},
            {**valid, "total_mana_value_max": 21},
            {**valid, "total_mana_value_max": True},
            {**valid, "public_reveal": True},
            {**valid, "selected_reveal": False},
            {**valid, "entry_tapped": True},
            {**valid, "remainder_order": "chosen"},
        ):
            with self.assertRaises(ValueError):
                validate_budgeted_nonland_entry(bad)

    def test_subject_query_matches_creatures_and_uncrewed_vehicles_only(self):
        spec = controlled_creature_or_vehicle_subjects()
        game = self.session(18380001)
        creature = self.add(game.engine, "Grizzly Bears", seat="A")
        vehicle = self.add(game.engine, "Smuggler's Copter", seat="A")
        artifact = self.add(game.engine, "Sol Ring", seat="A")
        opp_creature = self.add(game.engine, "Centaur Courser", seat="B")

        rows = {row.object_id: row for row in game.engine.public_zone_move_object_rows("A")}
        self.assertTrue(object_matches_query(rows[creature.object_id], spec.query))
        self.assertTrue(object_matches_query(rows[vehicle.object_id], spec.query))
        self.assertFalse(object_matches_query(rows[artifact.object_id], spec.query))
        selected = select_affected_permanents(
            tuple(rows.values()), spec, actor="A", active_seats=("A", "B", "C", "D"),
            apnap_order=("A", "B", "C", "D"),
        )
        selected_ids = {row.object_id for row in selected}
        self.assertEqual({creature.object_id, vehicle.object_id}, selected_ids)
        self.assertNotIn(opp_creature.object_id, selected_ids)
        self.assertNotIn(artifact.object_id, selected_ids)

    def _put_on_top(self, game, seat, card_names_top_first):
        lib = game.state.players[seat].zones["library"]
        added = []
        # Engine treats library[-1] as top of library.
        for name in reversed(card_names_top_first):
            card = self.add(game.engine, name, seat=seat, zone="library")
            if card.object_id in lib:
                lib.remove(card.object_id)
            lib.append(card.object_id)
            added.append(card)
        return list(reversed(added))

    def _kill_ao_and_select_mode(self, game, ao, murder, mode):
        self.cast_for(game, "A", murder, [ao.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[ao.object_id].zone)
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        res = game.act("pilot:A", {"action_id": "choose", "modes": [mode], "targets": []})
        self.assertTrue(res.ok, res.summary)

    def test_ao_mode_1_budgeted_top_7_enforces_sum_4_and_replays(self):
        game = self.session(18380002)
        ao = self.add(game.engine, CARD, seat="A")
        murder = self.add(game.engine, "Murder", seat="A", zone="hand")
        self.assert_closed(game, ao)
        self.assert_closed(game, murder)
        top_cards = self._put_on_top(
            game, "A",
            ["Ornithopter", "Sol Ring", "Smuggler's Copter", "Grizzly Bears", "Centaur Courser", "Plains", "Hill Giant"],
        )
        ornithopter, sol_ring, copter, bear, courser, plains, giant = top_cards
        self.prepare(game, mana={"C": 1, "B": 2})
        self.checkpoint(game)

        self._kill_ao_and_select_mode(game, ao, murder, "mode_1")
        # Resolve the triggered ability to open the library selection choice.
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        schema = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        legal_refs = set(schema["legal_refs"])
        self.assertNotIn(plains.ref, legal_refs)
        for card in (ornithopter, sol_ring, copter, bear, courser, giant):
            self.assertIn(card.ref, legal_refs)

        # Reject sum 3 + 2 = 5 > 4 without mutating state.
        before = authoritative_state_hash(game.state)
        bad = game.act("pilot:A", {"action_id": "choose", "cards": [courser.ref, bear.ref]})
        self.assertFalse(bad.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Accept exact budget sum 3 + 1 = 4 (Centaur Courser + Sol Ring).
        ok = game.act("pilot:A", {"action_id": "choose", "cards": [courser.ref, sol_ring.ref]})
        self.assertTrue(ok.ok, ok.summary)
        self.assertIsNone(self.resolve(game))

        self.assertEqual("battlefield", game.state.cards[courser.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[sol_ring.object_id].zone)
        bottom_slice = set(game.state.players["A"].zones["library"][:5])
        for card in (ornithopter, copter, bear, plains, giant):
            self.assertEqual("library", game.state.cards[card.object_id].zone)
            self.assertIn(card.object_id, bottom_slice)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_ao_mode_2_places_two_counters_on_creatures_and_vehicles_and_replays(self):
        game = self.session(18380003)
        ao = self.add(game.engine, CARD, seat="A")
        murder = self.add(game.engine, "Murder", seat="A", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", seat="A")
        copter = self.add(game.engine, "Smuggler's Copter", seat="A")
        ring = self.add(game.engine, "Sol Ring", seat="A")
        opp = self.add(game.engine, "Centaur Courser", seat="B")
        self.assert_closed(game, ao)
        self.assert_closed(game, murder)
        self.prepare(game, mana={"C": 1, "B": 2})
        self.checkpoint(game)

        self._kill_ao_and_select_mode(game, ao, murder, "mode_2")
        self.assertIsNone(self.resolve(game))

        self.assertEqual(2, game.state.cards[bear.object_id].counters.get("+1/+1", 0))
        self.assertEqual(2, game.state.cards[copter.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, game.state.cards[ring.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, game.state.cards[opp.object_id].counters.get("+1/+1", 0))
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))
