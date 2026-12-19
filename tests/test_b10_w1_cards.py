"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 1."""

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
from quorune.compiler.activated_mana_nodes import _compiled_activated_effect
from quorune.compiler.event_card_return_templates import source_death_land_exile_binding
from quorune.compiler.scheduled_player_triggers import scheduled_player_binding_spec as scheduled_player_binding
from quorune.deck import DeckDefinition, DeckEntry
from quorune.event_card_return import (
    DEATH_EXILE_ARRIVALS,
    apply_death_source_exile,
    death_land_exile_condition,
    death_land_exile_runtime_dependencies,
    death_source_exile_effect,
    is_standalone_death_source_exile_program,
    standalone_death_source_exile_node_capabilities,
)
from quorune.oracle_ir import _effect_template as effect_template, compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.destroy_subtype_toughness_life import (
    DestroySubtypeToughnessLife,
    destroy_subtype_toughness_dependencies,
    destroy_subtype_toughness_program_dependencies,
)
from quorune.rules.trigger_condition_values import _source_attachment_condition_actual
from quorune.semantic_runtime.executor import _destroy_permanent_with_result
from quorune.semantic_runtime.intents import DestroyPermanentIntent
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
WAVE1_CARDS = (
    "Darwin, Adaptive Mutant",
    "Cyclopean Mummy",
    "Curse of the Bloody Tome",
    "Death's Caress",
)


