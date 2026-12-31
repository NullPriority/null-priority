from __future__ import annotations

import unittest

from common import DB_PATH
from high_risk_interaction_support import (
    boundary_record,
    ALL_HIGH_RISK_BOUNDARY_PAIRS,
    BOUND_EFFECT_AND_REPLACEMENT_PAIRS,
    CONTINUOUS_AND_REPLACEMENT_PAIRS,
    DISCARD_ZONE_AND_MULTIPLE_DAMAGE_PAIR,
    ATTACHMENT_AND_CONTINUOUS_PAIRS,
    ATTACHED_CHARACTERISTIC_AND_DAMAGE_PREVENTION_PAIR,
    CAST_COST_MODIFIER_AND_DAMAGE_PREVENTION_PAIR,
    CONTINUOUS_LAYER_AND_REGENERATION_RESIDUAL_PAIR,
    DESTROY_DAMAGE_PREVENTION_PAIR,
    DESTROY_REGENERATION_PAIR,
    DYNAMIC_SELF_ENTRY_AND_REPLACEMENT_PAIRS,
    FIXED_CHARACTERISTIC_SET_AND_REGENERATION_PAIR,
    FIXED_ATTACHMENT_ACTION_AND_CONTINUOUS_PAIRS,
    FIXED_RESTRICTED_EQUIP_AND_CONTINUOUS_PAIRS,
    FIXED_SET_DAMAGE_AND_REGENERATION_PAIRS,
    FIXED_SET_DAMAGE_AND_REPLACEMENT_ORDERING_PAIRS,
    FIXED_QUERY_GRANT_AND_REPLACEMENT_PAIRS,
    FIXED_OWNER_ZONE_AND_CHOICE_PAIRS,
    FIXED_SELF_ENTRY_AND_REPLACEMENT_PAIRS,
    IMPULSE_ACCESS_AND_CHOICE_PAIRS,
    MADNESS_AND_CHOICE_PAIRS,
    PUBLIC_SET_AND_CHOICE_PAIRS,
    PUBLIC_OBJECT_MOVEMENT_RESIDUAL_PAIRS,
    REANIMATION_RESIDUAL_BOUNDARY_PAIRS,
    REGENERATION_PROHIBITION_AND_CONTINUOUS_PAIRS,
    REGENERATION_PROHIBITION_AND_REPLACEMENT_PAIRS,
    RESTRICTED_MANA_AND_REPLACEMENT_PAIRS,
    SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS,
    TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS,
    TOKEN_AND_DAMAGE_PREVENTION_PAIR,
    TEMPORARY_TARGET_AND_REPLACEMENT_PAIRS,
    TYPED_ATTACHMENT_AND_CONTINUOUS_PAIRS,
    ZONE_AND_CHOICE_PAIRS,
    assert_high_risk_boundary_pairs,
)
from quorune.carddb import CardDatabase
from native_database_fixture import native_database_teardown


