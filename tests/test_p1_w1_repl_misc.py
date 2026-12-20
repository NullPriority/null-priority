"""P1-3 slice tests: Olivia, Crimson Bride & Cosmic Intervention."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as native_turns
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.replacement_shield_nodes import cosmic_intervention_spell_node
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.attacking_card_entry import ATTACKING_CARD_ENTRY_CAPABILITY, GRANT_VAMPIRE_EXILE_FIELD
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.turn_controlled_graveyard_exile_return import COSMIC_INTERVENTION_CAPABILITY
from quorune.state_trigger_model import (
    NO_LEGENDARY_VAMPIRE_EXILE_VERSION, PublicStateTriggerSpec, STATE_TRIGGER_CAPABILITY,
    STATE_TRIGGER_EVENT, no_legendary_vampire_condition,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

REGISTRY_PATH = ROOT / "quorune/rules/capability-registry.json"
PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


class OliviaCrimsonBrideP1Tests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "olivia.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-olivia-crimson-bride-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Olivia", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def attack_player(self, game, attacker, defender):
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.attackers")
        result = game.act("pilot:A", {"action_id": "attack", "attackers": {attacker.ref: defender}})
        self.assertTrue(result.ok, result.summary)

    def test_olivia_complete_original_and_fail_closed_mutations(self):
        admitted, semantics = register_card(self.db, self.registry, "Olivia, Crimson Bride")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        record = self.db.lookup("Olivia, Crimson Bride", fuzzy=False)
        programs = semantics.programs_for_oracle(record.oracle_id)
        attack_prog, = (program for program in programs if program.event == "creature.attacks")
        state_prog, = (program for program in programs if program.event == STATE_TRIGGER_EVENT)
        self.assertTrue(state_prog.provenance.get("granted_only"))
        self.assertIn(GRANT_VAMPIRE_EXILE_FIELD, attack_prog.effects[0]["attacking_card_entry"])
        self.assertIn(STATE_TRIGGER_CAPABILITY, attack_prog.capability_dependencies)
        self.assertIn(ATTACKING_CARD_ENTRY_CAPABILITY, attack_prog.capability_dependencies)

        # Model validation rejects altered condition on version 6.
        with self.assertRaises(ValueError):
            PublicStateTriggerSpec(
                replace(no_legendary_vampire_condition(), amount=1),
                NO_LEGENDARY_VAMPIRE_EXILE_VERSION,
            )

        # Binding rejects altered granted event.
        bad_move = dict(attack_prog.effects[0]["attacking_card_entry"])
        bad_move[GRANT_VAMPIRE_EXILE_FIELD] = {**bad_move[GRANT_VAMPIRE_EXILE_FIELD], "event": "creature.dies"}
        bad_attack = replace(attack_prog, effects=[{**attack_prog.effects[0], "attacking_card_entry": bad_move}])
        self.assertFalse(bind_semantic_program_runtime(
            bad_attack, capability_registry=self.registry, profile="commander_review",
        )["strict"])

        # Oracle mutation fails closed.
        self.assertNotEqual(
            "exact",
            compile_oracle_card(
                replace(record, oracle_text=record.oracle_text.replace("legendary Vampire", "Vampire")),
                capability_registry=self.registry,
                capability_profile="commander_review",
            ).status,
        )

        # Capability withdrawal fails closed.
        for cap_id in (ATTACKING_CARD_ENTRY_CAPABILITY, STATE_TRIGGER_CAPABILITY):
            with self.subTest(withdrawn=cap_id):
                raw = read_capability_registry_document(REGISTRY_PATH)
                entry = next(row for row in raw["capabilities"] if row["id"] == cap_id)
                entry["status"] = "blocked"
                entry["blockers"] = ["withdrawal check"]
                self.assertNotEqual(
                    "exact",
                    compile_oracle_card(
                        record,
                        capability_registry=CapabilityRegistry(raw),
                        capability_profile="commander_review",
                    ).status,
                )

    def test_4p_returns_tapped_attacking_and_exiles_when_no_legendary_vampire(self):
        game = self.playing(71004001)
        olivia = self.add(game.engine, "Olivia, Crimson Bride", ref="olivia-1")
        olivia.acquired_control_turn_count = -1
        bear = self.add(game.engine, "Fixture Graveyard Bear", zone="graveyard", ref="gy-bear-1")
        removal = self.add(game.engine, "Fixture Exile Target", seat="B", zone="hand", ref="exile-olivia")
        self.add(game.engine, "Plains", seat="B", ref="b-plains-1")
        for card in (olivia, bear, removal):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)
        self.attack_player(game, olivia, "B")
        self.target(game, "A", [bear.ref])
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "semantic.choice")
        choice = game.act("pilot:A", {"action_id": "choose", "choice": "C"})
        self.assertTrue(choice.ok, choice.summary)
        self.assertIsNone(self.resolve(game))
        current_bear = game.state.cards[bear.object_id]
        self.assertEqual("battlefield", current_bear.zone)
        self.assertTrue(current_bear.tapped)
        # Seat B exiles Olivia -> A no longer controls a legendary Vampire -> bear exiles.
        self.priority(game, "B")
        self.cast_for(game, "B", removal, [olivia.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[olivia.object_id].zone)
        self.assertEqual("exile", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_4p_second_legendary_vampire_prevents_exile_when_olivia_leaves(self):
        game = self.playing(71004002)
        olivia = self.add(game.engine, "Olivia, Crimson Bride", ref="olivia-2")
        olivia.acquired_control_turn_count = -1
        backup = self.add(game.engine, "Fixture Legendary Vampire", ref="backup-vamp")
        bear = self.add(game.engine, "Fixture Graveyard Bear", zone="graveyard", ref="gy-bear-2")
        removal = self.add(game.engine, "Fixture Exile Target", seat="B", zone="hand", ref="exile-olivia-2")
        self.add(game.engine, "Plains", seat="B", ref="b-plains-2")
        for card in (olivia, backup, bear, removal):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)
        self.attack_player(game, olivia, "B")
        self.target(game, "A", [bear.ref])
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "semantic.choice")
        choice = game.act("pilot:A", {"action_id": "choose", "choice": "C"})
        self.assertTrue(choice.ok, choice.summary)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "B")
        self.cast_for(game, "B", removal, [olivia.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[olivia.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)


class CosmicInterventionP1Tests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cosmic", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_cosmic_complete_original_and_fail_closed_mutations(self):
        admitted, semantics = register_card(self.db, self.registry, "Cosmic Intervention")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        record = self.db.lookup("Cosmic Intervention", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        programs = semantics.programs_for_oracle(record.oracle_id)
        spell_prog, = (p for p in programs if p.event == "resolve")
        self.assertEqual("stack", spell_prog.active_zone)
        self.assertEqual(
            {"op": "move_if_in_zone", "replacement_shield_v1": {
                "kind": "turn_controlled_graveyard_exile_return", "schema_version": 1,
            }},
            spell_prog.effects[0],
        )
        self.assertIn(COSMIC_INTERVENTION_CAPABILITY, spell_prog.capability_dependencies)
        self.assertTrue(bind_semantic_program_runtime(
            spell_prog, capability_registry=self.registry, profile="commander_review",
        )["strict"])

        # Oracle mutation fails closed.
        self.assertNotEqual(
            "exact",
            compile_oracle_card(
                replace(record, oracle_text=record.oracle_text.replace("permanent you control", "creature you control")),
                capability_registry=self.registry,
                capability_profile="commander_review",
            ).status,
        )

        # Non-spell type fails closed.
        self.assertIsNone(
            cosmic_intervention_spell_node(
                node_id="front:n1",
                line=record.oracle_text.splitlines()[0],
                material_line=record.oracle_text.splitlines()[0],
                span=ir.faces[0].nodes[0].span,
                type_line="Enchantment",
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
        )

        # Capability withdrawal fails closed.
        raw = read_capability_registry_document(REGISTRY_PATH)
        entry = next(row for row in raw["capabilities"] if row["id"] == COSMIC_INTERVENTION_CAPABILITY)
        entry["status"] = "blocked"
        entry["blockers"] = ["withdrawal check"]
        self.assertNotEqual(
            "exact",
            compile_oracle_card(
                record,
                capability_registry=CapabilityRegistry(raw),
                capability_profile="commander_review",
            ).status,
        )

    def test_cast_exiles_controlled_permanent_returns_at_end_step_and_spares_opponent(self):
        game = self.playing(71005001)
        cosmic = self.add(game.engine, "Cosmic Intervention", seat="A", zone="hand", ref="cosmic-1")
        own_perm = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-bear")
        opp_perm = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-bear")
        for card in (cosmic, own_perm, opp_perm):
            self.assert_closed(game, card)
        self.prepare(game, actor="A", active="A", mana={"W": 1, "C": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", cosmic)
        self.assertIsNone(self.resolve(game))
        # Destroy own permanent -> exiled instead of graveyard.
        game.engine.move_card(own_perm.object_id, "graveyard", reason="test_destroy", semantic_events=True)
        self.assertEqual("exile", game.state.cards[own_perm.object_id].zone)
        # Destroy opponent's permanent -> goes to graveyard normally.
        game.engine.move_card(opp_perm.object_id, "graveyard", reason="test_destroy", semantic_events=True)
        self.assertEqual("graveyard", game.state.cards[opp_perm.object_id].zone)
        self.checkpoint(game)
        # Advance to end step -> own permanent returns under owner's control.
        self.until(game, lambda s: s.state.phase == "ending" and s.state.step == "end_step")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[own_perm.object_id].zone)
        self.assertEqual("A", game.state.cards[own_perm.object_id].controller)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
