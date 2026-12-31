from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import copy
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import reset_rules_fixture_session
from common import ROOT, keep_all, make_session, load_fixture_decks
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachment_references import AttachmentReferenceKind
from quorune.carddb import CardDatabase, CardRecord
from quorune.commander_zones import (
    commander_hand_library_replacement_effect,
    commit_commander_zone_choice_decline,
    CommanderZoneError,
    CommanderZoneStateChoice,
    pending_commander_zone_state_choices,
)
from quorune.compiler.public_zone_move_templates import (
    public_zone_move_effect_template,
)
from quorune.compiler.fixed_owner_zone_move_templates import (
    fixed_owner_zone_move_effect_template,
    FixedOwnerZoneMoveReference,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, StackItem
from quorune.object_predicate import ObjectQuerySpec
from quorune.object_query import ObjectQueryResult
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
import quorune.public_zone_moves as public_zone_moves
from quorune.public_zone_moves import (
    FIXED_OWNER_ZONE_MOVE_CAPABILITY,
    PublicZoneDestination,
    PublicZoneMoveError,
    PublicZoneMoveSetSpec,
    PublicZoneOrigin,
    PublicZoneRelationAxis,
    PublicZoneSeatRelation,
    resolve_public_zone_move_set,
    select_public_zone_move_objects,
)
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.rules.graveyard_card_targets import (
    PublicGraveyardCardTargetKind,
    PublicGraveyardCardTargetSpec,
)
from quorune.semantic_runtime import (
    ExilePublicGraveyardCardIntent,
    MovePublicZoneSetIntent,
    ReadOnlyHandlerContext,
    ReadOnlyRulesQuery,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.public_zone_move_handlers import (
    ExilePublicGraveyardCardHandler,
    MovePublicZoneSetHandler,
)
from quorune.semantic_runtime.zone_replacement_model import (
    ZoneChangeSubjectSnapshot,
)
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck
from engine_advance_support import start_precombat_main


def card_record(
    oracle_text: str,
    *,
    type_line: str = "Instant",
    name: str = "Fixed Public Zone Move Fixture",
) -> CardRecord:
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-000000000298",
        name=name,
        mana_cost="{1}{U}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        colors=("U",),
        color_identity=("U",),
    )


def object_row(
    ref: str,
    *,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    types: tuple[str, ...] = ("creature",),
    logical_id: str | None = None,
) -> ObjectQueryResult:
    return ObjectQueryResult(
        object_id=f"object-{ref.casefold()}",
        logical_object_id=logical_id or f"logical-{ref.casefold()}",
        ref=ref,
        printed_name=f"Fixture {ref}",
        owner=owner,
        controller=controller or owner,
        zone=zone,
        types=types,
    )


class CommanderZoneMoveModelTests(unittest.TestCase):
    def commander(self, *, zone: str = "graveyard") -> CardInstance:
        return CardInstance(
            object_id="commander-object",
            ref="A01",
            oracle_id="commander-oracle",
            printed_name="Fixture Commander",
            owner="A",
            controller="A",
            zone=zone,
            is_commander=True,
            commander_designation_id="commander:A:1",
        )

    def test_commander_zone_choice_model_mutations_fail_closed(self):
        commander = self.commander()
        pending = pending_commander_zone_state_choices(
            (commander,),
            active_seats=("A", "B", "C", "D"),
            apnap_order=("B", "C", "D", "A"),
        )
        self.assertEqual(("A01",), tuple(value.ref for value in pending))
        commit_commander_zone_choice_decline(commander, pending[0])
        self.assertFalse(
            pending_commander_zone_state_choices(
                (commander,),
                active_seats=("A", "B", "C", "D"),
                apnap_order=("B", "C", "D", "A"),
            )
        )
        for mutation in (
            {**pending[0].to_dict(), "zone": "hand"},
            {**pending[0].to_dict(), "designation_id": ""},
            {**pending[0].to_dict(), "owner": ""},
            {**pending[0].to_dict(), "extra": "open"},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(CommanderZoneError):
                    CommanderZoneStateChoice.from_dict(mutation)
        with self.assertRaises(CommanderZoneError):
            commit_commander_zone_choice_decline(
                commander,
                replace(pending[0], logical_object_id="stale@9"),
            )

        subject = ZoneChangeSubjectSnapshot(
            object_id=commander.object_id,
            object_ref=commander.ref,
            logical_object_id=commander.logical_object_id,
            owner="A",
            controller="B",
            origin="battlefield",
            destination="hand",
            destination_controller="A",
            entry_face_id="front",
            object_types=("creature",),
            is_card_object=True,
            is_commander=True,
            commander_designation_id="commander:A:1",
        )
        effect = commander_hand_library_replacement_effect(subject)
        self.assertIsNotNone(effect)
        assert effect is not None
        self.assertTrue(effect.optional)
        self.assertEqual("command", effect.operations[0].value)
        self.assertIsNone(
            commander_hand_library_replacement_effect(
                replace(subject, destination="graveyard")
            )
        )


class FixedPublicZoneMoveModelTests(unittest.TestCase):
    def test_set_descriptor_and_apnap_selection_are_closed(self):
        spec = PublicZoneMoveSetSpec(
            query=ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("artifact",),
            ),
            origin=PublicZoneOrigin.BATTLEFIELD,
            destination=PublicZoneDestination.OWNER_HAND,
            relation_axis=PublicZoneRelationAxis.CONTROLLER,
            seat_relation=PublicZoneSeatRelation.OPPONENTS,
            exclude_source=True,
        )
        self.assertEqual(spec, PublicZoneMoveSetSpec.from_dict(spec.to_dict()))
        selected = select_public_zone_move_objects(
            (
                object_row("A-source", owner="A", types=("artifact",)),
                object_row("D-artifact", owner="D", types=("artifact",)),
                object_row("B-artifact", owner="B", types=("artifact",)),
                object_row("C-creature", owner="C"),
                object_row("C-artifact", owner="C", types=("artifact",)),
            ),
            spec,
            actor="A",
            active_seats=("A", "B", "C", "D"),
            apnap_order=("B", "C", "D", "A"),
            source_ref="A-source",
        )
        self.assertEqual(
            ("B-artifact", "C-artifact", "D-artifact"),
            tuple(value.ref for value in selected),
        )
        malformed = spec.to_dict()
        malformed["query"]["zones"] = ["hand"]
        with self.assertRaises(PublicZoneMoveError):
            PublicZoneMoveSetSpec.from_dict(malformed)

    def test_graveyard_entry_descriptor_preserves_controller_and_tapped_policy(self):
        spec = PublicZoneMoveSetSpec(
            query=ObjectQuerySpec(
                zones=("graveyard",),
                types_all=("land",),
            ),
            origin=PublicZoneOrigin.GRAVEYARD,
            destination=PublicZoneDestination.BATTLEFIELD,
            relation_axis=PublicZoneRelationAxis.OWNER,
            seat_relation=PublicZoneSeatRelation.ACTOR,
            battlefield_controller=public_zone_moves.PublicBattlefieldController.OWNER,
            battlefield_tapped=True,
            schema_version=2,
        )
        self.assertEqual(spec, PublicZoneMoveSetSpec.from_dict(spec.to_dict()))
        self.assertTrue(spec.battlefield_tapped)
        self.assertIs(
            public_zone_moves.PublicBattlefieldController.OWNER,
            spec.battlefield_controller,
        )


COMMAND_RETURN = "Target player returns each commander they control from the battlefield to the command zone."
COMMAND_TEXT = COMMAND_RETURN + "\nDraw a card."
COMMAND_NAME = "Leadership Vacuum"
COMMAND_ORACLE = "5f9dd005-1648-451e-b888-69ef81331c95"


def command_set_fixture(folder):
    from fixture_db_support import write_fixture_card_subset

    return write_fixture_card_subset(ROOT / "tests/fixtures", folder, "pinned-ci-backfill-part-01-cards.json",
                                     {COMMAND_NAME})


def command_set_record(**changes):
    record = minimal_card_record(
        oracle_id=COMMAND_ORACLE, name=COMMAND_NAME, mana_cost="{2}{U}", mana_value=3.0,
        type_line="Instant", oracle_text=COMMAND_TEXT, colors=("U",), color_identity=("U",),
    )
    return replace(record, **changes)


class FixedPublicZoneMoveCompilerTests(unittest.TestCase):
    def test_commandset_source_and_dependency_controls(self):
        from common import without_direct_resolution_compiler

        def refused(registry):
            ir = compile_oracle_card(command_set_record(), capability_registry=registry,
                                     capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)
            self.assertTrue(ir.material_residuals)

        with without_direct_resolution_compiler("public_zone_move_effect_template"):
            refused(self.capabilities)
        refused(None)
        historical = compile_oracle_card(command_set_record(), capability_registry=self.capabilities,
                                         capability_profile="traditional")
        self.assertNotEqual("exact", historical.status)
        self.assertIn("capability:profile:state_query.commander.permanent_designation:traditional",
                      {b for r in historical.material_residuals for b in r.blockers})
        for dep in ("zone.move.fixed_public_set", "zone.change.destination_replacement",
                    public_zone_moves.TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY,
                    "state_query.commander.permanent_designation", "target.revalidate_resolution",
                    "zone.draw.library_to_hand"):
            with self.subTest(dependency=dep):
                value = deepcopy(self.registry_value)
                row = next(r for r in value["capabilities"] if r["id"] == dep)
                row.update(status="blocked", blockers=["Withdrawn by direct command return control"])
                refused(CapabilityRegistry(value))

    def test_commandset_targeted_mutation_controls(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "commander-return.sqlite3"
            build_fixture_database([command_set_fixture(folder)], path)
            db = CardDatabase(path)
            try:
                card = db.lookup(COMMAND_NAME, fuzzy=False)
                self.assertEqual((COMMAND_ORACLE, COMMAND_TEXT, "{2}{U}", "Instant"),
                                 (card.oracle_id, card.oracle_text, card.mana_cost, card.type_line))
                self.assertEqual(3, len(db.rulings(card)))
                for needle in ("commander tax", "targets the player", "controls no commanders"):
                    self.assertTrue(any(needle in ruling.comment for ruling in db.rulings(card)))
                report, semantics = register_card(db, self.capabilities, COMMAND_NAME)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                program, = semantics.programs_for_oracle(COMMAND_ORACLE, event="resolve")
            finally:
                db.close()
        movement, draw = program.effects
        self.assertEqual("move_public_zone_set", movement["op"])
        self.assertEqual("draw", draw["op"])
        for changes in (
            {"effects": [draw], "target_schema": None, "capability_dependencies": ["zone.draw.library_to_hand"],
             "capability_closure": self.capabilities.closure(("zone.draw.library_to_hand",), profile="commander_review").to_dict()},
            {"effects": [draw]}, {"effects": [movement]}, {"effects": [draw, movement]},
            {"effects": [movement, draw, draw]}, {"effects": [movement, {**draw, "player": "$target.0"}]},
            {"effects": [{**movement, "set": {**movement["set"], "relation_axis": "owner"}}, draw]},
            {"target_schema": {**program.target_schema, "player_relation": "opponent"}},
            {"target_schema": {**program.target_schema, "count": True}},
            {"trust_level": "unresolved"},
        ):
            with self.subTest(changes=changes):
                mutant = replace(program, coverage=[], **changes)
                ready = bind_semantic_program_runtime(mutant, capability_registry=self.capabilities,
                                                      profile="commander_review")
                self.assertFalse(ready["strict"], ready)

    def test_commandset_original_spans_and_binding(self):
        ir = compile_oracle_card(command_set_record(), capability_registry=self.capabilities,
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        movement, draw = ir.faces[0].nodes
        self.assertEqual(COMMAND_TEXT.splitlines(), [COMMAND_TEXT[n.span.start:n.span.end] for n in (movement, draw)])
        self.assertTrue(all(n.lowerable and n.exact for n in (movement, draw)))
        self.assertEqual("draw-controller-v1", draw.template_id)
        self.assertIsNone(draw.target_schema)
        self.assertEqual({"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1},
                         movement.target_schema)
        self.assertEqual(({"op": "move_public_zone_set", "source": "$source",
                           "set": public_zone_moves.target_player_commander_return_spec().to_dict()},), movement.effects)
        self.assertLessEqual({public_zone_moves.TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY,
                              "zone.move.fixed_public_set", "target.revalidate_resolution",
                              "zone.change.destination_replacement", "state_query.commander.permanent_designation"},
                             set(movement.capability_dependencies))
        self.assertEqual(("zone.draw.library_to_hand",), draw.capability_dependencies)

    def test_commandset_altered_grammar_and_group(self):
        for old, new in (("each", "up to one"), ("battlefield", "graveyard"), ("command zone", "exile"),
                         ("player", "opponent"), ("control", "own"), ("commander", "creature")):
            with self.subTest(new=new):
                template = public_zone_move_effect_template(COMMAND_RETURN.replace(old, new))
                self.assertFalse(template and template.spec.destination is PublicZoneDestination.COMMAND)
        for changes in (
            {"oracle_text": COMMAND_RETURN},
            {"oracle_text": COMMAND_TEXT.replace("Draw", "Target player draws")},
            {"oracle_text": COMMAND_TEXT + "\nGain 1 life."},
            {"oracle_text": "As an additional cost to cast this spell, discard a card.\n" + COMMAND_TEXT},
            {"type_line": "Sorcery"}, {"mana_cost": "{1}{U}"},
        ):
            with self.subTest(changes=changes):
                ir = compile_oracle_card(command_set_record(**changes), capability_registry=self.capabilities,
                                         capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_commandset_malformed_payload_and_old_versions(self):
        spec = public_zone_moves.target_player_commander_return_spec()
        raw = spec.to_dict()
        self.assertEqual(spec, PublicZoneMoveSetSpec.from_dict(raw))
        for changes in (
            *({"schema_version": v} for v in (*range(1, 20), 999, True)),
            {"destination": "hand"}, {"origin": "graveyard"}, {"relation_axis": "owner"},
            {"seat_relation": "actor"}, {"exclude_source": True}, {"target_seat": "$target.1"},
            {"query": {**raw["query"], "commander": False}},
            {"query": {**raw["query"], "zones": ["battlefield", "graveyard"]}},
            {"query": {**raw["query"], "types_all": ["creature"]}},
            {"selected": ["C01"]}, {"battlefield_controller": None, "battlefield_tapped": False},
        ):
            with self.subTest(changes=changes), self.assertRaises(PublicZoneMoveError):
                PublicZoneMoveSetSpec.from_dict({**raw, **changes})
        ordinary = public_zone_move_effect_template("Exile all creatures.").spec
        self.assertEqual(ordinary, PublicZoneMoveSetSpec.from_dict(ordinary.to_dict()))

    def test_public_artifact_enchantment_and_qualified_permanent_sets_preserve_their_queries(self):
        registry = load_default_capability_registry()
        cases = (
            ("Return all artifact and enchantment cards from your graveyard to the battlefield.",
                {"types_any": ("artifact", "enchantment")}),
            ("Return all artifact, enchantment, and planeswalker cards from your graveyard to the battlefield.",
                {"types_any": ("artifact", "enchantment", "planeswalker")}),
            ("Return all Knight creature cards from your graveyard to the battlefield.",
                {"types_all": ("creature",), "subtypes_any": ("knight",)}),
            ("Return all Nightstalker permanent cards from your graveyard to the battlefield.",
                {"subtypes_any": ("nightstalker",)}),
            ("Return all nonland permanent cards with mana value 3 or less from your graveyard to the battlefield.",
                {"excluded_types": ("land",), "mana_value_max": 3}),
            ("Return all creature cards with mana value 0 or less from your graveyard to the battlefield.",
                {"types_all": ("creature",), "mana_value_max": 0}),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                template = public_zone_move_effect_template(text)
                self.assertIsNotNone(template)
                for field, value in expected.items():
                    self.assertEqual(value, getattr(template.spec.query, field))
                ir = compile_oracle_card(card_record(text), capability_registry=registry,
                    capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertIn("attachment.aura.typed_restriction", ir.faces[0].nodes[0].capability_dependencies)
                from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
                self.assertIn("attachment.aura.typed_restriction",
                    typed_result_amount_runtime_dependencies(template.effects[0]))
        for text in (
            "Return all instant and enchantment cards from your graveyard to the battlefield.",
            "Return all cards from your graveyard to the battlefield.",
            "Return all creature cards with mana value 21 or less from your graveyard to the battlefield.",
            "Return all creature cards with mana value X or less from your graveyard to the battlefield.",
            "Return all mysterious creature cards from your graveyard to the battlefield.",
            "Return all enchantment cards from all graveyards to the battlefield.",
        ):
            with self.subTest(unsupported=text):
                self.assertIsNone(public_zone_move_effect_template(text))

    def test_public_battlefield_aura_selection_maps_are_frozen_and_strict(self):
        from quorune.aura.decisions import AuraEntryContinuation

        spec = public_zone_move_effect_template(
            "Return all enchantment cards from your graveyard to the battlefield.").spec
        selections = {"object:first-aura": "existing-creature"}
        intent = MovePublicZoneSetIntent(actor="A", spec=spec, reason="Aura set", aura_target_refs=selections)
        selections["object:first-aura"] = "changed"
        self.assertEqual("existing-creature", intent.aura_target_refs["object:first-aura"])
        with self.assertRaises(TypeError):
            intent.aura_target_refs["object:first-aura"] = "changed"
        for malformed in ([], {"": "target"}, {"object:aura": ""}, {"object:aura": True}, {1: "target"}):
            with self.subTest(selections=malformed), self.assertRaises(ValueError):
                MovePublicZoneSetIntent(actor="A", spec=spec, reason="Aura set", aura_target_refs=malformed)
            effect = {"op": "move_public_zone_set", "set": spec.to_dict(), "_aura_target_refs": malformed}
            with self.subTest(saved_selections=malformed), self.assertRaises(ValueError):
                AuraEntryContinuation(stack_ref="S", source_object_id="aura", source_logical_object_id="aura:0",
                    controller="A", effect=effect, remaining=(), destination=None, note="Aura set",
                    instruction_pointer=0, semantic_frame={}, spec={}, advertised_targets=("target",))
        with self.assertRaises(ValueError):
            replace(spec, destination=PublicZoneDestination.EXILE, battlefield_controller=None)
        # A historical battlefield set keeps its byte shape and dependencies;
        # it cannot silently acquire the new attachment continuation format.
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
        legacy = replace(spec, schema_version=2)
        self.assertEqual(legacy.to_dict(), PublicZoneMoveSetSpec.from_dict(legacy.to_dict()).to_dict())
        self.assertNotIn("attachment.aura.typed_restriction", typed_result_amount_runtime_dependencies(
            {"op": "move_public_zone_set", "source": "$source", "set": legacy.to_dict()}))
        with self.assertRaises(ValueError):
            MovePublicZoneSetIntent(actor="A", spec=legacy, reason="Legacy entry", aura_target_refs={})
        exile = replace(legacy, destination=PublicZoneDestination.EXILE, battlefield_controller=None)
        with self.assertRaises(ValueError):
            MovePublicZoneSetIntent(actor="A", spec=exile, reason="Wrong destination", aura_target_refs={})

    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.registry_value = read_capability_registry_document(ROOT / "quorune" / "rules" / "capability-registry.json")

    def compile(
        self,
        text: str,
        *,
        type_line: str = "Instant",
        name: str = "Fixed Public Zone Move Fixture",
        capabilities=None,
    ):
        return compile_oracle_card(
            card_record(text, type_line=type_line, name=name),
            capability_registry=capabilities or self.capabilities,
            capability_profile="commander_review",
        )

    def test_source_library_move_binds_the_departure_and_rejects_unversioned_roles(self):
        from quorune.semantics import SemanticProgram
        from quorune.event_card_return import (
            EVENT_LIBRARY_COMPOSITION_CAPABILITY, EVENT_LIBRARY_MOVE_CAPABILITY, EVENT_LIBRARY_MOVE_VERSION,
            event_library_move_runtime_dependencies,
        )
        from quorune.library_order_model import GRAVEYARD_LIBRARY_ORDER_CAPABILITY

        text = ("When this creature dies or is put into exile from the battlefield, "
                "you may put it into its owner's library third from the top.")
        ir = self.compile(text, type_line="Creature — Test")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        wrapper, = node.effects
        movement, = wrapper["effects"]
        self.assertEqual("permanent.leave", node.event)
        self.assertEqual(3, movement["position"])
        self.assertIsNone(node.target_schema)
        program = SemanticProgram(
            key="fixture:source-library-move", label="Fixture source library move",
            effects=node.effects, event=node.event, event_condition=node.event_condition,
            active_zone=node.active_zone, target_schema=node.target_schema, coverage=node.mechanics,
        )
        required = (EVENT_LIBRARY_MOVE_CAPABILITY, EVENT_LIBRARY_COMPOSITION_CAPABILITY, GRAVEYARD_LIBRARY_ORDER_CAPABILITY)
        self.assertEqual(2, movement[EVENT_LIBRARY_MOVE_VERSION])
        self.assertTrue(set(required) <= set(event_library_move_runtime_dependencies(program)))
        for changed in (
            {key: value for key, value in movement.items() if key != EVENT_LIBRARY_MOVE_VERSION},
            {**movement, "components": "$context.card"},
            {**movement, "owner": "$controller"},
            {**movement, "expected_zone_change_counter": 1},
        ):
            program.effects = ({**wrapper, "effects": [changed]},)
            with self.assertRaises(ValueError):
                event_library_move_runtime_dependencies(program)
        program.effects = node.effects
        program.event_condition = {"field": "to", "op": "eq", "value": "exile"}
        with self.assertRaises(ValueError):
            event_library_move_runtime_dependencies(program)
        for owner in required:
            with self.subTest(owner=owner):
                blocked = deepcopy(self.registry_value)
                capability = next(row for row in blocked["capabilities"] if row["id"] == owner)
                capability.update(status="blocked", blockers=["withdrawn event library move owner"])
                registry = CapabilityRegistry(blocked)
                registry.mark_evidence_verified("0" * 64)
                self.assertNotEqual("exact", self.compile(text, type_line="Creature — Test", capabilities=registry).status)
        with patch("quorune.compiler.event_card_return_templates.source_departure_library_binding", return_value=None):
            self.assertNotEqual("exact", self.compile(text, type_line="Creature — Test").status)

    def test_fixed_public_zone_moves_compile_across_effect_contexts(self):
        contexts = (
            (
                "Exile target card from a graveyard.",
                "Instant",
                "spell_ability",
                "card.exile.public_graveyard",
            ),
            (
                "When this creature enters, exile all creatures.",
                "Creature — Test",
                "triggered_ability",
                "zone.move.fixed_public_set",
            ),
            (
                "{2}, {T}: Exile target player's graveyard.",
                "Artifact Creature — Test",
                "activated_ability",
                "zone.move.fixed_public_set",
            ),
            (
                "Return all artifacts target player owns to their hand.",
                "Sorcery",
                "spell_ability",
                "zone.move.fixed_public_set",
            ),
        )
        for text, type_line, kind, capability in contexts:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertTrue(node.exact)
                self.assertEqual(kind, node.kind)
                self.assertIn(capability, node.capability_dependencies)
                self.assertEqual(text, text[node.span.start : node.span.end])

    def test_public_object_movement_matrix_preserves_meaning_fields(self):
        cases = (
            (
                "Return all attacking creatures to their owners' hands.",
                PublicZoneOrigin.BATTLEFIELD,
                PublicZoneDestination.OWNER_HAND,
                {"types_all": ["creature"], "attacking": True},
                None,
                False,
            ),
            (
                "Return all creatures to their owners' hands except for Krakens, Leviathans, Octopuses, and Serpents.",
                PublicZoneOrigin.BATTLEFIELD,
                PublicZoneDestination.OWNER_HAND,
                {
                    "types_all": ["creature"],
                    "excluded_subtypes": [
                        "kraken",
                        "leviathan",
                        "octopus",
                        "serpent",
                    ],
                },
                None,
                False,
            ),
            (
                "Return all land cards from your graveyard to the battlefield tapped.",
                PublicZoneOrigin.GRAVEYARD,
                PublicZoneDestination.BATTLEFIELD,
                {"types_all": ["land"]},
                public_zone_moves.PublicBattlefieldController.OWNER,
                True,
            ),
            (
                "Put all creature cards from all graveyards onto the battlefield under your control.",
                PublicZoneOrigin.GRAVEYARD,
                PublicZoneDestination.BATTLEFIELD,
                {"types_all": ["creature"]},
                public_zone_moves.PublicBattlefieldController.ACTOR,
                False,
            ),
            (
                "Return all creature cards from your graveyard to the battlefield.",
                PublicZoneOrigin.GRAVEYARD,
                PublicZoneDestination.BATTLEFIELD,
                {"types_all": ["creature"]},
                public_zone_moves.PublicBattlefieldController.OWNER,
                False,
            ),
            (
                "Return all legendary creature cards from your graveyard to your hand.",
                PublicZoneOrigin.GRAVEYARD,
                PublicZoneDestination.OWNER_HAND,
                {
                    "types_all": ["creature"],
                    "supertypes_all": ["legendary"],
                },
                None,
                False,
            ),
        )
        for text, origin, destination, expected, controller, tapped in cases:
            with self.subTest(text=text):
                template = public_zone_move_effect_template(text)
                self.assertIsNotNone(template)
                assert template is not None
                spec = template.spec
                self.assertIs(origin, spec.origin)
                self.assertIs(destination, spec.destination)
                query = spec.query.canonical_dict()
                for field, value in expected.items():
                    if field == "attacking":
                        self.assertTrue(query["state_predicate"]["attacking"])
                    else:
                        self.assertEqual(value, query[field])
                self.assertIs(controller, spec.battlefield_controller)
                self.assertIs(tapped, spec.battlefield_tapped)
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertIn(
                    "zone.move.fixed_public_set",
                    ir.faces[0].nodes[0].capability_dependencies,
                )

    def test_private_hand_entry_matrix_compiles_through_one_choice_owner(self):
        cases = (
            ("You may put a land card from your hand onto the battlefield.", "land"),
            ("You may put a basic land card from your hand onto the battlefield tapped.", "land"),
            ("You may put a creature card from your hand onto the battlefield.", "creature"),
            ("You may put an Equipment card from your hand onto the battlefield.", "equipment"),
            ("You may put a green creature card from your hand onto the battlefield.", "creature"),
            ("You may put a multicolored creature card from your hand onto the battlefield.", "creature"),
        )
        for text, marker in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual("put_card_from_hand", node.effects[0]["op"])
                self.assertIn(marker, json.dumps(node.effects[0]["query"]))
                self.assertIn(
                    "zone.move.fixed_private_hand_choice",
                    node.capability_dependencies,
                )

        for text in (
            "You may put a historic card from your hand onto the battlefield.",
            "Each player may put a creature card from their hand onto the battlefield.",
            "You may put an Aura card from your hand onto the battlefield.",
            "You may put a creature card from your hand onto the battlefield with a +1/+1 counter on it.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(text).status)

    def test_public_tap_state_set_matrix_compiles_through_shared_query(self):
        cases = (
            ("Tap all creatures.", True, "any"),
            ("Untap all creatures you control.", False, "actor"),
            ("Tap all creatures target player controls.", True, "target_player"),
            ("Tap all creatures without flying.", True, "any"),
            ("Untap each other Myr you control.", False, "actor"),
            ("Untap all Forests.", False, "any"),
            ("Tap all multicolored permanents.", True, "any"),
            ("Untap all noncreature, nonland permanents.", False, "any"),
        )
        for text, tapped, relation in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual("set_public_tap_state", node.effects[0]["op"])
                self.assertIs(tapped, node.effects[0]["tapped"])
                self.assertEqual(
                    relation,
                    node.effects[0]["set"]["controller_relation"],
                )
                self.assertIn(
                    "permanent.tap_state.fixed_set",
                    node.capability_dependencies,
                )

        for text in (
            "Tap all creatures with mana value 3 or less.",
            "Untap all creatures of the creature type of your choice.",
            "You may tap or untap all creatures you control.",
            "Tap all creatures. They don't untap during their controllers' next untap steps.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(text).status)

    def test_fixed_public_negative_color_sets_require_the_query_capability(self):
        from quorune.object_predicate import NEGATIVE_COLOR_QUERY_CAPABILITY

        value = copy.deepcopy(self.registry_value)
        capability = next(row for row in value['capabilities'] if row['id'] == NEGATIVE_COLOR_QUERY_CAPABILITY)
        capability.update(status='blocked', blockers=['Negative color query withdrawn'])
        blocked = CapabilityRegistry(value)
        blocked.mark_evidence_verified('0' * 64)
        for text in ('Tap all nonwhite creatures.', "Return all nonblue creatures to their owners' hands."):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual('exact', ir.status, ir.material_residuals)
                self.assertIn(NEGATIVE_COLOR_QUERY_CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)
                self.assertNotEqual('exact', self.compile(text, capabilities=blocked).status)
        self.assertEqual('exact', self.compile('Tap all creatures.', capabilities=blocked).status)

    def test_type_qualified_public_graveyard_targets_compile_exact(self):
        for kind in PublicGraveyardCardTargetKind:
            text = f"Exile target {kind.value} from a graveyard."
            with self.subTest(target=kind.value):
                template = public_zone_move_effect_template(text)
                self.assertIsNotNone(template)
                assert template is not None
                self.assertEqual(
                    PublicGraveyardCardTargetSpec(kind).to_target_schema(),
                    template.target_schema,
                )
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(template.target_schema, node.target_schema)
                self.assertIn(
                    "card.exile.public_graveyard",
                    node.capability_dependencies,
                )

    def test_fixed_owner_zone_moves_compile_across_contexts(self):
        contexts = (
            (
                "Put target creature on top of its owner's library.",
                "Instant",
                "Fixed Public Zone Move Fixture",
                "spell_ability",
                FixedOwnerZoneMoveReference.TARGET,
            ),
            (
                "When this creature enters, put target land on the bottom of its owner's library.",
                "Creature — Test",
                "Fixed Public Zone Move Fixture",
                "triggered_ability",
                FixedOwnerZoneMoveReference.TARGET,
            ),
            (
                "{2}, {T}: Put target card from a graveyard on the bottom of its owner's library.",
                "Artifact Creature — Test",
                "Fixed Public Zone Move Fixture",
                "activated_ability",
                FixedOwnerZoneMoveReference.TARGET,
            ),
            (
                "{U}: Return Owner Source Fixture to its owner's hand.",
                "Creature — Test",
                "Owner Source Fixture",
                "activated_ability",
                FixedOwnerZoneMoveReference.SOURCE,
            ),
            (
                "{1}: Return this Equipment to its owner's hand.",
                "Artifact — Equipment",
                "Owner Equipment Return Fixture",
                "activated_ability",
                FixedOwnerZoneMoveReference.SOURCE,
            ),
            (
                "Sacrifice this Aura: Return enchanted creature to its owner's hand.",
                "Enchantment — Aura",
                "Owner Attachment Fixture",
                "activated_ability",
                FixedOwnerZoneMoveReference.SOURCE_ATTACHMENT,
            ),
            (
                "{G}: Return a tapped land you control to its owner's hand.",
                "Creature — Test",
                "Fixed Public Zone Move Fixture",
                "activated_ability",
                FixedOwnerZoneMoveReference.PUBLIC_CHOICE,
            ),
            (
                "Each player returns a creature they control to its owner's hand.",
                "Instant",
                "Fixed Public Zone Move Fixture",
                "spell_ability",
                FixedOwnerZoneMoveReference.PUBLIC_CHOICE,
            ),
        )
        for text, type_line, name, kind, reference in contexts:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line, name=name)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(kind, node.kind)
                self.assertIn(
                    FIXED_OWNER_ZONE_MOVE_CAPABILITY,
                    node.capability_dependencies,
                )
                template = fixed_owner_zone_move_effect_template(
                    (
                        text.split(": ", 1)[-1]
                        if kind == "activated_ability"
                        else text.split(", ", 1)[-1]
                        if kind == "triggered_ability"
                        else text
                    ),
                    card_name=name,
                    source_is_permanent=(type_line == "Instant") is False,
                    source_attachment_relation=(
                        AttachmentReferenceKind.ENCHANTED
                        if type_line == "Enchantment — Aura"
                        else None
                    ),
                )
                self.assertIsNotNone(template)
                assert template is not None
                self.assertIs(reference, template.reference)

        modal = self.compile(
            "Choose one —\n"
            "• Put target creature on top of its owner's library.\n"
            "• Destroy target artifact."
        )
        self.assertEqual("exact", modal.status, modal.material_residuals)
        self.assertIn(
            FIXED_OWNER_ZONE_MOVE_CAPABILITY,
            modal.faces[0].nodes[0].capability_dependencies,
        )

        qualified = {
            "Put target face-up exiled card into its owner's graveyard.": {
                "zones": ["exile"],
                "face_down": False,
            },
            "Put target nonland historic permanent into its owner's library fourth from the top.": {
                "zones": ["battlefield"],
                "types_none": ["land"],
            },
            "Return target creature or Vehicle to its owner's hand.": {
                "zones": ["battlefield"],
                "categories": ["permanent"],
            },
        }
        for text, expected in qualified.items():
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                schema = ir.faces[0].nodes[0].target_schema
                for field, value in expected.items():
                    self.assertEqual(value, schema[field])

    def test_fixed_owner_zone_move_shapes_and_boundaries(self):
        from quorune.rules.opponent_spell_or_permanent_return import spell_or_creature_schema

        mixed = "Return target spell or creature to its owner's hand."
        self.assertIsNone(fixed_owner_zone_move_effect_template(
            mixed, card_name="Boundary Fixture", source_is_permanent=True, source_attachment_relation=None,
        ))
        compiled = self.compile(mixed)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual(spell_or_creature_schema(), compiled.faces[0].nodes[0].target_schema)
        for text in (
            "Put target creature into its owner's library fifth from the top.",
            "Return target spell or artifact to its owner's hand.",
            "Put target historic permanent on top of its owner's library.",
            "Return an untapped land you control to its owner's hand.",
            "Each player returns a permanent they control to its owner's hand.",
            "Put target creature on top of its controller's library.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(
                    fixed_owner_zone_move_effect_template(
                        text,
                        card_name="Boundary Fixture",
                        source_is_permanent=True,
                        source_attachment_relation=None,
                    )
                )
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

        template = fixed_owner_zone_move_effect_template(
            "Put target creature on top of its owner's library.",
            card_name="Boundary Fixture",
            source_is_permanent=False,
            source_attachment_relation=None,
        )
        self.assertIsNotNone(template)
        assert template is not None
        self.assertTrue(
            capability_dependencies_for_node(
                effects=template.effects,
                target_schema=template.target_schema,
                mechanic_ids=template.mechanics,
            )
        )
        effect = dict(template.effects[0])
        for malformed in (
            {**effect, "op": "open_owner_move"},
            {**effect, "card": "$target.1"},
            {**effect, "destination": "command"},
            {**effect, "position": 5},
            {**effect, "extra": True},
        ):
            with self.subTest(malformed=malformed):
                self.assertFalse(
                    capability_dependencies_for_node(
                        effects=(malformed,),
                        target_schema=template.target_schema,
                        mechanic_ids=template.mechanics,
                    )
                )

    def test_existing_self_return_compositions_retain_their_owner(self):
        cases = (
            (
                "Whenever you cast a Spirit or Arcane spell, you may return "
                "this creature to its owner's hand.",
                "Creature — Spirit",
            ),
            (
                "{W}, {T}: Return this creature to its owner's hand and "
                "return target Griffin card from your graveyard to your "
                "hand. Activate only during your upkeep.",
                "Creature — Griffin",
            ),
        )
        for text, type_line in cases:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertNotIn(
                    FIXED_OWNER_ZONE_MOVE_CAPABILITY,
                    ir.faces[0].nodes[0].capability_dependencies,
                )

    def test_unsupported_public_zone_move_shapes_remain_residual(self):
        self.assertIsNone(
            public_zone_move_effect_template(
                "Exile up to one target card from a graveyard."
            )
        )
        unsupported = (
            "Exile target legendary creature card from a graveyard.",
            "Exile target Zombie card from a graveyard.",
            "Exile target card with mana value 3 from a graveyard.",
            "Exile all creatures with mana value 3 or less.",
            "Exile all creatures. Return them at the next end step.",
            "Return all creatures except legendary creatures to their owners' hands.",
            "Return all permanents of two colors of your choice to their owners' hands.",
            "Return all creatures from your graveyard to the battlefield.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                self.assertIsNone(public_zone_move_effect_template(text))
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_public_zone_move_dependencies_and_shape_mutations_fail_closed(self):
        templates = (
            public_zone_move_effect_template(
                "Exile target card from a graveyard."
            ),
            public_zone_move_effect_template(
                "Exile target creature card from a graveyard."
            ),
            public_zone_move_effect_template("Exile all creatures."),
        )
        self.assertTrue(all(template is not None for template in templates))
        for template in templates:
            assert template is not None
            dependencies = capability_dependencies_for_node(
                effects=template.effects,
                target_schema=template.target_schema,
                mechanic_ids=template.mechanics,
            )
            self.assertTrue(dependencies)
            effect = dict(template.effects[0])
            for malformed in (
                {**effect, "op": "open_zone_move"},
                {**effect, "extra": True},
            ):
                self.assertFalse(
                    capability_dependencies_for_node(
                        effects=(malformed,),
                        target_schema=template.target_schema,
                        mechanic_ids=template.mechanics,
                    )
                )

        for blocked in (
            "card.exile.public_graveyard",
            "zone.move.fixed_public_set",
            "variant.commander.zone_return",
            "zone.change.destination_replacement",
            "target.revalidate_resolution",
        ):
            with self.subTest(blocked=blocked):
                value = deepcopy(self.registry_value)
                row = next(
                    item for item in value["capabilities"] if item["id"] == blocked
                )
                row["status"] = "blocked"
                row["blockers"] = ["focused public-zone-move mutation"]
                registry = CapabilityRegistry(value)
                direct = self.compile(
                    "Exile target card from a graveyard.",
                    capabilities=registry,
                )
                mass = self.compile(
                    "Exile all creatures.",
                    capabilities=registry,
                )
                if blocked in {
                    "card.exile.public_graveyard",
                    "target.revalidate_resolution",
                }:
                    self.assertNotEqual("exact", direct.status)
                if blocked in {
                    "zone.move.fixed_public_set",
                    "variant.commander.zone_return",
                    "zone.change.destination_replacement",
                    "target.revalidate_resolution",
                }:
                    self.assertNotEqual("exact", mass.status)

        from common import without_direct_resolution_compiler
        with without_direct_resolution_compiler("public_zone_move_effect_template"):
            self.assertNotEqual(
                "exact",
                self.compile("Exile all creatures.").status,
            )

    def test_handlers_lower_only_closed_intents(self):
        context = ReadOnlyHandlerContext(
            actor="A",
            default_reason="public zone-move fixture",
            query=ReadOnlyRulesQuery(
                seats=("A", "B", "C", "D"),
                active_seats=("A", "B", "C", "D"),
                apnap_order=("B", "C", "D", "A"),
            ),
        )
        direct = public_zone_move_effect_template(
            "Exile target card from a graveyard."
        )
        mass = public_zone_move_effect_template("Exile all creatures.")
        assert direct is not None and mass is not None
        direct_plan = ExilePublicGraveyardCardHandler().lower(
            {"op": "exile_public_graveyard_card", "card": "B07"},
            context,
        )
        mass_plan = MovePublicZoneSetHandler().lower(mass.effects[0], context)
        self.assertIsInstance(
            direct_plan.intents[0], ExilePublicGraveyardCardIntent
        )
        self.assertIsInstance(mass_plan.intents[0], MovePublicZoneSetIntent)
        for malformed in (
            {"op": "move_public_zone_set", "source": "$source"},
            {**mass.effects[0], "source": True},
            {**mass.effects[0], "arbitrary": True},
        ):
            with self.assertRaises(SemanticNodeError):
                MovePublicZoneSetHandler().lower(malformed, context)


class _RuntimeBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "fixed-public-zone-moves.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT
                / "tests"
                / "fixtures"
                / "fixed-public-zone-move-cards.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls._prepared_rules_by_spell = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_spell.clear()
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, spell: str | None = None):
        mishra = copy.deepcopy(self.mishra)
        if spell is not None:
            next(
                entry for entry in mishra.entries if entry.board == "mainboard"
            ).name = spell
        prepared_rules = self._prepared_rules_by_spell.setdefault(spell, {})
        session = make_session(
            self.db,
            mishra,
            copy.deepcopy(self.zimone),
            players=4,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=prepared_rules,
        )
        keep_all(session)
        return reset_rules_fixture_session(session)

    @staticmethod
    def card(engine, seat: str, *, name: str | None = None, exclude=()):
        excluded = set(exclude)
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and card.object_id not in excluded
            and card.zone != "command"
            and card.is_card_object
            and (name is None or card.printed_name == name)
        )

    @staticmethod
    def commander(engine, seat: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat and card.is_commander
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

    def ready_activation(
        self,
        session,
        name: str,
        mana: dict[str, int],
        *,
        aura_target_ref: str | None = None,
    ):
        engine = session.engine
        source = self.card(engine, "A", name=name)
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            log=False,
            aura_target_ref=aura_target_ref,
        )
        engine.state.players["A"].mana_pool.update(mana)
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
        engine._issue_priority("A", hints)
        return source, action

    def pass_until_choice(self, session):
        for _ in range(32):
            decision = session.state.pending_decision
            if decision is not None and decision.kind != "priority":
                return decision
            principal = session.pending_principals()[0]
            result = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.fail("Zone-move choice was not reached")

    def resolve_all(self, session, *, apply_replacements: bool = True):
        for _ in range(100):
            decision = session.state.pending_decision
            if decision is not None and decision.kind == "replacement.order":
                principal = session.pending_principals()[0]
                projected = StateProjector(self.db, session.state)._decision(
                    principal
                )
                assert projected is not None
                options = projected["ctx"]["options"]
                selected = next(
                    option
                    for option in options
                    if bool(option.get("decline")) is (not apply_replacements)
                )
                payload = {
                    "action_id": "choose",
                    "replacement": selected["id"],
                }
                result = scenario.accepted_action(self, session.act, principal, payload)
                continue
            if decision is not None and decision.kind == "state.commander_zone":
                principal = session.pending_principals()[0]
                result = scenario.accepted_action(self, session.act,
                    principal,
                    {"a": "choose", "choice": "command"},
                )
                continue
            if session.state.stack:
                principals = session.pending_principals()
                self.assertTrue(principals)
                self.assertIsNotNone(decision)
                assert decision is not None
                self.assertEqual(
                    "priority",
                    decision.kind,
                    decision.to_dict(),
                )
                projected = StateProjector(
                    self.db,
                    session.state,
                )._decision(principals[0])
                self.assertIsNotNone(projected)
                assert projected is not None
                pass_action = next(
                    row
                    for row in projected["ctx"]["legal"]["actions"]
                    if row.get("action") == "pass"
                )
                result = scenario.accepted_action(self, session.act,
                    principals[0],
                    {"action_id": pass_action["id"]},
                )
                continue
            if decision is None:
                return
            if decision.kind == "priority" and not session.state.stack:
                return
            raise AssertionError(f"Unexpected pending decision {decision.kind}")
        self.fail("Resolution did not stabilize")

    def assert_replays(self, session, label: str):
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / label
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected, replay["final_state_hash"])


class FixedPublicZoneMoveRuntimeTests(_RuntimeBase):
    @classmethod
    def setUpClass(cls):
        cls.promotion_capabilities = load_default_capability_registry()
        super().setUpClass()

    def promote_fixture(self, engine, name: str):
        record = self.db.lookup(name)
        for program in engine.semantics.programs_for_oracle(record.oracle_id):
            engine.semantics.remove(program.key)
        return register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="trusted",
            capability_registry=self.promotion_capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )

    def test_original_blinding_light_registers_its_exact_tap_set(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry

        card = self.db.lookup('Blinding Light')
        semantics = SemanticRegistry()
        registry = load_default_capability_registry()
        profile = 'commander_review'
        register_generated_programs(
            self.db, semantics, (card,), capability_registry=registry, capability_profile=profile,
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        registered, = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual('trusted', registered.trust_level)
        program = compile_best_available_card_program(
            self.db, card, semantic_registry=semantics,
            capability_registry=registry, capability_profile=profile,
        )
        binding = bind_card_program_runtime(program, capability_registry=registry, profile=profile)
        self.assertTrue(binding['strict_capability_ready'], binding['blockers'])

    def test_actual_inundate_keeps_multicolored_blue_and_returns_borrowed_nonblue(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program

        session = self.session(7294172, spell='Inundate')
        engine = session.engine
        registry = load_default_capability_registry()
        profile = engine.state.config.review_profile
        card = self.db.lookup('Inundate')
        register_generated_programs(
            self.db, engine.semantics, (card,), capability_registry=registry, capability_profile=profile,
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        program = compile_best_available_card_program(
            self.db, card, semantic_registry=engine.semantics,
            capability_registry=registry, capability_profile=profile,
        )
        binding = bind_card_program_runtime(program, capability_registry=registry, profile=profile)
        self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
        blue = self.commander(engine, 'A')
        borrowed = self.card(engine, 'A', name='Goblin Welder')
        noncreature = self.card(engine, 'B', name='Sol Ring')
        engine.move_card(blue.object_id, 'battlefield', log=False)
        engine.move_card(borrowed.object_id, 'battlefield', controller='B', log=False)
        engine.move_card(noncreature.object_id, 'battlefield', log=False)
        self.assertEqual({'U', 'B', 'R'}, set(engine._effective_card_data(blue)['colors']))
        self.assertEqual('B', borrowed.controller)
        _, action = self.ready_spell(session, card.name, {'C': 3, 'U': 3})
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': action['id'], 'pay': 'auto'})
        self.resolve_all(session)
        self.assertEqual('battlefield', session.state.cards[blue.object_id].zone)
        self.assertEqual('battlefield', session.state.cards[noncreature.object_id].zone)
        self.assertIn(borrowed.object_id, session.state.players['A'].zones['hand'])
        self.assert_replays(session, 'inundate-nonblue-set')

    def test_public_tap_state_set_uses_current_query_stun_and_replays(self):
        session = self.session(7294171, spell="Fixed Public Tap Set Fixture")
        engine = session.engine
        self.promote_fixture(engine, "Fixed Public Tap Set Fixture")
        controlled = [
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.zone != "command"
            and card.printed_name != "Fixed Public Tap Set Fixture"
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        ][:2]
        self.assertEqual(2, len(controlled))
        opposing = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        for card in controlled:
            engine.move_card(
                card.object_id,
                "battlefield",
                controller="A",
                tapped=True,
                log=False,
            )
        engine.move_card(
            opposing.object_id,
            "battlefield",
            controller="B",
            tapped=True,
            log=False,
        )
        controlled[0].counters["stun"] = 1
        source, action = self.ready_spell(
            session,
            "Fixed Public Tap Set Fixture",
            {"C": 2, "U": 1},
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "pay": "manual",
                "payment": {"C": 2, "U": 1},
            },
        )
        self.resolve_all(session)
        self.assertEqual("graveyard", source.zone)
        self.assertTrue(controlled[0].tapped)
        self.assertEqual(0, controlled[0].counters.get("stun", 0))
        self.assertFalse(controlled[1].tapped)
        self.assertTrue(opposing.tapped)
        self.assert_replays(session, "fixed-public-tap-state-set-record")

    def test_graveyard_public_sets_enter_with_fixed_controller_and_tapped_policy(self):
        land_session = self.session(
            729418,
            spell="Fixed Graveyard Land Return Fixture",
        )
        land_engine = land_session.engine
        self.promote_fixture(
            land_engine,
            "Fixed Graveyard Land Return Fixture",
        )
        lands = [
            card
            for card in land_engine.state.cards.values()
            if card.owner == "A"
            and card.zone != "command"
            and "land"
            in land_engine._type_parts(
                str(land_engine._effective_card_data(card).get("type_line") or "")
            )[0]
        ][:2]
        self.assertEqual(2, len(lands))
        previous_logical_ids = {
            card.object_id: card.logical_object_id for card in lands
        }
        for card in lands:
            land_engine.move_card(card.object_id, "graveyard", log=False)
        source, action = self.ready_spell(
            land_session,
            "Fixed Graveyard Land Return Fixture",
            {"C": 3, "G": 1},
        )
        land_session.initial_checkpoint = checkpoint_envelope(land_engine.state)
        land_session.commands.clear()
        land_session.decisions.clear()
        cast = scenario.accepted_action(self, land_session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "pay": "manual",
                "payment": {"C": 3, "G": 1},
            },
        )
        self.resolve_all(land_session)
        self.assertEqual("graveyard", source.zone)
        for card in lands:
            self.assertEqual("battlefield", card.zone)
            self.assertEqual("A", card.controller)
            self.assertTrue(card.tapped)
            self.assertNotEqual(
                previous_logical_ids[card.object_id],
                card.logical_object_id,
            )
        self.assert_replays(land_session, "fixed-public-land-entry-record")

        creature_session = self.session(
            729419,
            spell="Fixed Graveyard Creature Entry Fixture",
        )
        creature_engine = creature_session.engine
        self.promote_fixture(
            creature_engine,
            "Fixed Graveyard Creature Entry Fixture",
        )
        creatures = []
        for seat in "BC":
            creature = next(
                card
                for card in creature_engine.state.cards.values()
                if card.owner == seat
                and card.zone != "command"
                and "creature"
                in creature_engine._type_parts(
                    str(
                        creature_engine._effective_card_data(card).get(
                            "type_line"
                        )
                        or ""
                    )
                )[0]
            )
            creature_engine.move_card(
                creature.object_id,
                "graveyard",
                log=False,
            )
            creatures.append(creature)
        source, action = self.ready_spell(
            creature_session,
            "Fixed Graveyard Creature Entry Fixture",
            {"C": 5, "B": 1},
        )
        creature_session.initial_checkpoint = checkpoint_envelope(
            creature_engine.state
        )
        creature_session.commands.clear()
        creature_session.decisions.clear()
        cast = scenario.accepted_action(self, creature_session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "pay": "manual",
                "payment": {"C": 5, "B": 1},
            },
        )
        self.resolve_all(creature_session)
        self.assertEqual("graveyard", source.zone)
        for creature in creatures:
            self.assertEqual("battlefield", creature.zone)
            self.assertEqual("A", creature.controller)
            self.assertFalse(creature.tapped)
        self.assert_replays(
            creature_session,
            "fixed-public-creature-entry-record",
        )

    def test_private_hand_entry_is_projected_revalidated_and_replays(self):
        session = self.session(729420, spell="Fixed Hand Entry Fixture")
        engine = session.engine
        self.promote_fixture(engine, "Fixed Hand Entry Fixture")
        candidate = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.printed_name != "Fixed Hand Entry Fixture"
            and card.zone != "command"
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        engine.move_card(candidate.object_id, "hand", log=False)
        previous_logical_id = candidate.logical_object_id
        _source, action = self.ready_activation(
            session,
            "Fixed Hand Entry Fixture",
            {"C": 1},
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        activated = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "pay": "manual",
                "payment": {"C": 1},
            },
        )
        self.pass_until_choice(session)
        self.assertEqual(["pilot:A"], session.pending_principals())
        actor_decision = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertIsNotNone(actor_decision)
        assert actor_decision is not None
        self.assertIn(candidate.ref, json.dumps(actor_decision))
        opponent_packet = json.dumps(session.packet("pilot:B", full=True))
        self.assertNotIn(candidate.ref, opponent_packet)
        self.assertNotIn(candidate.object_id, opponent_packet)
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "card": candidate.ref},
        )
        self.resolve_all(session)
        self.assertEqual("battlefield", candidate.zone)
        self.assertEqual("A", candidate.controller)
        self.assertFalse(candidate.tapped)
        self.assertNotEqual(previous_logical_id, candidate.logical_object_id)
        self.assert_replays(session, "fixed-private-hand-entry-record")

    def test_private_hand_entry_rejects_stale_selection_without_mutation(self):
        session = self.session(729421, spell="Fixed Hand Entry Fixture")
        engine = session.engine
        self.promote_fixture(engine, "Fixed Hand Entry Fixture")
        candidate = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.printed_name != "Fixed Hand Entry Fixture"
            and card.zone != "command"
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        engine.move_card(candidate.object_id, "hand", log=False)
        _source, action = self.ready_activation(
            session,
            "Fixed Hand Entry Fixture",
            {"C": 1},
        )
        activated = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "pay": "manual",
                "payment": {"C": 1},
            },
        )
        self.pass_until_choice(session)
        engine.move_card(candidate.object_id, "graveyard", log=False)
        before = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {"action_id": "choose", "card": candidate.ref},
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_targeted_effect_then_private_hand_choice_revalidates_and_replays(self):
        session = self.session(
            729422,
            spell="Generic Target Then Hand Entry Fixture",
        )
        engine = session.engine
        self.promote_fixture(engine, "Generic Target Then Hand Entry Fixture")
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and "artifact"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        land = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.zone != "command"
            and "land"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        engine.move_card(land.object_id, "hand", log=False)
        source, action = self.ready_spell(
            session,
            "Generic Target Then Hand Entry Fixture",
            {"C": 1, "G": 1},
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 1, "G": 1},
            },
        )
        self.pass_until_choice(session)
        self.assertEqual("graveyard", target.zone)
        self.assertEqual("hand", land.zone)
        actor_decision = StateProjector(self.db, engine.state)._decision(
            "pilot:A"
        )
        self.assertIsNotNone(actor_decision)
        assert actor_decision is not None
        self.assertIn(land.ref, json.dumps(actor_decision))
        opponent_packet = json.dumps(session.packet("pilot:B", full=True))
        self.assertNotIn(land.ref, opponent_packet)
        self.assertNotIn(land.object_id, opponent_packet)
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "card": land.ref},
        )
        self.resolve_all(session)
        self.assertEqual("battlefield", land.zone)
        self.assertEqual("A", land.controller)
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(
            session,
            "target-then-private-hand-entry-record",
        )

        stale = self.session(
            729423,
            spell="Generic Target Then Hand Entry Fixture",
        )
        stale_engine = stale.engine
        self.promote_fixture(
            stale_engine,
            "Generic Target Then Hand Entry Fixture",
        )
        stale_target = next(
            card
            for card in stale_engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and "artifact"
            in stale_engine._type_parts(
                str(
                    stale_engine._effective_card_data(card).get("type_line")
                    or ""
                )
            )[0]
        )
        stale_engine.move_card(
            stale_target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        stale_land = next(
            card
            for card in stale_engine.state.cards.values()
            if card.owner == "A"
            and card.zone != "command"
            and "land"
            in stale_engine._type_parts(
                str(
                    stale_engine._effective_card_data(card).get("type_line")
                    or ""
                )
            )[0]
        )
        stale_engine.move_card(stale_land.object_id, "hand", log=False)
        stale_source, stale_action = self.ready_spell(
            stale,
            "Generic Target Then Hand Entry Fixture",
            {"C": 1, "G": 1},
        )
        cast = scenario.accepted_action(self, stale.act,
            "pilot:A",
            {
                "action_id": stale_action["id"],
                "targets": [stale_target.ref],
                "pay": "manual",
                "payment": {"C": 1, "G": 1},
            },
        )
        stale_engine.move_card(stale_target.object_id, "hand", log=False)
        stale.initial_checkpoint = checkpoint_envelope(stale_engine.state)
        stale.commands.clear()
        stale.decisions.clear()
        self.resolve_all(stale)
        self.assertEqual("hand", stale_target.zone)
        self.assertEqual("hand", stale_land.zone)
        self.assertEqual("graveyard", stale_source.zone)
        self.assert_replays(
            stale,
            "stale-target-before-private-hand-entry-record",
        )

    def test_jirina_graveyard_trigger_and_protection_activation_replay(self):
        session = self.session(729410)
        engine = session.engine
        record = self.db.lookup("Jirina, Dauntless General")
        registration = register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=load_default_capability_registry(),
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
        )
        self.assertEqual(2, registration["programs_generated"])
        programs = engine.semantics.programs_for_oracle(record.oracle_id)
        trigger = next(
            program
            for program in programs
            if program.event == "permanent.enter.self"
        )
        activation = next(
            program for program in programs if program.event == "activate"
        )
        self.assertEqual(
            {
                "target.revalidate_resolution",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
                "zone.move.fixed_public_set",
            },
            set(trigger.capability_dependencies),
        )
        self.assertGreaterEqual(
            set(activation.capability_dependencies),
            {
                "activation.source_zone_change.fixed",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "permanent.indestructible.ordinary",
                "target.protection.hexproof_permanent",
            },
        )

        jirina = CardInstance(
            object_id="fixture:jirina",
            ref="A-JIRINA",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[jirina.object_id] = jirina
        engine.state.players["A"].zones["battlefield"].append(
            jirina.object_id
        )
        human_ref = engine.create_token(
            "A",
            name="Human witness",
            characteristics={
                "type_line": "Token Creature — Human",
                "power": "1",
                "toughness": "1",
            },
            reason="Jirina interaction witness",
        )[0]
        human = engine._resolve_object(
            "A", human_ref, zones={"battlefield"}
        )
        nonhuman_ref = engine.create_token(
            "A",
            name="Non-Human witness",
            characteristics={
                "type_line": "Token Creature — Spirit",
                "power": "1",
                "toughness": "1",
            },
            reason="Jirina exclusion witness",
        )[0]
        nonhuman = engine._resolve_object(
            "A", nonhuman_ref, zones={"battlefield"}
        )
        graveyard_cards = []
        for _ in range(2):
            card = self.card(
                engine,
                "B",
                exclude=(value.object_id for value in graveyard_cards),
            )
            engine.move_card(card.object_id, "graveyard", log=False)
            graveyard_cards.append(card)

        start_precombat_main(engine)
        engine.state.stack.append(
            StackItem(
                stack_id="jirina-entry-trigger",
                ref="S-JIRINA-ENTRY",
                kind="triggered_ability",
                controller="A",
                label=trigger.label,
                semantic_key=trigger.key,
                source_object_id=jirina.object_id,
                targets=["B"],
                visibility=list(engine.seats),
                context={
                    "event": "permanent.enter.self",
                    "source_logical_object_id": jirina.logical_object_id,
                },
            )
        )
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        action = next(
            row
            for row in engine._priority_action_hints("A")["actions"]
            if row.get("source") == jirina.ref
            and row.get("ability") == "ab2"
        )
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"]})
        self.assertEqual("graveyard", jirina.zone)
        for iteration in range(24):
            if not session.state.stack:
                break
            decision = session.state.pending_decision
            principals = session.pending_principals()
            self.assertTrue(principals)
            self.assertIsNotNone(decision)
            if decision.kind == "arbiter.resolve":
                stack_program = engine.semantics.get(
                    engine.state.stack[-1].semantic_key
                )
                self.assertIsNotNone(stack_program)
                resolved = scenario.accepted_action(self, session.act,
                    "arbiter",
                    {
                        "action_id": "resolve",
                        "effects": stack_program.effects,
                    },
                )
                continue
            self.assertEqual(
                "priority",
                decision.kind,
                (iteration, decision.to_dict()),
            )
            projected = StateProjector(self.db, session.state)._decision(
                principals[0]
            )
            self.assertIsNotNone(projected)
            pass_action = next(
                row
                for row in projected["ctx"]["legal"]["actions"]
                if row.get("action") == "pass"
            )
            result = session.act(
                principals[0], {"action_id": pass_action["id"]}
            )
            self.assertTrue(
                result.ok,
                (iteration, decision.to_dict(), result.summary),
            )
        else:
            self.fail("Jirina interaction stack did not stabilize")

        human_keywords = set(engine._effective_card_data(human)["keywords"])
        self.assertGreaterEqual(
            human_keywords, {"Hexproof", "Indestructible"}
        )
        self.assertNotIn(
            "Hexproof", engine._effective_card_data(nonhuman)["keywords"]
        )
        self.assertEqual("graveyard", jirina.zone)
        self.assertTrue(
            all(card.zone == "exile" for card in graveyard_cards)
        )
        self.assertFalse(engine.state.players["B"].zones["graveyard"])
        self.assert_replays(session, "jirina-public-set-protection-record")

    def test_target_graveyard_exile_revalidates_and_replays(self):
        session = self.session(729401, spell="Public Grave Exile")
        engine = session.engine
        target = self.card(engine, "B")
        engine.move_card(target.object_id, "graveyard", log=False)
        source, action = self.ready_spell(
            session, "Public Grave Exile", {"B": 1}
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"B": 1},
            },
        )
        self.resolve_all(session)
        self.assertEqual("exile", target.zone)
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session, "public-graveyard-exile-record")

    def test_target_graveyard_exile_rejects_stale_target_and_replays(self):
        session = self.session(729409, spell="Public Grave Exile")
        engine = session.engine
        target = self.card(engine, "B")
        engine.move_card(target.object_id, "graveyard", log=False)
        source, action = self.ready_spell(
            session, "Public Grave Exile", {"B": 1}
        )
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"B": 1},
            },
        )

        engine.move_card(target.object_id, "hand", log=False)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.resolve_all(session)

        self.assertEqual("hand", target.zone)
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session, "stale-public-graveyard-exile-record")

    def test_typed_graveyard_exile_advertises_and_replays(self):
        session = self.session(729408, spell="Public Creature Grave Exile")
        engine = session.engine
        creature = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and card.is_card_object
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        noncreature = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and card.is_card_object
            and card.object_id != creature.object_id
            and "creature"
            not in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        engine.move_card(creature.object_id, "graveyard", log=False)
        engine.move_card(noncreature.object_id, "graveyard", log=False)
        source, action = self.ready_spell(
            session,
            "Public Creature Grave Exile",
            {"B": 1},
        )
        legal_refs = set(action["target_schema"]["legal_refs"])
        self.assertIn(creature.ref, legal_refs)
        self.assertNotIn(noncreature.ref, legal_refs)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [creature.ref],
                "pay": "manual",
                "payment": {"B": 1},
            },
        )
        self.resolve_all(session)
        self.assertEqual("exile", creature.zone)
        self.assertEqual("graveyard", noncreature.zone)
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session, "typed-public-graveyard-exile-record")

    def test_mass_zone_moves_use_apnap_replacements_and_replay(self):
        session = self.session(729402, spell="Fixed Public Return")
        engine = session.engine
        self.promote_fixture(engine, "Fixed Public Return")
        commanders = []
        for seat in ("A", "B", "C", "D"):
            commander = self.commander(engine, seat)
            engine.move_card(
                commander.object_id,
                "battlefield",
                controller=seat,
                log=False,
            )
            commanders.append(commander)
        source, action = self.ready_spell(
            session, "Fixed Public Return", {"C": 3, "U": 1}
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [],
                "pay": "manual",
                "payment": {"C": 3, "U": 1},
            },
        )
        self.resolve_all(session, apply_replacements=True)
        self.assertTrue(all(card.zone == "command" for card in commanders))
        self.assertEqual("graveyard", source.zone)
        replacement_choosers = [
            event.actor
            for event in engine.state.events
            if event.code == "decision.response"
        ]
        self.assertTrue({"A", "B", "C", "D"}.issubset(replacement_choosers))
        self.assert_replays(session, "fixed-public-return-record")

    def test_public_zone_move_privacy_and_stale_identity_roll_back(self):
        session = self.session(729403)
        engine = session.engine
        target = self.card(engine, "B")
        engine.move_card(target.object_id, "graveyard", log=False)
        before = authoritative_state_hash(engine.state)
        target.object_kind = "token"
        with self.assertRaises(PublicZoneMoveError):
            from quorune.public_zone_moves import exile_public_graveyard_card

            exile_public_graveyard_card(
                engine,
                target.ref,
                actor="A",
                reason="stale noncard witness",
            )
        target.object_kind = "card"
        self.assertEqual(before, authoritative_state_hash(engine.state))

        creature = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "C"
            and card.zone != "command"
            and card.is_card_object
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        engine.move_card(
            creature.object_id,
            "battlefield",
            controller="C",
            log=False,
        )
        spec = PublicZoneMoveSetSpec(
            query=ObjectQuerySpec(
                zones=("battlefield",), types_all=("creature",)
            ),
            origin=PublicZoneOrigin.BATTLEFIELD,
            destination=PublicZoneDestination.OWNER_HAND,
        )
        resolve_public_zone_move_set(
            engine,
            actor="A",
            spec=spec,
            reason="privacy witness",
        )
        for seat in ("A", "B", "C", "D"):
            rendered = json.dumps(
                StateProjector(self.db, engine.state)._snapshot(f"pilot:{seat}"),
                sort_keys=True,
            )
            self.assertNotIn("logical_object_id", rendered)
            self.assertNotIn(creature.object_id, rendered)

    def test_fixed_owner_face_up_exile_target_filters_face_down_card(self):
        session = self.session(7294101, spell="Face Up Exile Move Fixture")
        engine = session.engine
        face_up = self.card(engine, "B")
        face_down = self.card(
            engine,
            "C",
            exclude=(face_up.object_id,),
        )
        engine.move_card(face_up.object_id, "exile", log=False)
        engine.move_card(face_down.object_id, "exile", log=False)
        face_down.face_down = True
        self.promote_fixture(engine, "Face Up Exile Move Fixture")
        source, action = self.ready_spell(
            session,
            "Face Up Exile Move Fixture",
            {"W": 1},
        )
        legal_refs = action["target_schema"]["legal_refs"]
        self.assertIn(face_up.ref, legal_refs)
        self.assertNotIn(face_down.ref, legal_refs)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [face_up.ref],
                "pay": "manual",
                "payment": {"W": 1},
            },
        )
        self.resolve_all(session)
        self.assertEqual("graveyard", face_up.zone)
        self.assertEqual("B", face_up.owner)
        self.assertEqual("exile", face_down.zone)
        self.assertTrue(face_down.face_down)
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session, "fixed-owner-face-up-exile-record")

    def test_fixed_owner_library_positions_target_revalidation_and_replay(self):
        session = self.session(729411, spell="Owner Library Move Fixture")
        engine = session.engine
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "C"
            and card.zone != "command"
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        self.promote_fixture(engine, "Owner Library Move Fixture")
        source, action = self.ready_spell(
            session,
            "Owner Library Move Fixture",
            {"C": 1, "U": 1},
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 1, "U": 1},
            },
        )
        engine.change_control(target.object_id, "D", reason="owner-zone witness")
        engine.permissions.invalidate_current()
        priority_player = engine.state.priority_player
        engine.state.pending_decision = None
        engine._issue_priority(priority_player)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.resolve_all(session)
        self.assertEqual("library", target.zone)
        self.assertEqual("C", target.owner)
        self.assertEqual(
            target.object_id,
            engine.state.players["C"].zones["library"][-1],
        )
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session, "fixed-owner-library-target-record")

        stale = self.session(729412, spell="Owner Library Move Fixture")
        stale_engine = stale.engine
        stale_target = next(
            card
            for card in stale_engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and "creature"
            in stale_engine._type_parts(
                str(stale_engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        stale_engine.move_card(
            stale_target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        self.promote_fixture(stale_engine, "Owner Library Move Fixture")
        _stale_source, stale_action = self.ready_spell(
            stale,
            "Owner Library Move Fixture",
            {"C": 1, "U": 1},
        )
        accepted = scenario.accepted_action(self, stale.act,
            "pilot:A",
            {
                "action_id": stale_action["id"],
                "targets": [stale_target.ref],
                "pay": "manual",
                "payment": {"C": 1, "U": 1},
            },
        )
        stale_engine.move_card(stale_target.object_id, "exile", log=False)
        stale_engine.move_card(
            stale_target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        stale_engine.permissions.invalidate_current()
        priority_player = stale_engine.state.priority_player
        stale_engine.state.pending_decision = None
        stale_engine._issue_priority(priority_player)
        stale.initial_checkpoint = checkpoint_envelope(stale_engine.state)
        stale.commands.clear()
        stale.decisions.clear()
        self.resolve_all(stale)
        self.assertEqual("battlefield", stale_target.zone)
        self.assert_replays(stale, "stale-fixed-owner-library-target-record")

        recycle = self.session(
            729413,
            spell="Owner Graveyard Recycler Fixture",
        )
        recycle_engine = recycle.engine
        recycle_target = self.card(recycle_engine, "B")
        recycle_engine.move_card(
            recycle_target.object_id,
            "graveyard",
            log=False,
        )
        self.promote_fixture(
            recycle_engine,
            "Owner Graveyard Recycler Fixture",
        )
        recycler, recycle_action = self.ready_activation(
            recycle,
            "Owner Graveyard Recycler Fixture",
            {"C": 2},
        )
        self.assertIn(
            recycle_target.ref,
            recycle_action["target_schema"]["legal_refs"],
        )
        recycle.initial_checkpoint = checkpoint_envelope(recycle_engine.state)
        recycle.commands.clear()
        recycle.decisions.clear()
        activated = scenario.accepted_action(self, recycle.act,
            "pilot:A",
            {
                "action_id": recycle_action["id"],
                "targets": [recycle_target.ref],
                "pay": "manual",
                "payment": {"C": 2},
            },
        )
        self.resolve_all(recycle)
        self.assertTrue(recycler.tapped)
        self.assertEqual("library", recycle_target.zone)
        self.assertEqual(
            recycle_target.object_id,
            recycle_engine.state.players["B"].zones["library"][0],
        )
        self.assert_replays(recycle, "fixed-owner-graveyard-bottom-record")

    def test_fixed_owner_source_attachment_and_choice_lifecycle(self):
        source_session = self.session(729414, spell="Owner Self Return Fixture")
        source_engine = source_session.engine
        self.promote_fixture(source_engine, "Owner Self Return Fixture")
        source, action = self.ready_activation(
            source_session,
            "Owner Self Return Fixture",
            {"U": 1},
        )
        activated = scenario.accepted_action(self, source_session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "pay": "manual",
                "payment": {"U": 1},
            },
        )
        source_engine.move_card(source.object_id, "exile", log=False)
        source_engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        source_session.initial_checkpoint = checkpoint_envelope(
            source_engine.state
        )
        source_session.commands.clear()
        source_session.decisions.clear()
        self.resolve_all(source_session)
        self.assertEqual("battlefield", source.zone)
        self.assert_replays(source_session, "fixed-owner-source-incarnation")

        attachment_session = self.session(
            729415,
            spell="Owner Attachment Return Fixture",
        )
        attachment_engine = attachment_session.engine
        target = next(
            card
            for card in attachment_engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and "creature"
            in attachment_engine._type_parts(
                str(
                    attachment_engine._effective_card_data(card).get(
                        "type_line"
                    )
                    or ""
                )
            )[0]
        )
        attachment_engine.move_card(
            target.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        self.promote_fixture(
            attachment_engine,
            "Owner Attachment Return Fixture",
        )
        aura, attachment_action = self.ready_activation(
            attachment_session,
            "Owner Attachment Return Fixture",
            {},
            aura_target_ref=target.ref,
        )
        attachment_session.initial_checkpoint = checkpoint_envelope(
            attachment_engine.state
        )
        attachment_session.commands.clear()
        attachment_session.decisions.clear()
        activated = scenario.accepted_action(self, attachment_session.act,
            "pilot:A",
            {"action_id": attachment_action["id"]},
        )
        self.assertEqual("graveyard", aura.zone)
        self.resolve_all(attachment_session)
        self.assertEqual("hand", target.zone)
        self.assertEqual("B", target.owner)
        self.assert_replays(
            attachment_session,
            "fixed-owner-attachment-lki-record",
        )

        choice_session = self.session(
            729416,
            spell="Controller Choice Return Fixture",
        )
        choice_engine = choice_session.engine
        land = next(
            card
            for card in choice_engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and "land"
            in choice_engine._type_parts(
                str(choice_engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        choice_engine.move_card(
            land.object_id,
            "battlefield",
            controller="A",
            tapped=True,
            log=False,
        )
        self.promote_fixture(
            choice_engine,
            "Controller Choice Return Fixture",
        )
        _choice_source, choice_action = self.ready_activation(
            choice_session,
            "Controller Choice Return Fixture",
            {"G": 1},
        )
        choice_session.initial_checkpoint = checkpoint_envelope(
            choice_engine.state
        )
        choice_session.commands.clear()
        choice_session.decisions.clear()
        activated = scenario.accepted_action(self, choice_session.act,
            "pilot:A",
            {
                "action_id": choice_action["id"],
                "pay": "manual",
                "payment": {"G": 1},
            },
        )
        self.pass_until_choice(choice_session)
        chosen = scenario.accepted_action(self, choice_session.act,
            "pilot:A",
            {"action_id": "choose", "cards": [land.ref]},
        )
        self.resolve_all(choice_session)
        self.assertEqual("hand", land.zone)
        self.assertEqual("B", land.owner)
        self.assert_replays(choice_session, "fixed-owner-controller-choice")

    def test_fixed_owner_equipment_return_composes_with_equip(self):
        session = self.session(
            7294161,
            spell="Owner Equipment Return Fixture",
        )
        engine = session.engine
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and card.zone != "command"
            and "creature"
            in engine._type_parts(
                str(engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        self.promote_fixture(engine, "Owner Equipment Return Fixture")
        equipment = self.card(
            engine,
            "A",
            name="Owner Equipment Return Fixture",
        )
        engine.move_card(
            equipment.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.state.players["A"].mana_pool["C"] = 2
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        hints = engine._priority_action_hints("A")
        actions = [
            row
            for row in hints["actions"]
            if row.get("source") == equipment.ref
            and str(row.get("id") or "").startswith("activate:")
        ]
        equip_action = next(
            row
            for row in actions
            if target.ref
            in row.get("target_schema", {}).get("legal_refs", ())
        )
        engine._issue_priority("A", hints)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        equipped = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": equip_action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 1},
            },
        )
        self.resolve_all(session)
        self.assertEqual(target.object_id, equipment.attached_to)

        decision = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual("priority", decision["kind"])
        return_action = next(
            row
            for row in decision["ctx"]["legal"]["actions"]
            if row.get("source") == equipment.ref
            and str(row.get("id") or "").startswith("activate:")
            and not row.get("target_schema", {}).get("legal_refs")
        )
        returned = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": return_action["id"],
                "pay": "manual",
                "payment": {"C": 1},
            },
        )
        self.resolve_all(session)
        self.assertEqual("hand", equipment.zone)
        self.assertEqual("A", equipment.owner)
        self.assertIsNone(equipment.attached_to)
        self.assert_replays(session, "fixed-owner-equipment-return-record")

    def test_fixed_owner_modal_move_and_player_target_both_execute(self):
        move_session = self.session(
            7294162,
            spell="Owner Modal Move Fixture",
        )
        move_engine = move_session.engine
        creature = next(
            card
            for card in move_engine.state.cards.values()
            if card.owner == "C"
            and card.zone != "command"
            and "creature"
            in move_engine._type_parts(
                str(move_engine._effective_card_data(card).get("type_line") or "")
            )[0]
        )
        move_engine.move_card(
            creature.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        self.promote_fixture(move_engine, "Owner Modal Move Fixture")
        move_source, move_action = self.ready_spell(
            move_session,
            "Owner Modal Move Fixture",
            {"C": 1, "U": 1, "R": 1},
        )
        schema = move_action["target_schema"]
        self.assertEqual(["mode_1", "mode_2"], schema["legal_modes"])
        self.assertIn(
            creature.ref,
            schema["mode_schemas"]["mode_1"]["groups"][0]["legal_refs"],
        )
        self.assertIn(
            "B",
            schema["mode_schemas"]["mode_2"]["groups"][0]["legal_refs"],
        )
        move_session.initial_checkpoint = checkpoint_envelope(move_engine.state)
        move_session.commands.clear()
        move_session.decisions.clear()
        cast = scenario.accepted_action(self, move_session.act,
            "pilot:A",
            {
                "action_id": move_action["id"],
                "modes": ["mode_1"],
                "targets": [creature.ref],
                "pay": "manual",
                "payment": {"C": 1, "U": 1, "R": 1},
            },
        )
        self.resolve_all(move_session)
        self.assertEqual("library", creature.zone)
        self.assertEqual("C", creature.owner)
        self.assertEqual(
            creature.object_id,
            move_engine.state.players["C"].zones["library"][-1],
        )
        self.assertEqual("graveyard", move_source.zone)
        self.assert_replays(move_session, "fixed-owner-modal-move-record")

        damage_session = self.session(
            7294163,
            spell="Owner Modal Move Fixture",
        )
        damage_engine = damage_session.engine
        self.promote_fixture(damage_engine, "Owner Modal Move Fixture")
        damage_source, damage_action = self.ready_spell(
            damage_session,
            "Owner Modal Move Fixture",
            {"C": 1, "U": 1, "R": 1},
        )
        life_before = damage_engine.state.players["B"].life
        damage_session.initial_checkpoint = checkpoint_envelope(
            damage_engine.state
        )
        damage_session.commands.clear()
        damage_session.decisions.clear()
        cast = scenario.accepted_action(self, damage_session.act,
            "pilot:A",
            {
                "action_id": damage_action["id"],
                "modes": ["mode_2"],
                "targets": ["B"],
                "pay": "manual",
                "payment": {"C": 1, "U": 1, "R": 1},
            },
        )
        self.resolve_all(damage_session)
        self.assertEqual(life_before - 2, damage_engine.state.players["B"].life)
        self.assertEqual("graveyard", damage_source.zone)
        self.assert_replays(damage_session, "fixed-owner-modal-damage-record")

    def test_fixed_owner_zone_move_commander_replacement_and_projection(self):
        session = self.session(729417, spell="Each Player Return Fixture")
        engine = session.engine
        selected: dict[str, CardInstance] = {}
        for seat in "ACD":
            creature = next(
                card
                for card in engine.state.cards.values()
                if card.owner == seat
                and card.zone != "command"
                and "creature"
                in engine._type_parts(
                    str(engine._effective_card_data(card).get("type_line") or "")
                )[0]
            )
            engine.move_card(
                creature.object_id,
                "battlefield",
                controller=seat,
                log=False,
            )
            selected[seat] = creature
        commander = self.commander(engine, "B")
        engine.move_card(
            commander.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        selected["B"] = commander
        self.promote_fixture(engine, "Each Player Return Fixture")
        source, action = self.ready_spell(
            session,
            "Each Player Return Fixture",
            {"U": 1},
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "pay": "manual",
                "payment": {"U": 1},
            },
        )
        self.pass_until_choice(session)
        for index, seat in enumerate("ABCD"):
            self.assertEqual(f"pilot:{seat}", session.pending_principals()[0])
            chosen = scenario.accepted_action(self, session.act,
                f"pilot:{seat}",
                {"action_id": "choose", "cards": [selected[seat].ref]},
            )
            if index < 3:
                self.assertTrue(
                    all(card.zone == "battlefield" for card in selected.values())
                )
        self.resolve_all(session, apply_replacements=True)
        self.assertEqual("command", commander.zone)
        for seat in "ACD":
            self.assertEqual("hand", selected[seat].zone)
        self.assertEqual("graveyard", source.zone)
        for seat in "ABCD":
            rendered = json.dumps(
                StateProjector(self.db, engine.state)._snapshot(f"pilot:{seat}"),
                sort_keys=True,
            )
            self.assertTrue(
                all(card.object_id not in rendered for card in selected.values())
            )
            self.assertNotIn("logical_object_id", rendered)
        self.assert_replays(session, "fixed-owner-each-player-choice-record")


class CommanderZoneMoveRuntimeTests(_RuntimeBase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from test_composition_commander_departure import build_commander_departure_db

        # Keep the small, identical four-seat decks independent of the historical replay deck.
        cls.legacy_db = cls.db
        build_commander_departure_db(cls, Path(cls.temporary.name))
        cls.command_db, cls.db = cls.db, cls.legacy_db

    @classmethod
    def tearDownClass(cls):
        cls.command_db.close()
        super().tearDownClass()

    def _table(self, *, owners="B", target="B", seed=903901):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        self.db = self.command_db
        game = H.session(self, seed)
        game.state.turn_history.departure_history_version = 1
        game.state.turn_history.arrival_history_version = 1
        spell = H.add(self, game.engine, COMMAND_NAME, zone="hand", ref="RETURN_SET")
        for owner in owners:
            commander = self.commander(game.engine, owner)
            game.engine.move_card(commander.object_id, "battlefield", controller=target, log=False)
            # All seats use the same legendary fixture. Avoid the legend rule on borrowed siblings.
            if len(owners) > 1 and owner != target:
                commander.face_down = True
        return game, spell

    def _offer(self, game, spell, *, mana=None, turn="A"):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        offer = H.ready(self, game, spell, {"C": 2, "U": 1} if mana is None else mana)
        game.state.active_player = turn
        H.checkpoint(self, game)
        return offer

    def _cast_set(self, game, spell, *, target="B", turn="A"):
        offer = self._offer(game, spell, turn=turn)
        payload = {"action_id": offer["id"], "pay": "auto", "targets": [target]}
        scenario.accepted_action(self, game.act, "pilot:A", payload)
        self.assertEqual([target], list(game.state.stack[-1].targets))
        return payload

    def _finish_set(self, game):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        self.assertIsNone(H.resolve(self, game))
        self.assertFalse(game.state.stack)

    def _deny(self, game, actor, payload):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + actor, payload)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _board(self, game, name, *, owner="B", ref=None, zone="battlefield"):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        return H.add(self, game.engine, name, seat=owner, ref=ref, zone=zone)

    def _designate(self, game, card):
        from quorune.commander import commander_designation_id

        ids = list(game.state.commander_oracle_ids[card.owner])
        ids.append(card.oracle_id)
        game.state.commander_oracle_ids[card.owner] = ids
        card.is_commander = True
        card.commander_designation_id = commander_designation_id(card.owner, len(ids))

    def _hand(self, game, seat="A"):
        return tuple(game.state.players[seat].zones["hand"])

    def test_commandset_priority_and_payment(self):
        for turn in "AC":
            with self.subTest(turn=turn):
                game, spell = self._table()
                if turn == "C":
                    from test_composition_commander_departure import CompositionCommanderDepartureTests as M
                    other = self._board(game, "Ornithopter", owner="C", zone="hand")
                    M.priority(self, game, "C", {})
                    M.cast(self, game, "C", other)
                    self.assertEqual(1, len(game.state.stack))
                self._cast_set(game, spell, turn=turn)
                self.assertEqual(1 + int(turn == "C"), len(game.state.stack))
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual("stack", spell.zone)
                self._finish_set(game)
                self.assertEqual("graveyard", spell.zone)
                if turn == "C":
                    self.assertEqual("battlefield", other.zone)

    def test_commandset_wrong_mana_and_timing(self):
        from test_composition_commander_departure import CompositionCommanderDepartureTests as M

        game, spell = self._table()
        for mana in ({"C": 3}, {"C": 1, "U": 1}):
            M.priority(self, game, "A", mana)
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            self.assertFalse(any(a.get("card") == spell.ref for a in actions))
        offer = self._offer(game, spell)
        payload = {"action_id": offer["id"], "targets": ["B"], "pay": "auto"}
        self._deny(game, "B", payload)
        self._deny(game, "A", {**payload, "pay": "manual", "payment": {"C": 1}})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "pass"})
        self._deny(game, "A", payload)

    def test_commandset_countered_spell(self):
        game, spell = self._table()
        self._cast_set(game, spell)
        before = self._hand(game)
        game.engine._counter_stack_item(game.state.stack[-1].ref, reason="Counter response")
        self._finish_set(game)
        self.assertEqual(before, self._hand(game))
        self.assertEqual("graveyard", spell.zone)
        self.assertEqual("battlefield", self.commander(game.engine, "B").zone)

    def test_commandset_commander_shields_ignored(self):
        game, spell = self._table()
        commander = self.commander(game.engine, "B")
        commander.temporary_keywords.extend(["Hexproof", "Protection from blue", "Shroud"])
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertEqual("command", commander.zone)
        self.assertFalse(commander.temporary_keywords)

    def test_commandset_departed_or_illegal_target(self):
        for eliminate in (False, True):
            with self.subTest(eliminate=eliminate):
                game, spell = self._table()
                self._cast_set(game, spell)
                before = self._hand(game)
                if eliminate:
                    game.engine._eliminate_players(["B"], reason="Departure during response")
                else:
                    self._board(game, "True Believer")
                self._finish_set(game)
                self.assertEqual(before, self._hand(game))
                if not eliminate:
                    self.assertEqual("battlefield", self.commander(game.engine, "B").zone)
                self.assertEqual("graveyard", spell.zone)

    def test_commandset_changing_control_and_arrivals(self):
        game, spell = self._table()
        b, c, d = (self.commander(game.engine, seat) for seat in "BCD")
        game.engine.move_card(c.object_id, "battlefield", controller="C", log=False)
        self._cast_set(game, spell)
        game.engine.change_control(b.object_id, "C")
        game.engine.change_control(c.object_id, "B")
        game.engine.move_card(d.object_id, "battlefield", controller="B", log=False)
        d.face_down = True
        self._finish_set(game)
        self.assertEqual(("battlefield", "C"), (b.zone, b.controller))
        self.assertEqual(("command", "command"), (c.zone, d.zone))

    def test_commandset_blink_or_departure(self):
        game, spell = self._table(owners="BC")
        b, c = (self.commander(game.engine, s) for s in "BC")
        self._cast_set(game, spell)
        old = b.logical_object_id
        for card in (b, c):
            game.engine.move_card(card.object_id, "exile", log=False)
        game.engine.move_card(b.object_id, "battlefield", controller="B", log=False)
        new = b.logical_object_id
        self.assertNotEqual(old, new)
        game.engine.move_card(c.object_id, "battlefield", controller="C", log=False)
        self._finish_set(game)
        self.assertNotEqual(new, b.logical_object_id)
        self.assertEqual(("command", "battlefield"), (b.zone, c.zone))

    def test_commandset_noncreature_and_facedown(self):
        game, spell = self._table()
        creature = self.commander(game.engine, "B")
        creature.face_down = True
        artifact = self._board(game, "Sol Ring")
        self._designate(game, artifact)
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertEqual(("command", "command"), (artifact.zone, creature.zone))
        self.assertFalse(creature.face_down)

    def test_commandset_designation_and_copies(self):
        game, spell = self._table()
        original = self.commander(game.engine, "B")
        body = self._board(game, "Ornithopter")
        token, = game.engine.create_token("B", name="", copy_of=original.ref)
        original.annotations["copy_overrides"] = {"name": "Ornithopter", "type_line": "Artifact Creature — Thopter"}
        ordinary = self._board(game, "Generic Bound Commander")
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertEqual("command", original.zone)
        self.assertTrue(original.is_commander)
        copy_card = next(c for c in game.state.cards.values() if c.ref == token)
        for card in (copy_card, body, ordinary):
            self.assertEqual("battlefield", card.zone)
            self.assertFalse(card.is_commander)

    def test_commandset_phasing_and_other_zones(self):
        game, spell = self._table()
        phased = self.commander(game.engine, "B")
        phased.phased_out = True
        other = self.commander(game.engine, "C")
        game.engine.move_card(other.object_id, "exile", log=False, semantic_events=False)
        other.commander_zone_choice_logical_id = other.logical_object_id
        identities = (phased.logical_object_id, other.logical_object_id)
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertEqual(("battlefield", "exile"), (phased.zone, other.zone))
        self.assertTrue(phased.phased_out)
        self.assertEqual(identities, (phased.logical_object_id, other.logical_object_id))

    def test_commandset_partners_and_mixed_owners(self):
        game, spell = self._table(owners="BCD")
        partner = self._board(game, "Ornithopter")
        self._designate(game, partner)
        ordinary = self._board(game, "Sol Ring")
        group = [self.commander(game.engine, s) for s in "BCD"] + [partner]
        originals = [(c.owner, c.commander_designation_id, c.logical_object_id) for c in group]
        self._cast_set(game, spell)
        self._finish_set(game)
        for c, (owner, designation, incarnation) in zip(group, originals, strict=True):
            self.assertEqual((owner, owner, designation, "command"), (c.owner, c.controller, c.commander_designation_id, c.zone))
            self.assertNotEqual(incarnation, c.logical_object_id)
            self.assertEqual(1, game.state.players[owner].zones["command"].count(c.object_id))
        self.assertEqual("battlefield", ordinary.zone)

    def test_commandset_simultaneous_observers_and_history(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        game, spell = self._table(owners="BC")
        originals = {self.commander(game.engine, s).logical_object_id for s in "BC"}
        self._cast_set(game, spell)
        batches = []
        move = ZoneTransitionOwner.move_cards_simultaneously

        def observe(owner, changes, **kwargs):
            if kwargs.get("command_return") is not None:
                batches.append({c.logical_object_id for c in kwargs["command_return"].objects})
                self.assertEqual(originals, {game.state.cards[oid].logical_object_id for oid, _ in changes})
            return move(owner, changes, **kwargs)

        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", observe):
            self._finish_set(game)
        self.assertEqual([originals], batches)
        facts = game.state.turn_history.events
        self.assertCountEqual(originals, [e.object_incarnation for e in facts if e.kind == "permanent_left"])
        self.assertFalse(any(e.kind == "card_arrived_graveyard" and e.object_incarnation in originals for e in facts))

        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        game, spell = self._table()
        counted = self.commander(game.engine, "B")
        observer = self._board(game, "The Ooze")
        self._designate(game, observer)
        counted.counters["+1/+1"] = 1
        borrowed = self._board(game, "Ornithopter", owner="D")
        self._designate(game, borrowed)
        game.engine.change_control(borrowed.object_id, "B")
        borrowed.counters["+1/+1"] = 2
        self._cast_set(game, spell)
        before = len(self._hand(game))
        decision = self.pass_until_choice(game)
        self.assertEqual(("trigger.order", ["B"]), (decision.kind, list(decision.actors)))
        self.assertEqual(before + 1, len(self._hand(game)))
        self.assertEqual(("command", "command", "command"), (counted.zone, borrowed.zone, observer.zone))
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        game = H.replay(self, game, load=True)
        triggers = game.state.pending_decision.payload_by_actor["B"]["triggers"]
        order = [row["id"] if isinstance(row, dict) else row for row in triggers]
        self.assertEqual(2, len(order))
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "order", "order": order[::-1]})
        self._finish_set(game)
        tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(3, len(tokens))
        self.assertTrue(all(c.controller == "B" and c.printed_name == "Mutagen Token" for c in tokens))
        self.assert_replays(game, "commander-observer-order")

    def test_commandset_identity_counters_and_attachments(self):
        game, spell = self._table()
        card = self.commander(game.engine, "B")
        old = card.logical_object_id
        card.counters["+1/+1"] = 2
        equipment = self._board(game, "Lightning Greaves")
        card.attachments.append(equipment.object_id)
        equipment.attached_to = card.object_id
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertNotEqual(old, card.logical_object_id)
        self.assertFalse(card.counters or card.attachments)
        self.assertEqual(("battlefield", None), (equipment.zone, equipment.attached_to))

    def _copy_set(self, game, target, controller):
        original = game.state.stack[-1]
        before = dict(game.state.players[controller].mana_pool)
        copied = game.engine._copy_stack_item(controller=controller, target=original, targets=[target],
                                              target_groups={}, reason="Copy with a legal player target")
        self.assertEqual("spell_copy", copied.kind)
        self.assertEqual(before, game.state.players[controller].mana_pool)
        return copied

    def test_commandset_same_and_different_copy_targets(self):
        for target in "BC":
            with self.subTest(target=target):
                game, spell = self._table()
                other = self.commander(game.engine, "C")
                game.engine.move_card(other.object_id, "battlefield", controller="C", log=False)
                self._cast_set(game, spell)
                before = len(self._hand(game))
                self._copy_set(game, target, "A")
                self._finish_set(game)
                self.assertEqual(before + 2, len(self._hand(game)))
                self.assertEqual("command" if target == "C" else "battlefield", other.zone)
                self.assertEqual("command", self.commander(game.engine, "B").zone)
                self.assertEqual(1 + int(target == "C"),
                                 sum(e.kind == "permanent_left" for e in game.state.turn_history.events))

    def test_commandset_copy_controller_and_later_illegality(self):
        game, spell = self._table()
        self._cast_set(game, spell)
        before = self._hand(game)
        copies = len(self._hand(game, "C"))
        self._copy_set(game, "D", "C")
        for _ in range(8):
            if len(game.state.stack) == 1:
                break
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        self.assertEqual(copies + 1, len(self._hand(game, "C")))
        self._board(game, "True Believer")
        self._finish_set(game)
        self.assertEqual(before, self._hand(game))
        self.assertEqual("battlefield", self.commander(game.engine, "B").zone)

    def test_commandset_capabilities_and_illegal_subsets(self):
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        game, spell = self._table(owners="BC")
        action = self._offer(game, spell)
        payload = {"action_id": action["id"], "pay": "auto", "targets": ["B"]}
        card = self.commander(game.engine, "B")
        hidden = game.state.cards[game.state.players["C"].zones["library"][-1]]
        self._deny(game, "C", payload)
        for refs in ([hidden.ref], [card.ref], ["B", card.ref]):
            self._deny(game, "A", {**payload, "targets": refs})
        self._deny(game, "A", {"action_id": "choose", "choice": "command", "cards": [card.ref]})
        scenario.accepted_action(self, game.act, "pilot:A", payload)
        self._deny(game, "A", payload)
        spec = replace(public_zone_moves.target_player_commander_return_spec(), target_seat="B")
        snapshot = public_zone_moves.snapshot_public_zone_move_set(game.engine, actor="B", spec=spec)
        owner = ZoneTransitionOwner(game.engine)
        changes = [(row.object_id, "command") for row in snapshot.objects]
        before = authoritative_state_hash(game.state)
        with self.assertRaises((GameRuleError, ValueError)):
            owner.move_cards_simultaneously(tuple(changes[:1]), reason="Forged subset", command_return=snapshot)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._finish_set(game)
        before = authoritative_state_hash(game.state)
        with self.assertRaises((GameRuleError, ValueError)):
            owner.move_cards_simultaneously(tuple(changes), reason="Stale subject", command_return=snapshot)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_commandset_visibility_and_private_draw(self):
        game, spell = self._table()
        top, suffix = [game.state.cards[k].ref for k in game.state.players["A"].zones["library"][-2:][::-1]]
        commander = self.commander(game.engine, "B")
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertIn(top, json.dumps(game.packet("pilot:A", full=True)))
        for viewer in ("pilot:B", "pilot:C", "spectator"):
            view = json.dumps(game.packet(viewer, full=True))
            self.assertIn(commander.ref, view)
            self.assertNotIn(top, view)
            self.assertNotIn(suffix, view)

    def _recast(self, game, commander, tax):
        from test_composition_commander_departure import CompositionCommanderDepartureTests as M
        from quorune.commander_cast_counts import command_zone_tax

        owner = commander.owner
        self.assertEqual(tax, command_zone_tax(game.state, owner, commander))
        M.priority(self, game, owner, {"W": 1, "C": tax})
        M.cast(self, game, owner, commander)
        self.assertEqual(0, sum(game.state.players[owner].mana_pool.values()))
        self._finish_set(game)
        self.assertEqual("battlefield", commander.zone)

    def test_commandset_tax_and_recast(self):
        game, spell = self._table(owners="")
        card = self.commander(game.engine, "B")
        for prior in range(3):
            self._recast(game, card, prior * 2)
            if prior:
                spell = self._board(game, COMMAND_NAME, owner="A", zone="hand", ref=f"RETURN_{prior}")
            self._cast_set(game, spell)
            self._finish_set(game)
            self.assertEqual("command", card.zone)
            self.assertEqual({card.oracle_id: prior + 1}, game.state.players["B"].commander_casts)

    def test_commandset_physical_partner_ledgers(self):
        from quorune.commander_cast_counts import command_zone_tax

        game, spell = self._table(owners="")
        first = self.commander(game.engine, "B")
        second = self._board(game, first.printed_name, ref="second", zone="command")
        self._designate(game, second)
        self._recast(game, first, 0)
        first.face_down = True
        self._recast(game, second, 0)
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertEqual({first.commander_designation_id: 1, second.commander_designation_id: 1},
                         game.state.players["B"].commander_casts)
        self._recast(game, second, 2)
        self.assertEqual(2, command_zone_tax(game.state, "B", first))
        self.assertEqual(2, game.state.players["B"].commander_casts[second.commander_designation_id])

    def test_commandset_stolen_commander_owner_offer(self):
        from test_composition_commander_departure import CompositionCommanderDepartureTests as M

        game, spell = self._table(owners="C")
        card = self.commander(game.engine, "C")
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertEqual(("C", "command"), (card.controller, card.zone))
        M.priority(self, game, "B", {"W": 1, "C": 2})
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row.get("card") == card.ref for row in actions))
        self.assertFalse(game.state.players["B"].commander_casts)
        self._recast(game, card, 0)

    def test_commandset_draw_replaced_or_prevented(self):
        for name in ("Notion Thief", "Spirit of the Labyrinth"):
            with self.subTest(name=name):
                game, spell = self._table()
                self._board(game, name, owner="C")
                if name == "Spirit of the Labyrinth":
                    game.engine._begin_draw_sequence("A", 1, reason="Consume the turn's draw")
                self._cast_set(game, spell)
                own, other = self._hand(game), len(self._hand(game, "C"))
                self._finish_set(game)
                self.assertEqual("command", self.commander(game.engine, "B").zone)
                self.assertEqual(own, self._hand(game))
                self.assertEqual(other + int(name == "Notion Thief"), len(self._hand(game, "C")))

    def test_commandset_empty_library_and_trigger_order(self):
        game, spell = self._table()
        for oid in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(oid, "hand", log=False, semantic_events=False)
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertEqual("command", self.commander(game.engine, "B").zone)
        self.assertNotIn("A", game.engine.public_zone_move_active_seats())
        self.assertNotIn("pilot:A", game.pending_principals())

    def test_commandset_pending_recovery_and_replay(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        game, spell = self._table()
        self._board(game, "Life from the Loam", owner="A", zone="graveyard")
        self._cast_set(game, spell)
        game = H.replay(self, game, load=True)
        before = len(self._hand(game))
        self.assertEqual("draw.replacement", self.pass_until_choice(game).kind)
        self.assertEqual("command", self.commander(game.engine, "B").zone)
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        self.assertIsNone(StateProjector(self.db, game.state)._decision("pilot:B"))
        game = H.replay(self, game, load=True)
        self._deny(game, "B", {"action_id": "choose", "choice": "draw"})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "draw"})
        self._finish_set(game)
        self.assertEqual(before + 1, len(self._hand(game)))
        self.assert_replays(game, "draw-replacement")

    def test_commandset_old_reader_round_trip(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        game, spell = self._table()
        game.state.turn_history.departure_history_version = None
        game.state.turn_history.graveyard_type_history_version = None
        game.state.turn_history.arrival_history_version = None
        self._cast_set(game, spell)
        game = H.replay(self, game, load=True)
        self._finish_set(game)
        self.assertEqual("command", self.commander(game.engine, "B").zone)
        self.assert_replays(game, "legacy-history-command")

    def test_commandset_rollback_after_move_and_draw(self):
        from quorune.errors import GameRuleError

        for stage in ("effect.public_zone_move_set", "card.draw"):
            with self.subTest(stage=stage):
                game, spell = self._table(owners="BC")
                self._cast_set(game, spell)
                size = len(self._hand(game))
                log = game.engine._log
                injected = []

                def interrupt(actor, code, *args, **kwargs):
                    result = log(actor, code, *args, **kwargs)
                    if code == stage:
                        injected.append(code)
                        raise GameRuleError("Injected command-return transaction failure")
                    return result

                with patch.object(game.engine, "_log", interrupt):
                    for _ in range(8):
                        before = authoritative_state_hash(game.state)
                        result = game.act(game.pending_principals()[0], {"action_id": "pass"})
                        if not result.ok:
                            break
                self.assertEqual([stage], injected)
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                for owner in "BC":
                    self.assertEqual("battlefield", self.commander(game.engine, owner).zone)
                self._finish_set(game)
                self.assertEqual(size + 1, len(self._hand(game)))
                for owner in "BC":
                    self.assertEqual("command", self.commander(game.engine, owner).zone)

    def test_commandset_separate_replacement_and_sba_controls(self):
        from quorune.replacement_effects import ReplacementChoiceRequired

        game, spell = self._table()
        self._cast_set(game, spell)
        self._finish_set(game)
        card = self.commander(game.engine, "B")
        for zone in ("hand", "library"):
            with self.subTest(destination=zone):
                self.assertEqual("command", card.zone)
                game.engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.engine.move_card(card.object_id, "battlefield", controller="C", log=False)
                before = authoritative_state_hash(game.state)
                with self.assertRaises(ReplacementChoiceRequired) as choice:
                    game.engine.move_card(card.object_id, zone, log=False)
                self.assertEqual("B", choice.exception.pending.choice.chooser)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game.engine.move_card(card.object_id, "graveyard" if zone == "hand" else "exile", log=False)
                self.assertTrue(game.engine._stabilize())
                self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "command", "choice": "command"})
                self.assertEqual("command", card.zone)

    def test_commandset_aura_followup_and_owner_choice(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        for choice in ("command", "remain"):
            with self.subTest(choice=choice):
                game, spell = self._table()
                target = self.commander(game.engine, "B")
                aura = self._board(game, "Holy Strength", owner="C")
                self._designate(game, aura)
                target.attachments.append(aura.object_id)
                aura.attached_to = target.object_id
                self._cast_set(game, spell)
                before = len(self._hand(game))
                self.assertEqual("state.commander_zone", self.pass_until_choice(game).kind)
                self.assertEqual(before + 1, len(self._hand(game)))
                self.assertEqual(("command", "graveyard"), (target.zone, aura.zone))
                self.assertEqual(["pilot:C"], list(game.pending_principals()))
                game = H.replay(self, game, load=True)
                scenario.accepted_action(self, game.act, "pilot:C", {"action_id": choice, "choice": choice})
                self._finish_set(game)
                self.assertEqual("command" if choice == "command" else "graveyard", game.state.cards[aura.object_id].zone)
                self.assertFalse(game.engine._stabilize())
                self.assert_replays(game, "aura-after-set")

    def test_commandset_zero_and_many_exactly_one(self):
        for owners in ("", "B", "BCD"):
            with self.subTest(owners=owners):
                game, spell = self._table(owners=owners)
                self._cast_set(game, spell)
                before = self._hand(game)
                others = [self._hand(game, s) for s in "BCD"]
                top = game.state.players["A"].zones["library"][-1]
                self._finish_set(game)
                self.assertEqual((*before, top), self._hand(game))
                self.assertEqual(others, [self._hand(game, s) for s in "BCD"])
                for seat in owners:
                    self.assertEqual("command", self.commander(game.engine, seat).zone)

    def test_commandset_direct_without_choice(self):
        game, spell = self._table(owners="BC")
        self._cast_set(game, spell)
        self._finish_set(game)
        self.assertEqual("graveyard", spell.zone)
        for owner in "BC":
            card = self.commander(game.engine, owner)
            self.assertEqual("command", card.zone)
            self.assertIsNone(card.commander_zone_choice_logical_id)
        self.assert_replays(game, "direct-command")

    def test_commandset_player_only_and_self(self):
        game, spell = self._table(owners="A", target="A")
        action = self._offer(game, spell)
        self.assertEqual(set("ABCD"), set(action["target_schema"]["legal_refs"]))
        commander = self.commander(game.engine, "A")
        for refs in ([], ["A", "B"], ["A", "A"], [commander.ref], ["missing"]):
            self._deny(game, "A", {"action_id": action["id"], "pay": "auto", "targets": refs})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto", "targets": ["A"]})
        self._finish_set(game)
        self.assertEqual("command", game.state.cards[commander.object_id].zone)

    def test_commandset_player_shields_and_permission(self):
        for name in ("Aegis of the Gods", "True Believer"):
            with self.subTest(shield=name):
                game, spell = self._table()
                self._board(game, name)
                self._board(game, name, owner="A", ref="self-shield")
                action = self._offer(game, spell)
                legal = action["target_schema"]["legal_refs"]
                self.assertNotIn("B", legal)
                self.assertEqual(name == "Aegis of the Gods", "A" in legal)
                self._deny(game, "A", {"action_id": action["id"], "pay": "auto", "targets": ["B"]})

        from quorune.ability_fragments import parse_protection_line
        from quorune.protection import protection_fragments_to_dicts
        from quorune import target_protection_engine_adapter as protections

        game, spell = self._table()
        read = protections.current_player_protection_characteristics
        fragments = protection_fragments_to_dicts(parse_protection_line("Protection from blue"))

        def with_blue_shield(host, seat):
            return {"ability_fragments": fragments} if seat == "C" else read(host, seat)

        with patch.object(protections, "current_player_protection_characteristics", with_blue_shield):
            action = self._offer(game, spell)
            self.assertNotIn("C", action["target_schema"]["legal_refs"])
            self.assertIn("B", action["target_schema"]["legal_refs"])
            self._deny(game, "A", {"action_id": action["id"], "pay": "auto", "targets": ["C"]})

    def test_commander_hand_and_library_replacement_uses_owner_choice_and_replays(
        self,
    ):
        from quorune.semantics import SemanticProgram
        from quorune.model import StackItem

        cases = (
            ("hand", True, "command"),
            ("hand", False, "hand"),
            ("library", True, "command"),
            ("library", False, "library"),
        )
        for index, (destination, apply_replacement, expected) in enumerate(cases):
            with self.subTest(destination=destination, apply_replacement=apply_replacement):
                session = self.session(729404 + index)
                engine = session.engine
                commander = self.commander(engine, "B")
                engine.move_card(
                    commander.object_id,
                    "battlefield",
                    controller="A",
                    log=False,
                )
                key = f"test:commander-{destination}-replacement"
                program = SemanticProgram(
                    key=key,
                    label=f"Move commander to {destination}",
                    effects=[
                        {
                            "op": "move",
                            "card": commander.ref,
                            "destination": destination,
                        }
                    ],
                    trust_level="provisional",
                )
                engine.semantics.put(program)
                engine.state.stack.append(
                    StackItem(
                        stack_id=f"commander-{destination}-replacement",
                        ref=f"S-commander-{destination}-replacement",
                        kind="triggered_ability",
                        controller="A",
                        label=program.label,
                        semantic_key=program.key,
                        visibility=list(engine.seats),
                    )
                )
                engine.state.active_player = "A"
                engine.state.phase = "precombat_main"
                engine.state.step = "main"
                engine._grant_priority("A")
                engine._issue_priority("A")
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                session.commands.clear()
                session.decisions.clear()
                decision = self.pass_until_choice(session)
                self.assertEqual("replacement.order", decision.kind)
                self.assertEqual(["pilot:B"], list(session.pending_principals()))
                projector = StateProjector(self.db, session.state)
                self.assertIsNone(projector._decision("pilot:A"))
                offer = projector._decision("pilot:B")
                self.assertIsNotNone(offer)
                options = offer["ctx"]["options"]
                self.assertEqual({True, False}, {bool(option.get("decline")) for option in options})
                before = authoritative_state_hash(session.state)
                rejected = session.act("pilot:A", {"action_id": "choose", "replacement": options[0]["id"]})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                commander = session.state.cards[commander.object_id]
                self.resolve_all(
                    session,
                    apply_replacements=apply_replacement,
                )
                self.assertEqual(expected, commander.zone)
                observer = StateProjector(self.db, session.state)._snapshot("pilot:A")
                self.assertNotIn(commander.object_id, json.dumps(observer))
                self.assert_replays(
                    session,
                    f"commander-{destination}-replacement-record",
                )

    def test_decline_is_scoped_to_the_current_graveyard_object(self):
        session = self.session(704064)
        engine = session.engine
        card = self.commander(engine, "B")
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        engine.move_card(card.object_id, "graveyard", log=False)
        self.assertTrue(engine._stabilize())
        self.assertEqual(["pilot:B"], list(session.pending_principals()))
        result = scenario.accepted_action(self, session.act, "pilot:B", {"a": "choose", "choice": "remain"})
        first = card.logical_object_id
        self.assertEqual(first, card.commander_zone_choice_logical_id)
        self.assertFalse(engine._stabilize())
        # The first response returned priority. End that fixture decision
        # before constructing the next transition and its replay checkpoint.
        self.assertEqual("priority", engine.state.pending_decision.kind)
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        engine.move_card(card.object_id, "graveyard", log=False)
        self.assertNotEqual(first, card.logical_object_id)
        self.assertTrue(engine._stabilize())
        self.assertEqual("state.commander_zone", engine.state.pending_decision.kind)
        self.assertEqual(["pilot:B"], list(session.pending_principals()))
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        before = authoritative_state_hash(engine.state)
        self.assertFalse(session.act("pilot:A", {"a": "choose", "choice": "command"}).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = scenario.accepted_action(self, session.act, "pilot:B", {"a": "choose", "choice": "command"})
        self.assertEqual("command", engine.state.cards[card.object_id].zone)
        self.assert_replays(session, "owner-reentry")

    def test_commander_graveyard_and_exile_state_choice_replays(self):
        cases = (("graveyard", "remain"), ("exile", "command"))
        for index, (zone, choice) in enumerate(cases):
            with self.subTest(zone=zone, choice=choice):
                session = self.session(729405 + index)
                engine = session.engine
                commander = self.commander(engine, "B")
                engine.move_card(commander.object_id, zone, log=False)
                self.assertTrue(engine._stabilize())
                self.assertEqual(
                    "state.commander_zone", engine.state.pending_decision.kind
                )
                projected_b = StateProjector(
                    self.db, engine.state
                )._decision("pilot:B")
                projected_a = StateProjector(
                    self.db, engine.state
                )._decision("pilot:A")
                self.assertIsNotNone(projected_b)
                self.assertIsNone(projected_a)
                assert projected_b is not None
                self.assertEqual(
                    {"command", "remain"},
                    {
                        action["id"]
                        for action in projected_b["legal_actions"]
                    },
                )
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                session.commands.clear()
                session.decisions.clear()
                accepted = scenario.accepted_action(self, session.act,
                    "pilot:B",
                    {"a": "choose", "choice": choice},
                )
                expected = "command" if choice == "command" else zone
                self.assertEqual(expected, commander.zone)
                if choice == "remain":
                    self.assertEqual(
                        commander.logical_object_id,
                        commander.commander_zone_choice_logical_id,
                    )
                    self.assertFalse(engine._stabilize())
                rendered = json.dumps(
                    StateProjector(self.db, engine.state)._snapshot("pilot:A"),
                    sort_keys=True,
                )
                self.assertNotIn(commander.object_id, rendered)
                self.assert_replays(
                    session, f"commander-{zone}-state-choice-record"
                )

    def test_commander_zone_choice_stale_identity_rolls_back(self):
        session = self.session(729407)
        engine = session.engine
        commander = self.commander(engine, "B")
        engine.move_card(commander.object_id, "graveyard", log=False)
        self.assertTrue(engine._stabilize())
        engine.move_card(commander.object_id, "exile", log=False)
        before = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:B",
            {"a": "choose", "choice": "command"},
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))


class TargetedOwnerLibraryCompilerTests(unittest.TestCase):
    def test_ordered_graveyard_library_requires_closed_targets_and_ordered_intent(self):
        from quorune.library_order_model import GRAVEYARD_LIBRARY_ORDER_CAPABILITY, LibraryArrivalOrder
        from quorune.rules.library_order_shapes import fixed_library_order_capabilities, library_order_payload_dependencies
        from quorune.semantic_choices.intent_replacement import semantic_intent_identity, validate_semantic_intent_identity
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
        from quorune.target_cardinality import ANY_NUMBER_TARGET_CAPABILITY

        own = "Put any number of target artifact cards from your graveyard on top of your library."
        bounded = "Put up to two target cards from your graveyard on top of your library."
        other = "Put up to three target cards from an opponent's graveyard on top of their library in any order."
        cases = ((own, "own", "you", True), (bounded, "own", "you", False),
                 (other, "opponent", "opponent", False))
        for text, scope, relation, dynamic in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                effect, = node.effects
                schema = node.target_schema
                self.assertEqual(scope, effect["scope"])
                self.assertEqual(relation, schema["owner_relation"])
                self.assertEqual(relation == "opponent", schema.get("same_owner", False))
                self.assertEqual((GRAVEYARD_LIBRARY_ORDER_CAPABILITY,), library_order_payload_dependencies(effect))
                required = fixed_library_order_capabilities(effects=(effect,), target_schema=schema, mechanic_ids=node.mechanics)
                self.assertIn(GRAVEYARD_LIBRARY_ORDER_CAPABILITY, required)
                self.assertEqual(dynamic, ANY_NUMBER_TARGET_CAPABILITY in required)
                self.assertFalse(fixed_library_order_capabilities(
                    effects=(effect,), target_schema={**schema, "same_owner": False}, mechanic_ids=node.mechanics,
                ))
        self.assertNotEqual("exact", self.compile(other.replace(" in any order", "")).status)
        self.assertNotEqual("exact", self.compile(own.replace("your library", "their library")).status)
        with patch("quorune.compiler.fixed_top_order_templates._graveyard_library_order_template", return_value=None):
            self.assertNotEqual("exact", self.compile(own).status)

        args = ("A", ("one", "two"), ("graveyard",), "library", "test library order")
        legacy = MoveObjectsSimultaneouslyIntent(*args)
        kind, fields = semantic_intent_identity(legacy)
        self.assertNotIn("library_order", fields)
        self.assertEqual(fields, validate_semantic_intent_identity(kind, fields))
        ordered = MoveObjectsSimultaneouslyIntent(*args, library_order=LibraryArrivalOrder("A", "bottom", ("two", "one")))
        kind, fields = semantic_intent_identity(ordered)
        self.assertEqual(fields, validate_semantic_intent_identity(kind, fields))
        for members in (["one", "one"], ["one"], ["one", "outsider"]):
            with self.subTest(members=members), self.assertRaises(SemanticChoiceError):
                validate_semantic_intent_identity(kind, {**fields, "library_order": {**fields["library_order"], "members": members}})
        with self.assertRaises(SemanticChoiceError):
            validate_semantic_intent_identity(kind, {**fields, "library_order": {**fields["library_order"], "chooser": "B"}})

    def test_printed_phyrexian_prices_preserve_x_tax_and_the_life_choice(self):
        from quorune.printed_mana_cost_model import printed_phyrexian_life_payment
        from quorune.rules.casting.face_queries import printed_phyrexian_cast_options

        options = printed_phyrexian_cast_options("{X}{G}{W/U/P}{G/P}", x_value=3, commander_tax=2)
        prices = set()
        for option in options:
            mana = option["requirements"]
            self.assertEqual(5, mana["GENERIC"])
            prices.add((mana["W"], mana["U"], mana["G"], printed_phyrexian_life_payment(option)))
        self.assertEqual({(1, 0, 2, 0), (0, 1, 2, 0), (1, 0, 1, 2), (0, 1, 1, 2), (0, 0, 2, 2), (0, 0, 1, 4)}, prices)
        self.assertEqual(len(options), len({option["id"] for option in options}))
        for invalid in (True, 1, "2", -2):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                printed_phyrexian_life_payment({"printed_phyrexian_life": invalid})

    def test_bounded_graveyard_library_targets_keep_closed_owner_and_option_shapes(self):
        from quorune.public_zone_moves import GRAVEYARD_LIBRARY_TARGET_CAPABILITY, GRAVEYARD_LIBRARY_TARGET_FIELD
        from quorune.rules.public_zone_move_capability_shapes import fixed_owner_zone_move_node_capabilities

        cases = (
            ("Put target card from a graveyard on top of its owner's library.", "any", "top", False, False),
            ("Put target card from an opponent's graveyard on the bottom of their library.", "opponent", "bottom", False, False),
            ("Put up to one target instant or sorcery card from your graveyard on top of your library.", "you", "top", True, False),
            ("Put up to one other target card from a graveyard on the bottom of its owner's library.", "any", "bottom", True, True),
        )
        for text, owner, position, optional, other in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                effect, = node.effects
                schema = node.target_schema
                self.assertEqual(owner, schema["owner_relation"])
                self.assertEqual(1, schema["up_to" if optional else "count"])
                self.assertEqual(other, schema.get("source_exclusion", False))
                self.assertEqual(position, effect["position"])
                self.assertIn(GRAVEYARD_LIBRARY_TARGET_CAPABILITY, node.capability_dependencies)
                for invalid in ({**schema, "zones": ["hand"]}, {**schema, "up_to": 2}, {**schema, "source_exclusion": 1}):
                    self.assertEqual((), fixed_owner_zone_move_node_capabilities(effects=node.effects,
                        target_schema=invalid, mechanic_ids=node.mechanics))
                self.assertEqual((), fixed_owner_zone_move_node_capabilities(
                    effects=({**effect, GRAVEYARD_LIBRARY_TARGET_FIELD: True},), target_schema=schema, mechanic_ids=node.mechanics))
        with patch("quorune.compiler.fixed_owner_zone_move_templates._targeted_bounded_graveyard_library_move", return_value=None):
            self.assertNotEqual("exact", self.compile(cases[0][0]).status)
        for text in ("Put target card from a graveyard on top of your library.",
                     "Put up to two target cards from graveyards on top of their owners' libraries in any order."):
            self.assertNotEqual("exact", self.compile(text).status)

    def test_legacy_union_owner_move_shapes_do_not_enter_single_predicate_decoder(self):
        from quorune.rules.public_zone_move_capability_shapes import fixed_owner_zone_move_node_capabilities
        from quorune.compiler.fixed_owner_zone_move_templates import FIXED_OWNER_ZONE_MOVE_MECHANIC

        schema={'zones':['battlefield'],'categories':['permanent'],'count':1,
                'characteristic_forms_any':[
                    {'types_all':['creature'],'subtypes_any':[],'supertypes_any':[]},
                    {'types_all':[],'subtypes_any':['vehicle'],'supertypes_any':[]}]}
        capabilities=fixed_owner_zone_move_node_capabilities(
            effects=({'op':'move','card':'$target.0','destination':'hand'},),
            target_schema=schema,mechanic_ids=(FIXED_OWNER_ZONE_MOVE_MECHANIC,))
        self.assertIn('zone.single_owner_move.fixed_destination',capabilities)
        self.assertIn('target.revalidate_resolution',capabilities)
        for text in ("Return target creature or Vehicle to its owner's hand.",
                     "Put target nonland historic permanent into its owner's library fourth from the top."):
            with self.subTest(text=text):
                self.assertEqual('exact',self.compile(text).status)

    # CR 400.3, 400.7 and 401.2: cards go to their owner's library, the chosen
    # incarnation and full public predicate are revalidated, and top/bottom
    # ordering remains private after the public-origin move.
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, *, type_line="Instant"):
        return compile_oracle_card(card_record(text, type_line=type_line),
            capability_registry=self.registry, capability_profile="commander_review")

    def test_owned_graveyard_library_moves_preserve_origin_owner_type_and_position(self):
        cases = (
            ("Put target card from your graveyard on the bottom of your library.", "bottom", None),
            ("Put target creature card from your graveyard on top of your library.", "top", ["creature"]),
            ("Put target enchantment card from your graveyard on top of your library.", "top", ["enchantment"]),
        )
        for text, position, types in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(({"op": "move", "card": "$target.0", "destination": "library", "position": position},), node.effects)
                self.assertEqual(["graveyard"], node.target_schema["zones"])
                self.assertEqual("you", node.target_schema["owner_relation"])
                if types is not None:self.assertEqual(types, node.target_schema["types_any"])

    def test_qualified_battlefield_library_moves_share_current_permanent_query(self):
        for text, field, value in (
            ("Put target green creature on top of its owner's library.", "colors_any", ["G"]),
            ("Put target creature you control on top of its owner's library.", "controller_relation", "you"),
            ("Put target attacking or blocking creature on top of its owner's library.", "combat_state", "attacking_or_blocking"),
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual(value, ir.faces[0].nodes[0].target_schema[field])

    def test_owner_library_scope_and_mutants_remain_fail_closed(self):
        text = "Put target creature card from your graveyard on top of your library."
        node = self.compile(text).faces[0].nodes[0]
        from quorune.rules.public_zone_move_capability_shapes import fixed_owner_zone_move_node_capabilities
        for schema in ({**node.target_schema, "owner_relation": "opponent"},
                       {**node.target_schema, "count": True}, {**node.target_schema, "unexpected": True}):
            with self.subTest(schema=schema):
                self.assertEqual((), fixed_owner_zone_move_node_capabilities(effects=node.effects,
                    target_schema=schema, mechanic_ids=node.mechanics))
        for body in ("Put two target cards from your graveyard on top of your library.",
                     "Put target card from your graveyard into your hand, then put it on top of your library.",
                     "Put target creature with power equal to cards in your hand on top of its owner's library."):
            with self.subTest(body=body):
                ir = self.compile(body)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == FIXED_OWNER_ZONE_MOVE_CAPABILITY).update(
            status="blocked", blockers=["owner library mover unavailable"])
        blocked = compile_oracle_card(card_record(text), capability_registry=CapabilityRegistry(raw), capability_profile="commander_review")
        self.assertNotEqual("exact", blocked.status)
        with patch("quorune.compiler.fixed_owner_zone_move_templates._targeted_own_graveyard_library_move", return_value=None):
            mutant = self.compile(text)
        self.assertNotEqual("exact", mutant.status)

    def test_owner_library_live_promotion_requires_the_existing_closed_shape(self):
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry
        class Rulings:
            def rulings(self, record):return ()
        record = card_record("{2}: Put target card from your graveyard on the bottom of your library.", type_line="Creature \u2014 Test")
        def register():
            registry = SemanticRegistry()
            register_generated_programs(Rulings(), registry, [record], trust_level="provisional",
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
            return registry.programs_for_oracle(record.oracle_id)
        self.assertTrue(all(program.trust_level == "trusted" for program in register()))
        with patch("quorune.compiler.program_generation._is_closed_fixed_owner_zone_move_program", return_value=False):
            programs = register()
        self.assertTrue(programs)
        self.assertTrue(any(program.trust_level == "provisional" for program in programs))


class TargetedOwnerLibraryRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "targeted-owner-library.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/targeted-owner-library-cards.json"], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Owner library", land_count=99)

    tearDownClass = native_database_teardown()

    import test_bound_effect_programs as _witnesses
    session = _witnesses.BoundEffectProgramRuntimeTests.session
    add = _witnesses.BoundEffectProgramRuntimeTests.add
    checkpoint = _witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = _witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = _witnesses.BoundEffectProgramRuntimeTests.replay

    def ready(self, session, source, mana, zone):
        self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, mana)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(action for action in actions if action["id"].startswith("activate:" + source.ref + ":")
            and action.get("target_schema", {}).get("zones") == [zone])

    def assert_whole_admission(self, session, name):
        try:
            from capability_registry_support import assert_whole_admission as _assert_whole_admission
        except ImportError:
            from tests.capability_registry_support import assert_whole_admission as _assert_whole_admission
        _assert_whole_admission(self, session, self.db.lookup(name))

    def test_original_footbottom_feast_orders_survivors_before_draw(self):
        self.register_fixture_cards_on_add = True
        for selected in (0, 1, 8):
            with self.subTest(selected=selected):
                session = self.session(33886400 + selected)
                engine = session.engine
                source = self.add(engine, "Footbottom Feast", zone="hand")
                wrong = self.add(engine, "Murder", zone="graveyard", ref="order-wrong-type")
                targets = [self.add(engine, "Generic Bound Body", zone="graveyard", ref=f"order-body-{i}")
                           for i in range(selected)]
                creeper = self.add(engine, "Crypt Creeper", seat="B") if selected else None
                self.assert_whole_admission(session, source.printed_name)
                action = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, {"C": 2, "B": 1})
                schema = action["target_schema"]
                self.assertNotIn(wrong.ref, schema["legal_refs"])
                self.assertTrue(all(card.ref in schema["legal_refs"] for card in targets))
                self.checkpoint(session)
                hand_before = len(session.state.players["A"].zones["hand"])
                result = session.act("pilot:A", {"action_id": action["id"], "targets": [card.ref for card in targets], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                if creeper is not None:
                    self.assertTrue(session.act("pilot:A", {"action_id": "pass"}).ok)
                    legal = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    response = next(row for row in legal if row["id"].startswith(f"activate:{creeper.ref}:"))
                    result = session.act("pilot:B", {"action_id": response["id"], "targets": [targets[0].ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                waiting = self.resolve(session)
                if selected == 8:
                    self.assertEqual("semantic.choice", waiting.kind)
                    surviving = targets[1:]
                    choice = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                    self.assertEqual([card.ref for card in surviving], choice["legal_refs"])
                    self.assertEqual(7, choice["minimum"])
                    self.assertEqual("top_to_bottom", choice["order"])
                    for seat in "BCD":
                        self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act("pilot:A", {"action_id": "choose", "cards": [surviving[0].ref] * 7}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    session = self.replay(session, load=True)
                    order = list(reversed(surviving))
                    result = session.act("pilot:A", {"action_id": "choose", "cards": [card.ref for card in order]})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(session))
                    library = session.state.players["A"].zones["library"]
                    self.assertEqual([card.object_id for card in order[1:]], list(reversed(library[-6:])))
                    self.assertEqual("hand", session.state.cards[order[0].object_id].zone)
                else:
                    self.assertIsNone(waiting)
                self.assertEqual(hand_before - (selected == 1), len(session.state.players["A"].zones["hand"]))
                if targets:
                    self.assertEqual("exile", session.state.cards[targets[0].object_id].zone)
                self.replay(session, load=True)

    def test_original_misinformation_orders_one_opposing_graveyard_privately_through_replacement(self):
        self.register_fixture_cards_on_add = True
        baseline = self.session(33886421)
        engine = baseline.engine
        source = self.add(engine, "Misinformation", zone="hand")
        player = baseline.state.players["B"]
        commander = baseline.state.cards[player.zones["command"].pop()]
        commander.zone = "graveyard"
        player.zones["graveyard"].append(commander.object_id)
        decline, = pending_commander_zone_state_choices(
            (commander,), active_seats=engine.active_seats, apnap_order=engine.apnap_order(),
        )
        commit_commander_zone_choice_decline(commander, decline)
        targets = [self.add(engine, "Generic Bound Body", seat="B", zone="graveyard", ref=f"opposing-order-{i}")
                   for i in range(2)]
        other = self.add(engine, "Murder", seat="C", zone="graveyard", ref="other-opposing-graveyard")
        self.assert_whole_admission(baseline, source.printed_name)
        action = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, baseline, source, {"B": 1})
        self.assertTrue(action["target_schema"]["groups"][0]["same_owner"])
        self.checkpoint(baseline)
        command = {"action_id": action["id"], "pay": "auto"}
        before = authoritative_state_hash(baseline.state)
        self.assertFalse(baseline.act("pilot:A", {**command, "targets": [targets[0].ref, other.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(baseline.state))
        announced = [commander.ref, *(card.ref for card in targets)]
        cast = scenario.accepted_action(self, baseline.act, "pilot:A", {**command, "targets": announced})
        self.assertEqual("semantic.choice", self.resolve(baseline).kind)
        self.assertEqual(("pilot:A",), tuple(baseline.pending_principals()))
        self.assertIsNone(baseline.packet("pilot:B", full=True)["decision"])
        before = authoritative_state_hash(baseline.state)
        self.assertFalse(baseline.act("pilot:B", {"action_id": "choose", "cards": announced}).ok)
        self.assertEqual(before, authoritative_state_hash(baseline.state))

        observed = []
        for reverse in (False, True):
            session = self.replay(baseline, load=True)
            private = [announced[2], announced[0], announced[1]] if reverse else announced
            chosen = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": private})
            self.assertEqual("replacement.order", session.state.pending_decision.kind)
            self.assertEqual(("pilot:B",), tuple(session.pending_principals()))
            for card in (commander, *targets):
                self.assertEqual("graveyard", session.state.cards[card.object_id].zone)
            waiting = session.packet("pilot:B", full=True)["decision"]["ctx"]
            session = self.replay(session, load=True)
            option = next(row for row in waiting["options"] if not row.get("decline"))
            replaced = session.act("pilot:B", {"action_id": "choose", "replacement": option["id"]})
            self.assertTrue(replaced.ok, replaced.summary)
            self.assertIsNone(self.resolve(session))
            self.assertEqual("command", session.state.cards[commander.object_id].zone)
            expected = list(reversed(targets)) if reverse else targets
            self.assertEqual([card.object_id for card in expected], list(reversed(session.state.players["B"].zones["library"][-2:])))
            self.replay(session, load=True)
            packets = [session.packet(f"pilot:{seat}", full=True) for seat in "BCD"]
            for packet in packets:
                self.assertNotIn("known_top", packet["state"]["players"]["B"])
            known = session.packet("pilot:A", full=True)["state"]["players"]["B"]["known_top"]
            self.assertEqual([session.state.cards[card.object_id].ref for card in expected], [card["id"] for card in known[:2]])
            observed.append((waiting, packets))
        self.assertEqual(*observed)

    def test_original_bow_of_nylea_orders_the_bottom_mode(self):
        self.register_fixture_cards_on_add = True
        session = self.session(33886427)
        source = self.add(session.engine, "Bow of Nylea")
        targets = [self.add(session.engine, "Generic Bound Body", zone="graveyard", ref=f"bow-bottom-{i}") for i in range(3)]
        creeper = self.add(session.engine, "Crypt Creeper", seat="B")
        self.assert_whole_admission(session, source.printed_name)
        action = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, {"C": 1, "G": 1})
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": action["id"], "modes": ["mode_4"],
            "targets": [card.ref for card in targets], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(session.act("pilot:A", {"action_id": "pass"}).ok)
        legal = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        response = next(row for row in legal if row["id"].startswith(f"activate:{creeper.ref}:"))
        result = session.act("pilot:B", {"action_id": response["id"], "targets": [targets[1].ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        schema = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual("bottom_to_top", schema["order"])
        self.assertEqual([targets[0].ref, targets[2].ref], schema["legal_refs"])
        order = [targets[2], targets[0]]
        chosen = session.act("pilot:A", {"action_id": "choose", "cards": [card.ref for card in order]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual([card.object_id for card in order], session.state.players["A"].zones["library"][:2])
        self.assertEqual("exile", session.state.cards[targets[1].object_id].zone)
        self.replay(session, load=True)

    def test_original_bone_harvest_moves_one_target_before_scheduling_draw(self):
        self.register_fixture_cards_on_add = True
        session = self.session(33886433)
        source = self.add(session.engine, "Bone Harvest", zone="hand")
        target = self.add(session.engine, "Generic Bound Body", zone="graveyard", ref="delayed-order-target")
        self.assert_whole_admission(session, source.printed_name)
        action = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, {"C": 2, "B": 1})
        self.checkpoint(session)
        hand_before = len(session.state.players["A"].zones["hand"])
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(target.object_id, session.state.players["A"].zones["library"][-1])
        self.assertEqual(hand_before - 1, len(session.state.players["A"].zones["hand"]))
        trigger, = [trigger for trigger in session.state.delayed_triggers
                    if trigger.label == "Draw at the beginning of the next turn's upkeep"]
        self.assertEqual("A", trigger.controller)
        self.assertTrue(trigger.active)
        self.assertEqual("upkeep", trigger.condition["step"])
        self.replay(session, load=True)

    def test_original_bounded_graveyard_library_moves_keep_owner_filter_edge_and_replay(self):
        cases = (
            ("Noxious Revival", {"G": 1}, "B", -1),
            ("Landscaper Colos", {"C": 5, "W": 1}, "B", 0),
            ("Meldweb Curator", {"C": 3, "U": 1}, "A", -1),
        )
        for index, (name, mana, owner, position) in enumerate(cases):
            with self.subTest(source=name):
                session = self.session(33886301 + index)
                engine = session.engine
                source = self.add(engine, name, zone="hand")
                target = self.add(engine, "Murder", seat=owner, zone="graveyard", ref="moved-public-card")
                wrong_owner = self.add(engine, "Murder", seat="B" if owner == "A" else "A", zone="graveyard", ref="wrong-owner")
                wrong_type = self.add(engine, "Generic Bound Body", seat=owner, zone="graveyard", ref="wrong-type")
                self.assert_whole_admission(session, name)
                action = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, mana)
                self.checkpoint(session)
                command = {"action_id": action["id"], "pay": "auto"}
                if name == "Noxious Revival":
                    mana_option = next(option for option in action["cost_options"] if option["requirements"]["G"] == 1)
                    self.assertIn(target.ref, mana_option["target_schema"]["legal_refs"])
                    command["cost_option"] = mana_option["id"]
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act("pilot:B", {**command, "targets": [target.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    command["targets"] = [target.ref]
                accepted = scenario.accepted_action(self, session.act, "pilot:A", command)
                if name != "Noxious Revival":
                    self.assertEqual("semantic.target", self.resolve(session).kind)
                    schema = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
                    self.assertIn(target.ref, schema["legal_refs"])
                    self.assertNotIn(wrong_owner.ref, schema["legal_refs"])
                    if name == "Meldweb Curator":
                        self.assertNotIn(wrong_type.ref, schema["legal_refs"])
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act("pilot:A", {"action_id": "choose", "targets": [wrong_owner.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    accepted = session.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
                    self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(target.object_id, session.state.players[owner].zones["library"][position])
                self.assertEqual("graveyard", session.state.cards[wrong_owner.object_id].zone)
                for seat in "ABCD":
                    if seat != owner:
                        player = session.packet("pilot:" + seat, full=True)["state"]["players"][owner]
                        self.assertIsInstance(player["lib_n"], int)
                        self.assertNotIn("lib", player)
                self.replay(session, load=True)

    def test_original_graveyard_library_move_revalidates_exiled_target_and_replays(self):
        self.register_fixture_cards_on_add = True
        session = self.session(33886381)
        source = self.add(session.engine, "Noxious Revival", zone="hand")
        target = self.add(session.engine, "Murder", seat="B", zone="graveyard")
        response_source = self.add(session.engine, "Crypt Creeper", seat="B")
        self.assert_whole_admission(session, source.printed_name)
        self.assert_whole_admission(session, response_source.printed_name)
        resolution, = [program for program in session.engine.semantics.programs_for_oracle(source.oracle_id)
                       if program.event == "resolve"]
        self.assertLessEqual(
            {"target.revalidate_resolution", "zone.single_owner_move.graveyard_library_target"},
            set(resolution.capability_dependencies),
        )
        action = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, {"G": 1})
        option = next(option for option in action["cost_options"] if option["requirements"]["G"] == 1)
        self.assertIn(target.ref, option["target_schema"]["legal_refs"])
        original_library = tuple(session.state.players["B"].zones["library"])
        self.checkpoint(session)

        cast = session.act("pilot:A", {"action_id": action["id"], "cost_option": option["id"],
                                      "targets": [target.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        stack_ref = next(item.ref for item in session.state.stack if item.card_object_id == source.object_id)
        self.assertTrue(session.act("pilot:A", {"action_id": "pass"}).ok)
        legal = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation = next(row for row in legal if row["id"].startswith(f"activate:{response_source.ref}:"))
        response = session.act("pilot:B", {"action_id": activation["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(response.ok, response.summary)

        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual(original_library, tuple(session.state.players["B"].zones["library"]))
        counters = [event.details for event in session.state.events
                    if event.code == "stack.counter" and event.details["stack"] == stack_ref]
        self.assertEqual([{"stack": stack_ref, "destination": "graveyard",
                           "reason": "all targets illegal on resolution", "counter_kind": "rules"}], counters)
        self.replay(session, load=True)

    def test_original_noxious_revival_life_payment_and_versioned_offer(self):
        from quorune.printed_mana_cost_model import PHYREXIAN_MANA_COST_VERSION
        from quorune.rules.casting.proposal import build_cast_offer

        for version, life, mana, available in ((1, 20, {"G": 1}, False),
                (PHYREXIAN_MANA_COST_VERSION, 1, {}, False), (PHYREXIAN_MANA_COST_VERSION, 3, {}, True)):
            with self.subTest(version=version, life=life):
                session = self.session(33886309 + life)
                engine = session.engine
                source = self.add(engine, "Noxious Revival", zone="hand")
                target = self.add(engine, "Generic Bound Body", seat="B", zone="graveyard", ref="phyrexian-return-target")
                session.state.printed_mana_cost_version = version
                session.state.players["A"].life = life
                self.assert_whole_admission(session, source.printed_name)
                if not available:
                    with self.assertRaises(StopIteration):
                        self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, mana)
                    before = authoritative_state_hash(session.state)
                    self.assertEqual("unpayable", build_cast_offer(engine, "A", source).status)
                    self.assertFalse(session.act("pilot:A", {"action_id": f"cast:{source.ref}",
                        "targets": [target.ref], "pay": "auto"}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    continue
                offered = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, mana)
                option, = offered["cost_options"]
                self.assertEqual(2, option["additional_life"])
                self.assertFalse(any(option["requirements"].values()))
                self.checkpoint(session)
                cast = session.act("pilot:A", {"action_id": offered["id"], "cost_option": option["id"],
                    "targets": [target.ref], "pay": "auto"})
                self.assertTrue(cast.ok, cast.summary)
                self.assertEqual(1, session.state.players["A"].life)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(target.object_id, session.state.players["B"].zones["library"][-1])
                self.assertEqual(version, self.replay(session, load=True).state.printed_mana_cost_version)

    def test_original_recluse_excludes_its_current_graveyard_object(self):
        session = self.session(33886304)
        engine = session.engine
        source = self.add(engine, "Hoarding Recluse")
        target = self.add(engine, "Generic Bound Body", seat="B", zone="graveyard", ref="foreign-public-card")
        murder = self.add(engine, "Murder", zone="hand")
        self.assert_whole_admission(session, source.printed_name)
        action = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, murder, {"C": 1, "B": 2})
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [source.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("semantic.target", self.resolve(session).kind)
        source = session.state.cards[source.object_id]
        self.assertEqual("graveyard", source.zone)
        schema = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertNotIn(source.ref, schema["legal_refs"])
        self.assertIn(target.ref, schema["legal_refs"])
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(target.object_id, session.state.players["B"].zones["library"][0])
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_original_landscaper_typecycling_and_preflight_use_the_trusted_paths(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        session = self.session(33886322)
        source = self.add(session.engine, "Landscaper Colos", zone="hand")
        action = self._witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, {"C": 1, "W": 1})
        self.assertTrue(action["id"].startswith("activate:" + source.ref + ":"))
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual("semantic.search", self.resolve(session).kind)
        candidates = session.packet("pilot:A", full=True)["decision"]["ctx"]["search_cards"]
        self.assertTrue(candidates)
        chosen_ref = candidates[0]["id"]
        self.assertNotIn(chosen_ref, json.dumps(session.packet("pilot:B", full=True)))
        chosen = session.act("pilot:A", {"action_id": "choose", "search_card": chosen_ref})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertTrue(any(card.ref == chosen_ref and card.zone == "hand" for card in session.state.cards.values()))
        self.replay(session, load=True)

        names = ("Landscaper Colos", "Noxious Revival")
        deck = DeckDefinition("Owner library preflight",
            [DeckEntry("Generic Bound Commander", 1, "commander"), *(DeckEntry(name, 1) for name in names),
             DeckEntry("Generic Bound Plains", 97)], ["Generic Bound Commander"])
        report = semantic_preflight(self.db, deck)
        rows = {row["name"]: row for row in report["cards"] if row["name"] in names}
        self.assertEqual(set(names), set(rows))
        for name, row in rows.items():
            with self.subTest(name=name):
                self.assertEqual("fully_playable", row["status"], row["unresolved"])
                self.assertEqual([], row["unresolved"])

    def test_original_bauble_draws_with_zero_targets_and_stops_on_all_illegal_targets(self):
        for selected in (False, True):
            with self.subTest(selected=selected):
                session = self.session(33886305 + selected)
                engine = session.engine
                source = self.add(engine, "Conjurer's Bauble")
                target = self.add(engine, "Generic Bound Body", zone="graveyard", ref="bauble-target")
                remover = self.add(engine, "Crypt Creeper", seat="B")
                self.assert_whole_admission(session, source.printed_name)
                action = self.ready(session, source, {}, "graveyard")
                self.checkpoint(session)
                before = len(session.state.players["A"].zones["hand"])
                accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"],
                    "targets": [target.ref] if selected else [], "pay": "auto"})
                if selected:
                    self.assertTrue(session.act("pilot:A", {"action_id": "pass"}).ok)
                    actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    response = next(row for row in actions if row["id"].startswith("activate:" + remover.ref + ":"))
                    accepted = session.act("pilot:B", {"action_id": response["id"], "targets": [target.ref], "pay": "auto"})
                    self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(before + (0 if selected else 1), len(session.state.players["A"].zones["hand"]))
                self.assertEqual("exile" if selected else "graveyard", session.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                self.replay(session, load=True)

    def test_original_graveyard_library_activations_preserve_owner_position_and_replay(self):
        for name, mana, position in (("Barkform Harvester", {"C": 2}, 0), ("Volrath's Stronghold", {"B": 2}, -1)):
            with self.subTest(source=name):
                session = self.session(338010 + (position == 0))
                source = self.add(session.engine, name)
                target = self.add(session.engine, "Generic Bound Body", zone="graveyard")
                wrong = self.add(session.engine, "Generic Bound Body", seat="B", zone="graveyard", ref="foreign-grave-card")
                self.assert_whole_admission(session, name)
                action = self.ready(session, source, mana, "graveyard")
                legal = action["target_schema"]["legal_refs"]
                self.assertIn(target.ref, legal)
                self.assertNotIn(wrong.ref, legal)
                self.checkpoint(session)
                before = authoritative_state_hash(session.state)
                rejected = session.act("pilot:A", {"action_id": action["id"], "targets": [wrong.ref], "pay": "auto"})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                session = self.replay(session, load=True)
                self.resolve(session)
                self.assertEqual("library", session.state.cards[target.object_id].zone)
                self.assertEqual(target.object_id, session.state.players["A"].zones["library"][position])
                self.assertEqual("graveyard", session.state.cards[wrong.object_id].zone)
                for seat in "BCD":
                    public = session.packet("pilot:" + seat, full=True)["state"]
                    self.assertIsInstance(public["players"]["A"]["lib_n"], int)
                    self.assertNotIn("lib", public["players"]["A"])
                self.replay(session, load=True)

    def test_original_tel_jilad_stylus_can_put_a_permanent_its_owner_does_not_control_on_bottom(self):
        session = self.session(338014)
        source = self.add(session.engine, "Tel-Jilad Stylus")
        owned = self.add(session.engine, "Generic Bound Body", seat="B", ref="owned-but-borrowed")
        owned.owner = "A"
        borrowed = self.add(session.engine, "Generic Bound Body", ref="controlled-but-foreign")
        borrowed.owner = "B"
        self.assert_whole_admission(session, source.printed_name)
        library = list(session.state.players["A"].zones["library"])
        other_library = list(session.state.players["B"].zones["library"])
        action = self.ready(session, source, {}, "battlefield")
        offered = action["target_schema"]["legal_refs"]
        self.assertIn(source.ref, offered)
        self.assertIn(owned.ref, offered)
        self.assertNotIn(borrowed.ref, offered)
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        for principal, ref in (("pilot:B", owned.ref), ("pilot:A", borrowed.ref)):
            denied = session.act(principal, {"action_id": action["id"], "targets": [ref], "pay": "auto"})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [owned.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual([owned.object_id, *library], session.state.players["A"].zones["library"])
        self.assertEqual(other_library, session.state.players["B"].zones["library"])
        self.assertEqual("library", session.state.cards[owned.object_id].zone)
        for seat in "BCD":
            self.assertNotIn("lib", session.packet("pilot:" + seat, full=True)["state"]["players"]["A"])
        self.replay(session, load=True)

    def test_original_king_crab_returns_borrowed_green_creature_to_owners_library(self):
        session = self.session(338012)
        source = self.add(session.engine, "King Crab")
        target = self.add(session.engine, "Generic Owner Library Green Body")
        target.owner = "B"
        wrong = self.add(session.engine, "Generic Bound Body", seat="B")
        self.assert_whole_admission(session, source.printed_name)
        before_a = len(session.state.players["A"].zones["library"])
        before_b = len(session.state.players["B"].zones["library"])
        action = self.ready(session, source, {"U": 2}, "battlefield")
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.assertNotIn(wrong.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        denied = session.act("pilot:B", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual(target.object_id, session.state.players["B"].zones["library"][-1])
        self.assertEqual(before_b + 1, len(session.state.players["B"].zones["library"]))
        self.assertEqual(before_a, len(session.state.players["A"].zones["library"]))
        self.assertEqual("library", session.state.cards[target.object_id].zone)
        self.replay(session, load=True)

    def test_original_graveyard_library_target_revalidates_after_creeper_response(self):
        session = self.session(338013)
        source = self.add(session.engine, "Barkform Harvester")
        target = self.add(session.engine, "Generic Bound Body", zone="graveyard")
        remover = self.add(session.engine, "Crypt Creeper", seat="B")
        self.assert_whole_admission(session, source.printed_name)
        self.assert_whole_admission(session, remover.printed_name)
        action = self.ready(session, source, {"C": 2}, "graveyard")
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(session.act("pilot:A", {"action_id": "pass"}).ok)
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(action for action in actions if action["id"].startswith("activate:" + remover.ref + ":"))
        response = session.act("pilot:B", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(response.ok, response.summary)
        self.resolve(session)
        self.assertEqual("exile", session.state.cards[target.object_id].zone)
        self.assertNotIn(target.object_id, session.state.players["A"].zones["library"])
        self.assertEqual("graveyard", session.state.cards[remover.object_id].zone)
        self.assertEqual(0, session.state.players["A"].mana_pool.get("C", 0))
        self.replay(session, load=True)


class EventLibraryDepartureNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='departed-library.sqlite3',
        sources=('bound-effect-program-cards.json', 'fixed-public-zone-move-cards.json'),
        deck_name='Departed library moves',
        land_count=14,
    )

    def test_original_oketra_departure_choice_uses_controller_and_owner(self):
        for exile in (False, True):
            with self.subTest(exile=exile):
                session = self.session(725_300 + int(exile))
                engine = session.engine
                god = self.add(engine, "God-Eternal Oketra", seat="B")
                engine.change_control(god.object_id, "A")
                removal = self.add(engine, "Swords to Plowshares" if exile else "Murder", seat="C", zone="hand")
                self.assert_closed(session, god)
                self.assert_closed(session, removal)
                self.prepare(session)
                session.state.players["C"].mana_pool.update({"W": 1} if exile else {"C": 1, "B": 2})
                owner_library = list(session.state.players["B"].zones["library"])
                controller_library = list(session.state.players["A"].zones["library"])
                self.checkpoint(session)
                self.cast(session, "C", removal, [god.ref])
                decision = self.resolve(session)
                self.assertEqual("semantic.choice", decision.kind)
                self.assertEqual(["A"], decision.actors)
                self.assertEqual("exile" if exile else "graveyard", session.state.cards[god.object_id].zone)
                command = {"action_id": "choose", "choice": "apply" if exile else "decline"}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = scenario.accepted_action(self, session.act, "pilot:A", command)
                self.assertIsNone(self.resolve(session))
                if exile:
                    self.assertEqual("library", session.state.cards[god.object_id].zone)
                    owner_library.insert(len(owner_library) - 2, god.object_id)
                else:
                    self.assertEqual("graveyard", session.state.cards[god.object_id].zone)
                self.assertEqual(owner_library, session.state.players["B"].zones["library"])
                self.assertEqual(controller_library, session.state.players["A"].zones["library"])
                self.replay(session)

    def test_original_alabaster_dragon_shuffles_after_its_graveyard_card_is_exiled(self):
        session = self.session(725_310)
        engine = session.engine
        dragon = self.add(engine, "Alabaster Dragon")
        crypt = self.add(engine, "Tormod's Crypt", seat="B")
        removal = self.add(engine, "Murder", seat="C", zone="hand")
        for card in (dragon, crypt, removal):
            self.assert_closed(session, card)
        self.prepare(session)
        session.state.players["C"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(session)
        self.cast(session, "C", removal, [dragon.ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[dragon.object_id].zone)
        self.priority(session, "B")
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"].startswith("activate:" + crypt.ref + ":"))
        activated = session.act("pilot:B", {"action_id": offer["id"], "targets": ["A"], "pay": "auto"})
        self.assertTrue(activated.ok, activated.summary)
        self.resolve_top(session)
        self.assertEqual("exile", session.state.cards[dragon.object_id].zone)
        before = list(session.state.players["A"].zones["library"])
        self.assertIsNone(self.resolve(session))
        after = session.state.players["A"].zones["library"]
        self.assertEqual("exile", session.state.cards[dragon.object_id].zone)
        self.assertCountEqual(before, after)
        self.assertNotEqual(before, after)
        self.replay(session)


if __name__ == "__main__":
    unittest.main()


class StonespeakerCrystalNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='stonespeaker-crystal.sqlite3',
        sources=('bound-effect-program-cards.json', 'stonespeaker-crystal-cards.json'),
        deck_name='Selected graveyards',
    )

    def test_stonespeaker_pays_once_exiles_legal_selected_graveyards_and_draws_if_resolved(self):
        for index, scene in enumerate(("zero", "both", "partial", "all_illegal")):
            with self.subTest(scene=scene):
                game = self.session(74218630 + index)
                source = self.add(game.engine, "Stonespeaker Crystal")
                graveyard = {seat: self.add(game.engine, "Grizzly Bears", zone="graveyard", seat=seat,
                                            ref=f"stonespeaker-graveyard-{seat}") for seat in "ABCD"}
                second = self.add(game.engine, "Murder", zone="graveyard", seat="C", ref="stonespeaker-second-C")
                self.assert_closed(game, source)
                game.state.config.semantic_policy = "trusted_only"
                scenario.prepare_checkpoint(self, game, mana={"C": 2})
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:")
                           and row.get("target_schema"))
                before = authoritative_state_hash(game.state)
                for bad in (["B", "B"], [graveyard["B"].ref], ["E"]):
                    result = game.act("pilot:A", {"action_id": action["id"], "targets": bad, "pay": "auto"})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                chosen = [] if scene == "zero" else ["B"] if scene == "all_illegal" else ["B", "C"]
                before_hand = len(game.state.players["A"].zones["hand"])
                accepted = game.act("pilot:A", {"action_id": action["id"], "targets": chosen, "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(0, game.state.players["A"].mana_pool["C"])
                if scene in {"partial", "all_illegal"}:
                    self.priority(game, "B")
                    departed = game.act("pilot:B", {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertTrue(departed.ok, departed.summary)
                    self.assertFalse(game.state.players["B"].in_game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before_hand + int(scene != "all_illegal"), len(game.state.players["A"].zones["hand"]))
                for seat in "ABCD":
                    if seat == "B" and scene in {"partial", "all_illegal"}:
                        continue
                    expected = "exile" if seat in chosen else "graveyard"
                    self.assertEqual(expected, game.state.cards[graveyard[seat].object_id].zone)
                self.assertEqual("exile" if "C" in chosen else "graveyard", game.state.cards[second.object_id].zone)
                self.replay(game, load=True)

    def test_stonespeaker_keeps_the_printed_sacrifice_and_selected_graveyard_draw_order(self):
        from quorune.compiler import activation_paid_sacrifice_results
        from quorune.rules.public_zone_move_capability_shapes import (
            SELECTED_GRAVEYARDS_DRAW_CAPABILITY, selected_graveyards_draw_effects, selected_graveyards_draw_target_schema,
        )

        record = self.db.lookup("Stonespeaker Crystal", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        compiled = compile_oracle_card(record, **options)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node, = (node for node in compiled.faces[0].nodes if node.target_schema)
        self.assertEqual(selected_graveyards_draw_target_schema(), node.target_schema)
        self.assertEqual(selected_graveyards_draw_effects(), tuple(node.effects))
        self.assertIn(SELECTED_GRAVEYARDS_DRAW_CAPABILITY, node.capability_dependencies)
        changed = replace(record, oracle_text=record.oracle_text.replace("{2}, {T}", "{3}, {T}"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        with patch.object(activation_paid_sacrifice_results, "_selected_graveyards_draw_activation_result", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)


class NonhistoricNonlandReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "nonhistoric-return.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "fixed-public-zone-move-cards.json"], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Nonhistoric return")

    def save_replay(self, game, name):
        from hashlib import file_digest
        from quorune.record import authoritative_state_hash, replay_record

        parent = os.environ.get("QUORUNE_NONHISTORIC_RECORD_PARENT")
        if parent is None:
            self.replay(game, load=True)
            return
        destination = Path(parent) / name
        game.save(destination)
        result = replay_record(destination, self.db, verify=True)
        self.assertTrue(result["ok"], result)
        state_hash = authoritative_state_hash(game.state)
        self.assertEqual(state_hash, result["final_state_hash"])
        with (destination / "manifest.json").open("rb") as handle:
            manifest_hash = file_digest(handle, "sha256").hexdigest()
        destination.with_suffix(".receipt.json").write_text(
            json.dumps({"manifest_sha256": manifest_hash, "final_state_sha256": state_hash,
                        "commands": len(game.commands)}, indent=2) + "\n", encoding="utf-8",
        )

    def test_actual_desynchronization_reads_live_independent_exclusions_and_returns_to_actual_owners(self):
        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(700616161)
        engine = game.engine
        spell = self.add(engine, "Desynchronization", zone="hand")
        borrow = self.add(engine, "Act of Treason", zone="hand")
        borrowed = self.add(engine, "Grizzly Bears", seat="B", ref="borrowed-nonhistoric")
        untouched = self.add(engine, "Grizzly Bears", seat="D", ref="other-nonhistoric")
        coated = self.add(engine, "Birds of Paradise", seat="C")
        coating = self.add(engine, "Liquimetal Coating", seat="B")
        keep = [self.add(engine, name, seat=seat) for name, seat in (
            ("Forest", "A"), ("Sol Ring", "B"), ("Isamaru, Hound of Konda", "C"),
            ("The Birth of Meletis", "D"), ("The One Ring", "A"), ("Darksteel Citadel", "B"),
        )]
        for card in (spell, borrow, coating):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "R": 1, "U": 2})
        self.cast_for(game, "A", borrow, [borrowed.ref], reserve={"C": 2, "U": 2})
        self.resolve_top(game)
        self.assertEqual(("B", "A"), (game.state.cards[borrowed.object_id].owner,
                                     game.state.cards[borrowed.object_id].controller))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"cast:{spell.ref}"))
        self.assertFalse(offer.get("target_schema"))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offer["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell)
        self.assertFalse(game.state.stack[-1].targets)
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (row for row in actions if row["id"].startswith(f"activate:{coating.ref}:"))
        result = game.act("pilot:B", {"action_id": activation["id"], "targets": [coated.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        live = engine._effective_card_data(game.state.cards[coated.object_id])
        self.assertIn("artifact", engine._type_parts(live["type_line"])[0])
        self.save_replay(game, "desynchronization-pending-game-record")
        observe = ZoneTransitionOwner._publish_simultaneous_zone_batch
        batches = []
        expected = {borrowed.object_id, untouched.object_id}

        def record_batch(owner, snapshots, *args, **kwargs):
            members = {card.object_id for card, _ in snapshots}
            if expected.intersection(members):
                batches.append(members)
            return observe(owner, snapshots, *args, **kwargs)

        with patch.object(ZoneTransitionOwner, "_publish_simultaneous_zone_batch", record_batch):
            self.assertIsNone(self.resolve(game))
        self.assertEqual([expected], batches)
        for card in (*keep, coating, coated):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        for card, seat in ((borrowed, "B"), (untouched, "D")):
            current = game.state.cards[card.object_id]
            self.assertEqual((seat, "hand"), (current.owner, current.zone))
            self.assertIn(card.object_id, game.state.players[seat].zones["hand"])
            self.assertNotIn(card.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.save_replay(game, "desynchronization-batch-game-record")

    def test_actual_desynchronization_empty_set_resolves_without_a_choice(self):
        game = self.session(700616162)
        spell = self.add(game.engine, "Desynchronization", zone="hand")
        land = self.add(game.engine, "Forest", seat="B")
        artifact = self.add(game.engine, "Sol Ring", seat="C")
        self.prepare(game, mana={"C": 2, "U": 2})
        self.assert_closed(game, spell)
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["battlefield", "battlefield", "graveyard"],
                         [game.state.cards[card.object_id].zone for card in (land, artifact, spell)])
        self.save_replay(game, "desynchronization-empty-game-record")

    def test_nonhistoric_return_admission_rejects_each_omitted_exclusion(self):
        from dataclasses import replace
        from test_controller_creature_keyword_absence import register_card
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.public_zone_moves import NONHISTORIC_NONLAND_RETURN_CAPABILITY
        from quorune.replacement.immutable import thaw_value

        profile = "commander_review"
        record = self.db.lookup("Desynchronization", fuzzy=False)
        binding, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertIsNone(program.target_schema)
        for key, omitted in (("excluded_types", "land"), ("excluded_types", "artifact"),
                             ("excluded_subtypes", "saga"), ("excluded_supertypes", "legendary")):
            effects = deepcopy(thaw_value(program.effects))
            effects[0]["set"]["query"][key].remove(omitted)
            changed = replace(program, effects=effects)
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile=profile,
            )["strict"], omitted)
        deps = tuple(value for value in program.capability_dependencies if value != NONHISTORIC_NONLAND_RETURN_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=profile).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=profile)
        self.assertFalse(result["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{NONHISTORIC_NONLAND_RETURN_CAPABILITY}", result["blockers"])
        for text in (record.oracle_text.replace("each nonland permanent", "target nonland permanent"),
                     record.oracle_text.replace("not historic", "historic or tapped"),
                     record.oracle_text.replace("owner's hand", "owner's library")):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(record, oracle_text=text), capability_registry=self.registry, capability_profile=profile,
            ).status)


class LegendarySpellExileNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='legendary-spell-exile.sqlite3',
        sources=('bound-effect-program-cards.json', 'fixed-public-zone-move-cards.json'),
        deck_name='Legendary spell',
        land='Generic Bound Plains',
    )

    def test_legendary_spell_reminder_requires_its_matching_type_line(self):
        oracle = (
            "(You may cast a legendary sorcery only if you control a legendary creature or planeswalker.)\n"
            "Exile all nonland permanents that aren't legendary."
        )
        record = card_record(oracle, type_line="Legendary Sorcery")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIsNone(node.target_schema)
        spec = PublicZoneMoveSetSpec.from_dict(node.effects[0]["set"])
        self.assertEqual(("land",), spec.query.excluded_types)
        self.assertEqual(("legendary",), spec.query.excluded_supertypes)
        for mutation in (
            replace(record, type_line="Sorcery"),
            replace(record, oracle_text=oracle.replace("planeswalker", "artifact")),
        ):
            with self.subTest(mutation=mutation.type_line):
                changed = compile_oracle_card(mutation, capability_registry=self.registry)
                self.assertNotEqual("exact", changed.status)

    def test_actual_blast_denies_only_legendary_artifact_and_exiles_untargeted_batch(self):
        from quorune.rules.casting.model import CastProposalError, CastProposalRequest
        from quorune.rules.casting.proposal import build_cast_offer, build_cast_proposal

        session = self.session(1631001)
        engine = session.engine
        source = self.add(engine, "Urza's Ruinous Blast", zone="hand")
        artifact = self.add(engine, "The One Ring")
        land = self.add(engine, "Great Furnace")
        opponent_legend = self.add(engine, "Isamaru, Hound of Konda", seat="B")
        first = self.add(engine, "Sol Ring", seat="B")
        second = self.add(engine, "Sol Ring", seat="C", ref="blast-second-ring")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 4, "W": 1})
        blocked = build_cast_offer(engine, "A", source)
        self.assertEqual("legendary_spell_cast_restriction", blocked.reason)
        before = authoritative_state_hash(session.state)
        with self.assertRaises(CastProposalError) as rejected:
            build_cast_proposal(engine, CastProposalRequest("A", source.ref, ("hand",)))
        self.assertEqual(blocked.reason, rejected.exception.reason)
        self.assertEqual(before, authoritative_state_hash(session.state))

        walker = self.add(engine, "Karn, Scion of Urza")
        walker.counters["loyalty"] = 5
        self.prepare(session)
        self.assertEqual("payable", build_cast_offer(engine, "A", source).status)
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.assertFalse(session.state.stack[-1].targets)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        for permanent in (artifact, land, opponent_legend, walker):
            self.assertEqual("battlefield", session.state.cards[permanent.object_id].zone)
        for permanent in (first, second):
            self.assertEqual("exile", session.state.cards[permanent.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.replay(session)

    def test_actual_blast_resolves_after_only_creature_qualifier_leaves(self):
        session = self.session(1631002)
        source = self.add(session.engine, "Urza's Ruinous Blast", zone="hand")
        qualifier = self.add(session.engine, "Isamaru, Hound of Konda")
        other = self.add(session.engine, "Sol Ring", seat="C")
        bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand")
        self.add(session.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, session, mana={"C": 4, "W": 1})
        self.cast(session, "A", source)
        self.cast_for(session, "B", bounce, (qualifier.ref,))
        self.resolve_top(session)
        self.assertEqual("hand", session.state.cards[qualifier.object_id].zone)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[other.object_id].zone)
        self.replay(session)


class RepeatPrivateLandEntryTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='repeat-private-land-entry.sqlite3',
        sources=('repeat-private-land-entry-cards.json',),
        deck_name='Repeat private land entry',
    )

    def setup(self, seed):
        game = self.session(seed)
        host = game.engine
        for oid in tuple(game.state.players["A"].zones["hand"]):
            host.move_card(oid, "library", reason="Initial test library", log=False, semantic_events=False)
        initial_land = self.add(host, "Forest", ref="initial-battlefield-land")
        source = self.add(host, "Cultivator Colossus", zone="hand", ref="colossus-source")
        secret = self.add(host, "Shock", zone="hand", ref="private-nonland")
        self.assert_closed(game, source)
        return game, source, secret, initial_land

    def library(self, game, *cards):
        zone = game.state.players["A"].zones["library"]
        for card in reversed(cards):
            zone.remove(card.object_id)
            zone.append(card.object_id)

    def cast_colossus(self, game, source):
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana={"G": 7})
        self.cast(game, "A", source)
        self.resolve_top(game)
        return game.state.stack[-1]

    def offered(self, game):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, list(decision.actors)))
        public = game.packet("pilot:A", full=True)["decision"]
        row, = public["legal_actions"]
        self.assertEqual("card", row["choice_schema"]["field"])
        return set(row["choice_schema"]["legal_refs"])

    def private(self, game, *cards):
        import json

        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            for card in cards:
                self.assertNotIn(game.state.cards[card.object_id].ref, packet)
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])

    def choose_land(self, game, card=None, *, seat="A", accepted=True):
        before = authoritative_state_hash(game.state)
        command = {"action_id": "choose"}
        if card is not None:
            command["card"] = game.state.cards[card.object_id].ref
        result = game.act("pilot:" + seat, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def stats(self, game, source):
        return tuple(game.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness"))

    def test_colossus_repeats_with_new_drawn_lands_and_holds_landfall_until_decline(self):
        game, source, secret, _ = self.setup(120109901)
        tracker = self.add(game.engine, "Canopy Baloth")
        first = self.add(game.engine, "Plains", zone="hand", ref="initial-offered-land")
        second = self.add(game.engine, "Forest", zone="library", ref="land-drawn-for-second-offer")
        third = self.add(game.engine, "Plains", zone="library", ref="unchosen-third-land")
        self.assert_closed(game, tracker)
        self.library(game, second, third)
        original = self.cast_colossus(game, source)
        before_power = game.engine._numeric_stat(tracker.object_id, "power")
        self.assertEqual((1, 1), self.stats(game, source))
        self.assertIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.resolve(game)
        self.assertEqual({first.ref}, self.offered(game))
        self.private(game, first, second, third, secret)
        self.choose_land(game, secret, accepted=False)
        self.choose_land(game, first, seat="B", accepted=False)
        game = self.replay(game, load=True)
        before_draw = len(game.state.players["A"].draw_history)
        for indexed, (land, upcoming) in enumerate(((first, second), (second, third)), start=1):
            self.choose_land(game, land)
            current = game.state.cards[land.object_id]
            self.assertEqual(("battlefield", "A", True), (current.zone, current.controller, current.tapped))
            self.assertEqual([original.ref], [item.ref for item in game.state.stack])
            drawn = game.state.cards[upcoming.object_id]
            self.assertEqual("hand", drawn.zone)
            self.assertNotEqual(upcoming.logical_object_id, drawn.logical_object_id)
            self.assertEqual({drawn.ref}, self.offered(game))
            self.assertEqual(before_draw + indexed, len(game.state.players["A"].draw_history))
            self.assertEqual((1 + indexed, 1 + indexed), self.stats(game, source))
            self.private(game, upcoming, secret)
            game = self.replay(game, load=True)

        self.choose_land(game)
        self.assertEqual("hand", game.state.cards[third.object_id].zone)
        self.assertEqual(before_draw + 2, len(game.state.players["A"].draw_history))
        pending = game.state.pending_decision
        if pending is not None and pending.kind == "trigger.order":
            ids = [row["id"] for row in pending.payload_by_actor["A"]["triggers"]]
            result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": ids})
        self.assertEqual([tracker.object_id] * 2, [item.source_object_id for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before_power + 4, game.engine._numeric_stat(tracker.object_id, "power"))
        self.replay(game, load=True)

    def add_destination_redirect(self, game):
        from hashlib import sha256
        from quorune.compiler.program_generation import rulings_source_hash
        from quorune.semantics import SemanticProgram

        provider = self.add(game.engine, "Generic Bound Body", seat="B", ref="typed-diversion-test-provider")
        record = self.db.by_oracle_id(provider.oracle_id)
        capabilities = ["zone.change.destination_replacement"]
        program = SemanticProgram(
            key="fixture:land-entry-diversion", label="Replace opponent battlefield destination",
            oracle_id=provider.oracle_id, ability_id="static:front:land-entry-diversion",
            active_zone="battlefield", event="zone.change", trust_level="trusted",
            provenance={
                "source_oracle_hash": sha256(record.oracle_text.encode("utf-8")).hexdigest(),
                "source_rulings_hash": rulings_source_hash(self.db, record),
                "authored_by": "test_fixture", "review_status": "reviewed",
            },
            tests=["test_colossus_draws_and_repeats_after_an_accepted_land_move_is_diverted"],
            handlers=[{
                "handler_id": "replacement.zone.destination.v1", "schema_version": 1, "event": "zone.change",
                "condition": {"destination": "battlefield", "object_kind": "card", "owner_relation": "opponent"},
                "destination": "exile", "counters": {},
            }],
            capability_dependencies=capabilities,
            capability_closure=self.registry.closure(capabilities, profile="commander_review").to_dict(),
        )
        game.engine.semantics.put(program)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))

    def test_colossus_draws_and_repeats_after_an_accepted_land_move_is_diverted(self):
        game, source, secret, _ = self.setup(120109902)
        first = self.add(game.engine, "Plains", zone="hand", ref="accepted-diverted-land")
        next_land = self.add(game.engine, "Forest", zone="library", ref="land-after-diversion")
        self.library(game, next_land)
        tracker = self.add(game.engine, "Canopy Baloth")
        self.assert_closed(game, tracker)
        original = self.cast_colossus(game, source)
        # This typed replacement is a test fixture staged before the original
        # trigger resolves. The real action owner and replay restore it normally.
        self.add_destination_redirect(game)
        self.checkpoint(game)
        candidate = self.resolve(game)
        self.assertEqual("semantic.choice", candidate.kind)
        self.assertEqual({first.ref}, self.offered(game))
        before_draw = len(game.state.players["A"].draw_history)
        game = self.replay(game, load=True)
        self.choose_land(game, first)
        self.assertEqual("exile", game.state.cards[first.object_id].zone)
        self.assertEqual((1, 1), self.stats(game, source))
        self.assertEqual(before_draw + 1, len(game.state.players["A"].draw_history))
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        drawn = game.state.cards[next_land.object_id]
        self.assertEqual("hand", drawn.zone)
        self.assertNotEqual(next_land.logical_object_id, drawn.logical_object_id)
        self.assertEqual({drawn.ref}, self.offered(game))
        self.private(game, next_land, secret)
        game = self.replay(game, load=True)
        self.choose_land(game)
        self.assertFalse(any(item.source_object_id == tracker.object_id for item in game.state.stack))
        self.assertEqual("hand", game.state.cards[next_land.object_id].zone)
        self.replay(game, load=True)

    def test_colossus_stops_without_a_draw_when_there_is_no_eligible_land(self):
        game, source, secret, _ = self.setup(120109903)
        top = self.add(game.engine, "Forest", zone="library", ref="unlooked-at-top-land")
        self.library(game, top)
        self.cast_colossus(game, source)
        before = len(game.state.players["A"].draw_history)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, len(game.state.players["A"].draw_history))
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        self.assertEqual("hand", game.state.cards[secret.object_id].zone)
        self.assertEqual((1, 1), self.stats(game, source))
        self.replay(game, load=True)

    def test_colossus_repeat_requires_its_private_tapped_land_shape_and_original_entry_program(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.hand_entry_followup import HAND_ENTRY_DRAW_REPEAT_CAPABILITY as cap

        game, source, _, _ = self.setup(120109904)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if cap in row.capability_dependencies)
        deps = [value for value in program.capability_dependencies if value != cap]
        effect, = program.effects
        for changed in (
            replace(program, effects=[{**effect, "tapped": False}]),
            replace(program, effects=[{**effect, "followup": {"kind": "repeat_only"}}]),
            replace(program, event="step.begin"),
            replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile="commander_review").to_dict()),
        ):
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                         profile="commander_review")["strict"])


WAKE_THE_PAST = "Wake the Past"


class ArtifactBatchHasteTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='wake-the-past.sqlite3',
        sources=('wake-the-past-cards.json',),
        deck_name='Artifact batch haste',
    )

    def send(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def start(self, game, spell, *, extra_white=False):
        self.assert_closed(game, spell)
        self.prepare(game, actor="A", active="A", mana={"C": 5, "R": 1, "W": 2 if extra_white else 1})
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool["B"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", spell, reserve={"W": 1} if extra_white else None)
        self.assertEqual([], list(game.state.stack[-1].targets))

    def zone(self, game, card):
        return game.state.cards[card.object_id].zone

    def haste(self, game, card):
        return "haste" in game.engine._combat_keywords(game.state.cards[card.object_id])

    def test_actual_returned_incarnations_crew_attack_and_expire_without_hasting_other_cards(self):
        game = self.session(1555001)
        spell = self.add(game.engine, WAKE_THE_PAST, zone="hand")
        crew_card = self.add(game.engine, "Consulate Dreadnought", zone="graveyard")
        first = self.add(game.engine, "Memnite", zone="graveyard")
        second = self.add(game.engine, "Ornithopter", zone="graveyard")
        land = self.add(game.engine, "Darksteel Citadel", zone="graveyard")
        remove_card = self.add(game.engine, "Sol Ring", zone="graveyard")
        opponent = self.add(game.engine, "Ornithopter", seat="C", zone="graveyard", ref="wake-opponent-graveyard")
        nonartifact = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        old_artifact = self.add(game.engine, "Memnite", ref="wake-preexisting-memnite")
        body = self.add(game.engine, "Colossal Dreadmaw")
        hidden = self.add(game.engine, "Memnite", seat="D", zone="hand", ref="wake-hidden-fourth")
        cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        for card in (crew_card, cremate, blink):
            self.assert_closed(game, card)
        self.start(game, spell, extra_white=True)
        self.cast_for(game, "B", cremate, [remove_card.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = (crew_card, first, second, land)
        self.assertEqual(["battlefield"] * 4, [self.zone(game, card) for card in returned])
        self.assertTrue(all(self.haste(game, card) for card in returned))
        self.assertEqual(("exile", "graveyard", "graveyard"), tuple(
            self.zone(game, card) for card in (remove_card, opponent, nonartifact)))
        self.assertFalse(self.haste(game, old_artifact))
        (result,) = [event for event in game.state.events if event.code == "effect.public_zone_move_set"]
        self.assertEqual((4, set(card.object_id for card in returned)),
                         (result.details["affected_count"], set(result.changed_objects)))
        (effect,) = [effect for effect in game.state.continuous_effects if effect.source_id == spell.object_id]
        self.assertEqual({(card.object_id, game.state.cards[card.object_id].logical_object_id) for card in returned},
                         {(identity.object_id, identity.logical_object_id) for identity in effect.locked_objects})

        self.cast_for(game, "A", blink, [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.zone(game, first))
        self.assertFalse(self.haste(game, first))
        self.priority(game, "A")
        opts = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        crew_offer, = [row for row in opts if row["id"].startswith(f"activate:{crew_card.ref}:")]
        crew_command = {"action_id": crew_offer["id"], "cost_cards": [body.ref]}
        self.send(game, "D", crew_command, valid=False)
        self.send(game, "A", crew_command)
        self.assertIsNone(self.resolve(game))
        data = game.engine._effective_card_data(game.state.cards[crew_card.object_id])
        self.assertIn("creature", game.engine._type_parts(data["type_line"])[0])
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        self.send(game, "A", {"action_id": "attack", "attackers": {first.ref: "B"}}, valid=False)
        self.send(game, "A", {"action_id": "attack", "attackers": {crew_card.ref: "B", second.ref: "C"}})
        self.assertEqual({crew_card.object_id: "B", second.object_id: "C"}, game.state.combat.attackers)
        for viewer in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{viewer}", full=True)))
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.active_player == "B"
                   and current.state.pending_decision.kind == "priority")
        self.assertTrue(all(not self.haste(game, card) for card in returned))
        self.replay(game, load=True)

    def test_actual_artifact_aura_uses_existing_legal_attachment_and_other_arrivals_remain_atomic(self):
        for has_existing_creature in (True, False):
            with self.subTest(existing_creature=has_existing_creature):
                game = self.session(1555002 + int(has_existing_creature))
                spell = self.add(game.engine, WAKE_THE_PAST, zone="hand")
                mycosynth = self.add(game.engine, "Encroaching Mycosynth")
                aura = self.add(game.engine, "Rancor", zone="graveyard")
                arrival = self.add(game.engine, "Memnite", zone="graveyard")
                noncreature = self.add(game.engine, "Sol Ring", zone="graveyard")
                opponent = self.add(game.engine, "Grizzly Bears", seat="B") if has_existing_creature else None
                for card in (mycosynth, aura):
                    self.assert_closed(game, card)
                data = game.engine._effective_card_data(aura)
                self.assertEqual({"artifact", "enchantment"}, game.engine._type_parts(data["type_line"])[0])
                self.start(game, spell)
                if has_existing_creature:
                    choice = self.resolve(game)
                    self.assertEqual(("aura.entry", ["A"]), (choice.kind, choice.actors))
                    view = game.packet("pilot:A", full=True)["decision"]
                    self.assertEqual({opponent.ref}, set(view["ctx"]["target_schema"]["legal_refs"]))
                    self.assertEqual(["graveyard"] * 3, [self.zone(game, card) for card in (aura, arrival, noncreature)])
                    self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                    game = self.replay(game, load=True)
                    self.send(game, "B", {"action_id": "choose", "aura_target": opponent.ref}, valid=False)
                    self.send(game, "A", {"action_id": "choose", "aura_target": arrival.ref}, valid=False)
                    self.send(game, "A", {"action_id": "choose", "aura_target": opponent.ref})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(("battlefield", "battlefield"), (self.zone(game, arrival), self.zone(game, noncreature)))
                self.assertTrue(self.haste(game, arrival) and self.haste(game, noncreature))
                if has_existing_creature:
                    self.assertEqual(("battlefield", opponent.object_id), (self.zone(game, aura),
                                     game.state.cards[aura.object_id].attached_to))
                    self.assertTrue(self.haste(game, aura))
                    self.assertFalse(self.haste(game, opponent))
                else:
                    self.assertEqual("graveyard", self.zone(game, aura))
                    (effect,) = [effect for effect in game.state.continuous_effects if effect.source_id == spell.object_id]
                    self.assertEqual({arrival.object_id, noncreature.object_id},
                                     {subject.object_id for subject in effect.locked_objects})
                self.replay(game, load=True)

    def test_actual_empty_set_finishes_without_a_continuous_effect(self):
        game = self.session(1555004)
        spell = self.add(game.engine, WAKE_THE_PAST, zone="hand")
        other = self.add(game.engine, "Memnite", seat="C", zone="graveyard")
        self.start(game, spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.zone(game, other))
        self.assertFalse(any(effect.source_id == spell.object_id for effect in game.state.continuous_effects))
        self.replay(game, load=True)

    def test_whole_spell_and_return_haste_authority_reject_malformed_scope(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.public_zone_moves import ARTIFACT_HASTE_RETURN_CAPABILITY, artifact_haste_return_spec
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup(WAKE_THE_PAST, fuzzy=False)
        settings = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        compiled = compile_oracle_card(card, **settings)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node, = compiled.faces[0].nodes
        self.assertIsNone(node.target_schema)
        expected = {"op": "move_public_zone_set", "source": "$source", "set": artifact_haste_return_spec().to_dict()}
        self.assertEqual((expected,), node.effects)
        self.assertIn(ARTIFACT_HASTE_RETURN_CAPABILITY, node.capability_dependencies)
        report, semantics = register_card(self.db, self.registry, WAKE_THE_PAST)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = semantics.programs_for_oracle(card.oracle_id, event="resolve")
        reduced = tuple(capability for capability in program.capability_dependencies
                        if capability != ARTIFACT_HASTE_RETURN_CAPABILITY)
        missing = replace(program, capability_dependencies=reduced,
                          capability_closure=self.registry.closure(reduced, profile="commander_review").to_dict())
        malformed = replace(program, effects=({**expected, "set": {**expected["set"], "seat_relation": "any"}},))
        for mutant in (missing, malformed):
            readiness = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(readiness["strict"], readiness)
        for before, after in (("all artifact cards", "up to one artifact card"), ("your graveyard", "all graveyards"),
                              ("gain haste", "gain vigilance"), ("end of turn", "your next turn")):
            changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
            self.assertNotEqual("exact", compile_oracle_card(changed, **settings).status)
        with patch("quorune.compiler.public_zone_move_templates._artifact_haste_return_template", return_value=None):
            self.assertEqual(1, len(compile_oracle_card(card, **settings).material_residuals))



class EndStepSourceOwnerShuffleTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Synthetic Marsh Courier"
    bounce_name = "Synthetic Redirected Stream"
    trigger_text = "At the beginning of each end step, this creature's owner shuffles it into their library."

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        cards = []
        for number, (name, type_line, text, mana, stats) in enumerate((
            ("Synthetic Marsh Captain", "Legendary Creature — Human", "", "{W}", {"power": "2", "toughness": "3"}),
            ("Synthetic Marsh Country", "Basic Land — Plains", "", "", {"produced_mana": ["W"]}),
            (cls.source_name, "Creature — Crane", "Flash\n" + cls.trigger_text,
             "{0}", {"power": "2", "toughness": "3"}),
            (cls.bounce_name, "Instant", "Return target creature to its owner's hand.", "{0}", {}),
        ), 1):
            cards.append({
                "oracle_id": f"80a0431c-d9f2-4ab5-841e-d2b1ae75{number:04d}",
                "name": name, "layout": "normal", "type_line": type_line, "oracle_text": text,
                "mana_cost": mana, "cmc": 1 if mana == "{W}" else 0,
                "legalities": {"commander": "legal"}, **stats,
            })
        fixture = directory / "end-step-owner-shuffle.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
        database = directory / "end-step-owner-shuffle.sqlite3"
        build_fixture_database(fixture, database)
        attach_fixture_db_deck(
            cls,
            database,
            'Original marsh owner shuffle',
            commander='Synthetic Marsh Captain',
            land='Synthetic Marsh Country',
        )

    def _off_turn_source(self, game):
        source = self.add(game.engine, self.source_name, seat="B")
        game.engine.change_control(source.object_id, "C")
        self.assert_closed(game, source)
        return source

    def _find_end_step_trigger(self, game, source):
        from quorune.rules.owner_library_position_shapes import END_STEP_SOURCE_OWNER_SHUFFLE_FIELD as field

        self.until(game, lambda current: any(field in item.context for item in current.state.stack)
                   or current.state.pending_decision.kind == "trigger.order")
        if game.state.pending_decision.kind == "trigger.order":
            items = [entry for batch in game.state.pending_trigger_batches for entry in batch.items]
            wanted, = [entry for entry in items if field in entry.get("context", {})]
            refs = [entry.ref for entry in items if entry.ref != wanted.ref] + [wanted.ref]
            ordered = game.act(game.pending_principals()[0], {"action_id": "order", "triggers": refs})
            self.assertTrue(ordered.ok, ordered.summary)
        item, = [entry for entry in game.state.stack if field in entry.context]
        self.assertEqual(source.object_id, item.source_object_id)
        self.assertEqual(source.owner, item.context[field]["owner"])
        return item

    def _shuffle_count(self, game, owner):
        return sum(event.code == "library.shuffle" and event.actor == owner for event in game.state.events)

    def test_end_step_source_shuffle_is_closed_and_other_schedules_are_refused(self):
        from quorune.rules.owner_library_position_shapes import END_STEP_SOURCE_OWNER_SHUFFLE_CAPABILITY

        card = self.db.lookup(self.source_name, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = [candidate for face in ir.faces for candidate in face.nodes if candidate.event == "step.begin"]
        self.assertIn(END_STEP_SOURCE_OWNER_SHUFFLE_CAPABILITY, node.capability_dependencies)
        for text in (
            self.trigger_text.replace("each end step", "your end step"),
            self.trigger_text.replace("into their library", "into your library"),
            self.trigger_text.replace("this creature's owner", "an opponent"),
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=text), **options).status)

    def test_end_step_source_moves_and_shuffles_its_owner_library_on_another_turn(self):
        game = self.session(870820601)
        source = self._off_turn_source(game)
        scenario.prepare_checkpoint(self, game)
        item = self._find_end_step_trigger(game, source)
        self.assertEqual(("A", "C", "B"), (game.state.active_player, item.controller, source.owner))
        owners = list(game.state.players["B"].zones["library"])
        controllers = list(game.state.players["C"].zones["library"])
        count = self._shuffle_count(game, "B")
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertCountEqual([*owners, source.object_id], game.state.players["B"].zones["library"])
        self.assertEqual(controllers, game.state.players["C"].zones["library"])
        self.assertEqual(count + 1, self._shuffle_count(game, "B"),
                         "the original owner must perform the shuffle")
        self.replay(game, load=True)

    def test_end_step_replaced_move_still_shuffles_the_original_owner(self):
        game = self.session(870820603)
        source = self._off_turn_source(game)
        source.unearthed = True
        scenario.prepare_checkpoint(self, game)
        self._find_end_step_trigger(game, source)
        before = list(game.state.players["B"].zones["library"])
        count = self._shuffle_count(game, "B")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertCountEqual(before, game.state.players["B"].zones["library"])
        self.assertEqual(count + 1, self._shuffle_count(game, "B"))
        self.replay(game, load=True)

    def test_end_step_stale_incarnation_only_shuffles_original_owner_and_replays(self):
        game = self.session(870820602)
        source = self._off_turn_source(game)
        original = source.logical_object_id
        bounce = self.add(game.engine, self.bounce_name, seat="A", zone="hand")
        scenario.prepare_checkpoint(self, game, bounce)
        self._find_end_step_trigger(game, source)
        self.cast_for(game, "A", bounce, (source.ref,))
        self.resolve_top(game)
        new = game.state.cards[source.object_id]
        self.assertEqual(("hand", "B"), (new.zone, new.owner))
        self.cast_for(game, "B", new)
        self.resolve_top(game)
        new = game.state.cards[source.object_id]
        self.assertEqual("battlefield", new.zone)
        self.assertNotEqual(original, new.logical_object_id)
        before = list(game.state.players["B"].zones["library"])
        count = self._shuffle_count(game, "B")
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertCountEqual(before, game.state.players["B"].zones["library"])
        self.assertEqual(count + 1, self._shuffle_count(game, "B"),
                         "the original owner must perform the shuffle")
        self.replay(game, load=True)


class OptionalCreatureSpareDestructionTests(InheritedNativeFixture, unittest.TestCase):
    SPELL = 'Clear the Causeway'
    BODY = 'Reedbank Scout'
    SHIELD = 'Flintbank Scout'
    WALKER = 'Tarin, Terrace Keeper'
    TEXT = 'Choose up to one creature. Destroy the rest.'

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index,name,kind,text,**extra):
            creature = kind.startswith('Creature')
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{995287+index:012d}',
                    'name':name,'type_line':kind,'oracle_text':text,'mana_cost':'{W}','cmc':1,
                    'colors':['W'],'color_identity':['W'],'power':'2' if creature else None,
                    'toughness':'3' if creature else None,'keywords':[],**extra}

        rows = [row(0,cls.SPELL,'Sorcery',cls.TEXT),row(1,cls.BODY,'Creature — Scout',''),
                row(2,cls.SHIELD,'Creature — Scout','Indestructible',keywords=['Indestructible']),
                row(3,cls.WALKER,'Legendary Planeswalker — Tarin','',loyalty='4')]
        fixture = directory/'original-optional-spare.json'
        fixture.write_text(json.dumps({**base,'cards':[*base['cards'][:2],*rows],'rulings':[]}),encoding='utf-8')
        path = directory/'original-optional-spare.sqlite3'
        build_fixture_database([fixture],path)
        attach_fixture_db_deck(cls, path, 'Independent optional creature-spare destruction')

    def test_distinct_v2_zero_or_one_creature_preserves_v1_mandatory_choice_authority(self):
        from quorune.rules.permanent_resolution_choices import (
            SPARE_PERMANENT_FIELD, spare_destruction_scope, spare_permanent_destruction_choice,
        )

        record = self.db.lookup(self.SPELL,fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir = compile_oracle_card(record,**options)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIsNone(node.target_schema)
        self.assertEqual(2,node.effects[0][SPARE_PERMANENT_FIELD])
        self.assertEqual((0,['creature']),spare_destruction_scope(node.effects[0]))
        old = spare_permanent_destruction_choice()
        self.assertEqual((1,['creature','planeswalker']),spare_destruction_scope(old))
        for malformed in (old|{'minimum':0}, dict(node.effects[0])|{'maximum':True},
                          dict(node.effects[0])|{SPARE_PERMANENT_FIELD:True}):
            with self.assertRaises(ValueError):
                spare_destruction_scope(malformed)
        with patch('quorune.compiler.permanent_resolution_choices.native_spare_destruction_text',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(record,**options).status)

    def test_same_reference_new_incarnation_cannot_be_spared(self):
        from types import SimpleNamespace
        from quorune.rules.permanent_resolution_choices import spare_permanent_destruction_choice
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_choices.public_selection import _complete_spared_permanent
        from quorune.replacement.immutable import FrozenMap

        item = SimpleNamespace(kind='spell',controller='A')
        continuation = SimpleNamespace(stack_ref='spell',effect=FrozenMap({**spare_permanent_destruction_choice(2),
            '_choice_actor':'A','_stack_label':'spare a creature','_spare_offered_incarnations':{'scout':'o@1'}}))
        row = SimpleNamespace(object_id='o',logical_object_id='o@2',ref='scout',phased_out=False,types=('creature',))
        query = SimpleNamespace(stack_object=lambda _ref:item,active_seats=('A','B'),
            choice_candidate_refs=lambda:('scout',),object=lambda _ref,**_kw:row)
        with self.assertRaisesRegex(SemanticChoiceError,'changed since'):
            _complete_spared_permanent(continuation,{'objects':['scout']},query)

    def test_next_stack_choice_can_spare_none_or_one_and_destroys_only_creatures(self):
        for selected in (False,True):
            with self.subTest(selected=selected):
                game = self.session(935287+int(selected))
                spell = self.add(game.engine,self.SPELL,zone='hand')
                own = self.add(game.engine,self.BODY,ref='optional-own-creature')
                enemy = self.add(game.engine,self.BODY,seat='B',ref='optional-enemy-creature')
                indestructible = self.add(game.engine,self.SHIELD,seat='C',ref='destruction-denial-creature')
                walker = self.add(game.engine,self.WALKER,seat='D',ref='not-a-creature')
                walker.counters['loyalty'] = 4
                for card in (spell,indestructible):
                    self.assert_closed(game,card)
                scenario.prepare_checkpoint(self, game, mana={'W':1})
                self.cast(game,'A',spell)
                self.assertEqual('semantic.choice',self.resolve(game).kind)
                objective = authoritative_state_hash(game.state)
                for choice in ([walker.ref],[own.ref,enemy.ref]):
                    invalid = game.act('pilot:A',{'action_id':'choose','objects':choice})
                    self.assertFalse(invalid.ok)
                    self.assertEqual(objective,authoritative_state_hash(game.state))
                game = self.replay(game,load=True)
                allowed = game.act('pilot:A',{'action_id':'choose','objects':[own.ref] if selected else []})
                self.assertTrue(allowed.ok,allowed.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual('battlefield' if selected else 'graveyard',game.state.cards[own.object_id].zone)
                self.assertEqual('graveyard',game.state.cards[enemy.object_id].zone)
                self.assertEqual('battlefield',game.state.cards[indestructible.object_id].zone)
                self.assertEqual('battlefield',game.state.cards[walker.object_id].zone)
                self.replay(game,load=True)


class MissingColorDestructionTests(InheritedNativeFixture, unittest.TestCase):
    SPELL = "Four Gates Fall"
    ALL = "Lanterns of All Horizons"
    FOUR = "Quadrant Watchman"
    NONE = "Dull Flintling"
    SAFE = "Stalwart Brass"
    OTHER = "Empty Gateframe"
    MATERIAL = "Destroy each creature that isn't all colors."

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        plains = "Generic Bound Plains"
        cards = [row for row in base["cards"] if row["name"] in {commander, plains}]

        def row(index, name, kind, colors, text="", keywords=(), stats=("2", "2")):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{928500 + index:012d}",
                    "name": name, "type_line": kind, "oracle_text": text, "mana_cost": "{W}", "cmc": 1,
                    "colors": list(colors), "color_identity": list(colors), "keywords": list(keywords),
                    "power": stats[0], "toughness": stats[1]}

        cards.extend((
            row(0, cls.SPELL, "Sorcery", "W", cls.MATERIAL, stats=(None, None)),
            row(1, cls.ALL, "Creature — Spirit", "W", "This creature is all colors."),
            row(2, cls.FOUR, "Creature — Scout", "UBRG"),
            row(3, cls.NONE, "Artifact Creature — Golem", ""),
            row(4, cls.SAFE, "Artifact Creature — Golem", "", "Indestructible", ("Indestructible",)),
            row(5, cls.OTHER, "Artifact", "", stats=(None, None)),
        ))
        payload = folder / "original-missing-color-destruction.json"
        payload.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "original-missing-color-destruction.sqlite3"
        build_fixture_database([payload], path)
        attach_fixture_db_deck(
            cls,
            path,
            'Independent color-deficient set',
            commander=commander,
            land=plains,
        )

    def test_missing_color_recipe_denies_old_wire_versions_and_other_set_subjects(self):
        from unittest.mock import patch
        from quorune.affected_permanents import AffectedPermanentSetSpec, MISSING_COLOR_SET_CAPABILITY
        from quorune.rules.qualified_destruction import qualified_destruction_payload_dependencies

        record = self.db.lookup(self.SPELL, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        report = compile_oracle_card(record, **options)
        self.assertEqual("exact", report.status, report.material_residuals)
        node, = report.faces[0].nodes
        effect, = node.effects
        raw = {**effect["set"]}
        self.assertIsNone(node.target_schema)
        self.assertIn(MISSING_COLOR_SET_CAPABILITY, node.capability_dependencies)
        self.assertEqual(1, AffectedPermanentSetSpec.from_dict(raw).missing_color_version)
        for wrong in (True, None, 2):
            with self.subTest(version=wrong), self.assertRaises(ValueError):
                AffectedPermanentSetSpec.from_dict({**raw, "missing_color_version": wrong})
        with self.assertRaises(ValueError):
            qualified_destruction_payload_dependencies({**effect, "regeneration_prohibited": True})
        with patch("_quorune_rules_native.native_missing_color_destruction_clause", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_missing_color_set_uses_live_effective_colors_and_simultaneous_destruction(self):
        game = self.session(928500)
        spell = self.add(game.engine, self.SPELL, zone="hand", ref="original-deficiency-spell")
        all_colors = self.add(game.engine, self.ALL, seat="B", ref="current-five-colors")
        four = self.add(game.engine, self.FOUR, seat="B", ref="four-effective-colors")
        zero = self.add(game.engine, self.NONE, seat="C", ref="zero-effective-colors")
        safe = self.add(game.engine, self.SAFE, seat="D", ref="indestructible-color-deficiency")
        artifact = self.add(game.engine, self.OTHER, seat="A", ref="noncreature-color-deficiency")
        for card in (spell, all_colors, four, zero, safe, artifact):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"W": 1})
        self.assertEqual(set("WUBRG"), set(game.engine._effective_card_data(all_colors)["colors"]))
        self.cast(game, "A", spell)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for survivor in (all_colors, safe, artifact):
            self.assertEqual("battlefield", game.state.cards[survivor.object_id].zone)
        for removed in (four, zero):
            self.assertEqual("graveyard", game.state.cards[removed.object_id].zone)
        self.assertEqual(game.state.cards[four.object_id].zone_timestamp,
                         game.state.cards[zero.object_id].zone_timestamp)
        self.replay(game, load=True)
