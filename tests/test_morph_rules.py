from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, make_session, load_fixture_decks
from quorune.carddb import CardDatabase
from quorune.compiler import keyword_nodes as keyword_nodes_module
from quorune.compiled_morph import (
    compiled_fixed_mana_face_down_method_spec,
    compiled_fixed_mana_morph_spec,
)
from quorune.continuous_effect_model import Layer
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.continuous_effects import ContinuousOperation
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.morph import (
    compile_fixed_mana_face_down_method,
    compile_fixed_mana_morph,
    DISGUISE_CAPABILITY_ID,
    DISGUISE_CAST_METHOD,
    DISGUISE_HANDLER_ID,
    FACE_DOWN_METHOD_RUNTIME_EVENTS,
    FixedManaMorphSpec,
    MEGAMORPH_CAPABILITY_ID,
    MEGAMORPH_CAST_METHOD,
    MEGAMORPH_HANDLER_ID,
    MORPH_CAPABILITY_ID,
    MORPH_HANDLER_ID,
    MorphError,
    morph_handler_descriptor,
)
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.projection import StateProjector
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.rules.morph_actions import commit_turn_face_up
from quorune.semantic_runtime import SemanticNodeError
from quorune.semantic_runtime.morph import default_fixed_mana_morph_registry
from quorune.semantics import SemanticRegistry
from quorune.trigger_processing import collect_ward_occurrences
from scripts.build_test_database import build_fixture_database


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "morph-rules-cards.json"
PARTIAL_FIXTURE_PATH = ROOT / "tests" / "fixtures" / "morph-partial-card.json"
METHOD_FIXTURE_PATH = (
    ROOT / "tests" / "fixtures" / "face-down-method-cards.json"
)


def focused_card_database(directory: str) -> CardDatabase:
    database = Path(directory) / "morph-rules.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            FIXTURE_PATH,
            PARTIAL_FIXTURE_PATH,
            METHOD_FIXTURE_PATH,
            ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
            ROOT / "tests" / "fixtures" / "targeted-destruction-cards.json",
        ],
        database,
    )
    return CardDatabase(database)


