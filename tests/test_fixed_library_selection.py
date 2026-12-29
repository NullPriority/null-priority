from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

from common import ROOT, keep_all, load_assets, make_session
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import write_fixture_card_subset
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.carddb import CardRecord
from quorune.compiler.fixed_library_selection_templates import (
    FIXED_LIBRARY_SELECTION_CAPABILITY,
    FIXED_LIBRARY_SELECTION_MECHANIC,
    fixed_library_selection_effect_template,
)
from quorune.compiler.program_generation import register_generated_programs
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.library_selection_capability_shapes import (
    fixed_library_selection_node_capabilities,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database
from scripts.compact_ci_dependencies import read_card_fixture
import test_bound_effect_programs as bound_witnesses
from quorune.semantic_runtime import LibrarySelectionIntent
from quorune.semantics import SemanticProgram
from common import assert_saved_fixture_replay
from engine_advance_support import (
    clear_engine_priority,
    keep_all_and_clear_pending,
    reset_session_checkpoint_and_logs,
)


REGISTRY_PATH = (
    Path(__file__).parents[1]
    / "quorune"
    / "rules"
    / "capability-registry.json"
)


def base_record() -> CardRecord:
    return minimal_card_record(
        oracle_id="fixture:fixed-library-selection",
        name="Fixed Library Selection",
        mana_cost="{2}{U}",
        mana_value=3.0,
        type_line="Sorcery",
        oracle_text=(
            "Look at the top three cards of your library. Put one of them "
            "into your hand and the rest into your graveyard."
        ),
        colors=("U",),
        color_identity=("U",),
    )


def nested_effects(value):
    found = []
    if isinstance(value, dict):
        if value.get("op"):
            found.append(value)
        for child in value.values():
            found.extend(nested_effects(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            found.extend(nested_effects(child))
    return found


class LibrarySelectionPredicateNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    add = bound_witnesses.BoundEffectProgramRuntimeTests.add
    ready = bound_witnesses.BoundEffectProgramRuntimeTests.ready
    checkpoint = bound_witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound_witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = bound_witnesses.BoundEffectProgramRuntimeTests.replay
    session = bound_witnesses.BoundEffectProgramRuntimeTests.session

    setUpClass = native_fixture.bound_native_database_setup(
        filename='library-predicate.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'library-selection-predicate-cards.json',
            'controlled-transformed-permanent-static-count-cards.json',
        ),
        deck_name='Library predicate witness',
        land_count=10,
    )

    tearDownClass = native_database_teardown()

    def test_original_relentless_pursuit_offers_and_commits_both_independent_slots(self):
        session = self.session(3640701)
        engine = session.engine
        for oid in tuple(session.state.players['A'].zones['library']):
            engine.move_card(oid, 'outside', log=False)
        creature = self.add(engine, 'Generic Bound Body', zone='library', ref='slot-creature')
        land = self.add(engine, 'Generic Bound Plains', zone='library', ref='slot-land')
        other_creature = self.add(engine, 'Generic Bound Body', zone='library', ref='slot-other-creature')
        instant = self.add(engine, 'Generic Bound Growth', zone='library', ref='slot-instant')
        spell = self.add(engine, 'Relentless Pursuit', zone='hand', ref='original-slot-pursuit')
        program = compile_best_available_card_program(self.db, self.db.lookup(spell.printed_name),
            semantic_registry=SemanticRegistry(), capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        action = self.ready(session, spell, {'G': 3, 'C': 3})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        self.replay(session, load=True)
        before = session.state.to_dict()
        for principal, selected, remainder in (
            ('pilot:B', [creature.ref, land.ref], [other_creature.ref, instant.ref]),
            ('pilot:A', [creature.ref, other_creature.ref], [land.ref, instant.ref]),
            ('pilot:A', [creature.ref, creature.ref], [land.ref, other_creature.ref, instant.ref]),
        ):
            self.assertFalse(session.act(principal, {'action_id': 'choose',
                'cards': {'hand': selected, 'graveyard': remainder}}).ok)
            self.assertEqual(before, session.state.to_dict())
        self.assertTrue(session.act('pilot:A', {'action_id': 'choose',
            'cards': {'hand': [creature.ref, land.ref], 'graveyard': [other_creature.ref, instant.ref]}}).ok)
        self.assertIsNone(self.resolve(session))
        for card in (creature, land):
            self.assertEqual('hand', session.state.cards[card.object_id].zone)
        for card in (other_creature, instant):
            self.assertEqual('graveyard', session.state.cards[card.object_id].zone)
        for seat in 'BCD':
            self.assertNotIn('hand', session.packet('pilot:'+seat, full=True)['state']['players']['A'])
        self.replay(session, load=True)

    def test_original_frontier_seeker_selects_mount_creature_and_keeps_private_remainder(self):
        session = self.session(3640702)
        engine = session.engine
        for oid in tuple(session.state.players['A'].zones['library']):
            engine.move_card(oid, 'outside', log=False)
        mount = self.add(engine, 'Trained Arynx', zone='library', ref='qualified-library-mount')
        creature = self.add(engine, 'Generic Bound Body', zone='library', ref='qualified-library-nonmount')
        land = self.add(engine, 'Generic Bound Plains', zone='library', ref='qualified-library-plains')
        instant = self.add(engine, 'Generic Bound Growth', zone='library', ref='qualified-library-instant')
        other = self.add(engine, 'Generic Bound Body', zone='library', ref='qualified-library-other')
        source = self.add(engine, 'Frontier Seeker', zone='hand', ref='original-frontier-seeker')
        program = compile_best_available_card_program(self.db, self.db.lookup(source.printed_name),
            semantic_registry=SemanticRegistry(), capability_registry=self.registry, capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        action = self.ready(session, source, {'W': 3, 'C': 3})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        for seat in 'BCD':
            packet = json.dumps(session.packet('pilot:'+seat, full=True))
            for card in (mount, creature, land, instant, other):
                self.assertNotIn(card.ref, packet)
        self.replay(session, load=True)
        before = session.state.to_dict()
        for principal, selected in (('pilot:B', mount.ref), ('pilot:A', creature.ref), ('pilot:A', instant.ref)):
            self.assertFalse(session.act(principal, {'action_id': 'choose', 'cards': [selected]}).ok)
            self.assertEqual(before, session.state.to_dict())
        self.assertTrue(session.act('pilot:A', {'action_id': 'choose', 'cards': [mount.ref]}).ok)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('hand', session.state.cards[mount.object_id].zone)
        self.assertEqual({card.object_id for card in (creature, land, instant, other)},
            set(session.state.players['A'].zones['library']))
        self.replay(session, load=True)


    def _cast_library_choice_creature(self, seed, card_names):
        session = self.session(seed)
        engine = session.engine
        for oid in tuple(session.state.players['A'].zones['library']):
            engine.move_card(oid, 'outside', log=False)
        library = tuple(
            self.add(engine, name, zone='library', ref=f'pest-library-{i}')
            for i, name in enumerate(card_names)
        )
        source = self.add(engine, 'Overgrown Pest', zone='hand', ref='printed-overgrown-pest')
        program = compile_best_available_card_program(
            self.db, self.db.lookup(source.printed_name), semantic_registry=SemanticRegistry(),
            capability_registry=self.registry, capability_profile='commander_review',
        )
        self.assertTrue(bind_card_program_runtime(
            program, capability_registry=self.registry, profile='commander_review',
        )['strict_capability_ready'])
        action = self.ready(session, source, {'G': 1, 'C': 2})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
        return session, library

    def test_original_overgrown_pest_reveals_only_one_qualifying_pinned_card_and_replays(self):
        session, library = self._cast_library_choice_creature(
            3640703,
            ('Generic Bound Plains', 'Generic Bound Body', 'Generic Bound Plains',
             'Kessig Prowler // Sinuous Predator', 'Bala Ged Recovery // Bala Ged Sanctuary', 'Graf Rats'),
        )
        outside, single_faced, land, nonmodal, modal, meld = library
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        offer = session.packet('pilot:A', full=True)['decision']
        schema = offer['legal_actions'][0]['choice_schema']
        self.assertEqual({card.ref for card in (land, nonmodal, modal, meld)}, set(schema['legal_refs']))
        for seat in 'BCD':
            projected = json.dumps(session.packet('pilot:' + seat, full=True))
            self.assertTrue(all(card.ref not in projected for card in library))
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        for principal, cards in (
            ('pilot:B', [meld.ref]),
            ('pilot:A', [outside.ref]),
            ('pilot:A', [single_faced.ref]),
            ('pilot:A', [land.ref, modal.ref]),
            ('pilot:A', {'hand': [meld.ref], 'bottom': []}),
        ):
            rejected = scenario.rejected_action(self, session.act, principal, {'action_id': 'choose', 'cards': cards})
            self.assertEqual(before, authoritative_state_hash(session.state))
        chosen = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'cards': [meld.ref]})
        self.assertIsNone(self.resolve(session))
        self.assertEqual('hand', session.state.cards[meld.object_id].zone)
        ids = session.state.players['A'].zones['library']
        self.assertEqual(outside.object_id, ids[-1])
        self.assertEqual({card.object_id for card in library if card is not meld}, set(ids))
        event = next(event for event in reversed(session.state.events) if event.code == 'library.selection')
        self.assertEqual([meld.ref], list(event.details['objects']))
        self.assertEqual(4, event.details['remainder_count'])
        self.replay(session, load=True)

    def test_original_overgrown_pest_can_decline_or_bottom_a_short_no_match_library(self):
        for names, selectable in (
            (('Generic Bound Body', 'Generic Bound Plains'), True),
            (('Generic Bound Body', 'Generic Bound Growth'), False),
        ):
            with self.subTest(selectable=selectable):
                session, library = self._cast_library_choice_creature(3640704, names)
                pending = self.resolve(session)
                if selectable:
                    self.assertEqual('semantic.choice', pending.kind)
                    self.assertTrue(session.act('pilot:A', {'action_id': 'choose', 'cards': []}).ok)
                    self.assertIsNone(self.resolve(session))
                else:
                    self.assertIsNone(pending)
                self.assertEqual({card.object_id for card in library},
                                 set(session.state.players['A'].zones['library']))
                event = next(event for event in reversed(session.state.events) if event.code == 'library.selection')
                self.assertEqual([], list(event.details['objects']))
                self.assertEqual(2, event.details['remainder_count'])
                self.replay(session, load=True)


class FixedLibrarySelectionCompilerTests(unittest.TestCase):
    def test_card_qualifiers_and_optional_slots_preserve_independent_meaning(self):
        for phrase, expected in (
            ('nonland', {'excluded_types': ['land']}),
            ('artifact creature', {'types_all': ['artifact', 'creature']}),
            ('Mount creature', {'types_any': ['creature'], 'subtypes_any': ['mount']}),
            ('non-Saga permanent', {'excluded_subtypes': ['saga']}),
        ):
            with self.subTest(phrase=phrase):
                template = fixed_library_selection_effect_template(
                    'Look at the top three cards of your library. You may reveal a '+phrase+
                    ' card from among them and put it into your hand. Put the rest on the bottom of your library in any order.')
                self.assertIsNotNone(template)
                predicate = template.predicate_groups[0][0]
                for field, values in expected.items():
                    self.assertEqual(values, predicate[field])
                self.assertTrue(fixed_library_selection_node_capabilities(
                    effects=template.compiled()[1], target_schema=None, mechanic_ids=template.compiled()[3]))
        template = fixed_library_selection_effect_template(
            'Reveal the top four cards of your library. You may put a creature card and/or a land card '
            'from among them into your hand. Put the rest into your graveyard.')
        self.assertEqual('optional_slots', template.selection_policy)
        self.assertEqual(2, template.maximum)
        self.assertEqual(2, len(template.predicate_groups))
        self.assertEqual(['creature'], template.predicate_groups[0][0]['types_any'])
        self.assertEqual(['land'], template.predicate_groups[1][0]['types_any'])

    def test_land_or_double_faced_library_shape_requires_private_optional_reveal_and_random_bottom(self):
        from copy import deepcopy

        text = ('Look at the top five cards of your library. You may reveal a land or double-faced card '
                'from among them and put that card into your hand. Put the rest on the bottom of your library '
                'in a random order.')
        template = fixed_library_selection_effect_template(text)
        effect = template.compiled()[1][0]
        def capabilities(value):
            return fixed_library_selection_node_capabilities(
                effects=(value,), target_schema=None, mechanic_ids=(FIXED_LIBRARY_SELECTION_MECHANIC,),
            )
        self.assertEqual((FIXED_LIBRARY_SELECTION_CAPABILITY,), capabilities(effect))
        for fields in (
            {'public_reveal': True}, {'selected_reveal': False}, {'remainder_order': 'chosen'},
            {'maximum': 2}, {'look_count': True},
        ):
            with self.subTest(fields=fields):
                self.assertEqual((), capabilities({**effect, **fields}))
        malformed = deepcopy(effect)
        malformed['predicate_groups'][0][1]['double_faced_card'] = 1
        self.assertEqual((), capabilities(malformed))
        self.assertIsNone(fixed_library_selection_effect_template(text.replace('double-faced', 'two-faced')))

    def test_unknown_library_qualifiers_fail_closed_and_real_subtypes_remain_literal(self):
        for phrase in ('double-faced', 'creature with flying', 'card with the chosen name', 'invented magic qualifier'):
            with self.subTest(phrase=phrase):
                self.assertIsNone(fixed_library_selection_effect_template(
                    'Look at the top three cards of your library. You may reveal a '+phrase+
                    ' card from among them and put it into your hand. Put the rest on the bottom of your library in any order.'))
        for phrase, subtype in (('Elf', 'elf'), ('Tyvar', 'tyvar'), ('Lesson', 'lesson'), ('Time Lord', 'time lord')):
            template = fixed_library_selection_effect_template(
                'Look at the top three cards of your library. You may reveal a '+phrase+
                ' card from among them and put it into your hand. Put the rest on the bottom of your library in any order.')
            self.assertEqual([subtype], template.predicate_groups[0][0]['subtypes_any'])

    def test_slot_priority_and_unrepresented_subtype_descriptor_mutants_are_killed(self):
        import copy
        from quorune.compiler import fixed_library_selection_templates as templates
        text = ('Reveal the top four cards of your library. You may put a creature card and/or '
            'a land card from among them into your hand. Put the rest into your graveyard.')
        def assert_two_slots():
            self.assertEqual('optional_slots', fixed_library_selection_effect_template(text).selection_policy)
        assert_two_slots()
        with patch.object(templates, '_optional_slots_shape', return_value=None):
            with self.assertRaises(AssertionError):
                assert_two_slots()
        effect = fixed_library_selection_effect_template(text).compiled()[1][0]
        bad = copy.deepcopy(effect)
        bad['predicate_groups'][0][0]['types_any'] = []
        bad['predicate_groups'][0][0]['subtypes_any'] = ['creature card']
        self.assertFalse(fixed_library_selection_node_capabilities(effects=(bad,), target_schema=None,
            mechanic_ids=(FIXED_LIBRARY_SELECTION_MECHANIC,)))

    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()
        cls.base = base_record()

    def record(self, name: str, text: str, type_line: str) -> CardRecord:
        return replace(
            self.base,
            oracle_id=f"fixture:{name.casefold().replace(' ', '-')}",
            name=name,
            oracle_text=text,
            type_line=type_line,
        )

    def compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_compiles_fixed_library_selection_across_spell_activation_trigger_and_modal_contexts(self):
        instruction = (
            "Look at the top three cards of your library. You may reveal a "
            "creature or land card from among them and put it into your hand. "
            "Put the rest on the bottom of your library in any order."
        )
        fixtures = (
            self.record("Selection Spell", instruction, "Sorcery"),
            self.record(
                "Selection Activation",
                f"{{2}}, {{T}}: {instruction}",
                "Artifact",
            ),
            self.record(
                "Selection Trigger",
                f"When this artifact enters, {instruction}",
                "Artifact",
            ),
            self.record(
                "Selection Modal",
                f"Choose one —\n• {instruction}\n• Draw a card.",
                "Sorcery",
            ),
        )
        for record in fixtures:
            with self.subTest(card=record.name):
                ir = self.compile(record)
                self.assertEqual("exact", ir.status)
                nodes = [node for face in ir.faces for node in face.nodes]
                effects = [
                    effect
                    for node in nodes
                    for effect in nested_effects(
                        {"effects": node.effects, "target": node.target_schema}
                    )
                    if effect.get("op") == "fixed_library_selection"
                ]
                self.assertEqual(1, len(effects))
                self.assertTrue(
                    any(
                        FIXED_LIBRARY_SELECTION_CAPABILITY
                        in node.capability_dependencies
                        for node in nodes
                    )
                )

    def test_unsupported_library_selection_grammar_remains_residual(self):
        variants = (
            "Look at the top X cards of your library. Put one into your hand and the rest into your graveyard.",
            "Look at the top three cards of target player's library. Put one into your hand and the rest into their graveyard.",
            "Look at the top three cards of your library. You may put a creature card with mana value 2 or less from among them into your hand. Put the rest on the bottom of your library in any order.",
            "Look at the top three cards of your library. Put a creature card onto the battlefield and the rest into your graveyard.",
            "Look at the top three cards of your library. Put one into your hand and the rest into your graveyard. You gain 3 life.",
            *(
                f"Look at the top four cards of your library. You may reveal a non{kind}, non{kind} card "
                "from among them and put it into your hand. Put the rest on the bottom of your library in any order."
                for kind in ("land", "creature", "artifact", "enchantment", "instant", "sorcery", "battle", "planeswalker")
            ),
        )
        for index, text in enumerate(variants):
            with self.subTest(text=text):
                ir = self.compile(
                    replace(
                        self.base,
                        oracle_id=f"fixture:unsupported-selection-{index}",
                        oracle_text=text,
                    )
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_library_selection_shape_and_compiler_mutants_are_killed(self):
        template = fixed_library_selection_effect_template(
            self.base.oracle_text
        )
        self.assertIsNotNone(template)
        _template_id, effects, target, mechanics = template.compiled()
        self.assertEqual(
            (FIXED_LIBRARY_SELECTION_CAPABILITY,),
            fixed_library_selection_node_capabilities(
                effects=effects,
                target_schema=target,
                mechanic_ids=mechanics,
            ),
        )
        for mutated, mutated_target, mutated_mechanics in (
            (({**effects[0], "look_count": True},), None, mechanics),
            (({**effects[0], "player": "$target.0"},), None, mechanics),
            (({**effects[0], "extra": 1},), None, mechanics),
            (effects, {"zones": ["player"]}, mechanics),
            (effects, None, ()),
        ):
            with self.subTest(effects=mutated):
                self.assertEqual(
                    (),
                    fixed_library_selection_node_capabilities(
                        effects=mutated,
                        target_schema=mutated_target,
                        mechanic_ids=mutated_mechanics,
                    ),
                )
        subtype_template = fixed_library_selection_effect_template(
            "Look at the top three cards of your library. You may reveal a "
            "Goblin card from among them and put it into your hand. Put the "
            "rest into your graveyard."
        )
        self.assertIsNotNone(subtype_template)
        _template_id, subtype_effects, target, mechanics = (
            subtype_template.compiled()
        )
        predicate = dict(subtype_effects[0]["predicate_groups"][0][0])
        predicate["excluded_subtypes"] = ["elf"]
        represented = dict(subtype_effects[0])
        represented["predicate_groups"] = [[dict(predicate)]]
        self.assertEqual((FIXED_LIBRARY_SELECTION_CAPABILITY,),
            fixed_library_selection_node_capabilities(effects=(represented,),
                target_schema=target, mechanic_ids=mechanics))
        predicate["excluded_subtypes"] = ["unrepresented subtype"]
        mutated = dict(subtype_effects[0])
        mutated["predicate_groups"] = [[predicate]]
        self.assertEqual(
            (),
            fixed_library_selection_node_capabilities(
                effects=(mutated,),
                target_schema=target,
                mechanic_ids=mechanics,
            ),
        )
        value = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in value["capabilities"]
            if row["id"] == "zone.change.destination_replacement"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["test mutation"]
        blocked = compile_oracle_card(
            self.base,
            capability_registry=CapabilityRegistry(value),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked.status)
        with patch(
            "quorune.oracle_ir.fixed_library_selection_effect_template",
            return_value=None,
        ):
            killed = self.compile(self.base)
        self.assertNotEqual("exact", killed.status)


class FixedLibrarySelectionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
            auto_pass_empty=True,
        )
        engine = keep_all_and_clear_pending(session, keep_all_fn=keep_all)
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def begin(self, session, text: str, *, seat: str = "A") -> tuple[str, ...]:
        template = fixed_library_selection_effect_template(text)
        self.assertIsNotNone(template)
        effect = dict(template.compiled()[1][0])
        effect["player"] = seat
        count = int(effect["look_count"])
        engine = session.engine
        expected = tuple(
            engine.state.cards[object_id].ref
            for object_id in reversed(
                engine.state.players[seat].zones["library"][-count:]
            )
        )
        card = next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and card.is_card_object
            and card.zone not in {"command", "outside", "library"}
        )
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = seat
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        key = f"test:fixed-library-selection:{uuid.uuid4().hex}"
        program = SemanticProgram(
            key=key,
            label="Fixed library selection",
            effects=[effect],
            destination="graveyard",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id=uuid.uuid4().hex,
            ref=f"S-selection-{uuid.uuid4().hex}",
            kind="spell",
            controller=seat,
            label=program.label,
            card_object_id=card.object_id,
            semantic_key=key,
            default_destination="graveyard",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._begin_resolve_item(
            item,
            program.effects,
            program.destination,
            note="typed fixed library selection regression",
        )
        return expected

    @staticmethod
    def set_top(engine, seat: str, object_ids_top_first: tuple[str, ...]) -> None:
        library = engine.state.players[seat].zones["library"]
        for object_id in object_ids_top_first:
            library.remove(object_id)
        library.extend(reversed(object_ids_top_first))

    def register(self, engine, *names: str) -> None:
        register_generated_programs(
            self.db,
            engine.semantics,
            tuple(self.db.lookup(name) for name in names),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )

    def add_card(self, engine, *, seat: str, name: str, ref: str):
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    def test_private_hand_top_order_and_rollback(self):
        for count, text in (
            (3, "Look at the top three cards of your library. Put one of those cards into your hand, one on top of your library, and one on the bottom of your library."),
            (5, "Look at the top five cards of your library. Put one of them into your hand and the rest on top of your library in any order."),
        ):
            with self.subTest(count=count):
                self.assertIsNone(fixed_library_selection_effect_template(text.replace("your hand", "exile")))
                session = self.session(401490 + count)
                state = session.engine.state
                library = state.players["A"].zones["library"]
                untouched = list(library[:-count])
                looked = self.begin(session, text)
                ids = {card.ref: card.object_id for card in state.cards.values()}
                rest = list(reversed(looked[1:]))
                before = authoritative_state_hash(state)
                bad = session.act("pilot:A", {"action_id": "choose", "cards": {
                    "hand": [looked[0]], "remainder": [looked[0], *rest[1:]],
                }})
                self.assertFalse(bad.ok)
                self.assertEqual(before, authoritative_state_hash(session.engine.state))
                session.initial_checkpoint = checkpoint_envelope(session.engine.state)
                accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": {
                    "hand": [looked[0]], "remainder": rest,
                }})
                zones = session.engine.state.players["A"].zones
                self.assertIn(ids[looked[0]], zones["hand"])
                expected = ([ids[rest[1]], *untouched, ids[rest[0]]] if count == 3
                            else [*untouched, *(ids[ref] for ref in reversed(rest))])
                self.assertEqual(expected, zones["library"])
                replay = assert_saved_fixture_replay(self, session, "hand-top")
                self.assertEqual(authoritative_state_hash(session.engine.state), replay["final_state_hash"])

    def test_private_hand_top_short_prefix(self):
        from quorune.native_rules import native
        self.assertEqual([0, 0, 1, 1], [
            native.private_hand_top_count("library_top_then_bottom", n, min(n, 1)) for n in range(4)
        ])
        self.assertIsNone(native.private_hand_top_count("library_top_then_bottom", 4, 1))
        self.assertIsNone(native.private_hand_top_count("library_top", 3, 0))

    def test_selected_cards_and_remainder_commit_in_printed_destinations(self):
        session = self.session(401401)
        engine = session.engine
        expected = self.begin(session, base_record().oracle_text)
        schema = engine.state.pending_decision.payload_by_actor["A"][
            "legal_actions"
        ][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        self.assertEqual({"hand", "graveyard"}, set(schema["partitions"]))
        selected = expected[1]
        remainder = (expected[0], expected[2])
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {
                    "hand": [selected],
                    "graveyard": list(remainder),
                },
            },
        )
        self.assertEqual(
            "hand",
            next(card for card in engine.state.cards.values() if card.ref == selected).zone,
        )
        self.assertTrue(
            all(
                next(card for card in engine.state.cards.values() if card.ref == ref).zone
                == "graveyard"
                for ref in remainder
            )
        )
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "fixed-library-selection")
        self.assertEqual(expected_hash, replay["final_state_hash"])

        random_bottom = self.session(401402)
        random_engine = random_bottom.engine
        looked = self.begin(
            random_bottom,
            "Look at the top three cards of your library. Put one of them into your hand and the rest on the bottom of your library in a random order.",
        )
        assert_rejected_action_preserves_state_hash(
            self, random_bottom, "pilot:A",
            {"action_id": "choose", "cards": {"hand": [looked[0]], "bottom": list(reversed(looked[1:]))}},
        )
        accepted = scenario.accepted_action(self, random_bottom.act,
            "pilot:A",
            {"action_id": "choose", "cards": [looked[0]]},
        )
        bottom_refs = {
            random_engine.state.cards[object_id].ref
            for object_id in random_engine.state.players["A"].zones["library"][:2]
        }
        self.assertEqual(set(looked[1:]), bottom_refs)

        library_cards = [
            random_engine.state.cards[object_id]
            for object_id in random_engine.state.players["A"].zones["library"]
            if "B" not in random_engine.state.cards[object_id].known_to
        ]
        creature = next(
            card
            for card in library_cards
            if random_engine.card_record(card).is_creature
        )
        noncreature = next(
            card
            for card in library_cards
            if not random_engine.card_record(card).is_creature
        )
        self.set_top(
            random_engine,
            "A",
            (creature.object_id, noncreature.object_id),
        )
        all_matching = self.begin(
            random_bottom,
            "Reveal the top two cards of your library. Put all creature cards "
            "revealed this way into your hand and the rest on the bottom of "
            "your library in a random order.",
        )
        self.assertNotEqual(
            "semantic.choice",
            getattr(random_engine.state.pending_decision, "kind", None),
        )
        self.assertEqual(
            "hand",
            next(
                card
                for card in random_engine.state.cards.values()
                if card.ref == all_matching[0]
            ).zone,
        )
        self.assertEqual(
            "library",
            next(
                card
                for card in random_engine.state.cards.values()
                if card.ref == all_matching[1]
            ).zone,
        )
        self.assertIn(
            "B",
            next(
                card
                for card in random_engine.state.cards.values()
                if card.ref == all_matching[1]
            ).known_to,
        )

        clear_engine_priority(random_engine, clear_passes=True)

        library_cards = [
            random_engine.state.cards[object_id]
            for object_id in random_engine.state.players["A"].zones["library"]
            if "B" not in random_engine.state.cards[object_id].known_to
        ]
        artifact = next(
            card
            for card in library_cards
            if "Artifact" in random_engine.card_record(card).type_line
        )
        creature = next(
            card
            for card in library_cards
            if random_engine.card_record(card).is_creature
            and card.object_id != artifact.object_id
        )
        fillers = tuple(
            card
            for card in library_cards
            if card.object_id not in {artifact.object_id, creature.object_id}
        )[:2]
        self.set_top(
            random_engine,
            "A",
            (artifact.object_id, creature.object_id, *(
                card.object_id for card in fillers
            )),
        )
        optional_slots = self.begin(
            random_bottom,
            "Look at the top four cards of your library. You may reveal an "
            "artifact card and/or a creature card from among them and put them "
            "into your hand. Put the rest on the bottom of your library in any "
            "order.",
        )
        chosen = optional_slots[:2]
        remainder = optional_slots[2:]
        self.assertTrue(
            all(
                "B" not in next(
                    card
                    for card in random_engine.state.cards.values()
                    if card.ref == ref
                ).known_to
                for ref in chosen
            )
        )
        accepted = scenario.accepted_action(self, random_bottom.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {
                    "hand": list(chosen),
                    "bottom": list(remainder),
                },
            },
        )
        self.assertTrue(
            all(
                "B" in next(
                    card
                    for card in random_engine.state.cards.values()
                    if card.ref == ref
                ).known_to
                for ref in chosen
            )
        )

    def test_malformed_stale_and_predicate_invalid_responses_fail_before_mutation(self):
        stale = self.session(401403)
        stale_engine = stale.engine
        looked = self.begin(stale, base_record().oracle_text)
        top = stale_engine.state.cards[
            stale_engine.state.players["A"].zones["library"][-1]
        ]
        stale_engine.move_card(top.object_id, "hand", log=False)
        stale_engine.move_card(top.object_id, "library", position="top", log=False)
        before = authoritative_state_hash(stale_engine.state)
        rejected = scenario.rejected_action_without_message(self, stale.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"hand": [looked[0]], "graveyard": list(looked[1:])},
            },
        )
        self.assertEqual(before, authoritative_state_hash(stale_engine.state))

        predicate = self.session(401404)
        predicate_engine = predicate.engine
        library_cards = [
            predicate_engine.state.cards[object_id]
            for object_id in predicate_engine.state.players["A"].zones["library"]
        ]
        creature = next(
            card for card in library_cards if predicate_engine.card_record(card).is_creature
        )
        noncreature = next(
            card for card in library_cards if not predicate_engine.card_record(card).is_creature
        )
        self.set_top(
            predicate_engine,
            "A",
            (creature.object_id, noncreature.object_id),
        )
        looked = self.begin(
            predicate,
            "Look at the top two cards of your library. You may reveal a creature card from among them and put it into your hand. Put the rest on the bottom of your library in a random order.",
        )
        before = authoritative_state_hash(predicate_engine.state)
        rejected = scenario.rejected_action_without_message(self, predicate.act,
            "pilot:A",
            {"action_id": "choose", "cards": [looked[1]]},
        )
        self.assertEqual(before, authoritative_state_hash(predicate_engine.state))
        with self.assertRaises((TypeError, ValueError)):
            LibrarySelectionIntent(
                actor="A",
                player="A",
                arrangement=None,
                reason="malformed",
                source_stack_ref="S-malformed",
                looked_are_public=False,
                selected_are_public=False,
            )

    def test_private_look_and_public_reveal_are_projected_to_the_correct_seats(self):
        private = self.session(401405)
        private_engine = private.engine
        private_refs = self.begin(private, base_record().oracle_text)
        private_packet = json.dumps(
            StateProjector(self.db, private_engine.state)._snapshot("pilot:B"),
            sort_keys=True,
        )
        private_cards = [
            next(
                card
                for card in private_engine.state.cards.values()
                if card.ref == ref
            )
            for ref in private_refs
        ]
        self.assertTrue(all("B" not in card.known_to for card in private_cards))
        self.assertTrue(
            all(card.printed_name not in private_packet for card in private_cards)
        )

        public = self.session(401406)
        public_engine = public.engine
        public_refs = self.begin(
            public,
            "Reveal the top three cards of your library. Put up to two instant and/or sorcery cards from among them into your hand and the rest into your graveyard.",
        )
        public_packet = json.dumps(
            StateProjector(self.db, public_engine.state)._snapshot("pilot:B"),
            sort_keys=True,
        )
        public_cards = [
            next(
                card
                for card in public_engine.state.cards.values()
                if card.ref == ref
            )
            for ref in public_refs
        ]
        self.assertTrue(
            all(
                "B" in card.known_to and "B" in card.revealed_to
                for card in public_cards
            )
        )
        self.assertTrue(
            all(card.printed_name in public_packet for card in public_cards)
        )

    def test_graveyard_destination_replacement_resumes_before_partition_commit(self):
        session = self.session(401407)
        engine = session.engine
        self.register(engine, "Dauthi Voidwalker")
        voidwalker = self.add_card(
            engine,
            seat="B",
            name="Dauthi Voidwalker",
            ref="selection-voidwalker",
        )
        engine.create_token(
            "B",
            name="",
            copy_of=voidwalker.ref,
            reason="Library selection replacement-order witness",
        )
        looked = self.begin(
            session,
            "Look at the top two cards of your library. Put one of them into your hand and the rest into your graveyard.",
        )
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"hand": [looked[0]], "graveyard": [looked[1]]},
            },
        )
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertTrue(
            all(
                next(card for card in engine.state.cards.values() if card.ref == ref).zone
                == "library"
                for ref in looked
            )
        )
        projected = StateProjector(self.db, engine.state)._decision("pilot:A")
        option = projected["ctx"]["options"][0]["id"]
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "choices": {"replacement": option},
            },
        )
        self.assertEqual(
            "hand",
            next(card for card in engine.state.cards.values() if card.ref == looked[0]).zone,
        )
        remainder = next(
            card for card in engine.state.cards.values() if card.ref == looked[1]
        )
        self.assertEqual("exile", remainder.zone)
        self.assertEqual(1, remainder.counters["void"])


class PsychicShuffleNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='psychic-surgery.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'scryfall-exact-lists.json',
            'announced-x-library-search-cards.json',
            'psychic-surgery-cards.json',
            'targeted-spell-control-cards.json',
        ),
        deck_name='Private shuffle',
    )

    def prepared_zenith(self, seed, seat, *, empty=False):
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(seed)
        surgery = self.add(game.engine, "Psychic Surgery")
        zenith = self.add(game.engine, "Green Sun's Zenith", seat=seat, zone="hand")
        if empty:
            library = game.state.players[seat].zones["library"]
            ZoneTransitionOwner(game.engine).move_cards_simultaneously(
                [(oid, "graveyard") for oid in tuple(library)], reason="Prepare empty library", log=False,
            )
        self.assert_closed(game, surgery)
        self.assert_closed(game, zenith)
        self.prepare(game, actor=seat, active=seat, mana={"G": 1})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        action = self.action(game, seat, zenith)
        cast = game.act("pilot:" + seat, {"action_id": action["id"], "x": 0, "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        baseline = game.state.players[seat].stats.get("shuffle_count", 0)
        self.choose(game, seat, search_cards=[])
        return game, surgery, zenith, baseline

    def choose(self, game, actor="A", **payload):
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": "choose", **payload})

    def order_triggers(self, game, source, baseline):
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        triggers = {item.event_facts["shuffle_count"]: item for batch in game.state.pending_trigger_batches
                    for item in batch.items if item.source_object_id == source.object_id}
        self.assertEqual({baseline + 1, baseline + 2}, set(triggers))
        self.assertEqual({"B"}, {item.event_facts["player"] for item in triggers.values()})
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers":
                                      [item.ref for item in triggers.values()]})
        self.assertEqual(2, self.trigger_count(game, source))

    def assert_look_choice(self, game):
        decision = self.resolve(game)
        summary = (None if decision is None else (decision.kind, decision.actors),
                   game.state.stack[-1].to_dict() if game.state.stack else None,
                   game.packet("pilot:A", full=True).get("decision"))
        self.assertIsNotNone(decision, summary)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors), summary)

    @staticmethod
    def top_objects(game, seat="B"):
        return tuple(game.state.cards[oid] for oid in reversed(game.state.players[seat].zones["library"][-2:]))

    def test_actual_zenith_two_shuffles_offer_separate_current_private_top_choices(self):
        game, source, _, baseline = self.prepared_zenith(70120011, "B")
        self.order_triggers(game, source, baseline)
        self.assert_look_choice(game)
        top = self.top_objects(game)
        refs = [card.ref for card in top]
        for seat in "ABCD":
            self.assertTrue(all(ref not in json.dumps(game.packet("pilot:" + seat, full=True)) for ref in refs))
        game = self.replay(game, load=True)
        self.choose(game, choice="look")
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertTrue(all(ref in json.dumps(packet) for ref in refs))
        for seat in "BCD":
            self.assertTrue(all(ref not in json.dumps(game.packet("pilot:" + seat, full=True)) for ref in refs))
        stable = authoritative_state_hash(game.state)
        for seat, cards in (("B", {"top": refs, "exile": []}), ("A", {"top": [], "exile": refs})):
            result = scenario.rejected_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "cards": cards})
            self.assertEqual(stable, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, cards={"top": refs[::-1], "exile": []})
        self.assertEqual(refs[::-1], [card.ref for card in self.top_objects(game)])
        self.assert_look_choice(game)
        self.choose(game, choice="look")
        current = game.packet("pilot:A", full=True)["decision"]
        legal = current["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(refs[::-1], legal)
        self.choose(game, cards={"top": refs[:1], "exile": refs[1:]})
        exiled = game.state.cards[top[1].object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertFalse(exiled.face_down)
        self.assertEqual(refs[0], self.top_objects(game)[0].ref)
        for seat in "ABCD":
            self.assertIn(exiled.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_actual_zenith_empty_to_one_card_shuffles_and_ignores_the_controller(self):
        own, source, _, baseline = self.prepared_zenith(70120012, "A")
        self.settle(own)
        self.assertEqual(0, self.trigger_count(own, source))
        self.assertEqual(baseline + 2, own.state.players["A"].stats["shuffle_count"])
        self.replay(own, load=True)
        game, source, zenith, baseline = self.prepared_zenith(70120013, "B", empty=True)
        self.order_triggers(game, source, baseline)
        self.assert_look_choice(game)
        (only,) = self.top_objects(game)
        self.assertEqual(zenith.object_id, only.object_id)
        before = {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"}
        self.choose(game, choice="decline")
        self.assertEqual(before, {seat: tuple(game.state.players[seat].zones["library"]) for seat in "ABCD"})
        self.assert_look_choice(game)
        self.choose(game, choice="look")
        self.choose(game, cards={"top": [], "exile": [only.ref]})
        self.assertEqual([], game.state.players["B"].zones["library"])
        self.assertEqual("exile", game.state.cards[only.object_id].zone)
        self.replay(game, load=True)

    def test_foreign_controlled_zenith_shuffles_the_owners_library_without_triggering_for_it(self):
        game = self.session(70120015)
        surgery = self.add(game.engine, "Psychic Surgery")
        zenith = self.add(game.engine, "Green Sun's Zenith", seat="B", zone="hand")
        snatch = self.add(game.engine, "Aethersnatch", seat="C", zone="hand")
        for card in (surgery, zenith, snatch):
            self.assert_closed(game, card)
        self.prepare(game, actor="B", active="B", mana={"G": 1})
        game.state.players["C"].mana_pool.update({"C": 4, "U": 2})
        game.state.config.semantic_policy = "trusted_only"
        counts = {seat: game.state.players[seat].stats.get("shuffle_count", 0) for seat in "BC"}
        self.checkpoint(game)
        action = self.action(game, "B", zenith)
        cast = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": action["id"], "x": 0, "pay": "auto"})
        subject = game.state.stack[-1]
        self.cast(game, "C", snatch, [subject.ref])
        self.resolve_top(game)
        self.assertEqual("C", game.state.stack[-1].controller)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        self.choose(game, "C", search_cards=[])
        self.assertEqual(1, self.trigger_count(game, surgery))
        triggered, = game.state.stack
        self.assertEqual("C", triggered.context["player"])
        self.assertEqual(counts["C"] + 1, triggered.context["shuffle_count"])
        self.assertEqual(counts["B"] + 1, game.state.players["B"].stats["shuffle_count"])
        self.assertEqual("library", game.state.cards[zenith.object_id].zone)
        game = self.replay(game, load=True)
        self.assert_look_choice(game)
        self.choose(game, choice="decline")
        self.replay(game, load=True)

    def test_exact_psychic_shuffle_withdrawal_and_modified_authority_fail_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.opponent_library_shuffle import OPPONENT_SHUFFLE_CAPABILITIES

        game = self.session(70120014)
        card = self.add(game.engine, "Psychic Surgery")
        self.assert_closed(game, card)
        (program,) = game.engine.semantics.programs_for_oracle(card.oracle_id)
        for missing in OPPONENT_SHUFFLE_CAPABILITIES:
            deps = tuple(cap for cap in program.capability_dependencies if cap != missing)
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertIn("capability:undeclared_runtime_dependency:" + missing, bound["blockers"])
        record = self.db.by_oracle_id(card.oracle_id)
        for stale in (record.oracle_text.replace("an opponent", "you"),
                      record.oracle_text.replace("top two", "top three"),
                      record.oracle_text.replace("may exile one", "exile two")):
            ir = compile_oracle_card(replace(record, oracle_text=stale), capability_registry=self.registry)
            self.assertNotEqual("exact", ir.status)
        invalid = replace(program, effects=[{**program.effects[0], "library_owner": "$controller"}])
        self.assertFalse(bind_semantic_program_runtime(
            invalid, capability_registry=self.registry, profile="commander_review",
        )["strict"])


if __name__ == "__main__":
    unittest.main()

EXPRESSIVE_ITERATION = (
    "Look at the top three cards of your library. Put one of them into your hand, "
    "put one of them on the bottom of your library, and exile one of them. "
    "You may play the exiled card this turn."
)


class ExpressiveIterationNativeTests(InheritedNativeFixture, unittest.TestCase):
    ready = bound_witnesses.BoundEffectProgramRuntimeTests.ready

    setUpClass = native_fixture.bound_native_database_setup(
        filename="expressive-iteration.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "library-selection-predicate-cards.json",
        ),
        deck_name="Private partition witness",
    )

    def iteration(self, seed, *, names, only_cards=False, payment_land=False):
        game = self.session(seed)
        engine = game.engine
        hand = game.state.players["A"].zones["hand"]
        if hand:
            engine.move_card(hand[0], "outside", log=False)
        if payment_land:
            self.add(engine, "Generic Bound Plains", ref="iteration-payment")
        if only_cards:
            for object_id in tuple(game.state.players["A"].zones["library"]):
                engine.move_card(object_id, "outside", log=False)
        cards = [
            self.add(engine, name, zone="library", ref=f"iteration-role-{index}")
            for index, name in enumerate(names)
        ]
        source = self.add(engine, "Expressive Iteration", zone="hand", ref="iteration-source")
        self.assert_closed(game, source)
        action = self.ready(game, source, {"R": 1, "U": 1})
        self.checkpoint(game)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        decision = self.resolve(game)
        if len(cards) > 1:
            self.assertIsNotNone(decision)
            self.assertEqual("semantic.choice", decision.kind)
        else:
            self.assertIsNone(decision)
        return game, tuple(card.object_id for card in cards)

    def submit(self, game, *, hand, remainder, actor="A"):
        return game.act("pilot:" + actor, {
            "action_id": "choose",
            "cards": {"hand": [hand], "remainder": list(remainder)},
        })

    def actions(self, game, seat="A"):
        return {
            row["id"] for row in game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        }

    def test_iteration_partitions_privately_then_plays_the_exiled_land(self):
        game, ids = self.iteration(873001, names=(
            "Generic Bound Plains", "Generic Bound Growth", "Generic Bound Body",
        ))
        land, hand, bottom = (game.state.cards[object_id] for object_id in ids)
        for card in (land, hand, bottom):
            self.assertIn(card.ref, json.dumps(game.packet("pilot:A", full=True)))
            for seat in "BCD":
                self.assertNotIn(card.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.assertNotIn("temporary_play_permission", land.annotations)
        before = authoritative_state_hash(game.state)
        for actor, remainder in (
            ("B", [bottom.ref, land.ref]), ("A", [hand.ref, land.ref]), ("A", [bottom.ref, "unissued"]),
        ):
            self.assertFalse(self.submit(game, hand=hand.ref, remainder=remainder, actor=actor).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, self.submit, game, hand=hand.ref, remainder=[bottom.ref, land.ref])
        self.assertIsNone(self.resolve(game))
        land, hand, bottom = (game.state.cards[object_id] for object_id in ids)
        self.assertEqual(("exile", "hand", "library"), (land.zone, hand.zone, bottom.zone))
        self.assertEqual(bottom.object_id, game.state.players["A"].zones["library"][0])
        self.assertEqual(["A"], bottom.known_to)
        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertIn(land.ref, packet)
            self.assertNotIn(hand.ref, packet)
            self.assertNotIn(bottom.ref, packet)
        self.settle(game)
        action = f"play-land:{land.ref}"
        self.assertIn(action, self.actions(game))
        self.assertTrue(game.act("pilot:A", {"action_id": action}).ok)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        self.assertNotIn("temporary_play_permission", game.state.cards[land.object_id].annotations)
        self.replay(game, load=True)

    def test_iteration_short_libraries_use_only_the_printed_prefix(self):
        names = ("Generic Bound Plains", "Generic Bound Body")
        for count in range(3):
            with self.subTest(available=count):
                game, ids = self.iteration(873010 + count, names=names[:count], only_cards=True)
                if count == 2:
                    hand, bottom = (game.state.cards[object_id] for object_id in ids)
                    result = scenario.accepted_action(self, self.submit, game, hand=hand.ref, remainder=[bottom.ref])
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(
                    tuple(["hand", "library"][:count]),
                    tuple(game.state.cards[object_id].zone for object_id in ids),
                )
                self.assertEqual(list(ids[1:]), game.state.players["A"].zones["library"])
                self.assertEqual([], game.state.players["A"].zones["exile"])
                self.replay(game)

    def test_iteration_binds_play_to_actual_exile_and_expires_at_cleanup(self):
        from quorune.impulse_access import temporary_play_permission_is_current
        from quorune.zone_transitions import ZoneTransitionOwner

        names = ("Generic Bound Draw Loss", "Generic Bound Growth", "Generic Bound Body")
        game, ids = self.iteration(873021, names=names)
        exile, hand, bottom = (game.state.cards[object_id] for object_id in ids)
        result = scenario.accepted_action(self, self.submit, game, hand=hand.ref, remainder=[bottom.ref, exile.ref])
        self.settle(game)
        card = game.state.cards[exile.object_id]
        permission = card.annotations["temporary_play_permission"]
        self.assertTrue(temporary_play_permission_is_current(game.state, "A", card, permission))
        self.assertFalse(temporary_play_permission_is_current(game.state, "B", card, permission))
        self.assertNotIn(f"cast:{card.ref}", self.actions(game))
        self.until(game, lambda s: s.state.active_player != "A" or (
            s.state.pending_decision is not None and s.state.pending_decision.kind == "cleanup.discard"
        ))
        if game.state.active_player == "A":
            context = game.packet("pilot:A", full=True)["decision"]["ctx"]
            result = scenario.accepted_action(self, game.act, "pilot:A", {
                "action_id": "discard", "cards": [row["id"] for row in context["hand"][:context["count"]]],
            })
            self.until(game, lambda s: s.state.active_player != "A")
        card = game.state.cards[exile.object_id]
        self.assertEqual("exile", card.zone)
        self.assertNotIn("temporary_play_permission", card.annotations)
        self.replay(game, load=True)

        game, ids = self.iteration(873022, names=names)
        exile, hand, bottom = (game.state.cards[object_id] for object_id in ids)
        original_move = ZoneTransitionOwner.move_cards_simultaneously
        arrivals = []

        def redirect(owner, moves, **kwargs):
            requested = list(moves)
            if requested == [(exile.object_id, "exile")]:
                self.assertEqual(bottom.object_id, game.state.players["A"].zones["library"][0])
                self.assertEqual("hand", game.state.cards[hand.object_id].zone)
                arrivals.append("exile")
                requested = [(exile.object_id, "hand")]
            return original_move(owner, requested, **kwargs)

        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", autospec=True, side_effect=redirect):
            result = self.submit(game, hand=hand.ref, remainder=[bottom.ref, exile.ref])
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["exile"], arrivals)
        redirected = game.state.cards[exile.object_id]
        self.assertEqual("hand", redirected.zone)
        self.assertNotIn("temporary_play_permission", redirected.annotations)

        game, ids = self.iteration(873023, names=(
            "Generic Bound Body", "Generic Bound Growth", "Generic Bound Draw Loss",
        ), payment_land=True)
        exile, hand, bottom = (game.state.cards[object_id] for object_id in ids)
        result = scenario.accepted_action(self, self.submit, game, hand=hand.ref, remainder=[bottom.ref, exile.ref])
        self.settle(game)
        card = game.state.cards[exile.object_id]
        action = f"cast:{card.ref}"
        self.assertIn(action, self.actions(game))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(game.state.cards["fixture:iteration-payment"].tapped)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        self.assertNotIn("temporary_play_permission", game.state.cards[card.object_id].annotations)
        self.replay(game, load=True)

    def test_iteration_shape_and_dependency_withdrawal_fail_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.library_play_partition import PRIVATE_HAND_BOTTOM_EXILE_CAPABILITY as capability

        record = replace(base_record(), oracle_text=EXPRESSIVE_ITERATION)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status)
        template = fixed_library_selection_effect_template(record.oracle_text)
        _, effects, target, mechanics = template.compiled()
        for mutation in (
            {"schema_version": True}, {"remainder_destination": "exile"}, {"look_count": 2},
            {"public_reveal": True}, {"player": "$target.0"},
        ):
            self.assertEqual((), fixed_library_selection_node_capabilities(
                effects=({**effects[0], **mutation},), target_schema=target, mechanic_ids=mechanics,
            ))
        for text in (
            record.oracle_text.replace("this turn", "until your next turn"),
            record.oracle_text.replace("play", "cast"),
            record.oracle_text.replace("exile one of them", "you may exile one of them"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(replace(record, oracle_text=text),
                                                           capability_registry=self.registry).status)
        with patch("quorune.compiler.fixed_library_selection_templates.PrivateHandBottomExileEffectTemplate",
                   return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)
        game = self.session(873025)
        source = self.add(game.engine, "Expressive Iteration", zone="hand")
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertEqual(1, len(programs))
        program, = programs
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        dependencies = tuple(dep for dep in program.capability_dependencies if dep != capability)
        mutant = replace(program, capability_dependencies=dependencies,
                         capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{capability}", binding["blockers"])



class PublicRevealedLandPartitionTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename="public-land-partition.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "public-revealed-land-graveyard-cards.json",
        ),
        deck_name="Public land partition",
    )

    def prepare_public_selection(self, seed):
        game = self.session(seed)
        spell = self.add(game.engine, "Generic Public Land Partition", zone="hand")
        library = [
            self.add(game.engine, name, zone="library", ref="reveal:A:" + suffix)
            for name, suffix in (("Generic Bound Plains", "first-land"),
                                 ("Generic Bound Body", "creature"),
                                 ("Generic Bound Plains", "second-land"),
                                 ("Generic Bound Growth", "spell"),
                                 ("Generic Bound Body", "hidden-fifth"))
        ]
        for ref in reversed(library):
            game.engine.move_card(ref.object_id, "library", position="top", log=False)
        hidden = self.add(game.engine, "Generic Bound Plains", zone="hand", seat="D", ref="private:D:land")
        scenario.prepare_checkpoint(self, game, spell, mana={"G": 1})
        self.cast(game, "A", spell)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        return game, library, hidden

    def test_public_land_selection_reveals_only_the_window_and_commits_tapped_entry(self):
        from common import packet_without_decision_capability

        game, window, hidden = self.prepare_public_selection(673201)
        first, creature, second, spell, fifth = window
        for card in window[:4]:
            self.assertTrue(set("ABCD") <= set(game.state.cards[card.object_id].known_to))
        self.assertNotIn("B", game.state.cards[fifth.object_id].known_to)
        view = packet_without_decision_capability(game.packet("pilot:A", full=True))
        self.assertNotIn(hidden.ref, json.dumps(view))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        response = {"action_id": "choose", "cards": {
            "battlefield": [first.ref], "graveyard": [creature.ref, second.ref, spell.ref],
        }}
        before = authoritative_state_hash(game.state)
        for seat, payload in (
            ("B", response),
            ("A", {**response, "cards": {"battlefield": [creature.ref], "graveyard": [first.ref, second.ref, spell.ref]}}),
            ("A", {**response, "cards": {"battlefield": [first.ref, first.ref], "graveyard": []}}),
        ):
            result = scenario.rejected_action(self, game.act, "pilot:" + seat, payload)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", response)
        land = game.state.cards[first.object_id]
        self.assertTrue(land.tapped)
        self.assertEqual("battlefield", land.zone)
        self.assertEqual("library", game.state.cards[fifth.object_id].zone)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in window[1:4]))
        self.replay(game, load=True)

    def test_public_land_selection_can_decline_and_move_the_entire_revealed_remainder(self):
        game, window, _ = self.prepare_public_selection(673202)
        command = {"action_id": "choose", "cards": {"battlefield": [], "graveyard": [card.ref for card in window[:4]]}}
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in window[:4]))
        self.assertEqual("library", game.state.cards[window[4].object_id].zone)
        self.replay(game, load=True)

    def test_public_land_partition_requires_its_exact_finite_query_and_public_destination(self):
        from quorune.library_battlefield_model import (
            PUBLIC_REVEALED_LAND_GRAVEYARD_CAPABILITY, validate_public_revealed_land_graveyard,
        )

        card = self.db.lookup("Generic Public Land Partition", fuzzy=False)
        def contract():
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertIn(PUBLIC_REVEALED_LAND_GRAVEYARD_CAPABILITY, node.capability_dependencies)
            for field, value in (("look_count", True), ("entry_tapped", False),
                                 ("public_reveal", False), ("remainder_destination", "library_bottom")):
                with self.assertRaises(ValueError):
                    validate_public_revealed_land_graveyard({**node.effects[0], field: value})

        contract()
        with patch("quorune.compiler.library_battlefield_templates._REVEALED_LAND_GRAVEYARD") as omitted:
            omitted.fullmatch.return_value = None
            with self.assertRaises(AssertionError):
                contract()

    def test_organ_hoarder_look_three_then_put_hand_and_graveyard_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        fixture_cards = [
            {
                "oracle_id": "a6f0dcbc-ca45-4ae8-961e-e42ef8d8a975",
                "name": "Organ Hoarder",
                "mana_cost": "{3}{U}", "cmc": 4.0,
                "type_line": "Creature — Zombie",
                "oracle_text": (
                    "When this creature enters, look at the top three cards of your library, "
                    "then put one of them into your hand and the rest into your graveyard."
                ),
                "power": "3", "toughness": "2", "loyalty": None, "defense": None,
                "colors": ["U"], "color_identity": ["U"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2022-01-28",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "organ_hoarder.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Organ Hoarder witness", "cards": fixture_cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "organ_hoarder.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/public-revealed-land-graveyard-cards.json",
                fixture,
            ], db_path)
            db = CardDatabase(db_path)
            try:
                rec = db.lookup("Organ Hoarder", fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(rec, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(db, rec, semantic_registry=SemanticRegistry(), **options)
                bound = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(bound["strict_capability_ready"], bound)
                self.assertEqual("capability_closed", bound["trust_basis"])
                # Negative: invalid trailing phrasing fails closed.
                bad = replace(rec, oracle_text=rec.oracle_text.replace("into your graveyard", "into exile"))
                self.assertNotEqual("exact", compile_oracle_card(bad, **options).status)

                saved = self.db
                try:
                    self.db = db
                    game = self.session(673299)
                    source = self.add(game.engine, "Organ Hoarder", zone="hand", ref="hoarder-a")
                    cards = [
                        self.add(game.engine, name, zone="library", ref=f"oh-top-{i}")
                        for i, name in enumerate(("Generic Bound Plains", "Generic Bound Body", "Generic Bound Growth"))
                    ]
                    for card in reversed(cards):
                        game.engine.move_card(card.object_id, "library", position="top", log=False)
                    scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "U": 1})
                    self.cast(game, "A", source)
                    pending = self.resolve(game)
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    game = self.replay(game, load=True)
                    chosen, rest = cards[1], [cards[0], cards[2]]
                    res = game.act("pilot:A", {
                        "action_id": "choose",
                        "cards": {"hand": [chosen.ref], "graveyard": [c.ref for c in rest]},
                    })
                    self.assertTrue(res.ok, res.summary)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[chosen.object_id].zone)
                    self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in rest))
                    self.replay(game, load=True)
                finally:
                    self.db = saved
            finally:
                db.close()


class ShigekiNativeTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Shigeki, Jukai Visionary"

    setUpClass = native_fixture.bound_native_database_setup(
        filename="shigeki.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "discarded-card-play-cards.json",
            "shigeki-cards.json",
            "source-hand-return-cards.json",
        ),
        deck_name="Shigeki witness",
    )

    def source_action(self, game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((action for action in actions if action["id"].startswith(f"activate:{source.ref}:")), None)

    def test_original_source_return_pays_then_resolves_public_land_partition(self):
        game = self.session(673210)
        source = self.add(game.engine, self.source_name, seat="B", ref="paid-source")
        game.engine.change_control(source.object_id, "A")
        source.acquired_control_turn_count = -1
        window = [
            self.add(game.engine, name, zone="library", ref=f"shigeki-reveal-{index}")
            for index, name in enumerate(("Generic Bound Plains", "Generic Bound Body",
                                         "Generic Bound Growth", "Generic Bound Plains", "Generic Bound Body"))
        ]
        for card in reversed(window):
            game.engine.move_card(card.object_id, "library", position="top", log=False)
        self.prepare(game, mana={"G": 1, "C": 1})
        self.assert_closed(game, source)
        self.checkpoint(game)
        original = source.logical_object_id
        offer = self.source_action(game, source)
        self.assertEqual({"return_self_to_hand": 1, "m": {"GENERIC": 1, "G": 1}, "tap": 1},
                         offer["cost_summary"])
        command = {"action_id": offer["id"], "pay": "auto"}
        state = authoritative_state_hash(game.state)
        rejected = scenario.rejected_action_without_message(self, game.act, "pilot:B", command)
        self.assertEqual(state, authoritative_state_hash(game.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        moved = game.state.cards[source.object_id]
        self.assertEqual(("hand", "B"), (moved.zone, moved.owner))
        self.assertIn(source.object_id, game.state.players["B"].zones["hand"])
        self.assertNotEqual(original, moved.logical_object_id)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertNotIn(moved.logical_object_id, json.dumps(game.packet("pilot:C", full=True)))
        self.assertFalse(any("B" in card.known_to for card in window))
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertTrue(all(set("ABCD") <= set(game.state.cards[card.object_id].known_to) for card in window[:4]))
        self.assertNotIn("B", game.state.cards[window[4].object_id].known_to)
        game = self.replay(game, load=True)
        response = {"action_id": "choose", "cards": {
            "battlefield": [window[0].ref], "graveyard": [card.ref for card in window[1:4]],
        }}
        accepted = scenario.accepted_action(self, game.act, "pilot:A", response)
        land = game.state.cards[window[0].object_id]
        self.assertEqual(("battlefield", "A", True), (land.zone, land.controller, land.tapped))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in window[1:4]))
        self.assertEqual("library", game.state.cards[window[4].object_id].zone)
        self.replay(game, load=True)

    def test_original_channel_pays_two_x_and_uses_exact_current_owned_nonlegendary_targets(self):
        game = self.session(673211)
        source = self.add(game.engine, self.source_name, zone="hand", ref="channel-source")
        targets = [self.add(game.engine, name, zone="graveyard", ref=f"channel-target-{index}")
                   for index, name in enumerate(("Generic Bound Body", "Generic Bound Plains"))]
        legendary = self.add(game.engine, "Generic Bound Commander", zone="graveyard", ref="legendary-target")
        foreign = self.add(game.engine, "Generic Bound Growth", seat="B", zone="graveyard", ref="foreign-target")
        hidden = self.add(game.engine, "Generic Bound Body", seat="D", zone="hand", ref="private-channel-control")
        removal = self.add(game.engine, "Cremate", zone="hand", seat="B", ref="early-removal")
        self.prepare(game, mana={"G": 2, "C": 4})
        game.state.players["B"].mana_pool["B"] = 1
        self.assert_closed(game, source)
        self.assert_closed(game, removal)
        self.checkpoint(game)
        offer = self.source_action(game, source)
        self.assertEqual(2, offer["cost_summary"]["announced_x_symbols"])
        self.assertEqual(1, offer["cost_summary"]["discard_self"])
        command = {"action_id": offer["id"], "pay": "auto", "x": 2}
        original = authoritative_state_hash(game.state)
        for principal, refs in (
            ("A", [targets[0].ref]), ("A", [targets[0].ref, targets[0].ref]),
            ("A", [targets[0].ref, legendary.ref]), ("A", [targets[0].ref, foreign.ref]),
            ("B", [card.ref for card in targets]),
        ):
            verdict = scenario.rejected_action(self, game.act, f"pilot:{principal}", {**command, "targets": refs})
            self.assertEqual(original, authoritative_state_hash(game.state))
        verdict = game.act("pilot:A", {**command, "targets": [card.ref for card in targets]})
        self.assertTrue(verdict.ok, verdict.summary)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(2, game.state.stack[-1].x_value)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        game = self.replay(game, load=True)
        self.cast(game, "B", removal, [targets[0].ref])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[targets[0].object_id].zone)
        self.resolve_top(game)
        returned = game.state.cards[targets[1].object_id]
        self.assertEqual(("hand", "A"), (returned.zone, returned.owner))
        self.assertEqual("graveyard", game.state.cards[legendary.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
        self.replay(game, load=True)

    def test_original_channel_can_pay_zero_x_without_a_graveyard_target(self):
        game = self.session(673212)
        source = self.add(game.engine, self.source_name, zone="hand")
        self.prepare(game, mana={"G": 2})
        self.assert_closed(game, source)
        self.checkpoint(game)
        offer = self.source_action(game, source)
        self.assertIsNotNone(offer)
        command = {"action_id": offer["id"], "pay": "auto", "x": 0, "targets": []}
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.resolve_top(game)
        self.replay(game, load=True)

    def test_commander_replacement_preserves_the_paid_return_and_original_resolution(self):
        game = self.session(673213)
        source = self.add(game.engine, self.source_name, ref="returning-commander")
        source.is_commander = True
        source.commander_designation_id = "shigeki-physical-commander"
        source.acquired_control_turn_count = -1
        self.prepare(game, mana={"G": 1, "C": 1})
        self.assert_closed(game, source)
        self.checkpoint(game)
        offer = self.source_action(game, source)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        replacement = next(option["id"] for option in context["options"] if not option["id"].startswith("decline:"))
        choice = {"action_id": "choose", "replacement": replacement}
        state = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", choice).ok)
        self.assertEqual(state, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", choice)
        self.assertEqual("command", game.state.cards[source.object_id].zone)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.replay(game, load=True)

    def activate_return(self, game, source, mana=None, target=None):
        self.assert_closed(game, source)
        offer = self.source_action(game, source)
        summary = {"return_self_to_hand": 1}
        if mana:
            summary["m"] = mana
        self.assertEqual(summary, offer["cost_summary"])
        command = {"action_id": offer["id"], "pay": "auto"}
        if target:
            command["targets"] = [target.ref]
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        paid = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIn(source.object_id, game.state.players[source.owner].zones["hand"])
        return self.replay(game, load=True)

    def test_untapped_symbol_is_not_required_for_source_return_regeneration(self):
        for index, name in enumerate(("Molting Skin", "Broken Fall")):
            with self.subTest(name=name):
                game = self.session(673240 + index)
                source = self.add(game.engine, name, seat="B")
                game.engine.change_control(source.object_id, "A")
                source.tapped = True
                body = self.add(game.engine, "Generic Bound Body")
                scenario.prepare_checkpoint(self, game)
                game = self.activate_return(game, source, target=body)
                self.assertEqual(0, game.state.cards[body.object_id].regeneration_shields)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, game.state.cards[body.object_id].regeneration_shields)
                self.replay(game, load=True)

    def test_attunement_can_discard_itself_after_return_and_drawing_three(self):
        game = self.session(673243)
        source = self.add(game.engine, "Attunement")
        scenario.prepare_checkpoint(self, game)
        before = len(game.state.players["A"].zones["hand"])
        game = self.activate_return(game, source)
        choice = self.resolve(game)
        self.assertEqual(["A"], choice.actors)
        hand = game.state.players["A"].zones["hand"]
        self.assertEqual(before + 4, len(hand))
        refs = [game.state.cards[oid].ref for oid in hand if oid != source.object_id][:3]
        refs.append(game.state.cards[source.object_id].ref)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": refs})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_rootha_returns_during_payment_before_copy_and_original_resolve(self):
        game = self.session(673244)
        source = self.add(game.engine, "Rootha, Mercurial Artist")
        spell = self.add(game.engine, "Divination", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"U": 1, "C": 4})
        self.cast(game, "A", spell)
        self.priority(game, "A")
        original = game.state.stack[-1]
        game = self.activate_return(game, source, {"GENERIC": 2}, original)
        before = len(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual(2, len(game.state.stack))
        self.assertEqual(original.ref, game.state.stack[0].ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 4, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_departing_aura_uses_the_original_enchanted_creature(self):
        from quorune.attachments import attach_objects

        game = self.session(673245)
        source = self.add(game.engine, "Krasis Incubation")
        body = self.add(game.engine, "Generic Bound Body", seat="B")
        attach_objects(game.state.cards, source, body, source_timestamp=source.zone_timestamp, players=game.state.players)
        scenario.prepare_checkpoint(self, game, mana={"U": 1, "G": 1, "C": 1})
        game = self.activate_return(game, source, {"GENERIC": 1, "G": 1, "U": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[body.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_return_cost_requires_exact_source_mana_and_tap(self):
        from dataclasses import replace
        from quorune.compiler.activated_costs import parse_compiled_activated_abilities

        for name in ("Attunement", "Broken Fall", "Rootha, Mercurial Artist", self.source_name):
            card = self.db.lookup(name, fuzzy=False)
            ability = parse_compiled_activated_abilities(card_name=name, oracle_text=card.oracle_text,
                                                         keywords=card.keywords)[0]
            with self.assertRaises(ValueError):
                replace(ability, tap_source=not ability.tap_source)
            with self.assertRaises(ValueError):
                replace(ability, mana={**ability.mana, "W": 2})
            wrong = card.oracle_text.replace("Return ", "Return another ")
            other = parse_compiled_activated_abilities(card_name=name, oracle_text=wrong, keywords=card.keywords)[0]
            self.assertFalse(other.source_hand_return)

    def test_shigeki_price_requires_its_own_source_and_complete_capability(self):
        from quorune.activated_ability_descriptor import SOURCE_HAND_RETURN_CAPABILITY
        from quorune.compiler.activated_costs import parse_compiled_activated_abilities
        from quorune.rules.activation_zone_change_costs import activation_zone_change_cost_reference
        from quorune.rules.capabilities import CapabilityRegistry

        card = self.db.lookup(self.source_name, fuzzy=False)
        result = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        ability = parse_compiled_activated_abilities(card_name=card.name, oracle_text=card.oracle_text,
                                                      keywords=card.keywords)[0]
        self.assertTrue(ability.source_hand_return)
        with patch("quorune.compiler.activated_costs.fixed_source_hand_return_cost",
                   side_effect=lambda source, _name: source):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry).status)
        for text in (card.oracle_text.replace("Return Shigeki", "Return another creature"),
                     card.oracle_text.replace("its owner's hand", "your hand")):
            parsed = parse_compiled_activated_abilities(card_name=card.name, oracle_text=text, keywords=card.keywords)[0]
            self.assertFalse(parsed.source_hand_return)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        registration = next(row for row in raw["capabilities"] if row["id"] == SOURCE_HAND_RETURN_CAPABILITY)
        registration.update(status="blocked", blockers=["Withhold exact return cost"])
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry).status)
        response = {"source": "S", "from": "battlefield",
                    "cost_summary": {"return_self_to_hand": 1, "m": {"G": 1}, "tap": 1}}
        for origin, destination, reference, expected in (
            ("battlefield", "hand", "S", "S"),
            ("battlefield", "hand", "another-source", None),
            ("battlefield", "library", "S", None),
            ("hand", "hand", "S", None),
        ):
            self.assertEqual(expected, activation_zone_change_cost_reference(
                response, origin=origin, destination=destination, object_ref=reference,
            ))


class TurntimberPrivateCreatureEntryTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Turntimber Symbiosis // Turntimber, Serpentine Wood"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        paths = [fixtures / "turntimber-symbiosis-cards.json"]
        support = {
            "graveyard-exile-replacement-cards.json": {"Forest", "Plains", "Grizzly Bears", "Isamaru, Hound of Konda"},
            "bounded-hand-cast-cards.json": {"Hill Giant", "Stonecoil Serpent"},
            "nest-mana-sacrificed-counter-cards.json": {"Doubling Season"},
        }
        for filename, names in support.items():
            payload = read_card_fixture(fixtures / filename)
            payload["cards"] = [row for row in payload["cards"] if row["name"] in names]
            assert {row["name"] for row in payload["cards"]} == names
            identities = {row["oracle_id"] for row in payload["cards"]}
            payload["rulings"] = [row for row in payload.get("rulings", ()) if row["oracle_id"] in identities]
            path = folder / filename
            path.write_text(json.dumps(payload), encoding="utf-8")
            paths.append(path)
        database = folder / "turntimber.sqlite3"
        build_fixture_database(paths, database)
        native_fixture.finish_native_database(cls, database, deck_name='Conditional library entry')

    def test_turntimber_keeps_the_private_window_and_applies_only_qualifying_entry_counters(self):
        names = ("Forest", "Stonecoil Serpent", "Hill Giant", "Plains", "Forest", "Plains", "Forest", "Grizzly Bears")
        for selected in (None, 1, 2):
            with self.subTest(selected=selected):
                game = self.session(122606101 + (selected or 0))
                source = self.add(game.engine, self.source_name, zone="hand")
                doubler = self.add(game.engine, "Doubling Season")
                for object_id in tuple(game.state.players["A"].zones["library"]):
                    game.engine.move_card(object_id, "outside", log=False)
                prefix = tuple(reversed([
                    self.add(game.engine, names[index], zone="library", ref=f"private-timber-{index}")
                    for index in reversed(range(len(names)))
                ]))
                for card in prefix:
                    card.known_to = []
                    card.revealed_to = []
                self.assert_closed(game, source)
                self.assert_closed(game, doubler)
                game.state.config.semantic_policy = "trusted_only"
                scenario.prepare_checkpoint(self, game, mana={"C": 4, "G": 3})
                self.cast(game, "A", source)
                choice = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual([card.ref for card in prefix[:7]], [row["id"] for row in ctx["objects"]])
                self.assertEqual({prefix[1].ref, prefix[2].ref}, set(ctx["legal_actions"][0]["choice_schema"]["legal_refs"]))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    rendered = json.dumps(game.packet(viewer, full=True))
                    self.assertTrue(all(card.ref not in rendered for card in prefix))
                before = authoritative_state_hash(game.state)
                for seat, invalid in (("A", prefix[0]), ("A", prefix[-1]), ("B", prefix[1])):
                    rejected = game.act("pilot:" + seat, {"action_id": "choose", "cards": [invalid.ref]})
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                refs = [] if selected is None else [prefix[selected].ref]
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": refs})
                if selected is not None:
                    entered = game.state.cards[prefix[selected].object_id]
                    self.assertEqual("battlefield", entered.zone)
                    self.assertEqual(6 if selected == 1 else 0, entered.counters.get("+1/+1", 0))
                self.assertEqual(prefix[-1].object_id, game.state.players["A"].zones["library"][-1])
                remainder = {card.object_id for index, card in enumerate(prefix[:7]) if index != selected}
                self.assertEqual(remainder, set(game.state.players["A"].zones["library"][:-1]))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    rendered = json.dumps(game.packet(viewer, full=True))
                    self.assertTrue(all(card.ref not in rendered for index, card in enumerate(prefix) if index != selected))
                self.replay(game, load=True)

    def test_turntimber_preserves_both_faces_and_rejects_changed_counter_entry_shapes(self):
        from quorune.library_battlefield_model import private_creature_entry_counter_effect

        record = self.db.lookup(self.source_name, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        front, back = ir.faces
        self.assertEqual(record.faces[1]["name"], back.face_id)
        spell, = (node for node in front.nodes if node.kind == "spell_ability")
        self.assertEqual((private_creature_entry_counter_effect(),), tuple(spell.effects))
        self.assertIn("counter.producer.effect_entry", spell.capability_dependencies)
        for old, nearby in (("mana value 3 or less", "mana value 4 or less"),
                            ("additional +1/+1 counters", "additional charge counters"),
                            ("a random order", "any order")):
            text = record.faces[0]["oracle_text"].replace(old, nearby)
            faces = ({**record.faces[0], "oracle_text": text}, record.faces[1])
            changed = replace(record, faces=faces, oracle_text=record.oracle_text.replace(old, nearby))
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)


_CONDITIONAL_HAND_LIMITS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "8f31d870-872d-4671-80d1-8d2ecd2c38d2",
            "name": "Gather the Pack", "mana_cost": "{1}{G}", "cmc": 2.0,
            "type_line": "Sorcery",
            "oracle_text": (
                "Reveal the top five cards of your library. You may put a creature card from among them "
                "into your hand. Put the rest into your graveyard.\nSpell mastery — If there are two or "
                "more instant and/or sorcery cards in your graveyard, put up to two creature cards from "
                "among the revealed cards into your hand instead of one."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2015-07-17", "colors": ["G"], "color_identity": ["G"],
            "keywords": ["Spell mastery"], "faces": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal",
                "standardbrawl": "not_legal", "timeless": "legal", "tlr": "legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "5bb38d08-582e-43aa-9507-7c20759978ec",
            "name": "Follow the Lumarets", "mana_cost": "{1}{G}", "cmc": 2.0,
            "type_line": "Sorcery",
            "oracle_text": (
                "Infusion — Look at the top four cards of your library. You may reveal a creature or land "
                "card from among them and put it into your hand. If you gained life this turn, you may "
                "instead reveal two creature and/or land cards from among them and put them into your "
                "hand. Put the rest on the bottom of your library in a random order."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2026-04-24", "colors": ["G"], "color_identity": ["G"], "keywords": ["Infusion"],
            "faces": [], "produced_mana": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "legal",
                "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
                "timeless": "legal", "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "8f31d870-872d-4671-80d1-8d2ecd2c38d2",
            "published_at": "2015-06-22", "source": "wotc",
            "comment": (
                "Check to see if there are two or more instant and/or sorcery cards in your graveyard as "
                "the spell resolves to determine whether the spell mastery ability applies. The spell "
                "itself won’t count because it’s still on the stack as you make this check."
            ),
        },
    ],
}


class ConditionalLibraryHandLimitTests(InheritedNativeFixture, unittest.TestCase):
    """The resolution condition changes the hand limit before the one library inspection."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = read_card_fixture(fixtures / "shared-card-records.json")["cards"]
        support = ("Isamaru, Hound of Konda", "Plains", "Forest", "Giant Growth", "Divination",
                   "Grizzly Bears", "Suntail Hawk", "Serra Angel", "Unsummon")
        data = {**_CONDITIONAL_HAND_LIMITS, "cards": [
            *_CONDITIONAL_HAND_LIMITS["cards"], *(shared[name] for name in support),
        ]}
        spells = directory / "library-limits.json"
        spells.write_text(json.dumps(data), encoding="utf-8")
        life_gain = write_fixture_card_subset(
            fixtures, directory, "life-gain-prohibition-cards.json", {"Whitesun's Passage"},
        )
        database = directory / "library-limits.sqlite3"
        build_fixture_database([spells, life_gain], database)
        native_fixture.finish_native_database(
            cls, database, deck_name="Library hand limits", commander="Isamaru, Hound of Konda", land="Plains",
        )

    def test_each_complete_procedure_keeps_characteristics_visibility_and_remainder(self):
        settings = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, count, public, types, destination, order, changes in (
            ("Gather the Pack", 5, True, ("creature",), "graveyard", "chosen", (
                ("instead of one", "instead of two"), ("two creature cards", "two land cards"),
            )),
            ("Follow the Lumarets", 4, False, ("creature", "land"), "library_bottom", "random", (
                ("you gained life", "an opponent gained life"), ("a random order", "any order"),
            )),
        ):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, **settings)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                face, = ir.faces
                node, = face.nodes
                self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
                self.assertIn("resolution.effect.fixed_public_self_replacement", node.capability_dependencies)
                self.assertIn(FIXED_LIBRARY_SELECTION_CAPABILITY, node.capability_dependencies)
                wrapper, = node.effects
                self.assertEqual(("apply_if_public_condition", 3), (wrapper["op"], wrapper["schema_version"]))
                for branch, limit in (("otherwise_effects", 1), ("effects", 2)):
                    effect, = wrapper[branch]
                    self.assertEqual(
                        ("fixed_library_selection", count, public, not public),
                        tuple(effect[k] for k in ("op", "look_count", "public_reveal", "selected_reveal")),
                    )
                    self.assertEqual(("up_to_matching", 0, limit, destination, order),
                                     tuple(effect[k] for k in ("selection_policy", "minimum", "maximum",
                                                               "remainder_destination", "remainder_order")))
                    alternatives, = effect["predicate_groups"]
                    self.assertEqual([(kind,) for kind in types], [tuple(p["types_any"]) for p in alternatives])
                for old, new in changes:
                    changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                    self.assertTrue(compile_oracle_card(changed, **settings).material_residuals, changed.oracle_text)

    def arrange(self, seed, name, top):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, name, zone="hand")
        self.add(game.engine, "Forest", ref="first-forest")
        self.add(game.engine, "Forest", ref="second-forest")
        outside = self.add(game.engine, "Serra Angel", zone="library", ref="unseen-card")
        window = [self.add(game.engine, card, zone="library", ref=f"inspection-{i}")
                  for i, card in enumerate(reversed(top))]
        for card in (outside, *window):
            card.known_to = []
            card.revealed_to = []
        return game, spell, outside, list(reversed(window))

    def inspect(self, game, outside, window, *, public):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual([c.ref for c in window], [row["id"] for row in decision["ctx"]["objects"]])
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            rendered = json.dumps(packet)
            self.assertNotIn(outside.ref, rendered)
            for card in window:
                self.assertEqual(public, seat in game.state.cards[card.object_id].known_to)
                self.assertEqual(public, card.ref in rendered)
        return decision["legal_actions"][0]["choice_schema"]

    def assert_committed(self, game, spell, outside, selected):
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(outside.object_id, game.state.players["A"].zones["library"][-1])
        for card in selected:
            live = game.state.cards[card.object_id]
            self.assertEqual("hand", live.zone)
            self.assertEqual(set("ABCD"), set(live.revealed_to))
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))

    def test_spell_mastery_counts_at_resolution_before_the_spell_and_remainder_enter_the_graveyard(self):
        top = ("Grizzly Bears", "Suntail Hawk", "Serra Angel", "Forest", "Unsummon")
        for index, (prior, respond, take) in enumerate((
            (("Unsummon",), False, 1), (("Unsummon",), True, 2),
            (("Divination",), True, 0), (("Divination", "Divination"), False, 2),
        )):
            with self.subTest(prior=prior, respond=respond, take=take):
                game, spell, outside, cards = self.arrange(640810 + index, "Gather the Pack", top)
                for n, earlier in enumerate(prior):
                    self.add(game.engine, earlier, zone="graveyard", ref=f"prior-{n}")
                self.add(game.engine, "Divination", seat="B", zone="graveyard", ref="foreign-sorcery")
                if respond:
                    self.add(game.engine, "Forest", ref="response-mana")
                    target = self.add(game.engine, "Grizzly Bears", ref="response-target")
                    growth = self.add(game.engine, "Giant Growth", zone="hand")
                scenario.prepare_checkpoint(self, game, spell)
                self.cast_for(game, "A", spell)
                if respond:
                    self.cast_for(game, "A", growth, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[growth.object_id].zone)
                schema = self.inspect(game, outside, cards, public=True)
                self.assertEqual("ordered_partition", schema["shape"])
                self.assertEqual({"hand", "graveyard"}, set(schema["partitions"]))

                def partition(chosen):
                    return {"action_id": "choose", "cards": {
                        "hand": [card.ref for card in chosen],
                        "graveyard": [card.ref for card in reversed(cards) if card not in chosen],
                    }}

                command = partition(cards[:take])
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                limit = 2 if respond or len(prior) == 2 else 1
                for bad in (cards[:limit + 1], [cards[3]], [outside], [cards[0], cards[0]]):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", partition(bad))
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assert_committed(game, spell, outside, cards[:take])
                remainder = [card.object_id for card in cards[take:]]
                graveyard = game.state.players["A"].zones["graveyard"]
                self.assertEqual(remainder, [oid for oid in graveyard if oid in remainder])

    def test_only_controller_life_gain_allows_two_and_only_chosen_cards_are_revealed(self):
        mixed = ("Grizzly Bears", "Forest", "Suntail Hawk", "Unsummon")
        lands = ("Plains", "Forest", "Suntail Hawk", "Unsummon")
        for index, (recipient, top, picks) in enumerate((
            ("B", mixed, (0,)), ("A", mixed, (0, 2)), ("A", lands, (0, 1)),
            ("A", mixed, (0, 1)), ("A", mixed, (1,)), ("A", mixed, ()),
        )):
            with self.subTest(recipient=recipient, top=top, picks=picks):
                game, spell, outside, cards = self.arrange(640820 + index, "Follow the Lumarets", top)
                gain = self.add(game.engine, "Whitesun's Passage", seat=recipient, zone="hand")
                for n in range(2):
                    self.add(game.engine, "Plains", seat=recipient, ref=f"response-plains-{n}")
                scenario.prepare_checkpoint(self, game, spell, gain)
                self.cast_for(game, "A", spell)
                self.cast_for(game, recipient, gain)
                self.resolve_top(game)
                self.assertEqual(45, game.state.players[recipient].life)
                schema = self.inspect(game, outside, cards, public=False)
                limit = 2 if recipient == "A" else 1
                self.assertEqual("cards", schema["field"])
                self.assertNotIn("partitions", schema)
                self.assertEqual(limit, schema.get("maximum", 1))
                self.assertCountEqual([c.ref for c in cards[:3]], schema["legal_refs"])
                selected = [cards[i] for i in picks]
                command = {"action_id": "choose", "cards": [c.ref for c in selected]}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
                for invalid in ([cards[3].ref], [outside.ref], [cards[0].ref, cards[0].ref],
                                [c.ref for c in cards[:limit + 1]], {"hand": [], "bottom": [c.ref for c in cards]}):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "cards": invalid})
                game = self.replay(game, load=True)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assert_committed(game, spell, outside, selected)
                remaining = [card.object_id for i, card in enumerate(cards) if i not in picks]
                self.assertCountEqual(remaining, game.state.players["A"].zones["library"][:len(remaining)])
                for oid in remaining:
                    live = game.state.cards[oid]
                    self.assertFalse(live.known_to)
                    self.assertFalse(live.revealed_to)
                event = next(e for e in reversed(game.state.events) if e.code == "library.selection")
                self.assertCountEqual(command["cards"], event.details["objects"])

    def test_random_remainder_hides_the_new_top_when_the_inspection_covers_the_whole_library(self):
        top = ("Grizzly Bears", "Forest", "Suntail Hawk", "Unsummon")
        game, spell, _, cards = self.arrange(640830, "Follow the Lumarets", top)
        for oid in tuple(game.state.players["A"].zones["library"][:-len(cards)]):
            game.engine.move_card(oid, "outside", log=False)
        scenario.prepare_checkpoint(self, game, spell)
        self.cast_for(game, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        selected, *remainder = cards
        partition = {"hand": [selected.ref], "bottom": [c.ref for c in reversed(remainder)]}
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "choose", "cards": partition},
        )
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": [selected.ref]})
        self.assertIsNone(self.resolve(game))
        for current in (game, self.replay(game, load=True)):
            self.assertEqual("hand", current.state.cards[selected.object_id].zone)
            self.assertCountEqual([c.object_id for c in remainder], current.state.players["A"].zones["library"])
            for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                packet = current.packet(principal, full=True)
                self.assertFalse(packet["state"]["players"]["A"].get("known_top"))
                if principal != "pilot:A":
                    for card in remainder:
                        self.assertNotIn(card.ref, json.dumps(packet))
