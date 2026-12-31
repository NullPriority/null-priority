"""CR707.10: copied stack objects retain their source and paid choices."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
from copy import deepcopy
from types import SimpleNamespace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup, native_database_teardown
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
import test_target_recipient_results as recipients

from quorune.stack_spell_copy_model import FixedStackSpellCopySpec, FixedQualifiedStackCopySpec, qualified_stack_copy_specs
from quorune.compiler.fixed_stack_spell_copy import fixed_stack_spell_copy_template
from quorune.rules.stack_spell_copy_shapes import fixed_stack_spell_copy_node_capabilities
from quorune.ability_source_information import ability_source_filter_dependencies, ABILITY_SOURCE_INFORMATION_CAPABILITY
from quorune.model import StackItem
from quorune.target_predicates import target_predicate_matches
from quorune.targets import target_plan

NAMES = ['Lithoform Engine', 'Strionic Resonator', "Tawnos, Urza's Apprentice", 'Abstruse Archaic']
FIXTURES = [
    ROOT / "tests/fixtures/fixed-qualified-stack-copy-cards.json",
    ROOT / "tests/fixtures/scryfall-exact-lists.json",
]


class QualifiedStackCopyModelTests(unittest.TestCase):
    def test_closed_copy_kinds_preserve_old_spell_wire_and_every_target_policy(self):
        old = FixedStackSpellCopySpec(True)
        self.assertEqual({'schema_version': 1, 'controlled_only': True}, old.to_dict())
        self.assertEqual(old, FixedStackSpellCopySpec.from_dict(old.to_dict()))
        for spec in qualified_stack_copy_specs():
            self.assertEqual(spec, FixedQualifiedStackCopySpec.from_dict(spec.to_dict()))
            self.assertEqual(None if spec.schema_version == 3 else "you", spec.target_schema.get("controller_relation"))
            self.assertTrue(spec.target_schema['source_exclusion'])
            self.assertEqual(spec.target_kind == 'permanent_spell', bool(spec.effects[0].get('retain_targets_only')))
            for changes in ({'schema_version': True}, {'schema_version': 2}, {'target_kind': 'spell'},
                    {'source_filter': 'creature'}, {'kind': 'fixed_instant_sorcery_copy'}, {'extra': True}):
                with self.subTest(spec=(spec.target_kind, spec.source_filter, spec.schema_version, spec.copy_count, spec.spell_type),
                                  changes=changes), self.assertRaises(ValueError):
                    FixedQualifiedStackCopySpec.from_dict({**spec.to_dict(), **changes})

    def test_complete_copy_clauses_lower_and_open_or_incompatible_policies_stay_closed(self):
        lines = [
            'Copy target permanent spell you control.',
            'Copy target triggered ability you control. You may choose new targets for the copy.',
            'Copy target activated or triggered ability you control. You may choose new targets for the copy.',
            'Copy target activated or triggered ability you control from an artifact source. You may choose new targets for the copy.',
            'Copy target activated or triggered ability you control from a colorless source. You may choose new targets for the copy.',
        ]
        for line in lines:
            self.assertIsNotNone(fixed_stack_spell_copy_template(line))
            self.assertIsNone(fixed_stack_spell_copy_template(line+' Draw a card.'))
        for line in ('Copy target activated or triggered ability.', 'Copy target triggered ability you control from an artifact source. You may choose new targets for the copy.',
                'Copy target permanent spell you control. You may choose new targets for the copy.'):
            self.assertIsNone(fixed_stack_spell_copy_template(line))

    def test_mixed_stack_copy_scope_distinguishes_spells_and_stack_abilities(self):
        from quorune.stack_spell_copy_model import mixed_stack_copy_spec

        spec = mixed_stack_copy_spec()
        self.assertEqual(spec, FixedQualifiedStackCopySpec.from_dict(spec.to_dict()))
        self.assertEqual((), fixed_stack_spell_copy_node_capabilities(
            effects=spec.effects, target_schema={**spec.target_schema, "count": True},
            mechanic_ids=spec.mechanics,
        ))
        group, = target_plan(spec.target_schema).groups
        cases = (
            ("spell", "spell", {"instant"}, True),
            ("spell_copy", "spell", {"sorcery"}, True),
            ("spell", "spell", {"creature"}, False),
            ("spell_copy", "spell", {"artifact"}, False),
            ("activated_ability", "ability", {"creature"}, True),
            ("triggered_ability", "ability", set(), True),
            ("spell", "ability", {"instant"}, False),
        )
        for kind, category, types, expected in cases:
            with self.subTest(kind=kind, category=category, types=sorted(types)):
                item = StackItem(stack_id="subject", ref="S1", kind=kind, controller="B", label="Subject")
                row = {"ref": "S1", "zone": "stack", "category": category, "stack_item": item}
                self.assertIs(expected, target_predicate_matches(
                    SimpleNamespace(), group, row, types=types, supertypes=set(), colors=set(), derived={},
                ))

    def test_source_filters_have_closed_controlled_schema_and_fine_information_dependency(self):
        for source in ('artifact', 'colorless'):
            spec = FixedQualifiedStackCopySpec('activated_or_triggered_ability', source)
            self.assertEqual((ABILITY_SOURCE_INFORMATION_CAPABILITY,), ability_source_filter_dependencies(spec.target_schema))
            for changes in ({'controller_relation': 'opponent'}, {'count': 2}, {'categories': ['spell']}, {'extra': True}):
                with self.assertRaises(ValueError): ability_source_filter_dependencies({**spec.target_schema, **changes})

    def test_source_qualification_distinguishes_unavailable_from_colorless_and_exact_kind(self):
        def matches(spec, *, kind='activated_ability', source_types=('artifact',), colors=()):
            item = StackItem(stack_id='ability', ref='S1', kind=kind, controller='A', label='Ability')
            group = target_plan(spec.target_schema).groups[0]
            row = {'ref': 'S1', 'zone': 'stack', 'category': 'ability', 'stack_item': item,
                'ability_source_types': None if source_types is None else frozenset(source_types),
                'ability_source_colors': None if colors is None else frozenset(colors)}
            return target_predicate_matches(SimpleNamespace(), group, row, types=set(), supertypes=set(), colors=set(), derived={})
        artifact = FixedQualifiedStackCopySpec('activated_or_triggered_ability', 'artifact')
        colorless = FixedQualifiedStackCopySpec('activated_or_triggered_ability', 'colorless')
        self.assertTrue(matches(artifact)); self.assertTrue(matches(artifact, kind='triggered_ability'))
        self.assertFalse(matches(artifact, source_types=('creature',))); self.assertFalse(matches(artifact, source_types=None))
        self.assertTrue(matches(colorless)); self.assertFalse(matches(colorless, colors=('G',)))
        self.assertFalse(matches(colorless, colors=None)); self.assertFalse(matches(colorless, source_types=None))
        self.assertFalse(matches(artifact, kind='spell'))

    def test_declaration_gate_keeps_effect_target_policy_and_concrete_source_dependency(self):
        for spec in qualified_stack_copy_specs():
            deps = fixed_stack_spell_copy_node_capabilities(effects=spec.effects,
                target_schema=spec.target_schema, mechanic_ids=spec.mechanics)
            self.assertIn('stack.copy.fixed_qualified_target', deps)
            self.assertEqual(spec.source_filter is not None, ABILITY_SOURCE_INFORMATION_CAPABILITY in deps)
            bad = {**spec.effects[0], 'retain_targets_only': spec.target_kind != 'permanent_spell'}
            self.assertFalse(fixed_stack_spell_copy_node_capabilities(effects=(bad,), target_schema=spec.target_schema, mechanic_ids=spec.mechanics))

    def test_runtime_minimum_is_derived_from_data_without_coverage_or_handlers(self):
        from quorune.rules.stack_spell_copy_shapes import qualified_stack_copy_runtime_dependencies
        for spec in qualified_stack_copy_specs():
            p = SimpleNamespace(effects=spec.effects, target_schema=spec.target_schema, coverage=(), handlers=())
            self.assertIn('stack.copy.fixed_qualified_target', qualified_stack_copy_runtime_dependencies(p))
            for target in ({**spec.target_schema, 'controller_relation': 'opponent'},
                    {**spec.target_schema, 'count': 2}):
                with self.assertRaises(ValueError):
                    qualified_stack_copy_runtime_dependencies(SimpleNamespace(effects=spec.effects, target_schema=target))
        old = FixedStackSpellCopySpec(True)
        self.assertFalse(qualified_stack_copy_runtime_dependencies(SimpleNamespace(effects=old.effects, target_schema=old.target_schema)))


class QualifiedStackCopyCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(); path = Path(cls.temporary.name)/'qualified-copy.sqlite3'
        build_fixture_database(FIXTURES, path); cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def test_all_four_originals_have_normal_complete_admission_and_source_spans(self):
        from quorune.semantics import SemanticRegistry
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        semantics = SemanticRegistry(); cards = [self.db.lookup(n, fuzzy=False) for n in NAMES]
        register_generated_programs(self.db, semantics, cards, trust_level='provisional', capability_registry=self.registry,
            capability_profile='commander_review', promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        for card in cards:
            with self.subTest(card=card.name):
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                for face in ir.faces:
                    for node in face.nodes: self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                program = compile_best_available_card_program(self.db, card, semantic_registry=semantics,
                    capability_registry=self.registry, capability_profile='commander_review')
                bound = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
                self.assertTrue(bound['strict_capability_ready'], (card.name, bound['blockers']))
                for ability in semantics.programs_for_oracle(card.oracle_id, event='activate'):
                    if not any(effect.get('op') == 'copy_stack_item' for effect in ability.effects): continue
                    if 'stack.copy.fixed_qualified_target' not in ability.capability_dependencies: continue
                    deps = tuple(x for x in ability.capability_dependencies if x != 'stack.copy.fixed_qualified_target')
                    altered = replace(ability, handlers=(), coverage=(), capability_dependencies=deps,
                        capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
                    checked = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile='commander_review')
                    self.assertFalse(checked['strict'])
                    self.assertIn('capability:undeclared_runtime_dependency:stack.copy.fixed_qualified_target', checked['blockers'])

    def test_scientist_uses_strict_source_qualified_copy_with_exact_reviewed_precedence(self):
        from quorune.card_programs.activation_view_equivalence import shadowed_reviewed_activation_view_keys
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.compiler.activated_ability_catalog import with_activated_ability_catalog
        from quorune.semantics import SemanticRegistry

        card = self.db.lookup("Scientist Supreme of A.I.M.", fuzzy=False)
        semantics = SemanticRegistry()
        reviewed = next(p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "activate")
        profile = "commander_review"
        register_generated_programs(self.db, semantics, [card], capability_registry=self.registry,
            capability_profile=profile, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True, promote_exact_runtime_handlers=True)
        current, = semantics.programs_for_oracle(card.oracle_id, event="activate")
        self.assertTrue(current.provenance["authored_by"].startswith("oracle-ir-v"))
        self.assertEqual("artifact_ability_source", current.target_schema["predicate"])
        self.assertIn(ABILITY_SOURCE_INFORMATION_CAPABILITY, current.capability_dependencies)
        self.assertEqual(2, current.cost_schema["life_payment"])
        self.assertEqual("once_per_turn", current.cost_schema["activation_limit"])
        conditions = current.handlers[0]["ability"]["activation_conditions"]
        self.assertEqual(["controllers_turn"], [condition["kind"] for condition in conditions])

        program = compile_best_available_card_program(self.db, card, semantic_registry=semantics,
            capability_registry=self.registry, capability_profile=profile)
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        self.assertFalse(bound["compatibility_provenance"])
        dependencies = tuple(cap for cap in current.capability_dependencies if cap != ABILITY_SOURCE_INFORMATION_CAPABILITY)
        omitted = replace(current, capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies, profile=profile).to_dict())
        omitted_binding = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=profile)
        self.assertFalse(omitted_binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + ABILITY_SOURCE_INFORMATION_CAPABILITY,
            omitted_binding["blockers"])

        augmented, = with_activated_ability_catalog(card, [reviewed], reference_programs=[current])
        self.assertEqual("artifact_source", reviewed.target_schema["predicate"])
        self.assertEqual("artifact_source", augmented.handlers[0]["ability"]["target_schema"]["predicate"])

        def shadowed(old):
            return shadowed_reviewed_activation_view_keys(card, [current], [old],
                capability_registry=self.registry, capability_profile=profile)

        self.assertEqual({reviewed.key}, shadowed(augmented))
        for delta in ({"controller": "opponent"}, {"count": True}, {"count": 2}, {"predicate": "any_ability"}):
            with self.subTest(delta=delta):
                schema = {**augmented.target_schema, **delta}
                handlers = deepcopy(augmented.handlers)
                handlers[0]["ability"]["target_schema"] = schema
                self.assertFalse(shadowed(replace(augmented, target_schema=schema, handlers=handlers)))
        self.assertFalse(shadowed(replace(augmented, cost_schema={**current.cost_schema, "life_payment": 1})))
        timing = deepcopy(augmented.handlers)
        timing[0]["ability"]["activation_conditions"] = []
        self.assertFalse(shadowed(replace(augmented, handlers=timing)))

    def test_genuine_copy_owner_withdrawal_keeps_the_old_spell_copy_owner(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json'); raw = deepcopy(raw)
        next(r for r in raw['capabilities'] if r['id'] == 'stack.copy.fixed_qualified_target').update(status='blocked', blockers=['owner withdrawn'])
        registry = build_verified_capability_registry(raw)
        for name in NAMES: self.assertNotEqual('exact', compile_oracle_card(self.db.lookup(name), capability_registry=registry, capability_profile='commander_review').status)
        self.assertEqual('exact', compile_oracle_card(self.db.lookup('Reverberate'), capability_registry=registry, capability_profile='commander_review').status)

    def test_reviewed_copy_replacement_requires_complete_current_source_and_unchanged_cost(self):
        from quorune.semantics import SemanticRegistry
        from quorune.compiler.activated_ability_catalog import with_activated_ability_catalog
        from quorune.card_programs.activation_view_equivalence import shadowed_reviewed_activation_view_keys
        semantics = SemanticRegistry(); card = self.db.lookup('Lithoform Engine')
        legacy = semantics.programs_for_oracle(card.oracle_id)
        register_generated_programs(self.db, semantics, [card], trust_level='provisional', capability_registry=self.registry,
            capability_profile='commander_review', promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        current = semantics.programs_for_oracle(card.oracle_id)
        augmented = with_activated_ability_catalog(card, legacy, reference_programs=current)
        def keys(new=current, old=augmented):
            return shadowed_reviewed_activation_view_keys(card, new, old,
                capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual({p.key for p in augmented if p.event == 'activate'}, keys())
        for old in augmented:
            if old.event != 'activate': continue
            for changed in (replace(old, provenance={**old.provenance, 'source_oracle_hash': 'stale'}),
                    replace(old, provenance={**old.provenance, 'source_rulings_hash': 'stale'}),
                    replace(old, effects=({'op': 'draw', 'player': '$controller', 'count': 1},)),
                    replace(old, cost_schema={'mana': {'C': 99}})):
                self.assertFalse(keys(old=(changed,)))
        incomplete = tuple(replace(p, provenance={**p.provenance, 'requires_complete_card_program': False}) for p in current)
        self.assertFalse(keys(new=incomplete))


class QualifiedStackCopyNativeTests(InheritedNativeFixture, unittest.TestCase):
    reject = recipients.TargetRecipientNativeTests.reject
    finish = recipients.TargetRecipientNativeTests.finish

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(); path = Path(cls.temporary.name)/'qualified-copy-native.sqlite3'
        from fixture_db_support import write_fixture_card_subset

        extra = {
            "pinned-ci-backfill-part-02-cards.json": {"Venser, Fervent Forger"},
            "any-number-target-cards.json": {"Arc Lightning"},
            "cast-spell-mana-value-cards.json": {"Blaze"},
            "global-alternative-cost-cards.json": {"Burst Lightning"},
            "targeted-spell-control-cards.json": {"Aethersnatch"},
            "announced-populate-cards.json": {"Soul Warden"},
        }
        fixtures = [write_fixture_card_subset(ROOT / "tests/fixtures", path.parent, name, cards)
                    for name, cards in extra.items()]
        build_fixture_database([*FIXTURES, *fixtures], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Qualified stack copies', [DeckEntry('Sliver Hivelord', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Sliver Hivelord'])

    def opposing_game(self, seed, *, active="B", mana=None, support=(), teams=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        if teams:
            from quorune.rules.variant_spec import Variant, VariantSpec

            order = tuple(game.state.turn_order)
            variant = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order, teams=("blue", "blue", "red", "red"))
            game.state.config.multiplayer = variant
            game.state.influence_snapshot = variant.turn_start(order).influence
        source = self.add(game.engine, "Venser, Fervent Forger", zone="hand")
        self.assert_closed(game, source)
        extras = [self.add(game.engine, name, seat=seat, zone=zone, ref=f"support-{index}")
                  for index, (name, seat, zone) in enumerate(support)]
        game.state.current_turn = replace(game.state.current_turn, player=active)
        game.state.last_normal_turn_player = active
        for seat, pool in (mana or {"A": {"C": 4, "R": 2}, "B": {"R": 1}}).items():
            game.state.players[seat].mana_pool.update(pool)
        # Priority snapshots the legal cast offers for the active player.
        self.prepare(game, actor=active, active=active)
        self.checkpoint(game)
        return game, source, extras

    def opposing_mode(self, game, ref):
        self.assertEqual("semantic.target", self.resolve(game).kind)
        command = {"action_id": "choose", "modes": ["mode_1"], "targets": [ref]}
        self.reject(game, "B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        trigger = game.state.stack[-1]
        self.assertEqual(("A", "triggered_ability", ["mode_1"], [ref]),
                         (trigger.controller, trigger.kind, trigger.modes, trigger.targets))
        return trigger

    def opposing_spell(self, seed, *, name="Shock", pool=None, targets=("D",), fields=None,
                       support=(), mana=None, reserve=None):
        pools = {"A": {"C": 4, "R": 2}, "B": pool or {"R": 1}, **(mana or {})}
        game, source, (spell, *extras) = self.opposing_game(
            seed, mana=pools, support=((name, "B", "hand"), *support),
        )
        refs = [extras[t].ref if isinstance(t, int) else t for t in targets]
        command = {"action_id": self.action(game, "B", spell)["id"], "pay": "auto",
                   "targets": refs, **(fields or {})}
        scenario.accepted_action(self, game.act, "pilot:B", command)
        original = game.state.stack[-1]
        self.cast_for(game, "A", source, reserve=reserve)
        self.opposing_mode(game, original.ref)
        return game, source, original, extras

    def opposing_answer(self, game, targets=None):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose"}
        if targets is not None:
            command["targets"] = targets
        scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_opposingcopy_complete_physical_binding(self):
        game, source, _ = self.opposing_game(824000)
        row = self.db.lookup(source.printed_name)
        self.assertEqual(("{4}{R}{R}", "5", "3", "Legendary Creature — Human Sorcerer"),
                         (row.mana_cost, row.power, row.toughness, row.type_line))
        ir = compile_oracle_card(row, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (n for n in ir.faces[0].nodes if (n.target_schema or {}).get("modes"))
        self.assertEqual(row.oracle_text.split("\n", 1)[1], row.oracle_text[trigger.span.start:trigger.span.end])
        self.assertEqual("battlefield", trigger.active_zone)
        first, second = trigger.target_schema["modes"].values()
        self.assertEqual(["copy_stack_item"] * 2, [e["op"] for e in first["effects"]])
        self.assertEqual(["create_token_batch"], [e["op"] for e in second["effects"]])
        for mode in (first, second):
            group, = mode["groups"]
            self.assertEqual((1, "opposing_controller"), (group["count"], group["controller_relation"]))
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(program)
                            for program in game.engine.semantics.programs_for_oracle(row.oracle_id)))

    def test_opposingcopy_reject_nearby_text(self):
        row = self.db.lookup("Venser, Fervent Forger")
        for old, new in (("twice", "three times"), ("two tokens", "three tokens"),
                         ("an opponent controls", "a teammate controls"),
                         ("They gain haste.", "They gain haste until end of turn."),
                         ("sacrifice them.", "sacrifice them. Then draw seven cards."),
                         ("• Copy", "• Optionally copy")):
            with self.subTest(old=old):
                altered = replace(row, oracle_text=row.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    altered, capability_registry=self.registry, capability_profile="commander_review",
                ).status)
        lines = row.oracle_text.splitlines()
        for omitted in (2, 3):
            altered = replace(row, oracle_text="\n".join(line for i, line in enumerate(lines) if i != omitted))
            self.assertNotEqual("exact", compile_oracle_card(
                altered, capability_registry=self.registry, capability_profile="commander_review").status)
        self.assertIsNone(fixed_stack_spell_copy_template(lines[2][2:].replace(" twice", "")))

    def test_opposingcopy_reject_malformed_or_missing_capability(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.token_copy_recipes import TokenCopyBatchSpec, TokenCopyRecipeError

        game, source, _ = self.opposing_game(824001)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if (program.target_schema or {}).get("modes"))
        for dep in ("stack.copy.fixed_instant_or_sorcery", "token.creation.current_battlefield_copy_batch",
                    "trigger.delayed.fixed_object_action", "continuous.resolution.fixed_keyword_zone_object"):
            self.assertIn(dep, program.capability_dependencies)
            deps = tuple(d for d in program.capability_dependencies if d != dep)
            altered = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            self.assertFalse(bind_semantic_program_runtime(
                altered, capability_registry=self.registry, profile="commander_review")["strict"])
        for key in ("source_oracle_hash", "source_rulings_hash"):
            forged = replace(program, provenance={**program.provenance, key: "stale"})
            self.assertFalse(game.engine.semantic_program_is_current_trusted(forged))
        first, second = program.target_schema["modes"].values()
        effect, = second["effects"]
        for change in ({"schema_version": True}, {"schema_version": 9}, {"copies": 3}, {"kind": "unknown"}):
            with self.assertRaises(TokenCopyRecipeError):
                TokenCopyBatchSpec.from_effect({**effect, "copy_batch": {**effect["copy_batch"], **change}})
        schema = {k: v for k, v in first["groups"][0].items() if k != "id"}
        for changes in ({"count": True}, {"source_exclusion": 1}, {"types_any": ["instant"]}):
            self.assertFalse(fixed_stack_spell_copy_node_capabilities(
                effects=first["effects"], target_schema={**schema, **changes}, mechanic_ids=first["mechanics"]))

    def test_opposingcopy_flash_above_spell(self):
        game, source, (spell,) = self.opposing_game(824002, support=(("Shock", "B", "hand"),))
        self.cast_for(game, "B", spell, ["D"])
        self.cast_for(game, "A", source)
        self.assertEqual("B", game.state.active_player)
        self.assertEqual([spell.object_id, source.object_id], [item.card_object_id for item in game.state.stack])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def test_opposingcopy_flash_denials(self):
        for index, pool in enumerate(({"C": 4, "R": 1}, {"C": 6}, {"C": 4, "R": 2})):
            game, source, _ = self.opposing_game(824003 + index, mana={"A": pool})
            command = {"action_id": "cast:" + source.ref, "pay": "auto"}
            self.reject(game, "A", command)
            self.reject(game, "B", command)
            self.priority(game, "A")
            if index < 2:
                self.reject(game, "A", command)
            else:
                scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_opposingcopy_no_flash_cleanup(self):
        game, source, _ = self.opposing_game(824006, active="A")
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.step == "end_step")
        self.assertFalse(game.state.stack)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.replay(game)

    def test_opposingcopy_entry_apnap_and_one_mode(self):
        game, source, (spell, model) = self.opposing_game(
            824007, support=(("Shock", "B", "hand"), ("Soul Warden", "B", "battlefield")))
        self.cast_for(game, "B", spell, ["D"])
        ref = game.state.stack[-1].ref
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        for modes, targets in (([], []), (["mode_1", "mode_2"], [ref, model.ref]),
                               (["mode_1"], [model.ref]), (["mode_2"], [ref])):
            self.reject(game, "A", {"action_id": "choose", "modes": modes, "targets": targets})
        self.opposing_mode(game, ref)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual([model.object_id, source.object_id], [i.source_object_id for i in game.state.stack[-2:]])

        # A blink is a fresh entry, with no second cast and no inherited choice.
        game, source, (model, blink) = self.opposing_game(
            824027, active="A", mana={"A": {"C": 5, "R": 2, "W": 1}},
            support=(("Grizzly Bears", "B", "battlefield"), ("Momentary Blink", "A", "hand")))
        self.cast_for(game, "A", source, reserve={"C": 1, "W": 1})
        self.assertEqual("semantic.target", self.resolve(game).kind)
        choice = {"action_id": "choose", "modes": ["mode_2"], "targets": [model.ref]}
        scenario.accepted_action(self, game.act, "pilot:A", choice)
        self.cast_for(game, "A", blink, [source.ref])
        self.assertEqual("semantic.target", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", choice)
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertEqual(2, len(game.engine._current_turn_history("spell_cast")))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, sum(c.is_token and c.zone == "battlefield" for c in game.state.cards.values()))
        self.replay(game)

    def test_opposingcopy_no_targets_or_one_mode(self):
        game, source, _ = self.opposing_game(824008, active="A")
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        game, source, (spell,) = self.opposing_game(824009, support=(("Shock", "B", "hand"),))
        self.cast_for(game, "B", spell, ["C"])
        ref = game.state.stack[-1].ref
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.reject(game, "A", {"action_id": "choose", "modes": ["mode_2"], "targets": [source.ref]})
        self.opposing_mode(game, ref)

    def test_opposingcopy_opposing_spell_scope(self):
        game, source, (spell, ally, own) = self.opposing_game(
            824010, active="C", teams=True, mana={"A": {"C": 4, "R": 3}, "B": {"R": 1}, "C": {"R": 1}},
            support=tuple(("Shock", seat, "hand") for seat in "CBA"))
        self.cast_for(game, "C", spell, ["D"])
        self.cast_for(game, "B", ally, ["D"])
        self.cast_for(game, "A", own, ["D"])
        rival, teammate, mine = (item.ref for item in game.state.stack)
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        for ref in (mine, teammate, source.ref, "S-nonexistent"):
            self.reject(game, "A", {"action_id": "choose", "modes": ["mode_1"], "targets": [ref]})
        self.opposing_mode(game, rival)
        game, source, (body, spell, rod) = self.opposing_game(
            824028, mana={"A": {"C": 4, "R": 2}, "B": {"C": 4, "G": 1, "R": 1}},
            support=(("Grizzly Bears", "B", "hand"), ("Shock", "B", "hand"),
                     ("Rod of Ruin", "B", "battlefield")))
        self.cast_for(game, "B", body, reserve={"C": 3, "R": 1})
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        row = next(a for a in actions if a["id"].startswith("activate:" + rod.ref + ":"))
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": row["id"], "targets": ["C"], "pay": "auto", "reserve": {"R": 1},
        })
        self.cast_for(game, "B", spell, ["C"])
        permanent, ability, instant = (item.ref for item in game.state.stack)
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        for ref in (permanent, ability):
            self.reject(game, "A", {"action_id": "choose", "modes": ["mode_1"], "targets": [ref]})
        self.opposing_mode(game, instant)

        # A copy on the stack is also a spell, even without another cast.
        game, source, (spell, copier) = self.opposing_game(
            824025, mana={"A": {"C": 4, "R": 2}, "B": {"R": 1}, "C": {"R": 2}},
            support=(("Shock", "B", "hand"), ("Reverberate", "C", "hand")))
        self.cast_for(game, "B", spell, ["D"])
        self.cast_for(game, "C", copier, [game.state.stack[-1].ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "targets": ["B"]})
        copy = game.state.stack[-1]
        self.assertEqual("spell_copy", copy.kind)
        self.cast_for(game, "A", source)
        self.opposing_mode(game, copy.ref)
        self.opposing_answer(game)
        self.opposing_answer(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((34, 38), (game.state.players["B"].life, game.state.players["D"].life))
        self.replay(game)

    def test_opposingcopy_two_copies_no_cast(self):
        game, _, original, _ = self.opposing_spell(824011)
        self.opposing_answer(game)
        self.opposing_answer(game, ["B"])
        base, first, second = game.state.stack
        self.assertEqual(original.ref, base.ref)
        self.assertEqual(3, len({item.ref for item in game.state.stack}))
        self.assertEqual([["D"], ["D"], ["B"]], [item.targets for item in game.state.stack])
        for item in (first, second):
            self.assertEqual(("A", "spell_copy", base.ref),
                             (item.controller, item.kind, item.context["copied_from_stack"]))
        self.assertEqual(2, len(game.engine._current_turn_history("spell_cast")))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((36, 38), (game.state.players["D"].life, game.state.players["B"].life))
        self.replay(game, load=True)

    def test_opposingcopy_original_modes_x_and_costs(self):
        for i, (spell, pool, fields, damage) in enumerate((
            ("Blaze", {"C": 3, "R": 1}, {"x": 3}, 3),
            ("Burst Lightning", {"C": 4, "R": 1}, {"cost_option": "kicked"}, 4),
        )):
            game, _, _, _ = self.opposing_spell(824012 + i, name=spell, pool=pool, fields=fields)
            self.opposing_answer(game)
            self.opposing_answer(game)
            self.assertEqual([fields.get("x", 0)] * 3, [item.x_value or 0 for item in game.state.stack])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(40 - damage * 3, game.state.players["D"].life)
        game, _, _, _ = self.opposing_spell(
            824014, name="Abrade", pool={"C": 1, "R": 1}, fields={"modes": ["mode_1"]},
            targets=(0,), support=(("Colossal Dreadmaw", "C", "battlefield"),))
        self.opposing_answer(game)
        self.opposing_answer(game)
        self.assertEqual([["mode_1"]] * 3, [item.modes for item in game.state.stack])

    def divided_spell(self, seed):
        return self.opposing_spell(seed, name="Arc Lightning", pool={"C": 2, "R": 1}, targets=("A", "D"),
                                   fields={"damage_allocation": {"A": 1, "D": 2}})[0]

    def test_opposingcopy_keep_partial_and_replace_all(self):
        game = self.divided_spell(824015)
        self.opposing_answer(game, [{"retain": 0}, "B"])
        self.opposing_answer(game, ["C", "B"])
        self.assertEqual([["A", "D"], ["A", "B"], ["C", "B"]], [i.targets for i in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((38, 36, 39, 38), tuple(game.state.players[s].life for s in "ABCD"))
        self.replay(game)

    def test_opposingcopy_preserve_division_and_count(self):
        from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT

        game = self.divided_spell(824016)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for targets in (["B"], ["A", "B", "D"], ["B", "B"], [{"retain": 1}, "B"]):
            self.reject(game, "A", {"action_id": "choose", "targets": targets})
        self.opposing_answer(game, ["B", "C"])
        self.opposing_answer(game)
        for item in game.state.stack:
            self.assertEqual([1, 2], item.context[ANNOUNCED_DAMAGE_CONTEXT]["shares"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((38, 39, 38, 36), tuple(game.state.players[s].life for s in "ABCD"))

    def test_opposingcopy_illegal_retained_target(self):
        game, _, original, (model, bounce) = self.opposing_spell(
            824017, targets=(0,), support=(("Grizzly Bears", "C", "battlefield"), ("Unsummon", "C", "hand")),
            mana={"C": {"U": 1}})
        self.cast_for(game, "C", bounce, [model.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[model.object_id].zone)
        self.opposing_answer(game)
        self.opposing_answer(game, ["B"])
        self.assertEqual(original.targets, game.state.stack[1].targets)
        self.assertEqual(original.context["target_snapshots"], game.state.stack[1].context["target_snapshots"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["B"].life)
        self.assertEqual("hand", game.state.cards[model.object_id].zone)
        self.replay(game)

    def test_opposingcopy_independent_counter(self):
        game, _, original, (counter,) = self.opposing_spell(
            824018, support=(("Counterspell", "C", "hand"),), mana={"C": {"U": 2}})
        self.opposing_answer(game, ["C"])
        self.opposing_answer(game, ["B"])
        first, second = game.state.stack[1:]
        self.cast_for(game, "C", counter, [second.ref])
        self.resolve_top(game)
        self.assertEqual([original.ref, first.ref], [item.ref for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 38, 38), tuple(game.state.players[s].life for s in "BCD"))
        self.replay(game)

    def test_opposingcopy_recheck_countered_or_control_changed(self):
        game, _, original, (counter, _) = self.opposing_spell(
            824019, support=(("Counterspell", "C", "hand"), ("Grizzly Bears", "C", "battlefield")),
            mana={"C": {"U": 2}})
        self.cast_for(game, "C", counter, [original.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["D"].life)
        self.assertFalse(any(c.is_spell_copy or c.is_token for c in game.state.cards.values()))
        self.replay(game)

        game, _, original, (takeover,) = self.opposing_spell(
            824026, support=(("Aethersnatch", "A", "hand"),),
            mana={"A": {"C": 8, "R": 2, "U": 2}}, reserve={"C": 4, "U": 2})
        self.cast_for(game, "A", takeover, [original.ref])
        self.opposing_answer(game)
        self.assertEqual("A", game.state.stack[0].controller)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["D"].life)
        self.assertFalse(any(c.is_spell_copy for c in game.state.cards.values()))
        self.replay(game)

    def test_opposingcopy_independent_resolution_choices(self):
        game, _, _, (model,) = self.opposing_spell(
            824020, name="Twiddle", pool={"U": 1}, targets=(0,), support=(("Grizzly Bears", "D", "battlefield"),))
        self.opposing_answer(game)
        self.opposing_answer(game)
        for seat, choice in (("A", "tap"), ("A", "untap"), ("B", "tap")):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual(["pilot:" + seat], game.pending_principals())
            scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "choice": choice})
            self.assertEqual(choice == "tap", game.state.cards[model.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_opposingcopy_copy_trigger_and_remove_source(self):
        game, source, original, (resonator, bounce) = self.opposing_spell(
            824021, support=(("Strionic Resonator", "A", "battlefield"), ("Unsummon", "C", "hand")),
            mana={"A": {"C": 6, "R": 2}, "C": {"U": 1}}, reserve={"C": 2})
        trigger = game.state.stack[-1]
        self.cast_for(game, "C", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.activate_target(game, resonator, trigger.ref)
        self.opposing_answer(game)
        copy = game.state.stack[-1]
        self.assertEqual((["mode_1"], [original.ref]), (copy.modes, copy.targets))
        for target in "BCBC":
            self.opposing_answer(game, [target])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((36, 36, 38), tuple(game.state.players[s].life for s in "BCD"))
        self.replay(game)

    def test_opposingcopy_authority_and_privacy(self):
        game, _, _, (private,) = self.opposing_spell(824022, support=(("Counterspell", "C", "hand"),))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
            self.reject(game, seat, {"action_id": "choose", "targets": ["A"]})
        self.reject(game, "A", {"action_id": "choose", "targets": [private.ref]})
        self.opposing_answer(game)
        self.opposing_answer(game)
        self.reject(game, "A", {"action_id": "choose", "targets": ["A"]})
        self.finish(game, private)

    def test_opposingcopy_pending_choice_recovery(self):
        game, _, _, _ = self.opposing_spell(824023)
        for target in "BC":
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            live = game
            game = self.replay(game, load=True)
            decision = live.packet("pilot:A", full=True)["decision"]
            restored = game.packet("pilot:A", full=True)["decision"]
            self.assertTrue(decision["legal_actions"])
            self.assertEqual(decision["legal_actions"], restored["legal_actions"])
            self.assertNotEqual(decision["cap"], restored["cap"])
            hidden = live.state.cards[live.state.players["A"].zones["hand"][0]].ref
            for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                for session in (live, game):
                    packet = session.packet(viewer, full=True)
                    self.assertIsNone(packet["decision"])
                    encoded = json.dumps(packet, sort_keys=True)
                    self.assertNotIn(json.dumps(hidden), encoded)
                    self.assertNotIn(json.dumps(decision["legal_actions"], sort_keys=True), encoded)
                    self.assertNotIn(decision["cap"], encoded)
                    self.assertNotIn(restored["cap"], encoded)
            self.opposing_answer(game, [target])
        self.assertEqual([["D"], ["B"], ["C"]], [item.targets for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_opposingcopy_rollback_and_replay(self):
        from quorune.engine import CommanderEngine
        from quorune.errors import GameRuleError

        game, _, _, _ = self.opposing_spell(824024)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        original = CommanderEngine._copy_stack_item
        created = []

        def fail_after_copy(host, **kwargs):
            created.append(original(host, **kwargs).ref)
            raise GameRuleError("Failure after copy insertion")

        command = {"action_id": "choose", "targets": ["B"]}
        with patch.object(CommanderEngine, "_copy_stack_item", fail_after_copy):
            self.reject(game, "A", command)
        self.assertTrue(created)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.opposing_answer(game, ["C"])
        self.assertEqual(created[0], game.state.stack[1].ref)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def activate_target(self, s, source, target_ref, *, reserve=None, x=None):
        self.priority(s, 'A')
        actions = s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        candidates = [a for a in actions if a['id'].startswith('activate:'+source.ref+':')
            and target_ref in json.dumps(a.get('target_schema') or {})]
        self.assertTrue(candidates, (source.ref, target_ref, actions))
        command = {'action_id': candidates[0]['id'], 'targets': [target_ref], 'pay': 'auto', 'reserve': reserve or {}}
        if x is not None: command['x'] = x
        self.reject(s, 'C', command); result = s.act('pilot:A', command); self.assertTrue(result.ok, result.summary)
        return candidates[0]

    def choose_targets(self, s, refs):
        decision = self.resolve(s); self.assertEqual('semantic.choice', decision.kind)
        command = {'action_id': 'choose', 'targets': list(refs)}; self.reject(s, 'B', command)
        result = s.act('pilot:A', command); self.assertTrue(result.ok, result.summary)

    def test_rings_keeps_announced_x_and_allows_a_new_target_with_replay(self):
        for retarget in (False, True):
            with self.subTest(retarget=retarget):
                game = self.session(878300 + retarget)
                rings = self.add(game.engine, "Rings of Brighthearth")
                source = self.add(game.engine, "Arashi, the Sky Asunder")
                first = self.add(game.engine, "Vampire Nighthawk", seat="B", ref="rings-first-flying-target")
                second = self.add(game.engine, "Vampire Nighthawk", seat="C", ref="rings-second-flying-target")
                self.add(game.engine, "Fervor")
                private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="rings-private")
                scenario.prepare_checkpoint(self, game, rings, source, mana={"C": 3, "G": 1})
                self.activate_target(game, source, first.ref, x=1, reserve={"C": 2})
                original, trigger = game.state.stack
                self.assertEqual(rings.object_id, trigger.source_object_id)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(["pilot:A"], game.pending_principals())
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", {"action_id": "choose", "pay": True}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                paid = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": True})
                self.assertEqual(["pilot:A"], game.pending_principals())
                for seat in "BCD":
                    self.assertIsNone(game.packet("pilot:"+seat, full=True)["decision"])
                game = self.replay(game, load=True)
                choice = {"action_id": "choose"}
                if retarget:
                    choice["targets"] = [second.ref]
                accepted = scenario.accepted_action(self, game.act, "pilot:A", choice)
                still_original, copied = game.state.stack
                self.assertEqual(original.ref, still_original.ref)
                self.assertEqual((1, source.object_id, original.semantic_key),
                                 (copied.x_value, copied.source_object_id, copied.semantic_key))
                self.assertEqual([second.ref if retarget else first.ref], copied.targets)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1 + int(not retarget), game.state.cards[first.object_id].marked_damage)
                self.assertEqual(int(retarget), game.state.cards[second.object_id].marked_damage)
                self.finish(game, private)

    def test_rings_copies_a_countered_activation_with_replay(self):
        game = self.session(878310)
        rings = self.add(game.engine, "Rings of Brighthearth")
        dealer = self.add(game.engine, "Prodigal Sorcerer")
        self.add(game.engine, "Fervor")
        stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="countered-activation-private")
        self.prepare(game, mana={"C": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.activate_target(game, dealer, "B")
        activated, trigger = game.state.stack
        self.cast_for(game, "B", stifle, [activated.ref])
        self.resolve_top(game)
        self.assertEqual([trigger.ref], [row.ref for row in game.state.stack])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        paid = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": True})
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": ["D"]})
        copied, = game.state.stack
        self.assertEqual(dealer.object_id, copied.source_object_id)
        self.assertEqual(["D"], copied.targets)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 40, 40, 39], [game.state.players[seat].life for seat in "ABCD"])
        self.finish(game, private)

    def test_rings_observes_only_its_controllers_nonmana_activation_and_decline_replays(self):
        game = self.session(878320)
        self.add(game.engine, "Rings of Brighthearth")
        mana = self.add(game.engine, "Llanowar Elves")
        dealer = self.add(game.engine, "Prodigal Sorcerer")
        opponent = self.add(game.engine, "Prodigal Sorcerer", seat="B", ref="rings-opposing-activation-source")
        self.add(game.engine, "Fervor")
        self.add(game.engine, "Fervor", seat="B", ref="rings-opposing-haste")
        scenario.prepare_checkpoint(self, game, mana={"C": 2})
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith("activate:" + mana.ref + ":"))
        accepted = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertFalse(game.state.stack)
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith("activate:" + opponent.ref + ":"))
        accepted = game.act("pilot:B", {"action_id": action["id"], "targets": ["D"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(1, len(game.state.stack))
        self.resolve_top(game)
        self.activate_target(game, dealer, "B")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        declined = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": False})
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual({"C": 2, "G": 1}, {color: count for color, count in game.state.players["A"].mana_pool.items() if count})
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 39, 40, 39], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_rings_requires_its_exact_paid_nonmana_occurrence(self):
        from quorune.rules.nonmana_activation_copy_model import ABILITY_ACTIVATION_COPY_CAPABILITY
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.nonmana_activation_copy import nonmana_activation_copy_payment

        record = self.db.lookup("Rings of Brighthearth", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        semantics = self.session(878330).engine.semantics
        register_generated_programs(self.db, semantics, [record], trust_level="provisional",
            capability_registry=self.registry, capability_profile="commander_review", promote_exact_trigger_programs=True,
            promote_exact_capability_declarations=True)
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual((nonmana_activation_copy_payment(),), tuple(program.effects))
        self.assertIn(ABILITY_ACTIVATION_COPY_CAPABILITY, program.capability_dependencies)
        for changes in ({"event": "spell.cast"}, {"event_condition": None}, {"active_zone": "graveyard"},
                        {"effects": ({**program.effects[0], "player": "$context.player"},)}):
            with self.subTest(changes=changes):
                broken = replace(program, **changes)
                self.assertFalse(bind_semantic_program_runtime(broken, capability_registry=self.registry,
                    profile="commander_review")["strict"])
        with patch("quorune.compiler.nonmana_activation_copy.nonmana_activation_copy_binding", return_value=None):
            unsupported = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", unsupported.status)

    def test_actual_lithoform_copies_activated_damage_without_repaying_or_activating_again(self):
        s = self.session(871001); copier = self.add(s.engine, 'Lithoform Engine'); dealer = self.add(s.engine, 'Prodigal Sorcerer')
        self.add(s.engine, 'Fervor'); private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-litho-private')
        self.assert_closed(s, copier); self.assert_closed(s, dealer); self.prepare(s, mana={'C': 2}); self.checkpoint(s)
        self.activate_target(s, dealer, 'B'); original = s.state.stack[-1]
        self.activate_target(s, copier, original.ref); self.assertTrue(s.state.cards[copier.object_id].tapped)
        self.choose_targets(s, ['D']); self.assertIsNone(self.resolve(s))
        self.assertEqual([40, 39, 40, 39], [s.state.players[x].life for x in 'ABCD'])
        self.assertTrue(s.state.cards[dealer.object_id].tapped); self.assertEqual(0, sum(s.state.players['A'].mana_pool.values()))
        self.finish(s, private)

    def test_actual_strionic_copies_trigger_only_after_source_departure(self):
        s = self.session(871010); copier = self.add(s.engine, 'Strionic Resonator')
        visionary = self.add(s.engine, 'Elvish Visionary', zone='hand'); bounce = self.add(s.engine, 'Unsummon', seat='B', zone='hand')
        self.add(s.engine, 'Island', seat='B'); private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-trigger-private')
        self.assert_closed(s, copier); self.prepare(s, mana={'C': 3, 'G': 1}); self.checkpoint(s)
        self.cast_for(s, 'A', visionary, reserve={'C': 2}); self.resolve_top(s)
        original = next(i for i in s.state.stack if i.kind == 'triggered_ability' and i.source_object_id == visionary.object_id)
        self.cast(s, 'B', bounce, [visionary.ref]); self.resolve_top(s); count = len(s.state.players['A'].zones['hand'])
        self.activate_target(s, copier, original.ref); self.assertIsNone(self.resolve(s))
        self.assertEqual(count+2, len(s.state.players['A'].zones['hand'])); self.finish(s, private)

    def test_actual_tawnos_requires_artifact_source_and_preserves_source_lki(self):
        s = self.session(871020); copier = self.add(s.engine, "Tawnos, Urza's Apprentice")
        rod = self.add(s.engine, 'Rod of Ruin'); invalid = self.add(s.engine, 'Prodigal Sorcerer'); self.add(s.engine, 'Fervor')
        remove = self.add(s.engine, 'Disenchant', seat='B', zone='hand'); self.add(s.engine, 'Plains', seat='B'); self.add(s.engine, 'Wastes', seat='B')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-artifact-private')
        self.assert_closed(s, copier); self.prepare(s, mana={'C': 3, 'U': 1, 'R': 1}); self.checkpoint(s)
        self.activate_target(s, invalid, 'D'); bad = s.state.stack[-1]
        self.activate_target(s, rod, 'B', reserve={'U': 1, 'R': 1}); original = s.state.stack[-1]; self.priority(s, 'A')
        actions = s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action = next(a for a in actions if a['id'].startswith('activate:'+copier.ref+':'))
        self.reject(s, 'A', {'action_id': action['id'], 'targets': [bad.ref], 'pay': 'auto'})
        self.cast(s, 'B', remove, [rod.ref]); self.resolve_top(s)
        self.activate_target(s, copier, original.ref); self.choose_targets(s, ['D']); self.assertIsNone(self.resolve(s))
        self.assertEqual([40, 39, 40, 38], [s.state.players[x].life for x in 'ABCD']); self.finish(s, private)

    def test_actual_scientist_pays_life_once_and_retargets_departed_artifact_ability(self):
        session = self.session(871021)
        scientist = self.add(session.engine, "Scientist Supreme of A.I.M.")
        rod = self.add(session.engine, "Rod of Ruin")
        nonartifact = self.add(session.engine, "Prodigal Sorcerer")
        mana_rock = self.add(session.engine, "Sol Ring")
        self.add(session.engine, "Fervor")
        remove = self.add(session.engine, "Disenchant", seat="B", zone="hand")
        self.add(session.engine, "Plains", seat="B")
        self.add(session.engine, "Wastes", seat="B")
        private = self.add(session.engine, "Counterspell", seat="C", zone="hand", ref="scientist-private")
        scenario.prepare_checkpoint(self, session, scientist, mana={"C": 3})
        self.activate_target(session, nonartifact, "D")
        wrong_source = session.state.stack[-1]
        self.activate_target(session, rod, "B")
        original = session.state.stack[-1]
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        mana = next(a for a in actions if a["id"].startswith("activate:" + mana_rock.ref + ":"))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": mana["id"], "pay": "auto"})
        self.assertEqual([wrong_source.ref, original.ref], [item.ref for item in session.state.stack])
        self.cast(session, "B", remove, [rod.ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[rod.object_id].zone)
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(a for a in actions if a["id"].startswith("activate:" + scientist.ref + ":"))
        self.assertEqual([original.ref], action["target_schema"]["legal_refs"])
        self.reject(session, "A", {"action_id": action["id"], "targets": [wrong_source.ref], "pay": "auto"})
        self.assertEqual(40, session.state.players["A"].life)
        self.activate_target(session, scientist, original.ref)
        self.assertEqual(38, session.state.players["A"].life)
        self.priority(session, "A")
        self.reject(session, "A", {"action_id": action["id"], "targets": [original.ref], "pay": "auto"})
        self.assertEqual(38, session.state.players["A"].life)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        session = self.replay(session, load=True)
        self.choose_targets(session, ["D"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual([38, 39, 40, 38], [session.state.players[seat].life for seat in "ABCD"])
        self.finish(session, private)

    def test_actual_scientist_copies_artifact_trigger_on_own_turn_only(self):
        for active in ("A", "B"):
            with self.subTest(active=active):
                session = self.session(871022 if active == "A" else 871023)
                scientist = self.add(session.engine, "Scientist Supreme of A.I.M.")
                artifact = self.add(session.engine, "Ichor Wellspring", zone="hand")
                self.add(session.engine, "Vedalken Orrery")
                self.assert_closed(session, scientist)
                self.prepare(session, mana={"C": 2})
                session.state.active_player = active
                self.checkpoint(session)
                self.cast(session, "A", artifact)
                self.resolve_top(session)
                original = session.state.stack[-1]
                self.assertEqual("triggered_ability", original.kind)
                self.assertEqual(artifact.object_id, original.source_object_id)
                self.priority(session, "A")
                actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offers = [a for a in actions if a["id"].startswith("activate:" + scientist.ref + ":")]
                hand = len(session.state.players["A"].zones["hand"])
                if active == "B":
                    self.assertFalse(offers)
                    self.reject(session, "A", {
                        "action_id": "activate:" + scientist.ref + ":ab1",
                        "targets": [original.ref],
                        "pay": "auto",
                    })
                else:
                    self.assertEqual(1, len(offers))
                    self.activate_target(session, scientist, original.ref)
                self.assertIsNone(self.resolve(session))
                copies = int(active == "A")
                self.assertEqual(hand + 1 + copies, len(session.state.players["A"].zones["hand"]))
                self.assertEqual(40 - 2 * copies, session.state.players["A"].life)
                self.replay(session, load=True)

    def test_actual_archaic_excludes_colored_source_and_copies_colorless_damage(self):
        s = self.session(871030); copier = self.add(s.engine, 'Abstruse Archaic'); rod = self.add(s.engine, 'Rod of Ruin')
        colored = self.add(s.engine, 'Prodigal Sorcerer'); self.add(s.engine, 'Fervor')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-colorless-private')
        self.assert_closed(s, copier); self.prepare(s, mana={'C': 4}); self.checkpoint(s)
        self.activate_target(s, colored, 'B'); invalid = s.state.stack[-1]
        self.activate_target(s, rod, 'B'); original = s.state.stack[-1]; self.priority(s, 'A')
        actions = s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        action = next(a for a in actions if a['id'].startswith('activate:'+copier.ref+':'))
        self.reject(s, 'A', {'action_id': action['id'], 'targets': [invalid.ref], 'pay': 'auto'})
        self.activate_target(s, copier, original.ref)
        self.choose_targets(s, ['D']); self.assertIsNone(self.resolve(s))
        self.assertEqual([40, 38, 40, 39], [s.state.players[x].life for x in 'ABCD']); self.finish(s, private)

    def test_artifact_spell_copy_uses_a_controlled_stack_spell_then_resolves_as_a_token(self):
        for i, name in enumerate(("Sol Ring", "Grizzly Bears")):
            with self.subTest(spell=name):
                game = self.session(871300+i)
                source = self.add(game.engine, "Drafna, Founder of Lat-Nam")
                source.acquired_control_turn_count = -1
                spell = self.add(game.engine, name, zone="hand")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "G": 1})
                self.cast(game, "A", spell)
                original = game.state.stack[-1]
                if i:
                    self.priority(game, "A")
                    copy = next(a for a in game.engine._activated_abilities(source) if a.tap_source)
                    self.reject(game, "A", {"action_id": f"activate:{source.ref}:{copy.ability_id}",
                                            "targets": [original.ref], "pay": "auto"})
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                else:
                    self.activate_target(game, source, original.ref)
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                    game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                copies = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                self.assertEqual(1-i, len(copies))
                if copies:
                    self.assertEqual(spell.oracle_id, copies[0].oracle_id)
                self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_actual_permanent_spell_copy_becomes_token_and_instant_copy_sibling_retains_targets(self):
        s = self.session(871040); copier = self.add(s.engine, 'Lithoform Engine'); creature = self.add(s.engine, 'Krakilin', zone='hand')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-permanent-private')
        self.prepare(s, mana={'C': 6, 'G': 2}); self.checkpoint(s); self.priority(s, 'A')
        offered = self.action(s, 'A', creature)
        result = s.act('pilot:A', {'action_id': offered['id'], 'x': 2, 'pay': 'auto', 'reserve': {'C': 4}})
        self.assertTrue(result.ok, result.summary)
        original = s.state.stack[-1]; self.activate_target(s, copier, original.ref); self.assertIsNone(self.resolve(s))
        bears = [c for c in s.state.cards.values() if c.zone == 'battlefield' and c.controller == 'A'
            and c.printed_name == 'Krakilin']
        self.assertEqual(2, len(bears)); self.assertEqual(1, sum(not c.is_card_object for c in bears))
        self.assertEqual([2, 2], [c.counters.get('+1/+1', 0) for c in bears]); self.finish(s, private)
        s = self.session(871041); copier = self.add(s.engine, 'Lithoform Engine')
        spell = self.add(s.engine, 'Shock', zone='hand')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-instant-private')
        self.prepare(s, mana={'C': 3, 'R': 1}); self.checkpoint(s); self.cast_for(s, 'A', spell, ['B'], reserve={'C': 3})
        original = s.state.stack[-1]; self.activate_target(s, copier, original.ref)
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        s = self.replay(s, load=True); self.assertTrue(s.act('pilot:A', {'action_id': 'choose'}).ok)
        self.assertIsNone(self.resolve(s)); self.assertEqual(36, s.state.players['B'].life)
        self.assertEqual(1, len(s.engine._current_turn_history('spell_cast'))); self.finish(s, private)

    def test_actual_ability_copy_preserves_announced_x_and_original_source_without_extra_cost(self):
        s = self.session(871050); copier = self.add(s.engine, 'Lithoform Engine')
        source = self.add(s.engine, 'Arashi, the Sky Asunder'); target = self.add(s.engine, 'Vampire Nighthawk', seat='B')
        self.add(s.engine, 'Fervor'); private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-x-private')
        self.assert_closed(s, source); self.prepare(s, mana={'C': 3, 'G': 1}); self.checkpoint(s)
        self.activate_target(s, source, target.ref, x=1, reserve={'C': 2}); original = s.state.stack[-1]
        self.activate_target(s, copier, original.ref); self.choose_targets(s, [target.ref])
        copied = s.state.stack[-1]
        self.assertEqual((1, source.object_id, original.semantic_key), (copied.x_value, copied.source_object_id, copied.semantic_key))
        self.assertTrue(s.state.cards[source.object_id].tapped); self.assertEqual(0, sum(s.state.players['A'].mana_pool.values()))
        self.assertIsNone(self.resolve(s)); self.assertEqual(2, s.state.cards[target.object_id].marked_damage)
        self.finish(s, private)

    def test_actual_default_targets_keep_departed_incarnation_and_explicit_targets_rebind(self):
        for change in (False, True):
            with self.subTest(change=change):
                s = self.session(871060+change); copier = self.add(s.engine, 'Abstruse Archaic')
                source = self.add(s.engine, 'Rod of Ruin'); target = self.add(s.engine, 'Ashcoat Bear')
                bounce = self.add(s.engine, 'Unsummon', zone='hand')
                private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-incarnation-private')
                self.prepare(s, mana={'C': 5, 'U': 1, 'G': 1}); self.checkpoint(s)
                self.activate_target(s, source, target.ref, reserve={'U': 1, 'G': 1, 'C': 2}); original = s.state.stack[-1]
                snapshot = deepcopy(original.context['target_snapshots'][target.ref])
                self.activate_target(s, copier, original.ref, reserve={'U': 1, 'G': 1, 'C': 1})
                self.cast_for(s, 'A', bounce, [target.ref], reserve={'G': 1, 'C': 1}); self.resolve_top(s)
                self.cast_for(s, 'A', target); self.resolve_top(s)
                self.assertEqual('semantic.choice', self.resolve(s).kind); s = self.replay(s, load=True)
                result = s.act('pilot:A', {'action_id': 'choose', **({'targets': [{'ref': target.ref}]} if change else {})})
                self.assertTrue(result.ok, result.summary); copied = s.state.stack[-1]
                self.assertEqual(not change, snapshot == copied.context['target_snapshots'][target.ref])
                self.assertIsNone(self.resolve(s)); self.assertEqual(int(change), s.state.cards[target.object_id].marked_damage)
                self.finish(s, private)

    def test_actual_permanent_aura_copy_has_no_new_target_permission(self):
        s = self.session(871070); copier = self.add(s.engine, 'Lithoform Engine')
        aura = self.add(s.engine, 'Holy Strength', zone='hand'); target = self.add(s.engine, 'Grizzly Bears')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-aura-private')
        self.prepare(s, mana={'C': 4, 'W': 1}); self.checkpoint(s); self.cast_for(s, 'A', aura, [target.ref], reserve={'C': 4})
        original = s.state.stack[-1]; self.activate_target(s, copier, original.ref)
        self.assertIsNone(self.resolve(s))
        auras = [c for c in s.state.cards.values() if c.zone == 'battlefield' and c.printed_name == 'Holy Strength']
        self.assertEqual(2, len(auras)); self.assertEqual(1, sum(not c.is_card_object for c in auras))
        self.assertEqual((4, 6), tuple(s.engine._numeric_stat(target.object_id, field) for field in ('power', 'toughness')))
        self.finish(s, private)

    def test_actual_aura_copy_retains_departed_target_identity_and_both_spells_fail(self):
        s = self.session(871071); copier = self.add(s.engine, 'Lithoform Engine')
        aura = self.add(s.engine, 'Holy Strength', zone='hand'); target = self.add(s.engine, 'Ashcoat Bear')
        bounce = self.add(s.engine, 'Unsummon', zone='hand')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-aura-incarnation-private')
        self.prepare(s, mana={'C': 5, 'W': 1, 'U': 1, 'G': 1}); self.checkpoint(s)
        self.cast_for(s, 'A', aura, [target.ref], reserve={'C': 5, 'U': 1, 'G': 1})
        original = s.state.stack[-1]; old = target.logical_object_id
        self.activate_target(s, copier, original.ref, reserve={'C': 1, 'U': 1, 'G': 1})
        self.cast_for(s, 'A', bounce, [target.ref], reserve={'C': 1, 'G': 1}); self.resolve_top(s)
        self.cast_for(s, 'A', target); self.resolve_top(s)
        self.assertNotEqual(old, s.state.cards[target.object_id].logical_object_id)
        self.assertIsNone(self.resolve(s))
        self.assertFalse([c for c in s.state.cards.values() if c.zone == 'battlefield' and c.printed_name == 'Holy Strength'])
        self.assertEqual(2, s.engine._numeric_stat(target.object_id, 'power')); self.finish(s, private)

    def test_opponent_stack_target_rejects_before_cost_and_countered_original_produces_no_copy(self):
        s = self.session(871075); copier = self.add(s.engine, 'Lithoform Engine')
        own = self.add(s.engine, 'Shock', zone='hand'); enemy = self.add(s.engine, 'Shock', seat='B', zone='hand', ref='qualified-enemy-shock')
        counter = self.add(s.engine, 'Counterspell', seat='B', zone='hand', ref='qualified-enemy-counter')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-countered-private')
        s.state.players['B'].mana_pool.update({'R': 1, 'U': 2})
        self.prepare(s, mana={'C': 3, 'R': 1}); self.checkpoint(s)
        self.cast_for(s, 'B', enemy, ['D'], reserve={'U': 2}); foreign = s.state.stack[-1]
        self.cast_for(s, 'A', own, ['C'], reserve={'C': 3}); original = s.state.stack[-1]; self.priority(s, 'A')
        action = next(a for a in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            if a['id'].startswith('activate:'+copier.ref+':') and original.ref in json.dumps(a.get('target_schema') or {}))
        self.reject(s, 'A', {'action_id': action['id'], 'targets': [foreign.ref], 'pay': 'auto'})
        self.assertFalse(s.state.cards[copier.object_id].tapped); self.assertEqual(3, sum(s.state.players['A'].mana_pool.values()))
        self.activate_target(s, copier, original.ref); self.cast_for(s, 'B', counter, [original.ref]); self.resolve_top(s)
        self.assertFalse(any(i.ref == original.ref for i in s.state.stack)); self.assertIsNone(self.resolve(s))
        self.assertEqual([40, 40, 40, 38], [s.state.players[x].life for x in 'ABCD'])
        self.assertFalse([i for i in s.state.stack if i.kind == 'spell_copy']); self.finish(s, private)

    def test_actual_source_type_revalidation_uses_departure_lki_after_source_returns(self):
        s = self.session(871080); copier = self.add(s.engine, "Tawnos, Urza's Apprentice")
        rod = self.add(s.engine, 'Rod of Ruin'); self.add(s.engine, 'Vedalken Orrery')
        change = self.add(s.engine, 'Song of the Dryads', zone='hand'); bounce = self.add(s.engine, 'Boomerang', zone='hand')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-lki-private')
        self.prepare(s, mana={'C': 9, 'G': 1, 'U': 3, 'R': 1}); self.checkpoint(s)
        self.activate_target(s, rod, 'B', reserve={'C': 6, 'G': 1, 'U': 3, 'R': 1}); original = s.state.stack[-1]
        self.activate_target(s, copier, original.ref, reserve={'C': 6, 'G': 1, 'U': 2})
        self.cast_for(s, 'A', change, [rod.ref], reserve={'C': 4, 'U': 2}); self.resolve_top(s)
        from quorune.target_source import stack_targeting_source
        self.assertEqual(frozenset({'land'}), stack_targeting_source(s.engine, original).card_types)
        self.cast_for(s, 'A', bounce, [rod.ref], reserve={'C': 4}); self.resolve_top(s)
        self.cast_for(s, 'A', rod); self.resolve_top(s)
        self.assertIn('artifact', s.engine._type_parts(s.engine._effective_card_data(s.state.cards[rod.object_id])['type_line'])[0])
        self.assertEqual(frozenset({'land'}), stack_targeting_source(s.engine, original).card_types)
        self.assertIsNone(self.resolve(s)); self.assertEqual(39, s.state.players['B'].life)
        self.finish(s, private)

    def test_copy_creation_fault_rolls_back_and_same_command_retries(self):
        from quorune.engine import CommanderEngine
        from quorune.errors import GameRuleError
        s = self.session(871090); copier = self.add(s.engine, 'Strionic Resonator')
        source = self.add(s.engine, 'Elvish Visionary', zone='hand')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='qualified-rollback-private')
        self.prepare(s, mana={'C': 3, 'G': 1}); self.checkpoint(s); self.cast_for(s, 'A', source, reserve={'C': 2}); self.resolve_top(s)
        original = s.state.stack[-1]; self.activate_target(s, copier, original.ref)
        original_copy = CommanderEngine._copy_stack_item; calls = []
        def fault(host, **kwargs):
            result = original_copy(host, **kwargs); calls.append(result.ref)
            raise GameRuleError('qualified copy rollback witness')
        with patch.object(CommanderEngine, '_copy_stack_item', fault):
            for _ in range(12):
                before = authoritative_state_hash(s.state); actor = s.pending_principals()[0]
                result = s.act(actor, {'action_id': 'pass'})
                if not result.ok:
                    self.assertEqual(before, authoritative_state_hash(s.state)); break
            else: self.fail('The copy mutation fault did not reach the command boundary')
        self.assertTrue(calls); self.assertTrue(s.state.cards[copier.object_id].tapped)
        self.assertTrue(s.act(actor, {'action_id': 'pass'}).ok); self.assertIsNone(self.resolve(s))
        self.assertEqual(0, sum(s.state.players['A'].mana_pool.values())); self.finish(s, private)

    def test_fresh_source_qualification_omission_mutant_is_killed(self):
        import quorune.target_predicates as predicates
        original = predicates.target_predicate_matches
        def omitted(host, group, row, **kwargs):
            if group.predicate == 'colorless_ability_source': return True
            return original(host, group, row, **kwargs)
        with patch('quorune.selection.targeting.target_predicate_matches', omitted):
            with self.assertRaises(AssertionError):
                self.test_actual_archaic_excludes_colored_source_and_copies_colorless_damage()



class PeregrineDynamoNativeTests(InheritedNativeFixture, unittest.TestCase):
    reject = recipients.TargetRecipientNativeTests.reject
    activate_target = QualifiedStackCopyNativeTests.activate_target
    choose_targets = QualifiedStackCopyNativeTests.choose_targets

    setUpClass = native_fixture.native_database_setup(
        filename='peregrine-dynamo.sqlite3',
        sources=('fixed-qualified-stack-copy-cards.json', 'scryfall-exact-lists.json', 'peregrine-dynamo-cards.json'),
        deck_name='Dynamo',
        commander='Sliver Hivelord',
        land='Generic Bound Plains',
    )

    def offers(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return tuple(row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))

    def test_dynamo_retargets_a_copy_of_a_departed_legendary_source_ability(self):
        game = self.session(11570710)
        dynamo = self.add(game.engine, "The Peregrine Dynamo")
        legend = self.add(game.engine, "Tawnos, Urza's Apprentice")
        first = self.add(game.engine, "Rod of Ruin", ref="dynamo-first-rod")
        second = self.add(game.engine, "Rod of Ruin", ref="dynamo-second-rod")
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        private = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="dynamo-private-unrelated")
        self.add(game.engine, "Fervor")
        self.assert_closed(game, dynamo)
        self.assert_closed(game, legend)
        self.prepare(game, mana={"C": 7, "U": 1, "R": 1})
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.activate_target(game, first, "B", reserve={"U": 1, "R": 1})
        first_ability = game.state.stack[-1]
        self.activate_target(game, second, "C", reserve={"U": 1, "R": 1})
        second_ability = game.state.stack[-1]
        self.activate_target(game, legend, first_ability.ref)
        original = game.state.stack[-1]
        (offer,) = self.offers(game, dynamo)
        self.assertEqual([original.ref], offer["target_schema"]["legal_refs"])
        self.reject(game, "A", {"action_id": offer["id"], "targets": [first_ability.ref], "pay": "auto"})
        self.activate_target(game, dynamo, original.ref)
        self.assertTrue(game.state.cards[dynamo.object_id].tapped)
        self.cast(game, "B", removal, [legend.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[legend.object_id].zone)
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        self.choose_targets(game, [second_ability.ref])
        original, copied = game.state.stack[-2:]
        self.assertEqual(legend.object_id, copied.source_object_id)
        self.assertEqual([first_ability.ref], original.targets)
        self.assertEqual([second_ability.ref], copied.targets)
        self.choose_targets(game, ["D"])
        self.choose_targets(game, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 39, 39, 38], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_dynamo_excludes_its_own_source_and_designated_commander(self):
        game = self.session(11570711)
        dynamo = self.add(game.engine, "The Peregrine Dynamo")
        legend = self.add(game.engine, "Tawnos, Urza's Apprentice")
        rod = self.add(game.engine, "Rod of Ruin")
        untap = self.add(game.engine, "Twiddle", seat="B", zone="hand")
        self.add(game.engine, "Fervor")
        self.prepare(game, mana={"C": 5, "U": 1, "R": 1})
        game.state.players["B"].mana_pool["U"] = 1
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.activate_target(game, rod, "B", reserve={"U": 1, "R": 1})
        self.activate_target(game, legend, game.state.stack[-1].ref)
        legend_ability = game.state.stack[-1].ref
        self.activate_target(game, dynamo, legend_ability)
        own_ability = game.state.stack[-1].ref
        self.cast(game, "B", untap, [dynamo.ref])
        decision = self.resolve(game)
        self.assertEqual("semantic.choice", decision.kind)
        result = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "untap"})
        (offer,) = self.offers(game, dynamo)
        self.assertEqual([legend_ability], offer["target_schema"]["legal_refs"])
        self.reject(game, "A", {"action_id": offer["id"], "targets": [own_ability], "pay": "auto"})
        self.assertFalse(game.state.cards[dynamo.object_id].tapped)
        self.replay(game, load=True)

        self.deck = DeckDefinition("Commander source", [
            DeckEntry("Tawnos, Urza's Apprentice", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Tawnos, Urza's Apprentice"])
        game = self.session(11570712)
        dynamo = self.add(game.engine, "The Peregrine Dynamo")
        rod = self.add(game.engine, "Rod of Ruin")
        self.add(game.engine, "Fervor")
        (legend,) = (game.state.cards[oid] for oid in game.state.players["A"].zones["command"]
                     if game.state.cards[oid].is_commander)
        game.engine.move_card(legend.object_id, "battlefield", reason="Prepare commander source", log=False)
        self.prepare(game, mana={"C": 4, "U": 1, "R": 1})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.activate_target(game, rod, "B", reserve={"U": 1, "R": 1})
        self.activate_target(game, legend, game.state.stack[-1].ref)
        self.assertFalse(self.offers(game, dynamo))
        self.reject(game, "A", {"action_id": "activate:" + dynamo.ref + ":ab2",
                                "targets": [game.state.stack[-1].ref], "pay": "auto"})
        self.replay(game, load=True)

    def test_dynamo_copies_a_legendary_cycling_ability_but_legacy_source_cannot_supply_commander_facts(self):
        from quorune.target_source import TARGETING_SOURCE_CONTEXT

        for version in (3, 2):
            with self.subTest(version=version):
                game = self.session(11570715 + version)
                dynamo = self.add(game.engine, "The Peregrine Dynamo")
                cycling = self.add(game.engine, "Ozolith, the Shattered Spire", zone="hand")
                private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="dynamo-private-cycle")
                self.assert_closed(game, dynamo)
                self.assert_closed(game, cycling)
                self.prepare(game, mana={"C": 3})
                game.state.ability_source_information_version = version
                game.state.config.semantic_policy = "trusted_only"
                self.checkpoint(game)
                (offer,) = self.offers(game, cycling)
                paid = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
                self.assertEqual("graveyard", game.state.cards[cycling.object_id].zone)
                original = game.state.stack[-1]
                binding = original.context[TARGETING_SOURCE_CONTEXT]
                self.assertEqual("hand", binding["zone"])
                self.assertIs(False if version == 3 else None, binding.get("is_commander"))
                hand = len(game.state.players["A"].zones["hand"])
                if version == 3:
                    self.activate_target(game, dynamo, original.ref)
                else:
                    self.assertFalse(self.offers(game, dynamo))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand + (2 if version == 3 else 1), len(game.state.players["A"].zones["hand"]))
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
                self.replay(game, load=True)

    def test_dynamo_exact_predicate_and_binding_require_complete_facts(self):
        from quorune.ability_source_information import DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_CAPABILITY as CAP
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.target_source import TargetingSource, TargetingSourceBinding

        game = self.session(11570720)
        source = self.add(game.engine, "The Peregrine Dynamo")
        self.assert_closed(game, source)
        (program,) = game.engine.semantics.programs_for_oracle(source.oracle_id, event="activate")
        deps = tuple(value for value in program.capability_dependencies if value != CAP)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + CAP, binding["blockers"])
        group = target_plan(program.target_schema).groups[0]
        original = TargetingSourceBinding("subject", "ref", "subject-incarnation", "hand", "A",
                                          "Legendary Artifact", (), is_commander=False)
        self.assertEqual(original, TargetingSourceBinding.from_dict(original.to_dict()))
        for malformed in (None, 0, "False"):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                TargetingSourceBinding.from_dict({**original.to_dict(), "is_commander": malformed})
        for kind in ("activated_ability", "triggered_ability"):
            item = StackItem(stack_id="subject", ref="S-subject", kind=kind, controller="A", label="Source")
            facts = original.facts()
            for current, expected in (
                (facts, True), (replace(facts, supertypes=frozenset()), False),
                (replace(facts, is_commander=True), False), (replace(facts, is_commander=None), False),
                (replace(facts, logical_object_id="acting"), False), (TargetingSource("ability"), False),
            ):
                row = {"zone": "stack", "category": "ability", "stack_item": item,
                       "ability_source_types": current.card_types, "ability_source_identity": current}
                self.assertEqual(expected, target_predicate_matches(
                    SimpleNamespace(), group, row, types=set(), supertypes=set(), colors=set(),
                    derived={}, source_incarnation="acting",
                ))


class PowerAdjustedStackTargetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name)
        fixture = path / "stack-target-cards.json"
        needed = {"Sliver Hivelord", "Generic Bound Plains", "Counterspell", "Grizzly Bears",
                  "Lightning Bolt", "Wyll's Reversal"}
        cards, rulings = {}, []
        for name in ("fixed-qualified-stack-copy-cards.json", "event-spell-copy-cards.json"):
            data = json.loads((ROOT / "tests/fixtures" / name).read_text(encoding="utf-8"))
            for row in data["cards"]:
                if row["name"] in needed:
                    cards[row["oracle_id"]] = row
            rulings.extend(data["rulings"])
        fixture.write_text(json.dumps({**data, "cards": list(cards.values()), "rulings": [
            row for row in rulings if row["oracle_id"] in cards
        ]}), encoding="utf-8")
        database = path / "stack-targets.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Power-adjusted stack targets", [
            DeckEntry("Sliver Hivelord", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Sliver Hivelord"])

    def test_power_adjusted_table_requires_the_complete_target_and_two_result_rows(self):
        from quorune.stack_target_change_model import matches_announced_stack_target

        card = self.db.lookup("Wyll's Reversal", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        admitted = compile_oracle_card(card, **options)
        self.assertEqual("exact", admitted.status, admitted.material_residuals)
        node, = admitted.faces[0].nodes
        self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
        self.assertIn("random.die.power_adjusted_stack_targets", node.capability_dependencies)
        for old, new in (("one or more targets", "a single target"), ("15+", "16+"), ("d20", "d12")):
            with self.subTest(variant=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

        self.assertFalse(matches_announced_stack_target(SimpleNamespace(kind="spell", targets=[])))
        self.assertTrue(matches_announced_stack_target(SimpleNamespace(kind="activated_ability", targets=["A"])))
        with patch("quorune.compiler.die_table_spell_faces.compile_die_table_spell_face", return_value=None):
            self.assertTrue(compile_oracle_card(card, **options).material_residuals)

    def test_power_adjusted_reselection_and_copy_use_the_ordered_native_choices_and_replay(self):
        from random import Random

        for expected in (14, 15):
            with self.subTest(result=expected):
                seed = next(n for n in range(894200, 894450)
                            if Random(f"{n}|S2|0|die-roll|A").randint(1, 20) == expected - 2)
                game = self.session(seed)
                self.add(game.engine, "Grizzly Bears")
                reversal = self.add(game.engine, "Wyll's Reversal", zone="hand")
                bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-witness")
                self.assert_closed(game, reversal)
                self.prepare(game, mana={"C": 2, "R": 1})
                game.state.players["B"].mana_pool["R"] = 1
                self.checkpoint(game)
                self.cast_for(game, "B", bolt, ["C"])
                original = game.state.stack[-1]
                self.cast_for(game, "A", reversal, [original.ref])
                self.assertEqual("S2", game.state.stack[-1].ref)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(["pilot:A"], game.pending_principals())
                roll, = [event for event in game.state.events if event.code == "die.roll"]
                self.assertEqual((expected - 2, 2, expected), (
                    roll.details["natural_result"], roll.details["modifier"], roll.details["result"],
                ))
                for viewer in ("B", "C", "D"):
                    self.assertIsNone(game.packet(f"pilot:{viewer}", full=True)["decision"])
                before = authoritative_state_hash(game.state)
                count = len(game.commands)
                for principal, targets in (("pilot:B", ["D"]), ("pilot:A", ["unoffered-target"])):
                    self.assertFalse(game.act(principal, {"action_id": "choose", "targets": targets}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertEqual(count, len(game.commands))

                game = self.replay(game, load=True)
                command = {"action_id": "choose", "targets": ["D"]} if expected == 15 else {"action_id": "choose"}
                outcome = scenario.accepted_action(self, game.act, "pilot:A", command)
                if expected == 15:
                    self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                    game = self.replay(game, load=True)
                    outcome = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose"})
                    retained, copied = game.state.stack
                    self.assertEqual((original.ref, "B", ["D"]), (retained.ref, retained.controller, retained.targets))
                    self.assertEqual(("spell_copy", "A", ["D"]), (copied.kind, copied.controller, copied.targets))
                else:
                    retained, = game.state.stack
                    self.assertEqual((original.ref, ["C"]), (retained.ref, retained.targets))
                self.assertIsNone(self.resolve(game))
                self.assertEqual((40, 34) if expected == 15 else (37, 40),
                                 (game.state.players["C"].life, game.state.players["D"].life))
                self.assertEqual(1, sum(event.code == "die.roll" for event in game.state.events))
                recipients.TargetRecipientNativeTests.finish(self, game, private)


_SCOPE_TEXT = (
    "Whenever you activate an ability of an artifact or creature that isn't a mana ability, "
    "this creature gets +1/+1 until end of turn."
)
_SCOPE_CAP = "trigger.event.artifact_or_creature_nonmana_activation"


class QualifiedNonmanaActivationCompilerTests(unittest.TestCase):
    def compile(self, text, registry=None):
        from test_fixed_activated_zone_change_costs import fixture_card

        card = fixture_card("Copper Reaction Witness", text, type_line="Artifact Creature — Construct")
        return compile_oracle_card(card, capability_registry=registry or load_default_capability_registry(),
                                   capability_profile="commander_review")

    def test_source_type_union_and_nonmana_trigger_keep_exact_scope(self):
        from quorune.native_rules import native
        from quorune.rules.nonmana_activation_copy import qualified_nonmana_activation_pump

        classifier = native.native_observed_nonmana_source_types
        for observers, expected in (
            ((False, False), []),
            ((True, False), ["artifact", "creature"]),
            ((False, True), ["creature", "land"]),
            ((True, True), ["artifact", "creature", "land"]),
        ):
            with self.subTest(observers=observers):
                self.assertEqual(expected, classifier(None, *observers))
                self.assertEqual(expected, classifier(
                    ["land", "enchantment", "creature", "artifact", "creature"], *observers,
                ))
                self.assertEqual([], classifier([], *observers))

        def witness():
            ir = self.compile(_SCOPE_TEXT)
            self.assertFalse(ir.material_residuals, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual({"all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "source_types", "op": "contains_any", "value": ["artifact", "creature"]},
            ]}, node.event_condition)
            self.assertEqual((qualified_nonmana_activation_pump(),), node.effects)
            self.assertIn(_SCOPE_CAP, node.capability_dependencies)

        with patch.object(native, "native_observed_nonmana_source_types", wraps=classifier) as classify:
            witness()
            classify.assert_any_call(None, True, False)
        with patch("quorune.compiler.nonmana_activation_copy.QUALIFIED_TRIGGER") as omitted:
            omitted.fullmatch.return_value = None
            with self.assertRaises(AssertionError):
                witness()

    def test_partial_subjects_and_withdrawn_authority_do_not_admit_the_trigger(self):
        from quorune.rules.capabilities import CapabilityRegistry

        for text in (
            _SCOPE_TEXT.replace("artifact or creature", "artifact or enchantment"),
            _SCOPE_TEXT.replace(" that isn't a mana ability", ""),
            _SCOPE_TEXT + " Change an unrepresented zone.",
        ):
            with self.subTest(text=text):
                self.assertTrue(self.compile(text).material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        record = next(row for row in raw["capabilities"] if row["id"] == _SCOPE_CAP)
        record.update(status="blocked", blockers=["Test withdraws qualified activation authority"])
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified("0" * 64)
        self.assertTrue(self.compile(_SCOPE_TEXT, registry).material_residuals)


class QualifiedNonmanaActivationNativeTests(InheritedNativeFixture, unittest.TestCase):
    observer_name = "Copper Reaction Witness"
    artifact_name = "Escrow Vessel"
    creature_artifact_name = "Escrow Sculpture"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "qualified-nonmana-activation.json"
        def record(identity, name, text, stats, *, types="Artifact Creature — Construct"):
            return {"oracle_id": "fixture:" + identity, "name": name,
                    "type_line": types, "oracle_text": text,
                    "cmc": 2, "mana_cost": "{2}", "layout": "normal",
                    "power": stats, "toughness": stats, "legalities": {"commander": "legal"}}
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            record("copper-reaction-witness", cls.observer_name, _SCOPE_TEXT, "2"),
            record("escrow-sculpture", cls.creature_artifact_name, "{1}, Sacrifice this creature: Draw a card.", "1"),
            record("escrow-vessel", cls.artifact_name, "{1}, Sacrifice this artifact: Draw a card.", None, types="Artifact"),
        ], "rulings": []}), encoding="utf-8")
        path = folder / "qualified-nonmana-activation.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/activation-paid-result-slot-cards.json",
            fixture,
        ], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Qualified activation witness")

    def activate_known_price(self, session, seat, source, *, sacrifice=False, reject_foreign=False):
        self.priority(session, seat)
        current = session.state.cards[source.object_id]
        abilities = session.engine._activated_abilities(current)
        ability = next(a for a in abilities if a.sacrifice_source == sacrifice and a.mana_ability != sacrifice)
        action_id = f"activate:{current.ref}:{ability.ability_id}"
        actions = session.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertTrue(any(entry["id"] == action_id for entry in actions), actions)
        request = {"action_id": action_id, "pay": "auto"}
        if reject_foreign:
            state = authoritative_state_hash(session.state)
            self.assertFalse(session.act("pilot:D", request).ok)
            self.assertEqual(state, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:" + seat, request)

    def test_only_committed_own_nonmana_permanent_activation_pumps_once_after_source_sacrifice(self):
        for name in dict.fromkeys((self.artifact_name, self.creature_artifact_name)):
            with self.subTest(name=name):
                session = self.session(6023)
                observer = self.add(session.engine, self.observer_name)
                own = self.add(session.engine, name, ref="own-activation-source")
                own.acquired_control_turn_count = -1
                opponent = self.add(session.engine, self.artifact_name, seat="B", ref="opponent-activation-source")
                mana = self.add(session.engine, "Forest", ref="activating-forest")
                secret = self.add(session.engine, "Boomerang", seat="D", zone="hand", ref="hidden-after-payment")
                self.assert_closed(session, observer)
                session.state.config.semantic_policy = "trusted_only"
                self.prepare(session, mana={"C": 4})
                session.state.players["B"].mana_pool["C"] = 2
                self.checkpoint(session)
                self.activate_known_price(session, "A", mana)
                self.assertFalse(session.state.stack)
                self.assertEqual(2, session.engine._numeric_stat(observer.object_id, "power"))
                self.activate_known_price(session, "A", own, sacrifice=True, reject_foreign=True)
                self.assertEqual("graveyard", session.state.cards[own.object_id].zone)
                self.assertEqual(1, sum(item.source_object_id == observer.object_id for item in session.state.stack))
                self.activate_known_price(session, "B", opponent, sacrifice=True)
                self.assertEqual(1, sum(item.source_object_id == observer.object_id for item in session.state.stack))
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual((3, 3), tuple(session.engine._numeric_stat(observer.object_id, field)
                                               for field in ("power", "toughness")))
                self.assertNotIn(secret.ref, json.dumps(session.packet("pilot:C", full=True)))
                self.replay(session, load=True)


class WeaverEnchantmentSourceCopyTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Weaver of Harmony"

    setUpClass = native_database_setup(
        filename="controlled-enchantment-source-copy.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "weaver-enchantment-stack-copy-cards.json",
        ),
        deck_name="Enchantment source copy",
        land="Generic Bound Plains",
    )

    def rejects(self, game, seat, response):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, response).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def command(self, game, seat, response):
        self.rejects(game, "D", response)
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, response)

    def activation(self, game, seat, source):
        self.priority(game, seat)
        legal = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        row, = (row for row in legal if row["id"].startswith(f"activate:{source.ref}:"))
        return row

    def activate(self, game, source, *, seat="A", **values):
        offer = self.activation(game, seat, source)
        self.command(game, seat, {"action_id":offer["id"], "pay":"auto", **values})
        return game.state.stack[-1]

    def test_actual_paid_departure_copy_retargets_and_keeps_anthem(self):
        from quorune.target_source import TARGETING_SOURCE_CONTEXT

        game = self.session(707_113_71)
        weaver = self.add(game.engine, self.source_name)
        friendly = self.add(game.engine, "Nyxborn Courser")
        hostile = self.add(game.engine, "Nyxborn Courser", seat="B", ref="weaver-hostile-courser")
        vanilla = self.add(game.engine, "Grizzly Bears")
        seal = self.add(game.engine, "Seal of Fire")
        opposing = self.add(game.engine, "Seal of Fire", seat="B", ref="weaver-opposing-seal")
        rod = self.add(game.engine, "Rod of Ruin")
        self.add(game.engine, "Fervor")
        private = self.add(game.engine, "Grizzly Bears", seat="C", zone="hand", ref="weaver-hidden-hand")
        for card in (weaver, seal, rod):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C":3, "G":1})
        power = lambda card: game.engine._numeric_stat(card.object_id,"power")
        self.assertEqual((2,3,2,2), tuple(power(card) for card in (weaver,friendly,hostile,vanilla)))
        rival = self.activate(game, opposing, seat="B", targets=["A"])
        non_enchantment = self.activate(game, rod, targets=["B"], reserve={"G":1})
        original = self.activate(game, seal, targets=["B"])
        self.assertEqual("graveyard", game.state.cards[seal.object_id].zone)
        source_facts = original.context[TARGETING_SOURCE_CONTEXT]
        self.assertIn("Enchantment", source_facts["type_line"])
        offer = self.activation(game, "A", weaver)
        self.assertEqual([original.ref], offer["target_schema"]["legal_refs"])
        before = dict(game.state.players["A"].mana_pool)
        for unavailable in (rival, non_enchantment):
            self.rejects(game,"A",{"action_id":offer["id"], "targets":[unavailable.ref], "pay":"auto"})
        self.assertFalse(game.state.cards[weaver.object_id].tapped)
        self.assertEqual(before, game.state.players["A"].mana_pool)
        self.activate(game, weaver, targets=[original.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        game = self.replay(game, load=True)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A",full=True)))
        self.rejects(game,"A",{"action_id":"choose","targets":[private.ref]})
        self.command(game,"A",{"action_id":"choose","targets":["C"]})
        old, copied = game.state.stack[-2:]
        self.assertEqual(["B"], old.targets)
        self.assertEqual(["C"], copied.targets)
        self.assertEqual((seal.object_id,old.semantic_key,source_facts),
                         (copied.source_object_id,copied.semantic_key,copied.context[TARGETING_SOURCE_CONTEXT]))
        self.assertTrue(game.state.cards[weaver.object_id].tapped)
        self.assertEqual(0,sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((38,37,38,40), tuple(game.state.players[seat].life for seat in "ABCD"))
        self.replay(game,load=True)

    def test_actual_changed_source_departure_and_reentry_revalidate_copy(self):
        from quorune.target_source import stack_targeting_source

        game = self.session(707_113_72)
        weaver = self.add(game.engine,self.source_name)
        bombardment = self.add(game.engine,"Goblin Bombardment")
        creature = self.add(game.engine,"Grizzly Bears")
        song = self.add(game.engine,"Song of the Dryads",zone="hand")
        bounce = self.add(game.engine,"Boomerang",zone="hand")
        self.add(game.engine,"Fervor")
        orrery = self.add(game.engine,"Vedalken Orrery")
        for card in (weaver,bombardment,song,orrery):
            self.assert_closed(game,card)
        scenario.prepare_checkpoint(self, game, mana={"C":3,"G":2,"R":1,"U":2})
        old_identity = bombardment.logical_object_id
        original = self.activate(game,bombardment,targets=["B"],cost_cards=[creature.ref])
        self.activate(game,weaver,targets=[original.ref])
        self.cast_for(game,"A",song,[bombardment.ref],reserve={"U":2,"R":1})
        self.resolve_top(game)
        original = next(item for item in game.state.stack if item.ref == original.ref)
        self.assertEqual(frozenset({"land"}),stack_targeting_source(game.engine,original).card_types)
        self.cast(game,"A",bounce,[bombardment.ref])
        self.resolve_top(game)
        self.cast(game,"A",game.state.cards[bombardment.object_id])
        self.resolve_top(game)
        returned = game.state.cards[bombardment.object_id]
        self.assertNotEqual(old_identity,returned.logical_object_id)
        self.assertIn("enchantment",game.engine._type_parts(game.engine._effective_card_data(returned)["type_line"])[0])
        original = next(item for item in game.state.stack if item.ref == original.ref)
        self.assertEqual(frozenset({"land"}),stack_targeting_source(game.engine,original).card_types)
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(event.code == "stack.copy" for event in game.state.events))
        self.assertEqual(39,game.state.players["B"].life)
        self.replay(game,load=True)

    def test_actual_channel_hand_source_copies_two_private_land_searches(self):
        from quorune.target_source import TARGETING_SOURCE_CONTEXT

        game = self.session(707_113_73)
        weaver = self.add(game.engine,self.source_name)
        tanuki = self.add(game.engine,"Greater Tanuki",zone="hand")
        first = self.add(game.engine,"Generic Bound Plains",zone="library",ref="weaver-channel-first")
        second = self.add(game.engine,"Generic Bound Plains",zone="library",ref="weaver-channel-second")
        self.add(game.engine,"Fervor")
        scenario.prepare_checkpoint(self, game, weaver, tanuki, mana={"C":2,"G":2})
        original = self.activate(game,tanuki,reserve={"G":1})
        fact = original.context[TARGETING_SOURCE_CONTEXT]
        self.assertEqual(("hand","graveyard"),(fact["zone"],game.state.cards[tanuki.object_id].zone))
        self.assertIn("Enchantment",fact["type_line"])
        self.assertEqual([original.ref],self.activation(game,"A",weaver)["target_schema"]["legal_refs"])
        self.activate(game,weaver,targets=[original.ref])
        self.assertEqual("search.fetch",self.resolve(game).kind)
        game = self.replay(game,load=True)
        for found in (first,second):
            for seat in "BCD":
                self.assertNotIn(found.ref,json.dumps(game.packet("pilot:" + seat,full=True)))
            self.command(game,"A",{"action_id":"choose","search_card":found.ref})
            arrived = game.state.cards[found.object_id]
            self.assertEqual(("battlefield","A",True),(arrived.zone,arrived.controller,arrived.tapped))
            if found is first:
                self.assertEqual("search.fetch",self.resolve(game).kind)
        self.assertEqual(0,sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.replay(game,load=True)

    def test_actual_paid_x_and_a_triggered_enchantment_source_stay_exact(self):
        game = self.session(707_113_74)
        weaver = self.add(game.engine,self.source_name)
        second = self.add(game.engine,self.source_name,ref="weaver-second-copy-source")
        helix = self.add(game.engine,"Helix Pinnacle")
        companion = self.add(game.engine,"Spirited Companion",zone="hand")
        self.add(game.engine,"Fervor")
        for card in (weaver,helix,companion):
            self.assert_closed(game,card)
        scenario.prepare_checkpoint(self, game, mana={"C":4,"G":2,"W":1})
        original = self.activate(game,helix,x=3,reserve={"G":2,"W":1})
        self.activate(game,weaver,targets=[original.ref])
        self.resolve_top(game)
        self.assertEqual((3,3),tuple(item.x_value for item in game.state.stack))
        self.assertEqual([helix.object_id,helix.object_id],[item.source_object_id for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6,game.state.cards[helix.object_id].counters["tower"])
        remaining = len(game.state.players["A"].zones["hand"])
        self.cast_for(game,"A",companion,reserve={"G":1})
        self.resolve_top(game)
        triggered, = game.state.stack
        self.assertEqual("triggered_ability",triggered.kind)
        self.activate(game,second,targets=[triggered.ref])
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(remaining+1,len(game.state.players["A"].zones["hand"]))
        self.assertEqual(0,sum(game.state.players["A"].mana_pool.values()))
        self.replay(game,load=True)

    def test_strict_closed_enchantment_qualification_and_compiler_mutation(self):
        from quorune.ability_source_information import (
            ENCHANTMENT_ABILITY_SOURCE_CAPABILITY, ENCHANTMENT_ABILITY_SOURCE_FILTER,
        )
        from quorune.rules.stack_spell_copy_shapes import qualified_stack_copy_runtime_dependencies

        card = self.db.lookup(self.source_name,fuzzy=False)

        def witness():
            ir = compile_oracle_card(card,capability_registry=self.registry,capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            spec = FixedQualifiedStackCopySpec("activated_or_triggered_ability","enchantment")
            activate, = (node for node in ir.faces[0].nodes if node.event == "activate")
            self.assertEqual(spec.effects,activate.effects)
            self.assertEqual(spec.target_schema,activate.target_schema)
            self.assertIn(ENCHANTMENT_ABILITY_SOURCE_CAPABILITY,activate.capability_dependencies)
            self.assertIn(ENCHANTMENT_ABILITY_SOURCE_CAPABILITY,qualified_stack_copy_runtime_dependencies(
                SimpleNamespace(effects=activate.effects,target_schema=activate.target_schema,handlers=()),
            ))
            malformed = {**spec.target_schema,"controller_relation":"opponent"}
            with self.assertRaises(ValueError):
                ability_source_filter_dependencies(malformed)
            group, = target_plan(spec.target_schema).groups
            self.assertEqual(ENCHANTMENT_ABILITY_SOURCE_FILTER,group.predicate)
            for kind, types, expected in (("activated_ability",("enchantment",),True),
                    ("triggered_ability",("creature","enchantment"),True),
                    ("triggered_ability",("artifact",),False),("spell",("enchantment",),False),
                    ("activated_ability",None,False)):
                item = StackItem(stack_id="subject",ref="S1",kind=kind,controller="A",label="Subject")
                row = {"zone":"stack","category":"ability","stack_item":item,"ability_source_types":types}
                self.assertEqual(expected,target_predicate_matches(
                    SimpleNamespace(),group,row,types=set(),supertypes=set(),colors=set(),derived={},
                ))

        witness()
        with patch("quorune.compiler.fixed_stack_spell_copy.fixed_qualified_stack_copy_template",return_value=None):
            with self.assertRaises(AssertionError):
                witness()


class RunicArmasaurNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename="runic-armasaur.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "runic-armasaur-cards.json",
        ),
        deck_name="Opposing nonmana activation",
    )

    def activate(self, game, seat, source, *, mana=False, targets=()):
        self.priority(game, seat)
        ability, = (ability for ability in game.engine._activated_abilities(game.state.cards[source.object_id])
                    if ability.mana_ability is mana)
        action = f"activate:{source.ref}:{ability.ability_id}"
        legal = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertTrue(any(row["id"] == action for row in legal))
        result = game.act("pilot:" + seat, {"action_id": action, "pay": "auto", "targets": list(targets)})
        self.assertTrue(result.ok, result.summary)

    def test_runic_armasaur_reads_opponents_committed_creature_and_land_activations_and_replays(self):
        for land in (False, True):
            with self.subTest(land=land):
                game = self.session(60220301 + int(land))
                observer = self.add(game.engine, "Runic Armasaur")
                player = "C" if land else "B"
                source = self.add(game.engine, "Evolving Wilds" if land else "Prodigal Pyromancer", seat=player)
                source.acquired_control_turn_count = -1
                mana = self.add(game.engine, "Llanowar Elves", seat=player)
                mana.acquired_control_turn_count = -1
                artifact = self.add(game.engine, "Mind Stone", seat=player)
                own_creature = self.add(game.engine, "Prodigal Pyromancer", ref="own-nonmana-creature")
                own_creature.acquired_control_turn_count = -1
                top = self.add(game.engine, "Forest", zone="library", ref="runic-private-draw")
                top.known_to = []
                top.revealed_to = []
                for card in (observer, source, mana, artifact, own_creature):
                    self.assert_closed(game, card)
                game.state.config.semantic_policy = "trusted_only"
                scenario.prepare_checkpoint(self, game, active=player, actor=player, mana={"C": 1})
                self.activate(game, player, mana, mana=True)
                self.assertEqual(0, self.trigger_count(game, observer))
                self.activate(game, player, artifact)
                self.assertEqual(0, self.trigger_count(game, observer))
                self.resolve_top(game)
                self.activate(game, "A", own_creature, targets=["D"])
                self.assertEqual(0, self.trigger_count(game, observer))
                self.resolve_top(game)
                self.activate(game, player, source, targets=() if land else ["D"])
                if land:
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                activating, triggered = game.state.stack
                self.assertEqual(("activated_ability", player), (activating.kind, activating.controller))
                self.assertEqual((observer.object_id, "A"), (triggered.source_object_id, triggered.controller))
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                self.assertEqual([activating.ref], [item.ref for item in game.state.stack if item.kind == "activated_ability"])
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:" + player, {"action_id": "choose", "choice": "apply"})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("hand", game.state.cards[top.object_id].zone)
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(top.ref, json.dumps(game.packet(viewer, full=True)))
                self.assertEqual([activating.ref], [item.ref for item in game.state.stack])
                self.replay(game, load=True)

    def test_runic_armasaur_rejects_changed_activation_qualifications_and_absent_native_grammar(self):
        from quorune.rules.nonmana_activation_copy import (
            OPPOSING_NONMANA_DRAW_CAPABILITY, opposing_nonmana_draw_condition, opposing_nonmana_draw_effect,
        )

        record = self.db.lookup("Runic Armasaur", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(OPPOSING_NONMANA_DRAW_CAPABILITY, node.capability_dependencies)
        self.assertEqual(opposing_nonmana_draw_condition(), node.event_condition)
        self.assertEqual((opposing_nonmana_draw_effect(),), tuple(node.effects))
        for old, nearby in (("an opponent", "a player"), ("a creature or land", "a creature or artifact"),
                            ("isn't a mana ability", "is a mana ability")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, nearby))
            with self.subTest(nearby=nearby):
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        with patch("quorune.compiler.nonmana_activation_copy.native.native_opponent_creature_or_land_nonmana_draw",
                   return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)


class HarshMentorNativeTests(InheritedNativeFixture, unittest.TestCase):
    activate = RunicArmasaurNativeTests.activate

    setUpClass = native_fixture.bound_native_database_setup(
        filename='harsh-mentor.sqlite3',
        sources=('bound-effect-program-cards.json', 'runic-armasaur-cards.json', 'harsh-mentor-cards.json'),
        deck_name='Committed opposing activations',
    )

    def test_harsh_mentor_uses_pre_payment_source_types_and_the_committed_opponent(self):
        from quorune.native_rules import native

        # 602.2b, 603.2, 605.1a: observe the committed activation above its
        # original ability, even when paying it sacrificed the battlefield source.
        for index, (name, source_type, player, targets) in enumerate((
            ("Mind Stone", "artifact", "B", ()), ("Prodigal Pyromancer", "creature", "C", ("D",)),
            ("Evolving Wilds", "land", "D", ()),
        )):
            with self.subTest(source=name):
                game = self.session(60220320 + index)
                mentor = self.add(game.engine, "Harsh Mentor", ref="mentor-observer")
                source = self.add(game.engine, name, seat=player, ref=f"mentor-source-{index}")
                mana = self.add(game.engine, "Llanowar Elves", seat=player, ref=f"mentor-mana-{index}")
                own = self.add(game.engine, "Prodigal Pyromancer")
                for card in (source, mana, own):
                    card.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game, mentor, active=player, actor=player, mana={"C": 1})
                self.activate(game, player, mana, mana=True)
                self.assertEqual(0, self.trigger_count(game, mentor))
                self.activate(game, "A", own, targets=["B"])
                self.assertEqual(0, self.trigger_count(game, mentor))
                self.resolve_top(game)
                life = {seat: row.life for seat, row in game.state.players.items()}
                with patch.object(native, "native_observed_nonmana_source_types",
                                  wraps=native.native_observed_nonmana_source_types) as classify:
                    self.activate(game, player, source, targets=targets)
                    classify.assert_any_call([source_type], True, True)
                if name != "Prodigal Pyromancer":
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                activating, triggered = game.state.stack
                self.assertEqual(("activated_ability", player), (activating.kind, activating.controller))
                self.assertEqual((mentor.object_id, "A", []), (triggered.source_object_id, triggered.controller, triggered.targets))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual([activating.ref], [item.ref for item in game.state.stack])
                self.assertEqual({seat: amount - (2 if seat == player else 0) for seat, amount in life.items()},
                                 {seat: row.life for seat, row in game.state.players.items()})
                self.replay(game, load=True)

    def test_harsh_mentor_kills_compiler_damage_amount_mutation(self):
        from quorune.rules.nonmana_activation_copy import OPPOSING_NONMANA_DAMAGE_CAPABILITY

        record = self.db.lookup("Harsh Mentor", fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        result = {"op": "damage", "source": "$source", "target": "$context.player", "amount": 2}

        def witness():
            oracle = compile_oracle_card(record, **opts)
            self.assertEqual("exact", oracle.status, oracle.material_residuals)
            node, = oracle.faces[0].nodes
            self.assertIn(OPPOSING_NONMANA_DAMAGE_CAPABILITY, node.capability_dependencies)
            self.assertEqual((result,), tuple(node.effects))

        witness()
        # A well-formed damage result must still deal exactly the printed two.
        with patch("quorune.compiler.nonmana_activation_copy.opposing_nonmana_damage_effect",
                   return_value={**result, "amount": 3}), self.assertRaises(AssertionError):
            witness()

    def test_harsh_mentor_rejects_changed_source_scope_and_native_grammar_withdrawal(self):
        from quorune.rules.nonmana_activation_copy import OPPOSING_NONMANA_DAMAGE_CAPABILITY

        record = self.db.lookup("Harsh Mentor", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(OPPOSING_NONMANA_DAMAGE_CAPABILITY, node.capability_dependencies)
        self.assertEqual({"all": [
            {"field": "player", "op": "ne", "value": "$source.controller"},
            {"field": "source_types", "op": "contains_any", "value": ["artifact", "creature", "land"]},
        ]}, node.event_condition)
        for old, new in (("on the battlefield", "in a graveyard"), ("an opponent", "a player"),
                         ("damage to that player", "damage to each opponent")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        with patch("quorune.compiler.nonmana_activation_copy.native.native_opponent_battlefield_nonmana_activation_damage",
                   return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_p1_w5_immolation_shaman_and_void_mirror_replay(self):
        import json, tempfile
        from pathlib import Path
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.rules.spell_cast_events import SpellCastEvent, SpellCastEventError
        from quorune.semantics import SemanticRegistry

        shaman_rec = {
            "oracle_id": "4e1c0f82-9a10-4b21-8c33-112233445571",
            "name": "Immolation Shaman",
            "mana_cost": "{1}{R}",
            "cmc": 2.0,
            "type_line": "Creature \u2014 Lizard Shaman",
            "oracle_text": (
                "Whenever an opponent activates an ability of an artifact, creature, or land that isn't a mana ability, "
                "this creature deals 1 damage to that player.\n"
                "{3}{R}{R}: This creature gets +3/+3 and gains menace until end of turn."
            ),
            "power": "1", "toughness": "3", "loyalty": None, "defense": None,
            "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2019-01-25",
        }
        mirror_rec = {
            "oracle_id": "9b2a4d11-7e30-4f88-a101-223344556672",
            "name": "Void Mirror",
            "mana_cost": "{2}",
            "cmc": 2.0,
            "type_line": "Artifact",
            "oracle_text": "Whenever a player casts a spell, if no colored mana was spent to cast it, counter that spell.",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": [], "color_identity": [], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2021-06-18",
        }
        zero_spell = {
            "oracle_id": "11111111-2222-3333-4444-555555550001",
            "name": "Fixture Zero Relic",
            "mana_cost": "{0}",
            "cmc": 0.0,
            "type_line": "Artifact",
            "oracle_text": "",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": [], "color_identity": [], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2021-06-18",
        }
        red_spell = {
            "oracle_id": "11111111-2222-3333-4444-555555550002",
            "name": "Fixture Red Relic",
            "mana_cost": "{R}",
            "cmc": 1.0,
            "type_line": "Artifact",
            "oracle_text": "",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2021-06-18",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fj = Path(tmp) / "p1-w5.json"
            fj.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data", "schema_version": 1,
                "cards": [shaman_rec, mirror_rec, zero_spell, red_spell], "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "p1-w5.sqlite3"
            from test_fixed_counter_event_triggers import ROOT, build_fixture_database
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/runic-armasaur-cards.json",
                ROOT / "tests/fixtures/harsh-mentor-cards.json",
                fj,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                for name in ("Immolation Shaman", "Void Mirror"):
                    rec = local_db.lookup(name)
                    ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                    prog = compile_best_available_card_program(
                        local_db, rec, semantic_registry=SemanticRegistry(),
                        capability_registry=self.registry, capability_profile="commander_review",
                    )
                    binding = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                    self.assertTrue(binding["strict_capability_ready"], (name, binding))
                    self.assertEqual("capability_closed", binding["trust_basis"], name)
                    self.assertEqual([], binding["blockers"], name)

                # Fail-closed negative checks.
                shaman_orig = local_db.lookup("Immolation Shaman")
                bad_shaman = replace(shaman_orig, oracle_text=shaman_orig.oracle_text.replace("1 damage", "3 damage"))
                self.assertNotEqual("exact", compile_oracle_card(bad_shaman, capability_registry=self.registry).status)
                mirror_orig = local_db.lookup("Void Mirror")
                bad_mirror = replace(mirror_orig, oracle_text=mirror_orig.oracle_text.replace("no colored mana", "only colored mana"))
                self.assertNotEqual("exact", compile_oracle_card(bad_mirror, capability_registry=self.registry).status)
                with self.assertRaises(SpellCastEventError):
                    SpellCastEvent(
                        schema_version=7, card_ref="c", object_id="o", logical_object_id="o@0",
                        controller="A", origin="hand", stack_ref="S1", types=("artifact",),
                        mana_value=0.0, owner="A", active_player="A", caster_spell_number=1,
                        kicked=False, has_x_cost=False, has_adventure=False, keywords=(),
                        phase="precombat_main", targets=(), creature_target_controllers=(),
                        mana_spent_total=0, no_colored_mana_spent=False,
                    )

                with patch.object(self, "db", local_db):
                    # --- Immolation Shaman live behavioral test (1 damage, mana=0, self=0, replay OK) ---
                    game = self.session(60220901)
                    register_generated_programs(
                        local_db, game.engine.semantics, (shaman_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    shaman = self.add(game.engine, "Immolation Shaman", ref="shaman-observer")
                    source = self.add(game.engine, "Mind Stone", seat="B", ref="shaman-source")
                    mana = self.add(game.engine, "Llanowar Elves", seat="B", ref="shaman-mana")
                    own = self.add(game.engine, "Prodigal Pyromancer", seat="A", ref="shaman-own")
                    for card in (source, mana, own):
                        card.acquired_control_turn_count = -1
                    scenario.prepare_checkpoint(self, game, active="B", actor="B", mana={"C": 1})
                    self.activate(game, "B", mana, mana=True)
                    self.assertEqual(0, self.trigger_count(game, shaman))
                    self.activate(game, "A", own, targets=["B"])
                    self.assertEqual(0, self.trigger_count(game, shaman))
                    self.resolve_top(game)
                    life_before = game.state.players["B"].life
                    self.activate(game, "B", source, targets=())
                    self.assertEqual(1, self.trigger_count(game, shaman))
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertEqual(life_before - 1, game.state.players["B"].life)
                    self.replay(game, load=True)

                    # --- Void Mirror live behavioral test (colored survives, {0} and {C} countered, replay OK) ---
                    mg = self.session(60220902)
                    register_generated_programs(
                        local_db, mg.engine.semantics, (mirror_orig,),
                        trust_level="trusted", capability_registry=self.registry,
                        capability_profile="commander_review",
                        promote_exact_runtime_handlers=True, promote_exact_effect_programs=True,
                    )
                    mirror = self.add(mg.engine, "Void Mirror", seat="A", ref="void-mirror")
                    free_card = self.add(mg.engine, "Fixture Zero Relic", seat="B", zone="hand", ref="zero-relic")
                    colorless_card = self.add(mg.engine, "Fixture Zero Relic", seat="B", zone="hand", ref="colorless-relic")
                    colored_card = self.add(mg.engine, "Fixture Red Relic", seat="B", zone="hand", ref="red-relic")
                    scenario.prepare_checkpoint(self, mg, active="B", actor="B", mana={"R": 1})
                    def cast_card(session, seat, card_obj):
                        actions = session.state.pending_decision.payload_by_actor[seat]["legal"]["actions"]
                        entry = next(
                            row for row in actions
                            if row.get("action") == "cast" and row.get("card") == card_obj.ref
                        )
                        res = session.act(f"pilot:{seat}", {"action_id": entry["id"], "targets": [], "pay": "auto"})
                        self.assertTrue(res.ok, res.summary)

                    # Colored spell ({R}) must NOT trigger Void Mirror and resolves to battlefield.
                    cast_card(mg, "B", colored_card)
                    self.assertEqual(0, self.trigger_count(mg, mirror))
                    self.resolve_top(mg)
                    self.assertEqual("battlefield", mg.state.cards[colored_card.object_id].zone)
                    mg = self.replay(mg, load=True)
                    # Free spell ({0}, zero colored mana spent) triggers Void Mirror and is countered -> graveyard.
                    cast_card(mg, "B", free_card)
                    self.assertEqual(1, self.trigger_count(mg, mirror))
                    self.resolve_top(mg)
                    self.assertEqual("graveyard", mg.state.cards[free_card.object_id].zone)
                    mg = self.replay(mg, load=True)
                    # Mind Stone ({2}) cast with {C}{C} (no colored mana) triggers Void Mirror and is countered.
                    mind_stone = self.add(mg.engine, "Mind Stone", seat="B", zone="hand", ref="mind-stone-cast")
                    scenario.prepare_checkpoint(self, mg, active="B", actor="B", mana={"C": 2})
                    cast_card(mg, "B", mind_stone)
                    self.assertEqual(1, self.trigger_count(mg, mirror))
                    self.resolve_top(mg)
                    self.assertEqual("graveyard", mg.state.cards[mind_stone.object_id].zone)
                    self.replay(mg, load=True)
            finally:
                local_db.close()
