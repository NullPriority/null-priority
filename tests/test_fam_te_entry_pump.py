"""Focused compiler, guard, behavioral, and replay tests for fam_trigger_effect Cluster 1 (Primal Forcemage, Ambuscade Shaman, Ardoz, Cobbler of War)."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.objects_stack_and_tokens import apply_effect
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.entry_and_death_characteristics import (
    CREATURE_ENTRY_PUMP_MECHANIC,
    creature_entry_pump_effect,
    creature_entry_pump_node_capabilities,
    creature_entry_pump_runtime_dependencies,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
NEW_CARDS = ("Primal Forcemage", "Ambuscade Shaman", "Ardoz, Cobbler of War")
EXISTING_CARDS = ("Ogre Battledriver",)


class FamTriggerEffectEntryPumpTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-te-entry-pump.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def test_famte_entry_pump_cards_compile_exact_and_bind_strictly(self):
        for name in (*NEW_CARDS, *EXISTING_CARDS):
            with self.subTest(card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                self.assertEqual((), ir.material_residuals, name)
                program = compile_best_available_card_program(
                    self.pinned_db, record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name)
                self.assertEqual([], program.trust_closure.get("blockers"), name)
                bound = bind_card_program_runtime(
                    program, capability_registry=self.registry, profile="commander_review",
                )
                self.assertEqual([], bound.get("blockers"), name)

    def test_famte_entry_pump_guards_fail_closed(self):
        # Zero/zero stats or negative bonuses must reject.
        for bad_p, bad_t in ((0, 0), (-1, 1), (1, -1)):
            with self.assertRaises(ValueError):
                creature_entry_pump_effect(bad_p, toughness=bad_t, haste=False)
        # Non-haste variant must not pull haste capabilities.
        caps_no_haste = creature_entry_pump_node_capabilities(
            effects=(creature_entry_pump_effect(3, toughness=3, haste=False),),
            target_schema=None,
            mechanic_ids=(CREATURE_ENTRY_PUMP_MECHANIC,),
        )
        self.assertTrue(bool(caps_no_haste))
        self.assertNotIn("combat.attack.haste", caps_no_haste)
        # Unsupported keyword must reject.
        bad_kw = {**creature_entry_pump_effect(2, toughness=2, haste=False), "keywords": ["Flying"]}
        self.assertEqual((), creature_entry_pump_node_capabilities(
            effects=(bad_kw,), target_schema=None, mechanic_ids=(CREATURE_ENTRY_PUMP_MECHANIC,),
        ))
        # Wrong event/condition pairing must reject.
        bad_prog = SimpleNamespace(
            effects=(creature_entry_pump_effect(2, toughness=2, haste=False),),
            target_schema=None,
            coverage=(CREATURE_ENTRY_PUMP_MECHANIC,),
            capability_dependencies=caps_no_haste,
            event="step.begin",
            active_zone="battlefield",
            event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
            handlers=(),
            cost_schema=None,
        )
        with self.assertRaises(ValueError):
            creature_entry_pump_runtime_dependencies(bad_prog)

    def test_famte_entry_pump_applies_stats_only_without_haste_and_replays(self):
        game = self.session(20261501)
        engine = game.engine
        lord = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="LORD")
        entrant = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="ENT")
        other = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="OPP")
        base_p = int(engine._effective_card_data(entrant)["power"])
        base_t = int(engine._effective_card_data(entrant)["toughness"])

        effect = creature_entry_pump_effect(3, toughness=3, haste=False)
        item = StackItem(
            stack_id="stack-pf", ref="STACK-PF", kind="triggered_ability", controller="A",
            label="Primal Forcemage", source_object_id=lord.object_id,
            context={"event": "creature.enter", "currently_resolving": True},
        )
        engine.state.stack.append(item)
        apply_effect(
            engine,
            {
                **effect,
                "card": entrant.ref,
                "_runtime_source": ResolutionEffectSource(
                    stack_ref=item.ref, object_id=lord.object_id,
                    logical_object_id=lord.logical_object_id, card_ref=lord.ref,
                ).to_dict(),
            },
            actor="A",
            operation="apply_source_characteristics_until_end_of_turn",
            reason="Primal Forcemage",
        )
        engine.state.stack.remove(item)

        ent_data = engine._effective_card_data(entrant)
        self.assertEqual(base_p + 3, int(ent_data["power"]))
        self.assertEqual(base_t + 3, int(ent_data["toughness"]))
        self.assertNotIn("Haste", ent_data["keywords"])
        self.assertEqual(base_p, int(engine._effective_card_data(other)["power"]))

        self.checkpoint(game)
        self.assertEqual(
            authoritative_state_hash(engine.state),
            authoritative_state_hash(self.replay(game, load=True).state),
        )


if __name__ == "__main__":
    unittest.main()
