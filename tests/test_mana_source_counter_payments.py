"""CR 601.2h/602.2b: automatic mana never omits its source-counter cost."""
from quorune.carddb import CardDatabase
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT,packet_without_decision_capability
from quorune.errors import GameRuleError
from quorune.mana_mode_effects import compile_mana_mode_effects,RemoveManaSourceCounters
from quorune.mana_source_counter_payment_model import (
    MANA_SOURCE_COUNTER_PAYMENT_VERSION_FIELD as FIELD,mana_source_counter_payment_fields,
    read_mana_source_counter_payment_version,
    MANA_COST_ORDER_VERSION_FIELD as ORDER_FIELD,mana_cost_order_fields,read_mana_cost_order_version,
)
from quorune.model import GameState
from quorune.record import authoritative_state_hash
from quorune.record_state_provenance import format_state_versions,validate_state_versions
from scripts.build_test_database import build_fixture_database, export_fixture
import test_fixed_mana_abilities as mana_actions
import quorune.mana_mode_effects as mode_effects
import quorune.rules.activation.commit as activation_commit
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck
from stack_item_support import pass_session_until


BATTERIES = (
    ("Blue Mana Battery", "U", "79e91e8a-cee7-411b-b0a3-d3383c0d4a43"),
    ("Red Mana Battery", "R", "8ceb295c-a611-4ac7-940b-557bf60f8a8b"),
    ("Green Mana Battery", "G", "b953d19f-6ba7-4aee-b353-c60dc9572610"),
    ("White Mana Battery", "W", "cf58682f-c305-4803-b54b-37f0841788e9"),
    ("Black Mana Battery", "B", "dc3b2bab-755d-4b2f-97c0-70a74d721a79"),
)


class ManaSourceCounterModelTests(unittest.TestCase):
    def test_version_and_counter_cost_codecs_reject_malformed_or_ambiguous_data(self):
        self.assertEqual({},mana_source_counter_payment_fields(None))
        self.assertEqual(1,read_mana_source_counter_payment_version({FIELD:1}))
        self.assertIsNone(read_mana_source_counter_payment_version({}))
        self.assertEqual({},mana_cost_order_fields(None))
        self.assertIsNone(read_mana_cost_order_version({}))
        self.assertEqual(1,read_mana_cost_order_version({ORDER_FIELD:1}))
        for value in (0,2,True,None,'1'):
            with self.subTest(value=value),self.assertRaises(ValueError):read_mana_source_counter_payment_version({FIELD:value})
            with self.subTest(cost_order=value),self.assertRaises(ValueError):read_mana_cost_order_version({ORDER_FIELD:value})
        cost={'schema_version':1,'counter_name':'charge','amount':1}
        effect,=compile_mana_mode_effects([{'op':'remove_source_counters','cost':cost}])
        self.assertIsInstance(effect,RemoveManaSourceCounters);self.assertEqual(1,effect.cost.amount)
        for changed in ({**cost,'amount':True},{**cost,'amount':0},{**cost,'extra':1},
                {'schema_version':2,'counter_name':None,'amount':1}):
            with self.subTest(cost=changed),self.assertRaises(GameRuleError):
                compile_mana_mode_effects([{'op':'remove_source_counters','cost':changed}])


class ManaSourceCounterPaymentTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=mana_actions.FixedManaResultRuntimeTests.session
    add=mana_actions.FixedManaResultRuntimeTests.add
    ready=mana_actions.FixedManaResultRuntimeTests.ready
    checkpoint=mana_actions.FixedManaResultRuntimeTests.checkpoint
    replay=mana_actions.FixedManaResultRuntimeTests.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'source-counter-mana.sqlite3'
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_text(encoding='utf-8'))
        base['cards']=[row for row in base['cards'] if row['name']=='Generic Bound Plains'];base['rulings']=[]
        canonical = json.loads((ROOT / "tests/fixtures/mana-battery-cards.json").read_bytes())
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            exported = path.with_suffix(".json")
            export_fixture(Path(pinned), exported, [], [name for name, _, _ in BATTERIES])
            snapshot = json.loads(exported.read_bytes())
            if snapshot != canonical:
                raise AssertionError("Pinned Mana Battery records or rulings differ from the compact fixture")
        else:
            snapshot = canonical
        base["cards"].extend(snapshot["cards"])
        base["rulings"].extend(snapshot["rulings"])
        basic=Path(cls.temporary.name)/'basic.json';basic.write_text(json.dumps(base),encoding='utf-8')
        from fixture_db_support import write_fixture_card_subset

        fixtures = ROOT / "tests/fixtures"
        grants = write_fixture_card_subset(fixtures, path.parent, "battlefield-activation-grant-cards.json",
                                           {"Trazyn the Infinite", "Marvin, Murderous Mimic"})
        changes = write_fixture_card_subset(fixtures, path.parent, "activated-self-transform-cards.json",
                                            {"Act of Treason", "Cremate"})
        returns = write_fixture_card_subset(fixtures, path.parent, "shared-card-records.json",
                                            {"Regrowth", "Thrill of Possibility", "Ensoul Artifact", "Disenchant"},
                                            by_sorted_key=True)
        build_fixture_database([basic, fixtures / "mana-source-counter-payment-cards.json",
                                fixtures / "precons-finish-cards.json", grants, changes, returns], path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Mana source counter costs', commander='Sliver Hivelord', db=cls.db)

    tearDownClass = native_database_teardown()

    def scene(self,count,*,vivid=False,legacy=False):
        s=self.session(831100+count+10*vivid+100*legacy)
        if vivid:land=self.add(s.engine,'Vivid Creek')
        else:land=self.add(s.engine,'Tendo Ice Bridge')
        land.counters['charge']=count;land.tapped=False
        body=self.add(s.engine,'Grizzly Bears');spell=self.add(s.engine,'Giant Growth',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='counter-mana-private-hand')
        s.state.config.semantic_policy='trusted_only'
        if legacy:
            s.state.mana_source_counter_payment_version=None;s.state.mana_cost_order_version=None
        self.ready(s,land);self.checkpoint(s)
        return s,land,body,spell,private

    def battery_scene(self, name, count, *, mana=0, spell=None, white=0, creature=False, mixed=False, green=0):
        s = self.session(834120 + count)
        source = self.add(s.engine, name)
        if count:
            source.counters["charge"] = count
        private = self.add(s.engine, "Counterspell", seat="C", zone="hand", ref="battery-private")
        if mixed:
            source.counters["storage"] = 3
            other = self.add(s.engine, "Blue Mana Battery", ref="other-battery")
            other.counters["charge"] = 2
            other.tapped = True
        if creature:
            self.add(s.engine, "Grizzly Bears", ref="battery-target")
        if spell:
            self.add(s.engine, spell, zone="hand", ref="battery-spell")
        s.state.config.semantic_policy = "trusted_only"
        s.state.players["A"].mana_pool.update(C=mana, W=white, G=green)
        rows = self.ready(s, source)
        self.checkpoint(s)
        return s, source, {row["ability"]: row for row in rows if "ability" in row}, private

    def test_charge_counter_activation_uses_stack_and_requires_two_mana(self):
        from itertools import product

        for (name, _, _), mana in product(BATTERIES, (1, 2)):
            with self.subTest(name=name, mana=mana):
                s, source, offers, private = self.battery_scene(name, 0, mana=mana)
                self.assertEqual(mana == 2, "ab1" in offers)
                command = {"action_id": f"activate:{source.ref}:ab1", "pay": "auto"}
                if mana == 1:
                    before = authoritative_state_hash(s.state)
                    self.assertFalse(s.act("pilot:A", command).ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
                    continue
                scenario.accepted_action(self, s.act, "pilot:A", command)
                self.assertTrue(s.state.cards[source.object_id].tapped)
                self.assertFalse(any(s.state.players["A"].mana_pool.values()))
                self.assertEqual(1, len(s.state.stack))
                self.assertFalse(s.state.cards[source.object_id].counters)
                pass_session_until(s, lambda: not s.state.stack)
                self.assertEqual({"charge": 1}, s.state.cards[source.object_id].counters)
                self.finish(s, private)

    def test_charge_counter_source_departure(self):
        s, source, offers, private = self.battery_scene("Blue Mana Battery", 0, white=5,
                                                        spell="Orim's Thunder")
        scenario.accepted_action(self, s.act, "pilot:A", {"action_id": offers["ab1"]["id"], "pay": "auto"})
        pass_session_until(s, lambda: "pilot:A" in s.pending_principals())
        scenario.accepted_action(self, s.act, "pilot:A", {
            "action_id": "cast:battery-spell", "pay": "auto",
            "targets": {"target_0": [source.ref], "target_1": []},
        })
        self.assertEqual(2, len(s.state.stack))
        pass_session_until(s, lambda: len(s.state.stack) == 1)
        self.assertEqual("graveyard", s.state.cards[source.object_id].zone)
        pass_session_until(s, lambda: not s.state.stack)
        self.assertFalse(s.state.cards[source.object_id].counters)
        self.finish(s, private)

    def test_charge_mana_any_number_including_zero(self):
        for name, color, oracle_id in BATTERIES:
            for count, amount in ((0, 0), (3, 1), (3, 3)):
                with self.subTest(name=name, count=count, amount=amount):
                    s, source, offers, private = self.battery_scene(name, count)
                    self.assertEqual(oracle_id, source.oracle_id)
                    offer = offers["ab2"]
                    schema = offer["choice_schema"]
                    self.assertEqual((0, count), (schema["x"]["minimum"], schema["x"]["maximum"]))
                    self.assertNotIn("mana_output", schema)
                    command = {"action_id": offer["id"], "x": amount, "pay": "auto"}
                    scenario.accepted_action(self, s.act, "pilot:A", command)
                    self.assertFalse(s.state.stack)
                    self.assertTrue(s.state.cards[source.object_id].tapped)
                    self.assertEqual(count - amount, s.state.cards[source.object_id].counters.get("charge", 0))
                    self.assertEqual({color: 1 + amount}, {k: n for k, n in s.state.players["A"].mana_pool.items() if n})
                    self.finish(s, private)

    def test_charge_mana_rejects_invalid_payment_and_reuse(self):
        s, source, offers, private = self.battery_scene("Blue Mana Battery", 2)
        command = {"action_id": offers["ab2"]["id"], "pay": "auto"}
        before = authoritative_state_hash(s.state)
        for actor, fields in (("D", {"x": 1}), ("A", {"x": 3}), ("A", {"x": -1}),
                              ("A", {"x": True}), ("A", {"x": 1, "mana_output": {"R": 2}})):
            with self.subTest(actor=actor, fields=fields):
                self.assertFalse(s.act("pilot:" + actor, {**command, **fields}).ok)
                self.assertEqual(before, authoritative_state_hash(s.state))
        command["x"] = 0
        scenario.accepted_action(self, s.act, "pilot:A", command)
        self.assertEqual({"charge": 2}, s.state.cards[source.object_id].counters)
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        self.finish(s, private)

    def test_charge_mana_automatic_empty_source(self):
        s, source, _, private = self.battery_scene("Green Mana Battery", 0, spell="Giant Growth", creature=True)
        scenario.accepted_action(self, s.act, "pilot:A", {
            "action_id": "cast:battery-spell", "targets": ["battery-target"], "pay": "auto",
        })
        self.assertTrue(s.state.cards[source.object_id].tapped)
        self.assertFalse(s.state.cards[source.object_id].counters)
        self.assertFalse(any(s.state.players["A"].mana_pool.values()))
        self.assertEqual(1, len(s.state.stack))
        self.finish(s, private)

    def test_charge_mana_capability_withdrawal(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.activation_counter_cost import ANNOUNCED_NAMED_COUNTER_CAPABILITY
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.storage_mana import CAPABILITY, CHARGE_CAPABILITY
        from scripts.update_capability_evidence import discover_tests

        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        tests = set(discover_tests(ROOT).values())
        for capability in (CAPABILITY, ANNOUNCED_NAMED_COUNTER_CAPABILITY, CHARGE_CAPABILITY):
            data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(row for row in data["capabilities"] if row["id"] == capability)
            row.update(status="blocked", blockers=["Withdraw one charge mana dependency"])
            withdrawn = build_verified_capability_registry(
                data, declaration_source=declarations, discovered_test_ids=tests)
            self.assertTrue(withdrawn.evidence_fingerprint)
            for name, _, oracle_id in BATTERIES:
                with self.subTest(name=name, capability=capability):
                    record = self.db.by_oracle_id(oracle_id)
                    self.assertEqual(name, record.name)
                    live = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertEqual("exact", live.status, live.material_residuals)
                    denied = compile_oracle_card(record, capability_registry=withdrawn, capability_profile="commander_review")
                    placement, mana = denied.faces[0].nodes
                    self.assertTrue(placement.exact)
                    self.assertFalse(mana.exact)
                    blockers = {b for issue in denied.material_residuals for b in issue.blockers}
                    self.assertEqual({f"capability:status:{capability}:blocked"},
                                     {b for b in blockers if b.startswith("capability:status:")})
                    self.assertFalse(any("evidence_index:unverified" in b for b in blockers))

    def test_unqualified_charge_denies_direct_and_automatic_payment(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.storage_mana import CHARGE_CAPABILITY

        # Use the untouched reader while qualification is pending. Once admitted,
        # withdraw just the extension from compiler and fixture registration.
        if self.registry.capability(CHARGE_CAPABILITY)["status"] == "trusted":
            self.registry = self._withdraw_charge_bonus()
        self.assertEqual("implemented", self.registry.capability(CHARGE_CAPABILITY)["status"])
        for name, _, oid in BATTERIES:
            record = self.db.by_oracle_id(oid)
            for profile in ("traditional", "commander_duel", "commander_review"):
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
                placement, mana = ir.faces[0].nodes
                self.assertTrue(placement.exact, name)
                self.assertFalse(mana.exact, name)
                blockers = {b for issue in ir.material_residuals for b in issue.blockers}
                self.assertIn(f"capability:status:{CHARGE_CAPABILITY}:implemented", blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers))
            for count in (0, 2):
                with self.subTest(name=name, count=count):
                    # One green pays the colored pip. Any leaked unit would fund the generic pip.
                    game, source, offers, private = self.battery_scene(name, count, spell="Grizzly Bears", green=1, mixed=True)
                    self.assertNotIn("ab2", offers)
                    rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    self.assertNotIn("cast:battery-spell", [row["id"] for row in rows])
                    before = authoritative_state_hash(game.state)
                    for fields in ({"action_id": f"activate:{source.ref}:ab2", "x": count},
                                   {"action_id": "cast:battery-spell"}):
                        denied = game.act("pilot:A", {**fields, "pay": "auto"})
                        self.assertFalse(denied.ok)
                        self.assertEqual(f"Unknown or stale action_id {fields['action_id']!r}", denied.summary)
                        self.assertFalse(denied.state_changed)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                    self.assertEqual(count, game.state.cards[source.object_id].counters.get("charge", 0))
                    self.finish(game, private)

    def test_legacy_charge_descriptor_cannot_use_only_storage_authority(self):
        from dataclasses import replace
        from quorune.abilities import parse_activated_abilities
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.activated_costs import activated_ability_cost
        from quorune.compiler.activated_counter_costs import storage_activation
        from quorune.rules.activation_counter_cost import ANNOUNCED_NAMED_COUNTER_CAPABILITY
        from quorune.rules.storage_mana import CAPABILITY, CHARGE_CAPABILITY, HANDLER
        from quorune.semantic_runtime.activated_abilities import activated_ability_catalog_descriptor
        from quorune.semantic_runtime.mana_abilities import charge_mana_runtime_dependencies
        from quorune.semantics import SemanticProgram

        deps = [ANNOUNCED_NAMED_COUNTER_CAPABILITY, CAPABILITY]
        profile = "commander_review"
        closure = self.registry.closure(deps, profile=profile).to_dict()
        self.assertTrue(closure["trusted"], closure)
        for name, _, oid in BATTERIES:
            record = self.db.by_oracle_id(oid)
            _, line = parse_activated_abilities(card_name=name, oracle_text=record.oracle_text)
            ability = storage_activation(line)
            key = oid + ":ability:ab2"
            output = {"handler_id": HANDLER, "schema_version": 1, "event": "activate", "ability": ability.to_dict()}
            catalog = activated_ability_catalog_descriptor(replace(ability, builtin_semantic_key=key))
            program = SemanticProgram(key=key, label=name, oracle_id=oid, ability_id="ability:ab2",
                                      active_zone="battlefield", event="activate", handlers=[output, catalog],
                                      cost_schema=activated_ability_cost(ability), capability_dependencies=deps,
                                      capability_closure=closure)
            report = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)
            self.assertFalse(report["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + CHARGE_CAPABILITY, report["blockers"])
            self.assertEqual((CAPABILITY, ANNOUNCED_NAMED_COUNTER_CAPABILITY, CHARGE_CAPABILITY),
                             charge_mana_runtime_dependencies(program))
            no_marker = dict(catalog)
            del no_marker["requires_complete_card_program"]
            wrong_color = {**catalog["ability"], "dynamic_mana_output": "storage_split:" + (
                "G" if ability.dynamic_mana_output == "storage_split:U" else "U")}
            price = program.cost_schema
            debit = price["source_counter_removal_cost"]
            for change in ({"ability_id": "ability:ab1"}, {"handlers": [output]}, {"handlers": [catalog]},
                           {"handlers": [output, no_marker]},
                           {"handlers": [output, {**catalog, "ability": wrong_color}]},
                           {"cost_schema": {**price, "tap_source": 1}},
                           {"cost_schema": {**price, "source_counter_removal_cost": {**debit, "amount": False}}},
                           {"cost_schema": {**price, "source_counter_removal_cost": {**debit, "counter_name": "storage"}}}):
                with self.assertRaises(ValueError):
                    charge_mana_runtime_dependencies(replace(program, **change))

    def _withdraw_charge_bonus(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.storage_mana import CHARGE_CAPABILITY

        data = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in data["capabilities"] if row["id"] == CHARGE_CAPABILITY)["status"] = "implemented"
        return build_verified_capability_registry(data)

    def test_charge_gate_isolated_from_storage(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.storage_mana import CHARGE_CAPABILITY

        restricted = self._withdraw_charge_bonus()
        for name, _ in self.storage_lands:
            record = self.db.lookup(name, fuzzy=False)
            ir = compile_oracle_card(record, capability_registry=restricted, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertFalse(any(CHARGE_CAPABILITY in node.capability_dependencies for node in ir.faces[0].nodes))
        for name, _, oid in BATTERIES:
            record = self.db.by_oracle_id(oid)
            ir = compile_oracle_card(record, capability_registry=restricted, capability_profile="commander_review")
            charge, withdraw = ir.faces[0].nodes
            self.assertTrue(charge.exact, name)
            self.assertFalse(withdraw.exact, name)
            self.assertTrue(any(CHARGE_CAPABILITY in blocker for issue in ir.material_residuals
                                for blocker in issue.blockers), name)

    def test_charge_runtime_requires_declared_extension(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.card_programs.admission import program_has_complete_card_program_admission
        from quorune.rules.activation_counter_cost import ANNOUNCED_NAMED_COUNTER_CAPABILITY
        from quorune.rules.storage_mana import CAPABILITY, CHARGE_CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        for name, _, oid in BATTERIES:
            admission, registry = register_card(self.db, self.registry, name)
            self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
            program, = (p for p in registry.programs_for_oracle(oid) if CHARGE_CAPABILITY in p.capability_dependencies)
            self.assertTrue(program_has_complete_card_program_admission(program))
            for removed in (CAPABILITY, ANNOUNCED_NAMED_COUNTER_CAPABILITY, CHARGE_CAPABILITY):
                self.assertIn(removed, program.capability_dependencies)
                deps = [d for d in program.capability_dependencies if d != removed]
                closure = self.registry.closure(deps, profile="commander_review").to_dict()
                self.assertTrue(closure["trusted"], closure)
                stripped = replace(program, capability_dependencies=deps, capability_closure=closure)
                result = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
                self.assertIn("capability:undeclared_runtime_dependency:" + removed, result["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", result["blockers"])
                self.assertFalse(result["strict"])

    def test_charge_mana_automatic_generic_payment_each_color(self):
        # Four generic requires exactly one tap and the full chosen charge budget.
        for name, _, _ in BATTERIES:
            for count in (0, 2):
                with self.subTest(name=name, count=count):
                    s, source, offers, private = self.battery_scene(
                        name, count, mana=3 - count, spell="White Mana Battery", mixed=True)
                    self.assertIn("ab2", offers)
                    scenario.accepted_action(self, s.act, "pilot:A", {"action_id": "cast:battery-spell", "pay": "auto"})
                    self.assertTrue(s.state.cards[source.object_id].tapped)
                    self.assertEqual({"storage": 3}, s.state.cards[source.object_id].counters)
                    self.assertEqual({"charge": 2}, s.state.cards["fixture:other-battery"].counters)
                    self.assertFalse(any(s.state.players["A"].mana_pool.values()))
                    self.assertEqual(1, len(s.state.stack))
                    self.finish(s, private)

    def test_trazyn_charge_uses_recipient_for_explicit_and_automatic_mana(self):
        from quorune.mana_source_discovery import mana_plan_abilities
        from quorune.rules.storage_mana import is_charge_output

        for automatic in (False, True):
            for count in (0, 1):
                with self.subTest(automatic=automatic, count=count):
                    s = self.session(834211 + count)
                    source = self.add(s.engine, "Trazyn the Infinite")
                    source.acquired_control_turn_count = -1
                    source.counters["storage"] = 2
                    if count:
                        source.counters["charge"] = count
                    donor = self.add(s.engine, "Green Mana Battery", zone="graveyard")
                    self.add(s.engine, "Blue Mana Battery", seat="B", zone="graveyard")
                    private = self.add(s.engine, "Counterspell", seat="C", zone="hand")
                    if automatic:
                        self.add(s.engine, "Grizzly Bears", zone="hand", ref="bear")
                        s.state.players["A"].mana_pool["C"] = 1 - count
                    s.state.config.semantic_policy = "trusted_only"
                    rows = self.ready(s, source)
                    self.checkpoint(s)
                    ability, = (a for a in mana_plan_abilities(s.engine, "A", source)
                                if is_charge_output(a.dynamic_mana_output))
                    self.assertTrue(ability.ability_id.startswith("graveyard-artifact:"))
                    offer, = (row for row in rows if row.get("ability") == ability.ability_id)
                    self.assertEqual(count, offer["choice_schema"]["x"]["maximum"])
                    command = {"action_id": "cast:bear"} if automatic else {"action_id": offer["id"], "x": count}
                    scenario.accepted_action(self, s.act, "pilot:A", {**command, "pay": "auto"})
                    self.assertTrue(s.state.cards[source.object_id].tapped)
                    self.assertEqual({"storage": 2}, s.state.cards[source.object_id].counters)
                    self.assertEqual("graveyard", s.state.cards[donor.object_id].zone)
                    self.assertFalse(s.state.cards[donor.object_id].tapped)
                    self.assertFalse(s.state.cards[donor.object_id].counters)
                    pool = {c: amount for c, amount in s.state.players["A"].mana_pool.items() if amount}
                    self.assertEqual({} if automatic else {"G": count + 1}, pool)
                    self.assertEqual(int(automatic), len(s.state.stack))
                    self.finish(s, private)

    def test_trazyn_charge_transfer_replaces_old_grant(self):
        from quorune.rules.storage_mana import charge_output_admitted, is_charge_output

        s = self.session(834215)
        source = self.add(s.engine, "Trazyn the Infinite", seat="B")
        source.counters["charge"] = 1
        self.add(s.engine, "Blue Mana Battery", seat="B", zone="graveyard")
        self.add(s.engine, "Green Mana Battery", zone="graveyard")
        self.add(s.engine, "Act of Treason", zone="hand", ref="take")
        private = self.add(s.engine, "Counterspell", seat="C", zone="hand")
        s.state.config.semantic_policy = "trusted_only"
        s.state.players["A"].mana_pool.update(C=2, R=1)
        self.ready(s, source)
        self.checkpoint(s)
        old, = (a for a in s.engine._activated_abilities(source) if is_charge_output(a.dynamic_mana_output))
        self.assertTrue(charge_output_admitted(s.engine, source, old))
        scenario.accepted_action(self, s.act, "pilot:A", {
            "action_id": "cast:take", "targets": [source.ref], "pay": "auto"})
        pass_session_until(s, lambda: not s.state.stack)
        source = s.state.cards[source.object_id]
        self.assertEqual("A", source.controller)
        self.assertFalse(charge_output_admitted(s.engine, source, old))
        fresh, = (a for a in s.engine._activated_abilities(source) if is_charge_output(a.dynamic_mana_output))
        self.assertNotEqual(old.ability_id, fresh.ability_id)
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act("pilot:A", {"action_id": f"activate:{source.ref}:{old.ability_id}",
                                           "x": 1, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        scenario.accepted_action(self, s.act, "pilot:A", {
            "action_id": f"activate:{source.ref}:{fresh.ability_id}", "x": 1, "pay": "auto"})
        self.assertEqual(2, s.state.players["A"].mana_pool["G"])
        self.assertTrue(s.state.cards[source.object_id].tapped)
        self.assertFalse(s.state.cards[source.object_id].counters)
        self.finish(s, private)

    def test_trazyn_charge_grant_withdrawal_and_stale_donor(self):
        from dataclasses import replace
        from quorune.mana_source_discovery import mana_plan_abilities
        from quorune.rules.storage_mana import charge_output_admitted, is_charge_output

        s = self.session(834216)
        source = self.add(s.engine, "Trazyn the Infinite")
        source.counters["charge"] = 1
        source.acquired_control_turn_count = s.state.players["A"].turns_begun
        donor = self.add(s.engine, "Green Mana Battery", zone="graveyard")
        self.add(s.engine, "Grizzly Bears", zone="hand", ref="bear")
        self.add(s.engine, "Cremate", zone="hand", ref="exile")
        private = self.add(s.engine, "Counterspell", seat="C", zone="hand")
        s.state.config.semantic_policy = "trusted_only"
        s.state.players["A"].mana_pool["B"] = 1
        self.assertFalse(any(row.get("ability") for row in self.ready(s, source)))
        self.assertFalse(mana_plan_abilities(s.engine, "A", source))
        source.acquired_control_turn_count = -1
        rows = self.ready(s, source)
        self.checkpoint(s)
        granted, = (a for a in mana_plan_abilities(s.engine, "A", source) if is_charge_output(a.dynamic_mana_output))
        offer, = (row for row in rows if row.get("ability") == granted.ability_id)
        printed, = (a for a in s.engine._activated_abilities(donor) if is_charge_output(a.dynamic_mana_output))
        for invalid in (printed, replace(granted, line_index=granted.line_index + 1),
                        replace(granted, ability_id="graveyard-artifact:" + "0" * 24 + ":ab2")):
            self.assertFalse(charge_output_admitted(s.engine, source, invalid))
        trust = s.engine.semantic_program_is_current_trusted
        for omitted in (source.oracle_id, donor.oracle_id):
            with patch.object(s.engine, "semantic_program_is_current_trusted",
                              side_effect=lambda p: trust(p) and p.oracle_id != omitted):
                self.assertFalse(charge_output_admitted(s.engine, source, granted))
                self.assertFalse(mana_plan_abilities(s.engine, "A", source))
        scenario.accepted_action(self, s.act, "pilot:A", {
            "action_id": "cast:exile", "targets": [donor.ref], "pay": "auto"})
        pass_session_until(s, lambda: not s.state.stack)
        source = s.state.cards[source.object_id]
        self.assertEqual("exile", s.state.cards[donor.object_id].zone)
        self.assertFalse(charge_output_admitted(s.engine, source, granted))
        self.assertFalse(mana_plan_abilities(s.engine, "A", source))
        before = authoritative_state_hash(s.state)
        for command in ({"action_id": offer["id"], "x": 1}, {"action_id": "cast:bear"}):
            self.assertFalse(s.act("pilot:A", {**command, "pay": "auto"}).ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
        self.assertEqual({"charge": 1}, s.state.cards[source.object_id].counters)
        self.finish(s, private)

    def test_battlefield_grant_preserves_trazyn_charge_lineage(self):
        from quorune.rules.storage_mana import charge_output_admitted, is_charge_output

        s = self.session(834217)
        recipient = self.add(s.engine, "Marvin, Murderous Mimic")
        recipient.acquired_control_turn_count = -1
        recipient.counters["charge"] = 1
        intermediate = self.add(s.engine, "Trazyn the Infinite")
        donor = self.add(s.engine, "Green Mana Battery", zone="graveyard")
        private = self.add(s.engine, "Counterspell", seat="C", zone="hand")
        s.state.config.semantic_policy = "trusted_only"
        rows = self.ready(s, recipient)
        self.checkpoint(s)
        granted, = (a for a in s.engine._activated_abilities(recipient) if is_charge_output(a.dynamic_mana_output))
        self.assertTrue(granted.ability_id.startswith("battlefield-creature:"))
        self.assertTrue(charge_output_admitted(s.engine, recipient, granted))
        self.assertFalse(charge_output_admitted(s.engine, intermediate, granted))
        offer, = (row for row in rows if row.get("ability") == granted.ability_id)
        scenario.accepted_action(self, s.act, "pilot:A", {"action_id": offer["id"], "x": 1, "pay": "auto"})
        self.assertEqual(2, s.state.players["A"].mana_pool["G"])
        self.assertTrue(s.state.cards[recipient.object_id].tapped)
        self.assertFalse(s.state.cards[recipient.object_id].counters)
        self.assertFalse(s.state.cards[intermediate.object_id].tapped)
        self.assertFalse(s.state.cards[donor.object_id].tapped)
        self.finish(s, private)

    def _marvin_battery_scene(self, *, duplicate=False, returning=False):
        game = self.session(834218)
        mimic = self.add(game.engine, "Marvin, Murderous Mimic", ref="mimic")
        mimic.acquired_control_turn_count = -1
        mimic.counters.update(charge=1, storage=2)
        intermediate = self.add(game.engine, "Trazyn the Infinite", ref="intermediate")
        # The intermediate grants an ability but cannot pay any tap cost this turn.
        intermediate.acquired_control_turn_count = game.state.players["A"].turns_begun
        intermediate.counters["charge"] = 3
        donors = [self.add(game.engine, "Green Mana Battery", zone="graveyard", ref=f"donor-{i}")
                  for i in range(2 if duplicate else 1)]
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="hidden-counterspell")
        self.add(game.engine, "Grizzly Bears", zone="hand", ref="bear")
        if returning:
            self.add(game.engine, "Regrowth", zone="hand", ref="recover")
            self.add(game.engine, "Thrill of Possibility", zone="hand", ref="discard")
            game.state.players["A"].mana_pool.update(C=2, G=1, R=1)
        elif duplicate:
            self.add(game.engine, "Cremate", zone="hand", ref="exile-donor")
            game.state.players["A"].mana_pool["B"] = 1
        game.state.config.semantic_policy = "trusted_only"
        self.ready(game, mimic)
        self.checkpoint(game)
        return game, mimic, intermediate, donors, private

    def _marvin_charge_grants(self, game, mimic):
        from quorune.mana_source_discovery import mana_plan_abilities
        from quorune.rules.storage_mana import is_charge_output

        current = game.state.cards[mimic.object_id]
        grants = [a for a in mana_plan_abilities(game.engine, "A", current) if is_charge_output(a.dynamic_mana_output)]
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offers = {row["ability"]: row for row in actions if row.get("source") == current.ref
                  and (row.get("ability") or "").endswith(":ab2")}
        self.assertEqual(len(grants), len(offers))
        self.assertEqual({a.ability_id for a in grants}, set(offers))
        for grant in grants:
            self.assertTrue(grant.ability_id.startswith("battlefield-creature:"))
            self.assertIn(":graveyard-artifact:", grant.ability_id)
            self.assertEqual(1, offers[grant.ability_id]["choice_schema"]["x"]["maximum"])
        return {a.ability_id: (a, offers[a.ability_id]["id"]) for a in grants}

    def _assert_marvin_payment(self, game, mimic, intermediate, donors, *, automatic):
        current = game.state.cards[mimic.object_id]
        self.assertTrue(current.tapped)
        self.assertEqual({"storage": 2}, current.counters)
        giver = game.state.cards[intermediate.object_id]
        self.assertFalse(giver.tapped)
        self.assertEqual({"charge": 3}, giver.counters)
        for original in donors:
            card = game.state.cards[original.object_id]
            self.assertFalse(card.tapped)
            self.assertFalse(card.counters)
        pool = {color: n for color, n in game.state.players["A"].mana_pool.items() if n}
        self.assertEqual({} if automatic else {"G": 2}, pool)
        if automatic:
            spell, = game.state.stack
            self.assertEqual(("spell", "fixture:bear"), (spell.kind, spell.card_object_id))
        else:
            self.assertFalse(game.state.stack)

    def _reject_retired_battery_offer(self, game, action_id):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": action_id, "x": 1, "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(f"Unknown or stale action_id {action_id!r}", result.summary)
        self.assertFalse(result.state_changed)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_marvin_charge_automatic_requires_each_grant_owner(self):
        from quorune.mana_source_discovery import mana_plan_abilities
        from quorune.rules.storage_mana import charge_output_admitted

        game, mimic, intermediate, donors, private = self._marvin_battery_scene()
        (grant, _), = self._marvin_charge_grants(game, mimic).values()
        self.assertFalse(mana_plan_abilities(game.engine, "A", intermediate))
        self.assertTrue(charge_output_admitted(game.engine, mimic, grant))
        trusted = game.engine.semantic_program_is_current_trusted
        for omitted in (mimic.oracle_id, intermediate.oracle_id, donors[0].oracle_id):
            with patch.object(game.engine, "semantic_program_is_current_trusted",
                              side_effect=lambda p: trusted(p) and p.oracle_id != omitted):
                self.assertFalse(charge_output_admitted(game.engine, mimic, grant), omitted)
                self.assertFalse(mana_plan_abilities(game.engine, "A", mimic), omitted)
        self.assertTrue(charge_output_admitted(game.engine, mimic, grant))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast:bear", "pay": "auto"})
        self._assert_marvin_payment(game, mimic, intermediate, donors, automatic=True)
        self.finish(game, private)

    def test_marvin_duplicate_charge_remaining_donor_funds_automatic_payment(self):
        game, mimic, intermediate, donors, private = self._marvin_battery_scene(duplicate=True)
        original = self._marvin_charge_grants(game, mimic)
        self.assertEqual(2, len(original))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "cast:exile-donor", "targets": [donors[0].ref], "pay": "manual", "payment": {"B": 1},
        })
        pass_session_until(game, lambda: not game.state.stack)
        self.assertEqual(["exile", "graveyard"], [game.state.cards[c.object_id].zone for c in donors])
        survivor = self._marvin_charge_grants(game, mimic)
        self.assertEqual(1, len(survivor))
        retired, = original.keys() - survivor.keys()
        self._reject_retired_battery_offer(game, original[retired][1])
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "cast:bear", "pay": "auto"})
        self._assert_marvin_payment(game, mimic, intermediate, donors, automatic=True)
        self.finish(game, private)

    def test_marvin_duplicate_charge_donors_rebind_after_reentry(self):
        from quorune.rules.storage_mana import charge_output_admitted

        game, mimic, intermediate, donors, private = self._marvin_battery_scene(duplicate=True, returning=True)
        original = self._marvin_charge_grants(game, mimic)
        self.assertEqual(2, len(original))
        donor = donors[0]
        initial = donor.logical_object_id
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "cast:recover", "targets": [donor.ref], "pay": "manual", "payment": {"C": 1, "G": 1},
        })
        pass_session_until(game, lambda: not game.state.stack)
        moved = game.state.cards[donor.object_id]
        self.assertEqual("hand", moved.zone)
        survivor = self._marvin_charge_grants(game, mimic)
        self.assertEqual(1, len(survivor))
        retired, = original.keys() - survivor.keys()
        stale, old_action = original[retired]
        self.assertFalse(charge_output_admitted(game.engine, mimic, stale))
        self._reject_retired_battery_offer(game, old_action)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "cast:discard", "discard_cards": [moved.ref],
            "pay": "manual", "payment": {"C": 1, "R": 1},
        })
        pass_session_until(game, lambda: not game.state.stack)
        game = self.replay(game, load=True)
        returned = game.state.cards[donor.object_id]
        self.assertEqual("graveyard", returned.zone)
        self.assertNotEqual(initial, returned.logical_object_id)
        current = self._marvin_charge_grants(game, mimic)
        self.assertEqual(2, len(current))
        self.assertEqual(set(survivor), original.keys() & current.keys())
        fresh, = current.keys() - original.keys()
        self.assertFalse(charge_output_admitted(game.engine, game.state.cards[mimic.object_id], stale))
        self._reject_retired_battery_offer(game, old_action)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": current[fresh][1], "x": 1, "pay": "auto",
        })
        self._assert_marvin_payment(game, mimic, intermediate, donors, automatic=False)
        self.finish(game, private)

    def test_marvin_inherits_an_animated_battery_only_while_it_is_a_creature(self):
        from quorune.mana_source_discovery import mana_plan_abilities
        from quorune.rules.storage_mana import charge_output_admitted, is_charge_output

        for outcome in ("explicit", "automatic", "animation_removed"):
            with self.subTest(outcome=outcome):
                game = self.session(834219)
                mimic = self.add(game.engine, "Marvin, Murderous Mimic", ref="mimic")
                mimic.acquired_control_turn_count = -1
                mimic.counters.update(charge=1, storage=2)
                donor = self.add(game.engine, "Green Mana Battery", ref="battery")
                # The donor can supply an ability, but never the mana or debit.
                donor.tapped = True
                donor.counters["charge"] = 3
                origin = donor.logical_object_id
                aura = self.add(game.engine, "Ensoul Artifact", zone="hand", ref="animate")
                self.add(game.engine, "Grizzly Bears", zone="hand", ref="bear")
                private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-card")
                pool = game.state.players["A"].mana_pool
                pool.update(C=1, U=1)
                if outcome == "animation_removed":
                    self.add(game.engine, "Disenchant", zone="hand", ref="remove-aura")
                    pool.update(C=2, W=1)
                game.state.config.semantic_policy = "trusted_only"
                self.ready(game, mimic)
                self.checkpoint(game)
                self.assertNotIn("creature", game.engine._effective_type_parts(donor)[0])
                self.assertFalse(mana_plan_abilities(game.engine, "A", mimic))
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": "cast:animate", "targets": [donor.ref],
                    "pay": "manual", "payment": {"C": 1, "U": 1},
                })
                pass_session_until(game, lambda: not game.state.stack)
                game = self.replay(game, load=True)
                current = game.state.cards[mimic.object_id]
                animated = game.state.cards[donor.object_id]
                self.assertEqual(origin, animated.logical_object_id)
                self.assertEqual({"artifact", "creature"}, set(game.engine._effective_type_parts(animated)[0]))
                self.assertFalse(mana_plan_abilities(game.engine, "A", animated))
                grant, = (a for a in mana_plan_abilities(game.engine, "A", current)
                          if is_charge_output(a.dynamic_mana_output))
                self.assertRegex(grant.ability_id, r"^battlefield-creature:[0-9a-f]{24}:ab2$")
                self.assertTrue(charge_output_admitted(game.engine, current, grant))
                self.assertFalse(charge_output_admitted(game.engine, animated, grant))
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer, = (row for row in rows if row.get("source") == current.ref
                          and row.get("ability") == grant.ability_id)
                self.assertEqual(1, offer["choice_schema"]["x"]["maximum"])
                bear = {"action_id": "cast:bear", "pay": "auto"}
                if outcome == "animation_removed":
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": "cast:remove-aura", "targets": [game.state.cards[aura.object_id].ref],
                        "pay": "manual", "payment": {"C": 1, "W": 1},
                    })
                    pass_session_until(game, lambda: not game.state.stack)
                    game = self.replay(game, load=True)
                    current = game.state.cards[mimic.object_id]
                    self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                    self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[donor.object_id])[0])
                    self.assertFalse(charge_output_admitted(game.engine, current, grant))
                    self.assertFalse(mana_plan_abilities(game.engine, "A", current))
                    self._reject_retired_battery_offer(game, offer["id"])
                    before = authoritative_state_hash(game.state)
                    denied = game.act("pilot:A", bear)
                    self.assertFalse(denied.ok)
                    self.assertEqual("Unknown or stale action_id 'cast:bear'", denied.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertFalse(game.state.cards[mimic.object_id].tapped)
                    self.assertEqual({"charge": 1, "storage": 2}, game.state.cards[mimic.object_id].counters)
                else:
                    automatic = outcome == "automatic"
                    command = bear if automatic else {"action_id": offer["id"], "x": 1, "pay": "auto"}
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertTrue(game.state.cards[mimic.object_id].tapped)
                    self.assertEqual({"storage": 2}, game.state.cards[mimic.object_id].counters)
                    if automatic:
                        spell, = game.state.stack
                        self.assertEqual(("spell", "fixture:bear"), (spell.kind, spell.card_object_id))
                if outcome != "automatic":
                    self.assertFalse(game.state.stack)
                self.assertEqual({"G": 2} if outcome == "explicit" else {},
                                 {c: n for c, n in game.state.players["A"].mana_pool.items() if n})
                unchanged = game.state.cards[donor.object_id]
                self.assertEqual(("battlefield", origin, True, {"charge": 3}),
                                 (unchanged.zone, unchanged.logical_object_id, unchanged.tapped, unchanged.counters))
                self.finish(game, private)

    def test_charge_mana_base_unit_mutation(self):
        from quorune.rules import storage_mana

        def verify_output():
            s, _, offers, _ = self.battery_scene("Blue Mana Battery", 3)
            scenario.accepted_action(self, s.act, "pilot:A", {"action_id": offers["ab2"]["id"], "x": 2, "pay": "auto"})
            self.assertEqual(3, s.state.players["A"].mana_pool["U"], "missing base mana")

        verify_output()
        original = storage_mana.split

        def omit_base(color, x, output):
            bundle = original(color, x, output)
            if color == "U" and x == 2:
                bundle["U"] -= 1
            return bundle

        with patch.object(storage_mana, "split", side_effect=omit_base), self.assertRaisesRegex(AssertionError, "missing base mana"):
            verify_output()

    def test_charge_mana_rejects_mixed_counter_sources(self):
        s, source, offers, private = self.battery_scene("Green Mana Battery", 0, spell="Grizzly Bears", mixed=True)
        offer = offers["ab2"]
        self.assertEqual(0, offer["choice_schema"]["x"]["maximum"])
        before = authoritative_state_hash(s.state)
        for command in ({"action_id": offer["id"], "x": 1}, {"action_id": "cast:battery-spell"}):
            with self.subTest(action=command["action_id"]):
                self.assertFalse(s.act("pilot:A", {**command, "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(s.state))
        scenario.accepted_action(self, s.act, "pilot:A", {"action_id": offer["id"], "x": 0, "pay": "auto"})
        self.assertEqual({"storage": 3}, s.state.cards[source.object_id].counters)
        self.assertEqual(1, s.state.players["A"].mana_pool["G"])
        self.finish(s, private)

    def test_charge_mana_debit_mutation(self):
        from dataclasses import replace
        from quorune import counter_removal
        from quorune.rules.activation import counter_costs

        original = counter_removal.commit_counter_removals

        def witness(automatic, mutation=None):
            s, source, offers, private = self.battery_scene("Green Mana Battery", 1, spell="Grizzly Bears", mixed=True)
            other = s.state.cards["fixture:other-battery"]
            command = {"action_id": "cast:battery-spell"} if automatic else {"action_id": offers["ab2"]["id"], "x": 1}

            def debit(host, plan):
                removal, = plan.removals
                if mutation == "skip":
                    return ()
                if mutation == "name":
                    removal = replace(removal, counter_name="storage")
                if mutation == "source":
                    removal = replace(removal, object_id=other.object_id, expected_logical_object_id=other.logical_object_id)
                return original(host, counter_removal.plan_counter_removals(host, (removal,)))

            # An explicit action uses the activation owner's imported commit.
            # Automatic payment resolves it from the counter module at commit time.
            owner = counter_removal if automatic else counter_costs
            with patch.object(owner, "commit_counter_removals", side_effect=debit if mutation else original):
                scenario.accepted_action(self, s.act, "pilot:A", {**command, "pay": "auto"})
            self.assertTrue(s.state.cards[source.object_id].tapped)
            self.assertEqual(int(automatic), len(s.state.stack))
            self.assertEqual(0 if automatic else 2, s.state.players["A"].mana_pool["G"])
            self.assertEqual(({"storage": 3}, {"charge": 2}),
                             (s.state.cards[source.object_id].counters, s.state.cards[other.object_id].counters),
                             "incorrect charge debit")
            self.finish(s, private)

        for automatic in (False, True):
            witness(automatic)
            for mutation in ("skip", "name", "source"):
                with self.subTest(automatic=automatic, mutation=mutation):
                    with self.assertRaisesRegex(AssertionError, "incorrect charge debit"):
                        witness(automatic, mutation)

    def test_charge_mana_automatic_payment(self):
        s, source, _, private = self.battery_scene("Green Mana Battery", 1, spell="Grizzly Bears")
        scenario.accepted_action(self, s.act, "pilot:A", {"action_id": "cast:battery-spell", "pay": "auto"})
        self.assertTrue(s.state.cards[source.object_id].tapped)
        self.assertFalse(s.state.cards[source.object_id].counters)
        self.assertFalse(any(s.state.players["A"].mana_pool.values()))
        self.assertEqual(1, len(s.state.stack))
        self.finish(s, private)

    storage_lands = (("Molten Slagheap", "BR"), ("Dreadship Reef", "UB"),
                     ("Saltcrusted Steppe", "GW"), ("Fungal Reaches", "RG"))

    def storage_scene(self, name):
        s = self.session(834100)
        land = self.add(s.engine, name)
        land.counters.update(storage=3, charge=1)
        private = self.add(s.engine, "Counterspell", seat="C", zone="hand", ref="storage-private")
        body = self.add(s.engine, "Grizzly Bears")
        spell = self.add(s.engine, "Giant Growth", zone="hand")
        s.state.config.semantic_policy = "trusted_only"
        self.ready(s, land)
        land.tapped = True
        s.state.players["A"].mana_pool["C"] = 1
        self.checkpoint(s)
        ability = next(a for a in s.engine._activated_abilities(land) if a.source_counter_removal_cost)
        decision = s.packet("pilot:A", full=True)["decision"]
        offer, = (r for r in decision["ctx"]["legal"]["actions"]
                  if r.get("source") == land.ref and r.get("ability") == ability.ability_id)
        action = offer["id"]
        self.assertEqual(3, offer["choice_schema"]["x"]["maximum"])
        fields = next(r["form"]["fields"] for r in decision["legal_actions"] if r["id"] == action)
        output = next(field for field in fields if field["name"] == "mana_output")
        self.assertEqual("x", output["count_parameter"])
        self.assertEqual(list(dict(self.storage_lands)[name]), output["allowed_colors"])
        self.assertNotIn("total", output)
        return s, land, action, private, body, spell

    def test_storage_two_color_explicit_and_automatic(self):
        for name, (a, b) in self.storage_lands:
            with self.subTest(name=name):
                s, land, action, private, _, _ = self.storage_scene(name)
                command = {"action_id": action, "pay": "auto", "x": 3, "mana_output": {a: 2, b: 1}}
                accepted = scenario.accepted_action(self, s.act, "pilot:A", command)
                self.assertEqual({"charge": 1}, s.state.cards[land.object_id].counters)
                self.assertEqual({a: 2, b: 1}, {k: n for k, n in s.state.players["A"].mana_pool.items() if n})
                self.finish(s, private)
        s, land, _, private, body, spell = self.storage_scene("Fungal Reaches")
        result = s.act("pilot:A", {"action_id": "cast:" + spell.ref, "targets": [body.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, s.state.cards[land.object_id].counters["storage"])
        self.assertEqual(0, s.state.players["A"].mana_pool.get("C", 0))
        self.finish(s, private)

    def test_storage_wrong_amount_color_and_rollback(self):
        for name, (a, b) in self.storage_lands:
            s, _, action, private, _, _ = self.storage_scene(name)
            before = authoritative_state_hash(s.state)
            for actor, x, output in (("D", 1, {a: 1}), ("A", 4, {b: 4}), ("A", 2, {a: 1}),
                                     ("A", 1, {"C": 1}), ("A", 1, {a: True})):
                with self.subTest(name=name, actor=actor, x=x, output=output):
                    result = s.act("pilot:" + actor, {"action_id": action, "x": x, "mana_output": output, "pay": "auto"})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
            self.finish(s, private)

    def test_storage_repeat_and_frontier(self):
        from quorune.rules.storage_mana import payable_modes

        for name, (a, b) in self.storage_lands:
            s, land, action, private, _, _ = self.storage_scene(name)
            self.assertEqual(6, len(payable_modes(s.engine, "A", land)))
            for color, remaining in ((a, 2), (b, 1)):
                rows = s.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(row["id"] for row in rows if row.get("source") == land.ref
                              and "mana_output" in (row.get("choice_schema") or {}))
                accepted = s.act("pilot:A", {"action_id": action, "pay": "auto", "x": 1,
                                             "mana_output": {color: 1}})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(remaining, s.state.cards[land.object_id].counters["storage"])
                self.assertEqual(1, s.state.players["A"].mana_pool[color])
            self.finish(s, private)

    def test_storage_replay(self):
        s, land, action, private, _, _ = self.storage_scene("Molten Slagheap")
        result = s.act("pilot:A", {"action_id": action, "pay": "auto", "x": 0, "mana_output": {}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(3, s.state.cards[land.object_id].counters["storage"])
        self.assertFalse(any(s.state.players["A"].mana_pool.values()))
        self.finish(s, private)

    def test_native_storage_split_parity(self):
        from quorune.rules.storage_mana import split

        for _, pair in self.storage_lands:
            for x in (0, 1, 3, 1000000):
                expected = {pair[0]: x // 2, pair[1]: x - x // 2}
                self.assertEqual({**dict.fromkeys("WUBRGC", 0), **expected}, split(pair, x, expected))
                with self.assertRaises(GameRuleError):
                    split(pair, x + 1, expected)

    def test_storage_withdrawal(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.storage_mana import CAPABILITY

        data = read_capability_registry_document(ROOT/"quorune/rules/capability-registry.json")
        next(row for row in data["capabilities"] if row["id"] == CAPABILITY).update(
            status="blocked", blockers=["withdraw storage split"])
        registry = CapabilityRegistry(data)
        for name, _ in self.storage_lands:
            record = self.db.lookup(name, fuzzy=False)
            self.assertEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=registry).status)

    def test_storage_mutation(self):
        with patch("_quorune_rules_native.storage_split", side_effect=lambda pair, x, amounts: amounts):
            with self.assertRaises(AssertionError):
                self.test_native_storage_split_parity()

    def finish(self,s,private):
        public = json.dumps(s.packet("spectator", full=True))
        self.assertNotIn(private.ref, public)
        self.assertNotIn(private.object_id, public)
        for seat in 'ABCD':
            text=json.dumps(packet_without_decision_capability(s.packet('pilot:'+seat,full=True)))
            if seat=='C':self.assertIn(private.ref,text)
            else:self.assertNotIn(private.ref,text)
        self.replay(s,load=True)

    def test_original_automatic_colored_payment_removes_one_named_counter_and_replays(self):
        for vivid in (False,True):
            with self.subTest(vivid=vivid):
                s,land,body,spell,private=self.scene(2,vivid=vivid)
                command={'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'}
                before=authoritative_state_hash(s.state);self.assertFalse(s.act('pilot:D',command).ok)
                self.assertEqual(before,authoritative_state_hash(s.state))
                accepted=s.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
                self.assertEqual(1,s.state.cards[land.object_id].counters.get('charge',0))
                self.assertTrue(s.state.cards[land.object_id].tapped);self.assertEqual(1,len(s.state.stack))
                self.assertEqual('stack',s.state.cards[spell.object_id].zone)
                self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()));self.finish(s,private)

    def test_zero_counter_source_cannot_offer_or_accept_a_colored_auto_cast(self):
        for vivid in (False,True):
            with self.subTest(vivid=vivid):
                s,land,body,spell,private=self.scene(0,vivid=vivid)
                rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                self.assertFalse(any(row['id']=='cast:'+spell.ref for row in rows))
                before=authoritative_state_hash(s.state)
                rejected=s.act('pilot:A',{'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'})
                self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(s.state))
                self.assertFalse(s.state.cards[land.object_id].tapped);self.finish(s,private)

    def test_explicit_activation_pays_once_and_zero_cost_mode_still_works(self):
        s,land,body,spell,private=self.scene(1)
        named=next(ability.ability_id for ability in s.engine._activated_abilities(land) if ability.source_counter_removal_cost is not None)
        rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        colored=next(row for row in rows if row.get('source')==land.ref and row.get('ability')==named)
        accepted = scenario.accepted_action(self, s.act, 'pilot:A',{'action_id':colored['id'],'mana_output':{'G':1}})
        self.assertEqual(0,s.state.cards[land.object_id].counters.get('charge',0))
        self.assertEqual(1,s.state.players['A'].mana_pool['G'])
        self.assertFalse(any(row['id']=='undo_mana' for row in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']))
        self.finish(s,private)
        s,land,body,spell,private=self.scene(0)
        free_id=next(ability.ability_id for ability in s.engine._activated_abilities(land)
            if ability.mana_ability and ability.source_counter_removal_cost is None)
        free=next(row for row in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if row.get('source')==land.ref and row.get('ability')==free_id)
        accepted=s.act('pilot:A',{'action_id':free['id']});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(1,s.state.players['A'].mana_pool['C']);self.finish(s,private)

    def test_state_and_manifest_versions_are_strict_and_historical_absence_replays(self):
        s,land,body,spell,private=self.scene(1)
        data=s.state.to_dict();self.assertEqual(1,data[FIELD]);self.assertEqual(1,GameState.from_dict(data).mana_source_counter_payment_version)
        self.assertEqual(1,data[ORDER_FIELD]);self.assertEqual(1,GameState.from_dict(data).mana_cost_order_version)
        declared=format_state_versions(s.state);validate_state_versions({'format':declared},s.state)
        for value in (None,0,2,True):
            bad=dict(data);bad[FIELD]=value
            with self.assertRaises(ValueError):GameState.from_dict(bad)
            bad=dict(data);bad[ORDER_FIELD]=value
            with self.assertRaises(ValueError):GameState.from_dict(bad)
        bad=dict(declared);bad.pop(FIELD)
        with self.assertRaises(ValueError):validate_state_versions({'format':bad},s.state)
        bad=dict(declared);bad.pop(ORDER_FIELD)
        with self.assertRaises(ValueError):validate_state_versions({'format':bad},s.state)
        s,land,body,spell,private=self.scene(1,legacy=True)
        data=s.state.to_dict();self.assertNotIn(FIELD,data);self.assertIsNone(GameState.from_dict(data).mana_source_counter_payment_version)
        self.assertNotIn(ORDER_FIELD,data);self.assertIsNone(GameState.from_dict(data).mana_cost_order_version)
        self.assertNotIn(FIELD,format_state_versions(s.state))
        accepted=s.act('pilot:A',{'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertEqual(1,s.state.cards[land.object_id].counters['charge'])
        self.finish(s,private)

    def life_scene(self,name,legacy):
        s=self.session(832000+int(legacy)+10*(name=='Shivan Reef'))
        land=self.add(s.engine,name);body=self.add(s.engine,'Grizzly Bears')
        spell=self.add(s.engine,'Unsummon',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='mana-cost-order-private-hand')
        if legacy:s.state.mana_cost_order_version=None
        s.state.config.semantic_policy='trusted_only';self.ready(s,land);self.checkpoint(s)
        return s,land,body,spell,private

    def test_automatic_life_cost_precedes_mana_but_damage_result_follows_it_and_legacy_order_replays(self):
        for name,legacy in (('Mana Confluence',False),('Mana Confluence',True),('Shivan Reef',False)):
            with self.subTest(name=name,legacy=legacy):
                s,land,body,spell,private=self.life_scene(name,legacy);observed=[]
                pay=mode_effects.pay_life_cost;damage=mode_effects.resolve_damage_batch
                def observe_pay(host, seat, amount, *, source_ref=None, recorded_by_caller=False):
                    observed.append(('cost',host.state.players[seat].mana_pool['U']))
                    return pay(host, seat, amount, source_ref=source_ref, recorded_by_caller=recorded_by_caller)
                def observe_damage(host,*args,**kwargs):
                    observed.append(('result',host.state.players['A'].mana_pool['U']))
                    return damage(host,*args,**kwargs)
                command={'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'}
                before=authoritative_state_hash(s.state);self.assertFalse(s.act('pilot:D',command).ok)
                self.assertEqual(before,authoritative_state_hash(s.state))
                with patch.object(mode_effects,'pay_life_cost',side_effect=observe_pay),patch.object(mode_effects,'resolve_damage_batch',side_effect=observe_damage):
                    accepted=s.act('pilot:A',command)
                self.assertTrue(accepted.ok,accepted.summary)
                expected=[('result',1)] if name=='Shivan Reef' else [('cost',int(legacy))]
                self.assertEqual(expected,observed);self.assertEqual(39,s.state.players['A'].life)
                self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()));self.assertTrue(s.state.cards[land.object_id].tapped)
                self.finish(s,private)

    def test_explicit_life_cost_already_precedes_mana_and_invalid_output_rolls_back(self):
        for legacy in (False,True):
            with self.subTest(legacy=legacy):
                s,land,body,spell,private=self.life_scene('Mana Confluence',legacy)
                row=next(row for row in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    if row.get('source')==land.ref and row.get('action')=='activate')
                before=authoritative_state_hash(s.state)
                rejected=s.act('pilot:A',{'action_id':row['id'],'mana_output':{'C':1}})
                self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(s.state))
                observed=[];pay=activation_commit.pay_life_cost
                def observe_pay(host, seat, amount, *, source_ref=None, recorded_by_caller=False):
                    observed.append(host.state.players[seat].mana_pool['U'])
                    return pay(host, seat, amount, source_ref=source_ref, recorded_by_caller=recorded_by_caller)
                with patch.object(activation_commit,'pay_life_cost',side_effect=observe_pay):
                    accepted=s.act('pilot:A',{'action_id':row['id'],'mana_output':{'U':1}})
                self.assertTrue(accepted.ok,accepted.summary);self.assertEqual([0],observed)
                self.assertEqual(39,s.state.players['A'].life);self.assertEqual(1,s.state.players['A'].mana_pool['U'])
                self.finish(s,private)