class HighRiskInteractionAssuranceTests(unittest.TestCase):
    def test_current_original_material_siblings_fail_closed_at_normal_admission(self):
        import json
        from pathlib import Path
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        root = Path(__file__).resolve().parents[1]
        fixture = json.loads(
            (root / 'tests/fixtures/material-sibling-admission-cards.json')
            .read_text(encoding='utf-8')
        )
        declarations = json.loads(
            (root / 'platform/reusable-piece-interaction-evidence.json')
            .read_text(encoding='utf-8')
        )
        test_id = (
            'tests.test_high_risk_interaction_assurance.HighRiskInteractionAssuranceTests.'
            'test_current_original_material_siblings_fail_closed_at_normal_admission'
        )
        expected = {
            tuple(row['piece_ids']) for row in declarations['declarations']
            if row['test_id'] == test_id
        }
        self.assertTrue(expected)
        self.assertTrue(all(
            len(pair) == 2 and any(piece.startswith('residual.') for piece in pair)
            for pair in expected
        ))
        registry = load_default_capability_registry()
        semantics = SemanticRegistry()
        analyses = {}
        controls = fixture['accepted_control_ids']
        ids = sorted(set(fixture['admission_candidate_ids']) | set(controls.values()))
        for oid in ids:
            card = self.db.by_oracle_id(oid)
            ir = compile_oracle_card(
                card, capability_registry=registry, capability_profile='commander_review',
            )
            program = compile_best_available_card_program(
                self.db, card, semantic_registry=semantics,
                capability_registry=registry, capability_profile='commander_review',
            )
            row = analyze_card_unlocks(
                ir, program=program, program_error=None,
                capabilities=registry, profile='commander_review',
            )
            binding = bind_card_program_runtime(
                program, capability_registry=registry, profile='commander_review',
            )
            self.assertIsNone(row['hard_construction_failure'], card.name)
            analyses[oid] = (card, _observed_piece_ids(row), program, binding)
        for piece, oid in controls.items():
            card, observed, _program, binding = analyses[oid]
            with self.subTest(control=card.name, piece=piece):
                self.assertIn(piece, observed)
                self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
                self.assertTrue(binding['compatible_ready'], binding['blockers'])
        for pair in sorted(expected):
            represented = [piece for piece in pair if piece.startswith('capability.')]
            for piece in represented:
                self.assertIn(piece, controls)
            closure = registry.closure(
                [piece.removeprefix('capability.') for piece in represented],
                profile='commander_review',
            )
            self.assertTrue(closure.trusted, closure.blockers)
            witnesses = []
            for oid in fixture['admission_candidate_ids']:
                card, observed, program, binding = analyses[oid]
                if (
                    set(pair) <= observed and program.residuals
                    and not binding['strict_capability_ready']
                    and not binding['compatible_ready']
                    and 'trust_basis:unresolved' in binding['blockers']
                ):
                    witnesses.append(card.name)
            with self.subTest(pair=pair):
                self.assertTrue(
                    witnesses, f'No normally rejected original preserves both material pieces {pair}',
                )

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(DB_PATH)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_promoted_original_emblem_and_reanimation_have_normal_complete_admission(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        for name in ("Gideon, Ally of Zendikar", "Proclamation of Rebirth"):
            with self.subTest(name=name):
                record = self.db.lookup(name)
                self.assertIsNotNone(record)
                program = compile_best_available_card_program(
                    self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(
                    program, capability_registry=registry, profile="commander_review",
                )
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])

    def test_promoted_original_damage_and_chapter_compositions_have_normal_complete_admission(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        for name in (
            'Cunning Strike', 'Shadow Guildmage', 'The Shattered States Era // Nameless Conqueror',
            'Goblin Snowman', 'The Mending of Dominaria',
            "Azusa's Many Journeys // Likeness of the Seeker",
        ):
            with self.subTest(name=name):
                card = self.db.lookup(name)
                ir = compile_oracle_card(card, capability_registry=registry, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                program = compile_best_available_card_program(self.db, card, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile='commander_review')
                self.assertEqual('capability_closed', program.trust_closure['trust_basis'])
                binding = bind_card_program_runtime(program, capability_registry=registry, profile='commander_review')
                self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
                self.assertFalse(binding['blockers'])

    def test_promoted_original_replacements_have_normal_complete_admission(self):
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        cases = (
            (self.db.lookup("Ravenous Gigantotherium", fuzzy=False), {
                "capability.zone.entry.devour",
                "capability.damage.batch.announced_allocation",
                "capability.damage.creature_power.fixed_interaction",
            }),
            (self.db.lookup("Orcish Healer", fuzzy=False), {
                "capability.permanent.regeneration.fixed_effect",
                "capability.permanent.regeneration.self_activation",
                "capability.permanent.destroy.regeneration_prohibition",
            }),
            (self.db.lookup("Serra's Hymn", fuzzy=False), {
                "capability.counter.producer.fixed_effect",
                "capability.counter.producer.optional_fixed_event_trigger",
                "capability.damage.prevention.persistent_amount",
            }),
            (self.db.lookup("Vile Requiem", fuzzy=False), {
                "capability.counter.producer.fixed_effect",
                "capability.counter.producer.optional_fixed_event_trigger",
                "capability.permanent.destroy.fixed_set",
                "capability.permanent.destroy.regeneration_prohibition",
            }),
            (self.db.lookup("Kirtar's Wrath", fuzzy=False), {
                "capability.permanent.destroy.fixed_set",
                "capability.permanent.destroy.regeneration_prohibition",
                "capability.resolution.effect.public_source_self_replacement",
                "capability.resolution.effect.public_condition",
                "capability.token.creation.fixed_definition",
                "capability.combat.block.flying",
            }),
            (self.db.lookup("Winds of Qal Sisma", fuzzy=False), {
                "capability.damage.prevention.persistent_amount",
                "capability.condition.creature.fixed_numeric_exists",
                "capability.resolution.effect.public_source_self_replacement",
            }),
            (self.db.lookup("Alhammarret's Archive", fuzzy=False), {
                "capability.life.gain.replacement.static_multiplier",
                "capability.zone.draw.result_multiplier_after_first",
                "capability.zone.draw.result_generated_ordering",
            }),
            (self.db.lookup("Legacy Weapon", fuzzy=False), {
                "capability.permanent.exile.effect",
                "capability.zone.change.self_graveyard_owner_shuffle",
                "capability.zone.change.destination_replacement",
            }),
            (self.db.lookup("Dauthi Voidwalker", fuzzy=False), {
                "capability.zone.change.destination_replacement",
                "capability.zone.permission.opponent_void_counter_card_play",
            }),
            (self.db.lookup("Parallel Lives", fuzzy=False), {
                "capability.token.creation.quantity_replacement",
            }),
            (self.db.lookup("Sphinx's Insight", fuzzy=False), {
                "capability.zone.draw.library_to_hand",
                "capability.resolution.effect.fixed_public_self_replacement",
                "capability.resolution.effect.public_condition",
            }),
        )
        registry = load_default_capability_registry()
        profile = "commander_review"
        for record, pieces in cases:
            self.assertIsNotNone(record)
            with self.subTest(name=record.name):
                ir = compile_oracle_card(
                    record, capability_registry=registry, capability_profile=profile,
                )
                program = compile_best_available_card_program(
                    self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile=profile,
                )
                row = analyze_card_unlocks(
                    ir, program=program, program_error=None, capabilities=registry, profile=profile,
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual("capability_closed", program.trust_closure["trust_basis"])
                self.assertLessEqual(pieces, _observed_piece_ids(row))
                binding = bind_card_program_runtime(
                    program, capability_registry=registry, profile=profile,
                )
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertTrue(binding["compatible_ready"], binding)
                self.assertFalse(binding["blockers"])

    def test_original_caldera_devour_damage_closes_while_variable_entry_payment_remains_residual(self):
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        card = self.db.lookup('Caldera Hellion')
        ir = compile_oracle_card(card, capability_registry=registry, capability_profile='commander_review')
        program = compile_best_available_card_program(self.db, card, semantic_registry=SemanticRegistry(),
            capability_registry=registry, capability_profile='commander_review')
        row = analyze_card_unlocks(ir, program=program, program_error=None,
            capabilities=registry, profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        self.assertTrue({'capability.zone.entry.devour', 'capability.damage.batch.fixed_set'} <= _observed_piece_ids(row))
        self.assertTrue(bind_card_program_runtime(program, capability_registry=registry,
            profile='commander_review')['strict_capability_ready'])
        assert_high_risk_boundary_pairs(self, FIXED_SET_DAMAGE_AND_REPLACEMENT_ORDERING_PAIRS, database=self.db)

    def test_event_recipient_promotions_preserve_original_residual_admission_boundaries(self):
        from dataclasses import replace
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        for name in ('Securitron Squadron', 'Merfolk Windrobber',
                     'Stoneforge Masterwork', 'Madblind Mountain', 'Stella Lee, Wild Card'):
            with self.subTest(promoted=name):
                card = self.db.lookup(name)
                ir = compile_oracle_card(card, capability_registry=registry,
                                         capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                program = compile_best_available_card_program(
                    self.db, card, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile='commander_review',
                )
                binding = bind_card_program_runtime(
                    program, capability_registry=registry, profile='commander_review',
                )
                self.assertTrue(binding['strict_capability_ready'], binding)
                self.assertTrue(binding['compatible_ready'], binding)
                self.assertFalse(binding['blockers'])

        # A chosen-name activation condition is still outside the represented
        # public-state contract; the fixed graveyard count above is supported.
        original = self.db.lookup('Merfolk Windrobber')
        boundary = replace(
            original, oracle_id='00000000-0000-4000-8000-999999999901',
            name='Generic Event Mill Chosen Name Condition Boundary Fixture',
            oracle_text=original.oracle_text.replace(
                'an opponent has eight or more cards in their graveyard',
                'an opponent owns a card with the chosen name in their graveyard',
            ),
        )
        ir = compile_oracle_card(boundary, capability_registry=registry,
                                 capability_profile='commander_review')
        program = compile_best_available_card_program(
            self.db, boundary, semantic_registry=SemanticRegistry(),
            capability_registry=registry, capability_profile='commander_review',
        )
        row = analyze_card_unlocks(ir, program=program, program_error=None,
                                  capabilities=registry, profile='commander_review')
        self.assertLessEqual({
            'capability.zone.mill.event_recipient',
            'residual.target_or_choice.conditional-effect',
        }, _observed_piece_ids(row))
        self.assertTrue(ir.material_residuals)
        self.assertEqual('residual', row['card_program_status'])
        self.assertIsNone(row['hard_construction_failure'])
        binding = bind_card_program_runtime(
            program, capability_registry=registry, profile='commander_review',
        )
        self.assertFalse(binding['strict_capability_ready'])
        self.assertFalse(binding['compatible_ready'])
        self.assertIn('trust_basis:unresolved', binding['blockers'])

    def test_original_transform_carriers_retain_control_and_quantity_replacement_boundaries(self):
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        expected = {
            'control-saga-chapter-boundary': (
                'capability.continuous.control.fixed_resolution',
                'residual.card_form.ordinary-saga-chapter-event-binding',
                'residual.effect_clause.exact-typed-chapter-effect-body'),
            'The Legend of Kyoshi // Avatar Kyoshi': (
                'capability.mana.production.public_quantity',
                'residual.card_form.ordinary-saga-chapter-event-binding',
                'residual.effect_clause.exact-typed-chapter-effect-body'),
            'control-replacement-boundary': (
                'capability.continuous.control.fixed_resolution',
                'residual.replacement.replacement-applicability',
                'residual.replacement.self-replacement-and-prevention-ordering'),
            'quantity-mana-replacement-boundary': (
                'capability.mana.production.public_quantity',
                'residual.replacement.replacement-applicability',
                'residual.replacement.self-replacement-and-prevention-ordering'),
        }
        registry = load_default_capability_registry()
        for name, pieces in expected.items():
            with self.subTest(name=name):
                card = boundary_record(self.db, name)
                ir = compile_oracle_card(card, capability_registry=registry,
                                         capability_profile='commander_review')
                program = compile_best_available_card_program(
                    self.db, card, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile='commander_review',
                )
                row = analyze_card_unlocks(ir, program=program, program_error=None,
                                          capabilities=registry, profile='commander_review')
                self.assertLessEqual(set(pieces), _observed_piece_ids(row))
                self.assertTrue(ir.material_residuals)
                self.assertEqual('residual', row['card_program_status'])
                self.assertIsNone(row['hard_construction_failure'])
                binding = bind_card_program_runtime(
                    program, capability_registry=registry, profile='commander_review',
                )
                self.assertFalse(binding['strict_capability_ready'])
                self.assertFalse(binding['compatible_ready'])
                self.assertIn('trust_basis:unresolved', binding['blockers'])

    def test_original_regeneration_and_source_move_residual_siblings_reject_whole_runtime_admission(self):
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        registry=load_default_capability_registry()
        expected={
            'greatest-power-regeneration-boundary':(
                            'capability.permanent.regeneration.fixed_effect',
                            'capability.permanent.regeneration.self_activation',
                            'residual.replacement.regeneration'),
            'Grim Reminder':('capability.zone.self_move.activated',
                             'residual.target_or_choice.target-predicate'),
            'source-move-variable-damage-boundary':('capability.zone.single_owner_move.fixed_destination',
                                'residual.target_or_choice.multiple-damage-recipients'),
        }
        for name,pieces in expected.items():
            with self.subTest(name=name):
                card=boundary_record(self.db,name)
                ir=compile_oracle_card(card,capability_registry=registry,capability_profile='commander_review')
                program=compile_best_available_card_program(self.db,card,semantic_registry=SemanticRegistry(),
                    capability_registry=registry,capability_profile='commander_review')
                unlock=analyze_card_unlocks(ir,program=program,program_error=None,
                    capabilities=registry,profile='commander_review')
                observed=_observed_piece_ids(unlock)
                self.assertTrue(set(pieces)<=observed,(name,pieces,observed))
                self.assertTrue(ir.material_residuals)
                binding=bind_card_program_runtime(program,capability_registry=registry,profile='commander_review')
                self.assertFalse(binding['strict_capability_ready'])
                self.assertTrue(binding['blockers'])

    def test_original_batched_scope_expansions_keep_unrepresented_compositions_untrusted(self):
        from dataclasses import replace
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        expected={
            'Assimilation Aegis':('capability.attachment.equip.fixed_mana',
                'capability.zone.exile_until_source_departure.fixed','capability.zone.linked_exile_return.fixed'),
            'Tibalt, the Fiend-Blooded':('capability.zone.discard.fixed_random',
                'residual.target_or_choice.target-predicate'),
            "Aang's Iceberg":('capability.zone.exile_until_source_departure.fixed',
                'capability.zone.linked_exile_return.fixed','residual.target_or_choice.conditional-effect'),
            'Gelatinous Cube':('capability.zone.exile_until_source_departure.fixed',
                'residual.target_or_choice.target-predicate'),
        }
        registry = load_default_capability_registry()

        def inspect(card):
            ir = compile_oracle_card(card, capability_registry=registry, capability_profile='commander_review')
            program = compile_best_available_card_program(
                self.db, card, semantic_registry=SemanticRegistry(),
                capability_registry=registry, capability_profile='commander_review',
            )
            row = analyze_card_unlocks(
                ir, program=program, program_error=None, capabilities=registry, profile='commander_review',
            )
            binding = bind_card_program_runtime(program, capability_registry=registry, profile='commander_review')
            return ir, row, binding

        for name, pieces in expected.items():
            with self.subTest(name=name):
                ir, row, binding = inspect(self.db.lookup(name))
                self.assertLessEqual(set(pieces), _observed_piece_ids(row))
                self.assertTrue(ir.material_residuals)
                self.assertIsNone(row['hard_construction_failure'])
                self.assertFalse(binding['strict_capability_ready'])
                self.assertFalse(binding['compatible_ready'])
                self.assertIn('trust_basis:unresolved', binding['blockers'])

        ring = self.db.lookup("Bilbo's Ring")
        with self.subTest(name=ring.name, form='printed'):
            ir, row, binding = inspect(ring)
            self.assertEqual('exact', ir.status)
            self.assertLessEqual({
                'capability.attachment.equip.fixed_restricted',
                'capability.continuous.characteristics.fixed_public_state',
                'capability.trigger.event.normalized_public_action',
            }, _observed_piece_ids(row))
            self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
            self.assertEqual('capability_closed', binding['trust_basis'])

        with self.subTest(name=ring.name, form='mixed attack and block trigger'):
            source = ring.oracle_text.replace('attacks alone,', 'attacks alone or blocks,')
            self.assertNotEqual(ring.oracle_text, source)
            ir, row, binding = inspect(replace(ring, oracle_text=source))
            self.assertTrue(ir.material_residuals)
            self.assertIsNone(row['hard_construction_failure'])
            self.assertFalse(binding['strict_capability_ready'])
            self.assertFalse(binding['compatible_ready'])
            self.assertIn('trust_basis:unresolved', binding['blockers'])

    def test_original_new_untap_public_set_and_copy_siblings_reject_runtime_admission(self):
        from dataclasses import replace
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        azusa_name = "Azusa's Many Journeys // Likeness of the Seeker"
        exact_public_set = 'Valki, God of Lies // Tibalt, Cosmic Impostor'
        expected = {
            azusa_name: (
                'capability.permanent.untap.fixed_land_choice',
                'residual.card_form.ordinary-saga-chapter-event-binding',
                'residual.effect_clause.exact-typed-chapter-effect-body'),
            exact_public_set: (
                'capability.target.permanent.characteristic_predicate',
                'capability.zone.move.fixed_public_set'),
            'Ob Nixilis, the Adversary': (
                'capability.zone.draw.library_to_hand',
                'residual.copy_or_face.granted-instances-permanent-variable-copy-exceptions-and-mixed-consuming-costs'),
            'land-untap-replacement-boundary': (
                'capability.permanent.untap.fixed_land_choice',
                'residual.replacement.replacement-applicability',
                'residual.replacement.self-replacement-and-prevention-ordering'),
        }
        registry = load_default_capability_registry()
        for name, pieces in expected.items():
            with self.subTest(name=name):
                card = boundary_record(self.db, name)
                if name == azusa_name:
                    # Vary only the terminal chapter's return controller.
                    front, back = card.faces
                    original = 'under your control'
                    variant = "under its owner's control"
                    self.assertIn(original, front['oracle_text'])
                    card = replace(
                        card, oracle_text=card.oracle_text.replace(original, variant),
                        faces=({**front, 'oracle_text': front['oracle_text'].replace(original, variant)}, back),
                    )
                ir = compile_oracle_card(card, capability_registry=registry, capability_profile='commander_review')
                program = compile_best_available_card_program(self.db, card, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile='commander_review')
                row = analyze_card_unlocks(ir, program=program, program_error=None,
                    capabilities=registry, profile='commander_review')
                self.assertLessEqual(set(pieces), _observed_piece_ids(row))
                self.assertIsNone(row['hard_construction_failure'])
                binding = bind_card_program_runtime(program, capability_registry=registry, profile='commander_review')
                if name == exact_public_set:
                    self.assertEqual('exact', ir.status, ir.material_residuals)
                    self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
                    self.assertEqual('capability_closed', binding['trust_basis'])
                    continue
                self.assertTrue(ir.material_residuals)
                self.assertFalse(binding['strict_capability_ready'])
                self.assertFalse(binding['compatible_ready'])
                self.assertIn('trust_basis:unresolved', binding['blockers'])
        control = compile_best_available_card_program(self.db, self.db.lookup('Divination'),
            semantic_registry=SemanticRegistry(), capability_registry=registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(control, capability_registry=registry,
            profile='commander_review')['strict_capability_ready'])

    def test_promoted_permanent_union_and_filtered_prevention_originals_are_closed(self):
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        registry=load_default_capability_registry()
        for name,pieces in (
            ('Perilous Snare',{'capability.zone.exile_until_source_departure.fixed',
                'capability.target.permanent.characteristic_predicate'}),
            ('Shieldmage Elder',{'capability.activation.selected_tap.fixed',
                'capability.damage.prevention.persistent_amount'}),
        ):
            with self.subTest(name=name):
                card=self.db.lookup(name)
                ir=compile_oracle_card(card,capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                program=compile_best_available_card_program(self.db,card,semantic_registry=SemanticRegistry(),
                    capability_registry=registry,capability_profile='commander_review')
                row=analyze_card_unlocks(ir,program=program,program_error=None,
                    capabilities=registry,profile='commander_review')
                self.assertLessEqual(pieces,_observed_piece_ids(row))
                self.assertIsNone(row['hard_construction_failure'])
                self.assertTrue(bind_card_program_runtime(program,capability_registry=registry,
                    profile='commander_review')['strict_capability_ready'])

    def test_named_source_promotions_keep_replacement_and_prevention_siblings_fail_closed(self):
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry
        registry = load_default_capability_registry()
        expected = {
            "Zabaz, the Glimmerwasp": (
                "capability.continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                "residual.replacement.replacement-applicability",
                "residual.replacement.self-replacement-and-prevention-ordering",
            ),
            "Nemata, Primeval Warden": (
                "capability.zone.change.destination_replacement",
                "capability.zone.change.qualified_exile_token_trigger",
            ),
            "Kytheon, Hero of Akros // Gideon, Battle-Forged": (
                "capability.permanent.indestructible.ordinary",
                "capability.damage.prevention.persistent_amount",
                "residual.reference_binding.linked-result-reference",
                "residual.mechanic_dependency.tap-and-untap",
            ),
            "indestructible-dynamic-prevention-boundary": (
                "capability.permanent.indestructible.ordinary",
                "residual.replacement.damage-prevention",
            ),
        }
        for name, pieces in expected.items():
            with self.subTest(name=name):
                record = boundary_record(self.db, name)
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                program = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(), capability_registry=registry, capability_profile="commander_review")
                row = analyze_card_unlocks(ir, program=program, program_error=None, capabilities=registry, profile="commander_review")
                self.assertLessEqual(set(pieces), _observed_piece_ids(row))
                if "residual.reference_binding.linked-result-reference" in pieces:
                    self.assertTrue(any(
                        residual.kind == 'dependency_contract' and residual.text.endswith('Untap that creature.')
                        for residual in ir.material_residuals
                    ))
                self.assertIsNone(row["hard_construction_failure"])
                binding = bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")
                if name == "Nemata, Primeval Warden":
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                    continue
                self.assertEqual("residual", row["card_program_status"])
                self.assertFalse(binding["strict_capability_ready"])
                self.assertFalse(binding["compatible_ready"])
                self.assertIn("trust_basis:unresolved", binding["blockers"])

    def test_intrinsic_mana_unrepresented_replacement_sibling_rejects_whole_runtime_admission(self):
        from high_risk_interaction_support import _record, _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry
        from quorune.oracle_ir import compile_oracle_card
        from common import load_assets

        db, _, _ = load_assets()
        try:
            record = _record('intrinsic-mana-replacement-boundary')
            registry = load_default_capability_registry()
            ir = compile_oracle_card(record, capability_registry=registry, capability_profile='commander_review')
            program = compile_best_available_card_program(db, record, semantic_registry=SemanticRegistry(), capability_registry=registry, capability_profile='commander_review')
            row = analyze_card_unlocks(ir, program=program, program_error=None, capabilities=registry, profile='commander_review')
            self.assertLessEqual(
                {'capability.mana.intrinsic.basic_land_type', 'residual.replacement.replacement-applicability', 'residual.replacement.self-replacement-and-prevention-ordering'},
                _observed_piece_ids(row),
            )
            self.assertEqual('residual', row['card_program_status'])
            self.assertIsNone(row['hard_construction_failure'])
            binding = bind_card_program_runtime(program, capability_registry=registry, profile='commander_review')
            self.assertFalse(binding['strict_capability_ready'])
            self.assertFalse(binding['compatible_ready'])
            self.assertIn('trust_basis:unresolved', binding['blockers'])
        finally:
            db.close()

    def test_all_declared_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            ALL_HIGH_RISK_BOUNDARY_PAIRS,
            database=self.db,
        )

    def test_public_condition_promotion_keeps_chosen_condition_boundaries(self):
        assert_high_risk_boundary_pairs(
            self,
            (
                ("capability.zone.change.destination_replacement", "residual.target_or_choice.conditional-effect"),
                ("capability.zone.discard.typed_cause", "residual.target_or_choice.conditional-effect"),
            ),
            database=self.db,
        )

    def test_blink_promotion_preserves_unsupported_predicate_boundaries(self):
        assert_high_risk_boundary_pairs(
            self,
            (MADNESS_AND_CHOICE_PAIRS[4], ZONE_AND_CHOICE_PAIRS[5]),
            database=self.db,
        )

    def test_promoted_blink_madness_and_draw_programs_are_capability_ready(self):
        from dataclasses import replace
        from high_risk_interaction_support import _record
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        for key in ("madness-target-predicate", "blink-draw-target-predicate"):
            with self.subTest(key=key):
                record = _record(key)
                record = replace(
                    record,
                    oracle_text=record.oracle_text.replace(
                        "with the chosen name", "you control"
                    ),
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                self.assertFalse(ir.material_residuals)
                program = compile_best_available_card_program(
                    self.db,
                    record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(
                    program,
                    capability_registry=registry,
                    profile="commander_review",
                )
                self.assertTrue(binding["strict_capability_ready"])
                self.assertTrue(binding["compatible_ready"])
                self.assertFalse(binding["blockers"])

    def test_cost_modifier_with_residual_prevention_fails_closed(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            (CAST_COST_MODIFIER_AND_DAMAGE_PREVENTION_PAIR,),
            database=self.db,
        )

    def test_continuous_prevention_result_link_remains_a_residual_pair(self):
        assert_high_risk_boundary_pairs(
            self, (CONTINUOUS_AND_REPLACEMENT_PAIRS[4],), database=self.db,
        )

    def test_restricted_mana_replacement_residual_pairs_fail_closed(
        self,
    ) -> None:
        self.assertEqual(2, len(RESTRICTED_MANA_AND_REPLACEMENT_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            RESTRICTED_MANA_AND_REPLACEMENT_PAIRS,
            database=self.db,
        )

    def test_temporary_target_replacement_residual_pairs_fail_closed(self):
        self.assertEqual(2, len(TEMPORARY_TARGET_AND_REPLACEMENT_PAIRS))
        assert_high_risk_boundary_pairs(
            self, TEMPORARY_TARGET_AND_REPLACEMENT_PAIRS, database=self.db,
        )

    def test_bound_effect_replacement_residual_pairs_fail_closed(self):
        self.assertEqual(2, len(BOUND_EFFECT_AND_REPLACEMENT_PAIRS))
        assert_high_risk_boundary_pairs(
            self, BOUND_EFFECT_AND_REPLACEMENT_PAIRS, database=self.db,
        )

    def test_discard_zone_with_multiple_damage_recipients_fails_closed(self):
        assert_high_risk_boundary_pairs(
            self, (DISCARD_ZONE_AND_MULTIPLE_DAMAGE_PAIR,), database=self.db,
        )

    def test_dynamic_self_entry_replacement_residual_pairs_fail_closed(
        self,
    ) -> None:
        self.assertEqual(2, len(DYNAMIC_SELF_ENTRY_AND_REPLACEMENT_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            DYNAMIC_SELF_ENTRY_AND_REPLACEMENT_PAIRS,
            database=self.db,
        )

    def test_saga_chapter_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(22, len(SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            SAGA_CHAPTER_HIGH_RISK_BOUNDARY_PAIRS,
            database=self.db,
        )

    def test_destination_replacement_multiple_targets_pair_fails_closed(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            (
                (
                    "capability.zone.change.destination_replacement",
                    "residual.target_or_choice.multiple-targets",
                ),
            ),
            database=self.db,
        )

    def test_fixed_owner_zone_residual_choice_pairs_fail_closed(self) -> None:
        self.assertEqual(2, len(FIXED_OWNER_ZONE_AND_CHOICE_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            FIXED_OWNER_ZONE_AND_CHOICE_PAIRS,
            database=self.db,
        )

    def test_madness_residual_choice_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(5, len(MADNESS_AND_CHOICE_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            MADNESS_AND_CHOICE_PAIRS,
            database=self.db,
        )

    def test_fixed_self_entry_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(3, len(FIXED_SELF_ENTRY_AND_REPLACEMENT_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            FIXED_SELF_ENTRY_AND_REPLACEMENT_PAIRS,
            database=self.db,
        )

    def test_query_grant_with_unresolved_entry_replacement_fails_closed(
        self,
    ) -> None:
        self.assertEqual(2, len(FIXED_QUERY_GRANT_AND_REPLACEMENT_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            FIXED_QUERY_GRANT_AND_REPLACEMENT_PAIRS,
            database=self.db,
        )

    def test_attached_characteristic_with_residual_damage_prevention_fails_closed(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            (ATTACHED_CHARACTERISTIC_AND_DAMAGE_PREVENTION_PAIR,),
            database=self.db,
        )

    def test_fixed_characteristic_set_with_regeneration_residual_fails_closed(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            (FIXED_CHARACTERISTIC_SET_AND_REGENERATION_PAIR,),
            database=self.db,
        )

    def test_public_set_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(2, len(PUBLIC_SET_AND_CHOICE_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            PUBLIC_SET_AND_CHOICE_PAIRS,
            database=self.db,
        )

    def test_typed_enchant_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(6, len(TYPED_ATTACHMENT_AND_CONTINUOUS_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            TYPED_ATTACHMENT_AND_CONTINUOUS_PAIRS,
            database=self.db,
        )

    def test_simple_enchant_declaration_residual_pairs_fail_closed(
        self,
    ) -> None:
        pairs = ATTACHMENT_AND_CONTINUOUS_PAIRS[3:6]
        self.assertEqual(3, len(pairs))
        assert_high_risk_boundary_pairs(
            self,
            pairs,
            database=self.db,
        )

    def test_fixed_attachment_action_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        pairs = (
            *FIXED_ATTACHMENT_ACTION_AND_CONTINUOUS_PAIRS,
            *FIXED_RESTRICTED_EQUIP_AND_CONTINUOUS_PAIRS,
        )
        self.assertEqual(7, len(pairs))
        assert_high_risk_boundary_pairs(
            self,
            pairs,
            database=self.db,
        )

    def test_tap_state_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(7, len(TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            TAP_STATE_HIGH_RISK_BOUNDARY_PAIRS,
            database=self.db,
        )

    def test_compiled_destruction_with_unresolved_damage_prevention_fails_closed(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            (DESTROY_DAMAGE_PREVENTION_PAIR,),
            database=self.db,
        )

    def test_fixed_token_with_damage_prevention_residual_fails_closed_at_runtime_boundary(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            (TOKEN_AND_DAMAGE_PREVENTION_PAIR,),
            database=self.db,
        )

    def test_public_object_movement_residual_pairs_fail_closed(self) -> None:
        self.assertEqual(2, len(PUBLIC_OBJECT_MOVEMENT_RESIDUAL_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            PUBLIC_OBJECT_MOVEMENT_RESIDUAL_PAIRS,
            database=self.db,
        )

    def test_impulse_access_residual_choice_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(3, len(IMPULSE_ACCESS_AND_CHOICE_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            IMPULSE_ACCESS_AND_CHOICE_PAIRS,
            database=self.db,
        )

    def test_reanimation_residual_carriers_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(4, len(REANIMATION_RESIDUAL_BOUNDARY_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            REANIMATION_RESIDUAL_BOUNDARY_PAIRS,
            database=self.db,
        )

    def test_compiled_destruction_with_regeneration_residual_fails_closed(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            (DESTROY_REGENERATION_PAIR,),
            database=self.db,
        )

    def test_regeneration_prohibition_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(
            2,
            len(REGENERATION_PROHIBITION_AND_REPLACEMENT_PAIRS),
        )
        assert_high_risk_boundary_pairs(
            self,
            REGENERATION_PROHIBITION_AND_REPLACEMENT_PAIRS,
            database=self.db,
        )

    def test_regeneration_prohibition_continuous_residual_pairs_fail_closed_at_runtime_boundary(
        self,
    ) -> None:
        self.assertEqual(
            1,
            len(REGENERATION_PROHIBITION_AND_CONTINUOUS_PAIRS),
        )
        assert_high_risk_boundary_pairs(
            self,
            REGENERATION_PROHIBITION_AND_CONTINUOUS_PAIRS,
            database=self.db,
        )

    def test_continuous_layer_regeneration_residual_pair_fails_closed_at_runtime_boundary(
        self,
    ) -> None:
        assert_high_risk_boundary_pairs(
            self,
            (CONTINUOUS_LAYER_AND_REGENERATION_RESIDUAL_PAIR,),
            database=self.db,
        )

    def test_fixed_set_damage_with_regeneration_residual_fails_closed(
        self,
    ) -> None:
        self.assertEqual(4, len(FIXED_SET_DAMAGE_AND_REGENERATION_PAIRS))
        assert_high_risk_boundary_pairs(
            self,
            FIXED_SET_DAMAGE_AND_REGENERATION_PAIRS,
            database=self.db,
        )

    def test_fixed_set_damage_with_entry_replacement_residuals_fails_closed(
        self,
    ) -> None:
        self.assertEqual(
            2,
            len(FIXED_SET_DAMAGE_AND_REPLACEMENT_ORDERING_PAIRS),
        )
        assert_high_risk_boundary_pairs(
            self,
            FIXED_SET_DAMAGE_AND_REPLACEMENT_ORDERING_PAIRS,
            database=self.db,
        )


class CountedSearchSagaCarrierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixture = directory / "empty.json"
        fixture.write_text(
            '{"schema_version": 1, "cards": [], "rulings": []}', encoding="utf-8",
        )
        path = directory / "empty-rulings.sqlite3"
        build_fixture_database((fixture,), path)
        cls.db = CardDatabase(path)

    tearDownClass = native_database_teardown()

    def test_counted_search_promotion_preserves_saga_reanimation_boundary(self):
        from dataclasses import replace
        from high_risk_interaction_support import _record
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        boundary = _record("reanimation-saga-boundary")
        promoted = replace(
            boundary,
            oracle_text=boundary.oracle_text.replace(
                "a card with the same name as that card", "a card",
            ),
        )
        ir = compile_oracle_card(
            promoted, capability_registry=registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program = compile_best_available_card_program(
            self.db, promoted, semantic_registry=SemanticRegistry(),
            capability_registry=registry, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(
            program, capability_registry=registry, profile="commander_review",
        )
        self.assertTrue(binding["strict_capability_ready"], binding)
        self.assertTrue(binding["compatible_ready"], binding)
        assert_high_risk_boundary_pairs(
            self, (REANIMATION_RESIDUAL_BOUNDARY_PAIRS[0],), database=self.db,
        )


class HighRiskPromotionSentinelTests(unittest.TestCase):
    """Run the current boundary contracts before an expensive corpus census."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from scripts.build_test_database import build_fixture_database, compact_ci_fixture_paths
        from scripts.compact_ci_dependencies import index_fixture_ownership, read_card_fixture
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'interaction-promotions.sqlite3'
        fixtures = Path(__file__).resolve().parents[1] / 'tests/fixtures'
        # Some admission candidates and controls are owned by other fixture sets.
        # Reuse their canonical records instead of copying printed cards here.
        root = fixtures.parents[1]
        cohort = read_card_fixture(fixtures / 'material-sibling-admission-cards.json')
        ids = set(cohort['admission_candidate_ids']) | set(cohort['accepted_control_ids'].values())
        owners = index_fixture_ownership(compact_ci_fixture_paths(), root=root)['owners_by_oracle']
        cohort_paths = sorted({root / owners[oid][0] for oid in ids})
        build_fixture_database(
            [
                fixtures / 'interaction-promotion-sentinel-cards.json',
                fixtures / 'activated-and-triggered-ability-cards.json',
                fixtures / 'precons-wave5-kirtar-cards.json',
                *cohort_paths,
                fixtures / 'untargeted-untap-cards.json',
                fixtures / 'combat-prevention-source-scopes-cards.json',
                fixtures / 'draw-step-exempt-multiplier-cards.json',
                fixtures / 'graveyard-salvage-cards.json',
                fixtures / 'public-condition-combat-prevention-replacement-cards.json',
                fixtures / 'self-graveyard-reveal-and-owner-shuffle-cards.json',
                fixtures / 'void-counter-play-cards.json',
                fixtures / 'fixed-main-phase-addendum-results-cards.json',
                fixtures / 'fixed-basic-land-token-cards.json',
            ],
            path,
        )
        cls.db = CardDatabase(path)

    tearDownClass = native_database_teardown()

    def test_current_residual_boundaries_and_promoted_original_admission(self):
        HighRiskInteractionAssuranceTests.test_current_original_material_siblings_fail_closed_at_normal_admission(self)
        HighRiskInteractionAssuranceTests.test_all_declared_residual_pairs_fail_closed_at_runtime_boundary(self)
        HighRiskInteractionAssuranceTests.test_original_transform_carriers_retain_control_and_quantity_replacement_boundaries(self)
        HighRiskInteractionAssuranceTests.test_original_regeneration_and_source_move_residual_siblings_reject_whole_runtime_admission(self)
        HighRiskInteractionAssuranceTests.test_promoted_original_damage_and_chapter_compositions_have_normal_complete_admission(self)
        HighRiskInteractionAssuranceTests.test_promoted_original_replacements_have_normal_complete_admission(self)


if __name__ == "__main__":
    unittest.main()
