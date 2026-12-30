from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
import tempfile
import unittest
from unittest import mock

from common import ROOT, load_fixture_decks, prepare_fixture_main_phase
from quorune.carddb import CardDatabase
from quorune.compiled_kicker import compiled_fixed_mana_kicker_spec
from quorune.compiler import kicker_nodes as kicker_nodes_module
from quorune.haste import has_effective_haste, summoning_sickness_prohibits_attack
from quorune.kicker import (
    compile_fixed_kicked_entry,
    compile_fixed_mana_kicker,
    FixedKickedEntrySpec,
    FixedManaKickerSpec,
    kicked_entry_handler_descriptor,
    kicker_cost_handler_descriptor,
    KICKED_ENTRY_CAPABILITY_ID,
    KICKED_ENTRY_HANDLER_ID,
    KICKER_CAPABILITY_ID,
    KICKER_CAST_OPTION_ID,
    KICKER_COST_HANDLER_ID,
    KickerError,
)
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.rules.variable_kicker_effects import COST_TEMPLATE_ID, TEMPLATE_ENTRY_COUNTERS
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.kicker import (
    default_fixed_mana_kicker_registry,
    FixedKickedEntryHandler,
)
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
from quorune.semantics import SemanticRegistry
from fixture_db_support import build_fixture_card_database
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from stack_item_support import make_rules_fixture_session
from engine_advance_support import reset_session_checkpoint_and_logs


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "kicker-rules-cards.json"
PARTIAL_FIXTURE_PATH = ROOT / "tests" / "fixtures" / "kicker-partial-card.json"


def focused_card_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "kicker-rules.sqlite3", ('scryfall-exact-lists.json', FIXTURE_PATH, PARTIAL_FIXTURE_PATH))


class FixedKickerModelTests(unittest.TestCase):
    def test_fixed_kicker_and_entry_descriptors_are_strict(self):
        kicker = compile_fixed_mana_kicker(
            material_line="Kicker {2}{G}",
            oracle_line="Kicker {2}{G}",
            line_index=1,
        )
        self.assertIsNotNone(kicker)
        assert kicker is not None
        self.assertEqual(kicker, FixedManaKickerSpec.from_dict(kicker.to_dict()))
        self.assertEqual(
            (kicker,),
            default_fixed_mana_kicker_registry().lower(
                kicker_cost_handler_descriptor(kicker),
                None,
            ),
        )
        self.assertEqual(
            {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0},
            kicker.cast_cost_option()["requirements"],
        )

        entry = compile_fixed_kicked_entry(
            "If this creature was kicked, it enters with three +1/+1 counters on it and with trample."
        )
        self.assertEqual(FixedKickedEntrySpec(3, "trample"), entry)
        assert entry is not None
        descriptor = kicked_entry_handler_descriptor(entry)
        subject = ZoneChangeSubjectSnapshot(
            object_id="object:1",
            object_ref="K1",
            logical_object_id="object:1@1",
            owner="A",
            controller="A",
            origin="stack",
            destination="battlefield",
            destination_controller="A",
            entry_face_id="front",
            object_types=("creature",),
            is_card_object=True,
            cast_option="kicked",
        )
        effect = FixedKickedEntryHandler().subject_replacement_effect(
            descriptor,
            subject=subject,
            component_id="test:kicker-entry",
        )
        self.assertEqual("SELF_REPLACEMENT", effect.replacement_class.name)
        self.assertEqual(
            ["create_affected_object_counter", "grant_affected_object_keyword"],
            [operation.to_dict()["op"] for operation in effect.operations],
        )

        malformed = kicker.to_dict()
        malformed["unknown"] = True
        with self.assertRaisesRegex(KickerError, "unknown"):
            FixedManaKickerSpec.from_dict(malformed)
        descriptor["unknown"] = True
        with self.assertRaisesRegex(SemanticNodeError, "unknown"):
            FixedKickedEntryHandler().validate(descriptor)


class FixedKickerCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.capabilities = load_default_capability_registry()
        cls.registry_value = read_capability_registry_document(REGISTRY_PATH)

    tearDownClass = native_database_teardown()

    def compile(self, name: str = "Kavu Titan", *, capabilities=None):
        return compile_oracle_card(
            self.db.lookup(name),
            capability_registry=capabilities or self.capabilities,
            capability_profile="commander_review",
        )

    def test_fixed_kicker_and_entry_compile_source_spanned_programs(self):
        ir = self.compile()
        self.assertEqual("exact", ir.status, ir.material_residuals)
        kicker = next(node for node in ir.faces[0].nodes if node.event == "cast.cost")
        entry = next(node for node in ir.faces[0].nodes if node.event == "zone.change")
        self.assertEqual("single-fixed-mana-kicker-v1", kicker.template_id)
        self.assertEqual((KICKER_CAPABILITY_ID,), kicker.capability_dependencies)
        self.assertEqual(KICKER_COST_HANDLER_ID, kicker.handlers[0]["handler_id"])
        self.assertEqual("fixed-kicked-counter-keyword-entry-v1", entry.template_id)
        self.assertEqual((KICKED_ENTRY_CAPABILITY_ID,), entry.capability_dependencies)
        self.assertEqual(KICKED_ENTRY_HANDLER_ID, entry.handlers[0]["handler_id"])

        registry = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            registry,
            (self.db.lookup("Kavu Titan"),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        program = next(
            program
            for program in registry.programs_for_oracle(
                self.db.lookup("Kavu Titan").oracle_id
            )
            if any(
                descriptor.get("handler_id") == KICKER_COST_HANDLER_ID
                for descriptor in program.handlers
            )
        )
        self.assertEqual("trusted", program.trust_level)
        self.assertEqual("exact", program.provenance["card_program_admission"]["oracle_ir_status"])

    def test_multi_and_variable_kicker_and_open_entry_results_remain_residual(self):
        record = self.db.lookup("Kavu Titan")
        for text in (
            "Kicker {R} and/or {G} and/or {W}\nIf this creature was kicked, it enters with three +1/+1 counters on it.",
            "Kicker {X}{U}\nIf this creature was kicked, each creature enters with X +1/+1 counters on it.",
            "Kicker—Sacrifice an unrepresented moon.\nIf this creature was kicked, draw a card.",
        ):
            with self.subTest(text=text):
                mutated = replace(record, oracle_text=text, keywords=("Kicker",))
                ir = compile_oracle_card(
                    mutated,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_variable_kicker_and_source_entry_counters_compile_together(self):
        from test_bound_effect_programs import record

        source = record(
            "Kicker {X}{U}\nIf this creature was kicked, it enters with X +1/+1 counters on it.",
            "Creature — Beast",
        )
        ir = compile_oracle_card(
            replace(source, keywords=("Kicker",)),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(
            {COST_TEMPLATE_ID, TEMPLATE_ENTRY_COUNTERS},
            {node.template_id for node in ir.faces[0].nodes if node.exact and node.lowerable},
        )

    def test_kicker_dependency_and_compiler_mutations_fail_closed(self):
        for capability_id in (KICKER_CAPABILITY_ID, KICKED_ENTRY_CAPABILITY_ID):
            capability = next(
                row
                for row in self.registry_value["capabilities"]
                if row["id"] == capability_id
            )
            for blocked in (capability_id, *capability["dependencies"]):
                with self.subTest(capability=capability_id, blocked=blocked):
                    value = deepcopy(self.registry_value)
                    row = next(
                        item for item in value["capabilities"] if item["id"] == blocked
                    )
                    row["status"] = "blocked"
                    row["blockers"] = ["focused Kicker dependency mutation"]
                    ir = self.compile(capabilities=CapabilityRegistry(value))
                    relevant = next(
                        node
                        for node in ir.faces[0].nodes
                        if (
                            node.event == "cast.cost"
                            if capability_id == KICKER_CAPABILITY_ID
                            else node.event == "zone.change"
                        )
                    )
                    self.assertFalse(relevant.exact)
                    self.assertTrue(relevant.residual_ids)

        def assert_exact() -> None:
            self.assertEqual("exact", self.compile().status)

        assert_exact()
        with mock.patch.object(
            kicker_nodes_module,
            "compile_fixed_mana_kicker",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()
        with mock.patch.object(
            kicker_nodes_module,
            "compile_fixed_kicked_entry",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()


class FixedKickerRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, players: int = 4):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed, reset_mode="base",
        )

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        seat: str = "B",
        zone: str = "hand",
        controller: str | None = None,
    ):
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=controller or seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=list(engine.seats) if zone != "hand" else [seat],
            revealed_to=list(engine.seats) if zone != "hand" else [],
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
            promote_exact_effect_programs=True,
        )
        return card

    @staticmethod
    def prepare_main(session, seat: str = "B") -> None:
        prepare_fixture_main_phase(session, seat)

    @staticmethod
    def cast_action(engine, card, seat: str = "B"):
        return next(
            action
            for action in engine._priority_action_hints(seat)["actions"]
            if action.get("card") == card.ref and action.get("action") == "cast"
        )

    @staticmethod
    def resolve_stack_with_passes(session) -> None:
        for _ in range(12):
            if not session.engine.state.stack:
                return
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Kicked spell did not resolve")

    def test_kicked_cost_entry_counters_keyword_and_replay(self):
        session = self.session(70233001, players=4)
        engine = session.engine
        card = self.add_card(session, name="Kavu Titan", ref="KICK1")
        engine.state.players["B"].mana_pool.update({"C": 3, "G": 2})
        self.prepare_main(session)

        action = self.cast_action(engine, card)
        options = {row["id"]: row for row in action["cost_options"]}
        self.assertEqual({"normal", KICKER_CAST_OPTION_ID}, set(options))
        self.assertEqual(3, options[KICKER_CAST_OPTION_ID]["requirements"]["GENERIC"])
        self.assertEqual(2, options[KICKER_CAST_OPTION_ID]["requirements"]["G"])
        self.assertFalse(
            any(
                row.get("card") == card.ref
                for row in engine._priority_action_hints("A")["actions"]
            )
        )
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        result = session.act(
            "pilot:B",
            {"action_id": action["id"], "cost_option": KICKER_CAST_OPTION_ID},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(KICKER_CAST_OPTION_ID, engine.state.stack[-1].context["cost_option"])
        self.resolve_stack_with_passes(session)

        self.assertEqual("battlefield", card.zone)
        self.assertEqual(3, card.counters.get("+1/+1"))
        self.assertIn("trample", engine._effective_card_data(card)["keywords"])
        self.assertNotIn("kicker_paid", card.annotations)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            packet = json.dumps(session.packet(principal, full=True), sort_keys=True)
            self.assertIn('"+1/+1": 3', packet)
            self.assertNotIn(card.object_id, packet)

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "kicker-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_normal_cast_omits_kicked_entry_results(self):
        session = self.session(70233002, players=2)
        engine = session.engine
        card = self.add_card(session, name="Kavu Titan", ref="KICK2")
        engine.state.players["B"].mana_pool.update({"C": 1, "G": 1})
        self.prepare_main(session)
        action = self.cast_action(engine, card)
        normal = next(row for row in action["cost_options"] if row["id"] == "normal")
        engine.permissions.invalidate_current()
        engine._cast("B", {"card": card.ref, "cost_option": normal["id"], "pay": "auto"})
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("battlefield", card.zone)
        self.assertNotIn("+1/+1", card.counters)
        self.assertNotIn("trample", engine._effective_card_data(card)["keywords"])

    def test_kicked_counter_replacement_is_nested_and_replays(self):
        session = self.session(70233003, players=4)
        engine = session.engine
        card = self.add_card(session, name="Kavu Titan", ref="KICK3")
        self.add_card(
            session,
            name="Branching Evolution",
            ref="KICK-BRANCH",
            seat="B",
            zone="battlefield",
        )
        engine.state.players["B"].mana_pool.update({"C": 3, "G": 2})
        self.prepare_main(session)
        engine.permissions.invalidate_current()
        engine._cast(
            "B",
            {"card": card.ref, "cost_option": KICKER_CAST_OPTION_ID, "pay": "auto"},
        )
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(6, card.counters.get("+1/+1"))
        self.assertTrue(
            any(
                event.code == "replacement.apply"
                and event.details.get("object") == card.ref
                for event in engine.state.events
            )
        )

    def test_partial_card_withholds_kicker_option(self):
        session = self.session(70233004, players=2)
        engine = session.engine
        card = self.add_card(session, name="Citanul Woodreaders", ref="KICK-PARTIAL")
        # The printed kicked-entry card is now exact. Preserve a real partial
        # admission by adding an independently unsupported sibling to its record.
        record = replace(self.db.lookup("Citanul Woodreaders"),
            oracle_text=self.db.lookup("Citanul Woodreaders").oracle_text + "\nWhenever a player sneezes, draw a card.")
        for program in engine.semantics.programs_for_oracle(card.oracle_id):
            engine.semantics.remove(program.key)
        register_generated_programs(self.db, engine.semantics, (record,),
            capability_registry=self.capabilities, capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True, promote_exact_effect_programs=True)
        engine.state.players["B"].mana_pool.update({"C": 4, "G": 2})
        self.prepare_main(session)
        action = self.cast_action(engine, card)
        self.assertEqual({"normal"}, {row["id"] for row in action["cost_options"]})
        self.assertIsNone(compiled_fixed_mana_kicker_spec(engine, card))
        kicker_program = next(
            program
            for program in engine.semantics.programs_for_oracle(card.oracle_id)
            if any(
                descriptor.get("handler_id") == KICKER_COST_HANDLER_ID
                for descriptor in program.handlers
            )
        )
        self.assertEqual(
            "partial",
            kicker_program.provenance["card_program_admission"]["oracle_ir_status"],
        )

    def test_kicked_haste_consumes_existing_attack_legality(self):
        session = self.session(70233005, players=2)
        engine = session.engine
        card = self.add_card(session, name="Pouncing Kavu", ref="KICK5")
        engine.state.players["B"].mana_pool.update({"C": 3, "R": 2})
        self.prepare_main(session)
        engine.permissions.invalidate_current()
        engine._cast(
            "B",
            {"card": card.ref, "cost_option": KICKER_CAST_OPTION_ID, "pay": "auto"},
        )
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(2, card.counters.get("+1/+1"))
        self.assertTrue(has_effective_haste(engine, card))
        self.assertFalse(summoning_sickness_prohibits_attack(engine, card))

    def test_kicker_announcement_is_local_to_the_source_and_cancel_safe(self):
        from quorune.compiled_kicker import KickerSource, validate_kicker_commit

        session = self.session(70233007, players=4)
        engine = session.engine
        source = self.add_card(session, name="Kavu Titan", ref="KICK7")
        other = replace(source, object_id="fixture:KICK8", ref="KICK8")
        engine.state.players["B"].mana_pool.update({"C": 3, "G": 2})
        self.prepare_main(session)
        spec = compiled_fixed_mana_kicker_spec(engine, source)
        self.assertIsNotNone(spec)
        before = authoritative_state_hash(engine.state)
        receipt = validate_kicker_commit(engine, source, spec.cast_cost_option())
        self.assertEqual(1, receipt.count)
        link = dict(ability_id=spec.ability_id, fingerprint=spec.fingerprint, ordinal=1)
        self.assertTrue(receipt.linked_to(KickerSource.current(source), **link))
        self.assertFalse(receipt.linked_to(KickerSource.current(other), **link))
        later = replace(receipt.source, logical_object_id=source.object_id + "@999")
        self.assertFalse(receipt.linked_to(later, **link))
        self.assertFalse(receipt.linked_to(KickerSource.current(source), **{**link, "ability_id": "granted"}))
        self.assertFalse(receipt.linked_to(KickerSource.current(source), **{**link, "ordinal": 2}))
        self.assertIsNone(validate_kicker_commit(engine, source, {"kind": "normal"}))
        with self.assertRaisesRegex(ValueError, "printed contract"):
            validate_kicker_commit(engine, source, {**spec.cast_cost_option(), "kind": "normal"})
        self.assertEqual(before, authoritative_state_hash(engine.state))
        for seat in ("A", "C", "D"):
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertNotIn(spec.fingerprint, packet)
            self.assertNotIn(source.object_id, packet)

    def test_stale_kicker_contract_rolls_back(self):
        session = self.session(70233006, players=2)
        engine = session.engine
        card = self.add_card(session, name="Kavu Titan", ref="KICK6")
        engine.state.players["B"].mana_pool.update({"C": 3, "G": 2})
        self.prepare_main(session)
        proposal = build_cast_proposal(
            engine,
            CastProposalRequest.from_submission(
                "B",
                {"card": card.ref, "cost_option": KICKER_CAST_OPTION_ID, "pay": "auto"},
            ),
        )
        card.annotations["copy_overrides"] = {"name": "Changed Kicker source"}
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(CastProposalError, "Kicker contract changed"):
            commit_cast(
                engine,
                proposal,
                {"card": card.ref, "cost_option": KICKER_CAST_OPTION_ID, "pay": "auto"},
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("hand", card.zone)


class PairedKickerPriceModelTests(unittest.TestCase):
    def test_paired_kicker_options_and_cast_receipt_preserve_each_paid_piece(self):
        from quorune.paired_kicker import PAIRED_KICKER_PAID_FIELD, PAID_PAIRED_KICKER_PRICES
        from quorune.paired_kicker import PairedKickerPaid, paired_kicker_spec
        from quorune.rules.spell_cast_events import SpellCastEvent, SpellCastEventError

        spec = paired_kicker_spec("Kicker {G} and/or {1}{U}")
        costs = spec.cast_cost_options()
        self.assertEqual(["paired-kicker:1", "paired-kicker:2", "paired-kicker:3"],
                         [option["id"] for option in costs])
        self.assertEqual([{"G": 1}, {"GENERIC": 1, "U": 1}, {"GENERIC": 1, "U": 1, "G": 1}],
                         [option["requirements"] for option in costs])
        selected = PairedKickerPaid.from_dict(costs[-1][PAIRED_KICKER_PAID_FIELD])
        common = dict(card_ref="source", object_id="physical", logical_object_id="original", controller="A",
                      origin="hand", stack_ref="S1", types=("creature",), mana_value=2, owner="A",
                      active_player="A", caster_spell_number=1, kicked=True, has_x_cost=False,
                      has_adventure=False, keywords=(), phase="precombat_main", targets=(),
                      creature_target_controllers=(), mana_spent_total=5, physical_card=True)
        event = SpellCastEvent(**common, schema_version=9, paired_kicker_paid=selected)
        from quorune.compiled_kicker import validate_kicker_commit

        with mock.patch("quorune.compiled_kicker.compiled_kicker_spec", return_value=None):
            with self.assertRaisesRegex(ValueError, "sealed Kicker contract changed"):
                validate_kicker_commit(None, None, costs[-1])
        wire = event.to_context()
        self.assertEqual(["{G}", "{1}{U}"], wire[PAID_PAIRED_KICKER_PRICES])
        self.assertEqual(event, SpellCastEvent.from_context(wire))
        legacy = SpellCastEvent(**common, schema_version=8)
        self.assertNotIn(PAIRED_KICKER_PAID_FIELD, legacy.to_context())
        self.assertNotIn(PAID_PAIRED_KICKER_PRICES, legacy.to_context())
        self.assertEqual(legacy, SpellCastEvent.from_context(legacy.to_context()))

        for changes in (
            {"kicked": False},
            {"schema_version": 8},
            {"physical_card": None},
            {PAID_PAIRED_KICKER_PRICES: ["{G}"]},
            {PAIRED_KICKER_PAID_FIELD: {**selected.to_dict(), "mask": True}},
            {PAIRED_KICKER_PAID_FIELD: {**selected.to_dict(), "mask": 4}},
        ):
            with self.subTest(changes=changes), self.assertRaises(SpellCastEventError):
                SpellCastEvent.from_context({**wire, **changes})

    def test_paired_declaration_count_and_option_integrity(self):
        from types import SimpleNamespace

        from quorune.compiled_kicker import validate_kicker_commit
        from quorune.paired_kicker import paired_kicker_spec, paired_kicker_stack_context

        card = SimpleNamespace(object_id="spell-7", logical_object_id="spell-7@1", oracle_id="printed-pair")
        spec = paired_kicker_spec("Kicker {U} and/or {R}")
        first, second, both = spec.cast_cost_options()
        with mock.patch("quorune.compiled_kicker.compiled_kicker_spec", return_value=spec):
            for option, expected in ((first, (1,)), (second, (2,)), (both, (1, 2))):
                with self.subTest(option=option["id"]):
                    receipt = validate_kicker_commit(None, card, option)
                    self.assertEqual(expected, receipt.ordinals)
                    self.assertEqual(len(expected), receipt.count)
                    restored = json.loads(json.dumps(paired_kicker_stack_context(option)))
                    self.assertEqual(receipt, validate_kicker_commit(None, card, {**option, **restored}))
            for option_id in (first["id"], "normal", "paired-kicker:2+paired-kicker:1"):
                forged = {**second, "id": option_id}
                with self.assertRaisesRegex(ValueError, "selected pieces"):
                    validate_kicker_commit(None, card, forged)
                with self.assertRaisesRegex(ValueError, "selected pieces"):
                    paired_kicker_stack_context(forged)
            combined = {**second, "id": "alternative+paired-kicker:2+replicate:ab1"}
            self.assertEqual((2,), validate_kicker_commit(None, card, combined).ordinals)
            self.assertEqual({}, paired_kicker_stack_context({"kind": "normal"}))

    def test_multikicker_counts_repetitions_of_one_link_without_new_ordinals(self):
        from types import SimpleNamespace

        from quorune.multikicker_model import FixedManaMultikickerSpec, MULTIKICKER_FIELD
        from quorune.rules.casting.multikicker_costs import validate_multikicker_commit

        card = SimpleNamespace(object_id="source", logical_object_id="source@2", oracle_id="original")
        spec = FixedManaMultikickerSpec("ab1", {
            "GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0,
        })
        fact = spec.payment_fact(3)
        option = {MULTIKICKER_FIELD: fact}
        with mock.patch("quorune.rules.casting.multikicker_costs.compiled_multikicker_spec", return_value=spec):
            receipt = validate_multikicker_commit(None, card, option)
            self.assertEqual(3, receipt.count)
            self.assertEqual((1,), receipt.ordinals)
            self.assertFalse(receipt.linked_to(receipt.source, ability_id="ab1",
                                               fingerprint=spec.fingerprint, ordinal=2))
            self.assertIsNone(validate_multikicker_commit(None, card, {}))
            for update in ({"count": True}, {"count": 0}, {"instance_id": "ab2"}):
                with self.subTest(update=update), self.assertRaises(ValueError):
                    validate_multikicker_commit(None, card, {MULTIKICKER_FIELD: {**fact, **update}})
            self.assertEqual(spec.payment_fact(3), fact)

    def test_ordinal_lookup_is_independent_of_price_equality(self):
        from quorune.compiled_kicker import KickerReceipt, KickerSource
        from quorune.replacement.immutable import immutable_fingerprint

        # Test the link decision independently of the native cost builder,
        # which deliberately rejects equal-price descriptors at admission.
        source = KickerSource("source", "source@1", "pair")
        fingerprint = immutable_fingerprint({"schema_version": 1, "prices": ["{G}", "{G}"]})
        first = KickerReceipt(source, "paired-kicker", fingerprint, (1,))
        second = replace(first, ordinals=(2,))
        both = replace(first, ordinals=(1, 2))
        link = dict(ability_id="paired-kicker", fingerprint=fingerprint, ordinal=2)
        self.assertFalse(first.linked_to(source, **link))
        self.assertTrue(second.linked_to(source, **link))
        self.assertTrue(both.linked_to(source, **link))
        self.assertEqual(2, both.count)
        self.assertFalse(first.linked_to(source, **{**link, "ordinal": True}))
        for malformed in ((), (0,), (True,), (1, 1), (2, 1), (3,)):
            with self.subTest(ordinals=malformed), self.assertRaises(ValueError):
                replace(first, ordinals=malformed)

    def test_intervening_recheck_binds_original_pair_before_matching_ordinal(self):
        from types import SimpleNamespace

        from quorune.paired_kicker import paired_kicker_spec, paired_kicker_stack_context
        from quorune.rules.paired_kicker_triggers import (
            PRICE_FIELD, paired_kicker_trigger_condition, recheck_source_paired_kicker,
        )

        source = SimpleNamespace(object_id="source", logical_object_id="source@1", oracle_id="original")
        host = SimpleNamespace(state=SimpleNamespace(cards={"source": source}))
        program = SimpleNamespace(oracle_id="original", event_condition=paired_kicker_trigger_condition("{R}"))
        spec = paired_kicker_spec("Kicker {U} and/or {R}")
        first, second, both = spec.cast_cost_options()
        context = dict(event="spell.cast", controller="B", object_id="source", logical_object_id="source@1", stack="S1", kicked=True)

        def recheck(option, prices):
            return recheck_source_paired_kicker(
                host, program, {**context, **paired_kicker_stack_context(option), PRICE_FIELD: prices},
                controller="B", source_object_id="source",
            )

        with mock.patch("quorune.compiled_kicker.printed_kicker_spec", return_value=spec):
            self.assertFalse(recheck(first, ["{U}"]))
            self.assertTrue(recheck(second, ["{R}"]))
            source.logical_object_id = "source@2"
            self.assertTrue(recheck(both, ["{U}", "{R}"]))
            with self.assertRaisesRegex(ValueError, "paired receipt"):
                recheck({}, [])
            with self.assertRaisesRegex(ValueError, "retained payment"):
                recheck(first, ["{R}"])
            foreign = paired_kicker_spec("Kicker {G} and/or {R}").cast_cost_options()[1]
            with self.assertRaisesRegex(ValueError, "stale"):
                recheck(foreign, ["{R}"])
            context["logical_object_id"] = "another@1"
            with self.assertRaisesRegex(ValueError, "incarnation"):
                recheck(second, ["{R}"])
            context["logical_object_id"] = "source@1"
            program.oracle_id = "granted"
            with self.assertRaisesRegex(ValueError, "printed source"):
                recheck(second, ["{R}"])

    def test_paired_kicker_fails_closed_and_detects_omission_of_combined_option(self):
        from _quorune_rules_native import paired_kicker_extra_costs
        from quorune.paired_kicker import paired_kicker_spec

        for text in (
            "Kicker {G} and/or {U/G}",
            "Kicker {G} and/or {1}{U} and/or {R}",
            "Kicker {0} and/or {G}",
            "Kicker {G} and/or {G}",
            "Kicker {X} and/or {G}",
        ):
            self.assertIsNone(paired_kicker_spec(text), text)

        def omit_both(left, right):
            return paired_kicker_extra_costs(left, right)[:2]

        with mock.patch("_quorune_rules_native.paired_kicker_extra_costs", omit_both):
            with self.assertRaisesRegex(AssertionError, "paired-kicker:3"):
                self.test_paired_kicker_options_and_cast_receipt_preserve_each_paid_piece()


class PairedKickedEntryContractTests(unittest.TestCase):
    VOLVERS = (
        (
            "Anavolver",
            "Kicker {1}{U} and/or {B}",
            'If this creature was kicked with its {1}{U} kicker, it enters with two +1/+1 counters on it and with flying.',
            'If this creature was kicked with its {B} kicker, it enters with a +1/+1 counter on it and with "Pay 3 life: Regenerate this creature."',
            ("{1}{U}", 2, "flying", None),
            ("{B}", 1, None, "pay_3_life_regenerate_self"),
        ),
        (
            "Cetavolver",
            "Kicker {1}{R} and/or {G}",
            "If this creature was kicked with its {1}{R} kicker, it enters with two +1/+1 counters on it and with first strike.",
            "If this creature was kicked with its {G} kicker, it enters with a +1/+1 counter on it and with trample.",
            ("{1}{R}", 2, "first strike", None),
            ("{G}", 1, "trample", None),
        ),
        (
            "Necravolver",
            "Kicker {1}{G} and/or {W}",
            "If this creature was kicked with its {1}{G} kicker, it enters with two +1/+1 counters on it and with trample.",
            'If this creature was kicked with its {W} kicker, it enters with a +1/+1 counter on it and with "Whenever this creature deals damage, you gain that much life."',
            ("{1}{G}", 2, "trample", None),
            ("{W}", 1, None, "damage_dealt_gain_that_much_life"),
        ),
        (
            "Degavolver",
            "Kicker {1}{B} and/or {R}",
            'If this creature was kicked with its {1}{B} kicker, it enters with two +1/+1 counters on it and with "Pay 3 life: Regenerate this creature."',
            "If this creature was kicked with its {R} kicker, it enters with a +1/+1 counter on it and with first strike.",
            ("{1}{B}", 2, None, "pay_3_life_regenerate_self"),
            ("{R}", 1, "first strike", None),
        ),
        (
            "Rakavolver",
            "Kicker {1}{W} and/or {U}",
            'If this creature was kicked with its {1}{W} kicker, it enters with two +1/+1 counters on it and with "Whenever this creature deals damage, you gain that much life."',
            "If this creature was kicked with its {U} kicker, it enters with a +1/+1 counter on it and with flying.",
            ("{1}{W}", 2, None, "damage_dealt_gain_that_much_life"),
            ("{U}", 1, "flying", None),
        ),
    )

    def test_all_volver_paired_kicked_entry_clauses_parse_and_match_paid_pieces(self):
        from quorune.paired_kicker import (
            PAIRED_KICKED_ENTRY_HANDLER,
            PairedKickedEntrySpec,
            PairedKickerPaid,
            compile_paired_kicked_entry,
            paired_kicked_entry_descriptor,
            paired_kicker_spec,
        )

        for name, kicker_line, line1, line2, expected1, expected2 in self.VOLVERS:
            with self.subTest(card=name):
                pair = paired_kicker_spec(kicker_line)
                self.assertIsNotNone(pair)
                assert pair is not None
                first_opt, second_opt, both_opt = pair.cast_cost_options()
                first_paid = PairedKickerPaid.from_option(first_opt)
                second_paid = PairedKickerPaid.from_option(second_opt)
                both_paid = PairedKickerPaid.from_option(both_opt)

                entry1 = compile_paired_kicked_entry(line1)
                entry2 = compile_paired_kicked_entry(line2)
                self.assertEqual(PairedKickedEntrySpec(*expected1), entry1)
                self.assertEqual(PairedKickedEntrySpec(*expected2), entry2)
                assert entry1 is not None and entry2 is not None

                for entry in (entry1, entry2):
                    self.assertEqual(entry, PairedKickedEntrySpec.from_dict(entry.to_dict()))
                    descriptor = paired_kicked_entry_descriptor(entry)
                    self.assertEqual(PAIRED_KICKED_ENTRY_HANDLER, descriptor["handler_id"])
                    self.assertEqual("zone.change", descriptor["event"])
                    self.assertEqual(entry.to_dict(), descriptor["entry"])

                # Exact piece-matching matrix: first only, second only, both.
                self.assertTrue(entry1.matches_paid(first_paid, expected_fingerprint=pair.fingerprint))
                self.assertFalse(entry1.matches_paid(second_paid, expected_fingerprint=pair.fingerprint))
                self.assertTrue(entry1.matches_paid(both_paid, expected_fingerprint=pair.fingerprint))

                self.assertFalse(entry2.matches_paid(first_paid, expected_fingerprint=pair.fingerprint))
                self.assertTrue(entry2.matches_paid(second_paid, expected_fingerprint=pair.fingerprint))
                self.assertTrue(entry2.matches_paid(both_paid, expected_fingerprint=pair.fingerprint))

                # Wrong pair fingerprint must fail closed even when price string matches.
                other_pair = paired_kicker_spec("Kicker {5} and/or {6}")
                assert other_pair is not None
                self.assertFalse(entry1.matches_paid(first_paid, expected_fingerprint=other_pair.fingerprint))

    def test_paired_kicked_entry_node_fails_closed_as_residual_until_hub_wiring(self):
        from quorune.compiler.ir_model import SourceSpan
        from quorune.compiler.kicker_nodes import fixed_kicked_entry_node
        from quorune.paired_kicker import PAIRED_KICKED_ENTRY_TEMPLATE

        line = (
            'If this creature was kicked with its {B} kicker, it enters with '
            'a +1/+1 counter on it and with "Pay 3 life: Regenerate this creature."'
        )
        residuals = []
        node = fixed_kicked_entry_node(
            node_id="n1",
            line=line,
            material_line=line,
            span=SourceSpan(line=3, start=0, end=len(line)),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        assert node is not None
        self.assertFalse(node.lowerable)
        self.assertFalse(node.exact)
        self.assertEqual(f"{PAIRED_KICKED_ENTRY_TEMPLATE}-residual", node.template_id)
        self.assertEqual("zone.change", node.event)
        self.assertEqual(1, len(node.residual_ids))
        self.assertIn("GrantAffectedObjectAbility replacement operation", residuals[0].blockers)

        kw_line = (
            "If this creature was kicked with its {1}{R} kicker, it enters with "
            "two +1/+1 counters on it and with first strike."
        )
        kw_residuals = []
        kw_node = fixed_kicked_entry_node(
            node_id="n2",
            line=kw_line,
            material_line=kw_line,
            span=SourceSpan(line=2, start=0, end=len(kw_line)),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            residuals=kw_residuals,
        )
        self.assertIsNotNone(kw_node)
        assert kw_node is not None
        self.assertFalse(kw_node.exact)
        self.assertNotIn("GrantAffectedObjectAbility replacement operation", kw_residuals[0].blockers)

    def test_paired_kicked_entry_rejects_malformed_and_open_clauses(self):
        from quorune.paired_kicker import PairedKickedEntrySpec, compile_paired_kicked_entry

        for bad_line in (
            'If this creature was kicked with its {B} kicker, it enters with a +1/+1 counter on it and with "Draw a card."',
            "If this creature was kicked with its {B} kicker, it enters with a +1/+1 counter on it and with banding.",
            "If this creature was kicked with its {0} kicker, it enters with a +1/+1 counter on it.",
            "If this creature was kicked with its {X} kicker, it enters with a +1/+1 counter on it.",
            "If this creature was kicked with its {U/B} kicker, it enters with a +1/+1 counter on it.",
            "If this creature was kicked with its {B} kicker, it enters with two +1/+1 counters on it and with flying",
            'If this creature was kicked with its {B} kicker, it enters with a +1/+1 counter on it and with "Pay 3 life: Regenerate this creature.".',
            "If this creature was kicked, it enters with two +1/+1 counters on it and with flying.",
        ):
            with self.subTest(bad_line=bad_line):
                self.assertIsNone(compile_paired_kicked_entry(bad_line))

        for kwargs in (
            {"price": "{B}", "counter_amount": 0},
            {"price": "{B}", "counter_amount": True},
            {"price": "{B}", "counter_amount": 1, "keyword": "flying", "granted_ability": "pay_3_life_regenerate_self"},
            {"price": "{B}", "counter_amount": 1, "keyword": "banding"},
            {"price": "{B}", "counter_amount": 1, "granted_ability": "open_ability"},
            {"price": "{0}", "counter_amount": 1},
            {"price": "{B}", "counter_amount": 1, "schema_version": 2},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                PairedKickedEntrySpec(**kwargs)

        valid = PairedKickedEntrySpec("{1}{U}", 2, keyword="flying").to_dict()
        with self.assertRaises(ValueError):
            PairedKickedEntrySpec.from_dict({**valid, "extra": True})
        missing = dict(valid)
        missing.pop("granted_ability")
        with self.assertRaises(ValueError):
            PairedKickedEntrySpec.from_dict(missing)


if __name__ == "__main__":
    unittest.main()
