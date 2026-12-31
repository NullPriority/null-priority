from __future__ import annotations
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

from quorune.object_predicate import ObjectQuerySpec
from quorune.semantic_runtime.conditional_continuous import _validate_target
from test_fixed_direct_target_predicates import record
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.record import authoritative_state_hash
from common import ROOT
from scripts.build_test_database import build_fixture_database
import test_mixed_permanent_targets as native_mixed
import test_qualified_attack_subjects as qualified_attacks
import test_ring_native_actions as turns
from native_database_fixture import native_database_teardown, finish_bound_native_database
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from test_controller_creature_keyword_absence import register_card
from quorune.ability_fragments import CombatKeywordTriggerKind, CombatKeywordTriggerSpec, ability_fragment_to_dict
from quorune.attachments import attach_objects


class ConditionalReceiverUnionModelTests(unittest.TestCase):
    def descriptor(self):
        source=record('As long as there are four or more card types among cards in your graveyard, '
            'Insects and Spiders you control get +1/+1 and have deathtouch.',suffix=596001,type_line='Enchantment')
        ir=compile_oracle_card(source,capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        self.assertFalse(ir.material_residuals)
        node=ir.faces[0].nodes[0]
        self.assertIn('state_query.permanent.receiver_union',node.capability_dependencies)
        return node.handlers[0]['target']

    def test_compiler_produced_conditional_union_is_accepted_by_its_registered_owner(self):
        target=self.descriptor()
        result=_validate_target(target)
        self.assertIsNotNone(result)

    def test_conditional_union_keeps_reserved_scope_and_template_references_closed(self):
        target=self.descriptor();query=ObjectQuerySpec.from_dict(target['predicate'])
        for fields in ({'owner':'A'},{'controller':'A'},{'excluded_controllers':('B',)},{'exclude_ref':'physical:foreign'}):
            with self.subTest(fields=fields),self.assertRaises(ValueError):
                _validate_target({**target,'predicate':replace(query,**fields).to_dict()})
        branch=replace(query.any_of[0],exclude_ref='physical:foreign')
        with self.assertRaises(ValueError):
            _validate_target({**target,'predicate':replace(query,any_of=(branch,query.any_of[1])).to_dict()})

    def test_branch_source_placeholder_uses_existing_live_union_binding(self):
        from quorune.semantic_runtime.continuous_components import _fixed_query_effect_predicate
        target=self.descriptor();query=ObjectQuerySpec.from_dict(target['predicate'])
        query=replace(query,any_of=(replace(query.any_of[0],exclude_ref='$source'),query.any_of[1]))
        _validate_target({**target,'predicate':query.to_dict()})
        bound=_fixed_query_effect_predicate(query,target_controller='source_controller',exclude_source=False,
            context=SimpleNamespace(source_ref='original-source',source_controller='B'))
        self.assertEqual('B',bound.controller)
        self.assertEqual(('original-source',None),tuple(part.exclude_ref for part in bound.any_of))

    def test_omitting_template_reference_validation_is_detected(self):
        method='test_conditional_union_keeps_reserved_scope_and_template_references_closed'
        with patch('quorune.object_query_union.validate_receiver_union_template',return_value=None):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()

    def test_mount_vehicle_anthem_has_a_closed_mixed_subtype_scope(self):
        from quorune.semantic_runtime.components import validate_runtime_handler_descriptors
        from quorune.semantic_runtime.context import SemanticNodeError

        source = record("Mounts and Vehicles you control get +1/+1.", suffix=596002, type_line="Creature")
        registry = load_default_capability_registry()
        ir = compile_oracle_card(source, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        handler, = node.handlers
        condition = handler["condition"]
        self.assertEqual("source_controller", condition["target_controller"])
        predicate = ObjectQuerySpec.from_dict(condition["predicate"])
        self.assertEqual(ObjectQuerySpec(zones=("battlefield",), subtypes_any=("mount", "vehicle")), predicate)
        validate_runtime_handler_descriptors(node.handlers)
        for invalid in (
            {**condition, "predicate": replace(predicate, subtypes_any=("equipment", "vehicle")).to_dict()},
            {**condition, "target_controller": "any"},
        ):
            with self.subTest(condition=invalid), self.assertRaises(SemanticNodeError):
                validate_runtime_handler_descriptors(({**handler, "condition": invalid},))


class ConditionalReceiverUnionRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=native_mixed.MixedPermanentTargetRuntimeTests.session
    add=native_mixed.MixedPermanentTargetRuntimeTests.add
    prepare=native_mixed.MixedPermanentTargetRuntimeTests.prepare
    checkpoint=native_mixed.MixedPermanentTargetRuntimeTests.checkpoint
    resolve=native_mixed.MixedPermanentTargetRuntimeTests.resolve
    replay=native_mixed.MixedPermanentTargetRuntimeTests.replay
    private_replay=native_mixed.MixedPermanentTargetRuntimeTests.private_replay
    priority=native_mixed.MixedPermanentTargetRuntimeTests.priority
    actions=native_mixed.MixedPermanentTargetRuntimeTests.actions
    reject=native_mixed.MixedPermanentTargetRuntimeTests.reject
    binding=native_mixed.MixedPermanentTargetRuntimeTests.binding
    resume=native_mixed.MixedPermanentTargetRuntimeTests.resume
    settle=native_mixed.MixedPermanentTargetRuntimeTests.settle
    pay_cast=native_mixed.MixedPermanentTargetRuntimeTests.pay_cast
    private_draws=native_mixed.MixedPermanentTargetRuntimeTests.private_draws
    crew_vehicle=native_mixed.MixedPermanentTargetRuntimeTests.crew_vehicle
    until=turns.RingNativeActionTests.until
    attack=qualified_attacks.QualifiedAttackNativeTests.attack
    trigger_count=qualified_attacks.QualifiedAttackNativeTests.trigger_count

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'conditional-unions.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/conditional-receiver-union-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Conditional receiver unions')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def stats(self,s,card):
        card=s.state.cards[card.object_id]
        return tuple(s.engine._numeric_stat(card.object_id,field) for field in ('power','toughness'))

    def deathtouch(self,s,card):
        return 'deathtouch' in s.engine._combat_keywords(s.state.cards[card.object_id])

    def test_cloudspire_captain_buffs_the_mount_and_crewed_vehicle(self):
        session = self.session(596120)
        engine = session.engine
        captain = self.add(engine, "Cloudspire Captain")
        mount = self.add(engine, "Brightfield Glider")
        vehicle = self.add(engine, "Cultivator's Caravan")
        opposing_mount = self.add(engine, "Brightfield Glider", seat="B", ref="opposing-mount")
        self.assertTrue(self.binding(session, captain)["strict_capability_ready"])
        scenario.prepare_checkpoint(self, session)
        self.assertEqual((2, 2), self.stats(session, mount))
        self.assertEqual((1, 1), self.stats(session, opposing_mount))
        self.assertEqual((2, 3), self.stats(session, captain))
        self.crew_vehicle(session, vehicle, captain)
        self.assertEqual((6, 6), self.stats(session, vehicle))
        self.assertEqual((2, 3), self.stats(session, captain))
        self.replay(session, load=True)

    def test_miriam_uses_turn_scope_and_counts_each_declared_attacker_once(self):
        session = self.session(596121)
        engine = session.engine
        miriam = self.add(engine, "Miriam, Herd Whisperer")
        mount = self.add(engine, "Brightfield Glider")
        dual = self.add(engine, "Cultivator's Caravan", ref="dual-subtype-attacker")
        dual.annotations["copy_overrides"] = {"type_line": "Artifact Creature — Vehicle Mount"}
        ordinary = self.add(engine, "Generic Bound Body")
        for attacker in (mount, dual, ordinary):
            attacker.acquired_control_turn_count = -1
        vehicle = self.add(engine, "Cultivator's Caravan")
        self.add(engine, "Sol Ring")
        removal = self.add(engine, "Disenchant", seat="B", zone="hand")
        for index in range(2):
            self.add(engine, "Generic Bound Plains", seat="B", ref=f"miriam-removal-mana-{index}")
        self.assertTrue(self.binding(session, miriam)["strict_capability_ready"])
        scenario.prepare_checkpoint(self, session)

        self.priority(session, "B")
        offered = next(action for action in self.actions(session, "B") if action["id"] == f"cast:{removal.ref}")
        command = {"action_id": offered["id"], "targets": [vehicle.ref], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        result = scenario.rejected_action_without_message(self, session.act, "pilot:B", command)
        self.assertEqual(before, authoritative_state_hash(session.state))

        self.attack(session, ((mount, "B"), (dual, "C"), (ordinary, "D")))
        self.assertEqual(2, self.trigger_count(session, miriam))
        self.assertIsNone(self.settle(session))
        for target, expected in ((mount, 1), (dual, 1), (ordinary, 0), (vehicle, 0)):
            self.assertEqual(expected, session.state.cards[target.object_id].counters.get("+1/+1", 0))

        self.until(session, lambda game: game.state.active_player == "B" and game.state.phase == "precombat_main")
        self.priority(session, "B")
        offered = next(action for action in self.actions(session, "B") if action["id"] == f"cast:{removal.ref}")
        result = scenario.accepted_action(self, session.act, "pilot:B", {**command, "action_id": offered["id"]})
        self.assertIsNone(self.settle(session))
        self.assertEqual("graveyard", session.state.cards[vehicle.object_id].zone)
        self.replay(session, load=True)

    def test_lagorin_saddled_attack_targets_a_mount_and_an_opposing_vehicle(self):
        session = self.session(596122)
        engine = session.engine
        lagorin = self.add(engine, "Lagorin, Soul of Alacria")
        lagorin.acquired_control_turn_count = -1
        mount = self.add(engine, "Brightfield Glider")
        vehicle = self.add(engine, "Cultivator's Caravan", seat="B")
        helper = self.add(engine, "Generic Bound Body")
        self.assertTrue(self.binding(session, lagorin)["strict_capability_ready"])
        scenario.prepare_checkpoint(self, session)
        saddle = next(action for action in self.actions(session, "A")
            if action["id"].startswith(f"activate:{lagorin.ref}:"))
        paid = session.act("pilot:A", {"action_id": saddle["id"], "cost_cards": [helper.ref]})
        self.assertTrue(paid.ok, paid.summary)
        self.assertIsNone(self.settle(session))
        self.attack(session, ((lagorin, "B"),))
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        before = authoritative_state_hash(session.state)
        invalid = session.act("pilot:A", {"action_id": "choose", "targets": [vehicle.ref, helper.ref]})
        self.assertFalse(invalid.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", {"action_id": "choose", "targets": [mount.ref, vehicle.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.settle(session))
        self.assertEqual(1, session.state.cards[mount.object_id].counters["+1/+1"])
        self.assertEqual(1, session.state.cards[vehicle.object_id].counters["+1/+1"])
        self.replay(session, load=True)

    def test_real_swarmweaver_condition_overlap_control_and_graveyard_changes(self):
        s=self.session(596100)
        source=self.add(s.engine,'The Swarmweaver',zone='hand')
        spider=self.add(s.engine,'Giant Spider');overlap=self.add(s.engine,'Universal Automaton')
        opposing=self.add(s.engine,'Giant Spider',seat='B',ref='opposing-spider')
        fodder=self.add(s.engine,'Memnite')
        rites=self.add(s.engine,'Village Rites',zone='hand');exile=self.add(s.engine,'Return to Nature',zone='hand')
        control=self.add(s.engine,'Control Magic',seat='B',zone='hand');self.add(s.engine,'Vedalken Orrery',seat='B')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        for seat,names in (('A',('Shock','Divination')),('B',('Shock','Divination','Sol Ring','Llanowar Elves'))):
            for name in names:self.add(s.engine,name,seat=seat,zone='graveyard',ref=seat+'-grave-'+name.casefold().replace(' ','-'))
        victim=next(c for c in s.state.cards.values() if c.ref=='B-grave-sol-ring')
        s.state.players['B'].mana_pool.update({'C':2,'U':2})
        self.prepare(s,mana={'C':3,'B':2,'G':2});self.checkpoint(s)
        self.pay_cast(s,source,payment={'C':2,'B':1,'G':1})
        s=self.resume(s);self.assertIsNone(self.settle(s))
        tokens=[c for c in s.state.cards.values() if c.is_token and c.controller=='A' and 'insect' in
            s.engine._type_parts(s.engine._effective_card_data(c)['type_line'])[1]]
        self.assertEqual(2,len(tokens))
        for token in tokens:
            self.assertEqual((1,1),self.stats(s,token));self.assertFalse(self.deathtouch(s,token))
            self.assertIn('flying',s.engine._combat_keywords(token))
            self.assertEqual({'B','G'},set(s.engine._effective_card_data(token)['colors']))
        self.assertEqual((2,4),self.stats(s,spider));self.assertEqual((1,1),self.stats(s,overlap))
        self.pay_cast(s,rites,payment={'B':1},sacrifice_cards=[fodder.ref])
        self.assertEqual('graveyard',s.state.cards[fodder.object_id].zone)
        self.assertEqual((3,5),self.stats(s,spider));self.assertEqual((2,2),self.stats(s,overlap))
        self.assertTrue(self.deathtouch(s,overlap));self.assertFalse(self.deathtouch(s,opposing))
        before=set(s.state.players['A'].zones['hand'])
        s=self.resume(s);self.assertIsNone(self.settle(s))
        self.assertEqual(2,len(self.private_draws(s,before)))
        for token in tokens:self.assertEqual((2,2),self.stats(s,token));self.assertTrue(self.deathtouch(s,token))
        self.pay_cast(s,control,[source.ref],payment={'C':2,'U':2},seat='B')
        s=self.resume(s);self.assertIsNone(self.settle(s))
        self.assertEqual('B',s.state.cards[source.object_id].controller)
        self.assertEqual((2,4),self.stats(s,spider));self.assertEqual((1,1),self.stats(s,overlap))
        self.assertFalse(self.deathtouch(s,spider));self.assertEqual((3,5),self.stats(s,opposing))
        self.assertTrue(self.deathtouch(s,opposing))
        self.pay_cast(s,exile,[victim.ref],payment={'C':1,'G':1},modes=['mode_3'])
        s=self.resume(s);self.assertIsNone(self.settle(s))
        self.assertEqual('exile',s.state.cards[victim.object_id].zone)
        self.assertEqual((2,4),self.stats(s,opposing));self.assertFalse(self.deathtouch(s,opposing))
        self.assertEqual((2,3),self.stats(s,source))
        self.private_replay(s,private)

    def test_conditional_receiver_union_authorities_fail_closed_with_verified_indices(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        source=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        tests=set(discover_tests(ROOT).values())
        for cap in ('state_query.permanent.receiver_union','continuous.characteristics.fixed_public_state'):
            changed=deepcopy(raw)
            next(row for row in changed['capabilities'] if row['id']==cap).update(status='blocked',
                blockers=['withdrawn conditional receiver-union authority'],dependency_fail_closed_status='not_run')
            registry = build_verified_capability_registry(changed, declaration_source=source, discovered_test_ids=tests)
            ir=compile_oracle_card(self.db.lookup('The Swarmweaver'),capability_registry=registry,capability_profile='commander_review')
            blockers=[b for r in ir.material_residuals for b in r.blockers]
            self.assertTrue(any('status:'+cap+':blocked' in b for b in blockers),blockers)
            self.assertFalse(any('evidence_index:unverified' in b for b in blockers),blockers)

    def test_conditional_union_requires_its_implicit_runtime_query_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        s=self.session(596110);source=self.add(s.engine,'The Swarmweaver',zone='hand')
        program=next(p for p in s.engine.semantics.programs_for_oracle(source.oracle_id)
            if any(h.get('target',{}).get('predicate',{}).get('any_of') for h in p.handlers))
        cap='state_query.permanent.receiver_union'
        dependencies=tuple(c for c in program.capability_dependencies if c!=cap)
        self.assertNotIn(cap,self.registry.closure(dependencies,profile='commander_review').reachable)
        missing=replace(program,capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies,profile='commander_review').to_dict())
        bound=bind_semantic_program_runtime(missing,capability_registry=self.registry,profile='commander_review')
        self.assertFalse(bound['strict']);self.assertTrue(any(cap in b for b in bound['blockers']),bound['blockers'])


class ControlledSubtypeGrantTests(InheritedNativeFixture, unittest.TestCase):
    FIXTURE = {
        "schema_version": 1,
        "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
        "cards": [
            {
                "oracle_id": "254177f2-5a03-4a29-8b98-248f6a41a351", "name": "Kirk, Man of Action",
                "mana_cost": "{2}{G}{W}{U}", "type_line": "Legendary Creature \u2014 Human Officer",
                "oracle_text": (
                    "Other Officers, Artificers, Doctors, Pilots, Scientists, and Spacecraft creatures you "
                    "control get +2/+2."
                ),
                "power": "3", "toughness": "3", "loyalty": None, "defense": None, "layout": "normal",
                "released_at": "2026-11-13", "colors": ["G", "U", "W"], "color_identity": ["G", "U", "W"],
                "keywords": [], "produced_mana": [],
                "legalities": {
                    "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                    "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                    "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                    "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                    "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                    "pioneer": "not_legal", "predh": "not_legal", "premodern": "not_legal",
                    "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                    "tlr": "not_legal", "vintage": "legal",
                },
                "faces": [], "cmc": 5.0,
            },
            {
                "oracle_id": "c0c39f80-cf12-482e-a7c4-757db85125b0", "name": "Rashel, Fist of Torm",
                "mana_cost": "{2}{W}{W}", "type_line": "Legendary Creature \u2014 Human Knight",
                "oracle_text": (
                    "Double strike\n"
                    "Auras you control have exalted. (Whenever a creature you control attacks alone, it "
                    "gets +1/+1 until end of turn for each instance of exalted among permanents you "
                    "control.)"
                ),
                "power": "2", "toughness": "4", "loyalty": None, "defense": None, "layout": "normal",
                "released_at": "2025-04-25", "colors": ["W"], "color_identity": ["W"],
                "keywords": ["Double strike"], "produced_mana": [],
                "legalities": {
                    "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                    "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                    "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
                    "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
                    "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                    "pioneer": "not_legal", "predh": "not_legal", "premodern": "not_legal",
                    "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
                    "tlr": "not_legal", "vintage": "legal",
                },
                "faces": [], "cmc": 4.0,
            },
        ],
        "rulings": [],
    }

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        originals = folder / "controlled-subtypes.json"
        originals.write_text(json.dumps(cls.FIXTURE), encoding="utf-8")
        support = {
            "bound-effect-program": {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body",
                                     "Forest", "Unsummon"},
            "activation-result-views": {"Island", "Plains", "Master Transmuter"},
            "activation-public-state": {"Arnim Zola, Bio-Fanatic", "Fervor"},
            "mixed-permanent-target": {"Pacifism"},
            "magewright-stone-target": {"Ensoul Artifact"},
            "station-symbol": {"Galvanizing Sawship"},
            "activated-self-transform": {"Universal Automaton"},
            "nested-rule-activation": {"Wesley Crusher, Starfleet Cadet"},
            "committed-damage-dealer-optional-draw": {"Phlox, Unorthodox Doctor"},
            "crew-power-bonus": {"Hotshot Mechanic"},
        }
        paths = [
            write_fixture_card_subset(ROOT / "tests/fixtures", folder, name + "-cards.json", cards)
            for name, cards in support.items()
        ]
        path = folder / "controlled-subtypes.sqlite3"
        build_fixture_database([originals, *paths], path)
        finish_bound_native_database(cls, path, deck_name="Controlled subtype grants")

    def test_original_anthem_and_triggered_grant_bind_exact_typed_queries(self):
        exalted = CombatKeywordTriggerSpec(kind=CombatKeywordTriggerKind.EXALTED, amount=1)
        cases = (
            ("continuous.anthem.fixed-query.v2", "continuous.power_toughness.fixed_anthem", True,
             ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                             subtypes_any=("artificer", "doctor", "officer", "pilot", "scientist", "spacecraft")),
             {"power": 2, "toughness": 2}),
            ("continuous.ability.fixed-query-keyword-grant.v1", "combat.trigger.exalted", False,
             ObjectQuerySpec(zones=("battlefield",), types_all=("enchantment",), subtypes_all=("aura",)),
             {"add_abilities": ["Exalted"], "add_ability_fragments": [ability_fragment_to_dict(exalted)]}),
        )
        for row, (handler_id, capability, other, predicate, modifier) in zip(self.FIXTURE["cards"], cases, strict=True):
            with self.subTest(name=row["name"]):
                card = self.db.by_oracle_id(row["oracle_id"])
                self.assertEqual(row["oracle_text"], card.oracle_text)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                (node, handler), = (
                    (node, handler) for node in ir.faces[0].nodes for handler in node.handlers
                    if handler["handler_id"] == handler_id
                )
                self.assertIn(capability, node.capability_dependencies)
                self.assertEqual({"predicate": predicate.to_dict(), "target_controller": "source_controller",
                                  "exclude_source": other}, handler["condition"])
                self.assertEqual(modifier, handler["modifier"])
                report, _ = register_card(self.db, self.registry, row["name"])
                self.assertTrue(report["strict_capability_ready"], report)
                self.assertEqual("capability_closed", report["trust_basis"])

    def test_rashel_aura_grant_requires_exalted_with_recomputed_closure(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        profile = "commander_review"
        capability = "combat.trigger.exalted"
        report, semantics = register_card(self.db, self.registry, "Rashel, Fist of Torm")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        grant, = (
            program for program in semantics.programs_for_oracle(report["oracle_id"])
            if any(handler.get("handler_id") == "continuous.ability.fixed-query-keyword-grant.v1"
                   for handler in program.handlers)
        )
        self.assertIn(capability, grant.capability_dependencies)
        original = bind_semantic_program_runtime(grant, capability_registry=self.registry, profile=profile)
        self.assertTrue(original["strict"], original["blockers"])
        remaining = tuple(key for key in grant.capability_dependencies if key != capability)
        closure = self.registry.closure(remaining, profile=profile).to_dict()
        self.assertTrue(closure["trusted"], closure)
        stripped = replace(grant, capability_dependencies=remaining, capability_closure=closure)
        rejected = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=profile)
        self.assertFalse(rejected["strict"], rejected)
        self.assertIn(capability, rejected["required_registered_capabilities"])
        self.assertEqual([f"capability:undeclared_runtime_dependency:{capability}"], rejected["blockers"])

    def test_unsupported_subtypes_qualifiers_and_standalone_spacecraft_amount_stay_residual(self):
        for index, text in enumerate((
            "Other Pilots, Contraptions, and Spacecraft creatures you control get +2/+2.",
            "Other Pilots, Pilots, and Spacecraft creatures you control get +2/+2.",
            "Other Pilots, Scientists, and Spacecraft you control get +2/+2.",
            "Spacecraft creatures you control get +2/+2.",
            "Auras you control attached to a tapped creature have exalted.",
            "Auras you control have exalted and cloudstep.",
        )):
            with self.subTest(text=text):
                source = record(text, suffix=596201 + index, type_line="Enchantment")
                ir = compile_oracle_card(source, capability_registry=self.registry, capability_profile="commander_review")
                self.assertTrue(ir.material_residuals)

    def _prepare(self, game, source, mana):
        private = self.add(game.engine, "Generic Bound Body", seat="D", zone="hand", ref="private-subtype-d")
        for index, name in enumerate(mana):
            self.add(game.engine, name, ref=f"payment-a-{index}")
        self.add(game.engine, "Island", seat="B", ref="payment-b")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game, source)
        offer = self.action(game, "A", source)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": offer["id"], "pay": "auto", "targets": [private.ref],
        })
        return bounce

    def _replay_private(self, game):
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        self.assertIn("private-subtype-d", str(loaded.packet("pilot:D", full=True)))
        for actor in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn("private-subtype-d", str(loaded.packet(actor, full=True)))
        return loaded

    def _stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def test_kirk_checks_each_subtype_once_and_tracks_spacecraft_animation_and_source_departure(self):
        game = self.session(596201)
        source = self.add(game.engine, "Kirk, Man of Action", zone="hand", ref="anthem-source")
        recipients = [
            self.add(game.engine, name, ref=f"recipient-{index}")
            for index, name in enumerate((
                "Wesley Crusher, Starfleet Cadet", "Master Transmuter", "Phlox, Unorthodox Doctor",
                "Hotshot Mechanic", "Arnim Zola, Bio-Fanatic", "Universal Automaton",
            ))
        ]
        neutral = self.add(game.engine, "Generic Bound Body")
        enemy = self.add(game.engine, "Hotshot Mechanic", seat="C", ref="foreign-pilot")
        ship = self.add(game.engine, "Galvanizing Sawship")
        other_ship = self.add(game.engine, "Galvanizing Sawship", seat="C", ref="foreign-ship")
        other_ship.counters["charge"] = 3
        animate = self.add(game.engine, "Ensoul Artifact", zone="hand")
        bounce = self._prepare(game, source, ["Forest", "Plains"] + ["Island"] * 5)
        original = [self._stats(game, card) for card in recipients]
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 3), self._stats(game, source))
        self.assertEqual((2, 6), self._stats(game, neutral))
        self.assertEqual((2, 1), self._stats(game, enemy))
        self.assertEqual((6, 5), self._stats(game, other_ship))
        self.assertIsNone(game.engine._effective_card_data(game.state.cards[ship.object_id])["power"])
        for card, (power, toughness) in zip(recipients, original, strict=True):
            self.assertEqual((power + 2, toughness + 2), self._stats(game, card), card.printed_name)
        self.cast_for(game, "A", animate, [ship.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((7, 7), self._stats(game, ship))
        game = self._replay_private(game)
        self.cast_for(game, "B", bounce, [game.state.cards[source.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(original, [self._stats(game, card) for card in recipients])
        self.assertEqual((5, 5), self._stats(game, ship))
        self._replay_private(game)

    def _exalted_count(self, game, card):
        current = game.state.cards[card.object_id]
        return sum(
            isinstance(fragment, CombatKeywordTriggerSpec) and fragment.kind is CombatKeywordTriggerKind.EXALTED
            for fragment in game.engine._effective_ability_fragments(current)
        )

    def _aura_combat(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Rashel, Fist of Torm", zone="hand", ref="grant-source")
        attacker = self.add(game.engine, "Generic Bound Body", ref="other-attacker")
        fervor = self.add(game.engine, "Fervor")
        own = self.add(game.engine, "Generic Bound Body", ref="own-enchanted")
        enemy = self.add(game.engine, "Generic Bound Body", seat="C", ref="enemy-enchanted")
        auras = []
        for index, (seat, target) in enumerate((("A", own), ("C", enemy), ("C", own))):
            aura = self.add(game.engine, "Pacifism", seat=seat, ref=f"pacifism-{index}")
            attach_objects(game.state.cards, aura, target, source_timestamp=aura.zone_timestamp,
                           players=game.state.players)
            auras.append(aura)
        game.engine.change_control(auras[1].object_id, "A", reason="borrow the Aura on the opposing creature")
        bounce = self._prepare(game, source, ["Plains"] * 4)
        self.assertEqual([0, 0, 0], [self._exalted_count(game, card) for card in auras])
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        borrowed = game.state.cards[auras[1].object_id]
        self.assertEqual(("C", "A"), (borrowed.owner, borrowed.controller))
        self.assertEqual([1, 1, 0], [self._exalted_count(game, card) for card in auras])
        for card in (fervor, source, attacker, own, enemy):
            self.assertEqual(0, self._exalted_count(game, card))
        self.assertIn("double strike", game.engine._combat_keywords(game.state.cards[source.object_id]))
        return game, game.state.cards[source.object_id], attacker, auras, bounce

    def test_rashel_grants_each_controlled_aura_exalted_and_hits_twice_when_alone(self):
        game, source, attacker, auras, _ = self._aura_combat(596202)
        life = game.state.players["B"].life
        self.attack(game, [(source, "B")])
        self.assertEqual([1, 1, 0], [self.trigger_count(game, aura) for aura in auras])
        self.assertEqual(2, len(game.state.stack))
        game = self._replay_private(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 6), self._stats(game, source))
        self.assertEqual((2, 6), self._stats(game, attacker))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(life - 8, game.state.players["B"].life)
        self.until(game, lambda current: current.state.active_player == "B")
        self.assertEqual((2, 4), self._stats(game, source))
        self._replay_private(game)

    def test_rashel_departure_removes_grants_but_keeps_queued_bonuses_on_another_attacker(self):
        game, source, attacker, auras, bounce = self._aura_combat(596203)
        self.attack(game, [(attacker, "B")])
        self.assertEqual(2, len(game.state.stack))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual([0, 0, 0], [self._exalted_count(game, card) for card in auras])
        self.assertEqual([1, 1, 0], [self.trigger_count(game, aura) for aura in auras])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 8), self._stats(game, attacker))
        self._replay_private(game)

    def test_rashel_multiple_attackers_get_no_exalted_bonus(self):
        game, source, attacker, _, _ = self._aura_combat(596204)
        life = game.state.players["B"].life
        self.attack(game, [(source, "B"), (attacker, "B")])
        self.assertFalse(game.state.stack)
        self.assertEqual((2, 4), self._stats(game, source))
        self.assertEqual((2, 6), self._stats(game, attacker))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(life - 6, game.state.players["B"].life)
        self._replay_private(game)


if __name__=='__main__':unittest.main()