class FixedManaMorphModelTests(unittest.TestCase):
    def face_timestamp_state(self):
        from quorune.model import GameConfig,GameState
        return GameState(game_id='face-status-version-fixture',config=GameConfig(),players={},cards={},
            deck_names={},commander_oracle_ids={},turn_order=[],current_turn=None,last_normal_turn_player=None)

    def test_face_status_timestamp_codec_and_manifest_preserve_independent_legacy_absence(self):
        from quorune.model import GameState
        from quorune.record_state_provenance import format_state_versions,validate_state_versions
        state=self.face_timestamp_state();wire=state.to_dict()
        self.assertEqual(1,wire['face_status_timestamp_version'])
        self.assertEqual(wire,GameState.from_dict(wire).to_dict())
        modern={'format':format_state_versions(state)};validate_state_versions(modern,state)
        old={key:value for key,value in wire.items() if key!='face_status_timestamp_version'}
        legacy=GameState.from_dict(old)
        self.assertIsNone(legacy.face_status_timestamp_version)
        self.assertEqual(1,legacy.transform_timestamp_version)
        self.assertEqual(old,legacy.to_dict())
        historical={'format':format_state_versions(legacy)};validate_state_versions(historical,legacy)
        self.assertNotIn('face_status_timestamp_version',historical['format'])
        for manifest,value in ((modern,legacy),(historical,state)):
            with self.assertRaises(ValueError):validate_state_versions(manifest,value)
        for bad in (True,False,0,2,'1',{}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):GameState.from_dict({**wire,'face_status_timestamp_version':bad})
                with self.assertRaises(ValueError):validate_state_versions(
                    {'format':{**modern['format'],'face_status_timestamp_version':bad}},state)

    def test_face_status_clock_advances_only_for_an_eligible_current_object(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.semantics import SemanticRegistry
        from quorune.zone_transitions import ZoneTransitionOwner
        from quorune.zone_object_state import ZoneObjectStateError
        from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics
        state=self.face_timestamp_state();state.timestamp_sequence=9
        mask=face_down_characteristics('morph')
        card=CardInstance(object_id='FACE',ref='FACE',oracle_id='face-source',printed_name='Face fixture',
            owner='A',controller='B',zone='battlefield',zone_timestamp=4,face_down=True,counters={'charge':2},
            marked_damage=1,tapped=True,acquired_control_turn_count=3,
            annotations={MORPH_FACE_DOWN_ANNOTATION: dict(mask)})
        from test_granted_skulk import record as fixture_record
        from quorune.zone_trigger_events import type_parts
        printed=replace(fixture_record('Morph {2}','Creature — Human'),oracle_id=card.oracle_id,name=card.printed_name)
        database=SimpleNamespace(by_oracle_id=lambda oracle_id: printed if oracle_id==printed.oracle_id else None)
        state.cards[card.object_id]=card
        owner=ZoneTransitionOwner(SimpleNamespace(state=state,card_db=database,_type_parts=type_parts,
            card_record=lambda source: database.by_oracle_id(source.oracle_id),semantics=SemanticRegistry()))
        identity=card.logical_object_id
        owner.turn_face_up(card,viewers=('A','B'))
        self.assertEqual((10,10,False,identity,{'charge':2},1,True,3),
            (state.timestamp_sequence,card.zone_timestamp,card.face_down,card.logical_object_id,card.counters,
             card.marked_damage,card.tapped,card.acquired_control_turn_count))
        self.assertEqual((['A','B'],['A','B']),(card.known_to,card.revealed_to))
        before=card.to_dict()
        with self.assertRaises(GameRuleError):owner.turn_face_up(card,viewers=('A','B'))
        self.assertEqual((10,before),(state.timestamp_sequence,card.to_dict()))
        card.face_down=True;card.annotations[MORPH_FACE_DOWN_ANNOTATION]=dict(mask);state.face_status_timestamp_version=None
        owner.turn_face_up(card,viewers=('A','B'))
        self.assertEqual((10,10,False),(state.timestamp_sequence,card.zone_timestamp,card.face_down))
        card.face_down=True;card.annotations[MORPH_FACE_DOWN_ANNOTATION]=dict(mask);state.face_status_timestamp_version=1
        for mode,clock,phased,viewers,source in ((True,10,False,('A','B'),card),
                (1,True,False,('A','B'),card),(1,8,False,('A','B'),card),
                (1,10,True,('A','B'),card),(1,10,False,('A',1),card),
                (1,10,False,('A','B'),replace(card))):
            state.face_status_timestamp_version=mode;state.timestamp_sequence=clock;card.phased_out=phased
            before=card.to_dict()
            with self.subTest(mode=mode,clock=clock,phased=phased,viewers=viewers,current=source is card):
                with self.assertRaises((ValueError,GameRuleError)):owner.turn_face_up(source,viewers=viewers)
                self.assertEqual((clock,before),(state.timestamp_sequence,card.to_dict()))

    def test_printed_turn_up_method_preserves_advertised_identity_and_fingerprint(self):
        from types import SimpleNamespace
        from quorune.rules.morph_actions import build_turn_face_up_offer
        host = SimpleNamespace(state=SimpleNamespace(revision=8), _cost_is_affordable=lambda *_args, **_kwargs: True)
        card = SimpleNamespace(
            ref='FACE-DOWN', printed_name='Generic printed creature',
            zone='battlefield', face_down=True, annotations={},
        )
        for method in ('morph', 'megamorph', 'disguise'):
            spec = SimpleNamespace(cost_text='{2}{G}', requirements_dict={'GENERIC': 2, 'G': 1}, method=method)
            with mock.patch('quorune.rules.morph_actions._eligible_spec', return_value=spec), mock.patch(
                'quorune.rules.morph_actions.public_face_down_method', return_value=method):
                advertised = build_turn_face_up_offer(host, 'A', card)
                rebuilt = build_turn_face_up_offer(host, 'A', card, method=method)
            self.assertEqual('turn-face-up:FACE-DOWN', advertised.action_id)
            self.assertEqual(advertised.fingerprint, rebuilt.fingerprint)
            with mock.patch('quorune.rules.morph_actions._eligible_spec', return_value=spec), mock.patch(
                'quorune.rules.morph_actions.public_face_down_method', return_value='manifest'):
                alternative = build_turn_face_up_offer(host, 'A', card, method=method)
            self.assertEqual('turn-face-up:FACE-DOWN:' + method, alternative.action_id)

    def test_fixed_mana_morph_descriptor_is_strict_and_registered(self):
        spec = compile_fixed_mana_morph("Morph {2}{W}.")
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual(
            {
                "GENERIC": 2,
                "W": 1,
                "U": 0,
                "B": 0,
                "R": 0,
                "G": 0,
                "C": 0,
            },
            spec.requirements_dict,
        )
        self.assertEqual("{2}{W}", spec.cost_text)
        self.assertEqual(spec, FixedManaMorphSpec.from_dict(spec.to_dict()))
        self.assertEqual(
            (spec,),
            default_fixed_mana_morph_registry().lower(
                morph_handler_descriptor(spec),
                None,
            ),
        )

        malformed = spec.to_dict()
        malformed["unknown"] = True
        with self.assertRaisesRegex(MorphError, "closed shape"):
            FixedManaMorphSpec.from_dict(malformed)
        descriptor = morph_handler_descriptor(spec)
        descriptor["event"] = "activate"
        with self.assertRaises(SemanticNodeError):
            default_fixed_mana_morph_registry().validate(descriptor)

        for unsupported in (
            "Morph {X}{R}",
            "Morph {2/W}",
            "Morph—Pay 5 life.",
            "Megamorph {1}{U}",
        ):
            with self.subTest(unsupported=unsupported):
                self.assertIsNone(compile_fixed_mana_morph(unsupported))

    def test_fixed_face_down_method_descriptors_are_method_pinned(self):
        for line, method, handler_id in (
            ("Megamorph {5}{G}", MEGAMORPH_CAST_METHOD, MEGAMORPH_HANDLER_ID),
            ("Disguise {4}{W}.", DISGUISE_CAST_METHOD, DISGUISE_HANDLER_ID),
        ):
            with self.subTest(method=method):
                spec = compile_fixed_mana_face_down_method(line)
                self.assertIsNotNone(spec)
                assert spec is not None
                self.assertEqual(method, spec.method)
                descriptor = {
                    "handler_id": handler_id,
                    "schema_version": 1,
                    "event": FACE_DOWN_METHOD_RUNTIME_EVENTS[method],
                    "requires_complete_card_program": True,
                    "face_down_method": spec.to_dict(),
                }
                self.assertEqual(
                    (spec,),
                    default_fixed_mana_morph_registry().lower(
                        descriptor,
                        None,
                    ),
                )

        for unsupported in (
            "Megamorph {X}{G}",
            "Disguise {2/W}",
            "Disguise—Pay 2 life.",
        ):
            with self.subTest(unsupported=unsupported):
                self.assertIsNone(
                    compile_fixed_mana_face_down_method(unsupported)
                )


    def test_fixed_hybrid_schema_options_and_historical_ordinary_shapes_are_strict(self):
        from dataclasses import replace
        for method in ('Morph','Megamorph','Disguise'):
            with self.subTest(method=method):
                spec=compile_fixed_mana_face_down_method(method+' {3}{W/U}{W/U}')
                self.assertIsNotNone(spec)
                self.assertEqual(2,spec.schema_version)
                self.assertEqual(spec,FixedManaMorphSpec.from_dict(spec.to_dict()))
                self.assertEqual((spec,),default_fixed_mana_morph_registry().lower(morph_handler_descriptor(spec),None))
                self.assertEqual({(0,2),(1,1),(2,0)},
                    {(o.requirements['W'],o.requirements['U']) for o in spec.mana_cost_options})
                self.assertTrue(all(o.requirements['GENERIC']==3 and o.life_payment==0 and o.snow_payment==0 for o in spec.mana_cost_options))
                for change in ({'schema_version':1},{'hybrid_symbols':()}, {'hybrid_symbols':('W/W',)},
                        {'hybrid_symbols':('W/P',)},{'hybrid_symbols':('W/u',)}, {'hybrid_symbols':('2/W',)}):
                    with self.subTest(change=change),self.assertRaises(MorphError):
                        replace(spec,**change)
        ordinary=FixedManaMorphSpec.from_cost('{2}{W}')
        self.assertEqual({'schema_version':1,'requirements':{'GENERIC':2,'W':1,'U':0,'B':0,'R':0,'G':0,'C':0}},ordinary.to_dict())
        from types import SimpleNamespace
        from quorune.rules.morph_actions import build_turn_face_up_offers
        spec=compile_fixed_mana_face_down_method('Disguise {W/U}{W/U}')
        reads=[]
        host=SimpleNamespace(state=SimpleNamespace(revision=4),
            _cost_is_affordable=lambda seat,requirements,**kw:(reads.append(kw) or True))
        card = SimpleNamespace(
            ref='HYBRID', printed_name='Generic hybrid diagnostic',
            zone='battlefield', face_down=True, annotations={},
        )
        for types, context in (({"creature"}, "mana-turn-creature-face-up-v1"),
                               ({"artifact"}, "mana-turn-face-up-v1")):
            with self.subTest(types=types):
                reads.clear()
                host._effective_type_parts = lambda current: (types, set())
                with mock.patch('quorune.rules.morph_actions._eligible_spec', return_value=spec), \
                        mock.patch('quorune.rules.morph_actions.public_face_down_method', return_value='disguise'):
                    offers = build_turn_face_up_offers(host, 'A', card)
                self.assertEqual(3, len(offers))
                self.assertEqual(3, len({offer.action_id for offer in offers}))
                self.assertEqual({(0, 2), (1, 1), (2, 0)},
                                 {(offer.to_dict()['requirements']['W'], offer.to_dict()['requirements']['U'])
                                  for offer in offers})
                self.assertEqual([{"spend_context": context}] * 3, reads)


class FixedManaMorphCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.capabilities = load_default_capability_registry()
        cls.registry_value = read_capability_registry_document(REGISTRY_PATH)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def compile(self, name: str, *, capabilities=None):
        return compile_oracle_card(
            self.db.lookup(name),
            capability_registry=capabilities or self.capabilities,
            capability_profile="commander_review",
        )

    def morph_node(self, name: str = "Lumithread Field", *, capabilities=None):
        ir = self.compile(name, capabilities=capabilities)
        return ir, next(
            node
            for node in ir.faces[0].nodes
            if "morph" in node.mechanics
        )

    def method_node(self, name: str, method: str, *, capabilities=None):
        ir = self.compile(name, capabilities=capabilities)
        return ir, next(
            node
            for node in ir.faces[0].nodes
            if method in node.mechanics
        )

    def test_fixed_mana_morph_compiles_source_spanned_typed_program(self):
        record = self.db.lookup("Lumithread Field")
        ir, node = self.morph_node()

        self.assertTrue(node.exact, ir.material_residuals)
        self.assertEqual("keyword_ability", node.kind)
        self.assertEqual("all", node.active_zone)
        self.assertEqual("morph.action", node.event)
        self.assertEqual(
            "morph-fixed-mana-face-down-special-action-v1",
            node.template_id,
        )
        self.assertEqual((MORPH_CAPABILITY_ID,), node.capability_dependencies)
        self.assertEqual(MORPH_HANDLER_ID, node.handlers[0]["handler_id"])
        self.assertEqual(
            record.oracle_text[node.span.start : node.span.end],
            node.text,
        )

        registry = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            registry,
            (record,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        program = next(
            program
            for program in registry.programs_for_oracle(record.oracle_id)
            if program.event == "morph.action"
        )
        self.assertEqual("trusted", program.trust_level)
        self.assertTrue(
            registry.card_program_for_oracle(record.oracle_id).trust_closure[
                "trusted"
            ]
        )

    def test_nonordinary_morph_costs_remain_residual(self):
        from quorune.morph import (
            VARIABLE_X_MORPH_CAPABILITY_ID,
            VARIABLE_X_MORPH_HANDLER_ID,
        )

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw["capabilities"]:
            if row["id"] == VARIABLE_X_MORPH_CAPABILITY_ID:
                row["status"] = "blocked"
                row["blockers"] = ["withheld for residual morph cost check"]
        blocked = CapabilityRegistry(raw)
        blocked.mark_evidence_verified(self.capabilities.evidence_fingerprint)
        variable_ir = compile_oracle_card(
            self.db.lookup("Warbreak Trumpeter", fuzzy=False),
            capability_registry=blocked,
            capability_profile="commander_review",
        )
        variable, = (
            node
            for face in variable_ir.faces
            for node in face.nodes
            if "morph" in node.mechanics
        )
        self.assertTrue(variable.lowerable)
        self.assertFalse(variable.exact)
        self.assertTrue(variable.residual_ids)
        self.assertTrue(variable_ir.material_residuals)
        self.assertEqual(
            "morph-variable-x-face-down-special-action-v1",
            variable.template_id,
        )
        self.assertEqual(
            (VARIABLE_X_MORPH_CAPABILITY_ID,),
            variable.capability_dependencies,
        )
        self.assertEqual(
            VARIABLE_X_MORPH_HANDLER_ID,
            variable.handlers[0]["handler_id"],
        )

        nonmana = self.compile("Gift of Doom")
        self.assertTrue(nonmana.material_residuals)
        self.assertFalse(
            any(
                node.template_id
                == "morph-fixed-mana-face-down-special-action-v1"
                for node in nonmana.faces[0].nodes
            )
        )

    def test_morph_dependency_fails_closed(self):
        value = deepcopy(self.registry_value)
        row = next(
            item
            for item in value["capabilities"]
            if item["id"] == MORPH_CAPABILITY_ID
        )
        row["status"] = "blocked"
        row["blockers"] = ["focused Morph dependency mutation"]
        _ir, node = self.morph_node(
            capabilities=CapabilityRegistry(value)
        )
        self.assertFalse(node.exact)
        self.assertTrue(node.residual_ids)

    def test_morph_compiler_mutation_is_killed(self):
        def assert_exact() -> None:
            _ir, node = self.morph_node()
            self.assertTrue(node.exact)
            self.assertEqual(MORPH_HANDLER_ID, node.handlers[0]["handler_id"])

        assert_exact()
        with mock.patch.object(
            keyword_nodes_module,
            "fixed_mana_morph_keyword_node",
            return_value=None,
        ):
            with self.assertRaises((AssertionError, StopIteration)):
                assert_exact()

    def test_fixed_face_down_methods_compile_and_fail_closed(self):
        for name, method, capability, handler in (
            (
                "Aerie Bowmasters",
                MEGAMORPH_CAST_METHOD,
                MEGAMORPH_CAPABILITY_ID,
                MEGAMORPH_HANDLER_ID,
            ),
            (
                "Defenestrated Phantom",
                DISGUISE_CAST_METHOD,
                DISGUISE_CAPABILITY_ID,
                DISGUISE_HANDLER_ID,
            ),
        ):
            with self.subTest(name=name):
                ir, node = self.method_node(name, method)
                self.assertTrue(node.exact, ir.material_residuals)
                self.assertEqual(
                    FACE_DOWN_METHOD_RUNTIME_EVENTS[method],
                    node.event,
                )
                self.assertEqual(
                    f"{method}-fixed-mana-face-down-special-action-v1",
                    node.template_id,
                )
                self.assertEqual((capability,), node.capability_dependencies)
                self.assertEqual(handler, node.handlers[0]["handler_id"])

                blocked = deepcopy(self.registry_value)
                row = next(
                    item
                    for item in blocked["capabilities"]
                    if item["id"] == capability
                )
                row["status"] = "blocked"
                row["blockers"] = ["focused face-down dependency mutation"]
                _blocked_ir, blocked_node = self.method_node(
                    name,
                    method,
                    capabilities=CapabilityRegistry(blocked),
                )
                self.assertFalse(blocked_node.exact)
                self.assertTrue(blocked_node.residual_ids)

        trigger_ir = self.compile("Shieldhide Dragon")
        trigger = next(
            node
            for node in trigger_ir.faces[0].nodes
            if node.event == "permanent.turned_face_up"
        )
        self.assertTrue(trigger.exact, trigger_ir.material_residuals)
        self.assertEqual(
            {
                "field": "card",
                "op": "eq",
                "value": "$source.ref",
            },
            trigger.event_condition,
        )
        self.assertIn(
            "trigger-event-normalized-public-action",
            trigger.mechanics,
        )

        with mock.patch.object(
            keyword_nodes_module,
            "fixed_mana_morph_keyword_node",
            return_value=None,
        ):
            mutated = self.compile("Aerie Bowmasters")
        self.assertTrue(mutated.material_residuals)


    def test_nine_actual_fixed_hybrid_disguise_originals_bind_completely(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        caps=load_default_capability_registry()
        for name in ('Dog Walker','Granite Witness','Undercover Crocodelf','Shady Informant',
                'Faerie Snoop','Sanguine Savior','Rakish Scoundrel','Gadget Technician','Riftburst Hellion'):
            with self.subTest(name=name):
                program=compile_best_available_card_program(self.db,self.db.lookup(name),
                    semantic_registry=SemanticRegistry(),capability_registry=caps,capability_profile='commander_review')
                self.assertTrue(bind_card_program_runtime(program,capability_registry=caps,profile='commander_review')['strict_capability_ready'],name)


class FixedManaMorphRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_rules_by_players.clear()
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = None
        session.engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        zone: str = "hand",
        seat: str = "B",
        promote_exact_capability_declarations: bool = False,
    ):
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=[seat] if zone in {"hand", "library"} else list(engine.seats),
            revealed_to=[] if zone in {"hand", "library"} else list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=promote_exact_capability_declarations,
        )
        return card

    @staticmethod
    def prepare_priority(session, seat: str = "B") -> None:
        engine = session.engine
        engine.state.active_player = seat
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority(seat)
        engine.pump()

    @staticmethod
    def resolve_spell_with_passes(session, card) -> None:
        for _ in range(12):
            if card.zone != "stack":
                return
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Face-down spell did not resolve")

    @staticmethod
    def pass_until(session, predicate, *, limit: int = 48) -> None:
        for _ in range(limit):
            if predicate():
                return
            principals = session.pending_principals()
            if not principals:
                raise AssertionError("Resolution stopped without a decision")
            decision = session.state.pending_decision
            if decision is not None and decision.kind == "trigger.order":
                controller = decision.actors[0]
                trigger_refs = [
                    item.ref
                    for batch in session.state.pending_trigger_batches
                    for item in batch.items
                    if item.controller == controller
                ]
                response = {
                    "action_id": "order",
                    "triggers": trigger_refs,
                }
            elif decision is not None and decision.kind == "arbiter.resolve":
                response = {"a": "resolve"}
            else:
                response = {"action_id": "pass"}
            result = session.act(principals[0], response)
            if not result.ok:
                raise AssertionError(
                    f"{result.summary}; principal={principals[0]}; "
                    f"decision={getattr(decision, 'kind', None)}"
                )
        raise AssertionError("Resolution did not converge")

    @staticmethod
    def choose_replacements(session, *, limit: int = 8) -> None:
        for _ in range(limit):
            decision = session.state.pending_decision
            if decision is None or decision.kind != "replacement.order":
                return
            seat = decision.actors[0]
            packet = StateProjector(
                session.engine.card_db,
                session.state,
            )._decision(f"pilot:{seat}")
            assert packet is not None
            selected = packet["ctx"]["options"][0]["id"]
            result = session.act(
                f"pilot:{seat}",
                {"a": "choose", "replacement": selected},
            )
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Replacement sequence did not converge")

    def cast_face_down(self, session, card, *, method: str) -> None:
        from quorune.turn_priority_owner import inspection_telemetry_scope
        with inspection_telemetry_scope(session.state):
            action = next(
                value
                for value in session.engine._priority_action_hints(
                    card.controller
                )["actions"]
                if value["id"] == f"cast-{method}:{card.ref}"
            )
        result = session.act(
            f"pilot:{card.controller}",
            {"action_id": action["id"]},
        )
        self.assertTrue(result.ok, result.summary)
        self.resolve_spell_with_passes(session, card)
        self.assertEqual("battlefield", card.zone)
        self.assertTrue(card.face_down)

    def test_megamorph_counter_precedes_face_up_trigger_and_replays(self):
        session = self.session(70237008, players=4)
        engine = session.engine
        card = self.add_card(
            session,
            name="Shieldhide Dragon",
            ref="MEGAMORPH-TRIGGER",
        )
        witness_ref = engine.create_token(
            "B",
            name="Dragon Witness",
            characteristics={
                "type_line": "Token Creature — Dragon",
                "power": "2",
                "toughness": "2",
            },
            reason="Megamorph face-up trigger witness",
        )[0]
        witness = engine._resolve_object("B", witness_ref)
        engine.state.players["B"].mana_pool.update({"W": 2, "C": 8})
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        self.cast_face_down(
            session,
            card,
            method=MEGAMORPH_CAST_METHOD,
        )
        offer = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action["id"] == f"turn-face-up:{card.ref}"
        )
        result = session.act("pilot:B", {"action_id": offer["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(card.face_down)
        self.assertEqual(1, card.counters.get("+1/+1", 0))
        self.assertEqual(0, witness.counters.get("+1/+1", 0))

        self.pass_until(
            session,
            lambda: witness.counters.get("+1/+1", 0) == 1,
        )
        self.assertEqual(1, card.counters.get("+1/+1", 0))
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "megamorph-trigger-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_actual_face_up_results_bind_to_the_turning_object(self):
        import test_bound_effect_programs as bound
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program

        cases = (
            ("Atarka Efreet", MEGAMORPH_CAST_METHOD, {"C": 5, "R": 1}, 1),
            ("Skirk Marauder", "morph", {"C": 5, "R": 1}, 2),
            ("Liege of the Axe", "morph", {"C": 4, "W": 1}, 0),
            ("Unstable Hulk", "morph", {"C": 6, "R": 2}, 0),
        )
        for index, (name, method, mana, damage) in enumerate(cases):
            with self.subTest(name=name):
                session = self.session(70237090 + index)
                engine = session.engine
                card = self.add_card(
                    session, name=name, ref="FACE-UP-RESULT", promote_exact_capability_declarations=True,
                )
                program = compile_best_available_card_program(
                    self.db, self.db.lookup(name), semantic_registry=engine.semantics,
                    capability_registry=self.capabilities, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(program, capability_registry=self.capabilities,
                                                    profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                engine.state.players["B"].mana_pool.update(mana)
                self.prepare_priority(session)
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                self.cast_face_down(session, card, method=method)
                self.assertFalse(engine.state.stack)
                self.assertNotIn(name, json.dumps(session.packet("pilot:A", full=True)))
                if name == "Liege of the Axe":
                    card.tapped = True
                    self.prepare_priority(session)
                    session.initial_checkpoint = checkpoint_envelope(engine.state)
                    session.commands.clear()
                    session.decisions.clear()

                action_id = f"turn-face-up:{card.ref}"
                offers = engine._priority_action_hints("B")["actions"]
                self.assertIn(action_id, {offer["id"] for offer in offers})
                result = session.act("pilot:B", {"action_id": action_id, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertFalse(card.face_down)
                if method == MEGAMORPH_CAST_METHOD:
                    self.assertEqual(1, card.counters.get("+1/+1"))
                if damage:
                    self.assertEqual("semantic.target", session.state.pending_decision.kind)
                    before = authoritative_state_hash(engine.state)
                    choice = {"action_id": "choose", "targets": ["A"]}
                    self.assertFalse(session.act("pilot:A", choice).ok)
                    self.assertEqual(before, authoritative_state_hash(engine.state))
                    selected = session.act("pilot:B", choice)
                    self.assertTrue(selected.ok, selected.summary)
                self.assertEqual(1, len(engine.state.stack))
                self.pass_until(session, lambda: not engine.state.stack)
                if damage:
                    self.assertEqual(40 - damage, engine.state.players["A"].life)
                elif name == "Liege of the Axe":
                    self.assertFalse(engine.state.cards[card.object_id].tapped)
                else:
                    self.assertEqual(8, engine._numeric_stat(card.object_id, "power"))
                    self.assertIn("trample", engine._combat_keywords(card))
                    skip, = engine.state.scheduled_turn_skips
                    self.assertEqual(("B", "turn", 1), (skip.player, skip.spec.boundary.value, skip.spec.count))
                bound.BoundEffectProgramRuntimeTests.replay(self, session, load=True)

    def test_megamorph_counter_replacement_suspends_and_replays(self):
        session = self.session(70237009, players=4)
        engine = session.engine
        card = self.add_card(
            session,
            name="Aerie Bowmasters",
            ref="MEGAMORPH-REPLACEMENT",
        )
        self.add_card(
            session,
            name="Vorinclex, Monstrous Raider",
            ref="B-VORINCLEX",
            zone="battlefield",
        )
        self.add_card(
            session,
            name="Doc Samson, Super Psychiatrist",
            ref="B-DOC",
            zone="battlefield",
        )
        engine.state.players["B"].mana_pool.update({"G": 1, "C": 8})
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        self.cast_face_down(
            session,
            card,
            method=MEGAMORPH_CAST_METHOD,
        )
        before_mana = sum(engine.state.players["B"].mana_pool.values())
        before_timestamp=engine.state.cards[card.object_id].zone_timestamp
        before_clock=engine.state.timestamp_sequence
        result = session.act(
            "pilot:B",
            {"action_id": f"turn-face-up:{card.ref}"},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        current = engine.state.cards[card.object_id]
        self.assertTrue(current.face_down)
        self.assertEqual((before_timestamp,before_clock),(current.zone_timestamp,engine.state.timestamp_sequence))
        self.assertEqual(0, current.counters.get("+1/+1", 0))
        self.assertEqual(
            before_mana,
            sum(engine.state.players["B"].mana_pool.values()),
        )
        self.assertIsNotNone(
            StateProjector(self.db, engine.state)._decision("pilot:B")
        )
        for seat in ("A", "C", "D"):
            self.assertIsNone(
                StateProjector(self.db, engine.state)._decision(
                    f"pilot:{seat}"
                )
            )

        self.choose_replacements(session)
        current = engine.state.cards[card.object_id]
        self.assertFalse(current.face_down)
        self.assertGreater(current.zone_timestamp,before_timestamp)
        self.assertGreater(current.counters.get("+1/+1", 0), 1)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "megamorph-replacement-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_disguise_ward_uses_face_down_characteristics_only(self):
        session = self.session(70237010, players=4)
        engine = session.engine
        card = self.add_card(
            session,
            name="Defenestrated Phantom",
            ref="DISGUISE-WARD",
        )
        murder = self.add_card(
            session,
            name="Murder",
            ref="WARD-MURDER",
            seat="A",
        )
        engine.state.players["B"].mana_pool.update({"W": 1, "C": 7})
        engine.state.players["A"].mana_pool.update({"B": 2, "C": 1})
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        self.cast_face_down(
            session,
            card,
            method=DISGUISE_CAST_METHOD,
        )
        self.pass_until(
            session,
            lambda: session.pending_principals() == ["pilot:A"],
        )
        result = session.act(
            "pilot:A",
            {
                "action_id": f"cast:{murder.ref}",
                "targets": [card.ref],
            },
        )
        self.assertTrue(result.ok, result.summary)
        ward_items = [
            item
            for item in engine.state.stack
            if item.semantic_key == "builtin:ward"
        ]
        ward_items.extend(
            item
            for batch in engine.state.pending_trigger_batches
            for item in batch.items
            if item.semantic_key == "builtin:ward"
        )
        self.assertEqual(1, len(ward_items))
        self.assertEqual(2, ward_items[0].context["cost"]["GENERIC"])
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "disguise-ward-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

        revealed = self.session(70237011, players=2)
        revealed_card = self.add_card(
            revealed,
            name="Defenestrated Phantom",
            ref="DISGUISE-REVEALED",
        )
        revealed.engine.state.players["B"].mana_pool.update(
            {"W": 1, "C": 7}
        )
        self.prepare_priority(revealed)
        self.cast_face_down(
            revealed,
            revealed_card,
            method=DISGUISE_CAST_METHOD,
        )
        result = revealed.act(
            "pilot:B",
            {"action_id": f"turn-face-up:{revealed_card.ref}"},
        )
        self.assertTrue(result.ok, result.summary)
        item = StackItem(
            stack_id="fixture:post-disguise-target",
            ref="S-post-disguise-target",
            kind="activated_ability",
            controller="A",
            label="Target revealed creature",
            semantic_key="fixture:post-disguise-target",
            targets=[revealed_card.ref],
            visibility=list(revealed.engine.seats),
        )
        revealed.engine.state.stack.append(item)
        self.assertEqual(
            [],
            collect_ward_occurrences(revealed.engine, item),
        )

    def test_layer_six_removal_uses_shared_face_down_method_query(self):
        for index, (name, method) in enumerate(
            (
                ("Aerie Bowmasters", MEGAMORPH_CAST_METHOD),
                ("Defenestrated Phantom", DISGUISE_CAST_METHOD),
            )
        ):
            with self.subTest(method=method):
                session = self.session(70237012 + index, players=2)
                engine = session.engine
                card = self.add_card(
                    session,
                    name=name,
                    ref=f"REMOVED-{method}",
                )
                engine.state.players["B"].mana_pool.update(
                    {"G": 1, "W": 1, "C": 8}
                )
                self.prepare_priority(session)
                self.cast_face_down(session, card, method=method)
                create_resolution_continuous_effect(
                    engine,
                    source=ResolutionEffectSource(
                        stack_ref=f"test:remove-{method}"
                    ),
                    targets=(card,),
                    layer=Layer.ABILITY,
                    sublayer="6",
                    operations=(
                        ContinuousOperation("remove_all_abilities"),
                    ),
                )
                self.assertNotIn(
                    method,
                    {
                        keyword.casefold()
                        for keyword in engine._effective_card_data(
                            card,
                            ignore_face_down=True,
                        )["keywords"]
                    },
                )
                self.assertFalse(
                    any(
                        action["id"] == f"turn-face-up:{card.ref}"
                        for action in engine._priority_action_hints("B")[
                            "actions"
                        ]
                    )
                )

                self.assertIsNotNone(
                    compiled_fixed_mana_face_down_method_spec(
                        engine,
                        card,
                        method=method,
                    )
                )

    def test_morph_cast_turn_up_privacy_and_replay(self):
        self._morph_timestamp_journey(legacy_timestamp=False)

    def test_legacy_absent_face_status_timestamp_retains_native_morph_hashes(self):
        self._morph_timestamp_journey(legacy_timestamp=True)

    def _morph_timestamp_journey(self,*,legacy_timestamp):
        session = self.session(70237001, players=4)
        if legacy_timestamp:session.state.face_status_timestamp_version=None
        else:self.assertEqual(1,session.state.face_status_timestamp_version)
        engine = session.engine
        card = self.add_card(session, name="Lumithread Field", ref="MORPH1")
        witness_ref = engine.create_token(
            "B",
            name="Morph Witness",
            characteristics={
                "type_line": "Token Creature",
                "power": "2",
                "toughness": "2",
            },
            reason="Morph rules fixture",
        )[0]
        witness = engine._resolve_object("B", witness_ref)
        engine.state.players["B"].mana_pool.update(
            {"W": 1, "C": 4}
        )
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        actions = engine._priority_action_hints("B")["actions"]
        ordinary = next(
            action
            for action in actions
            if action.get("card") == card.ref and action["id"] == f"cast:{card.ref}"
        )
        morph = next(
            action
            for action in actions
            if action["id"] == f"cast-morph:{card.ref}"
        )
        self.assertEqual("{1}{W}", ordinary["cost"])
        self.assertEqual("{3}", morph["cost"])
        self.assertEqual("morph", morph["cast_method"])

        result = session.act(
            "pilot:B",
            {"action_id": morph["id"]},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", card.zone)
        self.assertTrue(card.face_down)
        effective = engine._effective_card_data(card)
        self.assertEqual("", effective["name"])
        self.assertEqual("", effective["mana_cost"])
        self.assertEqual(0, effective["mana_value"])
        self.assertEqual("Creature", effective["type_line"])
        self.assertEqual("2", effective["power"])
        self.assertEqual("2", effective["toughness"])
        self.assertEqual([], effective["keywords"])
        opponent = json.dumps(
            session.packet("pilot:A", full=True),
            sort_keys=True,
        )
        owner = json.dumps(
            session.packet("pilot:B", full=True)["state"],
            sort_keys=True,
        )
        self.assertNotIn(card.printed_name, opponent)
        self.assertIn(card.printed_name, owner)
        self.assertIn("Face-down spell", opponent)

        self.resolve_spell_with_passes(session, card)
        self.assertEqual("battlefield", card.zone)
        self.assertTrue(card.face_down)
        self.assertEqual("2", engine._effective_card_data(witness)["toughness"])
        self.assertNotIn(
            card.printed_name,
            json.dumps(
                session.packet("pilot:A", full=True),
                sort_keys=True,
            ),
        )

        turn_offer = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action["id"] == f"turn-face-up:{card.ref}"
        )
        self.assertEqual("{1}{W}", turn_offer["cost"])
        before_timestamp=card.zone_timestamp
        result = session.act(
            "pilot:B",
            {"action_id": turn_offer["id"]},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(card.face_down)
        if legacy_timestamp:self.assertEqual(before_timestamp,card.zone_timestamp)
        else:self.assertGreater(card.zone_timestamp,before_timestamp)
        self.assertEqual("Enchantment", engine._effective_card_data(card)["type_line"])
        self.assertEqual("3", engine._effective_card_data(witness)["toughness"])
        self.assertIn(
            card.printed_name,
            json.dumps(
                session.packet("pilot:A", full=True)["state"],
                sort_keys=True,
            ),
        )
        self.assertFalse(engine.state.stack)
        self.assertEqual("B", engine.state.priority_player)
        self.assertTrue(
            any(event.code == "permanent.turn_face_up" for event in engine.state.events)
        )
        expected_hash = authoritative_state_hash(engine.state)

        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "morph-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_face_down_static_source_is_inert_until_turned_face_up(self):
        session = self.session(70237002, players=2)
        engine = session.engine
        card = self.add_card(
            session,
            name="Lumithread Field",
            ref="MORPH2",
            zone="hand",
        )
        witness_ref = engine.create_token(
            "B",
            name="Static Witness",
            characteristics={
                "type_line": "Token Creature",
                "power": "1",
                "toughness": "1",
            },
            reason="Morph static-source fixture",
        )[0]
        witness = engine._resolve_object("B", witness_ref)
        engine.state.players["B"].mana_pool.update({"W": 1, "C": 4})
        self.prepare_priority(session)
        morph = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action["id"] == f"cast-morph:{card.ref}"
        )
        engine.permissions.invalidate_current()
        engine._cast("B", morph)
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

        self.assertTrue(card.face_down)
        self.assertEqual("1", engine._effective_card_data(witness)["toughness"])
        engine.state.priority_player = "B"
        commit_turn_face_up(
            engine,
            seat="B",
            response={"card": card.ref, "pay": "auto"},
        )
        self.assertEqual("2", engine._effective_card_data(witness)["toughness"])

    def test_stale_or_ability_removed_turn_up_rolls_back(self):
        session = self.session(70237003, players=2)
        engine = session.engine
        card = self.add_card(
            session,
            name="Lumithread Field",
            ref="MORPH3",
            zone="hand",
        )
        engine.state.players["B"].mana_pool.update({"W": 1, "C": 4})
        self.prepare_priority(session)
        morph = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action["id"] == f"cast-morph:{card.ref}"
        )
        engine.permissions.invalidate_current()
        engine._cast("B", morph)
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        engine.state.priority_player = "B"
        offer = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action["id"] == f"turn-face-up:{card.ref}"
        )
        removed = create_resolution_continuous_effect(
            engine,
            source=ResolutionEffectSource(
                stack_ref="test:morph-remove-all-abilities"
            ),
            targets=(card,),
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        self.assertIsNotNone(removed)
        self.assertNotIn(
            "morph",
            {
                keyword.casefold()
                for keyword in engine._effective_card_data(
                    card, ignore_face_down=True
                )["keywords"]
            },
        )
        before = authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(GameRuleError, "cannot currently"):
            commit_turn_face_up(
                engine,
                seat="B",
                response=offer,
            )

        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertTrue(card.face_down)

    def test_stale_morph_cast_contract_rolls_back_before_payment(self):
        session = self.session(70237006, players=2)
        engine = session.engine
        card = self.add_card(
            session,
            name="Lumithread Field",
            ref="MORPH6",
            zone="hand",
        )
        engine.state.players["B"].mana_pool["C"] = 3
        self.prepare_priority(session)
        offer = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action["id"] == f"cast-morph:{card.ref}"
        )
        proposal = build_cast_proposal(
            engine,
            CastProposalRequest.from_submission("B", offer),
        )
        card.annotations["copy_overrides"] = {"name": "Copied fixture"}
        before = authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(CastProposalError, "changed before commit"):
            commit_cast(engine, proposal, offer)

        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("hand", card.zone)
        self.assertEqual(3, engine.state.players["B"].mana_pool["C"])

    def test_face_down_departure_reveals_identity_and_resets_method(self):
        session = self.session(70237005, players=4)
        engine = session.engine
        card = self.add_card(
            session,
            name="Lumithread Field",
            ref="MORPH5",
            zone="hand",
        )
        engine.state.players["B"].mana_pool["C"] = 3
        self.prepare_priority(session)
        morph = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action["id"] == f"cast-morph:{card.ref}"
        )
        engine.permissions.invalidate_current()
        engine._cast("B", morph)
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertTrue(card.face_down)
        self.assertNotIn(
            card.printed_name,
            json.dumps(session.packet("pilot:A", full=True), sort_keys=True),
        )

        engine.move_card(
            card.object_id,
            "graveyard",
            reason="Morph departure reveal fixture",
        )

        self.assertEqual("graveyard", card.zone)
        self.assertFalse(card.face_down)
        self.assertNotIn("face_down_method", card.annotations)
        self.assertNotIn("face_down_characteristics", card.annotations)
        self.assertIn(
            card.printed_name,
            json.dumps(session.packet("pilot:A", full=True), sort_keys=True),
        )

    def test_face_down_return_to_hand_reveals_only_the_departing_card(self):
        self._face_down_return_to_hand(legacy=False)

    def test_legacy_face_down_return_to_hand_keeps_original_replay_visibility(self):
        self._face_down_return_to_hand(legacy=True)

    def _face_down_return_to_hand(self, *, legacy):
        session = self.session(708_900_1)
        if legacy:
            session.state.face_down_departure_reveal_version = None
        card = self.add_card(session, name="Lumithread Field", ref="REVEAL-DEPARTURE")
        hidden = self.add_card(session, name="Zoetic Cavern", ref="UNRELATED-PRIVATE-CARD")
        spell = self.add_card(session, name="Unsummon", ref="BOUNCE-FACE-DOWN", seat="C",
                              promote_exact_capability_declarations=True)
        session.state.players["B"].mana_pool["C"] = 3
        session.state.players["C"].mana_pool["U"] = 1
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

        self.cast_face_down(session, card, method="morph")
        hidden_packet = json.dumps(session.packet("pilot:D", full=True))
        self.assertNotIn(card.printed_name, hidden_packet)
        self.assertNotIn(hidden.ref, hidden_packet)
        passed = session.act("pilot:B", {"action_id": "pass"})
        self.assertTrue(passed.ok, passed.summary)
        self.assertEqual(["pilot:C"], session.pending_principals())
        cast = session.act("pilot:C", {"action_id": f"cast:{spell.ref}", "targets": [card.ref]})
        self.assertTrue(cast.ok, cast.summary)
        self.resolve_spell_with_passes(session, spell)

        self.assertEqual("hand", card.zone)
        self.assertFalse(card.face_down)
        self.assertNotIn("face_down_method", card.annotations)
        self.assertFalse(card.revealed_to)
        self.assertEqual(["B"] if legacy else list(session.engine.seats), card.known_to)
        events = [event for event in session.state.events
                  if event.code == "card.reveal" and event.details.get("object") == card.ref]
        self.assertEqual(0 if legacy else 1, len(events))
        if events:
            self.assertEqual(("B", card.printed_name), (events[0].details["player"], events[0].details["card"]))
        packet = json.dumps(session.packet("pilot:D", full=True))
        self.assertEqual(not legacy, card.printed_name in packet)
        self.assertNotIn(hidden.ref, packet)
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "face-down-hand-departure"
            session.save(directory)
            replay = replay_record(directory, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_turn_up_checks_stack_controller_and_stale_payment_before_committing(self):
        from quorune.rules.morph_actions import build_turn_face_up_offer

        session = self.session(7080701, players=4)
        engine = session.engine
        card = self.add_card(session, name="Zoetic Cavern", ref="TURN7")
        engine.state.players["B"].mana_pool["C"] = 5
        self.prepare_priority(session)
        morph = next(row for row in engine._priority_action_hints("B")["actions"]
                     if row["id"] == f"cast-morph:{card.ref}")
        engine.permissions.invalidate_current()
        engine._cast("B", morph)
        engine.state.priority_player = "B"
        self.assertEqual("stack", card.zone)
        self.assertTrue(card.face_down)
        before = authoritative_state_hash(engine.state)
        self.assertIsNone(build_turn_face_up_offer(engine, "B", card))
        with self.assertRaises(GameRuleError):
            commit_turn_face_up(engine, seat="B", response={"card": card.ref, "pay": "auto"})
        self.assertEqual(before, authoritative_state_hash(engine.state))

        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        engine.state.priority_player = "B"
        self.assertEqual("battlefield", card.zone)
        self.assertIsNone(build_turn_face_up_offer(engine, "A", card))
        offer = build_turn_face_up_offer(engine, "B", card)
        self.assertIsNotNone(offer)
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "stale"):
            commit_turn_face_up(engine, seat="B", response={
                "card": card.ref, "pay": "auto", "proposal_fingerprint": offer.fingerprint,
                "expiry_revision": engine.state.revision - 2,
            })
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(2, engine.state.players["B"].mana_pool["C"])
        self.assertTrue(card.face_down)

    def test_animated_morph_land_restores_copy_values_without_reentry(self):
        session = self.session(7080801, players=4)
        engine = session.engine
        card = self.add_card(session, name="Zoetic Cavern", ref="TURN8")
        engine.state.players["B"].mana_pool["C"] = 5
        self.prepare_priority(session)
        self.cast_face_down(session, card, method="morph")
        identity = card.logical_object_id, card.entered_battlefield_turn_sequence
        masked = engine._copyable_characteristics(card)
        self.assertEqual(("Creature", "2", "2"),
                         (masked["type_line"], masked["power"], masked["toughness"]))
        self.assertFalse(masked.get("name"))
        self.assertFalse(masked.get("mana_cost"))
        animation = create_resolution_continuous_effect(
            engine, source=ResolutionEffectSource(stack_ref="test:animate-cavern"),
            targets=(card,), layer=Layer.TYPE, sublayer="4",
            operations=(ContinuousOperation("add_types", ("Creature",), field="card_types"),),
        )
        self.assertIsNotNone(animation)
        create_resolution_continuous_effect(
            engine, source=ResolutionEffectSource(stack_ref="test:animate-cavern"),
            targets=(card,), layer=Layer.POWER_TOUGHNESS, sublayer="7b",
            operations=(ContinuousOperation("set_power_toughness", (2, 2)),),
        )
        from quorune.face_down_copy import revealed_face_down_characteristics

        before = authoritative_state_hash(engine.state)
        revealed = revealed_face_down_characteristics(engine, card)
        self.assertEqual(("Zoetic Cavern", "Land"), (revealed["name"], revealed["type_line"]))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("Creature", engine._effective_card_data(card)["type_line"])
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "B"
        start = len(engine.state.events)
        commit_turn_face_up(engine, seat="B", response={"card": card.ref, "pay": "auto"})
        self.assertEqual(identity, (card.logical_object_id, card.entered_battlefield_turn_sequence))
        restored = engine._copyable_characteristics(card)
        self.assertEqual(("Zoetic Cavern", "Land"), (restored["name"], restored["type_line"]))
        types = engine._type_parts(engine._effective_card_data(card)["type_line"])[0]
        self.assertTrue({"land", "creature"}.issubset(types))
        codes = [event.code for event in engine.state.events[start:]]
        self.assertEqual(1, codes.count("permanent.turn_face_up"))
        self.assertNotIn("zone.change", codes)
        self.assertNotIn("landfall", codes)

    def test_prospective_copy_lookup_precedes_status_and_turn_up_dispatch(self):
        from unittest.mock import patch
        from quorune.rules import morph_actions
        from quorune.semantic_runtime import entry_copy

        session = self.session(7081101, players=4)
        engine = session.engine
        card = self.add_card(session, name="Lumithread Field", ref="TURN11")
        engine.state.players["B"].mana_pool.update({"C": 4, "W": 1})
        self.prepare_priority(session)
        self.cast_face_down(session, card, method="morph")
        engine.state.priority_player = "B"
        order = []
        lookup = entry_copy.resolve_face_up_copy
        dispatch = morph_actions.dispatch_permanent_turn_face_up

        def observe_lookup(host, source, *, preview, selections):
            self.assertIs(card, source)
            self.assertTrue(source.face_down)
            self.assertFalse(preview.face_down)
            self.assertEqual(card.logical_object_id, preview.logical_object_id)
            result = lookup(host, source, preview=preview, selections=selections)
            order.append("lookup")
            return result

        def observe_dispatch(host, source, actor, *, announced_x=None):
            self.assertIs(card, source)
            self.assertFalse(source.face_down)
            self.assertEqual("Lumithread Field", host._effective_card_data(source)["name"])
            order.append("dispatch")
            return dispatch(host, source, actor, announced_x=announced_x)

        with patch.object(entry_copy, "resolve_face_up_copy", observe_lookup), patch.object(
            morph_actions, "dispatch_permanent_turn_face_up", observe_dispatch
        ):
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            commit_turn_face_up(engine, seat="B", response={"card": card.ref, "pay": "auto"})
        self.assertEqual(["lookup", "dispatch"], order)

    def test_land_card_has_only_the_trusted_morph_cast_offer(self):
        session = self.session(70237004, players=2)
        card = self.add_card(session, name="Zoetic Cavern", ref="MORPH4")
        session.engine.state.players["B"].mana_pool["C"] = 3
        self.prepare_priority(session)

        actions = [
            action
            for action in session.engine._priority_action_hints("B")["actions"]
            if action.get("card") == card.ref and action["action"] == "cast"
        ]
        self.assertEqual([f"cast-morph:{card.ref}"], [row["id"] for row in actions])
        self.assertIsNotNone(compiled_fixed_mana_morph_spec(session.engine, card))

    def test_partial_card_does_not_receive_a_morph_cast_offer(self):
        session = self.session(70237007, players=2)
        card = self.add_card(session, name="Kheru Spellsnatcher", ref="MORPH-PARTIAL")
        session.engine.state.players["B"].mana_pool["C"] = 3
        self.prepare_priority(session)

        actions = session.engine._priority_action_hints("B")["actions"]
        self.assertFalse(
            any(row.get("id") == f"cast-morph:{card.ref}" for row in actions)
        )
        self.assertIsNone(compiled_fixed_mana_morph_spec(session.engine, card))
        program = next(
            program
            for program in session.engine.semantics.programs_for_oracle(
                card.oracle_id,
                event="morph.action",
            )
            if any(
                descriptor.get("handler_id") == MORPH_HANDLER_ID
                for descriptor in program.handlers
            )
        )
        self.assertEqual(
            {
                "schema_version": 1,
                "oracle_ir_status": "partial",
                "material_residual_count": 1,
            },
            program.provenance["card_program_admission"],
        )

    def test_actual_brine_elemental_schedules_each_opponents_next_untap_on_turn_up(self):
        session = self.session(70237011)
        engine = session.engine
        card = self.add_card(session, name="Brine Elemental", ref="BRINE")
        engine.state.players["B"].mana_pool.update({"C": 8, "U": 2})
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        before = authoritative_state_hash(session.state)
        offer = next(
            row for row in session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row["id"] == f"cast-morph:{card.ref}"
        )
        self.assertEqual(before, authoritative_state_hash(session.state))
        cast = session.act("pilot:B", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.resolve_spell_with_passes(session, card)
        self.assertTrue(card.face_down)
        self.assertNotIn(card.printed_name, json.dumps(session.packet("pilot:A", full=True)))
        self.assertFalse(session.state.scheduled_turn_skips)
        offer = next(
            row for row in session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row["id"] == f"turn-face-up:{card.ref}"
        )
        turned = session.act("pilot:B", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(turned.ok, turned.summary)
        self.pass_until(session, lambda: bool(session.state.scheduled_turn_skips))
        self.assertEqual({"A", "C", "D"}, {grant.player for grant in session.state.scheduled_turn_skips})
        self.assertEqual(3, len(session.state.scheduled_turn_skips))
        self.assertTrue(all(grant.spec.boundary.value == "untap" for grant in session.state.scheduled_turn_skips))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "brine-replay"
            session.save(path)
            replay = replay_record(path, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])


    def test_actual_hybrid_disguise_cast_and_green_turn_up_preserve_privacy_and_replay(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        record=self.db.lookup('Riftburst Hellion')
        program=compile_best_available_card_program(self.db,record,
            semantic_registry=SemanticRegistry(),capability_registry=self.capabilities,
            capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.capabilities,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],'Actual Riftburst Hellion must be completely admitted')
        session=self.session(528001)
        engine=session.engine
        card=self.add_card(session,name='Riftburst Hellion',ref='HYBRID-HELLION')
        engine.state.players['B'].mana_pool.update({'G':2,'C':7})
        self.prepare_priority(session)
        session.initial_checkpoint=checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.cast_face_down(session,card,method=DISGUISE_CAST_METHOD)
        import test_bound_effect_programs as bound
        session=bound.BoundEffectProgramRuntimeTests.replay(self,session,load=True)
        engine=session.engine
        card=engine.state.cards[card.object_id]
        self.assertNotIn(card.printed_name,json.dumps(session.packet('pilot:A',full=True)))
        self.assertEqual((2,2),(engine._numeric_stat(card.object_id,'power'),engine._numeric_stat(card.object_id,'toughness')))
        offers=engine._priority_action_hints('B')['actions']
        offer=next(row for row in offers if row['id'].startswith('turn-face-up:'+card.ref)
            and row['requirements'].get('G')==2)
        before=authoritative_state_hash(engine.state)
        self.assertFalse(session.act('pilot:A',{'action_id':offer['id']}).ok)
        self.assertEqual(before,authoritative_state_hash(engine.state))
        for forged in (None,'complex-999','complex-3'):
            before=authoritative_state_hash(engine.state)
            rejected=session.act('pilot:B',{'action_id':offer['id'],'mana_cost_option':forged,'pay':'auto'})
            self.assertFalse(rejected.ok)
            self.assertEqual(before,authoritative_state_hash(engine.state))
        card=engine.state.cards[card.object_id]
        accepted=session.act('pilot:B',{'action_id':offer['id'],'pay':'auto','requirements':{},'cost':'{0}'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertFalse(card.face_down)
        self.assertFalse(engine.state.stack)
        self.assertEqual('B',engine.state.priority_player)
        self.assertEqual((6,7),(engine._numeric_stat(card.object_id,'power'),engine._numeric_stat(card.object_id,'toughness')))
        self.assertEqual(0,engine.state.players['B'].mana_pool.get('G',0))
        self.assertEqual(0,engine.state.players['B'].mana_pool.get('C',0))
        self.assertIn('reach',engine._combat_keywords(card))
        self.assertIn(card.printed_name,json.dumps(session.packet('pilot:A',full=True)))
        expected=authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as directory:
            session.save(Path(directory)/'hybrid-face-down')
            replay=replay_record(Path(directory)/'hybrid-face-down',self.db,verify=True)
        self.assertTrue(replay['ok'],replay)
        self.assertEqual(expected,replay['final_state_hash'])


    def test_actual_hybrid_dog_walker_all_payments_trigger_after_turn_up_and_load(self):
        import test_bound_effect_programs as bound
        for index,(red,white) in enumerate(((2,0),(1,1),(0,2))):
            with self.subTest(red=red,white=white):
                session=self.session(528010+index)
                engine=session.engine
                card=self.add_card(session,name='Dog Walker',ref='HYBRID-DOG')
                engine.state.players['B'].mana_pool.update({'C':3,'R':red,'W':white})
                self.prepare_priority(session)
                session.initial_checkpoint=checkpoint_envelope(engine.state)
                session.commands.clear();session.decisions.clear()
                cast=session.act('pilot:B',{'action_id':'cast-disguise:'+card.ref,
                    'pay':'manual','payment':{'C':3}})
                self.assertTrue(cast.ok,cast.summary)
                self.resolve_spell_with_passes(session,card)
                self.assertTrue(card.face_down)
                rows=engine._priority_action_hints('B')['actions']
                offered=[r for r in rows if r['id'].startswith('turn-face-up:'+card.ref)]
                self.assertEqual(1,len(offered))
                self.assertEqual((red,white),(offered[0]['requirements']['R'],offered[0]['requirements']['W']))
                tokens={c.object_id for c in engine.state.cards.values() if c.object_kind=='token'}
                self.assertTrue(session.act('pilot:B',{'action_id':offered[0]['id'],'pay':'auto'}).ok)
                self.assertFalse(card.face_down)
                self.assertFalse(card.tapped)
                self.assertIn('vigilance',engine._combat_keywords(card))
                self.assertEqual(1,len(engine.state.stack))
                for color in ('C','R','W'):self.assertEqual(0,engine.state.players['B'].mana_pool.get(color,0))
                session=bound.BoundEffectProgramRuntimeTests.replay(self,session,load=True)
                engine=session.engine
                self.pass_until(session,lambda:not engine.state.stack)
                made=[c for c in engine.state.cards.values() if c.object_kind=='token' and c.object_id not in tokens and c.zone=='battlefield']
                self.assertEqual(2,len(made))
                for token in made:
                    self.assertEqual('B',token.controller);self.assertTrue(token.tapped)
                    self.assertIn('dog',engine._effective_card_data(token)['type_line'].casefold())
                    self.assertEqual((1,1),(engine._numeric_stat(token.object_id,'power'),engine._numeric_stat(token.object_id,'toughness')))
                bound.BoundEffectProgramRuntimeTests.replay(self,session,load=True)

    def test_hybrid_payment_omission_mutant_is_killed_after_complete_original_admission(self):
        from unittest.mock import PropertyMock
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.replacement.immutable import FrozenMap
        bad=ActivationManaCostOption('complex-1',FrozenMap({'GENERIC':0,'G':2}))
        with mock.patch.object(FixedManaMorphSpec,'mana_cost_options',new_callable=PropertyMock,return_value=(bad,)):
            with self.assertRaises(AssertionError):
                self.test_actual_hybrid_disguise_cast_and_green_turn_up_preserve_privacy_and_replay()


    def test_actual_manifested_hybrid_original_uses_its_disguise_alternative_after_load(self):
        import test_bound_effect_programs as bound
        session=self.session(528020)
        engine=session.engine
        card=self.add_card(session,name='Riftburst Hellion',ref='MANIFEST-HYBRID',zone='library')
        spell=self.add_card(session,name='Soul Summons',ref='ACTUAL-MANIFEST')
        library=engine.state.players['B'].zones['library']
        library.remove(card.object_id);library.append(card.object_id)
        engine.state.players['B'].mana_pool.update({'C':5,'W':1,'G':2})
        self.prepare_priority(session)
        session.initial_checkpoint=checkpoint_envelope(engine.state)
        session.commands.clear();session.decisions.clear()
        cast=session.act('pilot:B',{'action_id':'cast:'+spell.ref,'pay':'manual','payment':{'C':1,'W':1}})
        self.assertTrue(cast.ok,cast.summary)
        self.resolve_spell_with_passes(session,spell)
        self.assertEqual('battlefield',card.zone)
        self.assertTrue(card.face_down)
        self.assertEqual([],engine._effective_card_data(card)['keywords'])
        self.assertNotIn(card.printed_name,json.dumps(session.packet('pilot:A',full=True)))
        session=bound.BoundEffectProgramRuntimeTests.replay(self,session,load=True)
        engine=session.engine;card=engine.state.cards[card.object_id]
        offers=[r for r in engine._priority_action_hints('B')['actions'] if r['id'].startswith('turn-face-up:'+card.ref)]
        self.assertEqual(1,len(offers))
        self.assertEqual('disguise',offers[0]['method'])
        self.assertIn(':disguise:',offers[0]['id'])
        self.assertEqual(2,offers[0]['requirements']['G'])
        accepted=session.act('pilot:B',{'action_id':offers[0]['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        self.assertFalse(card.face_down)
        self.assertFalse(engine.state.stack)
        self.assertEqual((6,7),(engine._numeric_stat(card.object_id,'power'),engine._numeric_stat(card.object_id,'toughness')))
        self.assertIn('reach',engine._combat_keywords(card))
        self.assertEqual(0,engine.state.players['B'].mana_pool.get('C',0))
        self.assertEqual(0,engine.state.players['B'].mana_pool.get('G',0))
        bound.BoundEffectProgramRuntimeTests.replay(self,session,load=True)


if __name__ == "__main__":
    unittest.main()