class Batch10Wave1Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w1.sqlite3"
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

    def _assert_exact_closed_bound(self, name: str):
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
        return ir, program

    def test_wave1_cards_compile_exact_and_bind_strictly(self):
        for name in WAVE1_CARDS:
            with self.subTest(card=name):
                self._assert_exact_closed_bound(name)

    def test_darwin_pronoun_normalization_guards_fail_closed(self):
        template, effects, schema, _ = _compiled_activated_effect(
            "He gains indestructible until end of turn.",
            card_name="Darwin, Adaptive Mutant",
            effect_template=effect_template,
            source_is_creature=True,
        )
        self.assertEqual("grant-self-indestructible-eot-v1", template)
        self.assertIsNone(schema)
        self.assertTrue(effects)

        # Non-creature sources must NOT normalize "He gains ..." to "This creature gains ..."
        nc_template, _, _, _ = _compiled_activated_effect(
            "He gains indestructible until end of turn.",
            card_name="Darwin, Adaptive Mutant",
            effect_template=effect_template,
            source_is_creature=False,
        )
        self.assertIsNone(nc_template)

        # Non-keyword sentences must NOT be rewritten
        bad_template, _, _, _ = _compiled_activated_effect(
            "He gains 3 life.",
            card_name="Darwin, Adaptive Mutant",
            effect_template=effect_template,
            source_is_creature=True,
        )
        self.assertIsNone(bad_template)

    def test_curse_of_the_bloody_tome_upkeep_binding_and_guards(self):
        spec = scheduled_player_binding(
            "At the beginning of enchanted player's upkeep, that player mills two cards."
        )
        self.assertIsNotNone(spec)
        self.assertEqual("enchanted_player_upkeep", spec.variant)
        self.assertEqual(
            {"all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "source_attached_player", "op": "eq", "value": "$context.player"},
            ]},
            spec.condition,
        )
        self.assertIn("attachment.reference.current_or_lki", spec.capabilities)
        self.assertIsNone(
            scheduled_player_binding("At the beginning of enchanted player's end step, that player mills two cards.")
        )
        self.assertIsNone(
            scheduled_player_binding("At the beginning of enchanted player's combat, that player mills two cards.")
        )

    def test_curse_of_the_bloody_tome_attachment_seat_and_replay(self):
        from quorune.milling import MillRequest, mill_cards

        game = self.session(20261001)
        engine = game.engine
        curse = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="CURSE")
        curse.attached_to = "player:B"
        engine.state.players["B"].attachments.append(curse.object_id)
        self.assertEqual(
            "B",
            _source_attachment_condition_actual(engine, "source_attached_player", {}, curse),
        )
        self.assertNotEqual(
            "A",
            _source_attachment_condition_actual(engine, "source_attached_player", {}, curse),
        )
        before_b = sum(1 for c in engine.state.cards.values() if c.owner == "B" and c.zone == "library")
        before_a = sum(1 for c in engine.state.cards.values() if c.owner == "A" and c.zone == "library")
        mill_cards(engine, MillRequest(actor="A", player="B", count=2, reason="curse-mill"))
        after_b = sum(1 for c in engine.state.cards.values() if c.owner == "B" and c.zone == "library")
        after_a = sum(1 for c in engine.state.cards.values() if c.owner == "A" and c.zone == "library")
        self.assertEqual(before_b - 2, after_b)
        self.assertEqual(before_a, after_a)
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))

    def test_cyclopean_mummy_standalone_death_exile_guards_fail_closed(self):
        spec = source_death_land_exile_binding("When this creature dies, exile it.", card_name="Cyclopean Mummy")
        self.assertIsNotNone(spec)
        self.assertEqual("source_death_exile", spec.variant)
        self.assertEqual(death_land_exile_condition(), spec.condition)
        self.assertEqual(
            ("card.exile.public_graveyard", "trigger.event.normalized_zone_change", "trigger.placement.apnap"),
            standalone_death_source_exile_node_capabilities((death_source_exile_effect(),), None),
        )
        self.assertEqual(
            (),
            standalone_death_source_exile_node_capabilities(
                (death_source_exile_effect(),),
                {"zones": ["graveyard"], "count": 1},
            ),
        )

        valid_program = SimpleNamespace(
            event="creature.dies",
            active_zone="battlefield",
            target_schema=None,
            effects=(death_source_exile_effect(),),
            handlers=(),
            cost_schema=None,
            event_condition=death_land_exile_condition(),
            capability_dependencies=("card.exile.public_graveyard", "trigger.event.normalized_zone_change", "trigger.placement.apnap"),
        )
        self.assertTrue(is_standalone_death_source_exile_program(valid_program))
        self.assertEqual(
            ("card.exile.public_graveyard", "trigger.event.normalized_zone_change", "trigger.placement.apnap"),
            death_land_exile_runtime_dependencies(valid_program),
        )
        for bad in (
            {"active_zone": "graveyard"},
            {"event": "permanent.enter"},
            {"target_schema": {"zones": ["graveyard"], "count": 1}},
            {"effects": (death_source_exile_effect(), death_source_exile_effect())},
            {"event_condition": None},
        ):
            with self.subTest(bad=bad):
                self.assertFalse(is_standalone_death_source_exile_program(SimpleNamespace(**{**valid_program.__dict__, **bad})))

    def test_cyclopean_mummy_runtime_exile_and_stale_arrival_replay(self):
        game = self.session(20261002)
        engine = game.engine
        mummy = self.add(engine, "Generic Bound Body", seat="A", zone="graveyard", ref="MUMMY")
        arrivals = ({
            "object_id": mummy.object_id,
            "reference": mummy.ref,
            "logical_object_id": mummy.logical_object_id,
            "zone": "graveyard",
        },)
        effect = {"op": "move_if_in_zone", "death_exile_version": 1, DEATH_EXILE_ARRIVALS: arrivals}
        apply_death_source_exile(engine, effect, actor="A", reason="cyclopean-mummy-death")
        self.assertEqual("exile", engine.state.cards[mummy.object_id].zone)

        # Stale arrival (zone mismatch after leaving graveyard) must be a no-op
        apply_death_source_exile(engine, effect, actor="A", reason="cyclopean-mummy-stale")
        self.assertEqual("exile", engine.state.cards[mummy.object_id].zone)
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))

    def test_deaths_caress_descriptor_and_program_guards_fail_closed(self):
        followup = DestroySubtypeToughnessLife(subtype="human")
        self.assertEqual("human", followup.subtype)
        self.assertEqual(followup, DestroySubtypeToughnessLife.from_dict(followup.to_dict()))
        schema = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}
        self.assertEqual(
            ("permanent.destroy.result_quantity", "permanent.destroy.effect", "life.change.effect", "target.revalidate_resolution"),
            destroy_subtype_toughness_dependencies(followup.effect(), schema),
        )
        # Negative toughness clamps to 0, non-Human gains 0 even when destroyed
        self.assertEqual((), followup.committed_result(matched=True, toughness=-2).effects)
        self.assertEqual((), followup.committed_result(matched=False, toughness=5).effects)
        # CR 608.2h: matched=True gains life even if indestructible prevented destruction
        self.assertEqual(5, sum(e["delta"] for e in followup.committed_result(matched=True, toughness=5).effects))

        for bad in (
            {"subtype": "NotASubtype"},
            {"subtype": "Human", "schema_version": 2},
            {"subtype": ""},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                DestroySubtypeToughnessLife(**bad)
        with self.assertRaises(ValueError):
            DestroySubtypeToughnessLife.from_dict({**followup.to_dict(), "extra": 1})
        with self.assertRaises(ValueError):
            destroy_subtype_toughness_dependencies(followup.effect(), {**schema, "exclude_source_incarnation": True})
        with self.assertRaises(ValueError):
            destroy_subtype_toughness_program_dependencies(SimpleNamespace(
                effects=(followup.effect(),), handlers=(), cost_schema=None, event_condition=None,
                event="permanent.enter.self", active_zone="battlefield", ability_id="trigger:front:n1",
                target_schema=schema,
            ))

    def test_deaths_caress_cr608_2h_human_indestructible_and_nonhuman_runtime(self):
        game = self.session(20261003)
        engine = game.engine
        start_life = engine.state.players["A"].life
        followup = DestroySubtypeToughnessLife(subtype="Human")

        # 1) Ordinary Human (2/4): destroyed AND caster gains 4 life
        human = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="HUMAN1")
        original_effective = engine._effective_card_data

        def patched_effective(card, *args, **kwargs):
            if card.object_id == human.object_id:
                return {**original_effective(card, *args, **kwargs), "type_line": "Creature — Human", "power": "2", "toughness": "4"}
            if card.object_id == ind_human.object_id:
                return {**original_effective(card, *args, **kwargs), "type_line": "Creature — Human Knight", "power": "3", "toughness": "5",
                        "keywords": ("Indestructible",)}
            if card.object_id == goblin.object_id:
                return {**original_effective(card, *args, **kwargs), "type_line": "Creature — Goblin", "power": "2", "toughness": "3"}
            return original_effective(card, *args, **kwargs)

        ind_human = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="HUMAN2")
        ind_human.counters["indestructible"] = 1
        goblin = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="GOBLIN1")
        engine._effective_card_data = patched_effective
        try:
            res1 = _destroy_permanent_with_result(
                engine, DestroyPermanentIntent(actor="A", object_ref="HUMAN1", reason="deaths-caress", followup=followup),
            )
            self.assertEqual("graveyard", engine.state.cards[human.object_id].zone)
            self.assertEqual(4, sum(e["delta"] for e in res1.effects))

            # 2) Indestructible Human (3/5): NOT destroyed, but CR 608.2h still grants 5 life
            res2 = _destroy_permanent_with_result(
                engine, DestroyPermanentIntent(actor="A", object_ref="HUMAN2", reason="deaths-caress", followup=followup),
            )
            self.assertEqual("battlefield", engine.state.cards[ind_human.object_id].zone)
            self.assertEqual(5, sum(e["delta"] for e in res2.effects))

            # 3) Non-Human Goblin (2/3): destroyed, grants 0 life
            res3 = _destroy_permanent_with_result(
                engine, DestroyPermanentIntent(actor="A", object_ref="GOBLIN1", reason="deaths-caress", followup=followup),
            )
            self.assertEqual("graveyard", engine.state.cards[goblin.object_id].zone)
            self.assertEqual((), res3.effects)
        finally:
            engine._effective_card_data = original_effective

        # Life stays untouched until followup effects are applied; verify direct state unaffected
        self.assertEqual(start_life, engine.state.players["A"].life)
        self.checkpoint(game)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(self.replay(game, load=True).state))


if __name__ == "__main__":
    unittest.main()
