from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import copy
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune import CommanderSession
from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.compiler.reanimation_templates import (
    FIXED_TARGET_REANIMATION_CAPABILITY,
    FIXED_TARGET_REANIMATION_MECHANIC,
    fixed_target_reanimation_effect_template,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.reanimation_capability_shapes import (
    fixed_target_reanimation_node_capabilities,
)
from quorune.semantics import SemanticProgram,SemanticRegistry
from quorune.targets import TargetGroup
from scripts.build_test_database import build_fixture_database


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "fixed-target-reanimation-cards.json"


def trusted_registry(value: dict | None = None) -> CapabilityRegistry:
    registry = CapabilityRegistry(
        value or read_capability_registry_document(REGISTRY_PATH)
    )
    registry.mark_evidence_verified("0" * 64)
    return registry


def card_record(
    text: str,
    *,
    type_line: str = "Sorcery",
    name: str = "Fixed Reanimation Fixture",
) -> CardRecord:
    return CardRecord(
        oracle_id="00000000-0000-4000-8000-000000000395",
        name=name,
        mana_cost="{2}{B}",
        mana_value=3.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        colors=("B",),
        color_identity=("B",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class FixedTargetReanimationCompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry_value = read_capability_registry_document(REGISTRY_PATH)
        self.capabilities = trusted_registry(self.registry_value)

    def compile(self, text: str, *, type_line: str = "Sorcery", capabilities=None):
        return compile_oracle_card(
            card_record(text, type_line=type_line),
            capability_registry=capabilities or self.capabilities,
            capability_profile="commander_review",
        )

    @staticmethod
    def reanimation_nodes(ir):
        return [
            node
            for face in ir.faces
            for node in face.nodes
            if FIXED_TARGET_REANIMATION_MECHANIC in node.mechanics
        ]

    def test_two_creature_subtypes_keep_one_typed_graveyard_target(self):
        text = "When you cast this spell, you may return target Angel or Human creature card from your graveyard to the battlefield."
        ir = self.compile(text, type_line="Creature — Angel")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual("spell.cast", trigger.event)
        self.assertEqual({"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
                          "types_any": ["creature"], "subtypes_any": ["angel", "human"], "count": 1},
                         trigger.target_schema)
        for unowned in ("Angel and Human", "Angel or Angel", "Angel or NonexistentSubtype"):
            with self.subTest(unowned=unowned):
                ir = self.compile(text.replace("Angel or Human", unowned), type_line="Creature — Angel")
                self.assertTrue(ir.material_residuals)

    def test_fixed_target_reanimation_compiles_across_spell_trigger_activation_and_modal_contexts(self):
        cases = (
            (
                "Return target creature card from your graveyard to the battlefield.",
                "Sorcery",
            ),
            (
                "When this creature enters, return target artifact card from your graveyard to the battlefield.",
                "Creature — Cleric",
            ),
            (
                "{3}{B}, {T}: Put target creature card from a graveyard onto the battlefield under your control.",
                "Creature — Warlock",
            ),
            (
                "Choose one —\n• Return target creature card from your graveyard to the battlefield.\n• Draw a card.",
                "Sorcery",
            ),
        )
        for text, type_line in cases:
            with self.subTest(text=text):
                compiled = self.compile(text, type_line=type_line)
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                nodes = self.reanimation_nodes(compiled)
                self.assertTrue(nodes)
                self.assertTrue(all(node.exact for node in nodes))
                self.assertTrue(
                    all(
                        FIXED_TARGET_REANIMATION_CAPABILITY
                        in node.capability_dependencies
                        or "fixed-nonrepeating-modal" in node.mechanics
                        for node in nodes
                    )
                )

    def test_source_power_reanimation_requires_a_closed_source_target_and_event(self):
        from types import SimpleNamespace
        from quorune.compiler.reanimation_templates import RELATIVE_TARGET_REANIMATION_MECHANIC
        from quorune.relative_power_target import MANA_VALUE_LE_POWER, MANA_VALUE_POWER_CAPABILITY
        from quorune.rules.reanimation_capability_shapes import source_power_reanimation_runtime_dependencies

        text = ("When this creature dies, return another target non-Bear creature card with mana value less "
                "than or equal to this creature's power from your graveyard to the battlefield.")
        ir = self.compile(text, type_line="Creature — Bear")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = self.reanimation_nodes(ir)
        self.assertIn(RELATIVE_TARGET_REANIMATION_MECHANIC, node.mechanics)
        self.assertIn(MANA_VALUE_POWER_CAPABILITY, node.capability_dependencies)
        self.assertEqual(MANA_VALUE_LE_POWER, node.target_schema["predicate"])
        self.assertTrue(node.target_schema["another"])
        self.assertEqual(["bear"], node.target_schema["subtypes_none"])
        program = SimpleNamespace(
            event="creature.dies.self", active_zone="battlefield", event_condition=None,
            coverage=node.mechanics, effects=node.effects, target_schema=node.target_schema,
        )
        self.assertIn(MANA_VALUE_POWER_CAPABILITY, source_power_reanimation_runtime_dependencies(program))
        for changed in (
            {**node.target_schema, "another": False},
            {**node.target_schema, "count": True},
            {**node.target_schema, "owner_relation": "any"},
            {**node.target_schema, "predicate": "unknown"},
        ):
            with self.assertRaises(ValueError):
                source_power_reanimation_runtime_dependencies(SimpleNamespace(**{**vars(program), "target_schema": changed}))
        with self.assertRaises(ValueError):
            source_power_reanimation_runtime_dependencies(SimpleNamespace(**{**vars(program), "event": "resolve"}))
        foreign = self.compile(text.replace("this creature's power", "another creature's power"), type_line="Creature — Bear")
        self.assertNotEqual("exact", foreign.status)
        values = deepcopy(self.registry_value)
        dependency = next(row for row in values["capabilities"] if row["id"] == MANA_VALUE_POWER_CAPABILITY)
        dependency.update(status="blocked", blockers=["source power authority withdrawn"])
        blocked = self.compile(text, type_line="Creature — Bear", capabilities=trusted_registry(values))
        self.assertNotEqual("exact", blocked.status)
        with patch("quorune.compiler.reanimation_templates.relative_target_reanimation_template", return_value=None):
            self.assertNotEqual("exact", self.compile(text, type_line="Creature — Bear").status)

    def test_reanimation_target_domains_controller_and_tapped_state_are_typed(self):
        cases = (
            (
                "Return target legendary creature card from your graveyard to the battlefield.",
                "you",
                False,
                "$controller",
            ),
            (
                "Return target Zombie creature card with mana value 3 or less from an opponent's graveyard to the battlefield tapped under its owner's control.",
                "opponent",
                True,
                "$target.owner.0",
            ),
            (
                "Put up to one target artifact or creature card from any graveyard onto the battlefield under your control.",
                "any",
                False,
                "$controller",
            ),
        )
        for text, owner_relation, tapped, controller in cases:
            with self.subTest(text=text):
                template = fixed_target_reanimation_effect_template(text)
                self.assertIsNotNone(template)
                assert template is not None
                template_id, effects, schema, mechanics = template.compiled()
                self.assertIn("reanimate", template_id)
                self.assertEqual(owner_relation, schema["owner_relation"])
                self.assertEqual(tapped, effects[0]["tapped"])
                self.assertEqual(controller, effects[0]["controller"])
                self.assertEqual(
                    (FIXED_TARGET_REANIMATION_CAPABILITY,),
                    fixed_target_reanimation_node_capabilities(
                        effects=effects,
                        target_schema=schema,
                        mechanic_ids=mechanics,
                    ),
                )

    def test_reanimation_closed_type_and_power_qualities_are_typed(self):
        cases = (
            (
                "Return target creature card with power 2 or less from a graveyard to the battlefield.",
                "numeric_characteristic",
            ),
            (
                "Return target creature or Vehicle card from your graveyard to the battlefield.",
                "characteristic_forms_any",
            ),
            (
                "Return target Cave card from your graveyard to the battlefield.",
                "subtypes_any",
            ),
        )
        for text, expected_field in cases:
            with self.subTest(text=text):
                template = fixed_target_reanimation_effect_template(text)
                self.assertIsNotNone(template)
                assert template is not None
                _template_id, effects, schema, mechanics = template.compiled()
                self.assertIn(expected_field, schema)
                self.assertEqual(
                    (FIXED_TARGET_REANIMATION_CAPABILITY,),
                    fixed_target_reanimation_node_capabilities(
                        effects=effects,
                        target_schema=schema,
                        mechanic_ids=mechanics,
                    ),
                )

        numeric_schema = {
            "category": "card",
            "count": 1,
            "types_any": ["creature"],
            "numeric_characteristic": {
                "characteristic": "power",
                "comparison": "at_most",
                "value": 2,
            },
        }
        with self.assertRaisesRegex(ValueError, "hidden/nonpublic zones"):
            TargetGroup.from_mapping(
                {
                    "zone": "hand",
                    **numeric_schema,
                }
            )
        with self.assertRaisesRegex(ValueError, "public permanent or graveyard card"):
            TargetGroup.from_mapping(
                {
                    "zone": "exile",
                    **numeric_schema,
                }
            )

    def test_reanimation_unsupported_and_malformed_shapes_fail_closed(self):
        from quorune.rules.capabilities import load_default_capability_registry
        promoted='Return target creature card from your graveyard to the battlefield with a finality counter on it.'
        self.assertIsNone(fixed_target_reanimation_effect_template(promoted))
        self.assertEqual('exact',compile_oracle_card(card_record(promoted),
            capability_registry=load_default_capability_registry()).status)
        unsupported = (
            "Return a creature card from your graveyard to the battlefield.",
            "Return all Aura cards from your graveyard to the battlefield.",
            "Return target instant card from your graveyard to the battlefield.",
            "Return target creature card with mana value X or less from your graveyard to the battlefield.",
            "Return target creature card from your graveyard to the battlefield with a shield counter on it.",
            "Return target creature card from your graveyard to the battlefield. It gains haste.",
            "Put target creature card from a graveyard onto the battlefield.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                self.assertIsNone(fixed_target_reanimation_effect_template(text))
                self.assertNotEqual("exact", self.compile(text).status)

    def test_reanimation_capability_shape_and_dependency_mutations_fail_closed(self):
        template = fixed_target_reanimation_effect_template(
            "Return target creature card from your graveyard to the battlefield."
        )
        assert template is not None
        _template_id, effects, schema, mechanics = template.compiled()
        mutations = (
            ({**effects[0], "op": "move"}, schema),
            ({**effects[0], "card": "$source"}, schema),
            ({**effects[0], "controller": "A"}, schema),
            ({**effects[0], "tapped": 1}, schema),
            (effects[0], {**schema, "zones": ["hand"]}),
            (effects[0], {**schema, "types_any": ["instant"]}),
        )
        for effect, target_schema in mutations:
            with self.subTest(effect=effect, target_schema=target_schema):
                self.assertEqual(
                    (),
                    fixed_target_reanimation_node_capabilities(
                        effects=(effect,),
                        target_schema=target_schema,
                        mechanic_ids=mechanics,
                    ),
                )

        for dependency_id in (
            "attachment.aura.typed_restriction",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
        ):
            registry_value = deepcopy(self.registry_value)
            dependency = next(
                row
                for row in registry_value["capabilities"]
                if row["id"] == dependency_id
            )
            dependency["status"] = "blocked"
            compiled = self.compile(
                "Return target creature card from your graveyard to the battlefield.",
                capabilities=trusted_registry(registry_value),
            )
            self.assertNotEqual("exact", compiled.status)


class _RuntimeBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "fixed-target-reanimation.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                FIXTURE_PATH,
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, spell: str):
        mishra = copy.deepcopy(self.mishra)
        next(entry for entry in mishra.entries if entry.board == "mainboard").name = spell
        session = make_session(
            self.db,
            mishra,
            copy.deepcopy(self.zimone),
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def card(engine, seat: str, *, name: str | None = None, creature=None, exclude=()):
        excluded = set(exclude)
        for card in engine.state.cards.values():
            if (
                card.owner != seat
                or card.object_id in excluded
                or card.zone == "command"
                or not card.is_card_object
                or (name is not None and card.printed_name != name)
            ):
                continue
            if creature is not None:
                types = engine._type_parts(
                    str(engine._effective_card_data(card).get("type_line") or "")
                )[0]
                if ("creature" in types) is not creature:
                    continue
            return card
        raise AssertionError("No matching fixture card")

    def promote(self, engine, *names: str):
        records = tuple(self.db.lookup(name) for name in names)
        for record in records:
            for program in engine.semantics.programs_for_oracle(record.oracle_id):
                engine.semantics.remove(program.key)
        return register_generated_programs(
            self.db,
            engine.semantics,
            records,
            trust_level="trusted",
            capability_registry=trusted_registry(),
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )

    def ready_spell(self, session, name: str, mana: dict[str, int]):
        engine = session.engine
        source = self.card(engine, "A", name=name)
        engine.move_card(source.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool.update(mana)
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        hints = engine._priority_action_hints("A")
        action = next(
            row for row in hints["actions"] if row.get("card") == source.ref
        )
        engine._issue_priority("A", hints)
        return source, action

    def cast(self, session, action, target_ref: str, payment: dict[str, int]):
        result = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target_ref],
                "pay": "manual",
                "payment": payment,
            },
        )
        self.assertTrue(result.ok, result.summary)

    def resolve_until_nonpriority(self, session):
        for _ in range(64):
            decision = session.state.pending_decision
            if decision is not None and decision.kind != "priority":
                return decision
            if not session.state.stack:
                return None
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Resolution did not reach a stable choice")

    def resolve_all(self, session):
        for _ in range(96):
            decision = session.state.pending_decision
            if decision is not None and decision.kind == "arbiter.resolve":
                item = session.state.stack[-1]
                program = session.engine.semantics.get(item.semantic_key)
                assert program is not None
                result = session.act(
                    "arbiter",
                    {"action_id": "resolve", "effects": program.effects},
                )
                self.assertTrue(result.ok, result.summary)
                continue
            if decision is not None and decision.kind != "priority":
                return decision
            if not session.state.stack:
                return None
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Resolution did not stabilize")

    def assert_replays(self, session, label: str):
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / label
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected, replay["final_state_hash"])


class FixedTargetReanimationRuntimeTests(_RuntimeBase):
    def test_reanimation_activation_uses_offered_target_and_tap_cost(self):
        session = self.session(39600, spell="Reanimation Adept")
        engine = session.engine
        self.promote(engine, "Reanimation Adept")
        source = self.card(engine, "A", name="Reanimation Adept")
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.object_id != source.object_id
            and card.zone != "command"
            and card.is_card_object
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
            and float(engine._effective_card_data(card).get("mana_value") or 0)
            <= 3
        )
        engine.move_card(target.object_id, "graveyard", log=False)
        engine.state.players["A"].mana_pool.update({"C": 3, "B": 1})
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        hints = engine._priority_action_hints("A")
        action = next(
            row
            for row in hints["actions"]
            if row.get("source") == source.ref
            and str(row.get("id") or "").startswith("activate:")
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        engine._issue_priority("A", hints)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 3, "B": 1},
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(source.tapped)
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual("battlefield", target.zone)
        self.assertTrue(target.tapped)
        self.assert_replays(session, "fixed-target-reanimation-activation")

    def test_reanimation_controller_tapped_and_characteristic_variants_resolve(self):
        for seed, spell, mana, expected_controller, tapped in (
            (39601, "Public Reanimate", {"C": 3, "B": 1}, "A", False),
            (39602, "Owner Tapped Reanimate", {"C": 4, "B": 1}, "B", True),
        ):
            with self.subTest(spell=spell):
                session = self.session(seed, spell=spell)
                engine = session.engine
                self.promote(engine, spell)
                target = self.card(engine, "B", creature=True)
                engine.move_card(target.object_id, "graveyard", log=False)
                source, action = self.ready_spell(session, spell, mana)
                self.assertIn(target.ref, action["target_schema"]["legal_refs"])
                self.cast(session, action, target.ref, mana)
                self.assertIsNone(self.resolve_all(session))
                self.assertEqual("battlefield", target.zone)
                self.assertEqual(expected_controller, target.controller)
                self.assertEqual(tapped, target.tapped)
                self.assertEqual("graveyard", source.zone)

    def test_reanimation_target_revalidates_and_rolls_back(self):
        session = self.session(39603, spell="Fixed Reanimate")
        engine = session.engine
        self.promote(engine, "Fixed Reanimate")
        target = self.card(engine, "A", creature=True)
        engine.move_card(target.object_id, "graveyard", log=False)
        malformed_before = authoritative_state_hash(engine.state)
        malformed_effects = (
            {
                "op": "reanimate",
                "card": target.ref,
                "controller": "A",
                "tapped": 1,
            },
            {
                "op": "reanimate",
                "card": target.ref,
                "controller": "A",
                "_replacement_selections": {},
            },
            {
                "op": "reanimate",
                "card": "",
                "controller": "A",
            },
        )
        for malformed in malformed_effects:
            with self.subTest(malformed=malformed):
                with self.assertRaisesRegex(GameRuleError, "Reanimation"):
                    engine.apply_effect(malformed, actor="A")
                self.assertEqual(
                    malformed_before,
                    authoritative_state_hash(engine.state),
                )
        source, action = self.ready_spell(
            session, "Fixed Reanimate", {"C": 2, "B": 1}
        )
        self.cast(session, action, target.ref, {"C": 2, "B": 1})
        engine.move_card(target.object_id, "exile", log=False)
        engine.move_card(target.object_id, "graveyard", log=False)
        before_logical_id = target.logical_object_id
        before_zone_change_counter = target.zone_change_counter
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual("graveyard", target.zone)
        self.assertEqual(before_logical_id, target.logical_object_id)
        self.assertEqual(before_zone_change_counter, target.zone_change_counter)
        self.assertEqual("graveyard", source.zone)

    def test_reanimation_current_graveyard_characteristics_and_source_control_compose(self):
        session = self.session(39604, spell="Public Reanimate")
        engine = session.engine
        self.promote(engine, "Public Reanimate")
        target = self.card(engine, "B", creature=False)
        engine.move_card(target.object_id, "graveyard", log=False)
        target.annotations["copy_overrides"] = {"type_line": "Creature — Zombie"}
        _source, action = self.ready_spell(
            session, "Public Reanimate", {"C": 3, "B": 1}
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.cast(session, action, target.ref, {"C": 3, "B": 1})
        target.annotations.pop("copy_overrides", None)
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual("graveyard", target.zone)

        power_session = self.session(396041, spell="Power Reanimate")
        power_engine = power_session.engine
        self.promote(power_engine, "Power Reanimate")
        low_power = self.card(power_engine, "B", creature=True)
        high_power = self.card(
            power_engine,
            "B",
            creature=True,
            exclude=(low_power.object_id,),
        )
        power_engine.move_card(low_power.object_id, "graveyard", log=False)
        power_engine.move_card(high_power.object_id, "graveyard", log=False)
        low_power.annotations["continuous_power"] = 2
        high_power.annotations["continuous_power"] = 3
        _power_source, power_action = self.ready_spell(
            power_session,
            "Power Reanimate",
            {"C": 3, "B": 1},
        )
        self.assertIn(low_power.ref, power_action["target_schema"]["legal_refs"])
        self.assertNotIn(
            high_power.ref,
            power_action["target_schema"]["legal_refs"],
        )
        self.cast(
            power_session,
            power_action,
            low_power.ref,
            {"C": 3, "B": 1},
        )
        low_power.annotations["continuous_power"] = 3
        self.assertIsNone(self.resolve_all(power_session))
        self.assertEqual("graveyard", low_power.zone)

    def test_reanimation_destination_replacement_and_aura_entry_choices_resume_once(self):
        session = self.session(39605, spell="Public Reanimate")
        engine = session.engine
        self.promote(engine, "Public Reanimate")
        target = self.card(engine, "B", creature=True)
        engine.move_card(target.object_id, "graveyard", log=False)
        replacement_source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.zone != "command"
            and card.printed_name != "Public Reanimate"
        )
        engine.move_card(
            replacement_source.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.semantics.put(
            SemanticProgram(
                key="test:reanimation-replacement",
                label="Replace reanimation destination",
                oracle_id=replacement_source.oracle_id,
                ability_id="static:front:reanimation-replacement",
                active_zone="battlefield",
                event="zone.change",
                trust_level="provisional",
                handlers=[
                    {
                        "handler_id": "replacement.zone.destination.v1",
                        "schema_version": 1,
                        "event": "zone.change",
                        "condition": {
                            "destination": "battlefield",
                            "object_kind": "card",
                            "owner_relation": "opponent",
                        },
                        "destination": "exile",
                        "counters": {},
                    }
                ],
            )
        )
        spell, action = self.ready_spell(
            session, "Public Reanimate", {"C": 3, "B": 1}
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.cast(session, action, target.ref, {"C": 3, "B": 1})
        with patch.object(
            type(engine), "semantic_program_is_current_trusted", return_value=True
        ):
            self.assertIsNone(self.resolve_all(session))
        self.assertEqual("exile", target.zone)
        self.assertEqual("graveyard", spell.zone)
        self.assertEqual(
            1,
            sum(
                event.code == "replacement.apply"
                for event in engine.state.events
            ),
        )
        aura_session = self.session(396051, spell="Owner Tapped Reanimate")
        aura_engine = aura_session.engine
        self.promote(
            aura_engine,
            "Owner Tapped Reanimate",
            "Reanimation Aura",
        )
        recipient = self.card(aura_engine, "B", creature=True)
        aura_engine.move_card(
            recipient.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        aura_record = self.db.lookup("Reanimation Aura")
        aura = CardInstance(
            object_id="fixture:reanimation-aura",
            ref="B-REANIMATION-AURA",
            oracle_id=aura_record.oracle_id,
            printed_name=aura_record.name,
            owner="B",
            controller="B",
            zone="graveyard",
            zone_timestamp=aura_engine.state.timestamp_sequence + 1,
            known_to=list(aura_engine.seats),
            revealed_to=list(aura_engine.seats),
        )
        aura_engine.state.cards[aura.object_id] = aura
        aura_engine.state.players["B"].zones["graveyard"].append(aura.object_id)
        aura_spell, aura_action = self.ready_spell(
            aura_session,
            "Owner Tapped Reanimate",
            {"C": 4, "B": 1},
        )
        aura_session.initial_checkpoint = checkpoint_envelope(aura_engine.state)
        aura_session.commands.clear()
        aura_session.decisions.clear()
        self.cast(
            aura_session,
            aura_action,
            aura.ref,
            {"C": 4, "B": 1},
        )
        decision = self.resolve_until_nonpriority(aura_session)
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual("aura.entry", decision.kind)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "reanimation-aura-entry"
            aura_session.save(record_dir)
            loaded = CommanderSession.load(self.db, record_dir)
            packet = loaded.packet("pilot:B", full=True)
            legal_refs = packet["decision"]["ctx"]["target_schema"]["legal_refs"]
            self.assertIn(recipient.ref, legal_refs)
            result = loaded.act(
                "pilot:B",
                {"action_id": "choose", "aura_target": recipient.ref},
            )
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve_all(loaded))
            loaded_aura = loaded.state.cards[aura.object_id]
            self.assertEqual("battlefield", loaded_aura.zone)
            self.assertEqual("B", loaded_aura.controller)
            self.assertTrue(loaded_aura.tapped)
            self.assertEqual(recipient.object_id, loaded_aura.attached_to)
            self.assertEqual("graveyard", loaded.state.cards[aura_spell.object_id].zone)
            loaded.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_reanimation_four_player_projection_and_apnap_are_stable(self):
        session = self.session(39606, spell="Public Reanimate")
        engine = session.engine
        self.promote(engine, "Public Reanimate")
        target = self.card(engine, "B", creature=True)
        engine.move_card(target.object_id, "graveyard", log=False)
        _source, action = self.ready_spell(
            session, "Public Reanimate", {"C": 3, "B": 1}
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.cast(session, action, target.ref, {"C": 3, "B": 1})
        self.assertIsNone(self.resolve_all(session))
        for seat in engine.seats:
            rendered = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertIn(target.ref, rendered)
            self.assertNotIn(target.object_id, rendered)
            self.assertNotIn(target.logical_object_id, rendered)
        self.assert_replays(session, "fixed-target-reanimation-four-player")


class FixedTargetReanimationSetCompilerTests(unittest.TestCase):
    def test_fixed_plural_reanimation_lifts_the_scalar_predicate_and_requires_all_owners(self):
        from dataclasses import replace
        from test_qualified_zone_event_queries import query_record
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.compiler.fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
        source=replace(query_record('Return up to three target creature cards with mana value 1 or less from your graveyard to the battlefield.'),
            type_line='Sorcery',power=None,toughness=None)
        registry=load_default_capability_registry()
        ir=compile_oracle_card(source,capability_registry=registry,capability_profile='commander_review')
        self.assertEqual('exact',ir.status)
        node=ir.faces[0].nodes[0]
        self.assertEqual({'op':'reanimate_targets','cards':'$targets','maximum_targets':3,'schema_version':1,
            'battlefield_controller':'actor','battlefield_tapped':False},dict(node.effects[0]))
        self.assertEqual(3,node.target_schema['up_to'])
        self.assertEqual(1,node.target_schema['mana_value_max'])
        raw=read_capability_registry_document(REGISTRY_PATH)
        for dependency in ('zone.reanimate.fixed_target_set','zone.reanimate.fixed_target',
                           'resolution.effect.fixed_homogeneous_target_set','zone.change.destination_replacement'):
            changed=deepcopy(raw);row=next(row for row in changed['capabilities'] if row['id']==dependency)
            row['status']='blocked';row['blockers']=['Withdrawn target-set owner']
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=CapabilityRegistry(changed),
                capability_profile='commander_review').status)
        with patch('quorune.compiler.resolution_effect_templates.fixed_homogeneous_target_set_effect_template',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(source,capability_registry=registry,
                capability_profile='commander_review').status)
        for text in ('Return up to three target creature cards with total mana value 3 or less from your graveyard to the battlefield.',
                     'Return up to three target creature cards with different names from your graveyard to the battlefield.',
                     'Return up to X target creature cards from your graveyard to the battlefield.'):
            self.assertIsNone(fixed_homogeneous_target_set_effect_template(text))

    def test_simultaneous_move_intent_has_typed_entry_policy_and_preserves_ordinary_defaults(self):
        from dataclasses import FrozenInstanceError
        from quorune.public_zone_moves import PublicBattlefieldController
        from quorune.semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
        ordinary=MoveObjectsSimultaneouslyIntent('A',('ONE',),('graveyard',),'hand','Ordinary return')
        self.assertIsNone(ordinary.battlefield_controller)
        self.assertFalse(ordinary.battlefield_tapped)
        returning=MoveObjectsSimultaneouslyIntent('A',('ONE','TWO'),('graveyard',),'battlefield','Batch return',
            battlefield_controller=PublicBattlefieldController.ACTOR,battlefield_tapped=True)
        self.assertEqual(('ONE','TWO'),returning.object_refs)
        with self.assertRaises(FrozenInstanceError):returning.battlefield_tapped=False
        for changes in ({'battlefield_controller':'actor'},
                        {'battlefield_controller':PublicBattlefieldController.ACTOR,'destination':'hand'},
                        {'battlefield_tapped':1},{'battlefield_controller':None,'battlefield_tapped':True}):
            values={'actor':'A','object_refs':('ONE',),'expected_zones':('graveyard',),'destination':'battlefield',
                'reason':'Batch return','battlefield_controller':PublicBattlefieldController.OWNER,'battlefield_tapped':False}
            with self.assertRaises(ValueError):MoveObjectsSimultaneouslyIntent(**{**values,**changes})

    def test_batch_handler_validates_empty_and_nonempty_instructions_and_retains_scalar_payloads(self):
        from types import SimpleNamespace
        from quorune.semantic_runtime.fixed_target_set_handlers import ReanimateFixedTargetSetHandler
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.public_zone_moves import PublicBattlefieldController
        from quorune.compiler.fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
        context=SimpleNamespace(actor='A',default_reason='Return fixture',
            query=SimpleNamespace(require_known_seat=lambda actor:self.assertEqual('A',actor)))
        handler=ReanimateFixedTargetSetHandler()
        effect={'op':'reanimate_targets','cards':['ONE','TWO'],'maximum_targets':3,'schema_version':1,
            'battlefield_controller':'owner','battlefield_tapped':True}
        intent=handler.lower(effect,context).intents[0]
        self.assertEqual(('ONE','TWO'),intent.object_refs)
        self.assertEqual(PublicBattlefieldController.OWNER,intent.battlefield_controller)
        self.assertTrue(intent.battlefield_tapped)
        self.assertEqual((),handler.lower({**effect,'cards':[]},context).intents)
        for changes in ({'schema_version':True},{'battlefield_tapped':1},{'battlefield_controller':'you'},
                        {'cards':['ONE','ONE']},{'cards':[],'maximum_targets':0},
                        {'cards':[],'announced_target_count':True},{'cards':[],'unknown':True}):
            with self.assertRaises(SemanticNodeError):handler.lower({**effect,**changes},context)
        scalar=fixed_target_reanimation_effect_template('Return up to one target creature card from your graveyard to the battlefield.')
        self.assertEqual(({'op':'reanimate','card':'$target.0','controller':'$controller','tapped':False},),scalar.compiled()[1])
        self.assertIsNone(fixed_homogeneous_target_set_effect_template('Return up to one target creature card from your graveyard to the battlefield.'))
        for text,controller,tapped in (
                ('Return two target creature cards from your graveyard to the battlefield.','actor',False),
                ("Put up to two target creature cards from a single graveyard onto the battlefield tapped under their owners' control.",'owner',True)):
            template=fixed_homogeneous_target_set_effect_template(text)
            self.assertIsNotNone(template)
            self.assertEqual((controller,tapped),(template.effects[0]['battlefield_controller'],template.effects[0]['battlefield_tapped']))

    def test_entry_policy_reaches_the_shared_zone_owner_without_inference(self):
        from types import SimpleNamespace
        from quorune.public_zone_moves import PublicBattlefieldController
        from quorune.semantic_choices.intent_host import SemanticChoiceIntentHostMixin
        from quorune.semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
        cards={ref:SimpleNamespace(ref=ref,object_id='object:'+ref,owner=owner,zone='graveyard')
            for ref,owner in (('ONE','B'),('TWO','C'))}
        calls=[]
        host=SimpleNamespace(_resolve_object=lambda actor,ref,**kwargs:cards[ref],
            _require_seat=lambda actor,**kwargs:self.assertEqual('A',actor),
            _move_cards_simultaneously=lambda changes,**kwargs:calls.append((changes,kwargs)))
        for policy in PublicBattlefieldController:
            intent=MoveObjectsSimultaneouslyIntent('A',('ONE','TWO'),('graveyard',),'battlefield','Batch return',
                battlefield_controller=policy,battlefield_tapped=True)
            self.assertEqual(('ONE','TWO'),SemanticChoiceIntentHostMixin.move_objects_simultaneously_intent(host,intent))
            changes,arguments=calls[-1]
            self.assertEqual([('object:ONE','battlefield'),('object:TWO','battlefield')],changes)
            self.assertEqual({'object:ONE':'B' if policy is PublicBattlefieldController.OWNER else 'A',
                'object:TWO':'C' if policy is PublicBattlefieldController.OWNER else 'A'},arguments['destination_controllers'])
            self.assertTrue(arguments['tapped'])
            self.assertEqual({'object:ONE':'A','object:TWO':'A'},arguments['putting_players'])
        ordinary=MoveObjectsSimultaneouslyIntent('A',('ONE',),('graveyard',),'hand','Ordinary return')
        SemanticChoiceIntentHostMixin.move_objects_simultaneously_intent(host,ordinary)
        self.assertNotIn('destination_controllers',calls[-1][1]);self.assertNotIn('tapped',calls[-1][1])


class FixedTargetReanimationSetNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition,DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'plural-reanimation.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/plural-reanimation-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Plural reanimation',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temp.cleanup()

    def closed(self,card):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        program=compile_best_available_card_program(self.db,self.db.by_oracle_id(card.oracle_id),
            semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding['blockers'])

    def test_original_restoration_revalidates_before_entry_counters_and_partial_set_return(self):
        from inherited_composition_fixture import InheritedNativeFixture as F
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        for mode in ('mode_1', 'mode_2'):
            for respond in (False, True):
                with self.subTest(mode=mode, response=respond):
                    session = H.session(self, 959130 + 2 * int(mode == 'mode_2') + int(respond))
                    engine = session.engine
                    spell = H.add(self, engine, 'Graceful Restoration', zone='hand')
                    first = H.add(self, engine, 'Memnite', zone='graveyard', ref='restore-first')
                    second = H.add(self, engine, 'Ornithopter', zone='graveyard', ref='restore-second')
                    enemy = H.add(self, engine, 'Memnite', seat='B', zone='graveyard', ref='restore-enemy')
                    large = H.add(self, engine, 'Reveillark', zone='graveyard', ref='restore-large')
                    response = H.add(self, engine, 'Cremate', seat='B', zone='hand', ref='restore-response')
                    private = H.add(self, engine, 'Murder', seat='C', zone='hand', ref='restore-private')
                    for card in (spell, first, second, enemy, large, response):
                        self.closed(card)
                    engine.state.players['B'].mana_pool['B'] = 1
                    before_draws = len(engine.state.players['B'].draw_history)
                    drawn_id = engine.state.players['B'].zones['library'][-1]
                    action = H.ready(self, session, spell, {'C': 3, 'W': 1, 'B': 1})
                    schema = action['target_schema']['mode_schemas'][mode]
                    legal = schema['groups'][0]['legal_refs']
                    self.assertIn(first.ref, legal)
                    self.assertNotIn(enemy.ref, legal)
                    if mode == 'mode_2':
                        self.assertIn(second.ref, legal)
                        self.assertNotIn(large.ref, legal)
                    else:
                        self.assertIn(large.ref, legal)
                    H.checkpoint(self, session)
                    command = {
                        'action_id': action['id'], 'modes': [mode],
                        'targets': [first.ref, second.ref] if mode == 'mode_2' else [first.ref],
                        'pay': 'auto',
                    }
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act('pilot:B', command).ok)
                    self.assertFalse(session.act('pilot:A', {**command, 'targets': [enemy.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    accepted = session.act('pilot:A', command)
                    self.assertTrue(accepted.ok, accepted.summary)
                    if respond:
                        for _ in range(4):
                            if session.state.priority_player == 'B':
                                break
                            self.assertEqual('priority', session.state.pending_decision.kind)
                            result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
                            self.assertTrue(result.ok, result.summary)
                        self.assertEqual('B', session.state.priority_player)
                        actions = session.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions']
                        exile = next(row for row in actions if row['id'] == 'cast:' + response.ref)
                        self.assertIn(first.ref, exile['target_schema']['legal_refs'])
                        accepted = session.act('pilot:B', {
                            'action_id': exile['id'], 'targets': [first.ref], 'pay': 'auto',
                        })
                        self.assertTrue(accepted.ok, accepted.summary)
                        F.resolve_top(self, session)
                        self.assertEqual('exile', session.state.cards[first.object_id].zone)
                        self.assertEqual('graveyard', session.state.cards[second.object_id].zone)
                        self.assertEqual('stack', session.state.cards[spell.object_id].zone)
                    session = H.replay(self, session, load=True)
                    self.assertIsNone(H.resolve(self, session))
                    self.assertEqual('exile' if respond else 'battlefield', session.state.cards[first.object_id].zone)
                    self.assertEqual('battlefield' if mode == 'mode_2' else 'graveyard', session.state.cards[second.object_id].zone)
                    self.assertEqual(int(mode == 'mode_1' and not respond),
                        session.state.cards[first.object_id].counters.get('+1/+1', 0))
                    self.assertEqual(0, session.state.cards[second.object_id].counters.get('+1/+1', 0))
                    self.assertEqual('graveyard', session.state.cards[spell.object_id].zone)
                    self.assertEqual('graveyard', session.state.cards[enemy.object_id].zone)
                    self.assertEqual('graveyard', session.state.cards[large.object_id].zone)
                    self.assertEqual(before_draws + int(respond), len(session.state.players['B'].draw_history))
                    if respond:
                        for viewer in 'ACD':
                            self.assertNotIn(session.state.cards[drawn_id].ref,
                                json.dumps(session.packet('pilot:' + viewer, full=True)))
                    for viewer in 'ABD':
                        self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
                    H.replay(self, session, load=True)

    def test_original_proclamation_accepts_zero_or_multiple_targets_and_keeps_owner_legality(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        for index,choose in enumerate((False,True)):
            with self.subTest(choose=choose):
                session=H.session(self,959100+index);engine=session.engine
                first=H.add(self,engine,'Memnite',zone='graveyard',ref='RETURN_MEMNITE')
                second=H.add(self,engine,'Ornithopter',zone='graveyard',ref='RETURN_ORNITHOPTER')
                enemy=H.add(self,engine,'Memnite',zone='graveyard',seat='B',ref='RETURN_ENEMY')
                expensive=H.add(self,engine,'Wall of Omens',zone='graveyard',ref='RETURN_TOO_EXPENSIVE')
                source=H.add(self,engine,'Proclamation of Rebirth',zone='hand');self.closed(source)
                action=H.ready(self,session,source,{'W':1,'C':2});H.checkpoint(self,session)
                legal=action['target_schema']['groups'][0]['legal_refs']
                self.assertIn(first.ref,legal);self.assertIn(second.ref,legal)
                self.assertNotIn(enemy.ref,legal);self.assertNotIn(expensive.ref,legal)
                before=authoritative_state_hash(engine.state)
                self.assertFalse(session.act('pilot:B',{'action_id':action['id'],'targets':[first.ref],'pay':'auto'}).ok)
                self.assertFalse(session.act('pilot:A',{'action_id':action['id'],'targets':[enemy.ref],'pay':'auto'}).ok)
                self.assertEqual(before,authoritative_state_hash(engine.state))
                targets=[first.ref,second.ref] if choose else []
                accepted=session.act('pilot:A',{'action_id':action['id'],'targets':targets,'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);self.assertIsNone(H.resolve(self,session))
                for card in (first,second):
                    self.assertEqual('battlefield' if choose else 'graveyard',engine.state.cards[card.object_id].zone)
                    if choose:
                        self.assertEqual('A',engine.state.cards[card.object_id].controller)
                        self.assertFalse(engine.state.cards[card.object_id].tapped)
                self.assertEqual('graveyard',engine.state.cards[source.object_id].zone)
                self.assertEqual('graveyard',engine.state.cards[enemy.object_id].zone)
                H.replay(self,session,load=True)

    def test_original_reveillark_return_waits_for_copy_choice_then_draws_once(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session=H.session(self,959110);engine=session.engine
        existing=H.add(self,engine,'Generic Bound Body',ref='EXISTING_COPY_BODY')
        mirror=H.add(self,engine,'Mirror Image',zone='graveyard',ref='BATCH_RETURN_MIRROR')
        wall=H.add(self,engine,'Wall of Omens',zone='graveyard',ref='BATCH_RETURN_WALL')
        source=H.add(self,engine,'Reveillark',ref='LEAVING_REVEILLARK');self.closed(source)
        secret=H.add(self,engine,'Generic Bound Growth',zone='library',ref='PRIVATE_RETURN_DRAW')
        spell=H.add(self,engine,'Murder',zone='hand');self.closed(spell)
        action=H.ready(self,session,spell,{'B':2,'C':1});H.checkpoint(self,session)
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'}).ok)
        self.assertIsNotNone(H.resolve(self,session))
        self.assertEqual('graveyard',engine.state.cards[source.object_id].zone)
        self.assertTrue(session.act('pilot:A',{'action_id':'choose','targets':[mirror.ref,wall.ref]}).ok)
        self.assertIsNotNone(H.resolve(self,session))
        self.assertEqual('replacement.order',session.state.pending_decision.kind)
        for card in (mirror,wall):self.assertEqual('graveyard',engine.state.cards[card.object_id].zone)
        self.assertEqual('library',engine.state.cards[secret.object_id].zone)
        session=H.replay(self,session,load=True);engine=session.engine
        options=session.packet('pilot:A',full=True)['decision']['ctx']['options']
        self.assertFalse(any(wall.ref in row['id'] for row in options))
        selected=next(row['id'] for row in options if existing.ref in row['id'] and not row['id'].startswith('decline:'))
        before=authoritative_state_hash(engine.state)
        self.assertFalse(session.act('pilot:B',{'action_id':'choose','replacement':selected}).ok)
        self.assertFalse(session.act('pilot:A',{'action_id':'choose','replacement':'copy:'+wall.ref}).ok)
        self.assertEqual(before,authoritative_state_hash(engine.state))
        self.assertTrue(session.act('pilot:A',{'action_id':'choose','replacement':selected}).ok)
        self.assertIsNone(H.resolve(self,session))
        for card in (mirror,wall):
            self.assertEqual('battlefield',engine.state.cards[card.object_id].zone)
            self.assertEqual('A',engine.state.cards[card.object_id].controller)
            self.assertFalse(engine.state.cards[card.object_id].tapped)
        self.assertEqual('Generic Bound Body',engine.display_name(mirror.object_id))
        self.assertEqual('hand',engine.state.cards[secret.object_id].zone)
        self.assertNotIn(secret.printed_name,str(session.packet('pilot:B',full=True)))
        H.replay(self,session,load=True)

    def test_original_sigardian_savior_cast_guard_composes_with_targeted_batch_return(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session=H.session(self,959120);engine=session.engine
        first=H.add(self,engine,'Memnite',zone='graveyard',ref='SAVIOR_FIRST')
        second=H.add(self,engine,'Ornithopter',zone='graveyard',ref='SAVIOR_SECOND')
        source=H.add(self,engine,'Sigardian Savior',zone='hand');self.closed(source)
        action=H.ready(self,session,source,{'W':2,'C':3});H.checkpoint(self,session)
        self.assertTrue(session.act('pilot:A',{'action_id':action['id'],'pay':'auto'}).ok)
        self.assertIsNotNone(H.resolve(self,session));self.assertEqual('battlefield',engine.state.cards[source.object_id].zone)
        session=H.replay(self,session,load=True);engine=session.engine
        self.assertTrue(session.act('pilot:A',{'action_id':'choose','targets':[first.ref,second.ref]}).ok)
        self.assertIsNone(H.resolve(self,session))
        for card in (first,second):self.assertEqual('battlefield',engine.state.cards[card.object_id].zone)
        H.replay(self,session,load=True)


class SourcePowerReanimationNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "source-power-reanimation.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "fixed-target-reanimation-cards.json",
            "graveyard-copy-cast-cards.json", "casualty-cards.json", "discover-cards.json",
        )], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Source-power reanimation", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_original_bruna_selects_angel_or_human_on_cast_and_offers_may_choice_on_resolution(self):
        for adopt in (False, True):
            with self.subTest(adopt=adopt):
                session = self.session(60708401 + adopt)
                engine = session.engine
                bruna = self.add(engine, "Bruna, the Fading Light", zone="hand")
                angel = self.add(engine, "Serra Angel", zone="graveyard")
                human = self.add(engine, "Narset, Enlightened Exile", zone="graveyard")
                bear = self.add(engine, "Grizzly Bears", zone="graveyard")
                foreign = self.add(engine, "Serra Angel", seat="B", zone="graveyard", ref="bruna-foreign-angel")
                self.assert_closed(session, bruna)
                self.prepare(session, mana={"C": 5, "W": 2})
                self.checkpoint(session)

                self.cast(session, "A", bruna)
                decision = session.packet("pilot:A", full=True)["decision"]
                self.assertEqual("semantic.target", decision["kind"])
                self.assertEqual({angel.ref, human.ref}, set(decision["ctx"]["target_schema"]["legal_refs"]))
                for illegal in ([], [bear.ref], [foreign.ref], [angel.ref, human.ref]):
                    self.reject_smile_choice(session, illegal)
                self.target(session, "A", [human.ref if adopt else angel.ref])
                self.assertEqual("semantic.choice", self.resolve(session).kind)
                session = self.replay(session, load=True)
                applied = session.act("pilot:A", {"action_id": "choose", "choice": "apply" if adopt else "decline"})
                self.assertTrue(applied.ok, applied.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual("battlefield", session.state.cards[bruna.object_id].zone)
                self.assertEqual("battlefield" if adopt else "graveyard", session.state.cards[human.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[angel.object_id].zone)
                self.replay(session, load=True)

    def start_smile_at_death(self, seed, *, respond=False, scales=False):
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        session = self.session(seed)
        smile = self.add(session.engine, "Smile at Death")
        warp = self.add(session.engine, "Time Warp", zone="hand")
        observer = self.add(session.engine, "Elemental Bond")
        first = self.add(session.engine, "Grizzly Bears", zone="graveyard", ref="smile-return-bears")
        second = self.add(session.engine, "Llanowar Elves", zone="graveyard", ref="smile-return-elves")
        large = self.add(session.engine, "Centaur Courser", zone="graveyard", ref="smile-too-large")
        noncreature = self.add(session.engine, "Sol Ring", zone="graveyard", ref="smile-noncreature")
        foreign = self.add(session.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="smile-foreign")
        live = self.add(session.engine, "Generic Bound Body", ref="smile-not-returned")
        private = self.add(session.engine, "Murder", seat="D", zone="hand", ref="smile-private")
        controls = []
        if scales:
            controls.append(self.add(session.engine, "Hardened Scales"))
        exile = None
        if respond:
            self.add(session.engine, "Swamp", seat="B")
            exile = self.add(session.engine, "Cremate", seat="B", zone="hand")
            controls.append(exile)
        for card in (smile, observer, warp, *controls):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 3, "U": 2})
        self.checkpoint(session)
        self.cast(session, "A", warp, ["A"])
        self.assertIsNone(self.resolve(session))
        QualifiedPublicHistoryNativeTests.until(
            self, session, lambda game: game.state.active_player == "A" and game.state.step == "upkeep"
            and game.state.current_turn.extra and game.state.pending_decision is not None
            and game.state.pending_decision.kind == "semantic.target",
        )
        schema = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        group, = schema["groups"]
        self.assertEqual((0, 2), (group["min"], group["max"]))
        self.assertEqual({first.ref, second.ref}, set(group["legal_refs"]))
        for candidates in ([large.ref], [noncreature.ref], [foreign.ref], [first.ref, first.ref],
                           [first.ref, second.ref, foreign.ref]):
            self.reject_smile_choice(session, candidates)
        self.assertNotIn(private.ref, str(session.packet("pilot:A", full=True)))
        return session, first, second, live, exile, private

    def reject_smile_choice(self, session, targets, *, principal="pilot:A"):
        before = authoritative_state_hash(session.state)
        result = session.act(principal, {"action_id": "choose", "targets": targets})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_smile_at_death_places_both_counters_after_the_actual_entries(self):
        session, first, second, live, _, private = self.start_smile_at_death(60708201, scales=True)
        originals = {card.object_id: card.logical_object_id for card in (first, second)}
        draws = len(session.state.players["A"].draw_history)
        self.reject_smile_choice(session, [first.ref, second.ref], principal="pilot:B")
        session = self.replay(session, load=True)
        self.target(session, "A", [first.ref, second.ref])
        self.assertIsNone(self.resolve(session))
        for card in (first, second):
            current = session.state.cards[card.object_id]
            self.assertEqual(("battlefield", "A", False), (current.zone, current.controller, current.tapped))
            self.assertNotEqual(originals[card.object_id], current.logical_object_id)
            self.assertEqual({"+1/+1": 2}, current.counters)
        self.assertEqual(draws, len(session.state.players["A"].draw_history))
        self.assertFalse(session.state.cards[live.object_id].counters)
        self.assertNotIn(private.ref, str(session.packet("pilot:A", full=True)))
        self.replay(session, load=True)

    def test_smile_at_death_partial_and_zero_targets_replay(self):
        for offset, stale in enumerate((True, False)):
            with self.subTest(stale=stale):
                session, first, second, live, exile, _ = self.start_smile_at_death(60708210 + offset, respond=stale)
                self.target(session, "A", [first.ref, second.ref] if stale else [])
                if stale:
                    self.cast(session, "B", exile, [first.ref])
                    self.resolve_top(session)
                    self.assertEqual("exile", session.state.cards[first.object_id].zone)
                    session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertFalse(session.state.cards[first.object_id].counters)
                self.assertFalse(session.state.cards[live.object_id].counters)
                current = session.state.cards[second.object_id]
                self.assertEqual("battlefield" if stale else "graveyard", current.zone)
                self.assertEqual({"+1/+1": 1} if stale else {}, current.counters)
                self.replay(session, load=True)

    def test_smile_at_death_payload_rejects_stale_and_uncommitted_counter_subjects(self):
        from types import SimpleNamespace
        from quorune.rules.fixed_homogeneous_target_set_capability_shapes import announced_target_runtime_dependencies
        from quorune.rules.reanimation_followup import (
            RETURNED_CREATURE_COUNTER_CAPABILITY, RETURNED_CREATURE_COUNTER_SUBJECTS,
            bind_returned_creature_counter_subjects, returned_creature_counter_followup,
        )
        from quorune.replacement.immutable import thaw_value

        record = self.db.lookup("Smile at Death", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        raw = read_capability_registry_document(REGISTRY_PATH)
        capability = next(row for row in raw["capabilities"]
                          if row["id"] == RETURNED_CREATURE_COUNTER_CAPABILITY)
        capability.update(status="blocked", blockers=["The committed returned creature counters were withheld"])
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        refused = compile_oracle_card(record, capability_registry=withheld, capability_profile="commander_review")
        self.assertNotEqual("exact", refused.status)
        self.assertIn(RETURNED_CREATURE_COUNTER_CAPABILITY, str(refused.material_residuals))

        node, = ir.faces[0].nodes
        self.assertEqual(record.oracle_text[node.span.start:node.span.end], node.text)
        program = SimpleNamespace(effects=node.effects, target_schema=node.target_schema, coverage=(), handlers=(),
                                  capability_dependencies=node.capability_dependencies)
        self.assertIn(RETURNED_CREATURE_COUNTER_CAPABILITY, announced_target_runtime_dependencies(program))
        schema = {**node.target_schema, "owner_relation": "any"}
        with self.assertRaisesRegex(ValueError, "original target-set reanimation"):
            announced_target_runtime_dependencies(SimpleNamespace(**{**vars(program), "target_schema": schema}))

        arrived = CardInstance("arrived", "arrived-ref", "fixture:arrival", "Arrival", "A", "A",
                               "battlefield", zone_change_counter=2)
        redirected = CardInstance("redirected", "redirected-ref", "fixture:redirect", "Redirect", "A", "A",
                                  "exile", zone_change_counter=2)
        host = SimpleNamespace(
            state=SimpleNamespace(cards={card.object_id: card for card in (arrived, redirected)}),
            _effective_card_data=lambda _card: {"type_line": "Creature"},
        )
        result = returned_creature_counter_followup(host, (arrived, redirected),
            {"arrived": "arrived@1", "redirected": "redirected@1"}, source_ref="smile")
        frozen, = result.effects
        effect = thaw_value(frozen)
        self.assertEqual(["arrived-ref"], bind_returned_creature_counter_subjects(host, effect)["cards"])
        self.assertEqual(1, len(effect[RETURNED_CREATURE_COUNTER_SUBJECTS]))
        with self.assertRaises(ValueError):
            bind_returned_creature_counter_subjects(host, {**effect, "cards": ["redirected-ref"]})
        arrived.zone_change_counter += 1
        self.assertIsNone(bind_returned_creature_counter_subjects(host, effect))

    def _target_offer(self, session, source, expected, *, minimum=1):
        packet = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.target", packet["kind"])
        schema = packet["ctx"]["target_schema"]
        group, = schema["groups"]
        self.assertEqual((minimum, 1), (group["min"], group["max"]))
        self.assertEqual(set(expected), set(schema["legal_refs"]))
        self.assertNotIn(source.object_id, str(packet["ctx"]))
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])

    def test_original_carmen_reanimates_only_eligible_permanents_or_chooses_zero_targets(self):
        for eligible in (True, False):
            with self.subTest(eligible=eligible):
                session = self.session(33886901 + eligible)
                engine = session.engine
                source = self.add(engine, "Carmen, Cruel Skymarcher")
                self.add(engine, "Fervor")
                self.add(engine, "Sign in Blood", zone="graveyard")
                self.add(engine, "Centaur Courser", zone="graveyard")
                self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="foreign-bear")
                artifact = self.add(engine, "Sol Ring", zone="graveyard") if eligible else None
                equal = self.add(engine, "Grizzly Bears", zone="graveyard") if eligible else None
                self.assert_closed(session, source)
                self.prepare(session)
                self.checkpoint(session)
                self.attack(session, [(source, "C")])
                self._target_offer(session, source, [artifact.ref, equal.ref] if eligible else [], minimum=0)
                self.target(session, "A", [artifact.ref] if eligible else [])
                self.assertIsNone(self.resolve(session))
                if eligible:
                    arrived = session.state.cards[artifact.object_id]
                    self.assertEqual(("battlefield", "A", False), (arrived.zone, arrived.controller, arrived.tapped))
                    self.assertEqual("graveyard", session.state.cards[equal.object_id].zone)
                self.replay(session, load=True)

    def test_original_alesha_checks_raid_and_revalidates_current_power_at_resolution(self):
        for index, outcome in enumerate(("return", "shrink", "no_attack")):
            with self.subTest(outcome=outcome):
                session = self.session(33886910 + index)
                engine = session.engine
                source = self.add(engine, "Alesha, Who Laughs at Fate")
                target = self.add(engine, "Centaur Courser", zone="graveyard")
                self.add(engine, "Hill Giant", zone="graveyard")
                self.add(engine, "Sol Ring", zone="graveyard")
                self.add(engine, "Centaur Courser", seat="B", zone="graveyard", ref="foreign-courser")
                self.add(engine, "Fervor")
                self.add(engine, "Swamp", seat="B")
                shrink = self.add(engine, "Disfigure", seat="B", zone="hand")
                self.assert_closed(session, source)
                self.prepare(session)
                self.checkpoint(session)
                self.attack(session, [] if outcome == "no_attack" else [(source, "C")])
                self.until(session, lambda value: value.state.step == "end_step" and value.state.pending_decision is not None)
                if outcome == "no_attack":
                    self.assertEqual("priority", session.state.pending_decision.kind)
                    self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
                else:
                    self.assertEqual(3, session.engine._numeric_stat(source.object_id, "power"))
                    self._target_offer(session, source, [target.ref])
                    self.target(session, "A", [target.ref])
                    if outcome == "shrink":
                        self.cast(session, "B", shrink, [source.ref])
                        self.resolve_top(session)
                        self.assertEqual(1, session.engine._numeric_stat(source.object_id, "power"))
                    self.assertIsNone(self.resolve(session))
                    destination = "battlefield" if outcome == "return" else "graveyard"
                    self.assertEqual(destination, session.state.cards[target.object_id].zone)
                self.replay(session, load=True)

    def test_original_gurgling_and_panda_bind_dying_source_power_and_other_cards(self):
        cases = (
            ("Gurgling Anointer", "Centaur Courser", "Hill Giant", 2),
            ("Fiendish Panda", "Hill Giant", "Serra Angel", 1),
        )
        for index, (name, equal, greater, bonus) in enumerate(cases):
            with self.subTest(name=name):
                session = self.session(33886920 + index)
                engine = session.engine
                source = self.add(engine, name)
                source.counters["+1/+1"] = bonus
                target = self.add(engine, equal)
                self.add(engine, greater, zone="graveyard")
                bear = self.add(engine, "Grizzly Bears", zone="graveyard")
                self.add(engine, equal, seat="B", zone="graveyard", ref="foreign-equal")
                sweep = self.add(engine, "Day of Judgment", zone="hand")
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 2, "W": 2})
                self.checkpoint(session)
                self.assertEqual(3 + index, engine._numeric_stat(source.object_id, "power"))
                self.cast(session, "A", sweep)
                self.assertEqual("semantic.target", self.resolve(session).kind)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
                expected = [target.ref, bear.ref] if index == 0 else [target.ref]
                self._target_offer(session, source, expected)
                before = authoritative_state_hash(session.state)
                rejected = session.act("pilot:A", {"action_id": "choose", "targets": [source.ref]})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                self.target(session, "A", [target.ref])
                self.assertIsNone(self.resolve(session))
                self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                self.replay(session, load=True)


class OwnEndStepLifeGainManaTargetTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Evening Cairn"
    SMALL = "Patient Creek Scout"
    HIGH = "Stonepath Marshal"
    GAIN = "Make a Welcome"
    MATERIAL = (
        "At the beginning of your end step, if you gained life this turn, return up to one target "
        "creature card with mana value X or less from your graveyard to the battlefield, "
        "where X is the amount of life you gained this turn."
    )

    @classmethod
    def setUpClass(cls):
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        basics = "Generic Bound Plains"
        cards = [row for row in base["cards"] if row["name"] in {commander, basics}]

        def row(index, name, kind, cost="{W}", cmc=1, text="", stats=(None, None)):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{922500 + index:012d}",
                    "name": name, "type_line": kind, "oracle_text": text, "mana_cost": cost, "cmc": cmc,
                    "colors": ["W"], "color_identity": ["W"], "power": stats[0], "toughness": stats[1], "keywords": []}

        cards.extend((
            row(0, cls.SOURCE, "Artifact", text=cls.MATERIAL),
            row(1, cls.SMALL, "Creature — Scout", stats=("1", "2")),
            row(2, cls.HIGH, "Creature — Soldier", "{2}{W}", 3, stats=("2", "4")),
            row(3, cls.GAIN, "Instant", text="You gain 1 life."),
        ))
        fixture = folder / "original-end-step-life-gain-target.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "original-end-step-life-gain-target.sqlite3"
        build_fixture_database([fixture, ROOT / "tests/fixtures/celestine-life-gained-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Independent life-bounded mana targets", [
            DeckEntry(commander, 1, "commander"), DeckEntry(basics, 30),
        ], [commander])

    def test_exact_own_end_step_reanimation_requires_its_live_target_and_intervening_condition(self):
        from unittest.mock import patch
        from quorune.rules.life_gained_target_reanimation import (
            CAPABILITY, end_step_life_gained_condition, life_gained_reanimation_schema,
        )

        record = self.db.lookup(self.SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        result = compile_oracle_card(record, **options)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual(end_step_life_gained_condition(), node.event_condition)
        self.assertEqual(life_gained_reanimation_schema(), node.target_schema)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        with patch("quorune.compiler.life_gained_target_reanimation.native_life_gained_reanimation_body", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
        wrong = replace(record, oracle_text=self.MATERIAL.replace("life you gained", "life you lost"))
        self.assertNotEqual("exact", compile_oracle_card(wrong, **options).status)

    def test_life_gained_prefix_limits_available_bodies_and_supports_decline_and_replay(self):
        for gain_count, take_high in ((0, False), (1, False), (3, True)):
            with self.subTest(gain_count=gain_count):
                game = self.session(922500 + gain_count)
                source = self.add(game.engine, self.SOURCE, ref="independent-life-mana-target-source")
                small = self.add(game.engine, self.SMALL, zone="graveyard", ref="first-life-value-target")
                high = self.add(game.engine, self.HIGH, zone="graveyard", ref="third-life-value-target")
                foreign = self.add(game.engine, self.SMALL, zone="graveyard", seat="B", ref="not-actors-graveyard")
                spells = [self.add(game.engine, self.GAIN, zone="hand", ref=f"committed-life-gain-{i}")
                          for i in range(gain_count)]
                for card in (source, *spells):
                    self.assert_closed(game, card)
                self.prepare(game, mana={"W": gain_count})
                self.checkpoint(game)
                for spell in spells:
                    self.cast(game, "A", spell)
                    self.assertIsNone(self.resolve(game))
                self.until(game, lambda current: current.state.step == "end_step" and current.state.pending_decision is not None)
                if gain_count:
                    schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
                    group, = schema["groups"]
                    self.assertEqual((0, 1), (group["min"], group["max"]))
                    expected_refs = {small.ref} | ({high.ref} if take_high else set())
                    self.assertEqual(expected_refs, set(group["legal_refs"]))
                    self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]}).ok)
                    game = self.replay(game, load=True)
                    self.target(game, "A", [high.ref] if take_high else [])
                    self.assertIsNone(self.resolve(game))
                else:
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertEqual(0, self.trigger_count(game, source))
                self.assertEqual("battlefield" if take_high else "graveyard", game.state.cards[high.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[small.object_id].zone)
                self.replay(game, load=True)

    def test_celestine_requires_one_legal_target_even_with_zero_life_gained(self):
        for index, mode in enumerate(("no_target", "zero", "positive")):
            with self.subTest(mode=mode):
                game = self.session(922620 + index)
                source = self.add(game.engine, "Celestine, the Living Saint")
                small = self.add(game.engine, self.SMALL, zone="graveyard", ref="celestine-low-one")
                high = self.add(game.engine, self.HIGH, zone="graveyard", ref="celestine-high-three")
                foreign = self.add(game.engine, "Ornithopter", seat="B", zone="graveyard", ref="celestine-foreign-zero")
                free = [] if mode == "no_target" else [
                    self.add(game.engine, "Ornithopter", zone="graveyard", ref=f"celestine-owned-zero-{slot}")
                    for slot in range(2)
                ]
                gain = self.add(game.engine, self.GAIN, zone="hand", ref="celestine-real-lifegain") if mode == "positive" else None
                self.assert_closed(game, source)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game, mana={"W": 1})
                self.checkpoint(game)
                if gain is not None:
                    self.assert_closed(game, gain)
                    self.cast(game, "A", gain)
                    self.assertIsNone(self.resolve(game))
                self.until(game, lambda current: current.state.step == "end_step" and current.state.pending_decision is not None)
                if mode == "no_target":
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertEqual(0, self.trigger_count(game, source))
                else:
                    schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
                    group, = schema["groups"]
                    self.assertEqual((1, 1), (group["min"], group["max"]))
                    self.assertEqual({card.ref for card in free} | ({small.ref} if gain else set()), set(group["legal_refs"]))
                    before = authoritative_state_hash(game.state)
                    for targets in ([], [foreign.ref], [high.ref]):
                        rejected = game.act("pilot:A", {"action_id": "choose", "targets": targets})
                        self.assertFalse(rejected.ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    selected = small if gain is not None else free[0]
                    self.target(game, "A", [selected.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("battlefield", game.state.cards[selected.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[high.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)

    def test_celestine_life_targets_have_no_positive_intervening_gate(self):
        from unittest.mock import patch
        from quorune.controller_creature_keyword_absence import is_controller_end_step_schedule
        from quorune.rules.life_gained_target_reanimation import CAPABILITY, life_gained_reanimation_schema

        record = self.db.lookup("Celestine, the Living Saint", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        result = compile_oracle_card(record, **options)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = (node for node in result.faces[0].nodes if node.event == "step.begin")
        self.assertTrue(is_controller_end_step_schedule(node.event_condition))
        self.assertEqual(life_gained_reanimation_schema(mandatory=True), node.target_schema)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        with patch("quorune.compiler.life_gained_target_reanimation.native_mandatory_life_gained_reanimation_body", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
